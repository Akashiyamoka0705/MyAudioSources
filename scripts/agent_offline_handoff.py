"""Manual Linux-only offline health handoff. No credentials or network I/O."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import grp
import json
import os
import pwd
import secrets
import stat

from addon_server.agent_identity import AgentIdentityError, MAX_BODY, validated_health_report
from addon_server.agent_relay import APPROVED_VERSION

AGENT = "myaudiosources"
RELAY = "myaudiosources-relay"
STATE = "/srv/myaudiosources/state"
SPOOL = "/run/myaudiosources-handoff/spool"
STATUS = "agent_status.json"
REPORT = "health.json"


class HandoffError(ValueError):
    """Fixed, non-sensitive failure reason."""


def _directory_flags():
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _check_dir(fd, uid, gid=None, mode=None):
    info = os.fstat(fd)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != uid
            or (gid is not None and info.st_gid != gid)
            or (mode is not None and stat.S_IMODE(info.st_mode) != mode)
            or info.st_mode & 0o022):
        raise HandoffError("unsafe_directory")


@contextmanager
def _fixed_directory(path, uid, gid, mode):
    """Walk fixed absolute components using directory FDs, never symlinks."""
    fd = os.open("/", _directory_flags())
    try:
        _check_dir(fd, 0)
        parts = path.strip("/").split("/")
        for i, part in enumerate(parts):
            child = os.open(part, _directory_flags(), dir_fd=fd)
            os.close(fd)
            fd = child
            if i < len(parts) - 1:
                _check_dir(fd, 0)
            else:
                _check_dir(fd, uid, gid, mode)
        yield fd
    finally:
        os.close(fd)


def _file_check(info, uid, gid, mode):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or (info.st_uid, info.st_gid) != (uid, gid)
            or stat.S_IMODE(info.st_mode) != mode):
        raise HandoffError("unsafe_file")


def _read(fd, name, uid, gid, mode):
    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=fd)
    with os.fdopen(handle, "rb") as stream:
        before = os.fstat(stream.fileno())
        _file_check(before, uid, gid, mode)
        if not 0 < before.st_size <= MAX_BODY:
            raise HandoffError("invalid_size")
        raw = stream.read(MAX_BODY + 1)
        after = os.fstat(stream.fileno())
        _file_check(after, uid, gid, mode)
        if (len(raw) != before.st_size or len(raw) > MAX_BODY
                or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ctime_ns != after.st_ctime_ns):
            raise HandoffError("file_changed")
        return raw


def _project(raw, now):
    try:
        _, report = validated_health_report(raw, now=now)
    except AgentIdentityError as exc:
        reason = "stale_report" if str(exc) == "report_time_out_of_bounds" else "invalid_report"
        raise HandoffError(reason) from None
    if report["agent_version"] != APPROVED_VERSION:
        raise HandoffError("unapproved_version")
    return json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"


def _publish(fd, raw, uid, gid):
    """Write complete projection atomically. Caller is the sole intended writer."""
    try:
        existing = os.stat(REPORT, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        _file_check(existing, uid, gid, 0o640)
    name = ".health-" + secrets.token_hex(16)
    handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fchmod(stream.fileno(), 0o640)
            _file_check(os.fstat(stream.fileno()), uid, gid, 0o640)
            os.fsync(stream.fileno())
        os.replace(name, REPORT, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(name, dir_fd=fd)
        except FileNotFoundError:
            pass


def export_health(state_fd, spool_fd, *, agent_uid, agent_gid, relay_gid, now):
    """FD-based offline primitive; no paths supplied by reports."""
    _check_dir(state_fd, agent_uid, agent_gid, 0o750)
    _check_dir(spool_fd, agent_uid, relay_gid, 0o2750)
    raw = _read(state_fd, STATUS, agent_uid, agent_gid, 0o600)
    projected = _project(raw, now)
    _publish(spool_fd, projected, agent_uid, relay_gid)


def read_handoff(spool_fd, *, agent_uid, relay_gid, now):
    _check_dir(spool_fd, agent_uid, relay_gid, 0o2750)
    raw = _read(spool_fd, REPORT, agent_uid, relay_gid, 0o640)
    if _project(raw, now) != raw:
        raise HandoffError("noncanonical_handoff")
    return raw


def _identities(role):
    agent, relay = pwd.getpwnam(AGENT), pwd.getpwnam(RELAY)
    if (min(agent.pw_uid, agent.pw_gid, relay.pw_uid, relay.pw_gid) <= 0
            or agent.pw_uid == relay.pw_uid or agent.pw_gid == relay.pw_gid
            or grp.getgrnam(AGENT).gr_gid != agent.pw_gid
            or grp.getgrnam(RELAY).gr_gid != relay.pw_gid):
        raise HandoffError("unsafe_accounts")
    expected = agent if role == "export" else relay
    if (os.geteuid(), os.getegid()) != (expected.pw_uid, expected.pw_gid) or (
            set(os.getgroups()) - {expected.pw_gid}):
        raise HandoffError("unexpected_identity")
    return agent, relay


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("export", "check"))
    args = parser.parse_args(argv)
    try:
        agent, relay = _identities(args.role)
        now = datetime.now(timezone.utc)
        with _fixed_directory(SPOOL, agent.pw_uid, relay.pw_gid, 0o2750) as spool:
            if args.role == "export":
                with _fixed_directory(STATE, agent.pw_uid, agent.pw_gid, 0o750) as state:
                    export_health(state, spool, agent_uid=agent.pw_uid, agent_gid=agent.pw_gid,
                                  relay_gid=relay.pw_gid, now=now)
            else:
                read_handoff(spool, agent_uid=agent.pw_uid, relay_gid=relay.pw_gid, now=now)
        print("handoff_exported" if args.role == "export" else "handoff_validated")
        return 0
    except HandoffError as exc:
        print(str(exc))
    except (OSError, KeyError, NotImplementedError):
        print("handoff_unavailable")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
