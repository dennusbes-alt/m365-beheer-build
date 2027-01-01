// Bewaking > Patchbeheer: updates van alle werkplekken en servers van alle klanten. Overzicht (wat moet er gebeuren), klanten, werkplekken, servers,
// Windows 10 naar 11 en voortgang; een klik op een klant of computer opent een eigen pagina. Per klant lopen de werkplekken via Intune of Datto RMM,
// servers altijd via Datto RMM (h_winupdates, h_wubeheer, h_patchstand). Er verandert niets voordat je bevestigt.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Building2, CalendarClock, CheckCircle2, Download, KeyRound, LayoutDashboard, ListChecks, MonitorUp, RefreshCw, Search, Server, Settings2, Wrench, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal } from './overlays.jsx';
import { Btn, csv, Loading, norm, SearchBox, SubNav } from './ui.jsx';
import { BulkBalk, Filterbalk, Hero, KpiStrook, StatusPill, TeDoen, Uitlegblok, UitlegKnop, WbKeuze } from './Rijk.jsx';
import KlantFilter, { GEEN, past as pastKlant } from './KlantFilter.jsx';
import { dagNl, DattoKlaarzetten, ELIG, gezien, kortV, Ronde, ROUTE, Schema, Toepassen, VOLG } from './PatchDelen.jsx';
import { instellen, kl, klantActie, METHODE, pc, serverMoment, taak, taakActie, WAT } from './PatchInstellen.jsx';
import { Lijn, Mini, pct, Verdeling } from './PatchGrafiek.jsx';
import PatchLijst, { EXTRA, LEEG } from './PatchLijst.jsx';
import PatchKlant, { heeftTaak } from './PatchKlant.jsx';
import PatchDetail from './PatchDetail.jsx';

const servers = (n) => `${n} server${n === 1 ? '' : 's'}`;
const namen = (rij) => `${rij.slice(0, 4).map((x) => x.name).join(', ')}${rij.length > 4 ? ` en ${rij.length - 4} meer` : ''}`;
const zin = (t) => (t.endsWith('.') ? t : `${t}.`);
const standen = (rij) => rij.reduce((o, x) => ({ ...o, [x.status]: (o[x.status] || 0) + 1 }), {});

