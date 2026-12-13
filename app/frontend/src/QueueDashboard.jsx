// Dashboard boven de L1-queue (triage) en de L2-queue (escalaties), v2.71: alles wat je moet weten in één oogopslag en elk
// onderdeel klikbaar naar een groot overzicht (sorteren, filteren, selecteren en bulkacties).
import { Fragment, useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, ArrowUpFromLine, CheckCircle2, ChevronDown, ChevronRight, CircleHelp, Clock, EyeOff, Flame, GitMerge, Hand, Hourglass, Inbox, ListChecks, Puzzle, Timer, UserCheck, UserX, Users, X, SearchX } from 'lucide-react';
import { LEEG, TicketFilterBalk, filterTickets } from './TicketFilter.jsx';
import { openModal, toast } from './overlays.jsx';
import { act } from './api.js';
import { AllesVink, Btn, Chip, SearchBox, csv, Leeg } from './ui.jsx';
import { naast, openTicket } from './store.jsx';
import { SnelActies } from './SnelActies.jsx';
import { nl } from './Grafiek.jsx';
import { problemMaken, samenvoegen } from './Problem.jsx';
import { LopendChips } from './Lopend.jsx';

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

export function QueueDashboard({ level, d, ander, acties }) {
  const [verborgen, setVerborgen] = useState(d.hidden || {});
  useEffect(() => { setVerborgen(d.hidden || {}); }, [d.hidden]);
  const zichtbaar = (t) => !verborgen[String(t.companyId)];
  const tickets = (d.tickets || []).filter(zichtbaar);   // bedrijven die geen klant meer zijn tellen niet mee
  const verberg = async (cid, naam, aan = true) => {
    const r = await act('sd.verberg', { companyId: cid, name: naam, on: aan }, { msg: aan ? 'Verbergen...' : 'Weer tonen...' });
    if (r) { setVerborgen(r.hidden || {}); toast(aan ? `${naam} wordt niet meer getoond in het dashboard.` : `${naam} is weer zichtbaar.`, 'g'); }
  };
  const echt = tickets.filter((t) => !t.monitoring);
  const mon = tickets.filter((t) => t.monitoring);
  const triageMin = d.triageMin || 15;
  // L1 'Nieuw / te verdelen' = zelfde regel als de bel (h_sdniveau.te_verdelen, audit T7): nieuw, zonder behandelaar of nog
  // Escalated, niet langlopend en geen verborgen bedrijf. L2 'Op te pakken': nieuw, geëscaleerd en nog open (ook langlopend).
  const nieuw = echt.filter((t) => (t.isNew || t.unassigned || t.escalated) && !(level === 'l1' && t.longRunning));
  // v2.158.1: wachtende en langlopende tickets tellen niet als 'te laat verdeeld' (zoals de uitleg zegt)
  const triageLaat = nieuw.filter((t) => t.hours > triageMin / 60 && !t.waiting && !t.longRunning);
  const laat = echt.filter((t) => t.overdue);
  const prio = echt.filter((t) => hoog(t.priority));
  const wacht = echt.filter((t) => t.waiting);
  const lang = echt.filter((t) => t.longRunning);
  const kritiek = echt.filter((t) => t.overdue || (hoog(t.priority) && (t.isNew || t.unassigned)) || triageLaat.includes(t));
  const toon = (titel, lijst, opts = {}) => overzicht({ titel, lijst, level: opts.level || level, acties, ...opts });
  const eigen = perPersoon(echt, d.members);
  const andere = ander ? perPersoon((ander.tickets || []).filter((t) => !t.monitoring && zichtbaar(t)), ander.members) : null;
  const perKlant = useMemo(() => {
    const m = {};
    echt.forEach((t) => { (m[t.company || '(geen klant)'] = m[t.company || '(geen klant)'] || []).push(t); });
    return Object.entries(m).sort((a, b) => b[1].length - a[1].length);
  }, [d, verborgen]); // eslint-disable-line react-hooks/exhaustive-deps
  const leeftijd = LEEFTIJD.map(([l, a, b]) => [l, echt.filter((t) => t.hours >= a && t.hours < b)]);
  const maxL = Math.max(1, ...leeftijd.map(([, x]) => x.length));
  const L1 = level === 'l1';
  const problems = (d.problems || []).filter(zichtbaar);
  const toonProblems = !L1 || problems.length > 0;
  const incOpen = problems.reduce((n, p) => n + (p.incidentsOpen || 0), 0);

  const prioLos = prio.filter((t) => t.unassigned);
  const [uitleg, setUitleg] = useState(false);
  const staat = (n, erg) => (!n ? 'ok' : erg ? 'actie' : 'let');
  const nu = Date.now();
  const oudsteTriage = triageLaat.reduce((m, t) => Math.max(m, t.hours || 0), 0);
  const overUren = laat.map((t) => (t.dueAt ? (nu - Date.parse(t.dueAt)) / 36e5 : 0)).filter((h) => h > 0);
  const laatLos = laat.filter((t) => t.unassigned).length;
  const escal = echt.filter((t) => t.escalated).length;
  // Actiepunten (v2.116.4): op volgorde van wat eerst moet, rustig opgemaakt; dringend deel apart in de balk
  const punten = [
    { k: 'nieuw', volg: 2, icon: Inbox, l: L1 ? 'Nieuw / te verdelen' : 'Op te pakken', n: nieuw.length, deel: triageLaat.length, st: staat(nieuw.length, triageLaat.length),
      sub: L1 ? (triageLaat.length ? `${triageLaat.length} langer dan ${triageMin} min nieuw of zonder behandelaar` : `alles binnen ${triageMin} min`) : `nieuw, geëscaleerd en nog open${escal ? ` · ${escal} geëscaleerd` : ''}`,
      ok: 'niets op te pakken', klik: () => toon(L1 ? 'Nieuwe tickets' : 'Op te pakken: nieuw, geëscaleerd en nog open', nieuw, { sort: 'hours', richting: -1 }) },
    ...(L1 ? [{ k: 'triage', volg: 1, icon: Timer, l: `Wacht langer dan ${triageMin} min`, n: triageLaat.length, deel: triageLaat.length, st: staat(triageLaat.length, true),
      sub: `nieuw of zonder behandelaar · oudste wacht ${duur(oudsteTriage)}`, ok: 'elk nieuw ticket op tijd opgepakt',
      klik: () => toon(`Te verdelen: wacht langer dan ${triageMin} min`, triageLaat, { sort: 'hours', richting: -1 }) }] : []),
    { k: 'laat', volg: 3, icon: AlertTriangle, l: 'Over de deadline', n: laat.length, deel: laatLos, st: staat(laat.length, true),
      sub: `SLA verlopen${laatLos ? ` · ${laatLos} zonder behandelaar` : ''}${overUren.length ? ` · tot ${duur(Math.max(...overUren))} over tijd` : ''}`, ok: 'geen verlopen SLA',
      klik: () => toon('Over de deadline', laat) },
    { k: 'prio', volg: 4, icon: Flame, l: 'Hoge prioriteit', n: prio.length, deel: prioLos.length, st: staat(prio.length, prioLos.length),
      sub: prioLos.length ? `${prioLos.length} zonder behandelaar` : 'allemaal opgepakt', ok: 'geen hoge prioriteit open', klik: () => toon('Hoge prioriteit', prio) },
  ];

  return (
    <div className="qd">
      <div className="qd-nu">
        <div className="qd-nu-kop">
          <b>Nu doen</b>
          <span className={`qd-nu-stand${punten.some((x) => x.n) ? '' : ' ok'}`}>{punten.some((x) => x.n)
            ? <><AlertTriangle size={14} /> {punten.filter((x) => x.n).length} van {punten.length} punten vragen actie · {echt.length} open {echt.length === 1 ? 'ticket' : 'tickets'}</>
            : <><CheckCircle2 size={14} /> Alles is onder controle · {echt.length} open {echt.length === 1 ? 'ticket' : 'tickets'} in behandeling</>}</span>
          <span style={{ flex: 1 }} />
          <button type="button" className="qd-uitlegknop" onClick={() => setUitleg(!uitleg)}><CircleHelp size={15} /> {uitleg ? 'Uitleg verbergen' : 'Hoe lees ik dit?'}</button>
        </div>
        {uitleg && (
          <div className="qd-uitlegblok">
            <div><b>Volgorde</b><span>De punten staan op volgorde van wat het eerst moet. Een rode streep = nu actie nodig, oranje = binnenkort oppakken, een vinkje = in orde.</span></div>
            <div><b>De balk</b><span>Laat zien hoeveel van de open tickets het betreft; het donkere deel is het dringendste deel (bijv. langer dan {triageMin} minuten zonder behandelaar).</span></div>
            <div><b>Klikken</b><span>Op een punt klikken opent de lijst met die tickets. Daar kun je filteren, sorteren, selecteren en in één keer toewijzen of afronden.</span></div>
            <div><b>Te verdelen</b><span>Tickets die nog nieuw zijn (status New) of geen behandelaar hebben. Een toegewezen ticket telt mee tot de behandelaar het oppakt (In Progress). Elk nieuw ticket moet binnen {triageMin} minuten zijn opgepakt. Wacht een ticket op de klant, een leverancier of een collega, dan telt het niet als te laat.</span></div>
          </div>)}
        <div className="qd-punten">
          {[...punten].sort((a, b) => (!!b.n - !!a.n) || (a.st === 'actie' ? -1 : 0) - (b.st === 'actie' ? -1 : 0) || a.volg - b.volg).map((x, i) => (
            <button key={x.k} type="button" className={`qd-punt${x.n ? ` st-${x.st}` : ' ok'}`} onClick={() => (x.n ? x.klik() : null)} title={x.n ? 'Klik voor de lijst met deze tickets' : 'In orde'}>
              <span className="qd-punt-nr">{x.n ? i + 1 : <CheckCircle2 size={15} />}</span>
              <x.icon size={17} className="qd-punt-ic" />
              <span className="qd-punt-m">
                <span className="qd-punt-t">{x.l}</span>
                <span className="qd-punt-s">{x.n ? x.sub : x.ok}</span>
                {x.n > 0 && <span className="qd-punt-balk" title={`${x.deel} van ${x.n} dringend · ${x.n} van ${Math.max(echt.length, x.n)} open tickets`}>
                  <i className="d" style={{ width: `${(100 * x.deel) / Math.max(echt.length, x.n, 1)}%` }} />
                  <i style={{ width: `${(100 * (x.n - x.deel)) / Math.max(echt.length, x.n, 1)}%` }} /></span>}
              </span>
              <span className="qd-punt-n">{nl(x.n)}</span>
              {x.n > 0 && <span className="qd-punt-ga">Bekijken <ChevronRight size={14} /></span>}
            </button>))}
        </div>
      </div>
      <div className="qd-groepkop">Overzicht <span>hoe de queue ervoor staat</span></div>
      <div className="qd-tegels">
        <QTegel st="info" icon={Hourglass} l="Wacht" n={wacht.length} sub="op klant, leverancier of collega" onClick={() => toon('Wachtende tickets', wacht)} />
        {mon.length > 0 && <QTegel st="info" icon={Activity} l="Monitoring-alerts" n={mon.length} k="pu" sub={`${mon.filter((t) => t.isNew || t.unassigned).length} niet opgepakt`} onClick={() => toon('Monitoring-alerts', mon)} />}
        {toonProblems && <QTegel st="info" icon={Puzzle} l="Problems" n={problems.length} k={problems.length ? 'pu' : 'gr'} sub={problems.length ? `${incOpen} open incident(en) eronder` : 'geen terugkerende storingen'} onClick={() => toon('Open problems', problems)} />}
        <QTegel st="info" icon={ListChecks} l="Open totaal" n={echt.length} sub={`${lang.length} langlopend (buiten SLA)`} onClick={() => toon(L1 ? 'Alle open tickets L1' : 'Alle open escalaties', echt)} />
      </div>

      <div className="qd-raster">
        <div className="card qd-kaart">
          <h3><Inbox size={17} /><span style={{ flex: 1 }}>{L1 ? 'Nieuwe tickets' : 'Op te pakken'}</span><Btn s onClick={() => toon(L1 ? 'Nieuwe tickets' : 'Op te pakken: nieuw, geëscaleerd en nog open', nieuw, { sort: 'hours', richting: -1 })}>Alles ({nieuw.length})</Btn></h3>
          <div className="qd-uitleg">Oudste eerst. Rood = langer dan {triageMin} minuten zonder behandelaar.</div>
          {!nieuw.length && <div className="hint">Niets op te pakken. Mooi zo.</div>}
          {[...nieuw].sort((a, b) => b.hours - a.hours).slice(0, 6).map((t) => <MiniRij key={t.id} t={t} rood={t.hours > triageMin / 60} acties={acties} />)}
        </div>

        <div className="card qd-kaart">
          <h3><Flame size={17} /><span style={{ flex: 1 }}>Kritisch</span><Btn s onClick={() => toon('Kritisch: te laat, hoge prioriteit of te lang niet verdeeld', kritiek)}>Alles ({kritiek.length})</Btn></h3>
          <div className="qd-uitleg">Te laat, hoge prioriteit zonder behandelaar, of te lang niet verdeeld: deze eerst.</div>
          {!kritiek.length && <div className="hint">Geen kritische tickets.</div>}
          {[...kritiek].sort((a, b) => (b.overdue - a.overdue) || (hoog(b.priority) - hoog(a.priority)) || b.hours - a.hours).slice(0, 6).map((t) => <MiniRij key={t.id} t={t} rood acties={acties} />)}
        </div>

        {toonProblems && (
          <div className="card qd-kaart">
            <h3><Puzzle size={17} /><span style={{ flex: 1 }}>Problems</span><Btn s onClick={() => toon('Open problems', problems)}>Alles ({problems.length})</Btn></h3>
          <div className="qd-uitleg">Terugkerende storingen met meerdere meldingen eronder.</div>
            {!problems.length && <div className="hint">Geen open problems. Komt een storing terug of hebben meer meldingen dezelfde oorzaak? Maak er vanuit het ticket een problem van.</div>}
            {problems.slice(0, 6).map((p) => (
              <div key={p.id} className="qd-mini">
                <button type="button" className="qd-mini-t" {...naast('ticket', p.id)} onClick={() => openTicket(p.id)} title="Problem openen"><Puzzle size={12} style={{ color: 'var(--pu)' }} /> {p.title}</button>
                <span className="hint" style={{ margin: 0 }}>{p.number} · {p.company} · {duur(p.hours)}{p.assigned ? ` · ${p.assigned}` : ' · nog niemand'}</span>
                <span className="qd-mini-knop"><Chip k={p.incidentsOpen ? 'pu' : 'mu'}>{p.incidentsOpen} incident(en)</Chip></span>
              </div>))}
          </div>)}

        <div className="card qd-kaart">
          <h3><Users size={17} /><span style={{ flex: 1 }}>{L1 ? 'Level 1 per persoon' : 'Level 2 per persoon'}</span></h3>
          <div className="qd-uitleg">Hoeveel open tickets iedereen heeft. De kleuren tonen de fase; klik op een naam voor de tickets.</div>
          <Personen groepen={eigen} onKies={(g) => toon(`${g.name} (${L1 ? 'L1' : 'L2'})`, g.items)} />
        </div>

        {andere && (
          <div className="card qd-kaart">
            <h3><Users size={17} /><span style={{ flex: 1 }}>{L1 ? 'Level 2 per persoon (escalaties)' : 'Level 1 per persoon'}</span>
              <Btn s onClick={() => toon(L1 ? 'Alle escalaties (L2)' : 'Alle open tickets L1', (ander.tickets || []).filter((t) => !t.monitoring), { level: L1 ? 'l2' : 'l1' })}>Alles ({(ander.tickets || []).filter((t) => !t.monitoring).length})</Btn></h3>
            <Personen groepen={andere} onKies={(g) => toon(`${g.name} (${L1 ? 'L2' : 'L1'})`, g.items, { level: L1 ? 'l2' : 'l1' })} />
          </div>)}

        {mon.length > 0 && (
          <div className="card qd-kaart">
            <h3><Activity size={17} /><span style={{ flex: 1 }}>Monitoring-alerts per klant</span><Btn s onClick={() => toon('Monitoring-alerts', mon)}>Alles ({mon.length})</Btn></h3>
            {Object.entries(mon.reduce((m, t) => { (m[t.company || '-'] = m[t.company || '-'] || []).push(t); return m; }, {})).sort((a, b) => b[1].length - a[1].length).slice(0, 7).map(([k, l]) => (
              <button key={k} type="button" className="qd-balkrij" onClick={() => toon(`Monitoring-alerts ${k}`, l)}>
                <span className="qd-naam">{k}</span><span className="qd-balk"><i style={{ width: `${(l.length * 100) / mon.length}%`, background: '#7b5cc4' }} /></span><b>{l.length}</b></button>))}
          </div>)}

        <div className="card qd-kaart">
          <h3><Clock size={17} /><span style={{ flex: 1 }}>Leeftijd open tickets</span></h3>
          <div className="qd-uitleg">Hoe lang tickets al openstaan. Veel rood = er blijft werk liggen.</div>
          {leeftijd.map(([l, x]) => (
            <button key={l} type="button" className="qd-balkrij" onClick={() => x.length && toon(`Open tickets: ${l}`, x)}>
              <span className="qd-naam">{l}</span><span className="qd-balk"><i style={{ width: `${(x.length * 100) / maxL}%`, background: l.startsWith('>') ? '#c0392b' : l.startsWith('1-3') ? '#f0a020' : '#1b7ea9' }} /></span><b>{x.length}</b></button>))}
        </div>

        <div className="card qd-kaart">
          <h3><UserCheck size={17} /><span style={{ flex: 1 }}>Meeste tickets per klant</span></h3>
          <div className="qd-uitleg">Klanten met de meeste open tickets. Het oogje verbergt een bedrijf dat geen klant meer is.</div>
          {perKlant.slice(0, 7).map(([k, l]) => (
            <div key={k} className="qd-klantrij">
              <button type="button" className="qd-balkrij" onClick={() => toon(`Open tickets ${k}`, l)}>
                <span className="qd-naam">{k}</span><span className="qd-balk"><i style={{ width: `${(l.length * 100) / Math.max(1, perKlant[0][1].length)}%` }} /></span>
                <b>{l.length}</b>{l.some((t) => t.overdue) && <Chip k="r">{l.filter((t) => t.overdue).length} te laat</Chip>}</button>
              {l[0]?.companyId != null && <button type="button" className="qd-verberg" onClick={() => verberg(l[0].companyId, k)} title="Geen klant meer? Niet meer tonen in het dashboard (voor iedereen)"><EyeOff size={13} /></button>}
            </div>))}
          {!perKlant.length && <div className="hint">Geen open tickets.</div>}
          {Object.keys(verborgen).length > 0 && <div className="hint" style={{ marginTop: 6 }}>Verborgen: {Object.entries(verborgen).map(([id, naam], i) => (
            <span key={id}>{i ? ', ' : ''}{naam} <button type="button" className="linkknop" onClick={() => verberg(id, naam, false)}>tonen</button></span>))}</div>}
        </div>
      </div>
    </div>);
}

