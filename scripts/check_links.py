"""Open sampled facts in Chrome and check that the link leads to the sentence.

python scripts/check_links.py [--n 150] [--seed 7]

Uses the cached filings in ``data/raw`` (``fairness-ledger fetch``), so nothing is requested
from sec.gov. Needs the ``docs`` extra (``playwright``) and Google Chrome.
"""

from __future__ import annotations

import argparse
import gzip
import sys
import tempfile
from collections import Counter
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from fairness_ledger import load
from fairness_ledger.links import text_fragment

ROOT = Path(__file__).resolve().parents[1]
PLAIN = str.maketrans(
    {
        "\u00a0": " ",
        "\u2009": " ",
        "\u200b": "",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
)
VISIBLE_TEXT = """() => {
  const seen = new Set(); let text = '';
  for (let y = 5; y < innerHeight; y += 8)
    for (let x = 20; x < document.documentElement.clientWidth; x += 30) {
      const r = document.caretRangeFromPoint(x, y);
      if (r && r.startContainer.nodeType === 3 && !seen.has(r.startContainer)) {
        seen.add(r.startContainer); text += r.startContainer.data + ' ';
      }
    }
  return [scrollY, text];
}"""


def outcome(page: Page, url: str, snippet: str, raw_low: str) -> str:
    """``sentence``, ``top`` (no jump) or ``wrong`` (jump to another passage)."""
    page.goto(url, wait_until="load", timeout=60_000)
    page.wait_for_timeout(400)
    offset, text = page.evaluate(VISIBLE_TEXT)
    if offset < 5:
        return "top"
    words = snippet.split()
    at = next((i for i, w in enumerate(words) if raw_low.split()[0] in w), 0)
    key = "".join(words[max(1, at - 3) : min(len(words) - 1, at + 3)])
    return "sentence" if key in "".join(text.translate(PLAIN).split()) else "wrong"


def main() -> int:
    parser = argparse.ArgumentParser(description="check source links in Chrome")
    parser.add_argument("--n", type=int, default=150, help="number of facts (default 150)")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    names = load(kind="filings").set_index("accession")["filename"]
    counts: Counter[str] = Counter()
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        browser = p.chromium.launch(channel="chrome", headless=True)
        path = Path(tmp) / "filing.htm"
        for fact in load().sample(args.n, random_state=args.seed).itertuples():
            fragment = text_fragment(fact.snippet, fact.raw_low, fact.raw_high)
            if not fragment:
                counts["top (no fragment)"] += 1
                continue
            cached = ROOT / "data/raw/filings" / fact.accession / f"{names[fact.accession]}.gz"
            path.write_bytes(gzip.decompress(cached.read_bytes()))
            page = browser.new_page(viewport={"width": 1100, "height": 700})
            result = outcome(page, path.as_uri() + fragment, fact.snippet, fact.raw_low)
            page.close()
            counts[result] += 1
            if result != "sentence":
                print(f"{result}: {fact.fact_id}")
        browser.close()
    print(", ".join(f"{k}: {v}" for k, v in counts.most_common()))
    return int(counts["wrong"] > 0)


if __name__ == "__main__":
    sys.exit(main())
