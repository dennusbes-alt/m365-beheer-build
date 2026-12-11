"""Sales > Vervangingsrapport (v2.137.1): alle computers en servers van een klant, welke aan vervanging toe zijn en waarom.

- `sa.vv.start` {companyId, company, fresh?} en `sa.vv.stand` {companyId}: gegevens ophalen op de achtergrond. Datto RMM (apparaatlijst plus per
  apparaat de audit: merk, model, processor, geheugen, BIOS-datum) en Intune van de klant (model, schijf, en of Windows 11 kan). Alleen lezen.
- `sa.vv.pdf` {companyId, years, skip[], verdict{}, intro, price}: rapport voor de klant (h_vervanging_pdf) in Downloads.
- Oordeel (`beoordeel`): nu (nu vervangen) / plan (vervanging plannen) / bij (bijwerken is genoeg) / ok / weg (lang niet gezien) / onb (te weinig
  gegevens). Elke reden is een feit over die computer, met uitleg waarom dat telt. Leeftijd komt uit het processormodel (jaar waarin dat
  model uitkwam); zonder herkenbaar model uit de BIOS-datum of sinds wanneer hij in beheer is, en dan staat er 'minstens'.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path

from .clients import ApiFout, Draden, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_JOBS: dict = {}
_AUDIT: dict = {}   # uid -> (tijd, audit); hardware verandert zelden
_lock = threading.Lock()
VERS = 1800
WEG_DAGEN = 90

INTEL = {1: 2010, 2: 2011, 3: 2012, 4: 2013, 5: 2015, 6: 2015, 7: 2017, 8: 2018, 9: 2019, 10: 2020, 11: 2021, 12: 2022, 13: 2023, 14: 2024}
RYZEN = {1: 2017, 2: 2018, 3: 2019, 4: 2020, 5: 2021, 6: 2022, 7: 2023, 8: 2024, 9: 2025}
SERVER = {'2008': '2020-01-14', '2012': '2023-10-10', '2016': '2027-01-12', '2019': '2029-01-09', '2022': '2031-10-14', '2025': '2034-10-10'}
VIRTUEEL = re.compile(r'virtual|vmware|qemu|kvm|xen|hyper-v|parallels|amazon ec2|google compute', re.I)


# ---------------------------------------------------------------- gegevens lezen
def datum(w) -> date | None:
    """Datum uit Datto of Intune: epoch (seconden of milliseconden), ISO, of m/d/jjjj."""
    if w in (None, ''):
        return None
    s = str(w).strip()
    try:
        if re.fullmatch(r'\d{9,14}(\.\d+)?', s):
            n = float(s)
            d = datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc).date()
        elif m := re.match(r'(\d{4})-(\d\d)-(\d\d)', s):
            d = date(*map(int, m.groups()))
        elif m := re.match(r'(\d{1,2})/(\d{1,2})/(\d{4})', s):
            d = date(int(m[3]), int(m[1]), int(m[2]))
        else:
            return None
    except (ValueError, OverflowError, OSError):
        return None
    return d if 2000 <= d.year <= 2060 else None


def gb(n) -> float | None:
    """Datto noemt de eenheid niet: bytes, kB of MB, te herkennen aan de grootte."""
    try:
        n = float(n or 0)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    for deel, vanaf in ((1 << 30, 1e8), (1 << 20, 2e5), (1 << 10, 2e2)):
        if n >= vanaf:
            return round(n / deel, 1)
    return round(n, 1)


def processor(naam: str) -> dict:
    """{name, year, w11}: kort model, jaar waarin het uitkwam en of Windows 11 hem ondersteunt (None = niet bekend)."""
    t = re.sub(r'\((R|TM|C)\)|®|™', '', str(naam or ''), flags=re.I)
    kort = re.sub(r'\s+', ' ', re.sub(r'\b(CPU|Processor|with .*|w/ .*|\d+-Core|\d+th Gen|\d+(st|nd|rd) Gen)\b|@.*$', '', t)).strip()
    uit = {'name': kort[:60], 'year': None, 'w11': None}
    if m := re.search(r'\bi[3579]-?\s?(\d{3,5})', t):
        n = m[1]
        gen = 1 if len(n) == 3 else int(n[:2]) if len(n) == 5 or 10 <= int(n[:2]) <= 14 else int(n[0])
        uit.update(year=INTEL.get(gen), w11=gen >= 8 or n in ('7800', '7820') or None if gen == 7 else gen >= 8)
    elif m := re.search(r'\bUltra \d (?:PRO )?(\d)\d\d', t):
        uit.update(year={1: 2024, 2: 2025, 3: 2026}.get(int(m[1])), w11=True)
    elif re.search(r'\bCore [3579] (?:1\d\d|2\d\d)[A-Z]', t):
        uit.update(year=2024, w11=True)
    elif re.search(r'\bCore 2|Pentium.*\b[TE]\d{4}|Core2', t):
        uit.update(year=2008, w11=False)
    elif 'Ryzen AI' in t:
        uit.update(year=2024, w11=True)
    elif m := re.search(r'Ryzen (?:Threadripper )?\d (?:PRO )?(\d)\d{3}', t):
        uit.update(year=RYZEN.get(int(m[1])), w11=int(m[1]) >= 2)
    elif re.search(r'Snapdragon.*X', t):
        uit.update(year=2024, w11=True)
    elif m := re.search(r'Apple M(\d)', t):
        uit.update(year={1: 2020, 2: 2022, 3: 2023, 4: 2024, 5: 2025}.get(int(m[1])))
    return uit


def _build(os_: str, osv: str = '') -> int:
    m = re.search(r'10[.]0[.](\d{5})', f'{osv} {os_}')
    if m:
        return int(m[1])
    from .h_compliance import WINDOWS
    v = re.search(r'windows (1[01])\b.*?\b(\d\dH\d)\b', os_, re.I)   # alleen de naam: 'Windows 11 Pro 24H2'
    return next((b for b, w in WINDOWS.items() if v and w[0] == f'Windows {v[1]} {v[2].upper()}'), 0)


def _audit(uid: str) -> dict:
    from . import h_rmm as R
    b = _AUDIT.get(uid)
    if b and time.time() - b[0] < 24 * 3600:
        return b[1]
    a = R._req('GET', f'/api/v2/audit/device/{uid}') or {}
    R._log_velden('audit', a)
    _AUDIT[uid] = (time.time(), a)
    return a


def _uit_datto(comp: int, naam: str, stap) -> list[dict]:
    from . import h_rmm as R
    from .h_apparatenrapport import _telt
    if not R._sleutels():
        raise ApiFout('Datto RMM is niet gekoppeld.')
    mijn = []
    for d in R._apparaten():
        if not _telt(d):
            continue
        b = R._bedrijf(d['siteUid'], d['site'])
        if (b and int(b['id']) == comp) or (not b and R.zelfde_naam(d['site'], naam)):
            mijn.append(d)
    klaar = [0]

    def een(d: dict) -> dict:
        try:
            a = _audit(d['uid'])
        except Exception as e:  # noqa: BLE001 - zonder audit blijft het apparaat gewoon in het rapport
            log.info('Audit %s niet gelezen: %s', d['uid'], str(e)[:120])
            a = {}
        klaar[0] += 1
        stap(f'Hardware lezen: {klaar[0]} van {len(mijn)}', klaar[0] / max(1, len(mijn)))
        s, bios = a.get('systemInfo') or {}, a.get('bios') or {}
        schijf = max((x for x in a.get('logicalDisks') or [] if x.get('size')), key=lambda x: x['size'], default={})
        mem = gb(s.get('totalPhysicalMemory')) or gb(sum(x.get('size') or 0 for x in a.get('physicalMemory') or []))
        return {'name': d['name'], 'user': re.sub(r'^.*\\', '', d['user'] or ''), 'type': d['type'], 'os': d['os'], 'build': _build(d['os']), 'last': datum(d['lastSeen']), 'online': d['online'],
                'model': _model(s.get('manufacturer'), s.get('model')), 'cpu': next((x.get('name') for x in a.get('processors') or [] if x.get('name')), ''),
                'ram': mem, 'disk': gb(schijf.get('size')), 'free': gb(schijf.get('freespace')), 'bios': datum(bios.get('releaseDate')), 'serial': bios.get('serialNumber') or '',
                'warranty': datum(d.get('warranty')), 'created': datum(d.get('created')), 'w11': None, 'w11why': '', 'bron': 'Datto RMM'}
    with Draden(max_workers=5, thread_name_prefix='vervang') as ex:
        return list(ex.map(achtergrond_fn(een), mijn))


def _model(merk, model) -> str:
    merk = re.sub(r'(?i)\b(inc|corporation|corp|co\., ltd|computer|gmbh)\b\.?|,', '', str(merk or '')).strip()
    merk = {'hewlett-packard': 'HP', 'lenovo': 'Lenovo', 'dell': 'Dell', 'asustek': 'ASUS'}.get(merk.lower(), merk)
    model = str(model or '').strip()
    if re.search(r'to be filled|system product name|default string|^none$', model, re.I):
        model = ''
    return (model if merk and model.lower().startswith(merk.lower()) else f'{merk} {model}').strip()[:60]


def _intune_ctx(c: Ctx, comp: int, naam: str) -> Ctx | None:
    from .h_automatisering import _klant_openen
    from .h_omgevingen import tenant_van
    k = tenant_van(c.staat, comp, naam)
    return Ctx(c.staat, 'sa.vv', _klant_openen(c.staat, k['id'], k.get('name') or naam).id) if k and k.get('access') is not False else None


def _uit_intune(c: Ctx, comp: int, naam: str) -> list[dict]:
    cx = _intune_ctx(c, comp, naam)
    if not cx:
        return []
    velden = 'id,deviceName,operatingSystem,osVersion,model,manufacturer,serialNumber,userDisplayName,lastSyncDateTime,enrolledDateTime,totalStorageSpaceInBytes,freeStorageSpaceInBytes,managedDeviceOwnerType'
    dev = cx.g.all(f'/deviceManagement/managedDevices?$select={velden}&$top=500')
    try:
        from .h_win11 import geschikt
        w11 = geschikt(cx.g)
    except Exception as e:  # noqa: BLE001 - de meting staat niet overal aan
        log.info('Vervangingsrapport: Windows 11-meting niet gelezen: %s', str(e)[:120])
        w11 = {}
    uit = []
    for d in dev:
        soort = str(d.get('operatingSystem') or '').lower()
        if not ('windows' in soort or 'mac' in soort) or str(d.get('managedDeviceOwnerType') or '').lower() == 'personal':
            continue
        b = _build('', d.get('osVersion') or '')
        g = w11.get(d['id']) or {}
        uit.append({'name': d.get('deviceName') or '', 'user': d.get('userDisplayName') or '', 'type': 'Virtueel' if VIRTUEEL.search(str(d.get('model') or '')) else '',
                    'os': f"macOS {d.get('osVersion') or ''}" if 'mac' in soort else 'Windows 11' if b >= 22000 else 'Windows 10' if b else 'Windows', 'build': b, 'last': datum(d.get('lastSyncDateTime')), 'online': False,
                    'model': _model(d.get('manufacturer'), d.get('model')), 'cpu': '', 'ram': None, 'disk': gb(d.get('totalStorageSpaceInBytes')), 'free': gb(d.get('freeStorageSpaceInBytes')), 'bios': None,
                    'serial': d.get('serialNumber') or '', 'warranty': None, 'created': datum(d.get('enrolledDateTime')), 'w11': g.get('ok'), 'w11why': g.get('why') or '', 'bron': 'Intune'})
    return uit


def samen(datto: list[dict], intune: list[dict]) -> list[dict]:
    """Dezelfde computer een keer: op serienummer, anders op naam. Datto weet de hardware, Intune de gebruiker en of Windows 11 kan."""
    per_serie = {x['serial'].lower(): x for x in datto if len(x['serial']) > 4}
    per_naam = {x['name'].lower(): x for x in datto}
    uit = list(datto)
    for i in intune:
        d = per_serie.get(i['serial'].lower()) if i['serial'] else None
        d = d or per_naam.get(i['name'].lower())
        if not d:
            uit.append(i)
            continue
        for k in ('model', 'disk', 'free', 'build'):
            d[k] = d[k] or i[k]
        d['user'] = i['user'] or d['user']
        d.update(w11=i['w11'], w11why=i['w11why'], last=max((x for x in (d['last'], i['last']) if x), default=None), created=min((x for x in (d['created'], i['created']) if x), default=None))
    return uit


# ---------------------------------------------------------------- oordeel
def _nl(d: date) -> str:
    return f'{d.day}-{d.month}-{d.year}'


def beoordeel(d: dict, jaren: int = 5, nu: date | None = None) -> dict:
    """{state, reasons: [{t: kort, d: uitleg}], tips: [...], age, ageText, cpu}. jaren = vanaf welke leeftijd vervanging in beeld komt."""
    nu = nu or date.today()
    p = processor(d['cpu'])
    os_, server = str(d['os'] or ''), 'server' in str(d['os'] or '').lower()
    virt = bool(VIRTUEEL.search(f"{d['model']} {d['type']}"))
    nu_r, plan_r, bij_r, tips = [], [], [], []
    r = lambda t, u: {'t': t, 'd': u}  # noqa: E731
    # leeftijd
    leeft, tekst = None, 'onbekend'
    if not virt:
        grens = max((nu - x).days / 365.25 for x in (d['bios'], d['created'], nu) if x)
        if p['year']:
            leeft = max(nu.year - p['year'], int(grens))
            tekst = f'± {leeft} jaar' if leeft else 'nieuw'
        elif grens >= 1:
            leeft, tekst = int(grens), f'minstens {int(grens)} jaar'
    bewijs = f"De processor ({p['name']}) is een model uit ongeveer {p['year']}." if p['year'] and leeft == nu.year - p['year'] else f"Gemeten aan de hand van de oudste datum die wij van deze {'server' if server else 'computer'} kennen."
    if leeft is not None and leeft >= jaren:
        wat = 'server' if server else 'computer'
        if leeft >= jaren + 2:
            nu_r.append(r(f'Te oud: {tekst}', f'{bewijs} Bij deze leeftijd neemt de kans op een defect toe en zijn onderdelen moeilijker te krijgen. Valt de {wat} uit, dan ligt het werk stil.'))
        else:
            plan_r.append(r(f'Nadert het einde van de levensduur: {tekst}', f'{bewijs} Een zakelijke {wat} gaat gemiddeld ongeveer {jaren} jaar mee. Door nu te plannen voorkomt u dat vervanging op een ongelukkig moment moet.'))
    # Windows
    if server:
        j = next((x for x in SERVER if x in os_), '')
        eind = date.fromisoformat(SERVER[j]) if j else None
        if eind and eind <= nu:
            nu_r.append(r(f'Windows Server {j} wordt niet meer ondersteund', f'Microsoft levert sinds {_nl(eind)} geen gewone beveiligingsupdates meer. Nieuwe lekken blijven open staan, juist op de plek waar uw bedrijfsgegevens staan.'))
        elif eind and (eind - nu).days < 400:
            (nu_r if (eind - nu).days < 120 else plan_r).append(r(f'Ondersteuning van Windows Server {j} stopt op {_nl(eind)}', 'Daarna komen er geen beveiligingsupdates meer. Overstappen kost voorbereiding, dus begin op tijd.'))
    elif re.search(r'windows (xp|vista|7|8)', os_, re.I):
        nu_r.append(r('Windows-versie zonder beveiligingsupdates', 'Deze versie van Windows krijgt al jaren geen updates meer. De computer is daardoor kwetsbaar voor virussen en inbraak, en veel programma\'s werken er niet meer op.'))
    elif re.search(r'windows 10', os_, re.I) or 0 < d['build'] < 22000:
        if 'ltsc' in os_.lower():
            tips.append('Windows 10 LTSC: een speciale versie met een eigen einddatum; wij bespreken met u tot wanneer die nog voldoet.')
        elif d['w11'] is False or (d['w11'] is None and p['w11'] is False):
            nu_r.append(r('Kan niet naar Windows 11', f"Op deze computer staat Windows 10. Microsoft is op 14-10-2025 gestopt met de gewone beveiligingsupdates daarvoor. De computer voldoet niet aan de eisen van Windows 11{' (' + d['w11why'] + ')' if d['w11why'] else ': de processor is te oud'}, dus bijwerken kan niet."))
        else:
            zeker = d['w11'] or p['w11']
            bij_r.append(r('Overstappen naar Windows 11', 'Microsoft is op 14-10-2025 gestopt met de gewone beveiligingsupdates voor Windows 10. ' + ('Deze computer is geschikt voor Windows 11; bijwerken is genoeg.' if zeker else 'Wij controleren eerst of deze computer Windows 11 aankan.')))
    elif d['build'] >= 22000:
        from .h_compliance import WINDOWS
        if p['w11'] is False:
            plan_r.append(r('Windows 11 draait hier zonder ondersteuning', 'De processor staat niet op de lijst van Microsoft voor Windows 11. Nieuwe versies kunnen daardoor geweigerd worden.'))
        w = WINDOWS.get(d['build'])
        if w and date.fromisoformat(w[2 if 'enterprise' in os_.lower() else 1]) < nu:
            bij_r.append(r(f'{w[0]} krijgt geen updates meer', 'Deze versie van Windows 11 is te oud. Wij kunnen hem bijwerken naar de nieuwste versie; vervangen is daarvoor niet nodig.'))
    elif m := re.search(r'mac ?os[^\d]*(\d+)', os_, re.I):
        if 10 <= int(m[1]) < 14:
            bij_r.append(r(f'Verouderde macOS-versie ({m[1]})', 'Apple levert alleen voor de nieuwste versies beveiligingsupdates. Wij controleren of deze Mac nog bijgewerkt kan worden.'))
    # geheugen, schijf, garantie
    if not virt and not server and d['ram'] and d['ram'] < 7:
        plan_r.append(r(f"Weinig werkgeheugen ({round(d['ram'])} GB)", 'Met Teams, Outlook en een browser tegelijk open is 16 GB tegenwoordig gebruikelijk. Met minder dan 8 GB wordt de computer merkbaar traag.'))
    if d['disk'] and d['free'] is not None and d['free'] / d['disk'] < 0.1:
        tips.append(f"De schijf is bijna vol ({round(d['free'])} GB vrij van {round(d['disk'])} GB).")
    if d['warranty'] and d['warranty'] < nu and not virt:
        g = r(f"Garantie verlopen op {_nl(d['warranty'])}", 'Bij een defect zijn de reparatiekosten voor uw rekening en is er geen gegarandeerde reparatietijd.')
        (nu_r if nu_r else plan_r if plan_r else tips).append(g if nu_r or plan_r else g['t'] + '.')
    stil = (nu - d['last']).days if d['last'] and not d['online'] else 0
    if stil > WEG_DAGEN:
        st, redenen = 'weg', [r(f'Al {stil} dagen niet gezien', 'Deze computer heeft al lang geen contact gemaakt. Is hij nog in gebruik? Zo niet, dan halen wij hem uit het beheer.')]
    elif nu_r:
        st, redenen = 'nu', nu_r + plan_r + bij_r
    elif plan_r:
        st, redenen = 'plan', plan_r + bij_r
    elif bij_r:
        st, redenen = 'bij', bij_r
    elif not os_ or (leeft is None and not virt and not d['cpu'] and not d['model']):
        st, redenen = 'onb', [r('Te weinig gegevens', 'Van deze computer zijn het model en de leeftijd niet bekend.')]
    else:
        st, redenen = 'ok', []
    return {'state': st, 'reasons': redenen, 'tips': tips, 'age': leeft, 'ageText': 'virtueel' if virt else tekst, 'cpu': p['name'], 'kind': 'server' if server else 'computer', 'virtual': virt}


def _windows(d: dict) -> str:
    """'Windows 11 24H2' uit de build, anders de naam zonder toevoegingen."""
    from .h_compliance import WINDOWS
    if 'server' not in d['os'].lower() and d['build'] in WINDOWS:
        return WINDOWS[d['build']][0] + (' LTSC' if 'ltsc' in d['os'].lower() else '')
    return re.sub(r'\s*\d+\.\d+\.\d+.*$', '', re.sub(r'^Microsoft\s+', '', d['os'])).strip()[:40] or 'onbekend'


VOLG = {'nu': 0, 'plan': 1, 'bij': 2, 'onb': 3, 'weg': 4, 'ok': 5}


def lijst(ruw: list[dict], jaren: int = 5, oordeel: dict | None = None) -> list[dict]:
    uit = []
    for d in ruw:
        b = beoordeel(d, jaren)
        if (oordeel or {}).get(d['name']) in VOLG and oordeel[d['name']] != b['state']:
            b.update(state=oordeel[d['name']], own=True)
        uit.append({'name': d['name'], 'user': d['user'], 'model': d['model'], 'os': _windows(d), 'ram': round(d['ram']) if d['ram'] else None, 'disk': round(d['disk']) if d['disk'] else None,
                    'warranty': _nl(d['warranty']) if d['warranty'] else '', 'last': _nl(d['last']) if d['last'] else '', **b})
    return sorted(uit, key=lambda x: (VOLG[x['state']], -(x['age'] or 0), x['name'].lower()))


# ---------------------------------------------------------------- API
def _haal(c: Ctx, j: dict) -> None:
    comp, naam = j['companyId'], j['company']

    def stap(t: str, deel: float) -> None:
        j.update(step=t, pct=round(10 + 80 * deel))
    fouten = []
    datto: list = []
    intune: list = []
    try:
        j.update(step='Computers opzoeken in Datto RMM', pct=5)
        datto = _uit_datto(comp, naam, stap)
    except Exception as e:  # noqa: BLE001
        log.info('Vervangingsrapport, Datto: %s', e)
        fouten.append(f'Datto RMM: {str(e)[:160]}')
    try:
        j.update(step='Aanvullen uit Intune', pct=92)
        intune = _uit_intune(c, comp, naam)
    except Exception as e:  # noqa: BLE001
        log.info('Vervangingsrapport, Intune: %s', e)
        if not datto:
            fouten.append(f'Intune: {str(e)[:160]}')
    j.update(devices=samen(datto, intune), errors=fouten, busy=False, pct=100, at=datetime.now().strftime('%d-%m-%Y %H:%M'), t=time.time())


def _antwoord(j: dict | None, b: dict) -> dict:
    if not j:
        return {'busy': False, 'ready': False}
    jaren = _jaren(b)
    return {'busy': j['busy'], 'ready': not j['busy'], 'step': j['step'], 'pct': j['pct'], 'errors': j['errors'], 'at': j['at'], 'company': j['company'], 'years': jaren,
            'devices': [] if j['busy'] else lijst(j['devices'], jaren, b.get('verdict'))}


def _jaren(b: dict) -> int:
    try:
        return max(3, min(8, int(b.get('years') or 5)))
    except (TypeError, ValueError):
        return 5


@api('sa.vv.start')
def sa_vv_start(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies eerst een klant.')
    comp = int(b['companyId'])
    with _lock:
        j = _JOBS.get(comp)
        if j and (j['busy'] or (not b.get('fresh') and j['devices'] and time.time() - j['t'] < VERS)):
            return _antwoord(j, b)
        j = _JOBS[comp] = {'companyId': comp, 'company': str(b.get('company') or ''), 'busy': True, 'step': 'Beginnen', 'pct': 1, 'errors': [], 'devices': [], 'at': '', 't': time.time()}
    sub = Ctx(c.staat, 'sa.vv', None)

    def werk() -> None:
        try:
            _haal(sub, j)
        except Exception as e:  # noqa: BLE001
            log.exception('Vervangingsrapport')
            j.update(busy=False, pct=100, errors=[str(e)[:200]])
    threading.Thread(target=werk, daemon=True, name='vervangrapport').start()
    return _antwoord(j, b)


@api('sa.vv.stand')
def sa_vv_stand(c: Ctx, b: dict) -> dict:
    return _antwoord(_JOBS.get(int(b['companyId'])), b)


@api('sa.vv.pdf')
def sa_vv_pdf(c: Ctx, b: dict) -> dict:
    from .h_projectklant import _ik, _justdata, _openen
    from .h_vervanging_pdf import maak_pdf
    _zet_auth(c)
    j = _JOBS.get(int(b['companyId']))
    if not j or j['busy']:
        raise ApiFout('Haal eerst de computers van deze klant op.')
    weg = {str(x) for x in b.get('skip') or []}
    dev = [x for x in lijst(j['devices'], _jaren(b), b.get('verdict')) if x['name'] not in weg]
    if not dev:
        raise ApiFout('Er staat geen enkele computer in het rapport.')
    p = re.sub(r'[€\s]', '', str(b.get('price') or 0))
    try:
        prijs = max(0.0, float(p if re.fullmatch(r'\d+\.\d{1,2}', p) else p.replace('.', '').replace(',', '.')))   # 1.250,00 en 950.50
    except ValueError:
        raise ApiFout('De richtprijs is geen geldig bedrag.') from None
    pdf = maak_pdf({'company': j['company'], 'at': j['at'], 'devices': dev, 'years': _jaren(b), 'intro': str(b.get('intro') or '').strip()[:3000], 'price': prijs}, _ik(c), _justdata())
    map_ = Path.home() / 'Downloads'
    map_ = map_ if map_.is_dir() else Path.home()
    naam = re.sub(r'[^\w\- ]', '', j['company']).strip().replace(' ', '-') or 'klant'
    pad, n = map_ / f'Computers-{naam}-{datetime.now():%Y-%m-%d}.pdf', 2
    while pad.exists():
        pad, n = map_ / f'Computers-{naam}-{datetime.now():%Y-%m-%d}-{n}.pdf', n + 1
    pad.write_bytes(pdf)
    c.L(f'Vervangingsrapport opgeslagen: {pad.name}')
    _openen(pad)
    return {'path': str(pad), 'name': pad.name}
