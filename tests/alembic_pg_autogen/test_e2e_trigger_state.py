"""End-to-end tests for the warning about a trigger that loses its ``DISABLE`` state."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest
from alembic.command import revision
from sqlalchemy import MetaData

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject


@pytest.mark.integration
class TestTriggerState:
    @pytest.mark.parametrize(
        ("state", "event", "warned"),
        [
            ("DISABLE", "UPDATE", True),
            ("ENABLE ALWAYS", "UPDATE", True),
            ("ENABLE REPLICA", "UPDATE", True),
            ("ENABLE", "UPDATE", False),
            ("DISABLE", "INSERT", False),
        ],
        ids=["disabled", "always", "replica", "enabled", "unchanged"],
    )
    def test_warning(
        self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture, state: str, event: str, warned: bool
    ):
        trigger = 'CREATE TRIGGER "My trg" AFTER {} ON t FOR EACH ROW EXECUTE FUNCTION audit()'
        alembic_project.execute("CREATE TABLE t (id int)")
        alembic_project.execute("CREATE FUNCTION audit() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN END $$")
        alembic_project.execute(trigger.format("INSERT"))
        alembic_project.execute(f'ALTER TABLE t {state} TRIGGER "My trg"')
        metadata = MetaData()
        with alembic_project.connect() as conn:
            metadata.reflect(bind=conn)
        cfg = alembic_project.config
        cfg.attributes.update(target_metadata=metadata, pg_triggers=[trigger.format(event)])

        with caplog.at_level(logging.WARNING, logger="alembic_pg_autogen"):
            revision(cfg, message="test", autogenerate=True)

        messages = [r.getMessage() for r in caplog.records if "has the state" in r.getMessage()]
        assert len(messages) == warned
        if warned:
            assert f"My trg on {alembic_project.schema}.t has the state {state}." in messages[0]
