# harga-pangan Implementation Plan

> **For agentic workers:** Implement task-by-task in order; tick each checkbox (`- [ ]`) and commit when its task passes.

**Goal:** Publish a free, daily-updated PIHPS food price archive (Parquet, all 4 tiers, national/province/kota, with a revision log) and a static retail-vs-producer spread dashboard.

**Architecture:** `hp/source.py` fetches and parses PIHPS JSON into long rows. `hp/store.py` merges each fetch into DuckDB-managed Parquet state (`price`, `price_revision`, `run_log`), running data-quality (DQ) checks before anything is written. `hp/cli.py` drives `backfill` (local), `daily` and `monthly` (GitHub Actions). State lives in GitHub Release assets. `hp/export.py` writes small JSON files for a static site on GitHub Pages.

**Tech Stack:** Python 3.12 (conda env `harga-pangan`), stdlib `urllib`/`gzip`/`json`/`tarfile`, `duckdb` (the only third-party dependency), `gh` CLI, GitHub Actions, GitHub Pages.

**Spec:** `docs/specs/2026-11-30-harga-pangan-design.md`

## Global Constraints

- No-report days stay absent: never zero, never interpolated.
- Throttle at least 1 s between source calls. Retry 3× with backoff 5/15/45 s, then fail the run.
- Attribution on every page, file and README: `Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request.`
- A failed DQ check exits non-zero **before** any upload. A partial or empty publish never happens.
- Only `duckdb` beyond stdlib. Tests are assert-based scripts run with `python tests/test_x.py`; no pytest.
- Conda env `harga-pangan`, Python 3.12. Call the env's `python.exe` directly, not `conda run` (vault gotcha).
- Code MIT. The data is not relicensed.
- Zero cost: public repo, Actions, Releases, Pages.

## Source facts (probed 2026-11-30, binding for the parser)

Base `https://www.bi.go.id/hargapangan/WebSite/TabelHarga/`. No key; send a browser `User-Agent`.

- `GetRefPriceType`: `{"data":[{"id":1,"name":"Pasar Tradisional"},...]}`. Tiers: 1 traditional, 2 modern, 3 wholesaler, 4 producer.
- `GetRefProvince`: `{"data":[{"id":16,"name":"Jawa Timur"},...]}`. These are BI ids, not BPS codes.
- `GetRefCommodityAndCategory?price_type_id=N`: rows `{"id":"com_7","name":"Daging Ayam Ras Segar","cat_id":"cat_2","denomination":"kg","sort":..}`. Keep only `com_*` ids (21 commodities). Names can carry trailing spaces, so strip them.
- `GetRefRegency?province_id=N` returns `{"data":[]}`. Kota ids are not available.
- `GetGridDataKomoditas?price_type_id=T&comcat_id=com_N&province_id=&showKota=true&showPasar=false&tipe_laporan=1&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` returns every level in one call: `{"data":[{"no":"I","name":"Semua Provinsi","level":0,"27/11/2026":"38,200",...},{"no":"II","name":"Banten","level":1,...},{"no":1,"name":"Kota Serang","level":2,...}]}`. Kota rows follow their province row. On 2026-11-27 it returned 1 national, 33 province and 108 kota rows.
- **One commodity per call.** `comcat_id=com_7|com_8` returns a single unlabeled series.
- History exists from 2018-01-03; 2017-01 is empty. Only market working days appear.
- A 1-year call at province level took 43 s.

## Review Focus

1. A province with no kota rows followed by one that has them: kota must attach to the correct province. Test in Task 1.
2. One chunk fails after retries during `daily`: the run fails and that chunk's values are never marked withdrawn. Test in Task 2.
3. A kota and a province share a name stem (province `Bengkulu`, `Kota Bengkulu`): the keys stay distinct because they include level and parent. Test in Task 1.
4. First run with no prior state: tables are created and the row-count check is skipped. Test in Task 3.
5. A value withdrawn then republished: `price` is restored with `withdrawn=false` and the revision is logged NULL → value. Test in Task 2.

---

### Task 0: Scaffold, terms check, Actions reachability

**Files:**
- Create: `.gitignore` (`data/`, `*.duckdb`, `__pycache__/`, `site/data/`), `LICENSE` (MIT), `environment.yml` (python=3.12, duckdb), `.github/workflows/probe.yml`

