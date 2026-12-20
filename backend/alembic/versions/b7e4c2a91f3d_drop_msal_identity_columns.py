"""Drop MSAL identity columns; operators are keyed by Clerk subject.

Revision ID: b7e4c2a91f3d
Revises: 4d2a7c9f6b10
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7e4c2a91f3d"
down_revision: Union[str, None] = "4d2a7c9f6b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_IDENTITY_COLUMNS = {"auth_provider", "auth_tenant_id", "auth_subject"}


def upgrade() -> None:
    bind = op.get_bind()
    unlinked = bind.execute(sa.text(
        "SELECT service_no FROM operators WHERE auth_provider <> 'clerk' ORDER BY service_no"
    )).scalars().all()
    if unlinked:
        raise RuntimeError(
            "Operators still linked to a non-Clerk identity: " + ", ".join(unlinked)
            + ". Relink each before upgrading: UPDATE operators SET auth_subject='<clerk user id>', "
            "auth_provider='clerk', auth_tenant_id='' WHERE service_no='<service no>';"
        )
    # The composite constraint was created unnamed (MySQL named it after its first column).
    for constraint in sa.inspect(bind).get_unique_constraints("operators"):
        if set(constraint["column_names"]) == LEGACY_IDENTITY_COLUMNS:
            op.drop_constraint(constraint["name"], "operators", type_="unique")
    op.drop_column("operators", "auth_tenant_id")
    op.drop_column("operators", "auth_provider")
    op.create_unique_constraint("uq_operators_auth_subject", "operators", ["auth_subject"])


def downgrade() -> None:
    op.drop_constraint("uq_operators_auth_subject", "operators", type_="unique")
    op.add_column("operators", sa.Column("auth_provider", sa.String(20), server_default="clerk", nullable=False))
    op.add_column("operators", sa.Column("auth_tenant_id", sa.String(255), server_default="", nullable=False))
    op.create_unique_constraint(
        "uq_operators_provider_tenant_subject", "operators", ["auth_provider", "auth_tenant_id", "auth_subject"]
    )
