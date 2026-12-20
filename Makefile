# Erzeugt alle Ordnungen als PDF im Wurzelverzeichnis.
# Zwischendateien (aux, log, toc, …) landen in $(BUILD).
#
#   make                      alle Ordnungen bauen
#   make Landesordnung.pdf    nur ein Dokument bauen
#   make diff FROM=lv-2025    markierte Fassungen gegenüber einem Tag
#   make clean                Zwischendateien löschen
#   make distclean            Zwischendateien und PDFs löschen
#
# latexmk erkennt selbst, ob sich Quellen geändert haben, und baut nur
# dann neu. Deshalb wird es für jedes PDF immer aufgerufen.

BUILD   := .build
LATEXMK := latexmk -pdf -interaction=nonstopmode -halt-on-error -file-line-error \
           -auxdir=$(BUILD) -outdir=.

# PDF-Name ohne .pdf  →  Hauptdokument
src_Landesordnung                          := landesordnung/landesordnung.tex
src_Satzung_VCP-Hessen                     := satzung/satzung.tex
src_Geschaeftsordnung_Landesversammlung    := geschaeftsordnungen/landesversammlung/landesversammlung.tex
src_Geschaeftsordnung_Landesfuehrungsrunde := geschaeftsordnungen/landesfuehrungsrunde/landesfuehrungsrunde.tex
src_Geschaeftsordnung_Konvent              := geschaeftsordnungen/konvent/konvent.tex
src_Geschaeftsordnung_LV_Erwachsene        := geschaeftsordnungen/lv-erwachsene/lv-erwachsene.tex

DOCS := Landesordnung Satzung_VCP-Hessen \
        Geschaeftsordnung_Landesversammlung Geschaeftsordnung_Landesfuehrungsrunde \
        Geschaeftsordnung_Konvent Geschaeftsordnung_LV_Erwachsene
PDFS := $(addsuffix .pdf,$(DOCS))

.PHONY: all diff clean distclean $(PDFS)

all: $(PDFS)

$(PDFS): %.pdf:
	$(LATEXMK) -jobname=$* $(src_$*)

# Diese Einzeldokumente übernehmen Abschnittsnummern aus der Landesordnung
# (\verweiseAufLandesordnung), deshalb wird die Landesordnung zuerst gebaut.
Geschaeftsordnung_Landesversammlung.pdf Geschaeftsordnung_Konvent.pdf: Landesordnung.pdf

diff:
ifndef FROM
	$(error Aufruf: make diff FROM=<tag>)
endif
	python3 tools/latexdiff.py $(FROM)

clean:
	rm -rf $(BUILD)

distclean: clean
	rm -f $(PDFS) *_Aenderungen_seit_*.pdf
