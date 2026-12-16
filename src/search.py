"""
Task 3 prototype: run a planner query against the cleaned inventory.

  python src/search.py --language Hindi --category News --device mobile --max-floor 100

What it evaluates: status, language, content category, device and floor (floor must
be strictly below --max-floor). What it cannot evaluate with this data: state (Uttar
Pradesh), joint age x gender (women 25-34), deal availability. It says so, and never
prints a target-audience reach it cannot compute.

Ranking. Target reach is unknown, so results are ranked as a research priority, not as
audience size: best seller-authorization evidence first, then highest reported row
reach.

This prototype only shortlists potential candidates. Confirmed campaign matches require
a verified active deal and jointly measured target-audience data for the same offer.
The supplied export does not contain this information.

Language shown for an offer is either as supplied in the export or a property-level
hypothesis that still needs placement-level verification. Either way it describes
possible language availability, not confirmed targetable ad inventory.

Standard library only.
"""
from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# device asked for -> environments that qualify, and how sure the match is
DEVICES = {
    "mobile": {"app": "mobile app", "web": "mixed web/mobile web"},
    "ctv": {"ctv": "CTV"},
    "desktop": {"web": "mixed web/mobile web"},
    "any": {"app": "mobile app", "web": "mixed web/mobile web", "ctv": "CTV"},
}
AUTH_RANK = {"verified": 0, "file found": 1, "checked": 2, "not checked": 3}
OPEN_STATUSES = {"candidate", "verify"}
LANGUAGE_EVIDENCE = {
    "as supplied": "as supplied in the export",
    "property hypothesis": "property-level hypothesis, placement not verified",
}
NOT_EVALUATED = [
    "Uttar Pradesh: no state-level split in the data",
    "women 25-34: no joint age x gender split per offer",
    "deal availability: no deal IDs or campaign confirmation in the data",
]


def display_language(language: str) -> str:
    """'hindi' -> 'Hindi'. Display only; matching stays case-insensitive."""
    return " ".join(w[:1].upper() + w[1:].lower() for w in language.strip().split())


