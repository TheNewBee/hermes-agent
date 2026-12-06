"""A Linux wall-clock step must not refuse a live managed worker's own persists (2026-12-06).

psutil's Linux ``create_time()`` adds ``/proc/stat`` btime, re-read on every call, and btime moves
whenever the wall clock is stepped (WSL2 time sync: every ~35 s). The worker sends the birth it
read at start; the owner re-reads it on every ``worker.persist`` (``gateway.session_worker._claim``),
so one step refused every later append/persist/lease release as ``permission_denied``.
"""
import os
import subprocess
import sys
from types import SimpleNamespace

import psutil
import pytest

from hermes_state import SessionDB


@pytest.mark.platforms("linux")
@pytest.mark.parametrize('step', [1.0, -1.0, 9.0])
def test_worker_claim_survives_a_linux_clock_step(tmp_path, monkeypatch, step):
    from gateway.session_worker import _claim
    from hermes_cli.process_identity import _process_create_time, process_birth
    db = SessionDB(tmp_path / 'state.db')
    process = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        authority = SimpleNamespace(profile_id='p', db=db)
        connection = SimpleNamespace(authority=authority,
                                     actor=SimpleNamespace(profile_id='p', capabilities={'worker:adopt'}, subject='w'))
        scope = {'profile_id': 'p', 'session_id': 'owned', 'execution_id': 'admission-worker:x', 'generation': 1,
                 'pid': process.pid, 'birth': process_birth(psutil.Process(process.pid)), 'secret': 's' * 32}
        ledger = _process_create_time(process.pid)
        claim = _claim(connection, None, scope)
        real = psutil._pslinux.boot_time()
        monkeypatch.setattr(psutil._pslinux, 'boot_time', lambda: real + step)
        assert psutil.Process(process.pid).create_time() != scope['birth']  # the step is real
        assert _claim(connection, None, scope) == claim  # same worker, same claim
        # A foreign process (another pid/birth) is still refused.
        with pytest.raises(Exception, match='permission_denied'):
            _claim(connection, None, scope | {'birth': scope['birth'] + 1})
        # The spawn ledger keeps its wall-clock create_time contract (update_lock compares it).
        assert ledger == pytest.approx(psutil.Process(process.pid).create_time() - step)
    finally:
        process.stdin.close()
        process.wait(timeout=5)
        db.close()
