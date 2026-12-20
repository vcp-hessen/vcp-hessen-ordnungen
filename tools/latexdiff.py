#!/usr/bin/env python3
"""Markierte Fassungen der Ordnungen gegenüber einem älteren Stand erzeugen.

    tools/latexdiff.py ALT [NEU]

ALT und NEU sind Git-Revisionen (meist Tags). Ohne NEU wird das
Arbeitsverzeichnis verglichen. Für jede Ordnung, deren Text sich geändert
hat, entsteht im Wurzelverzeichnis <Name>_Aenderungen_seit_<ALT>.pdf.
Gestrichener Text erscheint rot durchgestrichen, neuer Text blau
unterstrichen, geänderte Stellen mit Randbalken. Gebaut wird mit LuaLaTeX
(lua-ul), weil nur so auch markierter Text getrennt werden kann.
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
    # Fußnoten-Rückverweise (\textsuperscript{\ref{…}}) brechen innerhalb
    # der Unterstreichung; sie werden außerhalb der Markierung gesetzt
    "--exclude-safecmd=textsuperscript,ref,pageref",
    # Umgebungen, die als Block verglichen werden, siehe BLOCKUMGEBUNGEN
]

# Umgebungen, die latexdiff als Ganzes vergleicht: Eine geänderte Umgebung
# erscheint in neuer Fassung mit Randbalken (Listen mit \item[…], Tabellen)
BLOCKUMGEBUNGEN = "picture|DIFnomarkup|description|longtable|tabular"

# Randbalken an jeder Änderung, damit auch Blöcke (Tabellen, Listen) als
# geändert erkennbar sind. Auf Querseiten (landscape) zeichnet changebar den
# Balken quer durch den Text; dort gibt es keinen Balken, ein offener Balken
# endet davor und läuft danach weiter.
RANDBALKEN = r"""\RequirePackage{etoolbox}
\newif\ifDIFoffen \newif\ifDIFquer
\newcommand{\DIFbalkenan}{\ifDIFoffen\else\global\DIFoffentrue\ifDIFquer\else\cbstart\fi\fi}
\newcommand{\DIFbalkenaus}{\ifDIFoffen\global\DIFoffenfalse\ifDIFquer\else\cbend\fi\fi}
\DeclareRobustCommand{\DIFaddbegin}{\DIFbalkenan}
\DeclareRobustCommand{\DIFaddend}{\DIFbalkenaus}
\DeclareRobustCommand{\DIFdelbegin}{\DIFbalkenan}
\DeclareRobustCommand{\DIFdelend}{\DIFbalkenaus}
\AtBeginEnvironment{landscape}{\ifDIFoffen\cbend\fi\global\DIFquertrue}
\AtEndEnvironment{landscape}{\global\DIFquerfalse}
\AfterEndEnvironment{landscape}{\ifDIFoffen\cbstart\fi}
"""

# Sind die ersten Punkte einer Liste gelöscht, kommentiert latexdiff ihre
# \item aus; die Liste beginnt dann mit Text oder ist leer, und LaTeX bricht
# ab. Solche Listen beginnen hier mit einem unsichtbaren Punkt.
LISTENANFANG = re.compile(r"\\begin\{(?:itemize|enumerate)\}(?:\[[^\]]*\])?")
UEBERSPRINGEN = re.compile(
    r"(?:\s+|%[^\n]*\n|\\DIF(?:add|del)(?:begin|end)(?:FL)?\b)")


# In Überschriften keine Randbalken: Sie brechen dort mit neueren
# changebar-Versionen ab (Überschriften wandern in Kopfzeile,
# Inhaltsverzeichnis und Lesezeichen). Markiert wird mit eigenen Befehlen
# (DIFaddH, DIFdelH), die auch in Lesezeichen funktionieren.
UEBERSCHRIFT = re.compile(r"\\(?:(?:sub)*section|(?:sub)*paragraph|subsubparagraph)\*?(?=\s*[\[{])")
BALKENMARKE = re.compile(r"\\DIF(?:add|del)(?:begin|end)(?:FL)?\b ?")


def ueberschriften_vereinfachen(diff):
    start = diff.find("\\begin{document}")
    teile, pos = [diff[:start]], start
    for m in UEBERSCHRIFT.finditer(diff, start):
        if m.start() < pos:
            continue
        zeile = diff[diff.rfind("\n", 0, m.start()) + 1:m.start()]
        if "%" in zeile:
            continue
        i, tiefe, ende = m.end(), 0, None
        # optionales [..] und alle direkt folgenden {..} gehören dazu
        while i < len(diff):
            c = diff[i]
            if c in "[{":
                tiefe += 1
            elif c in "]}":
                tiefe -= 1
                if tiefe < 0:
                    break
                if tiefe == 0 and diff[i + 1:i + 2] not in ("[", "{"):
                    ende = i + 1
                    break
            elif tiefe == 0 and not c.isspace():
                break
            i += 1
        if ende is None:
            continue
        kopf = BALKENMARKE.sub("", diff[m.start():ende])
        kopf = re.sub(r"\\DIF(add|del)(FL)?\{", r"\\DIF\1H{", kopf)
        teile.append(diff[pos:m.start()])
        teile.append(kopf)
        pos = ende
    teile.append(diff[pos:])
    return "".join(teile)


def listenanfang_reparieren(diff):
    teile, pos = [], 0
    for m in LISTENANFANG.finditer(diff):
        zeile = diff[diff.rfind("\n", 0, m.start()) + 1:m.start()]
        if "%" in zeile:  # auskommentierte (gelöschte) Liste
            continue
        i = m.end()
        while (n := UEBERSPRINGEN.match(diff, i)):
            i = n.end()
        if not diff.startswith("\\item", i):
            teile.append(diff[pos:m.end()] + "\\item[]")
            pos = m.end()
    teile.append(diff[pos:])
    return "".join(teile)


# Gelöschte Listenpunkte kommentiert latexdiff samt \item aus; ihr Text
# liefe sonst ohne Trennung zusammen. Jeder beginnt hier eine neue Zeile
# mit rotem Aufzählungszeichen – sofern sein Text gestrichen sichtbar ist
# (nicht in einem ganz auskommentierten Block wie einer description).
GELOESCHTES_ITEM = re.compile(r"%DIFDELCMD <.*\\item\b")


def geloeschte_listenpunkte(diff):
    start = diff.index("\\begin{document}")
    zeilen = diff[start:].split("\n")
    aus = []
    for i, z in enumerate(zeilen):
        aus.append(z)
        if not GELOESCHTES_ITEM.search(z):
            continue
        # sichtbarer gestrichener Text vor dem nächsten Listenpunkt?
        for folge in zeilen[i + 1:i + 8]:
            if GELOESCHTES_ITEM.search(folge):
                break
            if "\\DIFdel{" in folge.split("%", 1)[0]:
                aus.append("\\DIFdelitem%")
                break
    return diff[:start] + "\n".join(aus)


# Folgt neuer Text direkt auf gestrichenen, fehlt latexdiff mitunter das
# Leerzeichen dazwischen
OHNE_ABSTAND = re.compile(
    r"(\\DIFdel\{[^{}]*[^\s{}~])\}\\DIFdelend \\DIFaddbegin \\DIFadd\{")


def abstand_alt_neu(diff):
    return OHNE_ABSTAND.sub(r"\1}\\DIFdelend\\ \\DIFaddbegin \\DIFadd{", diff)


# Tabellen vergleicht latexdiff nur als Ganzes (BLOCKUMGEBUNGEN). Über einer
# geänderten Tabelle steht deshalb ein Hinweis, ebenso an gestrichenen.
HINWEIS_GEAENDERT = ("\\DIFtabelle{blue}{Tabelle geändert: hier in der neuen Fassung, "
                     "Änderungen innerhalb der Tabelle sind nicht einzeln markiert.}")
HINWEIS_NEU = "\\DIFtabelle{blue}{Tabelle neu eingefügt.}"
HINWEIS_GESTRICHEN = "\\DIFtabelle{red}{An dieser Stelle wurde eine Tabelle gestrichen.}"
TABELLE = r"(?:longtable|tabular\*?|tabularx)"
DEL_ANFANG = re.compile(r"%DIFDELCMD <.*\\begin\{" + TABELLE + r"\}")
DEL_ENDE = re.compile(r"%DIFDELCMD <.*\\end\{" + TABELLE + r"\}")
ADD_ANFANG = re.compile(r"^[^%]*\\DIFaddbegin(?:FL)?\s*\\begin\{" + TABELLE + r"\}")
MARKEN = re.compile(r"\\DIF(?:add|del)(?:begin|end)(?:FL)?")


def tabellen_hinweise(diff):
    start = diff.index("\\begin{document}")
    zeilen = diff[start:].split("\n")
    einfuegen = {}  # Zeile -> Hinweis davor
    # offen: Anfang einer gestrichenen Tabelle, für die noch kein Ersatz kam
    tiefe, del_start, offen = 0, None, None
    for i, z in enumerate(zeilen):
        if DEL_ANFANG.search(z):
            if tiefe == 0:
                del_start = i
            tiefe += 1
            continue
        if DEL_ENDE.search(z):
            tiefe = max(tiefe - 1, 0)
            if tiefe == 0:
                offen = del_start
            continue
        if tiefe:
            continue
        if ADD_ANFANG.search(z):
            einfuegen[i] = HINWEIS_GEAENDERT if offen is not None else HINWEIS_NEU
            offen = None
            continue
        if offen is not None and MARKEN.sub("", z.split("%", 1)[0]).strip():
            einfuegen[offen] = HINWEIS_GESTRICHEN
            offen = None
    aus = []
    for i, z in enumerate(zeilen):
        if i in einfuegen:
            aus.append(einfuegen[i])
        aus.append(z)
    return diff[:start] + "\n".join(aus)


# Optionen (Ausgabe- und Zwischenverzeichnis usw.) kommen aus der .latexmkrc
LATEXMK = ["latexmk", "-lualatex"]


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


# Darstellung der Änderungen. latexdiff unterstreicht neuen Text wellig mit
# ulem; ulem und soul können im markierten Text nicht sauber trennen, Zeilen
# laufen in den Rand oder Linien verrutschen. lua-ul (LuaLaTeX) trennt
# normal. Die Unterstreichung liegt fest unter der Grundlinie, weil Roboto
# sie sehr tief ansetzt.
ULEM_MARKUP = (
    "\\providecommand{\\DIFadd}[1]{{\\protect\\color{blue}\\uwave{#1}}} %DIF PREAMBLE\n"
    "\\providecommand{\\DIFdel}[1]{{\\protect\\color{red}\\sout{#1}}} %DIF PREAMBLE\n"
)
MARKUP = r"""\RequirePackage{luacolor}
\RequirePackage{lua-ul}
\newunderlinetype\beginDIFunterstrich{\leaders\vrule height -0.12em depth 0.18em}
\providecommand{\DIFadd}[1]{{\protect\color{blue}\beginDIFunterstrich#1}}
\providecommand{\DIFdel}[1]{{\protect\color{red}\strikeThrough{#1}}}
\setlength{\emergencystretch}{2em}
% Überschriften (siehe ueberschriften_vereinfachen); in PDF-Lesezeichen nur
% der neue Wortlaut
\DeclareRobustCommand{\DIFaddH}[1]{\texorpdfstring{{\color{blue}\beginDIFunterstrich#1}}{#1}}
\DeclareRobustCommand{\DIFdelH}[1]{\texorpdfstring{{\color{red}\strikeThrough{#1}}\ }{}}
\providecommand{\DIFdelitem}{\par{\color{red}\labelitemi}\ }
\newcommand{\DIFtabelle}[2]{\par\noindent{\small\bfseries\color{#1}#2}\par\nopagebreak[4]}
"""


def bauen(name, alt, job, bloecke):
    diff = subprocess.run(
        [*LATEXDIFF, f"--config=PICTUREENV=(?:{bloecke})[\\w\\d*@]*",
         str(BUILD / f"{name}.alt.tex"), str(BUILD / f"{name}.neu.tex")],
        check=True, capture_output=True, text=True, encoding="utf-8").stdout
    diff = geloeschte_listenpunkte(diff)
    diff = listenanfang_reparieren(diff)
    diff = abstand_alt_neu(diff)
    diff = ueberschriften_vereinfachen(diff)
    if ULEM_MARKUP not in diff:
        raise SystemExit("latexdiff-Präambel unerwartet: DIFadd/DIFdel nicht gefunden")
    diff = diff.replace(ULEM_MARKUP, MARKUP, 1)
    diff = tabellen_hinweise(diff)
    diff = diff.replace("\\begin{document}",
                        titelzusatz(alt) + RANDBALKEN + "\\begin{document}", 1)
    # changebar braucht \pdfsavepos, das LuaTeX nur so bereitstellt
    diff = "\\RequirePackage{luatex85}\n" + diff
    tex = BUILD / f"{job}.tex"
    tex.write_text(diff, encoding="utf-8")
    r = subprocess.run([*LATEXMK, "-g", str(tex.relative_to(ROOT))],
                       cwd=ROOT, capture_output=True, text=True, errors="replace")
    # latexmk erkennt den Wiederholungsbedarf von changebar nicht immer
    log = ROOT / ".build" / f"{job}.log"
    for _ in range(2):
        if r.returncode != 0 or not log.exists() or \
                "Rerun to get the bars right" not in log.read_text(errors="replace"):
            break
        r = subprocess.run([*LATEXMK, "-g", str(tex.relative_to(ROOT))],
                           cwd=ROOT, capture_output=True, text=True, errors="replace")
    return r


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
        job = f"{name}_Aenderungen_seit_{safe(alt)}"
        r = bauen(name, alt, job, BLOCKUMGEBUNGEN)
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