- [ ] **Step 1:** `git init` in `D:\Portofolio\harga-pangan`, create the conda env from `environment.yml`, and commit the spec, plan and scaffold.
- [ ] **Step 2: Terms check.** Read the terms and disclaimer pages on bi.go.id (`/id/footer/disclaimer` or equivalent) and record the verdict in `docs/specs/...design.md` under "Calls made". **If redistribution is forbidden: stop and report.** In that case the plan changes (no public `data` Release).
- [ ] **Step 3: Reachability.** `probe.yml` is a `workflow_dispatch` job that curls one `GetGridDataKomoditas` call (tier 1, `com_7`, last 7 days) and fails unless the body contains `"Semua Provinsi"`. **Creating the public GitHub repo needs explicit user approval.** Ask first, then push and run it.
  Expected: job green. If it's red (blocked or 403), record it and switch Task 6 to the local Task Scheduler fallback.
- [ ] **Step 4:** Commit the result notes.

### Task 1: Source fetch + parse

**Files:**
- Create: `hp/__init__.py`, `hp/source.py`
- Test: `tests/test_source.py`, fixtures `tests/fixtures/grid_small.json` (hand-written in the real response shape), `tests/fixtures/grid_real.json` (one real response saved from a probe)

**Interfaces:**
- Produces:
  - `Obs = tuple[date, int, str, str, int, int]` = `(date, tier, commodity_id, region_id, region_level, price_idr)`
  - `parse_grid(payload: dict, tier: int, commodity_id: str, province_ids: dict[str, int]) -> list[Obs]`
  - `fetch_grid(tier: int, commodity_id: str, start: date, end: date) -> bytes` (raw body; throttled and retried per Global Constraints; raises `SourceError` after the last retry)
  - `fetch_refs() -> dict` with keys `tiers`, `provinces`, `commodities` (the commodity list is per tier)
  - `class SourceError(Exception)`, `class ShapeError(SourceError)`
- `region_id` rule: national `"0"`, province `str(bi_province_id)`, kota `f"{bi_province_id}/{kota_name}"`. The parent is the last level-1 row seen.

- [ ] **Step 1: Write failing tests**

```python
def test_parse_small():
    rows = parse_grid(load("grid_small.json"), 1, "com_7", {"Banten": 11, "Bengkulu": 7, "Aceh": 1})
    assert (date(2026,11,26), 1, "com_7", "0", 0, 38300) in rows
    assert (date(2026,11,26), 1, "com_7", "11/Kota Serang", 2, 37000) in rows
    # fixture: Aceh (no kota) then Bengkulu with "Kota Bengkulu"
    assert any(r[3] == "7/Kota Bengkulu" for r in rows)
    assert not any(r[3].startswith("1/") for r in rows)
    assert not any(r[5] <= 0 for r in rows)            # "-" and "" cells skipped, not zeroed

def test_shape_errors():
    for bad in ({"rows": []}, {"data": [{"name": "X", "level": 1, "26/11/2026": "38,300", "extra": 1}]},
                {"data": [{"no": "I", "name": "Semua Provinsi", "level": 0, "26/11/2026": "abc"}]},
                {"data": [{"no": "II", "name": "Atlantis", "level": 1}]}):   # unknown province
        try: parse_grid(bad, 1, "com_7", {"Banten": 11}); assert False
        except ShapeError: pass

def test_parse_real_fixture():
    rows = parse_grid(load("grid_real.json"), 1, "com_7", REAL_PROVINCES)
    assert len({r[3] for r in rows}) == len(load("grid_real.json")["data"])
```

- [ ] **Step 2:** `python tests/test_source.py` fails with ImportError.
- [ ] **Step 3:** Implement. Allowed keys are `no`, `name`, `level`, and `^\d{2}/\d{2}/\d{4}$`; anything else raises `ShapeError`. Price `"38,600"` becomes `38600`. `"-"`, `""` and `null` are skipped. Anything else non-numeric, or a value ≤ 0, raises `ShapeError`.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: PIHPS fetch and parse`.

### Task 2: Merge into state (price, revisions, withdrawals)

**Files:**
- Create: `hp/store.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Consumes: `Obs` from Task 1
- Produces:
  - `Window = tuple[int, str, date, date]` = `(tier, commodity_id, start, end)`, a fully fetched chunk
  - `open_state(state_dir: Path) -> duckdb.DuckDBPyConnection` loads `price.parquet`, `price_revision.parquet` and `run_log.parquet` if they exist, otherwise creates empty tables
  - `merge(con, obs: list[Obs], windows: list[Window], fetched_at: datetime) -> dict` returns `{"new": int, "revised": int, "withdrawn": int, "restored": int}`
  - `save_state(con, state_dir: Path) -> None` writes Parquet (zstd) atomically (temp file, then rename)
