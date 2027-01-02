// E-mailbeveiliging > INKY (spamfilter voor inkomende mail): overzicht per klant, gemelde e-mails afhandelen, observaties
// (berichten zoeken) met acties, allow/block-lijsten, VIP's, beheerders, gebruik, DMARC/DNS per beschermd domein en een PDF-rapport.
// Alles te filteren op klant en periode en te sorteren per kolom.
import { Fragment, Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Ban, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, FileText, Flag, Globe, Inbox, KeyRound, ListChecks, Mail,
  Paperclip, PenLine, Pencil, Plus, RefreshCw, Search, ShieldAlert, ShieldCheck, SlidersHorizontal, Star, ThumbsDown, ThumbsUp, Trash2, Users, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Tabs, csv } from './ui.jsx';
import { Avatar, Hero, Kpi, KpiRij, Samenvatting, TeDoen } from './Rijk.jsx';
import { Lijn, Staven, nl } from './Grafiek.jsx';

const Handtekening = lazy(() => import('./Handtekening.jsx'));
const InkyInstellingen = lazy(() => import('./InkyInstellingen.jsx'));

const DREIG = { neutral: ['Veilig', 'g'], caution: ['Verdacht', 'o'], danger: ['Gevaarlijk', 'r'] };
const BEZORGD = { inbox: 'Inbox', junk: 'Ongewenste e-mail', user_quarantine: 'Quarantaine (gebruiker)', admin_quarantine: 'Quarantaine (beheer)' };
const CAT = { neutral: 'Veilig', 'caution-non-spam': 'Verdacht (geen spam)', 'caution-spam': 'Spam', 'caution-hi-spam': 'Zeker spam', danger: 'Gevaarlijk', 'danger-hi': 'Zeer gevaarlijk' };
const STATUS = { open: ['Open', 'o'], waiting: ['Wacht', 'b'], closed: ['Afgehandeld', 'g'] };
const ERNST = { critical: ['Kritiek', 'r'], high: ['Hoog', 'r'], medium: ['Middel', 'o'], low: ['Laag', 'mu'], informational: ['Info', 'mu'] };
const LABEL = { phish: ['phishing', 'r'], spam: ['spam', 'o'], safe: ['veilig', 'g'] };
const RES = { resolved: 'opgelost', duplicate: 'dubbel', no_action: 'zonder oordeel', not_reproducible: 'niet te reproduceren', wont_fix: 'geen actie', simulation: 'phishing-simulatie' };
const ROUTE = { false_negative_phishing: 'Phishing doorgelaten?', false_positive_phishing: 'Ten onrechte als phishing?', phish_match: 'Bekende phishing',
  false_negative_spam: 'Spam doorgelaten?', false_positive_spam: 'Ten onrechte als spam?', graymail_alert: 'Nieuwsbrief/marketing', content_alert: 'Inhoud',
  first_time_sender_alert: 'Eerste keer afzender', spam_match: 'Bekende spam', safe_match: 'Bekend veilig', unrouted: '' };
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });
const pc = (a, b) => (b ? `${(Math.round((a * 1000) / b) / 10).toString().replace('.', ',')}%` : '-');
const dtm = (s) => { if (!s) return ''; const d = new Date(s); return Number.isNaN(+d) ? String(s).slice(0, 16) : d.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' }); };
const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

// Periode: vaste keuzes of zelf van/tot
function periodeVan(k, eigen) {
  const nu = new Date();
  if (k === 'eigen') return eigen;
  if (k === 'maand') return { since: iso(new Date(nu.getFullYear(), nu.getMonth(), 1)), until: iso(nu) };
  if (k === 'vorige') return { since: iso(new Date(nu.getFullYear(), nu.getMonth() - 1, 1)), until: iso(new Date(nu.getFullYear(), nu.getMonth(), 0)) };
  const n = +k || 30;
  return { since: iso(new Date(nu.getTime() - (n - 1) * 86400000)), until: iso(nu) };
}

// Sorteerbare tabel: kop klikken = sorteren (nogmaals = omdraaien)
function useSort(rijen, start, richting = -1) {
  const [s, setS] = useState([start, richting]);
  const sorted = useMemo(() => {
    const [k, r] = s;
    const val = (x) => (typeof k === 'function' ? k(x) : x[k]);
    return [...(rijen || [])].sort((a, b) => {
      const va = val(a); const vb = val(b);
      if (typeof va === 'number' || typeof vb === 'number') return ((va || 0) - (vb || 0)) * r;
      return String(va ?? '').localeCompare(String(vb ?? ''), 'nl') * r;
    });
  }, [rijen, s]);
  const Th = ({ k, children, r: rechts }) => (
    <th className={`tegelklik${rechts ? ' r' : ''}`} onClick={() => setS(([ok, or]) => [k, ok === k ? -or : (typeof k === 'string' && /name|team|from|title|subject|what/.test(k) ? 1 : -1)])}
      title="Sorteren">{children}{s[0] === k ? (s[1] > 0 ? ' ▲' : ' ▼') : ''}</th>);
  return [sorted, Th];
}


export default function Inky() {
  const [st, setSt] = useState(null);
  const [ti, setTi] = useState({ teams: [], perm: null });   // klanten + wat de sleutel mag
  const teams = ti.teams;
  const [klant, setKlant] = useState('');
  const [per, setPer] = useState('30');
  const [eigen, setEigen] = useState(() => periodeVan('30'));
  const [tab, setTab] = useState('overzicht');
  const [beginF, setBeginF] = useState(null);   // filter voor Observaties als je vanuit 'Wat moet er gebeuren' komt
  const naar = (t, x = {}) => { if (x.teamId !== undefined) setKlant(x.teamId); setBeginF(x.filter || null); setTab(t); };
  const [gemeld, setGemeldLijst] = useState(null);   // open gemelde e-mails van alle klanten in de periode
  const [gemeldKlant, setGemeldKlant] = useState({});   // aantal zoals de lijst van die klant het toont
  const periode = useMemo(() => periodeVan(per, eigen), [per, eigen]);
  useEffect(() => {
    api('ik.status', {}, { quiet: true }).then((s) => {
      setSt(s);
      if (s.configured) api('ik.teams', {}, { quiet: true }).then(setTi).catch((e) => toast(e.message, 'e'));
    }).catch((e) => setSt({ fout: e.message }));
  }, []);
  const laadGemeld = () => api('ik.gemeld', { ...periode }, { quiet: true }).then((g) => { setGemeldLijst(g.records); setGemeldKlant({}); }).catch(() => setGemeldLijst([]));
  useEffect(() => { if (st?.configured) { setGemeldLijst(null); laadGemeld(); } }, [st?.configured, periode.since, periode.until]); // eslint-disable-line react-hooks/exhaustive-deps
  const openLijst = (gemeld || []).filter((r) => r.status !== 'closed');
  // D12: zoals de lijst het toont (ook na afhandelen in de lijst); anders de telling van alle open gemelde e-mails in de periode
  const gemeldN = gemeld == null ? null : gemeldKlant[klant || '*'] ?? (klant ? openLijst.filter((r) => r.teamId === klant).length : openLijst.length);
  if (!st) return <Loading text="INKY openen..." />;
  if (st.fout) return <Msg kind="err">INKY kan nu niet worden geopend: {st.fout}</Msg>;
  if (!st.configured) return <Msg kind="info">INKY is nog niet gekoppeld. De app-beheerder koppelt dit bij Instellingen &gt; E-mailbeveiliging (INKY API-sleutel).</Msg>;
  const info = { ...ti, console: st.console };
  const rapport = () => act('ik.rapport', { teamId: klant || null, ...periode }, { msg: `INKY-rapport ${klant ? teams.find((t) => t.id === klant)?.name : 'alle klanten'} opstellen...` });
  return (
    <>
      <Hero icon={ShieldCheck} titel="INKY: inkomende mail" sub={<>Spam- en phishingfilter · {periode.since.split('-').reverse().join('-')} t/m {periode.until.split('-').reverse().join('-')}</>}
        acties={<>
          <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', maxWidth: 260 }}>
            <option value="">Alle klanten ({teams.length})</option>
            {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>
          <select value={per} onChange={(e) => setPer(e.target.value)} style={{ width: 'auto' }}>
            {[['7', 'Laatste 7 dagen'], ['30', 'Laatste 30 dagen'], ['90', 'Laatste 90 dagen'], ['maand', 'Deze maand'], ['vorige', 'Vorige maand'], ['eigen', 'Zelf kiezen...']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {per === 'eigen' && <>
            <input type="date" value={eigen.since} max={eigen.until} onChange={(e) => setEigen({ ...eigen, since: e.target.value })} style={{ width: 150 }} />
            <span className="hint" style={{ margin: 0 }}>t/m</span>
            <input type="date" value={eigen.until} min={eigen.since} onChange={(e) => setEigen({ ...eigen, until: e.target.value })} style={{ width: 150 }} /></>}
          <Btn s icon={Mail} onClick={() => uitlegVersturen(klant)} title="E-mail met handleiding (PDF): wat betekenen de kleuren en de knoppen boven een e-mail">Medewerkers uitleg sturen</Btn>
          <Btn s icon={FileText} onClick={rapport} title="PDF-rapport voor de gekozen klant (of alle klanten) en periode">Rapport (PDF)</Btn>
          {st.console && <Btn s icon={ExternalLink} onClick={() => openUrl(st.console)}>INKY-console</Btn>}</>} />
      <Tabs value={tab} onChange={setTab} tabs={[['overzicht', 'Overzicht', ShieldCheck], ['gemeld', `Gemelde e-mails${gemeldN != null ? ` (${gemeldN})` : ''}`, Flag],
        ['instellingen', 'Instellingen', SlidersHorizontal], ['berichten', 'Observaties', Inbox], ['lijsten', 'Allow / block', ListChecks], ['vips', "VIP's", Star], ['handtekening', 'Handtekeningen', PenLine], ['dmarc', 'DMARC & DNS', Globe],
        ['admins', 'Beheerders', Users], ['gebruik', 'Gebruik', KeyRound]]} />
      {ti.missing?.length > 0 && <Msg kind="warn">De INKY-sleutel mag nog niet alles. Niet mogelijk: {ti.missing.slice(0, 6).join(', ').toLowerCase()}{ti.missing.length > 6 ? ` en nog ${ti.missing.length - 6}` : ''}. Welke vinkjes er in INKY aan moeten staat bij Instellingen &gt; E-mailbeveiliging.</Msg>}
      <div style={{ marginTop: 10 }}>
        {tab === 'overzicht' && <Overzicht periode={periode} klant={klant} setKlant={setKlant} naar={naar} gemeld={gemeld} />}
        {tab === 'gemeld' && <Gemeld periode={periode} klant={klant} setAantal={(n) => setGemeldKlant((o) => ({ ...o, [klant || '*']: n }))} naWijziging={laadGemeld} info={info} />}
        {tab === 'berichten' && <Berichten key={JSON.stringify(beginF)} periode={periode} klant={klant} info={info} begin={beginF} />}
        {tab === 'instellingen' && <Suspense fallback={<Loading />}><InkyInstellingen {...{ klant, setKlant, teams, naar }} /></Suspense>}
        {tab === 'lijsten' && <Lijsten klant={klant} info={info} />}
        {tab === 'vips' && <Vips klant={klant} info={info} />}
        {tab === 'admins' && <Beheerders klant={klant} info={info} />}
        {tab === 'gebruik' && <Gebruik klant={klant} />}
        {tab === 'handtekening' && <Suspense fallback={<Loading />}><Handtekening klant={klant} setKlant={setKlant} /></Suspense>}
        {tab === 'dmarc' && <DnsTab klant={klant} />}
      </div>
    </>);
}

// ---------------------------------------------------------------- uitleg aan medewerkers: gekleurde balken en knoppen (Aankondigen, onderwerp w:inky)
const uitlegVersturen = (klant) => openModal((close) => <UitlegVersturen begin={klant} close={close} />, { wide: true });
function UitlegVersturen({ begin, close }) {
  const [d, setD] = useState(null); const [q, setQ] = useState(''); const [fout, setFout] = useState('');
  const open = async (t) => { const m = await import('./Aankondigen.jsx'); await m.aankondigen({ product: 'w:inky', klant: { tid: t.tid, company: t.klant } }); };
  useEffect(() => {
    api('ik.uitleg', { fresh: true }, { quiet: true }).then(setD).catch((e) => setFout(e.message));
  }, []);
  const lijst = (d?.teams || []).filter((t) => (begin && !q ? t.id === begin : `${t.name} ${t.klant}`.toLowerCase().includes(q.trim().toLowerCase())));
  return (
    <div>
      <h3><Mail size={18} style={{ verticalAlign: -3 }} /> Uitleg over INKY naar de medewerkers</h3>
      <p>Een e-mail met een handleiding (PDF): wat de blauwe, grijze, gele en rode balk betekent, wat de knoppen doen, wat Graymail is en wat je doet bij een verdachte mail. Verstuur hem voordat INKY bij de klant aangaat. Je ziet eerst een voorbeeld en kiest zelf wie hem krijgt en wanneer.</p>
      {fout && <Msg kind="warn">{fout}</Msg>}
      {!d && !fout && <Loading text="Klanten ophalen..." />}
      {d && <>
        <div className="ts-zoek"><Search size={14} /><input aria-label="Klant zoeken" value={q} onChange={(e) => setQ(e.target.value)} placeholder={begin ? 'Andere klant zoeken...' : 'Klant zoeken...'} /></div>
        <div className="iku-lijst">{lijst.map((t) => (
          <div key={t.id} className="iku-rij">
            <span><b>{t.name}</b><small>{t.sent ? `${t.sent.status === 'gepland' ? 'Ingepland voor' : 'Verstuurd op'} ${new Date(t.sent.when * 1000).toLocaleDateString('nl-NL')} aan ${t.sent.n} medewerker${t.sent.n === 1 ? '' : 's'}${t.sent.by ? `, door ${t.sent.by}` : ''}` : !t.tid ? 'Geen Microsoft 365-klant met deze naam gevonden' : t.access ? 'Nog niet verstuurd' : 'Geen toegang tot Microsoft 365 van deze klant'}</small></span>
            {t.sent && <CheckCircle2 size={17} color="#1b8a55" />}
            <Btn s v={t.sent || !t.access ? undefined : 'p'} disabled={!t.access} onClick={() => open(t)}>{t.sent ? 'Nog een keer' : 'Bekijken en versturen'}</Btn>
          </div>))}{!lijst.length && <p className="hint">Geen klant gevonden.</p>}</div></>}
      <div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn></div>
    </div>);
}

// ---------------------------------------------------------------- overzicht
function Overzicht({ periode, klant, setKlant, naar, gemeld }) {
  const [d, setD] = useState(null);
  const tm = useRef(null);
  const laad = async (fresh) => {
    clearTimeout(tm.current);
    try {
      const x = await api('ik.overzicht', { ...periode, fresh: !!fresh }, { quiet: true });
      setD(x);
      if (x.busy) tm.current = setTimeout(() => laad(false), 1500);
    } catch (e) { toast(e.message, 'e'); setD((o) => o || { teams: [] }); }
  };
  useEffect(() => {
    laad(false);
    return () => clearTimeout(tm.current);
  }, [periode.since, periode.until]); // eslint-disable-line react-hooks/exhaustive-deps
  const open = useMemo(() => { const m = {}; (gemeld || []).filter((r) => r.status !== 'closed').forEach((r) => { m[r.teamId] = (m[r.teamId] || 0) + 1; }); return m; }, [gemeld]);
  const rijen = useMemo(() => (d?.teams || []).map((t) => ({ ...t, pct: t.total ? t.danger / t.total : 0, open: open[t.id] || 0, top: t.reasons[0]?.label || '' })), [d, open]);
  const [sorted, Th] = useSort(rijen, 'danger');
  if (!d) return <Loading text="Statistiek ophalen bij INKY..." />;
  const sel = rijen.filter((t) => !klant || t.id === klant);
  const som = (k) => sel.reduce((a, t) => a + (t[k] || 0), 0);
  const tot = som('total');
  const dagen = {};
  sel.forEach((t) => t.days.forEach((x) => { const g = dagen[x.date] || (dagen[x.date] = [0, 0, 0]); g[0] += x.neutral; g[1] += x.caution; g[2] += x.danger; }));
  const lab = Object.keys(dagen).sort();
  const redenen = {};
  sel.forEach((t) => t.reasons.forEach((r) => { redenen[r.label] = (redenen[r.label] || 0) + r.count; }));
  const openN = klant ? open[klant] || 0 : Object.values(open).reduce((a, b) => a + b, 0);
  const oudste = (lijst) => lijst.reduce((a, r) => (!a || r.created < a ? r.created : a), '');
  const openPer = {};
  (gemeld || []).filter((r) => r.status !== 'closed').forEach((r) => { (openPer[r.teamId] = openPer[r.teamId] || []).push(r); });
  const gemD = rijen.reduce((x, t) => x + (t.danger || 0), 0); const gemT = rijen.reduce((x, t) => x + (t.total || 0), 0);
  const gem = gemT ? gemD / gemT : 0;   // gemiddelde over alle klanten: een klant valt op bij 2x zoveel
  const acties = [
    ...Object.entries(openPer).filter(([tid]) => !klant || tid === klant).map(([tid, lijst]) => {
      const hoog = lijst.filter((r) => r.severity === 'critical' || r.severity === 'high').length;
      const phish = lijst.filter((r) => r.labels.includes('phish')).length;
      return { key: `g${tid}`, level: hoog ? 'err' : 'warn', titel: `${lijst.length} gemelde e-mail${lijst.length === 1 ? '' : 's'} wacht${lijst.length === 1 ? '' : 'en'} op een oordeel`, waar: lijst[0].team,
        tekst: `Gemeld met de INKY-knop in Outlook${phish ? `, ${phish} als phishing` : ''}${hoog ? `; ${hoog} met ernst hoog of kritiek` : ''}. Oudste melding: ${dtm(oudste(lijst))}.`,
        actie: 'Open de meldingen en kies per bericht Phishing, Spam of Veilig. INKY leert daarvan en de melder krijgt terugkoppeling. Phishing doorgelaten? Blokkeer de afzender via "Blokkeren / toestaan".',
        knoppen: [{ l: 'Beoordelen', icon: Flag, v: 'p', onClick: () => naar('gemeld', { teamId: tid }) }] };
    }),
    ...sel.filter((t) => t.error).map((t) => ({ key: `e${t.id}`, level: 'err', titel: 'Gegevens niet op te halen', waar: t.name, tekst: t.error,
      actie: 'Controleer of de INKY-sleutel nog rechten heeft op dit team (Instellingen > E-mailbeveiliging) en probeer Vernieuwen.' })),
    ...(d.busy ? [] : sel.filter((t) => !t.error && !t.total).map((t) => ({ key: `n${t.id}`, level: 'warn', titel: 'Geen mail gecontroleerd', waar: t.name,
      tekst: `INKY heeft in deze periode geen enkel inkomend bericht gezien${t.domains.length ? ` voor ${t.domains.join(', ')}` : ''}.`,
      actie: 'Controleer of de mail nog via INKY loopt (MX-record of connector in Exchange Online). Zonder INKY wordt de inkomende mail van deze klant niet gefilterd. Is de klant weg, haal het team dan weg in INKY.',
      knoppen: [{ l: 'DMARC & DNS', icon: Globe, onClick: () => naar('dmarc', { teamId: t.id }) }] }))),
    ...sel.filter((t) => t.total && t.danger >= 10 && (t.danger / t.total >= 2 * gem || t.danger / t.total >= 0.05)).map((t) => ({ key: `d${t.id}`,
      level: t.danger / t.total >= 0.05 || t.danger / t.total >= 4 * gem ? 'err' : 'warn',
      titel: `Opvallend veel gevaarlijke mail: ${nl(t.danger)} berichten (${pc(t.danger, t.total)})`, waar: t.name,
      tekst: `Gemiddeld bij alle klanten is ${pc(gemD, gemT)} gevaarlijk.${t.top ? ` Meest voorkomende reden hier: ${t.top}.` : ''}`,
      actie: 'Bekijk de gevaarlijke berichten: is er iets in de inbox terechtgekomen? Blokkeer terugkerende afzenders of domeinen en waarschuw de klant als de organisatie gericht wordt aangevallen.',
      knoppen: [{ l: 'Gevaarlijke berichten', icon: ShieldAlert, v: 'p', onClick: () => naar('berichten', { teamId: t.id, filter: { threat_level: 'danger' } }) }] })),
  ].sort((a, b) => ({ err: 0, warn: 1, info: 2 }[a.level] - { err: 0, warn: 1, info: 2 }[b.level]));
  const meeste = [...sel].sort((a, b) => b.danger - a.danger)[0];
  const regels = [
    tot ? `${klant ? sel[0]?.name : `${rijen.length} klanten`}: ${nl(tot)} inkomende berichten gecontroleerd. ${pc(som('neutral'), tot)} was veilig, ${pc(som('caution'), tot)} verdacht (vooral spam) en ${pc(som('danger'), tot)} gevaarlijk (${nl(som('danger'))} berichten, bijv. phishing).` : (d.busy ? null : 'Nog geen gecontroleerde berichten in deze periode.'),
    !klant && meeste?.danger ? `De meeste gevaarlijke mail kwam binnen bij ${meeste.name} (${nl(meeste.danger)}).${Object.keys(redenen).length ? ` Meest voorkomende reden overal: ${Object.entries(redenen).sort((a, b) => b[1] - a[1])[0][0]}.` : ''}` : null,
    gemeld == null ? null : openN ? `${openN} door medewerkers gemelde e-mail${openN === 1 ? '' : 's'} wacht${openN === 1 ? '' : 'en'} op een oordeel.` : 'Er wachten geen gemelde e-mails op een oordeel.',
  ];
  const export_ = () => csv(`inky-overzicht-${periode.since}-${periode.until}.csv`, [['Klant', 'Berichten', 'Veilig', 'Verdacht', 'Gevaarlijk', '% gevaarlijk', 'Gemeld open', 'Meest voorkomende reden'],
    ...sorted.map((t) => [t.name, t.total, t.neutral, t.caution, t.danger, t.total ? Math.round(t.pct * 1000) / 10 : '', t.open, t.top])]);
  return (
    <>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <div className="hint" style={{ margin: 0 }}>{d.busy ? `Bezig met ophalen... ${d.done} van ${d.total || '?'} klanten` : `Bijgewerkt om ${d.at}`} · statistiek over volledige dagen {d.since?.split('-').reverse().join('-')} t/m {d.until?.split('-').reverse().join('-')} (INKY: max. 90 dagen, tot 6 maanden terug)
        <Btn s icon={RefreshCw} disabled={d.busy} onClick={() => laad(true)} style={{ marginLeft: 8 }}>Vernieuwen</Btn></div>
      <KpiRij>
        <Kpi icon={Flag} n={gemeld == null ? '...' : openN} l="Gemeld: wacht op oordeel" s="door medewerkers gemeld" k={openN ? 'o' : 'g'} onClick={() => naar('gemeld')} />
        <Kpi icon={ShieldAlert} n={nl(som('danger'))} l="Gevaarlijk" s={`${pc(som('danger'), tot)} · phishing e.d.`} k={som('danger') ? 'r' : 'g'} onClick={() => naar('berichten', { filter: { threat_level: 'danger' } })} />
        <Kpi icon={AlertTriangle} n={nl(som('caution'))} l="Verdacht" s={`${pc(som('caution'), tot)} · spam, let op`} k="o" onClick={() => naar('berichten', { filter: { threat_level: 'caution' } })} />
        <Kpi icon={CheckCircle2} n={nl(som('neutral'))} l="Veilig" s={pc(som('neutral'), tot)} k="g" />
        <Kpi icon={Inbox} n={nl(tot)} l="Gecontroleerde berichten" s={klant ? sel[0]?.name : `${rijen.length} klanten`} k="b" />
      </KpiRij>
      <Samenvatting icon={ShieldCheck} regels={regels} k={acties.some((a) => a.level === 'err') ? 'r' : acties.length ? 'o' : 'g'} />
      <TeDoen items={acties} leeg={gemeld == null ? 'Gemelde e-mails worden nog opgehaald...' : 'Niets te doen: geen open meldingen en niets bijzonders bij de klanten.'} />
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,2fr) minmax(0,1fr)', gap: 14, marginTop: 14 }}>
        <Card title="Verdacht en gevaarlijk per dag" icon={ShieldAlert}>
          {lab.length ? <Lijn labels={lab.map((x) => `${x.slice(8, 10)}-${x.slice(5, 7)}`)} reeksen={[{ naam: 'Verdacht', kleur: 'or', waarden: lab.map((x) => dagen[x][1]) },
            { naam: 'Gevaarlijk', kleur: 'rd', waarden: lab.map((x) => dagen[x][2]) }]} hoogte={210} /> : <div className="hint">Nog geen gegevens.</div>}
        </Card>
        <Card title="Waarom tegengehouden" icon={AlertTriangle}>
          <Staven rijen={Object.entries(redenen).sort((a, b) => b[1] - a[1]).slice(0, 8)} kleur="hd" />
        </Card>
      </div>
      {klant && <KlantBeeld klant={klant} periode={periode} naar={naar} />}
      <div className="cd-balk" style={{ marginTop: 14 }}>
        <b className="ik-kop"><Mail size={16} />Per klant ({rijen.length})</b>
        <span className="hint" style={{ margin: 0, flex: 1 }}>Klik een klant om alle tabbladen op die klant te filteren (nogmaals klikken = alle klanten).</span>
        <Btn s onClick={export_}>CSV</Btn>
      </div>
      {d.busy && !rijen.length && <Loading text="Klanten ophalen bij INKY..." />}
      <div className="cd-lijst">
        {sorted.map((t) => {
          const tot2 = Math.max(1, t.total || 0);
          const st = t.danger ? 'err' : t.caution ? 'warn' : 'ok';
          return (
            <div key={t.id} className={`cd-kaart bk-kaart b-${st}${klant === t.id ? ' gekozen' : ''}`}>
              <div className="cd-rij" onClick={() => setKlant(klant === t.id ? '' : t.id)}>
                <Avatar t={t.name} />
                <span className="cd-naam"><b>{t.name}</b><small>{t.domains.join(', ')}</small>{t.error && <small style={{ color: 'var(--rd)' }}>{t.error}</small>}</span>
                <span className="bk-verdeling" title={`${nl(t.neutral)} veilig · ${nl(t.caution)} verdacht · ${nl(t.danger)} gevaarlijk`}>
                  <span className="bk-balk">{[['ok', t.neutral], ['warn', t.caution], ['err', t.danger]].filter(([, n]) => n > 0).map(([x, n]) => <i key={x} className={`v-${x}`} style={{ width: `${(n / tot2) * 100}%` }} />)}</span>
                  <small><em className="v-warn">{nl(t.caution)} verdacht</em><em className="v-err">{nl(t.danger)} gevaarlijk</em></small>
                </span>
                <span className="px-klqty"><b>{nl(t.total)}</b><small>berichten · {pc(t.danger, t.total)}</small></span>
                <span className="ik-reden"><small>Meest voorkomend</small>{t.top || '-'}</span>
                <span className="bk-acties">{t.open ? <Chip k="o">{t.open} gemeld open</Chip> : <span className="bk-gedaan"><CheckCircle2 size={15} />niets gemeld</span>}</span>
              </div>
            </div>);
        })}
      </div>
    </>);
}

// Extra beeld van een klant: waar doen de aanvallers zich als voor, en waar gaat het over
const GEVOELIG = { money: 'Geld en betalingen', password: 'Wachtwoorden', covid19: 'Corona' };
function KlantBeeld({ klant, periode, naar }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    let weg = false;
    setD(null);
    api('ik.klantbeeld', { teamId: klant, ...periode }, { quiet: true }).then((x) => !weg && setD(x)).catch(() => !weg && setD({ categories: [], brands: [], sensitive: [] }));
    return () => { weg = true; };
  }, [klant, periode.since, periode.until]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Merken en onderwerpen ophalen..." />;
  if (!d.brands.length && !d.sensitive.length && !d.categories.length) return null;
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 14, marginTop: 14 }}>
      <Card title="Uitkomst per soort" icon={Inbox}><Staven rijen={d.categories.map((x) => [CAT[x.key] || x.key, x.count])} kleur="hd" /></Card>
      {d.brands.length > 0 && <Card title="Nagemaakte merken" icon={ShieldAlert}>
        <Staven rijen={d.brands.slice(0, 8).map((x) => [x.key, x.count])} kleur="rd" />
        <div className="btns" style={{ marginTop: 8 }}>{d.brands.slice(0, 3).map((x) => <Btn key={x.key} s onClick={() => naar('berichten', { filter: { brand: x.key } })}>Berichten: {x.key}</Btn>)}</div></Card>}
      {d.sensitive.length > 0 && <Card title="Gevoelige onderwerpen" icon={AlertTriangle}>
        <Staven rijen={d.sensitive.map((x) => [GEVOELIG[x.key] || x.key, x.count])} kleur="or" />
        <div className="btns" style={{ marginTop: 8 }}>{d.sensitive.slice(0, 3).map((x) => <Btn key={x.key} s onClick={() => naar('berichten', { filter: { sensitive_category: x.key } })}>Berichten: {GEVOELIG[x.key] || x.key}</Btn>)}</div></Card>}
    </div>);
}

