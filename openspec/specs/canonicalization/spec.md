## ADDED Requirements

### Requirement: Combined canonicalization function

The module SHALL provide a `canonicalize` function that accepts sequences of function DDL strings, trigger DDL strings,
and view DDL strings, executes them inside a savepoint against a live PostgreSQL connection, reads back canonical forms
from the catalog using `inspect_functions`, `inspect_triggers`, and `inspect_views`, then rolls back the savepoint. It
SHALL return a `CanonicalState` NamedTuple containing the post-DDL catalog state.

#### Scenario: Canonicalize a single function

- **WHEN** `canonicalize(conn, function_ddl=["CREATE FUNCTION public.add(a int, b int) RETURNS int ..."])` is called
- **THEN** it returns a `CanonicalState` whose `functions` field contains `FunctionInfo` instances including the
  canonical form of the declared function as produced by `pg_get_functiondef()`
- **AND** `triggers` contains all triggers visible in the target schemas
- **AND** `views` contains all views visible in the target schemas

#### Scenario: Canonicalize a view

- **WHEN** `canonicalize(conn, view_ddl=["CREATE VIEW public.active_users AS SELECT id, name FROM users WHERE active"])`
  is called
- **THEN** it returns a `CanonicalState` whose `views` field contains `ViewInfo` instances including the canonical form
  of the declared view with the query body from `pg_get_viewdef()`

#### Scenario: Canonicalize functions, views, and triggers together

- **WHEN**
  `canonicalize(conn, function_ddl=["CREATE FUNCTION public.fn() ..."], view_ddl=["CREATE VIEW public.v AS SELECT public.fn()"], trigger_ddl=["CREATE TRIGGER trg AFTER INSERT ON public.t FOR EACH ROW EXECUTE FUNCTION public.fn()"])`
  is called
- **THEN** function DDL is executed first, then view DDL, then trigger DDL within the same savepoint
- **AND** the view can reference the just-created function without error
- **AND** the trigger can reference the just-created function without error
- **AND** the result contains canonical forms for the function, the view, and the trigger

#### Scenario: Canonicalize with no DDL

- **WHEN** `canonicalize(conn)` is called with no function, trigger, or view DDL (all default to empty)
- **THEN** it returns a `CanonicalState` containing the current catalog state (equivalent to calling
  `inspect_functions`, `inspect_triggers`, and `inspect_views` directly)

### Requirement: CanonicalState return type

The module SHALL provide a `CanonicalState` NamedTuple as the return type of `canonicalize`.

#### Scenario: CanonicalState fields

- **WHEN** a `CanonicalState` instance is created
- **THEN** it has the following fields:
  - `functions` (`Sequence[FunctionInfo]`): all functions visible in the target schemas after DDL execution
  - `triggers` (`Sequence[TriggerInfo]`): all triggers visible in the target schemas after DDL execution
  - `views` (`Sequence[ViewInfo]`): all views visible in the target schemas after DDL execution

### Requirement: Convenience wrapper canonicalize_functions

The module SHALL provide a `canonicalize_functions` function that accepts a sequence of function DDL strings and returns
a `Sequence[FunctionInfo]`. It SHALL delegate to `canonicalize` with only `function_ddl` populated.

#### Scenario: Canonicalize functions only

- **WHEN** `canonicalize_functions(conn, ["CREATE FUNCTION public.f1() ..."])` is called
- **THEN** it returns `Sequence[FunctionInfo]` containing canonical forms of all functions visible in the target schemas
  after executing the DDL

#### Scenario: Equivalent to canonicalize with function_ddl only

- **WHEN** `canonicalize_functions(conn, ddl, schemas=["public"])` is called
- **THEN** the result is identical to `canonicalize(conn, function_ddl=ddl, schemas=["public"]).functions`

### Requirement: Convenience wrapper canonicalize_triggers

The module SHALL provide a `canonicalize_triggers` function that accepts a sequence of trigger DDL strings and returns a
`Sequence[TriggerInfo]`. It SHALL delegate to `canonicalize` with only `trigger_ddl` populated.

