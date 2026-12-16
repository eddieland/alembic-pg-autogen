## ADDED Requirements

### Requirement: CreateFunctionOp type

The module SHALL provide a `CreateFunctionOp` class extending `MigrateOperation` that represents creating a new
PostgreSQL function.

#### Scenario: CreateFunctionOp fields

- **WHEN** a `CreateFunctionOp` is constructed from a `FunctionOp` with `action=Action.CREATE`
- **THEN** it stores the `desired` `FunctionInfo` (which contains the full `CREATE OR REPLACE FUNCTION` DDL in its
  `definition` field)

#### Scenario: CreateFunctionOp reverse

- **WHEN** `reverse()` is called on a `CreateFunctionOp`
- **THEN** it returns a `DropFunctionOp` referencing the same `FunctionInfo`

#### Scenario: CreateFunctionOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `CreateFunctionOp` with `desired.schema="public"`, `desired.name="my_fn"`,
  `desired.identity_args="integer"`
- **THEN** it returns `("create_function", "public", "my_fn", "integer")`

### Requirement: ReplaceFunctionOp type

The module SHALL provide a `ReplaceFunctionOp` class extending `MigrateOperation` that represents replacing an existing
PostgreSQL function with a new definition.

#### Scenario: ReplaceFunctionOp fields

- **WHEN** a `ReplaceFunctionOp` is constructed from a `FunctionOp` with `action=Action.REPLACE`
- **THEN** it stores both the `current` and `desired` `FunctionInfo` instances

#### Scenario: ReplaceFunctionOp reverse

- **WHEN** `reverse()` is called on a `ReplaceFunctionOp` with `current=A` and `desired=B`
- **THEN** it returns a `ReplaceFunctionOp` with `current=B` and `desired=A`

#### Scenario: ReplaceFunctionOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `ReplaceFunctionOp` with `desired.schema="audit"`,
  `desired.name="log_change"`, `desired.identity_args=""`
- **THEN** it returns `("replace_function", "audit", "log_change", "")`

### Requirement: DropFunctionOp type

The module SHALL provide a `DropFunctionOp` class extending `MigrateOperation` that represents dropping an existing
PostgreSQL function.

#### Scenario: DropFunctionOp fields

- **WHEN** a `DropFunctionOp` is constructed from a `FunctionOp` with `action=Action.DROP`
- **THEN** it stores the `current` `FunctionInfo` (needed to reconstruct the function on downgrade)

#### Scenario: DropFunctionOp reverse

- **WHEN** `reverse()` is called on a `DropFunctionOp`
- **THEN** it returns a `CreateFunctionOp` referencing the same `FunctionInfo`

#### Scenario: DropFunctionOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `DropFunctionOp` with `current.schema="public"`, `current.name="old_fn"`,
  `current.identity_args="text"`
- **THEN** it returns `("drop_function", "public", "old_fn", "text")`

### Requirement: CreateTriggerOp type

The module SHALL provide a `CreateTriggerOp` class extending `MigrateOperation` that represents creating a new
PostgreSQL trigger.

#### Scenario: CreateTriggerOp fields

- **WHEN** a `CreateTriggerOp` is constructed from a `TriggerOp` with `action=Action.CREATE`
- **THEN** it stores the `desired` `TriggerInfo` (which contains the full `CREATE TRIGGER` DDL in its `definition`
  field)

#### Scenario: CreateTriggerOp reverse

- **WHEN** `reverse()` is called on a `CreateTriggerOp`
- **THEN** it returns a `DropTriggerOp` referencing the same `TriggerInfo`

#### Scenario: CreateTriggerOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `CreateTriggerOp` with `desired.schema="public"`,
  `desired.table_name="orders"`, `desired.trigger_name="audit_trg"`
- **THEN** it returns `("create_trigger", "public", "orders", "audit_trg")`

### Requirement: ReplaceTriggerOp type

The module SHALL provide a `ReplaceTriggerOp` class extending `MigrateOperation` that represents replacing an existing
PostgreSQL trigger with a new definition.

#### Scenario: ReplaceTriggerOp fields

- **WHEN** a `ReplaceTriggerOp` is constructed from a `TriggerOp` with `action=Action.REPLACE`
- **THEN** it stores both the `current` and `desired` `TriggerInfo` instances

#### Scenario: ReplaceTriggerOp reverse

- **WHEN** `reverse()` is called on a `ReplaceTriggerOp` with `current=A` and `desired=B`
- **THEN** it returns a `ReplaceTriggerOp` with `current=B` and `desired=A`

#### Scenario: ReplaceTriggerOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `ReplaceTriggerOp` with `desired.schema="public"`,
  `desired.table_name="events"`, `desired.trigger_name="notify_trg"`
- **THEN** it returns `("replace_trigger", "public", "events", "notify_trg")`