// ---------------------------------------------------------------- gemelde e-mails
const OORDEEL = { safe: 'veilig', spam: 'spam', phish: 'phishing' };

function Gemeld({ periode, klant, setAantal, naWijziging, info }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [toon, setToon] = useState('open');
  const [ernst, setErnst] = useState('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState({});
  const [kies, setKies] = useState({});
  const nr = useRef(0);
  const laad = async (fresh) => {
    const ik = ++nr.current;
    try {
      const x = await api('ik.gemeld', { ...periode, teamId: klant || null, severity: ernst || null, closed: toon !== 'open', fresh: !!fresh }, { quiet: true });
      if (ik === nr.current) { setD(x); setFout(''); }
    } catch (e) { if (ik === nr.current) { setFout(e.message); setD((o) => o || { records: [] }); } }
  };
  useEffect(() => { setD(null); setKies({}); laad(false); }, [periode.since, periode.until, klant, ernst, toon]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d && !fout && toon === 'open' && !ernst) setAantal(d.records.filter((r) => r.status !== 'closed').length); }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.records || []).filter((r) => (toon === 'open' ? r.status !== 'closed' : toon === 'closed' ? r.status === 'closed' : true))
    .filter((r) => !q || `${r.title} ${r.team} ${r.reporters.join(' ')} ${r.items.map((i) => i.sender).join(' ')}`.toLowerCase().includes(q.toLowerCase()))
    .map((r) => ({ ...r, sender: r.items[0]?.sender || '', lab: r.labels.join(',') })), [d, toon, q]);
  const [sorted, Th] = useSort(rijen, 'created');
  const gekozen = rijen.filter((r) => kies[r.id]);
  // Uitkomst van INKY direct in de lijst verwerken; de lijst zelf hoeft niet opnieuw (INKY staat dat maar een keer per minuut toe)
  const verwerk = (x) => {
    const dicht = new Set(x.closed || []);
    setD((o) => ({ ...o, records: o.records.map((r) => (x.record && r.id === x.record.id ? x.record : dicht.has(r.id) ? { ...r, status: 'closed', items: r.items.map((i) => ({ ...i, status: 'resolved' })) } : r)) }));
    naWijziging();
  };
  const bulk = async (soort, verdict) => {
    const lijst = gekozen.filter((r) => r.status !== 'closed');
    if (!lijst.length) return toast('Kies open gemelde e-mails.', 'e');
    const een = lijst.length === 1;
    const wat = soort === 'dismiss' ? 'sluiten zonder oordeel' : `afhandelen als ${OORDEEL[verdict]}`;
    if (!await ask(`${een ? `"${lijst[0].title || '(geen onderwerp)'}"` : `${lijst.length} gemelde e-mails`} ${wat}?\n\n${soort === 'dismiss' ? 'INKY leert hier niets van. De meldingen van de medewerkers blijven zonder oordeel.' : 'INKY bevestigt of wijst de meldingen van de medewerkers af en leert van het oordeel.'}`, 'Doorgaan')) return null;
    const r = await act('ik.gemeld.actie', { soort, verdict, teamId: lijst[0].teamId, targets: lijst.map((x) => ({ id: x.id, title: x.title })) }, { msg: 'Gemelde e-mails afhandelen in INKY...' });
    if (!r) return null;
    verwerk(r);
    toast(`${r.message}${r.errors?.length ? `\n${r.errors.join('\n')}` : ''}`, r.errors?.length ? 'e' : 'g');
    setKies(Object.fromEntries((r.failed || []).map((id) => [id, true])));   // alleen wat niet lukte blijft gekozen
    return r;
  };
  if (!d) return <Loading text="Gemelde e-mails ophalen bij INKY..." />;
  return (
    <Card title={`Gemelde e-mails (${rijen.length})`} icon={Flag} right={<div className="btns" style={{ margin: 0, alignItems: 'center' }}>
      <select value={toon} onChange={(e) => setToon(e.target.value)} style={{ width: 'auto' }}><option value="open">Open</option><option value="alle">Alle (ook afgehandeld)</option><option value="closed">Afgehandeld</option></select>
      <select value={ernst} onChange={(e) => setErnst(e.target.value)} style={{ width: 'auto' }}><option value="">Alle ernst</option>{Object.entries(ERNST).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek onderwerp, melder, afzender..." />
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
      <Btn s onClick={() => csv(`inky-gemeld-${periode.since}-${periode.until}.csv`, [['Gemeld', 'Klant', 'Onderwerp', 'Afzender', 'Gemeld door', 'Gemeld als', 'Ernst', 'Status', 'Uitkomst'],
        ...sorted.map((r) => [dtm(r.created), r.team, r.title, r.sender, r.reporters.join(' '), r.labels.join(' '), r.severity, r.status, r.resolution])])}>CSV</Btn></div>}>
      {fout && <Msg kind="err">{fout}</Msg>}
      {!fout && !d.canAct && <Msg kind="warn">De INKY-sleutel mag gemelde e-mails alleen bekijken. Zet in INKY bij Settings &gt; API Keys &gt; Edit permissions het vinkje <b>Reported Mail &gt; remediate</b> aan (kan alleen een Super Admin). Na een minuut werken de knoppen hier; de sleutel zelf blijft gelijk.</Msg>}
      {d.canAct && gekozen.length > 0 && (
        <div className="sdq-bulk">
          <b>{gekozen.length} gekozen:</b>
          <Btn s v="dl" icon={ShieldAlert} onClick={() => bulk('remediate', 'phish')}>Phishing</Btn>
          <Btn s icon={Ban} onClick={() => bulk('remediate', 'spam')}>Spam</Btn>
          <Btn s icon={CheckCircle2} onClick={() => bulk('remediate', 'safe')}>Veilig</Btn>
          <Btn s icon={XCircle} onClick={() => bulk('dismiss')}>Sluiten zonder oordeel</Btn>
          <Btn s onClick={() => setKies({})}>Selectie opheffen</Btn></div>)}
      <table className="vastkop">
        <thead><tr><th style={{ width: 26 }}><input type="checkbox" aria-label="Alles selecteren" checked={rijen.length > 0 && gekozen.length === rijen.length} onChange={(e) => setKies(e.target.checked ? Object.fromEntries(rijen.map((r) => [r.id, true])) : {})} /></th>
          <Th k="created">Gemeld</Th>{!klant && <Th k="team">Klant</Th>}<Th k="title">Onderwerp / afzender</Th><Th k={(r) => r.reporters.join()}>Gemeld door</Th><Th k="lab">Als</Th>
          <Th k={(r) => ['informational', 'low', 'medium', 'high', 'critical'].indexOf(r.severity)}>Ernst</Th><Th k="status">Status</Th></tr></thead>
        <tbody>{sorted.map((r) => (
          <Fragment key={r.id}>
            <tr>
              <td><input type="checkbox" aria-label={`Kies ${r.title}`} checked={!!kies[r.id]} onChange={(e) => setKies((o) => ({ ...o, [r.id]: e.target.checked }))} /></td>
              <td><small>{dtm(r.created)}</small></td>
              {!klant && <td><small>{r.team}</small></td>}
              <td className="tegelklik" onClick={() => setOpen((o) => ({ ...o, [r.id]: !o[r.id] }))}>{open[r.id] ? <ChevronDown size={14} /> : <ChevronRight size={14} />} <b>{r.title || '(geen onderwerp)'}</b>
                <br /><small className="hint">{r.sender}{ROUTE[r.route] ? ` · ${ROUTE[r.route]}` : ''}{r.itemCount > 1 ? ` · ${r.itemCount} berichten` : ''}</small></td>
              <td><small>{r.reporters.join(', ') || '-'}</small></td>
              <td>{r.labels.map((l) => <Chip key={l} k={(LABEL[l] || [l, 'mu'])[1]}>{(LABEL[l] || [l])[0]}</Chip>)}</td>
              <td><Chip k={(ERNST[r.severity] || ['', 'mu'])[1]}>{(ERNST[r.severity] || [r.severity || '-'])[0]}</Chip></td>
              <td><Chip k={(STATUS[r.status] || ['', 'mu'])[1]}>{(STATUS[r.status] || [r.status])[0]}</Chip>{r.resolution && <><br /><small className="hint">{RES[r.resolution] || r.resolution}</small></>}</td>
            </tr>
            {open[r.id] && <tr><td colSpan={8} style={{ background: 'var(--bg)' }}><GemeldDetail r={r} mag={d} info={info} verwerk={verwerk} /></td></tr>}
          </Fragment>))}</tbody>
      </table>
      {!rijen.length && !fout && <Msg kind="ok">Geen gemelde e-mails {toon === 'open' ? 'open ' : ''}in deze periode.</Msg>}
      <div className="hint">Medewerkers melden verdachte mail met de INKY-knop in Outlook. Kies het oordeel: <b>Phishing</b>, <b>Spam</b> of <b>Veilig</b>. INKY leert ervan en keurt de melding goed of af. <b>Sluiten zonder oordeel</b> haalt hem alleen uit de lijst. Klik een melding open voor de afzender, het commentaar van de melder en de regels om te blokkeren of toe te staan.</div>
    </Card>);
}

