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


DUM = {"data": [
    {"no": "I", "name": "Semua Provinsi", "level": 0, "26/11/2026": "38,300", "27/11/2026": "38,400"},
    {"no": "II", "name": "Papua Barat", "level": 1, "26/11/2026": "40,000"},
    {"no": 1, "name": "Kota Sorong", "level": 2, "26/11/2026": "41,000"},
    {"no": "XXXVI", "name": "Dum", "level": 1, "26/11/2026": "50,000", "27/11/2026": "50,100"},
    {"no": 1, "name": "Dum", "level": 2, "26/11/2026": "51,000", "27/11/2026": "-", "28/11/2026": ""},
    {"no": "III", "name": "Aceh", "level": 1, "26/11/2026": "36,000"},
    {"no": 1, "name": "Kota Banda Aceh", "level": 2, "26/11/2026": "35,000"},
]}
DUM_IDS = {"Papua Barat": 34, "Aceh": 1}


def test_unknown_province_set_aside():
    aside = []
    rows = parse_grid(DUM, 1, "com_11", DUM_IDS, set_aside=aside)
    # regression: the skipped Dum province must not leave parent on Papua Barat, or Dum's kota row is
    # silently filed as 34/Dum (misattribution)
    assert not any(r[3] == "34/Dum" for r in rows)
    assert not any("Dum" in r[3] for r in rows)
    assert (date(2026, 11, 26), 1, "com_11", "34/Kota Sorong", 2, 41000) in rows
    # known province after the unknown one resets parent
    assert (date(2026, 11, 26), 1, "com_11", "1/Kota Banda Aceh", 2, 35000) in rows
    assert not any(r[3] == "34/Kota Banda Aceh" for r in rows)
    assert aside == [(1, "Dum", 2), (2, "Dum", 1)], aside


def test_unknown_province_strict_by_default():
    try:
        parse_grid(DUM, 1, "com_11", DUM_IDS)
        assert False, "unknown province must raise without set_aside"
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
