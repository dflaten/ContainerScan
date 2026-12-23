"""Rename containers.colour to containers.color.

Revision ID: 0009_rename_container_color
Revises: 0008_color_options
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op


revision = "0009_rename_container_color"
down_revision = "0008_color_options"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Rename the container color column to match American English."""
    op.alter_column("containers", "colour", new_column_name="color")


def downgrade() -> None:
    """Restore the previous column name."""
    op.alter_column("containers", "color", new_column_name="colour")
