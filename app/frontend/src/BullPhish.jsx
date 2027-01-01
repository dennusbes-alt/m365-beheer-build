// Bewaking > BullPhish ID (v2.98): security awareness per klant inzien. BullPhish mailt per klant een gebruikersrapport (CSV) naar
// een Justdata-mailbox; de app leest die en toont of medewerkers de trainingen echt volgen en hoe de phishingtests gingen.
// Alleen inzage; export als PDF voor de klant en CSV per medewerker.
import { useEffect, useState } from 'react';
import { ArrowLeft, ArrowUpDown, Building2, CalendarClock, CalendarPlus, CheckCircle2, ChevronDown, ChevronRight, FileDown, FileText, FileUp, GraduationCap, Link2, Mail, Pencil, RefreshCw, Search, ShieldAlert, ShieldCheck, Trash2, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading, SubNav, csv, Tijd, MeerMenu } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { openBedrijf } from './store.jsx';
import { naarM365 } from './koppelingen.js';
import MailInrichten from './MailInrichten.jsx';
import { exportsInlezen } from './Importeren.jsx';

const RISICO = { hoog: ['Extra aandacht', 'r'], middel: ['Aandacht', 'o'], laag: ['Goed', 'g'] };
const pct = (v) => (v == null ? '-' : `${v}%`);
const kl = (v, goed = 80, matig = 50) => (v == null ? 'mu' : v >= goed ? 'g' : v >= matig ? 'o' : 'r');
const klOm = (v) => (v == null ? 'mu' : v <= 5 ? 'g' : v <= 15 ? 'o' : 'r');
const datum = (iso) => (iso ? iso.slice(0, 10).split('-').reverse().join('-') : '-');

function Balk({ v, k }) {
  return <div className="bp-balk" title={pct(v)}><span className={`bp-${k}`} style={{ width: `${v || 0}%` }} /></div>;
}

function Trend({ punten, veld }) {
  const p = punten.filter((x) => x[veld] != null);
  if (p.length < 2) return null;
  const w = 90, h = 22;
  const xy = p.map((x, i) => `${(i / (p.length - 1)) * w},${h - (x[veld] / 100) * h}`).join(' ');
  return <svg width={w} height={h + 2} aria-label="Verloop"><polyline points={xy} fill="none" stroke="var(--hd)" strokeWidth="1.6" /></svg>;
}

// v2.122.4: nieuwe opmaak (klantkaarten zoals Pax8) en campagneplanning per klant (ontvangers en schema; zie h_bpcampagne.py).
const KLEUREN = ['#1b7ea9', '#00aeef', '#1b8a55', '#7c4dbd', '#c2410c', '#0f766e', '#b45309', '#be185d', '#003f6b', '#4f46e5'];
const kleurVan = (t) => KLEUREN[[...String(t || '?')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7) % KLEUREN.length];
const initialen = (t) => String(t || '?').replace(/\b(b\.?v\.?|bv|holding|de|het|van)\b/gi, '').trim().split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
const Logo = ({ t }) => <span className="px-logo" style={{ background: kleurVan(t) }}>{initialen(t)}</span>;
const PLAN_ST = { sent: ['verzonden', 'mu'], opened: ['geopend', 'b'], clicked: ['geklikt', 'o'], submitted: ['gegevens ingevuld', 'r'], reported: ['gemeld', 'g'],
  started: ['gestart', 'b'], completed: ['voltooid', 'g'], failed: ['niet geslaagd', 'r'], missing: ['niet ontvangen', 'o'] };
const SOORT_I = { phishing: Mail, training: GraduationCap };

const KL_FILTERS = [
  ['alle', 'Alle klanten', () => true],
  ['aandacht', 'Extra aandacht', (k) => k.riskUsers > 0],
  ['nooit', 'Nooit begonnen', (k) => k.neverStarted > 0],
  ['inrichten', 'In BullPhish inrichten', (k) => k.setupDue > 0],
  ['gepland', 'Met planning', (k) => k.plans > 0],
  ['zonder', 'Zonder planning', (k) => !k.plans],
  ['oud', 'Rapport oud', (k) => k.ageDays > 10 && !k.imported],
];
const KL_SORT = {
  naam: ['Klant (A-Z)', (a, b) => a.name.localeCompare(b.name, 'nl')],
  users: ['Meeste medewerkers', (a, b) => (b.users || 0) - (a.users || 0)],
  deelname: ['Laagste deelname eerst', (a, b) => (a.participation ?? 101) - (b.participation ?? 101)],
  nooit: ['Meeste nooit begonnen', (a, b) => (b.neverStarted || 0) - (a.neverStarted || 0)],
  klik: ['Hoogste klikpercentage', (a, b) => (b.clickRate ?? -1) - (a.clickRate ?? -1)],
  risico: ['Meeste extra aandacht', (a, b) => (b.riskUsers || 0) - (a.riskUsers || 0)],
  volgende: ['Eerstvolgende campagne', (a, b) => String(a.nextPlan?.[0] || '9999').localeCompare(String(b.nextPlan?.[0] || '9999'))],
  oud: ['Oudste rapport eerst', (a, b) => String(a.received || '9999').localeCompare(String(b.received || '9999'))],
};