// ---------- overzicht ----------
function Overzicht({ d, alle, naar }) {
  const [uitleg, setUitleg] = useState(false);
  const pcs = alle.filter((x) => !x.server);
  const srv = alle.filter((x) => x.server);
  const ks = d.customers || [];
  const mee = ks.filter((r) => r.state !== 'nvt');
  const ok = (r) => r.filter((x) => x.status === 'ok').length;
  const s = (w) => srv.filter((x) => x.status === w);
  const ex = (rij, k) => rij.filter(EXTRA[k][1]);
  const met = (k) => ks.filter((r) => heeftTaak(r, k));
  const punt = (key, level, n, titel, tekst, knop, onClick) => n > 0 && { key, level, titel, tekst, knoppen: [{ l: knop, onClick }] };
  const pcA = pcs.filter((x) => x.status === 'behind');
  const stil = ks.filter((r) => r.ring && r.ring !== 'aan');
  const items = [
    punt('sa', 'err', s('behind').length, `${servers(s('behind').length)} ${s('behind').length === 1 ? 'mist' : 'missen'} beveiligingsupdates`, namen(s('behind')), 'Bekijken', () => naar('server', { status: 'behind' })),
    punt('sm', 'err', ex(srv, 'mislukt').length, `Installeren mislukt op ${servers(ex(srv, 'mislukt').length)}`, namen(ex(srv, 'mislukt')), 'Bekijken', () => naar('server', { extra: 'mislukt' })),
    punt('so', 'err', s('old').length, `${servers(s('old').length)} ${s('old').length === 1 ? 'krijgt' : 'krijgen'} geen gewone updates meer`, `${namen(s('old'))}. Plan vervanging of een upgrade.`, 'Bekijken', () => naar('server', { status: 'old' })),
    punt('sg', 'err', met('server').length, `Bij ${kl(met('server').length)} zijn de servers nog niet ingesteld`, namen(met('server')), 'Instellen', () => naar('klant', { wat: 'server' })),
    punt('ki', 'err', met('instellen').length, `Bij ${kl(met('instellen').length)} regelt niemand de updates van ${pc(met('instellen').reduce((n, r) => n + taak(r, 'instellen').n, 0))}`, namen(met('instellen')), 'Instellen', () => naar('klant', { wat: 'instellen' })),
    punt('pa', 'err', pcA.length, `${pc(pcA.length)} ${pcA.length === 1 ? 'loopt' : 'lopen'} achter`, namen(pcA), 'Bekijken', () => naar('pc', { status: 'behind' })),
    punt('sr', 'warn', s('reboot').length, `${servers(s('reboot').length)} ${s('reboot').length === 1 ? 'wacht' : 'wachten'} op een herstart`, namen(s('reboot')), 'Herstart plannen', () => naar('server', { status: 'reboot' })),
    punt('ss', 'warn', ex(srv, 'schijf').length, `Weinig schijfruimte op ${servers(ex(srv, 'schijf').length)}`, `${ex(srv, 'schijf').slice(0, 4).map((x) => `${x.name} (${Math.round(x.m.free)} GB)`).join(', ')}. Onder 5 GB kunnen updates niet worden geïnstalleerd.`, 'Bekijken', () => naar('server', { extra: 'schijf' })),
    punt('ri', 'warn', stil.length, `Updates via Intune staan stil bij ${kl(stil.length)}`, namen(stil), 'Bekijken', () => naar('klant', { stil: 'ja' })),
    punt('kl', 'warn', met('lezen').length, `Intune is niet te lezen bij ${kl(met('lezen').length)}`, namen(met('lezen')), 'Oplossen', () => naar('klant', { wat: 'lezen' })),
    punt('km', 'warn', met('methode').length, `Bij ${kl(met('methode').length)} lopen de updates nog niet via de gekozen weg`, namen(met('methode')), 'Bekijken', () => naar('klant', { wat: 'methode' })),
    punt('kd', 'warn', met('dubbel').length, `Dubbel beheerd bij ${kl(met('dubbel').length)}`, `${zin(namen(met('dubbel')))} Datto en Intune werken daar allebei bij.`, 'Bekijken', () => naar('klant', { wat: 'dubbel' })),
    punt('se', 'warn', ex(srv, 'eos').filter((x) => x.status !== 'old').length, `Ondersteuning stopt binnen een jaar op ${servers(ex(srv, 'eos').filter((x) => x.status !== 'old').length)}`, ex(srv, 'eos').filter((x) => x.status !== 'old').slice(0, 4).map((x) => `${x.name} (${dagNl(x.eos)})`).join(', '), 'Bekijken', () => naar('server', { extra: 'eos' })),
    punt('ph', 'info', ex(alle, 'dicht').length, `Er worden updates tegengehouden op ${ex(alle, 'dicht').length} ${ex(alle, 'dicht').length === 1 ? 'apparaat' : 'apparaten'}`, `${namen(ex(alle, 'dicht'))}. Geef ze vrij zodra het probleem is opgelost.`, 'Bekijken', () => naar(ex(pcs, 'dicht').length ? 'pc' : 'server', { extra: 'dicht' })),
    punt('pr', 'info', pcs.filter((x) => x.status === 'reboot').length, `${pc(pcs.filter((x) => x.status === 'reboot').length)} ${pcs.filter((x) => x.status === 'reboot').length === 1 ? 'wacht' : 'wachten'} op een herstart door de gebruiker`, '', 'Bekijken', () => naar('pc', { status: 'reboot' })),
    punt('su', 'info', s('unknown').length, `${servers(s('unknown').length)} nog niet gemeten`, 'De app controleert ze vanzelf zodra ze online zijn.', 'Bekijken', () => naar('server', { status: 'unknown' })),
    punt('w10', 'info', d.n.w10, `${pc(d.n.w10)} ${d.n.w10 === 1 ? 'heeft' : 'hebben'} nog Windows 10`, `${d.n.w11} ${d.n.w11 === 1 ? 'is' : 'zijn'} geschikt voor Windows 11.`, 'Inplannen', () => naar('w11', {})),
  ].filter(Boolean);
  return (
    <>
      <KpiStrook items={[
        { key: 'p', l: 'Werkplekken bij', n: pcs.length ? `${pct(ok(pcs), pcs.length)}%` : '-', s: `${ok(pcs)} van ${pcs.length}`, balk: pct(ok(pcs), pcs.length), onClick: () => naar('pc', {}) },
        { key: 's', l: 'Servers bij', n: srv.length ? `${pct(ok(srv), srv.length)}%` : '-', s: `${ok(srv)} van ${srv.length}`, balk: pct(ok(srv), srv.length), onClick: () => naar('server', {}) },
        { key: 'k', l: 'Klanten geregeld', n: mee.length ? `${pct(mee.filter((r) => r.state === 'ok').length, mee.length)}%` : '-', s: `${mee.filter((r) => r.state === 'ok').length} van ${mee.length}`, balk: pct(mee.filter((r) => r.state === 'ok').length, mee.length), onClick: () => naar('klant', {}) },
        { key: 'a', l: 'Loopt achter', n: pcA.length + s('behind').length, k: 'r', stil: !(pcA.length + s('behind').length), groep: true, onClick: () => naar(pcA.length ? 'pc' : 'server', { status: 'behind' }) },
        { key: 'h', l: 'Herstart nodig', n: alle.filter((x) => x.status === 'reboot').length, k: 'o', stil: !alle.some((x) => x.status === 'reboot'), onClick: () => naar(s('reboot').length ? 'server' : 'pc', { status: 'reboot' }) }]}
        rechts={<UitlegKnop open={uitleg} onClick={() => setUitleg(!uitleg)} />} />
      {uitleg && <Uitlegblok regels={[['Waarmee vergelijkt de app?', d.release ? `Werkplekken met de update van ${dagNl(d.release.release)}. Bij servers kijkt de app op de server zelf welke beveiligingsupdates ontbreken.` : 'Met de nieuwste versie die bij een van de klanten draait.'],
        ['Komt vanzelf', 'Patchbeheer staat aan en wacht bewust een paar dagen. Hier hoef je niets te doen.'], ['Loopt achter', 'De update had er al op moeten staan, of niemand regelt het. Hier moet iets gebeuren.'],
        ['Hoe vaak?', 'De app controleert servers elke dag en werkplekken buiten Intune elke week, zolang er ergens een app met directierechten open staat.']]} />}
      <div className="ptc-over">
        <TeDoen titel="Wat moet er gebeuren" items={items} max={9} leeg="Alle werkplekken en servers zijn bij." />
        <div>
          <section className="ptc-kaart"><h3>Verloop</h3><Lijn dagen={d.days || []} /></section>
          <section className="ptc-kaart"><h3>Werkplekken<em>{pcs.length}</em></h3><Verdeling tel={standen(pcs)} onKies={(status) => naar('pc', { status })} /></section>
          <section className="ptc-kaart"><h3>Servers<em>{srv.length}</em></h3><Verdeling tel={standen(srv)} onKies={(status) => naar('server', { status })} /></section>
        </div>
      </div>
    </>);
}

