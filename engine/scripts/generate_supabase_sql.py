"""Compile the SQLAlchemy schema into the Supabase migration file.

    python scripts/generate_supabase_sql.py  ->  supabase/migrations/20261129000000_init.sql
"""

from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from sportsintel.db.schema import Base

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "supabase" / "migrations" / "20261129000000_init.sql"

HEADER = """-- Sports Intelligence Engine — initial schema (generated; do not edit by hand).
-- Source of truth: engine/sportsintel/db/schema.py  |  regenerate: python engine/scripts/generate_supabase_sql.py
-- Apply in Supabase: Dashboard -> SQL Editor -> paste & run, or `supabase db push`.

"""

from sportsintel.db.integrity import INTEGRITY_SQL

FOOTER = INTEGRITY_SQL


def main() -> None:
    d = postgresql.dialect()
    parts = [HEADER]
    for t in Base.metadata.sorted_tables:
        ddl = str(CreateTable(t, if_not_exists=True).compile(dialect=d)).strip()
        parts.append(ddl + ";\n")
        for ix in t.indexes:
            parts.append(str(CreateIndex(ix, if_not_exists=True).compile(dialect=d)).strip() + ";\n")
    parts.append(FOOTER)
    for t in Base.metadata.sorted_tables:
        parts.append(f"alter table {t.name} enable row level security;\n")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