function GemeldDetail({ r, mag, info, verwerk }) {
  const [acties, setActies] = useState({});
  const canAct = mag.canAct;
  const oordeel = async (verdict, item) => {
    if (!await ask(`${item ? 'Dit bericht' : 'Deze gemelde e-mail'} ${verdict ? `afhandelen als ${OORDEEL[verdict]}` : 'sluiten zonder oordeel'}?`, verdict ? 'Afhandelen' : 'Sluiten')) return;
    const x = await act('ik.gemeld.actie', { soort: !verdict ? 'dismiss' : item ? 'item' : 'remediate', verdict, teamId: r.teamId, id: r.id, itemId: item?.id, targets: [{ id: r.id, title: r.title }] }, { msg: 'Afhandelen in INKY...' });
    if (!x) return;
    verwerk(x);
    toast(x.errors?.length ? x.errors.join('\n') : x.message, x.errors?.length ? 'e' : 'g');
  };
  const review = async (item, rep, status) => {
    const x = await act('ik.gemeld.actie', { soort: 'review', status, teamId: r.teamId, id: r.id, itemId: item.id, reportId: rep.id }, { msg: 'Melding beoordelen...' });
    if (x) { verwerk(x); toast(x.message, 'g'); }
  };
  const voorstellen = async (item) => {
    const x = await act('ik.gemeld.voorstellen', { teamId: r.teamId, id: r.id, itemId: item.id }, { msg: 'Voorgestelde regels ophalen...' });
    if (x) setActies((o) => ({ ...o, [item.id]: x }));
  };
  const toepassen = async (item, a) => {
    const let_ = a.privileged ? '\n\nLET OP: hiermee controleert INKY mail van deze afzender helemaal niet meer. Ook echte phishing komt dan door.'
      : a.wide && a.list === 'block' ? '\n\nLET OP: dit geldt voor iedereen die vanaf dit domein mailt. Kies bij een gratis maildienst (Gmail, Outlook) alleen het adres.' : '';
    if (!await ask(`${a.text}\n\nDe regel komt op de ${a.list === 'allow' ? 'allow' : 'block'}-lijst van ${r.team}.${let_}`, a.list === 'allow' ? 'Toestaan' : 'Blokkeren', a.list === 'block' || a.privileged)) return;
    const x = await act('ik.gemeld.toepassen', { teamId: r.teamId, id: r.id, itemId: item.id, actionId: a.id, list: a.list }, { msg: 'Regel toevoegen in INKY...' });
    if (!x) return;
    toast(x.message, 'g');
    setActies((o) => ({ ...o, [item.id]: { ...o[item.id], actions: o[item.id].actions.map((y) => (y.id === a.id ? { ...y, exists: true } : y)) } }));
  };
  const bekijk = (it) => berichtDetail({ teamId: r.teamId, team: r.team, messageId: it.messageId, received: it.created || r.created, subject: r.title, from: it.sender, wide: true }, info);
  const isOpen = r.status !== 'closed';
  return (
    <div style={{ padding: '4px 0' }}>
      {canAct && isOpen && <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Hele melding afhandelen als:</span>
        <Btn s v="dl" icon={ShieldAlert} onClick={() => oordeel('phish')}>Phishing</Btn><Btn s icon={Ban} onClick={() => oordeel('spam')}>Spam</Btn>
        <Btn s icon={CheckCircle2} onClick={() => oordeel('safe')}>Veilig</Btn><Btn s icon={XCircle} onClick={() => oordeel(null)}>Sluiten zonder oordeel</Btn></div>}
      {r.details && <div className="hint" style={{ marginTop: 0 }}>{r.details}</div>}
      {r.summary && <div className="hint" style={{ marginTop: 0 }}>Uitkomst: {r.summary}</div>}
      {r.items.map((it) => {
        const v = acties[it.id];
        return (
          <div key={it.id} className="card" style={{ margin: '6px 0', boxShadow: 'none', padding: 10 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}><Mail size={14} /><b>{it.sender || 'onbekende afzender'}</b>
              <Chip k={it.status === 'open' ? 'o' : 'g'}>{it.status === 'open' ? 'open' : 'afgehandeld'}</Chip>
              {canAct && it.status === 'open' && r.items.length > 1 && <><Btn s onClick={() => oordeel('phish', it)}>Phishing</Btn><Btn s onClick={() => oordeel('spam', it)}>Spam</Btn><Btn s onClick={() => oordeel('safe', it)}>Veilig</Btn></>}
              {it.messageId && info.perm?.messages && <Btn s icon={Mail} onClick={() => bekijk(it)}>Bericht bekijken</Btn>}
              {canAct && <Btn s icon={ListChecks} onClick={() => voorstellen(it)}>Blokkeren / toestaan...</Btn>}</div>
            {it.comment && <div style={{ fontSize: 13, marginTop: 6 }}><i>"{it.comment}"</i></div>}
            {it.reports.map((rp) => (
              <div key={rp.id} style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13, marginTop: 6, flexWrap: 'wrap' }}>
                <Flag size={13} /><span><b>{rp.by || 'Gebruiker'}</b> meldde als <Chip k={(LABEL[rp.label] || ['', 'mu'])[1]}>{(LABEL[rp.label] || [rp.label])[0]}</Chip>{rp.at && <small className="hint"> · {dtm(rp.at)}</small>}</span>
                {rp.comment && <i>"{rp.comment}"</i>}
                <Chip k={rp.status === 'confirmed' ? 'g' : rp.status === 'rejected' ? 'mu' : 'o'}>{{ confirmed: 'bevestigd', rejected: 'afgewezen', open: 'open' }[rp.status] || rp.status}</Chip>
                {canAct && it.status === 'open' && rp.status === 'open' && <><Btn s icon={ThumbsUp} onClick={() => review(it, rp, 'confirmed')}>Bevestigen</Btn><Btn s icon={ThumbsDown} onClick={() => review(it, rp, 'rejected')}>Afwijzen</Btn></>}
              </div>))}
            {v && (
              <div style={{ marginTop: 8 }}>
                {v.text && <Msg kind="info">{v.text}</Msg>}
                {!v.actions.length && !v.text && <div className="hint">INKY stelt geen regels voor bij dit bericht.</div>}
                {v.actions.map((a) => (
                  <div key={a.id} style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 4, flexWrap: 'wrap' }}>
                    {a.list === 'allow' ? <ShieldCheck size={14} color="var(--gr)" /> : <Ban size={14} color="var(--rd)" />}<span style={{ fontSize: 13 }} title={a.original}>{a.text}</span>
                    {a.wide && <Chip k="o">heel domein</Chip>}{a.privileged && <Chip k="r">geen controle meer</Chip>}
                    {a.exists ? <Chip k="mu">bestaat al{a.by ? ` (${a.by})` : ''}</Chip>
                      : <Btn s v={a.list === 'block' ? 'dl' : ''} disabled={!a.allowed} title={a.why || undefined} onClick={() => toepassen(it, a)}>{a.list === 'allow' ? 'Toestaan' : 'Blokkeren'}</Btn>}
                    {!a.allowed && !a.exists && <small className="hint" style={{ margin: 0 }}>{a.why}</small>}
                  </div>))}
                <div className="btns" style={{ marginTop: 8 }}>
                  {mag.canBlock && it.sender && <Btn s icon={Plus} onClick={() => nieuweRegel({ list: 'block', teamId: r.teamId, team: r.team, value: it.sender }, info)}>Zelf een blokkade maken...</Btn>}
                  {mag.canAllow && it.sender && <Btn s icon={Plus} onClick={() => nieuweRegel({ list: 'allow', teamId: r.teamId, team: r.team, value: it.sender }, info)}>Zelf een uitzondering maken...</Btn>}</div>
              </div>)}
          </div>);
      })}
    </div>);
}

