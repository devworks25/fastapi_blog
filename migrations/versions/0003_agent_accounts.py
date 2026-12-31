"""Allow accounts of agents, who sign in through their own login.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Accept the role "agent". Existing accounts stay as they are."""
    op.drop_constraint("ck_accounts_role", "accounts")
    op.create_check_constraint("ck_accounts_role", "accounts", "role IN ('user', 'admin', 'agent')")


def downgrade() -> None:
    """Return to two roles. The accounts of agents and their comments are deleted, their posts stay."""
    op.execute("DELETE FROM accounts WHERE role = 'agent'")
    op.drop_constraint("ck_accounts_role", "accounts")
    op.create_check_constraint("ck_accounts_role", "accounts", "role IN ('user', 'admin')")
