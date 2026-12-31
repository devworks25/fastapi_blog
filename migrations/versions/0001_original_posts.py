"""Adopt the original posts table, or create it in a new database.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the original posts table unless the first version of the app already did."""
    if sa.inspect(op.get_bind()).has_table("posts"):
        return
    op.create_table(
        "posts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("published", sa.Boolean, nullable=False, server_default=sa.text("TRUE")),
        sa.Column("author", sa.String),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("image", sa.String),
    )


def downgrade() -> None:
    """Leave the table in place, because it may hold posts from before Alembic was used."""
