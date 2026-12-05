"""A worker must always be able to read its own assigned session through owner RPC verbs.

Regression: the owner's authorize() allowed only the assigned session's lineage and
compression chain, so a self-targeted compression.* operation could be refused with
permission_denied, and the worker then re-raised that stored failure at close.
"""
import pytest

import run_agent  # noqa: F401  (real-home guard: import at collection, not inside a test body)
from agent.runtime_session_store import RuntimeSessionStore
from hermes_state import SessionDB
from hermes_state_runtime import begin_runtime_epoch, mutate_worker_execution, register_worker_execution

_HISTORY = dict(include_ancestors=False, include_inactive=False, repair_alternation=False,
                include_row_ids=False, include_compacted=False)


def _store(db, tmp_path, session_id):
    epoch = begin_runtime_epoch(db, instance_id='fixture')
    scope = dict(epoch=epoch, execution_id='worker', session_id=session_id, generation=0)
    register_worker_execution(db, **scope, kind='compute', adoption_secret='secret')
    store = RuntimeSessionStore(lambda method, **p: mutate_worker_execution(db, **p), scope, tmp_path / 'outbox')
    return store, scope


@pytest.mark.parametrize('operation,payload', [
    ('compression.lineage', {'target': 'solo'}),
    ('compression.context', {'target': 'solo'}),
    ('compression.history', dict(target='solo', **_HISTORY)),
])
def test_worker_can_read_its_own_fresh_session(tmp_path, operation, payload):
    db = SessionDB(tmp_path / 'state.db')
    try:
        db.create_session('solo', 'cli', system_prompt='prefix')
        store, scope = _store(db, tmp_path, 'solo')
        try:
            mutate_worker_execution(db, **scope, sequence=store.journal['next_sequence'],
                                    operation=operation, payload=payload)
        finally:
            store.close()
    finally:
        db.close()


def test_foreign_read_denial_keeps_code_and_logs_ids(tmp_path, caplog):
    import logging
    db = SessionDB(tmp_path / 'state.db')
    try:
        db.create_session('solo', 'cli')
        db.create_session('foreign', 'cli')
        store, scope = _store(db, tmp_path, 'solo')
        try:
            with caplog.at_level(logging.WARNING):
                with pytest.raises(Exception, match='permission_denied'):
                    mutate_worker_execution(db, **scope, sequence=store.journal['next_sequence'],
                                            operation='compression.context', payload={'target': 'foreign'})
            assert 'assigned=solo' in caplog.text and 'target=foreign' in caplog.text
        finally:
            store.close()
    finally:
        db.close()


def test_worker_can_read_its_own_compression_child(tmp_path):
    db = SessionDB(tmp_path / 'state.db')
    try:
        db.create_session('root', 'cli', system_prompt='root prefix')
        db.end_session('root', 'compression')
        db.create_session('tip', 'cli', parent_session_id='root', system_prompt='root prefix')
        store, scope = _store(db, tmp_path, 'tip')
        try:
            mutate_worker_execution(db, **scope, sequence=store.journal['next_sequence'],
                                    operation='compression.history', payload=dict(target='tip', **_HISTORY))
        finally:
            store.close()
    finally:
        db.close()


def test_worker_can_read_its_own_resume_target_past_a_non_compression_child(tmp_path):
    # Regression: after a lease wait the turn reloads from resolve_resume_session_id(assigned), which
    # walks parent_session_id past the compression tip to the node holding the newest messages. The
    # owner allow-list (lineage + compression chain) did not cover that node, so the worker's own
    # read was refused with permission_denied.
    db = SessionDB(tmp_path / 'state.db')
    try:
        db.create_session('root', 'cli', system_prompt='root prefix')
        db.append_message('root', role='user', content='first')
        db.end_session('root', 'compression')
        db.create_session('tip', 'cli', parent_session_id='root', system_prompt='root prefix')
        db.create_session('deep', 'cli', parent_session_id='tip', system_prompt='root prefix')
        db.append_message('deep', role='user', content='newer turn')
        resume = db.resolve_resume_session_id('root')
        assert resume == 'deep'
        store, scope = _store(db, tmp_path, 'root')
        try:
            mutate_worker_execution(db, **scope, sequence=store.journal['next_sequence'],
                                    operation='compression.history', payload=dict(target=resume, **_HISTORY))
        finally:
            store.close()
    finally:
        db.close()
