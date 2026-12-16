"""End-to-end tests for the warnings above operations that a person must review."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest
from alembic.command import revision
from alembic.operations import ops
from sqlalchemy import BigInteger, Column, FetchedValue, Identity, Integer, MetaData, Table, Text, text

from alembic_pg_autogen.review_warnings import _review_warnings  # pyright: ignore[reportPrivateUsage]

if TYPE_CHECKING:
    from .alembic_helpers import AlembicProject

_LOGGER: Final = "alembic_pg_autogen.review_warnings"


def _autogenerate(project: AlembicProject, metadata: MetaData, **attrs: object) -> tuple[str, str]:
    """Autogenerate the next revision and return its upgrade and downgrade bodies."""
    cfg = project.config
    cfg.attributes["target_metadata"] = metadata
    for key, value in attrs.items():
        cfg.attributes[key] = value
    versions = Path(cfg.get_main_option("script_location")) / "versions"  # pyright: ignore[reportArgumentType]
    before = set(versions.glob("*.py"))
    script = revision(cfg, message="test", autogenerate=True)
    assert script is not None
    (created,) = set(versions.glob("*.py")) - before
    upgrade, downgrade = created.read_text().split("def upgrade()")[1].split("def downgrade()")
    return upgrade, downgrade


def _table(*columns: Column[Any]) -> MetaData:
    metadata = MetaData()
    Table("t", metadata, Column("id", Integer, primary_key=True, autoincrement=False), *columns)
    return metadata


def _comment_above(body: str, call: str) -> str:
    """Return the comment lines directly above the first line of *body* that contains *call*."""
    lines = body.splitlines()
    index = next(i for i, line in enumerate(lines) if call in line)
    comments: list[str] = []
    for line in reversed(lines[:index]):
        if not line.strip().startswith("#") or "### commands" in line:
            break
        comments.insert(0, line.strip().removeprefix("#").strip())
    return " ".join(comments)


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == _LOGGER and r.levelno == logging.WARNING]


@pytest.mark.integration
class TestReviewWarnings:
    def test_type_change(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, n int)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, downgrade = _autogenerate(alembic_project, _table(Column("n", BigInteger)))

        comment = _comment_above(upgrade, "op.alter_column(")
        assert "WARNING: Changes the type of column t.n." in comment
        assert "ACCESS EXCLUSIVE" in comment
        assert "WARNING" not in downgrade
        assert any("Changes the type of column t.n." in m for m in _warnings(caplog))
        assert any("1 operation(s) in this migration need a review" in m for m in _warnings(caplog))

    @pytest.mark.parametrize(
        "column",
        [
            Column("n", Integer, nullable=False),
            Column("n", Integer, nullable=False, server_default=FetchedValue()),
            Column("n", Integer, nullable=False, server_default=text("NULL")),
        ],
        ids=["no-default", "fetched-value", "null-default"],
    )
    def test_not_null_column_without_default(
        self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture, column: Column[Any]
    ):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table(column))

        comment = _comment_above(upgrade, "op.add_column(")
        assert "WARNING: Adds NOT NULL column t.n without a server default value." in comment
        assert any("Adds NOT NULL column t.n" in m for m in _warnings(caplog))

    @pytest.mark.parametrize(
        "column",
        [
            Column("n", Integer, nullable=True),
            Column("n", Integer, nullable=False, server_default=text("0")),
            Column("n", Integer, Identity(), nullable=False),
        ],
        ids=["nullable", "server-default", "identity"],
    )
    def test_added_column_that_needs_no_review(
        self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture, column: Column[Any]
    ):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table(column))

        assert "op.add_column(" in upgrade
        assert "WARNING" not in upgrade
        assert _warnings(caplog) == []

    def test_possible_rename(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, old_name text)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table(Column("new_name", Text)))

        comment = _comment_above(upgrade, "op.drop_column(")
        assert "WARNING: Drops column t.old_name and adds column new_name on the same table." in comment
        assert "new_column_name" in comment
        assert "WARNING" not in _comment_above(upgrade, "op.add_column(")
        assert any("Drops column t.old_name" in m for m in _warnings(caplog))

    def test_drop_without_add_needs_no_review(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, old_name text)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table())

        assert "op.drop_column(" in upgrade
        assert "WARNING" not in upgrade
        assert _warnings(caplog) == []

    def test_set_not_null(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, n int)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, downgrade = _autogenerate(alembic_project, _table(Column("n", Integer, nullable=False)))

        comment = _comment_above(upgrade, "op.alter_column(")
        assert "WARNING: Sets NOT NULL on column t.n. This fails if a row holds NULL." in comment
        assert "ACCESS EXCLUSIVE" in comment
        assert "Changes the type" not in comment
        assert "WARNING" not in downgrade
        assert any("Sets NOT NULL on column t.n." in m for m in _warnings(caplog))

    def test_set_not_null_and_type_change(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, n int)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table(Column("n", BigInteger, nullable=False)))

        comment = _comment_above(upgrade, "op.alter_column(")
        assert "WARNING: Changes the type of column t.n." in comment
        assert "WARNING: Sets NOT NULL on column t.n." in comment
        assert any("2 operation(s) in this migration need a review" in m for m in _warnings(caplog))

    def test_drop_not_null_needs_no_review(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, n int NOT NULL)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table(Column("n", Integer, nullable=True)))

        assert "op.alter_column(" in upgrade
        assert "WARNING" not in upgrade
        assert _warnings(caplog) == []

    def test_possible_table_rename(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE old_t (id int PRIMARY KEY)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)
        metadata = MetaData()
        Table("new_t", metadata, Column("id", Integer, primary_key=True, autoincrement=False))

        upgrade, downgrade = _autogenerate(alembic_project, metadata)

        comment = _comment_above(upgrade, "op.drop_table(")
        assert "WARNING: Drops table old_t and creates table new_t in the same schema." in comment
        assert "op.rename_table()" in comment
        assert "WARNING" not in _comment_above(upgrade, "op.create_table(")
        assert "WARNING" not in downgrade
        assert any("Drops table old_t" in m for m in _warnings(caplog))

    def test_table_drop_without_create_needs_no_review(
        self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture
    ):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY)")
        alembic_project.execute("CREATE TABLE old_t (id int PRIMARY KEY)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(alembic_project, _table())

        assert "op.drop_table(" in upgrade
        assert "WARNING" not in upgrade
        assert _warnings(caplog) == []

    def test_disabled(self, alembic_project: AlembicProject, caplog: pytest.LogCaptureFixture):
        alembic_project.execute("CREATE TABLE t (id int PRIMARY KEY, n int)")
        caplog.set_level(logging.WARNING, logger=_LOGGER)

        upgrade, _ = _autogenerate(
            alembic_project,
            _table(Column("n", BigInteger)),
            autogenerate_plugins=["alembic.autogenerate.*", "alembic_pg_autogen.*", "~alembic_pg_autogen.warnings"],
        )

        assert "op.alter_column(" in upgrade
        assert "WARNING" not in upgrade
        assert _warnings(caplog) == []


class TestPrintable:
    def test_newline_in_column_name_is_escaped(self):
        upgrade_ops = ops.UpgradeOps([ops.AddColumnOp("t", Column("a\nb", Integer, nullable=False))])

        ((_, warning),) = _review_warnings(upgrade_ops)

        assert "\n" not in warning
        assert "t.a\\nb" in warning
