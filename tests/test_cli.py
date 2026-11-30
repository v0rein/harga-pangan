import contextlib
import gzip
import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import duckdb
import hp.dq
import hp.source
import hp.store
from hp import cli
from hp.source import SourceError

TODAY = date(2026, 12, 1)
COMS = ("com_7", "com_8")
TIER_PRICE = {1: 38300, 2: 36000, 3: 33000, 4: 29600}

REFS = {
    "tiers": [{"id": t, "name": f"tier{t}"} for t in (1, 2, 3, 4)],
    "provinces": [{"id": 11, "name": "Banten"}, {"id": 1, "name": "Aceh"}],
    "commodities": {
        t: [{"id": c, "name": f"name {c}", "cat_id": "cat_1", "denomination": "kg"} for c in COMS]
        for t in (1, 2, 3, 4)
    },
}

def payload(tier, start):
    k = start.strftime("%d/%m/%Y")
    p = TIER_PRICE[tier]
    return json.dumps({"data": [
        {"no": "I", "name": "Semua Provinsi", "level": 0, k: f"{p:,}"},
        {"no": "II", "name": "Banten", "level": 1, k: f"{p - 100:,}"},
        {"no": 1, "name": "Kota Serang", "level": 2, k: f"{p - 200:,}"},
    ]}).encode()

CLOCK = datetime(2026, 12, 1, 10, 0, 0)

class Env:
    """Records fetch_grid calls; fail_on = 1-based call number that raises SourceError;
    body(tier, commodity_id, start, end) -> bytes overrides the response."""
    def __init__(self, fail_on=None, body=None):
        self.calls = []
        self.fail_on = fail_on
        self.body = body

    def fetch(self, tier, commodity_id, start, end):
        self.calls.append((tier, commodity_id, start, end))
        if self.fail_on == len(self.calls):
            raise SourceError("boom")
        if self.body:
            return self.body(tier, commodity_id, start, end)
        return payload(tier, start)

    def now(self):  # one clock for every Env, so two runs never share a raw file name
        global CLOCK
        CLOCK += timedelta(seconds=2)
        return CLOCK

@contextlib.contextmanager
def patched(env, refs=None, **extra):
    """extra: `check` patches hp.dq, `merge` patches hp.store."""
    targets = {(hp.source, "fetch_grid"): env.fetch, (hp.source, "fetch_refs"): lambda: refs or REFS,
               (cli, "_now"): env.now}
    targets.update({(hp.dq if k == "check" else hp.store, k): v for k, v in extra.items()})
    saved = {key: getattr(key[0], key[1]) for key in targets}
    for (mod, name), v in targets.items():
        setattr(mod, name, v)
    try:
        yield
    finally:
        for (mod, name), v in saved.items():
            setattr(mod, name, v)

def dirs():
    tmp = tempfile.TemporaryDirectory()
    return tmp, Path(tmp.name) / "state", Path(tmp.name) / "raw"

def rows(state, sql):
    return duckdb.connect(":memory:").execute(sql.replace("{s}", state.as_posix() + "/")).fetchall()

def statuses(state):
    return [r[0] for r in rows(state, "SELECT status FROM read_parquet('{s}run_log.parquet') ORDER BY started_at")]

def test_daily_happy():
    tmp, state, raw = dirs()
    with tmp, patched(Env()):
        assert cli.run("daily", TODAY, state, raw) == 0
        for n in ("price", "price_revision", "run_log", "dim_commodity", "dim_region", "spread"):
            assert (state / f"{n}.parquet").exists(), n
        tiers = rows(state, "SELECT DISTINCT tier FROM read_parquet('{s}price.parquet') ORDER BY tier")
        assert [t[0] for t in tiers] == [1, 2, 3, 4], tiers
        assert rows(state, "SELECT count(*) FROM read_parquet('{s}spread.parquet')")[0][0] > 0
        assert statuses(state) == ["ok"]

def test_source_failure_saves_nothing():
    tmp, state, raw = dirs()
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        before = {n: (state / f"{n}.parquet").read_bytes() for n in ("price", "price_revision", "spread")}
        with patched(Env(fail_on=3)):
            assert cli.run("daily", TODAY, state, raw) == 2
        for n, b in before.items():
            assert (state / f"{n}.parquet").read_bytes() == b, n
        assert statuses(state) == ["ok", "source_failed"]

def test_dq_failure_keeps_good_state():
    tmp, state, raw = dirs()
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        before = {n: (state / f"{n}.parquet").read_bytes() for n in ("price", "price_revision", "spread")}
        with patched(Env(), check=lambda con, n, kind: ["forced failure"]):
            assert cli.run("daily", TODAY, state, raw) == 1
        for n, b in before.items():
            assert (state / f"{n}.parquet").read_bytes() == b, n
        assert statuses(state) == ["ok", "dq_failed"]

