"""Verify the interactive launch path twice with disposable data and no terminal secrets."""

import asyncio
import os
import secrets
import socket
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from local_postgres import cluster


async def check(url: str, secret: str, *, first: bool) -> None:
    import console

    log = StringIO()
    with (
        patch.dict(os.environ, {"AMP_TEAM_ENABLED": "true", "TEAM_ENABLED": "true"}),
        patch("sys.stdin.isatty", return_value=True),
        patch("builtins.input", side_effect=["owner", "示例工作区"] if first else []),
        patch("getpass.getpass", side_effect=[secret, secret] if first else []),
        redirect_stdout(log),
    ):
        application = await console.prepare_app(url)
    assert secret not in log.getvalue()
    assert url not in log.getvalue()
    assert application.state.settings.team_enabled is False
    try:
        async with AsyncClient(
            transport=ASGITransport(app=application),
            base_url="http://127.0.0.1",
            headers={"X-Requested-With": "MarketingConsole"},
        ) as client:
            home = await client.get("/")
            assert home.status_code == 200 and "/assets/" in home.text
            assert (
                await client.get("/", headers={"host": "unknown.invalid"})
            ).status_code == 400
            logged_in = await client.post(
                "/api/v1/auth/login", json={"username": "owner", "password": secret}
            )
            assert logged_in.status_code == 200 and logged_in.json()["personal_only"]
            workspaces = (await client.get("/api/v1/workspaces")).json()
            assert len(workspaces) == 1 and workspaces[0]["name"] == "示例工作区"
            client.headers["X-Workspace-ID"] = workspaces[0]["id"]
            if first:
                saved = await client.patch(
                    "/api/v1/features",
                    headers={"If-Match": '"0"'},
                    json={
                        "scope": {"kind": "workspace"},
                        "changes": {"source.file": True},
                        "reason": "启动测试",
                    },
                )
                assert saved.status_code == 200
            settings = (await client.get("/api/v1/features")).json()
            assert (
                settings["version"] == 1 and settings["flags"]["source.file"]["enabled"]
            )
    finally:
        await application.state.engine.dispose()


async def check_keyboard_exit(url: str) -> None:
    """Simulate a terminal Enter while running the real loopback listener."""
    import console

    with (
        socket.socket() as sock,
        patch("sys.stdin.isatty", return_value=True),
        patch("msvcrt.kbhit", return_value=True),
        patch("msvcrt.getwch", return_value="\r") as key,
        patch("webbrowser.open", return_value=True) as browser,
    ):
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        await asyncio.wait_for(console.serve(url, sock, open_browser=True), 8)
        browser.assert_called_once_with(f"http://127.0.0.1:{port}/")
        key.assert_called_once()
    with socket.socket() as probe:
        probe.settimeout(0.5)
        assert probe.connect_ex(("127.0.0.1", port)) != 0
    print("PASS: terminal Enter closed the Windows HTTP listener")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="amp-startup-") as temp:
        secret = secrets.token_urlsafe(20)
        for first in (True, False):
            with cluster(Path(temp)) as url:
                asyncio.run(check(url, secret, first=first))
                if not first and os.name == "nt":
                    asyncio.run(check_keyboard_exit(url))
                print(
                    "PASS: initial local setup"
                    if first
                    else "PASS: owner and settings after PostgreSQL restart"
                )
            assert not (Path(temp) / "data" / "postmaster.pid").exists()
    print("PASS: disposable startup data removed")
