"""
Check whether a site/app's inventory is authorised for programmatic sale.

  python src/adstxt_check.py sarkariresult.com --seller vdo.ai:3023
  python src/adstxt_check.py way2news.com --app          # reads app-ads.txt
  python src/adstxt_check.py x.com --file saved_ads.txt  # parse a saved copy

For a domain it:
  1. fetches /ads.txt (or /app-ads.txt for apps; use the developer website
     listed on the Play Store / App Store page),
  2. parses it (IAB ads.txt 1.1): seller lines, OWNERDOMAIN/MANAGERDOMAIN,
     malformed lines,
  3. summarises the supply path: DIRECT vs RESELLER, ad systems, and how many
     different Google publisher IDs claim DIRECT,
  4. optionally confirms a seller in that exchange's sellers.json
     (seller_id must exist, and its domain should match the publisher).

What this proves and what it doesn't: ads.txt / app-ads.txt list who is authorised to
sell a publisher's inventory, and sellers.json identifies the seller account. Neither
proves that inventory is available now, that a deal exists, or anything about price,
targeting or delivery. A missing or empty file is not proof that nothing is sold
programmatically either. A reseller-heavy file is worth investigating, but the ratio
does not tell you how many intermediaries sit in any one transaction.

  python src/adstxt_check.py sarkariresult.com --seller vdo.ai:3023 --save out.json
      writes a dated summary (with the file's SHA-256) for reproducibility.

Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (spendoptix adstxt checker)"}
LINE_RE = re.compile(r"^\s*([a-z0-9.-]+\.[a-z]{2,})\s*,\s*([^,\s]+)\s*,\s*(direct|reseller)\s*(?:,\s*([^,#\s]+)?)?",
                     re.IGNORECASE)


@dataclass
class AdsTxt:
    records: list = field(default_factory=list)      # (ad_system, seller_id, relationship, cert_id)
    variables: dict = field(default_factory=dict)    # OWNERDOMAIN, MANAGERDOMAIN, CONTACT ...
    malformed: list = field(default_factory=list)


def fetch(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        if b"<html" in body[:500].lower():
            raise ValueError(f"{url} returned an HTML page, not an ads.txt file")
        return body


def parse(text: str) -> AdsTxt:
    out = AdsTxt()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        var = re.match(r"^\s*([A-Za-z ]+?)\s*=\s*(.+)$", line)
        if var:
            out.variables.setdefault(var.group(1).replace(" ", "").upper(), []).append(var.group(2).strip())
            continue
        m = LINE_RE.fullmatch(line)
        if m:
            out.records.append((m.group(1).lower(), m.group(2), m.group(3).upper(), m.group(4)))
        else:
            out.malformed.append(raw.strip())
    return out


def summarise(a: AdsTxt) -> dict:
    rel = Counter(r[2] for r in a.records)
    systems = Counter(r[0] for r in a.records)
    google_direct = {r[1] for r in a.records if r[0] == "google.com" and r[2] == "DIRECT"}
    return {
        "seller_lines": len(a.records),
        "direct": rel.get("DIRECT", 0),
        "reseller": rel.get("RESELLER", 0),
        "distinct_ad_systems": len(systems),
        "top_ad_systems": systems.most_common(8),
        "reseller_to_direct": f"{rel.get('RESELLER', 0) / rel['DIRECT']:.2f}:1" if rel.get("DIRECT") else "n/a",
        "google_direct_pub_ids": len(google_direct),
        "variables": a.variables,
        "malformed_count": len(a.malformed),
        "malformed_lines": a.malformed[:10],
    }


def normalize_domain(domain) -> str:
    """Lower-case, trim whitespace and a trailing dot, drop a leading 'www.'.
    Returns '' for a missing value, so a missing domain never matches."""
    if not isinstance(domain, str):
        return ""
    d = domain.strip().lower().rstrip(".")
    return d[4:] if d.startswith("www.") else d


def domain_matches(seller_domain, publisher_domain) -> bool:
    """True only when both domains are present and equal after normalisation."""
    a, b = normalize_domain(seller_domain), normalize_domain(publisher_domain)
    return bool(a) and a == b


def find_seller(ad_system: str, seller_id: str) -> dict | None:
    """Look a seller up in https://<ad_system>/sellers.json."""
    data = json.loads(fetch(f"https://{ad_system}/sellers.json"))
    for s in data.get("sellers", []):
        if str(s.get("seller_id")) == str(seller_id):
            return s
    return None


def check(domain: str, app: bool = False, seller: str | None = None, file: str | None = None) -> dict:
    fname = "app-ads.txt" if app else "ads.txt"
    body = Path(file).read_bytes() if file else fetch(f"https://{domain}/{fname}")
    parsed = parse(body.decode("utf-8-sig", errors="replace"))
    report = {"domain": domain, "file": fname,
              "retrieved_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ") if not file else None,
              "source": file or f"https://{domain}/{fname}",
              "bytes": len(body),
              "sha256": hashlib.sha256(body).hexdigest(),
              **summarise(parsed)}

    if seller:
        sys_, sid = seller.split(":", 1)
        in_file = [r for r in parsed.records if r[0] == sys_.lower() and r[1] == sid]
        report["seller_in_ads_txt"] = [f"{r[0]}, {r[1]}, {r[2]}" for r in in_file]
        if not file:
            entry = find_seller(sys_, sid)
            report["sellers_json_entry"] = entry
            report["sellers_json_domain_matches"] = bool(entry) and domain_matches(
                entry.get("domain"), domain)

    flags = []
    if report["seller_lines"] == 0:
        flags.append("no seller lines parsed, authorization unknown")
    if report["google_direct_pub_ids"] > 3:
        flags.append(f"{report['google_direct_pub_ids']} different Google pub IDs claim DIRECT; "
                     "confirm the account used for the deal")
    if report["reseller"] > 2 * max(report["direct"], 1):
        flags.append("RESELLER lines heavily outnumber DIRECT. Check the actual transaction path")
    if sum("," not in v for v in parsed.variables.get("MANAGERDOMAIN", [])) > 1:
        flags.append("multiple global managers listed, verify scope")
    if report["malformed_lines"]:
        flags.append(f"{len(parsed.malformed)} malformed line(s)")
    report["flags"] = flags
    report["note"] = ("seller authorization only; not proof of inventory availability, "
                      "an active deal, price, targeting or delivery")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("domain")
    ap.add_argument("--app", action="store_true", help="read app-ads.txt (developer website)")
    ap.add_argument("--seller", help="ad_system:seller_id to confirm, e.g. vdo.ai:3023")
    ap.add_argument("--file", help="parse a saved ads.txt instead of fetching")
    ap.add_argument("--save", help="also write the summary to this JSON file")
    a = ap.parse_args()
    result = check(a.domain, a.app, a.seller, a.file)
    out = json.dumps(result, indent=2, default=str)
    print(out)
    if a.save:
        Path(a.save).write_text(out + "\n", encoding="utf-8")
