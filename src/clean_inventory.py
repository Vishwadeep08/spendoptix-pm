"""
SpendOptix: clean the Discover Inventory export.

What it does
  1. Validates the input: required columns, unique row IDs, numeric values.
  2. Normalises the taxonomy (environment, device, media type, languages).
  3. Applies a reviewed-facts table. Every change carries its reason and evidence.
  4. Groups rows that belong to one publisher, so reported reach is never added up
     and presented as audience reach.
  5. Flags patterns that need source validation: repeated floors, reach values that
     are exact multiples of 0.9, CTV reach with no stated unit, unspecified languages.
  6. Checks an audience split without changing any supplied percentage.

Nothing here proves that inventory is available to buy. Public seller files
(ads.txt, app-ads.txt, sellers.json) show who is authorised to sell; they do not
show an active deal, price, targeting or delivery. So every row has
campaign_confirmed = "no" until deal-level data exists.

Usage
  python src/clean_inventory.py                       # reads and writes data/
  python src/clean_inventory.py --raw my.csv --out-dir out/

Standard library only (Python 3.9+).
"""
from __future__ import annotations

import argparse
import csv
import math
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_COLUMNS = ["row", "site_or_app", "platform", "environment", "media_type",
                    "reach_m", "floor_cpm_inr", "language"]
CHECK_DATE = "2026-12-16"

# ---------------------------------------------------------------------------
# Controlled vocabulary
# ---------------------------------------------------------------------------
ENV_MAP = {  # export "platform" -> (environment, device)
    "web": ("web", "desktop + mobile web"),
    "app": ("app", "mobile"),
    "mobile ott": ("app", "mobile"),
    "ctv": ("ctv", "tv"),
}
LANG_ALIASES = {
    "hindi": "Hindi", "english": "English", "marathi": "Marathi",
    "telugu": "Telugu", "tamil": "Tamil", "punjabi": "Punjabi",
    "kannada": "Kannada", "bengali": "Bengali", "bangla": "Bengali",
    "malayalam": "Malayalam", "gujarati": "Gujarati",
}
UNSPECIFIED = {"multilingual", "regional", "all", ""}
WAY2NEWS_LANGS = ["Telugu", "Tamil", "Kannada", "Hindi", "Marathi", "Bengali",
                  "Malayalam", "Gujarati"]

