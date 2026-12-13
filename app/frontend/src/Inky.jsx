// E-mailbeveiliging > INKY (spamfilter voor inkomende mail): overzicht per klant, gemelde e-mails afhandelen, observaties
// (berichten zoeken) met acties, allow/block-lijsten, DMARC/DNS per beschermd domein en een PDF-rapport. Alles te filteren
// op klant en periode en te sorteren per kolom.
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Ban, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, FileText, Flag, Globe, Inbox, KeyRound, ListChecks, Mail,
  Paperclip, Plus, RefreshCw, Search, ShieldAlert, ShieldCheck, ThumbsDown, ThumbsUp, Trash2, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Tabs, csv } from './ui.jsx';
import { Avatar, Hero, Kpi, KpiRij, Samenvatting, TeDoen } from './Rijk.jsx';
import { Lijn, Staven, nl } from './Grafiek.jsx';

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
  const [teams, setTeams] = useState([]);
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
      if (s.configured) api('ik.teams', {}, { quiet: true }).then((r) => setTeams(r.teams)).catch((e) => toast(e.message, 'e'));
    }).catch(() => setSt({ configured: false }));
  }, []);
  const laadGemeld = () => api('ik.gemeld', { ...periode }, { quiet: true }).then((g) => { setGemeldLijst(g.records); setGemeldKlant({}); }).catch(() => setGemeldLijst([]));
  useEffect(() => { if (st?.configured) { setGemeldLijst(null); laadGemeld(); } }, [st?.configured, periode.since, periode.until]); // eslint-disable-line react-hooks/exhaustive-deps
  const openLijst = (gemeld || []).filter((r) => r.status !== 'closed');
  // D12: zoals de lijst het toont (ook na afhandelen in de lijst); anders de telling van alle open gemelde e-mails in de periode
  const gemeldN = gemeld == null ? null : gemeldKlant[klant || '*'] ?? (klant ? openLijst.filter((r) => r.teamId === klant).length : openLijst.length);
  if (!st) return <Loading text="INKY openen..." />;
  if (!st.configured) return <Msg kind="info">INKY is nog niet gekoppeld. De app-beheerder koppelt dit bij Instellingen &gt; E-mailbeveiliging (INKY API-sleutel).</Msg>;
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
          <Btn s icon={FileText} onClick={rapport} title="PDF-rapport voor de gekozen klant (of alle klanten) en periode">Rapport (PDF)</Btn>
          {st.console && <Btn s icon={ExternalLink} onClick={() => openUrl(st.console)}>INKY-console</Btn>}</>} />
      <Tabs value={tab} onChange={setTab} tabs={[['overzicht', 'Overzicht', ShieldCheck], ['gemeld', `Gemelde e-mails${gemeldN != null ? ` (${gemeldN})` : ''}`, Flag],
        ['berichten', 'Observaties', Inbox], ['lijsten', 'Allow / block', ListChecks], ['dmarc', 'DMARC & DNS', Globe]]} />
      <div style={{ marginTop: 10 }}>
        {tab === 'overzicht' && <Overzicht periode={periode} klant={klant} setKlant={setKlant} naar={naar} gemeld={gemeld} />}
        {tab === 'gemeld' && <Gemeld periode={periode} klant={klant} setAantal={(n) => setGemeldKlant((o) => ({ ...o, [klant || '*']: n }))} naWijziging={laadGemeld} />}
        {tab === 'berichten' && <Berichten key={JSON.stringify(beginF)} periode={periode} klant={klant} teams={teams} begin={beginF} />}
        {tab === 'lijsten' && <Lijsten klant={klant} teams={teams} />}
        {tab === 'dmarc' && <DnsTab klant={klant} console={st.console} />}
      </div>
    </>);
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

