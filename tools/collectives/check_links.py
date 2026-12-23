#!/usr/bin/env python3
"""Check the exported pages the way Collectives resolves links.

Collectives resolves a relative link against the address of the current page,
a path of page titles (X/Readme.md is X, Y.md is Y), and then looks the page
up by its titles. This checks that every link has such a page and that the
page has a heading with exactly the anchor Nextcloud Text assigns. Images,
in contrast, are resolved by Nextcloud Text relative to the file.

Usage: python3 tools/collectives/check_links.py [OUTPUT_DIR]
"""
import posixpath
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from slug import Anchors  # noqa: E402


def title_path(rel):
    p = Path(rel)
    return (p.parent if p.name == "Readme.md" else p.with_suffix("")).as_posix()


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path(__file__).resolve().parents[2] / "collectives" / "Landesordnung"
    root = out_dir.name
    pages, anchors = {}, {}
    for p in out_dir.rglob("*.md"):
        tp = posixpath.join(root, title_path(p.relative_to(out_dir))).rstrip("/.").rstrip("/")
        tp = posixpath.normpath(tp)
        pages[tp] = p
        assign, ids = Anchors(), set()
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^#{1,6} (.*)$", line)
            if m:
                t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", m.group(1)).replace("\\", "").replace("*", "")
                ids.add(assign(t.strip()))
        anchors[p] = ids
    checked = errors = 0
    for tp, p in sorted(pages.items()):
        text = p.read_text(encoding="utf-8")
        for image in re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text):
            checked += 1
            if not (p.parent / urllib.parse.unquote(image)).exists():
                errors += 1
                print("missing image:", p.relative_to(out_dir), "→", image)
        for url in re.findall(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)", text):
            if url.startswith(("http:", "https:", "mailto:")):
                continue
            checked += 1
            path, _, fragment = urllib.parse.unquote(url).partition("#")
            if path.endswith(".md"):
                errors += 1
                print("link with .md:", p.relative_to(out_dir), "→", path)
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(tp), path)) if path else tp
            if target not in pages:
                errors += 1
                print("missing page:", p.relative_to(out_dir), "→", target)
            elif fragment and fragment not in anchors[pages[target]]:
                errors += 1
                print("missing anchor:", p.relative_to(out_dir), "→", target, "#" + fragment)
    print(f"{checked} links and images checked, {errors} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
