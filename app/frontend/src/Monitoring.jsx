// Monitoring servicedesk: servicedeskdoelen en productiviteit per medewerker en per klant (sd.kpi).
// Niet voor management maar voor de dagelijkse sturing: halen we de deadlines, wie loopt achter, welke klant vraagt veel.
import { Fragment, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArrowDownToLine, BarChart3, Building2, CalendarClock, Clock, Gauge, LayoutDashboard, Target, TrendingUp, Users } from 'lucide-react';
import { api } from './api.js';
import { openTicket } from './store.jsx';
import { Msg } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox, Vernieuw, csv } from './ui.jsx';
import { Filterbalk, KpiStrook } from './Rijk.jsx';
import { Donut, Kolommen, Lijn, Meter, Spark, Staven, nl } from './Grafiek.jsx';

const pc = (v) => (v == null ? '-' : `${nl(v, v % 1 ? 1 : 0)}%`);
const duur = (h) => {
  if (h == null) return '-';
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  if (h < 24) return `${nl(h, h < 10 && h % 1 ? 1 : 0)} uur`;
  const d = h / 24;
  return `${nl(d, d < 10 && d % 1 ? 1 : 0)} ${Math.round(d * 10) === 10 ? 'dag' : 'dagen'}`;
};
const datum = (s) => (s ? new Date(s).toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '-');
const kleur = (v, doel, hoger = true) => (v == null ? 'mu' : (hoger ? v >= doel : v <= doel) ? 'gr' : (hoger ? v >= doel - 10 : v <= doel * 1.5) ? 'or' : 'rd');
const NIV = { l1: ['L1', 'g'], l2: ['L2', ''], overig: ['overig', 'mu'] };

// ---------------------------------------------------------------- periode
const isoD = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const PERIODES = [['week', 'Deze week'], ['vweek', 'Vorige week'], ['maand', 'Deze maand'], ['vmaand', 'Vorige maand'], ['kwartaal', 'Dit kwartaal'],
  ['vkwartaal', 'Vorig kwartaal'], ['d7', 'Laatste 7 dagen'], ['d30', 'Laatste 30 dagen'], ['d90', 'Laatste 90 dagen'], ['jaar', 'Dit jaar'], ['d365', 'Laatste 12 maanden'], ['eigen', 'Kies datums...']];
function bereik(k) {
  const n = new Date();
  const dag = new Date(n.getFullYear(), n.getMonth(), n.getDate());
  const ma = new Date(dag); ma.setDate(dag.getDate() - ((dag.getDay() + 6) % 7));
  const y = dag.getFullYear(); const q = Math.floor(dag.getMonth() / 3) * 3;
  switch (k) {
    case 'week': return [ma, dag];
    case 'vweek': { const v = new Date(ma); v.setDate(ma.getDate() - 7); const z = new Date(ma); z.setDate(ma.getDate() - 1); return [v, z]; }
    case 'maand': return [new Date(y, dag.getMonth(), 1), dag];
    case 'vmaand': return [new Date(y, dag.getMonth() - 1, 1), new Date(y, dag.getMonth(), 0)];
    case 'kwartaal': return [new Date(y, q, 1), dag];
    case 'vkwartaal': return [new Date(y, q - 3, 1), new Date(y, q, 0)];
    case 'jaar': return [new Date(y, 0, 1), dag];
    default: { const v = new Date(dag); v.setDate(dag.getDate() - (+k.slice(1) || 30) + 1); return [v, dag]; }
  }
}

// ---------------------------------------------------------------- bouwstenen
const Kaart = ({ icon: I, titel, uitleg, rechts, children }) => (
  <div className="mg-kaart">
    {titel && <h3><span>{I && <I size={17} />}{titel}</span>{rechts}</h3>}
    {uitleg ? <p className="mg-uitleg">{uitleg}</p> : <div style={{ height: 10 }} />}
    {children}
  </div>);
// Percentagebalk met doelstreep
const Doel = ({ v, doel, sub, breed = 120 }) => (
  <div className="mon-doel" title={v == null ? 'Geen tickets met een deadline' : `doel ${doel}%`}>
    <div className="mon-doel-r"><b style={{ color: `var(--${kleur(v, doel)})` }}>{pc(v)}</b>{sub && <span>{sub}</span>}</div>
    <div className="mon-doel-b" style={{ width: breed }}><i style={{ width: `${v || 0}%`, background: `var(--${kleur(v, doel)})` }} /><em style={{ left: `${doel}%` }} /></div>
  </div>);
