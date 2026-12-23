#!/usr/bin/env python3
"""Export the regulations as Markdown pages for Nextcloud Collectives.

Requires a prior `latexmk` run: section numbers are taken from
.build/<document>.aux so that they match the PDF exactly.

Steps per document:
  1. read the LaTeX (resolve \\input) and smooth out repository quirks
  2. pandoc: LaTeX → JSON document tree
  3. number the headings, split into pages, collect labels
  4. after all documents: resolve references, convert footnotes, lists,
     tables and images, write every page as Markdown with pandoc

Usage: python3 tools/collectives/export.py [OUTPUT_DIR]
The output directory must be named like the Collectives page of the
Landesordnung (default: "collectives/Landesordnung"). The Landesordnung forms
the page tree; the Satzung and the Geschäftsordnungen appear in it as its
appendices (Anhang, Anlagen).
"""

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from ordnungen import ROOT, ordnungen  # noqa: E402
from slug import Anchors  # noqa: E402

BUILD = ROOT / ".build"
LO = "Landesordnung"
IMAGE_DIR = ".bilder"   # hidden folder next to the pages, not shown by Collectives

# A page is split into subpages when its text is longer than this and it has
# subsections, but only down to the second outline level (3.3 becomes a page
# of its own, 3.3.1 does not).
MAX_CHARS = 20000
MAX_PAGE_LEVEL = 2

LEVELS = {"section": 1, "subsection": 2, "subsubsection": 3,
          "paragraph": 4, "subparagraph": 5, "subsubparagraph": 6}

# Div classes used between preprocessing and page conversion
STATUTE = "statute"          # text taken verbatim from the Satzung (\satzungstext)
HINT = "hint"                # \hint → callout
APPENDIX = "appendix"        # another document included by \input
CHANGELOG = "changelog"      # \input{…/aenderungen}
SUBSUBPARAGRAPH = "subsubparagraph"

WARNINGS = []


def warn(text):
    WARNINGS.append(text)


# ============================================================ Reading LaTeX

def main_text_documents():
    """Path of each text.tex → name of the document it is the main text of."""
    out = {}
    for name, main_file in ordnungen().items():
        for m in re.finditer(r"\\input\{([^}]*/text)\}", (ROOT / main_file).read_text(encoding="utf-8")):
            out[m.group(1)] = name
    return out


def read_tex(file, own, main_texts):
    path = ROOT / file
    if path.suffix != ".tex":
        path = path.with_suffix(".tex")
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"(?<!\\)%.*", "", text)

    def replace(m):
        target = m.group(1)
        other = main_texts.get(target)
        if other and other != own:
            # included document (appendix): a reference to its own page
            return f"\n\n\\begin{{{APPENDIX}}}{other}\\end{{{APPENDIX}}}\n\n"
        if target.endswith("/aenderungen"):
            return f"\n\n\\begin{{{CHANGELOG}}}\\end{{{CHANGELOG}}}\n\n"
        return read_tex(target, own, main_texts)

    return re.sub(r"\\input\{([^}]+)\}", replace, text)


def macro(text, name):
    m = re.search(r"\\newcommand\{\\" + name + r"\}\{([^}]*)\}", text)
    return m.group(1) if m else None


def brace_end(text, start):
    """Index after the closing brace matching the opening brace at text[start]."""
    depth = 0
    i = start
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unclosed brace: " + text[start:start + 60])


def replace_macro(text, name, replacement, nargs=1):
    """Replace \\name{a}{b}… with replacement(*args); arguments by brace counting."""
    pattern = re.compile(r"\\" + name + r"(?![A-Za-z])\s*")
    out, pos = [], 0
    while True:
        m = pattern.search(text, pos)
        if not m:
            break
        i, args = m.end(), []
        for _ in range(nargs):
            while i < len(text) and text[i] in " \t\n":
                i += 1
            end = brace_end(text, i)
            args.append(text[i + 1:end - 1])
            i = end
        out.append(text[pos:m.start()])
        out.append(replacement(*args))
        pos = i
    out.append(text[pos:])
    return "".join(out)


def read_changelog(name):
    """Change history entries: (body, date, sections, text)."""
    path = ROOT / Path(ordnungen()[name]).parent / "aenderungen.tex"
    if not path.exists():
        return []
    text = re.sub(r"(?<!\\)%.*", "", path.read_text(encoding="utf-8"))
    entries = []
    replace_macro(text, "aenderung", lambda *a: entries.append(a) or "", 4)
    replace_macro(text, "uebernahme", lambda a, b, c, d: entries.append(
        (a, b, c, f"Geänderte {d} übernommen. Die einzelnen Änderungen sind in "
                  f"der Änderungshistorie der {d} aufgeführt.")) or "", 4)
    return entries


def bold_headings(text):
    text = re.sub(r"(?m)^\s*\{\s*(?:\\bigskip\s*)?\\large\s*\\bfseries\s*([^{}]*)\}\s*$",
                  lambda m: "\\section*{" + m.group(1).strip() + "}", text)
    text = re.sub(r"(?m)^\s*\{\s*\\bfseries\s*([^{}]*)\}\s*$",
                  lambda m: "\\subsection*{" + m.group(1).strip() + "}", text)
    return text


