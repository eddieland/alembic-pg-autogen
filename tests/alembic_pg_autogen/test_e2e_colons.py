r"""Tests for colons that :func:`~sqlalchemy.text` reads as bind parameters, and for ``\:`` in a definition."""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest
from alembic.command import downgrade, revision, upgrade
from sqlalchemy import MetaData, text
from sqlalchemy.dialects.postgresql.base import PGDialect

from alembic_pg_autogen.canonicalize import escape_bind_colons

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject

LITERALS: Final = ['{"a":true}', " :name ", ":smile:", r"C\:", r"\:name", r"\\:a:b::c", "12:30:45", ":a :b"]


class TestEscapeBindColons:
    def test_text_compiles_to_the_same_sql(self):
        dialect = PGDialect(paramstyle="named")
        generated = ("".join(chars) for size in range(1, 6) for chars in itertools.product("a:\\ ", repeat=size))
        for sql in (*LITERALS, *generated):
            compiled = text(escape_bind_colons(sql)).compile(dialect=dialect)

            assert (str(compiled), compiled.params) == (sql, {})

    @pytest.mark.parametrize("sql", ["a::numeric", "[[:alpha:]]", "x[1:2]", "i := 1", "HH24:MI:SS"])
    def test_other_colons_stay_unchanged(self, sql: str):
        assert escape_bind_colons(sql) == sql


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
    @pytest.mark.parametrize("literal", LITERALS)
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
