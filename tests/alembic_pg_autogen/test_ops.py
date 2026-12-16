from __future__ import annotations

from typing import Final

from alembic.operations.ops import CreateCheckConstraintOp, DropConstraintOp, MigrateOperation
from sqlalchemy import CheckConstraint, Column, MetaData, String, Table
from sqlalchemy.sql.elements import conv

from alembic_pg_autogen import (
    CreateCheckConstraintNotValidOp,
    CreateCheckConstraintTextOp,
    CreateFunctionOp,
    CreateTriggerOp,
    CreateViewOp,
    DropCheckConstraintOp,
    DropFunctionOp,
    DropTriggerOp,
    DropViewOp,
    FunctionInfo,
    NoOp,
    ReplaceFunctionOp,
    ReplaceTriggerOp,
    ReplaceViewOp,
    TriggerInfo,
    ValidateConstraintOp,
    ViewInfo,
)

FN_A: Final = FunctionInfo("public", "my_fn", "integer", "CREATE FUNCTION …")
FN_B: Final = FunctionInfo("audit", "log_change", "", "CREATE FUNCTION … v2")
TRG_A: Final = TriggerInfo("public", "orders", "audit_trg", "CREATE TRIGGER …")
TRG_B: Final = TriggerInfo("public", "events", "notify_trg", "CREATE TRIGGER … v2")
VIEW_A: Final = ViewInfo("public", "active_users", "CREATE OR REPLACE VIEW public.active_users AS SELECT 1")
VIEW_B: Final = ViewInfo("reporting", "monthly_summary", "CREATE OR REPLACE VIEW reporting.monthly_summary AS SELECT 2")


class TestCreateCheckConstraintTextOp:
    def test_colons_of_bind_parameters_are_escaped(self):
        op = CreateCheckConstraintTextOp("ck", "o", "code IN ('a :b') AND amount >= 0::numeric")

        assert isinstance(op.condition, str)
        assert op.condition == "code IN ('a \\:b') AND amount >= 0::numeric"

    def test_posix_character_class_is_not_escaped(self):
        op = CreateCheckConstraintTextOp("ck", "o", "a ~ '^[[:alpha:]]+$'")

        assert isinstance(op.condition, str)
        assert op.condition == "a ~ '^[[:alpha:]]+$'"

    def test_to_constraint_compiles_the_original_text(self):
        op = CreateCheckConstraintTextOp("ck", "o", "code IN ('a :b')")

        constraint = op.to_constraint()

        assert isinstance(constraint, CheckConstraint)
        assert str(constraint.sqltext.compile()) == "code IN ('a :b')"

    def test_is_an_alembic_check_constraint_add(self):
        op = CreateCheckConstraintTextOp("ck", "o", "x > 0")

        assert isinstance(op, CreateCheckConstraintOp)
        assert isinstance(op.reverse(), DropConstraintOp)


class TestDropCheckConstraintOp:
    def test_is_an_alembic_check_drop(self):
        op = DropCheckConstraintOp("ck", "o", "code LIKE 'A%'", schema="sales")

        assert isinstance(op, DropConstraintOp)
        assert (op.constraint_name, op.table_name, op.constraint_type, op.schema) == ("ck", "o", "check", "sales")

    def test_reverse_restores_the_catalog_text(self):
        reverse = DropCheckConstraintOp("ck", "o", "code IN ('a :b')", schema="sales").reverse()

        assert type(reverse) is CreateCheckConstraintTextOp
        assert (reverse.constraint_name, reverse.table_name, reverse.schema) == ("ck", "o", "sales")
        assert isinstance(reverse.condition, str)
        assert reverse.condition == "code IN ('a \\:b')"

    def test_name_is_marked_final(self):
        """Alembic renders a ``conv`` name as ``op.f()``, so a naming convention does not apply to it again."""
        op = DropCheckConstraintOp("ck_o_foo", "o", "a > 0")

        assert isinstance(op.constraint_name, conv)
        assert isinstance(op.reverse().constraint_name, conv)
        assert op.reverse().constraint_name == "ck_o_foo"

    def test_reverse_of_a_not_valid_constraint_is_not_valid(self):
        reverse = DropCheckConstraintOp("ck", "o", "x > 0", validated=False).reverse()

        assert type(reverse) is CreateCheckConstraintNotValidOp

    def test_to_constraint_uses_the_catalog_text(self):
        constraint = DropCheckConstraintOp("ck", "o", "x > 0").to_constraint()

        assert isinstance(constraint, CheckConstraint)
        assert constraint.name == "ck"


