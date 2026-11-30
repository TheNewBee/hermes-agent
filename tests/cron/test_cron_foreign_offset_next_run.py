"""A cron next_run_at written under a foreign UTC offset must not drop occurrences.

On WSL a process started while Windows sat in another zone (UTC+8) inherits that zone, so a cron
worker wrote ``2026-12-01T00:20:00+08:00`` for ``20 */4 * * *`` — the same absolute instant as the
intended 08:20 America/Los_Angeles occurrence. The gateway (still in PT) saw the offset mismatch at
the due instant and re-anchored to 12:20 WITHOUT firing. Values that are NOT the intended instant
(``21:35+08`` = 05:35 PT next day for ``35 21 * * *``) must be corrected before the intended
occurrence passes, not at the wrong instant after it.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

_PT = ZoneInfo("America/Los_Angeles")


@pytest.fixture
def pt_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr("cron.jobs.get_timezone", lambda: _PT)
    return tmp_path


def _at(monkeypatch, iso: str) -> None:
    now = datetime.fromisoformat(iso).astimezone(_PT)
    monkeypatch.setattr("cron.jobs._hermes_now", lambda: now)


def _job(expr: str, next_run_at: str) -> str:
    from cron.jobs import create_job, load_jobs, save_jobs

    job = create_job(prompt="x", schedule="every 5m", name="t")
    jobs = load_jobs()
    for j in jobs:
        if j["id"] == job["id"]:
            j["schedule"] = {"kind": "cron", "expr": expr}
            j["next_run_at"] = next_run_at
    save_jobs(jobs)
    return job["id"]


def _due_ids():
    from cron.jobs import get_due_jobs

    return [j["id"] for j in get_due_jobs()]


def test_due_instant_under_foreign_offset_fires(pt_home, monkeypatch):
    _at(monkeypatch, "2026-11-30T08:20:46-08:00")
    jid = _job("20 */4 * * *", "2026-12-01T00:20:00+08:00")
    assert jid in _due_ids()


def test_wrong_foreign_instant_is_corrected_before_intended_occurrence(pt_home, monkeypatch):
    from cron.jobs import get_job

    _at(monkeypatch, "2026-11-30T09:05:00-08:00")
    jid = _job("35 21 * * *", "2026-12-01T21:35:00+08:00")
    assert jid not in _due_ids()
    assert get_job(jid)["next_run_at"] == "2026-11-30T21:35:00-08:00"


def test_legal_but_later_foreign_instant_is_pulled_back(pt_home, monkeypatch):
    from cron.jobs import get_job

    _at(monkeypatch, "2026-11-30T07:01:00-08:00")
    # Computed in UTC+8 at 23:01+08: 09:00+08 next day = 17:00 PT, skipping 09:00 PT.
    jid = _job("0 9,17 * * *", "2026-12-01T09:00:00+08:00")
    assert jid not in _due_ids()
    assert get_job(jid)["next_run_at"] == "2026-11-30T09:00:00-08:00"


def test_correct_foreign_instant_is_left_alone_until_due(pt_home, monkeypatch):
    from cron.jobs import get_job

    _at(monkeypatch, "2026-11-30T07:40:00-08:00")
    jid = _job("20 */4 * * *", "2026-12-01T00:20:00+08:00")
    assert jid not in _due_ids()
    assert get_job(jid)["next_run_at"] == "2026-12-01T00:20:00+08:00"
