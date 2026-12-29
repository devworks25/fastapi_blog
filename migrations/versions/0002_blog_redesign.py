"""Add accounts, tags and comments, and upgrade posts without losing any.

Revision ID: 0002
Revises: 0001
"""

import re
import unicodedata

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def slugifyTitle(title: str, postId: int, takenSlugs: set[str]) -> str:
    """Turn an existing title into a unique web address part.

    Args:
        title: The post title.
        postId: The post ID, added when the title alone is not unique.
        takenSlugs: Slugs already used. The new slug is added to it.

    Returns:
        A slug that no other post has.
    """
    asciiTitle = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", asciiTitle)[:180].strip("-")
    if not slug:
        letters = [letter if unicodedata.category(letter)[0] in "LMN" else "-" for letter in title.lower()]
        slug = re.sub(r"-+", "-", "".join(letters))[:180].strip("-") or f"post-{postId}"
    while slug in takenSlugs:
        slug = f"{slug}-{postId}"
    takenSlugs.add(slug)
    return slug


def upgrade() -> None:
    """Create the new tables and convert each existing post in place."""
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("issuer", sa.String(300), nullable=False),
        sa.Column("okta_user_id", sa.String(100), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("role", "issuer", "okta_user_id", name="uq_accounts_identity"),
        sa.CheckConstraint("role IN ('user', 'admin')", name="ck_accounts_role"),
    )
    op.create_table(
        "tags",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
    )

    op.alter_column("posts", "author", new_column_name="author_name")
    op.alter_column("posts", "image", new_column_name="cover_image")
    op.add_column("posts", sa.Column("slug", sa.String(220)))
    op.add_column("posts", sa.Column("summary", sa.String(400), server_default="", nullable=False))
    op.add_column("posts", sa.Column("status", sa.String(10), server_default="draft", nullable=False))
    op.add_column("posts", sa.Column("published_at", sa.DateTime(timezone=True)))
    op.add_column("posts", sa.Column("author_account_id", sa.Integer))

    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE posts SET created_at = COALESCE(created_at, updated_at, now()), "
            "updated_at = COALESCE(updated_at, created_at, now())"
        )
    )
    connection.execute(
        sa.text("UPDATE posts SET status = 'published', published_at = created_at WHERE published")
    )
    takenSlugs: set[str] = set()
    for post in connection.execute(sa.text("SELECT id, title FROM posts ORDER BY id")).all():
        connection.execute(
            sa.text("UPDATE posts SET slug = :slug WHERE id = :id"),
            {"slug": slugifyTitle(post.title, post.id, takenSlugs), "id": post.id},
        )

    op.alter_column("posts", "slug", nullable=False)
    op.alter_column("posts", "created_at", nullable=False)
    op.alter_column("posts", "updated_at", nullable=False)
    op.drop_column("posts", "published")
    op.create_unique_constraint("posts_slug_key", "posts", ["slug"])
    op.create_check_constraint("ck_posts_status", "posts", "status IN ('draft', 'published')")
    op.create_foreign_key(
        "posts_author_account_id_fkey",
        "posts",
        "accounts",
        ["author_account_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_posts_author_account_id", "posts", ["author_account_id"])
    op.create_index("ix_posts_status_published_at", "posts", ["status", "published_at"])

    op.create_table(
        "post_tags",
        sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.Integer, sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_post_tags_tag_id", "post_tags", ["tag_id"])
    op.create_table(
        "comments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("is_hidden", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_comments_post_id", "comments", ["post_id"])
    op.create_index("ix_comments_account_id", "comments", ["account_id"])


def downgrade() -> None:
    """Return posts to the original layout. Accounts, tags and comments are deleted."""
    op.drop_table("comments")
    op.drop_table("post_tags")
    op.add_column("posts", sa.Column("published", sa.Boolean, server_default=sa.text("TRUE"), nullable=False))
    op.execute("UPDATE posts SET published = (status = 'published')")
    op.drop_index("ix_posts_status_published_at", "posts")
    op.drop_constraint("ck_posts_status", "posts")
    for column in ("author_account_id", "published_at", "status", "summary", "slug"):
        op.drop_column("posts", column)
    op.alter_column("posts", "cover_image", new_column_name="image")
    op.alter_column("posts", "author_name", new_column_name="author")
    op.drop_table("tags")
    op.drop_table("accounts")
