"""CLI: fetch windows, archive raw responses, merge into state, gate on DQ, save."""
import argparse
import gzip
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from hp import dq, source, spread, store

# ponytail: one call per (tier, commodity, calendar month), never wider than this. Measure call time during
# backfill and raise it if calls stay fast; spanning months would then break the per-month merge batching.
CHUNK_DAYS_MAX = 31

BACKFILL_START = date(2018, 1, 1)
# ponytail: ceiling on price cells set aside under unknown provinces, per merge batch. A stray market row is a
# tiny fraction; a real source restructuring sets aside most rows. Tune if BI emits more stray rows.
SET_ASIDE_MAX = 0.01
SET_ASIDE_LOG_MAX = 50  # run_log entries kept; set_aside_rows stays the exact total
DERIVED = ("dim_commodity", "dim_region", "spread")
OK, DQ_FAILED, SOURCE_FAILED = 0, 1, 2


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _month_end(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _chunks(start: date, end: date) -> list[tuple[date, date]]:
    out, s = [], start
    while s <= end:
        e = min(end, _month_end(s), s + timedelta(days=CHUNK_DAYS_MAX - 1))
        out.append((s, e))
        s = e + timedelta(days=1)
    return out


def _spans(kind: str, today: date) -> list[tuple[date, date]]:
    """One span per merge batch: daily is a single batch, monthly/backfill one per calendar month."""
    if kind == "daily":
        return [(today - timedelta(days=30), today)]
    if kind == "monthly":
        return _chunks(today - timedelta(days=365), today)
    if kind == "backfill":
        return _chunks(BACKFILL_START, today)
    raise ValueError(f"unknown kind {kind!r}")


def _stem(w: store.Window) -> str:
    tier, com, s, e = w
    return f"t{tier}_{com}_{s}_{e}"


def _raw_folder(raw_dir: Path, w: store.Window) -> Path:
    return raw_dir / f"{w[2]:%Y-%m}"


def _archived(raw_dir: Path, w: store.Window) -> bool:
    d = _raw_folder(raw_dir, w)
    return d.is_dir() and any(d.glob(f"{_stem(w)}_*.json.gz"))


def _write_raw(raw_dir: Path, w: store.Window, fetched_at: datetime, body: bytes, suffix: str = ".json.gz") -> None:
    """tmp + os.replace: a kill mid-write never leaves a truncated file under a name `_archived` counts.
    Only `.json.gz` counts as archived; the diagnostic `.empty.gz` (zero-obs body) deliberately does not."""
    d = _raw_folder(raw_dir, w)
    d.mkdir(parents=True, exist_ok=True)
    final = d / f"{_stem(w)}_{fetched_at:%Y%m%dT%H%M%S}{suffix}"
    tmp = d / f".{final.name}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(gzip.compress(body))
        # ponytail: exists-check + replace is not race-free against a second writer; one process runs at a time.
        if final.exists():  # never overwrite
            raise FileExistsError(final)
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)

def _live_rows(con, w: store.Window) -> int:
    return con.execute("SELECT count(*) FROM price WHERE tier = ? AND commodity_id = ? AND NOT withdrawn "
                       "AND date BETWEEN ? AND ?", [w[0], w[1], w[2], w[3]]).fetchone()[0]

def _write_tables(con, state_dir: Path, names) -> None:
    """Parquet per table via tmp + rename; a COPY failure leaves existing files untouched."""
    state_dir.mkdir(parents=True, exist_ok=True)
    tmps = {}
    try:
        for n in names:
            tmps[n] = state_dir / f"{n}.parquet.tmp"
            con.execute(f"COPY (SELECT * FROM {n}) TO '{store._sql_path(tmps[n])}' "
                        "(FORMAT parquet, COMPRESSION zstd)")
        for n, tmp in tmps.items():
            os.replace(tmp, state_dir / f"{n}.parquet")
    finally:
        for tmp in tmps.values():
            tmp.unlink(missing_ok=True)


def _fail(con, kind, started, rows, status, stats, state_dir, message) -> None:
    """Failure path: persist run_log only, so a good price/revision/spread is never overwritten."""
    print(f"{status.upper()}: {message}", file=sys.stderr)
    dq.log_run(con, kind, started, rows, status, {**stats, "error": message})
    _write_tables(con, state_dir, ("run_log",))