def test_failure_on_first_run_writes_only_run_log():
    tmp, state, raw = dirs()
    with tmp, patched(Env(fail_on=1)):
        assert cli.run("daily", TODAY, state, raw) == 2
        assert sorted(p.name for p in state.iterdir()) == ["run_log.parquet"]
        assert statuses(state) == ["source_failed"]

def test_backfill_resumes():
    tmp, state, raw = dirs()
    today = date(2018, 2, 10)
    s, e = date(2018, 1, 1), date(2018, 1, 31)
    pre = raw / "2018-01" / f"t1_com_7_{s}_{e}_20180201T000000.json.gz"
    pre.parent.mkdir(parents=True)
    pre.write_bytes(gzip.compress(payload(1, s)))
    env = Env()
    with tmp, patched(env):
        assert cli.run("backfill", today, state, raw) == 0
        assert (1, "com_7", s, e) not in env.calls
        assert (1, "com_8", s, e) in env.calls
        assert len(env.calls) == 2 * 8 - 1, len(env.calls)  # Jan + Feb chunks x 8, minus the archived one
        # a finished backfill archives every chunk: a second pass fetches nothing
        env2 = Env()
        with patched(env2):
            assert cli.run("backfill", today, state, raw) == 0
        assert env2.calls == []

def test_raw_written_and_not_overwritten():
    tmp, state, raw = dirs()
    with tmp, patched(Env()):
        assert cli.run("daily", TODAY, state, raw) == 0
        assert cli.run("daily", TODAY, state, raw) == 0
        files = sorted(raw.rglob("*.json.gz"))
        assert len(files) == 2 * 8, len(files)
        start = TODAY - timedelta(days=30)
        for tier in (1, 2, 3, 4):
            for c in COMS:
                mine = [f for f in files if f.name.startswith(f"t{tier}_{c}_{start}_{TODAY}_")]
                assert len(mine) == 2, mine
                assert mine[0].parent.name == "2026-11"  # folder from the window start
                bodies = [json.loads(gzip.decompress(f.read_bytes())) for f in mine]
                assert bodies[0] == bodies[1] == json.loads(payload(tier, start))
                assert mine[0].name != mine[1].name

def test_window_bounds():
    tmp, state, raw = dirs()
    with tmp:
        env = Env()
        with patched(env):
            assert cli.run("daily", TODAY, state, raw) == 0
        want = {(t, c, TODAY - timedelta(days=30), TODAY) for t in (1, 2, 3, 4) for c in COMS}
        assert set(env.calls) == want and len(env.calls) == len(want)

        env = Env()
        with patched(env):
            assert cli.run("monthly", TODAY, state, raw) == 0
        spans = sorted({(s, e) for _, _, s, e in env.calls})
        assert spans[0][0] == TODAY - timedelta(days=365) and spans[-1][1] == TODAY, spans
        for (s, e), (s2, _) in zip(spans, spans[1:]):
            assert s2 == e + timedelta(days=1), (e, s2)  # contiguous: no gap, no overlap
        for s, e in spans:
            assert (s.year, s.month) == (e.year, e.month) and (e - s).days < cli.CHUNK_DAYS_MAX
        assert {(t, c) for t, c, *_ in env.calls} == {(t, c) for t in (1, 2, 3, 4) for c in COMS}
        assert len(env.calls) == len(spans) * 8

def test_backfill_months_merge_separately():
    tmp, state, raw = dirs()
    calls = []
    real = hp.store.merge
    def spy(con, obs, windows, fetched_at):
        calls.append(windows)
        return real(con, obs, windows, fetched_at)
    with tmp:
        with patched(Env(), merge=spy):
            assert cli.run("backfill", date(2018, 3, 15), state, raw) == 0
        assert len(calls) == 3, len(calls)
        for ws in calls:
            assert len({(w[2].year, w[2].month) for w in ws}) == 1 and len(ws) == 8
        calls.clear()
        with patched(Env(), merge=spy):
            assert cli.run("daily", TODAY, state, raw) == 0
        assert len(calls) == 1

def test_backfill_dq_failure_keeps_earlier_months():
    tmp, state, raw = dirs()
    n = []
    def check(con, rows_, kind):
        n.append(1)
        return ["bad"] if len(n) == 2 else []
    with tmp, patched(Env(), check=check):
        assert cli.run("backfill", date(2018, 3, 15), state, raw) == 1
        got = rows(state, "SELECT DISTINCT date_trunc('month', date) FROM read_parquet('{s}price.parquet')")
        assert len(got) == 1, got  # month 1 saved, month 2 rejected
        assert statuses(state) == ["dq_failed"]
        assert not list((raw / "2018-02").glob("*")) if (raw / "2018-02").exists() else True