// ---------------------------------------------------------------- observaties (berichten zoeken)
const LEEG_F = { threat_level: '', delivery_target: '', result_category: '', reason: '', sensitive_category: '', brand: '', sender: '', recipient: '', from_domain: '', reported: '' };

function Berichten({ periode, klant, info, begin = null }) {
  const [f, setF] = useState({ ...LEEG_F, ...(begin || {}) });
  const [zoek, setZoek] = useState(f);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [meer, setMeer] = useState(false);
  const [redenen, setRedenen] = useState([]);
  const [uit, setUit] = useState(!!(begin?.brand || begin?.sensitive_category || begin?.reason || begin?.result_category));
  const nr = useRef(0);
  const lang = (new Date(periode.until) - new Date(periode.since)) / 86400000 > 89;
  useEffect(() => { api('ik.soorten', {}, { quiet: true }).then((r) => setRedenen(r.reasons || [])).catch(() => {}); }, []);
  const laad = async (cursor = null) => {
    const ik = ++nr.current;
    if (cursor) setMeer(true); else setD(null);
    setFout('');
    try {
      const x = await api('ik.berichten', { ...periode, teamId: klant || null, ...zoek, reported: zoek.reported === '' ? null : zoek.reported === 'ja', cursor }, { quiet: true });
      if (ik === nr.current) setD((o) => (cursor && o ? { ...x, messages: [...o.messages, ...x.messages] } : x));
    } catch (e) { if (ik === nr.current) { setFout(e.message); setD((o) => o || { messages: [] }); } }
    if (ik === nr.current) setMeer(false);
  };
  useEffect(() => { laad(); }, [periode.since, periode.until, klant, zoek]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.messages || []).map((m, i) => ({ ...m, k: `${m.messageId}|${m.mailbox}|${i}`, lvl: { neutral: 0, caution: 1, danger: 2 }[m.threat] ?? 0, rec: m.to.join(', ') || m.mailbox })), [d]);
  const [sorted, Th] = useSort(rijen, 'received');
  const z = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const nu = (k) => (e) => { const n = { ...f, [k]: e.target.value }; setF(n); setZoek(n); };
  const enter = (e) => { if (e.key === 'Enter') setZoek(f); };
  return (
    <Card title={`Observaties${d ? ` (${rijen.length}${d.next ? '+' : ''})` : ''}`} icon={Inbox}>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <select value={f.threat_level} onChange={nu('threat_level')} style={{ width: 'auto' }}>
          <option value="">Alle beoordelingen</option><option value="danger">Gevaarlijk</option><option value="caution">Verdacht</option><option value="neutral">Veilig</option></select>
        <select value={f.delivery_target} onChange={nu('delivery_target')} style={{ width: 'auto' }}>
          <option value="">Overal bezorgd</option>{Object.entries(BEZORGD).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select value={f.reported} onChange={nu('reported')} style={{ width: 'auto' }}>
          <option value="">Gemeld of niet</option><option value="ja">Gemeld door gebruiker</option><option value="nee">Niet gemeld</option></select>
        <input value={f.sender} onChange={z('sender')} onKeyDown={enter} placeholder="Afzender (heel e-mailadres)" style={{ width: 210 }} />
        <input value={f.from_domain} onChange={z('from_domain')} onKeyDown={enter} placeholder="Afzenderdomein" style={{ width: 150 }} />
        <input value={f.recipient} onChange={z('recipient')} onKeyDown={enter} placeholder="Ontvanger (heel adres)" style={{ width: 190 }} />
        <Btn s v="p" icon={Search} onClick={() => setZoek({ ...f })}>Zoeken</Btn>
        <Btn s onClick={() => setUit(!uit)}>{uit ? 'Minder filters' : 'Meer filters'}</Btn>
        {Object.entries(zoek).some(([, w]) => w !== '') && <Btn s onClick={() => { setF(LEEG_F); setZoek(LEEG_F); }}>Filters wissen</Btn>}
        {d && <Btn s onClick={() => csv(`inky-observaties-${periode.since}-${periode.until}.csv`, [['Ontvangen', 'Klant', 'Afzender', 'Ontvanger', 'Onderwerp', 'Beoordeling', 'Categorie', 'Redenen', 'Nagemaakt merk', 'Gevoelig onderwerp', 'Bezorgd in', 'Bijlagen', 'Links'],
          ...sorted.map((m) => [dtm(m.received), m.team, m.from, m.rec, m.subject, DREIG[m.threat]?.[0], CAT[m.category] || m.category, m.reasons.map((r) => r.label).join('; '), m.brands.join('; '), m.sensitive.map((x) => GEVOELIG[x] || x).join('; '), BEZORGD[m.delivery] || m.delivery, m.attachments ? 'ja' : '', m.links])])}>CSV</Btn>}
      </div>
      {uit && <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <select value={f.reason} onChange={nu('reason')} style={{ width: 'auto', maxWidth: 260 }}><option value="">Alle redenen</option>{redenen.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}</select>
        <select value={f.result_category} onChange={nu('result_category')} style={{ width: 'auto' }}><option value="">Alle categorieën</option>{Object.entries(CAT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select value={f.sensitive_category} onChange={nu('sensitive_category')} style={{ width: 'auto' }}><option value="">Alle onderwerpen</option>{Object.entries(GEVOELIG).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <input value={f.brand} onChange={z('brand')} onKeyDown={enter} placeholder="Nagemaakt merk (bijv. Microsoft)" style={{ width: 230 }} /></div>}
      {fout && <Msg kind="err">{fout}</Msg>}
      {lang && <Msg kind="info">INKY zoekt berichten over maximaal 90 dagen: de laatste 90 dagen van de gekozen periode worden getoond.</Msg>}
      <div className="hint" style={{ marginTop: 0 }}>Zoeken op onderwerp kan niet via INKY; filter op afzender, domein of ontvanger (exact) en sorteer per kolom. Klik een bericht voor details en acties.</div>
      {!d ? <Loading text="Berichten zoeken in INKY..." /> : <>
        <table className="vastkop">
          <thead><tr><Th k="received">Ontvangen</Th>{!klant && <Th k="team">Klant</Th>}<Th k="from">Afzender</Th><Th k="rec">Ontvanger</Th><Th k="subject">Onderwerp</Th>
            <Th k="lvl">Beoordeling</Th><Th k="delivery">Bezorgd in</Th></tr></thead>
          <tbody>{sorted.map((m) => (
            <tr key={m.k} className="tegelklik" onClick={() => berichtDetail(m, info)}>
              <td><small>{dtm(m.received)}</small></td>
              {!klant && <td><small>{m.team}</small></td>}
              <td><b style={{ fontSize: 13 }}>{m.fromName || m.from}</b>{m.fromName && <><br /><small className="hint">{m.from}</small></>}</td>
              <td><small>{m.rec}</small></td>
              <td>{m.subject || <span className="hint">(geen onderwerp)</span>} {m.attachments && <Paperclip size={12} />}{m.reports?.open > 0 && <Chip k="o">gemeld</Chip>}{m.brands.map((x) => <Chip key={x} k="r">doet zich voor als {x}</Chip>)}
                {m.reasons.length > 0 && <><br /><small className="hint">{m.reasons.map((r) => r.label).join(', ')}</small></>}</td>
              <td><Chip k={(DREIG[m.threat] || ['', 'mu'])[1]}>{(DREIG[m.threat] || [m.threat])[0]}</Chip>{m.category && m.category !== 'neutral' && <><br /><small className="hint">{CAT[m.category] || m.category}</small></>}</td>
              <td><small>{BEZORGD[m.delivery] || m.delivery}</small></td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && !fout && <Msg kind="ok">Geen berichten gevonden met deze filters.</Msg>}
        {d.next && <div className="btns" style={{ marginTop: 8 }}><Btn s disabled={meer} onClick={() => laad(d.next)}>{meer ? 'Laden...' : 'Meer laden'}</Btn></div>}
      </>}
    </Card>);
}

function berichtDetail(m, info) {
  return openModal((close) => <BerichtDetail m0={m} info={info} close={close} />, { wide: true });
}

// Wat Microsoft of Google zelf van het bericht vond
const signaal = (k, v) => {
  if (k === 'microsoft_scl') return [+v >= 5 ? 'r' : 'g', `Microsoft-spamscore ${v} ${+v >= 5 ? '(spam)' : '(geen spam)'}`];
  if (k === 'google_spam') return [v ? 'r' : 'g', v ? 'Google: spam' : 'Google: geen spam'];
  if (k === 'google_phish') return [v ? 'r' : 'g', v ? 'Google: phishing' : 'Google: geen phishing'];
  return ['mu', `${k.replace(/_/g, ' ')}: ${typeof v === 'object' ? JSON.stringify(v) : v}`];
};

function BerichtDetail({ m0, info, close }) {
  const [x, setX] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { api('ik.bericht', { teamId: m0.teamId, messageId: m0.messageId, received: m0.received, mailbox: m0.mailbox, wide: !!m0.wide }, { quiet: true }).then((r) => setX(r.message)).catch((e) => setFout(e.message)); }, [m0]);
  const m = { to: [], reasons: [], brands: [], sensitive: [], ...m0, ...(x || {}) };
  const det = x?.detail;
  const p = info.perm || {};
  const regel = (list, value) => nieuweRegel({ list, teamId: m.teamId, team: m.team, value, reasons: m.reasons }, info);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Mail size={18} />{m.subject || '(geen onderwerp)'}</h3>
      <div className="btns" style={{ margin: '0 0 8px' }}>{m.threat && <Chip k={(DREIG[m.threat] || ['', 'mu'])[1]}>{(DREIG[m.threat] || [m.threat])[0]}</Chip>}{m.category && <Chip k="mu">{CAT[m.category] || m.category}</Chip>}
        {m.delivery && <Chip k="mu">{BEZORGD[m.delivery] || m.delivery}</Chip>}{m.reasons.map((r) => <Chip key={r.code} k="o">{r.label}</Chip>)}{m.brands.map((b) => <Chip key={b} k="r">doet zich voor als {b}</Chip>)}{m.sensitive.map((b) => <Chip key={b} k="o">{GEVOELIG[b] || b}</Chip>)}</div>
      <table><tbody>
        <tr><td className="hint">Klant</td><td>{m.team}</td></tr>
        <tr><td className="hint">Van</td><td>{m.fromName && <b>{m.fromName} </b>}{m.from ? <>&lt;{m.from}&gt;</> : 'onbekend'}</td></tr>
        {(m.to.length > 0 || m.mailbox) && <tr><td className="hint">Aan</td><td>{m.to.join(', ') || m.mailbox}</td></tr>}
        <tr><td className="hint">{m0.wide && !x ? 'Gemeld' : 'Ontvangen'}</td><td>{dtm(m.received)}</td></tr>
        {det && <>
          {det.replyTo?.length > 0 && <tr><td className="hint">Antwoord naar</td><td style={{ color: det.replyTo.some((r) => r !== m.from) ? 'var(--rd)' : undefined }}>{det.replyTo.join(', ')}</td></tr>}
          {det.cc?.length > 0 && <tr><td className="hint">CC</td><td>{det.cc.join(', ')}</td></tr>}
          {(det.ip || det.helo) && <tr><td className="hint">Verzonden vanaf</td><td>{det.ip}{det.country ? ` (${det.country})` : ''}{det.helo ? ` · ${det.helo}` : ''}</td></tr>}
          {det.envelopeFrom && det.envelopeFrom !== m.from && <tr><td className="hint">Technische afzender</td><td>{det.envelopeFrom}</td></tr>}
          {det.known === false && <tr><td className="hint">Afzender</td><td>Nog niet eerder gezien bij deze klant</td></tr>}
          {Object.keys(det.signals || {}).length > 0 && <tr><td className="hint">Oordeel mailprovider</td><td>{Object.entries(det.signals).map(([k, v]) => { const [kl, t] = signaal(k, v); return <Chip key={k} k={kl}>{t}</Chip>; })}</td></tr>}
        </>}
      </tbody></table>
      {fout && <Msg kind="warn">{fout}</Msg>}
      {!x && !fout && <Loading text="Details ophalen..." />}
      {det && det.links.length > 0 && <><label className="f">Links ({det.links.length})</label>
        <div style={{ maxHeight: 140, overflow: 'auto', fontSize: 12.5, fontFamily: 'Consolas, monospace' }}>{det.links.map((l, i) => <div key={i} style={{ wordBreak: 'break-all' }}>{l.url}</div>)}</div></>}
      {det && det.attachments.length > 0 && <><label className="f">Bijlagen</label>
        {det.attachments.map((a, i) => <div key={i} style={{ fontSize: 13 }}><Paperclip size={12} /> <b>{a.name}</b> <small className="hint">{a.type} · {Math.round((a.size || 0) / 1024)} kB · SHA-256 {String(a.sha256 || '').slice(0, 16)}...</small></div>)}</>}
      <div className="hint">De tekst van het bericht lezen, en een bericht verwijderen of vrijgeven uit quarantaine, staat INKY niet toe via een koppeling. Dat doe je in de INKY-console{info.console && <> (<a href="#console" onClick={(e) => { e.preventDefault(); openUrl(info.console); }}>openen</a>)</>}. Hieronder wat wel vanuit deze app kan.</div>
      <div className="foot" style={{ flexWrap: 'wrap', gap: 6 }}>
        {m.from && p.block_list?.includes('create') && <Btn s v="dl" icon={Ban} onClick={() => regel('block', m.from)}>Afzender blokkeren...</Btn>}
        {m.fromDomain && p.block_list?.includes('create') && <Btn s v="dl" icon={Ban} onClick={() => regel('block', m.fromDomain)}>Domein {m.fromDomain} blokkeren...</Btn>}
        {m.from && p.allow_list?.includes('create') && <Btn s icon={ShieldCheck} onClick={() => regel('allow', m.from)}>Afzender toestaan...</Btn>}
        <button className="btn p" onClick={() => close()}>Sluiten</button>
      </div>
    </>);
}

// Nieuwe regel (allow of block), voor een klant of in een keer voor alle klanten
function nieuweRegel(start, info) {
  return openModal((close) => <NieuweRegel start={start} info={info} close={close} />);
}

function NieuweRegel({ start, close, info }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState({ list: start.list || 'block', teamId: start.teamId || '', value: start.value || '', type: '', criteria: {}, authenticated: true, unauthenticated: false, subdomains: false, user: '', uit: false });
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  useEffect(() => { api('ik.soorten', {}, { quiet: true }).then(setS).catch((e) => setFout(e.message)); }, []);
  const allow = v.list === 'allow';
  const opties = (s?.types || []).filter((o) => o.lists.includes(v.list) && (o.code !== '*' || s.wildcard));
  useEffect(() => {
    if (!s || v.type) return;
    // Wat INKY bij het bericht vond, staat voorop. Nooit vanzelf 'alles toestaan' kiezen.
    const reden = (start.reasons || []).map((r) => r.code).find((c) => c !== '*' && opties.some((o) => o.code === c));
    setV((o) => ({ ...o, type: reden || (o.list === 'block' ? 'blocked_sender' : '') }));
  }, [s, v.list]); // eslint-disable-line react-hooks/exhaustive-deps
  const soort = opties.find((o) => o.code === v.type);
  const velden = allow ? soort?.allow || [] : soort?.block || [];
  const los = allow && velden.length > 0 && !['sender', 'domain'].includes(velden[0]);   // deze soort vraagt eigen velden
  const alle = v.teamId && v.teamId === info.root;
  const regels = v.value.split(/[\n;,]+/).map((x) => x.trim()).filter(Boolean);
  const gevuld = los ? velden.some((k) => (v.criteria[k] || '').trim()) : regels.length > 0;
  const opslaan = async () => {
    setFout(''); setBezig(true);
    try {
      const r = await api('ik.lijst.nieuw', { list: v.list, teamId: v.teamId, type: v.type, ...(los ? { criteria: v.criteria } : { value: v.value }), authenticated: v.authenticated, unauthenticated: v.unauthenticated,
        subdomains: v.subdomains, user: alle ? null : v.user.trim() || null, enabled: !v.uit }, { quiet: true, msg: 'Opslaan in INKY...' });
      toast(`${r.message}${r.errors?.length ? `\n${r.errors.join('\n')}` : ''}`, r.errors?.length ? 'e' : 'g');
      close(true);
    } catch (e) { setFout(e.message); setBezig(false); }
  };
  return (
    <div data-geen-concept>
      <h3>{allow ? 'Afzender of domein toestaan' : 'Afzender, domein of IP-adres blokkeren'}</h3>
      <div className="row">
        <div><label className="f">Lijst</label><select value={v.list} onChange={(e) => setV({ ...v, list: e.target.value, type: '', criteria: {} })}><option value="block">Blokkeren</option><option value="allow">Toestaan (uitzondering)</option></select></div>
        <div><label className="f">Voor</label><select value={v.teamId} onChange={(e) => setV({ ...v, teamId: e.target.value })}><option value="">Kies een klant...</option>
          {info.org && <option value={info.root}>ALLE KLANTEN tegelijk</option>}{info.teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div>
      </div>
      {alle && <Msg kind="warn">Deze regel geldt direct bij <b>alle {info.teams.length} klanten</b>, ook bij klanten die er later bij komen.</Msg>}
      <label className="f">{allow ? 'Waarvoor geldt de uitzondering?' : 'Behandelen als'}</label>
      {s == null && !fout ? <Loading text="Soorten ophalen..." /> : (
        <select value={v.type} onChange={(e) => setV({ ...v, type: e.target.value, criteria: {} })}>
          <option value="">Kies...</option>
          {opties.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}</select>)}
      {soort?.description && <div className="hint">{soort.description}</div>}
      {los ? velden.map((k) => (
        <div key={k}><label className="f">{s.fields[k] || k}</label><input value={v.criteria[k] || ''} onChange={(e) => setV({ ...v, criteria: { ...v.criteria, [k]: e.target.value } })} /></div>))
        : <><label className="f">{allow ? (velden[0] === 'domain' ? 'Domein' : 'E-mailadres of domein') : 'E-mailadres, domein of IP-adres'} <small className="hint">(meerdere: elk op een eigen regel)</small></label>
          <textarea rows={Math.min(8, Math.max(2, v.value.split('\n').length))} value={v.value} onChange={(e) => setV({ ...v, value: e.target.value })} placeholder={'info@leverancier.nl\nleverancier.nl'} /></>}
      {allow && !los && regels.some((r) => !r.includes('@')) && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v.subdomains} onChange={(e) => setV({ ...v, subdomains: e.target.checked })} /> Ook subdomeinen (bijv. mail.leverancier.nl)</label>}
      {allow ? <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v.authenticated} onChange={(e) => setV({ ...v, authenticated: e.target.checked })} /> Alleen als de afzender echt is (SPF/DKIM/DMARC klopt), aanbevolen</label>
        : <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v.unauthenticated} onChange={(e) => setV({ ...v, unauthenticated: e.target.checked })} /> Alleen als de afzender niet echt blijkt (nagemaakte mail; echte mail van dit adres blijft binnenkomen)</label>}
      {!alle && <><label className="f">Alleen voor één medewerker (optioneel)</label>
        <input value={v.user} onChange={(e) => setV({ ...v, user: e.target.value })} placeholder="leeg = voor de hele klant" /></>}
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v.uit} onChange={(e) => setV({ ...v, uit: e.target.checked })} /> Klaarzetten, nog niet aanzetten</label>
      {allow && v.type === '*' && <Msg kind="warn">Dit zet alle controles van INKY uit voor deze afzender. Ook phishing vanaf een gehackt account van deze afzender komt dan door. Gebruik liever een uitzondering voor één soort.</Msg>}
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className={`btn ${allow ? 'p' : 'd'}`} disabled={bezig || !gevuld || !v.type || !v.teamId} onClick={opslaan}>{bezig ? 'Bezig...' : allow ? 'Toestaan' : 'Blokkeren'}</button></div>
    </div>);
}