#### Scenario: Canonicalize triggers only

- **WHEN** `canonicalize_triggers(conn, ["CREATE TRIGGER trg AFTER INSERT ON public.t ..."])` is called
- **THEN** it returns `Sequence[TriggerInfo]` containing canonical forms of all triggers visible in the target schemas
  after executing the DDL

#### Scenario: Trigger references pre-existing function

- **WHEN** the database already contains a function `public.existing_fn()` and
  `canonicalize_triggers(conn, ["CREATE TRIGGER trg ... EXECUTE FUNCTION public.existing_fn()"])` is called
- **THEN** it succeeds because the function exists in the database before the savepoint

### Requirement: Savepoint isolation

Canonicalization SHALL use `conn.begin_nested()` (SAVEPOINT) to execute DDL. The savepoint SHALL always be rolled back,
leaving the database unchanged regardless of success or failure.

#### Scenario: Database unchanged after successful canonicalization

- **WHEN** `canonicalize(conn, function_ddl=["CREATE FUNCTION public.new_fn() ..."])` succeeds
- **THEN** the function `public.new_fn()` does not exist in the database after the call returns
- **AND** all pre-existing functions and triggers are unchanged

#### Scenario: Database unchanged after failed canonicalization

- **WHEN** `canonicalize(conn, function_ddl=["CREATE FUNCTION invalid SQL ..."])` raises an exception
- **THEN** no database state has been modified
- **AND** the connection remains usable for subsequent operations

#### Scenario: Works within caller's existing transaction

- **WHEN** the caller has an active transaction on the connection (e.g., during Alembic autogenerate)
- **THEN** `canonicalize` uses a savepoint within that transaction
- **AND** it does not commit, rollback, or otherwise affect the outer transaction

### Requirement: Execution order within savepoint

Within the savepoint, `canonicalize` SHALL execute all function DDL statements first, then all view DDL statements, then
all trigger DDL statements. This ensures views can reference functions, and triggers can reference both functions and
views (INSTEAD OF triggers).

#### Scenario: Functions created before views and triggers

- **WHEN**
  `canonicalize(conn, function_ddl=["CREATE FUNCTION public.fn() ..."], view_ddl=["CREATE VIEW public.v AS SELECT public.fn()"], trigger_ddl=["CREATE TRIGGER trg ... EXECUTE FUNCTION public.fn()"])`
  is called
- **THEN** the function DDL executes first
- **AND** the view DDL executes second, referencing the just-created function
- **AND** the trigger DDL executes third

#### Scenario: Individual DDL execution

- **WHEN** multiple DDL strings are provided in any of `function_ddl`, `view_ddl`, or `trigger_ddl`
- **THEN** each DDL string is executed as a separate `conn.execute(text(ddl))` call (not batched into a single
  multi-statement string)

### Requirement: Full post-DDL catalog state

After executing DDL within the savepoint, `canonicalize` SHALL read back the full catalog state using
`inspect_functions`, `inspect_triggers`, and `inspect_views`. The result includes all functions, triggers, and views
visible in the target schemas — not only those created by the provided DDL. The result omits the functions, triggers,
and views that a PostgreSQL extension owns, because the three `inspect_*` functions skip them.

#### Scenario: Pre-existing views included in result

- **WHEN** the database contains views `public.existing_view_a` and `public.existing_view_b` and
  `canonicalize(conn, view_ddl=["CREATE VIEW public.new_view AS ..."], schemas=["public"])` is called
- **THEN** the result's `views` field contains `ViewInfo` instances for `existing_view_a`, `existing_view_b`, AND
  `new_view`

#### Scenario: CREATE OR REPLACE updates canonical form

- **WHEN** the database contains `public.my_view` with one definition and
  `canonicalize(conn, view_ddl=["CREATE OR REPLACE VIEW public.my_view AS SELECT ... <different query> ..."])` is called
- **THEN** the result's `views` field contains the canonical form of the new definition (not the original)