- Schemas:
  - `price(date DATE, tier TINYINT, commodity_id VARCHAR, region_id VARCHAR, region_level TINYINT, price_idr INTEGER, withdrawn BOOLEAN, first_seen TIMESTAMP, last_seen TIMESTAMP)`, PK `(date, tier, commodity_id, region_id)`
  - `price_revision(date, tier, commodity_id, region_id, old_price INTEGER NULL, new_price INTEGER NULL, first_seen TIMESTAMP, revised_seen TIMESTAMP)`

Merge rules:
- A new key is inserted.
- The same key with a different price updates `price` and logs a revision.
- A key in `price`, not withdrawn, inside a window (same tier and commodity, date in [start, end]) but absent from `obs` is set to `withdrawn=true` with its price kept, and logs a revision `new_price=NULL`.
- A withdrawn key that reappears gets `withdrawn=false`, takes the new price, and logs a revision `old_price=NULL`.
- Withdrawal is judged **only inside `windows`**, so a chunk that was never fetched never withdraws anything.

- [ ] **Step 1: Write failing tests:** `test_insert`, `test_revision`, `test_withdraw_only_inside_windows` (state has keys for `com_7` and `com_8`, `merge` is called with obs and a window only for `com_7`, and `com_8` rows stay untouched), `test_restore`, and `test_idempotent` (the same merge twice gives an identical `price` and no new revisions on the second pass).
- [ ] **Step 2:** Tests fail.
- [ ] **Step 3:** Implement as SQL over a temp table `obs`, all inside one `BEGIN … COMMIT`.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: merge with revision and withdrawal log`.

### Task 3: Data-quality gate + run log

**Files:**
- Create: `hp/dq.py`
- Test: `tests/test_dq.py`

**Interfaces:**
- Produces:
  - `check(con, fetched_rows: int, kind: str) -> list[str]`, an empty list when all checks pass
  - `log_run(con, kind: str, started_at: datetime, fetched_rows: int, status: str, stats: dict) -> None`
  - `run_log(run_id VARCHAR, kind VARCHAR, started_at TIMESTAMP, fetched_rows INTEGER, status VARCHAR, stats JSON)`
- Checks:
  - (a) duplicate PKs in `price`
  - (b) `price_idr <= 0`
  - (c) `fetched_rows < 0.8 * median(fetched_rows)` over the last 5 `status='ok'` runs of the same `kind`, skipped when fewer than 5 exist

  Shape and parse errors are already raised by Task 1.

- [ ] **Step 1: Failing tests:** `test_first_run_skips_rowcount` (empty `run_log`, check returns `[]`), `test_rowcount_drop` (5 ok runs at 1000, then 700, returns a message containing `"row count"`), `test_duplicate_and_nonpositive`.
- [ ] **Step 2:** Tests fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: DQ gate and run log`.

### Task 4: Dimensions + spread

**Files:**
- Create: `hp/spread.py`
- Test: `tests/test_spread.py`

**Interfaces:**
- Consumes: `fetch_refs()` output, the `price` table
- Produces:
  - `build_dims(con, refs: dict) -> None` creates `dim_commodity(commodity_id, tier, name, denomination, category_id)` and `dim_region(region_id, region_level, name, province_id)`. `dim_region` is derived from distinct `price` rows plus the province ref.
  - `build_spread(con) -> None` creates `spread(date, commodity_id, region_id, retail INTEGER, modern INTEGER NULL, wholesale INTEGER NULL, producer INTEGER, retail_minus_producer INTEGER, retail_over_producer DOUBLE)`
- Rules:
  - Retail = tier 1, producer = tier 4, from non-withdrawn rows only.
  - Pair on the same `commodity_id` only when `dim_commodity.denomination` is equal for tiers 1 and 4. Unpaired commodities are absent from `spread` and listed by `unpaired_commodities(con) -> list[str]`, which the dashboard shows as "no producer comparison".
  - A row needs both retail and producer present on that date; nothing is carried forward.