class TestCreateFunctionOp:
    def test_stores_desired(self):
        op = CreateFunctionOp(FN_A)
        assert op.desired is FN_A

    def test_reverse_is_drop(self):
        op = CreateFunctionOp(FN_A)
        rev = op.reverse()
        assert isinstance(rev, DropFunctionOp)
        assert rev.current is FN_A

    def test_to_diff_tuple(self):
        op = CreateFunctionOp(FN_A)
        assert op.to_diff_tuple() == ("create_function", "public", "my_fn", "integer")

    def test_extends_migrate_operation(self):
        assert issubclass(CreateFunctionOp, MigrateOperation)


class TestReplaceFunctionOp:
    def test_stores_current_and_desired(self):
        op = ReplaceFunctionOp(FN_A, FN_B)
        assert op.current is FN_A
        assert op.desired is FN_B

    def test_reverse_swaps(self):
        op = ReplaceFunctionOp(FN_A, FN_B)
        rev = op.reverse()
        assert isinstance(rev, ReplaceFunctionOp)
        assert rev.current is FN_B
        assert rev.desired is FN_A

    def test_to_diff_tuple(self):
        op = ReplaceFunctionOp(FN_A, FN_B)
        assert op.to_diff_tuple() == ("replace_function", "audit", "log_change", "")

    def test_extends_migrate_operation(self):
        assert issubclass(ReplaceFunctionOp, MigrateOperation)


class TestDropFunctionOp:
    def test_stores_current(self):
        op = DropFunctionOp(FN_A)
        assert op.current is FN_A

    def test_reverse_is_create(self):
        op = DropFunctionOp(FN_A)
        rev = op.reverse()
        assert isinstance(rev, CreateFunctionOp)
        assert rev.desired is FN_A

    def test_reverse_keeps_recreate(self):
        rev = DropFunctionOp(FN_A, recreate=True).reverse()
        assert rev.recreate
        assert rev.reverse().recreate

    def test_to_diff_tuple(self):
        op = DropFunctionOp(FunctionInfo("public", "old_fn", "text", "…"))
        assert op.to_diff_tuple() == ("drop_function", "public", "old_fn", "text")

    def test_extends_migrate_operation(self):
        assert issubclass(DropFunctionOp, MigrateOperation)


class TestCreateTriggerOp:
    def test_stores_desired(self):
        op = CreateTriggerOp(TRG_A)
        assert op.desired is TRG_A

    def test_reverse_is_drop(self):
        op = CreateTriggerOp(TRG_A)
        rev = op.reverse()
        assert isinstance(rev, DropTriggerOp)
        assert rev.current is TRG_A

    def test_to_diff_tuple(self):
        op = CreateTriggerOp(TRG_A)
        assert op.to_diff_tuple() == ("create_trigger", "public", "orders", "audit_trg")

    def test_extends_migrate_operation(self):
        assert issubclass(CreateTriggerOp, MigrateOperation)


class TestReplaceTriggerOp:
    def test_stores_current_and_desired(self):
        op = ReplaceTriggerOp(TRG_A, TRG_B)
        assert op.current is TRG_A
        assert op.desired is TRG_B

    def test_reverse_swaps(self):
        op = ReplaceTriggerOp(TRG_A, TRG_B)
        rev = op.reverse()
        assert isinstance(rev, ReplaceTriggerOp)
        assert rev.current is TRG_B
        assert rev.desired is TRG_A

    def test_to_diff_tuple(self):
        op = ReplaceTriggerOp(TRG_A, TRG_B)
        assert op.to_diff_tuple() == ("replace_trigger", "public", "events", "notify_trg")

    def test_extends_migrate_operation(self):
        assert issubclass(ReplaceTriggerOp, MigrateOperation)


class TestDropTriggerOp:
    def test_stores_current(self):
        op = DropTriggerOp(TRG_A)
        assert op.current is TRG_A

    def test_reverse_is_create(self):
        op = DropTriggerOp(TRG_A)
        rev = op.reverse()
        assert isinstance(rev, CreateTriggerOp)
        assert rev.desired is TRG_A

    def test_to_diff_tuple(self):
        op = DropTriggerOp(TriggerInfo("public", "users", "old_trg", "…"))
        assert op.to_diff_tuple() == ("drop_trigger", "public", "users", "old_trg")

    def test_extends_migrate_operation(self):
        assert issubclass(DropTriggerOp, MigrateOperation)