### Requirement: Schema scoping

`canonicalize` SHALL accept an optional `schemas` parameter. When provided, it is passed through to `inspect_functions`
and `inspect_triggers` to scope the post-DDL catalog read. When omitted, all user schemas are included (excluding
`pg_catalog` and `information_schema`).

#### Scenario: Scoped to specific schemas

- **WHEN** `canonicalize(conn, function_ddl=[...], schemas=["public", "audit"])` is called
- **THEN** the result contains only functions and triggers in the `public` and `audit` schemas

#### Scenario: Default includes all user schemas

- **WHEN** `canonicalize(conn, function_ddl=[...])` is called without specifying `schemas`
- **THEN** the result contains functions and triggers from all schemas except `pg_catalog` and `information_schema`

### Requirement: SQLAlchemy connection as input

`canonicalize`, `canonicalize_functions`, and `canonicalize_triggers` SHALL accept a SQLAlchemy `Connection` object as
their first argument. They SHALL NOT create connections, engines, or manage outer transactions.

#### Scenario: Uses provided connection

- **WHEN** any canonicalize function is called with a SQLAlchemy `Connection`
- **THEN** it executes DDL and catalog queries using that connection
- **AND** it does not create any new connections or engines

### Requirement: Error handling for invalid DDL

When a DDL statement fails to execute (syntax error, missing dependency, invalid SQL), `canonicalize` SHALL roll back
the savepoint and propagate the exception. The exception SHALL identify which DDL statement failed.

#### Scenario: Syntax error in function DDL

- **WHEN** `canonicalize(conn, function_ddl=["CREATE FUNCTION invalid sql garbage"])` is called
- **THEN** it raises an exception indicating the DDL failure
- **AND** the savepoint is rolled back
- **AND** the connection remains usable

#### Scenario: Missing dependency in trigger DDL

- **WHEN** `canonicalize(conn, trigger_ddl=["CREATE TRIGGER trg ... EXECUTE FUNCTION public.nonexistent_fn()"])` is
  called and `public.nonexistent_fn()` does not exist
- **THEN** it raises an exception indicating the missing function
- **AND** the savepoint is rolled back

### Requirement: DDL strings use sqlalchemy.text()

All DDL strings SHALL be executed using `conn.execute(text(ddl))`.

Before execution, DDL strings are transformed by `postgast.ensure_or_replace()` to inject `OR REPLACE` into `CREATE`
statements (see [ddl-parsing spec](../ddl-parsing/spec.md)). This AST-level rewrite is the only transformation applied;
the resulting SQL is then passed to PostgreSQL via `sqlalchemy.text()`.

#### Scenario: DDL transformed and executed

- **WHEN** a DDL string is provided to `canonicalize`
- **THEN** it is first passed through `postgast.ensure_or_replace()` to ensure `OR REPLACE` is present
- **AND** the result is wrapped in `sqlalchemy.text()` and executed

### Requirement: Convenience wrapper canonicalize_views

The module SHALL provide a `canonicalize_views` function that accepts a sequence of view DDL strings and returns a
`Sequence[ViewInfo]`. It SHALL delegate to `canonicalize` with only `view_ddl` populated.

#### Scenario: Canonicalize views only

- **WHEN** `canonicalize_views(conn, ["CREATE VIEW public.v1 AS SELECT ..."])` is called
- **THEN** it returns `Sequence[ViewInfo]` containing canonical forms of all views visible in the target schemas after
  executing the DDL

#### Scenario: Equivalent to canonicalize with view_ddl only

- **WHEN** `canonicalize_views(conn, ddl, schemas=["public"])` is called
- **THEN** the result is identical to `canonicalize(conn, view_ddl=ddl, schemas=["public"]).views`

### Requirement: Ignoring object types during canonicalization

`canonicalize()` SHALL accept `IGNORED` in place of a DDL sequence for `function_ddl`, `view_ddl`, or `trigger_ddl`. For
an ignored object type it SHALL execute no DDL and SHALL NOT query that type's catalog during readback, leaving the
corresponding `CanonicalState` field empty.

