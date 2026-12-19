"""Random hexadecimal IDs for invited team roles only.

Format:  PREFIX-XXXXXXXXXXXXXXXX  (16 random hex digits)
  SA-…  super admin
  A-…   admin
  M-…   manager
  E-…   employee
  ST-…  staff
"""

from __future__ import annotations

import hmac
import re
import secrets

from sqlalchemy import func, select

from app.models import Role

_PREFIX = {
    "super_admin": "SA",
    "admin": "A",
    "manager": "M",
    "employee": "E",
    "staff": "ST",
}

_HEX_BYTES = 8  # → 16 hex digits
_HEX_DIGITS = _HEX_BYTES * 2  # 16
_TEAM_ROLES = {
    Role.super_admin.value,
    Role.admin.value,
    Role.manager.value,
    Role.employee.value,
    Role.staff.value,
}


def role_kind(role: Role | str | None) -> str | None:
    key = getattr(role, "value", role) if role is not None else None
    if key in _TEAM_ROLES:
        return key
    return None


def new_hex_code(kind: str) -> str:
    """Random ID such as SA-A3F91C2B7E4D0192."""
    prefix = _PREFIX[kind]
    return f"{prefix}-{secrets.token_hex(_HEX_BYTES).upper()}"


def normalize_hex_query(raw: str) -> str:
    """Strip dashes/spaces and known prefixes so search matches either form."""
    text = (raw or "").strip().upper().replace(" ", "").replace("-", "")
    for prefix in ("SA", "ST", "A", "M", "E"):
        if text.startswith(prefix) and len(text) > len(prefix):
            rest = text[len(prefix) :]
            if re.fullmatch(r"[0-9A-F]+", rest):
                return rest
    return text


_CATALOGUE_TOKEN = re.compile(r"^([A-Z]{1,2}-[0-9A-F]{16})-([0-9A-F]{16})$")
_CATALOGUE_SALT_BYTES = 8  # → 16 hex digits


def new_catalogue_salt() -> str:
    return secrets.token_hex(_CATALOGUE_SALT_BYTES).upper()


def catalogue_token(hex_code: str | None, salt: str | None) -> str | None:
    """Public catalogue key: full desk id plus its salt."""
    code = (hex_code or "").strip().upper()
    key = (salt or "").strip().upper()
    if not code or not re.fullmatch(r"[0-9A-F]{16}", key):
        return None
    if not _CATALOGUE_TOKEN.fullmatch(f"{code}-{key}"):
        return None
    return f"{code}-{key}"


def parse_catalogue_token(raw: str | None) -> tuple[str, str] | None:
    match = _CATALOGUE_TOKEN.fullmatch((raw or "").strip().upper())
    if not match:
        return None
    return match.group(1), match.group(2)


def catalogue_salt_ok(expected: str | None, given: str | None) -> bool:
    left = (expected or "").strip().upper()
    right = (given or "").strip().upper()
    if not left or not right or len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def hex_body_len(code: str | None) -> int:
    if not code or "-" not in code:
        return 0
    return len(code.split("-", 1)[1])


async def allocate_user_hex(db, role: Role | str) -> str | None:
    """Unique random hex for invited team roles only."""
    from app.models import User

    kind = role_kind(role)
    if not kind:
        return None
    for _ in range(12):
        code = new_hex_code(kind)
        taken = await db.scalar(select(func.count()).select_from(User).where(User.hex_code == code))
        if not taken:
            return code
    return f"{_PREFIX[kind]}-{secrets.token_hex(_HEX_BYTES + 2).upper()}"


async def ensure_catalogue_salt(db, user) -> bool:
    """Give a Super Admin a catalogue salt if the desk does not have one yet."""
    if role_kind(getattr(user, "role", None)) != "super_admin":
        return False
    if re.fullmatch(r"[0-9A-F]{16}", (getattr(user, "catalogue_salt", None) or "").upper()):
        return False
    user.catalogue_salt = new_catalogue_salt()
    return True


async def ensure_full_user_hex(db, user) -> bool:
    """Assign a hex if missing, or replace legacy 8-digit IDs with 16-digit ones.

    Returns True when the row was updated. Existing bookmarks with short IDs will
    stop matching until the user opens desk via the new hex from /auth/me.
    """
    kind = role_kind(getattr(user, "role", None))
    if not kind or not getattr(user, "is_active", True):
        return False
    if hex_body_len(getattr(user, "hex_code", None)) >= _HEX_DIGITS:
        return False
    user.hex_code = await allocate_user_hex(db, user.role)
    return True
