import csv
import os
import tempfile
from datetime import date, datetime
from pathlib import Path

import duckdb

from hp.source import Obs

Window = tuple[int, str, date, date]  # (tier, commodity_id, start, end): a fully fetched chunk

TABLES = {
    "price": (
        "CREATE TABLE price(date DATE, tier TINYINT, commodity_id VARCHAR, region_id VARCHAR, "
        "region_level TINYINT, price_idr INTEGER, withdrawn BOOLEAN, first_seen TIMESTAMP, "
        "last_seen TIMESTAMP, PRIMARY KEY (date, tier, commodity_id, region_id))"
    ),
    "price_revision": (
        "CREATE TABLE price_revision(date DATE, tier TINYINT, commodity_id VARCHAR, region_id VARCHAR, "
        "old_price INTEGER, new_price INTEGER, first_seen TIMESTAMP, revised_seen TIMESTAMP)"
    ),
    "run_log": (
        "CREATE TABLE run_log(run_id VARCHAR, kind VARCHAR, started_at TIMESTAMP, "
        "fetched_rows INTEGER, status VARCHAR, stats JSON)"
    ),
}

KEY = "p.date = o.date AND p.tier = o.tier AND p.commodity_id = o.commodity_id AND p.region_id = o.region_id"
IN_WINDOW = (
    "EXISTS (SELECT 1 FROM win w WHERE w.tier = p.tier AND w.commodity_id = p.commodity_id "
    "AND p.date BETWEEN w.start_date AND w.end_date)"
)


def _sql_path(p: Path) -> str:
    return p.as_posix().replace("'", "''")


OBS_COLS = "{'date':'DATE','tier':'TINYINT','commodity_id':'VARCHAR','region_id':'VARCHAR','region_level':'TINYINT','price_idr':'INTEGER'}"
WIN_COLS = "{'tier':'TINYINT','commodity_id':'VARCHAR','start_date':'DATE','end_date':'DATE'}"


def _stage(con, table: str, rows, cols: str) -> None:
    # ponytail: measured at 1M rows: executemany < 1.7k rows/s (1M unfinished after 10 min);
    # csv.writer + read_csv ~523k rows/s, so 26M rows ~ 50 s. Real ceiling is memory: the caller
    # still holds `rows` as one Python list (~26M tuples). Upgrade: accept an iterator/generator.
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / f"{table}.csv"
        with open(f, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
        # auto_detect=false: the sniffer fails on an empty file (no obs / no windows)
        con.execute(f"CREATE OR REPLACE TEMP TABLE {table} AS SELECT * FROM "
                    f"read_csv(?, header=false, auto_detect=false, delim=',', quote='\"', escape='\"', "
                    f"columns={cols})", [f.as_posix()])


def open_state(state_dir: Path) -> duckdb.DuckDBPyConnection:
    state_dir = Path(state_dir)
    con = duckdb.connect(":memory:")
    for name, ddl in TABLES.items():
        con.execute(ddl)
        f = state_dir / f"{name}.parquet"
        if f.exists():
            con.execute(f"INSERT INTO {name} BY NAME SELECT * FROM read_parquet('{_sql_path(f)}')")
    return con


def merge(con, obs: list[Obs], windows: list[Window], fetched_at: datetime) -> dict:
    con.execute("BEGIN")
    try:
        _stage(con, "obs", obs, OBS_COLS)
        _stage(con, "win", windows, WIN_COLS)
        dup = con.execute(
            "SELECT date, tier, commodity_id, region_id FROM obs "
            "GROUP BY ALL HAVING count(*) > 1 LIMIT 1").fetchone()
        if dup:
            raise ValueError(f"duplicate key in obs: {dup}")

        def count(where: str) -> int:
            return con.execute(f"SELECT count(*) FROM price p JOIN obs o ON {KEY} WHERE {where}").fetchone()[0]

        restored = count("p.withdrawn")
        revised = count("NOT p.withdrawn AND p.price_idr <> o.price_idr")
        new = con.execute(
            f"SELECT count(*) FROM obs o WHERE NOT EXISTS (SELECT 1 FROM price p WHERE {KEY})").fetchone()[0]
        withdrawn = con.execute(
            f"SELECT count(*) FROM price p WHERE NOT p.withdrawn AND {IN_WINDOW} "
            f"AND NOT EXISTS (SELECT 1 FROM obs o WHERE {KEY})").fetchone()[0]

        rev = ("INSERT INTO price_revision SELECT p.date, p.tier, p.commodity_id, p.region_id, "
               "{old}, {new}, p.first_seen, ?")
        # withdrawals first: they read the pre-merge state, and obs-matched rows are never withdrawn
        con.execute(rev.format(old="p.price_idr", new="NULL") +
                    f" FROM price p WHERE NOT p.withdrawn AND {IN_WINDOW} "
                    f"AND NOT EXISTS (SELECT 1 FROM obs o WHERE {KEY})", [fetched_at])
        con.execute(f"UPDATE price AS p SET withdrawn = true WHERE NOT p.withdrawn AND {IN_WINDOW} "
                    f"AND NOT EXISTS (SELECT 1 FROM obs o WHERE {KEY})")
        # restores
        con.execute(rev.format(old="NULL", new="o.price_idr") +
                    f" FROM price p JOIN obs o ON {KEY} WHERE p.withdrawn", [fetched_at])
        # revisions
        con.execute(rev.format(old="p.price_idr", new="o.price_idr") +
                    f" FROM price p JOIN obs o ON {KEY} WHERE NOT p.withdrawn AND p.price_idr <> o.price_idr",
                    [fetched_at])
        # restore / revise / same price: take the new price, bump last_seen
        con.execute("UPDATE price AS p SET price_idr = o.price_idr, withdrawn = false, last_seen = ? "
                    "FROM obs o WHERE p.date = o.date AND p.tier = o.tier AND p.commodity_id = o.commodity_id "
                    "AND p.region_id = o.region_id", [fetched_at])
        con.execute("INSERT INTO price SELECT o.date, o.tier, o.commodity_id, o.region_id, o.region_level, "
                    f"o.price_idr, false, ?, ? FROM obs o WHERE NOT EXISTS (SELECT 1 FROM price p WHERE {KEY})",
                    [fetched_at, fetched_at])
        con.execute("COMMIT")
    except BaseException:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass  # BEGIN may have failed: no txn to roll back; don't mask the original error
        raise
    return {"new": new, "revised": revised, "withdrawn": withdrawn, "restored": restored}


def save_state(con, state_dir: Path) -> None:
    # ponytail: all .tmp files are written before any replace, so a COPY failure changes nothing.
    # The replaces are per-file atomic but not atomic as a set (needs a journal/manifest).
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    tmps = {}
    try:
        for name in TABLES:
            tmps[name] = state_dir / f"{name}.parquet.tmp"
            con.execute(f"COPY (SELECT * FROM {name}) TO '{_sql_path(tmps[name])}' (FORMAT parquet, COMPRESSION zstd)")
        for name, tmp in tmps.items():
            os.replace(tmp, state_dir / f"{name}.parquet")
    finally:
        for tmp in tmps.values():
            tmp.unlink(missing_ok=True)
