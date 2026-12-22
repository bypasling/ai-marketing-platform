"""Personal accounts, opaque session IDs and explicit workspace permissions."""

import hashlib
import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

BEIJING = ZoneInfo("Asia/Shanghai")
USERNAME = re.compile(r"^[a-z0-9][a-z0-9_@.+-]{2,95}$")
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
type Role = Literal["owner", "admin", "operator", "viewer"]

READ = frozenset({"features.read", "members.read"})
WRITE = READ | {
    "features.write",
    "audit.read",
    "actions.submit",
    "acquisition.read",
    "acquisition.write",
}
ADMIN = WRITE | {"features.pause", "features.restore", "members.manage", "models.use"}
PERMISSIONS = {
    "owner": ADMIN | {"owners.manage", "workspace.rename"},
    "admin": ADMIN,
    "operator": WRITE,
    "viewer": READ,
}


def permits(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, frozenset())


def local_time(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("Timezone required")
    return value.astimezone(BEIJING).isoformat()


def digest_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf8")).hexdigest()


def hash_password(value: str) -> str:
    if not 12 <= len(value) <= 256 or not value.strip():
        raise ValueError("密码长度须为 12 至 256 个字符，不能全为空格。")
    return hasher.hash(value)


def verify_password(encoded: str, value: str) -> bool:
    try:
        return hasher.verify(encoded, value)
    except (InvalidHashError, VerificationError):
        return False