// Bestaande regel aanpassen: waarde, voor wie en de voorwaarde
const WAARDE_VELD = { sender: 'E-mailadres of domein', domain: 'Domein', from_email: 'E-mailadres', from_domain: 'Domein', sender_ip: 'IP-adres', observed_domain: 'Domein van de afzender', confused_with_domain: 'Lijkt op domein',
  display_name: 'Weergavenaam', email_address: 'E-mailadres', url_domain: 'Domein van de link', full_url: 'Volledige link' };
function RegelWijzigen({ x, close }) {
  const velden = Object.entries(x.criteria).filter(([k, w]) => typeof w !== 'boolean' && WAARDE_VELD[k]).map(([k]) => k);
  const voorw = x.list === 'allow' ? 'if_authenticated' : 'if_unauthenticated';
  const begin = { ...Object.fromEntries(velden.map((k) => [k, String(x.criteria[k])])), user_email: x.user, [voorw]: !!x.criteria[voorw], ...(x.list === 'allow' ? { include_subdomains: !!x.criteria.include_subdomains } : {}) };
  const [v, setV] = useState(begin);
  const [fout, setFout] = useState('');
  const anders = Object.keys(v).filter((k) => v[k] !== begin[k]);
  const opslaan = async () => {
    setFout('');
    const set = Object.fromEntries(anders.map((k) => [k, v[k]]));
    if (velden.length > 1 && anders.some((k) => velden.includes(k))) velden.forEach((k) => { set[k] = v[k]; });   // INKY wil dan de hele voorwaarde
    try { const r = await api('ik.lijst.wijzig', { list: x.list, teamId: x.teamId, id: x.id, what: x.what, set }, { quiet: true, msg: 'INKY bijwerken...' }); toast(r.message, 'g'); close(true); } catch (e) { setFout(e.message); }
  };
  return (
    <div data-geen-concept>
      <h3>Regel aanpassen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{x.list === 'allow' ? 'Toestaan' : 'Blokkeren'} · {x.typeLabel} · {x.team}</div>
      {velden.map((k) => <div key={k}><label className="f">{WAARDE_VELD[k]}</label><input value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></div>)}
      {!x.org && <><label className="f">Alleen voor één medewerker (leeg = hele klant)</label><input value={v.user_email} onChange={(e) => setV({ ...v, user_email: e.target.value })} /></>}
      {x.list === 'allow' && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v.include_subdomains} onChange={(e) => setV({ ...v, include_subdomains: e.target.checked })} /> Ook subdomeinen</label>}
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v[voorw]} onChange={(e) => setV({ ...v, [voorw]: e.target.checked })} /> {x.list === 'allow' ? 'Alleen als de afzender echt is (aanbevolen)' : 'Alleen als de afzender niet echt blijkt'}</label>
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" disabled={!anders.length || velden.some((k) => !v[k].trim())} onClick={opslaan}>Opslaan</button></div>
    </div>);
}