// ---------------------------------------------------------------- gemelde e-mails
function Gemeld({ periode, klant, setAantal, naWijziging }) {
  const [d, setD] = useState(null);
  const [toon, setToon] = useState('open');
  const [ernst, setErnst] = useState('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState({});
  const [kies, setKies] = useState({});
  const laad = async (fresh) => {
    try {
      const x = await api('ik.gemeld', { ...periode, teamId: klant || null, severity: ernst || null, closed: toon !== 'open', fresh: !!fresh }, { quiet: true });
      setD(x);
    } catch (e) { toast(e.message, 'e'); setD((o) => o || { records: [] }); }
  };
  useEffect(() => { setD(null); laad(false); }, [periode.since, periode.until, klant, ernst, toon]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d && toon === 'open' && !ernst) setAantal(d.records.filter((r) => r.status !== 'closed').length); }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.records || []).filter((r) => (toon === 'open' ? r.status !== 'closed' : toon === 'closed' ? r.status === 'closed' : true))
    .filter((r) => !q || `${r.title} ${r.team} ${r.reporters.join(' ')} ${r.items.map((i) => i.sender).join(' ')}`.toLowerCase().includes(q.toLowerCase()))
    .map((r) => ({ ...r, sender: r.items[0]?.sender || '', lab: r.labels.join(',') })), [d, toon, q]);
  const [sorted, Th] = useSort(rijen, 'created');
  const gekozen = rijen.filter((r) => kies[r.id]);
  const vervang = (rec) => rec && setD((o) => ({ ...o, records: o.records.map((x) => (x.id === rec.id ? rec : x)) }));
  const bulk = async (soort, verdict) => {
    const lijst = gekozen.filter((r) => r.status !== 'closed');
    if (!lijst.length) return toast('Kies open gemelde e-mails.', 'e');
    const wat = soort === 'dismiss' ? 'sluiten zonder oordeel' : `afhandelen als ${{ safe: 'veilig', spam: 'spam', phish: 'phishing' }[verdict]}`;
    if (!await ask(`${lijst.length} gemelde e-mail(s) ${wat}?\n\nINKY bevestigt of wijst de meldingen van de gebruikers af en leert van het oordeel.`, 'Doorgaan')) return;
    const r = await act('ik.gemeld.actie', { soort, verdict, teamId: lijst[0].teamId, targets: lijst.map((x) => ({ id: x.id })) }, { msg: 'Gemelde e-mails afhandelen in INKY...' });
    if (!r) return;
    toast(r.message || `${r.ok} afgehandeld${r.errors?.length ? `, ${r.errors.length} niet: ${r.errors.join('; ')}` : ''}.`, r.errors?.length ? 'e' : 'g');
    setKies({});
    naWijziging();
    laad(true);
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
      {!d.canAct && <Msg kind="info">De INKY-sleutel mag gemelde e-mails alleen bekijken (recht reported_mail.execute ontbreekt), dus afhandelen kan hier niet.</Msg>}
      {d.canAct && gekozen.length > 0 && (
        <div className="sdq-bulk">
          <b>{gekozen.length} gekozen:</b>
          <Btn s v="dl" icon={ShieldAlert} onClick={() => bulk('remediate', 'phish')}>Phishing</Btn>
          <Btn s icon={Ban} onClick={() => bulk('remediate', 'spam')}>Spam</Btn>
          <Btn s icon={CheckCircle2} onClick={() => bulk('remediate', 'safe')}>Veilig</Btn>
          <Btn s icon={XCircle} onClick={() => bulk('dismiss')}>Sluiten zonder oordeel</Btn>
          <Btn s onClick={() => setKies({})}>Selectie opheffen</Btn></div>)}
      <table className="vastkop">
        <thead><tr><th style={{ width: 26 }}><input type="checkbox" checked={rijen.length > 0 && gekozen.length === rijen.length} onChange={(e) => setKies(e.target.checked ? Object.fromEntries(rijen.map((r) => [r.id, true])) : {})} /></th>
          <Th k="created">Gemeld</Th>{!klant && <Th k="team">Klant</Th>}<Th k="title">Onderwerp / afzender</Th><Th k={(r) => r.reporters.join()}>Gemeld door</Th><Th k="lab">Als</Th>
          <Th k={(r) => ['informational', 'low', 'medium', 'high', 'critical'].indexOf(r.severity)}>Ernst</Th><Th k="status">Status</Th></tr></thead>
        <tbody>{sorted.map((r) => (
          <Fragment key={r.id}>
            <tr>
              <td><input type="checkbox" checked={!!kies[r.id]} onChange={(e) => setKies((o) => ({ ...o, [r.id]: e.target.checked }))} /></td>
              <td><small>{dtm(r.created)}</small></td>
              {!klant && <td><small>{r.team}</small></td>}
              <td className="tegelklik" onClick={() => setOpen((o) => ({ ...o, [r.id]: !o[r.id] }))}>{open[r.id] ? <ChevronDown size={14} /> : <ChevronRight size={14} />} <b>{r.title || '(geen onderwerp)'}</b>
                <br /><small className="hint">{r.sender}{ROUTE[r.route] ? ` · ${ROUTE[r.route]}` : ''}{r.itemCount > 1 ? ` · ${r.itemCount} berichten` : ''}</small></td>
              <td><small>{r.reporters.join(', ') || '-'}</small></td>
              <td>{r.labels.map((l) => <Chip key={l} k={(LABEL[l] || [l, 'mu'])[1]}>{(LABEL[l] || [l])[0]}</Chip>)}</td>
              <td><Chip k={(ERNST[r.severity] || ['', 'mu'])[1]}>{(ERNST[r.severity] || [r.severity || '-'])[0]}</Chip></td>
              <td><Chip k={(STATUS[r.status] || ['', 'mu'])[1]}>{(STATUS[r.status] || [r.status])[0]}</Chip>{r.resolution && <><br /><small className="hint">{RES[r.resolution] || r.resolution}</small></>}</td>
            </tr>
            {open[r.id] && <tr><td colSpan={8} style={{ background: 'var(--bg)' }}><GemeldDetail r={r} canAct={d.canAct} onRecord={vervang} onKlaar={() => laad(true)} /></td></tr>}
          </Fragment>))}</tbody>
      </table>
      {!rijen.length && <Msg kind="ok">Geen gemelde e-mails {toon === 'open' ? 'open ' : ''}in deze periode.</Msg>}
      <div className="hint">Medewerkers melden verdachte mail met de INKY-knop in Outlook. Kies het oordeel: <b>Phishing</b>/<b>Spam</b> bevestigt de melding (INKY leert ervan), <b>Veilig</b> wijst hem af. Klik een melding open voor de afzender, het commentaar van de melder en voorgestelde blokkeer-/toestaanregels.</div>
    </Card>);
}

