## ADDED Requirements

### Requirement: Plugin setup function

The module SHALL provide a `setup(plugin: Plugin)` function that registers the comparator with Alembic's plugin system.
It SHALL register at the `"schema"` dispatch level with compare element `"pg_objects"`.

#### Scenario: Entry point registration

- **WHEN** the package is installed and `pyproject.toml` declares the entry point
  `[project.entry-points."alembic.plugins"] alembic_pg_autogen = "alembic_pg_autogen._compare"`
- **THEN** Alembic discovers and calls `setup()` automatically at import time

#### Scenario: Setup registers a schema-level comparator

- **WHEN** `setup(plugin)` is called with an Alembic `Plugin` instance
- **THEN** it calls `plugin.add_autogenerate_comparator()` with `compare_target="schema"` and
  `compare_element="pg_objects"`

### Requirement: Desired-state configuration keys

The comparator SHALL read desired function, trigger, and view DDL from `autogen_context.opts` using the keys
`pg_functions`, `pg_triggers`, and `pg_views`. Each key SHALL default to `IGNORED` if absent, leaving that object type
unmanaged. A key explicitly set to an empty sequence SHALL continue to declare "there should be no objects of this
type".

#### Scenario: Functions, triggers, and views provided

- **WHEN** `context.configure()` is called with `pg_functions=["CREATE OR REPLACE FUNCTION ..."]`,
  `pg_triggers=["CREATE TRIGGER ..."]`, and `pg_views=["CREATE VIEW ..."]`
- **THEN** the comparator reads these sequences from `autogen_context.opts["pg_functions"]`,
  `autogen_context.opts["pg_triggers"]`, and `autogen_context.opts["pg_views"]`

#### Scenario: All keys absent

- **WHEN** `context.configure()` is called without `pg_functions`, `pg_triggers`, or `pg_views`
- **THEN** all three resolve to `IGNORED` and the comparator returns `PriorityDispatchResult.CONTINUE` without
  inspecting the database
- **AND** appends no operations to `upgrade_ops.ops`

#### Scenario: Only functions provided

- **WHEN** `context.configure()` is called with `pg_functions=[...]` but no `pg_triggers` or `pg_views`, and the
  inspected schemas contain triggers and views that are not declared anywhere
- **THEN** the comparator processes functions normally
- **AND** triggers and views are left unmanaged — their catalogs are not inspected and no operations are emitted for
  them, in particular no `DROP`

#### Scenario: Only views provided

- **WHEN** `context.configure()` is called with `pg_views=[...]` but no `pg_functions` or `pg_triggers`, and the
  inspected schemas contain functions and triggers
- **THEN** the comparator processes views normally
- **AND** the existing functions and triggers are left in place

#### Scenario: Empty sequence still drops

- **WHEN** `context.configure()` is called with `pg_views=[]` and the inspected schemas contain views
- **THEN** `DropViewOp` instances are emitted for those views, unchanged from before the default changed

#### Scenario: Omitted types are reported

- **WHEN** at least one object type is declared and at least one is left unmanaged, whether by an explicit `IGNORED` or
  by omission
- **THEN** the comparator logs the unmanaged object types at `INFO` level

### Requirement: Comparator pipeline orchestration

The comparator SHALL execute the full inspect-canonicalize-diff pipeline when desired-state DDL is provided.

#### Scenario: Full pipeline execution

- **WHEN** the comparator fires with non-empty `pg_functions`, `pg_triggers`, and/or `pg_views`
- **THEN** it executes these steps in order:
  1. Inspect current functions, triggers, and views from the database via `inspect_functions`, `inspect_triggers`, and
     `inspect_views`
  1. Construct a `CanonicalState` from the inspection results
  1. Canonicalize the desired DDL via `canonicalize(conn, pg_functions, pg_triggers, pg_views)`
  1. Diff the current state against the desired state via `diff(current, desired)`
  1. Map each `FunctionOp`/`TriggerOp`/`ViewOp` to the corresponding `MigrateOperation` subclass
  1. Append the operations to `upgrade_ops.ops`

#### Scenario: No changes detected

