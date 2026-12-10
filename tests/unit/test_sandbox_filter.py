"""Verify the generated seccomp BPF program with a reference interpreter (portable, no kernel)."""
import struct

import pytest

from app.jobs import sandbox

ALLOW, EPERM, KILL = sandbox.SECCOMP_RET_ALLOW, sandbox.SECCOMP_RET_EPERM, sandbox.SECCOMP_RET_KILL_PROCESS


def run(program: bytes, arch_value: int, number: int, arg0: int = 0) -> int:
    code = [struct.unpack_from("=HBBI", program, offset) for offset in range(0, len(program), 8)]
    data = {0: number, 4: arch_value, 16: arg0}
    accumulator, pc = 0, 0
    while True:
        op, jt, jf, k = code[pc]
        if op == 0x20:
            accumulator = data[k]
        elif op == 0x15:
            pc += jt if accumulator == k else jf
        elif op == 0x06:
            return k
        else:
            raise AssertionError(f"unexpected opcode {op:#x}")
        pc += 1


@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
def test_filter_policy(arch):
    program = sandbox.build_seccomp_program(arch)
    audit, numbers = sandbox.AUDIT_ARCH[arch], sandbox.SYSCALLS[arch]
    assert run(program, 0xDEADBEEF, 1) == KILL                      # foreign architecture
    assert run(program, audit, 9999) == ALLOW                        # ordinary syscall
    for name, number in numbers.items():
        if name in sandbox.SOCKET_CALLS:
            continue
        assert run(program, audit, number) == EPERM, name
    for name in sandbox.SOCKET_CALLS:
        assert run(program, audit, numbers[name], arg0=sandbox.AF_UNIX) == ALLOW
        for domain in (2, 10, 16, 17):                              # INET, INET6, NETLINK, PACKET
            assert run(program, audit, numbers[name], arg0=domain) == EPERM, (name, domain)


def test_program_is_bounded():
    assert len(sandbox.build_seccomp_program("x86_64")) // 8 < 4096


def test_sandbox_refuses_off_linux(monkeypatch):
    monkeypatch.setattr(sandbox.sys, "platform", "win32")
    ok, reason = sandbox.available()
    assert not ok and "Linux" in reason
    assert sandbox.reap_descendants() is False