#### Scenario: Ignored object type is not read back

- **WHEN** `canonicalize(conn, function_ddl=[...], view_ddl=IGNORED, trigger_ddl=IGNORED)` is called against a database
  that already contains views and triggers
- **THEN** the returned `CanonicalState` contains the canonical form of the declared functions
- **AND** its `views` and `triggers` fields are empty
- **AND** no `inspect_views` or `inspect_triggers` query is issued

#### Scenario: Empty sequence still reads back

- **WHEN** `canonicalize(conn, view_ddl=())` is called against a database containing views
- **THEN** the returned `CanonicalState.views` contains the existing views
- **AND** the behavior is unchanged from before the sentinel existed

#### Scenario: Warnings account for ignored types

- **WHEN** an object type is ignored
- **THEN** no "canonicalization produced no <type>" warning is logged for it

### Requirement: Convenience wrappers ignore unrelated object types

`canonicalize_functions()`, `canonicalize_views()`, and `canonicalize_triggers()` SHALL ignore the two object types they
do not return, so each wrapper issues a single catalog readback query.

#### Scenario: Single readback per wrapper

- **WHEN** `canonicalize_views(conn, ddl)` is called
- **THEN** only the view catalog is read back
- **AND** the returned `ViewInfo` sequence is identical to what the wrapper returned before the sentinel existed

### Requirement: Canonicalize check constraint expressions

The module SHALL provide a `canonicalize_check_constraints(conn, *, schema, table_name, expressions)` function that
normalizes desired `CHECK` expressions by round-tripping them through PostgreSQL and returns a mapping of constraint
name to normalized expression.

#### Scenario: Round-trip produces the catalog's form

- **WHEN** `canonicalize_check_constraints` is called with `{"ck_orders_amount": "amount >= 0"}` for a table whose
  `amount` column is `numeric`
- **THEN** the returned expression equals what `inspect_check_constraints` reports for an existing constraint written
  the same way (e.g. `amount >= 0::numeric`)

#### Scenario: Equivalent expressions normalize identically

- **WHEN** the database holds `CHECK ( (amount)  >=  (0) )` and the desired expression is `amount >= 0`
- **THEN** both normalize to the same string
- **AND** comparing them yields no difference

#### Scenario: Rewritten constructs normalize identically

- **WHEN** the database holds `CHECK (status IN ('new','done'))` and the desired expression is
  `status in ( 'new' , 'done' )`
- **THEN** both normalize to PostgreSQL's `= ANY (ARRAY[...])` form and compare equal

#### Scenario: Changed expressions differ

- **WHEN** the database holds `CHECK (amount >= 0)` and the desired expression is `amount > 0`
- **THEN** the normalized expressions differ

#### Scenario: Probes are added NOT VALID

- **WHEN** an expression is normalized against a table containing rows that violate it
- **THEN** normalization still succeeds, because the probe constraint is added `NOT VALID` and no row is validated

#### Scenario: The database is left unchanged

- **WHEN** `canonicalize_check_constraints` returns
- **THEN** the savepoint has been rolled back
- **AND** no probe constraint remains on the table

#### Scenario: Unusable expressions are omitted, not raised

- **WHEN** an expression references a column that does not exist, or the table cannot be altered
- **THEN** the affected constraint name is absent from the returned mapping
- **AND** a warning is logged
- **AND** no exception propagates to the caller

#### Scenario: Empty input short-circuits

- **WHEN** `expressions` is empty
- **THEN** an empty mapping is returned without opening a savepoint or issuing SQL

#### Scenario: Unqualified tables resolve through search_path

- **WHEN** `schema` is `None`
- **THEN** the table is resolved through the connection's `search_path`

### Requirement: Choose names for unnamed check constraints

The module SHALL provide a `choose_check_constraint_names(conn, *, schema, table_name, expressions)` function. It SHALL
return, for each expression in order, the name that PostgreSQL gives the expression when it is added without a name.

