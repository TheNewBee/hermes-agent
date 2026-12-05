"""A denied worker read must refuse that read only, never wedge the whole worker store."""
import pytest

from agent.runtime_session_store import RuntimeSessionStore
from hermes_state import SessionDB
from hermes_state_runtime import begin_runtime_epoch, mutate_worker_execution, register_worker_execution


def test_denied_read_refuses_only_that_read(tmp_path):
    db = SessionDB(tmp_path / 'state.db')
    try:
        db.create_session('tip', 'cli', system_prompt='own prefix')
        db.create_session('foreign', 'cli', system_prompt='foreign secret')
        epoch = begin_runtime_epoch(db, instance_id='fixture')
        scope = dict(epoch=epoch, execution_id='worker', session_id='tip', generation=0)
        register_worker_execution(db, **scope, kind='compute', adoption_secret='secret')
        store = RuntimeSessionStore(lambda method, **p: mutate_worker_execution(db, **p), scope,
                                    tmp_path / 'outbox')
        try:
            # Foreign target: the owner's lineage check refuses this one read.
            with pytest.raises(Exception, match='permission_denied'):
                store.get_messages_as_conversation('foreign')
            # The refused read leaves no pending receipt and no latched store failure.
            assert store.journal['pending'] == []
            assert store.failure is None
            # The next legitimate read on the worker's own session still succeeds.
            assert store.get_session('tip')['system_prompt'] == 'own prefix'
            assert store.get_messages_as_conversation('tip') == []
        finally:
            store.close()
    finally:
        db.close()


def test_startup_replay_refusal_still_latches(tmp_path):
    """A refused replayed entry may already be stored, so replay must never withdraw it."""
    db = SessionDB(tmp_path / 'state.db')
    try:
        db.create_session('tip', 'cli', system_prompt='own prefix')
        db.create_session('foreign', 'cli', system_prompt='foreign secret')
        epoch = begin_runtime_epoch(db, instance_id='fixture')
        scope = dict(epoch=epoch, execution_id='worker', session_id='tip', generation=0)
        register_worker_execution(db, **scope, kind='compute', adoption_secret='secret')
        store = RuntimeSessionStore(lambda method, **p: mutate_worker_execution(db, **p), scope,
                                    tmp_path / 'outbox')
        try:
            seq = store.journal['next_sequence']
            store.journal = dict(store.journal, next_sequence=seq + 1, pending=[
                {'sequence': seq, 'operation': 'compression.history', 'payload': {'target': 'foreign', 'include_ancestors': False, 'include_inactive': False, 'repair_alternation': False, 'include_row_ids': False, 'include_compacted': False}}])
            with pytest.raises(Exception, match='permission_denied'):
                store.retry_pending()
            assert store.failure == 'permission_denied'
            assert len(store.journal['pending']) == 1
        finally:
            store.failure = None
            store.journal = dict(store.journal, pending=[])
            store.close()
    finally:
        db.close()
