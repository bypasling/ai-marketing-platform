"""Manage only self-created development clusters. No installed service or global config."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryFile

import asyncpg

LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
HOME = LOCAL / "ai-marketing-platform"
PORTABLE = HOME / "tools" / "postgresql-17.12-4" / "pgsql" / "bin"


def pg_bin() -> Path:
    if os.environ.get("PG_BIN"):
        root = Path(os.environ["PG_BIN"])
    elif (PORTABLE / "initdb.exe").is_file():
        root = PORTABLE
    elif shutil.which("initdb"):
        root = Path(shutil.which("initdb") or "").parent
    elif shutil.which("pg_config"):
        root = Path(
            subprocess.check_output(["pg_config", "--bindir"], text=True).strip()
        )
    else:
        raise RuntimeError("Set PG_BIN to a PostgreSQL 17 bin directory.")
    if not (root / ("initdb.exe" if os.name == "nt" else "initdb")).is_file():
        raise RuntimeError("PostgreSQL initialization tools not found. Set PG_BIN.")
    return root.resolve()


def run(command: list[str]) -> None:
    # pg_ctl can pass Windows handles on to the server. A pipe would wait for its exit.
    with TemporaryFile() as output:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=75,
            check=False,
        )
        if result.returncode:
            output.seek(0)
            message = output.read().decode(errors="replace")
            raise RuntimeError(f"{Path(command[0]).name} failed: {message[-900:]}")


async def provision(port: int, admin: str, password: str) -> None:
    conn = await asyncpg.connect(
        host="127.0.0.1",
        port=port,
        user="local_admin",
        password=admin,
        database="postgres",
        ssl=False,
        timeout=8,
    )
    try:
        # Only the fresh cluster's admin can create roles. Application runs unprivileged.
        literal = await conn.fetchval("select quote_literal($1::text)", password)
        await conn.execute(
            "CREATE ROLE marketing_app LOGIN NOSUPERUSER NOBYPASSRLS "
            "NOCREATEDB NOCREATEROLE PASSWORD " + literal
        )
        await conn.execute("CREATE DATABASE marketing OWNER marketing_app")
    finally:
        await conn.close()


@contextmanager
def cluster(directory: Path) -> Iterator[str]:
    """Start a private cluster, yield its app DSN, and stop it on exit."""
    directory = directory.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    pg = pg_bin()
    data, state = directory / "data", directory / "local.json"
    first = not state.exists()
    if first:
        if data.exists():
            raise RuntimeError("Unidentified cluster directory. Refusing to overwrite.")
        admin, password = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with NamedTemporaryFile(mode="w", dir=directory, delete_on_close=False) as pw:
            pw.write(admin + "\n")
            pw.close()
            run(
                [
                    str(pg / "initdb"),
                    "-D",
                    str(data),
                    "-U",
                    "local_admin",
                    f"--pwfile={pw.name}",
                    "--auth-host=scram-sha-256",
                    "--auth-local=scram-sha-256",
                    "-E",
                    "UTF8",
                    "--locale=C",
                    "--no-instructions",
                ]
            )
    else:
        details = json.loads(state.read_text(encoding="utf8"))
        if (
            details.get("scope") != "marketing-local-v1"
            or not (data / "PG_VERSION").exists()
        ):
            raise RuntimeError("Missing local cluster state")
        password = details["password"]

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ctl = [str(pg / "pg_ctl"), "-D", str(data), "-w", "-t", "30"]
    options = f"-h 127.0.0.1 -p {port} -c timezone=Asia/Shanghai -c log_statement=none"
    if os.name != "nt":
        options += " -c unix_socket_directories=''"
    run([*ctl, "-l", str(directory / "postgres.log"), "-o", options, "start"])
    try:
        if first:
            asyncio.run(provision(port, admin, password))
            with state.open("x", encoding="utf8") as f:
                os.chmod(state, 0o600)
                json.dump(
                    {
                        "scope": "marketing-local-v1",
                        "password": password,
                        "admin_password": admin,
                    },
                    f,
                )
        yield f"postgresql+asyncpg://marketing_app:{password}@127.0.0.1:{port}/marketing"
    finally:
        run([*ctl, "-m", "fast", "stop"])