// ---------------------------------------------------------------- allow/block-lijsten
function Lijsten({ klant, info }) {
  const [lijst, setLijst] = useState('block');
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const nr = useRef(0);
  const laad = async (fresh) => {
    const ik = ++nr.current;
    if (!fresh) setD(null);
    try { const x = await api('ik.lijst', { list: lijst, teamId: klant || null, fresh: !!fresh }, { quiet: true }); if (ik === nr.current) { setD(x); setFout(''); } } catch (e) { if (ik === nr.current) { setFout(e.message); setD((o) => o || { entries: [] }); } }
  };
  useEffect(() => { laad(false); }, [lijst, klant]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.entries || []).filter((x) => !q || `${x.what} ${x.team} ${x.typeLabel} ${x.user}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const [sorted, Th] = useSort(rijen, 'updated');
  const wijzig = async (x, w) => {
    if (w.delete && !await ask(`Regel '${x.what}' verwijderen van de ${lijst}-lijst?\n\n${x.org ? 'Deze regel geldt voor ALLE klanten.' : `Klant: ${x.team}.`}`, 'Verwijderen', true)) return;
    if (x.org && !w.delete && !await ask(`Regel '${x.what}' ${w.enabled ? 'aanzetten' : 'uitzetten'} voor ALLE klanten?`, w.enabled ? 'Aanzetten' : 'Uitzetten', !w.enabled)) return;
    const r = await act('ik.lijst.wijzig', { list: lijst, teamId: x.teamId, id: x.id, what: x.what, ...w }, { msg: 'INKY bijwerken...' });
    if (r) { toast(r.message, 'g'); laad(true); }
  };
  const nieuw = async () => { if (await nieuweRegel({ list: lijst, teamId: klant }, info)) laad(true); };
  const bewerk = async (x) => { if (await openModal((close) => <RegelWijzigen x={x} close={close} />)) laad(true); };
  const exporteer = () => csv(`inky-${lijst}-lijst.csv`, [['Klant', 'Waarde', 'Soort', 'Voor', 'Aan', 'Overgenomen', 'Gewijzigd', 'Door'], ...sorted.map((x) => [x.team, x.what, x.typeLabel, x.user || 'hele klant', x.enabled ? 'ja' : 'nee', x.inherited ? 'ja' : '', dtm(x.updated), x.by])]);
  return (
    <Card title={`${lijst === 'block' ? 'Block-lijst' : 'Allow-lijst'} (${rijen.length})`} icon={ListChecks} right={<div className="btns" style={{ margin: 0, alignItems: 'center' }}>
      <Tabs value={lijst} onChange={setLijst} tabs={[['block', 'Geblokkeerd', Ban], ['allow', 'Toegestaan', ShieldCheck]]} />
      <SearchBox value={q} onChange={setQ} placeholder="Zoek adres, domein..." />
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn><Btn s onClick={exporteer}>CSV</Btn>
      {d?.canAdd && <Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe regel</Btn>}</div>}>
      {fout && <Msg kind="err">{fout}</Msg>}
      {!d ? <Loading text="Lijst ophalen bij INKY..." /> : <>
        <table className="vastkop">
          <thead><tr>{!klant && <Th k="team">Klant</Th>}<Th k="what">Afzender / domein / IP</Th><Th k="typeLabel">Soort</Th><Th k="user">Voor</Th><Th k="updated">Gewijzigd</Th><th>Aan</th><th /></tr></thead>
          <tbody>{sorted.map((x) => (
            <tr key={`${x.teamId}${x.id}`} style={!x.enabled ? { opacity: 0.55 } : undefined}>
              {!klant && <td><small>{x.org ? <b>{x.team}</b> : x.team}</small></td>}
              <td><b style={{ fontSize: 13 }}>{x.what}</b> {x.inherited && <Chip k="mu">geldt voor alle klanten</Chip>}{x.criteria.if_authenticated && <Chip k="g">alleen als echt</Chip>}{x.criteria.if_unauthenticated && <Chip k="o">alleen als niet echt</Chip>}{x.criteria.include_subdomains && <Chip k="mu">ook subdomeinen</Chip>}</td>
              <td><small>{x.typeLabel}</small>{x.type === '*' && <Chip k="r">geen controle</Chip>}</td>
              <td><small>{x.user || (x.org ? 'alle klanten' : 'hele klant')}</small></td>
              <td><small>{dtm(x.updated)}{x.by ? ` · ${x.by}` : ''}</small></td>
              <td><input type="checkbox" checked={x.enabled} disabled={x.inherited || !d.canEdit} onChange={(e) => wijzig(x, { enabled: e.target.checked })} title={x.inherited ? 'Wijzigen doe je bij "Alle klanten"' : 'Regel aan of uit'} /></td>
              <td style={{ whiteSpace: 'nowrap' }}>{!x.inherited && d.canEdit && <Btn s icon={Pencil} onClick={() => bewerk(x)} title="Aanpassen" />} {!x.inherited && d.canDelete && <Btn s v="dl" icon={Trash2} onClick={() => wijzig(x, { delete: true })} title="Verwijderen" />}</td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && !fout && <div className="hint">Geen regels{klant ? ' bij deze klant' : ''}.</div>}
        <div className="hint">Een regel geldt voor één klant, of voor alle klanten tegelijk. Regels voor alle klanten wijzig je zonder klantfilter. Vanuit een gemelde e-mail of observatie vult de app de afzender vast in.</div>
      </>}
    </Card>);
}

// ---------------------------------------------------------------- VIP's
const vipRegels = (t) => t.split('\n').map((r) => r.trim()).filter(Boolean).map((r) => {
  const mail = (r.match(/[^\s<>,;\t]+@[^\s<>,;\t]+/) || [''])[0];
  const naam = r.replace(mail, '').replace(/[<>;,\t]+/g, ' ').trim().split(/\s+/).filter(Boolean);
  return { first: naam[0] || '', last: naam.slice(1).join(' '), email: mail };
});

function VipVenster({ start, info, close }) {
  const [v, setV] = useState({ teamId: start.teamId || '', id: start.id, first: start.first || '', last: start.last || '', email: start.email || '' });
  const [veel, setVeel] = useState(false);
  const [tekst, setTekst] = useState('');
  const [fout, setFout] = useState('');
  const items = veel ? vipRegels(tekst) : [];
  const opslaan = async () => {
    setFout('');
    try {
      const r = await api('ik.vip.opslaan', veel ? { teamId: v.teamId, items } : v, { quiet: true, msg: 'VIP opslaan in INKY...' });
      toast(`${r.message}${r.errors?.length ? `\n${r.errors.join('\n')}` : ''}`, r.errors?.length ? 'e' : 'g');
      close(true);
    } catch (e) { setFout(e.message); }
  };
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <div data-geen-concept>
      <h3>{v.id ? 'VIP wijzigen' : "VIP's toevoegen"}</h3>
      <label className="f">Klant</label><select value={v.teamId} disabled={!!v.id} onChange={z('teamId')}><option value="">Kies een klant...</option>{info.teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>
      {!veel ? <>
        <div className="row"><div><label className="f">Voornaam</label><input value={v.first} onChange={z('first')} /></div><div><label className="f">Achternaam</label><input value={v.last} onChange={z('last')} /></div></div>
        <label className="f">Eigen e-mailadres (zakelijk)</label><input value={v.email} onChange={z('email')} placeholder="naam@klant.nl" /></>
        : <><label className="f">Elke VIP op een regel: voornaam achternaam e-mailadres</label><textarea rows={7} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder={'Jan Jansen jan@klant.nl\nEva de Vries eva@klant.nl'} />
          {items.length > 0 && <div className="hint">{items.length} VIP{items.length === 1 ? '' : "'s"} herkend{items.some((i) => !i.last || !i.email) ? '. Let op: bij een of meer regels ontbreekt een achternaam of e-mailadres.' : '.'}</div>}</>}
      {!v.id && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={veel} onChange={(e) => setVeel(e.target.checked)} /> Meerdere tegelijk plakken</label>}
      <div className="hint">INKY waarschuwt als iemand anders met deze naam mailt (directiefraude). Zet hier directie, financiën en HR in.</div>
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!v.teamId || (veel ? !items.length : !v.first.trim() || !v.last.trim() || !v.email.trim())} onClick={opslaan}>{v.id ? 'Opslaan' : 'Toevoegen'}</button></div>
    </div>);
}

function Vips({ klant, info }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const laad = (fresh) => api('ik.vips', { teamId: klant || null, fresh: !!fresh }, { quiet: true }).then((x) => { setD(x); setFout(''); }).catch((e) => { setFout(e.message); setD((o) => o || { vips: [] }); });
  useEffect(() => { setD(null); laad(false); }, [klant]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.vips || []).filter((x) => !q || `${x.first} ${x.last} ${x.email} ${x.team}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const [sorted, Th] = useSort(rijen, 'team', 1);
  const venster = async (start) => { if (await openModal((close) => <VipVenster start={start} info={info} close={close} />)) laad(true); };
  const weg = async (x) => {
    if (!await ask(`${x.first} ${x.last} (${x.team}) van de VIP-lijst halen?\n\nINKY let dan niet meer extra op mensen die zich voor deze persoon uitgeven.`, 'Verwijderen', true)) return;
    const r = await act('ik.vip.weg', { teamId: x.teamId, id: x.id, name: `${x.first} ${x.last}` }, { msg: 'VIP verwijderen...' });
    if (r) { toast(r.message, 'g'); laad(true); }
  };
  const zonder = !klant && d && !fout ? info.teams.filter((t) => !d.vips.some((v) => v.teamId === t.id)) : [];
  return (
    <Card title={`VIP's (${rijen.length})`} icon={Star} right={<div className="btns" style={{ margin: 0 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek naam, klant..." />
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>{d?.canAdd && <Btn s v="p" icon={Plus} onClick={() => venster({ teamId: klant })}>VIP toevoegen</Btn>}</div>}>
      <div className="hint" style={{ marginTop: 0 }}>Namen die aanvallers graag misbruiken: directie, financiën, HR. Mailt iemand anders onder zo'n naam, dan waarschuwt INKY de ontvanger.</div>
      {fout && <Msg kind="err">{fout}</Msg>}
      {!d ? <Loading text="VIP's ophalen bij INKY..." /> : <>
        {zonder.length > 0 && <Msg kind="info">{zonder.length} klant{zonder.length === 1 ? ' heeft' : 'en hebben'} nog geen VIP's: {zonder.slice(0, 8).map((t) => t.name).join(', ')}{zonder.length > 8 ? ' ...' : ''}.</Msg>}
        <table className="vastkop"><thead><tr>{!klant && <Th k="team">Klant</Th>}<Th k={(x) => `${x.last} ${x.first}`}>Naam</Th><Th k="email">E-mailadres</Th><Th k="updated">Gewijzigd</Th><th /></tr></thead>
          <tbody>{sorted.map((x) => (
            <tr key={`${x.teamId}${x.id}`}>{!klant && <td><small>{x.team}</small></td>}<td><b>{x.first} {x.last}</b></td><td>{x.email}</td><td><small>{dtm(x.updated)}{x.by ? ` · ${x.by}` : ''}</small></td>
              <td style={{ whiteSpace: 'nowrap' }}>{d.canEdit && <Btn s icon={Pencil} onClick={() => venster(x)} title="Wijzigen" />} {d.canDelete && <Btn s v="dl" icon={Trash2} onClick={() => weg(x)} title="Verwijderen" />}</td></tr>))}</tbody></table>
        {!rijen.length && !fout && <div className="hint">Nog geen VIP's{klant ? ' bij deze klant' : ''}.</div>}</>}
    </Card>);
}

// ---------------------------------------------------------------- beheerders van INKY
function AdminVenster({ start, info, rollen, close }) {
  const [v, setV] = useState({ teamId: start.teamId || '', email: start.email || '', role: start.role || 'analyst' });
  const [fout, setFout] = useState('');
  const nieuw = !start.email;
  const opslaan = async () => {
    setFout('');
    try { const r = await api('ik.admin.opslaan', { ...v, nieuw }, { quiet: true, msg: 'Opslaan in INKY...' }); toast(r.message, 'g'); close(true); } catch (e) { setFout(e.message); }
  };
  return (
    <div data-geen-concept>
      <h3>{nieuw ? 'Toegang tot INKY geven' : `Rol wijzigen: ${start.email}`}</h3>
      <label className="f">Voor</label><select value={v.teamId} disabled={!nieuw} onChange={(e) => setV({ ...v, teamId: e.target.value })}><option value="">Kies...</option>{info.org && <option value={info.root}>ALLE KLANTEN</option>}{info.teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>
      {nieuw && <><label className="f">E-mailadres</label><input value={v.email} onChange={(e) => setV({ ...v, email: e.target.value })} /></>}
      <label className="f">Rol</label><select value={v.role} onChange={(e) => setV({ ...v, role: e.target.value })}>{Object.entries(rollen).filter(([k]) => k !== 'super_admin' || v.teamId !== info.root).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      <div className="hint">Dit is toegang tot de INKY-console, niet tot deze app. Volledig beheer over alle klanten regel je alleen in de INKY-console zelf.</div>
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" disabled={!v.teamId || !v.email.trim()} onClick={opslaan}>{nieuw ? 'Toegang geven' : 'Opslaan'}</button></div>
    </div>);
}

function Beheerders({ klant, info }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const laad = (fresh) => api('ik.admins', { teamId: klant || null, fresh: !!fresh }, { quiet: true }).then((x) => { setD(x); setFout(''); }).catch((e) => { setFout(e.message); setD((o) => o || { admins: [] }); });
  useEffect(() => { setD(null); laad(false); }, [klant]); // eslint-disable-line react-hooks/exhaustive-deps
  const [sorted, Th] = useSort(d?.admins, 'team', 1);
  const venster = async (start) => { if (await openModal((close) => <AdminVenster start={start} info={info} rollen={d.roles} close={close} />)) laad(true); };
  const weg = async (x) => {
    if (!await ask(`${x.who} geen toegang meer geven tot INKY bij ${x.team}?`, 'Toegang weghalen', true)) return;
    const r = await act('ik.admin.weg', { teamId: x.teamId, email: x.email }, { msg: 'Toegang weghalen...' });
    if (r) { toast(r.message, 'g'); laad(true); }
  };
  return (
    <Card title={`Wie kan er in de INKY-console (${d?.admins?.length ?? '...'})`} icon={Users} right={<div className="btns" style={{ margin: 0 }}><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
      {d?.canAdd && <Btn s v="p" icon={Plus} onClick={() => venster({ teamId: klant })}>Toegang geven</Btn>}</div>}>
      {fout && <Msg kind="err">{fout}</Msg>}
      {d && !fout && !d.directie && <Msg kind="info">Toegang geven of weghalen kan alleen de directie.</Msg>}
      {!d ? <Loading text="Beheerders ophalen bij INKY..." /> : <table className="vastkop"><thead><tr><Th k="team">Voor</Th><Th k="who">Wie</Th><Th k="roleLabel">Rol</Th><th /></tr></thead>
        <tbody>{sorted.map((x) => (
          <tr key={`${x.teamId}${x.who}${x.role}`}><td><small>{x.team}</small>{x.inherited && <Chip k="mu">overgenomen</Chip>}</td><td><b>{x.who}</b></td><td>{x.roleLabel}</td>
            <td style={{ whiteSpace: 'nowrap' }}>{x.editable && !x.inherited && d.canEdit && <Btn s icon={Pencil} onClick={() => venster(x)} title="Rol wijzigen" />} {x.editable && !x.inherited && d.canDelete && <Btn s v="dl" icon={Trash2} onClick={() => weg(x)} title="Toegang weghalen" />}
              {!x.editable && <small className="hint">alleen in de console</small>}</td></tr>))}</tbody></table>}
    </Card>);
}

// ---------------------------------------------------------------- gebruik (wat INKY factureert)
function Gebruik({ klant }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const laad = (fresh) => api('ik.gebruik', { fresh: !!fresh }, { quiet: true }).then((x) => { setD(x); setFout(''); }).catch((e) => { setFout(e.message); setD((o) => o || { teams: [], total: 0 }); });
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.teams || []).filter((t) => !klant || t.teamId === klant).map((t) => ({ ...t, prod: t.products.join(', ') })), [d, klant]);
  const [sorted, Th] = useSort(rijen, 'mailboxes');
  return (
    <Card title={`Postvakken die INKY factureert (${nl(rijen.reduce((a, t) => a + t.mailboxes, 0))})`} icon={Users} right={<div className="btns" style={{ margin: 0 }}><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
      <Btn s onClick={() => csv('inky-gebruik.csv', [['Klant', 'Domeinen', 'Postvakken', 'Product'], ...sorted.map((t) => [t.team, t.domains.join(' '), t.known ? t.mailboxes : '', t.prod])])}>CSV</Btn></div>}>
      {d?.asOf && <div className="hint" style={{ marginTop: 0 }}>Telling van INKY op {String(d.asOf).slice(0, 10).split('-').reverse().join('-')}. Handig om de factuur en het contract van de klant mee te vergelijken.</div>}
      {fout && <Msg kind="err">{fout}</Msg>}
      {!d ? <Loading text="Gebruik ophalen bij INKY..." /> : <table className="vastkop"><thead><tr><Th k="team">Klant</Th><Th k="prod">Product</Th><Th k="mailboxes" r>Postvakken</Th><th /></tr></thead>
        <tbody>{sorted.map((t) => (
          <tr key={t.teamId}><td><b>{t.team}</b><br /><small className="hint">{t.domains.join(', ')}</small></td><td><small>{t.prod || '-'}</small></td><td className="r">{t.known ? nl(t.mailboxes) : <small className="hint">geen telling</small>}</td>
            <td>{d.canUsers && <Btn s onClick={() => openModal((close) => <GebruikersVenster t={t} close={close} />, { wide: true })}>Wie?</Btn>}</td></tr>))}</tbody></table>}
      {d && !fout && !d.canUsers && <div className="hint">Per persoon zien wie er telt kan als de sleutel het recht Billable Users &gt; read heeft.</div>}
    </Card>);
}

function GebruikersVenster({ t, close }) {
  const [live, setLive] = useState(false);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { setD(null); setFout(''); api('ik.gebruikers', { teamId: t.teamId, live }, { quiet: true }).then(setD).catch((e) => setFout(e.message)); }, [t, live]);
  const [sorted, Th] = useSort(d?.users, 'email', 1);
  return (
    <div data-geen-concept>
      <h3>{t.team}: wie telt mee bij INKY</h3>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Stand van dit moment (in plaats van de telling van vannacht)</label>
      {fout && <Msg kind="err">{fout}</Msg>}
      {!d && !fout && <Loading text="Gebruikers ophalen..." />}
      {d && <>
        <div className="hint">{d.count ?? d.users.filter((u) => u.billable).length} gefactureerd{d.basis ? ` · telt op basis van: ${d.basis}` : ''}{d.date ? ` · ${String(d.date).slice(0, 10).split('-').reverse().join('-')}` : ''}</div>
        {d.pending && <Msg kind="info">Nog niet definitief: {d.pending}.</Msg>}
        <div style={{ maxHeight: '55vh', overflow: 'auto' }}><table className="vastkop"><thead><tr><Th k="name">Naam</Th><Th k="email">E-mailadres</Th><Th k={(u) => (u.billable ? 1 : 0)}>Telt mee</Th></tr></thead>
          <tbody>{sorted.map((u) => <tr key={u.email}><td>{u.name || '-'}</td><td>{u.email}</td><td>{u.billable ? <Chip k="g">ja</Chip> : <><Chip k="mu">nee</Chip> <small className="hint">{u.why}</small></>}</td></tr>)}</tbody></table></div></>}
      <div className="foot">{d && <button className="btn" onClick={() => csv(`inky-gebruikers-${t.team}.csv`, [['Naam', 'E-mailadres', 'Telt mee', 'Waarom niet'], ...sorted.map((u) => [u.name, u.email, u.billable ? 'ja' : 'nee', u.why])])}>CSV</button>}<button className="btn p" onClick={() => close()}>Sluiten</button></div>
    </div>);
}

// ---------------------------------------------------------------- DMARC & DNS
const POL = { reject: ['Weigeren', 'g'], quarantine: ['Quarantaine', 'g'], none: ['Alleen monitoren', 'o'], missing: ['Ontbreekt', 'r'], unknown: ['Onbekend', 'mu'] };
const ST = { ok: ['In orde', 'g'], warn: ['Aandacht', 'o'], err: ['Actie nodig', 'r'], unknown: ['Onbekend', 'mu'] };

// INKY zet de gekozen klant niet in het adres: de naam gaat mee op het klembord, om daar rechtsboven te plakken
const dmarcOpenen = async (x) => {
  let gekopieerd = true;
  try { await navigator.clipboard.writeText(x.team); } catch { gekopieerd = false; }
  openUrl(x.link);
  toast(`Kies in INKY rechtsboven de klant ${x.team}.${gekopieerd ? ' De naam is gekopieerd.' : ''}`, 'g');
};

function DnsTab({ klant }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const laad = async (fresh) => {
    setD(null);
    try { setD(await api('ik.dmarc', { teamId: klant || null, fresh: !!fresh }, { quiet: true })); } catch (e) { toast(e.message, 'e'); setD({ teams: [] }); }
  };
  useEffect(() => { laad(false); }, [klant]); // eslint-disable-line react-hooks/exhaustive-deps
  // EasyDMARC wordt op de achtergrond opgehaald: zodra het er is, vallen de klanten die daar al staan weg
  useEffect(() => {
    if (d?.easydmarc !== 'bezig') return undefined;
    const tm = setTimeout(() => api('ik.dmarc', { teamId: klant || null }, { quiet: true }).then(setD).catch(() => setD((o) => ({ ...o, easydmarc: 'fout' }))), 5000);
    return () => clearTimeout(tm);
  }, [d, klant]);
  const [ookLos, setOokLos] = useState(false);
  const verborgen = klant ? [] : (d?.teams || []).filter((t) => t.easy);   // kies je zelf een klant, dan zie je die altijd
  const los = verborgen.reduce((n, t) => n + t.domains.filter((x) => !x.easy).length, 0);
  const rijen = useMemo(() => (d?.teams || []).filter((t) => klant || !t.easy || ookLos).flatMap((t) => t.domains.filter((x) => klant || !t.easy || !x.easy).map((x) => ({ ...x, team: t.name, link: t.link, lvl: { err: 0, warn: 1, unknown: 2, ok: 3 }[x.status] })))
    .filter((x) => !q || `${x.domain} ${x.team}`.toLowerCase().includes(q.toLowerCase())), [d, q, klant, ookLos]);
  const [sorted, Th] = useSort(rijen, 'lvl', 1);
  return (
    <Card title={klant || d?.easydmarc !== 'klaar' ? `Beschermde domeinen (${rijen.length})` : `Domeinen die nog niet in EasyDMARC staan (${rijen.length})`} icon={Globe} right={<div className="btns" style={{ margin: 0 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek domein of klant..." />
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Opnieuw controleren</Btn>
      {d && <Btn s onClick={() => csv('inky-dmarc-dns.csv', [['Klant', 'Domein', 'Status', 'DMARC-beleid', 'DMARC-record', 'Rapportadressen (rua)', 'SPF', 'DKIM', 'MX', 'Problemen'],
        ...sorted.map((x) => [x.team, x.domain, ST[x.status][0], POL[x.policy]?.[0] || x.policy, x.dmarc, x.rua.join(' '), x.spf, x.status === 'unknown' ? 'onbekend' : x.dkim ? 'ja' : 'nee', x.mx.join(' '), x.problems.map((p) => p.text).join(' | ')])])}>CSV</Btn>}</div>}>
      <div className="hint" style={{ marginTop: 0 }}>Live uit DNS: hoe DMARC, SPF en DKIM staan voor de domeinen die INKY per klant beschermt. De DMARC-rapporten zelf staan in INKY: <b>DMARC in INKY</b> opent die pagina en kopieert de naam van de klant. Kies de klant daar rechtsboven in de lijst.</div>
      {d?.easydmarc === 'bezig' && <div className="hint">De app kijkt nog welke klanten al in EasyDMARC staan. Die vallen zo vanzelf weg.</div>}
      {d?.easydmarc === 'fout' && <Msg kind="warn">EasyDMARC is nu niet op te halen. Daarom staan hier ook klanten die daar al in zitten.</Msg>}
      {verborgen.length > 0 && <div className="hint">{verborgen.length === 1 ? '1 klant staat' : `${verborgen.length} klanten staan`} al in EasyDMARC en {verborgen.length === 1 ? 'is' : 'zijn'} hier weggelaten.{los > 0 && <> {los === 1 ? 'Eén domein' : `${los} domeinen`} van die klanten {los === 1 ? 'staat' : 'staan'} daar nog niet in. <button type="button" className="linkknop" onClick={() => setOokLos(!ookLos)}>{ookLos ? 'Weer weglaten' : 'Ook tonen'}</button></>}</div>}
      {!d ? <Loading text="DNS controleren..." /> : <>
        <table className="vastkop ik-dns">
          <thead><tr>{!klant && <Th k="team">Klant</Th>}<Th k="domain">Domein</Th><Th k="lvl">Status</Th><Th k="policy">DMARC</Th><th className="ik-rua">Rapporten naar (rua)</th><Th k={(x) => (x.spf ? 1 : 0)}>SPF</Th><Th k={(x) => (x.dkim ? 1 : 0)}>DKIM</Th><th>Wat moet er gebeuren</th><th /></tr></thead>
          <tbody>{sorted.map((x) => (
            <tr key={`${x.team}${x.domain}`}>
              {!klant && <td className="ik-naam"><small>{x.team}</small></td>}
              <td className="ik-naam"><b>{x.domain}</b></td>
              <td><Chip k={ST[x.status][1]}>{ST[x.status][0]}</Chip></td>
              <td><Chip k={(POL[x.policy] || ['', 'mu'])[1]}>{(POL[x.policy] || [x.policy])[0]}</Chip>{x.pct && x.pct !== '100' && <small className="hint"> pct={x.pct}</small>}</td>
              <td className="ik-rua"><small>{x.rua.join(', ') || '-'}</small></td>
              <td>{x.status === 'unknown' ? '?' : x.spf ? <span title={x.spf}><CheckCircle2 size={15} color="var(--gr)" /></span> : <XCircle size={15} color="var(--rd)" />}</td>
              <td>{x.status === 'unknown' ? '?' : x.dkim ? <CheckCircle2 size={15} color="var(--gr)" /> : <AlertTriangle size={15} color="var(--or)" />}</td>
              <td className="ik-wat"><small>{x.problems.filter((p) => p.level !== 'info').map((p) => p.text).join(' ') || <span className="hint">-</span>}</small></td>
              <td>{x.link && <Btn s icon={ExternalLink} onClick={() => dmarcOpenen(x)} title={`DMARC-rapporten in INKY; kies daar rechtsboven ${x.team}`}><span className="ik-knop">DMARC in INKY</span></Btn>}</td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && <div className="hint">{q ? 'Niets gevonden met deze zoekterm.' : verborgen.length ? 'Alle klanten van INKY staan al in EasyDMARC.' : `Geen domeinen gevonden in INKY${klant ? ' bij deze klant' : ''}.`}</div>}
      </>}
    </Card>);
}

// ---------------------------------------------------------------- Instellingen > E-mailbeveiliging (INKY)
// Werkt alles? Leest elk onderdeel een keer echt bij INKY (wijzigt niets) en zet erbij welk vinkje ontbreekt.
function InkyControle({ start }) {
  const [d, setD] = useState(null);
  const [bezig, setBezig] = useState(false);
  const doe = async () => { setBezig(true); const r = await act('ik.controle', {}, { msg: 'Alle onderdelen van INKY nalopen...' }); if (r) setD(r); setBezig(false); };
  const checks = d?.checks || start || [];
  const mis = checks.filter((c) => !c.ok);
  return (
    <div style={{ margin: '10px 0' }}>
      <div className="btns" style={{ margin: 0, alignItems: 'center' }}><Btn s v="p" icon={CheckCircle2} disabled={bezig} onClick={doe}>{bezig ? 'Bezig...' : 'Werkt alles?'}</Btn>
        {checks.length > 0 && <span className="hint" style={{ margin: 0 }}>{checks.length - mis.length} van de {checks.length} rechten staan aan{mis.length ? '' : ': alles kan vanuit de app'}.</span>}</div>
      {d && <div style={{ marginTop: 8 }}>{d.reads.map((r) => <div key={r.label} style={{ fontSize: 13 }}>{r.ok ? <CheckCircle2 size={14} color="var(--gr)" /> : <XCircle size={14} color="var(--rd)" />} <b>{r.label}</b>{r.ok ? '' : `: ${r.text}`}</div>)}</div>}
      {mis.length > 0 && <div style={{ marginTop: 8 }}><b style={{ fontSize: 13 }}>Nog aan te zetten in INKY (Settings &gt; API Keys &gt; Edit permissions):</b>
        {mis.map((c) => <div key={c.key} style={{ fontSize: 13 }}><XCircle size={14} color={c.optional ? 'var(--mu)' : 'var(--rd)'} /> <b>{c.tick}</b> <span className="hint">{c.label}{c.optional ? ' (bewust uit laten mag)' : ''}</span></div>)}</div>}
    </div>);
}

export function InkyKoppeling() {
  const [d, setD] = useState(null);
  const [regio, setRegio] = useState('eu');
  const [sleutel, setSleutel] = useState('');
  const laad = () => api('ik.status', { details: true, fresh: true }, { quiet: true }).then((x) => { setD(x); if (x.region) setRegio(x.region); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Koppeling ophalen..." />;
  const opslaan = async () => {
    const r = await act('ik.keys.set', { region: regio, key: sleutel }, { msg: 'Verbinding met INKY testen...' });
    if (r) { setSleutel(''); toast(r.missing?.length ? `Gekoppeld. Deze sleutel mist rechten voor: ${r.missing.join(', ')}.` : 'INKY gekoppeld.', r.missing?.length ? '' : 'g'); laad(); }
  };
  const dagen = d.expires ? Math.ceil((new Date(d.expires) - new Date()) / 86400000) : null;
  return (
    <Card title="INKY (inkomende mail)" icon={KeyRound} right={d.configured ? <Chip k={d.error ? 'r' : d.missing?.length ? 'o' : 'g'}>{d.error ? 'werkt niet' : d.missing?.length ? 'gekoppeld, mist rechten' : 'gekoppeld'}</Chip> : <Chip k="mu">niet gekoppeld</Chip>}>
      <div className="hint" style={{ marginTop: 0 }}>Maak in INKY (Settings &gt; API Keys) als Super Admin een <b>customer-issued</b> sleutel op het hoogste niveau (de organisatie) en kies bij de rechten <b>Custom</b> met alle vinkjes uit de lijst hieronder.
        Heb je al een sleutel? Dan hoeft er geen nieuwe te komen: <b>Edit permissions</b> bij de sleutel, vinkjes aanzetten en opslaan. Na een minuut werkt het hier. Zijn de vinkjes grijs, dan mist het INKY-account een actieve Kaseya-relatie en moet INKY dat aanzetten.
        De sleutel wordt eerst getest en daarna gedeeld met alle Justdata-collega's.</div>
      {d.error && <Msg kind="err">{d.error}</Msg>}
      {d.rotated && <Msg kind="warn">Deze sleutel is vervangen in INKY en stopt binnenkort. Vul hieronder de nieuwe sleutel in.</Msg>}
      {dagen != null && dagen <= 30 && <Msg kind={dagen <= 7 ? 'err' : 'warn'}>{dagen <= 0 ? 'De sleutel is verlopen.' : `De sleutel verloopt over ${dagen} dag${dagen === 1 ? '' : 'en'}.`} Maak in INKY een nieuwe en vul hem hieronder in.</Msg>}
      {d.configured && !d.error && <div className="hint">Sleutel: <b>{d.key}</b> · regio {d.region?.toUpperCase()} · {d.scope === 'org' ? 'alle klanten' : 'één klant'}{d.expires ? ` · verloopt ${String(d.expires).slice(0, 10).split('-').reverse().join('-')}` : ''}</div>}
      {d.configured && <InkyControle start={d.checks} />}
      <div className="row">
        <div style={{ maxWidth: 160 }}><label className="f">Regio</label><select value={regio} onChange={(e) => setRegio(e.target.value)}><option value="eu">EU (app.eu.inkyphishfence.com)</option><option value="us">US</option></select></div>
        <div><label className="f">API-sleutel</label><input type="password" autoComplete="off" value={sleutel} onChange={(e) => setSleutel(e.target.value)} placeholder={d.configured ? '(ongewijzigd)' : 'inky_ext_...'} /></div>
      </div>
      <div className="btns" style={{ marginTop: 10 }}><Btn v={d.configured ? '' : 'p'} disabled={!sleutel.trim()} onClick={opslaan}>{d.configured ? 'Vervangen' : 'Testen en koppelen'}</Btn>
        {d.configured && <Btn v="dl" onClick={async () => { if (await ask('INKY-koppeling verwijderen voor iedereen?', 'Verwijderen', true)) { await act('ik.keys.delete', {}); laad(); } }}>Verwijderen</Btn>}</div>
    </Card>);
}

