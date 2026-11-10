from datetime import datetime, timezone

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.model import ChatMessage, ChatSession

TITLE_MAX_LEN = 30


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


def _has_image(content) -> bool:
    if isinstance(content, list):
        return any(
            isinstance(part, dict) and part.get("type") == "image_url"
            for part in content
        )
    return False


def _to_row(session_id: int, message: BaseMessage) -> ChatMessage:
    extra = None

    if isinstance(message, HumanMessage):
        role = "human"
        if _has_image(message.content):
            extra = {"has_image": True}
    elif isinstance(message, AIMessage):
        role = "ai"
        if getattr(message, "tool_calls", None):
            extra = {"tool_calls": message.tool_calls}
    elif isinstance(message, ToolMessage):
        role = "tool"
        extra = {"tool_call_id": message.tool_call_id}
    else:
        role = getattr(message, "type", "unknown")

    return ChatMessage(
        session_id=session_id,
        role=role,
        content=_message_text(message.content),
        extra=extra,
    )


async def get_or_create_session(
    db: AsyncSession, user_id: int, session_key: str, first_question: str
) -> ChatSession:
    stmt = select(ChatSession).where(
        ChatSession.user_id == user_id,
        ChatSession.session_key == session_key,
    )
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is not None:
        return session

    session = ChatSession(
        user_id=user_id,
        session_key=session_key,
        title=(first_question or "新对话")[:TITLE_MAX_LEN],
    )
    db.add(session)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        session = (await db.execute(stmt)).scalar_one()

    return session


async def save_messages(db: AsyncSession, session: ChatSession, messages) -> int:
    if not messages:
        return 0

    rows = [_to_row(session.id, message) for message in messages]
    db.add_all(rows)
    session.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return len(rows)
