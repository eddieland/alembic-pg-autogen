"""End-to-end tests for declared names that PostgreSQL finds through the ``search_path``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from alembic.autogenerate import produce_migrations, render_python_code
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, text

import alembic_pg_autogen  # noqa: F401  # registers the plugin

if TYPE_CHECKING:
    from sqlalchemy import Connection
    from sqlalchemy.engine import Engine


def _upgrade_code(conn: Connection, **opts: object) -> str:
    metadata = MetaData()
    metadata.reflect(bind=conn, schema="path_second")
    context = MigrationContext.configure(
        conn,
        opts={
            "target_metadata": metadata,
            "autogenerate_plugins": ["alembic.autogenerate.*", "alembic_pg_autogen.*"],
            "include_schemas": True,
            "include_name": lambda name, type_, _parents: type_ != "schema" or name in {"path_first", "path_second"},
            **opts,
        },
    )
    upgrade_ops = produce_migrations(context, metadata).upgrade_ops
    assert upgrade_ops is not None
    return render_python_code(upgrade_ops)


@pytest.mark.integration
class TestTriggerTableInLaterSchema:
    @pytest.mark.parametrize("exists", [True, False], ids=["existing-trigger", "new-trigger"])
    def test_declared_trigger_is_found(self, pg_engine: Engine, exists: bool):
        trigger = "CREATE TRIGGER trg AFTER INSERT ON t FOR EACH ROW EXECUTE FUNCTION path_second.audit()"
        with pg_engine.connect() as conn:
            conn.execute(text("CREATE SCHEMA path_first"))
            conn.execute(text("CREATE SCHEMA path_second"))
            conn.execute(text("CREATE TABLE path_second.t (id int)"))
            conn.execute(
                text(
                    "CREATE FUNCTION path_second.audit() RETURNS trigger LANGUAGE plpgsql"
                    " AS $$ BEGIN RETURN NULL; END $$"
                )
            )
            conn.execute(text("SET LOCAL search_path TO path_first, path_second"))
            if exists:
                conn.execute(text(trigger))

            code = _upgrade_code(conn, pg_triggers=[trigger])

            assert "DROP TRIGGER" not in code
            assert ("CREATE TRIGGER trg AFTER INSERT ON path_second.t" in code) is not exists
