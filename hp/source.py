"""Fetch and parse PIHPS (Bank Indonesia) price grids into long rows."""
import http.client
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime

BASE = "https://www.bi.go.id/hargapangan/WebSite/TabelHarga/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
THROTTLE_S = 1.0
BACKOFF_S = (5, 15, 45)
TIERS = (1, 2, 3, 4)

# (date, tier, commodity_id, region_id, region_level, price_idr)
Obs = tuple[date, int, str, str, int, int]

_DATE_KEY = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_PRICE = re.compile(r"^\d{1,3}(,\d{3})*$|^\d+$")
_STATIC_KEYS = {"no", "name", "level"}
_last_call = 0.0


class SourceError(Exception):
    pass


class ShapeError(SourceError):
    pass


def parse_grid(payload: dict, tier: int, commodity_id: str, province_ids: dict[str, int],
               set_aside: list | None = None) -> list[Obs]:
    """set_aside=None: an unknown province raises ShapeError. A list: that province row and every kota row
    under it, up to the next known province, yield no Obs; each appends (level, name, n_price_cells)."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ShapeError("missing 'data' list")
    out: list[Obs] = []
    parent: int | None = None
    skipping = False  # under an unknown province: a kota must not attach to the previous known one
    for row in payload["data"]:
        if not isinstance(row, dict):
            raise ShapeError(f"row is not an object: {row!r}")
        for k in row:
            if k not in _STATIC_KEYS and not _DATE_KEY.match(k):
                raise ShapeError(f"unexpected key {k!r}")
        name, level = row.get("name"), row.get("level")
        if not isinstance(name, str) or level not in (0, 1, 2) or isinstance(level, bool):
            raise ShapeError(f"bad name/level: {name!r}/{level!r}")
        name = name.strip()
        region: str | None
        if level == 0:
            region = "0"
        elif level == 1:
            skipping = name not in province_ids
            if skipping and set_aside is None:
                raise ShapeError(f"unknown province {name!r}")
            if skipping:
                region = None
            else:
                parent = province_ids[name]
                region = str(parent)
        elif skipping:
            region = None
        else:
            if parent is None:
                raise ShapeError(f"kota {name!r} before any province row")
            region = f"{parent}/{name}"
        cells = 0
        for k, v in row.items():
            if k in _STATIC_KEYS or v is None or v == "" or v == "-":
                continue
            if not isinstance(v, str) or not _PRICE.match(v.strip()):
                raise ShapeError(f"non-numeric price {v!r} for {name!r} on {k}")
            price = int(v.strip().replace(",", ""))
            if price <= 0:
                raise ShapeError(f"price <= 0 for {name!r} on {k}")
            try:
                d = datetime.strptime(k, "%d/%m/%Y").date()
            except ValueError as e:
                raise ShapeError(f"bad date key {k!r}") from e
            if region is None:
                cells += 1
            else:
                out.append((d, tier, commodity_id, region, level, price))
        if region is None:
            set_aside.append((level, name, cells))
    return out


def _get(path: str, params: dict) -> bytes:
    global _last_call
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    err: Exception | None = None
    for attempt in range(len(BACKOFF_S) + 1):
        wait = THROTTLE_S - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except (OSError, http.client.HTTPException) as e:
            err = e
        finally:
            _last_call = time.monotonic()
        if attempt < len(BACKOFF_S):
            time.sleep(BACKOFF_S[attempt])
    raise SourceError(f"{path} failed after {len(BACKOFF_S)} retries: {err!r}")


def fetch_grid(tier: int, commodity_id: str, start: date, end: date) -> bytes:
    return _get("GetGridDataKomoditas", {
        "price_type_id": tier, "comcat_id": commodity_id, "province_id": "",
        "showKota": "true", "showPasar": "false", "tipe_laporan": 1,
        "start_date": start.isoformat(), "end_date": end.isoformat(),
    })


def _data(path: str, params: dict) -> list[dict]:
    try:
        d = json.loads(_get(path, params))["data"]
    except (ValueError, KeyError, TypeError) as e:
        raise ShapeError(f"{path}: bad reference payload") from e
    if not isinstance(d, list) or not d:
        raise ShapeError(f"{path}: empty reference list")
    return d


def fetch_refs() -> dict:
    """tiers/provinces: [{id, name}]; commodities: {tier: [{id, name, cat_id, denomination}]}."""
    tiers = [{"id": r["id"], "name": r["name"].strip()} for r in _data("GetRefPriceType", {})]
    provinces = [{"id": r["id"], "name": r["name"].strip()} for r in _data("GetRefProvince", {})]
    commodities = {
        t: [{"id": r["id"], "name": r["name"].strip(), "cat_id": r.get("cat_id"), "denomination": r.get("denomination")}
            for r in _data("GetRefCommodityAndCategory", {"price_type_id": t}) if str(r["id"]).startswith("com_")]
        for t in TIERS
    }
    return {"tiers": tiers, "provinces": provinces, "commodities": commodities}
