#!/bin/bash
# Installeren met vensters in plaats van een terminal. Zit in Justdata-scherm.deb (menu: 'Justdata scherm installeren').
T="Justdata scherm"
LOG="$HOME/justdata-installatie.txt"
CODE=$(mktemp)

zenity --question --title="$T" --width=460 --ok-label="Installeren" --cancel-label="Annuleren" \
  --text="Deze pc wordt het dashboardscherm van Justdata.\n\nHet dashboard opent schermvullend en start voortaan vanzelf mee als de pc aangaat." || exit 0

echo 1 > "$CODE"
{ bash /usr/lib/justdata-beheer/install-linux.sh scherm >"$LOG" 2>&1; echo $? >"$CODE"; } \
  | zenity --progress --pulsate --auto-close --no-cancel --title="$T" --width=460 --text="Bezig met installeren. Dit duurt een paar minuten..."

if [ "$(cat "$CODE")" != 0 ]; then
  REDEN=$(sed 's/\x1b\[[0-9;]*m//g' "$LOG" | sed -n 's/^ *FOUT: //p' | tail -1)
  zenity --error --no-markup --title="$T" --width=460 --text="Het installeren is niet gelukt.

${REDEN:-Onbekende fout.}

Meer informatie staat in het bestand $LOG" 2>/dev/null
  rm -f "$CODE"; exit 1
fi
rm -f "$CODE" "$LOG"