const STAND = { ok: 'in orde', let: 'aandacht', actie: 'actie nodig' };
const QTegel = ({ icon: I, l, n, k, sub, onClick, st }) => (
  <button type="button" className={`qd-tegel${st ? ` st-${st}` : ''}`} onClick={onClick} title="Klik voor de lijst met deze tickets">
    <I size={18} /><span className="l">{l}{STAND[st] && <em>{STAND[st]}</em>}</span><span className="n" style={k && !st ? { color: `var(--${k})` } : undefined}>{nl(n)}</span>{sub && <span className="s">{sub}</span>}
  </button>);

function MiniRij({ t, rood, acties }) {
  return (
    <div className={`qd-mini${rood ? ' rood' : ''}`}>
      <button type="button" className="qd-mini-t" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} title="Ticket openen">{hoog(t.priority) && <AlertTriangle size={12} style={{ color: 'var(--rd)' }} />} {t.title}</button>
      <span className="hint" style={{ margin: 0 }}>{t.company} · {duur(t.hours)}{t.escalated ? ' · geëscaleerd' : ''}{t.overdue ? ' · te laat' : ''}</span>
      <span className="qd-mini-knop"><SnelActies t={t} klaar={acties?.klaar} compact escaleren={!!acties?.escaleren} hoofd={false} mee={false} /></span>
    </div>);
}

