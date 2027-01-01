"""Datto EDR: zelf een bestand in quarantaine zetten en weer terugzetten.

De API van Datto EDR kan alleen bestanden terugzetten of verwijderen die Datto AV zelf heeft opgesloten (/api/QuarantinedFiles).
`POST /api/Agents/quarantineItem` is GEEN opdracht maar de melding van de agent dat er iets in quarantaine staat: nooit aanroepen,
dan lijkt een actief bestand opgesloten. Wel mag je in EDR eigen respons-extensies maken (Admin > Extensions, Lua) en die kennen
`hunt.response.quarantine(pad)` en `hunt.response.unquarantine(pad)` (github.com/KaseyaDEDR/extension-docs). De app zet eenmalig twee
extensies in EDR (`edr.quarantaine.inrichten`, app-beheerder) en start ze via dezelfde weg als de andere respons-acties (`edr.actie`).

Het script controleert zelf of het bestand echt weg of terug is en schrijft 'JUSTDATA-RESULTAAT: OK|MISLUKT ...'; zonder die regel
geldt een actie nooit als gelukt (`controle`). Welke bestanden zo zijn opgesloten staat in het gedeelde dossier ('quarantaine'):
EDR toont ze niet in zijn eigen lijst Quarantined files.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta

from . import h_edr as E
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import eis_beheerder

log = logging.getLogger('m365beheer')
Q_IN = 'Justdata Quarantine File'
Q_UIT = 'Justdata Unquarantine File'
EIGEN = (Q_IN, Q_UIT)
ARGS = {Q_IN: ['path'], Q_UIT: ['path']}

_KOP = r'''--[=[
name: %(naam)s
filetype: Infocyte Extension
type: Response
description: |
    %(uitleg)s
author: Justdata
guid: %(guid)s
created: 2026-12-16
updated: 2026-12-16

# Global variables
globals:

# Runtime arguments
args:
%(args)s

]=]

local function arg(naam, verplicht)
    local goed, w = pcall(function() return hunt.arg.string(naam, verplicht) end)
    if not goed or w == nil then
        goed, w = pcall(function() return hunt.arg(naam, verplicht) end)
    end
    if goed and w ~= nil then return tostring(w) end
    return ""
end

local function uitkomst(goed, tekst)
    local regel = "JUSTDATA-RESULTAAT: " .. (goed and "OK " or "MISLUKT ") .. tekst
    if goed then hunt.log(regel) else hunt.error(regel) end
    hunt.summary(regel)
end

local function hash(pad)
    local goed, w = pcall(function() return hunt.hash.sha256(pad) end)
    if goed and w then return string.lower(tostring(w)) end
    return ""
end

local function bestaat(pad)
    return hunt.fs.path_exists(pad) and true or false
end

local path = arg("path", true)
'''
_ARG = '''- %s:
    description: %s
    type: string
    required: %s'''

LUA_IN = _KOP % {
    'naam': Q_IN, 'guid': '5d0c1f0e-6f0b-4c55-9b1b-3f6d0a7e2c11',
    'uitleg': 'Zet een bestand in quarantaine (versleuteld opgesloten, kan niet meer starten). Terugzetten met ' + Q_UIT + '.',
    'args': _ARG % ('path', 'Volledig pad van het bestand', 'true')} + r'''
local function zelfde(a, b)
    if hunt.env.is_windows() then return string.lower(a) == string.lower(b) end
    return a == b
end

-- een lopend programma is vergrendeld: eerst de processen van precies dit bestand stoppen
local function stop_processen(pad)
    local n = 0
    local goed, lijst = pcall(function() return hunt.process.list() end)
    if not goed or not lijst then return 0 end
    for _, p in pairs(lijst) do
        local ok, pp = pcall(function() return p:path() end)
        if ok and pp and zelfde(tostring(pp), pad) then
            if pcall(function() hunt.process.kill_pid(p:pid()) end) then n = n + 1 end
        end
    end
    return n
end

if path == "" then
    uitkomst(false, "geen pad opgegeven")
elseif not bestaat(path) then
    uitkomst(false, "bestand niet gevonden: " .. path)
elseif not hunt.fs.is_file(path) then
    uitkomst(false, "dit is een map, geen bestand: " .. path)
else
    local sha = hash(path)
    hunt.log("JUSTDATA-SHA: " .. sha)
    local n = stop_processen(path)
    if n > 0 then
        hunt.log("Gestopte processen van dit bestand: " .. tostring(n))
        pcall(function() hunt.sleep(2) end)
    end
    local goed, r, fout = pcall(function() return hunt.response.quarantine(path) end)
    if goed and type(r) == "string" and r ~= "" then hunt.log("JUSTDATA-OPSLAG: " .. r) end
    if not bestaat(path) then
        uitkomst(true, "in quarantaine: " .. path)
    elseif goed and sha ~= "" and hash(path) ~= "" and hash(path) ~= sha then
        hunt.log("JUSTDATA-PLAATS: ter plaatse")
        uitkomst(true, "in quarantaine (op de plek zelf versleuteld): " .. path)
    else
        uitkomst(false, "het bestand staat er nog: " .. path .. " (" .. tostring(fout or r or "geen melding van de agent") .. ")")
    end
end
'''

LUA_UIT = _KOP % {
    'naam': Q_UIT, 'guid': 'a7b3f0c2-2f0e-4c0d-8d35-6f7a9e51d4b8',
    'uitleg': 'Zet een bestand dat met ' + Q_IN + ' is opgesloten terug op de oorspronkelijke plek.',
    'args': '\n'.join((_ARG % ('path', 'Oorspronkelijk pad van het bestand', 'true'), _ARG % ('opslag', 'Plek in de quarantaine (optioneel)', 'false'),
                       _ARG % ('sha', 'SHA-256 van het bestand (optioneel, ter controle)', 'false'),
                       _ARG % ('plaats', 'ter plaatse = op de plek zelf versleuteld (optioneel)', 'false')))} + r'''
local opslag = arg("opslag", false)
local sha = string.lower(arg("sha", false))
local ter_plaatse = arg("plaats", false) == "ter plaatse"

local function terug()
    if not bestaat(path) then return false end
    if sha ~= "" then return hash(path) == sha end
    return not ter_plaatse
end

if path == "" then
    uitkomst(false, "geen pad opgegeven")
elseif terug() and sha ~= "" then
    uitkomst(true, "het bestand stond al terug: " .. path)
elseif bestaat(path) and not ter_plaatse then
    uitkomst(false, "op deze plek staat inmiddels een ander bestand, niets overschreven: " .. path)
else
    local melding = ""
    local gelukt = false
    for _, pad in ipairs({path, opslag}) do
        if pad ~= "" and not gelukt then
            local goed, r, fout = pcall(function() return hunt.response.unquarantine(pad) end)
            gelukt = terug()
            if not gelukt then melding = tostring(fout or r or "geen melding van de agent") end
        end
    end
    if gelukt then
        uitkomst(true, "teruggezet: " .. path)
    elseif bestaat(path) and not ter_plaatse then
        uitkomst(false, "teruggezet, maar de inhoud wijkt af van het oorspronkelijke bestand: " .. path)
    else
        uitkomst(false, "het bestand is niet teruggezet: " .. path .. " (" .. melding .. ")")
    end
end
'''
SCRIPTS = {Q_IN: LUA_IN, Q_UIT: LUA_UIT}
UITLEG = {Q_IN: 'Zet een bestand in quarantaine (versleuteld, kan niet meer starten). Beheerd door Justdata beheer.',
          Q_UIT: 'Zet een bestand uit de quarantaine van Justdata beheer terug op zijn plek.'}

# bestanden waar Windows, macOS, Linux of de beveiliging zelf niet zonder kan
BESCHERMD = (r'^[a-z]:\\windows\\(system32|syswow64|winsxs|servicing|boot|systemapps)\\', r'^[a-z]:\\windows\\[^\\]+$', r'^[a-z]:\\[^\\]+\.sys$',
             r'^[a-z]:\\(program files( \(x86\))?|programdata)\\(datto|infocyte|centrastage|kaseya)',
             r'^/(bin|sbin|lib|lib64|usr|boot|etc|proc|sys|dev|system)/')


def controleer_pad(pad) -> str:
    """Volledig pad van een gewoon bestand, anders een duidelijke fout."""
    p = str(pad or '').strip().strip('"').strip()
    if not re.match(r'^([a-z]:\\[^<>"|?*:\r\n]+|/[^\r\n]+)$', p, re.I) or p.endswith(('\\', '/')) or re.search(r'(^|[\\/])\.\.([\\/]|$)', p):
        raise ApiFout('Geef het volledige pad van het bestand, bijvoorbeeld C:\\Users\\naam\\Downloads\\bestand.exe.' if not p else
                      f"'{p[:150]}' is geen volledig pad van een bestand. Vul het pad in zoals C:\\Users\\naam\\Downloads\\bestand.exe.")
    if any(re.search(r, p, re.I) for r in BESCHERMD):
        raise ApiFout(f'{p} hoort bij het besturingssysteem of bij de beveiliging zelf. In quarantaine zetten kan het apparaat onbruikbaar maken, '
                      'daarom doet de app dat niet. Isoleer het apparaat of stop het proces.')
    return p


def gereed() -> bool:
    namen = {e['name'] for e in E._respons_extensies()}
    return all(n in namen for n in EIGEN)


# ---------------------------------------------------------------- het dossier (wat is er zelf opgesloten)
def registreer(d: dict, x: dict) -> None:
    """Een gestarte actie in de eigen quarantainelijst zetten (aangeroepen terwijl het dossier wordt geschreven)."""
    pad = str((x.get('args') or {}).get('path') or '')
    lijst = d.setdefault('quarantaine', [])
    if x.get('extension') == Q_IN:
        lijst.append({'id': x['id'], 'host': x.get('host') or '', 'agentId': x.get('agentId') or '', 'path': pad, 'alertIds': list(x.get('alertIds') or []),
                      'by': x.get('by') or '', 'at': x.get('at') or '', 'staat': 'bezig', 'sha': '', 'opslag': '', 'plaats': '', 'uit': '', 'fout': ''})
    elif x.get('extension') == Q_UIT:
        for i in lijst:
            if E._host(i.get('host')) == E._host(x.get('host')) and (i.get('agentId') or '') in ('', x.get('agentId') or i.get('agentId') or '') and str(i.get('path')).lower() == pad.lower() and i.get('staat') in ('bezig', 'in', 'onbekend', 'terug'):
                i['staat'], i['uit'], i['fout'] = 'terug', x['id'], ''


def _regel(uit: str, naam: str) -> str:
    m = re.search(rf'JUSTDATA-{naam}:[ \t]*([^\r\n"]*)', str(uit or '').replace('\\r', '').replace('\\n', '\n'))
    return m.group(1).replace('\\\\', '\\').strip() if m else ''


def _zin(t: str) -> str:
    t = t.strip()
    return t[:1].upper() + t[1:]   # niet capitalize(): dat maakt het pad klein


def controle(st: dict) -> dict:
    """EDR meldt alleen dat het script is uitgevoerd: de uitkomst staat in de regel JUSTDATA-RESULTAAT."""
    r = _regel(st.get('output'), 'RESULTAAT')
    if r.startswith('OK'):
        return {**st, 'state': 'klaar', 'status': 'gecontroleerd op het apparaat', 'message': _zin(r[2:])}
    if r.startswith('MISLUKT'):
        return {**st, 'state': 'mislukt', 'status': 'niet gelukt', 'message': _zin(r[7:])}
    if st.get('state') == 'klaar':
        return {**st, 'state': 'onbekend', 'status': 'uitgevoerd, maar EDR gaf geen bevestiging', 'message': 'Controleer op het apparaat of het bestand weg of terug is.'}
    return st


def gelijk(d: dict) -> dict:
    """De eigen quarantainelijst gelijkzetten met de uitkomst van de acties (ook als een collega met een oudere versie de stand schreef)."""
    lijst = [i for i in d.get('quarantaine') or [] if isinstance(i, dict)]
    if not lijst:
        return d
    per = {x.get('id'): x for x in d.get('acties') or [] if isinstance(x, dict) and x.get('extension') in EIGEN}
    for i in lijst:
        y = per.get(i['id'] if i.get('staat') == 'bezig' else i.get('uit') if i.get('staat') == 'terug' else None)
        if not y or y.get('state') in (None, 'bezig'):
            continue
        st = controle(y)
        if i['staat'] == 'bezig':
            i['staat'] = {'klaar': 'in', 'mislukt': 'mislukt'}.get(st['state'], 'onbekend')
            i['sha'], i['opslag'], i['plaats'] = (_regel(y.get('output'), k) for k in ('SHA', 'OPSLAG', 'PLAATS'))
            stand = 'opgesloten' if i['staat'] == 'in' else ''
        else:
            i['staat'] = 'eruit' if st['state'] == 'klaar' else 'in'
            stand = 'teruggezet' if i['staat'] == 'eruit' else 'opgesloten'
        i['fout'] = '' if st['state'] == 'klaar' else (st.get('message') or st.get('status') or '')
        for aid in i.get('alertIds') or []:
            if stand and aid in (d.get('alerts') or {}):
                d['alerts'][aid]['q'] = stand
    grens = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
    d['quarantaine'] = [i for i in lijst if i.get('staat') not in ('eruit', 'mislukt') or str(i.get('at') or '9') >= grens]
    return d


STAND = {'bezig': 'wordt in quarantaine gezet (wacht op de agent)', 'in': 'in quarantaine (via Justdata beheer)', 'terug': 'terugzetten aangevraagd (wacht op de agent)',
         'onbekend': 'niet bevestigd: controleer het apparaat'}


def lijst_van(host: str, a: dict | None = None, agent_id: str = '') -> list[dict]:
    """De zelf opgesloten bestanden van een apparaat, in de vorm van de quarantainelijst van Datto EDR. Met agent_id: niet die van een
    andere computer met dezelfde naam."""
    try:
        eigen = E._dossier().get('quarantaine') or []
        ander = {g['id'] for g in E._agents()} - {agent_id} if agent_id and eigen else set()
    except ApiFout:
        return []
    pad = str((a or {}).get('path') or '').lower()
    uit = []
    for i in eigen:
        if i.get('staat') not in STAND or E._host(i.get('host')) != E._host(host) or i.get('agentId') in ander:
            continue
        uit.append({'id': 'jd:' + i['id'], 'path': i['path'], 'name': re.split(r'[\\/]', i['path'])[-1], 'threat': '', 'sha': i.get('sha') or '', 'at': i.get('at') or '',
                    'state': STAND[i['staat']] + (f". Vorige poging: {i['fout']}" if i.get('fout') else ''), 'alertId': '', 'alertName': '', 'agentId': i.get('agentId') or '',
                    'hostname': i.get('host') or '', 'own': True, 'canRestore': i['staat'] in ('in', 'onbekend'), 'canDelete': False,
                    'alertMatch': bool(a and (a.get('id') in (i.get('alertIds') or []) or (pad and pad == i['path'].lower())))})
    return uit


def terug(c: Ctx, ids: list[str], alert_ids: list[str] | None = None) -> tuple[int, list[str]]:
    """Zelf opgesloten bestanden ('jd:<id>') terugzetten; geeft (aangevraagd, fouten)."""
    per = {i['id']: i for i in E._dossier(True).get('quarantaine') or []}
    e = E._extensie(Q_UIT)
    if not e:
        return 0, [GEEN]
    zoek = E.Agenten(E._agents())
    n, fouten = 0, []
    for i in (per.get(str(x).removeprefix('jd:')) for x in dict.fromkeys(ids)):
        if not i:
            fouten.append('dit bestand staat niet meer in de lijst')
            continue
        agent, reden = zoek.strikt(i['host'], i.get('agentId'))
        if i.get('staat') not in ('in', 'onbekend') or not agent:
            fouten.append(f"{i['path']}: " + (reden if not agent else 'er loopt al een actie voor dit bestand'))
            continue
        args = {k: w for k, w in {'path': i['path'], 'opslag': i.get('opslag'), 'sha': i.get('sha'), 'plaats': i.get('plaats')}.items() if w}
        aids = list(dict.fromkeys((i.get('alertIds') or []) + list(alert_ids or [])))
        try:
            soort, ref, e2 = E._start_een_van(agent, e, args, aids)
        except ApiFout as fout:
            fouten.append(str(fout)[:200])
            continue
        E._actie_vastleggen(c, agent.get('hostname') or i['host'], agent, e2, args, ref, aids, None, soort)
        c.L(f"Datto EDR: {i['host']}: {i['path']} terugzetten uit quarantaine aangevraagd.")
        n += 1
        time.sleep(0.002)   # het actienummer is de tijd in ms
    return n, fouten


# ---------------------------------------------------------------- eenmalig inrichten
GEEN = ("Datto EDR heeft hiervoor eenmalig twee eigen acties nodig. De app-beheerder voegt ze toe via 'In quarantaine zetten' bij een melding of "
        'apparaat, of bij Instellingen > Datto EDR.')
HANDMATIG = 'Voeg ze zelf toe in Datto EDR: Admin > Extensions > nieuwe Response-extensie, plak de tekst, sla op en zet Active aan.'


@api('edr.quarantaine.inrichten')
def edr_quarantaine_inrichten(c: Ctx, b: dict) -> dict:
    """Zet de twee eigen respons-extensies in Datto EDR (of werkt ze bij) en zet ze actief. Alleen de app-beheerder. Lukt het niet via de
    API, dan komen de scripts terug om ze met de hand toe te voegen."""
    _zet_auth(c)
    eis_beheerder(c)
    bestaand = {str(x.get('name') or '').strip(): x for x in E._alle('/api/extensions', None, None, 2000) if not x.get('deleted')}
    fouten = []
    for naam, script in SCRIPTS.items():
        body = {'name': naam, 'type': 'response', 'description': UITLEG[naam], 'body': script, 'active': True}
        if naam in bestaand:
            body['id'] = bestaand[naam]['id']
        try:
            E._req('POST', '/api/extensions', body=body, pogingen=1)
            log.info('Datto EDR: extensie %s %s', naam, 'bijgewerkt' if naam in bestaand else 'toegevoegd')
        except ApiFout as e:
            log.info('Datto EDR: extensie %s niet toegevoegd: %s', naam, e)
            fouten.append(f'{naam}: {e}')
    E._CACHE.pop('ext', None)
    ok = not fouten and gereed()
    if ok:
        c.L('Datto EDR: acties voor quarantaine toegevoegd (' + ' en '.join(EIGEN) + ').')
        return {'ok': True}
    return {'ok': False, 'error': ('; '.join(fouten)[:400] or 'De acties zijn toegevoegd maar staan nog niet aan.') + ' ' + HANDMATIG,
            'scripts': [{'name': n, 'body': s} for n, s in SCRIPTS.items()]}
