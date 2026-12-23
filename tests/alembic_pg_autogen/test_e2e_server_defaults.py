"""End-to-end tests for the server default comparator."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import JSON, Column, Integer, MetaData, Table, Text, text

from alembic_pg_autogen import ServerDefaultInfo, canonicalize_server_defaults, inspect_server_defaults

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject


def _autogenerate(project: AlembicProject, metadata: MetaData, **attrs: object) -> str:
    """Autogenerate the next revision and return its upgrade body."""
    cfg = project.config
    cfg.attributes["target_metadata"] = metadata
    for key, value in attrs.items():
        cfg.attributes[key] = value
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyrefly: ignore[bad-argument-type]
    before = set(versions.glob("*.py"))
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None
    (created,) = set(versions.glob("*.py")) - before
    return created.read_text().split("def upgrade()")[1].split("def downgrade()")[0]


def _table(*columns: Column[Any]) -> MetaData:
    metadata = MetaData()
    Table("t", metadata, Column("id", Integer, primary_key=True, autoincrement=False), *columns)
    return metadata


def _defaults(project: AlembicProject) -> dict[str, str]:
    with project.connect() as conn:
        return {
            info.column_name: info.expression
            for info in inspect_server_defaults(conn, schemas=[project.schema], table_names=["t"])
        }


@pytest.mark.integration
@pytest.mark.parametrize("compare_server_default", [False, True])
class TestServerDefaults:
    def test_json_default_does_not_abort(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, data json DEFAULT '{}')")
        metadata = _table(Column("data", JSON, server_default=text("'{}'")))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "alter_column" not in body

    def test_nextval_does_not_advance_the_sequence(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE SEQUENCE s")
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, n int DEFAULT nextval('s'))")
        metadata = _table(Column("n", Integer, server_default=text("nextval('s')")))

        for _ in range(2):
            body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)
            assert "alter_column" not in body
            upgrade(alembic_project.config, "head")

        with alembic_project.connect() as conn:
            assert conn.execute(text("SELECT is_called FROM s")).scalar_one() is False

    def test_null_default_converges(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int)")
        metadata = _table(Column("x", Integer, server_default=text("NULL")))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "alter_column" not in body

    @pytest.mark.parametrize("default", [text("'50%'"), "50%", text("'a%%b'")])
    def test_percent_in_unchanged_default(
        self, alembic_project: AlembicProject, compare_server_default: bool, default: Any
    ):
        metadata = _table(Column("s", Text, server_default=default))
        with alembic_project.connect() as conn:
            metadata.create_all(conn)
            conn.commit()

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "alter_column" not in body

    def test_changed_default(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int DEFAULT 1, s text DEFAULT 'a')")
        metadata = _table(Column("x", Integer, server_default=text("2")), Column("s", Text, server_default="a"))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert body.count("op.alter_column") == 1
        assert "server_default=sa.text('2')" in body
        upgrade(alembic_project.config, "head")
        assert _defaults(alembic_project) == {"x": "2", "s": "'a'::text"}
        assert "alter_column" not in _autogenerate(alembic_project, metadata)
        downgrade(alembic_project.config, "base")
        assert _defaults(alembic_project) == {"x": "1", "s": "'a'::text"}

    def test_removed_default(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int DEFAULT 1)")
        metadata = _table(Column("x", Integer))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "server_default=None" in body
        upgrade(alembic_project.config, "head")
        assert _defaults(alembic_project) == {}

    def test_type_and_default_change(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int DEFAULT 0)")
        metadata = _table(Column("x", Text, server_default="a"))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "server_default='a'" in body
        upgrade(alembic_project.config, "head")
        assert _defaults(alembic_project) == {"x": "'a'::text"}
        assert "alter_column" not in _autogenerate(alembic_project, metadata)

    def test_type_change_with_the_same_default(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, s varchar(10) DEFAULT 'a')")
        metadata = _table(Column("s", Text, server_default="a"))

        _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)
        upgrade(alembic_project.config, "head")

        assert "alter_column" not in _autogenerate(alembic_project, metadata)

    def test_colon_in_a_string_default(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, s text DEFAULT 'a')")
        metadata = _table(Column("s", Text, server_default="a :b"))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "server_default='a :b'" in body
        upgrade(alembic_project.config, "head")
        assert _defaults(alembic_project) == {"s": "'a :b'::text"}
        assert "alter_column" not in _autogenerate(alembic_project, metadata)

    def test_rejected_default_is_emitted(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int DEFAULT 1)")
        metadata = _table(Column("x", Integer, server_default=text("no_such_function()")))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "server_default=sa.text('no_such_function()')" in body

    def test_serial_column_is_left_to_alembic(self, alembic_project: AlembicProject, compare_server_default: bool):
        alembic_project.execute("CREATE TABLE t (id serial PRIMARY KEY)")
        metadata = MetaData()
        Table("t", metadata, Column("id", Integer, primary_key=True))

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare_server_default)

        assert "alter_column" not in body


@pytest.mark.integration
class TestPluginControl:
    def test_plugin_can_be_turned_off(self, alembic_project: AlembicProject):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int DEFAULT 1)")
        metadata = _table(Column("x", Integer, server_default=text("2")))

        body = _autogenerate(
            alembic_project,
            metadata,
            autogenerate_plugins=[
                "alembic.autogenerate.*",
                "alembic_pg_autogen.*",
                "~alembic_pg_autogen.serverdefaults",
            ],
        )

        assert "alter_column" not in body

    def test_callable_compare_server_default_decides(self, alembic_project: AlembicProject):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, x int DEFAULT 1)")
        metadata = _table(Column("x", Integer, server_default=text("1")))
        calls: list[str] = []

        def compare(_ctx: object, _conn_col: object, metadata_col: Column[Any], *_rest: object) -> bool:
            calls.append(metadata_col.name)
            return True

        body = _autogenerate(alembic_project, metadata, compare_server_default=compare)

        assert "x" in calls
        assert "server_default=sa.text('1')" in body


@pytest.mark.integration
class TestCanonicalizeServerDefaults:
    def test_round_trip(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute("CREATE SEQUENCE s")
        alembic_project.execute("CREATE TABLE t (id int, data json, n int, x int)")

        with alembic_project.connect() as conn:
            result = canonicalize_server_defaults(
                conn,
                schema=schema,
                table_name="t",
                defaults={"data": "'{}'", "n": "nextval('s')", "x": "NULL", "id": "no_such_function()"},
            )
            stored = inspect_server_defaults(conn, schemas=[schema], table_names=["t"])

        assert result == {"data": "'{}'::json", "n": "nextval('s'::regclass)", "x": None}
        assert stored == []

    def test_new_type(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute("CREATE TABLE t (id int, x int DEFAULT 0)")

        with alembic_project.connect() as conn:
            result = canonicalize_server_defaults(
                conn, schema=schema, table_name="t", defaults={"x": "'a'"}, types={"x": "text"}
            )
            stored = inspect_server_defaults(conn, schemas=[schema], table_names=["t"])

        assert result == {"x": "'a'::text"}
        assert stored == [ServerDefaultInfo(schema, "t", "x", "0")]

    def test_inspect_server_defaults(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute("CREATE TABLE t (id int DEFAULT 1, g int GENERATED ALWAYS AS (id * 2) STORED)")

        with alembic_project.connect() as conn:
            assert list(inspect_server_defaults(conn, schemas=[schema])) == [ServerDefaultInfo(schema, "t", "id", "1")]
