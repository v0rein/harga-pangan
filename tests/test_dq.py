import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import duckdb
from hp.dq import check, log_run
from hp.store import TABLES, open_state

T0 = datetime(2026, 11, 1, 10, 0)
NOW = datetime(2026, 12, 1, 10, 0)
D = date(2026, 11, 26)

def fresh():
    tmp = tempfile.TemporaryDirectory()
    return tmp, open_state(Path(tmp.name))

def seed(con, n, rows=1000, kind="daily", status="ok", start=T0):
    """n runs, one per day from `start`."""
    for i in range(n):
        log_run(con, kind, start + timedelta(days=i), rows, status, {})

def add_price(con, price, region="0", d=D):
    con.execute("INSERT INTO price VALUES (?, 1, 'com_7', ?, 0, ?, false, ?, ?)", [d, region, price, NOW, NOW])

def rowcount_msgs(msgs):
    return [m for m in msgs if "row count" in m]

def test_first_run_skips_rowcount():
    tmp, con = fresh()
    with tmp:
        assert check(con, 1, "daily") == []

def test_rowcount_drop():
    tmp, con = fresh()
    with tmp:
        seed(con, 5)
        msgs = check(con, 700, "daily")
        assert len(msgs) == 1 and "row count" in msgs[0], msgs
        assert "700" in msgs[0] and "800" in msgs[0], msgs
        assert check(con, 1000, "daily") == []

def test_fewer_than_five_runs_skips():
    for n in (1, 2, 3, 4):
        tmp, con = fresh()
        with tmp:
            seed(con, n)
            assert check(con, 1, "daily") == [], n
    tmp, con = fresh()
    with tmp:
        seed(con, 5)
        assert rowcount_msgs(check(con, 1, "daily"))

def test_rowcount_boundary():
    tmp, con = fresh()
    with tmp:
        seed(con, 5)  # median 1000, threshold 800
        assert check(con, 800, "daily") == []  # strictly less than
        assert rowcount_msgs(check(con, 799, "daily"))

def test_only_last_five_runs_count():
    tmp, con = fresh()
    with tmp:
        seed(con, 5, rows=10, start=T0)                      # old, small
        seed(con, 5, rows=1000, start=T0 + timedelta(days=10))  # last 5
        assert rowcount_msgs(check(con, 700, "daily"))

def test_kind_isolation():
    tmp, con = fresh()
    with tmp:
        seed(con, 5, rows=1_000_000, kind="backfill")
        seed(con, 5, rows=1000, kind="daily")
        assert check(con, 900, "daily") == []
        assert rowcount_msgs(check(con, 700, "daily"))
        assert check(con, 900, "monthly") == []  # no monthly history: skipped

def test_status_isolation():
    tmp, con = fresh()
    with tmp:
        seed(con, 5, rows=1000, start=T0)
        seed(con, 3, rows=10, status="dq_failed", start=T0 + timedelta(days=10))
        seed(con, 3, rows=0, status="source_failed", start=T0 + timedelta(days=20))
        assert check(con, 900, "daily") == []
        assert rowcount_msgs(check(con, 700, "daily"))
    tmp, con = fresh()
    with tmp:  # 4 ok + failed runs: still fewer than 5 ok, skipped
        seed(con, 4, rows=1000, start=T0)
        seed(con, 3, rows=1000, status="dq_failed", start=T0 + timedelta(days=10))
        assert check(con, 1, "daily") == []

def test_duplicate_and_nonpositive():
    tmp, con = fresh()
    with tmp:
        add_price(con, 100)
        assert check(con, 1, "daily") == []
        add_price(con, 0, region="1")
        msgs = check(con, 1, "daily")
        assert len(msgs) == 1 and "non-positive" in msgs[0], msgs
        con.execute("DELETE FROM price")
        add_price(con, -5)
        assert len(check(con, 1, "daily")) == 1
    # open_state's PK forbids duplicates, so build price without it. The check exists because
    # Parquet does not carry the PK: a hand-edited or externally produced price.parquet could hold duplicates.
    con = duckdb.connect(":memory:")
    con.execute(TABLES["price"].split(", PRIMARY KEY")[0] + ")")
    con.execute(TABLES["run_log"])
    add_price(con, 100)
    add_price(con, 100)
    msgs = check(con, 1, "daily")
    assert len(msgs) == 1 and "duplicate" in msgs[0], msgs

def test_multiple_failures_all_reported():
    con = duckdb.connect(":memory:")
    con.execute(TABLES["price"].split(", PRIMARY KEY")[0] + ")")
    con.execute(TABLES["run_log"])
    add_price(con, 100)
    add_price(con, 100)
    add_price(con, -1, region="1")
    assert len(check(con, 1, "daily")) == 2
    seed(con, 5)
    msgs = check(con, 1, "daily")
    assert len(msgs) == 3 and len(rowcount_msgs(msgs)) == 1, msgs

def test_check_is_readonly():
    tmp, con = fresh()
    with tmp:
        seed(con, 5)
        add_price(con, 0)
        snap = lambda: {t: con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in TABLES}
        before = snap()
        assert len(check(con, 1, "daily")) == 2
        assert snap() == before

def test_log_run_roundtrip():
    tmp, con = fresh()
    with tmp:
        stats = {"new": 3, "revised": 1, "nested": {"a": [1, 2]}}
        log_run(con, "daily", NOW, 1234, "ok", stats)
        log_run(con, "daily", NOW, 1234, "ok", stats)
        rows = con.execute("SELECT run_id, kind, started_at, fetched_rows, status, stats FROM run_log").fetchall()
        assert len(rows) == 2 and rows[0][0] != rows[1][0]
        import json
        rid, kind, ts, n, status, raw = rows[0]
        assert (kind, ts, n, status) == ("daily", NOW, 1234, "ok")
        assert json.loads(raw) == stats

def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
        except Exception as e:
            failed += 1
            print("FAIL", t.__name__, repr(e))
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
