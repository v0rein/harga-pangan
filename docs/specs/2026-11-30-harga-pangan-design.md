---
status: approved
date: 2026-11-30
---

# harga-pangan: Indonesian food price archive + price-spread dashboard

## Intent

Free public data product built on Bank Indonesia's PIHPS food prices. Portfolio piece #1 of two (BPS warehouse follows). Must be something real people use, not a pipeline demo.

Existing wrappers (cakfan/api-harga-pangan, tokenkoding, zapi.ink, a Kaggle dump to Feb 2026) serve recent windows or one-off snapshots. None offers:

1. full versioned bulk history, all market tiers, kota level;
2. detection of BI revising past values;
3. producer → wholesaler → retail spread over time.

Those three are the product.

## Users

Journalists, researchers, students, analysts. They want: download the whole history in one file; see where retail margins over producer are widening.

## Goals

- **Dataset of record (A):** daily prices 2018 → today, 4 tiers, national + province + kota, as Parquet. Updated every working day.
- **Revision log:** when PIHPS changes a past value, keep both values with the date seen.
- **Spread dashboard (B):** static page per commodity: retail vs producer (and wholesaler where present) over time, by province; table of provinces where spread widened most in last 4 weeks.
- **Data quality checks** that fail the run loudly: schema drift in source JSON, row-count drop vs previous day, price ≤ 0, non-numeric value.
- Runs at zero cost indefinitely.

## Non-goals

- Live API (existing wrappers cover it). Add when users ask.
- Telegram/alerts. Add when users ask.
- Market-level (`showPasar=true`) data. Add if kota proves too coarse.
- Causal claims about price moves.
- Accounts, backend, database server.

## Anti-goals (failure even if it works)

- Filling gaps: no-report days stay absent, never zero, never interpolated.
- Hammering BI's server. Backfill throttled; daily run fetches only a trailing window.
- Unattributed data. Every page and file states source PIHPS Bank Indonesia + "unofficial".
- Silent breakage: a source change must fail the run red, not publish empty/partial data.

## Source facts (probed 2026-11-30)

- Endpoint: `GET https://www.bi.go.id/hargapangan/WebSite/TabelHarga/GetGridDataKomoditas`
  params `price_type_id` (1 traditional, 2 modern, 3 wholesaler, 4 producer), `comcat_id` (`com_N` or `cat_N`, `|`-separated), `province_id`, `showKota`, `showPasar`, `tipe_laporan=1`, `start_date`, `end_date` (YYYY-MM-DD). No key.
- Response: `{"data":[{"no","name","level",<"DD/MM/YYYY">: "38,600", ...}]}`. Wide format, dates as keys, prices as strings with `,` thousands separator. `level` 0 national, 1 province, 2 kota.
- `province_id` is BI's internal id, not BPS/Kemendagri code (`11` returned Banten). Region and commodity IDs must be discovered from the site's reference endpoints (not yet located; the page `TabelHarga/PasarTradisionalDaerah` loads them).
- History: 2018-01-03 present; 2017-01 empty. Exact start date unknown.
- Only working market days are reported.
- Example 2026-11-20, `com_7`, national: traditional 38,600, producer 29,600.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Dataset of record | Strong DE (idempotency, revisions, DQ). Visually dull alone. |
| B | Spread dashboard | Novel story, gives users a reason to come. Needs A's data. |
| C | Alerts bot | Most crowded, weakest DE. |

**Picked: A as foundation, B as headline.** C dropped (see non-goals).

## Decided design

**Stack.** Python 3.12 (conda env `harga-pangan`), stdlib `urllib` for HTTP, DuckDB for transforms and Parquet I/O, plain SQL files. No dbt, no Airflow (txn-stream already shows both; YAGNI here). Tests: assert-based script, no pytest (same as txn-stream).

**Pipeline layers (DuckDB):**

1. `raw`: every response stored verbatim as gzipped JSON, keyed by (tier, commodity, province, start, end, fetched_at). Never mutated.
2. `stg_price`: long format: `date, tier, commodity_id, region_id, region_level, price_idr` (integer rupiah), plus `fetched_at`.
3. `price` (current truth): latest observed value per (date, tier, commodity, region).
4. `price_revision`: rows where a later fetch returned a different value for the same key: `old_price, new_price, first_seen, revised_seen`.
5. `spread`: per (date, commodity, region): retail (tier 1), wholesaler (tier 3), producer (tier 4), `retail_minus_producer`, `retail_over_producer`. Only commodities whose producer and retail series are the same good in the same unit (see open items).
6. Reference tables `dim_commodity`, `dim_region` from the source's own reference data.