class TestCreateViewOp:
    def test_stores_desired(self):
        op = CreateViewOp(VIEW_A)
        assert op.desired is VIEW_A

    def test_reverse_is_drop(self):
        op = CreateViewOp(VIEW_A)
        rev = op.reverse()
        assert isinstance(rev, DropViewOp)
        assert rev.current is VIEW_A

    def test_to_diff_tuple(self):
        op = CreateViewOp(VIEW_A)
        assert op.to_diff_tuple() == ("create_view", "public", "active_users")

    def test_extends_migrate_operation(self):
        assert issubclass(CreateViewOp, MigrateOperation)


class TestReplaceViewOp:
    def test_stores_current_and_desired(self):
        op = ReplaceViewOp(VIEW_A, VIEW_B)
        assert op.current is VIEW_A
        assert op.desired is VIEW_B

    def test_reverse_swaps(self):
        op = ReplaceViewOp(VIEW_A, VIEW_B)
        rev = op.reverse()
        assert isinstance(rev, ReplaceViewOp)
        assert rev.current is VIEW_B
        assert rev.desired is VIEW_A

    def test_to_diff_tuple(self):
        op = ReplaceViewOp(VIEW_A, VIEW_B)
        assert op.to_diff_tuple() == ("replace_view", "reporting", "monthly_summary")

    def test_extends_migrate_operation(self):
        assert issubclass(ReplaceViewOp, MigrateOperation)


class TestDropViewOp:
    def test_stores_current(self):
        op = DropViewOp(VIEW_A)
        assert op.current is VIEW_A

    def test_reverse_is_create(self):
        op = DropViewOp(VIEW_A)
        rev = op.reverse()
        assert isinstance(rev, CreateViewOp)
        assert rev.desired is VIEW_A

    def test_reverse_keeps_recreate(self):
        rev = DropViewOp(VIEW_A, recreate=True).reverse()
        assert rev.recreate
        assert rev.reverse().recreate

    def test_to_diff_tuple(self):
        op = DropViewOp(ViewInfo("public", "old_view", "…"))
        assert op.to_diff_tuple() == ("drop_view", "public", "old_view")

    def test_extends_migrate_operation(self):
        assert issubclass(DropViewOp, MigrateOperation)


class TestReverseRoundtrip:
    """Verify that reverse().reverse() produces an equivalent op."""

    def test_create_function_roundtrip(self):
        op = CreateFunctionOp(FN_A)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, CreateFunctionOp)
        assert roundtripped.desired is FN_A

    def test_replace_function_roundtrip(self):
        op = ReplaceFunctionOp(FN_A, FN_B)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, ReplaceFunctionOp)
        assert roundtripped.current is FN_A
        assert roundtripped.desired is FN_B

    def test_drop_function_roundtrip(self):
        op = DropFunctionOp(FN_A)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, DropFunctionOp)
        assert roundtripped.current is FN_A

    def test_create_trigger_roundtrip(self):
        op = CreateTriggerOp(TRG_A)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, CreateTriggerOp)
        assert roundtripped.desired is TRG_A

    def test_replace_trigger_roundtrip(self):
        op = ReplaceTriggerOp(TRG_A, TRG_B)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, ReplaceTriggerOp)
        assert roundtripped.current is TRG_A
        assert roundtripped.desired is TRG_B

    def test_drop_trigger_roundtrip(self):
        op = DropTriggerOp(TRG_A)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, DropTriggerOp)
        assert roundtripped.current is TRG_A

    def test_create_view_roundtrip(self):
        op = CreateViewOp(VIEW_A)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, CreateViewOp)
        assert roundtripped.desired is VIEW_A

    def test_replace_view_roundtrip(self):
        op = ReplaceViewOp(VIEW_A, VIEW_B)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, ReplaceViewOp)
        assert roundtripped.current is VIEW_A
        assert roundtripped.desired is VIEW_B

    def test_drop_view_roundtrip(self):
        op = DropViewOp(VIEW_A)
        roundtripped = op.reverse().reverse()
        assert isinstance(roundtripped, DropViewOp)
        assert roundtripped.current is VIEW_A


