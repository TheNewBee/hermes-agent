"""Owner-side persist refusals name the failed check in the log; the wire error is unchanged."""
import logging
import os
from types import SimpleNamespace

import pytest

from gateway import session_worker as sw
from hermes_state_runtime import RuntimeStoreError


def _connection(capabilities):
    authority = SimpleNamespace(profile_id="p1", db=None)
    actor = SimpleNamespace(profile_id="p1", capabilities=capabilities, subject="s")
    return SimpleNamespace(authority=authority, actor=actor)


def test_deny_returns_unchanged_permission_denied_and_names_check(caplog):
    caplog.set_level(logging.WARNING, logger=sw.logger.name)
    err = sw._deny("claim:capabilities", pid=123)
    assert isinstance(err, RuntimeStoreError)
    assert str(err) == "permission_denied"
    assert any("check=claim:capabilities" in r.getMessage() for r in caplog.records)


def test_claim_without_capabilities_is_refused_with_named_check(caplog):
    caplog.set_level(logging.WARNING, logger=sw.logger.name)
    params = {"profile_id": "p1", "pid": os.getpid() + 1, "birth": 1.0, "secret": "x" * 16}
    with pytest.raises(RuntimeStoreError) as exc:
        sw._claim(_connection(frozenset()), None, params)
    assert str(exc.value) == "permission_denied"
    assert any("check=claim:capabilities" in r.getMessage() for r in caplog.records)


def test_claim_profile_mismatch_is_still_profile_mismatch():
    params = {"profile_id": "other", "pid": 1, "birth": 1.0, "secret": "x" * 16}
    with pytest.raises(RuntimeStoreError) as exc:
        sw._claim(_connection(frozenset({"worker:adopt"})), None, params)
    assert str(exc.value) == "profile_mismatch"