# ---------------------------------------------------------------------------
# Reviewed facts, keyed by the property name as exported (case-insensitive).
# status: candidate | exclude | verify | hold
# ---------------------------------------------------------------------------
REVIEWED = {
    "facebook.com": dict(
        status="exclude", category="Social",
        reason="No evidence that this inventory is available as a SpendOptix deal "
               "activated in DV360. Meta sells its own placements through Meta's "
               "advertising tools. Excluded until a deal path is shown.",
        evidence="Meta newsroom, Sep 2025: campaigns across Facebook, Instagram and "
                 "WhatsApp are managed in Meta Ads Manager"),
    "whatsapp.com": dict(
        status="exclude", category="Messaging",
        reason="WhatsApp's announced ads run in the app's Updates tab and are bought "
               "through Meta's tools; no web display inventory or DV360 deal path "
               "was found. Excluded until a deal path is shown.",
        evidence="Meta newsroom, Sep 2025; whatsapp.com/ads.txt could not be "
                 "retrieved (this alone proves nothing)"),
    "netflix": dict(
        status="exclude", category="Entertainment OTT",
        reason="Netflix's own India plans page lists only ad-free plans, and its "
               "ads-plan country list does not include India. No Indian ad "
               "inventory is evident; excluded from recommendations, but this is "
               "not proof that a deal could never exist.",
        evidence="help.netflix.com/en/node/24926/in (read 16 Dec 2026); "
                 "netflix.com/gb/ads-plan (copy dated 23 Oct 2026); ads.txt and "
                 "app-ads.txt list only 'netflix.com, 1, DIRECT'"),
    "bhaskar.com": dict(
        languages=["Hindi"], category="News",
        reason="Dainik Bhaskar is DB Corp's Hindi daily. Its Marathi title, Divya "
               "Marathi, is served on divyamarathi.bhaskar.com, so the Marathi tag "
               "may come from a subdomain. Inventory should be tracked by subdomain.",
        evidence="DB Corp (Wikipedia); Divya Marathi App Store listing id1483736392 "
                 "links divyamarathi.bhaskar.com"),
    "dainik bhaskar": dict(category="News"),
    "zee news": dict(
        languages=["Hindi", "English", "Marathi", "Bengali", "Tamil", "Malayalam",
                   "Gujarati", "Telugu", "Kannada"],
        category="News",
        reason="The Zee News app lists 9 languages and Punjabi is not one of them. "
               "App languages do not by themselves show separately targetable "
               "inventory per language.",
        evidence="Apple App Store 'Zee News Live' id1055277215"),
    "ndtv.com": dict(category="News"),
    "ndtv.in": dict(
        languages=["Hindi"], category="News",
        reason="ndtv.in is NDTV's Hindi news platform; English is ndtv.com.",
        evidence="NDTV / Adani annual report 2025 (company overview page)"),
    "ndtv": dict(category="News"),
    "way2news": dict(
        languages=WAY2NEWS_LANGS, category="News (short-form)",
        reason="App store listing names 8 languages; the row said Telugu only. "
               "Supported app languages do not by themselves show separately "
               "targetable ad inventory per language.",
        evidence="Apple App Store id1021537384; way2news.com/app-ads.txt"),
    "way2news - short news app": dict(
        languages=WAY2NEWS_LANGS, category="News (short-form)",
        reason="Same publisher as row 'Way2News'; kept as a separate video offer. "
               "The listing describes a short-news app with short videos, so the "
               "'Mobile OTT' label is questionable. The export has no bundle ID, so "
               "which app each row refers to is not confirmed.",
        language_reason="App store listing names 8 languages; the row listed three. "
                        "Supported app languages do not by themselves show separately "
                        "targetable ad inventory per language.",
        evidence="Apple App Store id1021537384 (title 'Way2News - Short News App', "
                 "mentions short videos); Google Play sun.way2sms.hyd.com (mentions "
                 "news videos)"),
    "dailyhunt.in": dict(
        status="verify", category="News aggregator",
        reason="'Multilingual' cannot be filtered. Needs the per-language split."),
    "roblox": dict(
        status="hold", category="Gaming",
        reason="Potential exposure to minors. Hold for brand safety, age controls, "
               "legal review and confirmation of the buying path.",
        evidence="DPDP Act 2023, sections 9(1) and 9(3); G.S.R. 843(E), dated 13 November "
                 "2025. Confirm commencement, applicable exemptions and age-targeting "
                 "safeguards with legal before enabling any Roblox campaign."),
    "sarkariresult.com": dict(
        languages=["English", "Hindi"], category="Govt jobs / exam results",
        reason="The page is English-led with some Hindi; it is a jobs and results "
               "portal, not news.",
        evidence="sarkariresult.com home page (16 Dec 2026); see "
                 "data/verification/2026-12-16_source_checks.json"),
    "jiohotstar": dict(
        category="Entertainment + sports OTT",
        reason="Languages likely under-tagged; reach unit, period and geography "
               "not stated.",
        evidence="hotstar.com/app-ads.txt present"),
}

# Seller authorization checked on CHECK_DATE, keyed by property name.
SELLER_AUTH = {
    "sarkariresult.com": ("verified", "ads.txt lists 'vdo.ai, 3023, DIRECT'; vdo.ai "
                          "sellers.json lists 3023 as PUBLISHER, sarkariresult.com"),
    "way2news": ("file found", "way2news.com/app-ads.txt present; seller for a deal "
                 "not identified"),
    "way2news - short news app": ("file found", "way2news.com/app-ads.txt present; "
                                  "seller for a deal not identified"),
    "jiohotstar": ("file found", "hotstar.com/app-ads.txt present; seller for a deal "
                   "not identified"),
    "netflix": ("checked", "ads.txt and app-ads.txt list only 'netflix.com, 1, DIRECT'; "
                "this alone says nothing about Indian inventory"),
}


# ---------------------------------------------------------------------------
def load_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"missing required columns: {missing}")
        rows = list(reader)
    validate_rows(rows)
    return rows


def validate_rows(rows: list[dict]) -> None:
    if not rows or any(set(REQUIRED_COLUMNS) - r.keys() for r in rows):
        raise ValueError("empty inventory or missing required columns")
    ids = [str(r.get("row") or "").strip() for r in rows]
    if any(not i for i in ids):
        raise ValueError("every row needs a non-empty 'row' ID")
    dupes = sorted(i for i, n in Counter(ids).items() if n > 1)
    if dupes:
        raise ValueError(f"duplicate row IDs: {dupes}")
    for r in rows:
        for col in ("reach_m", "floor_cpm_inr"):
            try:
                v = float(r[col])
            except (TypeError, ValueError):
                raise ValueError(f"row {r['row']}: {col} is not a number: {r[col]!r}")
            if not math.isfinite(v) or v < 0:
                raise ValueError(f"row {r['row']}: {col} must be finite and non-negative")


