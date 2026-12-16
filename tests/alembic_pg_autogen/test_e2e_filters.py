"""End-to-end tests for ``include_name`` and ``include_object`` on functions, triggers, and views."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from alembic.command import revision
from sqlalchemy import MetaData

from alembic_pg_autogen import FunctionInfo, TriggerInfo, ViewInfo
from alembic_pg_autogen.compare import _filter_names  # pyright: ignore[reportPrivateUsage]

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject


def _autogenerate(project: AlembicProject, **attrs: object) -> str:
    """Autogenerate the next revision with the reflected tables kept, and return its upgrade body."""
    cfg = project.config
    metadata = MetaData()
    with project.connect() as conn:
        metadata.reflect(bind=conn)
    cfg.attributes["target_metadata"] = metadata
    for key, value in attrs.items():
        cfg.attributes[key] = value
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyright: ignore[reportArgumentType]
    before = set(versions.glob("*.py"))
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None
    (created,) = set(versions.glob("*.py")) - before
    return created.read_text().split("def upgrade()")[1].split("def downgrade()")[0]


class _Recorder:
    """Record the calls of ``include_name`` and ``include_object``, and reject the names in ``rejected``."""

    def __init__(self, *rejected: str) -> None:
        self.rejected: tuple[str, ...] = rejected
        self.names: list[tuple[str | None, str, dict[str, str | None]]] = []
        self.objects: list[tuple[object, str | None, str, bool, object]] = []

    def include_name(self, name: str | None, type_: str, parent_names: dict[str, str | None]) -> bool:
        self.names.append((name, type_, dict(parent_names)))
        return name not in self.rejected

    def include_object(self, obj: object, name: str | None, type_: str, reflected: bool, compare_to: object) -> bool:
        self.objects.append((obj, name, type_, reflected, compare_to))
        return name not in self.rejected


@pytest.mark.integration
class TestIncludeName:
    def test_function_kept(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        for name in ("keep_me", "drop_me"):
            alembic_project.execute(f"CREATE FUNCTION {schema}.{name}() RETURNS int LANGUAGE sql AS 'SELECT 1'")
        recorder = _Recorder("keep_me")

        body = _autogenerate(alembic_project, pg_functions=[], include_name=recorder.include_name)

        assert f"DROP FUNCTION {schema}.drop_me" in body
        assert "keep_me" not in body
        assert ("keep_me", "function", {"schema_name": None}) in recorder.names

    def test_view_kept(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        for name in ("keep_me", "drop_me"):
            alembic_project.execute(f"CREATE VIEW {schema}.{name} AS SELECT 1 AS x")
        recorder = _Recorder("keep_me")

        body = _autogenerate(alembic_project, pg_views=[], include_name=recorder.include_name)

        assert f"DROP VIEW {schema}.drop_me" in body
        assert "keep_me" not in body
        assert ("keep_me", "view", {"schema_name": None}) in recorder.names

    def test_trigger_kept(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE TABLE {schema}.t (id int)")
        alembic_project.execute(
            f"CREATE FUNCTION {schema}.trg_fn() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RETURN NEW; END'"
        )
        for name in ("keep_me", "drop_me"):
            alembic_project.execute(
                f"CREATE TRIGGER {name} BEFORE INSERT ON {schema}.t FOR EACH ROW EXECUTE FUNCTION {schema}.trg_fn()"
            )
        recorder = _Recorder("keep_me")

        body = _autogenerate(alembic_project, pg_triggers=[], include_name=recorder.include_name)

        assert "DROP TRIGGER drop_me" in body
        assert "keep_me" not in body
        (parents,) = [parents for name, type_, parents in recorder.names if (name, type_) == ("keep_me", "trigger")]
        assert parents["schema_name"] is None
        assert parents["table_name"] == "t"


@pytest.mark.integration
class TestIncludeObject:
    def test_reflected_and_declared_objects(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        for name in ("f", "g"):
            alembic_project.execute(f"CREATE FUNCTION {schema}.{name}() RETURNS int LANGUAGE sql AS 'SELECT 1'")
        recorder = _Recorder()

        _ = _autogenerate(
            alembic_project,
            pg_functions=[f"CREATE FUNCTION {schema}.f() RETURNS int LANGUAGE sql AS 'SELECT 2'"],
            include_object=recorder.include_object,
        )

        calls = sorted((call for call in recorder.objects if call[2] == "function"), key=lambda call: str(call[1]))
        assert len(calls) == 2
        declared, reflected = calls
        assert isinstance(declared[0], FunctionInfo)
        assert declared[1:4] == ("f", "function", False)
        assert isinstance(declared[4], FunctionInfo)
        assert declared[4].name == "f"
        assert declared[4] != declared[0]
        assert isinstance(reflected[0], FunctionInfo)
        assert reflected[1:] == ("g", "function", True, None)

    def test_declared_function_rejected_warns(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        schema = alembic_project.schema
        recorder = _Recorder("skipped")

        with caplog.at_level(logging.WARNING, logger="alembic_pg_autogen.compare"):
            body = _autogenerate(
                alembic_project,
                pg_functions=[f"CREATE FUNCTION {schema}.skipped() RETURNS int LANGUAGE sql AS 'SELECT 1'"],
                include_object=recorder.include_object,
            )

        assert "skipped" not in body
        warnings = [r.getMessage() for r in caplog.records if "excludes it" in r.getMessage()]
        assert warnings == [
            f"pg_functions declares function {schema}.skipped(), but include_name or include_object excludes it. "
            "Autogenerate does not compare it."
        ]

    def test_unmanaged_types_call_no_filter(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE FUNCTION {schema}.f() RETURNS int LANGUAGE sql AS 'SELECT 1'")
        alembic_project.execute(f"CREATE VIEW {schema}.v AS SELECT 1 AS x")
        alembic_project.execute(f"CREATE TABLE {schema}.t (id int)")
        alembic_project.execute(
            f"CREATE FUNCTION {schema}.trg_fn() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RETURN NEW; END'"
        )
        alembic_project.execute(
            f"CREATE TRIGGER trg BEFORE INSERT ON {schema}.t FOR EACH ROW EXECUTE FUNCTION {schema}.trg_fn()"
        )
        recorder = _Recorder()

        _ = _autogenerate(
            alembic_project,
            pg_views=[],
            include_name=recorder.include_name,
            include_object=recorder.include_object,
        )

        assert {call[1] for call in recorder.names if call[1] in {"function", "trigger"}} == set()
        assert {call[2] for call in recorder.objects if call[2] in {"function", "trigger"}} == set()
        assert ("v", "view", {"schema_name": None}) in recorder.names


class TestFilterNames:
    def test_default_schema_is_none(self):
        assert _filter_names(ViewInfo("app", "v", ""), "app") == ("v", {"schema_name": None})

    def test_other_schema_by_name(self):
        assert _filter_names(FunctionInfo("other", "f", "", ""), "app") == ("f", {"schema_name": "other"})

    def test_trigger_has_table_name(self):
        info = TriggerInfo("app", "t", "trg", "")
        assert _filter_names(info, "app") == ("trg", {"schema_name": None, "table_name": "t"})
