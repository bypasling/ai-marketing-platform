"""Personal-mode launcher. Only this local process can initialize the first owner."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import signal
import socket
import sys
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from local_postgres import HOME, cluster
from marketing_platform.application.workspaces import initialize
from marketing_platform.db import engine_for, migrate
from marketing_platform.main import create_app
from marketing_platform.settings import Settings
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

DIST = Path(__file__).resolve().parents[1] / "apps/web/dist"
DATA = HOME / "personal-v1"


async def initialized(url: str) -> bool:
    engine = engine_for(url)
    try:
        async with engine.connect() as db:
            return bool(await db.scalar(text("SELECT EXISTS (SELECT 1 FROM accounts)")))
    finally:
        await engine.dispose()


async def setup_owner(url: str) -> None:
    if not sys.stdin.isatty():
        raise RuntimeError(
            "首次启动须本人在本机终端设置密码，不接受重定向或环境变量传入密码。"
        )
    print("首次使用，请创建本人的登录账号。密码输入时不会显示。")
    while True:
        username = input("登录账号，直接回车使用 owner  > ").strip() or "owner"
        name = (
            input("工作区名称，直接回车使用「我的工作区」 > ").strip() or "我的工作区"
        )
        password = getpass.getpass("设置密码，至少 12 个字符 > ")
        if password != getpass.getpass("请再次输入密码 > "):
            print("两次密码不一致，请重新输入。")
            continue
        try:
            await initialize(url, username, password, name)
            return
        except ValueError as exc:
            if await initialized(url):
                raise RuntimeError("账号已经建立，请重新启动控制台。") from exc
            print(exc)


async def prepare_app(url: str) -> FastAPI:
    if not (DIST / "index.html").is_file() or not (DIST / "assets").is_dir():
        raise RuntimeError(
            "未找到界面构建结果。请先运行 npm --prefix apps/web run build。"
        )
    await migrate(url)
    if not await initialized(url):
        await setup_owner(url)
    settings = Settings(
        database_url=url,
        web_dist=DIST,
        app_env="development",
        team_enabled=False,
    )
    app = create_app(settings)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    return app


async def serve(url: str, sock: socket.socket, *, open_browser: bool) -> None:
    app = await prepare_app(url)
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            access_log=False,
            ws="none",
            proxy_headers=False,
            log_level="warning",
        )
    )
    location = f"http://127.0.0.1:{port}/"
    keyboard = os.name == "nt" and sys.stdin.isatty()

    async def ready() -> None:
        while not server.started and not server.should_exit:
            await asyncio.sleep(0.05)
        if server.started:
            print(f"个人控制台已启动，地址为 {location}", flush=True)
            shortcut = "回车或 Ctrl+C" if keyboard else "Ctrl+C"
            print(
                f"结束使用时在此窗口按{shortcut}，同时关闭网页服务与本机数据库。",
                flush=True,
            )
            if open_browser:
                try:
                    await asyncio.to_thread(webbrowser.open, location)
                except (OSError, webbrowser.Error):
                    print("请手动在浏览器中打开以上地址。", flush=True)
            if keyboard:
                import msvcrt

                # Some Windows terminals consume Ctrl+C. Never block the event
                # loop on a console read or keep an input thread alive on exit.
                while not server.should_exit:
                    if msvcrt.kbhit() and msvcrt.getwch() in ("\r", "\n", "\x03"):
                        server.should_exit = True
                        return
                    await asyncio.sleep(0.15)

    notice = asyncio.create_task(ready())
    try:
        await server.serve(sockets=[sock])
    finally:
        notice.cancel()
        await asyncio.gather(notice, return_exceptions=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port", type=int, default=8787, help="Local console port (default 8787)"
    )
    parser.add_argument(
        "--open", action="store_true", help="Open the browser when ready"
    )
    parser.add_argument(
        "--prepare",
        action="store_true",
        help="Migrate local database only, no user or server",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    if args.prepare:
        with cluster(DATA) as url:
            asyncio.run(migrate(url))
            print("本机数据库架构已就绪。")
        return
    if os.name == "nt" and sys.stdin.isatty():
        import ctypes

        # A Windows process group can inherit ignored Ctrl+C. Restore normal
        # handling in this launcher only. Let Ctrl+Break unwind cluster() too.
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError as exc:
            raise RuntimeError(
                f"本机端口 {args.port} 无法使用，请检查控制台是否已启动。"
            ) from exc
        print("正在启动个人工作区…", flush=True)
        with cluster(DATA) as url:
            asyncio.run(serve(url, sock, open_browser=args.open))
        print("控制台与本机数据库已停止。")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\n已退出。")
    except RuntimeError as exc:
        print(f"无法启动。{exc}", file=sys.stderr)
        raise SystemExit(1) from None
