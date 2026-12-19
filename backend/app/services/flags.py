"""Platform-admin switches. Missing keys stay on so existing salons keep working."""

from __future__ import annotations

DEFAULT_FLAGS = {
    "homeService": True,
    "wallet": True,
    "loyalty": True,
    "membership": True,
    "packages": True,
}


def resolve_flags(stored: dict | None) -> dict[str, bool]:
    raw = stored or {}
    return {key: bool(raw.get(key, default)) for key, default in DEFAULT_FLAGS.items()}
