"""Testmodus: het Datto-component 'Justdata Patchbeheer' en het bestand met de stand van patchbeheer nagebootst (h_patchstand)."""
from __future__ import annotations

import base64
import gzip
import json
import threading
from datetime import date, datetime, timedelta

from . import h_patchstand as PS
from .clients import ApiFout

BESTAND: dict = {'doc': '{}', 'v': 0}
_lk = threading.Lock()
STAND: dict = {}   # computer -> wat er na een opdracht veranderde ({'ok': True} na installeren en herstarten, 'wacht')
SERVERS = [('BOS-DC01', 's-2', 'Microsoft Windows Server 2016 Standard 10.0.14393', True, {'deviceType': {'category': 'Server'}, 'patchManagement': {'patchStatus': 'NoPolicy'}}),
           ('BOS-SRV02', 's-2', 'Microsoft Windows Server 2019 Standard 10.0.17763', True, {'deviceType': {'category': 'Server'}, 'patchManagement': {'patchStatus': 'ApprovedPending'}}),
           ('SMIT-SRV01', 's-t', 'Microsoft Windows Server 2012 R2 Standard 10.0.9600', True, {'deviceType': {'category': 'Server'}, 'patchManagement': {'patchStatus': 'NoPolicy'}})]


def _d(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def uitvoer(naam: str, os_: str, mode: str, when: str, update: str = 'nee') -> str:
    server = 'server' in os_.lower()
    if mode == 'installeren' and not server:
        return 'FOUT: dit is geen server. Installeren gaat hier via het gewone patchbeheer.'
    kop = ''
    st = STAND.setdefault(naam, {})
    if mode == 'installeren':
        st.update(ok=True, wacht=True)
        kop = 'INSTALLATIE=2/2\n' + (f'HERSTART={when}\n' if when != 'nee' else 'HERSTART=nee\n')
    elif mode == 'herstart':
        kop = f'HERSTART={when}\n'
    elif mode == 'annuleer':
        kop = 'INGETROKKEN\n'
    elif mode in ('terugdraaien', 'vrijgeven'):
        assert update.startswith('KB'), update
        dicht = st.setdefault('dicht', [])
        if mode == 'vrijgeven':
            dicht.clear()
            kop = 'VRIJ=1\n'
        elif naam == 'SRV-KASSA':
            return 'FOUT: Windows staat niet toe dat deze update wordt verwijderd (vaste update).\nTERUG=0/1\nKLAAR'
        else:
            dicht.append(update[2:])
            st['wacht'] = True
            kop = f"TERUG=1/1\nTEGEN=straks\nHERSTART={when}\n"
    build = {'2016': '14393.8783', '2019': '17763.8755', '2022': '20348.5020', '2012': '9600.23300'}.get(next((j for j in ('2016', '2019', '2022', '2012') if f'Server {j}' in os_), ''), '') or ('19045.6456' if '19045' in os_ else '26200.10248' if naam.startswith('PC-') else '26100.9000')
    sec = [f'5136780\t2026-12 Cumulative Update for {os_[10:31]} (KB5136780)\tsecurity\t2026-12-08\t1', '5137111\t2026-12 Cumulative Update for .NET Framework 4.8 (KB5137111)\tsecurity\t2026-12-08\t0']
    mist, mis, reboot, vrij = [], [], False, 84.2
    if naam == 'NOORD-SRV01':
        mist, mis, vrij = sec, [f'{_d(6)}\t5136780\t2026-12 Cumulative Update (KB5136780)\t0x80070070'], 3.1
    elif naam == 'BOS-SRV02':
        mist = [x.replace('2026-12-08', _d(5)) for x in sec]
    elif naam == 'BOS-DC01':
        reboot = True
    if st.get('ok'):
        mist, mis, reboot = [], [], True
    mist.append('\tIntel - Net - 12.19.2.65\tdriver\t2026-10-01\t0')
    r = {'v': 1, 'build': build, 'os': os_.split(' 10.0')[0], 'server': server, 'dc': naam == 'BOS-DC01', 'boot': f'{_d(24)} 03:12', 'free': vrij, 'now': datetime.now().strftime('%Y-%m-%d %H:%M'), 'reboot': reboot,
         'au': {'off': False, 'opt': 4, 'day': 1, 'hour': 3, 'wsus': ''}, 'dienst': 'Manual', 'scan': f'{_d(0)} 05:20',
         'done': [f'{_d(18)}\t5135566\t2026-12 Cumulative Update (KB5135566)', f'{_d(46)}\t5130001\t2026-11 Cumulative Update (KB5130001)', f'{_d(78)}\t5124410\t2026-10 Cumulative Update (KB5124410)'],
         'failed': mis, 'n': len(mist), 'missing': mist, 'hidden': st.get('dicht') or []}
    return f"{kop}BUILD={build}\nPATCHC|{base64.b64encode(gzip.compress(json.dumps(r).encode())).decode()}\nKLAAR"


def _lees():
    with _lk:
        return json.loads(BESTAND['doc']), str(BESTAND['v'] or '')


def _schrijf(doc, tag):
    with _lk:
        if str(BESTAND['v'] or '') != tag:
            raise ApiFout('Gewijzigd', 412)
        BESTAND.update(doc=json.dumps(doc), v=BESTAND['v'] + 1)


def verleden() -> None:
    """Een paar maanden historie, zodat het verloop per klant en per computer iets laat zien."""
    from . import h_winupdates as W
    orgs = W._organisaties('')[0]

    def zet(al):
        for o in orgs:
            pcs, srv = [d for d in o['devices'] if not d['server']], [d for d in o['devices'] if d['server']]
            dag = al.setdefault('dag', {}).setdefault(o['key'], {})
            for n in range(1, 46):
                f = .45 + .5 * ((45 - n) % 28) / 28
                dag.setdefault(_d(n), [round(len(pcs) * f), len(pcs), round(len(srv) * f), len(srv)])
            for i, d in enumerate(o['devices']):
                m = al.setdefault('hist', {}).setdefault(d['uid'] or d['id'], {'m': {}, 'z': _d(0)})['m']
                for rel in ('2026-11-10', '2026-10-13', '2026-09-08'):
                    if (i + len(rel)) % 7:
                        m.setdefault(rel, (date.fromisoformat(rel) + timedelta(days=3 + i % 9)).isoformat())
    PS.wijzig(zet)


PS._bestand_lees, PS._bestand_schrijf = _lees, _schrijf
PS.TUSSEN, PS.WACHT = .05, 2