def run(kind: str, today: date, state_dir: Path, raw_dir: Path) -> int:
    """Exit code: 0 ok, 1 DQ failed, 2 run did not complete (source failure or unexpected error)."""
    state_dir, raw_dir = Path(state_dir), Path(raw_dir)
    started = _now()
    con = None
    stats = {"windows": 0, "months": 0, "skipped_chunks": 0, "empty_windows": 0,
             "new": 0, "revised": 0, "withdrawn": 0, "restored": 0, "set_aside_rows": 0, "set_aside": []}
    total_rows = 0
    # backfill saves state after every month and archives raw only after that save. A resume skips archived
    # chunks, so raw must never be ahead of saved state. daily/monthly save once, at the end.
    per_month = kind == "backfill"
    try:
        spans = _spans(kind, today)
        con = store.open_state(state_dir)
        refs = source.fetch_refs()
        provinces = {p["name"]: int(p["id"]) for p in refs["provinces"]}
        pairs = [(int(t), c["id"]) for t, cs in sorted(refs["commodities"].items(), key=lambda x: int(x[0]))
                 for c in cs]
        for s, e in spans:
            batch = [(t, c, s, e) for t, c in pairs]
            todo = [w for w in batch if not (per_month and _archived(raw_dir, w))]
            stats["skipped_chunks"] += len(batch) - len(todo)
            if not todo:
                continue
            obs, held, aside_cells = [], [], 0
            for w in todo:
                body = source.fetch_grid(*w)
                fetched_at = _now()
                if not per_month:
                    _write_raw(raw_dir, w, fetched_at, body)
                aside = []
                try:
                    chunk = source.parse_grid(json.loads(body), w[0], w[1], provinces, aside)
                except ValueError as ex:  # json.JSONDecodeError
                    raise source.ShapeError(f"{_stem(w)}: invalid JSON") from ex
                if aside:
                    cells = sum(a[2] for a in aside)
                    aside_cells += cells
                    stats["set_aside_rows"] += cells
                    room = SET_ASIDE_LOG_MAX - len(stats["set_aside"])
                    stats["set_aside"] += [{"window": _stem(w), "name": n, "level": lv, "cells": c}
                                           for lv, n, c in aside[:max(room, 0)]]
                    print(f"{_stem(w)} set aside {len(aside)} rows ({cells} cells): "
                          f"{sorted({a[1] for a in aside})[:5]}", flush=True)
                if chunk:
                    if per_month:
                        held.append((w, fetched_at, body))
                else:
                    stats["empty_windows"] += 1
                    if per_month:  # kept for diagnosis; `.empty.gz` never satisfies the resume check
                        _write_raw(raw_dir, w, fetched_at, body, ".empty.gz")
                    live = _live_rows(con, w)
                    if live:  # an empty body would withdraw every key in the window
                        raise source.ShapeError(
                            f"{_stem(w)}: source returned no rows but price holds {live} live rows")
                obs += chunk
                print(f"t{w[0]} {w[1]} {s}..{e} rows={len(chunk)}", flush=True)
            if aside_cells > SET_ASIDE_MAX * (len(obs) + aside_cells):
                raise source.ShapeError(
                    f"{s}..{e}: set aside {aside_cells} of {len(obs) + aside_cells} cells, over {SET_ASIDE_MAX:.0%}")
            for k, v in store.merge(con, obs, todo, _now()).items():
                stats[k] += v
            total_rows += len(obs)
            stats["windows"] += len(todo)
            stats["months"] += 1
            if per_month:
                problems = dq.check(con, len(obs), kind)
                if problems:
                    stats["dq"] = problems
                    _fail(con, kind, started, total_rows, "dq_failed", stats, state_dir, "; ".join(problems))
                    return DQ_FAILED
                store.save_state(con, state_dir)
                for w, fetched_at, body in held:
                    _write_raw(raw_dir, w, fetched_at, body)

        if total_rows == 0 and con.execute("SELECT count(*) FROM price").fetchone()[0] == 0:
            # e.g. state deleted but raw kept: every chunk skipped, nothing fetched, nothing to publish
            raise source.SourceError(f"{kind} fetched 0 rows and price is empty: refusing to save an empty dataset")
        problems = [] if per_month else dq.check(con, total_rows, kind)
        if problems:
            stats["dq"] = problems
            _fail(con, kind, started, total_rows, "dq_failed", stats, state_dir, "; ".join(problems))
            return DQ_FAILED
        spread.build_dims(con, refs)
        spread.build_spread(con)
        stats["unpaired"] = spread.unpaired_commodities(con)
        dq.log_run(con, kind, started, total_rows, "ok", stats)
        store.save_state(con, state_dir)
        _write_tables(con, state_dir, DERIVED)
        return OK
    except Exception as ex:  # KeyboardInterrupt/SystemExit are BaseException: they propagate
        src = isinstance(ex, source.SourceError)
        status, msg = ("source_failed", str(ex)) if src else ("error", repr(ex))
        if con is None:  # state never opened: nowhere to log
            print(f"ERROR: {msg}", file=sys.stderr)
        else:
            try:
                _fail(con, kind, started, total_rows, status, stats, state_dir, msg)
            except Exception as ex2:
                print(f"ERROR: could not write run_log: {ex2!r}", file=sys.stderr)
        return SOURCE_FAILED

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m hp.cli")
    ap.add_argument("kind", choices=("backfill", "daily", "monthly"))
    ap.add_argument("--state", default="data/state", type=Path)
    ap.add_argument("--raw", default="data/raw", type=Path)
    a = ap.parse_args(argv)
    sys.exit(run(a.kind, date.today(), a.state, a.raw))


if __name__ == "__main__":
    main()
