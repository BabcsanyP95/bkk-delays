from pathlib import Path

from src.db import connect_db, insert_snapshots


def test_insert_snapshots_is_idempotent_per_snapshot_and_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "test.sqlite"
    conn = connect_db(db_path)
    try:
        rows = [
            (1797840000, "T1", "1950", 120),
            (1797840000, "T2", "1950", -15),
        ]
        inserted_first = insert_snapshots(conn, rows)
        assert inserted_first == 2

        # Azonos (observed_at_utc, trip_id) duplikátum -> INSERT OR IGNORE
        inserted_dup = insert_snapshots(conn, [(1797840000, "T1", "1950", 999)])
        assert inserted_dup == 0

        # Új snapshot -> be kell kerülnie
        inserted_next = insert_snapshots(conn, [(1797840100, "T1", "1950", 140)])
        assert inserted_next == 1

        total = conn.execute("SELECT COUNT(*) FROM delay_snapshots").fetchone()[0]
        assert total == 3
    finally:
        conn.close()