def preprocess(text, name, numbered):
    # Collectives shows the title above the page
    text = re.sub(r"\\section\*\{\\doctitle\}", "", text, count=1)
    # Headings that are only set in bold in the original (Satzung, GOs); in
    # documents with their own numbering bold lines are mere emphasis
    if not numbered:
        text = bold_headings(text)

    # enumitem labels in the short form pandoc understands: [label=(\alph*)] → [(a)]
    def list_options(m):
        label = re.search(r"label=\{?([^,\]}]*)\}?", m.group(1))
        if not label:
            return "\\begin{enumerate}"
        short = label.group(1).strip()
        for long_form, s in ((r"\arabic*", "1"), (r"\alph*", "a"), (r"\Alph*", "A"),
                             (r"\roman*", "i"), (r"\Roman*", "I")):
            short = short.replace(long_form, s)
        return "\\begin{enumerate}[" + short + "]"
    text = re.sub(r"\\begin\{enumerate\}\[([^\]]*)\]", list_options, text)
    for command in ("vcptitelseite", "tableofcontents", "clearpage", "newpage",
                    "bigskip", "medskip", "smallskip", "noindent", "centering"):
        text = re.sub(r"\\" + command + r"(?![A-Za-z])", "", text)
    text = re.sub(r"\\renewcommand\\contentsname\{[^}]*\}", "", text)
    text = re.sub(r"\\setcounter\{[^}]*\}\{[^}]*\}", "", text)

    # There are no page numbers online
    text = re.sub(r",?\s*(?:auf|ab)?\s*Seite[~\s]*\\(?:lo)?pageref\{[^}]*\}", "", text)
    text = re.sub(r"\\(?:lo)?pageref\{[^}]*\}", "", text)
    # "Abschnitt \ref{sec:satzung_…}" shows "§ 8" online, not "Abschnitt 7.2"
    text = re.sub(r"Abschnitt[~\s]*(\\ref\{sec:satzung_)", r"\1", text)
    text = re.sub(r"\\loref\{([^}]*)\}", r"\\ref{LO::\1}", text)
    text = text.replace(r"\derLO", " der Landesordnung")

    # Change markup: keep only the text in force
    text = replace_macro(text, "deleted", lambda a: "")
    text = replace_macro(text, "added", lambda a: a)

    # Text taken from the Satzung: a block if it contains paragraphs or
    # lists, an inline marker otherwise
    def statute(content):
        if "\\begin" in content or re.search(r"\n\s*\n", content):
            return f"\\begin{{{STATUTE}}}" + content + f"\\end{{{STATUTE}}}"
        return f"\\textcolor{{{STATUTE}}}{{" + content + "}"
    text = replace_macro(text, "satzungstext", statute)
    text = replace_macro(text, "hint", lambda a: f"\\begin{{{HINT}}}" + a + f"\\end{{{HINT}}}")

    # pandoc does not know \subsubparagraph
    text = replace_macro(text, "subsubparagraph",
                         lambda a: f"\n\n\\begin{{{SUBSUBPARAGRAPH}}}" + a + f"\\end{{{SUBSUBPARAGRAPH}}}\n\n")
    # hyphenation hints
    text = text.replace("\\-", "").replace("\u00ad", "")
    return text