export default function BullPhish() {
  const [st, setSt] = useState(null);
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [f, setF] = useState('alle');
  const [sorteer, setSorteer] = useState('naam');
  const [open, setOpen] = useState(null);
  const laad = (fresh) => api('bp.overzicht', { fresh: !!fresh }, { quiet: true, achter: !fresh }).then(setD).catch((e) => setD({ error: e.message, customers: [], totals: {} }));
  useEffect(() => { api('bp.status', {}, { quiet: true }).then((s) => { setSt(s); laad(false); }).catch((e) => { setSt({ problem: e.message }); laad(false); }); }, []);
  if (!st) return <div className="klanten breed"><Loading /></div>;
  const inlezen = async () => { if (await exportsInlezen()) { const s = await api('bp.status', {}, { quiet: true }).catch(() => st); setSt(s); setD(null); laad(true); } };
  if (open) return <Klant sleutel={open.key} basis={open} terug={() => { setOpen(null); laad(false); }} st={st} herlaad={() => laad(true)} />;
  if (!d) return <div className="klanten breed"><Loading text="BullPhish-rapporten uit de mailbox lezen..." /></div>;
  const t = d.totals || {};
  const alle = [...d.customers, ...(d.planOnly || []).map((k) => ({ ...k, planOnly: true }))];
  const fn = (KL_FILTERS.find((x) => x[0] === f) || KL_FILTERS[0])[2];
  const zoek = q.trim().toLowerCase();
  const lijst = alle.filter(fn).filter((k) => !zoek || `${k.name} ${k.domain}`.toLowerCase().includes(zoek)).sort(KL_SORT[sorteer][1]);
  const nieuw = async () => { if (await campagneVenster({ klanten: alle })) laad(false); };
  return (
    <div className="klanten breed">
      <Hero icon={GraduationCap} titel="BullPhish ID" sub={<>Security awareness per klant: volgen medewerkers de trainingen, hoe gaan de phishingtests en wat staat er gepland.
        {st.mailbox ? ` Uitkomsten uit de rapporten die BullPhish naar ${st.mailbox} mailt${st.imports ? ' en ingelezen exports' : ''}.` : st.imports ? ' Uitkomsten uit ingelezen exports.' : ''} {d.at ? `Bijgewerkt ${d.at}.` : ''}</>}
        acties={<>
          <Btn v="p" icon={CalendarPlus} onClick={nieuw}>Campagne plannen</Btn>
          <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); if (!st.configured) api('bp.status', {}, { quiet: true }).then(setSt).catch(() => {}); }}>Vernieuwen</Btn>
          <MeerMenu s={false} items={[
            { icon: FileUp, label: 'Exports inlezen', hidden: !st.canImport, title: 'Training- en Phishing-gebruikersrapporten (CSV) van BullPhish ID inlezen', onClick: inlezen },
            { icon: FileDown, label: 'Overzicht als CSV', onClick: () => csv('bullphish-klanten.csv', [['Klant', 'Domein', 'Medewerkers', 'Doet mee %', 'Afgerond %', 'Alles afgerond', 'Nooit begonnen', 'Phishing verstuurd', 'Klik %', 'Ingevuld %', 'Extra aandacht', 'Laatste rapport', 'Geplande campagnes', 'Eerstvolgende'],
            ...alle.map((k) => [k.name, k.domain, k.users ?? '', k.participation ?? '', k.completionRate ?? '', k.fullyTrained ?? '', k.neverStarted ?? '', k.phishSent ?? '', k.clickRate ?? '', k.submitRate ?? '', k.riskUsers ?? '', k.received || '', k.plans || 0, k.nextPlan ? `${datum(k.nextPlan[0])} ${k.nextPlan[1]}` : ''])]) },
          ]} /></>}>
        <Kpi icon={Building2} n={alle.length} l="Klanten" k="b" onClick={() => setF('alle')} />
        <Kpi icon={Users} n={t.users ?? 0} l="Medewerkers met BullPhish" k="c" onClick={() => setSorteer('users')} />
        <Kpi icon={GraduationCap} n={t.trainingUsers ? `${Math.round((t.anyCompleted * 100) / t.trainingUsers)}%` : '-'} l="Doet mee aan training" k="g" onClick={() => setSorteer('deelname')} />
        <Kpi icon={GraduationCap} n={t.neverStarted ?? 0} l="Nooit begonnen" k={t.neverStarted ? 'r' : 'g'} onClick={() => setF('nooit')} />
        <Kpi icon={Mail} n={t.phishSent ? `${Math.round((t.phishClicked * 100) / t.phishSent)}%` : '-'} l="Klikt op phishing" k="o" onClick={() => setSorteer('klik')} />
        <Kpi icon={CalendarClock} n={t.setupDue ?? 0} l={`In BullPhish inrichten (${t.plans || 0} gepland)`} k={t.setupDue ? 'r' : 'g'} onClick={() => setF('inrichten')} />
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!st.configured && st.problem && st.problem !== d.error && <Msg kind="warn">{st.problem}</Msg>}
      {!st.configured && !st.problem && <Msg kind="info">De rapporten van BullPhish worden nog niet ingelezen. {st.admin ? 'Stel de mailbox in onder Instellingen > Dark Web ID en BullPhish ID.' : 'De app-beheerder stelt dit in onder Instellingen > Dark Web ID en BullPhish ID.'} Campagnes plannen kan al wel.</Msg>}
      {t.scanner > 0 && <Msg kind="warn">Bij {t.scanner} klant{t.scanner === 1 ? '' : 'en'} klikt (bijna) iedereen op elke phishingtest. Dat is vrijwel zeker een linkscanner (bijv. Microsoft Defender Safe Links) en geen mensen. Zet de BullPhish-afzenders op de uitzonderingslijst (Safe Links en Advanced Delivery / phishing-simulatie).</Msg>}
      {t.setupDue > 0 && <Msg kind="warn">{t.setupDue} geplande ronde{t.setupDue === 1 ? '' : 's'} start{t.setupDue === 1 ? '' : 'en'} binnen 7 dagen en {t.setupDue === 1 ? 'is' : 'zijn'} nog niet in BullPhish ingericht. BullPhish heeft geen koppeling: richt de campagne in het BullPhish-portaal in en vink hem daarna af in de klant.</Msg>}
      <div className="cd-balk px-klbalk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant of domein..." /></div>
        <div className="rk-pills" style={{ margin: 0 }}>{KL_FILTERS.map(([k, l, fx]) => { const n = alle.filter(fx).length; return (k === 'alle' || n) ? <button type="button" key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{l}<span>{n}</span></button> : null; })}</div>
        <label className="px-sort"><ArrowUpDown size={14} /><select value={sorteer} onChange={(e) => setSorteer(e.target.value)} aria-label="Sorteren">{Object.entries(KL_SORT).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></label>
      </div>
      <div className="cd-lijst">
        {!lijst.length && <div className="rk-leeg"><GraduationCap size={34} /><b>Geen klanten in deze selectie</b><span>{alle.length ? 'Kies een ander filter of wis het zoeken.' : 'Nog geen rapporten en geen planning. Plan een campagne of lees de exports in.'}</span></div>}
        {lijst.map((k) => (
          <div key={k.key} className={`cd-kaart bp-kaart ${k.riskUsers ? 's-mislukt' : k.planOnly ? 's-gemaakt' : (k.participation ?? 0) >= 80 ? 's-getekend' : 's-tekenen'}`}>
            <div className="cd-rij" onClick={() => setOpen(k)}>
              <Logo t={k.name} />
              <span className="cd-naam"><b>{k.name}</b>
                <small>{k.planOnly ? 'nog geen rapport uit BullPhish' : k.imported ? `uit export${k.period ? ` · ${k.period}` : ''}` : k.domain}{k.manual ? ' · handmatig gekoppeld' : ''}{k.users ? ` · ${k.users} medewerkers` : ''}</small></span>
              {!k.planOnly && <>
                <span className="bp-maat" title="Doet mee = minstens één training afgerond"><small>Doet mee</small><b className={`bp-t-${kl(k.participation)}`}>{pct(k.participation)}</b><Balk v={k.participation} k={kl(k.participation)} /></span>
                <span className="bp-maat" title="Afgeronde trainingen van alle verstuurde"><small>Afgerond</small><b className={`bp-t-${kl(k.completionRate)}`}>{pct(k.completionRate)}</b><Trend punten={k.trend || []} veld="completionRate" /></span>
                <span className="bp-maat" title="Geklikt of gegevens ingevuld"><small>Klikt</small><b className={`bp-t-${klOm(k.clickRate)}`}>{pct(k.clickRate)}</b>{k.scannerSuspect ? <Chip k="o">scanner?</Chip> : <small>{k.phishSent || 0} verstuurd</small>}</span>
                <span className="bp-maat"><small>Aandacht</small><b className={k.riskUsers ? 'bp-t-r' : 'bp-t-g'}>{k.riskUsers || 0}</b><small>{k.neverStarted || 0} nooit begonnen</small></span></>}
              <span className="bp-plan">{k.nextPlan ? <><small>Volgende campagne</small><b>{datum(k.nextPlan[0])}</b><small>{k.nextPlan[1]}</small></> : <small className="hint">geen planning</small>}
                {k.setupDue > 0 && <Chip k="r">{k.setupDue} inrichten</Chip>}</span>
              <ChevronRight size={17} />
            </div>
          </div>))}
      </div>
    </div>);
}

