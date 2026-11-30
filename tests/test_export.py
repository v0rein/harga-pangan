import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tempfile

from hp.export import ATTRIBUTION, export, main as export_main
from hp.spread import build_dims, build_spread
from test_spread import add, fresh, refs

ATTR = "Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request."
LATEST = date(2026, 11, 27)
BASE = date(2026, 10, 20)  # <= LATEST - 28 d

def pair(con, d, retail, producer, region="0", level=0, c="com_7", modern=None, wholesale=None):
    add(con, 1, retail, d=d, c=c, region=region, level=level)
    add(con, 4, producer, d=d, c=c, region=region, level=level)
    if modern is not None:
        add(con, 2, modern, d=d, c=c, region=region, level=level)
    if wholesale is not None:
        add(con, 3, wholesale, d=d, c=c, region=region, level=level)

def run(con, r=None):
    """Build derived tables, export into a temp dir; returns (tmpdir, out Path)."""
    build_dims(con, r or refs())
    build_spread(con)
    tmp = tempfile.TemporaryDirectory()
    out = Path(tmp.name) / "out"
    export(con, out)
    return tmp, out

def load(out, name):
    return json.loads((out / name).read_text(encoding="utf-8"))

def provs(doc):
    return {p["region_id"]: p for p in doc["provinces"]}

def test_change_4w():
    tmp, con = fresh()
    with tmp:
        # province 16: baseline = latest date <= latest-28d (10-30), not the earlier 10-20 or later 11-05
        pair(con, date(2026, 10, 20), 120, 100, "16", 1)
        pair(con, date(2026, 10, 30), 150, 100, "16", 1)
        pair(con, date(2026, 11, 5), 130, 100, "16", 1)
        pair(con, LATEST, 180, 100, "16", 1)
        # province 5: no row at or before latest-28d -> null
        pair(con, date(2026, 11, 10), 110, 100, "5", 1)
        pair(con, LATEST, 130, 100, "5", 1)
        t, out = run(con)
        with t:
            p = provs(load(out, "spread_com_7.json"))
            assert abs(p["16"]["latest_over"] - 1.8) < 1e-9, p["16"]
            assert abs(p["16"]["change_4w"] - 0.3) < 1e-9, p["16"]
            assert p["16"]["name"] == "Jawa Timur"
            assert p["5"]["change_4w"] is None, p["5"]
            assert abs(p["5"]["latest_over"] - 1.3) < 1e-9

def test_index_has_attribution():
    tmp, con = fresh()
    with tmp:
        pair(con, LATEST, 150, 100)
        t, out = run(con)
        with t:
            idx = load(out, "index.json")
            assert idx["attribution"] == ATTR, idx["attribution"]
            assert ATTRIBUTION == ATTR
            assert set(idx) == {"updated", "commodities", "attribution", "downloads"}
            base = "https://github.com/v0rein/harga-pangan/releases/download/data/"
            assert idx["downloads"] == {f: base + f for f in (
                "price.parquet", "price_revision.parquet", "run_log.parquet",
                "spread.parquet", "dim_commodity.parquet", "dim_region.parquet")}, idx["downloads"]

def test_kota_excluded():
    tmp, con = fresh()
    with tmp:
        pair(con, LATEST, 150, 100)
        pair(con, LATEST, 150, 100, "16", 1)
        pair(con, LATEST, 190, 100, "16/Kota Surabaya", 2)
        t, out = run(con)
        with t:
            # the kota row is in spread (Parquet download), just not in any JSON
            assert con.execute("SELECT count(*) FROM spread WHERE region_id = '16/Kota Surabaya'").fetchone()[0] == 1
            files = list(out.glob("*.json"))
            assert files
            for f in files:
                text = f.read_text(encoding="utf-8")
                assert "Kota Surabaya" not in text and "16/" not in text, f.name
            doc = load(out, "spread_com_7.json")
            assert list(doc["province_series"]) == ["16"]
            assert [p["region_id"] for p in doc["provinces"]] == ["16"]

def test_national_nulls_preserved():
    tmp, con = fresh()
    with tmp:
        pair(con, date(2026, 11, 26), 150, 100)  # no modern, no wholesale
        pair(con, LATEST, 152, 100, modern=160, wholesale=120)
        t, out = run(con)
        with t:
            nat = load(out, "spread_com_7.json")["national"]
            assert nat == [["2026-11-26", 150, 100, None, None],
                           ["2026-11-27", 152, 100, 160, 120]], nat

def test_provinces_sorted_nulls_last():
    tmp, con = fresh()
    with tmp:
        r = refs()
        r["provinces"] = [{"id": i, "name": f"P{i}"} for i in range(1, 6)]
        # (region, base retail, latest retail), producer fixed 100; no base = no baseline row -> null change
        for rid, base, last in (("1", 100, 150), ("2", 100, 110), ("3", None, 120), ("4", 120, 100), ("5", None, 90)):
            if base:
                pair(con, BASE, base, 100, rid, 1)
            pair(con, LATEST, last, 100, rid, 1)
        t, out = run(con, r)
        with t:
            ps = load(out, "spread_com_7.json")["provinces"]
            ids = [p["region_id"] for p in ps]
            assert ids == ["1", "2", "4", "3", "5"] or ids == ["1", "2", "4", "5", "3"], ids
            assert [p["change_4w"] is None for p in ps] == [False, False, False, True, True]
            ch = [p["change_4w"] for p in ps[:3]]
            assert ch == sorted(ch, reverse=True), ch

