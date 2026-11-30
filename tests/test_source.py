import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hp.source import ShapeError, parse_grid

FX = Path(__file__).parent / "fixtures"
REAL_PROVINCES = {p["name"].strip(): p["id"] for p in json.loads((FX / "provinces.json").read_text(encoding="utf-8"))["data"]}


def load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


def test_parse_small():
    rows = parse_grid(load("grid_small.json"), 1, "com_7", {"Banten": 11, "Bengkulu": 7, "Aceh": 1})
    assert (date(2026, 11, 26), 1, "com_7", "0", 0, 38300) in rows
    assert (date(2026, 11, 26), 1, "com_7", "11/Kota Serang", 2, 37000) in rows
    # Review focus 1: Aceh (no kota) then Bengkulu with kota; kota attach to the right province
    assert any(r[3] == "7/Kota Bengkulu" for r in rows)
    assert not any(r[3].startswith("1/") for r in rows)
    assert not any(r[3] == "11/Kota Bengkulu" or r[3] == "7/Kota Serang" for r in rows)
    assert not any(r[5] <= 0 for r in rows)  # "-" and "" cells skipped, not zeroed
    assert not any(r[0] == date(2026, 11, 27) and r[3] in ("1", "7/Kota Bengkulu") for r in rows)
    # Review focus 3: province Bengkulu and Kota Bengkulu stay distinct keys
    keys = {r[3]: r[4] for r in rows}
    assert keys["7"] == 1 and keys["7/Kota Bengkulu"] == 2
    assert len(rows) == len(set((r[0], r[3]) for r in rows))


def test_shape_errors():
    for bad in ({"rows": []}, {"data": [{"name": "X", "level": 1, "26/11/2026": "38,300", "extra": 1}]},
                {"data": [{"no": "I", "name": "Semua Provinsi", "level": 0, "26/11/2026": "abc"}]},
                {"data": [{"no": "I", "name": "Semua Provinsi", "level": 0, "26/11/2026": "0"}]},
                {"data": [{"no": "II", "name": "Atlantis", "level": 1}]}):  # unknown province
        try:
            parse_grid(bad, 1, "com_7", {"Banten": 11})
            assert False, bad
        except ShapeError:
            pass


def test_parse_real_fixture():
    rows = parse_grid(load("grid_real.json"), 1, "com_7", REAL_PROVINCES)
    assert len({r[3] for r in rows}) == len(load("grid_real.json")["data"])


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
