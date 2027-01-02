"""Android-tablets (v2.173): het merkprofiel (OEMConfig). Managed Home Screen heeft rechten nodig die Android niet via het kioskprofiel laat geven: over andere apps heen
tonen, systeeminstellingen wijzigen, wekkers en meldingen lezen. Zonder merkprofiel moet de medewerker die bij de eerste keer zelf toestaan.

Elk merk heeft daarvoor een eigen app (bij Samsung de Knox Service Plugin) met een eigen profiel in Intune. De app leest de velden uit de beschrijving die Microsoft bij die
app geeft (androidManagedStoreAppConfigurationSchemas) en zoekt ze op naam op: er wordt nooit een veldnaam verzonnen. Staat een veld er niet in, dan komt er geen profiel
en zegt de app dat het eenmalig met de hand moet.
Bron: learn.microsoft.com/intune/intune-service/configuration/oemconfig-managed-home-screen-permissions-android. niveau 'zeker' = daar beschreven, 'onbevestigd' = alleen door het merk
zelf beschreven (Lenovo), 'hand' = de app gaat mee, het profiel niet. Een merk is gekozen als zijn app verplicht is voor de tablets van de set; er is geen eigen administratie.
Android gebruikt per tablet maar een OEMConfig-profiel: staat er al een van iemand anders, dan vult de app dat aan. NIET getest op een echte tablet.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time

from .clients import ApiFout
from .h_intune import BETA, _probeer

log = logging.getLogger('m365beheer')
CONFIG = BETA + '/deviceAppManagement/mobileAppConfigurations'
SCHEMA = BETA + '/deviceManagement/androidManagedStoreAppConfigurationSchemas/'
MHS = 'com.microsoft.launcher.enterprise'
MHS_MELDING = MHS + '/com.microsoft.launcher.homescreen.next.model.notification.AppNotificationService'
RECHT = ('Appear on top', 'Change system settings', 'Alarms & Reminders')


def _wens_samsung() -> list:
    alg, app = 'Device-wide policies', 'Application management policies'
    return [((alg, 'Enable device policy controls'), True), ((alg, app, 'Enable application management controls'), True), ((alg, app, 'Enable permission controls'), True),
            (('Permission Controls',), [{('Permission Policy',): RECHT, ('Package Name',): MHS}, {('Permission Policy',): ('Notification access',), ('Package Name',): MHS_MELDING}])]


def _wens_zebra() -> list:
    rechten = ('SYSTEM_ALERT_WINDOW', 'ACCESS_NOTIFICATIONS')
    return [(('pkgConfig',), [{('packagePackageNameName',): MHS, ('packagePackageSigningCertifcate',): MHS_CERT,
                               ('packagePermissions',): [{('permissionName',): 'android.permission.' + r, ('permissionState',): '1'} for r in rechten]}])]


def _wens_lenovo() -> list:
    return [(('Enable Permissions for All Applications',), True), (('Enable Runtime Permission for All Applications',), True)]


MERKEN = {
    'samsung': {'naam': 'Samsung', 'app': 'Knox Service Plugin', 'pkg': 'com.samsung.android.knox.kpu', 'niveau': 'zeker', 'wens': _wens_samsung, 'hint': r'samsung|galaxy|\bsm-[a-z]\d'},
    'lenovo': {'naam': 'Lenovo', 'app': 'Lenovo OEMConfig', 'pkg': 'com.lenovo.oemconfig.rel', 'niveau': 'onbevestigd', 'wens': _wens_lenovo, 'deels': True, 'hint': r'lenovo|thinksmart|\btab [mpk]\d|\btb-?\w*\d'},
    'zebra': {'naam': 'Zebra', 'app': 'Zebra OEMConfig', 'pkg': 'com.zebra.oemconfig.release', 'niveau': 'zeker', 'wens': _wens_zebra, 'hint': r'zebra|\b(tc|et|mc)\d{2}'},
    'honeywell': {'naam': 'Honeywell', 'app': 'Honeywell UEMConnect', 'pkg': 'com.honeywell.oemconfig', 'niveau': 'hand', 'wens': None, 'hint': r'honeywell|\b(ct|eda|cn|ck)\d{2}'},
}
PAKKETTEN = {m['pkg']: k for k, m in MERKEN.items()}


def herken(tekst) -> str:
    """Merk uit een merknaam of modelnummer ('SM-X210', 'Lenovo Tab M11'); '' = geen merk met een eigen profiel."""
    t = str(tekst or '').lower()
    return next((k for k, m in MERKEN.items() if re.search(m['hint'], t)), '')


def keur(l) -> list | None:
    return None if l is None else [k for k in MERKEN if k in l]


def definitie() -> list[dict]:
    return [{'v': k, 'l': m['naam'], 'app': m['app'], 'niveau': m['niveau'], 'hint': m['hint']} for k, m in MERKEN.items()]


# ---------------------------------------------------------------- de beschrijving van de velden
class Mist(Exception):
    """Een veld staat niet in de beschrijving van het merk."""


def _kaal(t) -> str:
    return re.sub(r'[^a-z0-9]', '', str(t or '').lower())


class Boom:
    """De velden van een OEMConfig-app. Microsoft geeft een platte lijst met per veld de plek van zijn bovenliggende veld."""

    def __init__(self, schema: dict):
        velden = [v for v in schema.get('nestedSchemaItems') or schema.get('schemaItems') or [] if v.get('schemaItemKey')]
        op = {v.get('index'): v for v in velden if v.get('index') is not None}
        self.kind: dict = {}
        for v in velden:
            o = op.get(v.get('parentIndex'))
            boven = id(o) if o is not None and o is not v and o.get('dataType') in ('bundle', 'bundleArray') else 0
            self.kind.setdefault(boven, []).append(v)
        try:
            self.voorbeeld = json.loads(base64.b64decode(schema.get('exampleJson') or '') or '{}')
        except ValueError:
            self.voorbeeld = {}

    def zoek(self, onder: dict | None, label: str) -> list[dict]:
        """De keten van velden tot en met het veld met deze naam, zo hoog mogelijk in de boom."""
        doel, rij, half = _kaal(label), [[v] for v in self.kind.get(id(onder) if onder else 0, [])], None
        while rij:
            keten = rij.pop(0)
            v = keten[-1]
            namen = (_kaal(v.get('displayName')), _kaal(v.get('schemaItemKey')))
            if v.get('dataType') != 'hidden':
                if doel in namen:
                    return keten
                half = half or (keten if namen[0].startswith(doel) else None)
            if len(keten) < 8:
                rij += [keten + [x] for x in self.kind.get(id(v), [])]
        if half:
            return half
        raise Mist(label)

    def _tussen(self, lijst: dict) -> dict | None:
        """De bundel die in een lijst alleen het model van een regel is; in het profiel vervalt die laag, tenzij het voorbeeld van het merk hem laat staan."""
        k = self.kind.get(id(lijst), [])
        return k[0] if len(k) == 1 and k[0].get('dataType') == 'bundle' else None

    def _staat(self, lijst: dict, tussen: dict) -> bool:
        def loop(x) -> bool:
            if isinstance(x, list):
                return any(map(loop, x))
            if not isinstance(x, dict):
                return False
            if x.get('key') == lijst['schemaItemKey'] and any(p.get('key') == tussen['schemaItemKey'] for r in x.get('valueBundleArray') or [] for p in r.get('managedProperty') or []):
                return True
            return any(map(loop, x.values()))
        return loop(self.voorbeeld)

    def _regel(self, lijst: dict, props) -> list:
        """props(boven) maakt de velden van een regel; zo nodig komt de tussenlaag eromheen."""
        t = self._tussen(lijst)
        if not t:
            return props(lijst)
        return [{'key': t['schemaItemKey'], 'valueBundle': {'managedProperty': props(t)}}] if self._staat(lijst, t) else props(t)

    def _waarde(self, v: dict, w) -> dict:
        soort, keuzes = v.get('dataType'), v.get('selections') or []
        if isinstance(w, list):
            if soort != 'bundleArray':
                raise Mist(v.get('displayName'))
            return {'valueBundleArray': [{'managedProperty': self._regel(v, lambda boven, r=r: self.bouw(boven, list(r.items())))} for r in w]}
        if soort == 'bool':
            return {'valueBool': bool(w)}
        if soort == 'integer':
            return {'valueInteger': int(w)}
        if soort == 'multiselect' or isinstance(w, tuple):
            doel = [_kaal(x) for x in (w if isinstance(w, tuple) else (w,))]
            uit = [str(k.get('value')) for d in doel for k in keuzes if d in (_kaal(k.get('name')), _kaal(k.get('value')))]
            if not uit:
                raise Mist(v.get('displayName'))
            return {'valueStringArray': uit}
        if keuzes:
            aan = r'(enable|true|yes|on|grant|allow)' if w is True else re.escape(_kaal(w))
            k = next((k for k in keuzes if re.fullmatch(aan, _kaal(k.get('name'))) or re.fullmatch(aan, _kaal(k.get('value')))), None)
            if not k:
                raise Mist(v.get('displayName'))
            return {'valueString': str(k.get('value'))}
        if soort not in ('string', 'choice') or w is True:
            raise Mist(v.get('displayName'))
        return {'valueString': str(w)}

    def _zet(self, props: list, keten: list, w) -> None:
        v, rest = keten[0], keten[1:]
        e = next((x for x in props if x['key'] == v['schemaItemKey']), None)
        if e is None:
            e = {'key': v['schemaItemKey']}
            props.append(e)
        if not rest:
            e.update(self._waarde(v, w))
        elif v.get('dataType') == 'bundle':
            self._zet(e.setdefault('valueBundle', {'managedProperty': []})['managedProperty'], rest, w)
        else:
            binnen = e.setdefault('valueBundleArray', [{'managedProperty': []}])[0]['managedProperty']
            t = self._tussen(v)
            self._zet(binnen, rest[1:] if t is rest[0] and len(rest) > 1 and not self._staat(v, t) else rest, w)

    def bouw(self, boven: dict | None, wensen: list, deels: bool = False) -> list[dict]:
        """Wensen [(namen van de velden, waarde)] -> velden voor het profiel. deels: wat er niet is, mag ontbreken, zolang er iets overblijft."""
        props: list = []
        for pad, w in wensen:
            try:
                keten: list = []
                for label in pad:
                    keten += self.zoek(keten[-1] if keten else boven, label)
                self._zet(props, keten, w)
            except Mist:
                if not deels:
                    raise
        if deels and not props:
            raise Mist(str(wensen[0][0]))
        return props


# ---------------------------------------------------------------- profiel lezen en samenvoegen
def _inhoud(cfg: dict) -> dict:
    try:
        return json.loads(base64.b64decode(cfg.get('payloadJson') or '') or '{}')
    except ValueError:
        return {}


def _code(pkg: str, props: list, basis: dict | None = None) -> str:
    return base64.b64encode(json.dumps({'kind': 'androidenterprise#managedConfiguration', 'productId': 'app:' + pkg, **(basis or {}), 'managedProperty': props}, ensure_ascii=False).encode()).decode()


def samen(oud: list, nieuw: list) -> list:
    """Onze velden in een bestaand profiel zetten; al het andere blijft staan. Een eerdere regel over Managed Home Screen vervalt."""
    uit = [dict(x) for x in oud]
    for n in nieuw:
        o = next((x for x in uit if x.get('key') == n['key']), None)
        if o is None:
            uit.append(n)
        elif 'valueBundle' in n and isinstance(o.get('valueBundle'), dict):
            o['valueBundle'] = {**o['valueBundle'], 'managedProperty': samen(o['valueBundle'].get('managedProperty') or [], n['valueBundle']['managedProperty'])}
        elif 'valueBundleArray' in n:
            o['valueBundleArray'] = [r for r in o.get('valueBundleArray') or [] if MHS not in json.dumps(r)] + n['valueBundleArray']
        else:
            o.clear()
            o.update(n)
    return uit


def _regelt(key: str, cfg: dict) -> bool:
    return MHS in json.dumps(_inhoud(cfg)) or key == 'lenovo' and bool(_inhoud(cfg).get('managedProperty'))


def ophalen(c) -> list | None:
    """Alle merkprofielen van de klant; None = niet te lezen (dan zegt de app er ook niets over)."""
    try:
        l = [x for x in c.g.all(CONFIG + '?$expand=assignments') if str(x.get('packageId') or '').removeprefix('app:') in PAKKETTEN]
        return [x if x.get('payloadJson') else {**x, **{k: w for k, w in (c.g.get(f"{CONFIG}/{x['id']}") or {}).items() if k == 'payloadJson'}} for x in l]
    except ApiFout as e:
        log.info('Merkprofielen niet gelezen: %s', e)
        return None


def _van(f: dict, key: str) -> list[dict]:
    return [x for x in f.get('oem') or [] if str(x.get('packageId') or '').removeprefix('app:') == MERKEN[key]['pkg']]


def _raakt(x: dict, doelen: set) -> bool:
    from . import h_tablets as T
    return bool((doelen | {('allDevicesAssignmentTarget', '', '')}) & {T._sleutel(t) for t in T._doelen(x)})


def _eigen(x: dict, key: str, naam: str) -> bool:
    from . import h_tablets as T
    return x.get('displayName') == f"{naam} {MERKEN[key]['naam']}" and str(x.get('description') or '').startswith(T.UITLEG)


def gekozen(f: dict, doelen: set) -> list[str]:
    from . import h_tablets as T
    alle = doelen | {('allDevicesAssignmentTarget', '', '')}
    return [k for k, m in MERKEN.items() for a in f['apps'] if a['pkg'] == m['pkg'] and any(x.get('intent') == 'required' and T._sleutel(T._doel(x)) in alle for x in a['assignments'])]


def stand(f: dict, doelen: set, tablets: list) -> list[dict]:
    """Per gekozen of gezien merk: regelt een profiel de rechten van Managed Home Screen al."""
    zelf, gezien = gekozen(f, doelen), {herken(t['model']) for t in tablets} - {''}
    uit = []
    for k, m in MERKEN.items():
        if k in zelf or k in gezien:
            p = next((x for x in _van(f, k) if _raakt(x, doelen) and _regelt(k, x)), None)
            uit.append({'key': k, 'naam': m['naam'], 'niveau': m['niveau'], 'gekozen': k in zelf, 'gezien': k in gezien, 'geregeld': bool(p) and k in zelf, 'profiel': (p or {}).get('displayName') or ''})
    return uit


def punten(l: list[dict]) -> list[dict]:
    uit = []
    for x in l:
        if not x['geregeld'] and x['niveau'] == 'hand':
            uit.append({'text': f"{x['naam']}-tablets: de rechten voor Managed Home Screen zijn niet vanzelf te geven. De medewerker staat ze bij de eerste keer zelf toe, of maak eenmalig een OEMConfig-profiel in Intune.", 'fix': False})
        elif not x['geregeld']:
            uit.append({'text': f"{x['naam']}-tablets: de rechten voor Managed Home Screen worden nog niet vanzelf gegeven. De medewerker krijgt er dan vragen over.", 'fix': True, 'merk': x['key']})
    return uit


# ---------------------------------------------------------------- zetten
def _schema(c, pkg: str, net_erbij: bool) -> dict:
    fout = None
    for i in range(5 if net_erbij else 1):   # bij een nieuwe app heeft Microsoft de beschrijving soms pas na een paar tellen
        if i:
            time.sleep(5)
        for naam in (pkg, 'app:' + pkg):
            try:
                s = c.g.get(SCHEMA + naam) or {}
                if s.get('nestedSchemaItems') or s.get('schemaItems'):
                    return s
            except ApiFout as e:
                if e.status not in (400, 404):
                    raise
                fout = e
    log.info('Geen beschrijving van %s: %s', pkg, fout)
    raise Mist(pkg)


def _toewijzen(c, cfg: dict, doelen: list) -> None:
    from . import h_klantstandaard as K, h_tablets as T
    K._nog_eens(lambda: c.g.post(f"{CONFIG}/{cfg['id']}/assign", {'assignments': [{'@odata.type': T.G + 'managedDeviceMobileAppConfigurationAssignment', 'target': t} for t in doelen]}))


def _een(c, key: str, naam: str, doelen: list, toew: list, f: dict, per: dict) -> str:
    from . import h_tablets as T
    m, soort = MERKEN[key], T.G + 'androidManagedStoreAppConfiguration'
    nieuw = m['pkg'] not in per
    app = _probeer(c, lambda: T._app_zeker(c, {'pkg': m['pkg'], 'name': m['app']}, per))
    _probeer(c, lambda: T._verplicht(c, app, doelen))
    zelf_doen = f"{m['naam']}: de app {m['app']} gaat mee, maar het profiel met de rechten maak je eenmalig zelf in Intune (Apps > Configuratie > OEMConfig)."
    if m['niveau'] == 'hand':
        return zelf_doen
    if f.get('oem') is None:
        return f"{m['naam']}: de bestaande merkprofielen zijn nu niet te lezen. Probeer het later opnieuw."
    set_ = {T._sleutel(t) for t in doelen}
    eigen = next((x for x in _van(f, key) if _eigen(x, key, naam)), None)
    ander = None if eigen else next((x for x in _van(f, key) if _raakt(x, set_)), None)
    if ander and _regelt(key, ander):
        return f"{m['naam']}: de rechten stonden al goed in het profiel '{ander.get('displayName')}'."
    try:
        props = Boom(_probeer(c, lambda: _schema(c, m['pkg'], nieuw))).bouw(None, m['wens'](), bool(m.get('deels')))
    except Mist as e:
        log.warning('Merkprofiel %s: veld niet gevonden: %s', key, e)
        return zelf_doen
    if ander:
        nu = _inhoud(ander)
        if ander.get('payloadJson') and not nu:
            return zelf_doen   # onleesbaar: nooit overschrijven
        _probeer(c, lambda: c.g.patch(f"{CONFIG}/{ander['id']}", {'@odata.type': soort, 'payloadJson': _code(m['pkg'], samen(nu.get('managedProperty') or [], props), nu)}))
        c.L(f"Merkprofiel '{ander.get('displayName')}' aangevuld met de rechten voor Managed Home Screen.")
        return f"{m['naam']}: het bestaande profiel '{ander.get('displayName')}' is aangevuld."
    if eigen:
        if _inhoud(eigen).get('managedProperty') != props:
            _probeer(c, lambda: c.g.patch(f"{CONFIG}/{eigen['id']}", {'@odata.type': soort, 'payloadJson': _code(m['pkg'], props)}))
        if {T._sleutel(T._doel(a)) for a in eigen.get('assignments') or []} != {T._sleutel(t) for t in toew}:
            _probeer(c, lambda: _toewijzen(c, eigen, toew))
    else:
        p = _probeer(c, lambda: c.g.post(CONFIG, {'@odata.type': soort, 'displayName': f"{naam} {m['naam']}", 'description': T.UITLEG, 'targetedMobileApps': [app['id']], 'packageId': 'app:' + m['pkg'],
                                                 'payloadJson': _code(m['pkg'], props), 'profileApplicability': 'androidDeviceOwner', 'roleScopeTagIds': ['0']}))
        try:
            _probeer(c, lambda: _toewijzen(c, p, toew))
        except ApiFout:
            c.g.delete(f"{CONFIG}/{p['id']}")
            raise
        c.L(f"Merkprofiel voor {m['naam']} gemaakt: Managed Home Screen krijgt zijn rechten vanzelf.")
    return '' if m['niveau'] == 'zeker' else f"{m['naam']}: het merkprofiel staat klaar. Microsoft beschrijft dit merk niet, dus controleer op de eerste tablet of er geen vragen over rechten komen."


def uitvoeren(c, merken: list | None, naam: str, doelen: list, toew: list, was: set, f: dict, per: dict) -> list[str]:
    """Merkprofielen gelijkzetten met de keuze. merken None = niet gewijzigd: dan gaat alleen een eigen profiel mee naar andere tablets. Een fout hier maakt de set zelf niet ongedaan."""
    from . import h_tablets as T
    uit, nu = [], gekozen(f, was) if was else []
    for k, m in MERKEN.items():
        eigen = next((x for x in _van(f, k) if _eigen(x, k, naam)), None)
        try:
            if merken is None:
                if k in nu and eigen and {T._sleutel(T._doel(a)) for a in eigen.get('assignments') or []} != {T._sleutel(t) for t in toew}:
                    _probeer(c, lambda: _toewijzen(c, eigen, toew))
                    _probeer(c, lambda m=m: T._verplicht(c, per[m['pkg']], doelen))
            elif k in merken:
                uit.append(_een(c, k, naam, doelen, toew, f, per))
            elif k in nu or eigen:
                if eigen:
                    _probeer(c, lambda eigen=eigen: c.g.delete(f"{CONFIG}/{eigen['id']}"))
                zelf = was | {T._sleutel(t) for t in doelen}
                if m['pkg'] in per and not any(x is not eigen and _raakt(x, zelf) for x in _van(f, k)):
                    a = per[m['pkg']]
                    _probeer(c, lambda a=a: T._zet_toewijzing(c, a, [t for t in a['assignments'] if T._sleutel(T._doel(t)) not in zelf]))
                c.L(f"Merkprofiel voor {m['naam']} weggehaald bij deze tablets.")
        except ApiFout as e:
            uit.append(f"{m['naam']}: het merkprofiel is niet gelukt, de rest van de set wel. {str(e)[:220]}")
            c.L(f"Merkprofiel voor {m['naam']} niet gelukt: {str(e)[:200]}")
    return [x for x in uit if x]


def hernoem(c, f: dict, van: str, naar: str) -> None:
    for k, m in MERKEN.items():
        for x in _van(f, k):
            if _eigen(x, k, van):
                _probeer(c, lambda x=x, m=m: c.g.patch(f"{CONFIG}/{x['id']}", {'@odata.type': x.get('@odata.type'), 'displayName': f"{naar} {m['naam']}"}))
                x['displayName'] = f"{naar} {m['naam']}"


def weg(c, f: dict, naam: str) -> None:
    for k in MERKEN:
        for x in _van(f, k):
            if _eigen(x, k, naam):
                _probeer(c, lambda x=x: c.g.delete(f"{CONFIG}/{x['id']}"))


# Openbaar certificaat waarmee Microsoft Managed Home Screen ondertekent (uit de handleiding van Microsoft); Zebra wil dat zien voordat het rechten geeft.
MHS_CERT = (
    'MIIHFjCCBP6gAwIBAgITMwAAADkjR9QgyFtFjgAAAAAAOTANBgkqhkiG9w0BAQsFADCBkDELMAkGA1UEBhMCVVMxEzARBgNVBAgTCldhc2hpbmd0b24xEDAOBgNVBAcTB1JlZG1vbmQxHjAcBgNVBAoTFU1pY3Jv'
    'c29mdCBDb3Jwb3JhdGlvbjE6MDgGA1UEAxMxTWljcm9zb2Z0IENvcnBvcmF0aW9uIFRoaXJkIFBhcnR5IE1hcmtldHBsYWNlIFBDQTAeFw0xNDEwMDExODU0NDlaFw0zNDAxMDExODU0NDlaMIHMMQswCQYDVQQG'
    'EwJVUzETMBEGA1UECBMKV2FzaGluZ3RvbjEQMA4GA1UEBxMHUmVkbW9uZDEeMBwGA1UEChMVTWljcm9zb2Z0IENvcnBvcmF0aW9uMS8wLQYDVQQLEyZNaWNyb3NvZnQgTmV4dCBTY3JlZW4gTG9jayBmb3IgQW5k'
    'cm9pZDFFMEMGA1UEAxM8TWljcm9zb2Z0IENvcnBvcmF0aW9uIFRoaXJkIFBhcnR5IE1hcmtldHBsYWNlIChEbyBOb3QgVHJ1c3QpMIICIjANBgkqhkiG9w0BAQEFAAOCAg8AMIICCgKCAgEAtxysoEo+wgNo9pYS'
    '1Cls986hU2LRvk26Xm1mCb1y04JIA/1lDBMSMiN1hzHZHtwkDB5yr9dm6lOgz8DceWybBgnmwpHVjjPNUmGL2M9ea7hdAunqoTPcEFvEJ5kaH1OAtCbtVYODt44j4rYeTKd67c/Hd6FlaY8RM2oFg2JcysQteVYR'
    'S1MLngG+z/gv3ZugoLcyNeKEIxn4pk/OkH62Z8NH+CCj4e4PUQrTkGkdDi536V0oYCCBF2V4xzzVpLghgpJWIN66t32DpQ3m6WRAh0EoPb0xrchxCY6j28iD7m2ETE/yqa1aOhSdcUQbsWJeuIvh296YJ26AVTd7'
    'huJTyZspNP2mqUq1Hr/9NULsU3dmhdrAe72a7WnNOOQYIMRmuHh9t0rOQ7tzBYLK7UxIKcuoKykpAG4ojV4rEdd0n3Eziia+nRBpHiVp1IAj+UYc/NRVVWa5lf7ApZlWwNi5oMGAgK+jANMsgFvDsVADwD67cpX8'
    '03cwsaHeMGZ+Hme5Y2ukooSp0B7ZuWR7mqzJ1wM64rfdyN/ugKyt6zfUiGhlXIaFd2p9XekH1TaJb1S6bbuuA7LjRuOaNJZd/0ZmevNKP3B/LdMzNTOaSz4dlcIq9hlx1Ym0DUecqjRoq1933YEyXs+tm9pRP3jC'
    '59V61HdiNpU/JuGzQWkRArUihxkCAwEAAaOCASkwggElMB0GA1UdDgQWBBSC7TJvJ8qHAreWrp9T6kfPHOwAmzAfBgNVHSMEGDAWgBSukeRgn5jAC98aC2vwVjMnR6zHxzBcBgNVHR8EVTBTMFGgT6BNhktodHRw'
    'Oi8vY3JsLm1pY3Jvc29mdC5jb20vcGtpL2NybC9wcm9kdWN0cy9NaWNDb3JUaGlQYXJNYXJQQ0FfMjAxMC0xMC0wNS5jcmwwYAYIKwYBBQUHAQEEVDBSMFAGCCsGAQUFBzAChkRodHRwOi8vd3d3Lm1pY3Jvc29m'
    'dC5jb20vcGtpL2NlcnRzL01pY0NvclRoaVBhck1hclBDQV8yMDEwLTEwLTA1LmNydDAMBgNVHRMBAf8EAjAAMBUGA1UdJQQOMAwGCisGAQQBgjdMAgEwDQYJKoZIhvcNAQELBQADggIBABzAtG3nkeNGxQAvsHVL'
    'NV5o50F/sOznsHrZJcFeDEtr2N06AJsPSmN/JQp7Tvh68xQj6+Ts3SGtEwZGGLNmjTDTSWbGz+Kl+YMxZKrcOTUsmmDeH/20e8UQhYpEn+4NiYWFNHeI/NfNmzAYSRum9MfSDNryy1j4K4plhZHgyIid+xnJVqfk'
    'viuIR7IErWrA3ysrqq2KV7Sc6i1UatuoLRtiaO8wm1GW35RofnRZKJ1B/GJMOAt/9emBxKJZJpUme/1Wp0xjSVBlqMLF3kmF6jVKuhUrdl2QLxpuOOPwxTKzSVW6d+4fmCW+L7pVW14WJRSvHI2Aqpnu6Qpr7qDL'
    'iT0n9JiJaIw1KCXzGdzN1Zzu3o1urLy3FmVo1lQcM4MXauJxgdifXi2cb5Uca8VVAHrov3rivVKc9oRgaGAjCQL785paWQ1xDOkuDt36ZPjXP+8Q8wkh+hLT/2uNAl9NUUttsKmZCE8/i5wZcJwOR/XbUMVKNTnm'
    'r7KsjVAAtCg/ThSaYYms1dkM7hcMhZKBhSM9n6Qi5rO4wShkBW+krlKLOpkXB0V2Z0F/yt7Lk45QwWOEYXStvQ3U4iMb/zhh95ofQONItwFPaAUqjGnfRrgEnbg/Y8d5zDLJgMarARyJ1bXLXQn5QJx4pA8XXWiA'
    'g3WpOyntvlH7SdH/meGFWhHX'
)
