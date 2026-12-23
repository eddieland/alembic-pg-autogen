"""End-to-end tests for view and function changes that ``CREATE OR REPLACE`` cannot apply.

PostgreSQL rejects ``CREATE OR REPLACE VIEW`` when a column is removed, renamed, or retyped (SQLSTATE ``42P16``). It
rejects ``CREATE OR REPLACE FUNCTION`` when the return type or an input parameter name changes (SQLSTATE ``42P13``).
For these changes the migration drops the object and creates it again.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import MetaData, text
from sqlalchemy.exc import DBAPIError

from alembic_pg_autogen.canonicalize import canonicalize_details

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from sqlalchemy.engine import Engine

    from .alembic_helpers import AlembicProject


def _autogenerate(project: AlembicProject, **attrs: object) -> str:
    """Autogenerate the next revision with the reflected tables kept, and return its source."""
    cfg = project.config
    metadata = MetaData()
    with project.connect() as conn:
        metadata.reflect(bind=conn)
    cfg.attributes["target_metadata"] = metadata
    for key, value in attrs.items():
        cfg.attributes[key] = value
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyrefly: ignore[bad-argument-type]
    before = set(versions.glob("*.py"))
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None
    (created,) = set(versions.glob("*.py")) - before
    return created.read_text()


def _upgrade_body(content: str) -> str:
    return content.split("def upgrade()")[1].split("def downgrade()")[0]


def _downgrade_body(content: str) -> str:
    return content.split("def downgrade()")[1]


def _view_columns(project: AlembicProject, name: str) -> Sequence[tuple[str, str]]:
    with project.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT column_name, data_type FROM information_schema.columns"
                " WHERE table_schema = :schema AND table_name = :name ORDER BY ordinal_position"
            ),
            {"schema": project.schema, "name": name},
        )
        return [(row[0], row[1]) for row in rows]


def _function_result(project: AlembicProject, name: str) -> str:
    with project.connect() as conn:
        return conn.execute(
            text(
                "SELECT pg_get_function_result(p.oid) || ' ' || pg_get_function_identity_arguments(p.oid)"
                " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
                " WHERE n.nspname = :schema AND p.proname = :name"
            ),
            {"schema": project.schema, "name": name},
        ).scalar_one()


def _trigger_events(project: AlembicProject) -> Sequence[tuple[str, str]]:
    with project.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT trigger_name, event_manipulation FROM information_schema.triggers"
                " WHERE event_object_schema = :schema AND event_object_table = 'v'"
            ),
            {"schema": project.schema},
        )
        return [(row[0], row[1]) for row in rows]


def _reject_triggers(_object: object, _name: str, type_: str, _reflected: bool, _compare_to: object) -> bool:
    return type_ != "trigger"


@pytest.fixture
def reader(pg_engine: Engine) -> Generator[str]:
    """Create a committed role, and remove its privileges and the role afterwards."""
    role = f"reader_{uuid.uuid4().hex[:10]}"
    with pg_engine.connect() as conn:
        conn.execute(text(f"CREATE ROLE {role}"))
        conn.commit()
    yield role
    with pg_engine.connect() as conn:
        conn.execute(text(f"DROP OWNED BY {role}"))
        conn.execute(text(f"DROP ROLE {role}"))
        conn.commit()


@pytest.mark.integration
class TestRecreateView:
    @pytest.mark.parametrize(
        ("query", "columns"),
        [
            ("SELECT a FROM t", [("a", "integer")]),
            ("SELECT a AS c, b FROM t", [("c", "integer"), ("b", "integer")]),
            ("SELECT a::bigint AS a, b FROM t", [("a", "bigint"), ("b", "integer")]),
        ],
        ids=["column-removed", "column-renamed", "column-retyped"],
    )
    def test_drop_and_create(self, alembic_project: AlembicProject, query: str, columns: Sequence[tuple[str, str]]):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t")
        old_columns = _view_columns(alembic_project, "v")
        pg_views = [f"CREATE VIEW {schema}.v AS {query.replace(' t', f' {schema}.t')}"]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        assert _view_columns(alembic_project, "v") == old_columns
        body = _upgrade_body(content)
        assert "# CREATE OR REPLACE VIEW cannot make this change" in body
        assert body.index("op.execute('DROP VIEW") < body.index("op.execute('CREATE OR REPLACE VIEW")
        assert "CASCADE" not in body
        downgrade_body = _downgrade_body(content)
        assert downgrade_body.index("op.execute('DROP VIEW") < downgrade_body.index(
            "op.execute('CREATE OR REPLACE VIEW"
        )

        cfg = alembic_project.config
        upgrade(cfg, "head")
        assert _view_columns(alembic_project, "v") == columns
        assert "op.execute" not in _autogenerate(alembic_project, pg_views=pg_views)

        downgrade(cfg, "base")
        assert _view_columns(alembic_project, "v") == old_columns

    def test_trailing_column_is_replaced(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a FROM {schema}.t")

        content = _autogenerate(alembic_project, pg_views=[f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t"])

        body = _upgrade_body(content)
        assert body.count("CREATE OR REPLACE VIEW") == 1
        assert "DROP VIEW" not in body

    def test_other_error_raises(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t")

        with pytest.raises(DBAPIError, match="missing_column"):
            _ = _autogenerate(alembic_project, pg_views=[f"CREATE VIEW {schema}.v AS SELECT missing_column FROM t"])

    def test_declared_grant_comes_after_create(self, alembic_project: AlembicProject, reader: str):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t")
        alembic_project.execute(f"GRANT SELECT ON {schema}.v TO {reader}")
        attrs = {
            "pg_views": [f"CREATE VIEW {schema}.v AS SELECT a FROM {schema}.t"],
            "pg_grants": [f"GRANT SELECT ON {schema}.v TO {reader}"],
        }

        content = _autogenerate(alembic_project, **attrs)

        body = _upgrade_body(content)
        grant = f"GRANT SELECT ON TABLE {schema}.v TO {reader}"
        assert (
            body.index("op.execute('DROP VIEW") < body.index("op.execute('CREATE OR REPLACE VIEW") < body.index(grant)
        )
        assert "op.execute('REVOKE" not in body
        cfg = alembic_project.config
        upgrade(cfg, "head")
        privilege = text(f"SELECT has_table_privilege('{reader}', '{schema}.v', 'SELECT')")
        with alembic_project.connect() as conn:
            assert conn.execute(privilege).scalar_one()
        assert "op.execute" not in _autogenerate(alembic_project, **attrs)

        downgrade(cfg, "base")
        assert _view_columns(alembic_project, "v") == [("a", "integer"), ("b", "integer")]
        with alembic_project.connect() as conn:
            assert conn.execute(privilege).scalar_one()

    @pytest.mark.parametrize("changed", [False, True], ids=["same-trigger", "changed-trigger"])
    def test_trigger_on_the_view_is_created_again(self, alembic_project: AlembicProject, changed: bool):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t")
        alembic_project.execute(
            f"CREATE FUNCTION {schema}.ins() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$"
        )
        trigger = f"CREATE TRIGGER tr INSTEAD OF INSERT ON {schema}.v FOR EACH ROW EXECUTE FUNCTION {schema}.ins()"
        alembic_project.execute(trigger)
        new_trigger = trigger.replace("INSERT", "UPDATE") if changed else trigger
        attrs = {"pg_views": [f"CREATE VIEW {schema}.v AS SELECT a FROM {schema}.t"], "pg_triggers": [new_trigger]}

        content = _autogenerate(alembic_project, **attrs)

        body = _upgrade_body(content)
        assert body.index("DROP TRIGGER") < body.index("op.execute('DROP VIEW") < body.index("CREATE TRIGGER")
        cfg = alembic_project.config
        upgrade(cfg, "head")
        assert _trigger_events(alembic_project) == [("tr", "UPDATE" if changed else "INSERT")]
        assert "op.execute" not in _autogenerate(alembic_project, **attrs)

        downgrade(cfg, "base")
        assert _trigger_events(alembic_project) == [("tr", "INSERT")]

    @pytest.mark.parametrize("filtered", [False, True], ids=["not-declared", "rejected-by-filter"])
    def test_unmanaged_trigger_on_the_view_is_created_again(self, alembic_project: AlembicProject, filtered: bool):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t")
        alembic_project.execute(
            f"CREATE FUNCTION {schema}.ins() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$"
        )
        alembic_project.execute(
            f"CREATE TRIGGER tr INSTEAD OF INSERT ON {schema}.v FOR EACH ROW EXECUTE FUNCTION {schema}.ins()"
        )
        attrs: dict[str, object] = {"pg_views": [f"CREATE VIEW {schema}.v AS SELECT a FROM {schema}.t"]}
        if filtered:
            attrs.update(pg_triggers=(), include_object=_reject_triggers)
        cfg = alembic_project.config

        _autogenerate(alembic_project, **attrs)
        upgrade(cfg, "head")

        assert _view_columns(alembic_project, "v") == [("a", "integer")]
        assert _trigger_events(alembic_project) == [("tr", "INSERT")]
        assert "op.execute" not in _autogenerate(alembic_project, **attrs)

        downgrade(cfg, "base")

        assert _trigger_events(alembic_project) == [("tr", "INSERT")]


@pytest.mark.integration
class TestRecreateFunction:
    @pytest.mark.parametrize(
        ("old", "new", "result"),
        [
            (
                "f() RETURNS integer LANGUAGE sql AS $$ SELECT 1 $$",
                "f() RETURNS bigint LANGUAGE sql AS $$ SELECT 1::bigint $$",
                "bigint ",
            ),
            (
                "f(x integer) RETURNS integer LANGUAGE sql AS $$ SELECT x $$",
                "f(y integer) RETURNS integer LANGUAGE sql AS $$ SELECT y $$",
                "integer y integer",
            ),
        ],
        ids=["return-type", "parameter-name"],
    )
    def test_drop_and_create(self, alembic_project: AlembicProject, old: str, new: str, result: str):
        """A new return type keeps the identity, so the drop gets a comment. A new parameter name is a new identity."""
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE FUNCTION {schema}.{old}")
        old_result = _function_result(alembic_project, "f")
        pg_functions = [f"CREATE FUNCTION {schema}.{new}"]

        content = _autogenerate(alembic_project, pg_functions=pg_functions)

        assert _function_result(alembic_project, "f") == old_result
        body = _upgrade_body(content)
        assert body.index("op.execute('DROP FUNCTION") < body.index("op.execute('CREATE OR REPLACE FUNCTION")

        cfg = alembic_project.config
        upgrade(cfg, "head")
        assert ("# CREATE OR REPLACE FUNCTION cannot make this change" in body) == (
            old.split(")")[0] == new.split(")")[0]
        )
        assert _function_result(alembic_project, "f") == result
        assert "op.execute" not in _autogenerate(alembic_project, pg_functions=pg_functions)

        downgrade(cfg, "base")
        assert _function_result(alembic_project, "f") == old_result

    def test_body_change_is_replaced(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE FUNCTION {schema}.f() RETURNS integer LANGUAGE sql AS $$ SELECT 1 $$")

        content = _autogenerate(
            alembic_project,
            pg_functions=[f"CREATE FUNCTION {schema}.f() RETURNS integer LANGUAGE sql AS $$ SELECT 2 $$"],
        )

        body = _upgrade_body(content)
        assert body.count("CREATE OR REPLACE FUNCTION") == 1
        assert "DROP FUNCTION" not in body


@pytest.mark.integration
class TestCanonicalizeRecreated:
    def test_lists_only_recreated_objects(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (a int, b int)")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT a, b FROM {schema}.t")
        alembic_project.execute(f"CREATE VIEW {schema}.w AS SELECT a FROM {schema}.t")
        alembic_project.execute(f"CREATE FUNCTION {schema}.f() RETURNS integer LANGUAGE sql AS $$ SELECT 1 $$")

        with alembic_project.connect() as conn:
            state, recreated, _ = canonicalize_details(
                conn,
                function_ddl=[f"CREATE FUNCTION {schema}.f() RETURNS bigint LANGUAGE sql AS $$ SELECT 1::bigint $$"],
                view_ddl=[
                    f"CREATE VIEW {schema}.v AS SELECT a FROM {schema}.t",
                    f"CREATE VIEW {schema}.w AS SELECT a, b FROM {schema}.t",
                ],
                schemas=[schema],
            )

        assert recreated == {(schema, "v"), (schema, "f", "")}
        assert re.search(r"\bb\b", next(v.definition for v in state.views if v.name == "w"))
        assert [c for c, _ in _view_columns(alembic_project, "v")] == ["a", "b"]
