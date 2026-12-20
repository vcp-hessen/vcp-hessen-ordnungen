#!/usr/bin/env python3
"""Markierte Fassungen der Ordnungen gegenüber einem älteren Stand erzeugen.

    tools/latexdiff.py ALT [NEU]

ALT und NEU sind Git-Revisionen (meist Tags). Ohne NEU wird das
Arbeitsverzeichnis verglichen. Für jede Ordnung, deren Text sich geändert
hat, entsteht im Wurzelverzeichnis <Name>_Aenderungen_seit_<ALT>.pdf.
Gestrichener Text erscheint rot durchgestrichen, neuer Text blau.
"""

import re
import subprocess
import sys

from ordnungen import ROOT, flatten, ordnungen

BUILD = ROOT / ".build" / "diff"

LATEXDIFF = [
    "latexdiff",
    "--encoding=utf8",
    "--type=UNDERLINE",
    "--graphics-markup=new-only",
    # Befehle, deren letztes Argument Fließtext ist, der fein markiert wird
    "--append-textcmd=satzungstext,hint",
]

LATEXMK = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error",
           "-file-line-error", "-auxdir=.build", "-outdir=."]


def safe(rev):
    return re.sub(r"[^A-Za-z0-9-]", "-", rev)


def titelzusatz(alt):
    # Auf der Titelseite unter dem Titel vermerken, wogegen verglichen wird
    return (
        "\\makeatletter\\let\\vcp@cover\\covertitle\n"
        "\\renewcommand{\\covertitle}{\\vcp@cover\\\\[3ex]"
        f"{{\\LARGE Änderungen gegenüber {alt}}}}}\n"
        "\\makeatother\n"
    )


def main(alt, neu=None):
    BUILD.mkdir(parents=True, exist_ok=True)
    erzeugt = []
    for name, src in ordnungen().items():
        old = flatten(src, alt)
        new = flatten(src, neu)
        if old is None:
            print(f"{name}: in {alt} nicht vorhanden, übersprungen")
            continue
        if old == new:
            print(f"{name}: unverändert")
            continue
        (BUILD / f"{name}.alt.tex").write_text(old, encoding="utf-8")
        (BUILD / f"{name}.neu.tex").write_text(new, encoding="utf-8")
        diff = subprocess.run(
            [*LATEXDIFF, str(BUILD / f"{name}.alt.tex"), str(BUILD / f"{name}.neu.tex")],
            check=True, capture_output=True, text=True, encoding="utf-8").stdout
        diff = diff.replace("\\begin{document}", titelzusatz(alt) + "\\begin{document}", 1)
        job = f"{name}_Aenderungen_seit_{safe(alt)}"
        tex = BUILD / f"{job}.tex"
        tex.write_text(diff, encoding="utf-8")
        r = subprocess.run([*LATEXMK, f"-jobname={job}", str(tex.relative_to(ROOT))],
                           cwd=ROOT, capture_output=True, text=True, errors="replace")
        if r.returncode != 0:
            print(r.stdout[-3000:], file=sys.stderr)
            raise SystemExit(f"{name}: Bauen der markierten Fassung fehlgeschlagen")
        print(f"{name}: {job}.pdf")
        erzeugt.append(f"{job}.pdf")
    return erzeugt


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
