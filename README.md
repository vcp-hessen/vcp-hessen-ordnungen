# Ordnungen des VCP Hessen e.V.

LaTeX-Quellen der Landesordnung, der Satzung und der Geschäftsordnungen des
VCP Hessen e.V.

## Bauen

Benötigt wird eine LaTeX-Distribution mit `latexmk`, z. B. TeX Live (Linux,
Windows), MacTeX (macOS) oder MiKTeX (Windows). Welche TeX-Live-Pakete
gebraucht werden, steht in `tools/texlive-pakete.txt`. latexmk und latexdiff
sind Perl-Programme: TeX Live bringt Perl mit, bei MiKTeX muss es separat
installiert werden (z. B. Strawberry Perl). Für die markierten Fassungen wird
außerdem Python 3 gebraucht; sie werden mit LuaLaTeX gebaut, damit auch
markierter Text getrennt werden kann.

Gebaut wird im Wurzelverzeichnis des Repositorys, die Einstellungen stehen in
`.latexmkrc`:

```sh
latexmk                                   # alle Ordnungen bauen
latexmk satzung/Satzung_VCP-Hessen.tex    # nur ein Dokument bauen
latexmk -c                                # Zwischendateien löschen
latexmk -C                                # Zwischendateien und PDFs löschen
python3 tools/latexdiff.py lv-2025        # markierte Fassungen gegenüber einem Stand
```

Die PDFs landen im Wurzelverzeichnis und heißen wie ihr Hauptdokument, die
Zwischendateien liegen in `.build/`. Beide werden nicht versioniert.

Einzelne Dokumente lassen sich auch direkt bauen, z. B. aus dem Editor heraus:
aus dem Wurzelverzeichnis oder aus dem Ordner des Hauptdokuments.

## Export für Nextcloud Collectives

`tools/collectives/` erzeugt aus den LaTeX-Quellen Markdown-Seiten für die
Seite „Landesordnung“ in der Collectives-Sammlung „Wissen“. Die Landesordnung
bildet den Seitenbaum, Satzung und Geschäftsordnungen stehen darin dort,
wo die Landesordnung sie als Anhang oder Anlage einbindet. Gebraucht werden `pandoc` und ein vorheriger
`latexmk`-Lauf, weil die Gliederungsnummern aus `.build/*.aux` kommen.

```sh
latexmk
python3 tools/collectives/export.py           # nach collectives/Landesordnung
python3 tools/collectives/check_links.py      # Links so prüfen, wie Collectives sie auflöst
python3 tools/collectives/compare.py ALT NEU  # inhaltlich vergleichen
```

Der Zielordner muss so heißen wie die Collectives-Seite, sonst stimmen die
Links der obersten Seite nicht. Die Seiten werden beim nächsten Export
überschrieben: In Collectives selbst wird nichts bearbeitet. Vor dem Kopieren
in den Nextcloud-Ordner mit `compare.py` prüfen, ob dort seit dem letzten
Export jemand etwas geändert hat. Nextcloud Text formatiert Seiten beim
Öffnen im Bearbeitungsmodus um, deshalb steht die Sammlung auf „Vorschau“.

## Stände und Releases

Jeder beschlossene Stand bekommt einen annotierten Tag nach dem Schema
`gremium-jjjj`, z. B. `lv-2025`. Tagt ein Gremium mehrmals im Jahr, kommt der
Monat dazu (`lafue-2025.11`), bei mehreren Ständen im selben Monat eine
laufende Nummer (`lafue-2025.11.02`):

```sh
git tag -a lv-2025 -m "Beschlüsse der Landesversammlung vom 15.03.2025"
git push origin lv-2025
```

Beim Push eines solchen Tags baut GitHub Actions alle Ordnungen und legt
einen Release mit den PDFs an. Dazu kommen markierte Fassungen
(`…_Aenderungen_seit_<vorheriger Tag>.pdf`) für alle Ordnungen, deren Text
sich seit dem vorherigen Tag geändert hat. Der Release-Text besteht aus der
Tag-Nachricht und den seitdem neuen Einträgen der Änderungshistorien.

Zum Testen lässt sich der Workflow auch von Hand starten (Actions → Release →
Run workflow). Dann wird nur gebaut, die PDFs hängen als Download am Lauf,
ein Release entsteht nicht.

**Vor dem Tag** gehört alles, was den Stand beschreibt, in die Quellen:
Einträge in den Änderungshistorien und der Stand in Titel und Fußzeile
(`\redaktionsstand`, `\lvstand`, `\date` im jeweiligen Hauptdokument). Der
Build trägt bewusst nichts automatisch ein, damit dieselben Quellen immer
dasselbe PDF ergeben.

## Aufbau

```
vcp-hessen.sty              gemeinsames Layout (Titelseite, Kopfzeilen, Farben)
bilder/                     gemeinsame Abbildungen (Logo)
.latexmkrc                  Build-Einstellungen und Liste der Hauptdokumente
landesordnung/
  Landesordnung.tex         Hauptdokument
  1_praeambel.tex
  3_arbeitsordnung/
    kapitel.tex             Überschrift, Einleitung, Reihenfolge der Teile
    4_schulung/3_kurse/1_grundkurs.tex → Abschnitt 3.4.3.1
    …
  bilder/
satzung/
  Satzung_VCP-Hessen.tex    Hauptdokument
  text.tex                  Satzungstext
geschaeftsordnungen/
  landesversammlung/        je Hauptdokument + text.tex
  landesfuehrungsrunde/
  lv-erwachsene/
tools/                      Skripte für markierte Fassungen und Release-Texte
  collectives/              Export als Markdown für Nextcloud Collectives
.github/workflows/          automatischer Release beim Push eines Tags
```

Die Landesordnung bindet Satzung und Geschäftsordnungen als Anlagen ein. Diese
Texte gibt es nur einmal.

## Konventionen

- **Gliederungsnummern als Präfix:** Dateien und Ordner der Landesordnung
  tragen die Nummer ihres Abschnitts, der Pfad ergibt die volle Nummer. Wird
  ein Abschnitt eingefügt oder gestrichen, werden die nachfolgenden Dateien
  im selben Commit umbenannt.
- **Pfade** in `\input` und `\includegraphics` sind immer relativ zum
  Wurzelverzeichnis, z. B. `\input{satzung/text}`.
- **Zeichenkodierung** ist UTF-8.
- **Aus der Satzung übernommener Text** wird in der Landesordnung mit
  `\satzungstext{…}` markiert. Solche Stellen können nur durch eine
  Satzungsänderung geändert werden.
- **Änderungen markieren:** Für Antragsfassungen stehen `\added{…}`,
  `\deleted{…}` und `\hint{…}` zur Verfügung.
- **Änderungshistorie:** Jede Ordnung hat eine `aenderungen.tex`, die am
  Ende ihres PDFs erscheint. Je Beschluss ein Eintrag, neueste oben:
  `\aenderung{LV 2025}{15.03.2025}{3.4.3, 6.3}{Beschreibung}`.
  Ändert sich eine Satzung oder Geschäftsordnung, steht die Änderung in
  deren eigener Historie; die Landesordnung vermerkt nur die Übernahme:
  `\uebernahme{LV 2025}{15.03.2025}{Anlage 7.3}{Geschäftsordnung des Konvents}`.
- **Gebaute PDFs werden nicht eingecheckt.**

## Historie

Der Branch `archive/pdf-history` enthält die ursprüngliche Historie
einschließlich der damals eingecheckten PDFs (Stand LV 2019 bis 2022).