**Runs.**

- `backfill`: one-time, chunked by tier × commodity × month, throttled (≥1 s between calls), resumable (skips chunks already in `raw`).
- `daily`: re-fetch trailing 30 days for all tiers. New dates append; changed past values go to `price_revision`. Idempotent: same input, same `price` table.

**Data quality (fail run, exit non-zero):** unexpected JSON keys/shape; unparseable price; price ≤ 0; today's row count < 80% of the median of the previous 5 runs; duplicate keys in `price`.

**Hosting (all free):**

- Code: public GitHub repo, MIT.
- Schedule: GitHub Actions cron, working days, after BI's daily publish.
- Dataset: Parquet files (`price`, `price_revision`, `spread`, dims) attached to a rolling GitHub Release (2 GB/file limit). Not committed to git, to avoid repo bloat.
- Dashboard: static site on GitHub Pages. Built in the same workflow from small precomputed JSON aggregates. No build toolchain unless the designer needs one.

**Dashboard (UI owned by designer):** commodity picker → national spread chart over time → province table sorted by 4-week spread change → per-province chart. Download links + attribution on every page.

## Calls made after builder check (author's calls, correctable)

- **Data license.** Code MIT. Data claims no license from us: "Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request." Plan task 0: read BI's site terms; if they forbid redistribution, ship code + scripts only and drop the public Release.
- **State between runs.** Durable state lives in GitHub Release assets: `price.parquet`, `price_revision.parquet`, `run_log.parquet` (row counts per run for the 80% check). Each run downloads them, applies the day's fetch, uploads replacements. Raw JSON is kept as one gzipped tarball per month on a separate `raw` Release, so all tables can be rebuilt from raw.
- **Reachability.** Endpoint only probed from a home IP. Plan task 1 is a throwaway Actions job that fetches one chunk. If datacenter IPs are blocked, fallback is Windows Task Scheduler on the author's PC running the same `daily` command and uploading via `gh release upload`.
- **Backfill runs locally**, once, resumable by skipping chunks already in `raw`. Only `daily` runs on Actions.
- **Revision window.** Daily: trailing 30 days. Plus a monthly job re-fetching the trailing 12 months at the same throttle. Older revisions are out of scope and stated in the README.
- **Disappearing values.** A value present before and absent in a later fetch of the same window is logged in `price_revision` with `new_price = NULL`. `price` keeps the last non-null value, flagged `withdrawn = true`. The row-count check compares the count of fetched rows, not `price` rows.
- **Retail tier.** Spread retail = tier 1 (traditional), the PIHPS headline. Tier 2 (modern) is shown as its own line, not used in the spread.

- **Terms verdict (checked 2026-12-01): redistribution allowed with attribution.** PBI No. 12 Tahun 2024 (Kebijakan Data dan Informasi BI), Pasal 21 ayat (4): external parties using data BI disseminates through public channels "harus mencantumkan Bank Indonesia sebagai sumber materi". No clause forbids reuse; the PIHPS site only has a privacy policy. Attribution string stays as above, plus a cite of the regulation in the README. Source: https://www.bi.go.id/id/publikasi/peraturan/Documents/PBI_122024.pdf

- **Reachability verdict (2026-12-01): Actions reaches bi.go.id.** `probe.yml` on ubuntu-latest got HTTP 200 with `"Semua Provinsi"` (run 46470889780). Task 6 uses the Actions cron; the local Task Scheduler fallback is not needed.

## Left to the builder

- Discover reference endpoints for commodity, region, and tier lists; map BI region IDs.
- Find the exact history start date per tier.
- Map which producer-tier commodities correspond to which retail commodities (e.g. producer may quote gabah vs retail beras; different unit means no spread for that pair, and it must be shown as such).
- Chunk sizes, throttle, retry/backoff values.
- Parquet partitioning (e.g. by year, tier).
- Cron hour.
- Chart library for the dashboard (designer's call).
