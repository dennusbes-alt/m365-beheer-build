"""Maakt Justdata-scherm.deb: dubbelklikken om het dashboardscherm op Linux te installeren, zonder terminal.

Het pakket is klein en bevat alleen het installatiescript met vensters; de app zelf komt altijd vers van de updateserver.
Verwijderen van het pakket verwijdert ook de app bij de gebruikers van de pc. Werkt op Windows en Linux (alleen Python nodig).
Gebruik: python installer/maak_deb.py <doelbestand>
"""
from __future__ import annotations

import io
import re
import sys
import tarfile
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
LIB = 'usr/lib/justdata-beheer'

MENU = f"""[Desktop Entry]
Type=Application
Name=Justdata scherm installeren
Comment=Maakt van deze pc het dashboardscherm van Justdata
Exec=/{LIB}/linux-instellen.sh
Icon=/{LIB}/icoon.png
Terminal=false
Categories=Office;
"""
PRERM = f"""#!/bin/bash
# Alleen bij verwijderen (niet bij bijwerken): ook de app zelf weghalen bij de gebruikers van deze pc
[ "$1" = remove ] || exit 0
for h in /home/*; do
  [ -d "$h/.local/share/justdata-beheer" ] || continue
  u=$(stat -c %U "$h")
  [ "$u" = root ] || runuser -u "$u" -- env HOME="$h" bash /{LIB}/install-linux.sh weg >/dev/null 2>&1 || true
done
exit 0
"""


def _tar(bestanden: dict[str, tuple[bytes, int]]) -> bytes:
    uit = io.BytesIO()
    nu = int(time.time())
    with tarfile.open(fileobj=uit, mode='w:gz', format=tarfile.GNU_FORMAT) as t:
        def zet(naam: str, data: bytes | None, rechten: int) -> None:
            i = tarfile.TarInfo('./' + naam)
            i.mode, i.mtime, i.uname, i.gname = rechten, nu, 'root', 'root'
            if data is None:
                i.type = tarfile.DIRTYPE
                t.addfile(i)
            else:
                i.size = len(data)
                t.addfile(i, io.BytesIO(data))
        mappen: set[str] = set()
        for naam in bestanden:
            delen = naam.split('/')[:-1]
            mappen |= {'/'.join(delen[:n]) for n in range(1, len(delen) + 1)}
        for m in sorted(mappen):
            zet(m, None, 0o755)
        for naam, (data, rechten) in sorted(bestanden.items()):
            zet(naam, data, rechten)
    return uit.getvalue()


def maak(doel: Path) -> Path:
    versie = re.search(r"__version__\s*=\s*'([^']+)'", (HIER.parent / 'backend/m365beheer/__init__.py').read_text(encoding='utf-8')).group(1)

    def script(naam: str) -> bytes:   # altijd Unix-regeleinden, ook als git op Windows ze heeft omgezet
        return (HIER / naam).read_bytes().replace(b'\r\n', b'\n')

    data = {f'{LIB}/install-linux.sh': (script('install-linux.sh'), 0o755),
            f'{LIB}/linux-instellen.sh': (script('linux-instellen.sh'), 0o755),
            f'{LIB}/icoon.png': ((HIER / 'linux-icoon.png').read_bytes(), 0o644),
            'usr/share/applications/justdata-scherm-installeren.desktop': (MENU.encode(), 0o644)}
    grootte = sum(len(d) for d, _ in data.values()) // 1024 + 1
    control = f"""Package: justdata-scherm
Version: {versie}
Architecture: all
Maintainer: Justdata BV <noreply@justdata.nl>
Installed-Size: {grootte}
Depends: bash, python3, zenity, wget | curl, ca-certificates, firefox | firefox-esr | chromium | chromium-browser | google-chrome-stable | microsoft-edge-stable | brave-browser
Section: misc
Priority: optional
Description: Justdata dashboardscherm
 Maakt van deze pc het dashboardscherm van de servicedesk.
 Open na het installeren 'Justdata scherm installeren' in het menu.
"""
    delen = [('debian-binary', b'2.0\n'), ('control.tar.gz', _tar({'control': (control.encode(), 0o644), 'prerm': (PRERM.encode(), 0o755)})),
             ('data.tar.gz', _tar(data))]
    uit = b'!<arch>\n'
    for naam, inhoud in delen:
        uit += f'{naam:<16}{int(time.time()):<12}{0:<6}{0:<6}{"100644":<8}{len(inhoud):<10}`\n'.encode() + inhoud + (b'\n' if len(inhoud) % 2 else b'')
    doel.write_bytes(uit)
    return doel


if __name__ == '__main__':
    print(maak(Path(sys.argv[1])))
