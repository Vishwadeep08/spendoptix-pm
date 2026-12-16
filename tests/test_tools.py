"""
Regression tests. Run either way:
  python tests/test_tools.py
  python -m unittest discover -s tests -v
No network needed: the seller-file test uses a saved excerpt.
"""
import csv
import filecmp
import json
import sys
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import adstxt_check  # noqa: E402
from adstxt_check import check, domain_matches, normalize_domain, parse  # noqa: E402
from clean_inventory import (check_audience, clean, group_publishers,  # noqa: E402
                             load_rows, validate_rows)
from search import load, print_result, search  # noqa: E402

RAW = ROOT / "data" / "raw_inventory.csv"
AUDIENCE = ROOT / "data" / "audience_split_tv9hindi.json"
HERE = Path(__file__).parent


def raw_rows():
    with RAW.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(rows, path):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def group_sums(rows):
    by_id = {r["row"]: r for r in rows}
    out = {}
    for rid, grp in group_publishers(rows).items():
        names = tuple(sorted(by_id[g]["site_or_app"] for g in grp))
        out[names] = round(sum(float(by_id[g]["reach_m"]) for g in grp), 4)
    return out


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.cleaned, cls.issues = clean(RAW, cls.tmp)
        cls.rows = load(cls.tmp / "cleaned_inventory.csv")

    def test_01_sixteen_rows(self):
        self.assertEqual(len(raw_rows()), 16)
        self.assertEqual(len(self.cleaned), 16)

    def test_02_twelve_floors_below_100(self):
        self.assertEqual(sum(float(r["floor_cpm_inr"]) < 100 for r in raw_rows()), 12)

    def test_03_floor_60_and_80_counts(self):
        c = Counter(float(r["floor_cpm_inr"]) for r in raw_rows())
        self.assertEqual((c[60.0], c[80.0]), (9, 3))

    def test_04_reordering_does_not_change_groups_or_totals(self):
        rows = raw_rows()
        rev = list(reversed(rows))
        self.assertEqual(group_sums(rows), group_sums(rev))
        sums = {k: v for k, v in group_sums(rows).items() if len(k) > 1}
        self.assertIn(460.4, sums.values())
        self.assertIn(54.0, sums.values())
        self.assertIn(75.2, sums.values())
        self.assertIn(23.5, sums.values())
        p = self.tmp / "reversed.csv"
        write_rows(rev, p)
        out = self.tmp / "rev_out"
        cleaned_rev, issues_rev = clean(p, out)
        self.assertEqual(sorted(map(str, cleaned_rev)), sorted(map(str, self.cleaned)))
        self.assertEqual(len(issues_rev), len(self.issues))

    def test_05_non_sequential_ids(self):
        rows = raw_rows()
        for r in rows:
            r["row"] = str(int(r["row"]) * 7 + 100)
        validate_rows(rows)
        self.assertEqual(sorted(group_sums(rows).values()), sorted(group_sums(raw_rows()).values()))

    def test_06_duplicate_ids_rejected(self):
        rows = raw_rows()
        rows[1]["row"] = rows[0]["row"]
        with self.assertRaises(ValueError):
            validate_rows(rows)
        p = self.tmp / "dupes.csv"
        write_rows(rows, p)
        with self.assertRaises(ValueError):
            load_rows(p)

    def test_07_language_case_insensitive(self):
        results = [search(self.rows, language=x) for x in ("Hindi", "hindi", "HINDI")]
        groups = [[g["publisher_group"] for g in r["groups"]] for r in results]
        self.assertEqual(groups[0], groups[1])
        self.assertEqual(groups[1], groups[2])
        self.assertTrue(groups[0])

    def test_08_ctv_returns_no_mobile_or_web(self):
        res = search(self.rows, category="", device="ctv", max_floor=1000, near=1000)
        envs = {o["environment"] for g in res["groups"] for o in g["offers"]}
        self.assertEqual(envs, {"ctv"})
        with self.assertRaises(ValueError):
            search(self.rows, device="tablet")

    def test_09_way2news_display_and_video_kept(self):
        w2n = [r for r in self.cleaned if r["publisher_group"] == "way2news"]
        self.assertEqual(sorted(r["media_type"] for r in w2n), ["Display", "Video"])
        self.assertTrue(all(r["status"] == "candidate" for r in w2n))
        res = search(self.rows)
        g = next(g for g in res["groups"] if g["publisher_group"] == "way2news")
        self.assertEqual(sorted(o["format"] for o in g["offers"]), ["Display", "Video"])
        self.assertEqual(g["highest_reported_row_reach_m"], 13.5)  # not 23.5

    def test_10_floor_equal_to_max_does_not_qualify(self):
        res = search(self.rows, max_floor=60, near=100)
        floors = [o["floor"] for g in res["groups"] for o in g["offers"]]
        self.assertTrue(all(f < 60 for f in floors))
        self.assertTrue(any("not below Rs 60" in why for _, why in res["near_misses"]))

    def test_11_gender_and_age_total_100(self):
        t = check_audience(AUDIENCE)["totals"]
        self.assertEqual((t["gender"], t["age"]), (100, 100))

    def test_12_income_anomaly_kept_at_101(self):
        self.assertEqual(check_audience(AUDIENCE)["totals"]["household_income"], 101)
        raw = json.loads(AUDIENCE.read_text(encoding="utf-8"))["household_income"]
        self.assertEqual(sorted(raw.values()), [4, 12, 25, 27, 33])

    def test_13_no_fabricated_target_reach(self):
        res = search(self.rows)
        self.assertTrue(res["groups"])
        self.assertTrue(all(g["target_audience_reach"] == "Unknown" for g in res["groups"]))
        self.assertEqual(res["confirmed"], 0)
        a = check_audience(AUDIENCE)
        self.assertAlmostEqual(a["independence_estimate_m"], 1.7784)
        self.assertEqual((a["min_intersection_m"], a["max_intersection_m"]), (0.0, 4.68))

    def test_14_seller_authorization_is_not_campaign_confirmation(self):
        row = next(r for r in self.cleaned if r["site_or_app"] == "sarkariresult.com")
        self.assertEqual(row["seller_authorization"], "verified")
        self.assertEqual(row["campaign_confirmed"], "no")
        rows = [dict(r) for r in self.rows]
        for r in rows:
            r["seller_authorization"] = "verified"
        res = search(rows)
        self.assertEqual(res["confirmed"], 0)
        self.assertTrue(all(g["status"] == "Potential candidate" for g in res["groups"]))

    def test_15_regenerated_outputs_match_committed_files(self):
        for name in ("cleaned_inventory.csv", "issues_log.csv"):
            self.assertTrue(filecmp.cmp(self.tmp / name, ROOT / "data" / name, shallow=False),
                            f"{name} differs from a fresh run; re-run clean_inventory.py")

    def test_16_offline_seller_parser(self):
        r = check("sarkariresult.com", seller="vdo.ai:3023",
                  file=str(HERE / "sample_sarkariresult_excerpt.txt"))
        self.assertEqual(r["seller_in_ads_txt"], ["vdo.ai, 3023, DIRECT"])
        self.assertEqual(r["variables"]["MANAGERDOMAIN"], ["vdo.ai"])
        self.assertEqual(r["malformed_count"], 4)
        self.assertEqual((r["seller_lines"], r["direct"], r["reseller"]), (6, 4, 2))



    def test_relationship(self):
        for v in ("DIRECTLY", "RESELLER_BAD", "DIRECT,x,y"):
            self.assertTrue(parse("a.com,1," + v).malformed)
        self.assertEqual(len(parse("a.com,1,direct, # blank\nb.com,2,Reseller,xyz").records), 2)

    def test_scoped_manager_and_checksum(self):
        import hashlib
        raw = b"MANAGERDOMAIN=a.com,US\r\nMANAGERDOMAIN=b.com\r\nMANAGERDOMAIN=c.com\r\n"
        path = self.tmp / "input.txt"
        path.write_bytes(raw)
        r = check("x.com", file=str(path))
        self.assertEqual(r["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(r["variables"]["MANAGERDOMAIN"][0], "a.com,US")
        self.assertIn("multiple global", str(r["flags"]))

    def test_mismatches(self):
        r = search(self.rows, language="English", max_floor=60, near=100)
        self.assertNotIn("bhaskar.com", dict(r["near_misses"]))
        reason = dict(r["near_misses"])["dailyhunt.in"]
        self.assertIn("floor", reason)
        self.assertIn("language", reason)

    def test_invalid_values(self):
        for v in ("NaN", "inf", "-inf"):
            with self.assertRaises(ValueError):
                validate_rows([dict(raw_rows()[0], reach_m=v)])
            with self.assertRaises(ValueError):
                search([dict(self.rows[0], floor_cpm_inr=v)])
            for key in ("near", "max_floor"):
                with self.assertRaises(ValueError):
                    search(self.rows, **{key: float(v)})
        for rows in ([], [dict(raw_rows()[0], row=None)], [{"row": "1"}]):
            with self.assertRaises(ValueError):
                validate_rows(rows)

    def test_default_query(self):
        r = search(self.rows)
        self.assertEqual([g["publisher_group"] for g in r["groups"]],
                         ["way2news", "bhaskar", "ndtv", "zeenews"])
        self.assertEqual((r["potential"], r["confirmed"], len(r["near_misses"]), len(r["hidden"])), (4, 0, 1, 8))
        self.assertEqual(sum(len(g["offers"]) for g in r["groups"]), 7)

    def test_marginals_cannot_confirm(self):
        rows = [dict(r, campaign_confirmed="yes", state_share_up=".4",
                     female_25_34_share=".1") for r in self.rows]
        self.assertEqual(search(rows)["confirmed"], 0)

    def test_ctv_issue_text(self):
        text = ("People, households and devices are different units of measurement. "
                "Confirm the reach unit, geography, reporting period and methodology "
                "before comparing or using these figures.")
        rows = {i["row"] for i in self.issues if i["issue_type"] == "reach_definition"}
        self.assertEqual(rows, {"2", "5"})
        for i in self.issues:
            if i["issue_type"] == "reach_definition":
                self.assertTrue(i["detail"].endswith(text))

    def test_cleaner_byte_identical_and_deterministic(self):
        runs = []
        for k, rows in enumerate((raw_rows(), list(reversed(raw_rows())), raw_rows())):
            src, out = self.tmp / f"in{k}.csv", self.tmp / f"det{k}"
            write_rows(rows, src)
            clean(src, out)
            runs.append(out)
        for name in ("cleaned_inventory.csv", "issues_log.csv"):
            first = (runs[0] / name).read_bytes()
            for out in runs[1:]:
                self.assertEqual((out / name).read_bytes(), first)

    def test_domain_normalization(self):
        self.assertEqual(normalize_domain("  WWW.SarkariResult.com. "), "sarkariresult.com")
        for d in ("sarkariresult.com", "www.sarkariresult.com", " SARKARIRESULT.COM "):
            self.assertTrue(domain_matches("sarkariresult.com", d))
        for missing in (None, "", "   "):
            self.assertFalse(domain_matches(missing, "sarkariresult.com"))
            self.assertFalse(domain_matches("sarkariresult.com", missing))
        self.assertFalse(domain_matches("thegermanemedia.com", "sarkariresult.com"))
        self.assertFalse(domain_matches("sarkariresult.co", "sarkariresult.com"))
        excerpt = (HERE / "sample_sarkariresult_excerpt.txt").read_bytes()
        sellers = json.dumps({"sellers": [
            {"seller_id": "3023", "seller_type": "PUBLISHER", "domain": "sarkariresult.com"},
            {"seller_id": "5253", "seller_type": "PUBLISHER", "domain": "thegermanemedia.com"},
            {"seller_id": "9999", "seller_type": "PUBLISHER"}]}).encode()
        fake = lambda url, timeout=20: sellers if url.endswith("sellers.json") else excerpt
        with mock.patch.object(adstxt_check, "fetch", fake):
            for d in ("sarkariresult.com", "www.sarkariresult.com"):
                self.assertTrue(check(d, seller="vdo.ai:3023")["sellers_json_domain_matches"])
            self.assertFalse(check("sarkariresult.com", seller="vdo.ai:5253")["sellers_json_domain_matches"])
            self.assertFalse(check("sarkariresult.com", seller="vdo.ai:9999")["sellers_json_domain_matches"])

    def test_language_display_normalized(self):
        res = search(self.rows, language="hindi")
        self.assertEqual(res["query"]["language"], "Hindi")
        needs = [n for g in res["groups"] for n in g["outstanding"]]
        self.assertTrue(any("Hindi" in n for n in needs))
        self.assertFalse(any("hindi" in n for n in needs))
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_result(res)
        self.assertIn("Query: Hindi |", buf.getvalue())

    def test_language_evidence_shown(self):
        res = search(self.rows)
        offers = {o["row"]: o["language_evidence"] for g in res["groups"] for o in g["offers"]}
        self.assertEqual(len(offers), 7)
        self.assertEqual(offers["7"], "as supplied in the export")
        self.assertEqual(offers["6"], "property-level hypothesis, placement not verified")
        self.assertEqual(res["confirmed"], 0)
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_result(res)
        self.assertIn("not confirmed targetable ad inventory", buf.getvalue())

    def test_ctv_query(self):
        res = search(self.rows, language="hindi", device="ctv", category="OTT", max_floor=300)
        offers = [o for g in res["groups"] for o in g["offers"]]
        self.assertEqual([(o["row"], o["floor"], o["reach"]) for o in offers], [("2", 260.0, 130.4)])
        self.assertEqual(res["groups"][0]["target_audience_reach"], "Unknown")
        self.assertEqual(res["confirmed"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
