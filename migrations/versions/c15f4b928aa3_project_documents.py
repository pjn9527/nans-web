"""Store self-contained HTML documents independently of project metadata.

Revision ID: c15f4b928aa3
Revises: b738d42ecf91
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB

revision = "c15f4b928aa3"
down_revision = "b738d42ecf91"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "project_document",
        sa.Column("token", sa.String(32), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("data", sa.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False),
    )
    op.create_index("ix_project_document_project_id", "project_document", ["project_id"])


def downgrade():
    op.drop_table("project_document")
