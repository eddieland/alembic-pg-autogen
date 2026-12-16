"""End-to-end tests for the order of view operations when one view selects from another view."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import MetaData
from sqlalchemy.exc import DBAPIError

from alembic_pg_autogen import inspect_views

if TYPE_CHECKING:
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
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyright: ignore[reportArgumentType]
    before = set(versions.glob("*.py"))
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None
    (created,) = set(versions.glob("*.py")) - before
    return created.read_text()


def _views_in_order(body: str, statement: str) -> list[str]:
    """Return the view names in the order that *body* runs *statement* (``DROP VIEW`` or ``CREATE OR REPLACE VIEW``)."""
    return re.findall(rf"op\.execute\('{statement} \w+\.(\w+)", body)


def _upgrade_body(content: str) -> str:
    return content.split("def upgrade()")[1].split("def downgrade()")[0]


def _downgrade_body(content: str) -> str:
    return content.split("def downgrade()")[1]


def _view_names(project: AlembicProject) -> set[str]:
    with project.connect() as conn:
        return {view.name for view in inspect_views(conn, [project.schema])}


@pytest.mark.integration
class TestViewOrder:
    def test_create_referenced_view_first(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        pg_views = [
            f"CREATE VIEW {schema}.a_report AS SELECT x FROM {schema}.z_base",
            f"CREATE VIEW {schema}.z_base AS SELECT 1 AS x",
        ]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        assert _view_names(alembic_project) == set()
        assert _views_in_order(_upgrade_body(content), "CREATE OR REPLACE VIEW") == ["z_base", "a_report"]
        assert _views_in_order(_downgrade_body(content), "DROP VIEW") == ["a_report", "z_base"]
        upgrade(alembic_project.config, "head")
        assert _view_names(alembic_project) == {"a_report", "z_base"}
        assert "op.execute" not in _autogenerate(alembic_project, pg_views=pg_views)
        downgrade(alembic_project.config, "base")
        assert _view_names(alembic_project) == set()

    def test_drop_dependent_view_first(self, alembic_project: AlembicProject):
        """The dependent view sorts after the referenced view by name, so the name order cannot pass this test."""
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE VIEW {schema}.a_base AS SELECT 1 AS x")
        alembic_project.execute(f"CREATE VIEW {schema}.z_report AS SELECT x FROM {schema}.a_base")

        content = _autogenerate(alembic_project, pg_views=[])

        assert _views_in_order(_upgrade_body(content), "DROP VIEW") == ["z_report", "a_base"]
        assert _views_in_order(_downgrade_body(content), "CREATE OR REPLACE VIEW") == ["a_base", "z_report"]
        upgrade(alembic_project.config, "head")
        assert _view_names(alembic_project) == set()
        downgrade(alembic_project.config, "base")
        assert _view_names(alembic_project) == {"a_base", "z_report"}

    def test_replace_that_stops_selecting_from_a_dropped_view(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE VIEW {schema}.a_base AS SELECT 1 AS x")
        alembic_project.execute(f"CREATE VIEW {schema}.z_report AS SELECT x FROM {schema}.a_base")
        pg_views = [f"CREATE VIEW {schema}.z_report AS SELECT 2 AS x"]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        body = _upgrade_body(content)
        assert body.index("CREATE OR REPLACE VIEW") < body.index("DROP VIEW")
        upgrade(alembic_project.config, "head")
        assert _view_names(alembic_project) == {"z_report"}
        assert "op.execute" not in _autogenerate(alembic_project, pg_views=pg_views)
        downgrade(alembic_project.config, "base")
        assert _view_names(alembic_project) == {"a_base", "z_report"}

    def test_chain_declared_in_reverse(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        pg_views = [
            f"CREATE VIEW {schema}.a_top AS SELECT x FROM {schema}.b_mid",
            f"CREATE VIEW {schema}.b_mid AS SELECT x FROM {schema}.c_low",
            f"CREATE VIEW {schema}.c_low AS SELECT 1 AS x",
        ]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        assert _views_in_order(_upgrade_body(content), "CREATE OR REPLACE VIEW") == ["c_low", "b_mid", "a_top"]
        upgrade(alembic_project.config, "head")
        downgrade(alembic_project.config, "base")

    def test_recreated_views_with_a_dependency(self, alembic_project: AlembicProject):
        """A column type change in the referenced view drops and creates both views in dependency order."""
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE VIEW {schema}.a_base AS SELECT 1 AS x")
        alembic_project.execute(f"CREATE VIEW {schema}.z_report AS SELECT x FROM {schema}.a_base")
        pg_views = [
            f"CREATE VIEW {schema}.a_base AS SELECT 1::bigint AS x",
            f"CREATE VIEW {schema}.z_report AS SELECT x, 2 AS y FROM {schema}.a_base",
        ]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        body = _upgrade_body(content)
        assert _views_in_order(body, "DROP VIEW") == ["z_report", "a_base"]
        assert _views_in_order(body, "CREATE OR REPLACE VIEW") == ["a_base", "z_report"]
        upgrade(alembic_project.config, "head")
        assert "op.execute" not in _autogenerate(alembic_project, pg_views=pg_views)
        downgrade(alembic_project.config, "base")

    def test_recreated_chain_declared_in_reverse(self, alembic_project: AlembicProject):
        """The cascade drops the whole chain, and the replay creates the middle view before the top view."""
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE VIEW {schema}.c_low AS SELECT 1 AS x")
        alembic_project.execute(f"CREATE VIEW {schema}.b_mid AS SELECT x FROM {schema}.c_low")
        alembic_project.execute(f"CREATE VIEW {schema}.a_top AS SELECT x FROM {schema}.b_mid")
        pg_views = [
            f"CREATE VIEW {schema}.a_top AS SELECT x, 3 AS z FROM {schema}.b_mid",
            f"CREATE VIEW {schema}.b_mid AS SELECT x, 2 AS y FROM {schema}.c_low",
            f"CREATE VIEW {schema}.c_low AS SELECT 1::bigint AS x",
        ]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        body = _upgrade_body(content)
        assert _views_in_order(body, "DROP VIEW") == ["a_top", "b_mid", "c_low"]
        assert _views_in_order(body, "CREATE OR REPLACE VIEW") == ["c_low", "b_mid", "a_top"]
        upgrade(alembic_project.config, "head")
        assert "op.execute" not in _autogenerate(alembic_project, pg_views=pg_views)
        downgrade(alembic_project.config, "base")

    def test_recreated_view_selects_from_its_old_dependent(self, alembic_project: AlembicProject):
        """The drop of ``a`` also drops ``b``, so the new ``a`` fails until the later statement creates ``b`` again."""
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE VIEW {schema}.a AS SELECT 1 AS x, 2 AS y")
        alembic_project.execute(f"CREATE VIEW {schema}.b AS SELECT x FROM {schema}.a")
        pg_views = [f"CREATE VIEW {schema}.a AS SELECT x FROM {schema}.b", f"CREATE VIEW {schema}.b AS SELECT 1 AS x"]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        body = _upgrade_body(content)
        assert _views_in_order(body, "CREATE OR REPLACE VIEW") == ["b", "a"]
        assert body.index("CREATE OR REPLACE VIEW") < body.index("DROP VIEW")
        upgrade(alembic_project.config, "head")
        assert "op.execute" not in _autogenerate(alembic_project, pg_views=pg_views)
        downgrade(alembic_project.config, "base")
        assert _view_names(alembic_project) == {"a", "b"}

    def test_independent_views_keep_name_order(self, alembic_project: AlembicProject):
        schema = alembic_project.schema
        pg_views = [f"CREATE VIEW {schema}.{name} AS SELECT 1 AS x" for name in ("c", "a", "b")]

        content = _autogenerate(alembic_project, pg_views=pg_views)

        assert _views_in_order(_upgrade_body(content), "CREATE OR REPLACE VIEW") == ["a", "b", "c"]

    def test_missing_relation_raises(self, alembic_project: AlembicProject):
        schema = alembic_project.schema

        with pytest.raises(DBAPIError, match="no_such_view"):
            _ = _autogenerate(
                alembic_project,
                pg_views=[
                    f"CREATE VIEW {schema}.a_report AS SELECT x FROM {schema}.no_such_view",
                    f"CREATE VIEW {schema}.z_base AS SELECT 1 AS x",
                ],
            )

    def test_other_error_raises_on_first_pass(self, alembic_project: AlembicProject):
        """The column ``x`` exists after the later statement runs, so a retry of the error would succeed."""
        schema = alembic_project.schema
        alembic_project.execute(f"CREATE VIEW {schema}.z_base AS SELECT 1 AS y")

        with pytest.raises(DBAPIError, match='column "x" does not exist'):
            _ = _autogenerate(
                alembic_project,
                pg_views=[
                    f"CREATE VIEW {schema}.a_report AS SELECT x FROM {schema}.z_base",
                    f"CREATE VIEW {schema}.z_base AS SELECT 1 AS y, 2 AS x",
                ],
            )
