"""Dimension tables and the retail-vs-producer spread, derived from `price` (rebuilt on every call)."""

_DIM_COMMODITY = ("CREATE OR REPLACE TABLE dim_commodity(commodity_id VARCHAR, tier TINYINT, name VARCHAR, "
                  "denomination VARCHAR, category_id VARCHAR)")
_DIM_REGION = ("CREATE OR REPLACE TABLE dim_region(region_id VARCHAR, region_level TINYINT, name VARCHAR, "
               "province_id INTEGER)")
_SPREAD = ("CREATE OR REPLACE TABLE spread(date DATE, commodity_id VARCHAR, region_id VARCHAR, retail INTEGER, "
           "modern INTEGER, wholesale INTEGER, producer INTEGER, retail_minus_producer INTEGER, "
           "retail_over_producer DOUBLE)")

# ponytail: the guard joins on strict equality, so a NULL denomination on either side means unpaired
# (shown by unpaired_commodities). Relax to IS NOT DISTINCT FROM if BI ever omits units on both tiers.
_SPREAD_SQL = """
INSERT INTO spread
SELECT r.date, r.commodity_id, r.region_id, r.price_idr, m.price_idr, w.price_idr, p.price_idr,
       r.price_idr - p.price_idr, r.price_idr::DOUBLE / p.price_idr
FROM price r
JOIN price p ON p.date = r.date AND p.commodity_id = r.commodity_id AND p.region_id = r.region_id
            AND p.tier = 4 AND NOT p.withdrawn
JOIN dim_commodity dr ON dr.commodity_id = r.commodity_id AND dr.tier = 1
JOIN dim_commodity dp ON dp.commodity_id = r.commodity_id AND dp.tier = 4 AND dp.denomination = dr.denomination
LEFT JOIN price m ON m.date = r.date AND m.commodity_id = r.commodity_id AND m.region_id = r.region_id
                 AND m.tier = 2 AND NOT m.withdrawn
LEFT JOIN price w ON w.date = r.date AND w.commodity_id = r.commodity_id AND w.region_id = r.region_id
                 AND w.tier = 3 AND NOT w.withdrawn
WHERE r.tier = 1 AND NOT r.withdrawn
"""


def build_dims(con, refs: dict) -> None:
    con.execute(_DIM_COMMODITY)
    con.executemany(
        "INSERT INTO dim_commodity VALUES (?, ?, ?, ?, ?)",
        [(c["id"], int(t), c["name"], c["denomination"], c["cat_id"])
         for t, cs in refs["commodities"].items() for c in cs])

    provinces = {int(p["id"]): p["name"] for p in refs["provinces"]}
    rows = []
    for region_id, level in con.execute(
            "SELECT DISTINCT region_id, region_level FROM price ORDER BY region_id").fetchall():
        if level == 0:
            rows.append((region_id, 0, "Semua Provinsi", None))
            continue
        pid, _, kota = region_id.partition("/")  # first "/" only: kota names may contain one
        # `price` is accumulated history, `refs` is live: a province BI later drops or renames must not
        # kill every run over a label. Fall back to the id; a genuinely unknown province fails earlier,
        # in parse_grid, which rejects a name absent from the province map.
        name = kota if level == 2 else provinces.get(int(pid), pid)
        rows.append((region_id, level, name, int(pid)))
    con.execute(_DIM_REGION)
    con.executemany("INSERT INTO dim_region VALUES (?, ?, ?, ?)", rows)


def build_spread(con) -> None:
    if not con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'dim_commodity'").fetchone()[0]:
        raise RuntimeError("dim_commodity missing: call build_dims before build_spread")
    con.execute(_SPREAD)
    con.execute(_SPREAD_SQL)


def unpaired_commodities(con) -> list[str]:
    """Tier-1 commodities with no spread row: unit mismatch, or retail and producer never share a date and region."""
    return [r[0] for r in con.execute(
        "SELECT DISTINCT commodity_id FROM dim_commodity WHERE tier = 1 "
        "AND commodity_id NOT IN (SELECT commodity_id FROM spread) ORDER BY commodity_id").fetchall()]