#### Scenario: Names follow the PostgreSQL rule

- **WHEN** the function is called for table `orders` with `["amount > 0", "qty <= amount", "1 = 1"]`
- **THEN** it returns `["orders_amount_check", "orders_check", "orders_check1"]`

#### Scenario: Existing and earlier names cause a suffix

- **WHEN** the table already holds `orders_amount_check` and the expressions are `["amount < 10", "amount <> 5"]`
- **THEN** it returns `["orders_amount_check1", "orders_amount_check2"]`

#### Scenario: Names of other tables in the schema cause a suffix

- **WHEN** table `other` in the same schema holds a constraint named `orders_amount_check`
- **THEN** the expression `amount > 0` on `orders` gets `orders_amount_check1`

#### Scenario: Reserved names cause a suffix

- **WHEN** `reserved` holds `orders_amount_check` and `orders_amount_check2`, and the expressions are
  `["amount > 0", "amount < 9"]`
- **THEN** it returns `["orders_amount_check1", "orders_amount_check3"]`

#### Scenario: The database is left unchanged

- **WHEN** the function returns
- **THEN** the savepoint has been rolled back
- **AND** no added constraint remains on the table
- **AND** rows that violate an expression do not cause an error, because each add is `NOT VALID`

#### Scenario: A rejected expression affects only its own entry

- **WHEN** one expression references a column that does not exist
- **THEN** its entry is `None` and a warning is logged
- **AND** the other entries hold their names

#### Scenario: A missing table gives no names

- **WHEN** the table does not exist
- **THEN** every entry is `None` and a warning is logged

#### Scenario: Empty input short-circuits

- **WHEN** the function is called with no expressions
- **THEN** it returns an empty sequence without using the connection

### Requirement: Check probes run on an empty TEMP copy

`canonicalize_check_constraints` and `choose_check_constraint_names` SHALL run each probe on an empty `TEMP` copy of the
table, created with `CREATE TEMP TABLE ... (LIKE ...)` inside a savepoint. Each probe SHALL run in its own nested
savepoint.

#### Scenario: An open reader does not block the probes

- **WHEN** another transaction holds `ACCESS SHARE` on the table and the probing connection sets `lock_timeout`
- **THEN** both functions return their results without waiting

#### Scenario: One rejected expression keeps the others

- **WHEN** `canonicalize_check_constraints` receives `{"bad": "qty > 0", "good": "amount >= 0"}` and `qty` does not
  exist
- **THEN** it returns `{"good": "amount >= 0::numeric"}`

#### Scenario: Colons and percent signs in literals

- **WHEN** an expression holds `'a :b'`, `'A%'`, or `q % 2`
- **THEN** the probe runs, because each colon that `text()` reads as a bind parameter is escaped

#### Scenario: An expression that the copy cannot resolve is tried on the real table

- **WHEN** an expression calls a function that takes the table's row type, such as `ok(o)`
- **THEN** the probe on the copy fails, and the function tries it once more on the real table
- **AND** that attempt waits at most one second for the lock, and the previous `lock_timeout` is restored afterward

#### Scenario: An unknown column is not tried on the real table

- **WHEN** an expression references a column that the table lacks
- **THEN** the function does not take a lock on the real table for it

#### Scenario: A blocked copy falls back to the real table

- **WHEN** a temporary relation with the table's name exists on the connection
- **THEN** the probes run on the real table

#### Scenario: A POSIX character class is not a bind parameter

- **WHEN** an expression holds `[[:alpha:]]`
- **THEN** the probe runs with the expression unchanged

#### Scenario: A connection without a transaction degrades

- **WHEN** the connection uses `AUTOCOMMIT`
- **THEN** a warning is logged and no result is returned, and no exception propagates

### Requirement: Parse GRANT statements into catalog form

The module SHALL provide `canonicalize_grants(conn, ddl)`. It SHALL parse each statement with postgast and return a
sequence of `GrantInfo` sorted by identity. It SHALL NOT execute the statements.

