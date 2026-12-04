// Dashboard boven de L1-queue (triage) en de L2-queue (escalaties), v2.71: alles wat je moet weten in één oogopslag en elk
// onderdeel klikbaar naar een groot overzicht (sorteren, filteren, selecteren en bulkacties).
import { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, ArrowUpFromLine, CheckCircle2, Clock, EyeOff, Flame, GitMerge, Hand, Hourglass, Inbox, ListChecks, Puzzle, Timer, UserCheck, UserX, Users, X } from 'lucide-react';
import { openModal, toast } from './overlays.jsx';
import { act } from './api.js';
import { AllesVink, Btn, Chip, SearchBox, csv } from './ui.jsx';
import { naast, openTicket } from './store.jsx';
import { SnelActies } from './SnelActies.jsx';
import { nl } from './Grafiek.jsx';
import { problemMaken, samenvoegen } from './Problem.jsx';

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
  const nieuw = echt.filter((t) => t.isNew || t.unassigned || t.escalated);   // L2: nieuw, geëscaleerd en nog open
  const triageLaat = nieuw.filter((t) => t.hours > triageMin / 60);
  const laat = echt.filter((t) => t.overdue);
  const prio = echt.filter((t) => hoog(t.priority));
  const wacht = echt.filter((t) => t.waiting);
  const lang = echt.filter((t) => t.longRunning);
  const kritiek = echt.filter((t) => t.overdue || (hoog(t.priority) && (t.isNew || t.unassigned)) || ((t.isNew || t.unassigned) && t.hours > triageMin / 60));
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

  return (
    <div className="qd">
      <div className="qd-tegels">
        <QTegel icon={Inbox} l={L1 ? 'Nieuw / niet opgepakt' : 'Op te pakken'} n={nieuw.length} k={nieuw.length ? 'or' : 'gr'} sub={L1 ? (triageLaat.length ? `${triageLaat.length} langer dan ${triageMin} min` : 'alles binnen de tijd') : `nieuw, geëscaleerd en nog open${echt.filter((t) => t.escalated).length ? ` · ${echt.filter((t) => t.escalated).length} geëscaleerd` : ''}`} onClick={() => toon(L1 ? 'Nieuwe tickets' : 'Op te pakken: nieuw, geëscaleerd en nog open', nieuw, { sort: 'hours', richting: -1 })} />
        {L1 && <QTegel icon={Timer} l={`Triage > ${triageMin} min`} n={triageLaat.length} k={triageLaat.length ? 'rd' : 'gr'} sub="nog niemand op gezet" onClick={() => toon(`Triage te laat (> ${triageMin} min)`, triageLaat, { sort: 'hours', richting: -1 })} />}
        <QTegel icon={AlertTriangle} l="Over de deadline" n={laat.length} k={laat.length ? 'rd' : 'gr'} sub="SLA verlopen" onClick={() => toon('Over de deadline', laat)} />
        <QTegel icon={Flame} l="Hoge prioriteit" n={prio.length} k={prio.length ? 'rd' : 'gr'} sub={`${prio.filter((t) => t.unassigned).length} zonder behandelaar`} onClick={() => toon('Hoge prioriteit', prio)} />
        <QTegel icon={Hourglass} l="Wacht" n={wacht.length} sub="op klant, leverancier of collega" onClick={() => toon('Wachtende tickets', wacht)} />
        {mon.length > 0 && <QTegel icon={Activity} l="Monitoring-alerts" n={mon.length} k="pu" sub={`${mon.filter((t) => t.isNew || t.unassigned).length} niet opgepakt`} onClick={() => toon('Monitoring-alerts', mon)} />}
        {toonProblems && <QTegel icon={Puzzle} l="Problems" n={problems.length} k={problems.length ? 'pu' : 'gr'} sub={problems.length ? `${incOpen} open incident(en) eronder` : 'geen terugkerende storingen'} onClick={() => toon('Open problems', problems)} />}
        <QTegel icon={ListChecks} l="Open totaal" n={echt.length} sub={`${lang.length} langlopend (buiten SLA)`} onClick={() => toon(L1 ? 'Alle open tickets L1' : 'Alle open escalaties', echt)} />
      </div>

      <div className="qd-raster">
        <div className="card qd-kaart">
          <h3><Inbox size={17} /><span style={{ flex: 1 }}>{L1 ? 'Nieuwe tickets' : 'Op te pakken'}</span><Btn s onClick={() => toon(L1 ? 'Nieuwe tickets' : 'Op te pakken: nieuw, geëscaleerd en nog open', nieuw, { sort: 'hours', richting: -1 })}>Alles ({nieuw.length})</Btn></h3>
          {!nieuw.length && <div className="hint">Niets op te pakken. Mooi zo.</div>}
          {[...nieuw].sort((a, b) => b.hours - a.hours).slice(0, 6).map((t) => <MiniRij key={t.id} t={t} rood={t.hours > triageMin / 60} acties={acties} />)}
        </div>

        <div className="card qd-kaart">
          <h3><Flame size={17} /><span style={{ flex: 1 }}>Kritisch</span><Btn s onClick={() => toon('Kritisch: te laat, hoge prioriteit of triage verlopen', kritiek)}>Alles ({kritiek.length})</Btn></h3>
          {!kritiek.length && <div className="hint">Geen kritische tickets.</div>}
          {[...kritiek].sort((a, b) => (b.overdue - a.overdue) || (hoog(b.priority) - hoog(a.priority)) || b.hours - a.hours).slice(0, 6).map((t) => <MiniRij key={t.id} t={t} rood acties={acties} />)}
        </div>

        {toonProblems && (
          <div className="card qd-kaart">
            <h3><Puzzle size={17} /><span style={{ flex: 1 }}>Problems</span><Btn s onClick={() => toon('Open problems', problems)}>Alles ({problems.length})</Btn></h3>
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
          {leeftijd.map(([l, x]) => (
            <button key={l} type="button" className="qd-balkrij" onClick={() => x.length && toon(`Open tickets: ${l}`, x)}>
              <span className="qd-naam">{l}</span><span className="qd-balk"><i style={{ width: `${(x.length * 100) / maxL}%`, background: l.startsWith('>') ? '#c0392b' : l.startsWith('1-3') ? '#f0a020' : '#1b7ea9' }} /></span><b>{x.length}</b></button>))}
        </div>

        <div className="card qd-kaart">
          <h3><UserCheck size={17} /><span style={{ flex: 1 }}>Meeste tickets per klant</span></h3>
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

const QTegel = ({ icon: I, l, n, k, sub, onClick }) => (
  <button type="button" className="qd-tegel" onClick={onClick} title="Klik voor het overzicht">
    <I size={18} /><span className="l">{l}</span><span className="n" style={k ? { color: `var(--${k})` } : undefined}>{nl(n)}</span>{sub && <span className="s">{sub}</span>}
  </button>);

function MiniRij({ t, rood, acties }) {
  return (
    <div className={`qd-mini${rood ? ' rood' : ''}`}>
      <button type="button" className="qd-mini-t" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} title="Ticket openen">{hoog(t.priority) && <AlertTriangle size={12} style={{ color: 'var(--rd)' }} />} {t.title}</button>
      <span className="hint" style={{ margin: 0 }}>{t.company} · {duur(t.hours)}{t.escalated ? ' · geëscaleerd' : ''}{t.overdue ? ' · te laat' : ''}</span>
      <span className="qd-mini-knop"><SnelActies t={t} klaar={acties?.klaar} compact escaleren={!!acties?.escaleren} /></span>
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
            <b>{g.items.length}</b></button>);
      })}
    </>);
}

