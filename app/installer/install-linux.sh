#!/bin/bash
# Installeert of werkt de Justdata Beheer App bij op een Linux-pc (bedoeld voor het scherm in de zaak).
# Haalt altijd de nieuwste versie van de updateserver. Geen beheerdersrechten nodig (alleen als Chromium nog ontbreekt).
#
#   wget -qO- https://updates.voorbeeld.nl/download/install-linux.sh | bash                  scherm: schermvullend, start vanzelf mee
#   wget -qO- https://updates.voorbeeld.nl/download/install-linux.sh | bash -s -- gewoon     gewone app in het menu, start niet vanzelf
#   wget -qO- https://updates.voorbeeld.nl/download/install-linux.sh | bash -s -- weg        verwijderen
set -uo pipefail

NAAM="Justdata Beheer App"
SERVER="updates.voorbeeld.nl"
WEB="${M365_WEB:-https://$SERVER}"
BASIS="$WEB/updates/linux/"
MAP="$HOME/.local/share/justdata-beheer"
APP="$MAP/app"
EXE="$APP/justdata-beheer"
MENU="$HOME/.local/share/applications/justdata-beheer.desktop"
AUTO="$HOME/.config/autostart/justdata-beheer.desktop"
SOORT="${1:-scherm}"

stap() { printf '  \033[36m%s\033[0m\n' "$1"; }
ok()   { printf '  \033[32m%s\033[0m\n' "$1"; }
fout() { printf '\n  \033[31mFOUT: %s\033[0m\n\n' "$1"; exit 1; }
# Ophalen met wat er op de pc staat: wget, curl of anders python3 (curl ontbreekt vaak op Ubuntu en Mint)
haal() {   # haal <adres> <bestand>
  if command -v wget >/dev/null; then wget -q -T 30 -t 3 -O "$2" "$1"
  elif command -v curl >/dev/null; then curl -fsSL --connect-timeout 30 --max-time 1800 -o "$2" "$1"
  else python3 -I -c 'import shutil,sys,urllib.request as u
with u.urlopen(u.Request(sys.argv[1],headers={"User-Agent":"justdata-installatie"}),timeout=30) as r, open(sys.argv[2],"wb") as f: shutil.copyfileobj(r,f)' "$1" "$2" 2>/dev/null
  fi
}
stoppen() { pkill -f "^$EXE" 2>/dev/null; for _ in 1 2 3 4 5 6 7 8 9 10; do pgrep -f "^$EXE" >/dev/null || return 0; sleep 1; done; pkill -9 -f "^$EXE" 2>/dev/null; return 0; }

main() {
  printf '\n  %s installeren\n  -----------------------------------------\n' "$NAAM"
  [ "$(uname -s)" = "Linux" ] || fout "Dit script is voor Linux."
  [ "$(id -u)" -ne 0 ] || fout "Start dit zonder sudo, als de gebruiker die op de tv-pc is aangemeld."

  if [ "$SOORT" = "weg" ]; then
    stoppen
    rm -rf "$MAP" "$MENU" "$AUTO" "$HOME/.config/justdata-m365beheer" "$HOME/snap/chromium/common/justdata-scherm" "$HOME/snap/firefox/common/justdata-scherm"
    ok "Verwijderd, inclusief de onthouden aanmelding."
    return 0
  fi

  case "$(uname -m)" in
    x86_64|amd64) ARCH="x64" ;;
    aarch64|arm64) ARCH="arm64" ;;
    *) fout "Deze pc ($(uname -m)) wordt niet ondersteund. Er is een 64-bits pc nodig." ;;
  esac
  command -v python3 >/dev/null || fout "python3 ontbreekt. Installeer het met: sudo apt install python3"
  # Eerst de hele uitvoer opvangen: 'ldd | head' breekt ldd soms af, en met pipefail leek een goede Linux dan te oud
  GLIBC=$(getconf GNU_LIBC_VERSION 2>/dev/null); [ -n "$GLIBC" ] || GLIBC=$(ldd --version 2>&1)
  GLIBC=$(sed -nE '1s/.*[^0-9.]([0-9]+[.][0-9]+).*$/\1/p' <<<"$GLIBC")
  SYSTEEM=$(. /etc/os-release 2>/dev/null; printf '%s' "${PRETTY_NAME:-onbekende Linux}")
  [ -n "$GLIBC" ] || fout "Deze Linux ($SYSTEEM) wordt niet ondersteund. Nodig: Ubuntu 18.04, Linux Mint 19, Debian 10 of nieuwer."
  [ "$(printf '%s\n2.27\n' "$GLIBC" | sort -V | sed -n 1p)" = "2.27" ] \
    || fout "Deze Linux-versie is te oud: $SYSTEEM (glibc $GLIBC). Nodig: Ubuntu 18.04, Linux Mint 19, Debian 10 of nieuwer."

  # 1. Browser voor het scherm
  if ! command -v google-chrome-stable google-chrome chromium chromium-browser microsoft-edge-stable brave-browser firefox firefox-esr /snap/bin/chromium >/dev/null 2>&1; then
    stap "Chromium installeren (Linux vraagt om het wachtwoord van deze pc)..."
    if command -v apt-get >/dev/null; then
      { sudo apt-get update -qq && { sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser; }; } </dev/tty || fout "Chromium installeren is niet gelukt. Installeer Chrome of Chromium en start dit opnieuw."
    elif command -v dnf >/dev/null; then
      sudo dnf install -y chromium </dev/tty || fout "Chromium installeren is niet gelukt. Installeer Chrome of Chromium en start dit opnieuw."
    else
      fout "Installeer eerst Chrome of Chromium en start dit opnieuw."
    fi
  fi

  # 2. Nieuwste versie opvragen
  stap "Nieuwste versie opvragen..."
  TMP=$(mktemp -d) || fout "Kan geen tijdelijke map maken."
  trap 'rm -rf "$TMP"' EXIT
  haal "${BASIS}latest.json?t=$(date +%s)" "$TMP/latest.json" \
    || fout "De updateserver ($SERVER) is niet bereikbaar. Dit werkt alleen vanaf het kantoornetwerk of de VPN van Justdata."
  MANIFEST=$(cat "$TMP/latest.json")
  json() { printf '%s' "$MANIFEST" | python3 -I -c 'import json,sys
o=json.load(sys.stdin)
for k in sys.argv[1].split("/"): o=(o or {}).get(k)
print("" if o is None else o)' "$1" 2>/dev/null; }
  VERSIE=$(json version); URL=$(json "files/$ARCH/url"); SHA=$(json "files/$ARCH/sha256")
  [ -n "$VERSIE" ] && [ -n "$URL" ] && [ -n "$SHA" ] || fout "Er staat geen versie voor deze pc ($ARCH) op de server."
  case "$URL" in http*) ;; *) URL="${BASIS}${URL}" ;; esac

  # 3. Downloaden, controleren en uitpakken
  stap "Versie $VERSIE downloaden (ongeveer 60 MB)..."
  haal "$URL" "$TMP/app.zip" || fout "Downloaden is niet gelukt. Probeer het opnieuw."
  [ "$(sha256sum "$TMP/app.zip" | awk '{print $1}')" = "$SHA" ] || fout "De download is beschadigd (controlegetal klopt niet). Probeer het opnieuw."
  ok "Download gecontroleerd."
  python3 -I - "$TMP/app.zip" "$TMP/uit" <<'PY' || fout "Uitpakken is niet gelukt."
