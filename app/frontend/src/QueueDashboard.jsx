// Dashboard boven de L1-queue (triage) en de L2-queue (escalaties).
// v2.161: één tellerstrook (klik = de lijst eronder filteren), drie compacte blokken (Nieuwe tickets, Kritisch, Per persoon) en
// de rest onder 'Meer inzicht' (inklapbaar, onthouden). Het grote overzicht (sorteren, CSV, samenvoegen, problem) opent via
// 'Volledig overzicht' in de werkbalk van de lijst, of via 'Alles (N)' in een blok.
import { Fragment, useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, ArrowUpFromLine, CheckCircle2, ChevronDown, ChevronRight, CircleHelp, Clock, EyeOff, Flame, GitMerge, Hand, Inbox, ListChecks, Puzzle, UserCheck, UserX, Users, X, SearchX } from 'lucide-react';
import { LEEG, TicketFilterBalk, filterTickets } from './TicketFilter.jsx';
import { openModal, toast } from './overlays.jsx';
import { act } from './api.js';
import { AllesVink, Btn, Chip, SearchBox, csv, Leeg } from './ui.jsx';
import { naast, openTicket } from './store.jsx';
import { SnelActies } from './SnelActies.jsx';
import { nl } from './Grafiek.jsx';
import { problemMaken, samenvoegen } from './Problem.jsx';
import { LopendChips } from './Lopend.jsx';
import { KpiStrook } from './Rijk.jsx';
import { usePrefs, zetPrefs } from './Layout.jsx';

const hoog = (p) => /crit|high|hoog|urgent|p1|p2/i.test(p || '');
const duur = (h) => (h == null ? '-' : h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : h < 24 ? `${nl(h, h < 10 && h % 1 ? 1 : 0)} uur` : `${nl(h / 24, h < 240 ? 1 : 0)} d`);
const LEEFTIJD = [['< 1 uur', 0, 1], ['1-4 uur', 1, 4], ['4-24 uur', 4, 24], ['1-3 dagen', 24, 72], ['> 3 dagen', 72, 1e9]];

// Status van een ticket in vier groepen (voor de balk per persoon)
const fase = (t) => (t.overdue ? 'laat' : t.waiting ? 'wacht' : t.isNew ? 'nieuw' : 'bezig');
const FASE = { nieuw: ['Nieuw', '#f0a020'], bezig: ['In behandeling', '#1b7ea9'], wacht: ['Wacht', '#8a97a5'], laat: ['Over de deadline', '#c0392b'] };

function perPersoon(tickets, leden) {
  const m = {};
  (leden || []).forEach((x) => { m[x.id] = { id: x.id, name: x.name, items: [] }; });
  tickets.forEach((t) => {
    if (t.unassigned || !t.assignedId) return;   // niet toegewezen is geen persoon: die staan bij 'Nieuw / op te pakken'
    const k = t.assignedId;
    if (!m[k]) m[k] = { id: k, name: t.assigned || 'Collega', items: [] };
    m[k].items.push(t);
  });
  return Object.values(m).sort((a, b) => b.items.length - a.items.length);
}

// Filters van de tellerstrook op de lijst: dezelfde regels als de tellers (zonder verborgen bedrijven). De lijst toont de
// monitoring-alerts die er ook aan voldoen in hun eigen groep onder de tickets; de teller telt alleen echte tickets.
export const STROOK = ['triage', 'tlaat', 'laat', 'straks', 'hoog', 'wacht', 'mon', 'echt'];
export function strookFilter(level, triageMin) {
  const nieuw = (t) => (t.isNew || t.unassigned || t.escalated) && !(level === 'l1' && t.longRunning);
  return {
    triage: nieuw,
    // v2.158.1: wachtende en langlopende tickets tellen niet als 'te laat verdeeld' (zoals de uitleg zegt)
    tlaat: (t) => nieuw(t) && t.hours > triageMin / 60 && !t.waiting && !t.longRunning,
    laat: (t) => !!t.overdue,
    // v2.170: de deadline is binnen 4 uur (adviesrapport 5.2.8): nog op tijd, maar nu oppakken
    straks: (t) => !t.overdue && !t.waiting && !t.longRunning && !!t.dueAt && Date.parse(t.dueAt) - Date.now() < 4 * 36e5,
    hoog: (t) => hoog(t.priority),
    wacht: (t) => !!t.waiting,
    mon: (t) => !!t.monitoring,
    echt: (t) => !t.monitoring,
  };
}

