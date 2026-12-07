import asyncio
import json

from langchain_core.messages import AIMessage

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db, get_graph, get_rate_limiter, get_current_user
from src.api.schemas import ChatRequest, ChatResponse
from src.api.services.chat_service import get_or_create_session, load_messages, save_turn
from src.api.services.rate_limiter import RateLimiter
from src.api.logger import logger
from src.api.exceptions import RagServiceError
from src.api.services.auth_service import CurrentUser
from src.database import AsyncSessionLocal
from src.rag_graph import CHAT_NODE, build_user_message

router = APIRouter(tags=["chat"])

CHAT_TIMEOUT = 60


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return "" if content is None else str(content)


def _thread_config(user: int, session_id: str) -> dict:
    return {"configurable": {"thread_id": f"{user}:{session_id}"}, "recursion_limit": 20}


async def _prepare_turn(graph, db, session, config: dict, question: str, image_url):
    state = await graph.aget_state(config)
    existing = []
    if state and state.values:
        existing = state.values.get("messages") or []

    user_message = build_user_message(question, image_url)

    if existing:
        return {"messages": [user_message]}, len(existing)

    history = await load_messages(db, session.id)
    if history:
        logger.info(
            "chat.history_backfill",
            extra={
                "event": "chat.history_backfill",
                "session_id": session.session_key,
                "messages": len(history),
                "reason": "redis_state_missing",
            },
        )
    return {"messages": history + [user_message]}, len(history)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    graph=Depends(get_graph),
    limiter: RateLimiter = Depends(get_rate_limiter),
    current_user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    logger.info(
        "chat.request",
        extra={
            "event": "chat.request",
            "stream": False,
            "user_id": current_user.id,
            "session_id": req.session_id,
            "question_chars": len(req.question),
            "has_image": bool(req.image_url),
        },
    )
    await limiter.check(f"rate_limit:user:{current_user.id}")

    session = await get_or_create_session(db, current_user.id, req.session_id, req.question)
    await db.commit()

    config = _thread_config(current_user.id, req.session_id)
    initial_state, n_before = await _prepare_turn(
        graph, db, session, config, req.question, req.image_url
    )

    try:
        result = await asyncio.wait_for(
            graph.ainvoke(initial_state, config), timeout=CHAT_TIMEOUT
        )
    except asyncio.TimeoutError:
        logger.error(
            "chat.timeout",
            extra={"event": "chat.timeout", "session_id": req.session_id, "timeout_s": CHAT_TIMEOUT},
        )
        raise RagServiceError("模型响应超时，请稍后重试")

    messages = result["messages"]
    new_messages = messages[n_before:]

    await save_turn(db, session.id, new_messages)

    has_tool_call = any(m.type == "tool" for m in new_messages)

    return ChatResponse(
        answer=_message_text(messages[-1].content),
        has_tool_call=has_tool_call,
    )


@router.post("/chat/stream")
async def chat_stream(
    req: ChatRequest,
    request: Request,
    graph=Depends(get_graph),
    limiter: RateLimiter = Depends(get_rate_limiter),
    current_user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.info(
        "chat.request",
        extra={
            "event": "chat.request",
            "stream": True,
            "user_id": current_user.id,
            "session_id": req.session_id,
            "question_chars": len(req.question),
            "has_image": bool(req.image_url),
        },
    )
    await limiter.check(f"rate_limit:user:{current_user.id}")

    session = await get_or_create_session(db, current_user.id, req.session_id, req.question)
    await db.commit()
    session_id = session.id

    config = _thread_config(current_user.id, req.session_id)
    initial_state, n_before = await _prepare_turn(
        graph, db, session, config, req.question, req.image_url
    )

    async def event_generator():
        emitted = 0
        try:
            async for chunk, meta in graph.astream(
                initial_state, config=config, stream_mode="messages"
            ):
                if meta.get("langgraph_node") != CHAT_NODE:
                    continue
                if not isinstance(chunk, AIMessage):
                    continue
                if getattr(chunk, "tool_call_chunks", None):
                    continue

                text = _message_text(chunk.content)
                if not text:
                    continue

                if await request.is_disconnected():
                    return
                emitted += 1
                yield _sse({"type": "delta", "content": text})

            try:
                state = await graph.aget_state(config)
                saved = (state.values.get("messages") or [])[n_before:] if state else []
                async with AsyncSessionLocal() as db2:
                    await save_turn(db2, session_id, saved)
            except Exception:
                logger.exception(
                    "chat.persist_failed",
                    extra={"event": "chat.persist_failed", "session_id": req.session_id},
                )

            if emitted == 0:
                logger.warning(
                    "chat.empty_stream",
                    extra={
                        "event": "chat.empty_stream",
                        "session_id": req.session_id,
                        "chat_node": CHAT_NODE,
                    },
                )
            yield _sse({"type": "done"})
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "chat.stream_failed",
                extra={"event": "chat.stream_failed", "session_id": req.session_id},
            )
            yield _sse({"type": "error", "message": "生成中断，请重试"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )