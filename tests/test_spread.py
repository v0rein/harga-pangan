import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hp.spread import build_dims, build_spread, unpaired_commodities
from hp.store import open_state

NOW = datetime(2026, 12, 1, 10, 0)
D1 = date(2026, 11, 26)
D2 = date(2026, 11, 27)


def fresh():
    tmp = tempfile.TemporaryDirectory()
    return tmp, open_state(Path(tmp.name))


def refs(denoms=None):
    """Two commodities on all 4 tiers; denoms = {(tier, commodity_id): denomination} overrides 'kg'."""
    denoms = denoms or {}
    return {
        "tiers": [{"id": t, "name": f"tier{t}"} for t in (1, 2, 3, 4)],
        "provinces": [{"id": 16, "name": "Jawa Timur"}, {"id": 5, "name": "Banten"}],
        "commodities": {
            t: [{"id": c, "name": f"name {c}", "cat_id": "cat_1", "denomination": denoms.get((t, c), "kg")}
                for c in ("com_7", "com_8")]
            for t in (1, 2, 3, 4)
        },
    }


def add(con, tier, price, d=D1, c="com_7", region="0", level=0, withdrawn=False):
    con.execute("INSERT INTO price VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [d, tier, c, region, level, price, withdrawn, NOW, NOW])


def build(con, r=None):
    build_dims(con, r or refs())
    build_spread(con)


def spread_rows(con):
    return con.execute("SELECT * FROM spread ORDER BY ALL").fetchall()


def test_spread_values():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600)
        add(con, 4, 29600)
        build(con)
        rows = con.execute("SELECT date, commodity_id, region_id, retail, producer, "
                           "retail_minus_producer, retail_over_producer FROM spread").fetchall()
        assert len(rows) == 1, rows
        d, c, r, retail, producer, diff, ratio = rows[0]
        assert (d, c, r, retail, producer) == (D1, "com_7", "0", 38600, 29600)
        assert diff == 9000
        assert round(ratio, 3) == 1.304, ratio


def test_missing_producer_day_absent():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600, d=D1)
        add(con, 1, 38700, d=D2)
        add(con, 4, 29600, d=D1)  # no producer on D2: nothing carried forward
        build(con)
        assert [r[0] for r in spread_rows(con)] == [D1]


def test_denomination_mismatch_unpaired():
    tmp, con = fresh()
    with tmp:
        for c in ("com_7", "com_8"):
            add(con, 1, 38600, c=c)
            add(con, 4, 29600, c=c)
        build(con, refs({(4, "com_8"): "ton"}))
        assert [r[1] for r in spread_rows(con)] == ["com_7"]
        assert unpaired_commodities(con) == ["com_8"]


def test_withdrawn_excluded():
    for tier in (1, 4):  # withdrawn retail, then withdrawn producer
        tmp, con = fresh()
        with tmp:
            add(con, 1, 38600, withdrawn=(tier == 1))
            add(con, 4, 29600, withdrawn=(tier == 4))
            build(con)
            assert spread_rows(con) == [], tier
    tmp, con = fresh()
    with tmp:  # withdrawn modern is treated as missing, not as a value
        add(con, 1, 38600)
        add(con, 4, 29600)
        add(con, 2, 99999, withdrawn=True)
        build(con)
        assert con.execute("SELECT modern FROM spread").fetchall() == [(None,)]


def test_modern_wholesale_optional():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600)
        add(con, 4, 29600)
        build(con)
        assert con.execute("SELECT modern, wholesale FROM spread").fetchall() == [(None, None)]
        add(con, 2, 39000)
        add(con, 3, 32000)
        build(con)
        assert con.execute("SELECT modern, wholesale FROM spread").fetchall() == [(39000, 32000)]
        assert len(spread_rows(con)) == 1  # LEFT JOIN does not multiply rows


def test_no_overlap_unpaired():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600, d=D1)
        add(con, 4, 29600, d=D2)
        build(con)
        assert spread_rows(con) == []
        assert unpaired_commodities(con) == ["com_7", "com_8"]  # com_8 has no price at all


def test_region_must_match():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600, region="16", level=1)
        add(con, 4, 29600, region="0", level=0)
        build(con)
        assert spread_rows(con) == []


def test_dim_region():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 100, region="0", level=0)
        add(con, 1, 100, region="16", level=1)
        add(con, 1, 100, region="16/Kota Malang", level=2)
        add(con, 1, 100, region="5/Kota A/B", level=2)  # kota name containing "/"
        build_dims(con, refs())
        rows = con.execute("SELECT region_id, region_level, name, province_id FROM dim_region ORDER BY region_id").fetchall()
        assert rows == [
            ("0", 0, "Semua Provinsi", None),
            ("16", 1, "Jawa Timur", 16),
            ("16/Kota Malang", 2, "Kota Malang", 16),
            ("5/Kota A/B", 2, "Kota A/B", 5),
        ], rows
        assert con.execute("SELECT count(*) FROM dim_commodity").fetchone()[0] == 8  # 4 tiers x 2


def test_dim_region_unknown_province_falls_back():
    """`price` is history, `refs` is live: a dropped province must not kill the run."""
    tmp, con = fresh()
    with tmp:
        add(con, 1, 100, region="99", level=1)
        add(con, 1, 100, region="99/Kota Hilang", level=2)
        build_dims(con, refs())
        assert con.execute("SELECT region_id, name, province_id FROM dim_region ORDER BY region_id"
                           ).fetchall() == [("99", "99", 99), ("99/Kota Hilang", "Kota Hilang", 99)]


def test_optional_tiers_need_every_join_key():
    """A tier-2/3 row differing in date, region or commodity must not land in this row's spread."""
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600)
        add(con, 4, 29600)
        add(con, 2, 11111, d=D2)                         # right region+commodity, wrong date
        add(con, 2, 22222, region="16", level=1)          # right date+commodity, wrong region
        add(con, 2, 33333, c="com_8")                     # right date+region, wrong commodity
        add(con, 3, 44444, d=D2)
        add(con, 3, 55555, region="16", level=1)
        add(con, 3, 66666, c="com_8")
        build(con)
        rows = con.execute("SELECT region_id, commodity_id, modern, wholesale FROM spread "
                           "WHERE date = ? ORDER BY ALL", [D1]).fetchall()
        assert rows == [("0", "com_7", None, None)], rows


def test_withdrawn_wholesale_excluded():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600)
        add(con, 4, 29600)
        add(con, 3, 32000, withdrawn=True)
        build(con)
        assert con.execute("SELECT wholesale FROM spread").fetchall() == [(None,)]


def test_spread_requires_dims():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600)
        add(con, 4, 29600)
        try:
            build_spread(con)
        except RuntimeError as e:
            assert "build_dims" in str(e), e
            return
        raise AssertionError("expected RuntimeError")


def test_rebuild_idempotent():
    tmp, con = fresh()
    with tmp:
        add(con, 1, 38600)
        add(con, 4, 29600)
        add(con, 1, 38700, d=D2, region="16", level=1)
        add(con, 4, 29700, d=D2, region="16", level=1)
        add(con, 2, 39000)
        build(con)
        first = spread_rows(con)
        dims = con.execute("SELECT * FROM dim_region ORDER BY ALL").fetchall()
        build(con)
        assert len(first) == 2
        assert spread_rows(con) == first
        assert con.execute("SELECT * FROM dim_region ORDER BY ALL").fetchall() == dims
        assert con.execute("SELECT count(*) FROM dim_commodity").fetchone()[0] == 8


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