#### Scenario: Expansion

- **WHEN** `ddl` is `["GRANT SELECT, INSERT ON a, b TO x, PUBLIC"]`
- **THEN** the result holds eight `GrantInfo` rows, one per table, grantee, and privilege
- **AND** the grantee of `PUBLIC` is `"public"`

#### Scenario: Equal to the catalog after execution

- **WHEN** the same statements run against the database and `inspect_grants()` reads the result
- **THEN** `canonicalize_grants()` returns the same rows

#### Scenario: Unqualified existing table

- **WHEN** the `search_path` is `a, public`, the table `public.orders` exists, and a statement names `orders`
- **THEN** the row uses the schema `public`, which `to_regclass()` finds, as `GRANT` does

#### Scenario: Unqualified new table

- **WHEN** a statement names a table without a schema and no relation has that name
- **THEN** the row uses `current_schema()` of the connection

#### Scenario: Relation that is not a table

- **WHEN** a statement in the form `GRANT SELECT ON s` names an existing sequence, index, or composite type
- **THEN** `canonicalize_grants()` raises `ValueError` that names the kind of relation

#### Scenario: GRANTED BY and PUBLIC with grant option

- **WHEN** a statement has `GRANTED BY`, or gives `WITH GRANT OPTION` to `PUBLIC`
- **THEN** `canonicalize_grants()` raises `ValueError`

#### Scenario: ALL privileges

- **WHEN** a statement uses `ALL` or `ALL PRIVILEGES`
- **THEN** the rows hold each privilege in `aclexplode(acldefault(...))` for the object type on the connected server

#### Scenario: Session role keywords

- **WHEN** a grantee is `CURRENT_USER`, `CURRENT_ROLE`, or `SESSION_USER`
- **THEN** the row holds the role name that the connection reports for that keyword

#### Scenario: Duplicate grants

- **WHEN** two statements give the same privilege to the same role, and one uses `WITH GRANT OPTION`
- **THEN** the result holds one row with `grantable=True`

### Requirement: Privileges of ALL

The module SHALL provide `all_grant_privileges(conn)`. It SHALL return the privileges of `ALL` on the connected server,
for `"TABLE"` and for `"SCHEMA"`, from `acldefault()`.

#### Scenario: Schema privileges

- **WHEN** `all_grant_privileges(conn)` runs
- **THEN** the `"SCHEMA"` entry is `{"USAGE", "CREATE"}`

### Requirement: Targets declared with ALL

The module SHALL provide `parse_grants(conn, ddl)`. It SHALL return a `DeclaredGrants` with the grants of
`canonicalize_grants()` and the `(schema, object_type, name, grantee)` targets of `GRANT ALL [PRIVILEGES]` statements.

#### Scenario: ALL and a list

- **WHEN** `ddl` holds `GRANT ALL ON a TO x` and `GRANT SELECT, INSERT ON b TO x`
- **THEN** `all_privileges` holds the target of `a` for `x` and not the target of `b`

### Requirement: Canonicalize desired indexes through PostgreSQL

The module SHALL provide a `canonicalize_indexes(conn, *, schema, table_name, indexes)` function. The function creates
SQLAlchemy `Index` objects inside a savepoint and reads back their deparsed form. Then it rolls back the savepoint. It
returns a mapping of index name to `IndexInfo`.

#### Scenario: Round trip equality

- **WHEN** a metadata index matches an index in the catalog
- **THEN** the returned `IndexInfo` has the same `unique` and `shape` as the `inspect_indexes` result for that index

#### Scenario: Predicates are normalized

- **WHEN** a metadata index declares `postgresql_where=text("status IN ('a','b')")`
- **THEN** the returned shape contains the PostgreSQL form, `WHERE (status = ANY (ARRAY['a'::text, 'b'::text]))`

#### Scenario: The result compares directly with the catalog

- **WHEN** the returned mapping is compared with the `inspect_indexes` output for the same table
- **THEN** `schema` and `table_name` hold the values of the caller, not the values of the copy

