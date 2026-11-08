from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db
from src.api.schemas import LoginRequest, RefreshRequest, TokenResponse
from src.api.services.auth_service import (
    REFRESH_TOKEN_TYPE,
    AuthError,
    AuthService,
)
from src.config import ACCESS_TOKEN_MINUTES
from src.model import AiUser

router = APIRouter(tags=["auth"])


def _token_response(user_id: int, username: str) -> TokenResponse:
    return TokenResponse(
        access_token=AuthService.create_access_token(user_id, username),
        refresh_token=AuthService.create_refresh_token(user_id, username),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
    )


@router.post("/login", response_model=TokenResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    user = await AuthService.authenticate(db, req.username, req.password)
    return _token_response(user.id, user.username)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(req: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    payload = AuthService.decode_token(req.refresh_token, REFRESH_TOKEN_TYPE)
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise AuthError("Token 内容无效")
    user = await db.get(AiUser, user_id)
    if user is None:
        raise AuthError("用户不存在或已停用")
    return _token_response(user.id, user.username)
