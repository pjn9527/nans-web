"""Add a read-only poetry collection to the website.

Revision ID: d8e2a604b731
Revises: c15f4b928aa3
"""
from alembic import op
import sqlalchemy as sa

revision = "d8e2a604b731"
down_revision = "c15f4b928aa3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "poem",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("pattern", sa.Text(), server_default="", nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("translation", sa.Text(), server_default="", nullable=False),
        sa.Column("display_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint("language IN ('zh', 'en')", name="ck_poem_language"),
        sa.CheckConstraint("trim(title) <> '' AND trim(author) <> '' AND trim(content) <> ''",
                           name="ck_poem_text"),
    )


def downgrade():
    op.drop_table("poem")
