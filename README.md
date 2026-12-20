# Ordnungen des VCP Hessen e.V.

LaTeX-Quellen der Landesordnung, der Satzung und der Geschäftsordnungen des
VCP Hessen e.V.

## Bauen

Benötigt wird eine LaTeX-Distribution mit `latexmk`, z. B. TeX Live oder
MacTeX, inklusive des Schriftpakets `roboto`.

```sh
make                      # alle Ordnungen bauen
make Landesordnung.pdf    # nur ein Dokument bauen
make clean                # Zwischendateien löschen
make distclean            # Zwischendateien und PDFs löschen
```

Die PDFs landen im Wurzelverzeichnis, die Zwischendateien in `.build/`. Beide
werden nicht versioniert.

Einzelne Dokumente lassen sich auch direkt bauen, z. B. aus dem Editor heraus:
aus dem Wurzelverzeichnis oder aus dem Ordner des Hauptdokuments.

## Aufbau

```
vcp-hessen.sty              gemeinsames Layout (Titelseite, Kopfzeilen, Farben)
bilder/                     gemeinsame Abbildungen (Logo)
landesordnung/
  landesordnung.tex         Hauptdokument
  1_praeambel.tex
  3_arbeitsordnung/
    kapitel.tex             Überschrift, Einleitung, Reihenfolge der Teile
    4_schulung/3_kurse/1_a-kurs.tex   → Abschnitt 3.4.3.1
    …
  bilder/
satzung/
  satzung.tex               Hauptdokument
  text.tex                  Satzungstext
geschaeftsordnungen/
  landesversammlung/        je Hauptdokument + text.tex
  landesfuehrungsrunde/
  konvent/
  lv-erwachsene/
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