// Alle cijfers van het dashboard op één plek (strook, blokken en Meer inzicht gebruiken dezelfde lijsten)
export function useQueueCijfers(level, d, verborgen, ander) {
  return useMemo(() => {
    const zichtbaar = (t) => !verborgen[String(t.companyId)];
    const tickets = (d.tickets || []).filter(zichtbaar);   // bedrijven die geen klant meer zijn tellen niet mee
    const echt = tickets.filter((t) => !t.monitoring);
    const mon = tickets.filter((t) => t.monitoring);
    const triageMin = d.triageMin || 15;
    const F = strookFilter(level, triageMin);
    // L1 'Nieuw / te verdelen' = zelfde regel als de bel (h_sdniveau.te_verdelen, audit T7): nieuw, zonder behandelaar of nog
    // Escalated, niet langlopend en geen verborgen bedrijf. L2 'Op te pakken': nieuw, geëscaleerd en nog open (ook langlopend).
    const nieuw = echt.filter(F.triage);
    const triageLaat = echt.filter(F.tlaat);
    const laat = echt.filter(F.laat);
    const straks = echt.filter(F.straks);
    const prio = echt.filter(F.hoog);
    const wacht = echt.filter(F.wacht);
    const lang = echt.filter((t) => t.longRunning);
    const kritiek = echt.filter((t) => t.overdue || (hoog(t.priority) && (t.isNew || t.unassigned)) || triageLaat.includes(t));
    const eigen = perPersoon(echt, d.members);
    const andere = ander ? perPersoon((ander.tickets || []).filter((t) => !t.monitoring && zichtbaar(t)), ander.members) : null;
    const m = {};
    echt.forEach((t) => { (m[t.company || '(geen klant)'] = m[t.company || '(geen klant)'] || []).push(t); });
    const perKlant = Object.entries(m).sort((a, b) => b[1].length - a[1].length);
    const leeftijd = LEEFTIJD.map(([l, a, b]) => [l, echt.filter((t) => t.hours >= a && t.hours < b)]);
    const L1 = level === 'l1';
    const problems = (d.problems || []).filter(zichtbaar);
    return {
      zichtbaar, tickets, echt, mon, triageMin, nieuw, triageLaat, laat, straks, prio, wacht, lang, kritiek, eigen, andere, perKlant, leeftijd, L1, problems,
      toonProblems: !L1 || problems.length > 0, incOpen: problems.reduce((n, p) => n + (p.incidentsOpen || 0), 0),
      prioLos: prio.filter((t) => t.unassigned), escal: echt.filter((t) => t.escalated).length,
      oudsteTriage: triageLaat.reduce((x, t) => Math.max(x, t.hours || 0), 0),
      andereLijst: ander ? (ander.tickets || []).filter((t) => !t.monitoring) : [],
    };
  }, [level, d, verborgen, ander]);
}

export const strookTitel = (k, c) => ({
  triage: c.L1 ? 'Nieuw / te verdelen' : 'Op te pakken: nieuw, geëscaleerd en nog open', tlaat: `Te verdelen: wacht langer dan ${c.triageMin} min`,
  laat: 'Over de deadline', straks: 'Deadline binnen 4 uur', hoog: 'Hoge prioriteit', wacht: 'Wachtende tickets', mon: 'Monitoring-alerts', echt: c.L1 ? 'Alle open tickets L1' : 'Alle open escalaties',
}[k] || (c.L1 ? 'Alle tickets L1 (ook monitoring)' : 'Alle escalaties'));

