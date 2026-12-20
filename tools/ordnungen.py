"""Gemeinsame Hilfsfunktionen für die Build- und Release-Skripte.

Die Liste der Ordnungen steht nur in der .latexmkrc (@default_files) und wird
hier von dort gelesen. Der PDF-Name ist der Dateiname des Hauptdokuments.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Tags für beschlossene Stände: gremium-jjjj, gremium-jjjj.mm oder gremium-jjjj.mm.vv
TAG_RE = re.compile(r"^[a-z][a-z0-9-]*-\d{4}(\.\d{2}(\.\d{2})?)?$")


def ordnungen():
    """PDF-Name ohne .pdf -> Pfad des Hauptdokuments, in Bau-Reihenfolge."""
    text = (ROOT / ".latexmkrc").read_text(encoding="utf-8")
    text = "\n".join(l.split("#", 1)[0] for l in text.splitlines())
    m = re.search(r"@default_files\s*=\s*\((.*?)\)\s*;", text, re.S)
    if not m:
        raise RuntimeError("@default_files nicht in .latexmkrc gefunden")
    pfade = re.findall(r"""['"]([^'"]+)['"]""", m.group(1))
    return {Path(p).stem: p for p in pfade}


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


def show(rev, path):
    """Inhalt einer Datei in einem Commit oder None, falls es sie dort nicht gibt."""
    try:
        return git("show", f"{rev}:{path}")
    except subprocess.CalledProcessError:
        return None


def read(rev, path):
    """Datei aus dem Arbeitsverzeichnis (rev=None) oder aus einem Commit."""
    if rev is None:
        p = ROOT / path
        return p.read_text(encoding="utf-8") if p.exists() else None
    return show(rev, path)


def strip_comment(line):
    """Teil der Zeile vor dem ersten nicht maskierten %."""
    m = re.search(r"(?<!\\)%", line)
    return line if m is None else line[: m.start()]


_INPUT_RE = re.compile(r"\\input\{([^}]+)\}")


def flatten(path, rev=None, _depth=0):
    """Hauptdokument mit allen \\input-Dateien zu einem Text zusammensetzen.

    Pfade in \\input sind relativ zum Wurzelverzeichnis (siehe README).
    Auskommentierte \\input werden nicht aufgelöst.
    """
    if _depth > 20:
        raise RuntimeError(f"\\input zu tief verschachtelt bei {path}")
    text = read(rev, path)
    if text is None:
        return None
    out = []
    for line in text.splitlines(keepends=True):
        code = strip_comment(line)
        if "\\input{" not in code:
            out.append(line)
            continue
        pos = 0
        for m in _INPUT_RE.finditer(code):
            target = m.group(1)
            if not target.endswith(".tex"):
                target += ".tex"
            sub = flatten(target, rev, _depth + 1)
            if sub is None:
                raise FileNotFoundError(f"{target} (eingebunden in {path})")
            out.append(line[pos : m.start()])
            out.append(sub if sub.endswith("\n") else sub + "\n")
            pos = m.end()
        out.append(line[pos:])
    return "".join(out)


def doctitle(main_path, rev=None):
    text = read(rev, main_path) or ""
    m = re.search(r"\\newcommand\{\\doctitle\}\{([^}]*)\}", text)
    return m.group(1) if m else Path(main_path).stem


def previous_release_tag(rev):
    """Letzter Release-Tag vor rev (rev selbst ausgenommen), sonst None."""
    if subprocess.run(["git", "rev-parse", "--verify", "--quiet",
                       f"{rev}^"], cwd=ROOT, capture_output=True).returncode:
        return None  # erster Commit, kein Vorgänger
    tags = git("tag", "--merged", f"{rev}^", "--sort=-creatordate").split()
    tags = [t for t in tags if TAG_RE.match(t)]
    if not tags:
        return None
    # Den jüngsten nach Commit-Reihenfolge wählen, nicht nach Erstelldatum
    return git("describe", "--tags", "--abbrev=0",
               *[f"--match={t}" for t in tags], f"{rev}^").strip()


if __name__ == "__main__":
    # tools/ordnungen.py vorheriger-tag TAG  → gibt den vorherigen Release-Tag aus
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "vorheriger-tag":
        print(previous_release_tag(sys.argv[2]) or "")
    else:
        raise SystemExit("Aufruf: tools/ordnungen.py vorheriger-tag TAG")
