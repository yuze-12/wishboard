# -*- coding: utf-8 -*-
"""Live LCSC price lookup for the BOM cost estimate (optional, cached, offline-safe).

Uses the public JLCPCB parts-search endpoint (the same data jlcpcb.com's "Parts" search uses)
to read the 1..999 pcs unit price (USD, converted to RMB at a fixed rate), stock count and
library type (base / expand) for an LCSC code.  Everything is cached on disk in
runs/cache/lcsc_prices.json (default TTL 7 days); any network / parse error is swallowed and
the caller falls back to the built-in experience price table (designflow._sanitize).
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from typing import Any, Callable, Dict, Iterable, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_PATH = os.path.join(ROOT, "runs", "cache", "lcsc_prices.json")
API_URL = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
TTL_S = 7 * 24 * 3600
USD_RMB = 7.2   # fixed conversion for the RMB estimate (JLCPCB prices are quoted in USD)


def _load_cache(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save_cache(path: str, cache: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=1)
    except Exception:  # noqa: BLE001
        pass


def _default_fetch(code: str, timeout: float = 6.0) -> Optional[Dict[str, Any]]:
    """One LCSC code -> {usd, stock, library, name} or None.  Raises on network errors."""
    body = json.dumps({"keyword": code, "currentPage": 1, "pageSize": 5}).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, headers={
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (wishboard lceda-sim-agent price lookup)",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    lst = (((data or {}).get("data") or {}).get("componentPageInfo") or {}).get("list") or []
    for it in lst:
        if str(it.get("componentCode") or "").strip().upper() != code:
            continue
        unit = None
        for pr in (it.get("componentPrices") or []):
            try:
                if int(pr.get("startNumber") or 1) <= 1:
                    unit = float(pr.get("productPrice"))
                    break
            except Exception:  # noqa: BLE001
                continue
        if unit is None:
            prices = it.get("componentPrices") or []
            if prices:
                try:
                    unit = float(prices[0].get("productPrice"))
                except Exception:  # noqa: BLE001
                    unit = None
        if unit is None:
            return None
        try:
            stock = int(it.get("stockCount"))
        except Exception:  # noqa: BLE001
            stock = None
        return {"usd": round(unit, 5), "stock": stock,
                "library": str(it.get("componentLibraryType") or ""),
                "name": str(it.get("erpComponentName") or it.get("componentModelEn") or "")}
    return None


def lookup_lcsc_prices(codes: Iterable[str], cache_path: Optional[str] = None, ttl_s: float = TTL_S,
                       fetch: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
                       max_new: int = 15, log: Optional[Callable[..., None]] = None) -> Dict[str, Dict[str, Any]]:
    """Return {LCSC code: {usd, rmb, stock, library, name}} for the codes that have a live
    (or cached) price.  At most `max_new` network requests per call; misses are cached too so
    repeated runs don't hammer the endpoint.  Never raises."""
    path = cache_path or CACHE_PATH
    f = fetch or _default_fetch
    cache = _load_cache(path)
    now = time.time()
    out: Dict[str, Dict[str, Any]] = {}
    new_reqs = 0
    dirty = False
    seen = set()
    for raw in codes:
        code = str(raw or "").strip().upper()
        if not re.match(r"^C\d+$", code) or code in seen:
            continue
        seen.add(code)
        ent = cache.get(code)
        fresh = isinstance(ent, dict) and (now - float(ent.get("ts") or 0)) < ttl_s
        if not fresh and new_reqs < max_new:
            new_reqs += 1
            try:
                res = f(code)
                ok = True
            except Exception as e:  # noqa: BLE001
                if log:
                    log(f"[price] lookup failed for {code}: {e}")
                res = None
                ok = False
            if ok:
                ent = dict(res or {})
                ent["ts"] = now
                cache[code] = ent
            elif isinstance(ent, dict) and ent.get("usd") is not None:
                # network error with a stale cached price: keep it, retry after TTL
                ent = dict(ent)
                ent["ts"] = now
                cache[code] = ent
            else:
                ent = {"ts": now}
                cache[code] = ent
            dirty = True
        if isinstance(ent, dict) and ent.get("usd") is not None:
            try:
                usd = float(ent["usd"])
            except Exception:  # noqa: BLE001
                continue
            out[code] = {"usd": usd, "rmb": round(usd * USD_RMB, 4), "stock": ent.get("stock"),
                         "library": ent.get("library") or "", "name": ent.get("name") or ""}
    if dirty:
        _save_cache(path, cache)
    return out