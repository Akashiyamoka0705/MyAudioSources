"""Preflight for a dedicated future catalog directory; never exposes a network route.

The root is trusted deployment configuration, not a request parameter. Path checks
are defense in depth, not an OS sandbox. Deploy with private ACLs/ownership and no
untrusted writers. The module deliberately does not create or open a database.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

CATALOG_FILES = frozenset({"audius-catalog.sqlite3", "audius-catalog.sqlite3-wal",
                           "audius-catalog.sqlite3-shm", "audius-catalog.sqlite3-journal"})
ROOT_ENV = "MYAUDIOSOURCES_CATALOG_ROOT"
MODE_ENV = "MYAUDIOSOURCES_CATALOG_STORAGE_MODE"
MODES = frozenset({"ephemeral-cache", "persistent-volume", "local-replica"})


class StoragePreflightError(RuntimeError):
    """Safe error: does not include an absolute path or credential value."""


def _check_existing(path: Path, *, directory: bool) -> os.stat_result:
    try:
        info = path.lstat()
    except OSError as exc:
        raise StoragePreflightError("Storage path inaccessible or absent") from exc
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise StoragePreflightError("Symlink or reparse point rejected")
    if directory and not stat.S_ISDIR(info.st_mode):
        raise StoragePreflightError("Storage directory required")
    if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise StoragePreflightError("Expected a regular, non-hard-linked file")
    return info


def validate_root(root: Path) -> Path:
    # No expanduser(), resolve(), or automatic creation: never follow redirected paths.
    if not root.is_absolute() or root == Path(root.anchor) or ".." in root.parts:
        raise StoragePreflightError("Explicit dedicated absolute directory required")
    # Disallow Windows network shares/device paths; this is local storage only.
    if os.name == "nt" and not (len(root.drive) == 2 and root.drive[1] == ":"):
        raise StoragePreflightError("Local drive path required")
    for parent in reversed(root.parents):
        _check_existing(parent, directory=True)
    info = _check_existing(root, directory=True)
    if os.name == "posix":
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise StoragePreflightError("Catalog directory must be owner-only")
    return root


def catalog_path(root: Path, name: str) -> Path:
    if name not in CATALOG_FILES:
        raise StoragePreflightError("Unrecognized catalog filename")
    root = validate_root(root)
    path = root / name
    try:
        path.lstat()
    except FileNotFoundError:
        return path
    except OSError as exc:
        raise StoragePreflightError("Catalog file inaccessible") from exc
    info = _check_existing(path, directory=False)
    if os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077):
        raise StoragePreflightError("Existing catalog file must be owner-only")
    return path


def preflight(environ=None) -> dict:
    """Report configured intent, never assert that a cloud volume is durable."""
    env = os.environ if environ is None else environ
    mode = env.get(MODE_ENV, "")
    raw = env.get(ROOT_ENV, "")
    if mode not in MODES or not raw:
        raise StoragePreflightError("Explicit storage mode and root required")
    root = validate_root(Path(raw))
    for name in CATALOG_FILES:
        catalog_path(root, name)
    return {
        "status": "path_preflight_passed",
        "configured_mode": mode,
        "durability_verified": False,
        "windows_acl_verified": False if os.name == "nt" else None,
        "database_opened": False,
    }
