API reference
=============

Every name on this page is importable from ``alembic_pg_autogen``. The page lists the public API, which
``alembic_pg_autogen.__all__`` defines.

Setup
-----

Register the comparators with Alembic, and mark the objects to compare.

.. autoclass:: alembic_pg_autogen.SQLCreatable
   :members:

.. autofunction:: alembic_pg_autogen.setup

.. autodata:: alembic_pg_autogen.sentinels.Ignored

.. autodata:: alembic_pg_autogen.sentinels.IGNORED
   :no-value:

.. autodata:: alembic_pg_autogen.rewriters.skip_drop_index_for_dropped_tables
   :no-value:

Canonicalization
----------------

Turn declared DDL into the form PostgreSQL stores, so it compares with the database.

.. autoclass:: alembic_pg_autogen.CanonicalState
   :members:

.. autoclass:: alembic_pg_autogen.DeclaredGrants
   :members:

.. autofunction:: alembic_pg_autogen.canonicalize

.. autofunction:: alembic_pg_autogen.canonicalize_check_constraints

.. autofunction:: alembic_pg_autogen.canonicalize_details

.. autofunction:: alembic_pg_autogen.canonicalize_functions

.. autofunction:: alembic_pg_autogen.canonicalize_generation_expressions

.. autofunction:: alembic_pg_autogen.canonicalize_grants

.. autofunction:: alembic_pg_autogen.canonicalize_indexes

.. autofunction:: alembic_pg_autogen.canonicalize_server_defaults

.. autofunction:: alembic_pg_autogen.canonicalize_triggers

.. autofunction:: alembic_pg_autogen.canonicalize_views

.. autofunction:: alembic_pg_autogen.choose_check_constraint_names

.. autofunction:: alembic_pg_autogen.parse_grants

Inspection
----------

Read the objects that the database has.

.. autoclass:: alembic_pg_autogen.CheckConstraintInfo
   :members:

.. autoclass:: alembic_pg_autogen.FunctionInfo
   :members:

.. autoclass:: alembic_pg_autogen.GeneratedColumnInfo
   :members:

.. autoclass:: alembic_pg_autogen.GrantInfo
   :members:

.. autoclass:: alembic_pg_autogen.IndexInfo
   :members:

.. autoclass:: alembic_pg_autogen.ServerDefaultInfo
   :members:

.. autoclass:: alembic_pg_autogen.TriggerInfo
   :members:

.. autoclass:: alembic_pg_autogen.ViewInfo
   :members:

.. autofunction:: alembic_pg_autogen.current_schema

.. autofunction:: alembic_pg_autogen.inspect_check_constraints

.. autofunction:: alembic_pg_autogen.inspect_functions

.. autofunction:: alembic_pg_autogen.inspect_generated_columns

.. autofunction:: alembic_pg_autogen.inspect_grants

.. autofunction:: alembic_pg_autogen.inspect_indexes

.. autofunction:: alembic_pg_autogen.inspect_server_defaults

.. autofunction:: alembic_pg_autogen.inspect_triggers

.. autofunction:: alembic_pg_autogen.inspect_view_dependencies

.. autofunction:: alembic_pg_autogen.inspect_views

Diff
----

Compare the declared objects with the database.

.. autoclass:: alembic_pg_autogen.Action
   :members:

.. autoclass:: alembic_pg_autogen.DiffResult
   :members:

.. autoclass:: alembic_pg_autogen.FunctionOp
   :members:

.. autoclass:: alembic_pg_autogen.GrantOp
   :members:

.. autoclass:: alembic_pg_autogen.TriggerOp
   :members:

.. autoclass:: alembic_pg_autogen.ViewOp
   :members:

.. autofunction:: alembic_pg_autogen.diff

.. autofunction:: alembic_pg_autogen.diff_grants

Operations
----------

The Alembic operations that a migration script uses.

.. autoclass:: alembic_pg_autogen.AlterGrantOptionOp
   :members:

.. autoclass:: alembic_pg_autogen.CreateCheckConstraintNotValidOp
   :members:

.. autoclass:: alembic_pg_autogen.CreateCheckConstraintTextOp
   :members:

.. autoclass:: alembic_pg_autogen.CreateFunctionOp
   :members:

.. autoclass:: alembic_pg_autogen.CreateIndexConcurrentlyOp
   :members:

.. autoclass:: alembic_pg_autogen.CreateTriggerOp
   :members:

.. autoclass:: alembic_pg_autogen.CreateViewOp
   :members:

.. autoclass:: alembic_pg_autogen.DropCheckConstraintOp
   :members:

.. autoclass:: alembic_pg_autogen.DropFunctionOp
   :members:

.. autoclass:: alembic_pg_autogen.DropIndexConcurrentlyOp
   :members:

.. autoclass:: alembic_pg_autogen.DropTriggerOp
   :members:

.. autoclass:: alembic_pg_autogen.DropViewOp
   :members:

.. autoclass:: alembic_pg_autogen.GrantPrivilegesOp
   :members:

.. autoclass:: alembic_pg_autogen.NoOp
   :members:

.. autoclass:: alembic_pg_autogen.ReplaceFunctionOp
   :members:

.. autoclass:: alembic_pg_autogen.ReplaceTriggerOp
   :members:

.. autoclass:: alembic_pg_autogen.ReplaceViewOp
   :members:

.. autoclass:: alembic_pg_autogen.RevokePrivilegesOp
   :members:

.. autoclass:: alembic_pg_autogen.SetGenerationExpressionOp
   :members:

.. autoclass:: alembic_pg_autogen.ValidateConstraintOp
   :members:

Value sets
----------

Compare the value sets of enum-like check constraints.

.. autoclass:: alembic_pg_autogen.ValueSet
   :members:

.. autoclass:: alembic_pg_autogen.ValueSetChange
   :members:

.. autofunction:: alembic_pg_autogen.classify_value_set_change

.. autofunction:: alembic_pg_autogen.compare_value_sets

.. autofunction:: alembic_pg_autogen.parse_value_set
