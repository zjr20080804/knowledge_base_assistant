import base64
import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.exceptions import AppError
from src.config import (
    ACCESS_TOKEN_MINUTES,
    JWT_ALGORITHM,
    JWT_AUDIENCE,
    JWT_ISSUER,
    JWT_SECRET_KEY,
    REFRESH_TOKEN_DAYS,
)
from src.model import AiUser

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"

_dummy_hash: bytes | None = None


class AuthError(AppError):
    code = "AUTH_ERROR"
    message = "认证失败"
    status_code = 401


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def _timing_dummy_hash() -> bytes:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = bcrypt.hashpw(_prehash("timing-dummy-password"), bcrypt.gensalt(rounds=12))
    return _dummy_hash


class AuthService:
    @staticmethod
    def hash_password(password: str) -> str:
        return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=12)).decode()

    @staticmethod
    def verify_password(password: str, password_hash: str | None) -> bool:
        if not password_hash:
            bcrypt.checkpw(_prehash(password), _timing_dummy_hash())
            return False
        try:
            return bcrypt.checkpw(_prehash(password), password_hash.encode())
        except ValueError:
            return False

    @staticmethod
    async def authenticate(db: AsyncSession, username: str, password: str) -> AiUser:
        result = await db.execute(select(AiUser).where(AiUser.username == username))
        user = result.scalar_one_or_none()
        if user is None:
            AuthService.verify_password(password, None)
            raise AuthError("用户名或密码错误")
        if not AuthService.verify_password(password, user.password_hash):
            raise AuthError("用户名或密码错误")
        return user

    @staticmethod
    def _create_token(user_id: int, username: str, token_type: str, lifetime: timedelta) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": str(user_id),
            "username": username,
            "typ": token_type,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": now,
            "exp": now + lifetime,
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

    @staticmethod
    def create_access_token(user_id: int, username: str) -> str:
        return AuthService._create_token(
            user_id, username, ACCESS_TOKEN_TYPE, timedelta(minutes=ACCESS_TOKEN_MINUTES)
        )

    @staticmethod
    def create_refresh_token(user_id: int, username: str) -> str:
        return AuthService._create_token(
            user_id, username, REFRESH_TOKEN_TYPE, timedelta(days=REFRESH_TOKEN_DAYS)
        )

    @staticmethod
    def decode_token(token: str, expected_type: str) -> dict:
        try:
            payload = jwt.decode(
                token,
                JWT_SECRET_KEY,
                algorithms=[JWT_ALGORITHM],
                audience=JWT_AUDIENCE,
                issuer=JWT_ISSUER,
                options={"require": ["exp", "iat", "sub", "jti", "typ"]},
            )
        except jwt.ExpiredSignatureError:
            raise AuthError("Token 已过期，请重新登录")
        except jwt.InvalidTokenError:
            raise AuthError("Token 无效或伪造")
        if payload.get("typ") != expected_type:
            raise AuthError("Token 类型不正确")
        return payload

    @staticmethod
    def verify_token(token: str) -> CurrentUser:
        payload = AuthService.decode_token(token, ACCESS_TOKEN_TYPE)
        try:
            user_id = int(payload["sub"])
        except (KeyError, TypeError, ValueError):
            raise AuthError("Token 内容无效")
        return CurrentUser(id=user_id, username=str(payload.get("username", "")))
