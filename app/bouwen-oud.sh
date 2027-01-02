#!/bin/bash
# Bouwt de Linux-versie op een oude basis (Ubuntu 18.04, glibc 2.27), zodat hij ook op oudere Linux-pc's draait.
# Draait op de bouwserver. De interface wordt op de bouwserver zelf gebouwd (Node is te nieuw voor 18.04); Python is de
# losse versie van uv, die zelf maar glibc 2.17 nodig heeft. Daarna start de app ter controle op oude en nieuwe systemen.
set -euo pipefail
cd "$(dirname "$0")"
python backend/tests/test_pfsense_update.py   # het pfSense-script tegen een nagebootste firewall (PHP staat op de bouwserver)
BASIS=ubuntu:18.04; GRENS=2.27
(cd frontend && npm ci --no-audit --no-fund && npm run build)
# De musl-versie van uv heeft geen glibc nodig (de gewone vraagt op arm64 2.28)
U=$(mktemp -d); python -m pip download -q --no-deps --only-binary=:all: --platform musllinux_1_1_$(uname -m) --platform musllinux_1_2_$(uname -m) -d "$U" uv
unzip -q "$U"/*.whl -d "$U/uit"; UV=$(find "$U/uit" -path "*/scripts/uv" -type f); chmod 755 "$UV"
docker run --rm -e CI=1 -e M365_FRONTEND_KLAAR=1 -e LANG=C.UTF-8 -v "$PWD":/w -v "$UV":/usr/local/bin/uv:ro -w /w "$BASIS" bash -euc '
  apt-get update -qq; apt-get install -y -qq ca-certificates gcc g++ make binutils file zlib1g-dev >/dev/null
  uv venv -q --python-preference only-managed --python 3.13 /venv
  uv pip install -q --python /venv/bin/python -r requirements.txt
  /venv/bin/python bouwen.py
  chown -R '"$(id -u):$(id -g)"' uitvoer'

echo "--- welke glibc heeft de app echt nodig?"
D=$(mktemp -d); python - "$D" <<'PY'
import glob, os, sys, zipfile
with zipfile.ZipFile(glob.glob('uitvoer/release/linux/*.zip')[0]) as z:
    for i in z.infolist():
        p = z.extract(i, sys.argv[1])
        if not i.is_dir():
            os.chmod(p, 0o755)
PY
APP=$(dirname "$(find "$D" -name justdata-beheer -type f)")
NODIG=$(find "$APP" -type f \( -name '*.so*' -o -name justdata-beheer \) -exec objdump -T {} + 2>/dev/null | grep -oE 'GLIBC_[0-9.]+' | sed 's/GLIBC_//' | sort -Vu | tail -1)
echo "nodig: glibc $NODIG"
[ "$(printf '%s\n%s\n' "$NODIG" "$GRENS" | sort -V | tail -1)" = "$GRENS" ] || { echo "MISLUKT: de app vraagt glibc $NODIG, de installer belooft $GRENS"; exit 1; }

echo "--- starten op oude en nieuwe systemen"
POORT=8790
for B in ubuntu:18.04 debian:10 ubuntu:20.04 debian:11 debian:12 ubuntu:24.04 debian:13; do
  POORT=$((POORT + 1))
  C=$(docker run -d --network host -e M365_TOKEN=testtoken -e M365_GEEN_STOP=1 -e M365_POORT=$POORT -v "$APP":/app:ro "$B" /app/justdata-beheer --dev)
  S=000
  for _ in $(seq 20); do sleep 1; S=$(curl -s -o /dev/null -L -c "$D/koek" -w '%{http_code}' "http://127.0.0.1:$POORT/?t=testtoken" || true); [ "$S" = 200 ] && break; done
  if [ "$S" != 200 ]; then echo "MISLUKT op $B (http $S)"; docker logs "$C" 2>&1 | tail -20; exit 1; fi
  echo "goed op $B"; docker rm -f "$C" >/dev/null
done
