"""Alembic autogenerate extension for PostgreSQL-specific objects."""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic.runtime.plugins import Plugin as _Plugin

import alembic_pg_autogen.compare as _compare_mod
import alembic_pg_autogen.compare_check_constraints as _compare_check_constraints_mod
import alembic_pg_autogen.compare_generated_columns as _compare_generated_columns_mod
import alembic_pg_autogen.compare_indexes as _compare_indexes_mod
import alembic_pg_autogen.compare_server_defaults as _compare_server_defaults_mod

# Imported for its side effect: the module body registers the ``renderers.dispatch_for`` handlers for every op in
# ``alembic_pg_autogen.ops``.  Without it Alembic raises "no dispatch function for object" while rendering the
# migration script.
import alembic_pg_autogen.render  # noqa: F401  # pyright: ignore[reportUnusedImport]
import alembic_pg_autogen.review_warnings as _review_warnings_mod
from alembic_pg_autogen.canonicalize import (
    CanonicalState,
    DeclaredGrants,
    canonicalize,
    canonicalize_check_constraints,
    canonicalize_details,
    canonicalize_functions,
    canonicalize_generation_expressions,
    canonicalize_grants,
    canonicalize_indexes,
    canonicalize_server_defaults,
    canonicalize_triggers,
    canonicalize_views,
    choose_check_constraint_names,
    parse_grants,
)
from alembic_pg_autogen.compare import SQLCreatable, setup
from alembic_pg_autogen.diff import Action, DiffResult, FunctionOp, GrantOp, TriggerOp, ViewOp, diff, diff_grants
from alembic_pg_autogen.inspect import (
    CheckConstraintInfo,
    FunctionInfo,
    GeneratedColumnInfo,
    GrantInfo,
    IndexInfo,
    ServerDefaultInfo,
    TriggerInfo,
    ViewInfo,
    current_schema,
    inspect_check_constraints,
    inspect_functions,
    inspect_generated_columns,
    inspect_grants,
    inspect_indexes,
    inspect_server_defaults,
    inspect_triggers,
    inspect_view_dependencies,
    inspect_views,
)
from alembic_pg_autogen.ops import (
    AlterGrantOptionOp,
    CreateCheckConstraintNotValidOp,
    CreateCheckConstraintTextOp,
    CreateFunctionOp,
    CreateIndexConcurrentlyOp,
    CreateTriggerOp,
    CreateViewOp,
    DropCheckConstraintOp,
    DropFunctionOp,
    DropIndexConcurrentlyOp,
    DropTriggerOp,
    DropViewOp,
    GrantPrivilegesOp,
    NoOp,
    ReplaceFunctionOp,
    ReplaceTriggerOp,
    ReplaceViewOp,
    RevokePrivilegesOp,
    SetGenerationExpressionOp,
    ValidateConstraintOp,
)
from alembic_pg_autogen.rewriters import skip_drop_index_for_dropped_tables
from alembic_pg_autogen.sentinels import IGNORED, Ignored
from alembic_pg_autogen.value_sets import (
    ValueSet,
    ValueSetChange,
    classify_value_set_change,
    compare_value_sets,
    parse_value_set,
)

_Plugin.setup_plugin_from_module(_compare_mod, "alembic_pg_autogen.compare")
_Plugin.setup_plugin_from_module(_compare_check_constraints_mod, "alembic_pg_autogen.checkconstraints")
_Plugin.setup_plugin_from_module(_compare_indexes_mod, "alembic_pg_autogen.indexes")
_Plugin.setup_plugin_from_module(_compare_server_defaults_mod, "alembic_pg_autogen.serverdefaults")
_Plugin.setup_plugin_from_module(_compare_generated_columns_mod, "alembic_pg_autogen.generated")
_Plugin.setup_plugin_from_module(_review_warnings_mod, "alembic_pg_autogen.warnings")

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import Final

__all__: Final[Sequence[str]] = [
    "Action",
    "AlterGrantOptionOp",
    "CanonicalState",
    "CheckConstraintInfo",
    "CreateCheckConstraintNotValidOp",
    "CreateCheckConstraintTextOp",
    "CreateFunctionOp",
    "CreateIndexConcurrentlyOp",
    "CreateTriggerOp",
    "CreateViewOp",
    "DeclaredGrants",
    "DiffResult",
    "DropCheckConstraintOp",
    "DropFunctionOp",
    "DropIndexConcurrentlyOp",
    "DropTriggerOp",
    "DropViewOp",
    "FunctionInfo",
    "FunctionOp",
    "GeneratedColumnInfo",
    "GrantInfo",
    "GrantOp",
    "GrantPrivilegesOp",
    "IGNORED",
    "Ignored",
    "IndexInfo",
    "ServerDefaultInfo",
    "NoOp",
    "ReplaceFunctionOp",
    "ReplaceTriggerOp",
    "ReplaceViewOp",
    "RevokePrivilegesOp",
    "SetGenerationExpressionOp",
    "SQLCreatable",
    "TriggerInfo",
    "TriggerOp",
    "ValidateConstraintOp",
    "ValueSet",
    "ValueSetChange",
    "ViewInfo",
    "ViewOp",
    "canonicalize",
    "canonicalize_check_constraints",
    "canonicalize_server_defaults",
    "canonicalize_functions",
    "canonicalize_generation_expressions",
    "canonicalize_grants",
    "canonicalize_indexes",
    "canonicalize_triggers",
    "canonicalize_views",
    "canonicalize_details",
    "choose_check_constraint_names",
    "classify_value_set_change",
    "compare_value_sets",
    "current_schema",
    "diff",
    "diff_grants",
    "inspect_check_constraints",
    "inspect_server_defaults",
    "inspect_functions",
    "inspect_generated_columns",
    "inspect_grants",
    "inspect_indexes",
    "inspect_triggers",
    "inspect_view_dependencies",
    "inspect_views",
    "parse_grants",
    "parse_value_set",
    "setup",
    "skip_drop_index_for_dropped_tables",
]
