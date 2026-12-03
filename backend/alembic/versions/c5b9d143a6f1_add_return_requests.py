"""Add request direction and source order for client returns."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "c5b9d143a6f1"
down_revision: str | Sequence[str] | None = "74ecbca47dda"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "component_requests",
        sa.Column(
            "request_type",
            sa.String(length=16),
            server_default="ISSUE",
            nullable=False,
        ),
    )
    op.add_column(
        "component_requests",
        sa.Column("return_of_order_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_component_requests_return_of_order_id_orders",
        "component_requests",
        "orders",
        ["return_of_order_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_component_requests_request_type",
        "component_requests",
        ["request_type"],
    )
    op.create_index(
        "ix_component_requests_return_of_order_id",
        "component_requests",
        ["return_of_order_id"],
    )
    op.create_check_constraint(
        "ck_request_type_valid",
        "component_requests",
        "request_type IN ('ISSUE', 'RETURN')",
    )
    op.create_check_constraint(
        "ck_request_return_reference",
        "component_requests",
        "(request_type = 'RETURN' AND return_of_order_id IS NOT NULL) OR "
        "(request_type = 'ISSUE' AND return_of_order_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_request_return_reference", "component_requests", type_="check")
    op.drop_constraint("ck_request_type_valid", "component_requests", type_="check")
    op.drop_index("ix_component_requests_return_of_order_id", table_name="component_requests")
    op.drop_index("ix_component_requests_request_type", table_name="component_requests")
    op.drop_constraint(
        "fk_component_requests_return_of_order_id_orders",
        "component_requests",
        type_="foreignkey",
    )
    op.drop_column("component_requests", "return_of_order_id")
    op.drop_column("component_requests", "request_type")
