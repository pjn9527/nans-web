"""Store editable project pages, order and project-owned images.

Revision ID: b738d42ecf91
Revises: a32e975c3d2e
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB

revision = "b738d42ecf91"
down_revision = "a32e975c3d2e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("project", sa.Column("display_order", sa.Integer(), server_default="0", nullable=False))
    op.add_column("project", sa.Column("page_content", sa.JSON(none_as_null=True), nullable=True))
    op.create_table(
        "project_image",
        sa.Column("token", sa.String(32), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mime", sa.String(32), nullable=False),
        sa.Column("data", sa.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False),
    )
    op.create_index("ix_project_image_project_id", "project_image", ["project_id"])


def downgrade():
    op.drop_table("project_image")
    with op.batch_alter_table("project") as batch:
        batch.drop_column("page_content")
        batch.drop_column("display_order")