// Groot overzicht: sorteren, zoeken, selecteren en bulkacties
function overzicht(o) {
  return openModal((close) => <Overzicht {...o} close={close} />, { wide: true });
}

const KOLOM = [['number', 'Ticket'], ['title', 'Onderwerp'], ['company', 'Klant'], ['assigned', 'Behandelaar'], ['status', 'Status'], ['priority', 'Prioriteit'], ['hours', 'Leeftijd']];

function Overzicht({ titel, lijst, level, acties, sort = 'hours', richting = -1, close }) {
  const [s, setS] = useState([sort, richting]);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const rijen = lijst.filter((t) => !q || `${t.number} ${t.title} ${t.company} ${t.contact || ''} ${t.contactEmail || ''} ${t.assigned} ${t.status}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => { const [k, r] = s; const va = a[k] ?? ''; const vb = b[k] ?? ''; return (typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb), 'nl')) * r; });
  const doe = async (fn) => { const r = await fn(); if (r !== false) close(true); };
  const ids = sel;
  const gekozen = lijst.filter((t) => sel.includes(t.id));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ListChecks size={18} />{titel} <Chip>{lijst.length}</Chip></h3>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <div style={{ flex: 1, minWidth: 220 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek ticket, klant, contactpersoon, behandelaar..." /></div>
        <Btn s onClick={() => csv(`${titel.replace(/[^\w-]+/g, '-')}.csv`, [KOLOM.map(([, l]) => l), ...rijen.map((t) => KOLOM.map(([k]) => (k === 'hours' ? duur(t.hours) : t[k] ?? '')))])}>CSV</Btn>
      </div>
      {sel.length > 0 && acties && (
        <div className="sdq-bulk"><b>{sel.length} gekozen</b>
          {acties.oppakken && <Btn s v="p" icon={Hand} onClick={() => doe(() => acties.oppakken(ids))}>Oppakken</Btn>}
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
      <div style={{ maxHeight: '62vh', overflow: 'auto' }}>
        <table className="vastkop">
          <thead><tr><th style={{ width: 28 }}><AllesVink ids={rijen.map((t) => t.id)} value={sel} onChange={setSel} label="" /></th>
            {KOLOM.map(([k, l]) => <th key={k} className="tegelklik" onClick={() => setS(([ok, r]) => [k, ok === k ? -r : (k === 'hours' ? -1 : 1)])}>{l}{s[0] === k ? (s[1] > 0 ? ' ▲' : ' ▼') : ''}</th>)}<th>Snel</th></tr></thead>
          <tbody>{rijen.map((t) => (
            <tr key={t.id} style={t.overdue ? { background: 'rgba(192,57,43,.05)' } : undefined}>
              <td><input type="checkbox" checked={sel.includes(t.id)} onChange={(e) => setSel((x) => (e.target.checked ? [...x, t.id] : x.filter((y) => y !== t.id)))} /></td>
              <td><small>{t.number}</small></td>
              <td><button type="button" className="tv-open" {...naast('ticket', t.id)} onClick={() => { close(null); openTicket(t.id); }}>{t.title}</button>
                {t.monitoring && <Chip k="pu">monitoring</Chip>}{t.longRunning && <Chip k="mu">langlopend</Chip>}
                {t.kind === 'problem' && <Chip k="pu"><Puzzle size={10} /> problem{t.incidentsOpen != null ? ` · ${t.incidentsOpen}` : ''}</Chip>}{t.problemId && <Chip k="pu" title="Hoort bij een problem">bij problem</Chip>}</td>
              <td><small>{t.company}</small></td>
              <td>{t.unassigned ? <Chip k="o">niemand</Chip> : <small>{t.assigned}</small>}</td>
              <td><small>{t.waiting ? 'wacht' : t.status}</small>{t.overdue && <Chip k="r">te laat</Chip>}</td>
              <td>{t.priority && <Chip k={hoog(t.priority) ? 'r' : 'mu'}>{t.priority}</Chip>}</td>
              <td><small>{duur(t.hours)}</small></td>
              <td><SnelActies t={t} klaar={acties?.klaar} compact escaleren={level === 'l1'} openen={false} /></td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && <div className="hint" style={{ padding: 10 }}>Niets gevonden.</div>}
      </div>
      <div className="foot"><button className="btn p" onClick={() => close(null)}>Sluiten</button></div>
    </>);
}