- **WHEN** the current database state matches the desired state exactly
- **THEN** the comparator appends no operations to `upgrade_ops.ops`

#### Scenario: Comparator returns CONTINUE

- **WHEN** the comparator finishes (whether or not it emitted ops)
- **THEN** it returns `PriorityDispatchResult.CONTINUE` to allow other schema-level comparators to run

### Requirement: Dependency-safe operation ordering

The comparator SHALL emit operations to `upgrade_ops.ops` in an order that respects dependencies between functions,
views, and triggers. Views may reference functions. Triggers may reference functions and may be defined on views
(INSTEAD OF triggers). Function creation/replacement SHALL precede view creation/replacement, which SHALL precede
trigger creation/replacement. Drops SHALL proceed in reverse dependency order.

#### Scenario: Upgrade ordering

- **WHEN** the diff produces function, view, and trigger operations
- **THEN** operations are appended to `upgrade_ops.ops` in this order:
  1. `DropTriggerOp` instances (frees views and functions for removal)
  1. `DropViewOp` instances (frees functions for removal)
  1. `DropFunctionOp` instances
  1. `CreateFunctionOp` and `ReplaceFunctionOp` instances (must exist before views reference them)
  1. `CreateViewOp` and `ReplaceViewOp` instances (must exist before INSTEAD OF triggers reference them)
  1. `CreateTriggerOp` and `ReplaceTriggerOp` instances

#### Scenario: Downgrade ordering via reverse

- **WHEN** Alembic calls `upgrade_ops.reverse_into(downgrade_ops)`
- **THEN** the reversed order produces a valid downgrade sequence (drop triggers → drop views → drop functions →
  create/replace functions → create/replace views → create/replace triggers)

#### Scenario: Only view ops

- **WHEN** the diff produces only view operations (no function or trigger changes)
- **THEN** view ops are emitted directly without empty function or trigger op groups

#### Scenario: Only function ops

- **WHEN** the diff produces only function operations (no trigger or view changes)
- **THEN** function ops are emitted directly without empty trigger or view op groups

### Requirement: Schema filtering

The comparator SHALL use the `schemas` parameter provided by Alembic's dispatch to filter which database objects are
inspected and which desired-state objects are included in the diff.

#### Scenario: Default schema only