def test_exit_codes():
    tmp, state, raw = dirs()
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        with patched(Env(), check=lambda con, n, kind: ["bad"]):
            assert cli.run("daily", TODAY, state, raw) == 1
        with patched(Env(fail_on=1)):
            assert cli.run("daily", TODAY, state, raw) == 2
        env = Env()
        def no_refs():
            raise SourceError("refs down")
        with patched(env):
            hp.source.fetch_refs = no_refs
            assert cli.run("daily", TODAY, state, raw) == 2
            assert env.calls == []

EMPTY = b'{"data": []}'
PARQUETS = ("price", "price_revision", "spread")

def snapshot(state):
    return {n: (state / f"{n}.parquet").read_bytes() for n in PARQUETS}

def run_stats(state):
    return [json.loads(r[0]) for r in rows(state, "SELECT stats FROM read_parquet('{s}run_log.parquet') ORDER BY started_at")]

def n_withdrawn(state):
    return rows(state, "SELECT count(*) FROM read_parquet('{s}price.parquet') WHERE withdrawn")[0][0]

def test_empty_window_with_prior_state_fails():
    tmp, state, raw = dirs()
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        before = snapshot(state)
        env = Env(body=lambda t, c, s, e: EMPTY if (t, c) == (2, "com_8") else payload(t, s))
        with patched(env):
            assert cli.run("daily", TODAY, state, raw) == 2
        assert snapshot(state) == before
        assert n_withdrawn(state) == 0
        assert statuses(state) == ["ok", "source_failed"]
        assert "t2_com_8" in run_stats(state)[-1]["error"]

def test_empty_window_without_prior_state_ok():
    tmp, state, raw = dirs()
    today = date(2018, 2, 10)
    s, e = date(2018, 1, 1), date(2018, 1, 31)
    hole = (1, "com_7", s, e)
    env = Env(body=lambda t, c, st, en: EMPTY if (t, c, st, en) == hole else payload(t, st))
    with tmp:
        with patched(env):
            assert cli.run("backfill", today, state, raw) == 0
        assert run_stats(state)[-1]["empty_windows"] == 1
        # the empty body never satisfies the resume check
        assert not cli._archived(raw, hole)
        assert cli._archived(raw, (1, "com_8", s, e))
        env2 = Env(body=env.body)
        with patched(env2):
            assert cli.run("backfill", today, state, raw) == 0
        assert env2.calls == [hole], env2.calls
        assert run_stats(state)[-1]["empty_windows"] == 1
        # once BI serves data, it is fetched and finally archived
        env3 = Env()
        with patched(env3):
            assert cli.run("backfill", today, state, raw) == 0
        assert env3.calls == [hole] and cli._archived(raw, hole)
        assert run_stats(state)[-1]["empty_windows"] == 0  # key present on a clean run too

def test_partial_month_resume_merges_only_missing_windows():
    tmp, state, raw = dirs()
    today = date(2018, 1, 31)
    with tmp:
        with patched(Env()):
            assert cli.run("backfill", today, state, raw) == 0
        for f in raw.rglob("t[34]_*.json.gz"):  # tiers 1,2 stay archived; 3,4 must be re-fetched
            f.unlink()
        env = Env()
        with patched(env):
            assert cli.run("backfill", today, state, raw) == 0
        assert sorted({c[0] for c in env.calls}) == [3, 4] and len(env.calls) == 4
        assert n_withdrawn(state) == 0
        assert rows(state, "SELECT count(*) FROM read_parquet('{s}price.parquet')")[0][0] == 24

def test_unexpected_error_logs_and_exits_2():
    tmp, state, raw = dirs()
    def boom(con, obs, windows, fetched_at):
        raise ValueError("duplicate key in obs")
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        before = snapshot(state)
        with patched(Env(), merge=boom):
            assert cli.run("daily", TODAY, state, raw) == 2
        assert snapshot(state) == before
        assert statuses(state) == ["ok", "error"]
        assert "ValueError" in run_stats(state)[-1]["error"]

def test_base_exceptions_propagate():
    tmp, state, raw = dirs()
    def ctrl_c(*a):
        raise KeyboardInterrupt
    with tmp, patched(Env(), merge=ctrl_c):
        try:
            cli.run("daily", TODAY, state, raw)
        except KeyboardInterrupt:
            return
        raise AssertionError("KeyboardInterrupt was swallowed")

