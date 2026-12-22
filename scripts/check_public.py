"""Fail closed on common accidental inclusions in the index or the CI checkout."""

import argparse
import ast
import io
import re
import subprocess
import sys
from pathlib import PurePosixPath

PRIVATE_DIRS = {
    "ai-marketing-commercial",
    "marketing-commercial",
    "commercial",
    "hosted-connectors",
    "premium-ai",
    "device-cloud",
    "enterprise",
    "billing",
}
PRIVATE_PACKAGE = re.compile(r"\b(?:ai[-_.])?marketing[-_.]commercial\b", re.IGNORECASE)
KEY_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
LOCAL_FILES = {
    ".gitmodules",
    ".env",
    "local.json",
    "pg_hba.conf",
    "pg_version",
    ".pgpass",
    "pgpass.conf",
    "postgresql.auto.conf",
    "postmaster.pid",
}
PRIVATE_MARKER = "repo-scope: " + "commercial-only"


def git(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *args], input=data, stdout=subprocess.PIPE, check=True
    ).stdout


def imports_private_code(source: bytes) -> bool:
    def private(module: str) -> bool:
        return PRIVATE_PACKAGE.search(module) is not None

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(private(n.name) for n in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (
            private(node.module or "") or any(private(n.name) for n in node.names)
        ):
            return True
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", None))
            if name in {"import_module", "__import__"}:
                for arg in [*node.args, *(kw.value for kw in node.keywords)]:
                    if (
                        isinstance(arg, ast.Constant)
                        and isinstance(arg.value, str)
                        and private(arg.value)
                    ):
                        return True
    return False


def check(head: bool) -> list[str]:
    listing = (
        git("ls-tree", "-rz", "HEAD") if head else git("ls-files", "--stage", "-z")
    )
    grep = subprocess.run(
        [
            "git",
            "grep",
            "-IlzF",
            *([] if head else ["--cached"]),
            "-e",
            PRIVATE_MARKER,
            *(["HEAD"] if head else []),
            "--",
        ],
        stdout=subprocess.PIPE,
        check=False,
    )
    if grep.returncode not in (0, 1):
        raise RuntimeError("Could not inspect private markers")
    findings = [
        f"Commercial-only marker: {name.decode('utf-8', 'surrogateescape')!r}"
        for name in grep.stdout.split(b"\0")
        if name
    ]
    sources: list[tuple[str, bytes, bool]] = []
    for record in listing.split(b"\0"):
        if not record:
            continue
        attrs, raw_name = record.split(b"\t", 1)
        mode, second, third = attrs.split()
        oid = third if head else second
        name = raw_name.decode("utf-8", "surrogateescape")
        path = PurePosixPath(name.casefold().replace("\\", "/"))
        filename = path.name
        if mode not in {b"100644", b"100755"} or (not head and third != b"0"):
            findings.append(f"Non-regular or unmerged entry: {name!r}")
        elif any(part.replace("_", "-") in PRIVATE_DIRS for part in path.parts) or (
            filename.endswith((".whl", ".zip", ".tar.gz"))
            and PRIVATE_PACKAGE.search(filename)
        ):
            findings.append(f"Reserved commercial path: {name!r}")
        elif (
            filename in LOCAL_FILES
            or "personal-v1" in path.parts
            or (filename.startswith(".env.") and filename != ".env.example")
            or path.suffix in KEY_SUFFIXES
        ):
            findings.append(f"Local configuration or private material: {name!r}")
        elif path.suffix in {".py", ".pyi"}:
            sources.append((name, oid, True))
        elif (
            filename
            in {
                "pyproject.toml",
                "setup.cfg",
                "pipfile",
                "uv.lock",
                "poetry.lock",
                "package-lock.json",
                "pnpm-lock.yaml",
            }
            or filename.startswith(("requirements", "constraints", "dockerfile"))
            or path.suffix in {".yml", ".yaml", ".json"}
        ):
            sources.append((name, oid, False))

    if not sources:
        return findings
    # Read staged or committed bytes. The working copy may contain a different version.
    objects = io.BytesIO(
        git("cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid, _ in sources))
    )
    for name, oid, python in sources:
        object_id, kind, size = objects.readline().split()
        if object_id != oid or kind != b"blob":
            raise ValueError("Invalid Git object")
        content = objects.read(int(size))
        if len(content) != int(size) or objects.read(1) != b"\n":
            raise ValueError("Incomplete Git object")
        if not python and b"marketing-local-v1" in content:
            findings.append(f"Local cluster metadata: {name!r}")
            continue
        try:
            private = (
                imports_private_code(content)
                if python
                else bool(PRIVATE_PACKAGE.search(content.decode("utf-8")))
            )
        except (SyntaxError, ValueError, UnicodeError):
            findings.append(f"Unreadable source: {name!r}")
        else:
            if private:
                findings.append(f"Private dependency: {name!r}")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--head", action="store_true", help="Check HEAD instead of the Git index"
    )
    args = parser.parse_args()
    findings = check(args.head)
    if findings:
        for finding in findings:
            print(finding, file=sys.stderr)
        return 1
    print("Public repository boundary check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