def norm_key(name: str) -> str:
    s = name.lower().split(" - ")[0]
    s = re.sub(r"\.(com|in|co\.in|org|net)$", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def group_publishers(rows: list[dict]) -> dict[str, list[str]]:
    """Map each row ID to the sorted IDs of its publisher group.
    Rows join a group when one cleaned name contains the other (4+ chars).
    Works on row IDs, never on file position."""
    keys = {r["row"]: norm_key(r["site_or_app"]) for r in rows}
    parent = {rid: rid for rid in keys}

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x

    ids = sorted(keys, key=sort_key)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ka, kb = keys[a], keys[b]
            if len(ka) >= 4 and len(kb) >= 4 and (ka in kb or kb in ka):
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[max(ra, rb, key=sort_key)] = min(ra, rb, key=sort_key)
    groups = defaultdict(list)
    for rid in ids:
        groups[find(rid)].append(rid)
    return {rid: sorted(g, key=sort_key) for g in groups.values() for rid in g}


def sort_key(rid: str):
    return (0, int(rid), "") if rid.isdigit() else (1, 0, rid)


def parse_languages(raw: str):
    parts = [p.strip(" +").lower() for p in re.split(r"[,+/]", raw)]
    parts = [p for p in parts if p]
    if not parts or any(p in UNSPECIFIED for p in parts):
        return [], True
    return [LANG_ALIASES.get(p, p.title()) for p in parts], False


def is_point_nine_multiple(reach: float) -> bool:
    """True when reach = 0.9 x a whole number (31.5 = 0.9 x 35). A pattern to ask
    about, not proof of how the number was made."""
    base = reach / 0.9
    return abs(base - round(base)) < 1e-6


def clean(raw_path: Path, out_dir: Path):
    rows = load_rows(raw_path)
    rows_by_id = {r["row"]: r for r in rows}
    groups = group_publishers(rows)
    floor_counts = Counter(float(r["floor_cpm_inr"]) for r in rows)
    common_floor, common_n = floor_counts.most_common(1)[0]
    issues, cleaned = [], []

    def log(row, sev, kind, detail):
        issues.append(dict(row=row, severity=sev, issue_type=kind, detail=detail))

    for rid in sorted(rows_by_id, key=sort_key):
        r = rows_by_id[rid]
        name = r["site_or_app"]
        rule = REVIEWED.get(name.lower(), {})
        env, device = ENV_MAP.get(r["platform"].strip().lower(), ("unknown", "unknown"))
        reach, floor = float(r["reach_m"]), float(r["floor_cpm_inr"])
        changes, flags = [], []

        langs, unspecified = parse_languages(r["language"])
        if "languages" in rule and rule["languages"] != langs:
            changes.append(f"language {r['language']!r} -> {'|'.join(rule['languages'])!r}")
            log(rid, "high", "language_tag",
                f"{name}: '{r['language']}' -> '{'|'.join(rule['languages'])}'. "
                f"{rule.get('language_reason', rule['reason'])}")
            langs = rule["languages"]
        elif unspecified:
            flags.append("language_unspecified")

        if "," in r["environment"]:
            log(rid, "low", "multi_value_field",
                f"environment '{r['environment']}' holds two values in one cell")
        if r["platform"].strip().lower() == "mobile ott":
            changes.append("platform 'Mobile OTT' -> environment app, device mobile")
            if name.lower() == "way2news - short news app":
                log(rid, "medium", "format_label",
                    f"{name}: 'Mobile OTT' looks wrong for a short-news app; the video "
                    "format is kept as its own offer")

        status = rule.get("status", "candidate")
        if status == "exclude":
            log(rid, "critical", "buy_path_not_evidenced", f"{name}: {rule['reason']}")
        elif status == "verify":
            log(rid, "medium", "needs_verification", f"{name}: {rule['reason']}")
        elif status == "hold":
            log(rid, "high", "needs_review", f"{name}: {rule['reason']}")

        grp = groups[rid]
        gid = norm_key(rows_by_id[grp[0]]["site_or_app"])
        if len(grp) > 1 and rid == grp[0]:
            total = sum(float(rows_by_id[g]["reach_m"]) for g in grp)
            log(rid, "high", "overlapping_reach",
                f"rows {', '.join(grp)} belong to one publisher. Their reported reach "
                f"adds to {total:g}M; that is an arithmetic sum of reported values, not "
                "deduplicated audience reach, because the same people can appear in "
                "several rows")

        if floor == common_floor and common_n / len(rows) > 0.4:
            flags.append(f"repeated_floor_{common_floor:g}")
        if is_point_nine_multiple(reach):
            flags.append("reach_0.9x_whole_number")
        if env == "ctv":
            flags.append("ctv_reach_unit_unknown")
            log(rid, "medium", "reach_definition",
                f"{name}: {reach:g}M CTV reach with no stated unit. People, households and "
                "devices are different units of measurement. Confirm the reach unit, "
                "geography, reporting period and methodology before comparing or using "
                "these figures.")

        auth = SELLER_AUTH.get(name.lower(), ("not checked", ""))
        cleaned.append(dict(
            row=rid,
            publisher_group=gid,
            site_or_app=name,
            environment=env,
            device=device,
            media_type=r["media_type"],
            content_category=rule.get("category", "unknown"),
            language_reported=r["language"],
            language_scope="property hypothesis" if "languages" in rule else "as supplied",
            languages="|".join(langs) if langs else "UNSPECIFIED",
            reach_m_reported=f"{reach:g}",
            reach_note="reported value; do not add within publisher_group" if len(grp) > 1
                       else "reported value",
            floor_cpm_inr=f"{floor:g}",
            status=status,
            seller_authorization=auth[0],
            seller_authorization_detail=auth[1],
            campaign_confirmed="no",
            changes_made="; ".join(changes),
            flags="; ".join(flags),
            reason=rule.get("reason", ""),
            evidence=rule.get("evidence", ""),
        ))

    log("all", "medium", "repeated_floor",
        f"{common_n}/{len(rows)} rows ({100 * common_n / len(rows):g}%) have a floor of "
        f"exactly Rs {common_floor:g} across very different inventory. Worth checking "
        "with the source; it does not prove the floor is a placeholder")
    n_pattern = sum(is_point_nine_multiple(float(r["reach_m"])) for r in rows)
    log("all", "medium", "reach_pattern",
        f"{n_pattern}/{len(rows)} reach values ({100 * n_pattern / len(rows):g}%) equal "
        "0.9 x a whole number (31.5 = 0.9 x 35). A pattern that needs source "
        "validation; it does not prove the values were generated")
    log("all", "medium", "reach_unit_undefined",
        "reach_m has no definition: period, geography, people or devices, source, date")

    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "cleaned_inventory.csv", cleaned)
    write_csv(out_dir / "issues_log.csv", issues)
    return cleaned, issues


