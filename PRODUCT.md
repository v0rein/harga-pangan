# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: Indonesian journalists.** They need a citable number today, usually on a phone and on deadline: a headline figure, a source line they can quote, and a file they can download. They have little patience for method notes, so the caveats that matter have to be visible without being read in full.

Secondary, not designed for first: researchers and analysts who download the full Parquet history and read the schema; students who learn from the pipeline; recruiters and engineers who evaluate the repository.

## Product Purpose

A free, public archive of Indonesian food prices from Bank Indonesia's PIHPS, plus a dashboard that puts producer prices next to retail prices.

It exists to show, for 21 strategic commodities, how much more a shopper pays than a producer receives, and whether that gap is widening, nationally and per province.

**Primary goal (user decision, 2026-12-01): portfolio piece.** When portfolio value and end-user value conflict, portfolio value wins. The product is built to get its author hired as a data engineer. Real use by journalists is the evidence that it works, not the goal itself.

Success means:
- the data updates every weekday without anyone touching it;
- the archive is complete and correct from 2018-01-01;
- a journalist can find and cite a figure in under a minute on a phone;
- a reviewer reading the repository sees disciplined engineering.

## Positioning

The only public source that puts PIHPS producer, wholesaler, modern-market and traditional-retail prices side by side per day, commodity and region.

It is also the only one that keeps a revision log when Bank Indonesia changes a price it already published. Existing community wrappers (cakfan/api-harga-pangan, tokenkoding, zapi.ink, a Kaggle dump) serve a trailing window or a one-off snapshot, overwrite revisions silently, and never join the tiers.

## Operating Context

- Source endpoint: `https://www.bi.go.id/hargapangan/WebSite/TabelHarga/GetGridDataKomoditas`, undocumented, no key. It returns one commodity per call. Prices are reported on market working days only.
- Pipeline runs: a one-time local `backfill` from 2018-01-01, then a weekday `daily` job at 17:00 WIB re-fetching the trailing 30 days, and a `monthly` job re-fetching the trailing 12 months. All run on GitHub Actions.
- Published data: six Parquet files on a rolling GitHub Release (`data` tag), with raw responses archived per month on a `raw` release. The dashboard is static, on GitHub Pages, fed by small JSON files regenerated each successful run.
- A failed run (data-quality gate or source failure) writes only `run_log` and never touches published data or redeploys the site.

## Capabilities and Constraints

- 21 commodities (`com_1` to `com_21`), 34 provinces, 170 cities and regencies, 4 market tiers: 1 Pasar Tradisional, 2 Pasar Modern, 3 Pedagang Besar, 4 Produsen.
- Region ids are Bank Indonesia's own, not BPS or Kemendagri codes.
- **Zero cost, indefinitely.** Only free tiers: Actions, Release assets, Pages. No server, no database, no paid service.
- **Only dependency beyond the Python standard library is `duckdb`.**
- **Dashboard scope (user decision, 2026-12-01):** national and province only. City and regency rows stay in the Parquet download and are never shown on the dashboard.
- Deliberately not built, add only when asked: a live JSON API, price alerts, market-level (`showPasar`) data, revision detection older than 12 months.

## Brand Commitments

- **Attribution, verbatim, on every page and file:** `Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request.` It is legally grounded in PBI No. 12 Tahun 2024, Pasal 21 ayat (4), which requires naming Bank Indonesia as the source.
- **Language (user decision, 2026-12-01):** the dashboard is in Bahasa Indonesia. The README, code, comments and commits are in English. Commodity and region names stay in Indonesian everywhere.
- **Name:** harga-pangan. Repository `v0rein/harga-pangan`.

## Evidence on Hand

- Measured on the full published archive (2026-12-01): 17,248,329 price rows, 2018-01-01 to 2026-11-30, 107 months; 2,045,336 spread rows from 2018-03-26 (producer tier starts ~12 weeks after the others). All 21 commodities have a producer comparison.
- Retail-below-producer rate across the full history: 0.6% national, 6.9% province, 8.7% city. (An earlier 30-day sample read 0% / 8.6% / 11.3%.)
- Backfill set aside 12 price cells: a spurious 35th "province" `Dum` (a Sorong market) that PIHPS emitted for six commodities in Dec 2021. Kept in the raw archive, excluded from `price`, logged in `run_log`.
- There are no users, testimonials, citations or press yet. Never fabricate any.

## Product Principles

1. **Portfolio value decides conflicts, but never at the data's expense.** Portfolio-first does not license dishonest data. The anti-goals below are binding regardless and outrank it.
2. **Never invent a number.** A day with no survey stays absent: never zero, never interpolated, never carried forward. Charts break at gaps rather than bridging them.
3. **Flag, don't hide (user decision, 2026-12-01).** Rows where retail is below producer stay in the data and are marked on the dashboard, with a plain-language explanation that a region's producer price is only surveyed where it produces the commodity. They are never dropped for a cleaner picture.
4. **A bad run is recorded, never published.** No stale, partial or empty data reaches the public. The page shows its data date prominently and an explicit error state when data cannot load, never a silent fallback.
5. **Boring infrastructure that runs itself.** Prefer the free, simple, unattended path. Add tooling only when a real need appears, and document why something was left out.

## Accessibility & Inclusion

The primary user reads on a phone, so the dashboard must work at 390 px without horizontal scrolling. Body text meets WCAG 4.5:1 contrast and chart series and UI elements meet 3:1, in both light and dark themes. Every chart has a data table behind it, and controls are real, keyboard-reachable elements.

Not yet verified: screen readers, keyboard-only use, Safari and Firefox.
