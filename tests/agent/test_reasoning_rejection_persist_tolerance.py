"""A refused best-effort persist of a learned reasoning-field rejection must not crash the turn.

The in-memory route learning happens before the write, so an owner-refused write
(``permission_denied``) is logged once and the rejection still holds for this process.
Any other persist error still raises.
"""

import logging
from types import SimpleNamespace

import pytest

from agent.message_sanitization import record_reasoning_field_rejection, rejected_reasoning_carriers

BODY = "Extra inputs are not permitted, field: 'messages[1].reasoning_content'"
SENT = [{"role": "assistant", "content": "", "reasoning_content": "thought", "tool_calls": [{"id": "c1"}]}]


class _WriteDB:
    def __init__(self, exc):
        self.exc = exc
        self.writes = []

    def patch_session_model_config(self, session_id, patch):
        self.writes.append((session_id, patch))
        raise self.exc


def _agent(db):
    return SimpleNamespace(provider="openai", model="gpt-x", base_url="https://api.example.com/v1",
                           api_mode="chat_completions", session_id="s-1", _session_db=db,
                           _reasoning_rejecting_routes={})


def test_refused_persist_is_logged_once_and_keeps_the_in_memory_rejection(caplog):
    db = _WriteDB(RuntimeError("permission_denied"))
    agent = _agent(db)

    with caplog.at_level(logging.WARNING, logger="agent.message_sanitization"):
        new = record_reasoning_field_rejection(agent, BODY, SENT)

    assert new == frozenset({"reasoning_content"})
    assert len(db.writes) == 1
    assert rejected_reasoning_carriers(agent) == frozenset({"reasoning_content"})
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


def test_non_permission_persist_error_still_raises():
    agent = _agent(_WriteDB(RuntimeError("database is locked")))

    with pytest.raises(RuntimeError, match="database is locked"):
        record_reasoning_field_rejection(agent, BODY, SENT)
