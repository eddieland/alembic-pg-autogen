"""End-to-end tests for the comparison of generated column expressions."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import Column, Computed, Integer, MetaData, Table, Text, text

from alembic_pg_autogen import inspect_generated_columns

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from .alembic_helpers import AlembicProject

_LOGGER: Final = "alembic_pg_autogen.compare_generated_columns"


def _autogenerate(project: AlembicProject, metadata: MetaData, **attrs: object) -> tuple[str, str]:
    """Autogenerate the next revision and return its upgrade and downgrade bodies."""
    cfg = project.config
    cfg.attributes["target_metadata"] = metadata
    for key, value in attrs.items():
        cfg.attributes[key] = value
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyrefly: ignore[bad-argument-type]
    before = set(versions.glob("*.py"))
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None
    (created,) = set(versions.glob("*.py")) - before
    upgrade_body, downgrade_body = created.read_text().split("def upgrade()")[1].split("def downgrade()")
    return upgrade_body, downgrade_body


def _table(*columns: Column[Any]) -> MetaData:
    metadata = MetaData()
    Table("t", metadata, Column("id", Integer, primary_key=True, autoincrement=False), *columns)
    return metadata


def _expressions(project: AlembicProject) -> dict[str, str]:
    with project.connect() as conn:
        return {
            info.column_name: info.expression
            for info in inspect_generated_columns(conn, schemas=[project.schema], table_names=["t"])
        }


def _major_version(engine: Engine) -> int:
    with engine.connect() as conn:
        version = conn.dialect.server_version_info
    assert version is not None
    return int(version[0])


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == _LOGGER and r.levelno == logging.WARNING]


@pytest.mark.integration
@pytest.mark.parametrize("compare_server_default", [False, True])
class TestUnchangedExpression:
    def test_cast_in_catalog_gives_no_operation(
        self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture, compare_server_default: bool
    ):
        alembic_project.execute(
            "CREATE TABLE t (id int PRIMARY KEY, a int, b text GENERATED ALWAYS AS (a::text || 'x') STORED)"
        )
        metadata = _table(Column("a", Integer), Column("b", Text, Computed("a::text || 'x'")))
        caplog.set_level(logging.WARNING)

        upgrade_body, _ = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "SET EXPRESSION" not in upgrade_body
        assert "alter_column" not in upgrade_body
        assert not any("cannot be modified" in r.getMessage() for r in caplog.records)
        assert not _warnings(caplog)

    def test_percent_gives_no_operation(
        self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture, compare_server_default: bool
    ):
        alembic_project.execute(
            "CREATE TABLE t (id int PRIMARY KEY, a int, b text GENERATED ALWAYS AS (a::text || '%') STORED, "
            "c int GENERATED ALWAYS AS (a % 2) STORED)"
        )
        metadata = _table(
            Column("a", Integer), Column("b", Text, Computed("a::text || '%'")), Column("c", Integer, Computed("a % 2"))
        )

        upgrade_body, _ = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "SET EXPRESSION" not in upgrade_body
        assert not _warnings(caplog)

    def test_other_spelling_gives_no_operation(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int, b int GENERATED ALWAYS AS (a * 2) STORED)")
        metadata = _table(Column("a", Integer), Column("b", Integer, Computed("(A)*2")))

        upgrade_body, _ = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "SET EXPRESSION" not in upgrade_body


@pytest.mark.integration
class TestChangedExpression:
    def test_set_expression(self, alembic_project: AlembicProject, pg_engine: Engine, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int, b int GENERATED ALWAYS AS (a * 2) STORED)")
        alembic_project.execute("INSERT INTO t (id, a) VALUES (1, 5)")
        metadata = _table(Column("a", Integer), Column("b", Integer, Computed("a * 3")))
        caplog.set_level(logging.WARNING)

        upgrade_body, downgrade_body = _autogenerate(alembic_project, metadata)

        if _major_version(pg_engine) < 17:
            assert "SET EXPRESSION" not in upgrade_body
            assert any("has no SET EXPRESSION" in m for m in _warnings(caplog))
            return
        assert "ALTER TABLE t ALTER COLUMN b SET EXPRESSION AS (a * 3)" in upgrade_body
        assert "SET EXPRESSION AS ((a * 2))" in downgrade_body
        assert any("Changes the generation expression of column t.b." in r.getMessage() for r in caplog.records)
        assert "WARNING: Changes the generation expression of column t.b." in upgrade_body

        upgrade(alembic_project.config, "head")
        assert _expressions(alembic_project) == {"b": "(a * 3)"}
        with alembic_project.connect() as conn:
            assert conn.execute(text("SELECT b FROM t")).scalar_one() == 15
        downgrade(alembic_project.config, "base")
        assert _expressions(alembic_project) == {"b": "(a * 2)"}

    def test_backslash_before_a_colon_converges(self, alembic_project: AlembicProject, pg_engine: Engine):
        if _major_version(pg_engine) < 17:
            pytest.skip("SET EXPRESSION needs PostgreSQL 17")
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a text, b text GENERATED ALWAYS AS (a) STORED)")
        metadata = _table(Column("a", Text), Column("b", Text, Computed(text(r"a || 'C\\:'"))))

        upgrade_body, _ = _autogenerate(alembic_project, metadata)
        assert "SET EXPRESSION" in upgrade_body
        upgrade(alembic_project.config, "head")

        assert _expressions(alembic_project) == {"b": r"(a || 'C\:'::text)"}
        assert "SET EXPRESSION" not in _autogenerate(alembic_project, metadata)[0]

    def test_converges_after_upgrade(self, alembic_project: AlembicProject, pg_engine: Engine):
        if _major_version(pg_engine) < 17:
            pytest.skip("SET EXPRESSION needs PostgreSQL 17")
        alembic_project.execute(
            "CREATE TABLE t (id int PRIMARY KEY, a int, b text GENERATED ALWAYS AS (a::text) STORED)"
        )
        metadata = _table(Column("a", Integer), Column("b", Text, Computed("a::text || ':' || 'y'")))

        _autogenerate(alembic_project, metadata)
        upgrade(alembic_project.config, "head")
        upgrade_body, _ = _autogenerate(alembic_project, metadata)

        assert "SET EXPRESSION" not in upgrade_body

    def test_virtual_column(self, alembic_project: AlembicProject, pg_engine: Engine, caplog: pytest.LogCaptureFixture):
        if _major_version(pg_engine) < 18:
            pytest.skip("virtual generated columns need PostgreSQL 18")
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int, b int GENERATED ALWAYS AS (a * 2) VIRTUAL)")
        metadata = _table(Column("a", Integer), Column("b", Integer, Computed("a * 3", persisted=False)))
        caplog.set_level(logging.WARNING)

        upgrade_body, _ = _autogenerate(alembic_project, metadata)

        assert "SET EXPRESSION AS (a * 3)" in upgrade_body
        assert "WARNING" not in upgrade_body

        upgrade(alembic_project.config, "head")
        assert _expressions(alembic_project) == {"b": "(a * 3)"}


@pytest.mark.integration
class TestNotInPlace:
    def test_column_becomes_generated(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int, b int)")
        metadata = _table(Column("a", Integer), Column("b", Integer, Computed("a * 2")))
        caplog.set_level(logging.WARNING)

        upgrade_body, _ = _autogenerate(alembic_project, metadata)

        assert "SET EXPRESSION" not in upgrade_body
        assert any("Column t.b becomes generated." in m for m in _warnings(caplog))

    def test_column_stops_being_generated(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int, b int GENERATED ALWAYS AS (a * 2) STORED)")
        metadata = _table(Column("a", Integer), Column("b", Integer))
        caplog.set_level(logging.WARNING)

        upgrade_body, _ = _autogenerate(alembic_project, metadata)

        assert "SET EXPRESSION" not in upgrade_body
        assert any("Column t.b stops being generated." in m for m in _warnings(caplog))


@pytest.mark.integration
class TestPluginControl:
    def test_plugin_can_be_turned_off(self, alembic_project: AlembicProject):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int, b int GENERATED ALWAYS AS (a * 2) STORED)")
        metadata = _table(Column("a", Integer), Column("b", Integer, Computed("a * 3")))

        upgrade_body, _ = _autogenerate(
            alembic_project,
            metadata,
            autogenerate_plugins=["alembic.autogenerate.*", "alembic_pg_autogen.*", "~alembic_pg_autogen.generated"],
        )

        assert "SET EXPRESSION" not in upgrade_body


@pytest.mark.integration
class TestInspect:
    def test_inspect_generated_columns(self, alembic_project: AlembicProject):
        alembic_project.execute(
            "CREATE TABLE t (id int PRIMARY KEY, a int DEFAULT 1, b int GENERATED ALWAYS AS (a + 1) STORED)"
        )
        with alembic_project.connect() as conn:
            infos = inspect_generated_columns(conn, schemas=[alembic_project.schema])

        assert [(i.table_name, i.column_name, i.expression, i.stored) for i in infos] == [("t", "b", "(a + 1)", True)]