#### Scenario: Empty input

- **WHEN** `indexes` is empty
- **THEN** the function returns an empty mapping and runs no DDL

### Requirement: Test on an empty temporary copy

The function SHALL create the test indexes on a `TEMP` copy of the target table, not on the target table.

#### Scenario: The real table does not change

- **WHEN** canonicalization runs against a table
- **THEN** each test index is created on a relation in the temporary schema of the connection
- **AND** no index is added to the real table, not even for a short time

#### Scenario: The copy reproduces the deparse context

- **WHEN** the function tests an index with expressions, operator classes, `INCLUDE`, `NULLS NOT DISTINCT`, or a `WHERE`
  predicate
- **THEN** the shape from the copy equals the shape that the same index gives on the real table

#### Scenario: Metadata with no explicit schema finds the copy

- **WHEN** the metadata table has no explicit schema
- **THEN** the compiled `CREATE INDEX` finds the copy, because the copy has the name of the table and PostgreSQL
  searches `pg_temp` first

#### Scenario: Metadata with an explicit schema finds the copy

- **WHEN** the metadata table has an explicit schema
- **THEN** the DDL runs under a `schema_translate_map` that changes that schema to `pg_temp`
- **AND** the DDL finds the copy

#### Scenario: The query reads both spellings of the temporary schema

- **WHEN** the server writes the table of the copy as `pg_temp.t` (PostgreSQL 15 and later) or as `pg_temp_3.t`
  (PostgreSQL 14)
- **THEN** the function removes the prefix and gets the same shape in both cases

#### Scenario: An unknown spelling is not guessed

- **WHEN** a test definition matches neither spelling
- **THEN** a warning is logged and the result does not contain that index
- **AND** the function does not return a partly stripped shape, because such a shape can never match a catalog shape

### Requirement: The savepoint leaves the database unchanged

The function SHALL roll back its savepoint. No test index and no copy remain after the function returns.

#### Scenario: No trace after canonicalization

- **WHEN** canonicalization completes, with or without failed indexes
- **THEN** the set of indexes on the target table does not change
- **AND** no relation remains in the temporary schema of the connection

### Requirement: The function omits bad indexes and does not raise

The function SHALL test each index separately. It omits an index that it cannot create from the result. It still
canonicalizes the other indexes.

#### Scenario: An index that SQLAlchemy cannot compile

- **WHEN** SQLAlchemy cannot render a metadata index to DDL, for example an expression whose type has no literal
  renderer
- **THEN** a warning is logged and the returned mapping does not contain that name
- **AND** the mapping contains the other indexes, because the function catches the compilation error together with the
  server errors

#### Scenario: A temporary relation already has the name of the copy

- **WHEN** a temporary relation on the connection already has the name of the target table
- **THEN** a warning that names this cause is logged and the function returns an empty mapping
- **AND** the existing temporary relation does not change

#### Scenario: One bad index among several

- **WHEN** one metadata index uses a function or column that does not exist
- **THEN** a warning is logged and the returned mapping does not contain that name
- **AND** the mapping contains the other indexes

#### Scenario: The copy cannot be created

- **WHEN** the creation of the temporary copy fails
- **THEN** a warning is logged and the function returns an empty mapping
- **AND** no exception propagates

### Requirement: Drop and execute again when CREATE OR REPLACE cannot apply

`canonicalize` SHALL execute each function statement and each view statement in its own nested savepoint. A function
statement can fail with SQLSTATE `42P13`, and a view statement can fail with SQLSTATE `42P16`. Then `canonicalize` SHALL
drop the existing object with `CASCADE` and execute the statement again. It SHALL then execute the earlier statements of
the same object type again. Every other error SHALL raise unchanged.

#### Scenario: View column removed

- **WHEN** the view `v AS SELECT a, b FROM t` exists and `view_ddl` declares `v AS SELECT a FROM t`
- **THEN** `canonicalize` does not raise
- **AND** the returned view `v` has the column `a` only
- **AND** the database still holds the old view after the call

