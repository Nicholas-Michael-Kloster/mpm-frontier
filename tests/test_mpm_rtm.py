"""Pillar 1 (mpm_rtm) unit & integration tests."""

from __future__ import annotations

from mpm_rtm import (
    ERR_FILE_LOCKED,
    ERR_FILE_NOT_OPEN,
    ERR_PASSWORD_DENIED,
    ERR_RECORD_LOCKED,
    FLAG_CLOCK_1S,
    MpmRtmKernel,
    OpenMode,
    PF_KEEP,
    PasswordLevel,
    ProcessState,
    RplMode,
)


def test_priority_scheduling_round_robin_and_idle() -> None:
    k = MpmRtmKernel(bank_count=6)
    assert k.running_pid == k.idle_pid

    p_low = int(k.create_process("LOWP", priority=200).value)
    p_hi1 = int(k.create_process("HIGH1", priority=50).value)
    p_hi2 = int(k.create_process("HIGH2", priority=50).value)

    assert k.dispatch() == p_hi1
    assert k.dispatch() == p_hi2
    assert k.dispatch() == p_hi1

    k.delay(p_hi1, 2)
    assert k.running_pid == p_hi2
    k.delay(p_hi2, 2)
    assert k.running_pid == p_low

    k.tick(2)
    assert k.get_process(p_hi1).state in (ProcessState.READY, ProcessState.RUNNING)
    assert k.running_pid in (p_hi1, p_hi2)


def test_abort_safe_mx_queue_auto_reclamation() -> None:
    k = MpmRtmKernel(bank_count=6)
    k.make_queue("MXres", msg_len=0, max_msgs=1, is_mx=True)
    p1 = int(k.create_process("OWNER", priority=40).value)
    p2 = int(k.create_process("WAIT_HI", priority=60).value)
    p3 = int(k.create_process("WAIT_LO", priority=90).value)

    assert k.read_queue(p1, "MXres").ok
    assert not k.read_queue(p3, "MXres").ok   # lower priority waiter queued first
    assert not k.read_queue(p2, "MXres").ok   # higher priority waiter queued second

    # Abort p1 (XDOS Fn 157): nucleus must hand MX token to higher-priority p2!
    abort_res = k.abort_process(p1, reason="crash")
    assert abort_res.ok
    qd = k.queues.open_queue("MXres")
    assert qd is not None and qd.owner_pid == p2
    assert not k.has_leaked_ownership()
    assert k.queues.mx_conservation_ok()

    assert k.write_queue(p2, "MXres").ok
    assert qd.owner_pid == p3
    assert k.write_queue(p3, "MXres").ok
    assert qd.owner_pid is None and qd.msg_count == 1


def test_circular_and_linked_queues_and_pf_keep() -> None:
    k = MpmRtmKernel(bank_count=6)
    q_circ = k.make_queue("QCIRC", msg_len=2, max_msgs=2).value
    q_link = k.make_queue("QLINK", msg_len=8, max_msgs=2).value
    assert q_circ.storage_kind == "CIRCULAR"
    assert q_link.storage_kind == "LINKED"

    p1 = int(k.create_process("SENDER", priority=100).value)
    assert k.write_queue(p1, "QCIRC", b"AB").ok
    assert k.read_queue(p1, "QCIRC").value == b"AB"
    assert not k.read_queue(p1, "QCIRC", conditional=True).ok

    # PF_KEEP processes cannot be aborted
    rsp = int(k.create_process("SYSRSP", priority=10, flags=PF_KEEP).value)
    assert not k.abort_process(rsp).ok
    assert not k.abort_process(k.idle_pid).ok


def test_rpl_serial_and_concurrent_kloster_gating() -> None:
    k = MpmRtmKernel(bank_count=6, tau=0.15, phi4_commit=0.65)
    p_ok = int(k.create_process("TRUSTED", priority=50, taint_level=0).value)
    p_bad = int(k.create_process("UNTRUST", priority=50, taint_level=1).value)

    k.register_rpl("RPLSER", RplMode.SERIAL, lambda pid, a: {"ok": True, "v": a["v"]})
    k.register_rpl("RPLCON", RplMode.CONCURRENT, lambda pid, a: {"ok": True, "v": a["v"] * 2})

    r1 = k.call_rpl(p_ok, "RPLSER", {"v": 7}, (0.90, 0.05, 0.05))
    assert r1.allowed and r1.output["v"] == 7

    r2 = k.call_rpl(p_ok, "RPLCON", {"v": 7}, (0.90, 0.05, 0.05))
    assert r2.allowed and r2.output["v"] == 14

    r_ambig = k.call_rpl(p_ok, "RPLSER", {"v": 1}, (0.35, 0.35, 0.30))
    assert not r_ambig.allowed and r_ambig.decision == "BLOCK_GATHER_MORE"

    r_taint = k.call_rpl(p_bad, "RPLSER", {"v": 1}, (0.96, 0.02, 0.02))
    assert not r_taint.allowed and r_taint.decision == "BLOCK_TAINT"


def test_mpm_ii_record_locking_passwords_and_memory_isolation() -> None:
    k = MpmRtmKernel(bank_count=6)
    p1 = int(k.create_process("USR1", priority=100).value)
    p2 = int(k.create_process("USR2", priority=100).value)

    k.locks.register_file("SEC.DAT", password="DRI82", password_level=PasswordLevel.WRITE)
    assert k.open_file(p1, "SEC.DAT", OpenMode.SHARED, password="WRONG").error_code == ERR_PASSWORD_DENIED
    assert k.open_file(p1, "SEC.DAT", OpenMode.SHARED, password="DRI82").ok
    assert k.open_file(p2, "SEC.DAT", OpenMode.SHARED, password="DRI82").ok

    # Locked mode blocked while shared is active
    assert k.open_file(p2, "SEC.DAT", OpenMode.LOCKED, password="DRI82").error_code == ERR_FILE_LOCKED

    # Record lock mutual exclusion
    assert k.lock_record(p1, "SEC.DAT", 10).ok
    assert k.lock_record(p2, "SEC.DAT", 10).error_code == ERR_RECORD_LOCKED
    assert k.test_and_write_record(p2, "SEC.DAT", 10, b"BAD").error_code == ERR_RECORD_LOCKED
    assert k.test_and_write_record(p1, "SEC.DAT", 10, b"GOOD_DATA").ok

    # Unopened file returns ERROR(15)
    assert k.lock_record(p1, "NEVER_OPEN.DAT", 0).error_code == ERR_FILE_NOT_OPEN

    # Abort p1 -> record 10 unlocked so p2 can acquire immediately
    assert k.abort_process(p1).ok
    assert k.lock_record(p2, "SEC.DAT", 10).ok
    assert k.memory.verify_isolation()
    assert not k.locks.has_conflicts()

    # Clock flag advances after 60 ticks
    k.flag_wait(p2, FLAG_CLOCK_1S)
    assert k.get_process(p2).state == ProcessState.FLAG_WAIT
    k.tick(60)
    assert k.sysdat.seconds_clock >= 1
    assert k.get_process(p2).state in (ProcessState.READY, ProcessState.RUNNING)