def pandoc_read(tex):
    r = subprocess.run(["pandoc", "-f", "latex", "-t", "json"], input=tex,
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    for line in r.stderr.splitlines():
        warn("pandoc: " + line)
    return json.loads(r.stdout)


def toc_numbers(name):
    aux = BUILD / f"{name}.aux"
    if not aux.exists():
        return []
    text = aux.read_text(encoding="utf-8", errors="replace")
    return [(LEVELS[m.group(1)], m.group(2)) for m in re.finditer(
        r"\\contentsline \{(\w+)\}\{\\numberline \{([^}]*)\}", text) if m.group(1) in LEVELS]


# ============================================================ JSON helpers

def S(s):
    return {"t": "Str", "c": s}


SP = {"t": "Space"}


def plain_text(x):
    """Plain text of a node or a list of nodes."""
    if isinstance(x, list):
        return "".join(plain_text(e) for e in x)
    if not isinstance(x, dict):
        return ""
    t = x.get("t")
    if t == "Str":
        return x["c"]
    if t in ("Space", "SoftBreak", "LineBreak"):
        return " "
    if t in ("Note",):
        return ""
    if t in ("Code", "Math"):
        return x["c"][1]
    if t == "Quoted":
        double = x["c"][0]["t"] == "DoubleQuote"
        return ("„" if double else "‚") + plain_text(x["c"][1]) + ("“" if double else "‘")
    c = x.get("c")
    if t in ("Link", "Image", "Span"):
        return plain_text(c[1])
    if t == "Header":
        return plain_text(c[2])
    if t == "Cite":
        return plain_text(c[1])
    if isinstance(c, list):
        return plain_text(c)
    return ""


def inlines_from_blocks(blocks):
    """Blocks as one inline sequence; paragraphs separated by a space."""
    out = []
    for b in blocks:
        if b["t"] in ("Para", "Plain"):
            if out:
                out.append(SP)
            out.extend(b["c"])
        elif b["t"] == "Div":
            if out:
                out.append(SP)
            out.extend(inlines_from_blocks(b["c"][1]))
    return out


def walk(x, f):
    """Bottom-up: f(node) → replacement (node or list) or None."""
    if isinstance(x, list):
        out = []
        for e in x:
            e = walk(e, f)
            if isinstance(e, list) and e and isinstance(e[0], dict) and "_splice" in e[0]:
                out.extend(e[1:])
            else:
                out.append(e)
        return out
    if isinstance(x, dict) and "t" in x:
        if "c" in x:
            x["c"] = walk(x["c"], f)
        r = f(x)
        if r is None:
            return x
        if isinstance(r, list):
            return [{"_splice": True}] + r
        return r
    return x


def headers_in(blocks):
    for b in blocks:
        if b["t"] == "Header":
            yield b


def has_class(b, cls):
    return b["t"] == "Div" and cls in b["c"][0][1]


# ============================================================ Structure

def flatten_blocks(blocks):
    """Unwrap wrapper divs (landscape, flushleft, …), turn \\subsubparagraph
    into a level 6 heading and a Figure into an image paragraph."""
    out = []
    for b in blocks:
        t = b["t"]
        if t == "Div":
            classes = b["c"][0][1]
            if SUBSUBPARAGRAPH in classes:
                out.append({"t": "Header", "c": [6, ["", [], []], inlines_from_blocks(b["c"][1])]})
                continue
            if not set(classes) & {STATUTE, APPENDIX, CHANGELOG, HINT}:
                out.extend(flatten_blocks(b["c"][1]))
                continue
            b["c"][1] = flatten_blocks(b["c"][1])
        elif t == "Figure":
            out.extend(flatten_blocks(b["c"][2]))
            continue
        out.append(b)
    return out


def number_headings(name, blocks):
    toc = toc_numbers(name)
    numbered = [h for h in headers_in(blocks) if "unnumbered" not in h["c"][1][1]]
    if len(toc) != len(numbered):
        warn(f"{name}: {len(numbered)} numbered headings, but "
             f"{len(toc)} entries in the .aux – numbers left out")
        for h in numbered:
            h["number"] = None
        return
    for h, (level, nr) in zip(numbered, toc):
        if h["c"][0] != level:
            warn(f"{name}: level mismatch at {nr} {plain_text(h)!r}")
        h["number"] = nr
        h["c"][2] = [S(nr), SP] + h["c"][2]


def heading_footnotes(blocks):
    """Footnotes on headings ("Siehe § 9 Satzung") as a line below them."""
    out = []
    for b in blocks:
        out.append(b)
        if b["t"] != "Header":
            continue
        notes = [i for i in b["c"][2] if i.get("t") == "Note"]
        if not notes:
            continue
        b["c"][2] = trim([i for i in b["c"][2] if i.get("t") != "Note"])
        for n in notes:
            inl = trim(inlines_from_blocks(n["c"]))
            out.append({"t": "Para", "c": [{"t": "Emph", "c": [S("→"), SP] + inl}]})
    return out


def trim(inl):
    """Remove whitespace and commas at the start and end of an inline sequence."""
    inl = list(inl)
    while inl and (inl[0]["t"] in ("Space", "SoftBreak") or
                   (inl[0]["t"] == "Str" and not inl[0]["c"].strip(" \u00a0,"))):
        inl.pop(0)
    if inl and inl[0]["t"] == "Str":
        inl[0] = S(inl[0]["c"].lstrip(" \u00a0"))
    while inl and (inl[-1]["t"] in ("Space", "SoftBreak") or
                   (inl[-1]["t"] == "Str" and not inl[-1]["c"].strip(" \u00a0,"))):
        inl.pop()
    if inl and inl[-1]["t"] == "Str":
        inl[-1] = S(inl[-1]["c"].rstrip(" \u00a0,"))
    return inl


# ============================================================ Pages

class Page:
    def __init__(self, title, path, level, blocks, document):
        self.title = title          # page title = file name without .md
        self.path = path            # relative to the output directory
        self.level = level          # level of the heading that forms the page (0: document)
        self.blocks = blocks
        self.document = document
        self.children = []
        self.heading = None         # heading this page was split off at
        self.heading_document = None  # document that heading belongs to, if not self.document


def file_name(title):
    t = re.sub(r"\s*/\s*", "-", title.strip().rstrip(":")).replace("/", "-").replace("\\", "-").replace(":", " -")
    return re.sub(r"\s+", " ", t).strip().rstrip(".") or "Seite"


def text_length(blocks):
    return len(plain_text(blocks))


def split_sections(blocks, level):
    """Blocks before the first heading of level+1, and the sections of that
    level as (header, blocks)."""
    preamble, sections = [], []
    for b in blocks:
        if b["t"] == "Header" and b["c"][0] == level + 1 and (level == 0 or b.get("number")):
            sections.append((b, []))
        elif sections:
            sections[-1][1].append(b)
        else:
            preamble.append(b)
    return preamble, sections


def build_pages(title, folder, level, blocks, document, split=True):
    """Page for blocks; pages that are too long are split into subpages at
    the next heading level (recursively)."""
    preamble, sections = split_sections(blocks, level)
    if split and sections and level < MAX_PAGE_LEVEL and (
            level == 0 or text_length(blocks) > MAX_CHARS or appendices_in(blocks)):
        page = Page(title, folder / file_name(title) / "Readme.md", level, preamble, document)
        for h, bl in sections:
            child_title = plain_text(h["c"][2]).strip().rstrip(":")
            child = build_pages(child_title, folder / file_name(title), level + 1, bl, document)
            child.heading = h
            page.children.append(child)
        return page
    return Page(title, folder / (file_name(title) + ".md"), level, blocks, document)


def appendices_in(blocks):
    """Names of the included documents (appendix divs) in blocks."""
    names = []
    walk(blocks, lambda x: names.append(plain_text(x["c"][1]).strip())
         if has_class(x, APPENDIX) else None)
    return names


def only_appendix(blocks):
    return len(blocks) == 1 and has_class(blocks[0], APPENDIX)


def all_pages(page):
    yield page
    for child in page.children:
        yield from all_pages(child)


# ============================================================ Document

class Document:
    def __init__(self, name, main_file, main_texts):
        self.name = name
        raw = read_tex(main_file, name, main_texts)
        self.title = macro(raw, "doctitle") or name
        self.edition = macro(raw, "redaktionsstand")
        self.pdf = name + ".pdf"
        body = re.search(r"\\begin\{document\}(.*)\\end\{document\}", raw, re.S).group(1)
        body = preprocess(body.replace(r"\doctitle", self.title), name, bool(toc_numbers(name)))
        tree = pandoc_read(body)
        self.api = tree["pandoc-api-version"]
        blocks = flatten_blocks(tree["blocks"])
        number_headings(name, blocks)
        blocks = heading_footnotes(blocks)
        self.changelog = read_changelog(name)
        # Documents with their own numbering (Landesordnung) are split,
        # the Satzung and the Geschäftsordnungen stay one page
        split = any(h.get("number") for h in headers_in(blocks))
        self.root = build_pages(self.title, Path("."), 0, blocks, self, split)


# ============================================================ Labels and anchors

def number_from_title(text):
    m = re.match(r"^(§\s*\d+[a-z]?|\d+(?:\.\d+)*\.?)\s", text)
    return m.group(1).rstrip(".") if m else None


def anchors_and_labels(documents):
    """Assign heading anchors per page and collect all labels (heading ids
    from \\label and inline labels)."""
    labels = {}
    for d in documents:
        for page in all_pages(d.root):
            if page.document is not d:
                continue
            anchors = Anchors()
            heading = page.heading
            current = {"page": page, "anchor": None,
                       "number": heading.get("number") if heading else None,
                       "title": page.title}
            if heading and heading["c"][1][0]:
                owner = page.heading_document or d
                labels[(owner.name, heading["c"][1][0])] = dict(current)

            def visit(x):
                nonlocal current
                if isinstance(x, list):
                    for e in x:
                        visit(e)
                    return
                if not isinstance(x, dict) or "t" not in x:
                    return
                if x["t"] == "Header":
                    text = plain_text(x["c"][2]).strip()
                    current = {"page": page, "anchor": anchors(text),
                               "number": x.get("number") or number_from_title(text),
                               "title": text}
                    if x["c"][1][0]:
                        labels[(d.name, x["c"][1][0])] = dict(current)
                    x["c"][1][0] = ""   # the id is not needed in Markdown
                    return
                if x["t"] == "Span" and dict(x["c"][0][2]).get("label"):
                    labels[(d.name, dict(x["c"][0][2])["label"])] = dict(current)
                c = x.get("c")
                if isinstance(c, list):
                    visit(c)

            visit(page.blocks)
    return labels


def title_path(file):
    """Path of a page as Collectives shows it in the address: page titles
    without .md; a page with subpages (X/Readme.md) is called X."""
    p = Path(file)
    return p.parent if p.name == "Readme.md" else p.with_suffix("")


# Name of the output directory = title of the Collectives page the pages live
# under. Links on its own page (Readme.md) need it.
ROOT_PAGE = Path("Landesordnung")


def relative_link(source, target):
    """Link from page source to page target (file paths relative to the
    output directory).

    Collectives resolves a relative link like a web address against the
    address of the current page (…/Wissen/Landesordnung/<title>/<title>) and
    then looks the page up part by part by its title. The link therefore has
    to be a title path without .md, relative to the parent page."""
    to = ROOT_PAGE / title_path(target)
    base = (ROOT_PAGE / title_path(source)).parent
    rel = os.path.relpath(to, base)
    return urllib.parse.quote(rel.replace(os.sep, "/"))


# ============================================================ Conversion

SUPERSCRIPT_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def roman(n):
    out = ""
    for value, numeral in [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                           (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]:
        while n >= value:
            out += numeral
            n -= value
    return out


def list_marker(attr, i):
    start, style, delim = attr[0], attr[1]["t"], attr[2]["t"]
    n = start + i
    z = {"LowerAlpha": lambda: chr(96 + n), "UpperAlpha": lambda: chr(64 + n),
         "LowerRoman": lambda: roman(n).lower(), "UpperRoman": lambda: roman(n)
         }.get(style, lambda: str(n))()
    return {"TwoParens": f"({z})", "OneParen": f"{z})"}.get(delim, f"{z}.")


def prepend_marker(blocks, text):
    """Put the number in front of the first paragraph, followed by a
    non-breaking space so that "1)" at the start of a line is not read as a
    Markdown list."""
    blocks = list(blocks)
    if blocks and blocks[0]["t"] in ("Para", "Plain"):
        blocks[0] = {"t": blocks[0]["t"], "c": [S(text + "\u00a0")] + blocks[0]["c"]}
    else:
        blocks.insert(0, {"t": "Plain", "c": [S(text)]})
    return blocks


def tight(items):
    """List items without blank lines: first paragraph of an item as Plain."""
    return [[{"t": "Plain", "c": it[0]["c"]}] + it[1:]
            if it and it[0]["t"] == "Para" and (len(it) == 1 or it[1]["t"] in ("BulletList", "OrderedList"))
            else it for it in items]


def plain_numbered(attr):
    return attr[1]["t"] in ("Decimal", "DefaultStyle") and attr[2]["t"] in ("Period", "DefaultDelim")


def outline_list(b):
    """Top-level numbered list whose items start with a short title and have
    further content ("1. Einleitung …", GO of the Landesführungsrunde):
    really section headings."""
    if b["t"] != "OrderedList":
        return False
    for it in b["c"][1]:
        if not it or it[0]["t"] not in ("Para", "Plain"):
            return False
        title = plain_text(it[0]["c"]).strip()
        if len(title) > 80 or title.endswith((".", ":", ";")):
            return False
    return sum(len(it) > 1 for it in b["c"][1]) * 2 > len(b["c"][1])


def convert_lists(blocks, depth=0, heading_level=None):
    """Numbered lists with parentheses or letters ("(1)", "(a)", "I."):
    numbers as text, top level as paragraphs, deeper levels as bullet lists,
    since Markdown only knows "1.". Plain "1." lists stay real lists."""
    out = []
    for b in blocks:
        t = b["t"]
        if t == "OrderedList" and depth == 0 and heading_level and outline_list(b):
            attr, items = b["c"]
            for i, it in enumerate(items):
                out.append({"t": "Header", "c": [heading_level, ["", [], []],
                                                 [S(list_marker(attr, i)), SP] + it[0]["c"]]})
                out.extend(convert_lists(it[1:], 0))
            continue
        if t == "OrderedList":
            attr, items = b["c"]
            if plain_numbered(attr):
                out.append({"t": "OrderedList", "c": [[attr[0], {"t": "Decimal"}, {"t": "Period"}],
                                                      tight([convert_lists(it, depth + 1) for it in items])]})
                continue
            new = [prepend_marker(convert_lists(it, depth + 1), list_marker(attr, i)) for i, it in enumerate(items)]
            if depth == 0:
                for it in new:
                    out.extend({"t": "Para", "c": x["c"]} if x["t"] == "Plain" else x for x in it)
            else:
                out.append({"t": "BulletList", "c": tight(new)})
        elif t == "BulletList":
            out.append({"t": "BulletList", "c": tight([convert_lists(it, depth + 1) for it in b["c"]])})
        elif t == "DefinitionList":
            # \begin{description}: term in bold as a paragraph of its own
            for term, definitions in b["c"]:
                out.append({"t": "Para", "c": [{"t": "Strong", "c": term}]})
                for d in definitions:
                    out.extend(convert_lists(d, depth))
        elif t in ("BlockQuote",):
            out.append({"t": t, "c": convert_lists(b["c"], depth)})
        elif t == "Div":
            out.append({"t": "Div", "c": [b["c"][0], convert_lists(b["c"][1], depth)]})
        else:
            out.append(b)
    return out


def cell_inlines(blocks):
    """Content of a table cell as one line: paragraphs separated by a blank
    line (<br><br>), list items by a line break (<br>)."""
    br = {"t": "RawInline", "c": ["html", "<br />"]}  # as Nextcloud Text writes it
    parts = []  # (is_list_item, inlines)

    def collect(bl, indent=""):
        for b in bl:
            t = b["t"]
            if t in ("Para", "Plain"):
                parts.append((False, b["c"]))
            elif t in ("BulletList", "OrderedList"):
                items = b["c"] if t == "BulletList" else b["c"][1]
                for i, it in enumerate(items):
                    bullet = "•" if t == "BulletList" else list_marker(b["c"][0], i)
                    first = inlines_from_blocks(it[:1]) if it and it[0]["t"] in ("Para", "Plain") else []
                    parts.append((True, [S(indent + bullet), SP] + first))
                    collect(it[1:] if first else it, indent + "\u00a0\u00a0")
            elif t == "Div":
                collect(b["c"][1], indent)
            elif t == "BlockQuote":
                collect(b["c"], indent)
            elif t == "Header":
                parts.append((False, [{"t": "Strong", "c": b["c"][2]}]))
            elif t == "LineBlock":
                for line in b["c"]:
                    parts.append((True, line))
    collect(blocks)
    parts = [(item, i) for item, i in parts if plain_text(i).strip() or any(x["t"] == "Image" for x in i)]
    out = []
    for i, (item, inl) in enumerate(parts):
        if i:
            out += [br] if item else [br, br]
        out += [SP if x["t"] in ("SoftBreak", "LineBreak") else x for x in inl]
    return out


def convert_table(b):
    """Table as a simple pipe table: merged cells split up, several
    paragraphs per cell joined with <br>."""
    attr, caption, colspecs, head, bodies, foot = b["c"]
    rows = list(head[1])
    for body in bodies:
        rows += body[2] + body[3]
    rows += foot[1]
    width = len(colspecs)
    grid, occupied = [], {}
    for r, row in enumerate(rows):
        line, col = [None] * width, 0
        for cell in row[1]:
            while col < width and (r, col) in occupied:
                line[col] = occupied[(r, col)]
                col += 1
            if col >= width:
                break
            _, _, rowspan, colspan, bl = cell
            content = cell_inlines(bl)
            for dr in range(rowspan):
                for dc in range(colspan):
                    if dr or dc:
                        occupied[(r + dr, col + dc)] = []
            line[col] = content
            col += colspan
        for c in range(width):
            if line[c] is None:
                line[c] = occupied.get((r, c), [])
        grid.append(line)
    grid = [r for r in grid if any(plain_text(c).strip() for c in r)]
    if not grid:
        return []

    def make_cell(inl):
        return [["", [], []], {"t": "AlignDefault"}, 1, 1, [{"t": "Plain", "c": inl}] if inl else []]

    def make_row(r):
        return [["", [], []], [make_cell(c) for c in r]]

    header = grid[0] if head[1] else [[] for _ in range(width)]
    # the header row is bold anyway; Nextcloud Text removes **…** there
    header = [c[0]["c"] if len(c) == 1 and c[0]["t"] == "Strong" else c for c in header]
    body_rows = grid[1:] if head[1] else grid
    colspec = [[{"t": "AlignDefault"}, {"t": "ColWidthDefault"}] for _ in range(width)]
    out = [{"t": "Table", "c": [attr, [None, []], colspec,
                                [["", [], []], [make_row(header)]],
                                [[["", [], []], 0, [], [make_row(r) for r in body_rows]]],
                                [["", [], []], []]]}]
    if caption[1]:
        out.insert(0, {"t": "Para", "c": [{"t": "Emph", "c": inlines_from_blocks(caption[1])}]})
    return out


def image_file(target, out_dir):
    """Put an image into the output's image folder (PDF → PNG)."""
    source = ROOT / target
    candidates = [source] if source.suffix else [source.with_suffix(e) for e in (".png", ".jpg", ".svg", ".pdf")]
    source = next((c for c in candidates if c.exists()), None)
    if not source:
        warn(f"image not found: {target}")
        return None
    images = out_dir / IMAGE_DIR
    images.mkdir(parents=True, exist_ok=True)
    if source.suffix.lower() == ".pdf":
        dest = images / (source.stem + ".png")
        if not dest.exists():
            if shutil.which("pdftoppm"):
                subprocess.run(["pdftoppm", "-png", "-r", "150", "-singlefile", str(source),
                                str(dest.with_suffix(""))], check=True)
            elif shutil.which("sips"):
                subprocess.run(["sips", "-s", "format", "png", "-s", "dpiWidth", "150", str(source),
                                "--out", str(dest)], check=True, capture_output=True)
            else:
                warn(f"no tool for PDF → PNG: {source.name}")
                return None
    else:
        dest = images / source.name
        shutil.copyfile(source, dest)
    return Path(IMAGE_DIR) / dest.name


def is_statute(i):
    return i["t"] == "Span" and f"color: {STATUTE}" in dict(i["c"][0][2]).get("style", "")


def convert_page(page, labels, documents, out_dir):
    d = page.document
    notes = []
    # Labels in footnotes (\textsuperscript{\ref{foot:…}} refers to the footnote number)
    footnote_labels = {}

    def count_footnotes(x, n=[0]):
        if isinstance(x, list):
            for e in x:
                count_footnotes(e)
        elif isinstance(x, dict) and "t" in x:
            if x["t"] == "Note":
                n[0] += 1
                for label in re.findall(r'"label",\s*"([^"]+)"', json.dumps(x["c"])):
                    footnote_labels[label] = n[0]
                return
            if isinstance(x.get("c"), list):
                count_footnotes(x["c"])
    count_footnotes(page.blocks, [0])

    def reference(x):
        attr = dict(x["c"][0][2])
        kind, ref = attr.get("reference-type"), attr.get("reference")
        if kind not in ("ref", "eqref"):
            return [] if kind else None
        if ref in footnote_labels:
            return S(str(footnote_labels[ref]).translate(SUPERSCRIPT_DIGITS))
        if ref.startswith("LO::"):
            candidates = [(LO, ref[4:])]
        else:
            candidates = [(d.name, ref)] + [(o.name, ref) for o in documents if o.name != d.name]
        target = next((labels[k] for k in candidates if k in labels), None)
        if not target:
            warn(f"{page.path}: reference to unknown label {ref}")
            return S("[?]")
        text = target["number"] or target["title"]
        if target["page"] is page:
            url = "#" + (target["anchor"] or "")
        else:
            url = relative_link(page.path, target["page"].path) + (("#" + target["anchor"]) if target["anchor"] else "")
        return {"t": "Link", "c": [["", [], []], [S(text)], [url, ""]]}

    def inline(x):
        t = x["t"]
        if t == "Link" and dict(x["c"][0][2]).get("reference-type"):
            return reference(x)
        if t == "Note":
            notes.append(trim(inlines_from_blocks(x["c"])))
            return S(str(len(notes)).translate(SUPERSCRIPT_DIGITS))
        if t == "Span":
            a = x["c"][0]
            if is_statute(x):
                return {"t": "Emph", "c": x["c"][1]}
            if dict(a[2]).get("label") or not (a[0] or a[1] or a[2]):
                return x["c"][1] if x["c"][1] else []
            return x["c"][1]
        if t == "Image":
            new = image_file(x["c"][2][0], out_dir)
            if not new:
                return S("[Bild fehlt]")
            # Nextcloud Text resolves images relative to the file's real folder
            # (unlike Collectives with links between pages)
            x["c"][2][0] = urllib.parse.quote(os.path.relpath(new, Path(page.path).parent).replace(os.sep, "/"))
            x["c"][0] = ["", [], []]
            if plain_text(x["c"][1]).strip() in ("", "image"):
                x["c"][1] = [S(Path(new).stem)]
            return x
        if t == "Cite":
            return x["c"][1]
        if t == "Underline":
            # Nextcloud Text writes underline as __text__
            content = trim(x["c"])
            return [{"t": "RawInline", "c": ["gfm", "__"]}] + content + [{"t": "RawInline", "c": ["gfm", "__"]}]
        if t == "Superscript" and plain_text(x["c"]).strip(" \u00a0⁰¹²³⁴⁵⁶⁷⁸⁹") == "":
            return x["c"]
        if t == "Math" and x["c"][0]["t"] == "DisplayMath":
            m = re.sub(r"\s+", " ", x["c"][1].replace("\\dfrac", "\\frac")).strip()
            # words in a formula upright: {Gesamtzahl\:der\:…} → {\text{Gesamtzahl der …}}
            m = re.sub(r"\{((?:[A-Za-zÄÖÜäöüß]+(?:\\[:, ]\s*)?)+)\}",
                       lambda g: "{\\text{" + re.sub(r"\\[:, ]\s*", " ", g.group(1)).strip() + "}}", m)
            x["c"][1] = m
            return x
        return None

    def block(x):
        t = x["t"]
        if t == "Div":
            classes = x["c"][0][1]
            content = x["c"][1]
            if STATUTE in classes:
                return {"t": "BlockQuote", "c": content}
            if HINT in classes:
                return [{"t": "RawBlock", "c": ["markdown", "::: warn"]}] + content + \
                       [{"t": "RawBlock", "c": ["markdown", ":::"]}]
            if APPENDIX in classes:
                name = plain_text(content).strip()
                other = next((o for o in documents if o.name == name), None)
                if not other:
                    return []
                return {"t": "Para", "c": [S("→"), SP, {"t": "Link", "c": [
                    ["", [], []], [S(other.title)],
                    [relative_link(page.path, other.root.path), ""]]}]}
            if CHANGELOG in classes:
                return []
            return content
        if t == "Table":
            return convert_table(x)
        if t == "Para" and all(i["t"] == "Image" or i["t"] in ("Space", "SoftBreak", "LineBreak")
                               for i in x["c"]) and len([i for i in x["c"] if i["t"] == "Image"]) > 1:
            # several images (e.g. layers of a map) one below the other
            return [{"t": "Para", "c": [i]} for i in x["c"] if i["t"] == "Image"]
        return None

    def node(x):
        if x["t"] in ("Link", "Note", "Span", "Image", "Cite", "Math", "Superscript", "Underline"):
            return inline(x)
        if x["t"] in ("Div", "Table", "Para"):
            return block(x)
        return None

    blocks = copy.deepcopy(page.blocks)
    # a heading that only repeats the page title
    if blocks and blocks[0]["t"] == "Header" and plain_text(blocks[0]["c"][2]).strip() in (page.title, d.title):
        blocks = blocks[1:]
    # In documents without their own numbering (GOs) the main items of a list
    # can become headings
    existing = [h["c"][0] for h in headers_in(blocks)]
    heading_level = None if any(h.get("number") for h in headers_in(page.blocks)) or page.level \
        else (max(existing) + 1 if existing else 2)
    blocks = convert_lists(blocks, 0, heading_level)
    blocks = walk(blocks, lambda x: {"t": "BlockQuote", "c": x["c"][1]} if has_class(x, STATUTE) else None)
    blocks = statute_blocks(blocks)
    blocks = walk(blocks, node)

    # Do not nest italics in italics (\textit in Satzung text):
    # Markdown renderers read *a *b* c* differently
    def flatten_emph(x):
        if x["t"] == "Emph":
            content = []
            for i in x["c"]:
                content.extend(i["c"] if i.get("t") == "Emph" else [i])
            x["c"] = content
        return None
    blocks = walk(blocks, flatten_emph)

    # headings: the first level of the page becomes ##
    levels = [h["c"][0] for h in headers_in(blocks)]
    if levels:
        shift = 2 - (page.level + 1 if page.level else min(levels))
        for h in headers_in(blocks):
            h["c"][0] = max(2, min(6, h["c"][0] + shift))

    if page.children:
        blocks.append({"t": "Header", "c": [2, ["", [], []], [S("Inhalt")]]})
        blocks.append({"t": "BulletList", "c": [[{"t": "Plain", "c": [{"t": "Link", "c": [
            ["", [], []], [S(c.title)], [relative_link(page.path, c.path), ""]]}]}] for c in page.children]})

    if notes:
        blocks.append({"t": "Header", "c": [2, ["", [], []], [S("Anmerkungen")]]})
        for i, n in enumerate(notes, 1):
            blocks.append({"t": "Para", "c": [S(str(i).translate(SUPERSCRIPT_DIGITS)), SP] + n})

    if page is d.root and d.changelog:
        blocks.append({"t": "Header", "c": [2, ["", [], []], [S("Änderungshistorie")]]})
        for body, date, sections, text in d.changelog:
            blocks.append({"t": "Para", "c": [{"t": "Strong", "c": [S(f"{body}, {date}")]}]})
            if sections.strip():
                blocks.append({"t": "Para", "c": [{"t": "Emph", "c": [S("Betrifft: " + sections)]}]})
            blocks.append({"t": "Para", "c": [S(text)]})
    return blocks


def statute_only(b):
    """Content of the paragraph without the statute marker if it consists
    entirely of Satzung text (apart from a leading number), otherwise None."""
    if b["t"] not in ("Para", "Plain"):
        return None
    content = [i for i in b["c"] if i["t"] not in ("Space", "SoftBreak")]
    if content and content[0]["t"] == "Str" and re.match(r"^\(?\w{1,4}[.)]\u00a0?$", content[0]["c"]):
        content = content[1:]
    if not content or not all(is_statute(i) for i in content):
        return None
    new = []
    for i in b["c"]:
        new.extend(i["c"][1] if is_statute(i) else [i])
    return {"t": b["t"], "c": new}


def statute_blocks(blocks):
    """Paragraphs and lists that consist only of Satzung text become a block
    quote instead of italics, like the margin bar in the PDF. Consecutive
    quotes are merged into one block. Call before walk()."""
    out = []
    for b in blocks:
        t = b["t"]
        quote = None
        if t in ("Para", "Plain"):
            n = statute_only(b)
            if n:
                quote = [{"t": "Para", "c": n["c"]}]
        elif t == "BulletList":
            items = []
            for it in b["c"]:
                n = statute_only(it[0]) if len(it) == 1 else None
                items.append([n] if n else None)
            if all(items):
                quote = [{"t": "BulletList", "c": items}]
            # mixed list: Satzung text stays italic, Collectives does not
            # render a block quote inside a list item properly
        elif t == "BlockQuote":
            quote = statute_blocks(b["c"])
        elif t == "Div":
            b = {"t": t, "c": [b["c"][0], statute_blocks(b["c"][1])]}
        if quote:
            if out and out[-1]["t"] == "BlockQuote":
                out[-1]["c"].extend(quote)
            else:
                out.append({"t": "BlockQuote", "c": quote})
            continue
        out.append(b)
    return out


def info_box(page):
    d = page.document
    if page is not d.root:
        return ""
    edition = f", Redaktionsstand {d.edition}" if d.edition else ""
    legend = ""
    if any(STATUTE in json.dumps(p.blocks) for p in all_pages(d.root)):
        legend = "\nAls Zitat oder kursiv gesetzter Text ist wörtlich aus der Satzung übernommen."
    return ("::: info\nAutomatisch aus den LaTeX-Quellen erzeugt – Änderungen hier gehen beim "
            f"nächsten Abgleich verloren. Verbindlich ist das PDF ({d.pdf}){edition}.{legend}\n\n:::\n\n")


def markdown(blocks, api):
    doc = {"pandoc-api-version": api, "meta": {}, "blocks": blocks}
    r = subprocess.run(["pandoc", "-f", "json", "-t", "gfm+tex_math_dollars-tex_math_gfm", "--wrap=none"],
                       input=json.dumps(doc), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    for line in r.stderr.splitlines():
        warn("pandoc: " + line)
    # pandoc escapes "(1)" at the start of a line as "\(1\)"; "(1)" is not a
    # list marker, "1)" is, so the escaping stays there
    return re.sub(r"\\\((\w{1,4})\\\)", r"(\1)", r.stdout)


def merge_into_lo(documents):
    """The Landesordnung forms the whole tree: its pages sit directly in the
    output directory, the Satzung and the Geschäftsordnungen appear where the
    Landesordnung includes them as Anhang or Anlage (6.2, 7.1 …)."""
    lo = next(d for d in documents if d.name == LO)
    others = {d.name: d for d in documents if d is not lo}
    root = lo.root

    children = []
    for c in root.children:
        if c.title == "Impressum":
            continue                    # the website has its own
        if c.title == "Vorwort":
            c.title = "0 Vorwort"       # so that it sorts before the chapters
            c.path = c.path.with_name("0 Vorwort.md")
        children.append(c)
    root.children = children

    included = []
    for page in list(all_pages(root)):
        for i, c in enumerate(page.children):
            if not only_appendix(c.blocks):
                continue
            d = others.get(appendices_in(c.blocks)[0])
            if not d:
                continue
            d.root.title, d.root.path = c.title, c.path
            d.root.heading, d.root.heading_document = c.heading, lo
            page.children[i] = d.root
            included.append(d)
    for d in others.values():
        if d not in included:
            warn(f"{d.name}: not included in the Landesordnung, placed at the top of the output")

    # no folder "Landesordnung des VCP Hessen": the output directory is it
    prefix = root.path.parent
    for page in all_pages(root):
        page.path = page.path.relative_to(prefix)
    return lo, included


def short_name(title):
    t = re.sub(r"^Geschäftsordnung (der|des) ", "GO ", title)
    return re.sub(r"^GO Konvents$", "GO Konvent", t)


def quick_links(lo, included):
    """Quick access to the Satzung and the Geschäftsordnungen (Satzung first)."""
    included = sorted(included, key=lambda d: not d.title.startswith("Satzung"))
    links = [f"[{short_name(d.title)}]({relative_link(lo.root.path, d.root.path)})" for d in included]
    return "**Direkt zu:** " + " · ".join(links) + "\n\n" if links else ""


def main():
    global ROOT_PAGE
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "collectives" / "Landesordnung"
    ROOT_PAGE = Path(out_dir.name)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    main_texts = main_text_documents()
    documents = [Document(name, main_file, main_texts) for name, main_file in ordnungen().items()]
    lo, included = merge_into_lo(documents)
    labels = anchors_and_labels(documents)

    for d in documents:
        for page in all_pages(d.root):
            if page.document is not d:
                continue
            blocks = convert_page(page, labels, documents, out_dir)
            target = out_dir / page.path
            target.parent.mkdir(parents=True, exist_ok=True)
            # as Nextcloud Text saves pages (no trailing newline), so that
            # merely opening a page does not create a difference
            head = info_box(page) + (quick_links(lo, included) if page is lo.root else "")
            target.write_text((head + markdown(blocks, d.api)).rstrip("\n"), encoding="utf-8")

    for p in sorted(out_dir.rglob("*.md")):
        print(f"{p.stat().st_size:8d}  {p.relative_to(out_dir)}")
    if WARNINGS:
        print(f"\n{len(WARNINGS)} warnings:")
        for w in WARNINGS:
            print("  " + w)


if __name__ == "__main__":
    main()