def load(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    need = {"row", "publisher_group", "site_or_app", "environment", "media_type",
            "content_category", "languages", "reach_m_reported", "floor_cpm_inr",
            "status", "seller_authorization", "campaign_confirmed"}
    missing = need - set(rows[0].keys()) if rows else need
    if missing:
        raise ValueError(f"cleaned file is missing columns: {sorted(missing)}")
    return rows


def search(rows, language="Hindi", category="News", device="mobile",
           max_floor=100.0, near=None):
    device = device.lower()
    if device not in DEVICES:
        raise ValueError(f"device must be one of {sorted(DEVICES)}")
    if near is None:
        near = max_floor * 1.2
    if not math.isfinite(max_floor) or not math.isfinite(near) or max_floor <= 0 or near < max_floor:
        raise ValueError("need 0 < max_floor <= near")
    lang, cat = language.strip().casefold(), category.strip().casefold()
    language_display = display_language(language)
    allowed = DEVICES[device]

    offers, near_misses, hidden = defaultdict(list), [], []
    if not rows:
        raise ValueError("empty inventory")
    seen = set()
    for r in rows:
        rid = str(r.get("row") or "").strip()
        if not rid or rid in seen:
            raise ValueError("missing or duplicate ID")
        seen.add(rid)
        for key in ("floor_cpm_inr", "reach_m_reported"):
            val = float(r.get(key) or "nan")
            if not math.isfinite(val) or val < 0:
                raise ValueError(f"invalid {key} for row {rid}")
        name = r["site_or_app"]
        floor = float(r["floor_cpm_inr"])
        langs = [x.casefold() for x in r["languages"].split("|")]
        if r["status"] not in OPEN_STATUSES:
            hidden.append((name, f"status: {r['status']}"))
            continue
        if cat not in r["content_category"].casefold():
            hidden.append((name, f"category: {r['content_category']}"))
            continue
        if r["environment"] not in allowed:
            hidden.append((name, f"environment: {r['environment']}"))
            continue
        unknown = langs == ["unspecified"]
        if not unknown and lang not in langs:
            hidden.append((name, f"languages: {r['languages']}"))
            continue
        reasons = []
        if floor >= max_floor:
            reasons.append(f"floor Rs {floor:g} is not below Rs {max_floor:g}")
        if unknown:
            reasons.append("language not specified")
        if r["status"] == "verify":
            reasons.append("needs verification before use")
        if reasons:
            bucket = hidden if floor >= near else near_misses
            bucket.append((name, ", ".join(reasons)))
            continue
        offers[r["publisher_group"]].append({
            "row": r["row"], "site_or_app": name, "environment": r["environment"],
            "device_match": allowed[r["environment"]], "format": r["media_type"],
            "floor": floor, "reach": float(r["reach_m_reported"]),
            "seller_authorization": r["seller_authorization"],
            "campaign_confirmed": r["campaign_confirmed"],
            "languages": r["languages"],
            "language_evidence": LANGUAGE_EVIDENCE.get(
                (r.get("language_scope") or "as supplied").strip(), "unknown"),
        })

    groups = []
    for gid, items in offers.items():
        best_auth = min(AUTH_RANK.get(o["seller_authorization"], 9) for o in items)
        # This export cannot establish eligibility. Separate marginal
        # shares cannot prove a joint audience on an active deal.
        missing = ["joint UP x women 25-34 x device reach", "deal ID / campaign confirmation"]
        if any(o["seller_authorization"] in ("not checked", "file found") for o in items):
            missing.insert(0, "seller path for the deal")
        if any(len(o["languages"].split("|")) > 1 for o in items):
            missing.append(f"share of inventory in {language_display}")
        if any(o["language_evidence"] != LANGUAGE_EVIDENCE["as supplied"] for o in items):
            missing.append(f"placement-level check that {language_display} inventory exists")
        groups.append({
            "publisher_group": gid,
            "offers": sorted(items, key=lambda o: int(o["row"]) if o["row"].isdigit() else 0),
            "highest_reported_row_reach_m": max(o["reach"] for o in items),
            "target_audience_reach": "Unknown",
            "status": "Potential candidate",
            "best_authorization": best_auth,
            "outstanding": missing,
        })
    groups.sort(key=lambda g: (g["best_authorization"], -g["highest_reported_row_reach_m"]))
    return {
        "query": dict(language=language_display, category=category, device=device,
                      max_floor=max_floor),
        "evaluated": ["status", "language", "content category", f"device = {device}",
                      f"floor < Rs {max_floor:g}"],
        "not_evaluated": NOT_EVALUATED,
        "groups": groups,
        "potential": sum(g["status"] == "Potential candidate" for g in groups),
        "confirmed": sum(g["status"] == "Confirmed match" for g in groups),
        "near_misses": near_misses,
        "hidden": hidden,
    }


def print_result(res: dict) -> None:
    q = res["query"]
    print(f"\nQuery: {q['language']} | {q['category']} | {q['device']} | floor < Rs {q['max_floor']:g}")
    pg, cm = res["potential"], res["confirmed"]
    print(f"Result: {pg} potential publisher group{'' if pg == 1 else 's'}, "
          f"{cm} fully verified campaign match{'' if cm == 1 else 'es'}")
    print("Evaluated: " + ", ".join(res["evaluated"]))
    print("Not evaluated (data missing): " + "; ".join(res["not_evaluated"]))
    print("Order: research priority (seller evidence, then highest reported row reach), "
          "not audience size")
    print("Language: possible availability (as supplied or a property-level hypothesis), "
          "not confirmed targetable ad inventory\n")
    print(f"{'Publisher':<11}{'Highest reported row reach':>28}  {'Target audience reach':<23}Status")
    for g in res["groups"]:
        print(f"{g['publisher_group']:<11}{g['highest_reported_row_reach_m']:>27g}M  "
              f"{g['target_audience_reach']:<23}{g['status']}")
        for o in g["offers"]:
            print(f"    row {o['row']:>2}  {o['site_or_app']:<26} {o['device_match']:<21} "
                  f"{o['format']:<8} Rs {o['floor']:<4g} {o['reach']:>5g}M reported  "
                  f"seller: {o['seller_authorization']}, campaign confirmed: {o['campaign_confirmed']}")
            print(f"            language: {o['language_evidence']}")
        print(f"    still needed: {', '.join(g['outstanding'])}")
    print(f"\nNear misses: {len(res['near_misses'])}")
    for n, why in res["near_misses"]:
        print(f"  {n:<26} {why}")
    print(f"\nHidden: {len(res['hidden'])}")
    for n, why in res["hidden"]:
        print(f"  {n:<26} {why}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "cleaned_inventory.csv")
    ap.add_argument("--language", default="Hindi")
    ap.add_argument("--category", default="News")
    ap.add_argument("--device", default="mobile", choices=sorted(DEVICES),
                    type=str.lower)
    ap.add_argument("--max-floor", type=float, default=100.0,
                    help="floor must be strictly below this (Rs)")
    ap.add_argument("--near", type=float, default=None,
                    help="floors from max-floor up to this are near misses "
                         "(default: 1.2 x max-floor)")
    a = ap.parse_args()
    try:
        print_result(search(load(a.data), a.language, a.category, a.device, a.max_floor, a.near))
    except ValueError as e:
        ap.error(str(e))
