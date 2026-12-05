// Bewaking > BullPhish ID (v2.98): security awareness per klant inzien. BullPhish mailt per klant een gebruikersrapport (CSV) naar
// een Justdata-mailbox; de app leest die en toont of medewerkers de trainingen echt volgen en hoe de phishingtests gingen.
// Alleen inzage; export als PDF voor de klant en CSV per medewerker.
import { useEffect, useState } from 'react';
import { ArrowLeft, Building2, FileDown, FileText, FileUp, GraduationCap, Link2, Mail, RefreshCw, ShieldAlert, ShieldCheck, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading, SearchBox, csv } from './ui.jsx';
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

export default function BullPhish() {
  const [st, setSt] = useState(null);
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [sorteer, setSorteer] = useState('naam');
  const [open, setOpen] = useState(null);
  const laad = (fresh) => api('bp.overzicht', { fresh: !!fresh }, { quiet: true, achter: !fresh }).then(setD).catch((e) => setD({ error: e.message, customers: [], totals: {} }));
  useEffect(() => { api('bp.status', {}, { quiet: true }).then((s) => { setSt(s); if (s.configured) laad(false); }).catch(() => setSt({})); }, []);
  if (!st) return <div className="klanten breed"><Loading /></div>;
  const inlezen = async () => { if (await exportsInlezen()) { const s = await api('bp.status', {}, { quiet: true }).catch(() => st); setSt(s); setD(null); laad(true); } };
  if (!st.configured) return <div className="klanten breed"><h2>BullPhish ID</h2><Msg kind="info">Nog niet ingesteld. {st.admin ? 'Stel de mailbox voor de BullPhish-rapporten in onder Instellingen > Dark Web ID en BullPhish ID.' : 'De app-beheerder stelt dit in onder Instellingen > Dark Web ID en BullPhish ID.'}
    {st.canImport && <> Of lees eerst de historie in uit de gebruikersrapporten (CSV) van BullPhish ID.</>}</Msg>
    {st.canImport && <Btn v="p" icon={FileUp} onClick={inlezen}>Exports inlezen</Btn>}</div>;
  if (open) return <Klant sleutel={open} terug={() => setOpen(null)} st={st} herlaad={() => laad(true)} />;
  if (!d) return <div className="klanten breed"><Loading text="BullPhish-rapporten uit de mailbox lezen..." /></div>;
  const t = d.totals || {};
  const SORT = {
    naam: (a, b) => a.name.localeCompare(b.name, 'nl'),
    users: (a, b) => (b.users || 0) - (a.users || 0),
    deelname: (a, b) => (a.participation ?? 101) - (b.participation ?? 101),
    nooit: (a, b) => (b.neverStarted || 0) - (a.neverStarted || 0),
    klik: (a, b) => (b.clickRate ?? -1) - (a.clickRate ?? -1),
    risico: (a, b) => (b.riskUsers || 0) - (a.riskUsers || 0),
    oud: (a, b) => String(a.received || '').localeCompare(String(b.received || '')),
  };
  const lijst = d.customers.filter((k) => !q || `${k.name} ${k.domain}`.toLowerCase().includes(q.toLowerCase())).sort(SORT[sorteer] || SORT.naam);
  const tegel = (n, l, I, rood, sk) => (
    <button type="button" className={'db-tegel' + (rood && n ? ' rood' : '') + (sorteer === sk ? ' on' : '')} title="Klik: klanten hierop sorteren" onClick={() => setSorteer(sorteer === sk ? 'naam' : sk)}>
      <I size={20} /><b>{n ?? 0}</b><span>{l}</span></button>);
  return (
    <div className="klanten breed">
      <Hero icon={GraduationCap} titel="BullPhish ID" sub={<>Volgen medewerkers van klanten de security awareness-trainingen echt, en hoe gaan de phishingtests? {st.mailbox ? ` Uit de rapporten die BullPhish naar ${st.mailbox} mailt${st.imports ? ' en ingelezen exports' : ''}.` : ' Uit ingelezen exports.'} Bijgewerkt {d.at || ''}.</>}
        acties={<>
          {st.canImport && <Btn icon={FileUp} onClick={inlezen} title="Training- en Phishing-gebruikersrapporten (CSV) van BullPhish ID inlezen">Exports inlezen</Btn>}
          <Btn icon={FileDown} onClick={() => csv('bullphish-klanten.csv', [['Klant', 'Domein', 'Medewerkers', 'Doet mee %', 'Afgerond %', 'Alles afgerond', 'Nooit begonnen', 'Phishing verstuurd', 'Klik %', 'Ingevuld %', 'Extra aandacht', 'Laatste rapport'],
            ...d.customers.map((k) => [k.name, k.domain, k.users, k.participation, k.completionRate, k.fullyTrained, k.neverStarted, k.phishSent, k.clickRate, k.submitRate, k.riskUsers, k.received])])}>CSV</Btn>
          <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></>}>
        {tegel(t.customers, 'Klanten', Building2, false, 'naam')}
        {tegel(t.users, 'Medewerkers met BullPhish', Users, false, 'users')}
        {tegel(t.trainingUsers ? `${Math.round((t.anyCompleted * 100) / t.trainingUsers)}%` : '-', 'Doet mee aan training', GraduationCap, false, 'deelname')}
        {tegel(t.neverStarted, 'Nooit begonnen', GraduationCap, true, 'nooit')}
        {tegel(t.phishSent ? `${Math.round((t.phishClicked * 100) / t.phishSent)}%` : '-', 'Klikt op phishing', Mail, false, 'klik')}
        {tegel(t.riskUsers, 'Extra aandacht', ShieldAlert, true, 'risico')}
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.error && !d.customers.length && <Msg kind="info">Nog geen rapporten gevonden{st.mailbox ? ` in ${st.mailbox}` : ''}. Stel in BullPhish per klant een automatisch gebruikersrapport in (zie Instellingen &gt; Dark Web ID en BullPhish ID){st.canImport ? ', of lees de exports in' : ''}.</Msg>}
      {t.scanner > 0 && <Msg kind="warn">Bij {t.scanner} klant{t.scanner === 1 ? '' : 'en'} klikt (bijna) iedereen op elke phishingtest. Dat zijn vrijwel zeker geen mensen maar een linkscanner (bijv. Microsoft Defender Safe Links) die elke link opent. Zet de BullPhish-afzenders en -domeinen op de uitzonderingslijst (Safe Links en Advanced Delivery / phishing-simulatie), anders zeggen de klikcijfers niets.</Msg>}
      {t.stale > 0 && <Msg kind="warn">Van {t.stale} klant(en) is het laatste rapport ouder dan 10 dagen: controleer de automatische rapporten in BullPhish.</Msg>}
      <div className="headrow" style={{ margin: '4px 0 8px' }}><span className="hint" style={{ margin: 0 }}>Doet mee = minstens een training afgerond. Afgerond = afgeronde trainingen van alle verstuurde. Klik = geklikt of gegevens ingevuld.</span>
        <div className="btns" style={{ alignItems: 'center' }}><select value={sorteer} onChange={(e) => setSorteer(e.target.value)} style={{ width: 'auto' }} aria-label="Sorteren">
          {[['naam', 'Klant (A-Z)'], ['users', 'Meeste medewerkers'], ['deelname', 'Laagste deelname eerst'], ['nooit', 'Meeste nooit begonnen'], ['klik', 'Hoogste klikpercentage'], ['risico', 'Meeste extra aandacht'], ['oud', 'Oudste rapport eerst']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <div style={{ width: 300 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." /></div></div></div>
      <div className="card" style={{ padding: 0 }}>
        <table className="vastkop">
          <thead><tr><th>Klant</th><th className="r">Medewerkers</th><th>Doet mee</th><th>Afgerond</th><th className="r">Nooit begonnen</th><th className="r">Phishing</th><th>Klikt</th><th className="r">Ingevuld</th><th className="r">Extra aandacht</th><th>Laatste rapport</th><th /></tr></thead>
          <tbody>{lijst.map((k) => (
            <tr key={k.key} className="tegelklik" onClick={() => setOpen(k.key)}>
              <td><b>{k.name}</b><br /><small className="hint">{k.imported ? `uit export${k.period ? ` · ${k.period}` : ''}` : k.domain}{k.manual ? ' · handmatig gekoppeld' : ''}</small></td>
              <td className="r">{k.users || <span className="hint">nog geen deelnemers</span>}</td>
              <td style={{ minWidth: 120 }}><Chip k={kl(k.participation)}>{pct(k.participation)}</Chip> <small className="hint">{k.anyCompleted}/{k.trainingUsers}</small><Balk v={k.participation} k={kl(k.participation)} /></td>
              <td style={{ minWidth: 110 }}><Chip k={kl(k.completionRate)}>{pct(k.completionRate)}</Chip> <Trend punten={k.trend} veld="completionRate" /></td>
              <td className="r">{k.neverStarted ? <b style={{ color: 'var(--rd)' }}>{k.neverStarted}</b> : 0}</td>
              <td className="r">{k.phishSent || '-'}</td>
              <td><Chip k={klOm(k.clickRate)}>{pct(k.clickRate)}</Chip>{k.scannerSuspect && <> <Chip k="o" title="Vrijwel zeker een linkscanner, geen mensen">scanner?</Chip></>}</td>
              <td className="r">{k.phishSubmitted || 0}</td>
              <td className="r">{k.riskUsers ? <b style={{ color: 'var(--rd)' }}>{k.riskUsers}</b> : 0}</td>
              <td><small>{k.received?.slice(0, 10).split('-').reverse().join('-')}</small>{k.ageDays > 10 && !k.imported && <><br /><Chip k="o">{k.ageDays} dagen oud</Chip></>}</td>
              <td className="r" style={{ whiteSpace: 'nowrap' }} onClick={(e) => e.stopPropagation()}>
                <Btn s icon={FileText} title="Rapport voor de klant (PDF)" onClick={() => act('bp.pdf', { key: k.key, users: true }, { msg: 'Rapport maken...' })}>PDF</Btn></td>
            </tr>))}</tbody>
        </table>
      </div>
    </div>);
}

function Klant({ sleutel, terug, st, herlaad }) {
  const [d, setD] = useState(null);
  const [filter, setFilter] = useState('');
  const [q, setQ] = useState('');
  const laad = () => api('bp.klant', { key: sleutel }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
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
  const tegel = (n, l, k, I = Users) => <Kpi icon={I} n={n} l={l} k={k === 'mu' ? 'c' : k} />;
  return (
    <div className="klanten breed">
      <div className="btns" style={{ marginBottom: 8 }}><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn></div>
      <Hero icon={GraduationCap} titel={d.name} sub={`BullPhish ID · ${d.domain} · rapport van ${d.received} (${r.file})`}
        acties={<>
          <Btn v="p" icon={FileText} onClick={pdf}>Rapport voor de klant (PDF)</Btn>
          <Btn icon={FileDown} onClick={() => csv(`bullphish-${d.domain}.csv`, [['Naam', 'E-mail', 'Functie', 'Trainingen ontvangen', 'Afgerond', 'Niet geslaagd', 'Afgerond %', 'Phishingtests', 'Geklikt', 'Gegevens ingevuld', 'Beoordeling'],
            ...r.users.map((g) => [g.name, g.email, g.position, g.trAssigned, g.trCompleted, g.trFailed, g.trRate ?? '', g.phTargeted, g.phClicked, g.phSubmitted, RISICO[g.risk][0]])])}>CSV per medewerker</Btn>
          {d.tid && <Btn s icon={ShieldCheck} onClick={() => naarM365({ tid: d.tid, company: d.name, view: 'users' })}>Microsoft 365</Btn>}
          {d.companyId != null && <Btn s icon={Building2} onClick={() => openBedrijf(d.companyId)}>Bedrijf</Btn>}
          {(st.directie || st.admin) && <Btn s icon={Link2} onClick={koppel}>Koppelen</Btn>}</>}>
        {tegel(d.users, 'Medewerkers met BullPhish', 'b')}
        {tegel(pct(d.participation), `Doet mee aan training (${d.anyCompleted}/${d.trainingUsers})`, kl(d.participation), GraduationCap)}
        {tegel(pct(d.completionRate), `Trainingen afgerond (${d.completedAssignments}/${d.assignments})`, kl(d.completionRate), GraduationCap)}
        {tegel(d.neverStarted, 'Nooit begonnen', d.neverStarted ? 'r' : 'g')}
        {tegel(pct(d.clickRate), `Klikt op phishing (${d.phishClicked}/${d.phishSent})${d.scannerSuspect ? ' · vermoedelijk linkscanner' : ''}`, d.scannerSuspect ? 'o' : klOm(d.clickRate), Mail)}
        {tegel(d.phishSubmitted, 'Gegevens ingevuld', d.phishSubmitted ? 'r' : 'g', ShieldAlert)}
      </Hero>
      <div className="sd-twee" style={{ marginTop: 12 }}>
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '10px 12px 0' }}><b><GraduationCap size={15} style={{ verticalAlign: -2 }} /> Trainingen</b></div>
          <table className="vastkop"><thead><tr><th>Training</th><th>Datum</th><th className="r">Ontvangers</th><th className="r">Afgerond</th><th className="r">Niet geslaagd</th><th className="r">Nog open</th><th>Afgerond</th></tr></thead>
            <tbody>{r.training.map((c) => <tr key={c.name + c.date}><td>{c.name}</td><td>{datum(c.date)}</td><td className="r">{c.targets}</td><td className="r">{c.completed}</td><td className="r">{c.failed}</td><td className="r">{c.started + c.notStarted}</td><td><Chip k={kl(c.rate)}>{c.rate}%</Chip></td></tr>)}</tbody></table>
          {!r.training.length && <div className="hint" style={{ padding: 12 }}>Geen trainingen in dit rapport.</div>}
        </div>
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '10px 12px 0' }}><b><Mail size={15} style={{ verticalAlign: -2 }} /> Phishingtests</b></div>
          <table className="vastkop"><thead><tr><th>Phishingtest</th><th>Datum</th><th className="r">Verstuurd</th><th className="r">Geopend</th><th className="r">Geklikt</th><th className="r">Ingevuld</th><th>Klik</th></tr></thead>
            <tbody>{r.phishing.map((c) => <tr key={c.name + c.date}><td>{c.name}</td><td>{datum(c.date)}</td><td className="r">{c.sent}</td><td className="r">{c.opened}</td><td className="r">{c.clicked}</td><td className="r">{c.submitted}</td><td><Chip k={klOm(c.clickRate)}>{c.clickRate}%</Chip></td></tr>)}</tbody></table>
          {!r.phishing.length && <div className="hint" style={{ padding: 12 }}>Geen phishingtests in dit rapport.</div>}
        </div>
      </div>
      {d.history.length > 1 && <div className="card" style={{ marginTop: 12 }}><b>Verloop over de rapporten</b>
        <table className="vastkop" style={{ marginTop: 6 }}><thead><tr><th>Rapport</th><th className="r">Medewerkers</th><th>Doet mee</th><th>Afgerond</th><th>Klikt</th></tr></thead>
          <tbody>{[...d.history].reverse().map((h) => <tr key={h.received}><td>{h.received}</td><td className="r">{h.users}</td><td>{pct(h.participation)}</td><td>{pct(h.completionRate)}</td><td>{pct(h.clickRate)}</td></tr>)}</tbody></table></div>}
      <div className="card" style={{ padding: 0, marginTop: 12 }}>
        <div className="headrow" style={{ padding: '10px 12px', flexWrap: 'wrap', gap: 8 }}>
          <b><Users size={15} style={{ verticalAlign: -2 }} /> Per medewerker ({users.length})</b>
          <div className="btns" style={{ alignItems: 'center' }}>
            <select value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: 'auto' }}>
              <option value="">Iedereen</option><option value="risico">Extra aandacht</option><option value="niets">Nog geen training afgerond</option>
              <option value="geklikt">Geklikt op phishing</option><option value="klaar">Alles afgerond</option></select>
            <div style={{ width: 260 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek medewerker..." /></div>
          </div>
        </div>
        <table className="vastkop"><thead><tr><th>Naam</th><th>E-mail</th><th>Functie</th><th>Training</th><th>Phishing</th><th>Beoordeling</th></tr></thead>
          <tbody>{users.map((g) => <tr key={g.email}><td><b>{g.name}</b></td><td><small>{g.email}</small></td><td><small>{g.position}</small></td>
            <td>{g.trAssigned ? <><Chip k={kl(g.trRate)}>{g.trCompleted}/{g.trAssigned} afgerond</Chip>{g.trFailed ? <> <Chip k="o">{g.trFailed} niet geslaagd</Chip></> : null}</> : <span className="hint">-</span>}</td>
            <td>{g.phTargeted ? <>{g.phSubmitted ? <Chip k="r">{g.phSubmitted}x ingevuld</Chip> : g.phClicked ? <Chip k="o">{g.phClicked}x geklikt</Chip> : <Chip k="g">niet geklikt</Chip>} <small className="hint">van {g.phTargeted}</small></> : <span className="hint">-</span>}</td>
            <td><Chip k={RISICO[g.risk][1]}>{RISICO[g.risk][0]}</Chip></td></tr>)}</tbody></table>
      </div>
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
  const laad = () => api('bp.status', {}, { quiet: true }).then((r) => { setS(r); setMbx(r.mailbox); }).catch(() => setS({}));
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  return (
    <div className="card" style={{ padding: 18, marginBottom: 12 }}>
      <h3 style={{ marginTop: 0 }}><GraduationCap size={18} /> BullPhish ID {s.configured ? <Chip k="g">ingesteld</Chip> : <Chip k="mu">niet ingesteld</Chip>}</h3>
      <div className="hint" style={{ marginTop: 0 }}>BullPhish ID heeft geen API. De app leest daarom de automatische gebruikersrapporten (CSV) die BullPhish per klant mailt naar een vaste Justdata-mailbox. Alleen lezen; er verandert niets in BullPhish.</div>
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
