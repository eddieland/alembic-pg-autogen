"""End-to-end tests for the view options in ``pg_class.reloptions``, which ``pg_get_viewdef()`` does not return."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import MetaData, text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.engine import Engine

    from .alembic_helpers import AlembicProject


def _autogenerate(project: AlembicProject, view_ddl: str) -> str:
    """Autogenerate the next revision for one declared view, and return its upgrade body."""
    cfg = project.config
    metadata = MetaData()
    with project.connect() as conn:
        metadata.reflect(bind=conn)
    cfg.attributes["target_metadata"] = metadata
    cfg.attributes["pg_views"] = [view_ddl]
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyrefly: ignore[bad-argument-type]
    before = set(versions.glob("*.py"))
    assert revision(cfg, message="test", autogenerate=True) is not None
    (created,) = set(versions.glob("*.py")) - before
    return created.read_text().split("def upgrade()")[1].split("def downgrade()")[0]


def _options(project: AlembicProject) -> Sequence[str]:
    with project.connect() as conn:
        options = conn.execute(
            text(
                "SELECT c.reloptions FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = :schema AND c.relname = 'v'"
            ),
            {"schema": project.schema},
        ).scalar_one()
    return sorted(options or [])


def _skip_without_security_invoker(engine: Engine, options: str) -> None:
    with engine.connect() as conn:
        major = int((conn.dialect.server_version_info or (0,))[0])
    if "security_invoker" in options and major < 15:
        pytest.skip("security_invoker needs PostgreSQL 15")


@pytest.mark.integration
class TestViewOptions:
    @pytest.mark.parametrize(
        ("options", "check", "stored"),
        [
            ("WITH (security_invoker = true)", "", ["security_invoker=true"]),
            ("WITH (security_barrier)", "", ["security_barrier=true"]),
            (
                "WITH (security_invoker = on, security_barrier = false)",
                "",
                ["security_barrier=false", "security_invoker=on"],
            ),
            ("WITH (security_barrier = 'True')", "", ["security_barrier=true"]),
            ("", "WITH CHECK OPTION", ["check_option=cascaded"]),
            ("WITH (security_barrier)", "WITH LOCAL CHECK OPTION", ["check_option=local", "security_barrier=true"]),
        ],
    )
    def test_options_survive_create_and_replace(
        self, alembic_project: AlembicProject, pg_engine: Engine, options: str, check: str, stored: Sequence[str]
    ):
        _skip_without_security_invoker(pg_engine, options)
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, a int)")
        view = f"CREATE VIEW v {options} AS SELECT id, a FROM t WHERE a > {{}} {check}"

        for limit in (1, 2):
            assert "CREATE OR REPLACE VIEW" in _autogenerate(alembic_project, view.format(limit))
            upgrade(alembic_project.config, "head")
            assert _options(alembic_project) == stored
        assert "op.execute" not in _autogenerate(alembic_project, view.format(2))
        upgrade(alembic_project.config, "head")

        downgrade(alembic_project.config, "-2")
        assert _options(alembic_project) == stored

    def test_removed_option_has_a_comment(self, alembic_project: AlembicProject):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY)")
        alembic_project.execute('CREATE VIEW "V (x)" WITH (security_barrier) AS SELECT id FROM t')

        content = _autogenerate(alembic_project, 'CREATE VIEW "V (x)" AS SELECT id FROM t')

        assert "options of the current view: security_barrier." in content
        upgrade(alembic_project.config, "head")
        assert "op.execute" not in _autogenerate(alembic_project, 'CREATE VIEW "V (x)" AS SELECT id FROM t')

    def test_changed_option_is_detected(self, alembic_project: AlembicProject):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY)")
        alembic_project.execute("CREATE VIEW v AS SELECT id FROM t")

        _autogenerate(alembic_project, "CREATE VIEW v WITH (security_barrier) AS SELECT id FROM t")
        upgrade(alembic_project.config, "head")
        assert _options(alembic_project) == ["security_barrier=true"]

        downgrade(alembic_project.config, "base")
        assert _options(alembic_project) == []