// Snel toewijzen aan een collega (één keuze in de lijst, zonder het ticket te openen)
function Toewijzen({ t, acties }) {
  if (!acties?.toewijzen || !acties.members?.length) return null;
  return (
    <select className="qd-wijs" value="" title="Toewijzen aan een collega" aria-label="Toewijzen aan"
      onChange={(e) => { const v = e.target.value; if (v) acties.toewijzen([t.id], v); }}>
      <option value="">{t.unassigned ? 'Toewijzen...' : 'Ander...'}</option>
      {acties.members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
    </select>);
}

function Personen({ groepen, onKies }) {
  const max = Math.max(1, ...groepen.map((g) => g.items.length));
  if (!groepen.length) return <div className="hint">Geen medewerkers in deze queue.</div>;
  return (
    <>
      <div className="qd-legenda">{Object.entries(FASE).map(([k, [l, c]]) => <span key={k}><i style={{ background: c }} />{l}</span>)}</div>
      {groepen.map((g) => {
        const tel = { nieuw: 0, bezig: 0, wacht: 0, laat: 0 };
        g.items.forEach((t) => { tel[fase(t)] += 1; });
        return (
          <button key={g.id} type="button" className={`qd-balkrij${g.id === 'niemand' ? ' niemand' : ''}`} onClick={() => g.items.length && onKies(g)} title="Klik voor de tickets van deze persoon">
            <span className="qd-naam">{g.id === 'niemand' ? <><UserX size={12} /> Niemand</> : g.name}</span>
            <span className="qd-balk gestapeld" style={{ width: `${(g.items.length * 100) / max}%`, minWidth: g.items.length ? 6 : 0 }}>
              {Object.entries(tel).map(([k, n]) => n > 0 && <i key={k} style={{ flex: n, background: FASE[k][1] }} title={`${FASE[k][0]}: ${n}`} />)}</span>
            <b>{g.items.length}</b>
            <small className="qd-fasen">{Object.entries(tel).filter(([, n]) => n).map(([k2, n]) => `${n} ${FASE[k2][0].toLowerCase()}`).join(' · ')}</small></button>);
      })}
    </>);
}

// Groot overzicht: sorteren, zoeken, selecteren en bulkacties
function overzicht(o) {
  return openModal((close) => <Overzicht {...o} close={close} />, { xl: true });
}

const KOLOM = [['number', 'Ticket'], ['title', 'Onderwerp'], ['company', 'Klant'], ['contact', 'Contact'], ['assigned', 'Behandelaar'], ['status', 'Status'],
  ['priority', 'Prioriteit'], ['type', 'Soort'], ['hours', 'Leeftijd'], ['dueAt', 'Deadline'], ['lastActivity', 'Bijgewerkt']];
const datumTijd = (s) => { if (!s) return ''; const d = new Date(s); return Number.isNaN(d.getTime()) ? s : d.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
const geleden = (s) => { if (!s) return ''; const h = (Date.now() - Date.parse(s)) / 36e5; return Number.isNaN(h) ? '' : `${duur(Math.max(0, h))} geleden`; };

function Overzicht({ titel, lijst, level, acties, sort = 'hours', richting = -1, close }) {
  const [s, setS] = useState([sort, richting]);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState([]);
  // v2.158.1: altijd zonder filters openen. Het filter werd onthouden voor alle tegels (bijv. 'Alleen van mij' of een behandelaar),
  // waardoor de lijst onder 'Nieuw / te verdelen' veel minder tickets toonde dan de tegel telde.
  const [tf, setTf] = useState({ ...LEEG });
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
