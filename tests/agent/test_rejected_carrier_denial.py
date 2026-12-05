"""An owner-refused read of the optional rejected-carrier hint must not crash the turn."""
from types import SimpleNamespace

from agent.message_sanitization import rejected_reasoning_carriers


class _DenyingDB:
    def get_session_model_config_value(self, session_id, key, default=None):
        raise RuntimeError('permission_denied')


class _OtherDB:
    def get_session_model_config_value(self, session_id, key, default=None):
        raise RuntimeError('database is locked')


def _agent(db):
    return SimpleNamespace(session_id='s-1', provider='anthropic', base_url='https://api.anthropic.com',
                           model='claude-haiku-5-5', api_mode='anthropic_messages', _session_db=db)


def test_denied_hint_read_degrades_to_nothing_learned():
    assert rejected_reasoning_carriers(_agent(_DenyingDB())) == frozenset()


def test_other_read_errors_still_surface():
    try:
        rejected_reasoning_carriers(_agent(_OtherDB()))
    except RuntimeError as exc:
        assert 'database is locked' in str(exc)
    else:
        raise AssertionError('non-denial errors must not be swallowed')
