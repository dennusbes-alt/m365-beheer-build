#!/bin/bash
# Draait op de bouwserver na bouwen.py: installeert de gebouwde Linux-versie met het echte installatiescript vanaf een lokale webserver,
# start hem op een virtueel scherm, maakt schermafbeeldingen en test het vanzelf bijwerken. Uitvoer in app/uitvoer/test.
set -uo pipefail
cd "$(dirname "$0")"
UIT="$PWD/uitvoer/test"; mkdir -p "$UIT"
LOG="$HOME/m365-beheer-app-log.txt"
mis() { echo "MISLUKT: $1"; tail -30 "$LOG" 2>/dev/null; ps aux | grep -i "justdata\|chrom" | head -5 | cut -c1-300; exit 1; }
sudo apt-get update -qq; sudo apt-get install -y -qq xvfb openbox wmctrl imagemagick x11-utils x11-xserver-utils >/dev/null
W=$(mktemp -d); mkdir -p "$W/updates/linux" "$W/download"
cp uitvoer/release/linux/*.zip "$W/updates/linux/"; cp installer/linux-icoon.png installer/install-linux.sh "$W/download/"
manifest() { python3 - "$W" "$1" <<'PY'
import glob, json, sys
w, v = sys.argv[1:]
i = json.load(open(glob.glob('uitvoer/release/linux/*.json')[0]))
json.dump({'version': v or i['version'], 'files': {i['arch']: {'url': i['file'], 'sha256': i['sha256'], 'size': i['size']}}}, open(w + '/updates/linux/latest.json', 'w'), indent=1)
PY
}
manifest ""
(cd "$W" && exec python3 -m http.server 8099 >"$UIT/web.txt" 2>&1) &
sleep 1
Xvfb :7 -screen 0 1920x1080x24 >/dev/null 2>&1 &
sleep 2
DISPLAY=:7 openbox >/dev/null 2>&1 &
sleep 2
export DISPLAY=:7 M365_WEB=http://127.0.0.1:8099 M365_UPDATE_BASIS=http://127.0.0.1:8099/updates
unset CI
which google-chrome chromium chromium-browser firefox
echo "--- zonder curl en zonder wget (python3)"
for p in curl wget; do while q=$(command -v $p); do sudo mv "$q" "$q.weg"; hash -r; done; done
bash < installer/install-linux.sh >/dev/null || mis "installeren met python3"
bash -s -- weg < installer/install-linux.sh >/dev/null; sleep 2; rm -f "$LOG"
echo "--- zonder curl (wget)"
sudo mv /usr/bin/wget.weg /usr/bin/wget; hash -r
command -v curl && mis "curl staat er nog"
wget -qO- http://127.0.0.1:8099/download/install-linux.sh | bash || mis "installeren"
for i in $(seq 40); do grep -q "Browser starten" "$LOG" 2>/dev/null && break; sleep 1; done
sleep 35
wmctrl -lG | tee "$UIT/vensters.txt"
import -window root "$UIT/1-login.png"
grep -q ' 1920 1080 ' "$UIT/vensters.txt" || mis "niet schermvullend"
pgrep -f "^$HOME/.local/share/justdata-beheer/app/justdata-beheer" >/dev/null || mis "de app draait niet"
grep -q "Versie .* gestart" "$LOG" || mis "geen startregel in het logboek"
cat "$HOME/.config/autostart/justdata-beheer.desktop"
echo "--- tweede start"; "$HOME/.local/share/justdata-beheer/app/justdata-beheer" --scherm; echo "code $?"
echo "--- browser weg: moet terugkomen"
N=$(grep -c "Browser starten" "$LOG"); pkill -9 -f -- "--user-data-dir=$HOME/.config/justdata-m365beheer" || pkill -9 firefox; sleep 15
[ "$(grep -c "Browser starten" "$LOG")" -gt "$N" ] || mis "browser niet opnieuw gestart"
echo "--- bijwerken naar 9.9.9 (zelfde bestand)"
manifest 9.9.9
stat -c %i "$HOME/.local/share/justdata-beheer/app" > "$W/voor"
pkill -f "^$HOME/.local/share/justdata-beheer/app/justdata-beheer"; sleep 6
pgrep -fc -- "--user-data-dir=$HOME/.config/justdata" && mis "browser bleef open na afsluiten"
nohup setsid "$HOME/.local/share/justdata-beheer/app/justdata-beheer" --scherm >/dev/null 2>&1 </dev/null &
for i in $(seq 60); do grep -q "versie 9.9.9 installeren" "$LOG" && break; sleep 1; done
grep -q "versie 9.9.9 installeren" "$LOG" || mis "update niet gestart"
manifest ""
for i in $(seq 60); do [ "$(stat -c %i "$HOME/.local/share/justdata-beheer/app" 2>/dev/null)" != "$(cat "$W/voor")" ] && break; sleep 1; done
[ "$(stat -c %i "$HOME/.local/share/justdata-beheer/app")" != "$(cat "$W/voor")" ] || mis "map niet omgewisseld"
sleep 25
pgrep -f "^$HOME/.local/share/justdata-beheer/app/justdata-beheer" >/dev/null || mis "app niet gestart na bijwerken"
import -window root "$UIT/2-na-update.png"
echo "--- verwijderen"
bash -s -- weg < installer/install-linux.sh; sleep 2
[ -e "$HOME/.local/share/justdata-beheer" ] && mis "map staat er nog"
cp "$LOG" "$UIT/logboek.txt"; rm -f "$LOG"
echo "--- Debian 13, gewone gebruiker zonder wachtwoord of sudo, via de regel in de terminal"
cat > "$W/d13.sh" <<'D13'
apt-get update -qq; apt-get install -y -qq firefox-esr wget python3 xvfb openbox imagemagick procps x11-utils >/dev/null 2>&1
useradd -m -s /bin/bash scherm; command -v sudo curl
cat > /tmp/d.sh <<'G'
export DISPLAY=:9 M365_WEB=http://127.0.0.1:8099 M365_UPDATE_BASIS=http://127.0.0.1:8099/updates
Xvfb :9 -screen 0 1920x1080x24 >/dev/null 2>&1 & sleep 2; openbox >/dev/null 2>&1 & sleep 1
wget -qO- $M365_WEB/download/install-linux.sh | bash || exit 1
sleep 45; grep -E "gestart|Browser" ~/m365-beheer-app-log.txt
pgrep -f "^$HOME/.local/share/justdata-beheer/app/justdata-beheer" >/dev/null && pgrep -f firefox >/dev/null || exit 1
test -f ~/.config/autostart/justdata-beheer.desktop || exit 1
import -window root /tmp/d13.png; echo "Debian 13 goed, zonder wachtwoord"
G
su - scherm -c 'bash /tmp/d.sh'; C=$?; cp /tmp/d13.png /uit/ 2>/dev/null; exit $C
D13
docker run --rm --network host --shm-size=1g --security-opt seccomp=unconfined -v "$W/d13.sh":/d13.sh:ro -v "$UIT":/uit debian:13 timeout 400 bash /d13.sh || mis "Debian 13"
echo "--- installatiebestand om te dubbelklikken (.deb)"
sudo apt-get install -y -qq zenity xdotool >/dev/null
python3 installer/maak_deb.py "$UIT/Justdata-scherm.deb"; dpkg-deb -I "$UIT/Justdata-scherm.deb"; dpkg-deb -c "$UIT/Justdata-scherm.deb"
for B in ubuntu:18.04 ubuntu:20.04 debian:12 debian:13 ubuntu:22.04 ubuntu:24.04; do
  docker run --rm -v "$UIT":/d:ro "$B" bash -c 'apt-get update -qq 2>/dev/null; apt-get install -s /d/Justdata-scherm.deb' | grep "^Inst justdata-scherm" || mis ".deb past niet op $B"
  echo ".deb goed op $B"
done
sudo dpkg --force-depends -i "$UIT/Justdata-scherm.deb" || mis ".deb installeren"
/usr/lib/justdata-beheer/linux-instellen.sh 2>/dev/null & VP=$!
sleep 4; import -window root "$UIT/3-deb-vraag.png"
V=$(xdotool search --name "Justdata scherm" | tail -1); timeout 10 xdotool windowactivate --sync "$V"; xdotool key Return
for i in $(seq 60); do grep -q "Browser starten" "$LOG" 2>/dev/null && break; [ "$i" = 1 ] && import -window root "$UIT/4-deb-bezig.png"; sleep 1; done
pgrep -f "^$HOME/.local/share/justdata-beheer/app/justdata-beheer" >/dev/null || { cat "$HOME/justdata-installatie.txt"; import -window root "$UIT/5-fout.png"; mis "app draait niet na .deb"; }
for i in $(seq 30); do kill -0 "$VP" 2>/dev/null || break; sleep 1; done
[ -e "$HOME/justdata-installatie.txt" ] && mis "venster niet goed afgerond"
echo "--- foutmelding in een venster"
M365_WEB=http://127.0.0.1:1 /usr/lib/justdata-beheer/linux-instellen.sh 2>/dev/null &
sleep 4; V=$(xdotool search --name "Justdata scherm" | tail -1); timeout 10 xdotool windowactivate --sync "$V"; xdotool key Return
sleep 12; import -window root "$UIT/6-deb-fout.png"; grep "FOUT" "$HOME/justdata-installatie.txt" || mis "geen foutmelding"
pkill zenity
sudo dpkg -r justdata-scherm; sleep 2
[ -e "$HOME/.local/share/justdata-beheer" ] && mis "app staat er nog na verwijderen van het pakket"
touch "$LOG"; grep -i "fout\|error\|traceback" "$LOG" | head
echo "GELUKT"