def test_inverted_flag():
    tmp, con = fresh()
    with tmp:
        r = refs()
        r["provinces"] = [{"id": i, "name": f"P{i}"} for i in (1, 2, 3)]
        pair(con, LATEST, 90, 100, "1", 1)
        pair(con, LATEST, 100, 100, "2", 1)  # exactly 1.0: not inverted
        pair(con, LATEST, 110, 100, "3", 1)
        t, out = run(con, r)
        with t:
            p = provs(load(out, "spread_com_7.json"))
            assert p["1"]["inverted"] is True
            assert p["2"]["inverted"] is False and p["2"]["latest_over"] == 1.0
            assert p["3"]["inverted"] is False

def test_unpaired_commodity_no_file():
    tmp, con = fresh()
    with tmp:
        pair(con, LATEST, 150, 100)
        add(con, 1, 50, c="com_8", d=LATEST)  # retail only: no spread row
        t, out = run(con)
        with t:
            idx = load(out, "index.json")
            paired = {c["id"]: c["paired"] for c in idx["commodities"]}
            assert paired == {"com_7": True, "com_8": False}, paired
            assert {"id": "com_7", "name": "name com_7", "denomination": "kg", "paired": True} in idx["commodities"]
            assert sorted(f.name for f in out.glob("spread_*.json")) == ["spread_com_7.json"]

def test_export_requires_spread():
    tmp, con = fresh()
    with tmp:
        out = Path(tmp.name) / "out"
        for stage in ("nothing", "dims only"):
            if stage == "dims only":
                add(con, 1, 150)  # build_dims needs at least one price row (existing behaviour)
                build_dims(con, refs())
            try:
                export(con, out)
                assert False, f"export succeeded with {stage}"
            except RuntimeError:
                pass
            assert not out.exists() or not list(out.iterdir()), stage

def test_updated_is_max_spread_date():
    tmp, con = fresh()
    with tmp:
        pair(con, date(2026, 11, 20), 150, 100)
        pair(con, date(2026, 11, 25), 150, 100, c="com_8")
        add(con, 1, 99, d=date(2026, 11, 30))  # newer retail-only day: not in spread
        t, out = run(con)
        with t:
            assert load(out, "index.json")["updated"] == "2026-11-25"

def test_json_is_compact_and_valid():
    tmp, con = fresh()
    with tmp:
        pair(con, BASE, 120, 100, "16", 1)
        pair(con, LATEST, 150, 100, "16", 1, modern=160)
        pair(con, LATEST, 150, 100, modern=160)
        t, out = run(con)
        with t:
            files = sorted(out.glob("*.json"))
            assert len(files) == 2, files
            for f in files:
                text = f.read_bytes().decode("utf-8")
                assert json.dumps(json.loads(text), separators=(",", ":"), ensure_ascii=False) == text, f.name
                assert '", "' not in text and "[ " not in text

def test_atomic_no_tmp_left():
    tmp, con = fresh()
    with tmp:
        pair(con, LATEST, 150, 100)
        t, out = run(con)
        with t:
            assert sorted(f.name for f in out.iterdir()) == ["index.json", "spread_com_7.json"], list(out.iterdir())

def _dump_state(con, d, names):
    for n in names:
        con.execute(f"COPY {n} TO '{(Path(d) / (n + '.parquet')).as_posix()}' (FORMAT parquet)")

def test_cli_main_writes_index():
    tmp, con = fresh()
    with tmp:
        pair(con, LATEST, 150, 100)
        build_dims(con, refs())
        build_spread(con)
        with tempfile.TemporaryDirectory() as d:
            _dump_state(con, d, ("spread", "dim_commodity", "dim_region"))
            out = Path(d) / "out"
            export_main(["--state", d, "--out", str(out)])
            assert load(out, "index.json")["updated"] == "2026-11-27"
            assert (out / "spread_com_7.json").exists()

def test_cli_main_missing_parquet_exits_nonzero():
    tmp, con = fresh()
    with tmp:
        pair(con, LATEST, 150, 100)
        build_dims(con, refs())
        build_spread(con)
        with tempfile.TemporaryDirectory() as d:
            _dump_state(con, d, ("spread", "dim_commodity"))  # dim_region absent
            out = Path(d) / "out"
            try:
                export_main(["--state", d, "--out", str(out)])
                assert False, "main succeeded with a missing parquet"
            except SystemExit as e:
                assert e.code not in (0, None) and "dim_region.parquet" in str(e.code), e.code
            assert not out.exists()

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