- [ ] **Step 1: Failing tests:** `test_spread_values` (retail 38600, producer 29600 gives minus 9000 and over 1.304 to 3 decimals), `test_missing_producer_day_absent`, `test_denomination_mismatch_unpaired`, `test_withdrawn_excluded`.
- [ ] **Step 2:** Tests fail.
- [ ] **Step 3:** Implement as SQL.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: dims and spread`.

### Task 5: CLI runs + raw archive

**Files:**
- Create: `hp/cli.py` (entry `python -m hp.cli {backfill,daily,monthly} --state data/state --raw data/raw`)
- Test: `tests/test_cli.py` (monkeypatches `hp.source.fetch_grid` and `fetch_refs` with fixture bytes; no network)

**Interfaces:**
- Consumes: Tasks 1–4
- Produces:
  - Raw files `data/raw/YYYY-MM/t{tier}_{commodity_id}_{start}_{end}_{fetched_at:%Y%m%dT%H%M%S}.json.gz`, one per call, never overwritten
  - `run(kind: str, today: date, state_dir: Path, raw_dir: Path) -> int`, the exit code: 0 ok, 1 DQ failed, 2 source failed
- Windows:
  - `daily`: every tier × commodity for `[today-30d, today]`
  - `monthly`: `[today-365d, today]`, chunked by month
  - `backfill`: 2018-01-01 → today, chunked by month, skipping a chunk when any raw file for its `(tier, commodity, start, end)` exists
  - Chunk size is a module constant `CHUNK_DAYS_MAX = 31`. `ponytail:` measure it during backfill and raise it if calls stay fast.
- Flow: fetch all windows (write raw, parse), then `merge`, `check`, and `build_dims`/`build_spread`. If the check passes, `save_state` and `log_run('ok')`. If it fails, log the run as `'dq_failed'`, write only `run_log`, and exit 1. A `SourceError` exits 2 with nothing saved except `run_log`.
- **Backfill merges per calendar month, not once** (measured 2026-12-01, Task 2 review): a single 26M-row merge gives each key ~90 candidate windows in the `IN_WINDOW` EXISTS, and `open_state` would hold 26M rows in a PK index. Per month that is ~300k obs rows against ~84 windows. `daily` and `monthly` are already small enough to merge in one pass.
- Backfill does not keep all months in one connection: merge a month, `save_state`, and move on. Peak memory stays at one month plus accumulated `price`.

- [ ] **Step 1: Failing tests:** `test_daily_happy` (exit 0, Parquet files exist), `test_source_failure_saves_nothing` (`fetch_grid` raises on the 3rd chunk, exit 2, `price.parquet` unchanged), `test_backfill_resumes` (pre-created raw file means that chunk's fetch is not called).
- [ ] **Step 2:** Tests fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Tests pass. Then a live smoke: `python -m hp.cli daily` against the real source, exit 0, and `price` has more than 0 rows for 4 tiers.
- [ ] **Step 5:** Commit `feat: CLI runs and raw archive`.
- [ ] **Step 6 (manual, local, long):** start `backfill`. Estimate ~9,000 calls. Report the measured duration and row count. It may run in the background across sessions.

### Task 6: Release sync + scheduled workflows

**Files:**
- Create: `scripts/sync.sh` (`pull` | `push`), `.github/workflows/daily.yml`, `.github/workflows/monthly.yml`

**Interfaces:**
- `data` Release (tag `data`, rolling) holds `price.parquet`, `price_revision.parquet`, `run_log.parquet`, `spread.parquet`, `dim_commodity.parquet`, `dim_region.parquet`.
- `raw` Release holds `raw-YYYY-MM.tar.gz`.
- `sync.sh pull` downloads all `data` assets plus the current month's raw tarball (missing assets are fine on the first run). `sync.sh push` uploads with `gh release upload --clobber` and re-tars the touched months.
- `daily.yml`: cron `0 10 * * 1-5` (17:00 WIB) plus `workflow_dispatch`. Steps: pull, run `daily`, then push **only if exit 0** (`run_log` is always pushed, so failures are recorded), then build and deploy the site (Task 7). `monthly.yml`: cron `0 12 1 * *`, `kind=monthly`, `timeout-minutes: 300`.
- Fallback if Task 0 Step 3 was red: `scripts/daily.ps1` runs the same pull/run/push locally, registered with `schtasks`. No `.yml` cron in that case.

- **Memory check (Task 2 review S3):** `daily` loads the full `price` state (~26M rows) into a table with a composite VARCHAR PK, which builds an ART index. Before Step 2, measure peak RSS of `open_state` locally on the real backfill state. If it is above 8 GB, drop the PK from `price`: Task 3's duplicate check already guards it, and DuckDB's PK index is the memory cost. `ponytail:` the upgrade is partitioned Parquet per year, loading only the windows the run touches.
- **Memory measured 2026-12-01:** `open_state` on the full 17,248,329-row state peaks at 3.15 GB working set, loads in ~70s. Under the 8 GB ceiling, so the `price` PK stays; do not drop it. Fits a 16 GB Actions runner comfortably.
- [ ] **Step 1:** Seed both Releases from the finished backfill (`sync.sh push`).
- [ ] **Step 2:** `gh workflow run daily.yml`, then `gh run watch`. Expected: green, the `data` asset `updated_at` is fresh, and `run_log` has a new `ok` row.
- [ ] **Step 3:** Commit `ci: daily and monthly runs`.

### Task 7: Dashboard export + static site

**Files:**
- Create: `hp/export.py`, `site/` (owned by `lil-slim:designer`)
- Test: `tests/test_export.py`

**Interfaces:**
- `export(con, out: Path) -> None` writes:
  - `out/index.json`: `{"updated": "YYYY-MM-DD", "commodities": [{"id","name","denomination","paired": bool}], "attribution": "<Global Constraints string>", "downloads": {<file>: <release URL>}}`
  - `out/spread_{commodity_id}.json`: `{"national": [[date, retail, producer, modern, wholesale]], "provinces": [{"region_id","name","latest_over","change_4w"}], "province_series": {region_id: [[date, retail, producer]]}}`
- `change_4w` = `retail_over_producer` at the latest date minus the value at the latest date ≤ latest−28 d. It's null if either is missing. Provinces are sorted by `change_4w` descending, nulls last.
- **Levels shown (user decision 2026-12-01, measured):** the dashboard shows national + province only. Kota rows stay in the Parquet download, off the dashboard. Measured on the 2026-11 smoke: retail < producer in 0% of national rows, 8.6% of province rows, 11.3% of kota rows (2,083 of 20,900). Cause: a region's producer price is only meaningful where it produces that commodity, so a non-producing region gets a thin survey. Extremes: Maluku Utara `com_14` retail 170,000 vs producer 50,000 (3.4x); Kab. Manokwari `com_16` retail 67,500 vs producer 124,000 (0.54x).
- `export` must therefore emit, per province row, `inverted: bool` (`retail_over_producer < 1`). Nothing is dropped or filtered: the spread table keeps every row. The site marks inverted rows and carries this note: a region's producer price is only surveyed where the commodity is produced, so a local producer price above retail means the producer survey is not representative of that region.
- Site layout (per the spec): commodity picker, then the national spread chart, the province table, and a per-province chart. Download links and attribution go on every page. Unpaired commodities show "no producer comparison". Plain static files, no build step unless the designer needs one; the chart library is the designer's call.

- [ ] **Step 1: Failing tests:** `test_change_4w` (fixture values give the expected delta and the null case), `test_index_has_attribution`.
- [ ] **Step 2:** Tests fail. **Step 3:** Implement `export.py`. **Step 4:** Tests pass.
- [ ] **Step 5:** Designer builds `site/` against a sample export. Check it in the browser with a screenshot.
- [ ] **Step 6:** Add Pages deploy to `daily.yml` (`actions/upload-pages-artifact` + `actions/deploy-pages`). Commit `feat: spread dashboard`.

### Task 8: README

**Files:** Create `README.md`

- [ ] **Step 1:** Write the README: what it is and why (the 3 gaps), the attribution string, the download URLs, the schema of each Parquet file, a DuckDB one-liner reading the Release URL directly, the revision semantics (30-day and 12-month windows; older revisions not caught), a mermaid flow, measured numbers from the backfill, and a skipped/add-when list (API, alerts, market level).
- [ ] **Step 2:** Commit `docs: README`.
