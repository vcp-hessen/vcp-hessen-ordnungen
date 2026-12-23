"""Heading anchors as Nextcloud Text generates them.

Nextcloud Text (src/plugins/extractHeadings.ts) uses 'h-' + slug(text) as the
id of a heading, and 'h-<slug>--<n>' when the same text repeats on a page.
slug() is the npm package "slug" (^12) in its default "pretty" mode; the
character map slug-charmap.json is taken from it.
"""

import json
import re
from pathlib import Path

_CHARMAP = json.loads((Path(__file__).with_name("slug-charmap.json")).read_text(encoding="utf-8"))
_DISALLOWED = re.compile(r"[^A-Za-z0-9\s]")


def slug(text: str) -> str:
    out = []
    for ch in text:
        if ch in _CHARMAP:
            ch = _CHARMAP[ch].replace("-", " ")
        elif "-" in ch:
            ch = " "
        else:
            ch = _DISALLOWED.sub("", ch)
        out.append(ch)
    s = "".join(out).strip()
    s = re.sub(r"\s+", "-", s)
    return s.lower()


class Anchors:
    """Counts the headings of one page and assigns ids like Nextcloud Text."""

    def __init__(self):
        self.counts = {}

    def __call__(self, text: str) -> str:
        s = slug(text)
        if s in self.counts:
            n = self.counts[s]
            self.counts[s] = n + 1
            return f"h-{s}--{n}"
        self.counts[s] = 1
        return "h-" + s