// ---------- klanten ----------
function Klanten({ d, st, alle, f, zet, open, herlaad, volg }) {
  const [sel, setSel] = useState(new Set());
  const rows = d.customers || [];
  const vast = st?.force?.bezig || st?.busy;
  const per = useMemo(() => { const o = {}; alle.forEach((x) => { const k = (o[x.orgKey] = o[x.orgKey] || { pc: {}, server: {} })[x.server ? 'server' : 'pc']; k[x.status] = (k[x.status] || 0) + 1; }); return o; }, [alle]);
  const rijen = useMemo(() => rows.filter((r) => (!f.wat || heeftTaak(r, f.wat)) && (!f.methode || (f.methode === 'geen' ? !r.set : r.method === f.methode)) && (!f.stil || (r.ring && r.ring !== 'aan')) && pastKlant(f.kf, r.key) && norm(r.name).includes(norm(f.q).trim())), [rows, f]);
  const gekozen = rijen.filter((r) => sel.has(r.key));
  const kan = gekozen.filter((r) => taak(r, 'instellen') || taak(r, 'server') || r.set);
  const doe = (r, a) => klantActie(r, a, { herlaad, volg });
  const knop = (r) => { const a = r.tasks[0] && taakActie(r.tasks[0]); if (!a || (a !== 'lezen' && !d.may)) return null;
    return <Btn s v={a === 'instellen' ? 'p' : ''} icon={{ instellen: Settings2, gdap: KeyRound, lezen: Wrench }[a]} disabled={vast} onClick={(e) => { e.stopPropagation(); doe(r, a); }}>{{ instellen: 'Instellen', gdap: 'GDAP-relatie', lezen: 'Herstellen' }[a]}</Btn>; };
  const cel = (r, s) => { const t = per[r.key]?.[s] || {}; const som = Object.values(t).reduce((a, b) => a + b, 0); return som ? <div className="ptc-cel"><Verdeling tel={t} klein /><small>{t.ok || 0} van {som} bij</small></div> : <span className="ptc-mu">geen</span>; };
  const deel = (r, s) => { const t = per[r.key]?.[s] || {}; const som = Object.values(t).reduce((a, b) => a + b, 0); return som ? (t.ok || 0) / som : 2; };
  const vakken = Object.entries(WAT).map(([k, [l, c]]) => ({ key: k, l, n: rows.filter((r) => heeftTaak(r, k)).length, k: c === 'mu' ? undefined : c, on: f.wat === k, onClick: () => zet({ wat: f.wat === k ? '' : k }) })).filter((x) => x.n || ['instellen', 'ok'].includes(x.key));
  return (
    <div className="ptc-lijst">
      <KpiStrook className="ptc-strook" label="Klanten per stand" items={[{ key: 'alle', l: 'Klanten', n: rows.length, onClick: () => zet({ wat: '', methode: '', stil: '', q: '', kf: GEEN }) }, ...vakken]} />
      <Filterbalk rechts={<><span className="ptc-mu">{rijen.length} van {rows.length}</span><Btn s icon={Download} disabled={!rijen.length} onClick={() => csv('patchbeheer-per-klant.csv', [['Klant', 'Werkplekken via', 'Patchmoment servers', 'Werkplekken', 'Werkplekken bijgewerkt', 'Komt vanzelf', 'Loopt achter', 'Windows 10', 'Servers', 'Servers bijgewerkt', 'Servers achter', 'Niemand regelt updates', 'Wat te doen'],
        ...rijen.map((r) => [r.name, r.set ? METHODE[r.method] || 'Intune, anders Datto RMM' : 'niet ingesteld', r.servers ? serverMoment(r.set?.server) : '', r.pcs, r.ok, r.plan, r.behind, r.w10, r.servers, r.srv.ok, r.srv.behind, r.by.geen, r.tasks.map((t) => t.text).join(' ') || 'In orde'])])}>CSV</Btn></>}>
        <SearchBox value={f.q} onChange={(q) => zet({ q })} placeholder="Zoek klant..." />
        <KlantFilter klanten={rows.map((r) => [r.key, r.name]).sort((a, b) => a[1].localeCompare(b[1], 'nl'))} value={f.kf} onChange={(kf) => { zet({ kf }); setSel(new Set()); }} />
        <WbKeuze label="Werkplekken via" leeg="Intune en Datto RMM" value={f.methode} onChange={(methode) => zet({ methode })} opties={[...Object.entries(METHODE), ['geen', 'Nog niet ingesteld']]} />
        {f.stil && <Btn s onClick={() => zet({ stil: '' })}>Alleen gepauzeerd: wissen</Btn>}
      </Filterbalk>
      <BulkBalk n={gekozen.length} wis={() => setSel(new Set())}>{d.may ? <Btn s v="p" icon={Settings2} disabled={!kan.length || vast} onClick={async () => { if (await instellen(kan, volg)) setSel(new Set()); }}>Patchbeheer instellen ({kan.length})</Btn> : <span>Alleen de directie kan patchbeheer instellen.</span>}</BulkBalk>
      <Schema rijen={rijen} sleutel={(r) => r.key} sorteer={['taak', 1]} leeg="Geen klanten met dit filter." onRij={open} gekozen={sel} kies={(ids, aan) => setSel((o) => { const x = new Set(o); ids.forEach((i) => (aan ? x.add(i) : x.delete(i))); return x; })}
        kolommen={[
          { k: 'name', l: 'Klant', w: (r) => r.name, c: (r) => <b>{r.name}</b> },
          { k: 'via', l: 'Werkplekken via', w: (r) => (r.set ? r.method || 'x' : 'zz'), c: (r) => <>{r.nvt ? <StatusPill k="mu">geen beheer</StatusPill> : r.set ? <StatusPill k="gb">{METHODE[r.method] || 'Automatisch'}</StatusPill> : <span className="ptc-mu">niet ingesteld</span>}{r.ring && r.ring !== 'aan' && <> <StatusPill k="o">{r.ring === 'pauze' ? 'gepauzeerd' : 'teruggedraaid'}</StatusPill></>}{r.servers > 0 && r.set?.server && r.set.server !== 'nee' && <small>servers {serverMoment(r.set.server)}</small>}</> },
          { k: 'pct', l: 'Werkplekken', w: (r) => deel(r, 'pc'), c: (r) => cel(r, 'pc') },
          { k: 'srv', l: 'Servers', w: (r) => deel(r, 'server'), c: (r) => cel(r, 'server') },
          { k: 'trend', l: '14 dagen', w: (r) => (r.trend?.length ? r.trend[r.trend.length - 1] : -1), c: (r) => <Mini rij={r.trend} /> },
          { k: 'taak', l: 'Wat moet er gebeuren', w: (r) => Object.keys(WAT).indexOf(r.state) * 10000 - (r.tasks[0]?.n || 0), c: (r) => <div className="wub-doe"><div>{r.tasks.length ? r.tasks.map((t) => <div key={t.kind}><StatusPill k={WAT[t.kind][1]}>{WAT[t.kind][0]}{t.n ? ` (${t.n})` : ''}</StatusPill></div>) : <StatusPill k={r.nvt ? 'mu' : 'g'}>{r.nvt ? 'Niet van toepassing' : 'In orde'}</StatusPill>}</div>{knop(r)}</div> }]} />
    </div>);
}