const Aandeel = ({ pct }) => <div className="mon-aandeel"><i style={{ width: `${Math.min(100, pct || 0)}%` }} /></div>;

// Sorteerbare tabel; klik op een rij klapt de details eronder uit
function Tabel({ kolommen, rijen, sort: start, uit, onUit, detail, leeg = 'Geen gegevens in deze periode.' }) {
  const [s, setS] = useState(start);
  const lijst = useMemo(() => {
    const k = kolommen.find((x) => x.k === s?.k);
    if (!k) return rijen;
    const w = k.s || ((r) => r[k.k]);
    return [...rijen].sort((a, b) => {
      const x = w(a); const y = w(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * (s.op ? 1 : -1);
    });
  }, [rijen, s, kolommen]);
  if (!rijen.length) return <div className="hint">{leeg}</div>;
  return (
    <div style={{ overflowX: 'auto' }}>
      <table className="mon-tabel">
        <thead><tr>{kolommen.map((k) => (
          <th key={k.k} title={k.t} className={k.r ? 'r' : ''} onClick={() => setS({ k: k.k, op: s?.k === k.k ? !s.op : !!k.op })}>
            {k.l}{s?.k === k.k ? (s.op ? ' ▲' : ' ▼') : ''}</th>))}</tr></thead>
        <tbody>{lijst.map((r) => (
          <Fragment key={r.id}>
            <tr className={`${onUit ? 'klik' : ''} ${uit === r.id ? 'uit' : ''}`} onClick={() => onUit && onUit(uit === r.id ? null : r.id)}>
              {kolommen.map((k) => <td key={k.k} className={k.r ? 'r' : ''}>{k.w ? k.w(r) : r[k.k] ?? '-'}</td>)}</tr>
            {uit === r.id && detail && <tr className="mon-detail"><td colSpan={kolommen.length}>{detail(r)}</td></tr>}
          </Fragment>))}</tbody>
      </table>
    </div>);
}

// Tickets van een medewerker of klant, met snelle filters
function Tickets({ lijst, standaard = 'laat', metKlant = true, metWie = true }) {
  const FILTERS = [['laat', 'Te laat afgerond', (t) => t.onTime === false], ['over', 'Open over de deadline', (t) => t.overdue],
    ['open', 'Alles open', (t) => t.open], ['af', 'Afgerond', (t) => !!t.completed && !t.open], ['nieuw', 'Nieuw in periode', (t) => t.createdInPeriod]];
  const tel = Object.fromEntries(FILTERS.map(([k, , f]) => [k, lijst.filter(f).length]));
  const [f, setF] = useState(tel[standaard] ? standaard : FILTERS.find(([k]) => tel[k])?.[0] || 'nieuw');
  const zicht = lijst.filter(FILTERS.find(([k]) => k === f)[2]).slice(0, 200);
  return (
    <div>
      <div className="mon-filters">{FILTERS.map(([k, l]) => (
        <button key={k} type="button" className={f === k ? 'aan' : ''} onClick={() => setF(k)} disabled={!tel[k]}>{l} <b>{tel[k]}</b></button>))}</div>
      {zicht.length ? (
        <table className="mon-tabel klein">
          <thead><tr><th>Ticket</th>{metKlant && <th>Klant</th>}{metWie && <th>Wie</th>}<th>Prioriteit</th><th>Aangemaakt</th><th>Deadline</th><th>Afgerond</th><th>Status</th></tr></thead>
          <tbody>{zicht.map((t) => (
            <tr key={t.id} className="klik" onClick={() => openTicket(t.id)}>
              <td><b>{t.number}</b> {t.title}</td>{metKlant && <td>{t.company}</td>}{metWie && <td>{t.byName || <i className="hint" style={{ margin: 0 }}>niemand</i>}</td>}
              <td>{t.priority}</td><td>{datum(t.created)}</td>
              <td style={{ color: t.onTime === false || t.overdue ? 'var(--rd)' : undefined }}>{datum(t.due)}</td><td>{t.completed ? datum(t.completed) : '-'}</td>
              <td>{t.longRunning ? <Chip k="mu">langlopend</Chip> : t.waiting ? <Chip k="mu">{t.status}</Chip> : t.onTime === false ? <Chip k="r">te laat</Chip> : t.overdue ? <Chip k="r">over deadline</Chip> : t.onTime ? <Chip k="g">op tijd</Chip> : t.status}</td>
            </tr>))}</tbody>
        </table>) : <div className="hint">Geen tickets.</div>}
      {lijst.filter(FILTERS.find(([k]) => k === f)[2]).length > 200 && <div className="hint">De eerste 200 worden getoond.</div>}
    </div>);
}

// ---------------------------------------------------------------- scherm
export function Monitoring() {
  const [periode, setPeriode] = useState('d30');
  const [eigen, setEigen] = useState(() => bereik('d30').map(isoD));
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('overzicht');
  const [mwUit, setMwUit] = useState(null);
  const [klUit, setKlUit] = useState(null);
  const [alleenSd, setAlleenSd] = useState(true);
  const [zoekK, setZoekK] = useState('');
  const [bezig, setBezig] = useState(false);

  const laad = (fresh, p = periode, e = eigen) => {
    const [van, tot] = p === 'eigen' ? e : bereik(p).map(isoD);
    setBezig(true);
    return api('sd.kpi', { from: van, to: tot, fresh: !!fresh }, { quiet: true }).then((x) => { setD(x); setBezig(false); })
      .catch((err) => { setD({ error: err.message }); setBezig(false); });
  };
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const kiesPeriode = (p) => { setPeriode(p); if (p !== 'eigen') laad(false, p); else if (d && d.from) setEigen([d.from, d.to]); };
  const exporteer = () => {
    if (tab === 'klanten') {
      csv(`servicedesk-klanten-${d.from}-${d.to}.csv`, [['Klant', 'Nieuw', '% van alle tickets', 'Afgerond', 'Open', 'Open over deadline', 'Deadlines gehaald %', 'Te laat', 'SLA %', 'Doorlooptijd mediaan (uur)', 'Naar L2', 'Uren', 'Declarabel', 'Monitoring-alerts'],
        ...d.customers.map((k) => [k.name, k.created, k.share, k.resolved, k.open, k.overdueOpen, k.deadlinePct ?? '', k.late, k.slaPct ?? '', k.medianHours ?? '', k.escalated, k.hours, k.billable, k.alerts])]);
    } else {
      csv(`servicedesk-medewerkers-${d.from}-${d.to}.csv`, [['Medewerker', 'Niveau', 'Afgerond', 'Per werkdag', 'Op tijd', 'Te laat', 'Deadlines gehaald %', 'SLA %', 'Eerste reactie mediaan (uur)', 'Eerste reactie binnen doel %',
        'Doorlooptijd mediaan (uur)', 'Open', 'Open over deadline', 'Uren', 'Contracturen in periode', 'Bezetting %', 'Declarabel', 'Declarabel %', 'Uren tickets', 'Uren projecten', 'Uren overig', 'Uren per ticket'],
      ...d.employees.map((m) => [m.name, m.level.toUpperCase(), m.resolved, m.perDay, m.onTime, m.late, m.deadlinePct ?? '', m.slaPct ?? '', m.firstResponseMedianH ?? '', m.firstResponseGoalPct ?? '',
        m.medianHours ?? '', m.open, m.overdueOpen, m.hours, m.available ?? '', m.utilizationPct ?? '', m.billable, m.billablePct ?? '', m.ticketHours, m.projectHours, m.otherHours, m.hoursPerTicket ?? ''])]);
    }
  };

  const periodeTekst = d && d.from ? `${new Date(d.from).toLocaleDateString('nl-NL', { day: 'numeric', month: 'short', year: 'numeric' })} t/m ${new Date(d.to).toLocaleDateString('nl-NL', { day: 'numeric', month: 'short', year: 'numeric' })} · ${d.workdays} werkdagen` : '';
  // v2.161: geen eigen kop meer; periode, eigen datums, CSV en Vernieuwen staan in de werkbalk (alleen binnen .mon, Management verandert niet)
  const hero = (inhoud) => (
    <>
      <Filterbalk className="mon-werkbalk" label="Monitoring: periode en export" rechts={<>
        {d && d.kpi && <Btn s icon={ArrowDownToLine} onClick={exporteer} title={tab === 'klanten' ? 'Klanten als CSV' : 'Medewerkers als CSV'}>CSV</Btn>}
        <Vernieuw s label="" title="Vernieuwen (opnieuw uit Autotask)" onClick={() => laad(true)} />
      </>}>
        <b className="mon-werkbalk-t"><Gauge size={16} /> Doelen en productiviteit</b>
        <select className="wb-keuze" value={periode} onChange={(e) => kiesPeriode(e.target.value)} aria-label="Periode" title="Periode">
          {PERIODES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        {periode === 'eigen' && <>
          <input type="date" value={eigen[0]} onChange={(e) => setEigen([e.target.value, eigen[1]])} className="mon-datum" aria-label="Van" />
          <span className="mon-stand">t/m</span>
          <input type="date" value={eigen[1]} onChange={(e) => setEigen([eigen[0], e.target.value])} className="mon-datum" aria-label="Tot en met" />
          <Btn s v="p" onClick={() => laad(false, 'eigen', eigen)}>Toon</Btn></>}
        <span className="mon-stand" title={d && d.kpi ? `${periodeTekst} · stand ${d.at}` : undefined}>{d && d.kpi ? `${periodeTekst} · stand ${d.at}` : 'Deadlines, SLA, reactietijd en werk per medewerker en per klant, uit Autotask'}</span>
      </Filterbalk>
      {inhoud}
    </>);
  if (!d) return <>{hero(null)}<Loading text="Cijfers berekenen uit Autotask..." /></>;
  if (d.error) return <>{hero(null)}<Msg kind="warn">{d.error}</Msg></>;

  const k = d.kpi; const g = d.goals;
  const naar = (t) => { setTab(t); window.scrollTo?.({ top: 0 }); };
  const mws = d.employees.filter((m) => !alleenSd || m.level !== 'overig');
  const ticketsVan = (f) => d.tickets.filter(f);

  const tabs = (
    <div className="mg-tabs">
      {[['overzicht', 'Overzicht', LayoutDashboard], ['medewerkers', 'Medewerkers', Users], ['klanten', 'Klanten', Building2], ['trend', 'Trend en drukte', TrendingUp]].map(([kk, l, I]) => (
        <button key={kk} type="button" className={tab === kk ? 'aan' : ''} onClick={() => setTab(kk)}><I size={15} />{l}</button>))}
    </div>);
  const KK = { gr: 'g', or: 'o', rd: 'r' };
  const tegels = (
    <KpiStrook className="mon-strook" label="Servicedesk in cijfers" items={[
      { key: 'deadline', l: 'Deadlines gehaald', n: pc(k.deadlinePct), s: `doel ${g.deadline}% · ${nl(k.late)} te laat${k.lateMedianH ? ` (mediaan ${duur(k.lateMedianH)})` : ''}`, k: KK[kleur(k.deadlinePct, g.deadline)], onClick: () => naar('medewerkers'), title: 'Klik: per medewerker bekijken' },
      { key: 'sla', l: 'SLA gehaald', n: pc(k.slaPct), s: `${nl(k.resolved)} afgerond`, k: KK[kleur(k.slaPct, g.deadline)] },
      { key: 'reactie', l: `Eerste reactie binnen ${g.firstResponseMin} min`, n: pc(k.firstResponseGoalPct), s: `mediaan ${duur(k.firstResponseMedianH)}`, k: KK[kleur(k.firstResponseGoalPct, 80)] },
      { key: 'l1', l: 'Afgehandeld door L1', n: pc(k.l1Pct), s: `doel ${g.l1}% · ${nl(k.escalated)} naar L2 (${pc(k.escalationPct)})`, k: KK[kleur(k.l1Pct, g.l1)] },
      { key: 'af', l: 'Afgerond', n: nl(k.resolved), s: `${nl(k.resolvedPerDay, 1)} per werkdag · ${nl(k.created)} nieuw` },
      { key: 'open', l: 'Open nu', n: nl(k.open), s: `${nl(k.overdue)} te laat · ${nl(k.dueSoon)} binnen 24 u · ${nl(k.unassigned)} zonder behandelaar`, k: k.overdue ? 'o' : 'g' },
    ]} />);

  // ---------- medewerkerstabel
  const mwKol = [
    { k: 'name', l: 'Medewerker', op: true, w: (m) => <><b>{m.name}</b> <Chip k={NIV[m.level][1]}>{NIV[m.level][0]}</Chip></> },
    { k: 'resolved', l: 'Afgerond', r: true, t: 'Tickets die deze medewerker in de periode afrondde', w: (m) => <>{nl(m.resolved)} <span className="mon-sub">{nl(m.perDay, 1)}/dag</span></> },
    { k: 'deadlinePct', l: 'Deadlines', t: 'Afgeronde tickets vóór de deadline (dueDateTime) in Autotask', w: (m) => <Doel v={m.deadlinePct} doel={g.deadline} breed={90} sub={`${m.late} te laat`} /> },
    { k: 'slaPct', l: 'SLA', r: true, w: (m) => <b style={{ color: `var(--${kleur(m.slaPct, g.deadline)})` }}>{pc(m.slaPct)}</b> },
    { k: 'firstResponseMedianH', l: '1e reactie', r: true, op: true, t: `Mediaan; tussen haakjes het deel binnen ${g.firstResponseMin} minuten`, w: (m) => <>{duur(m.firstResponseMedianH)} <span className="mon-sub">{pc(m.firstResponseGoalPct)}</span></> },
    { k: 'medianHours', l: 'Doorlooptijd', r: true, op: true, t: 'Mediaan van aanmaken tot afgerond', w: (m) => duur(m.medianHours) },
    { k: 'overdueOpen', l: 'Open', r: true, t: 'Open op naam; rood = over de deadline', w: (m) => <>{nl(m.open)}{m.overdueOpen ? <span className="mon-rood"> · {m.overdueOpen} te laat</span> : ''}{m.dueSoon ? <span className="mon-sub"> · {m.dueSoon} &lt;24u</span> : ''}</> },
    { k: 'utilizationPct', l: 'Uren', r: true, t: 'Geschreven uren; tussen haakjes t.o.v. de contracturen in de periode', w: (m) => <>{nl(m.hours, 1)} <span className="mon-sub">{m.utilizationPct != null ? pc(m.utilizationPct) : ''}</span></> },
    { k: 'billablePct', l: 'Declarabel', r: true, w: (m) => pc(m.billablePct) },
    { k: 'hoursPerTicket', l: 'Uur/ticket', r: true, op: true, w: (m) => (m.hoursPerTicket == null ? '-' : nl(m.hoursPerTicket, 1)) },
    { k: 'weeks', l: 'Per week', s: (m) => m.resolved, w: (m) => <Spark waarden={m.weeks} kleur="var(--hd)" breedte={90} hoogte={26} /> },
  ];
  const mwDetail = (m) => (
    <div className="mon-uitklap">
      <div className="mon-mini">
        <div><span>Deadlines</span><b style={{ color: `var(--${kleur(m.deadlinePct, g.deadline)})` }}>{pc(m.deadlinePct)}</b><em>{m.late} te laat{m.lateMedianH ? `, mediaan ${duur(m.lateMedianH)} over tijd` : ''}</em></div>
        <div><span>SLA</span><b>{pc(m.slaPct)}</b><em>afgeronde tickets met SLA</em></div>
        <div><span>Eerste reactie</span><b>{duur(m.firstResponseMedianH)}</b><em>{pc(m.firstResponseGoalPct)} binnen {g.firstResponseMin} min</em></div>
        <div><span>Open op naam</span><b>{nl(m.open)}</b><em>{m.overdueOpen} te laat · {m.waiting} wacht · oudste {m.oldestOpenDays} d</em></div>
        <div><span>Uren</span><b>{nl(m.hours, 1)}</b><em>{m.available != null ? `van ${nl(m.available)} contracturen (${pc(m.utilizationPct)})` : 'contracturen onbekend'}</em></div>
        <div><span>Waaraan</span><b>{nl(m.ticketHours, 1)} u tickets</b><em>{nl(m.projectHours, 1)} u projecten · {nl(m.otherHours, 1)} u overig</em></div>
        <div><span>Declarabel</span><b>{pc(m.billablePct)}</b><em>{nl(m.billable, 1)} u · € {nl(m.revenue)}</em></div>
        {m.topCompany && <div><span>Meeste tickets van</span><b>{m.topCompany.name}</b><em>{m.topCompany.pct}% ({m.topCompany.count})</em></div>}
      </div>
      <Tickets lijst={ticketsVan((t) => t.by === m.id)} metWie={false} standaard={m.late ? 'laat' : 'over'} />
    </div>);

  // ---------- klantentabel
  const klanten = d.customers.filter((x) => !zoekK || x.name.toLowerCase().includes(zoekK.toLowerCase()));
  const klKol = [
    { k: 'name', l: 'Klant', op: true, w: (x) => <b>{x.name}</b> },
    { k: 'created', l: 'Nieuwe tickets', r: true, w: (x) => <div className="mon-rij"><span>{nl(x.created)}</span><Aandeel pct={(x.created * 100) / Math.max(1, d.customers[0]?.created || 1)} /><span className="mon-sub">{pc(x.share)}</span></div> },
    { k: 'resolved', l: 'Afgerond', r: true },
    { k: 'open', l: 'Open', r: true, w: (x) => <>{nl(x.open)}{x.overdueOpen ? <span className="mon-rood"> · {x.overdueOpen} te laat</span> : ''}</> },
    { k: 'deadlinePct', l: 'Deadlines', w: (x) => <Doel v={x.deadlinePct} doel={g.deadline} breed={90} sub={x.late ? `${x.late} te laat` : ''} /> },
    { k: 'slaPct', l: 'SLA', r: true, w: (x) => pc(x.slaPct) },
    { k: 'medianHours', l: 'Doorlooptijd', r: true, op: true, w: (x) => duur(x.medianHours) },
    { k: 'escalated', l: 'Naar L2', r: true },
    { k: 'hours', l: 'Uren', r: true, t: 'Uren op tickets van deze klant; tussen haakjes declarabel', w: (x) => <>{nl(x.hours, 1)} <span className="mon-sub">({nl(x.billable, 1)})</span></> },
    { k: 'alerts', l: 'Alerts', r: true, t: 'Monitoring-alerts (tellen niet mee in de rest)' },
  ];
  const klDetail = (x) => (
    <div className="mon-uitklap">
      {x.priorities.length > 0 && <div className="mon-sub" style={{ marginBottom: 8 }}>Prioriteit nieuwe tickets: {x.priorities.map(([p, n]) => `${p} ${n}`).join(' · ')}</div>}
      <Tickets lijst={ticketsVan((t) => t.companyId === x.id)} metKlant={false} standaard="nieuw" />
    </div>);

  return (
    <div className="mg mon">
      {hero(<>{tegels}{tabs}</>)}
      {bezig && <div className="hint" style={{ marginTop: -8 }}>Bijwerken...</div>}

      {tab === 'overzicht' && <>
        {d.signals.length > 0 && (
          <Kaart icon={AlertTriangle} titel="Aandachtspunten">
            <div className="mg-punten">{d.signals.map((s, i) => <div key={i} className="mg-punt"><i style={{ background: `var(--${{ err: 'rd', warn: 'or', info: 'hd' }[s.level]})` }} /><b>{{ err: 'Kritiek', warn: 'Aandacht', info: 'Info' }[s.level]}</b><span>{s.text}</span></div>)}</div>
          </Kaart>)}
        <Kaart icon={Target} titel="Scorebord medewerkers" uitleg={`Halen we de deadlines? Groen = doel (${g.deadline}%) gehaald. Klik voor de tickets erachter.`}
          rechts={<Btn s onClick={() => naar('medewerkers')}>Alle cijfers</Btn>}>
          <div className="mon-scores">{d.employees.filter((m) => m.level !== 'overig' && (m.resolved || m.open)).map((m) => (
            <button key={m.id} type="button" className="mon-score" onClick={() => { setMwUit(m.id); naar('medewerkers'); }}>
              <div className="mon-score-k"><b>{m.name}</b><Chip k={NIV[m.level][1]}>{NIV[m.level][0]}</Chip></div>
              <Doel v={m.deadlinePct} doel={g.deadline} breed="100%" sub={`${m.late} te laat`} />
              <div className="mon-score-c">
                <span><b>{nl(m.resolved)}</b> afgerond</span>
                <span><b>{pc(m.slaPct)}</b> SLA</span>
                <span className={m.overdueOpen ? 'mon-rood' : ''}><b>{m.overdueOpen}</b> open te laat</span>
                <span><b>{m.utilizationPct != null ? pc(m.utilizationPct) : nl(m.hours, 0) + ' u'}</b> {m.utilizationPct != null ? 'bezet' : 'geschreven'}</span>
              </div>
              <Spark waarden={m.weeks} kleur="var(--hd)" breedte={200} hoogte={28} />
            </button>))}</div>
        </Kaart>
        <div className="mg-raster-2">
          <Kaart icon={CalendarClock} titel="Deadlines per prioriteit" uitleg="Hoeveel afgeronde tickets vóór de deadline klaar waren, per prioriteit.">
            <div style={{ overflowX: 'auto' }}><table className="mon-tabel">
              <thead><tr><th>Prioriteit</th><th className="r">Nieuw</th><th className="r">Afgerond</th><th>Deadlines</th><th className="r">Doorlooptijd</th><th className="r">Open</th></tr></thead>
              <tbody>{d.priorities.map((p) => (
                <tr key={p.priority}><td><b>{p.priority}</b></td><td className="r">{nl(p.created)}</td><td className="r">{nl(p.resolved)}</td>
                  <td><Doel v={p.deadlinePct} doel={g.deadline} breed={90} sub={p.late ? `${p.late} te laat` : ''} /></td><td className="r">{duur(p.medianHours)}</td><td className="r">{nl(p.open)}</td></tr>))}</tbody>
            </table></div>
          </Kaart>
          <Kaart icon={Building2} titel="Meeste tickets per klant" uitleg={`Nieuwe tickets in de periode (${nl(k.customers)} klanten). Klik voor alle klanten.`} rechts={<Btn s onClick={() => naar('klanten')}>Alle klanten</Btn>}>
            <Staven rijen={d.customers.filter((x) => x.created).slice(0, 8).map((x) => [x.name, x.created])} />
          </Kaart>
        </div>
        <div className="mg-raster-2">
          <Kaart icon={Gauge} titel="Wie lost het op?" uitleg={`Doel: ${g.l1}% van de tickets wordt door de servicedesk (L1) afgehandeld.`}>
            <div style={{ display: 'flex', gap: 18, alignItems: 'center', flexWrap: 'wrap' }}>
              <Meter pct={k.l1Pct || 0} label="door L1" drempels={[g.l1, g.l1 - 10]} />
              <Donut delen={[['L1 servicedesk', k.l1Resolved, 'gr'], ['L2 escalatie', k.l2Resolved, 'navy'], ['Overig', k.otherResolved, 'mu2']]} midden={nl(k.resolved)} sub="afgerond" maat={150} />
            </div>
          </Kaart>
          <Kaart icon={Clock} titel="Oudste open tickets" uitleg="Zonder langlopende tickets.">
            {d.oldest.length ? d.oldest.map((t) => (
              <div key={t.id} className="mg-punt" style={{ cursor: 'pointer' }} onClick={() => openTicket(t.id)}>
                <i style={{ background: `var(--${t.days > 14 ? 'rd' : 'or'})` }} /><b>{t.days} d</b><span>{t.number} · {t.title} · {t.company}{t.level ? ` · ${t.level.toUpperCase()}` : ''}{t.assigned ? ` · ${t.assigned}` : ' · niemand'}</span></div>))
              : <div className="hint">Geen open tickets.</div>}
          </Kaart>
        </div>
      </>}

      {tab === 'medewerkers' && (
        <Kaart icon={Users} titel="Per medewerker" uitleg={`Afgerond = tickets die de medewerker in de periode afrondde. Deadlines: afgerond vóór de deadline in Autotask (doel ${g.deadline}%; langlopende tickets tellen niet mee). Uren t.o.v. contracturen = bezetting. Klik op een medewerker voor de tickets.`}
          rechts={<label className="chk" style={{ margin: 0 }}><input type="checkbox" checked={alleenSd} onChange={(e) => setAlleenSd(e.target.checked)} /><span>Alleen L1 en L2</span></label>}>
          <Tabel kolommen={mwKol} rijen={mws} sort={{ k: 'resolved', op: false }} uit={mwUit} onUit={setMwUit} detail={mwDetail} />
        </Kaart>)}

      {tab === 'klanten' && (
        <Kaart icon={Building2} titel="Tickets per klant" uitleg={`Nieuw = aangemaakt in de periode (${periodeTekst}); open = nu open. Monitoring-alerts staan apart. Klik op een klant voor de tickets.`}
          rechts={<div style={{ width: 240 }}><SearchBox value={zoekK} onChange={setZoekK} placeholder="Klant zoeken..." /></div>}>
          <Tabel kolommen={klKol} rijen={klanten} sort={{ k: 'created', op: false }} uit={klUit} onUit={setKlUit} detail={klDetail} />
        </Kaart>)}

      {tab === 'trend' && <>
        <div className="mg-raster-2">
          <Kaart icon={BarChart3} titel="Tickets per week" uitleg="Binnengekomen en afgerond.">
            <Lijn labels={d.trend.map((w) => w.week.slice(5))} reeksen={[{ naam: 'Binnengekomen', kleur: 'hd', waarden: d.trend.map((w) => w.created) },
              { naam: 'Afgerond', kleur: 'gr', waarden: d.trend.map((w) => w.resolved) }]} hoogte={210} />
          </Kaart>
          <Kaart icon={Target} titel="Doelen per week" uitleg={`Deadlines gehaald (doel ${g.deadline}%) en het aandeel van L1 (doel ${g.l1}%).`}>
            <Lijn labels={d.trend.map((w) => w.week.slice(5))} eenheid="%" reeksen={[{ naam: 'Deadlines gehaald', kleur: 'navy', waarden: d.trend.map((w) => w.deadlinePct ?? 0) },
              { naam: 'Door L1', kleur: 'cy', waarden: d.trend.map((w) => w.l1Pct ?? 0) }]} hoogte={210} />
          </Kaart>
        </div>
        <div className="mg-raster-2">
          <Kaart icon={CalendarClock} titel="Drukte per weekdag" uitleg="Nieuwe tickets per dag van de week.">
            <Kolommen labels={['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo']} reeksen={[{ naam: 'Nieuw', kleur: 'hd', waarden: d.weekday }]} hoogte={190} />
          </Kaart>
          <Kaart icon={Clock} titel="Drukte per uur" uitleg="Wanneer komen de tickets binnen? Handig voor de bezetting.">
            <Kolommen labels={d.hourOfDay.map((_, u) => `${u}`).slice(6, 21)} reeksen={[{ naam: 'Nieuw', kleur: 'cy', waarden: d.hourOfDay.slice(6, 21) }]} hoogte={190} />
          </Kaart>
        </div>
        <div className="mg-raster-2">
          <Kaart icon={Clock} titel="Doorlooptijd (mediaan)" uitleg="Van aanmaken tot afgerond.">
            <Staven rijen={[['L1 servicedesk', k.medianHoursL1 || 0], ['L2 escalatie', k.medianHoursL2 || 0], ['Alles', k.medianHours || 0]]} eenheid=" uur" dec={1} />
          </Kaart>
          <Kaart icon={Gauge} titel="Uren en omzet per niveau" uitleg="Gewerkte en declarabele uren, en de omzet daarvan (tarief L1/L2 of het tarief van de rol).">
            <Kolommen labels={['L1', 'L2', 'Overig']} reeksen={[{ naam: 'Gewerkt', kleur: 'navy', waarden: [d.hours.l1, d.hours.l2, d.hours.overig] },
              { naam: 'Declarabel', kleur: 'cy', waarden: [d.billable.l1, d.billable.l2, d.billable.overig] }]} dec={1} hoogte={190} />
            <div className="hint" style={{ margin: '6px 0 0' }}>Omzet: L1 € {nl(d.revenue.l1)} · L2 € {nl(d.revenue.l2)} · totaal € {nl((d.revenue.l1 || 0) + (d.revenue.l2 || 0) + (d.revenue.overig || 0))}</div>
          </Kaart>
        </div>
      </>}
      <div className="hint" style={{ textAlign: 'center' }}>
        {k.noDeadline ? `${nl(k.noDeadline)} afgeronde tickets hadden geen deadline en tellen niet mee bij deadlines. ` : ''}
        {k.alertsCreated ? `${nl(k.alertsCreated)} monitoring-alerts staan buiten deze cijfers. ` : ''}
        {k.longRunning ? `${nl(k.longRunning)} langlopende tickets tellen niet mee voor deadline en SLA.` : ''}
      </div>
    </div>);
}
