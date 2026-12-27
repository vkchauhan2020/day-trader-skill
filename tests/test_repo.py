import filecmp
import json
import os
import re
import unittest

from _load import ROOT, load

SKILLS = ["trader-scanner", "trader-news", "trader-entry", "trader-exit", "trader-timemachine",
          "trader-risk", "trader-budget", "trader-broker", "trader-alerts", "trader-analyst",
          "trader-insider"]
# skills on the way to an order carry the safety block
ORDER_PATH = ["trader-scanner", "trader-entry", "trader-exit", "trader-timemachine", "trader-budget",
              "trader-risk", "trader-broker", "trader-alerts"]
# never in any code: broker order endpoints or order-placing calls
ORDER_WORDS = re.compile(r"/v2/orders|/v2/super/orders|/v2/positions|/v2/killswitch|/v2/alerts/orders|"
                         r"pnlExit|place_order|place_stock_order|modify_order|cancel_order|placeorder",
                         re.I)


def frontmatter(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (m.group(1) if m else ""), text


def code_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "tests")]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


class Repo(unittest.TestCase):
    def test_eleven_skill_folders(self):
        found = sorted(d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d, "SKILL.md")))
        self.assertEqual(found, sorted(SKILLS))

    def test_frontmatter(self):
        for s in SKILLS:
            fm, text = frontmatter(os.path.join(ROOT, s, "SKILL.md"))
            self.assertIn("name: %s\n" % s, fm + "\n", s)
            self.assertRegex(fm, r"description: ", s)
            self.assertGreater(len(fm), 200, s)
            self.assertNotRegex(text, r"New York|NYSE|Alpaca|\bSEC\b|EDGAR|\$\d", s)

    def test_safety_text(self):
        for s in ORDER_PATH:
            low = " ".join(frontmatter(os.path.join(ROOT, s, "SKILL.md"))[1].lower().split())
            self.assertIn("not financial advice", low, s)
        for s in SKILLS:
            low = frontmatter(os.path.join(ROOT, s, "SKILL.md"))[1].lower()
            self.assertIn("not financial advice", low, s)

    def test_shared_modules_are_synced(self):
        for s in SKILLS:
            for f in ("india.py", "data.py"):
                self.assertTrue(filecmp.cmp(os.path.join(ROOT, "common", f), os.path.join(ROOT, s, f), shallow=False),
                                "%s/%s is stale: run python3 common/sync.py" % (s, f))

    def test_no_order_placement_anywhere(self):
        for path in code_files():
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            if path.endswith(os.path.join("tests", "test_repo.py")):
                continue
            hit = ORDER_WORDS.search(src)
            self.assertIsNone(hit, "%s mentions %s" % (path, hit.group(0) if hit else ""))

    def test_dhan_allowlist_is_read_only(self):
        data = load("common", "data")
        for p in data.DHAN_READ_ONLY:
            self.assertRegex(p, r"^/v2/(marketfeed|charts|optionchain)")
        with self.assertRaises(data.DataError):
            data.dhan_post("/v2/orders", {})

    def test_nse_hosts_only(self):
        data = load("common", "data")
        with self.assertRaises(data.DataError):
            data.nse_get("https://www.nseindia.in.example.com/api/x")

    def test_plugin_manifest(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            plugin = json.load(fh)
        self.assertEqual(plugin["name"], "india-day-trader-skill")
        self.assertEqual(plugin["skills"], "./")

    def test_readme_credits_upstream(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        self.assertIn("Jakeschincariol/day-trader-skill", readme)
        self.assertIn("MIT", readme)


if __name__ == "__main__":
    unittest.main()
