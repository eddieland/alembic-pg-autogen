r"""Tests for colons that :func:`~sqlalchemy.text` reads as bind parameters, and for ``\:`` in a definition."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import MetaData, text

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject

LITERALS: Final = ['{"a":true}', " :name ", ":smile:", r"C\:", r"\:name", r"\\:a:b::c", "12:30:45", ":a :b"]


def _autogenerate(project: AlembicProject, **attrs: object) -> str:
    cfg = project.config
    metadata = MetaData()
    with project.connect() as conn:
        metadata.reflect(bind=conn)
    cfg.attributes.update({"target_metadata": metadata, **attrs})
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None and not isinstance(script, list)
    return Path(script.path).read_text()


def _values(project: AlembicProject) -> list[str]:
    with project.connect() as conn:
        return list(conn.execute(text("SELECT f() UNION ALL SELECT a FROM v")).scalars())


@pytest.mark.integration
class TestColonsInDefinitions:
    @pytest.mark.parametrize("literal", [literal for literal in LITERALS if "\\" not in literal])
    def test_round_trip(self, alembic_project: AlembicProject, literal: str):
        def declared(value: str) -> dict[str, object]:
            return {
                "pg_functions": [f"CREATE FUNCTION f() RETURNS text LANGUAGE sql AS $$ SELECT '{value}'::text $$"],
                "pg_views": [f"CREATE VIEW v AS SELECT '{value}'::text AS a"],
            }

        for value in (literal, f"{literal} changed"):
            _autogenerate(alembic_project, **declared(value))
            upgrade(alembic_project.config, "head")
            assert _values(alembic_project) == [value, value]
        assert "op.execute" not in _autogenerate(alembic_project, **declared(value))
        upgrade(alembic_project.config, "head")

        downgrade(alembic_project.config, "-2")
        assert _values(alembic_project) == [literal, literal]

    def test_escaped_colon_in_a_declaration_is_a_plain_colon(self, alembic_project: AlembicProject):
        """alembic_utils escapes each colon of its objects in this way."""
        alembic_project.execute("CREATE VIEW v AS SELECT '1'::text AS a")
        declared = {
            "pg_functions": [r"""CREATE FUNCTION f() RETURNS text LANGUAGE sql AS $$ SELECT '{"a"\:true}'\:\:text $$"""]
        }

        _autogenerate(alembic_project, **declared)
        upgrade(alembic_project.config, "head")

        assert _values(alembic_project) == ['{"a":true}', "1"]
        assert "op.execute" not in _autogenerate(alembic_project, **declared)

    def test_two_backslashes_in_a_declaration_keep_one(self, alembic_project: AlembicProject):
        alembic_project.execute("CREATE VIEW v AS SELECT '1'::text AS a")
        declared = {"pg_functions": [r"CREATE FUNCTION f() RETURNS text LANGUAGE sql AS $$ SELECT 'C\\:'::text $$"]}

        _autogenerate(alembic_project, **declared)
        upgrade(alembic_project.config, "head")

        assert _values(alembic_project) == [r"C\:", "1"]
        assert "op.execute" not in _autogenerate(alembic_project, **declared)

    @pytest.mark.parametrize("literal", LITERALS)
    def test_downgrade_restores_the_definition(self, alembic_project: AlembicProject, literal: str):
        with alembic_project.connect() as conn:
            for ddl in (
                f"CREATE FUNCTION f() RETURNS text LANGUAGE sql AS $$ SELECT '{literal}'::text $$",
                f"CREATE VIEW v AS SELECT '{literal}'::text AS a",
            ):
                conn.exec_driver_sql(ddl)
            conn.commit()

        _autogenerate(alembic_project, pg_functions=[], pg_views=[])
        upgrade(alembic_project.config, "head")
        downgrade(alembic_project.config, "base")

        assert _values(alembic_project) == [literal, literal]
