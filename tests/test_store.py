import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hp.store import merge, open_state, save_state

T1 = datetime(2026, 11, 27, 10, 0)
T2 = datetime(2026, 11, 28, 10, 0)
T3 = datetime(2026, 11, 29, 10, 0)
D = date(2026, 11, 26)


def ob(price, com="com_7", region="0", level=0, d=D, tier=1):
    return (d, tier, com, region, level, price)


def win(com="com_7", start=D - timedelta(days=30), end=D + timedelta(days=1), tier=1):
    return (tier, com, start, end)


def fresh():
    tmp = tempfile.TemporaryDirectory()
    return tmp, open_state(Path(tmp.name))


def prices(con):
    return con.execute(
        "SELECT date, tier, commodity_id, region_id, region_level, price_idr, withdrawn, first_seen, last_seen "
        "FROM price ORDER BY date, tier, commodity_id, region_id").fetchall()


def revs(con):
    return con.execute(
        "SELECT date, tier, commodity_id, region_id, old_price, new_price, first_seen, revised_seen "
        "FROM price_revision ORDER BY revised_seen").fetchall()


def test_insert():
    tmp, con = fresh()
    with tmp:
        r = merge(con, [ob(100), ob(90, region="7", level=1)], [win()], T1)
        assert r == {"new": 2, "revised": 0, "withdrawn": 0, "restored": 0}, r
        assert prices(con) == [
            (D, 1, "com_7", "0", 0, 100, False, T1, T1),
            (D, 1, "com_7", "7", 1, 90, False, T1, T1)]
        assert revs(con) == []


def test_revision():
    tmp, con = fresh()
    with tmp:
        merge(con, [ob(100)], [win()], T1)
        r = merge(con, [ob(120)], [win()], T2)
        assert r == {"new": 0, "revised": 1, "withdrawn": 0, "restored": 0}, r
        assert prices(con) == [(D, 1, "com_7", "0", 0, 120, False, T1, T2)]
        assert revs(con) == [(D, 1, "com_7", "0", 100, 120, T1, T2)]
        # same price: last_seen bump only, not a revision
        r = merge(con, [ob(120)], [win()], T3)
        assert r == {"new": 0, "revised": 0, "withdrawn": 0, "restored": 0}, r
        assert prices(con) == [(D, 1, "com_7", "0", 0, 120, False, T1, T3)]
        assert len(revs(con)) == 1


def test_withdraw_only_inside_windows():
    tmp, con = fresh()
    with tmp:
        merge(con, [ob(100), ob(50, com="com_8")], [win(), win("com_8")], T1)
        before8 = [r for r in prices(con) if r[2] == "com_8"]
        # obs and window for com_7 only; com_7 key absent from obs -> withdrawn
        r = merge(con, [ob(100, d=D + timedelta(days=1))], [win()], T2)
        assert r["withdrawn"] == 1 and r["new"] == 1, r
        p = {(x[2], x[0]): x for x in prices(con)}
        assert p[("com_7", D)][6] is True and p[("com_7", D)][5] == 100
        assert [r for r in prices(con) if r[2] == "com_8"] == before8
        assert all(x[2] != "com_8" for x in revs(con))
        # row outside window (date) and other tier are untouched
        merge(con, [ob(70, d=D - timedelta(days=90)), ob(60, tier=2)], [win(start=D - timedelta(days=100), end=D - timedelta(days=80))], T3)
        p = {(x[1], x[0]): x for x in prices(con) if x[2] == "com_7"}
        assert p[(2, D)][6] is False  # tier 2 not in the window


def test_unfetched_chunk_never_withdrawn():
    tmp, con = fresh()
    with tmp:
        days = [D - timedelta(days=i) for i in range(30)]
        first = [ob(100 + i, d=d) for i, d in enumerate(days)] + [ob(50 + i, com="com_8", d=d) for i, d in enumerate(days)]
        merge(con, first, [win(start=min(days), end=max(days)), win("com_8", start=min(days), end=max(days))], T1)
        # com_8 fetch failed: no obs, no window. com_7 fetched with all rows gone.
        r = merge(con, [], [win(start=min(days), end=max(days))], T2)
        assert r["withdrawn"] == 30, r
        rows8 = [x for x in prices(con) if x[2] == "com_8"]
        assert len(rows8) == 30 and all(x[6] is False for x in rows8)
        assert all(x[6] is True for x in prices(con) if x[2] == "com_7")
        assert all(x[2] == "com_7" for x in revs(con))


