from __future__ import annotations

import pytest

#: The PostgreSQL major version that the tests use when ``--pg-version`` is not given. CI runs the suite on every
#: supported major version.
PG_VERSION_DEFAULT = "18"


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the ``--pg-version`` option, which selects the PostgreSQL Docker image tag.

    The option is defined here and not in ``tests/alembic_pg_autogen/conftest.py``. Pytest reads command line options
    only from the conftest files that it loads before it collects tests. A plain ``pytest --pg-version 16`` loads this
    file and does not load the nested one.
    """
    parser.addoption(
        "--pg-version",
        default=PG_VERSION_DEFAULT,
        help=f"PostgreSQL major version for testcontainers (default: {PG_VERSION_DEFAULT})",
    )