// ---------- Windows 10 naar 11 ----------
function Win11({ d, st, alle, past, open, laad, volg }) {
  const [f, setF] = useState({ q: '', kf: GEEN, elig: '' });
  const [sel, setSel] = useState(new Set());
  const zet = (x) => setF((o) => ({ ...o, ...x }));
  const w10 = useMemo(() => alle.filter((x) => x.w10), [alle]);
  const rijen = useMemo(() => w10.filter((x) => [x.name, x.user, x.org, x.model].some((y) => norm(y).includes(norm(f.q).trim())) && pastKlant(f.kf, x.orgKey) && (!f.elig || x.elig === f.elig)), [w10, f]);
  const gekozen = rijen.filter((x) => sel.has(x.id));
  const wel = gekozen.filter((x) => x.via11); const check = gekozen.filter((x) => x.check11);
  const wis = () => setSel(new Set());
  return (
    <div className="ptc-lijst">
      <KpiStrook className="ptc-strook" label="Geschikt voor Windows 11" items={[{ key: 'a', l: 'Windows 10', n: w10.length, onClick: () => zet({ elig: '' }) }, ...Object.entries(ELIG).map(([k, [l, c]]) => ({ key: k, l, n: w10.filter((x) => x.elig === k).length, k: c, on: f.elig === k, onClick: () => zet({ elig: f.elig === k ? '' : k }) }))]} />
      <div className="hint">Windows 10 krijgt geen gewone updates meer. Geschikte computers plan je hier in voor Windows 11. {d.auto && st?.measure?.busy ? `${st.measure.text || 'De app beoordeelt nu computers'}.` : ''}</div>
      {d.measureErrors?.length > 0 && <Msg kind="warn"><details><summary>Bij {kl(d.measureErrors.length)} kon de app het meten niet aanzetten in Intune. Over een week probeert de app het opnieuw.</summary>{d.measureErrors.map((e) => <div key={e.name}><b>{e.name}</b>: {e.text}</div>)}</details></Msg>}
      <Filterbalk rechts={<><span className="ptc-mu">{rijen.length} van {w10.length}</span><Btn s icon={Download} disabled={!rijen.length} onClick={() => csv('windows-10-naar-11.csv', [['Computer', 'Klant', 'Gebruiker', 'Model', 'Windows', 'Laatst gezien', 'Geschikt', 'Uitleg'], ...rijen.map((x) => [x.name, x.org, x.user, x.model, x.release, gezien(x), ELIG[x.elig]?.[0] || '', x.why11 || x.eligWhy])])}>CSV</Btn></>}>
        <SearchBox value={f.q} onChange={(q) => zet({ q })} placeholder="Zoek computer, gebruiker of klant..." />
        <KlantFilter klanten={[...new Map(w10.map((x) => [x.orgKey, x.org]))].sort((a, b) => a[1].localeCompare(b[1], 'nl'))} value={f.kf} onChange={(kf) => { zet({ kf }); wis(); }} />
        {d.may && <label className="chk"><input type="checkbox" checked={d.auto} onChange={async (e) => { const r = await act('wu.auto', { on: e.target.checked }); if (r) { await laad(); volg(); } }} /><span>Automatisch controleren</span></label>}
      </Filterbalk>
      <BulkBalk n={gekozen.length} wis={wis}>{d.may ? <><Btn s v="p" icon={CalendarClock} disabled={!wel.length || st?.force?.bezig} onClick={() => past('w11', wel.map((x) => x.id), wis)}>Upgrade inplannen ({wel.length})</Btn><Btn s icon={Search} disabled={!check.length || st?.force?.bezig} onClick={() => past('w11check', check.map((x) => x.id), wis)}>Controleren ({check.length})</Btn></> : <span>Alleen de directie kan upgrades inplannen.</span>}</BulkBalk>
      <Schema rijen={rijen} sorteer={['elig', 1]} gekozen={sel} onRij={open} kies={(ids, aan) => setSel((o) => { const x = new Set(o); ids.forEach((i) => (aan ? x.add(i) : x.delete(i))); return x; })} leeg={w10.length ? 'Niets gevonden met deze filters.' : 'Nergens meer Windows 10.'}
        kolommen={[{ k: 'name', l: 'Computer', w: (x) => x.name, c: (x) => <><b>{x.name}</b>{x.user && <small>{x.user}</small>}</> }, { k: 'org', l: 'Klant', w: (x) => x.org, c: (x) => x.org }, { k: 'model', l: 'Model', w: (x) => x.model, c: (x) => x.model || '-' },
          { k: 'elig', l: 'Windows 11', w: (x) => VOLG[x.elig], c: (x) => <><StatusPill k={ELIG[x.elig]?.[1]}>{ELIG[x.elig]?.[0]}</StatusPill>{x.eligWhy && <small>{x.eligWhy}</small>}</> },
          { k: 'via11', l: 'Inplannen', w: (x) => x.via11 || 'z', c: (x) => (x.via11 ? `Kan via ${ROUTE[x.via11]}` : <small>{x.why11}</small>) }, { k: 'days', l: 'Laatst gezien', w: (x) => (x.online ? -1 : x.days), c: (x) => gezien(x) }]} />
    </div>);
}

