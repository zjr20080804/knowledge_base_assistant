import argparse
import asyncio

from sqlalchemy import select

from src.api.services.auth_service import AuthService
from src.database import AsyncSessionLocal
from src.model import AiUser


async def set_password(username: str, password: str, create: bool) -> int:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(AiUser).where(AiUser.username == username))
        user = result.scalar_one_or_none()
        if user is None:
            if not create:
                print(f"用户不存在：{username}（加 --create 新建）")
                return 1
            user = AiUser(username=username)
            db.add(user)
        user.password_hash = AuthService.hash_password(password)
        await db.commit()
        print(f"已设置 {username} 的密码")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m src.manage")
    sub = parser.add_subparsers(dest="command", required=True)

    pwd = sub.add_parser("set-password", help="创建用户或重设密码")
    pwd.add_argument("username")
    pwd.add_argument("password")
    pwd.add_argument("--create", action="store_true", help="用户不存在时创建")

    args = parser.parse_args()
    if args.command == "set-password":
        raise SystemExit(asyncio.run(set_password(args.username, args.password, args.create)))


if __name__ == "__main__":
    main()
