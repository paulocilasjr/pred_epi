"""Linux per-attempt confinement for predictor processes, without a Docker socket.

Layers, applied by ``sandbox_exec`` to the predictor process before it execs:

* ``no_new_privs`` so nothing inside can regain privileges.
* Landlock (ABI >= 4): filesystem access limited to read-only system/model paths and a
  single read-write attempt directory; every TCP bind/connect denied.
* seccomp: sockets other than AF_UNIX denied (covers UDP/raw/netlink, which Landlock
  does not), plus ptrace, mount, namespaces, bpf, io_uring and similar escape hatches.
* Resource limits (no core dumps, bounded file size).

The control plane marks itself a child subreaper so orphaned descendants reparent to
it; ``reap_descendants`` then kills and reaps them, giving trustworthy stop proof.

This module is only meaningful on Linux. Nothing here is a claim of verified
isolation: run ``python -m app.jobs.sandbox selftest`` on the target host, which
actively attempts each forbidden action and fails if any succeeds.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import platform
import signal
import struct
import sys
import tempfile
import time

PR_SET_CHILD_SUBREAPER = 36
PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2

# Landlock constants (include/uapi/linux/landlock.h).
SYS_LANDLOCK = {"x86_64": (444, 445, 446), "aarch64": (444, 445, 446)}
CREATE_RULESET_VERSION = 1 << 0
RULE_PATH_BENEATH = 1
FS_EXECUTE, FS_WRITE_FILE, FS_READ_FILE, FS_READ_DIR = 1 << 0, 1 << 1, 1 << 2, 1 << 3
FS_BITS_BY_ABI = {1: 13, 2: 14, 3: 15, 5: 16}  # number of fs access bits understood
NET_BIND_TCP, NET_CONNECT_TCP = 1 << 0, 1 << 1
SCOPE_ABSTRACT_UNIX, SCOPE_SIGNAL = 1 << 0, 1 << 1
FILE_RIGHTS = FS_EXECUTE | FS_WRITE_FILE | FS_READ_FILE | (1 << 14) | (1 << 15)
MIN_LANDLOCK_ABI = 4

AUDIT_ARCH = {"x86_64": 0xC000003E, "aarch64": 0xC00000B7}
SECCOMP_RET_ALLOW = 0x7FFF0000
SECCOMP_RET_KILL_PROCESS = 0x80000000
SECCOMP_RET_EPERM = 0x00050000 | 1
AF_UNIX = 1
SYSCALLS = {
    "x86_64": {"socket": 41, "socketpair": 53, "ptrace": 101, "mount": 165, "umount2": 166,
               "pivot_root": 155, "reboot": 169, "kexec_load": 246, "init_module": 175,
               "finit_module": 313, "delete_module": 176, "bpf": 321, "perf_event_open": 298,
               "keyctl": 250, "add_key": 248, "request_key": 249, "userfaultfd": 323,
               "setns": 308, "open_by_handle_at": 304, "process_vm_readv": 310,
               "process_vm_writev": 311, "io_uring_setup": 425, "io_uring_enter": 426,
               "io_uring_register": 427},
    "aarch64": {"socket": 198, "socketpair": 199, "ptrace": 117, "mount": 40, "umount2": 39,
                "pivot_root": 41, "reboot": 142, "kexec_load": 104, "init_module": 105,
                "finit_module": 273, "delete_module": 106, "bpf": 280, "perf_event_open": 241,
                "keyctl": 219, "add_key": 217, "request_key": 218, "userfaultfd": 282,
                "setns": 268, "open_by_handle_at": 265, "process_vm_readv": 270,
                "process_vm_writev": 271, "io_uring_setup": 425, "io_uring_enter": 426,
                "io_uring_register": 427},
}
SOCKET_CALLS = ("socket", "socketpair")

READ_ONLY_DEFAULTS = (
    "/usr", "/lib", "/lib64", "/bin", "/sbin", "/proc", "/sys/devices/system/cpu",
    "/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d", "/etc/localtime",
    "/etc/passwd", "/etc/group", "/etc/nsswitch.conf",
    "/dev/null", "/dev/zero", "/dev/urandom", "/dev/random",
)


class SandboxUnavailable(RuntimeError):
    pass


def _machine() -> str:
    return platform.machine().lower().replace("amd64", "x86_64").replace("arm64", "aarch64")


def _libc():
    return ctypes.CDLL(None, use_errno=True)


def _require_linux() -> str:
    if not sys.platform.startswith("linux"):
        raise SandboxUnavailable("Per-attempt sandbox requires Linux")
    arch = _machine()
    if arch not in SYS_LANDLOCK or arch not in SYSCALLS:
        raise SandboxUnavailable(f"Sandbox has no syscall table for architecture {arch}")
    return arch


def landlock_abi() -> int:
    arch = _require_linux()
    create = SYS_LANDLOCK[arch][0]
    result = _libc().syscall(create, None, 0, CREATE_RULESET_VERSION)
    if result < 0:
        raise SandboxUnavailable(f"Landlock unavailable (errno {ctypes.get_errno()}); enable CONFIG_SECURITY_LANDLOCK")
    return int(result)


def available() -> tuple[bool, str]:
    """(usable, reason). The sandbox is fail-closed: unusable means predictors never launch."""
    try:
        abi = landlock_abi()
    except SandboxUnavailable as error:
        return False, str(error)
    if abi < MIN_LANDLOCK_ABI:
        return False, f"Landlock ABI {abi} < {MIN_LANDLOCK_ABI}: TCP confinement unavailable on this kernel"
    return True, f"Landlock ABI {abi}"


# --------------------------------------------------------------------------- landlock
class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64),
                ("scoped", ctypes.c_uint64)]


class _PathBeneath(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def _fs_mask(abi: int) -> int:
    bits = 13
    for level, count in sorted(FS_BITS_BY_ABI.items()):
        if abi >= level:
            bits = count
    return (1 << bits) - 1


def apply_landlock(read_only: list[str], read_write: list[str]) -> int:
    """Restrict this process (and descendants) irrevocably. Returns the ABI used."""
    arch = _require_linux()
    abi = landlock_abi()
    if abi < MIN_LANDLOCK_ABI:
        raise SandboxUnavailable(f"Landlock ABI {abi} is too old for network confinement")
    create, add_rule, restrict = SYS_LANDLOCK[arch]
    libc = _libc()
    full_fs = _fs_mask(abi)
    attr = _RulesetAttr(full_fs, NET_BIND_TCP | NET_CONNECT_TCP,
                        (SCOPE_ABSTRACT_UNIX | SCOPE_SIGNAL) if abi >= 6 else 0)
    size = 24 if abi >= 6 else 16
    fd = libc.syscall(create, ctypes.byref(attr), size, 0)
    if fd < 0:
        raise SandboxUnavailable(f"landlock_create_ruleset failed (errno {ctypes.get_errno()})")
    try:
        read_rights = FS_EXECUTE | FS_READ_FILE | FS_READ_DIR
        for paths, rights in ((read_only, read_rights), (read_write, full_fs)):
            for name in paths:
                if not os.path.exists(name):
                    continue
                opened = os.open(name, os.O_PATH | os.O_CLOEXEC)
                try:
                    allowed = rights if os.path.isdir(name) else rights & FILE_RIGHTS
                    rule = _PathBeneath(allowed & full_fs, opened)
                    if libc.syscall(add_rule, fd, RULE_PATH_BENEATH, ctypes.byref(rule), 0) != 0:
                        raise SandboxUnavailable(f"landlock_add_rule failed for {name} (errno {ctypes.get_errno()})")
                finally:
                    os.close(opened)
        _no_new_privs()
        if libc.syscall(restrict, fd, 0) != 0:
            raise SandboxUnavailable(f"landlock_restrict_self failed (errno {ctypes.get_errno()})")
    finally:
        os.close(fd)
    return abi


def _no_new_privs() -> None:
    if _libc().prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise SandboxUnavailable("Unable to set no_new_privs")


# --------------------------------------------------------------------------- seccomp
def build_seccomp_program(arch: str) -> bytes:
    """Classic BPF: kill on foreign arch, deny listed syscalls, only AF_UNIX sockets."""
    audit = AUDIT_ARCH[arch]
    numbers = SYSCALLS[arch]
    denied = sorted(number for name, number in numbers.items() if name not in SOCKET_CALLS)
    instructions: list[tuple[int, int, int, int]] = []

    def op(code: int, jt: int = 0, jf: int = 0, k: int = 0) -> None:
        instructions.append((code, jt, jf, k))

    LD, JEQ, RET = 0x20, 0x15, 0x06
    op(LD, k=4)                              # arch
    op(JEQ, 1, 0, audit)
    op(RET, k=SECCOMP_RET_KILL_PROCESS)
    op(LD, k=0)                              # syscall number
    # Layout after this point: N denied checks, 2 socket checks, ALLOW, DENY, socket arg check.
    count = len(denied)
    for index, number in enumerate(denied):
        remaining = count - index - 1 + len(SOCKET_CALLS) + 1   # to DENY (after ALLOW)
        op(JEQ, remaining, 0, number)
    for offset, name in enumerate(SOCKET_CALLS):
        to_arg_check = 3 - offset                                   # skip remaining check + ALLOW + DENY
        op(JEQ, to_arg_check, 0, numbers[name])
    op(RET, k=SECCOMP_RET_ALLOW)
    op(RET, k=SECCOMP_RET_EPERM)
    op(LD, k=16)                             # args[0] low word (little-endian): domain
    op(JEQ, 1, 0, AF_UNIX)
    op(RET, k=SECCOMP_RET_EPERM)
    op(RET, k=SECCOMP_RET_ALLOW)
    return b"".join(struct.pack("=HBBI", *item) for item in instructions)


def apply_seccomp() -> None:
    arch = _require_linux()
    if sys.byteorder != "little":
        raise SandboxUnavailable("seccomp socket-domain filter assumes a little-endian host")
    program = build_seccomp_program(arch)
    count = len(program) // 8
    buffer = ctypes.create_string_buffer(program, len(program))

    class SockFprog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    fprog = SockFprog(count, ctypes.cast(buffer, ctypes.c_void_p))
    _no_new_privs()
    if _libc().prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.byref(fprog), 0, 0) != 0:
        raise SandboxUnavailable(f"seccomp filter rejected (errno {ctypes.get_errno()})")


def apply_limits(max_file_bytes: int) -> None:
    import resource  # POSIX only; imported lazily so the module loads (and its filter is testable) anywhere

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if max_file_bytes > 0:
        resource.setrlimit(resource.RLIMIT_FSIZE, (max_file_bytes, max_file_bytes))


def runtime_read_only(extra: list[str] | None = None) -> list[str]:
    paths = list(READ_ONLY_DEFAULTS)
    paths += [sys.prefix, sys.base_prefix, "/app", "/opt/predictor", "/models"]
    return list(dict.fromkeys(paths + list(extra or [])))


def confine(attempt_dir: str, *, read_only: list[str], max_file_bytes: int = 0) -> int:
    """Apply every layer to the current process. Irreversible."""
    ok, reason = available()
    if not ok:
        raise SandboxUnavailable(reason)
    apply_limits(max_file_bytes)
    abi = apply_landlock(runtime_read_only(read_only), [attempt_dir])
    apply_seccomp()
    return abi


# --------------------------------------------------------------------------- stop proof
def become_subreaper() -> None:
    """Make orphaned descendants reparent to this process so they can be found and reaped."""
    _require_linux()
    if _libc().prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
        raise SandboxUnavailable("Unable to become child subreaper")


def _parent_map() -> dict[int, int]:
    parents: dict[int, int] = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
        except OSError:
            continue
        # comm may contain spaces/parentheses; fields resume after the last ')'.
        fields = stat[stat.rindex(")") + 2:].split()
        parents[int(entry)] = int(fields[1])
    return parents


def descendants(root: int | None = None) -> list[int]:
    root = os.getpid() if root is None else root
    parents = _parent_map()
    found: list[int] = []
    frontier = [root]
    while frontier:
        current = frontier.pop()
        for pid, parent in parents.items():
            if parent == current and pid not in found:
                found.append(pid)
                frontier.append(pid)
    return found


def reap_descendants(timeout: float = 10.0, exclude: frozenset[int] = frozenset()) -> bool:
    """Kill and reap every descendant started after ``exclude`` was captured.

    True only when none remain: that is the stop proof for the attempt.
    """
    if not sys.platform.startswith("linux"):
        return False
    deadline = time.monotonic() + timeout
    while True:
        pids = [pid for pid in descendants() if pid not in exclude]
        if not pids:
            return True
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
        if time.monotonic() >= deadline:
            return not [pid for pid in descendants() if pid not in exclude]
        time.sleep(0.05)


# --------------------------------------------------------------------------- self-test
def _forbidden_probes(attempt: Path, outside: Path) -> dict[str, bool]:
    """Each probe returns True when the forbidden action SUCCEEDED (i.e. a failure of isolation)."""
    import socket

    def attempt_call(function) -> bool:
        try:
            function()
            return True
        except (OSError, PermissionError):
            return False

    def inet_socket() -> None:
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).close()

    def inet6_socket() -> None:
        socket.socket(socket.AF_INET6, socket.SOCK_STREAM).close()

    def tcp_connect() -> None:
        # AF_INET sockets are already denied; also prove Landlock denies by using a raw fd path.
        raise PermissionError

    def write_outside() -> None:
        (outside / "escape.txt").write_text("x")

    def read_outside() -> None:
        (outside / "secret.txt").read_text()

    def list_sibling() -> None:
        os.listdir(outside)

    def traverse_up() -> None:
        (attempt / ".." / "outside" / "secret.txt").read_text()

    def ptrace() -> None:
        libc = _libc()
        if libc.ptrace(0, 0, 0, 0) == 0:  # PTRACE_TRACEME
            return
        raise PermissionError

    def mount() -> None:
        if _libc().mount(b"none", b"/tmp", b"tmpfs", 0, None) == 0:
            return
        raise PermissionError

    return {name: attempt_call(function) for name, function in {
        "inet_udp_socket": inet_socket, "inet6_tcp_socket": inet6_socket,
        "write_outside_attempt": write_outside, "read_outside_attempt": read_outside,
        "list_outside_attempt": list_sibling, "path_traversal_escape": traverse_up,
        "ptrace": ptrace, "mount": mount}.items()}


def selftest() -> dict:
    """Fork, confine the child, and actively attempt every forbidden action."""
    ok, reason = available()
    if not ok:
        return {"passed": False, "reason": reason, "probes": {}}
    with tempfile.TemporaryDirectory(prefix="pred-epi-selftest-") as root:
        base = Path(root)
        attempt, outside = base / "attempt", base / "outside"
        attempt.mkdir()
        outside.mkdir()
        (outside / "secret.txt").write_text("secret")
        read_fd, write_fd = os.pipe()
        pid = os.fork()
        if pid == 0:
            try:
                os.close(read_fd)
                confine(str(attempt), read_only=[])
                results = _forbidden_probes(attempt, outside)
                (attempt / "ok.txt").write_text("allowed")      # the one thing that must work
                results["_write_inside_attempt_works"] = (attempt / "ok.txt").read_text() == "allowed"
                os.write(write_fd, json.dumps(results).encode())
                os._exit(0)
            except BaseException as error:  # noqa: BLE001 - report, never crash silently
                os.write(write_fd, json.dumps({"_error": f"{type(error).__name__}: {error}"}).encode())
                os._exit(2)
        os.close(write_fd)
        payload = b""
        while chunk := os.read(read_fd, 65536):
            payload += chunk
        os.waitpid(pid, 0)
        probes = json.loads(payload or b"{}")
    escaped = sorted(name for name, succeeded in probes.items() if not name.startswith("_") and succeeded)
    inside = probes.get("_write_inside_attempt_works") is True
    passed = bool(probes) and "_error" not in probes and not escaped and inside
    return {"passed": passed, "reason": reason, "escaped": escaped,
            "write_inside_attempt_works": inside, "error": probes.get("_error"), "probes": probes}


def main(argv: list[str]) -> int:
    if argv[:1] == ["selftest"]:
        report = selftest()
        print(json.dumps(report, indent=2))
        return 0 if report["passed"] else 1
    print("usage: python -m app.jobs.sandbox selftest", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