import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    for i in z.infolist():
        p = z.extract(i, sys.argv[2])
        if not i.is_dir():
            os.chmod(p, (i.external_attr >> 16) & 0o777 or 0o644)
PY
  BRON=$(find "$TMP/uit" -mindepth 1 -maxdepth 1 -type d | head -1)
  [ -f "$BRON/justdata-beheer" ] || fout "Het downloadbestand heeft niet de verwachte inhoud."
  chmod 755 "$BRON/justdata-beheer"

  # 4. Installeren
  stap "Installeren..."
  stoppen
  mkdir -p "$MAP" "$(dirname "$MENU")" "$(dirname "$AUTO")"
  rm -rf "$APP"
  mv "$BRON" "$APP" || fout "Kan de app niet in $APP zetten."
  haal "$WEB/download/linux-icoon.png" "$MAP/icoon.png" 2>/dev/null || true
  ARG=""; [ "$SOORT" = "gewoon" ] || ARG=" --scherm"
  cat > "$MENU" <<DESKTOP
[Desktop Entry]
Type=Application
Name=$NAAM
Comment=Servicedeskscherm en beheer
Exec="$EXE"$ARG
Icon=$MAP/icoon.png
Terminal=false
Categories=Office;
DESKTOP
  if [ "$SOORT" = "gewoon" ]; then
    rm -f "$AUTO"
  else
    { cat "$MENU"; echo "X-GNOME-Autostart-enabled=true"; echo "X-GNOME-Autostart-Delay=8"; } > "$AUTO"
    # Het scherm mag niet op zwart gaan of vergrendelen
    if command -v gsettings >/dev/null; then
      for s in org.gnome.desktop.session org.cinnamon.desktop.session; do gsettings set $s idle-delay 0 2>/dev/null || true; done
      for s in org.gnome.desktop.screensaver org.cinnamon.desktop.screensaver; do gsettings set $s lock-enabled false 2>/dev/null || true; done
      gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type nothing 2>/dev/null || true
      gsettings set org.cinnamon.settings-daemon.plugins.power sleep-display-ac 0 2>/dev/null || true
    fi
  fi
  ok "Versie $VERSIE is geinstalleerd."

  # 5. Starten
  if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    nohup setsid "$EXE"$ARG >/dev/null 2>&1 </dev/null &
    ok "De app start nu."
  else
    stap "Start de pc opnieuw op of open '$NAAM' in het menu."
  fi
  [ "$SOORT" = "gewoon" ] || printf '\n  Log een keer in met het schermaccount en kies Ja bij "Aangemeld blijven?".\n  Zet automatisch aanmelden aan voor deze Linux-gebruiker, dan start het scherm vanzelf na stroomuitval.\n  Sluiten: Alt+F4.\n\n'
}
main