function GemeldDetail({ r, canAct, onRecord, onKlaar }) {
  const [acties, setActies] = useState({});
  const oordeel = async (verdict, item) => {
    const wat = { safe: 'veilig', spam: 'spam', phish: 'phishing' }[verdict];
    if (!await ask(`${item ? 'Dit bericht' : 'Deze gemelde e-mail'} afhandelen als ${wat}?`, 'Afhandelen')) return;
    const x = await act('ik.gemeld.actie', { soort: item ? 'item' : 'remediate', verdict, teamId: r.teamId, id: r.id, itemId: item?.id, targets: [{ id: r.id }] }, { msg: 'Afhandelen in INKY...' });
    if (x) { toast(x.message, 'g'); if (x.record) onRecord(x.record); else onKlaar(); }
  };
  const review = async (item, rep, status) => {
    const x = await act('ik.gemeld.actie', { soort: 'review', status, teamId: r.teamId, id: r.id, itemId: item.id, reportId: rep.id }, { msg: 'Melding beoordelen...' });
    if (x) { toast(x.message, 'g'); if (x.record) onRecord(x.record); }
  };
  const voorstellen = async (item) => {
    const x = await act('ik.gemeld.voorstellen', { teamId: r.teamId, id: r.id, itemId: item.id }, { msg: 'Voorgestelde regels ophalen...' });
    if (x) setActies((o) => ({ ...o, [item.id]: x.actions }));
  };
  const toepassen = async (item, a) => {
    if (!await ask(`${a.text}?\n\nDe regel komt op de ${a.list === 'allow' ? 'allow' : 'block'}-lijst van ${r.team}.`, a.list === 'allow' ? 'Toestaan' : 'Blokkeren', a.list === 'block')) return;
    const x = await act('ik.gemeld.toepassen', { teamId: r.teamId, id: r.id, itemId: item.id, actionId: a.id }, { msg: 'Regel toevoegen in INKY...' });
    if (x) { toast(x.message, 'g'); setActies((o) => ({ ...o, [item.id]: o[item.id].map((y) => (y.id === a.id ? { ...y, exists: true } : y)) })); }
  };
  const isOpen = r.status !== 'closed';
  return (
    <div style={{ padding: '4px 0' }}>
      {canAct && isOpen && <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Hele melding afhandelen als:</span>
        <Btn s v="dl" icon={ShieldAlert} onClick={() => oordeel('phish')}>Phishing</Btn><Btn s icon={Ban} onClick={() => oordeel('spam')}>Spam</Btn>
        <Btn s icon={CheckCircle2} onClick={() => oordeel('safe')}>Veilig</Btn></div>}
      {r.details && <div className="hint" style={{ marginTop: 0 }}>{r.details}</div>}
      {r.summary && <div className="hint" style={{ marginTop: 0 }}>Uitkomst: {r.summary}</div>}
      {r.items.map((it) => (
        <div key={it.id} className="card" style={{ margin: '6px 0', boxShadow: 'none', padding: 10 }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}><Mail size={14} /><b>{it.sender || 'onbekende afzender'}</b>
            <small className="hint" style={{ margin: 0 }}>{it.messageId}</small><Chip k={it.status === 'open' ? 'o' : 'g'}>{it.status === 'open' ? 'open' : 'afgehandeld'}</Chip>
            {canAct && it.status === 'open' && r.items.length > 1 && <><Btn s onClick={() => oordeel('phish', it)}>Phishing</Btn><Btn s onClick={() => oordeel('spam', it)}>Spam</Btn><Btn s onClick={() => oordeel('safe', it)}>Veilig</Btn></>}
            {canAct && <Btn s icon={ListChecks} onClick={() => voorstellen(it)}>Blokkeren / toestaan...</Btn>}</div>
          {it.reports.map((rp) => (
            <div key={rp.id} style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13, marginTop: 6, flexWrap: 'wrap' }}>
              <Flag size={13} /><span><b>{rp.by || 'Gebruiker'}</b> meldde als <Chip k={(LABEL[rp.label] || ['', 'mu'])[1]}>{(LABEL[rp.label] || [rp.label])[0]}</Chip>{rp.at && <small className="hint"> · {dtm(rp.at)}</small>}</span>
              {rp.comment && <i>"{rp.comment}"</i>}
              <Chip k={rp.status === 'confirmed' ? 'g' : rp.status === 'rejected' ? 'mu' : 'o'}>{{ confirmed: 'bevestigd', rejected: 'afgewezen', open: 'open' }[rp.status] || rp.status}</Chip>
              {canAct && rp.status === 'open' && <><Btn s icon={ThumbsUp} onClick={() => review(it, rp, 'confirmed')}>Bevestigen</Btn><Btn s icon={ThumbsDown} onClick={() => review(it, rp, 'rejected')}>Afwijzen</Btn></>}
            </div>))}
          {acties[it.id] && (
            <div style={{ marginTop: 8 }}>
              {!acties[it.id].length && <div className="hint">INKY stelt geen regels voor bij dit bericht.</div>}
              {acties[it.id].map((a) => (
                <div key={a.id} style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 4 }}>
                  {a.list === 'allow' ? <ShieldCheck size={14} color="var(--gr)" /> : <Ban size={14} color="var(--rd)" />}<span style={{ fontSize: 13 }}>{a.text}</span>
                  {a.exists ? <Chip k="mu">bestaat al</Chip> : <Btn s v={a.list === 'block' ? 'dl' : ''} onClick={() => toepassen(it, a)}>{a.list === 'allow' ? 'Toestaan' : 'Blokkeren'}</Btn>}
                </div>))}
            </div>)}
        </div>))}
    </div>);
}