// ---------- scherm ----------
const KLEEG = { q: '', kf: GEEN, wat: '', methode: '', stil: '' };
export default function WinUpdates({ klanten }) {
  const [d, setD] = useState(null);
  const [st, setSt] = useState(null);
  const [tab, setTab] = useState('over');
  const [f, setF] = useState(LEEG);
  const [kf, setKf] = useState(KLEEG);
  const [pad, setPad] = useState([]);   // [{klant, tab}|{pc}]: geopende pagina's, de laatste is zichtbaar
  const [open, setOpen] = useState('');
  const [dicht, setDicht] = useState('');
  const timer = useRef(null);
  const leeft = useRef(true);
  const release = useRef('');
  const laad = async () => {
    try { const x = await api('wu.overzicht', { release: release.current }, { quiet: true }); if (leeft.current) { setD(x); setSt(x); } return x; } catch (e) { if (leeft.current) setD((o) => o || { error: e.message }); return null; }
  };
  const volg = async () => {   // zolang de app bezig is met ophalen, klaarzetten of een opdracht
    clearTimeout(timer.current);
    try {
      const x = await api('wu.stand', {}, { quiet: true });
      if (!leeft.current) return;
      setSt(x);
      if (x.busy || x.force.bezig) timer.current = setTimeout(volg, 1500);
      else { await laad(); if (leeft.current && (x.policy?.busy || x.measure?.busy || x.track?.busy)) timer.current = setTimeout(volg, x.track?.busy ? 8000 : 15000); }
    } catch { timer.current = setTimeout(volg, 4000); }
  };
  const ophalen = async () => {
    const x = await act('wu.start', { customers: (klanten || []).map((k) => ({ id: k.id, name: k.name, access: k.access !== false })) }, { nobusy: true });
    if (x) { setSt(x); timer.current = setTimeout(volg, 1200); }
  };
  useEffect(() => {
    leeft.current = true;
    laad().then((x) => { if (!x || !leeft.current) return; if (x.busy || x.force.bezig || x.policy?.busy || x.measure?.busy || x.track?.busy) volg(); else if (!x.ready) ophalen(); });
    return () => { leeft.current = false; clearTimeout(timer.current); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const loopt = (d?.rounds || []).some((r) => (r.lopend ?? r.n.bezig) && !r.cleaned);   // alleen zolang er Datto-jobs lopen
  useEffect(() => {
    if (tab !== 'voortgang' || !loopt) return undefined;
    const bij = () => api('wu.voortgang', {}, { quiet: true }).then(() => leeft.current && laad()).catch(() => {});
    bij();
    const t = setInterval(bij, 30000);
    return () => clearInterval(t);
  }, [tab, loopt]);
  const alle = useMemo(() => (d?.orgs || []).flatMap((o) => o.devices.map((x) => ({ ...x, org: o.name, orgKey: o.key }))), [d]);

  if (!d) return <div className="klanten breed"><Loading text="Patchbeheer laden..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="err">{d.error}</Msg><Btn icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Opnieuw proberen</Btn></div>;
  const bezig = st?.busy;
  const naar = (t, x) => { setPad([]); setTab(t); if (t === 'klant') setKf({ ...KLEEG, ...x }); else setF({ ...LEEG, ...x }); };
  const past = async (soort, ids, klaar) => {
    const r = await openModal((close) => <Toepassen soort={soort} ids={ids} d={d} close={close} />, { wide: true });
    if (!r) return;
    klaar?.();
    setOpen(r.id);
    setPad([]);
    setTab('voortgang');
    await laad();
    volg();
  };
  const forceer = (ids, klaar) => past('update', ids, klaar);
  const openPc = (x) => setPad((o) => [...o.filter((y) => y.klant), { pc: x.id }]);
  const openKlant = (r, t = '') => setPad([{ klant: r.key || r, tab: t }]);
  const top = pad[pad.length - 1];
  const detail = top?.pc && alle.find((x) => x.id === top.pc);
  const klant = top?.klant && (d.customers || []).find((r) => r.key === top.klant);
  const terug = () => setPad((o) => o.slice(0, -1));
  const pcs = alle.filter((x) => !x.server).length;
  const srv = alle.length - pcs;
  const uitslag = st?.force?.uitslag || [];
  const uid = uitslag.map((x) => x.name + x.text).join();
  const meldingen = (
    <>
      {st?.force?.bezig && <Msg kind="info"><span><b>Bezig met klaarzetten:</b> {st.force.klaar} van {st.force.totaal} {st.force.wat || 'computers'}{st.force.tekst ? ` (${st.force.tekst})` : ''}.</span></Msg>}
      {st?.force?.fout && <Msg kind="err">{st.force.fout}</Msg>}
      {uitslag.length > 0 && dicht !== uid && !st.force.bezig && <div className="wub-uitslag">{uitslag.map((x) => <div key={x.name}>{x.ok ? <CheckCircle2 size={17} color="#1b8a55" /> : <XCircle size={17} color="#c0392b" />}<span><b>{x.name}</b>: {x.text}</span></div>)}<Btn s onClick={() => setDicht(uid)}>Gelezen</Btn></div>}
      {!pad.length && <DattoKlaarzetten d={d} opnieuw={laad} />}
      {d.dattoError && <Msg kind="warn">Datto RMM: {d.dattoError}</Msg>}
      {d.policy?.error && <Msg kind="warn">{d.policy.error} Geef de API-gebruiker in Datto RMM het recht Policies: View.</Msg>}
      {d.track?.error && <Msg kind="warn">De metingen zijn niet te lezen of te bewaren: {d.track.error}</Msg>}
      {d.ready && !d.catalog && <Msg kind="warn">De updatelijst van Microsoft is niet op te halen. De app vergelijkt nu met de nieuwste versie die bij een van de klanten draait; forceren via Intune kan dan niet.</Msg>}
    </>);
  if (detail) return <div className="klanten breed">{meldingen}<PatchDetail key={detail.id} x={detail} d={d} st={st} terug={terug} terugNaar={pad.length > 1 ? detail.org : detail.server ? 'Servers' : 'Terug naar de lijst'} forceer={forceer} klaar={volg} openKlant={openKlant} /></div>;
  if (klant) return <div className="klanten breed">{meldingen}<PatchKlant key={klant.key} r={klant} rijen={alle.filter((x) => x.orgKey === klant.key)} d={d} st={st} terug={terug} tab={top.tab} setTab={(t) => setPad([{ klant: klant.key, tab: t }])} openPc={openPc} forceer={forceer} herlaad={laad} volg={volg} /></div>;
  const actief = (d.rounds || []).filter((r) => !r.cleaned && r.n.bezig + r.n.gepland + r.n.herstart > 0).length;
  const wachten = [bezig && `Stand ophalen: ${st.done} van ${st.total} klanten${st.now ? ` (${st.now})` : ''}`, !bezig && d.policy?.busy && `patchbeleid uit Datto lezen: ${st?.policy?.done ?? d.policy.done} van ${d.policy.total}`, !bezig && st?.track?.busy && (st.track.text || 'bezig met controleren')].filter(Boolean);
  return (
    <div className="klanten breed">
      <Hero icon={MonitorUp} titel="Patchbeheer" sub={wachten.length ? `${d.at ? `Stand van ${d.at}. ` : ''}${wachten.join('; ')}.` : d.at ? `Updates van alle werkplekken en servers. Stand van ${d.at}.` : 'Updates van alle werkplekken en servers.'}
        acties={<>
          {d.releases.length > 0 && <select value={d.release?.release || ''} aria-label="Vergelijken met update" title="Met welke maandupdate vergelijkt de app, en welke wordt geïnstalleerd bij Nu bijwerken?" onChange={(e) => { release.current = e.target.value; laad(); }}>
            {d.releases.map((r, i) => <option key={r.release} value={r.release}>{i === 0 ? 'Nieuwste update: ' : 'Update van '}{dagNl(r.release)}{r.kb.length ? ` (${r.kb.join(', ')})` : ''}</option>)}</select>}
          <Btn icon={RefreshCw} disabled={bezig} onClick={ophalen}>{bezig ? 'Bezig...' : 'Vernieuwen'}</Btn></>} />
      <SubNav value={tab} onChange={(t) => naar(t, {})} items={[['over', 'Overzicht', LayoutDashboard], ['klant', 'Klanten', Building2, (d.customers || []).length || undefined], ['pc', 'Werkplekken', MonitorUp, pcs || undefined], ['server', 'Servers', Server, srv || undefined], ['w11', 'Windows 10 naar 11', CalendarClock, d.n.w10 || undefined], ['voortgang', 'Voortgang', ListChecks, actief || undefined]]} />
      {meldingen}
      {!d.ready && tab !== 'voortgang' ? <Loading text={`Stand ophalen bij alle klanten: ${st?.done ?? 0} van ${st?.total ?? 0}...`} /> : <>
        {tab === 'over' && <Overzicht d={d} alle={alle} naar={naar} />}
        {tab === 'klant' && <Klanten d={d} st={st} alle={alle} f={kf} zet={(x) => setKf((o) => ({ ...o, ...x }))} open={openKlant} herlaad={laad} volg={volg} />}
        {['pc', 'server'].includes(tab) && <PatchLijst key={tab} soort={tab} alle={alle} d={d} st={st} f={f} zet={(x) => setF((o) => ({ ...o, ...x }))} open={openPc} forceer={forceer} klaar={volg} />}
        {tab === 'w11' && <Win11 d={d} st={st} alle={alle} past={past} open={openPc} laad={laad} volg={volg} />}
      </>}
      {tab === 'voortgang' && <div style={{ marginTop: 12 }}>
        {d.rounds.length ? <div className="hint" style={{ marginBottom: 10 }}>Opdrachten via Datto worden hier elke halve minuut bijgewerkt. Intune meldt de nieuwe versie meestal binnen een dag. Wat je op servers doet of terugdraait, zie je bij de server of computer zelf.</div> : <div className="wu-kader"><div className="wu-leeg">Nog niets geforceerd of ingepland. Kies werkplekken in de lijst en klik op Nu bijwerken.</div></div>}
        {d.rounds.map((r) => <Ronde key={r.id} r={r} may={d.may} open={open === r.id} wissel={() => setOpen(open === r.id ? '' : r.id)} klaar={laad} />)}
      </div>}
    </div>);
}