def check_audience(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for dim in ("gender", "age", "household_income"):
        for k, v in data[dim].items():
            if not 0 <= float(v) <= 100:
                raise ValueError(f"{dim} '{k}' = {v} is outside 0-100")
    totals = {dim: sum(data[dim].values()) for dim in ("gender", "age", "household_income")}
    reach = float(data["reach_m"])
    f_share = data["gender"]["Female"] / 100
    a_share = data["age"]["25-34"] / 100
    female_m, age_m = reach * f_share, reach * a_share
    return {
        "totals": totals,
        "female_m": round(female_m, 4),
        "age_25_34_m": round(age_m, 4),
        "independence_share_pct": round(f_share * a_share * 100, 4),
        "independence_estimate_m": round(reach * f_share * a_share, 4),
        "min_intersection_m": round(max(0.0, female_m + age_m - reach), 4),
        "max_intersection_m": round(min(female_m, age_m), 4),
        "notes": [
            f"household income adds to {totals['household_income']}%: kept as supplied; "
            "rounding or a source inconsistency could explain it",
            "income bands give no period (monthly or annual) and no source",
            "no geography split, so a state filter such as Uttar Pradesh cannot be answered",
            "gender and age are separate splits; the independence estimate is an "
            "illustration, and the true overlap can be anywhere between the bounds "
            "(bounds assume both shares use the same population base)",
            f"{data['property']} is not one of the exported rows; its split must not be "
            "applied to other publishers",
        ],
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=ROOT / "data" / "raw_inventory.csv")
    ap.add_argument("--audience", type=Path, default=ROOT / "data" / "audience_split_tv9hindi.json")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data")
    a = ap.parse_args()

    cleaned, issues = clean(a.raw, a.out_dir)
    status = Counter(c["status"] for c in cleaned)
    print(f"Rows in: {len(cleaned)} | " + ", ".join(f"{k}: {v}" for k, v in sorted(status.items())))
    print(f"Issues logged: {len(issues)} -> {a.out_dir / 'issues_log.csv'}")
    aud = check_audience(a.audience)
    print("\nAudience split check (tv9hindi.com):")
    print(f"  totals: {aud['totals']}")
    print(f"  women: {aud['female_m']}M, aged 25-34: {aud['age_25_34_m']}M, "
          f"women 25-34 if independent: {aud['independence_share_pct']}% = "
          f"{aud['independence_estimate_m']}M (possible range "
          f"{aud['min_intersection_m']}-{aud['max_intersection_m']}M)")
    for n in aud["notes"]:
        print("  -", n)