// De tellerstrook: Nu doen (links) | Overzicht (rechts). f = gekozen snelfilter van de lijst, kies(k) zet het (nog eens = alles).
export function QueueStrook({ c, f, kies, toon, meer, setMeer }) {
  const [uitleg, setUitleg] = useState(false);
  const { L1, triageMin } = c;
  const nu = Date.now();
  const overUren = c.laat.map((t) => (t.dueAt ? (nu - Date.parse(t.dueAt)) / 36e5 : 0)).filter((h) => h > 0);
  const laatLos = c.laat.filter((t) => t.unassigned).length;
  const item = (k, l, n, extra) => ({ key: k, l, n: nl(n), on: f === k, stil: !n, onClick: () => kies(k), ...extra, title: `${extra.title || l}. ${f === k ? 'Nog een keer klikken: alle tickets tonen' : 'Klik: de lijst hieronder hierop filteren'}` });
  const items = [
    item('triage', L1 ? 'Te verdelen' : 'Op te pakken', c.nieuw.length, {
      k: c.triageLaat.length ? 'r' : c.nieuw.length ? 'o' : undefined,
      s: L1 ? (c.triageLaat.length ? `${c.triageLaat.length} > ${triageMin} min` : `binnen ${triageMin} min`) : (c.escal ? `${c.escal} geëscaleerd` : 'nieuw en geëscaleerd'),
      title: L1 ? 'Nieuw (status New) of zonder behandelaar: verdelen of oppakken' : 'Nieuw, geëscaleerd en nog open' }),
    ...(L1 ? [item('tlaat', `Wacht > ${triageMin} min`, c.triageLaat.length, {
      k: c.triageLaat.length ? 'r' : undefined, s: c.triageLaat.length ? `oudste ${duur(c.oudsteTriage)}` : 'op tijd opgepakt',
      title: `Nieuw of zonder behandelaar en langer dan ${triageMin} minuten niet opgepakt (wachtende en langlopende tickets tellen niet mee)` })] : []),
    item('laat', 'Over de deadline', c.laat.length, {
      k: c.laat.length ? 'r' : undefined, s: c.laat.length ? (laatLos ? `${laatLos} zonder behandelaar` : overUren.length ? `tot ${duur(Math.max(...overUren))} over` : 'SLA verlopen') : 'geen verlopen SLA',
      title: 'SLA verlopen' }),
    ...(c.straks.length || f === 'straks' ? [item('straks', 'Binnen 4 uur', c.straks.length, { k: 'o', s: `${c.straks.filter((t) => t.unassigned).length} zonder behandelaar`, title: 'De deadline is binnen 4 uur: nu oppakken, dan is het nog op tijd' })] : []),
    item('hoog', 'Hoge prio', c.prio.length, {
      k: c.prioLos.length ? 'o' : undefined, s: c.prio.length ? (c.prioLos.length ? `${c.prioLos.length} zonder behandelaar` : 'allemaal opgepakt') : 'geen open',
      title: 'Hoge of kritieke prioriteit' }),
    item('wacht', 'Wacht', c.wacht.length, { groep: true, s: 'klant, leverancier, collega', title: 'Wacht op klant, leverancier of collega (telt niet als te laat)' }),
    ...(c.mon.length || f === 'mon' ? [item('mon', 'Monitoring', c.mon.length, { k: 'pu', s: `${c.mon.filter((t) => t.isNew || t.unassigned).length} niet opgepakt`, title: 'Automatische meldingen uit de monitoring-queue' })] : []),
    ...(c.toonProblems ? [{ key: 'problems', l: 'Problems', n: nl(c.problems.length), stil: !c.problems.length, s: c.problems.length ? `${c.incOpen} incident(en)` : 'geen',
      title: 'Terugkerende storingen met meerdere meldingen eronder. Klik voor het overzicht', onClick: () => toon('Open problems', c.problems) }] : []),
    item('echt', 'Open', c.echt.length, { s: `${c.lang.length} langlopend`, title: `Alle open tickets (zonder monitoring-alerts); ${c.lang.length} langlopend (buiten SLA)` }),
  ];
  return (
    <>
      <KpiStrook className="qd-strook" label={L1 ? 'Servicedesk in cijfers' : 'Escalaties in cijfers'} items={items} rechts={<>
        <button type="button" className={`ks-knop${uitleg ? ' on' : ''}`} onClick={() => setUitleg(!uitleg)} aria-expanded={uitleg} aria-label="Hoe lees ik dit?" title="Hoe lees ik dit?"><CircleHelp size={16} /></button>
        <button type="button" className={`ks-knop tekst${meer ? ' on' : ''}`} onClick={() => setMeer(!meer)} aria-expanded={meer} aria-controls="qd-meer"
          title="Problems, monitoring per klant, leeftijd, meeste tickets per klant en de andere queue per persoon">Meer inzicht {meer ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</button>
      </>} />
      {uitleg && (
        <div className="qd-uitlegblok">
          <div><b>De tellers</b><span>Elk getal telt open tickets van klanten (zonder monitoring-alerts en zonder verborgen bedrijven). Een rode stip = nu actie nodig, oranje = binnenkort oppakken, grijs = niets te doen.</span></div>
          <div><b>Klikken</b><span>Klik op een teller om de lijst hieronder daarop te filteren; nog een keer klikken toont weer alles. 'Volledig overzicht' in de werkbalk opent de grote tabel met sorteren, CSV, samenvoegen en problem.</span></div>
          <div><b>Te verdelen</b><span>Tickets die nog nieuw zijn (status New) of geen behandelaar hebben. Een toegewezen ticket telt mee tot de behandelaar het oppakt (In Progress). Elk nieuw ticket moet binnen {triageMin} minuten zijn opgepakt. Wacht een ticket op de klant, een leverancier of een collega, dan telt het niet als te laat.</span></div>
          <div><b>Meer inzicht</b><span>Problems, monitoring-alerts per klant, de leeftijd van open tickets, de klanten met de meeste tickets (bedrijf verbergen) en de andere queue per persoon.</span></div>
        </div>)}
    </>);
}

// Drie compacte blokken: Nieuwe tickets, Kritisch, Per persoon (elk vijf regels en 'Alles (N)')
export function QueueBlokken({ c, level, acties, toon }) {
  const { L1, triageMin } = c;
  const nieuwTitel = L1 ? 'Nieuwe tickets' : 'Op te pakken: nieuw, geëscaleerd en nog open';
  return (
    <div className="qb-rij">
      <section className="qb" aria-label={L1 ? 'Nieuwe tickets' : 'Op te pakken'}>
        <h3><Inbox size={15} /><span>{L1 ? 'Nieuwe tickets' : 'Op te pakken'}</span><small>oudste eerst</small>
          <Btn s onClick={() => toon(nieuwTitel, c.nieuw, { sort: 'hours', richting: -1 })} disabled={!c.nieuw.length}>Alles ({c.nieuw.length})</Btn></h3>
        {!c.nieuw.length && <div className="qb-leeg">Niets op te pakken. Mooi zo.</div>}
        {[...c.nieuw].sort((a, b) => b.hours - a.hours).slice(0, 5).map((t) => <MiniRij key={t.id} t={t} rood={t.hours > triageMin / 60} acties={acties} level={level}
          uitleg={t.hours > triageMin / 60 ? `langer dan ${triageMin} min zonder behandelaar` : ''} />)}
      </section>
      <section className="qb" aria-label="Kritisch">
        <h3><Flame size={15} /><span>Kritisch</span><small>eerst doen</small>
          <Btn s onClick={() => toon('Kritisch: te laat, hoge prioriteit of te lang niet verdeeld', c.kritiek)} disabled={!c.kritiek.length}>Alles ({c.kritiek.length})</Btn></h3>
        {!c.kritiek.length && <div className="qb-leeg">Geen kritische tickets.</div>}
        {[...c.kritiek].sort((a, b) => (b.overdue - a.overdue) || (hoog(b.priority) - hoog(a.priority)) || b.hours - a.hours).slice(0, 5).map((t) => <MiniRij key={t.id} t={t} rood acties={acties} level={level}
          uitleg={t.overdue ? 'over de deadline' : hoog(t.priority) && (t.isNew || t.unassigned) ? 'hoge prioriteit zonder behandelaar' : `langer dan ${triageMin} min niet verdeeld`} />)}
      </section>
      <section className="qb" aria-label={L1 ? 'Level 1 per persoon' : 'Level 2 per persoon'}>
        <h3><Users size={15} /><span>{L1 ? 'L1 per persoon' : 'L2 per persoon'}</span>
          <small className="qb-legenda" title={`Kleuren: ${Object.values(FASE).map(([l]) => l.toLowerCase()).join(', ')}`}>{Object.entries(FASE).map(([k, [l, kl]]) => <span key={k}><i style={{ background: kl }} />{l}</span>)}</small></h3>
        <Personen groepen={c.eigen.slice(0, 5)} onKies={(g) => toon(`${g.name} (${L1 ? 'L1' : 'L2'})`, g.items)} />
        {c.eigen.length > 5 && <button type="button" className="linkknop qb-meer" onClick={() => toon(L1 ? 'Alle open tickets L1' : 'Alle open escalaties', c.echt)}>Nog {c.eigen.length - 5} {c.eigen.length - 5 === 1 ? 'persoon' : 'personen'}: alle tickets</button>}
      </section>
    </div>);
}

// Meer inzicht (inklapbaar): Problems, de andere queue per persoon, monitoring per klant, leeftijd en meeste tickets per klant
export function MeerInzicht({ c, level, ander, toon, verborgen, verberg }) {
  const { L1 } = c;
  const maxL = Math.max(1, ...c.leeftijd.map(([, x]) => x.length));
  return (
    <section className="qd-meer" id="qd-meer" aria-label="Meer inzicht">
      <div className="qd-raster">
        {c.toonProblems && (
          <div className="card qd-kaart">
            <h3><Puzzle size={17} /><span style={{ flex: 1 }}>Problems</span><Btn s onClick={() => toon('Open problems', c.problems)}>Alles ({c.problems.length})</Btn></h3>
            <div className="qd-uitleg">Terugkerende storingen met meerdere meldingen eronder.</div>
            {!c.problems.length && <div className="hint">Geen open problems. Komt een storing terug of hebben meer meldingen dezelfde oorzaak? Maak er vanuit het ticket een problem van.</div>}
            {c.problems.slice(0, 6).map((p) => (
              <div key={p.id} className="qd-mini">
                <button type="button" className="qd-mini-t" {...naast('ticket', p.id)} onClick={() => openTicket(p.id)} title="Problem openen"><Puzzle size={12} style={{ color: 'var(--pu)' }} /> {p.title}</button>
                <span className="hint" style={{ margin: 0 }}>{p.number} · {p.company} · {duur(p.hours)}{p.assigned ? ` · ${p.assigned}` : ' · nog niemand'}</span>
                <span className="qd-mini-knop"><Chip k={p.incidentsOpen ? 'pu' : 'mu'}>{p.incidentsOpen} incident(en)</Chip></span>
              </div>))}
          </div>)}

        {c.andere && (
          <div className="card qd-kaart">
            <h3><Users size={17} /><span style={{ flex: 1 }}>{L1 ? 'Level 2 per persoon (escalaties)' : 'Level 1 per persoon'}</span>
              <Btn s onClick={() => toon(L1 ? 'Alle escalaties (L2)' : 'Alle open tickets L1', c.andereLijst, { level: L1 ? 'l2' : 'l1' })}>Alles ({c.andereLijst.length})</Btn></h3>
            <Personen groepen={c.andere} legenda onKies={(g) => toon(`${g.name} (${L1 ? 'L2' : 'L1'})`, g.items, { level: L1 ? 'l2' : 'l1' })} />
          </div>)}

        {c.mon.length > 0 && (
          <div className="card qd-kaart">
            <h3><Activity size={17} /><span style={{ flex: 1 }}>Monitoring-alerts per klant</span><Btn s onClick={() => toon('Monitoring-alerts', c.mon)}>Alles ({c.mon.length})</Btn></h3>
            {Object.entries(c.mon.reduce((m, t) => { (m[t.company || '-'] = m[t.company || '-'] || []).push(t); return m; }, {})).sort((a, b) => b[1].length - a[1].length).slice(0, 7).map(([k, l]) => (
              <button key={k} type="button" className="qd-balkrij" onClick={() => toon(`Monitoring-alerts ${k}`, l)}>
                <span className="qd-naam">{k}</span><span className="qd-balk"><i style={{ width: `${(l.length * 100) / c.mon.length}%`, background: '#7b5cc4' }} /></span><b>{l.length}</b></button>))}
          </div>)}

        <div className="card qd-kaart">
          <h3><Clock size={17} /><span style={{ flex: 1 }}>Leeftijd open tickets</span></h3>
          <div className="qd-uitleg">Hoe lang tickets al openstaan. Veel rood = er blijft werk liggen.</div>
          {c.leeftijd.map(([l, x]) => (
            <button key={l} type="button" className="qd-balkrij" onClick={() => x.length && toon(`Open tickets: ${l}`, x)}>
              <span className="qd-naam">{l}</span><span className="qd-balk"><i style={{ width: `${(x.length * 100) / maxL}%`, background: l.startsWith('>') ? '#c0392b' : l.startsWith('1-3') ? '#f0a020' : '#1b7ea9' }} /></span><b>{x.length}</b></button>))}
        </div>

        <div className="card qd-kaart">
          <h3><UserCheck size={17} /><span style={{ flex: 1 }}>Meeste tickets per klant</span></h3>
          <div className="qd-uitleg">Klanten met de meeste open tickets. Het oogje verbergt een bedrijf dat geen klant meer is.</div>
          {c.perKlant.slice(0, 7).map(([k, l]) => (
            <div key={k} className="qd-klantrij">
              <button type="button" className="qd-balkrij" onClick={() => toon(`Open tickets ${k}`, l)}>
                <span className="qd-naam">{k}</span><span className="qd-balk"><i style={{ width: `${(l.length * 100) / Math.max(1, c.perKlant[0][1].length)}%` }} /></span>
                <b>{l.length}</b>{l.some((t) => t.overdue) && <Chip k="r">{l.filter((t) => t.overdue).length} te laat</Chip>}</button>
              {l[0]?.companyId != null && <button type="button" className="qd-verberg" onClick={() => verberg(l[0].companyId, k)} title="Geen klant meer? Niet meer tonen in het dashboard (voor iedereen)" aria-label={`${k} verbergen`}><EyeOff size={13} /></button>}
            </div>))}
          {!c.perKlant.length && <div className="hint">Geen open tickets.</div>}
          {Object.keys(verborgen).length > 0 && <div className="hint" style={{ marginTop: 6 }}>Verborgen: {Object.entries(verborgen).map(([id, naam], i) => (
            <span key={id}>{i ? ', ' : ''}{naam} <button type="button" className="linkknop" onClick={() => verberg(id, naam, false)}>tonen</button></span>))}</div>}
        </div>
      </div>
    </section>);
}

// Het dashboard boven de lijst: strook, blokken en (opengeklapt) Meer inzicht. Verborgen bedrijven en de keuze van de strook
// komen van de Queue (die filtert de lijst met dezelfde regels).
export function QueueDashboard({ level, c, ander, acties, f, kies, verborgen, verberg }) {
  const prefs = usePrefs();
  const meer = !!prefs.sdMeer;
  const setMeer = (v) => zetPrefs({ sdMeer: !!v });
  const toon = (titel, lijst, opts = {}) => overzicht({ titel, lijst, level: opts.level || level, acties, ...opts });
  return (
    <div className="qd">
      <QueueStrook c={c} f={f} kies={kies} toon={toon} meer={meer} setMeer={setMeer} />
      <QueueBlokken c={c} level={level} acties={acties} toon={toon} />
      {meer && <MeerInzicht c={c} level={level} ander={ander} toon={toon} verborgen={verborgen} verberg={verberg} />}
    </div>);
}

// Bedrijven verbergen die geen klant meer zijn (voor iedereen); de Queue houdt de stand bij.
export function useVerborgen(d) {
  const [verborgen, setVerborgen] = useState((d && d.hidden) || {});
  useEffect(() => { if (d) setVerborgen(d.hidden || {}); }, [d && d.hidden]); // eslint-disable-line react-hooks/exhaustive-deps
  const verberg = async (cid, naam, aan = true) => {
    const r = await act('sd.verberg', { companyId: cid, name: naam, on: aan }, { msg: aan ? 'Verbergen...' : 'Weer tonen...' });
    if (r) { setVerborgen(r.hidden || {}); toast(aan ? `${naam} wordt niet meer getoond in het dashboard.` : `${naam} is weer zichtbaar.`, 'g'); }
  };
  return [verborgen, verberg];
}

function MiniRij({ t, rood, acties, level, uitleg }) {
  return (
    <div className={`qb-regel${rood ? ' rood' : ''}`}>
      <button type="button" className="qb-t" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)}
        title={`${t.title}\n${t.number} · ${t.company} · ${duur(t.hours)} open${t.escalated ? ' · geëscaleerd' : ''}${t.overdue ? ' · te laat' : ''}${uitleg ? `\n${uitleg}` : ''}\nKlik: ticket openen`}>
        {hoog(t.priority) && <AlertTriangle size={12} className="qb-hoog" aria-label="hoge prioriteit" />}
        <span className="qb-titel">{t.title}</span>
        <small>{t.company} · {duur(t.hours)}</small>
      </button>
      <span className="qb-acties"><SnelActies t={t} klaar={acties?.klaar} compact kort escaleren={level === 'l1' && !!acties?.escaleren} hoofd={false} mee={false} /></span>
    </div>);
}