### Requirement: DropTriggerOp type

The module SHALL provide a `DropTriggerOp` class extending `MigrateOperation` that represents dropping an existing
PostgreSQL trigger.

#### Scenario: DropTriggerOp fields

- **WHEN** a `DropTriggerOp` is constructed from a `TriggerOp` with `action=Action.DROP`
- **THEN** it stores the `current` `TriggerInfo` (needed to reconstruct the trigger on downgrade)

#### Scenario: DropTriggerOp reverse

- **WHEN** `reverse()` is called on a `DropTriggerOp`
- **THEN** it returns a `CreateTriggerOp` referencing the same `TriggerInfo`

#### Scenario: DropTriggerOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `DropTriggerOp` with `current.schema="public"`,
  `current.table_name="users"`, `current.trigger_name="old_trg"`
- **THEN** it returns `("drop_trigger", "public", "users", "old_trg")`

### Requirement: All operation classes extend MigrateOperation

All six operation classes SHALL extend `alembic.operations.ops.MigrateOperation`. They SHALL NOT register themselves via
`@Operations.register_operation` or `@Operations.implementation_for` — they are autogenerate-time constructs only.

#### Scenario: Inheritance

- **WHEN** any of the six op classes is inspected
- **THEN** it is a subclass of `alembic.operations.ops.MigrateOperation`

#### Scenario: No operation registration

- **WHEN** `_ops.py` is imported
- **THEN** no methods are added to `alembic.operations.base.Operations` (no `op.create_function()` etc.)

### Requirement: Public exports

The module SHALL export all nine operation classes (six function/trigger + three view) as public API via the package's
`__init__.py` and `__all__`.

#### Scenario: All types importable from package root

- **WHEN** a user writes
  `from alembic_pg_autogen import CreateFunctionOp, ReplaceFunctionOp, DropFunctionOp, CreateTriggerOp, ReplaceTriggerOp, DropTriggerOp, CreateViewOp, ReplaceViewOp, DropViewOp`
- **THEN** the import succeeds

#### Scenario: Listed in \_\_all\_\_

- **WHEN** `alembic_pg_autogen.__all__` is inspected
- **THEN** it contains all nine operation class names

### Requirement: CreateViewOp type

The module SHALL provide a `CreateViewOp` class extending `MigrateOperation` that represents creating a new PostgreSQL
view.

#### Scenario: CreateViewOp fields

- **WHEN** a `CreateViewOp` is constructed from a `ViewOp` with `action=Action.CREATE`
- **THEN** it stores the `desired` `ViewInfo` (which contains the full `CREATE OR REPLACE VIEW` DDL in its `definition`
  field)

#### Scenario: CreateViewOp reverse

- **WHEN** `reverse()` is called on a `CreateViewOp`
- **THEN** it returns a `DropViewOp` referencing the same `ViewInfo`

#### Scenario: CreateViewOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `CreateViewOp` with `desired.schema="public"`, `desired.name="active_users"`
- **THEN** it returns `("create_view", "public", "active_users")`

### Requirement: ReplaceViewOp type

The module SHALL provide a `ReplaceViewOp` class extending `MigrateOperation` that represents replacing an existing
PostgreSQL view with a new definition.

#### Scenario: ReplaceViewOp fields

- **WHEN** a `ReplaceViewOp` is constructed from a `ViewOp` with `action=Action.REPLACE`
- **THEN** it stores both the `current` and `desired` `ViewInfo` instances

#### Scenario: ReplaceViewOp reverse

- **WHEN** `reverse()` is called on a `ReplaceViewOp` with `current=A` and `desired=B`
- **THEN** it returns a `ReplaceViewOp` with `current=B` and `desired=A`

#### Scenario: ReplaceViewOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `ReplaceViewOp` with `desired.schema="reporting"`,
  `desired.name="monthly_summary"`
- **THEN** it returns `("replace_view", "reporting", "monthly_summary")`

### Requirement: DropViewOp type

The module SHALL provide a `DropViewOp` class extending `MigrateOperation` that represents dropping an existing
PostgreSQL view.

#### Scenario: DropViewOp fields

- **WHEN** a `DropViewOp` is constructed from a `ViewOp` with `action=Action.DROP`
- **THEN** it stores the `current` `ViewInfo` (needed to reconstruct the view on downgrade)

#### Scenario: DropViewOp reverse

- **WHEN** `reverse()` is called on a `DropViewOp`
- **THEN** it returns a `CreateViewOp` referencing the same `ViewInfo`

#### Scenario: DropViewOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called on a `DropViewOp` with `current.schema="public"`, `current.name="old_view"`
- **THEN** it returns `("drop_view", "public", "old_view")`

### Requirement: All view operation classes extend MigrateOperation

