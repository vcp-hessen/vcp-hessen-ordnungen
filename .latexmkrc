# Konfiguration für latexmk – baut alle Ordnungen:
#
#   latexmk                                   alle Ordnungen bauen
#   latexmk satzung/Satzung_VCP-Hessen.tex    nur ein Dokument bauen
#   latexmk -c                                Zwischendateien löschen
#   latexmk -C                                Zwischendateien und PDFs löschen
#
# Die PDFs landen im Wurzelverzeichnis und heißen wie ihr Hauptdokument,
# Zwischendateien (aux, log, toc, …) landen in .build/.

# Hauptdokumente in Bau-Reihenfolge. Die Landesordnung kommt zuerst, weil
# einzelne Geschäftsordnungen Abschnittsnummern aus ihr übernehmen
# (\verweiseAufLandesordnung in vcp-hessen.sty).
@default_files = (
  'landesordnung/Landesordnung.tex',
  'satzung/Satzung_VCP-Hessen.tex',
  'geschaeftsordnungen/landesversammlung/Geschaeftsordnung_Landesversammlung.tex',
  'geschaeftsordnungen/landesfuehrungsrunde/Geschaeftsordnung_Landesfuehrungsrunde.tex',
  'geschaeftsordnungen/konvent/Geschaeftsordnung_Konvent.tex',
  'geschaeftsordnungen/lv-erwachsene/Geschaeftsordnung_LV_Erwachsene.tex',
);

$pdf_mode = 1;
$aux_dir  = '.build';
$out_dir  = '.';
$pdflatex = 'pdflatex -interaction=nonstopmode -halt-on-error -file-line-error %O %S';
# Für die markierten Fassungen (tools/latexdiff.py baut mit latexmk -lualatex)
$lualatex = 'lualatex -interaction=nonstopmode -halt-on-error -file-line-error %O %S';

# Hilfsdateien von changebar, die latexmk -c sonst liegen ließe
$clean_ext = 'cb cb2';