// Snel toewijzen aan een collega (één keuze in de lijst, zonder het ticket te openen)
function Toewijzen({ t, acties }) { // eslint-disable-line no-unused-vars
  if (!acties?.toewijzen || !acties.members?.length) return null;
  return (
    <select className="qd-wijs" value="" title="Toewijzen aan een collega" aria-label="Toewijzen aan"
      onChange={(e) => { const v = e.target.value; if (v) acties.toewijzen([t.id], v); }}>
      <option value="">{t.unassigned ? 'Toewijzen...' : 'Ander...'}</option>
      {acties.members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
    </select>);
}

function Personen({ groepen, onKies, legenda }) {
  const max = Math.max(1, ...groepen.map((g) => g.items.length));
  if (!groepen.length) return <div className="hint">Geen medewerkers in deze queue.</div>;
  return (
    <>
      {legenda && <div className="qd-legenda">{Object.entries(FASE).map(([k, [l, c]]) => <span key={k}><i style={{ background: c }} />{l}</span>)}</div>}
      {groepen.map((g) => {
        const tel = { nieuw: 0, bezig: 0, wacht: 0, laat: 0 };
        g.items.forEach((t) => { tel[fase(t)] += 1; });
        const fasen = Object.entries(tel).filter(([, n]) => n).map(([k2, n]) => `${n} ${FASE[k2][0].toLowerCase()}`).join(' · ');
        return (
          <button key={g.id} type="button" className={`qd-balkrij${g.id === 'niemand' ? ' niemand' : ''}`} onClick={() => g.items.length && onKies(g)} title={`${g.name}: ${fasen || 'geen open tickets'}. Klik voor de tickets van deze persoon`}>
            <span className="qd-naam">{g.id === 'niemand' ? <><UserX size={12} /> Niemand</> : g.name}</span>
            <span className="qd-balk gestapeld" style={{ width: `${(g.items.length * 100) / max}%`, minWidth: g.items.length ? 6 : 0 }}>
              {Object.entries(tel).map(([k, n]) => n > 0 && <i key={k} style={{ flex: n, background: FASE[k][1] }} title={`${FASE[k][0]}: ${n}`} />)}</span>
            <b>{g.items.length}</b>
            <small className="qd-fasen">{fasen}</small></button>);
      })}
    </>);
}

// Groot overzicht: sorteren, zoeken, selecteren en bulkacties
export function overzicht(o) {
  return openModal((close) => <Overzicht {...o} close={close} />, { xl: true });
}

const KOLOM = [['number', 'Ticket'], ['title', 'Onderwerp'], ['company', 'Klant'], ['contact', 'Contact'], ['assigned', 'Behandelaar'], ['status', 'Status'],
  ['priority', 'Prioriteit'], ['type', 'Soort'], ['hours', 'Leeftijd'], ['dueAt', 'Deadline'], ['lastActivity', 'Bijgewerkt']];
const datumTijd = (s) => { if (!s) return ''; const d = new Date(s); return Number.isNaN(d.getTime()) ? s : d.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
const geleden = (s) => { if (!s) return ''; const h = (Date.now() - Date.parse(s)) / 36e5; return Number.isNaN(h) ? '' : `${duur(Math.max(0, h))} geleden`; };

function Overzicht({ titel, lijst, level, acties, sort = 'hours', richting = -1, close, q0 = '', tf0 }) {
  const [s, setS] = useState([sort, richting]);
  const [q, setQ] = useState(q0);
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState([]);
  // v2.158.1: altijd zonder filters openen. Het filter werd onthouden voor alle tegels (bijv. 'Alleen van mij' of een behandelaar),
  // waardoor de lijst onder 'Nieuw / te verdelen' veel minder tickets toonde dan de tegel telde.
  // v2.161: 'Volledig overzicht' vanuit de lijst geeft de zoekterm en filters van de lijst mee (tf0), zodat je hetzelfde beeld groter ziet.
  const [tf, setTf] = useState({ ...LEEG, ...(tf0 || {}) });
  const naZoeken = lijst.filter((t) => !q || `${t.number} ${t.title} ${t.company} ${t.contact || ''} ${t.contactEmail || ''} ${t.assigned} ${t.assignedRole || ''} ${t.status} ${t.type || ''} ${t.description || ''}`.toLowerCase().includes(q.toLowerCase()));
  const rijen = filterTickets(naZoeken, tf)
    .sort((a, b) => { const [k, r] = s; const va = a[k] ?? ''; const vb = b[k] ?? ''; if (va === '' && vb !== '') return 1; if (vb === '' && va !== '') return -1; return (typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb), 'nl', { numeric: true })) * r; });
  const doe = async (fn) => { const r = await fn(); if (r !== false) close(true); };
  const ids = sel;
  const gekozen = lijst.filter((t) => sel.includes(t.id));
  const alleOpen = rijen.length > 0 && rijen.every((t) => open.includes(t.id));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ListChecks size={18} />{titel} <Chip>{rijen.length === lijst.length ? lijst.length : `${rijen.length} van ${lijst.length}`}</Chip></h3>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <div style={{ flex: 1, minWidth: 260 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek ticket, klant, contactpersoon, behandelaar, omschrijving..." /></div>
        <Btn s icon={alleOpen ? ChevronDown : ChevronRight} onClick={() => setOpen(alleOpen ? [] : rijen.map((t) => t.id))}>{alleOpen ? 'Omschrijvingen dicht' : 'Alle omschrijvingen tonen'}</Btn>
        <Btn s onClick={() => csv(`${titel.replace(/[^\w-]+/g, '-')}.csv`, [[...KOLOM.map(([, l]) => l), 'Rol', 'Omschrijving'], ...rijen.map((t) => [...KOLOM.map(([k]) => (k === 'hours' ? duur(t.hours) : k === 'dueAt' ? (datumTijd(t.dueAt) || t.due || '') : k === 'lastActivity' ? datumTijd(t.lastActivity) : t[k] ?? '')), t.assignedRole || '', t.description || ''])])}>CSV</Btn>
      </div>
      <TicketFilterBalk lijst={naZoeken} f={tf} setF={setTf} />
      {rijen.length < lijst.length && (
        <div className="hint" style={{ margin: '0 0 8px' }}>Je ziet {nl(rijen.length)} van de {nl(lijst.length)} tickets: een zoekterm of filter verbergt de rest.{' '}
          <button type="button" className="linkknop" onClick={() => { setQ(''); setTf({ ...LEEG }); }}>Alles tonen</button></div>)}
      {sel.length > 0 && acties && (
        <div className="sdq-bulk"><b>{sel.length} gekozen</b>
          {acties.oppakken && <Btn s v="p" icon={Hand} onClick={() => { close(true); acties.oppakken(ids); }} title="Aan mij, op In Progress en het ticket openen">Oppakken</Btn>}
          {acties.members && <select defaultValue="" onChange={(e) => { const v = e.target.value; e.target.value = ''; if (v) doe(() => acties.toewijzen(ids, v)); }} style={{ width: 'auto' }}>
            <option value="">Toewijzen aan...</option>{acties.members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>}
          {acties.priorities?.length > 0 && <select defaultValue="" onChange={(e) => { const v = e.target.value; e.target.value = ''; if (v) doe(() => acties.prioriteit(ids, v)); }} style={{ width: 'auto' }}>
            <option value="">Prioriteit...</option>{acties.priorities.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</select>}
          {level === 'l1' && acties.escaleren && <Btn s icon={ArrowUpFromLine} onClick={() => doe(() => acties.escaleren(gekozen))}>Escaleren naar L2</Btn>}
          {acties.afronden && <Btn s icon={CheckCircle2} onClick={() => doe(() => acties.afronden(gekozen))}>Afronden</Btn>}
          {sel.length > 1 && <Btn s icon={GitMerge} onClick={() => doe(async () => { const x = await samenvoegen(null, gekozen); if (x) acties.klaar?.(); return x || false; })} title="Dubbele meldingen over hetzelfde onderwerp samenvoegen (zelfde klant)">Samenvoegen</Btn>}
          <Btn s icon={Puzzle} onClick={() => doe(async () => { const x = await problemMaken(gekozen, false); if (x) acties.klaar?.(); return x || false; })} title="Dezelfde oorzaak: problem maken of aan een bestaand problem koppelen">Problem</Btn>
          <Btn s icon={X} onClick={() => setSel([])}>Selectie opheffen</Btn>
        </div>)}
      <div className="qd-tabel">
        <table className="vastkop">
          <thead><tr><th style={{ width: 28 }}><AllesVink ids={rijen.map((t) => t.id)} value={sel} onChange={setSel} label="" /></th><th style={{ width: 24 }} />
            {KOLOM.map(([k, l]) => <th key={k} className="tegelklik" onClick={() => setS(([ok, r]) => [k, ok === k ? -r : (['hours', 'lastActivity'].includes(k) ? -1 : 1)])}>{l}{s[0] === k ? (s[1] > 0 ? ' ▲' : ' ▼') : ''}</th>)}<th>Snel</th></tr></thead>
          <tbody>{rijen.map((t) => { const uit = open.includes(t.id); return (
            <Fragment key={t.id}>
              <tr className={(t.overdue ? 'laat' : '') + (uit ? ' uit' : '')}>
                <td><input type="checkbox" checked={sel.includes(t.id)} onChange={(e) => setSel((x) => (e.target.checked ? [...x, t.id] : x.filter((y) => y !== t.id)))} /></td>
                <td><button type="button" className="qd-klap" onClick={() => setOpen((o) => (uit ? o.filter((x) => x !== t.id) : [...o, t.id]))} title={uit ? 'Omschrijving verbergen' : 'Omschrijving tonen'}>{uit ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button></td>
                <td><small>{t.number}</small></td>
                <td className="qd-onderwerp"><button type="button" className="tv-open" {...naast('ticket', t.id)} onClick={() => { close(null); openTicket(t.id); }}>{hoog(t.priority) && <AlertTriangle size={12} style={{ color: 'var(--rd)' }} />} {t.title}</button>
                  {t.monitoring && <Chip k="pu">monitoring</Chip>}{t.longRunning && <Chip k="mu">langlopend</Chip>}<LopendChips t={t} />{t.escalated && <Chip k="o">geëscaleerd</Chip>}
                  {t.kind === 'problem' && <Chip k="pu"><Puzzle size={10} /> problem{t.incidentsOpen != null ? ` · ${t.incidentsOpen}` : ''}</Chip>}{t.problemId && <Chip k="pu" title="Hoort bij een problem">bij problem</Chip>}
                  {!uit && t.description && <div className="qd-kort">{t.description.replace(/\s+/g, ' ').slice(0, 140)}</div>}</td>
                <td><small>{t.company}</small></td>
                <td><small title={t.contactEmail || ''}>{t.contact || ''}</small></td>
                <td>{t.unassigned ? <Chip k="o">niemand</Chip> : <small>{t.assignedName || t.assigned}{t.assignedRole && <span className="qd-rol">{t.assignedRole}</span>}</small>}</td>
                <td><small>{t.waiting ? 'wacht' : t.status}</small>{t.overdue && <Chip k="r">te laat</Chip>}</td>
                <td>{t.priority && <Chip k={hoog(t.priority) ? 'r' : 'mu'}>{t.priority}</Chip>}</td>
                <td><small>{t.type || ''}</small></td>
                <td><small>{duur(t.hours)}</small></td>
                <td><small className={t.overdue ? 'rood' : ''}>{datumTijd(t.dueAt) || t.due || ''}</small></td>
                <td><small title={datumTijd(t.lastActivity)}>{geleden(t.lastActivity)}</small></td>
                <td><SnelActies t={t} klaar={acties?.klaar} compact escaleren={level === 'l1'} hoofd={false} mee={false} openen={(id) => { close(null); openTicket(id); }} /></td>
              </tr>
              {uit && <tr className="qd-detail"><td colSpan={KOLOM.length + 3}>
                <div className="qd-detail-in">
                  <div className="qd-omschrijving">{t.description || <i>Geen omschrijving.</i>}</div>
                  <dl>{[['Queue', t.queue], ['Binnengekomen via', t.source], ['Aangemaakt', datumTijd(t.createdAt) || t.created], ['Laatste activiteit', datumTijd(t.lastActivity)],
                    ['Contact e-mail', t.contactEmail], ['Rol behandelaar', t.assignedRole]].filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}</dl>
                  <Btn s v="p" onClick={() => { close(null); openTicket(t.id); }}>Ticket openen</Btn>
                </div></td></tr>}
            </Fragment>); })}</tbody>
        </table>
        {!rijen.length && <Leeg klein icon={SearchX} titel={`Niets gevonden${(tf && Object.values(tf).some(Boolean)) || q ? ' met deze filters' : ''}`} uitleg="Het filter of de zoekterm verbergt alle tickets.">
          <Btn s onClick={() => { setQ(''); setTf({ ...LEEG }); }}>Filters wissen</Btn></Leeg>}
      </div>
      <div className="foot"><button className="btn p" onClick={() => close(null)}>Sluiten</button></div>
    </>);
}
