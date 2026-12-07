"""An Anthropic pool that is entirely cooling down is a rate limit, not missing credentials.

2026-12-06: cron runs reported blocked_config "No Anthropic credentials found" while the only
pool entry sat in a 429 cooldown. The message must name the rate limit and the reset time, and
an empty or dead-only pool must keep the missing-credentials message.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from agent import credential_pool as cp
from agent import anthropic_credentials as ac
from hermes_cli import runtime_provider as rp
from hermes_cli.auth_constants import AuthError


class _Pool:
    def __init__(self, entries, has_available):
        self._entries = entries
        self._has_available = has_available

    def entries(self):
        return list(self._entries)

    def has_available(self, *, model=None):
        return self._has_available


@pytest.fixture
def no_token(monkeypatch):
    monkeypatch.setattr(ac, "resolve_anthropic_token", lambda *, model=None: None)


def _patch_pool(monkeypatch, entries, has_available, until_by_id):
    monkeypatch.setattr(cp, "load_pool", lambda provider: _Pool(entries, has_available))
    monkeypatch.setattr(cp, "_exhausted_until", lambda entry, **_kw: until_by_id.get(entry.id))


def test_fully_cooled_pool_raises_rate_limit_with_reset_time(monkeypatch, no_token):
    reset_at = time.time() + 4476
    entry = SimpleNamespace(id="anthropic-oauth-2")
    _patch_pool(monkeypatch, [entry], has_available=False, until_by_id={"anthropic-oauth-2": reset_at})

    with pytest.raises(AuthError) as exc:
        rp._anthropic_token_or_raise()

    msg = str(exc.value)
    assert "rate-limited until" in msg
    assert time.strftime("%Y-%m-%d %H:%M", time.localtime(reset_at)) in msg
    assert "No Anthropic credentials" not in msg


def test_empty_pool_keeps_missing_credentials_message(monkeypatch, no_token):
    _patch_pool(monkeypatch, [], has_available=False, until_by_id={})

    with pytest.raises(AuthError) as exc:
        rp._anthropic_token_or_raise()

    assert str(exc.value) == rp._NO_ANTHROPIC_CREDENTIALS_MSG


def test_dead_only_pool_without_reset_keeps_missing_credentials_message(monkeypatch, no_token):
    entry = SimpleNamespace(id="dead-entry")
    _patch_pool(monkeypatch, [entry], has_available=False, until_by_id={})

    with pytest.raises(AuthError) as exc:
        rp._anthropic_token_or_raise()

    assert str(exc.value) == rp._NO_ANTHROPIC_CREDENTIALS_MSG


def test_usable_token_is_returned_unchanged(monkeypatch):
    monkeypatch.setattr(ac, "resolve_anthropic_token", lambda *, model=None: "tok-abc")
    assert rp._anthropic_token_or_raise() == "tok-abc"