def test_restore():
    tmp, con = fresh()
    with tmp:
        merge(con, [ob(100)], [win()], T1)
        merge(con, [], [win()], T2)
        r = merge(con, [ob(110)], [win()], T3)
        assert r == {"new": 0, "revised": 0, "withdrawn": 0, "restored": 1}, r
        assert prices(con) == [(D, 1, "com_7", "0", 0, 110, False, T1, T3)]


def test_withdraw_then_restore_logs_both():
    tmp, con = fresh()
    with tmp:
        merge(con, [ob(100)], [win()], T1)
        r = merge(con, [], [win()], T2)
        assert r == {"new": 0, "revised": 0, "withdrawn": 1, "restored": 0}, r
        merge(con, [ob(110)], [win()], T3)
        assert revs(con) == [
            (D, 1, "com_7", "0", 100, None, T1, T2),
            (D, 1, "com_7", "0", None, 110, T1, T3)]
        p = prices(con)
        assert len(p) == 1 and p[0][5] == 110 and p[0][6] is False


def test_idempotent():
    tmp, con = fresh()
    with tmp:
        obs = [ob(100), ob(90, region="7", level=1)]
        merge(con, obs, [win()], T1)
        merge(con, [ob(120)], [win()], T2)  # revision + withdrawal logged
        p1, r1 = prices(con), revs(con)
        r = merge(con, [ob(120)], [win()], T2)
        assert r == {"new": 0, "revised": 0, "withdrawn": 0, "restored": 0}, r
        assert prices(con) == p1 and revs(con) == r1
        # later fetched_at: only last_seen moves, no new revisions
        merge(con, [ob(120)], [win()], T3)
        strip = lambda rows: [x[:8] for x in rows]
        assert strip(prices(con)) == strip(p1) and revs(con) == r1


def test_duplicate_obs_rejected():
    tmp, con = fresh()
    with tmp:
        merge(con, [ob(100, region="9", level=1)], [win()], T1)
        before = prices(con)
        try:
            merge(con, [ob(100), ob(101)], [win()], T2)
            assert False, "expected ValueError"
        except ValueError:
            pass
        assert prices(con) == before and revs(con) == []


def test_rollback_on_error():
    tmp, con = fresh()
    with tmp:
        merge(con, [ob(100)], [win()], T1)
        before = prices(con)
        try:
            merge(con, [ob(999)], [win()], "not a datetime")  # fails inside the transaction
            assert False, "expected exception"
        except AssertionError:
            raise
        except Exception:
            pass
        assert prices(con) == before and revs(con) == []
        merge(con, [ob(100)], [win()], T2)  # connection still usable, no open txn


def test_save_reopen_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        sd = Path(d) / "nested" / "state"  # missing dir is created
        con = open_state(sd)
        assert con.execute("SELECT count(*) FROM run_log").fetchone()[0] == 0
        merge(con, [ob(100), ob(90, region="7", level=1)], [win()], T1)
        merge(con, [ob(120)], [win()], T2)
        con.execute("INSERT INTO run_log VALUES ('r1','daily',?,5,'ok','{\"a\": 1}')", [T1])
        save_state(con, sd)
        assert sorted(p.name for p in sd.iterdir()) == ["price.parquet", "price_revision.parquet", "run_log.parquet"]
        con2 = open_state(sd)
        for t in ("price", "price_revision", "run_log"):
            q = f"SELECT * FROM {t} ORDER BY ALL"
            assert con.execute(q).fetchall() == con2.execute(q).fetchall(), t
        assert con.execute("DESCRIBE price").fetchall() == con2.execute("DESCRIBE price").fetchall()
        assert con.execute("DESCRIBE run_log").fetchall() == con2.execute("DESCRIBE run_log").fetchall()
        # reopened state still merges, PK enforced
        r = merge(con2, [ob(130)], [win()], T3)
        assert r == {"new": 0, "revised": 1, "withdrawn": 0, "restored": 0}, r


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
