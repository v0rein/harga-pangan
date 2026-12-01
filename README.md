# harga-pangan

Daily Indonesian food prices from [PIHPS Bank Indonesia](https://www.bi.go.id/hargapangan), published as a full-history Parquet archive with a revision log and a producer-to-retail spread dataset.

> Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request.

Redistribution is permitted with attribution under [PBI No. 12 Tahun 2024](https://www.bi.go.id/id/publikasi/peraturan/Documents/PBI_122024.pdf), Pasal 21 ayat (4), which requires naming Bank Indonesia as the source of the material.

## Why this exists

PIHPS publishes daily retail prices for 21 strategic commodities across 34 provinces and 170 cities and regencies, at four market tiers. The data is excellent. Getting at it is not: the official site is a DevExpress grid over an undocumented JSON endpoint, and the existing community wrappers each solve a slice of the problem.

Three gaps this fills:

1. **Full bulk history.** Existing APIs serve a trailing window — 90 days, or 400 days per call. This archive holds every published day from 2018-01-01 to today, in one file.
2. **A revision log.** Bank Indonesia sometimes changes a price it already published. Every other source silently overwrites. Here both values are kept, with the date each was first seen.
3. **The producer-to-retail spread.** PIHPS publishes producer, wholesaler, modern-market and traditional-retail prices, but never side by side. This dataset joins them per day, commodity and region, so the margin between what a farmer receives and what a shopper pays is directly queryable.

## Download

No account, no key, no API. The files live on a rolling GitHub Release and are rewritten by each successful run.

| File | Contents |
|---|---|
| [`price.parquet`](https://github.com/v0rein/harga-pangan/releases/download/data/price.parquet) | every price ever published, current value per key |
| [`price_revision.parquet`](https://github.com/v0rein/harga-pangan/releases/download/data/price_revision.parquet) | every value BI later changed or withdrew |
| [`spread.parquet`](https://github.com/v0rein/harga-pangan/releases/download/data/spread.parquet) | retail vs producer per day, commodity and region |
| [`dim_commodity.parquet`](https://github.com/v0rein/harga-pangan/releases/download/data/dim_commodity.parquet) | commodity names and units per tier |
| [`dim_region.parquet`](https://github.com/v0rein/harga-pangan/releases/download/data/dim_region.parquet) | region names and levels |
| [`run_log.parquet`](https://github.com/v0rein/harga-pangan/releases/download/data/run_log.parquet) | one row per pipeline run, including failures |

Raw API responses are archived separately, one gzipped tarball per month, on the [`raw`](https://github.com/v0rein/harga-pangan/releases/tag/raw) release. Every table can be rebuilt from them.

### Query it without downloading

DuckDB reads the Release URL directly:

```sql
INSTALL httpfs; LOAD httpfs;

SELECT date, price_idr
FROM 'https://github.com/v0rein/harga-pangan/releases/download/data/price.parquet'
WHERE commodity_id = 'com_7'      -- Daging Ayam Ras Segar
  AND tier = 1                    -- Pasar Tradisional
  AND region_id = '0'             -- national
ORDER BY date DESC
LIMIT 30;
```

The widest retail-over-producer margins in the latest week:

```sql
SELECT s.date, c.name, r.name AS region, s.retail, s.producer,
       round(s.retail_over_producer, 2) AS ratio
FROM 'https://.../spread.parquet' s
JOIN 'https://.../dim_commodity.parquet' c
  ON c.commodity_id = s.commodity_id AND c.tier = 1
JOIN 'https://.../dim_region.parquet' r USING (region_id)
WHERE s.date > current_date - 7
ORDER BY ratio DESC LIMIT 20;
```

## Schemas

```
price(date DATE, tier TINYINT, commodity_id VARCHAR, region_id VARCHAR,
      region_level TINYINT, price_idr INTEGER, withdrawn BOOLEAN,
      first_seen TIMESTAMP, last_seen TIMESTAMP)
      -- PK (date, tier, commodity_id, region_id)

price_revision(date, tier, commodity_id, region_id,
      old_price INTEGER, new_price INTEGER,
      first_seen TIMESTAMP, revised_seen TIMESTAMP)

spread(date, commodity_id, region_id, retail INTEGER, modern INTEGER,
      wholesale INTEGER, producer INTEGER, retail_minus_producer INTEGER,
      retail_over_producer DOUBLE)

dim_commodity(commodity_id, tier, name, denomination, category_id)
dim_region(region_id, region_level, name, province_id)
run_log(run_id, kind, started_at, fetched_rows, status, stats JSON)
```

`tier`: 1 Pasar Tradisional, 2 Pasar Modern, 3 Pedagang Besar, 4 Produsen.

`region_id`: `'0'` national, `'16'` a province (Bank Indonesia's own id, **not** a BPS code), `'16/Kota Surabaya'` a city or regency. `region_level` is 0, 1, 2 respectively.

`price_idr` is integer rupiah per the unit in `dim_commodity.denomination`.

## What the numbers mean

**Missing days are missing.** PIHPS reports on market working days. A date with no survey is absent from the data. It is never zero and never interpolated. Any analysis should treat gaps as gaps.

**`withdrawn = true`** means a value that was published before and is now absent from the source for a window we re-fetched. The last known price is kept so the series does not silently change shape, but the row should be excluded from current-state queries.

**Revisions are caught within a window.** Each daily run re-fetches the trailing 30 days; a monthly run re-fetches the trailing 12 months. A revision Bank Indonesia makes to data older than 12 months will not be detected. This is a deliberate trade-off against request volume.

**Producer prices are only meaningful where production happens.** Across the full history, retail is recorded *below* producer in 0.6% of national rows, 6.9% of province rows and 8.7% of city rows. That is not an error in this pipeline: PIHPS surveys producer prices where a commodity is produced, so a region that does not grow chilies has a thin or unrepresentative producer figure for chilies. Nothing is filtered out — the dashboard flags these rows and the data keeps them. Prefer the national series, or a province you know produces the commodity.

## What's in it

Measured from the published archive on 2026-12-01.

| | |
|---|---|
| Prices | **17,248,329** rows, 2018-01-01 to 2026-11-30, 107 months |
| By tier | traditional 6,136,064 · modern 3,686,821 · wholesale 4,681,976 · producer 2,743,468 |
| Regions | national, 34 provinces, 170 cities and regencies |
| Commodities | 21, all with a producer comparison |
| Spread | 2,045,336 retail-vs-producer rows, from 2018-03-26 |

Producer prices start on 2018-03-26, about twelve weeks after the other tiers, so the spread starts there too. Producer coverage is thinner throughout: 2.7M rows against 6.1M for traditional retail.

The backfill took about four hours: one call per tier, commodity and month, at no more than one call per second. It set aside **12 price cells** in total. In December 2021, Bank Indonesia returned a 35th "province" named `Dum` for six chili and shallot commodities; Dum is a market in Sorong, not a province, and appears in none of Bank Indonesia's own reference lists. Those cells are not in `price`, are counted in `run_log`, and survive untouched in the `raw` archive. A run that would set aside more than 1% of a month's prices fails instead, so a real change in the source format still stops the pipeline.

The full archive needs about 3.2 GB of memory to load and merge, which fits a standard GitHub Actions runner.

## How it runs

```mermaid
flowchart LR
    BI[PIHPS JSON endpoint] -->|1 call per tier x commodity x month| RAW[raw/*.json.gz]
    RAW --> PARSE[parse_grid]
    PARSE --> MERGE[merge: insert / revise / withdraw]
    MERGE --> DQ{DQ gate}
    DQ -->|fail| LOG[run_log only, exit non-zero]
    DQ -->|pass| STATE[price + price_revision]
    STATE --> DERIVED[dim_* + spread]
    DERIVED --> REL[GitHub Release]
    DERIVED --> SITE[GitHub Pages dashboard]
```

Three commands, same pipeline:

```bash
python -m hp.cli backfill --state data/state --raw data/raw   # 2018-01-01 -> today, once, resumable
python -m hp.cli daily    --state data/state --raw data/raw   # trailing 30 days, weekdays via Actions
python -m hp.cli monthly  --state data/state --raw data/raw   # trailing 12 months, 1st of each month
```

Exit codes: `0` success, `1` a data-quality check failed, `2` the source failed or an unexpected error occurred. On any non-zero exit the published dataset is left untouched and only `run_log` is written — a bad run is recorded, never published.

The data-quality gate fails the run on duplicate keys, a non-positive price, or a fetched row count below 80% of the median of the last five successful runs of the same kind. A window that returns empty while the archive already holds live prices for it is treated as a source failure, because publishing it would withdraw every price in that window.

Everything runs on free infrastructure: GitHub Actions for the schedule, Release assets for state, Pages for the dashboard. There is no server and no database to pay for.

## Development

```bash
conda env create -f environment.yml
conda activate harga-pangan
python tests/test_source.py && python tests/test_store.py && python tests/test_dq.py \
  && python tests/test_spread.py && python tests/test_cli.py && python tests/test_export.py
```

Only dependency beyond the standard library is `duckdb`. Tests are plain assert scripts — no pytest, no fixtures framework. On Windows set `PYTHONIOENCODING=utf-8`.

Design doc: [`docs/specs/2026-11-30-harga-pangan-design.md`](docs/specs/2026-11-30-harga-pangan-design.md).
Implementation plan: [`docs/plans/2026-12-01-harga-pangan.md`](docs/plans/2026-12-01-harga-pangan.md).

## Deliberately not built

| Skipped | Add when |
|---|---|
| A live JSON API | someone asks for one; several community wrappers already serve recent windows |
| Telegram or email price alerts | the archive has users who want them |
| Market-level data (`showPasar`) | city level proves too coarse for a real question |
| Revisions older than 12 months | evidence that BI revises that far back |
| Incremental Parquet partitioning | `price.parquet` grows past comfortable single-file rewrite time |

## License

Code: MIT. Data: published by Bank Indonesia; redistributed here with attribution, under no additional license from this project.
