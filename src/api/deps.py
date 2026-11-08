from typing import Any

from fastapi import Request, Depends
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials

from src.database import AsyncSessionLocal
from sqlalchemy.ext.asyncio import AsyncSession
from src.api.services.rate_limiter import RateLimiter
from src.api.services.auth_service import AuthError, AuthService, CurrentUser




def get_graph(request: Request) -> Any:
    return request.app.state.graph

def get_rate_limiter(request: Request) -> RateLimiter:
    redis_client=request.app.state.redis_client
    return RateLimiter(redis_client,max_requests=5,window_seconds=60)


security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> CurrentUser:
    if credentials is None:
        raise AuthError("缺少 Authorization: Bearer <token>")
    return AuthService.verify_token(credentials.credentials)

async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session