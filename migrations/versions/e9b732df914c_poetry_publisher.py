"""Pair a single poetry publisher. The private signing key stays on the client."""
from alembic import op
import sqlalchemy as sa

revision = "e9b732df914c"
down_revision = "d8e2a604b731"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "poetry_publisher",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_key", sa.String(64), nullable=False),
        sa.Column("last_stamp", sa.BigInteger(), server_default="0", nullable=False),
        sa.CheckConstraint("id = 1", name="ck_one_poetry_publisher"),
    )


def downgrade():
    op.drop_table("poetry_publisher")
