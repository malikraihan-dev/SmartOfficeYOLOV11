"""Copy the local SQLite data (smartoffice.db + instance/admin_auth.db) into PostgreSQL.

Dry run by default: it only reports what would be copied. Pass --apply to write.

    python backend/scripts/migrate_sqlite_to_postgres.py                 # dry run
    python backend/scripts/migrate_sqlite_to_postgres.py --apply         # copy

The PostgreSQL target comes from --postgres, or DATABASE_URL / SMARTOFFICE_DATABASE_URL
(backend/.env is read). The SQLite files are only read, never changed.

Safety: the copy runs in one transaction and is rolled back if any row count differs.
Data tables in PostgreSQL must be empty unless --replace is given (then they are emptied first).
Bootstrap rows that a fresh container creates on its own (the admins table, the room_ingest
singleton, sessions, login attempts) are replaced without --replace, so the SQLite accounts win.
Sessions, rate limits, login attempts and OAuth transactions are not copied: everyone signs in again.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from database import SERIAL_ID_TABLES, is_postgres_target, normalize_postgres_dsn, resolve_database_target  # noqa: E402

try:
    import psycopg2
    from psycopg2.extras import execute_values
except ImportError:  # pragma: no cover - reported at runtime
    psycopg2 = None

AUTH_TABLES = ["admins", "member_accounts", "member_audit", "member_blocks"]
TRANSIENT_TABLES = ["admin_sessions", "member_sessions", "auth_rate_limits", "login_attempts", "oauth_transactions"]
BOOTSTRAP_TABLES = {"admins", "room_ingest"}


def sqlite_tables(path: Path) -> list[str]:
    with sqlite3.connect(path) as db:
        return [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def read_table(path: Path, table: str) -> tuple[list[str], list[tuple]]:
    with sqlite3.connect(path) as db:
        columns = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
        quoted = ", ".join(f'"{column}"' for column in columns)
        rows = db.execute(f'SELECT {quoted} FROM "{table}"').fetchall()
    return columns, rows


def postgres_columns(cur, table: str) -> list[str]:
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (table,))
    return [row[0] for row in cur.fetchall()]


def count(cur, table: str) -> int:
    cur.execute(f'SELECT COUNT(*) FROM "{table}"')
    return cur.fetchone()[0]


def plan(data_db: Path, auth_db: Path) -> list[tuple[Path, str]]:
    jobs = [(data_db, table) for table in sqlite_tables(data_db)]
    available = set(sqlite_tables(auth_db)) if auth_db.is_file() else set()
    jobs += [(auth_db, table) for table in AUTH_TABLES if table in available]
    # Parents before children (member_blocks/member_sessions reference member_accounts).
    return sorted(jobs, key=lambda job: job[1] == "member_blocks")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sqlite", type=Path, default=BACKEND_DIR / "smartoffice.db")
    parser.add_argument("--auth-sqlite", type=Path, default=BACKEND_DIR / "instance" / "admin_auth.db")
    parser.add_argument("--postgres", help="PostgreSQL DSN; default DATABASE_URL")
    parser.add_argument("--apply", action="store_true", help="write the data (default is a dry run)")
    parser.add_argument("--replace", action="store_true", help="empty non-empty PostgreSQL data tables first")
    args = parser.parse_args()

    if psycopg2 is None:
        print("psycopg2 belum terpasang: pip install -r backend/requirements.txt")
        return 2
    target = args.postgres or resolve_database_target()
    if not target or not is_postgres_target(target):
        print("Target PostgreSQL tidak ditemukan. Isi DATABASE_URL di backend/.env atau pakai --postgres.")
        return 2
    if not args.sqlite.is_file():
        print(f"File SQLite tidak ditemukan: {args.sqlite}")
        return 2

    jobs = plan(args.sqlite, args.auth_sqlite)
    connection = psycopg2.connect(normalize_postgres_dsn(target))
    try:
        with connection, connection.cursor() as cur:
            blocked = []
            report = []
            for source, table in jobs:
                pg_cols = postgres_columns(cur, table)
                if not pg_cols:
                    report.append((table, None, None, "dilewati: tabel tidak ada di PostgreSQL"))
                    continue
                columns, rows = read_table(source, table)
                existing = count(cur, table)
                if existing and table not in BOOTSTRAP_TABLES and not args.replace:
                    blocked.append(f"{table} ({existing} baris)")
                report.append((table, len(rows), existing, ""))
            print(f"{'Tabel':<22}{'SQLite':>9}{'PostgreSQL':>12}")
            for table, rows, existing, note in report:
                print(f"{table:<22}{'' if rows is None else rows:>9}{'' if existing is None else existing:>12}  {note}")
            if blocked:
                print("\nPostgreSQL sudah berisi data di: " + ", ".join(blocked)
                      + ".\nTidak ada yang diubah. Jalankan ulang dengan --replace untuk mengosongkan tabel itu dulu.")
                return 1
            if not args.apply:
                print("\nDry run: tidak ada yang ditulis. Tambahkan --apply untuk menyalin.")
                return 0

            for table in TRANSIENT_TABLES:
                if postgres_columns(cur, table):
                    cur.execute(f'DELETE FROM "{table}"')
            for source, table in reversed(jobs):
                if postgres_columns(cur, table):
                    cur.execute(f'DELETE FROM "{table}"')
            for source, table in jobs:
                pg_cols = set(postgres_columns(cur, table))
                if not pg_cols:
                    continue
                columns, rows = read_table(source, table)
                keep = [i for i, column in enumerate(columns) if column in pg_cols]
                names = ", ".join(f'"{columns[i]}"' for i in keep)
                if rows:
                    execute_values(cur, f'INSERT INTO "{table}" ({names}) VALUES %s',
                                   [tuple(row[i] for i in keep) for row in rows], page_size=1000)
                if count(cur, table) != len(rows):
                    raise RuntimeError(f"Jumlah baris {table} tidak cocok setelah disalin; semua perubahan dibatalkan.")
                if table in SERIAL_ID_TABLES:
                    cur.execute(f"""SELECT setval(pg_get_serial_sequence('"{table}"', 'id'),
                        COALESCE((SELECT MAX(id) FROM "{table}"), 1), (SELECT MAX(id) FROM "{table}") IS NOT NULL)""")
            print("\nSelesai: semua tabel disalin dan jumlah barisnya cocok. Sesi lama dihapus; semua akun perlu masuk lagi.")
            return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