// ---------------------------------------------------------------- observaties (berichten zoeken)
function Berichten({ periode, klant, teams, begin = null }) {
  const [f, setF] = useState({ threat_level: '', delivery_target: '', sender: '', recipient: '', from_domain: '', reported: '', ...(begin || {}) });
  const [zoek, setZoek] = useState(f);
  const [d, setD] = useState(null);
  const [meer, setMeer] = useState(false);
  const lang = (new Date(periode.until) - new Date(periode.since)) / 86400000 > 89;
  const laad = async (cursor = null) => {
    if (cursor) setMeer(true); else setD(null);
    try {
      const x = await api('ik.berichten', { ...periode, teamId: klant || null, ...zoek, reported: zoek.reported === '' ? null : zoek.reported === 'ja', cursor }, { quiet: true });
      setD((o) => (cursor && o ? { ...x, messages: [...o.messages, ...x.messages] } : x));
    } catch (e) { toast(e.message, 'e'); setD((o) => o || { messages: [] }); }
    setMeer(false);
  };
  useEffect(() => { laad(); }, [periode.since, periode.until, klant, zoek]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.messages || []).map((m, i) => ({ ...m, k: `${m.messageId}|${m.mailbox}|${i}`, lvl: { neutral: 0, caution: 1, danger: 2 }[m.threat] ?? 0, rec: m.to.join(', ') || m.mailbox })), [d]);
  const [sorted, Th] = useSort(rijen, 'received');
  const z = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const enter = (e) => { if (e.key === 'Enter') setZoek(f); };
  return (
    <Card title={`Observaties${d ? ` (${rijen.length}${d.next ? '+' : ''})` : ''}`} icon={Inbox}>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <select value={f.threat_level} onChange={(e) => { const n = { ...f, threat_level: e.target.value }; setF(n); setZoek(n); }} style={{ width: 'auto' }}>
          <option value="">Alle beoordelingen</option><option value="danger">Gevaarlijk</option><option value="caution">Verdacht</option><option value="neutral">Veilig</option></select>
        <select value={f.delivery_target} onChange={(e) => { const n = { ...f, delivery_target: e.target.value }; setF(n); setZoek(n); }} style={{ width: 'auto' }}>
          <option value="">Overal bezorgd</option>{Object.entries(BEZORGD).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select value={f.reported} onChange={(e) => { const n = { ...f, reported: e.target.value }; setF(n); setZoek(n); }} style={{ width: 'auto' }}>
          <option value="">Gemeld of niet</option><option value="ja">Gemeld door gebruiker</option><option value="nee">Niet gemeld</option></select>
        <input value={f.sender} onChange={z('sender')} onKeyDown={enter} placeholder="Afzender (exact e-mailadres)" style={{ width: 210 }} />
        <input value={f.from_domain} onChange={z('from_domain')} onKeyDown={enter} placeholder="Afzenderdomein" style={{ width: 150 }} />
        <input value={f.recipient} onChange={z('recipient')} onKeyDown={enter} placeholder="Ontvanger (exact)" style={{ width: 190 }} />
        <Btn s v="p" icon={Search} onClick={() => setZoek(f)}>Zoeken</Btn>
        {d && <Btn s onClick={() => csv(`inky-observaties-${periode.since}-${periode.until}.csv`, [['Ontvangen', 'Klant', 'Afzender', 'Ontvanger', 'Onderwerp', 'Beoordeling', 'Categorie', 'Redenen', 'Bezorgd in', 'Bijlagen', 'Links'],
          ...sorted.map((m) => [dtm(m.received), m.team, m.from, m.rec, m.subject, DREIG[m.threat]?.[0], CAT[m.category] || m.category, m.reasons.map((r) => r.label).join('; '), BEZORGD[m.delivery] || m.delivery, m.attachments ? 'ja' : '', m.links])])}>CSV</Btn>}
      </div>
      {lang && <Msg kind="info">INKY zoekt berichten over maximaal 90 dagen: de laatste 90 dagen van de gekozen periode worden getoond.</Msg>}
      <div className="hint" style={{ marginTop: 0 }}>Zoeken op onderwerp kan niet via INKY; filter op afzender, domein of ontvanger (exact) en sorteer per kolom. Klik een bericht voor details en acties.</div>
      {!d ? <Loading text="Berichten zoeken in INKY..." /> : <>
        <table className="vastkop">
          <thead><tr><Th k="received">Ontvangen</Th>{!klant && <Th k="team">Klant</Th>}<Th k="from">Afzender</Th><Th k="rec">Ontvanger</Th><Th k="subject">Onderwerp</Th>
            <Th k="lvl">Beoordeling</Th><Th k="delivery">Bezorgd in</Th></tr></thead>
          <tbody>{sorted.map((m) => (
            <tr key={m.k} className="tegelklik" onClick={() => berichtDetail(m, teams)}>
              <td><small>{dtm(m.received)}</small></td>
              {!klant && <td><small>{m.team}</small></td>}
              <td><b style={{ fontSize: 13 }}>{m.fromName || m.from}</b>{m.fromName && <><br /><small className="hint">{m.from}</small></>}</td>
              <td><small>{m.rec}</small></td>
              <td>{m.subject || <span className="hint">(geen onderwerp)</span>} {m.attachments && <Paperclip size={12} />}{m.reports?.open > 0 && <Chip k="o">gemeld</Chip>}
                {m.reasons.length > 0 && <><br /><small className="hint">{m.reasons.map((r) => r.label).join(', ')}</small></>}</td>
              <td><Chip k={(DREIG[m.threat] || ['', 'mu'])[1]}>{(DREIG[m.threat] || [m.threat])[0]}</Chip>{m.category && m.category !== 'neutral' && <><br /><small className="hint">{CAT[m.category] || m.category}</small></>}</td>
              <td><small>{BEZORGD[m.delivery] || m.delivery}</small></td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && <Msg kind="ok">Geen berichten gevonden met deze filters.</Msg>}
        {d.next && <div className="btns" style={{ marginTop: 8 }}><Btn s disabled={meer} onClick={() => laad(d.next)}>{meer ? 'Laden...' : 'Meer laden'}</Btn></div>}
      </>}
    </Card>);
}

function berichtDetail(m, teams) {
  return openModal((close) => <BerichtDetail m={m} teams={teams} close={close} />, { wide: true });
}

function BerichtDetail({ m, close }) {
  const [x, setX] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { api('ik.bericht', { teamId: m.teamId, messageId: m.messageId, received: m.received, mailbox: m.mailbox }, { quiet: true }).then((r) => setX(r.message)).catch((e) => setFout(e.message)); }, [m]);
  const det = x?.detail;
  const regel = async (list, field, value) => {
    if (list === 'allow') return nieuweRegel({ list: 'allow', teamId: m.teamId, team: m.team, value, field, reasons: m.reasons });
    if (!await ask(`${value} blokkeren voor ${m.team}?\n\nNieuwe mail van ${field === 'from_domain' ? 'dit domein' : 'deze afzender'} wordt dan door INKY tegengehouden.`, 'Blokkeren', true)) return null;
    const r = await act('ik.lijst.nieuw', { list: 'block', teamId: m.teamId, field, value, type: 'blocked_sender' }, { msg: 'Blokkeren in INKY...' });
    if (r) toast(`${value} geblokkeerd voor ${m.team}.`, 'g');
    return r;
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Mail size={18} />{m.subject || '(geen onderwerp)'}</h3>
      <div className="btns" style={{ margin: '0 0 8px' }}><Chip k={(DREIG[m.threat] || ['', 'mu'])[1]}>{(DREIG[m.threat] || [m.threat])[0]}</Chip>{m.category && <Chip k="mu">{CAT[m.category] || m.category}</Chip>}
        <Chip k="mu">{BEZORGD[m.delivery] || m.delivery}</Chip>{m.reasons.map((r) => <Chip key={r.code} k="o">{r.label}</Chip>)}</div>
      <table><tbody>
        <tr><td className="hint">Klant</td><td>{m.team}</td></tr>
        <tr><td className="hint">Van</td><td><b>{m.fromName}</b> &lt;{m.from}&gt;</td></tr>
        <tr><td className="hint">Aan</td><td>{m.to.join(', ') || m.mailbox}</td></tr>
        <tr><td className="hint">Ontvangen</td><td>{dtm(m.received)}</td></tr>
        {det && <>
          {det.replyTo?.length > 0 && <tr><td className="hint">Antwoord naar</td><td style={{ color: det.replyTo.some((r) => r !== m.from) ? 'var(--rd)' : undefined }}>{det.replyTo.join(', ')}</td></tr>}
          {det.cc?.length > 0 && <tr><td className="hint">CC</td><td>{det.cc.join(', ')}</td></tr>}
          <tr><td className="hint">Verzonden vanaf</td><td>{det.ip}{det.country ? ` (${det.country})` : ''}{det.helo ? ` · ${det.helo}` : ''}</td></tr>
          {det.envelopeFrom && det.envelopeFrom !== m.from && <tr><td className="hint">Envelope-from</td><td>{det.envelopeFrom}</td></tr>}
          {det.known === false && <tr><td className="hint">Afzender</td><td>Nog niet eerder gezien bij deze klant</td></tr>}
          {Object.keys(det.signals || {}).length > 0 && <tr><td className="hint">Controles</td><td>{Object.entries(det.signals).map(([k, v]) => <Chip key={k} k={/pass/i.test(String(v)) ? 'g' : /fail|none/i.test(String(v)) ? 'r' : 'mu'}>{k.toUpperCase()}: {typeof v === 'object' ? JSON.stringify(v) : String(v)}</Chip>)}</td></tr>}
        </>}
      </tbody></table>
      {fout && <Msg kind="warn">{fout}</Msg>}
      {!x && !fout && <Loading text="Details ophalen..." />}
      {det && det.links.length > 0 && <><label className="f">Links ({det.links.length})</label>
        <div style={{ maxHeight: 140, overflow: 'auto', fontSize: 12.5, fontFamily: 'Consolas, monospace' }}>{det.links.map((l, i) => <div key={i} style={{ wordBreak: 'break-all' }}>{l.url}</div>)}</div></>}
      {det && det.attachments.length > 0 && <><label className="f">Bijlagen</label>
        {det.attachments.map((a, i) => <div key={i} style={{ fontSize: 13 }}><Paperclip size={12} /> <b>{a.name}</b> <small className="hint">{a.type} · {Math.round((a.size || 0) / 1024)} kB · SHA-256 {String(a.sha256 || '').slice(0, 16)}...</small></div>)}</>}
      <div className="hint">De inhoud van het bericht en het verwijderen of vrijgeven uit quarantaine kan niet via de INKY API; dat doe je in de INKY-console (Remediation). Hieronder de acties die wel kunnen.</div>
      <div className="foot" style={{ flexWrap: 'wrap', gap: 6 }}>
        <Btn s v="dl" icon={Ban} onClick={() => regel('block', 'from_email', m.from)}>Afzender blokkeren</Btn>
        {m.fromDomain && <Btn s v="dl" icon={Ban} onClick={() => regel('block', 'from_domain', m.fromDomain)}>Domein {m.fromDomain} blokkeren</Btn>}
        <Btn s icon={ShieldCheck} onClick={() => regel('allow', 'sender', m.from)}>Afzender toestaan...</Btn>
        <button className="btn p" onClick={() => close()}>Sluiten</button>
      </div>
    </>);
}

// Nieuwe regel (allow of block) met keuze van de soort detectie
function nieuweRegel(start) {
  return openModal((close) => <NieuweRegel start={start} close={close} />);
}

function NieuweRegel({ start, close, teams }) {
  const [soorten, setSoorten] = useState(null);
  const [v, setV] = useState({ list: start.list || 'block', teamId: start.teamId || '', value: start.value || '', type: '', authenticated: true, user: '' });
  useEffect(() => { api('ik.soorten', {}, { quiet: true }).then((r) => setSoorten(r.types)).catch(() => setSoorten([])); }, []);
  const opties = (soorten || []).filter((s) => !s.lists.length || s.lists.includes(v.list));
  useEffect(() => {
    if (!soorten || v.type) return;
    const reden = (start.reasons || []).map((r) => r.code).find((c) => opties.some((o) => o.code === c));
    setV((o) => ({ ...o, type: reden || (o.list === 'block' ? 'blocked_sender' : opties[0]?.code || '') }));
  }, [soorten, v.list]); // eslint-disable-line react-hooks/exhaustive-deps
  const opslaan = async () => {
    if (!v.teamId) return toast('Kies de klant.', 'e');
    const r = await act('ik.lijst.nieuw', { ...v, user: v.user || null }, { msg: v.list === 'allow' ? 'Toestaan in INKY...' : 'Blokkeren in INKY...' });
    if (r) { toast(`${v.value} ${v.list === 'allow' ? 'toegestaan' : 'geblokkeerd'}.`, 'g'); close(true); }
  };
  return (
    <>
      <h3>{v.list === 'allow' ? 'Afzender of domein toestaan' : 'Afzender, domein of IP blokkeren'}{start.team ? ` (${start.team})` : ''}</h3>
      <div className="row">
        <div><label className="f">Lijst</label><select value={v.list} onChange={(e) => setV({ ...v, list: e.target.value, type: '' })}><option value="block">Block-lijst (tegenhouden)</option><option value="allow">Allow-lijst (uitzondering)</option></select></div>
        {teams && <div><label className="f">Klant</label><select value={v.teamId} onChange={(e) => setV({ ...v, teamId: e.target.value })}><option value="">Kies...</option>{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div>}
      </div>
      <label className="f">{v.list === 'allow' ? 'E-mailadres of domein' : 'E-mailadres, domein of IP-adres'}</label>
      <input value={v.value} onChange={(e) => setV({ ...v, value: e.target.value })} placeholder="bijv. info@leverancier.nl of leverancier.nl" />
      <label className="f">Soort {v.list === 'allow' ? '(waarvoor geldt de uitzondering)' : ''}</label>
      {soorten == null ? <Loading text="Soorten ophalen..." /> : (
        <select value={v.type} onChange={(e) => setV({ ...v, type: e.target.value })}>
          {opties.map((o) => <option key={o.code} value={o.code}>{o.label}{o.code === '*' ? ' (alles toestaan)' : ''}</option>)}</select>)}
      {opties.find((o) => o.code === v.type)?.description && <div className="hint">{opties.find((o) => o.code === v.type).description}</div>}
      {v.list === 'allow' && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={v.authenticated} onChange={(e) => setV({ ...v, authenticated: e.target.checked })} /> Alleen als de afzender echt is (SPF/DKIM/DMARC klopt), aanbevolen</label>}
      <label className="f">Alleen voor één medewerker (optioneel)</label>
      <input value={v.user} onChange={(e) => setV({ ...v, user: e.target.value })} placeholder="leeg = voor de hele klant" />
      {v.list === 'allow' && v.type === '*' && <Msg kind="warn">Alles toestaan zet alle controles van INKY uit voor deze afzender. Alleen gebruiken als het echt niet anders kan.</Msg>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className={`btn ${v.list === 'block' ? 'dl' : 'p'}`} disabled={!v.value.trim() || !v.type} onClick={opslaan}>{v.list === 'allow' ? 'Toestaan' : 'Blokkeren'}</button></div>
    </>);
}

// ---------------------------------------------------------------- allow/block-lijsten
function Lijsten({ klant, teams }) {
  const [lijst, setLijst] = useState('block');
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const laad = async (fresh) => {
    setD(null);
    try { setD(await api('ik.lijst', { list: lijst, teamId: klant || null, fresh: !!fresh }, { quiet: true })); } catch (e) { toast(e.message, 'e'); setD({ entries: [] }); }
  };
  useEffect(() => { laad(false); }, [lijst, klant]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.entries || []).filter((x) => !q || `${x.what} ${x.team} ${x.typeLabel} ${x.user}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const [sorted, Th] = useSort(rijen, 'updated');
  const wijzig = async (x, w) => {
    if (w.delete && !await ask(`Regel '${x.what}' verwijderen van de ${lijst}-lijst van ${x.team}?`, 'Verwijderen', true)) return;
    if (await act('ik.lijst.wijzig', { list: lijst, teamId: x.teamId, id: x.id, what: x.what, ...w }, { msg: 'INKY bijwerken...' })) laad(true);
  };
  const nieuw = async () => {
    const r = await openModal((close) => <NieuweRegel start={{ list: lijst, teamId: klant }} teams={teams} close={close} />);
    if (r) laad(true);
  };
  return (
    <Card title={`${lijst === 'block' ? 'Block-lijst' : 'Allow-lijst'} (${rijen.length})`} icon={ListChecks} right={<div className="btns" style={{ margin: 0, alignItems: 'center' }}>
      <Tabs value={lijst} onChange={setLijst} tabs={[['block', 'Geblokkeerd', Ban], ['allow', 'Toegestaan', ShieldCheck]]} />
      <SearchBox value={q} onChange={setQ} placeholder="Zoek adres, domein..." />
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
      {d?.canEdit && <Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe regel</Btn>}</div>}>
      {!d ? <Loading text="Lijst ophalen bij INKY..." /> : <>
        <table className="vastkop">
          <thead><tr>{!klant && <Th k="team">Klant</Th>}<Th k="what">Afzender / domein / IP</Th><Th k="typeLabel">Soort</Th><Th k="user">Voor</Th><Th k="updated">Gewijzigd</Th><th>Aan</th><th /></tr></thead>
          <tbody>{sorted.map((x) => (
            <tr key={`${x.teamId}${x.id}`} style={!x.enabled ? { opacity: 0.55 } : undefined}>
              {!klant && <td><small>{x.team}</small></td>}
              <td><b style={{ fontSize: 13 }}>{x.what}</b>{x.inherited && <Chip k="mu">overgenomen</Chip>}{x.criteria.if_authenticated && <Chip k="g">alleen echt</Chip>}</td>
              <td><small>{x.typeLabel}</small></td>
              <td><small>{x.user || 'hele klant'}</small></td>
              <td><small>{dtm(x.updated)}{x.by ? ` · ${x.by}` : ''}</small></td>
              <td><input type="checkbox" checked={x.enabled} disabled={x.inherited} onChange={(e) => wijzig(x, { enabled: e.target.checked })} title="Regel aan/uit" /></td>
              <td>{!x.inherited && <Btn s v="dl" icon={Trash2} onClick={() => wijzig(x, { delete: true })} title="Verwijderen" />}</td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && <div className="hint">Geen regels{klant ? ' bij deze klant' : ''}.</div>}
        <div className="hint">Regels gelden per klant. 'Overgenomen' regels komen van het hoofdniveau (Justdata) en wijzig je in de INKY-console.</div>
      </>}
    </Card>);
}

// ---------------------------------------------------------------- DMARC & DNS
const POL = { reject: ['Weigeren', 'g'], quarantine: ['Quarantaine', 'g'], none: ['Alleen monitoren', 'o'], missing: ['Ontbreekt', 'r'] };
const ST = { ok: ['In orde', 'g'], warn: ['Aandacht', 'o'], err: ['Actie nodig', 'r'] };

function DnsTab({ klant, console: con }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const laad = async (fresh) => {
    setD(null);
    try { setD(await api('ik.dmarc', { teamId: klant || null, fresh: !!fresh }, { quiet: true })); } catch (e) { toast(e.message, 'e'); setD({ teams: [] }); }
  };
  useEffect(() => { laad(false); }, [klant]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.teams || []).flatMap((t) => t.domains.map((x) => ({ ...x, team: t.name, link: t.link, lvl: { err: 0, warn: 1, ok: 2 }[x.status] })))
    .filter((x) => !q || `${x.domain} ${x.team}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const [sorted, Th] = useSort(rijen, 'lvl', 1);
  return (
    <Card title={`Beschermde domeinen (${rijen.length})`} icon={Globe} right={<div className="btns" style={{ margin: 0 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek domein of klant..." />
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Opnieuw controleren</Btn>
      {d && <Btn s onClick={() => csv('inky-dmarc-dns.csv', [['Klant', 'Domein', 'Status', 'DMARC-beleid', 'DMARC-record', 'Rapportadressen (rua)', 'SPF', 'DKIM', 'MX', 'Problemen'],
        ...sorted.map((x) => [x.team, x.domain, ST[x.status][0], POL[x.policy]?.[0] || x.policy, x.dmarc, x.rua.join(' '), x.spf, x.dkim ? 'ja' : 'nee', x.mx.join(' '), x.problems.map((p) => p.text).join(' | ')])])}>CSV</Btn>}</div>}>
      <div className="hint" style={{ marginTop: 0 }}>Live uit DNS: hoe DMARC, SPF en DKIM staan voor de domeinen die INKY per klant beschermt. De DMARC-rapporten van INKY open je per klant met <b>DMARC in INKY</b>{d && !d.direct ? <> (opent nu de INKY-console; de app-beheerder kan bij Instellingen &gt; E-mailbeveiliging de directe pagina per klant instellen)</> : ''}.</div>
      {!d ? <Loading text="DNS controleren..." /> : <>
        <table className="vastkop">
          <thead><tr>{!klant && <Th k="team">Klant</Th>}<Th k="domain">Domein</Th><Th k="lvl">Status</Th><Th k="policy">DMARC</Th><th>Rapporten naar (rua)</th><Th k={(x) => (x.spf ? 1 : 0)}>SPF</Th><Th k={(x) => (x.dkim ? 1 : 0)}>DKIM</Th><th>Wat moet er gebeuren</th><th /></tr></thead>
          <tbody>{sorted.map((x) => (
            <tr key={`${x.team}${x.domain}`}>
              {!klant && <td><small>{x.team}</small></td>}
              <td><b>{x.domain}</b></td>
              <td><Chip k={ST[x.status][1]}>{ST[x.status][0]}</Chip></td>
              <td><Chip k={(POL[x.policy] || ['', 'mu'])[1]}>{(POL[x.policy] || [x.policy])[0]}</Chip>{x.pct && x.pct !== '100' && <small className="hint"> pct={x.pct}</small>}</td>
              <td><small>{x.rua.join(', ') || '-'}</small></td>
              <td>{x.spf ? <span title={x.spf}><CheckCircle2 size={15} color="var(--gr)" /></span> : <XCircle size={15} color="var(--rd)" />}</td>
              <td>{x.dkim ? <CheckCircle2 size={15} color="var(--gr)" /> : <AlertTriangle size={15} color="var(--or)" />}</td>
              <td><small>{x.problems.filter((p) => p.level !== 'info').map((p) => p.text).join(' ') || <span className="hint">-</span>}</small></td>
              <td>{x.link && <Btn s icon={ExternalLink} onClick={() => openUrl(x.link)} title={`DMARC-rapporten van ${x.team} in de INKY-console`}>DMARC in INKY</Btn>}</td>
            </tr>))}</tbody>
        </table>
        {!rijen.length && <div className="hint">Geen domeinen gevonden in INKY{klant ? ' bij deze klant' : ''}.</div>}
      </>}
    </Card>);
}

// ---------------------------------------------------------------- Instellingen > E-mailbeveiliging (INKY)
export function InkyKoppeling() {
  const [d, setD] = useState(null);
  const [regio, setRegio] = useState('eu');
  const [sleutel, setSleutel] = useState('');
  const laad = () => api('ik.status', { details: true, fresh: true }, { quiet: true }).then((x) => { setD(x); if (x.region) setRegio(x.region); }).catch(() => setD({}));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Koppeling ophalen..." />;
  const opslaan = async () => {
    const r = await act('ik.keys.set', { region: regio, key: sleutel }, { msg: 'Verbinding met INKY testen...' });
    if (r) { setSleutel(''); toast(r.missing?.length ? `Gekoppeld. Deze sleutel mist rechten voor: ${r.missing.join(', ')}.` : 'INKY gekoppeld.', r.missing?.length ? '' : 'g'); laad(); }
  };
  const rechten = Object.entries(d.perm || {});
  return (
    <Card title="INKY (inkomende mail)" icon={KeyRound} right={d.configured ? <Chip k="g">gekoppeld</Chip> : <Chip k="mu">niet gekoppeld</Chip>}>
      <div className="hint" style={{ marginTop: 0 }}>Maak in INKY (Settings &gt; API Keys) als Super Admin een <b>customer-issued</b> sleutel op het hoogste (organisatie)niveau met rechten <b>Custom</b>:
        messages.read, statistics.read, reported_mail.read + execute, allow_list.read/create/modify/delete en block_list.read/create/modify/delete. Rechten liggen vast bij het aanmaken.
        De sleutel wordt eerst getest en daarna gedeeld met alle Justdata-collega's (alleen jij kunt hem wijzigen).</div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.configured && !d.error && <div className="hint">Sleutel: <b>{d.key}</b> · regio {d.region?.toUpperCase()} · {d.scope === 'org' ? 'alle klanten' : 'één team'}{d.expires ? ` · verloopt ${String(d.expires).slice(0, 10)}` : ''}
        {rechten.length > 0 && <><br />Rechten: {rechten.map(([k, v]) => `${k} (${v.join(', ')})`).join(' · ')}</>}</div>}
      <div className="row">
        <div style={{ maxWidth: 160 }}><label className="f">Regio</label><select value={regio} onChange={(e) => setRegio(e.target.value)}><option value="eu">EU (app.eu.inkyphishfence.com)</option><option value="us">US</option></select></div>
        <div><label className="f">API-sleutel</label><input type="password" autoComplete="off" value={sleutel} onChange={(e) => setSleutel(e.target.value)} placeholder={d.configured ? '(ongewijzigd)' : 'inky_ext_...'} /></div>
      </div>
      {d.configured && <DmarcLinkInstellen huidig={d.dmarcUrl} onKlaar={laad} />}
      <div className="btns" style={{ marginTop: 10 }}><Btn v={d.configured ? '' : 'p'} disabled={!sleutel.trim()} onClick={opslaan}>{d.configured ? 'Vervangen' : 'Testen en koppelen'}</Btn>
        {d.configured && <Btn v="dl" onClick={async () => { if (await ask('INKY-koppeling verwijderen voor iedereen?', 'Verwijderen', true)) { await act('ik.keys.delete', {}); laad(); } }}>Verwijderen</Btn>}</div>
    </Card>);
}

function DmarcLinkInstellen({ huidig, onKlaar }) {
  const [url, setUrl] = useState('');
  const opslaan = async (leeg) => {
    const r = await act('ik.dmarc.link', { url: leeg ? '' : url.trim() }, { msg: 'Opslaan...' });
    if (r) { toast(leeg ? 'Directe DMARC-link weggehaald.' : 'Ingesteld: elke klant opent nu direct op zijn eigen DMARC-pagina in INKY.', 'g'); setUrl(''); onKlaar(); }
  };
  return (
    <div style={{ marginTop: 10 }}>
      <label className="f">Directe link naar de DMARC-pagina per klant</label>
      <div className="hint" style={{ marginTop: 0 }}>Open in de INKY-console de DMARC-pagina van één willekeurige klant, kopieer het adres uit de adresbalk en plak het hier. De app herkent het team-ID en maakt er een link voor elke klant van.
        {huidig ? <><br />Nu: <code style={{ fontSize: 11.5 }}>{huidig}</code></> : ''}</div>
      <div className="btns" style={{ margin: 0 }}><input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://app.eu.inkyphishfence.com/..." style={{ flex: 1 }} />
        <Btn s v="p" disabled={!url.trim()} onClick={() => opslaan(false)}>Instellen</Btn>{huidig && <Btn s onClick={() => opslaan(true)}>Weghalen</Btn>}</div>
    </div>);
}

