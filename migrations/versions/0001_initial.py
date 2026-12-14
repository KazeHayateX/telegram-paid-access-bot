"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-14
"""
from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def _split_sql(sql: str) -> list[str]:
    """Split SQL script into statements, respecting $$ dollar-quoted blocks."""
    statements: list[str] = []
    buf: list[str] = []
    in_dollar = False
    i = 0
    while i < len(sql):
        if sql[i : i + 2] == "$$":
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        ch = sql[i]
        if ch == ";" and not in_dollar:
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def upgrade() -> None:
    schema = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
    sql = schema.read_text(encoding="utf-8")
    # asyncpg cannot execute multi-statement prepared statements; run one by one.
    for stmt in _split_sql(sql):
        upper = stmt.upper().strip()
        if upper in {"BEGIN", "COMMIT"}:
            continue
        op.execute(sa.text(stmt))


def downgrade() -> None:
    # Irreversible initial migration by design (drops would be destructive).
    pass