class TestNoOperationRegistration:
    """Importing _ops should NOT register op.* methods on Operations."""

    def test_no_create_function_method(self):
        from alembic.operations.base import Operations

        assert not hasattr(Operations, "create_function")

    def test_no_drop_trigger_method(self):
        from alembic.operations.base import Operations

        assert not hasattr(Operations, "drop_trigger")

    def test_no_create_view_method(self):
        from alembic.operations.base import Operations

        assert not hasattr(Operations, "create_view")


class TestValidateConstraintOp:
    def test_stores_fields(self):
        op = ValidateConstraintOp("ck_orders_status", "orders", schema="sales")
        assert op.constraint_name == "ck_orders_status"
        assert op.table_name == "orders"
        assert op.schema == "sales"

    def test_schema_defaults_to_none(self):
        assert ValidateConstraintOp("ck_orders_status", "orders").schema is None

    def test_reverse_is_a_noop_that_names_the_constraint(self):
        rev = ValidateConstraintOp("ck_orders_status", "orders", schema="sales").reverse()
        assert isinstance(rev, NoOp)
        assert "ck_orders_status" in rev.reason
        assert "sales.orders" in rev.reason
        assert "NOT VALID" in rev.reason

    def test_to_diff_tuple(self):
        op = ValidateConstraintOp("ck_orders_status", "orders", schema="public")
        assert op.to_diff_tuple() == ("validate_constraint", "public", "orders", "ck_orders_status")

    def test_extends_migrate_operation(self):
        assert issubclass(ValidateConstraintOp, MigrateOperation)


class TestCreateCheckConstraintNotValidOp:
    def test_forces_the_not_valid_keyword(self):
        op = CreateCheckConstraintNotValidOp("ck_orders_status", "orders", "status IN ('a')")
        assert op.kw["postgresql_not_valid"] is True
        assert op.to_constraint().dialect_options["postgresql"]["not_valid"] is True

    def test_overrides_an_explicit_false(self):
        op = CreateCheckConstraintNotValidOp("ck", "orders", "status IN ('a')", postgresql_not_valid=False)
        assert op.kw["postgresql_not_valid"] is True

    def test_defaults(self):
        op = CreateCheckConstraintNotValidOp("ck", "orders", "status IN ('a')")
        assert op.column is None
        assert op.removed_values == ()
        assert op.schema is None

    def test_removed_values_become_a_tuple(self):
        op = CreateCheckConstraintNotValidOp("ck", "orders", "status IN ('a')", column="status", removed_values=["b"])
        assert op.column == "status"
        assert op.removed_values == ("b",)

    def test_from_constraint(self):
        table = Table("orders", MetaData(schema="sales"), Column("status", String(16)))
        constraint = CheckConstraint("status IN ('a')", name="ck_orders_status", table=table)

        op = CreateCheckConstraintNotValidOp.from_constraint(constraint, column="status", removed_values=("b", "c"))

        assert isinstance(op, CreateCheckConstraintNotValidOp)
        assert op.constraint_name == "ck_orders_status"
        assert op.table_name == "orders"
        assert op.schema == "sales"
        assert op.kw["postgresql_not_valid"] is True
        assert op.column == "status"
        assert op.removed_values == ("b", "c")

    def test_reverse_is_a_drop(self):
        rev = CreateCheckConstraintNotValidOp("ck_orders_status", "orders", "status IN ('a')").reverse()
        assert isinstance(rev, DropConstraintOp)
        assert rev.constraint_name == "ck_orders_status"
        assert rev.table_name == "orders"

    def test_extends_alembics_op(self):
        assert issubclass(CreateCheckConstraintNotValidOp, CreateCheckConstraintOp)


class TestNoOp:
    def test_stores_reason(self):
        assert NoOp("nothing to undo").reason == "nothing to undo"

    def test_reverse_keeps_the_reason(self):
        rev = NoOp("nothing to undo").reverse()
        assert isinstance(rev, NoOp)
        assert rev.reason == "nothing to undo"

    def test_to_diff_tuple(self):
        assert NoOp("nothing to undo").to_diff_tuple() == ("noop", "nothing to undo")

    def test_extends_migrate_operation(self):
        assert issubclass(NoOp, MigrateOperation)
