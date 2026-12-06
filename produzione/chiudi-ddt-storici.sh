#!/bin/sh
# Toglie dalle pagine Spedizioni → DDT e Bolle le righe consegnate senza DDT prima del 2026 (dati storici).
#   sudo ./produzione/chiudi-ddt-storici.sh              (prima del 2026-01-01)
#   sudo ./produzione/chiudi-ddt-storici.sh 2025-07-01   (un'altra data, esclusa)
# Mostra prima cosa cambierebbe e chiede conferma; fa un backup del database prima di cambiare.
# Per annullare: metodoconsole manage chiudi_righe_senza_ddt --riapri
set -eu
DATA=${1:-2026-01-01}
metodoconsole manage chiudi_righe_senza_ddt --prima-del "$DATA" --prova
printf "Procedere? Scrivi SI per confermare: "
read -r RISPOSTA
[ "$RISPOSTA" = "SI" ] || { echo "Annullato."; exit 1; }
metodoconsole backup --nota prima-di-chiudere-ddt-storici
metodoconsole manage chiudi_righe_senza_ddt --prima-del "$DATA"