#### Scenario: Function return type changed

- **WHEN** the function `f() RETURNS integer` exists and `function_ddl` declares `f() RETURNS bigint`
- **THEN** `canonicalize` does not raise

#### Scenario: The drop fails

- **WHEN** the drop of the existing object fails
- **THEN** `canonicalize` raises the original error of the statement

#### Scenario: Other errors

- **WHEN** a view statement fails with another SQLSTATE, for example an undefined column
- **THEN** `canonicalize` raises that error

### Requirement: Report the recreated objects

The module SHALL provide `canonicalize_details()`. It SHALL take the arguments of `canonicalize` and return a
`CanonicalDetails`. Its `state` field SHALL hold the `CanonicalState`. Its `recreated` field SHALL hold a set of
identities. The set SHALL hold each existing view and function that the drop or its cascade created again. A view
identity is `(schema, name)`. A function identity is `(schema, name, identity_args)`. `CanonicalState` SHALL keep three
fields.

#### Scenario: Only recreated objects

- **WHEN** the declared statements change view `v` with a removed column, add a column at the end of view `w`, and
  change the return type of function `f()`
- **THEN** the set is `{(schema, "v"), (schema, "f", "")}`

### Requirement: Declaration order of views does not matter

`canonicalize` SHALL execute the view statements in passes. A view statement that fails with SQLSTATE `42P01` SHALL wait
for the next pass. When a pass applies no statement, `canonicalize` SHALL raise the error of the first statement that
still fails. Every other error SHALL raise on the first pass.

#### Scenario: Dependent view declared first

- **WHEN** `view_ddl` declares `a_report AS SELECT x FROM z_base` before `z_base AS SELECT 1 AS x`
- **THEN** `canonicalize` does not raise

#### Scenario: Cascade drops a chain declared dependent view first

- **WHEN** views `a_top`, `b_mid`, and `c_low` form a chain, `view_ddl` declares them in that order, and `c_low` needs a
  drop
- **THEN** the drop of `c_low` with `CASCADE` removes `b_mid` and `a_top`
- **AND** `canonicalize` executes `b_mid` again before `a_top`, and does not raise

#### Scenario: Statement fails after the drop

- **WHEN** a view statement needs a drop, and the cascade removes a view that the new definition selects from
- **THEN** the nested savepoint rolls back, and the statement waits for the next pass

#### Scenario: Relation that no statement creates

- **WHEN** a view statement selects from a relation that no statement creates
- **THEN** `canonicalize` raises the PostgreSQL error of that statement

### Requirement: Report the desired view dependencies

`canonicalize_details()` SHALL return a `CanonicalDetails` with a `view_dependencies` field. The field SHALL hold the
edges that `inspect_view_dependencies` reads in the savepoint after the view statements run.

#### Scenario: Edges inside the savepoint

- **WHEN** `view_ddl` declares `a_report AS SELECT x FROM z_base` and `z_base AS SELECT 1 AS x`
- **THEN** `view_dependencies` holds `((schema, "a_report"), (schema, "z_base"))`

### Requirement: Canonicalize column defaults

The module SHALL provide `canonicalize_server_defaults(conn, *, schema, table_name, defaults, types=None)`. It SHALL
apply each default with `ALTER COLUMN ... SET DEFAULT` to an empty `TEMP` copy of the table in a savepoint. It SHALL
read each stored default with `pg_get_expr(adbin, adrelid)`. It SHALL then run `ROLLBACK TO SAVEPOINT`. For a column in
*types*, it SHALL change the column type of the copy before it sets the default. A default that PostgreSQL stores as no
default SHALL map to *None*. A default that PostgreSQL rejects SHALL be absent from the result.

#### Scenario: Round trip

- **WHEN** the defaults are `'{}'` on a `json` column, `nextval('s')`, `NULL`, and a call to a missing function
- **THEN** the result is `'{}'::json`, `nextval('s'::regclass)`, and *None*, and the missing function is absent
- **AND** the table has no default after the call