def test_source_failure_mid_backfill_keeps_earlier_months():
    tmp, state, raw = dirs()
    with tmp, patched(Env(fail_on=2 * 8 + 1)):  # first call of month 3
        assert cli.run("backfill", date(2018, 3, 15), state, raw) == 2
        got = rows(state, "SELECT DISTINCT date_trunc('month', date) FROM read_parquet('{s}price.parquet')")
        assert len(got) == 2, got
        assert statuses(state) == ["source_failed"]
        assert not (raw / "2018-03").exists()

def test_bad_json_body_exits_2():
    tmp, state, raw = dirs()
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        before = snapshot(state)
        with patched(Env(body=lambda *a: b"<html>maintenance</html>")):
            assert cli.run("daily", TODAY, state, raw) == 2
        assert snapshot(state) == before
        assert statuses(state) == ["ok", "source_failed"]

def test_backfill_all_archived_empty_state_fails():
    tmp, state, raw = dirs()
    today = date(2018, 1, 31)
    with tmp:
        with patched(Env()):
            assert cli.run("backfill", today, state, raw) == 0
        for f in state.glob("*.parquet"):
            f.unlink()
        env = Env()
        with patched(env):
            assert cli.run("backfill", today, state, raw) == 2
        assert env.calls == []
        assert sorted(p.name for p in state.iterdir()) == ["run_log.parquet"]
        assert statuses(state) == ["source_failed"]

def test_real_dq_check_wired():
    tmp, state, raw = dirs()
    with tmp:
        for _ in range(5):  # real hp.dq.check, never patched
            with patched(Env()):
                assert cli.run("daily", TODAY, state, raw) == 0
        before = snapshot(state)
        def national_only(t, c, s, e):
            d = json.loads(payload(t, s))
            d["data"] = d["data"][:1]
            return json.dumps(d).encode()
        with patched(Env(body=national_only)):  # 8 rows < 0.8 x median 24
            assert cli.run("daily", TODAY, state, raw) == 1
        assert snapshot(state) == before
        assert statuses(state)[-1] == "dq_failed" and len(statuses(state)) == 6

def dum_body(n_kota):
    """payload plus an unknown province 'Dum' holding n_kota kota rows"""
    def body(t, c, s, e):
        d = json.loads(payload(t, s))
        k = s.strftime("%d/%m/%Y")
        d["data"] += [{"no": "XXXVI", "name": "Dum", "level": 1, k: "50,000"}]
        d["data"] += [{"no": i, "name": f"Dum {i}", "level": 2, k: "51,000"} for i in range(n_kota)]
        return json.dumps(d).encode()
    return body

def test_set_aside_logged_and_run_ok():
    tmp, state, raw = dirs()
    def body(t, c, s, e):  # 400 real kota cells, then one unknown province (1 cell): well under 1%
        d = json.loads(payload(t, s))
        k = s.strftime("%d/%m/%Y")
        d["data"] += [{"no": i, "name": f"Kota {i}", "level": 2, k: "37,000"} for i in range(400)]
        d["data"] += [{"no": "XXXVI", "name": "Dum", "level": 1, k: "50,000"}]
        return json.dumps(d).encode()
    with tmp, patched(Env(body=body)):
        assert cli.run("daily", TODAY, state, raw) == 0
        st = run_stats(state)[-1]
        assert st["set_aside_rows"] == 8 and len(st["set_aside"]) == 8, st
        assert st["set_aside"][0]["name"] == "Dum" and st["set_aside"][0]["level"] == 1
        assert rows(state, "SELECT count(*) FROM read_parquet('{s}price.parquet') WHERE region_id LIKE '%Dum%'")[0][0] == 0
        assert statuses(state) == ["ok"]

def test_set_aside_over_threshold_fails():
    tmp, state, raw = dirs()
    with tmp:
        with patched(Env()):
            assert cli.run("daily", TODAY, state, raw) == 0
        before = snapshot(state)
        with patched(Env(body=dum_body(50))):  # 51 of 54 cells per window sit under Dum
            assert cli.run("daily", TODAY, state, raw) == 2
        assert snapshot(state) == before
        assert statuses(state) == ["ok", "source_failed"]
        assert "set aside" in run_stats(state)[-1]["error"]

def test_raw_write_is_atomic():
    tmp, state, raw = dirs()
    w = (1, "com_7", date(2026, 11, 1), date(2026, 12, 1))
    real = gzip.compress
    def die(b):
        raise OSError("disk full")
    with tmp:
        gzip.compress = die
        try:
            cli._write_raw(raw, w, CLOCK, b"x")
        except OSError:
            pass
        finally:
            gzip.compress = real
        assert not cli._archived(raw, w)
        assert list(raw.rglob("*")) == [raw / "2026-11"], list(raw.rglob("*"))  # no tmp debris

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