- **WHEN** Alembic dispatches with `schemas={None}` (the default, representing the connection's default schema)
- **THEN** the comparator inspects only the default schema and filters canonicalized desired state to that schema

#### Scenario: Multiple schemas

- **WHEN** Alembic dispatches with `schemas={None, "audit", "reporting"}`
- **THEN** the comparator inspects functions, triggers, and views in all three schemas
- **AND** canonicalized desired-state objects outside these schemas are excluded from the diff

### Requirement: Connection usage

The comparator SHALL use `autogen_context.connection` for all database operations. It SHALL NOT create connections,
engines, or manage top-level transactions.

#### Scenario: Uses autogenerate connection

- **WHEN** the comparator runs during `alembic revision --autogenerate`
- **THEN** it uses `autogen_context.connection` for `inspect_functions`, `inspect_triggers`, and `canonicalize`

### Requirement: Public exports

The module SHALL export the `setup` function as public API. The `setup` function SHALL be listed in the package's
`__all__`.

#### Scenario: setup importable from package root

- **WHEN** a user writes `from alembic_pg_autogen import setup`
- **THEN** the import succeeds

#### Scenario: Listed in \_\_all\_\_

- **WHEN** `alembic_pg_autogen.__all__` is inspected
- **THEN** it contains `"setup"`

### Requirement: Unmanaged object types

The comparator SHALL accept `IGNORED` as the value of `pg_functions`, `pg_triggers`, or `pg_views`, marking that object
type unmanaged. For an unmanaged object type the comparator SHALL NOT inspect the catalog, SHALL treat the desired set
as empty without parsing any DDL, and SHALL emit no operations — in particular no `DROP` for existing objects of that
type.

#### Scenario: Ignored views are not dropped

- **WHEN** `context.configure()` is called with `pg_functions=[...]` and `pg_views=IGNORED`, and the inspected schemas
  contain views that are not declared anywhere
- **THEN** function operations are emitted as usual
- **AND** no view operations are emitted, and the existing views are left in place

#### Scenario: Ignored functions and triggers are not dropped

- **WHEN** `context.configure()` is called with `pg_views=[...]`, `pg_functions=IGNORED`, and `pg_triggers=IGNORED`, and
  the inspected schemas contain functions and triggers
- **THEN** only view operations are emitted
- **AND** the existing functions and triggers are left in place

#### Scenario: All object types ignored

- **WHEN** `pg_functions`, `pg_triggers`, and `pg_views` are all `IGNORED`
- **THEN** the comparator returns `PriorityDispatchResult.CONTINUE` without inspecting the database
- **AND** appends no operations to `upgrade_ops.ops`

#### Scenario: Ignored types are reported

- **WHEN** at least one object type is ignored and at least one is managed
- **THEN** the comparator logs the ignored object types at `INFO` level

#### Scenario: alembic-utils entities alongside the sentinel

- **WHEN** a key holds a sequence of `SQLCreatable` objects and another key holds `IGNORED`
- **THEN** the sequence is resolved to DDL strings as usual and the sentinel is passed through untouched

### Requirement: Unrecognized configuration options

The comparator SHALL inspect `autogen_context.opts` for keys beginning with `pg_` that are not recognized desired-state
keys, and SHALL log a warning for any that closely resemble a recognized key, naming the recognized key. Unrecognized
keys that do not closely resemble one SHALL be left alone, and no unrecognized key SHALL raise.

#### Scenario: Misspelled key is reported

- **WHEN** `context.configure()` is called with `pg_view=[...]` instead of `pg_views=[...]`
- **THEN** the comparator logs a warning at `WARNING` level naming both `pg_view` and `pg_views`
- **AND** autogenerate proceeds, with views left unmanaged

#### Scenario: Unrelated option is not reported

- **WHEN** `autogen_context.opts` contains a `pg_` key that does not closely resemble `pg_functions`, `pg_triggers`,
  `pg_views`, or `pg_grants` (for example, the option of another plugin)
- **THEN** the comparator logs no warning for it

#### Scenario: Typos are reported even when nothing is managed

- **WHEN** the only `pg_*` key present is a misspelled one, so every recognized object type is unmanaged
- **THEN** the warning is still logged before the comparator short-circuits

### Requirement: pg_grants configuration key

The comparator SHALL read declared grants from `autogen_context.opts["pg_grants"]`. The key SHALL follow the rules of
the other desired-state keys. An absent key and `IGNORED` leave grants unmanaged. An empty sequence declares that no
grants exist. The key SHALL accept `SQLCreatable` objects, as the other keys do.

#### Scenario: Only grants managed

- **WHEN** `context.configure()` is called with `pg_grants=[...]` and no other `pg_*` key
- **THEN** the comparator inspects and compares grants
- **AND** it logs functions, triggers, and views as unmanaged

#### Scenario: Grants unmanaged

- **WHEN** `pg_grants` is absent or `IGNORED`
- **THEN** the comparator does not read privileges and emits no grant operation

#### Scenario: Misspelled key

- **WHEN** the configuration holds `pg_grant`
- **THEN** the comparator warns that the key is unrecognized and suggests `pg_grants`

### Requirement: Position of grant operations

The comparator SHALL insert `RevokePrivilegesOp` and `AlterGrantOptionOp` instances at the start of `upgrade_ops.ops`.
It SHALL append `GrantPrivilegesOp` instances after the function, view, and trigger operations.

#### Scenario: Grant on a new table

- **WHEN** a new table in `target_metadata` has a declared grant
- **THEN** `upgrade()` holds the `GRANT` after `op.create_table()`
- **AND** `downgrade()` holds the `REVOKE` before `op.drop_table()`

#### Scenario: Grant on a dropped table

- **WHEN** a table leaves `target_metadata` and its grant leaves `pg_grants`
- **THEN** `upgrade()` holds no `REVOKE` statement for that table, only a `pass` line with a comment
- **AND** the upgrade succeeds when one role passed the privilege on to another
- **AND** `downgrade()` grants the privileges again after `op.create_table()`

#### Scenario: Declared grant on a dropped table

- **WHEN** a table leaves `target_metadata` and `pg_grants` still declares a grant on it
- **THEN** the comparator logs a warning that names the table

#### Scenario: Grant on a new view

- **WHEN** `pg_views` declares a new view and `pg_grants` declares a grant on it
- **THEN** `upgrade()` holds the `GRANT` after the `CREATE OR REPLACE VIEW`

### Requirement: Alembic filters and the version table

The comparator SHALL skip grants on the Alembic version table. It SHALL apply `include_name` to each table with type
`"table"` and to each schema with type `"schema"`, with `None` for the default schema. It SHALL apply `include_object`
to each table with type `"table"`. A table here is a table in `target_metadata`, or an existing relation with `relkind`
in `('r', 'p', 'f')`. Views, materialized views, and relations that do not exist yet SHALL skip the table filters. The
comparator SHALL log a warning for each declared object that these rules remove.

#### Scenario: include_object excludes a table

- **WHEN** a role holds `SELECT` on table `ex`, `pg_grants=[]`, and `include_object` returns `False` for `ex`
- **THEN** the comparator emits no `REVOKE` for `ex`

#### Scenario: Default schema reaches include_name as None

- **WHEN** `include_name` keeps only the schemas in `[None, "s1"]` and `pg_grants` declares `USAGE` on the default
  schema
- **THEN** the comparator emits that `GRANT`

#### Scenario: Schema-qualified metadata table

- **WHEN** `target_metadata` holds `Table("o", md, schema="public")` and `public` is the default schema
- **THEN** autogenerate does not fail, and `include_object` receives that `Table` with `reflected=False`

#### Scenario: Views skip the table filters

- **WHEN** `include_object` returns `False` for every reflected table, and `pg_grants` declares a grant on an existing
  view and on a view that `pg_views` creates
- **THEN** the comparator emits both grants

#### Scenario: Version table

- **WHEN** a role holds `SELECT` on `alembic_version` and `pg_grants=[]`
- **THEN** the comparator emits no `REVOKE` for `alembic_version`

### Requirement: Declared grants outside the compared schemas

The comparator SHALL log one warning for each declared object whose schema autogenerate does not compare. The warning
SHALL name the object and mention `include_schemas`.

#### Scenario: Schema not compared

- **WHEN** `pg_grants` declares `GRANT SELECT ON sales.o TO app` and `include_schemas` is not set
- **THEN** the comparator logs a warning that names `TABLE sales.o`
- **AND** it emits no operation for that grant

### Requirement: Recreated objects become a drop and a create

`_order_ops` SHALL take the set of recreated identities. A `REPLACE` of a view or function in the set SHALL become two
operations. The drop group SHALL hold a `DropViewOp` or `DropFunctionOp` with `recreate=True`. The create group SHALL
hold a `CreateViewOp` or `CreateFunctionOp` with `recreate=True`. A `REPLACE` of any other object SHALL stay a replace
operation.

#### Scenario: View column removed

- **WHEN** the view `v AS SELECT a, b FROM t` exists and `pg_views` declares `v AS SELECT a FROM t`
- **THEN** `upgrade()` holds `DROP VIEW` for `v` before the create of the new definition
- **AND** `downgrade()` drops the new view before it creates the old one
- **AND** a second autogenerate after the upgrade produces no operations

#### Scenario: Compatible changes

- **WHEN** a declared view only adds a column at the end, or a declared function only changes its body
- **THEN** the migration holds one `CREATE OR REPLACE` statement and no `DROP`

### Requirement: Grants on a recreated view

When `pg_grants` is managed, the current grants of a recreated view SHALL become implicit `RevokePrivilegesOp`
operations. The comparator SHALL emit the declared grants on the view as `GRANT` operations after the `CREATE VIEW`. The
upgrade SHALL execute no `REVOKE` for the view.

#### Scenario: Declared grant kept

- **WHEN** a role holds `SELECT` on view `v`, `pg_grants` declares the same grant, and the change recreates `v`
- **THEN** `upgrade()` holds `GRANT SELECT` on `v` after the create
- **AND** the role holds the privilege after the upgrade
- **AND** the role holds the privilege on the old view after the downgrade

### Requirement: Triggers on a recreated view

The comparator SHALL drop each current trigger on a recreated view before the `DROP VIEW`. It SHALL create each declared
trigger on the view after the `CREATE VIEW`. These operations SHALL replace the trigger operations of the diff for the
view.

#### Scenario: Unchanged trigger kept

- **WHEN** an `INSTEAD OF` trigger exists on view `v`, `pg_triggers` declares the same trigger, and the change recreates
  `v`
- **THEN** `upgrade()` holds `DROP TRIGGER` before `DROP VIEW` and `CREATE TRIGGER` after the create
- **AND** the trigger exists after the upgrade and after the downgrade

### Requirement: Order view operations by their dependencies

The view create group holds `CREATE`, `REPLACE`, and the create of a recreated view. The comparator SHALL sort this
group over the desired edges, referenced view first. It SHALL sort the view drop group over the current edges, dependent
view first. Views without a dependency between them SHALL keep the `(schema, name)` order. The position of the view
groups relative to functions and triggers SHALL not change.

#### Scenario: New views

- **WHEN** `pg_views` declares `a_report AS SELECT x FROM z_base` and `z_base AS SELECT 1 AS x` on an empty schema
- **THEN** `upgrade()` creates `z_base` before `a_report`
- **AND** `downgrade()` drops `a_report` before `z_base`

#### Scenario: Removed views

- **WHEN** view `z_report` selects from view `a_base`, and `pg_views` is empty
- **THEN** `upgrade()` drops `z_report` before `a_base`

#### Scenario: Replace that removes a reference to a dropped view

- **WHEN** view `z_report` selects from view `a_base`, and `pg_views` declares only `z_report AS SELECT 2 AS x`
- **THEN** `upgrade()` replaces `z_report` before it drops `a_base`
- **AND** `downgrade()` creates `a_base` before it replaces `z_report`

#### Scenario: Independent views

- **WHEN** no view selects from another view
- **THEN** the view operations keep the `(schema, name)` order

### Requirement: Alembic filters for functions, triggers, and views

The comparator SHALL call the Alembic filters for each function, trigger, and view. The type strings SHALL be
`"function"`, `"trigger"`, and `"view"`. The name SHALL be the object name without a schema. `parent_names` SHALL hold
`schema_name`, with `None` for the default schema. A trigger SHALL also get `table_name`.

The calls SHALL match the Alembic calls for tables:

- `include_name` SHALL get each database object.
- `include_object` SHALL get each declared object with `reflected=False`. `compare_to` SHALL be the database object of
  the same identity, or `None`.
- `include_object` SHALL get each database object with no declared counterpart, with `reflected=True` and
  `compare_to=None`.

The comparator SHALL remove a rejected object from both sides of the comparison. It SHALL log one warning for each
rejected declared object. An object type that is not managed SHALL call no filter.

#### Scenario: Keep an undeclared function

- **WHEN** the database holds functions `keep_me()` and `drop_me()`, `pg_functions=[]`, and `include_name` returns
  `False` for type `"function"` and name `keep_me`
- **THEN** the migration holds a `DROP FUNCTION` for `drop_me` only

#### Scenario: Trigger parent names

- **WHEN** `pg_triggers` is managed and a trigger exists on table `t`
- **THEN** `include_name` receives `table_name="t"` in `parent_names`

#### Scenario: Declared object with a database counterpart

- **WHEN** the database holds function `f()` and `pg_functions` declares `f()` with another body
- **THEN** `include_object` gets one call for `f`, with `reflected=False` and the database `f()` as `compare_to`

#### Scenario: Declared object rejected

- **WHEN** `include_object` rejects a declared function
- **THEN** the comparator emits no operation for it and logs one warning that names it

#### Scenario: Unmanaged type

- **WHEN** `pg_functions` is absent
- **THEN** no filter receives the type `"function"`
