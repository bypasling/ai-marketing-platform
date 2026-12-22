"""Exercise the built UI against isolated loopback HTTP and a temporary PostgreSQL."""

import asyncio
import os
import secrets
import shutil
import socket
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from console import prepare_app
from local_postgres import cluster
from marketing_platform.application.workspaces import initialize
from marketing_platform.db import migrate

WEB = Path(__file__).resolve().parents[1] / "apps/web"


async def exercise(url: str) -> None:
    await migrate(url)
    password = secrets.token_urlsafe(20)
    await initialize(url, "owner", password, "我的工作区")
    app = await prepare_app(url)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            ws="none",
            proxy_headers=False,
            log_level="error",
            access_log=False,
        )
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        job = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if job.done():
                        await job
                        raise RuntimeError("Web test server did not start")
                    await asyncio.sleep(0.05)
            env = dict(
                os.environ,
                AMP_BROWSER_URL=f"http://127.0.0.1:{port}",
                AMP_BROWSER_PASSWORD=password,
                CI="true",
            )
            if os.name == "nt" and not env.get("AMP_CHROME"):
                installed = Path(os.environ["LOCALAPPDATA"]) / "ms-playwright"
                browsers = sorted(
                    installed.glob("chromium-*/chrome-win64/chrome.exe"),
                    key=lambda file: file.stat().st_mtime,
                )
                if browsers:
                    env["AMP_CHROME"] = str(browsers[-1])
            node = shutil.which("node")
            if not node:
                raise RuntimeError("Node is required")
            runner = await asyncio.create_subprocess_exec(
                node, "node_modules/@playwright/test/cli.js", "test", cwd=WEB, env=env
            )
            try:
                status = await asyncio.wait_for(runner.wait(), 180)
            except TimeoutError:
                runner.kill()
                await runner.wait()
                raise
            if status:
                raise SystemExit(status)
        finally:
            server.should_exit = True
            await asyncio.wait_for(job, 15)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="amp-browser-") as tmp, cluster(Path(tmp)) as url:
        asyncio.run(exercise(url))
    print("Browser verification complete. HTTP and temporary database stopped.")
