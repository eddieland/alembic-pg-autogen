"""End-to-end tests for the warning about an undeclared overload of a declared function."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Final

import pytest
from alembic.command import revision
from sqlalchemy import MetaData

if TYPE_CHECKING:
    from collections.abc import Collection

    from .alembic_helpers import AlembicProject

FN: Final = "CREATE FUNCTION {name}({args}) RETURNS int LANGUAGE sql AS $$ SELECT 1 $$"


@pytest.mark.integration
class TestUndeclaredOverload:
    @pytest.mark.parametrize(
        ("declared", "warned"),
        [
            ([FN.format(name="f", args="x bigint")], ["f(x integer)"]),
            ([FN.format(name="f", args="x int, y int DEFAULT 1")], ["f(x integer)"]),
            ([FN.format(name="f", args="x int")], []),
            ([FN.format(name="f", args="renamed int")], []),
            ([FN.format(name="f", args="x int"), FN.format(name="f", args="x text")], []),
            ([FN.format(name="other", args="x int")], []),
            ([], []),
        ],
        ids=["new-type", "new-parameter", "same", "new-parameter-name", "second-overload", "other-name", "empty"],
    )
    def test_warning(
        self,
        alembic_project: AlembicProject,
        caplog: pytest.LogCaptureFixture,
        declared: list[str],
        warned: Collection[str],
    ):
        alembic_project.execute(FN.format(name="f", args="x int"))
        cfg = alembic_project.config
        cfg.attributes.update(target_metadata=MetaData(), pg_functions=declared)

        with caplog.at_level(logging.WARNING, logger="alembic_pg_autogen"):
            revision(cfg, message="test", autogenerate=True)

        messages = [r.getMessage() for r in caplog.records if "declares only other overloads" in r.getMessage()]
        assert len(messages) == len(warned)
        for message, function in zip(messages, warned, strict=True):
            assert f"the function {alembic_project.schema}.{function}," in message
