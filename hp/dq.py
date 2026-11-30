import json
import uuid
from datetime import datetime

MIN_RUNS = 5
RATIO = 0.8

def check(con, fetched_rows: int, kind: str) -> list[str]:
    """Read-only. Returns one message per failed check; [] means all pass."""
    msgs = []
    dups = con.execute(
        "SELECT count(*) FROM (SELECT 1 FROM price GROUP BY date, tier, commodity_id, region_id "
        "HAVING count(*) > 1)").fetchone()[0]
    if dups:
        msgs.append(f"duplicate primary keys in price: {dups} keys")
    bad = con.execute("SELECT count(*) FROM price WHERE price_idr <= 0").fetchone()[0]
    if bad:
        msgs.append(f"non-positive price_idr in price: {bad} rows")
    n, med = con.execute(
        "SELECT count(*), median(fetched_rows) FROM (SELECT fetched_rows FROM run_log "
        "WHERE kind = ? AND status = 'ok' ORDER BY started_at DESC LIMIT ?)", [kind, MIN_RUNS]).fetchone()
    if n >= MIN_RUNS and fetched_rows < RATIO * med:
        msgs.append(f"row count {fetched_rows} below threshold {RATIO * med:g} "
                    f"({RATIO} x median {med:g} of last {MIN_RUNS} ok {kind} runs)")
    return msgs

def log_run(con, kind: str, started_at: datetime, fetched_rows: int, status: str, stats: dict) -> None:
    con.execute("INSERT INTO run_log VALUES (?, ?, ?, ?, ?, ?)",
                [uuid.uuid4().hex, kind, started_at, fetched_rows, status, json.dumps(stats)])
