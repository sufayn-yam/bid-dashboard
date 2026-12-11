
import sqlite3
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "migration_inputs" / "database_schemas"
OUTPUT.mkdir(parents=True, exist_ok=True)

DATABASES = [
    "data/bid_search/search.sqlite3",
    "data/bid_search/api_state.sqlite3",
    "data/bid_search/usa_api_state.sqlite3",
    "data/bid_search/offer_evidence.sqlite3",
    "data/bid_search/usa_research.sqlite3",
    "data/award_recovery/recovery.sqlite3",
    "data/amafhh/research/usa.sqlite3",
]

# Set to False if counting large tables takes too long.
INCLUDE_ROW_COUNTS = True


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


for relative_path in DATABASES:

    db_path = ROOT / relative_path

    if not db_path.exists():
        print(f"[SKIPPED] {relative_path}")
        continue

    report_name = (
        relative_path.replace("/", "__")
        + "_schema.txt"
    )

    report_path = OUTPUT / report_name
    conn = None

    print(f"\n[INSPECTING] {relative_path}")

    try:
        conn = sqlite3.connect(
            db_path.resolve().as_uri() + "?mode=ro",
            uri=True
        )

        conn.execute("PRAGMA query_only = ON")
        cursor = conn.cursor()

        with report_path.open(
            "w", encoding="utf-8"
        ) as report:

            def write(text=""):
                report.write(str(text) + "\n")

            write("=" * 75)
            write("DATABASE SCHEMA REPORT")
            write("=" * 75)
            write(f"Database: {relative_path}")
            write(f"Generated: {datetime.now()}")
            write(
                f"Size: "
                f"{db_path.stat().st_size / 1024**2:,.2f} MB"
            )
            write(f"SQLite version: {sqlite3.sqlite_version}")

            version = cursor.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            write(f"Schema user version: {version}")

            objects = cursor.execute("""
                SELECT type, name, tbl_name, sql
                FROM sqlite_master
                WHERE name NOT LIKE 'sqlite_%'
                ORDER BY type, name
            """).fetchall()

            # SQLite table_list identifies FTS shadow tables.
            try:
                table_types = {
                    row[1]: row[2]
                    for row in cursor.execute(
                        "PRAGMA table_list"
                    ).fetchall()
                }
            except sqlite3.DatabaseError:
                table_types = {}

            for obj_type, name, table_name, sql in objects:

                write("\n" + "=" * 75)
                write(f"Type: {obj_type}")
                write(f"Name: {name}")
                write(f"Associated table: {table_name}")

                write("\nSQL DEFINITION:")
                write(sql or "Internal definition")

                if obj_type != "table":
                    continue

                quoted = quote_identifier(name)

                write("\nCOLUMNS:")
                write(
                    "CID | Name | Type | Not Null | "
                    "Default | Primary Key"
                )

                for col in cursor.execute(
                    f"PRAGMA table_info({quoted})"
                ).fetchall():
                    write(col)

                write("\nFOREIGN KEYS:")

                for fk in cursor.execute(
                    f"PRAGMA foreign_key_list({quoted})"
                ).fetchall():
                    write(fk)

                write("\nINDEXES:")

                for idx in cursor.execute(
                    f"PRAGMA index_list({quoted})"
                ).fetchall():
                    write(idx)

                    index_name = quote_identifier(idx[1])

                    for index_col in cursor.execute(
                        f"PRAGMA index_info({index_name})"
                    ).fetchall():
                        write(f"    {index_col}")

                if (
                    INCLUDE_ROW_COUNTS
                    and table_types.get(name)
                    not in ("shadow", "virtual")
                ):
                    try:
                        count = cursor.execute(
                            f"SELECT COUNT(*) FROM {quoted}"
                        ).fetchone()[0]

                        write(f"\nROW COUNT: {count:,}")

                    except sqlite3.DatabaseError as e:
                        write(f"Row count unavailable: {e}")

        print(f"[SUCCESS] {report_name}")

    except Exception as e:
        print(f"[ERROR] {relative_path}: {e}")

    finally:
        if conn is not None:
            conn.close()

print("\nDatabase schema export completed.")
print(f"Output: {OUTPUT}")
