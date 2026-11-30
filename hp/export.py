"""Dashboard JSON export: national + province only. Kota rows (region_level 2) stay in the Parquet download."""
import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from hp.spread import unpaired_commodities

REPO = "v0rein/harga-pangan"
RELEASE_TAG = "data"
STATE_FILES = ("price", "price_revision", "run_log", "spread", "dim_commodity", "dim_region")
ATTRIBUTION = "Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request."

def _require(con) -> None:
    have = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    missing = [t for t in ("spread", "dim_commodity", "dim_region") if t not in have]
    if missing:
        raise RuntimeError(f"{', '.join(missing)} missing: build_dims and build_spread before export")

def _write(path: Path, doc) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

def _commodity_doc(con, cid: str) -> dict:
    national = [list(r) for r in con.execute(
        "SELECT strftime(date, '%Y-%m-%d'), retail, producer, modern, wholesale FROM spread "
        "WHERE commodity_id = ? AND region_id = '0' ORDER BY date", [cid]).fetchall()]

    series, over = {}, {}  # over[region_id] = [(date, retail_over_producer)] ascending
    for rid, d, retail, producer, ratio in con.execute(
            "SELECT s.region_id, s.date, s.retail, s.producer, s.retail_over_producer FROM spread s "
            "JOIN dim_region r USING (region_id) WHERE s.commodity_id = ? AND r.region_level = 1 "
            "ORDER BY s.region_id, s.date", [cid]).fetchall():
        series.setdefault(rid, []).append([d.strftime("%Y-%m-%d"), retail, producer])
        over.setdefault(rid, []).append((d, ratio))

    names = dict(con.execute("SELECT region_id, name FROM dim_region WHERE region_level = 1").fetchall())
    provinces = []
    for rid, rows in over.items():
        latest_d, latest = rows[-1]
        cutoff = latest_d - timedelta(days=28)
        base = next((v for d, v in reversed(rows) if d <= cutoff), None)
        change = None if base is None or latest is None else round(latest - base, 4)
        provinces.append({"region_id": rid, "name": names[rid],
                          "latest_over": None if latest is None else round(latest, 4),
                          "change_4w": change, "inverted": latest is not None and latest < 1})
    # nulls last, then descending; region_id keeps ties deterministic
    provinces.sort(key=lambda p: (p["change_4w"] is None, -(p["change_4w"] or 0), p["region_id"]))
    return {"national": national, "provinces": provinces, "province_series": series}

def export(con, out: Path) -> None:
    _require(con)
    updated = con.execute("SELECT strftime(max(date), '%Y-%m-%d') FROM spread").fetchone()[0]
    if updated is None:
        raise RuntimeError("spread is empty: refusing to write an empty export")
    unpaired = set(unpaired_commodities(con))
    commodities = [{"id": i, "name": n, "denomination": d, "paired": i not in unpaired}
                   for i, n, d in con.execute(
                       "SELECT commodity_id, name, denomination FROM dim_commodity WHERE tier = 1 "
                       "ORDER BY try_cast(substr(commodity_id, 5) AS INTEGER), commodity_id").fetchall()]
    # build every document before touching the disk: a failure never leaves a partial export
    docs = {f"spread_{c['id']}.json": _commodity_doc(con, c["id"]) for c in commodities if c["paired"]}
    base = f"https://github.com/{REPO}/releases/download/{RELEASE_TAG}/"
    docs["index.json"] = {"updated": updated, "commodities": commodities, "attribution": ATTRIBUTION,
                          "downloads": {f"{t}.parquet": f"{base}{t}.parquet" for t in STATE_FILES}}

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name in sorted(docs, key=lambda n: n == "index.json"):  # index last: it only lists files that exist
        _write(out / name, docs[name])

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="hp.export", description="Write dashboard JSON from derived state Parquet.")
    ap.add_argument("--state", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    tables = ("spread", "dim_commodity", "dim_region")
    missing = [f"{a.state / (t + '.parquet')}" for t in tables if not (a.state / f"{t}.parquet").is_file()]
    if missing:
        sys.exit(f"hp.export: missing {', '.join(missing)}")
    import duckdb
    con = duckdb.connect(":memory:")
    for t in tables:
        f = (a.state / f"{t}.parquet").as_posix().replace("'", "''")
        con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_parquet('{f}')")
    try:
        export(con, a.out)
    except RuntimeError as e:
        sys.exit(f"hp.export: {e}")

if __name__ == "__main__":
    main()
