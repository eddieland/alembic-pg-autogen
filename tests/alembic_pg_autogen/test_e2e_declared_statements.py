"""End-to-end tests for strings with several statements, and for procedures."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import MetaData, text

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject

FUNCTIONS: Final = """
CREATE FUNCTION first() RETURNS int LANGUAGE sql AS $$ SELECT 1 $$;
CREATE FUNCTION second() RETURNS int LANGUAGE sql AS $$ SELECT 2 $$;
"""

VIEWS: Final = """
CREATE VIEW first AS SELECT 1 AS a;
CREATE VIEW second AS SELECT 2 AS a;
"""

TRIGGER_SETUP: Final = """
CREATE TABLE t (id int);
CREATE FUNCTION notify_change() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NULL; END $$;
"""

TRIGGERS: Final = """
CREATE TRIGGER first AFTER INSERT ON t FOR EACH ROW EXECUTE FUNCTION notify_change();
CREATE TRIGGER second AFTER UPDATE ON t FOR EACH ROW EXECUTE FUNCTION notify_change();
"""

PROCEDURE: Final = "CREATE PROCEDURE purge() LANGUAGE sql AS $$ SELECT {} $$"


def _autogenerate(project: AlembicProject, **attrs: object) -> str:
    cfg = project.config
    metadata = MetaData()
    with project.connect() as conn:
        metadata.reflect(bind=conn)
    cfg.attributes.update({"target_metadata": metadata, **attrs})
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None and not isinstance(script, list)
    return Path(script.path).read_text()


def _names(project: AlembicProject, query: str) -> list[str]:
    with project.connect() as conn:
        return list(conn.execute(text(query)).scalars())


def _procedure_source(project: AlembicProject) -> str | None:
    with project.connect() as conn:
        return conn.scalar(
            text("SELECT prosrc FROM pg_proc WHERE pronamespace = current_schema()::regnamespace AND prokind = 'p'")
        )


CASES: Final = [
    pytest.param(
        "pg_functions",
        "",
        FUNCTIONS,
        "SELECT proname FROM pg_proc WHERE pronamespace = current_schema()::regnamespace AND proname != 'notify_change' ORDER BY 1",
        id="functions",
    ),
    pytest.param(
        "pg_views",
        "",
        VIEWS,
        "SELECT viewname FROM pg_views WHERE schemaname = current_schema() ORDER BY 1",
        id="views",
    ),
    pytest.param(
        "pg_triggers",
        TRIGGER_SETUP,
        TRIGGERS,
        "SELECT tgname FROM pg_trigger WHERE tgrelid = 't'::regclass ORDER BY 1",
        id="triggers",
    ),
]


@pytest.mark.integration
class TestStatementsInOneString:
    @pytest.mark.parametrize(("setting", "setup", "ddl", "query"), CASES)
    def test_existing_objects_are_not_dropped(
        self, alembic_project: AlembicProject, setting: str, setup: str, ddl: str, query: str
    ):
        alembic_project.execute(setup + ddl)

        content = _autogenerate(alembic_project, **{setting: [ddl]})

        assert "op.execute" not in content
        assert _names(alembic_project, query) == ["first", "second"]

    @pytest.mark.parametrize(("setting", "setup", "ddl", "query"), CASES)
    def test_each_missing_object_is_created(
        self, alembic_project: AlembicProject, setting: str, setup: str, ddl: str, query: str
    ):
        if setup:
            alembic_project.execute(setup)

        _autogenerate(alembic_project, **{setting: [ddl]})
        upgrade(alembic_project.config, "head")

        assert _names(alembic_project, query) == ["first", "second"]
        assert "op.execute" not in _autogenerate(alembic_project, **{setting: [ddl]})

        upgrade(alembic_project.config, "head")
        downgrade(alembic_project.config, "base")

        assert _names(alembic_project, query) == []


@pytest.mark.integration
class TestProcedure:
    def test_create_replace_and_drop(self, alembic_project: AlembicProject):
        _autogenerate(alembic_project, pg_functions=[PROCEDURE.format(1)])
        upgrade(alembic_project.config, "head")

        assert _procedure_source(alembic_project) == " SELECT 1 "

        content = _autogenerate(alembic_project, pg_functions=[PROCEDURE.format(2)])
        assert "DROP" not in content
        upgrade(alembic_project.config, "head")

        assert _procedure_source(alembic_project) == " SELECT 2 "

        downgrade(alembic_project.config, "-1")

        assert _procedure_source(alembic_project) == " SELECT 1 "

        downgrade(alembic_project.config, "base")

        assert _procedure_source(alembic_project) is None