function Klant({ sleutel, basis, terug, st, herlaad }) {
  const [d, setD] = useState(null);
  const [plan, setPlan] = useState(null);
  const [deel, setDeel] = useState(basis.planOnly ? 'campagnes' : 'overzicht');
  const [filter, setFilter] = useState('');
  const [q, setQ] = useState('');
  const [openU, setOpenU] = useState(null);
  const laad = () => {
    if (!basis.planOnly) api('bp.klant', { key: sleutel }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
    else setD({ ...basis, report: { users: [], training: [], phishing: [] }, history: [] });
    api('bp.plan.lijst', { key: sleutel }, { quiet: true }).then(setPlan).catch((e) => { setPlan({ items: [], recipients: [] }); toast(e.message, 'e'); });
  };
  useEffect(() => { laad(); }, [sleutel]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading /></div>;
  if (d.error) return <div className="klanten breed"><Btn s icon={ArrowLeft} onClick={terug}>Terug</Btn><Msg kind="warn">{d.error}</Msg></div>;
  const r = d.report;
  const users = r.users.filter((g) => (!filter || (filter === 'risico' ? g.risk === 'hoog' : filter === 'niets' ? g.trAssigned && !g.trCompleted : filter === 'geklikt' ? g.phClicked : filter === 'klaar' ? g.trAssigned && g.trCompleted === g.trAssigned : true))
    && (!q || `${g.name} ${g.email} ${g.position}`.toLowerCase().includes(q.toLowerCase())));
  const pdf = async () => {
    const met = await openModal((close) => <PdfKeuze naam={d.name} close={close} />);
    if (met != null) await act('bp.pdf', { key: sleutel, users: met }, { msg: 'Rapport maken...' });
  };
  const koppel = async () => {
    const x = await openModal((close) => <Koppelen d={d} close={close} />);
    if (x && await act('bp.koppel', { key: sleutel, ...x }, { msg: 'Koppelen...' })) { toast('Gekoppeld.', 'g'); laad(); herlaad(); }
  };
  const klant = { key: sleutel, name: d.name, companyId: d.companyId, tid: d.tid };
  const nieuw = async (item) => { if (await campagneVenster({ klant, item, ontvangers: plan?.recipients || [] })) laad(); };
  const items = plan?.items || [];
  const due = items.reduce((n, p) => n + p.setupDue.length, 0);
  // per ontvanger alle campagnes uit het rapport (training en phishing), nieuwste eerst
  const camps = [...r.training.map((c) => ({ ...c, kind: 'training' })), ...r.phishing.map((c) => ({ ...c, kind: 'phishing' }))].sort((a, b) => String(b.date).localeCompare(String(a.date)));
  const vanU = (g) => camps.map((c) => ({ ...c, status: g.camps?.[c.kind]?.[`${c.name}|${c.date}`] || '' })).filter((c) => c.status);
  return (
    <div className="klanten breed">
      <div className="btns" style={{ marginBottom: 8 }}><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn></div>
      <Hero icon={GraduationCap} titel={d.name} sub={basis.planOnly ? 'BullPhish ID · nog geen rapport ontvangen; de planning staat hieronder.' : `BullPhish ID · ${d.domain} · rapport van ${d.received} (${r.file})`}
        acties={<>
          <Btn v="p" icon={CalendarPlus} onClick={() => nieuw(null)}>Campagne plannen</Btn>
          {!basis.planOnly && <Btn icon={FileText} onClick={pdf}>Rapport (PDF)</Btn>}
          {!basis.planOnly && <Btn icon={FileDown} onClick={() => csv(`bullphish-${d.domain}.csv`, [['Naam', 'E-mail', 'Functie', 'Trainingen ontvangen', 'Afgerond', 'Niet geslaagd', 'Afgerond %', 'Phishingtests', 'Geklikt', 'Gegevens ingevuld', 'Beoordeling'],
            ...r.users.map((g) => [g.name, g.email, g.position, g.trAssigned, g.trCompleted, g.trFailed, g.trRate ?? '', g.phTargeted, g.phClicked, g.phSubmitted, RISICO[g.risk][0]])])}>CSV</Btn>}
          {d.tid && <Btn s icon={ShieldCheck} onClick={() => naarM365({ tid: d.tid, company: d.name, view: 'users' })}>Microsoft 365</Btn>}
          {d.companyId != null && <Btn s icon={Building2} onClick={() => openBedrijf(d.companyId)}>Bedrijf</Btn>}
          {!basis.planOnly && (st.directie || st.admin) && <Btn s icon={Link2} onClick={koppel}>Koppelen</Btn>}</>}>
        {!basis.planOnly && <>
          <Kpi icon={Users} n={d.users} l="Medewerkers met BullPhish" k="b" />
          <Kpi icon={GraduationCap} n={pct(d.participation)} l={`Doet mee aan training (${d.anyCompleted}/${d.trainingUsers})`} k={kl(d.participation) === 'mu' ? 'c' : kl(d.participation)} />
          <Kpi icon={GraduationCap} n={pct(d.completionRate)} l={`Trainingen afgerond (${d.completedAssignments}/${d.assignments})`} k={kl(d.completionRate) === 'mu' ? 'c' : kl(d.completionRate)} />
          <Kpi icon={Mail} n={pct(d.clickRate)} l={`Klikt op phishing (${d.phishClicked}/${d.phishSent})${d.scannerSuspect ? ' · vermoedelijk linkscanner' : ''}`} k={d.scannerSuspect ? 'o' : klOm(d.clickRate) === 'mu' ? 'c' : klOm(d.clickRate)} />
          <Kpi icon={ShieldAlert} n={d.phishSubmitted} l="Gegevens ingevuld" k={d.phishSubmitted ? 'r' : 'g'} /></>}
        <Kpi icon={CalendarClock} n={items.length} l={due ? `Campagnes · ${due} nog inrichten` : 'Geplande campagnes'} k={due ? 'r' : 'c'} onClick={() => setDeel('campagnes')} />
      </Hero>
      <SubNav value={deel} onChange={setDeel} items={[!basis.planOnly && ['overzicht', 'Overzicht', GraduationCap, 0, 'Trainingen, phishingtests en verloop'],
        ['campagnes', 'Campagnes en planning', CalendarClock, due || items.length, 'Ontvangers en schema per campagne'], !basis.planOnly && ['ontvangers', 'Per ontvanger', Users, r.users.length, 'Alle campagnes per medewerker']]} />
      {deel === 'overzicht' && <>
        <div className="sd-twee" style={{ marginTop: 12 }}>
          <CampTabel titel="Trainingen" I={GraduationCap} lijst={r.training} soort="training" />
          <CampTabel titel="Phishingtests" I={Mail} lijst={r.phishing} soort="phishing" />
        </div>
        {d.history.length > 1 && <div className="card" style={{ marginTop: 12 }}><b>Verloop over de rapporten</b>
          <table className="vastkop" style={{ marginTop: 6 }}><thead><tr><th>Rapport</th><th className="r">Medewerkers</th><th>Doet mee</th><th>Afgerond</th><th>Klikt</th></tr></thead>
            <tbody>{[...d.history].reverse().map((h) => <tr key={h.received}><td>{h.received}</td><td className="r">{h.users}</td><td>{pct(h.participation)}</td><td>{pct(h.completionRate)}</td><td>{pct(h.clickRate)}</td></tr>)}</tbody></table></div>}
      </>}
      {deel === 'campagnes' && <Campagnes items={items} laad={laad} bewerk={nieuw} />}
      {deel === 'ontvangers' && <>
        <div className="cd-balk px-klbalk" style={{ marginTop: 12 }}>
          <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek medewerker..." /></div>
          <div className="rk-pills" style={{ margin: 0 }}>{[['', 'Iedereen'], ['risico', 'Extra aandacht'], ['niets', 'Nog geen training afgerond'], ['geklikt', 'Geklikt op phishing'], ['klaar', 'Alles afgerond']].map(([k, l]) => <button type="button" key={k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}</button>)}</div>
        </div>
        <div className="cd-lijst">
          {!users.length && <div className="rk-leeg"><Users size={34} /><b>Geen medewerkers in deze selectie</b></div>}
          {users.map((g) => {
            const o = openU === g.email;
            const lijstU = o ? vanU(g) : [];
            return (
              <div key={g.email} className={`cd-kaart ${g.risk === 'hoog' ? 's-mislukt' : g.risk === 'middel' ? 's-tekenen' : 's-getekend'}${o ? ' open' : ''}`}>
                <div className="cd-rij" onClick={() => setOpenU(o ? null : g.email)}>
                  <Logo t={g.name} />
                  <span className="cd-naam"><b>{g.name}</b><small>{g.email}{g.position ? ` · ${g.position}` : ''}</small></span>
                  <span className="bp-maat"><small>Training</small>{g.trAssigned ? <Chip k={kl(g.trRate)}>{g.trCompleted}/{g.trAssigned} afgerond</Chip> : <span className="hint">-</span>}</span>
                  <span className="bp-maat"><small>Phishing</small>{g.phTargeted ? (g.phSubmitted ? <Chip k="r">{g.phSubmitted}x ingevuld</Chip> : g.phClicked ? <Chip k="o">{g.phClicked}x geklikt</Chip> : <Chip k="g">niet geklikt</Chip>) : <span className="hint">-</span>}</span>
                  <Chip k={RISICO[g.risk][1]}>{RISICO[g.risk][0]}</Chip>
                  {o ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
                </div>
                {o && <div className="cd-detail">
                  {!lijstU.length ? <span className="hint">Geen campagnes voor deze medewerker in het laatste rapport.</span>
                    : <table className="vastkop"><thead><tr><th>Campagne</th><th>Soort</th><th>Datum</th><th>Uitkomst</th></tr></thead>
                      <tbody>{lijstU.map((c) => { const [l, k] = PLAN_ST[c.status] || [c.status, 'mu']; return <tr key={c.kind + c.name + c.date}><td>{c.name}</td><td>{c.kind === 'training' ? 'Training' : 'Phishingtest'}</td><td>{datum(c.date)}</td><td><Chip k={k}>{l}</Chip></td></tr>; })}</tbody></table>}
                </div>}
              </div>);
          })}
        </div>
      </>}
    </div>);
}

function CampTabel({ titel, I, lijst, soort }) {
  return (
    <div className="card" style={{ padding: 0 }}>
      <div style={{ padding: '10px 12px 0' }}><b><I size={15} style={{ verticalAlign: -2 }} /> {titel}</b></div>
      {soort === 'training'
        ? <table className="vastkop"><thead><tr><th>Training</th><th>Datum</th><th className="r">Ontvangers</th><th className="r">Afgerond</th><th className="r">Niet geslaagd</th><th className="r">Nog open</th><th>Afgerond</th></tr></thead>
          <tbody>{lijst.map((c) => <tr key={c.name + c.date}><td>{c.name}</td><td>{datum(c.date)}</td><td className="r">{c.targets}</td><td className="r">{c.completed}</td><td className="r">{c.failed}</td><td className="r">{c.started + c.notStarted}</td><td><Chip k={kl(c.rate)}>{c.rate}%</Chip></td></tr>)}</tbody></table>
        : <table className="vastkop"><thead><tr><th>Phishingtest</th><th>Datum</th><th className="r">Verstuurd</th><th className="r">Geopend</th><th className="r">Geklikt</th><th className="r">Ingevuld</th><th>Klik</th></tr></thead>
          <tbody>{lijst.map((c) => <tr key={c.name + c.date}><td>{c.name}</td><td>{datum(c.date)}</td><td className="r">{c.sent}</td><td className="r">{c.opened}</td><td className="r">{c.clicked}</td><td className="r">{c.submitted}</td><td><Chip k={klOm(c.clickRate)}>{c.clickRate}%</Chip></td></tr>)}</tbody></table>}
      {!lijst.length && <div className="hint" style={{ padding: 12 }}>Geen {titel.toLowerCase()} in dit rapport.</div>}
    </div>);
}

function Campagnes({ items, laad, bewerk }) {
  const [open, setOpen] = useState(null);
  const ingericht = async (p, rondes, on = true) => { if (await act('bp.plan.ingericht', { id: p.id, rounds: rondes, on }, { msg: 'Opslaan...' })) laad(); };
  const weg = async (p) => { if (await ask(`Campagne "${p.name}" uit de planning halen? In BullPhish zelf verandert niets.`, 'Uit planning', true) && await act('bp.plan.weg', { id: p.id }, { msg: 'Weghalen...' })) { toast('Uit de planning gehaald.', 'g'); laad(); } };
  if (!items.length) return <div className="rk-leeg" style={{ marginTop: 12 }}><CalendarClock size={34} /><b>Nog geen campagnes gepland</b>
    <span>Plan per klant welke phishingtests en trainingen er lopen, voor wie en wanneer. De app waarschuwt als een ronde nog in BullPhish moet worden ingericht en toont daarna per ontvanger de uitkomst.</span>
    <Btn v="p" icon={CalendarPlus} onClick={() => bewerk(null)}>Campagne plannen</Btn></div>;
  return (
    <div className="cd-lijst" style={{ marginTop: 12 }}>
      <div className="hint" style={{ margin: 0 }}>BullPhish ID heeft geen koppeling om campagnes te starten: richt elke ronde in het BullPhish-portaal in en vink hem hier af. De uitkomst per ontvanger komt uit de rapporten.</div>
      {items.map((p) => {
        const o = open === p.id;
        const I = SOORT_I[p.kind] || Mail;
        const ont = p.recipients?.mode === 'users' ? `${p.recipients.users.length} gekozen medewerker${p.recipients.users.length === 1 ? '' : 's'}` : p.recipients?.mode === 'group' ? `groep "${p.recipients.group}"` : 'alle medewerkers';
        return (
          <div key={p.id} className={`cd-kaart ${p.setupDue.length ? 's-mislukt' : !p.active ? '' : p.done ? 's-getekend' : 's-tekenen'}${o ? ' open' : ''}`}>
            <div className="cd-rij" onClick={() => setOpen(o ? null : p.id)}>
              <span className={`bp-soort ${p.kind}`}><I size={18} /></span>
              <span className="cd-naam"><b>{p.name}</b><small>{p.kindLabel} · {ont} · {p.repeatLabel.toLowerCase()}{p.count ? ` (${p.count} rondes)` : ''} vanaf {datum(p.start)}{!p.active ? ' · gepauzeerd' : ''}</small></span>
              <span className="bp-plan">{p.next ? <><small>Volgende ronde</small><b>{datum(p.next)}</b><small>{p.time || ''}</small></> : <small className="hint">{p.done ? 'afgelopen' : 'geen ronde meer'}</small>}</span>
              {p.setupDue.length > 0 && <Chip k="r">inrichten: {p.setupDue.map(datum).join(', ')}</Chip>}
              {p.notSeen.length > 0 && <Chip k="o" title="Geen campagne gevonden in de rapporten rond deze datum">niet gezien: {p.notSeen.map(datum).join(', ')}</Chip>}
              {p.results.length > 0 && <Chip k="g">{p.results.length} ronde{p.results.length === 1 ? '' : 's'} met uitkomst</Chip>}
              {o ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
            </div>
            {o && <div className="cd-detail">
              <div className="btns" style={{ margin: '0 0 10px' }}>
                {p.setupDue.length > 0 && <Btn s icon={CheckCircle2} onClick={() => ingericht(p, p.setupDue)}>In BullPhish ingericht</Btn>}
                <Btn s icon={Pencil} onClick={() => bewerk(p)}>Bewerken</Btn>
                <Btn s v="d" icon={Trash2} onClick={() => weg(p)}>Uit planning</Btn>
                <span className="hint" style={{ margin: '0 0 0 auto' }}>Gepland door {p.createdBy || 'onbekend'}{p.updated ? ` · bijgewerkt ${p.updated}` : ''}</span>
              </div>
              {p.note && <div className="hint" style={{ marginTop: 0, whiteSpace: 'pre-wrap' }}>{p.note}</div>}
              <div className="bp-rondes">{p.rounds.map((rd) => {
                const res = p.results.find((x) => x.round === rd);
                const klaar = (p.setup || []).includes(rd);
                const toekomst = rd > new Date().toISOString().slice(0, 10);
                return <button type="button" key={rd} className={`bp-ronde${klaar ? ' ok' : ''}${res ? ' res' : ''}${toekomst ? ' toekomst' : ''}`} title={klaar ? 'Ingericht in BullPhish (klik om terug te zetten)' : 'Klik: ingericht in BullPhish'}
                  onClick={() => ingericht(p, [rd], !klaar)}><b>{datum(rd)}</b><small>{res ? 'uitkomst bekend' : klaar ? 'ingericht' : toekomst ? 'gepland' : 'niet ingericht'}</small></button>;
              })}</div>
              {p.results.map((x) => (
                <div key={x.round} className="card" style={{ padding: 0, marginTop: 10 }}>
                  <div style={{ padding: '10px 12px 4px' }}><b>Ronde {datum(x.round)}</b> <span className="hint">· in BullPhish: {x.campaign} ({datum(x.date)}) · {x.targets} ontvangers{p.kind === 'phishing' && x.clickRate != null ? ` · klik ${x.clickRate}%` : x.rate != null ? ` · afgerond ${x.rate}%` : ''}</span></div>
                  <table className="vastkop"><thead><tr><th>Ontvanger</th><th>E-mail</th><th>Uitkomst</th></tr></thead>
                    <tbody>{x.users.map((u) => { const [l, k] = PLAN_ST[u.status] || [u.status, 'mu']; return <tr key={u.email}><td>{u.name}</td><td><small>{u.email}</small></td><td><Chip k={k}>{l}</Chip></td></tr>; })}</tbody></table>
                </div>))}
            </div>}
          </div>);
      })}
    </div>);
}

// Venster: campagne plannen of bewerken (klant, soort, naam, ontvangers, schema).
export function campagneVenster({ klant, klanten, item, ontvangers = [] }) {
  return openModal((close) => <CampagneVenster klant={klant} klanten={klanten} item={item} ontvangers={ontvangers} close={close} />);
}

function CampagneVenster({ klant, klanten, item, ontvangers: basisOntv, close }) {
  const vandaag = new Date().toISOString().slice(0, 10);
  const [k, setK] = useState(klant || (item ? { key: item.key, name: item.company, companyId: item.companyId, tid: item.tid } : null));
  const [x, setX] = useState(() => ({ kind: 'phishing', name: '', start: vandaag, time: '09:00', repeat: 'quarter', count: 0, note: '', active: true, ...(item || {}),
    recipients: { mode: 'all', group: '', users: [], ...(item?.recipients || {}) } }));
  const [ontv, setOntv] = useState(basisOntv);
  const [q, setQ] = useState('');
  const [extra, setExtra] = useState('');
  const [nieuwKlant, setNieuwKlant] = useState(false);
  const [tenants, setTenants] = useState([]);
  const [bezig, setBezig] = useState(false);
  useEffect(() => { if (k?.key && !klant && !item) api('bp.plan.lijst', { key: k.key }, { quiet: true }).then((r) => setOntv(r.recipients || [])).catch(() => setOntv([])); }, [k?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (nieuwKlant && !tenants.length) api('customers', {}, { quiet: true }).then((r) => setTenants((r.customers || []).filter((t) => !t.own && t.domain))).catch(() => {}); }, [nieuwKlant]); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (v) => setX((o) => ({ ...o, ...v }));
  const zetR = (v) => setX((o) => ({ ...o, recipients: { ...o.recipients, ...v } }));
  const gekozen = new Set(x.recipients.users);
  const wissel = (e) => zetR({ users: gekozen.has(e) ? x.recipients.users.filter((u) => u !== e) : [...x.recipients.users, e] });
  const zoek = q.trim().toLowerCase();
  const zichtbaar = ontv.filter((u) => !zoek || `${u.name} ${u.email} ${u.position}`.toLowerCase().includes(zoek));
  const losse = x.recipients.users.filter((e) => !ontv.some((u) => u.email === e));
  const voegToe = () => { const nw = extra.split(/[\s,;]+/).map((s) => s.trim().toLowerCase()).filter((s) => /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(s)); if (nw.length) { zetR({ users: [...new Set([...x.recipients.users, ...nw])] }); setExtra(''); } };
  const opslaan = async () => {
    setBezig(true);
    const r = await act('bp.plan.opslaan', { item: { ...x, key: k?.key, company: k?.name, companyId: k?.companyId, tid: k?.tid } }, { msg: 'Campagne opslaan...' });
    setBezig(false);
    if (r) { toast(item ? 'Campagne bijgewerkt.' : 'Campagne gepland. Richt de eerste ronde in BullPhish in en vink hem af.', 'g'); close(true); }
  };
  return (
    <div className="bp-venster">
      <h3><CalendarPlus size={18} style={{ verticalAlign: -3 }} /> {item ? 'Campagne bewerken' : 'Campagne plannen'}{k ? ` · ${k.name}` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>BullPhish ID heeft geen koppeling: de app plant en controleert, de campagne zelf richt je in het BullPhish-portaal in. Zo zie je per klant wat er loopt, voor wie, en per ontvanger de uitkomst.</div>
      {!klant && !item && <>
        <label className="f">Klant</label>
        {!nieuwKlant ? <div className="row" style={{ gap: 8 }}>
          <select value={k?.key || ''} onChange={(e) => { const v = (klanten || []).find((c) => c.key === e.target.value); setK(v ? { key: v.key, name: v.name, companyId: v.companyId, tid: v.tid } : null); }} style={{ flex: 1 }}>
            <option value="">Kies de klant...</option>{(klanten || []).slice().sort((a, b) => a.name.localeCompare(b.name, 'nl')).map((c) => <option key={c.key} value={c.key}>{c.name} ({c.domain})</option>)}</select>
          <Btn s onClick={() => setNieuwKlant(true)}>Andere klant</Btn></div>
          : <div className="row" style={{ gap: 8 }}>
            <select value={k?.tid || ''} onChange={(e) => { const t = tenants.find((c) => c.id === e.target.value); setK(t ? { key: String(t.domain).toLowerCase(), name: t.name, tid: t.id } : null); }} style={{ flex: 1 }}>
              <option value="">Kies de Microsoft 365-klant...</option>{tenants.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.domain})</option>)}</select>
            <Btn s onClick={() => setNieuwKlant(false)}>Terug</Btn></div>}
      </>}
      <label className="f">Soort</label>
      <div className="rk-pills" style={{ margin: 0 }}>{[['phishing', 'Phishingtest', Mail], ['training', 'Training', GraduationCap]].map(([v, l, I]) => <button type="button" key={v} className={x.kind === v ? 'on' : ''} onClick={() => zet({ kind: v })}><I size={14} /> {l}</button>)}</div>
      <label className="f">{x.kind === 'phishing' ? 'Naam (phishing-kit of campagnenaam in BullPhish)' : 'Naam (cursus of campagnenaam in BullPhish)'}</label>
      <input value={x.name} onChange={(e) => zet({ name: e.target.value })} placeholder={x.kind === 'phishing' ? 'bijv. Microsoft 365 wachtwoord verlopen' : 'bijv. Phishing herkennen'} style={{ width: '100%' }} />
      <div className="bp-schema">
        <div><label className="f">Eerste ronde</label><input type="date" value={x.start} onChange={(e) => zet({ start: e.target.value })} /></div>
        <div><label className="f">Tijd</label><Tijd value={x.time} onChange={(e) => zet({ time: e.target.value })} /></div>
        <div><label className="f">Herhalen</label><select value={x.repeat} onChange={(e) => zet({ repeat: e.target.value })}>
          {[['once', 'Eenmalig'], ['month', 'Elke maand'], ['quarter', 'Elk kwartaal'], ['half', 'Elk halfjaar'], ['year', 'Elk jaar']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        {x.repeat !== 'once' && <div><label className="f">Aantal rondes</label><input type="number" min={0} max={60} value={x.count || ''} placeholder="doorlopend" onChange={(e) => zet({ count: +e.target.value || 0 })} style={{ width: 110 }} /></div>}
      </div>
      <label className="f">Ontvangers</label>
      <div className="rk-pills" style={{ margin: 0 }}>{[['all', 'Alle medewerkers'], ['group', 'Groep in BullPhish'], ['users', 'Gekozen medewerkers']].map(([v, l]) => <button type="button" key={v} className={x.recipients.mode === v ? 'on' : ''} onClick={() => zetR({ mode: v })}>{l}</button>)}</div>
      {x.recipients.mode === 'group' && <input value={x.recipients.group} onChange={(e) => zetR({ group: e.target.value })} placeholder="Naam van de groep in BullPhish, bijv. Financiële administratie" style={{ width: '100%', marginTop: 8 }} />}
      {x.recipients.mode === 'users' && <div className="bp-ontv">
        <div className="row" style={{ gap: 8, alignItems: 'center' }}>
          <div className="ts-zoek cd-zoek" style={{ flex: 1 }}><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek medewerker..." /></div>
          <span className="hint" style={{ margin: 0 }}>{x.recipients.users.length} gekozen</span>
          {ontv.length > 0 && <Btn s onClick={() => zetR({ users: [...new Set([...x.recipients.users, ...zichtbaar.map((u) => u.email)])] })}>Alle zichtbare</Btn>}
          {x.recipients.users.length > 0 && <Btn s onClick={() => zetR({ users: [] })}>Niemand</Btn>}
        </div>
        <div className="bp-ontvlijst">
          {!ontv.length && <span className="hint">Nog geen medewerkers bekend uit de rapporten van deze klant. Voeg e-mailadressen hieronder toe.</span>}
          {zichtbaar.map((u) => <label key={u.email} className={gekozen.has(u.email) ? 'on' : ''}><input type="checkbox" checked={gekozen.has(u.email)} onChange={() => wissel(u.email)} /><span><b>{u.name}</b><small>{u.email}{u.position ? ` · ${u.position}` : ''}</small></span></label>)}
          {losse.map((e) => <label key={e} className="on"><input type="checkbox" checked onChange={() => wissel(e)} /><span><b>{e}</b><small>handmatig toegevoegd</small></span></label>)}
        </div>
        <div className="row" style={{ gap: 8, marginTop: 6 }}><input value={extra} onChange={(e) => setExtra(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && voegToe()} placeholder="E-mailadressen toevoegen (meerdere met komma's)" style={{ flex: 1 }} /><Btn s onClick={voegToe}>Toevoegen</Btn></div>
      </div>}
      <label className="f">Notitie (optioneel)</label>
      <textarea value={x.note} onChange={(e) => zet({ note: e.target.value })} rows={2} placeholder="bijv. afgestemd met de klant, niet in de vakantieperiode" style={{ width: '100%' }} />
      {item && <Check checked={x.active} onChange={(v) => zet({ active: v })}>Actief (uitzetten = pauzeren, geen waarschuwingen meer)</Check>}
      <div className="foot"><button className="btn" onClick={() => close(false)}>Annuleren</button>
        <button className="btn p" disabled={bezig || !k || !x.name.trim()} onClick={opslaan}>{item ? 'Opslaan' : 'Plannen'}</button></div>
    </div>);
}

function PdfKeuze({ naam, close }) {
  const [met, setMet] = useState(true);
  return (
    <>
      <h3><FileText size={18} style={{ verticalAlign: -3 }} /> Rapport voor {naam}</h3>
      <div className="hint" style={{ marginTop: 0 }}>PDF in de Justdata-huisstijl, in gewone taal: samenvatting, advies, trainingen, phishingtests en verloop. Komt in Downloads en wordt geopend.</div>
      <Check checked={met} onChange={setMet}>Met de tabel per medewerker (namen en resultaten)</Check>
      <div className="hint">Twijfel je of de klant namen per medewerker wil zien (privacy/ondernemingsraad)? Laat de tabel dan weg; de rest is geanonimiseerd.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" onClick={() => close(met)}>PDF maken</button></div>
    </>);
}

function Koppelen({ d, close }) {
  const [naam, setNaam] = useState(d.name);
  const [tenants, setTenants] = useState([]);
  const [tid, setTid] = useState(d.tid || '');
  useEffect(() => { api('customers', {}, { quiet: true }).then((r) => setTenants((r.customers || []).filter((x) => !x.own))).catch(() => {}); }, []);
  return (
    <>
      <h3><Link2 size={18} style={{ verticalAlign: -3 }} /> {d.domain} koppelen</h3>
      <div className="hint" style={{ marginTop: 0 }}>De app herkent de klant aan het e-maildomein van de medewerkers in het rapport. Pas hier de naam aan of kies de Microsoft 365-klant als dat niet vanzelf goed gaat.</div>
      <label className="f">Naam in de app en in het rapport</label><input value={naam} onChange={(e) => setNaam(e.target.value)} style={{ width: '100%' }} />
      <label className="f">Microsoft 365-klant</label>
      <select value={tid} onChange={(e) => setTid(e.target.value)} style={{ width: '100%' }}><option value="">(automatisch op domein)</option>{tenants.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.domain})</option>)}</select>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        {d.manual && <button className="btn" onClick={() => close({})}>Koppeling weghalen</button>}
        <button className="btn p" onClick={() => close({ name: naam.trim(), tid })}>Opslaan</button></div>
    </>);
}

// ---------------------------------------------------------------- Instellingen
export function BullPhishKoppeling() {
  const [s, setS] = useState(null);
  const [mbx, setMbx] = useState('');
  const [test, setTest] = useState(null);
  const laad = () => api('bp.status', {}, { quiet: true }).then((r) => { setS(r); setMbx(r.mailbox); }).catch((e) => setS({ problem: e.message }));
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  return (
    <div className="card" style={{ padding: 18, marginBottom: 12 }}>
      <h3 style={{ marginTop: 0 }}><GraduationCap size={18} /> BullPhish ID {s.configured ? <Chip k="g">ingesteld</Chip> : <Chip k="mu">niet ingesteld</Chip>}</h3>
      <div className="hint" style={{ marginTop: 0 }}>BullPhish ID heeft geen API. De app leest daarom de automatische gebruikersrapporten (CSV) die BullPhish per klant mailt naar een vaste Justdata-mailbox. Alleen lezen; er verandert niets in BullPhish.</div>
      {s.problem && <Msg kind="warn">{s.problem}</Msg>}
      <ol className="siem-stappen">
        <li>Maak (of kies) een mailbox voor de rapporten, bijvoorbeeld een gedeelde mailbox "bullphish@...". Vul die hieronder in.</li>
        <li>BullPhish ID: Reporting &gt; Automate Report &gt; Schedule &gt; nieuwe automatisering, per klant (SMB organization): <b>User report</b>, vink <b>Phishing</b> en <b>Training</b> aan, frequentie <b>Weekly</b>, ontvanger = die mailbox.</li>
        <li>Geef de app het recht om die mailbox te lezen (Mail.Read, hieronder). Tip: beperk dit in Exchange met "RBAC for Applications" tot alleen deze mailbox.</li>
        <li>Klik Testen. Klanten worden herkend aan het e-maildomein van hun medewerkers; afwijkingen koppel je in Bewaking &gt; BullPhish ID &gt; klant &gt; Koppelen.</li>
      </ol>
      <MailInrichten onKlaar={laad} />
      {s.admin ? <div className="row" style={{ gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div><label className="f">Mailbox met de BullPhish-rapporten</label><input value={mbx} onChange={(e) => setMbx(e.target.value)} placeholder="bullphish@jullie-domein.nl" style={{ width: 300 }} /></div>
        <Btn v="p" onClick={async () => { if (await act('bp.instellingen.set', { mailbox: mbx }, { msg: 'Opslaan...' })) { toast('Opgeslagen.', 'g'); laad(); } }}>Opslaan</Btn>
        {s.configured && <Btn icon={RefreshCw} onClick={async () => setTest(await act('bp.test', {}, { msg: 'Mailbox lezen...' }))}>Testen</Btn>}
      </div> : <Msg kind="info">Alleen de app-beheerder kan de mailbox instellen.</Msg>}
      {test && <Msg kind={test.reports ? 'ok' : 'warn'}>{test.reports ? `${test.reports} rapport(en) van ${test.customers} klant(en) gevonden. Laatste: ${test.last}.` : 'Geen bruikbare rapporten gevonden. Staan de automatische gebruikersrapporten (CSV) aan en komen ze in deze mailbox?'}</Msg>}
    </div>);
}
