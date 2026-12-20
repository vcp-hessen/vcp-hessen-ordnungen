#!/usr/bin/env python3
"""Release-Text für einen Tag erzeugen (Markdown auf stdout).

    tools/release_notes.py TAG [VORHERIGER_TAG]

Der Text besteht aus der Nachricht des (annotierten) Tags und den Einträgen
der Änderungshistorien, die seit dem vorherigen Tag neu hinzugekommen sind.
Querverweise (\\ref) werden über die .aux-Dateien in .build/ aufgelöst,
deshalb vorher `latexmk` ausführen.
"""

import re
import sys
from pathlib import Path

from ordnungen import ROOT, doctitle, git, ordnungen, previous_release_tag, show


def balanced(text, pos):
    """Inhalt der Klammergruppe, die bei text[pos] == '{' beginnt, und Endposition."""
    assert text[pos] == "{"
    depth = 0
    for i in range(pos, len(text)):
        c = text[i]
        if c == "\\":
            continue
        if c == "{" and text[i - 1] != "\\":
            depth += 1
        elif c == "}" and text[i - 1] != "\\":
            depth -= 1
            if depth == 0:
                return text[pos + 1 : i], i + 1
    raise ValueError("Klammer nicht geschlossen")


def eintraege(text):
    """Alle \\aenderung/\\uebernahme-Einträge als (Befehl, [4 Argumente])."""
    if text is None:
        return []
    code = "".join(re.sub(r"(?<!\\)%.*", "", l) + "\n" for l in text.splitlines())
    out = []
    for m in re.finditer(r"\\(aenderung|uebernahme)\s*(?=\{)", code):
        pos, args = m.end(), []
        for _ in range(4):
            while code[pos].isspace():
                pos += 1
            arg, pos = balanced(code, pos)
            args.append(arg)
        out.append((m.group(1), args))
    return out


def norm(e):
    cmd, args = e
    return cmd, tuple(re.sub(r"\s+", " ", a).strip() for a in args)


def labels():
    result = {}
    for aux in (ROOT / ".build").glob("*.aux"):
        for lab, num in re.findall(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}",
                                   aux.read_text(encoding="utf-8", errors="replace")):
            result.setdefault(lab, num)
    return result


def markdown(tex, refs):
    s = tex
    s = re.sub(r"\\(?:lo)?(?:page)?ref\{([^}]+)\}", lambda m: refs.get(m.group(1), m.group(1)), s)
    s = re.sub(r"\\begin\{(?:itemize|enumerate)\}(\[[^\]]*\])?", "\n", s)
    s = re.sub(r"\\end\{(?:itemize|enumerate)\}", "\n", s)
    s = re.sub(r"\\item\s*", "\n- ", s)
    for cmd, mark in (("textbf", "**"), ("textit", "*"), ("emph", "*")):
        s = re.sub(r"\\%s\{([^{}]*)\}" % cmd, lambda m: f"{mark}{m.group(1)}{mark}", s)
    s = s.replace("~", " ").replace("---", "—").replace("--", "–")
    s = s.replace("\\\\", "\n").replace("\\,", " ").replace("\\ ", " ")
    s = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", "", s)  # übrige Befehle weglassen
    s = s.replace("{", "").replace("}", "")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in s.splitlines()]
    out, para = [], []
    for l in lines:
        if l.startswith("- "):
            if para:
                out.append(" ".join(para)); para = []
            out.append(l)
        elif l:
            para.append(l)
        elif para:
            out.append(" ".join(para)); para = []
    if para:
        out.append(" ".join(para))
    return out


def eintrag_md(e, refs):
    cmd, (gremium, datum, betrifft, text) = e
    gremium, datum = (" ".join(markdown(x, refs)) for x in (gremium, datum))
    kopf = f"- **{gremium}**, {datum}"
    if betrifft.strip():
        kopf += f" – *Betrifft: {' '.join(markdown(betrifft, refs))}*"
    if cmd == "uebernahme":
        body = [f"Geänderte {text.strip()} übernommen (Änderungen siehe dort)."]
    else:
        body = markdown(text, refs)
    # Backslash am Zeilenende = fester Zeilenumbruch in Markdown
    lines = [kopf + "\\"]
    for i, b in enumerate(body):
        nachfolger_ist_text = i + 1 < len(body) and not body[i + 1].startswith("- ")
        umbruch = "\\" if not b.startswith("- ") and nachfolger_ist_text else ""
        lines.append("  " + b + umbruch)
    return "\n".join(lines)


def main(tag, prev=None):
    if prev is None:
        prev = previous_release_tag(tag)
    refs = labels()
    teile = []

    if git("cat-file", "-t", tag).strip() == "tag":
        msg = git("tag", "-l", "--format=%(contents)", tag).strip()
        msg = re.split(r"\n-----BEGIN (PGP|SSH) SIGNATURE-----", msg)[0].strip()
        if msg:
            teile.append(msg)

    abschnitte = []
    for name, src in ordnungen().items():
        datei = str(Path(src).parent / "aenderungen.tex")
        alt = {norm(e) for e in eintraege(show(prev, datei))} if prev else set()
        neu = [e for e in eintraege(show(tag, datei)) if norm(e) not in alt]
        if neu:
            abschnitte.append(f"### {doctitle(src, tag)}\n\n"
                              + "\n".join(eintrag_md(e, refs) for e in neu))
    seit = f" seit {prev}" if prev else ""
    teile.append(f"## Änderungen{seit}\n\n" + ("\n\n".join(abschnitte) if abschnitte
                 else "Keine neuen Einträge in den Änderungshistorien."))

    dateien = ["## Dateien", "",
               "- **Fassungen:** die Ordnungen in der Fassung dieses Stands"]
    if prev:
        dateien.append(f"- **`…_Aenderungen_seit_…`:** markierte Fassungen gegenüber "
                       f"{prev} – gestrichener Text rot, neuer Text blau, geänderte Stellen mit Randbalken; "
                       "geänderte Tabellen sind als Ganzes gekennzeichnet. Nur für "
                       "Ordnungen, deren Text sich geändert hat.")
    teile.append("\n".join(dateien))
    print("\n\n".join(teile))


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