All three view operation classes SHALL extend `alembic.operations.ops.MigrateOperation`. They SHALL NOT register
themselves via `@Operations.register_operation` or `@Operations.implementation_for` — they are autogenerate-time
constructs only.

#### Scenario: Inheritance

- **WHEN** any of the three view op classes is inspected
- **THEN** it is a subclass of `alembic.operations.ops.MigrateOperation`

#### Scenario: No operation registration

- **WHEN** `_ops.py` is imported
- **THEN** no view-related methods are added to `alembic.operations.base.Operations`

### Requirement: ValidateConstraintOp type

The module SHALL provide a `ValidateConstraintOp` class extending `MigrateOperation` that represents
`ALTER TABLE ... VALIDATE CONSTRAINT ...` on one PostgreSQL table.

#### Scenario: ValidateConstraintOp fields

- **WHEN** `ValidateConstraintOp("ck_orders_status", "orders", schema="public")` is constructed
- **THEN** it stores `constraint_name`, `table_name`, and `schema`
- **AND** `schema` defaults to `None`

#### Scenario: ValidateConstraintOp reverse

- **WHEN** `reverse()` is called on a `ValidateConstraintOp`
- **THEN** it returns a `NoOp` whose `reason` names the constraint and states that PostgreSQL cannot mark a validated
  constraint as not validated
- **AND** it does not raise

#### Scenario: ValidateConstraintOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called with `schema="public"`, `table_name="orders"`, and
  `constraint_name="ck_orders_status"`
- **THEN** it returns `("validate_constraint", "public", "orders", "ck_orders_status")`

### Requirement: CreateCheckConstraintNotValidOp type

The module SHALL provide a `CreateCheckConstraintNotValidOp` class extending Alembic's `CreateCheckConstraintOp`. It
SHALL force `postgresql_not_valid=True` into the operation's keyword arguments, and it SHALL carry `column`
(`str | None`, default `None`) and `removed_values` (`tuple[str, ...]`, default `()`).

#### Scenario: Keyword forced

- **WHEN** `CreateCheckConstraintNotValidOp("ck", "orders", "status IN ('a')")` is constructed
- **THEN** `op.kw["postgresql_not_valid"]` is `True`
- **AND** `op.to_constraint().dialect_options["postgresql"]["not_valid"]` is `True`

#### Scenario: Built from a metadata constraint

- **WHEN** `CreateCheckConstraintNotValidOp.from_constraint(constraint)` is called with a named `CheckConstraint`
- **THEN** the result is a `CreateCheckConstraintNotValidOp` with the constraint's name, table, schema, and expression

#### Scenario: Reverse is a drop

- **WHEN** `reverse()` is called
- **THEN** it returns a `DropConstraintOp` for the same constraint name and table

### Requirement: NoOp type

The module SHALL provide a `NoOp` class extending `MigrateOperation` that executes nothing and carries a `reason`
string.

#### Scenario: NoOp fields and reverse

- **WHEN** `NoOp("constraint ck stays validated")` is constructed
- **THEN** `reason` holds that string
- **AND** `reverse()` returns a `NoOp` with the same reason

#### Scenario: NoOp to_diff_tuple

- **WHEN** `to_diff_tuple()` is called
- **THEN** it returns `("noop", reason)`

### Requirement: Public exports for validation operations

The package SHALL export `ValidateConstraintOp`, `CreateCheckConstraintNotValidOp`, `NoOp`, `ValueSet`,
`ValueSetChange`, `parse_value_set`, `compare_value_sets`, and `classify_value_set_change` from `alembic_pg_autogen`.

#### Scenario: Names in `__all__`

- **WHEN** `alembic_pg_autogen.__all__` is inspected
- **THEN** each of the names above is present and importable from the package

### Requirement: Concurrent index operations

The module SHALL provide `CreateIndexConcurrentlyOp` and `DropIndexConcurrentlyOp`. Each class wraps one Alembic index
operation. The wrapped operation renders as a concurrent build outside the transaction of the migration.

#### Scenario: The wrapper sets the concurrently keyword

- **WHEN** `CreateIndexConcurrentlyOp(inner)` is created
- **THEN** `inner.kw["postgresql_concurrently"]` is `True`
- **AND** the wrapped operation is available as `.inner`

#### Scenario: The reverse operation is also concurrent

- **WHEN** `CreateIndexConcurrentlyOp.reverse()` is called
- **THEN** it returns a `DropIndexConcurrentlyOp` that wraps the reverse of the inner operation
- **AND** the same rule applies in the other direction

#### Scenario: Diff tuples match Alembic

- **WHEN** `to_diff_tuple()` is called
- **THEN** `CreateIndexConcurrentlyOp` returns `("add_index", <Index>)` and `DropIndexConcurrentlyOp` returns
  `("remove_index", <Index>)`, the same entries that Alembic returns
