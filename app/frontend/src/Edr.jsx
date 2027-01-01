// Bewaking > Datto EDR: meldingen (alerts) bekijken en afhandelen, en respons-acties op apparaten (isoleren, isolatie opheffen,
// en de andere respons-extensies van de eigen EDR-omgeving). Iedereen bij Justdata (L1 en L2) ziet alles en mag alles.
// Koppeling met Datto RMM op computernaam: vanuit een melding naar het apparaat (meekijken, componenten, bedrijf) en vanuit
// Datto RMM naar de meldingen hier (EdrBlok, naarEdr in koppelingen.js).
import { useEffect, useRef, useState } from 'react';
import { Archive, BarChart3, Bot, Building2, CheckCircle2, ChevronDown, ChevronRight, Clock, ExternalLink, FileSearch, History, Info, Laptop, ListChecks, Lock, MessageSquare, MonitorPlay, MonitorSmartphone, Power, RefreshCw, RotateCcw, ShieldAlert, ShieldCheck, ShieldOff, Ticket, Trash2, Unlock, UserCheck, XCircle, Zap, SearchX, PartyPopper, Inbox } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Check, Chip, Loading, SearchBox, SubNav, Vernieuw, Leeg } from './ui.jsx';
import { Hero } from './Rijk.jsx';
import { doorgeven, naast, openBedrijf, openTicket, startTab } from './store.jsx';
import { naarDatto, naarEdr } from './koppelingen.js';
import { ExclusieMaken, LicChips, LicKnoppen, Policies } from './EdrBeleid.jsx';
import Analyse from './Analyse.jsx';
import EdrOpruimen from './EdrOpruimen.jsx';
import { Duiding, GroepAi, NaarL2, useDuiding } from './EdrDuiding.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const KLEUR = { critical: 'r', high: 'o', medium: 'b', low: 'mu', info: 'mu', suppressed: 'mu' };
const ERNST = [['critical', 'Kritiek'], ['high', 'Hoog'], ['medium', 'Middel'], ['low', 'Laag']];
// keuzelijst ernst, zoals in Datto EDR (Severe = Kritiek in de app); meerdere tegelijk
const ERNST_KEUZE = [['low', 'Laag', 'Low'], ['critical', 'Kritiek', 'Severe'], ['medium', 'Middel', 'Medium'], ['suppressed', 'Onderdrukt', 'Suppressed'], ['high', 'Hoog', 'High'], ['info', 'Info', 'Informational']];
const ISOLEER = 'Host Isolation';
const HERSTEL = 'Host Isolation Restore';
// eigen acties die de app in EDR zet (h_edrq.py): EDR heeft zelf geen actie om een bestand in quarantaine te zetten
const Q_IN = 'Justdata Quarantine File';
const Q_UIT = 'Justdata Unquarantine File';
const EIGEN_KNOP = [ISOLEER, HERSTEL, Q_IN, Q_UIT];   // hebben een eigen knop, dus niet bij 'Andere respons-actie'
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });
export { naarEdr };
const VOLG = { critical: 0, high: 1, medium: 2, low: 3, info: 4, suppressed: 5 };

// Ernst kiezen: meerdere tegelijk aanvinken, pas toepassen met Bevestigen (zoals in Datto EDR)
// kort in de lijst wat de app ervan vindt; 'gevaarlijk', 'verdacht' en de AI-programma's hebben een eigen label
const LIJST_OORDEEL = { vals: 'waarschijnlijk vals alarm', beheer: 'ons eigen beheer', test: 'testbestand', ongewenst: 'ongewenst programma', onbekend: 'nog niet te zeggen' };
function ErnstKeuze({ value, onChange, telling }) {
  const [open, setOpen] = useState(false);
  const [kies, setKies] = useState(value);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const weg = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', weg); document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', weg); document.removeEventListener('keydown', esc); };
  }, [open]);
  const opties = ERNST_KEUZE.filter(([k]) => k !== 'info' || telling.info);
  const label = value.length ? opties.filter(([k]) => value.includes(k)).map(([, l]) => l).join(', ') : 'alle';
  return (
    <span className="edr-ernst" ref={ref}>
      <button type="button" className={'edr-ernst-knop' + (value.length ? ' on' : '')} aria-expanded={open} onClick={() => { setKies(value); setOpen(!open); }}>
        Ernst: <b>{label}</b><ChevronDown size={14} /></button>
      {value.length > 0 && <button type="button" className="edr-ernst-x" aria-label="Ernstfilter wissen" title="Wissen" onClick={() => onChange([])}><XCircle size={14} /></button>}
      {open && <div className="edr-ernst-paneel" role="dialog" aria-label="Ernst kiezen">
        <div className="edr-ernst-raster">{opties.map(([k, l, en]) => (
          <label key={k}><input type="checkbox" checked={kies.includes(k)} onChange={(e) => setKies(e.target.checked ? [...kies, k] : kies.filter((x) => x !== k))} />
            <span>{l}{en !== l && <small> {en}</small>}</span>{telling[k] > 0 && <em>{telling[k]}</em>}</label>))}</div>
        <div className="btns" style={{ justifyContent: 'space-between', marginTop: 10 }}>
          <button type="button" className="linkknop" onClick={() => setKies([])}>Alles uit</button>
          <Btn s v="p" onClick={() => { onChange(kies); setOpen(false); }}>Bevestigen</Btn></div>
      </div>}
    </span>);
}
// Datto EDR noemt veel meldingen alleen 'security' of 'alert': dan is de omschrijving de echte titel
const GENERIEK = /^(security|alert|melding|detection|threat|suspicious|unknown|-)?$/i;
// een gedragsregel heet bij Datto naar het programma ('powershell.exe'): de naam van de regel zegt waar het om gaat
export const titelVan = (a) => (a.rule ? a.rule : GENERIEK.test(String(a.name || '').trim()) && a.description ? String(a.description).split(/\r?\n|\. /)[0].slice(0, 140) : a.name || 'Melding');
const tijdVan = (a) => { const t = Date.parse(a.createdRaw || ''); if (!isNaN(t)) return t; const n = Number(a.createdRaw); return n ? (n < 1e12 ? n * 1000 : n) : 0; };
// hoe lang geleden, in gewone taal (de lijst wordt elke minuut opnieuw getekend, dus dit loopt vanzelf mee)
const geleden = (t) => { if (!t) return ''; const m = Math.round((Date.now() - t) / 60000); if (m < 1) return 'net binnen'; if (m < 60) return `${m} min geleden`;
  const u = Math.floor(m / 60); if (u < 24) return `${u} uur geleden`; const dg = Math.floor(u / 24); return dg === 1 ? 'gisteren' : `${dg} dagen geleden`; };
const nlKort = (t) => new Date(t).toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).replace(',', '');
const Tijd = ({ a }) => { const t = tijdVan(a); if (!a.created && !t) return null;
  const anders = a.event && a.event !== a.created;
  return <span className={'edr-tijd' + (t && Date.now() - t < 3600000 ? ' vers' : '')} title={`Melding gemaakt door Datto EDR: ${a.created}${anders ? `\nGebeurd op de computer: ${a.event}` : ''}`}>
    <Clock size={11} /> {a.created}{t ? ` · ${geleden(t)}` : ''}{anders ? ` · gebeurd ${a.event}` : ''}</span>; };
const PERIODE = [['', 'Hele periode'], ['1', 'Laatste 24 uur'], ['3', 'Laatste 3 dagen'], ['7', 'Laatste 7 dagen'], ['14', 'Laatste 14 dagen']];
const SORTEER = [['nieuw', 'Nieuwste eerst'], ['oud', 'Oudste eerst'], ['ernst', 'Ernst (kritiek eerst)'], ['score', 'Hoogste score'], ['apparaat', 'Apparaat (A-Z)'], ['klant', 'Klant (A-Z)']];

// Respons-actie starten (bevestigen, uitvoeren, status volgen); geeft true als hij gestart is
// agentId: welke computer precies, want dezelfde naam kan vaker voorkomen
export async function responsActie(hostname, extensie, args = {}, ticketId = null, alertIds = [], agentId = '') {
  const isoleren = extensie === ISOLEER;
  const tekst = isoleren
    ? `${hostname} isoleren?\n\nHet apparaat houdt alleen nog verbinding met Datto EDR; de gebruiker kan niet meer bij internet, mail of de server. Gaat in bij de volgende check-in van de agent.`
    : extensie === HERSTEL ? `Isolatie van ${hostname} opheffen? Het apparaat krijgt weer gewoon netwerktoegang.`
      : `${(SNEL.find(([re]) => re.test(extensie)) || [])[1] || `Respons-actie '${extensie}'`} op ${hostname}?\n\n${(SNEL.find(([re]) => re.test(extensie)) || [])[3] || ''}`;
  const verder = '\n\nDe actie start bij de volgende check-in van de agent. De status (wacht, bezig, klaar of mislukt) zie je live bij de melding, bij het apparaat en op het tabblad Acties en isolatie.';
  if (!await ask(tekst + verder, isoleren ? 'Isoleren' : 'Uitvoeren', isoleren || /delete|kill|terminate|reboot|restart/i.test(extensie))) return false;
  const r = await act('edr.actie', { hostname, agentId, extension: extensie, args, ticketId, alertIds }, { msg: `${extensie} op ${hostname}...` });
  if (!r) return false;
  toast(`${isoleren ? `${hostname} wordt geïsoleerd` : extensie === HERSTEL ? `Isolatie van ${hostname} wordt opgeheven` : `${extensie} gestart op ${hostname}`}. Je volgt de status bij de melding en bij Acties en isolatie.`, 'g');
  if (r.task) volgTaak(r.task, `${extensie} op ${hostname}`);
  return true;
}

// Zelf een bestand in quarantaine zetten: pad invullen (of uit de melding), starten en de uitkomst volgen
async function zetInQuarantaine(hostname, { pad = '', alertIds = [], ticketId = null, gereed = true, agentId = '' } = {}) {
  const gekozen = await openModal((close) => <InQuarantaine hostname={hostname} pad={pad} gereed={gereed} close={close} />, { wide: true });
  if (!gekozen) return false;
  const r = await act('edr.actie', { hostname, agentId, extension: Q_IN, args: { path: gekozen }, ticketId, alertIds }, { msg: `Bestand op ${hostname} in quarantaine zetten...` });
  if (!r) return false;
  toast(`Aangevraagd: ${hostname} zet het bestand in quarantaine bij de volgende check-in van de agent. De uitkomst zie je hier.`, 'g');
  if (r.task) volgTaak(r.task, `In quarantaine op ${hostname}`);
  return true;
}

// Een respons-actie op een bestand of proces (doel) kan alleen als bekend is onder welke naam het pad of proces meegaat (kan, h_edr.py)
const DOEL_ARG = { bestand: /path|file|bestand/i, proces: /process|proces|pid|path|image|name/i };
const programma = (t) => { const s = String(t || '').trim(); const m = s.match(/^"([^"]+)"/) || s.match(/^(.+?\.(?:exe|com|scr|dll))(?=\s|$)/i); return m ? m[1].trim() : s.split(' ')[0]; };
function argsVan(e, alert) {
  const v = {};
  (e.args || []).forEach((k) => {
    v[k] = /pid$/i.test(k) ? (/^\d+$/.test(alert.process || '') ? alert.process : '') : /process|proces/i.test(k) || (e.doel === 'proces' && DOEL_ARG.proces.test(k)) ? programma(alert.process) : /path|file|bestand/i.test(k) ? alert.path || '' : '';
  });
  return v;
}
const argMist = (e, args) => !!e.doel && !(e.args || []).some((k) => DOEL_ARG[e.doel].test(k) && String(args[k] || '').trim());
const kanActie = (e) => e.kan !== false;

// Ben ik de app-beheerder? (die mag de quarantaine-acties klaarzetten in EDR)
function useBeheerder() {
  const [b, setB] = useState(false);
  useEffect(() => { api('app.rol', {}, { quiet: true }).then((x) => setB(!!x?.admin)).catch(() => {}); }, []);
  return b;
}
// Een apparaat in de app aanwijzen: 'NAAM' of 'NAAM|agent-id' (twee computers kunnen dezelfde naam hebben)
const sleutelVan = (host, id) => (id ? `${host}|${id}` : host);

// D3: afronden van het ticket is een deelresultaat: de meldingen zijn wel afgehandeld, het ticket niet
const ticketFout = (x) => (x?.tickets?.failed ? ` Ticket niet afgerond: ${(x.tickets.errors || []).join('; ') || `${x.tickets.failed} ticket(s)`}. Rond het ticket zelf af.` : '');

function volgTaak(id, wat, n = 0) {
  if (n > 30) { toast(`${wat}: na 3 minuten nog geen uitkomst. De taak loopt door in Datto EDR; de uitkomst zie je bij Acties en isolatie.`, 'o'); return; }   // D15
  setTimeout(() => api('edr.taak', { id }, { quiet: true, achter: true }).then((t) => {
    if (t.done) toast(`${wat}: ${t.status || t.state}${t.message ? ` (${t.message})` : ''}`, t.state === 'mislukt' ? 'e' : t.state === 'onbekend' ? 'o' : 'g');
    else volgTaak(id, wat, n + 1);
  }).catch(() => {}), 6000);
}

export default function Edr() {
  const [weergave, setWeergave] = useState(() => (doorgeven.edrApparaat ? 'apparaten' : startTab('edr', 'meldingen')));
  const [apparaat, setApparaat] = useState(() => { const x = doorgeven.edrApparaat; delete doorgeven.edrApparaat; return x || null; });
  useEffect(() => {   // vanuit Datto RMM: direct het apparaat in EDR
    const z = (e) => { if (e.detail?.hostname) { setApparaat(e.detail.hostname); setWeergave('apparaten'); } };
    window.addEventListener('jd-edr', z);
    return () => window.removeEventListener('jd-edr', z);
  }, []);
  const kop = (
    <SubNav value={weergave} onChange={setWeergave} items={[['meldingen', 'Meldingen', ShieldAlert], ['acties', 'Acties en isolatie', History], ['analyse', 'Analyse', BarChart3],
      ['apparaten', 'Per klant en apparaat', Laptop], ['opruimen', 'Opruimen', Trash2], ['policies', 'Policies en exclusions', ShieldCheck], ['uitleg', 'Hoe werkt het?', Info]]} />);
  if (weergave === 'opruimen') return <EdrOpruimen kop={kop} openApparaat={(h) => { setApparaat(h); setWeergave('apparaten'); }} />;
  if (weergave === 'policies') return <Policies kop={kop} />;
  if (weergave === 'uitleg') return <EdrUitleg kop={kop} />;
  if (weergave === 'acties') return <Acties kop={kop} openApparaat={(h) => { setApparaat(h); setWeergave('apparaten'); }} naarMelding={(id) => { doorgeven.edrMelding = id; setWeergave('meldingen'); }} />;
  if (weergave === 'analyse') return <EdrAnalyse kop={kop} naarMelding={(id) => { doorgeven.edrMelding = id; setWeergave('meldingen'); }} />;
  return weergave === 'apparaten'
    ? <Apparaten kop={kop} gekozen={apparaat} setGekozen={setApparaat} naarMelding={(id) => { doorgeven.edrMelding = id; setWeergave('meldingen'); }} />
    : <Meldingen kop={kop} openApparaat={(h) => { setApparaat(h); setWeergave('apparaten'); }} />;
}

const hostKey = (h) => String(h || '').trim().toLowerCase().split('.')[0];
// dossiertijden staan als 2026-12-12 17:53 (sorteerbaar); tonen als 12-12-2026 17:53, net als de meldingen
const nlTijd = (t) => { const m = String(t || '').match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/); return m ? `${m[3]}-${m[2]}-${m[1]} ${m[4]}` : String(t || ''); };
const UIT_KLEUR = { g: 'g', o: 'o', r: 'r', b: 'b', mu: 'mu' };
export function Uitkomst({ u, klein }) {
  if (!u) return null;
  return <span className={'edr-uitkomst ' + (UIT_KLEUR[u.kleur] || 'mu')} title={u.bron === 'Justdata beheer' ? 'Gedaan door Justdata via de app' : u.code ? 'Wat Datto zelf al heeft gedaan' : 'Datto heeft (nog) niets met het bestand of proces gedaan'} style={klein ? { fontSize: 11 } : null}>{u.label}</span>;
}
function DossierChip({ x }) {
  if (!x) return null;
  if (x.status === 'bezig') return <Chip k="b" title="Wie hiermee bezig is">opgepakt{x.by ? ` door ${x.by.split(' ')[0]}` : ''}</Chip>;
  return x.notes ? <Chip k="mu" title={x.last}>{x.notes} notitie(s)</Chip> : null;
}
function samenvatting(lijst) {
  const tel = {};
  lijst.forEach((a) => { const l = a.uitkomst?.code ? a.uitkomst.label : 'nog niets gedaan'; tel[l] = (tel[l] || 0) + 1; });
  return Object.entries(tel).sort((x, y) => y[1] - x[1]);
}

function Meldingen({ kop, openApparaat }) {
  const [d, setD] = useState(null);
  const [bulkOpties, setBulkOpties] = useState(null);   // D15: alleen de bulkacties die deze Datto EDR-omgeving kan
  useEffect(() => { api('edr.bulk.opties', {}, { quiet: true }).then((r) => setBulkOpties(r.actions || {})).catch((e) => setBulkOpties({ fout: e.message })); }, []);
  const beheer = useBeheerder();
  const kan = (k) => !!(bulkOpties?.[k]?.extension || bulkOpties?.[k]?.quarantine || (bulkOpties?.[k]?.setup && beheer));
  const [archief, setArchief] = useState(false);
  const [wissel, setWissel] = useState(false);   // v2.157.1: open/afgehandeld wisselen: oude lijst gedimd
  const [ernst, setErnst] = useState([]);   // meerdere tegelijk (leeg = alle)
  const [org, setOrg] = useState('');
  const [f, setF] = useState({ periode: '', soort: '', vlag: '', gebruiker: '', apparaat: '', rmm: '', iso: '', uitkomst: '', stand: '', sorteer: 'nieuw' });
  const zetF = (k, w) => setF((o) => ({ ...o, [k]: w }));
  const [q, setQ] = useState(() => { const x = doorgeven.edrZoek; delete doorgeven.edrZoek; return x || ''; });
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(() => { const x = doorgeven.edrMelding; delete doorgeven.edrMelding; return x || null; });
  const [openHost, setOpenHost] = useState(null);
  const [groeperen, setGroeperen] = useState(true);
  const [dicht, setDicht] = useState(() => new Set());
  const tm = useRef(null);
  const laad = (fresh) => {
    clearTimeout(tm.current);
    return api('edr.alerts', { archived: archief, fresh: !!fresh }, { quiet: true, achter: !fresh })
      .then((x) => setD(x)).catch((e) => setD((o) => o || { error: e.message, alerts: [] }))
      .finally(() => { tm.current = setTimeout(() => { if (!document.hidden) laad(false); }, 60000); });   // live: elke minuut
  };
  useEffect(() => { setSel([]); setWissel(true); laad(false).finally(() => setWissel(false)); return () => clearTimeout(tm.current); }, [archief]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Meldingen ophalen uit Datto EDR..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><h2>Datto EDR</h2><Msg kind="info">Datto EDR is nog niet gekoppeld. De app-beheerder doet dit onder Instellingen &gt; Datto EDR (adres van de omgeving + API-token).</Msg></div>;
  const c = d.counts || {};
  const alle = d.alerts || [];
  const loopt = d.running || {};
  const waarden = (fn) => [...new Set(alle.map(fn).filter(Boolean))].sort((x, y) => String(x).localeCompare(String(y), 'nl'));
  const soorten = waarden((a) => a.type); const vlaggen = waarden((a) => a.flag); const gebruikers = waarden((a) => a.user); const apparaten = waarden((a) => a.hostname);
  const uitkomsten = waarden((a) => a.uitkomst?.label);
  const grens = f.periode ? Date.now() - Number(f.periode) * 86400000 : 0;
  const nieuwste = alle.reduce((m, a) => (tijdVan(a) > (m ? tijdVan(m) : 0) ? a : m), null);
  const lijst = alle.filter((a) => (!ernst.length || ernst.includes(a.severity)) && (!org || a.org === org)
    && (!grens || tijdVan(a) >= grens) && (!f.soort || a.type === f.soort) && (!f.vlag || a.flag === f.vlag) && (!f.gebruiker || a.user === f.gebruiker)
    && (!f.apparaat || a.hostname === f.apparaat) && (!f.rmm || (f.rmm === 'ja' ? !!a.rmm : !a.rmm)) && (!f.iso || (f.iso === 'ja' ? !!a.isolated : !a.isolated))
    && (!f.uitkomst || a.uitkomst?.label === f.uitkomst) && (!f.stand || (a.dossier?.status || 'nieuw') === f.stand)
    && (!q || `${a.name} ${a.rule || ''} ${a.site || ''} ${a.oordeel?.ai || ''} ${a.threat} ${a.description} ${a.hostname} ${a.org} ${a.path} ${a.process} ${a.user} ${a.sha1} ${a.type} ${a.flag} ${a.source}`.toLowerCase().includes(q.toLowerCase())))
    .sort((x, y) => {
      const nieuw = tijdVan(y) - tijdVan(x);
      if (f.sorteer === 'oud') return -nieuw;
      if (f.sorteer === 'ernst') return (VOLG[x.severity] ?? 5) - (VOLG[y.severity] ?? 5) || nieuw;
      if (f.sorteer === 'score') return (Number(y.score) || 0) - (Number(x.score) || 0) || nieuw;
      if (f.sorteer === 'apparaat') return String(x.hostname || '').localeCompare(String(y.hostname || ''), 'nl') || nieuw;
      if (f.sorteer === 'klant') return String(x.org || '').localeCompare(String(y.org || ''), 'nl') || nieuw;
      return nieuw;
    });
  const filtersAan = Object.entries(f).filter(([k, w]) => k !== 'sorteer' && w).length + (org ? 1 : 0) + (ernst.length ? 1 : 0);
  const kiesMelding = (id) => { setOpenHost(null); setOpen(id); };
  const bulk = async (actie) => {
    if (bulkOpties?.[actie]?.setup) {   // eerst eenmalig de acties in EDR zetten
      if (!await openModal((close) => <QuarantaineInrichten close={close} />, { wide: true })) return;
      setBulkOpties((o) => ({ ...o, [actie]: { ...o[actie], setup: false, extension: Q_IN }, terugzetten: { ...o.terugzetten, quarantine: true } }));
    }
    const gekozen = alle.filter((a) => sel.includes(a.id));
    const hosts = [...new Set(gekozen.map((a) => a.hostname))];
    const t = actie === 'verwijderen' && !bulkOpties?.verwijderen?.extension
      ? { ...BULK_TEKST.verwijderen, uitleg: 'Alleen bestanden die in quarantaine staan worden daar definitief verwijderd; de andere meldingen worden overgeslagen (Datto EDR vertelt de app niet hoe het pad moet worden meegegeven). Dit kan niet ongedaan worden gemaakt.' } : BULK_TEKST[actie];
    if (!await ask(`${t.vraag(gekozen.length, hosts.length)}\n\n${t.uitleg}\n\nApparaten: ${hosts.slice(0, 6).join(', ')}${hosts.length > 6 ? ` en nog ${hosts.length - 6}` : ''}.`, t.knop, t.gevaar)) return;
    const r = await act('edr.bulk', { ids: sel, action: actie }, { msg: `${t.knop}: ${gekozen.length} melding(en)...` });
    if (!r) return;
    const reden = [...new Set((r.skipped || []).map((x) => x.why))];
    toast(`${t.knop}: ${r.ok} aangevraagd${r.skipped?.length ? `, ${r.skipped.length} overgeslagen (${reden.slice(0, 2).join('; ')})` : ''}${r.errors?.length ? `, mislukt: ${r.errors.slice(0, 2).join('; ')}` : ''}. De status volg je bij Acties en isolatie.`, r.errors?.length || !r.ok ? 'e' : 'g');
    setSel([]); laad(true);
  };
  const afhandelen = async (ids, undo = false) => {
    const gekozen = alle.filter((a) => ids.includes(a.id));
    const r = undo ? { note: '' } : await openModal((close) => <Afhandelen n={ids.length} meldingen={gekozen} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids, undo, ...r }, { msg: undo ? 'Terugzetten...' : 'Meldingen afhandelen in Datto EDR...' });
    if (x) {
      toast(`${x.ok} melding(en) ${undo ? 'weer open' : 'afgehandeld'}.${x.restored ? ` Terugzetten van ${x.restored} bestand(en) uit quarantaine aangevraagd (gebeurt bij de volgende check-in van de agent).` : ''}${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}${ticketFout(x)}`, x.errors.length ? 'e' : x.tickets?.failed ? 'o' : 'g');
      setSel([]); if (ids.includes(open)) setOpen(null); laad(true);
      if (r.exclusion && gekozen[0]) openModal((close) => <ExclusieMaken hostname={gekozen[0].hostname} agentId={gekozen[0].agentId} alert={gekozen[0]} close={close} />, { wide: true });
    }
  };
  // alles van een AI-programma op deze computer in een keer, na een keer vragen; de rest blijft staan
  const groepAi = async (g, items) => {
    const t = items.map(tijdVan).filter(Boolean);
    const van = nlKort(Math.min(...t)); const tot = nlKort(Math.max(...t));
    const periode = !t.length ? 'rond het tijdstip van de meldingen' : van === tot ? `op ${van}` : `tussen ${van} en ${tot}`;
    const r = await openModal((close) => <GroepAi host={g.host} items={items} rest={g.items.length - items.length} periode={periode} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids: items.map((a) => a.id), alleenAi: true, reason: 'geaccepteerd', note: r.note }, { msg: `${items.length} meldingen afhandelen in Datto EDR...` });
    if (x) {
      toast(`${x.ok} melding(en) afgehandeld.${x.apart ? ` ${x.apart} blijven staan: die horen er niet zeker genoeg bij.` : ''}${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'o' : 'g');
      setSel([]); setOpen(null); laad(true);
    }
  };
  const oppakken = async (ids, los = false) => { if (await act('edr.oppakken', { ids, los }, { msg: los ? 'Loslaten...' : 'Oppakken...' })) { toast(los ? 'Losgelaten.' : `${ids.length} melding(en) op jouw naam.`, 'g'); laad(true); } };
  // per apparaat groeperen (zelfde voorval geeft vaak tientallen meldingen op één computer)
  const groepen = [];
  if (groeperen) {
    const per = {};
    lijst.forEach((a) => { const hk = hostKey(a.hostname) || '?'; const k = sleutelVan(hk, a.agentId); if (!per[k]) { per[k] = { k, hk, host: a.hostname || 'onbekend apparaat', wie: sleutelVan(a.hostname || 'onbekend apparaat', a.agentId), org: a.org, items: [] }; groepen.push(per[k]); } per[k].items.push(a); });
  }
  const rij = (a) => (
    <div key={a.id} className={'sdq-rij edr-rij' + (open === a.id && !openHost ? ' gekozen' : '') + ` edr-${a.severity}`} onClick={() => kiesMelding(a.id)}>
      <input type="checkbox" checked={sel.includes(a.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel((s) => (e.target.checked ? [...s, a.id] : s.filter((x) => x !== a.id)))} />
      <div className="sdq-hoofd">
        <div className="sdq-titel"><Chip k={KLEUR[a.severity]}>{a.severityLabel}</Chip> {titelVan(a)}
          {a.oordeel?.ai && a.oordeel.code === 'ai' && <> <Chip k="b" title={a.oordeel.titel}><Bot size={11} /> {a.oordeel.ai} (AI)</Chip></>}
          {a.oordeel?.code === 'onbekend' && a.oordeel.ai && <> <Chip k="mu" title={a.oordeel.titel}><Bot size={11} /> waarschijnlijk {a.oordeel.ai}, even bekijken</Chip></>}
          {LIJST_OORDEEL[a.oordeel?.code] && !(a.oordeel.code === 'onbekend' && a.oordeel.ai) && <> <Chip k={a.oordeel.code === 'onbekend' ? 'mu' : 'g'} title={a.oordeel.titel}>{LIJST_OORDEEL[a.oordeel.code]}</Chip></>}
          {['gevaar', 'verdacht'].includes(a.oordeel?.code) && <> <Chip k={a.oordeel.code === 'gevaar' ? 'r' : 'o'} title={a.oordeel.titel}>{a.oordeel.code === 'gevaar' ? 'gevaarlijk' : a.oordeel.ai ? `${a.oordeel.ai}, toch bekijken` : 'verdacht'}</Chip></>}</div>
        <div className="sdq-meta">
          <Uitkomst u={a.uitkomst} />
          {a.threat && <span className="edr-dreiging" title={a.dreiging?.uitleg || ''}>{a.threat}</span>}
          {!groeperen && <b>{a.hostname || 'onbekend apparaat'}</b>}{!groeperen && a.org && <span>{a.org}</span>}
          <Tijd a={a} />{a.site ? <span>{a.site}</span> : a.source && a.source !== titelVan(a) ? <span>{a.source}</span> : a.rule && a.name !== a.rule ? <span>{a.name}</span> : null}
          {a.user && <span>{a.user}</span>}{a.flag && <Chip k="mu">{a.flag}</Chip>}
          {a.isolated && !groeperen && <Chip k="r"><Lock size={11} /> geïsoleerd</Chip>}
          <DossierChip x={a.dossier} />
          {archief && a.dossier?.reason && <Chip k="mu" title={a.dossier.handledBy ? `door ${a.dossier.handledBy} op ${nlTijd(a.dossier.handledAt)}` : ''}>{a.dossier.reason}{a.dossier.handledBy ? ` · ${a.dossier.handledBy.split(' ')[0]}` : ''}</Chip>}
          {!groeperen && (a.rmm ? <Chip k="g" title={`In Datto RMM: ${a.rmm.site}`}><MonitorSmartphone size={11} /> Datto RMM</Chip> : <Chip k="mu" title="Geen apparaat met deze naam in Datto RMM">niet in RMM</Chip>)}
        </div>
        {(a.path || a.process) && <div className="sdq-tekst" style={{ marginTop: 2 }}>{a.path || a.process}</div>}
      </div>
    </div>);
  return (
    <div className="klanten breed">
      <Hero icon={ShieldAlert} titel="Datto EDR" sub={`Meldingen van Datto EDR: wat is er gevonden, wat heeft Datto al gedaan en wat moet jij nog doen. Bijgewerkt ${d.at} · elke minuut live.`}
        acties={<>
          {/* v2.158: keuzeschakelaar (welke meldingen) in plaats van twee knoppen */}
          <span className="schakel" role="group" aria-label="Welke meldingen">
            <button type="button" className={!archief ? 'on' : ''} aria-pressed={!archief} onClick={() => setArchief(false)}>Open meldingen</button>
            <button type="button" className={archief ? 'on' : ''} aria-pressed={archief} onClick={() => setArchief(true)}><Archive size={14} /> Afgehandeld (30 dagen)</button>
          </span>
          <Btn icon={ExternalLink} onClick={() => openUrl(d.url)}>Datto EDR openen</Btn>
          <Vernieuw onClick={() => laad(true)} /></>}>
        {ERNST.map(([k, l]) => (
          <button key={k} type="button" className={'db-tegel' + (k === 'critical' && c[k] ? ' rood' : '') + (ernst.length === 1 && ernst[0] === k ? ' on' : '')} onClick={() => setErnst(ernst.length === 1 && ernst[0] === k ? [] : [k])}>
            <ShieldAlert size={20} /><b>{c[k] || 0}</b><span>{l}</span></button>))}
        {!archief && <button type="button" className={'db-tegel' + (c.todo ? ' rood' : '') + (f.uitkomst === 'Alleen gemeld, nog niets gedaan' ? ' on' : '')}
          onClick={() => zetF('uitkomst', f.uitkomst === 'Alleen gemeld, nog niets gedaan' ? '' : 'Alleen gemeld, nog niets gedaan')} title="Datto heeft hier zelf nog niets mee gedaan (geen quarantaine of blokkade)">
          <Zap size={20} /><b>{c.todo || 0}</b><span>Nog niets gedaan</span></button>}
        {nieuwste && <button type="button" className="db-tegel edr-laatst" onClick={() => { setOpenHost(null); setOpen(nieuwste.id); }} title={`${titelVan(nieuwste)}\n${nieuwste.hostname || ''}${nieuwste.org ? ' · ' + nieuwste.org : ''}\n${nieuwste.created}`}>
          <Clock size={20} /><b>{geleden(tijdVan(nieuwste)) || nieuwste.created}</b><span>{archief ? 'Laatst afgehandeld' : 'Laatst binnengekomen'}: {nieuwste.hostname || titelVan(nieuwste)}</span></button>}
        <div className="db-tegel" style={{ cursor: 'default' }}><Laptop size={20} /><b>{c.hosts || 0}</b><span>Apparaten met meldingen</span></div>
        <div className={'db-tegel' + (c.isolated ? ' rood' : '')} style={{ cursor: 'default' }}><Lock size={20} /><b>{c.isolated || 0}</b><span>Geïsoleerd</span></div>
        {c.running > 0 && <div className="db-tegel" style={{ cursor: 'default' }}><RefreshCw size={20} /><b>{c.running}</b><span>Acties lopen</span></div>}
      </Hero>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <div className="headrow rk-filterbalk">
        <div className="btns" style={{ alignItems: 'center' }}>
          <ErnstKeuze value={ernst} onChange={setErnst} telling={c} />
          {(d.orgs || []).length > 1 && <select value={org} onChange={(e) => setOrg(e.target.value)} style={{ width: 'auto', maxWidth: 240 }}>
            <option value="">Alle klanten (EDR-locaties)</option>{d.orgs.map((o) => <option key={o} value={o}>{o}</option>)}</select>}
          {uitkomsten.length > 1 && <select value={f.uitkomst} onChange={(e) => zetF('uitkomst', e.target.value)} style={{ width: 'auto', maxWidth: 230 }}><option value="">Wat Datto deed: alles</option>{uitkomsten.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {!archief && <select value={f.stand} onChange={(e) => zetF('stand', e.target.value)} style={{ width: 'auto' }}><option value="">Nieuw en opgepakt</option><option value="nieuw">Alleen nieuw (niemand mee bezig)</option><option value="bezig">Alleen opgepakt</option></select>}
          <select value={f.periode} onChange={(e) => zetF('periode', e.target.value)} style={{ width: 'auto' }}>{PERIODE.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {soorten.length > 1 && <select value={f.soort} onChange={(e) => zetF('soort', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle soorten</option>{soorten.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {vlaggen.length > 0 && <select value={f.vlag} onChange={(e) => zetF('vlag', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle vlaggen</option>{vlaggen.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {gebruikers.length > 1 && <select value={f.gebruiker} onChange={(e) => zetF('gebruiker', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle gebruikers</option>{gebruikers.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {apparaten.length > 1 && <select value={f.apparaat} onChange={(e) => zetF('apparaat', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle apparaten</option>{apparaten.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          <select value={f.rmm} onChange={(e) => zetF('rmm', e.target.value)} style={{ width: 'auto' }}><option value="">In en buiten Datto RMM</option><option value="ja">Alleen in Datto RMM</option><option value="nee">Niet in Datto RMM</option></select>
          <select value={f.iso} onChange={(e) => zetF('iso', e.target.value)} style={{ width: 'auto' }}><option value="">Geïsoleerd of niet</option><option value="ja">Alleen geïsoleerd</option><option value="nee">Niet geïsoleerd</option></select>
          <select value={f.sorteer} onChange={(e) => zetF('sorteer', e.target.value)} style={{ width: 'auto' }} aria-label="Sorteren">{SORTEER.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {filtersAan > 0 && <button type="button" className="linkknop" onClick={() => { setF((o) => ({ periode: '', soort: '', vlag: '', gebruiker: '', apparaat: '', rmm: '', iso: '', uitkomst: '', stand: '', sorteer: o.sorteer })); setOrg(''); setErnst([]); }}>Filters wissen ({filtersAan})</button>}
        </div>
        <div style={{ width: 320 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek melding, dreiging, computer, klant, bestand, hash..." /></div>
      </div>
      <div className="sd-twee edr-twee">
        <div className={wissel ? 'bijwerken' : undefined}>
          <div className="sdq-bulk">
            <AllesVink ids={lijst.map((a) => a.id)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
            <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', marginLeft: 8, cursor: 'pointer' }}><input type="checkbox" checked={groeperen} onChange={(e) => setGroeperen(e.target.checked)} /> Per apparaat</label>
            {sel.length > 0 && <><b>{sel.length} gekozen</b>
              {archief ? <Btn s icon={RotateCcw} onClick={() => afhandelen(sel, true)}>Weer openzetten</Btn>
                : <><Btn s v="p" icon={CheckCircle2} onClick={() => afhandelen(sel)}>Afhandelen</Btn>
                  <Btn s icon={UserCheck} onClick={() => oppakken(sel)}>Ik pak dit op</Btn>
                  {['quarantaine', 'terugzetten', 'verwijderen', 'stoppen'].some(kan) && <span className="edr-bulk-sep" />}
                  {kan('quarantaine') && <Btn s icon={Archive} onClick={() => bulk('quarantaine')} title="Bestand van elke gekozen melding in quarantaine zetten">In quarantaine</Btn>}
                  {kan('terugzetten') && <Btn s icon={RotateCcw} onClick={() => bulk('terugzetten')} title="Bestand van elke gekozen melding terugzetten uit quarantaine (vals alarm)">Terugzetten</Btn>}
                  {kan('verwijderen') && <Btn s v="d" icon={Trash2} onClick={() => bulk('verwijderen')} title="Bestand van elke gekozen melding definitief verwijderen (uit quarantaine of van het apparaat)">Bestand verwijderen</Btn>}
                  {kan('stoppen') && <Btn s icon={XCircle} onClick={() => bulk('stoppen')} title="Proces van elke gekozen melding stoppen">Proces stoppen</Btn>}
                  {bulkOpties?.fout ? <span className="hint" style={{ margin: 0 }}>Respons-acties zijn nu niet op te halen: {bulkOpties.fout}</span>
                    : bulkOpties && ['verwijderen', 'stoppen'].some((k) => !kan(k)) && <span className="hint" style={{ margin: 0 }} title={['verwijderen', 'stoppen'].filter((k) => !kan(k)).map((k) => bulkOpties[k]?.reason).filter(Boolean).join('\n')}>
                      {['verwijderen', 'stoppen'].filter((k) => !kan(k)).map((k) => BULK_TEKST[k].knop).join(' en ')}: alleen in Datto EDR zelf</span>}
                  <Btn s icon={MessageSquare} onClick={async () => { const t = await openModal((close) => <NotitieVenster n={sel.length} close={close} />); if (t && await act('edr.notitie', { ids: sel, text: t }, { msg: 'Notitie opslaan...' })) { toast('Notitie opgeslagen.', 'g'); laad(true); } }}>Notitie</Btn></>}</>}
          </div>
          <div className="sdq-lijst">
            {groeperen ? groepen.map((g) => {
              const ids = g.items.map((a) => a.id);
              const ergste = g.items.reduce((m, a) => ((VOLG[a.severity] ?? 5) < (VOLG[m] ?? 5) ? a.severity : m), 'info');
              const isOpen = !dicht.has(g.k) && (groepen.length <= 8 || ids.includes(open) || q || dicht.has('~' + g.k));
              const iso = g.items.some((a) => a.isolated);
              const r = g.items[0].rmm;
              const vanAi = archief ? [] : g.items.filter((a) => a.oordeel?.code === 'ai');
              const aiNaam = [...new Set(vanAi.map((a) => a.oordeel.ai))].join(' en ');
              const tijden = g.items.map(tijdVan).filter(Boolean);
              const laatst = tijden.length ? Math.max(...tijden) : 0; const eerst = tijden.length ? Math.min(...tijden) : 0;
              return (
                <div key={g.k} className="edr-groep">
                  <div className={'edr-groep-kop' + ` edr-${ergste}` + (openHost === g.wie ? ' gekozen' : '')} onClick={() => setDicht((s) => { const t = new Set(s); if (isOpen) { t.add(g.k); t.delete('~' + g.k); } else { t.delete(g.k); t.add('~' + g.k); } return t; })}>
                    <input type="checkbox" checked={ids.every((i) => sel.includes(i))} onClick={(e) => e.stopPropagation()} title="Alle meldingen van dit apparaat selecteren"
                      onChange={(e) => setSel((s) => (e.target.checked ? [...new Set([...s, ...ids])] : s.filter((x) => !ids.includes(x))))} />
                    {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                    <Laptop size={15} /><b className="h">{g.host}</b>{g.org && <span className="sub">{g.org}</span>}
                    <Chip k={KLEUR[ergste]}>{g.items.length} melding{g.items.length === 1 ? '' : 'en'}</Chip>
                    {laatst > 0 && <span className={'edr-tijd' + (Date.now() - laatst < 3600000 ? ' vers' : '')} title={g.items.length > 1 ? `Eerste melding: ${nlKort(eerst)}\nLaatste melding: ${nlKort(laatst)}` : ''}>
                      <Clock size={11} /> laatste {nlKort(laatst)} · {geleden(laatst)}{g.items.length > 1 && laatst - eerst >= 60000 ? ` (eerste ${nlKort(eerst)})` : ''}</span>}
                    {samenvatting(g.items).map(([l, n]) => <span key={l} className={'edr-uitkomst ' + (/nog niets/.test(l) ? 'o' : /mislukt/.test(l) ? 'r' : /Teruggezet/.test(l) ? 'b' : 'g')}>{n}× {l}</span>)}
                    {iso && <Chip k="r"><Lock size={11} /> geïsoleerd</Chip>}
                    {loopt[g.hk] > 0 && <Chip k="b"><RefreshCw size={11} /> {loopt[g.hk]} actie(s) lopen</Chip>}
                    {r ? <Chip k="g" title={`In Datto RMM: ${r.site}`}><MonitorSmartphone size={11} /> RMM</Chip> : null}
                    <span className="rechts">
                      <Btn s icon={Laptop} onClick={(e) => { e.stopPropagation(); setOpenHost(g.wie); }} title="Alles van dit apparaat: meldingen, acties, isolatie, quarantaine">Apparaat</Btn>
                      {vanAi.length > 1 && <Btn s v="p" icon={Bot} onClick={(e) => { e.stopPropagation(); groepAi(g, vanAi); }} title="Handel ze in één keer af; de andere meldingen blijven staan">{vanAi.length} van {aiNaam} samen afhandelen</Btn>}
                      {!archief && <Btn s icon={CheckCircle2} onClick={(e) => { e.stopPropagation(); afhandelen(ids); }}>{g.items.length > 1 ? `Alle ${g.items.length} afhandelen` : 'Afhandelen'}</Btn>}
                    </span>
                  </div>
                  {isOpen && <div className="sdq-lijst">{g.items.map(rij)}</div>}
                </div>);
            }) : lijst.map(rij)}
            {!lijst.length && (archief ? <Leeg klein icon={Inbox} titel="Geen afgehandelde meldingen in de laatste 30 dagen" />
              : (d.alerts || []).length ? <Leeg klein icon={SearchX} titel="Geen meldingen in deze selectie" uitleg={`Er staan ${(d.alerts || []).length} meldingen open, maar het filter of de zoekterm verbergt ze.`}>
                  <Btn s onClick={() => { setQ(''); setErnst([]); setOrg(''); setF((o) => ({ ...Object.fromEntries(Object.keys(o).map((k) => [k, ''])), sorteer: o.sorteer })); }}>Alle meldingen tonen</Btn></Leeg>
              : <Leeg klein icon={PartyPopper} titel="Geen open meldingen. Mooi zo." uitleg="Nieuwe meldingen van Datto EDR verschijnen hier vanzelf (elke minuut bijgewerkt)." />)}
          </div>
        </div>
        <div>{openHost ? <ApparaatDetail key={'h-' + openHost} hostname={openHost} naarMelding={kiesMelding} onWijzig={() => laad(true)} />
          : open ? <AlertDetail key={open} id={open} onKlaar={() => { setOpen(null); laad(true); }} onWijzig={() => laad(true)} openApparaat={(h) => setOpenHost(h)} />
            : <div className="card" style={{ padding: 20 }}><div className="hint" style={{ margin: 0 }}><ShieldAlert size={16} /> Kies een melding (of bij een apparaat de knop Apparaat) voor uitleg, wat er al gedaan is, wat je moet doen en alle acties.</div></div>}</div>
      </div>
    </div>);
}

function NotitieVenster({ n, close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3><MessageSquare size={18} style={{ verticalAlign: -3 }} /> Notitie{n > 1 ? ` bij ${n} meldingen` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Iedereen bij Justdata ziet de notitie bij de melding, met jouw naam en de tijd. Hij komt ook als opmerking bij de melding in Datto EDR zelf.</div>
      <textarea rows={4} autoFocus value={t} onChange={(e) => setT(e.target.value)} placeholder="Bijv. Gebruiker gebeld: kent het bestand niet. Evidence Collector gestart, wacht op uitkomst." />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={t.trim().length < 2} onClick={() => close(t.trim())}>Opslaan</button></div>
    </>);
}

function EdrAnalyse({ kop, naarMelding }) {
  const [d, setD] = useState(null);
  const [archief, setArchief] = useState(true);
  useEffect(() => {
    setD(null);
    Promise.all([api('edr.alerts', { archived: false }, { quiet: true }), archief ? api('edr.alerts', { archived: true }, { quiet: true }).catch(() => ({ alerts: [] })) : Promise.resolve({ alerts: [] })])
      .then(([o, a]) => setD({ ...o, alerts: [...(o.alerts || []).map((x) => ({ ...x, stand: 'Open' })), ...(a.alerts || []).map((x) => ({ ...x, stand: 'Afgehandeld' }))] }))
      .catch((e) => setD({ error: e.message, alerts: [] }));
  }, [archief]);
  const items = (d?.alerts || []).map((a) => { const t = tijdVan(a); return { ...a, key: `${a.stand}-${a.id}`, time: t ? new Date(t).toISOString() : '', timeText: a.created }; });
  const velden = [
    { k: 'klant', l: 'Klant', get: (a) => a.org, uniek: 'klanten', inTabel: true },
    { k: 'apparaat', l: 'Apparaat', get: (a) => a.hostname, uniek: 'apparaten', inTabel: true },
    { k: 'soort', l: 'Melding', get: (a) => titelVan(a) },
    { k: 'gebruiker', l: 'Gebruiker', get: (a) => a.user, inTabel: true },
    { k: 'vlag', l: 'Vlag', get: (a) => a.flag },
    { k: 'type', l: 'Soort', get: (a) => a.type },
    { k: 'stand', l: 'Stand', get: (a) => a.stand },
    { k: 'rmm', l: 'Datto RMM', get: (a) => (a.rmm ? 'In Datto RMM' : 'Niet in Datto RMM') },
  ];
  return (
    <div className="klanten breed">
      <Hero icon={BarChart3} titel="Datto EDR · Analyse" sub="Waar komen de meldingen vandaan? Klik in een lijst om te filteren; klik een melding om hem te openen."
        acties={<Check checked={archief} onChange={setArchief}>Ook afgehandelde (30 dagen)</Check>} />
      {kop}
      {!d ? <Loading text="Meldingen ophalen..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <Analyse items={items} velden={velden} ernsten={[['critical', 'Kritiek', 'rd', 'r'], ['high', 'Hoog', 'or', 'o'], ['medium', 'Middel', 'hd', 'b'], ['low', 'Laag', 'mu2', 'mu']]}
          naamVan={titelVan} onOpen={(a) => (a.stand === 'Open' ? naarMelding(a.id) : toast('Deze melding is al afgehandeld.'))} csvNaam="edr-analyse.csv" />
      </>}
    </div>);
}

const REDENEN = [
  ['opgelost', 'Opgelost', 'De dreiging is weg: in quarantaine, verwijderd of proces gestopt, en het apparaat is schoon.'],
  ['valsalarm', 'Vals alarm', 'Het bestand of programma is onschuldig en bekend bij de klant. Je kunt het terugzetten uit quarantaine en een exclusion maken.'],
  ['geaccepteerd', 'Bekend en geaccepteerd', 'Het klopt wat Datto zag, maar het is bewust zo (bijv. een beheertool van de klant).'],
  ['dubbel', 'Dubbele melding', 'Hoort bij een voorval dat al via een andere melding is afgehandeld.'],
];

function Afhandelen({ n, tickets = [], meldingen = [], quarantaine = [], voorstel = null, close }) {
  const [reden, setReden] = useState(voorstel?.reden || 'opgelost');
  const [note, setNote] = useState(voorstel?.note || '');
  const av = !meldingen.length || meldingen.some((m) => m.kind === 'av');   // een exclusion werkt alleen bij antivirus, niet bij een gedragsregel
  const [sluit, setSluit] = useState(() => tickets.filter((t) => t.match).map((t) => t.id));
  const [min, setMin] = useState(15);
  const inQ = quarantaine.length > 0 || meldingen.some((m) => m.uitkomst?.code === 'quarantaine');
  const [terug, setTerug] = useState(false);
  const [excl, setExcl] = useState(false);
  // meerdere tegelijk afhandelen: eerst nagaan of er geen gevaarlijke melding tussen zit
  const [gevaar, setGevaar] = useState(null);
  useEffect(() => {
    if (voorstel || !meldingen.length) return undefined;
    let weg = false;
    const klaar = (u) => { if (!weg) setGevaar({ erg: u.filter((x) => ['gevaar', 'verdacht'].includes(x.o?.code)), onbekend: u.filter((x) => !x.o || x.o.code === 'onbekend').length, rest: meldingen.length - u.length }); };
    // de lijst heeft het oordeel al bij elke melding; alleen zonder oordeel (bijv. vanuit een apparaat) los navragen
    if (meldingen.every((m) => m.oordeel)) klaar(meldingen.map((m) => ({ m, o: m.oordeel })));
    else Promise.all(meldingen.slice(0, 12).map((m) => api('edr.duiding', { id: m.id }, { quiet: true }).then((x) => ({ m, o: x.oordeel })).catch(() => ({ m, o: null })))).then(klaar);
    return () => { weg = true; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (reden === 'valsalarm') { setTerug(inQ); setExcl(av); } else { setTerug(false); setExcl(false); } }, [reden]); // eslint-disable-line react-hooks/exhaustive-deps
  const nodig = reden === 'valsalarm' || reden === 'geaccepteerd' || sluit.length > 0;
  return (
    <>
      <h3><CheckCircle2 size={18} style={{ verticalAlign: -3 }} /> {n === 1 ? 'Melding afhandelen' : `${n} meldingen afhandelen`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>De melding wordt in Datto EDR afgehandeld (acknowledged) en verdwijnt uit de open meldingen. Wat je hier invult blijft zichtbaar bij de melding (Afgehandeld), met jouw naam.</div>
      {!voorstel && meldingen.length > 0 && !gevaar && <div className="hint">De app gaat na of er iets gevaarlijks tussen zit...</div>}
      {gevaar?.erg.length > 0 && <Msg kind="warn"><b>Let op: {gevaar.erg.length} van deze meldingen {gevaar.erg.length === 1 ? 'is' : 'zijn'} volgens de app gevaarlijk of verdacht.</b> Open {gevaar.erg.length === 1 ? 'die' : 'ze'} eerst los en volg de stap die er staat: {gevaar.erg.slice(0, 4).map((x) => `${titelVan(x.m)} (${x.m.hostname})`).join(', ')}{gevaar.erg.length > 4 ? ' ...' : ''}.</Msg>}
      {gevaar && !gevaar.erg.length && (gevaar.onbekend > 0 || gevaar.rest > 0) && <Msg kind="info">{gevaar.onbekend > 0 ? `Bij ${gevaar.onbekend} ${gevaar.onbekend === 1 ? 'melding kan' : 'meldingen kan'} de app nog niet zeggen wat er speelt. ` : ''}{gevaar.rest > 0 ? `${gevaar.rest} meldingen zijn niet nagekeken. ` : ''}Open ze los als je twijfelt.</Msg>}
      {voorstel?.gevaar && reden !== 'opgelost' && <Msg kind="warn">De app vindt deze melding {voorstel.gevaar}. Handel hem niet af als onschuldig zonder overleg met de tweede lijn.</Msg>}
      <label className="f">Wat is de uitkomst?</label>
      <div className="edr-keuze">{REDENEN.map(([k, l, x]) => (
        <label key={k} className={reden === k ? 'on' : ''}><input type="radio" name="reden" checked={reden === k} onChange={() => setReden(k)} /><span><b>{l}</b><small>{x}</small></span></label>))}</div>
      {reden === 'valsalarm' && <div className="edr-sectie" style={{ marginTop: 6 }}>
        {inQ && <Check checked={terug} onChange={setTerug}>Bestand(en) terugzetten uit quarantaine (op de oorspronkelijke plek)</Check>}
        {av ? <Check checked={excl} onChange={setExcl}>Daarna een uitzondering (exclusion) maken, zodat Datto AV dit voortaan overslaat</Check>
          : <div className="hint" style={{ margin: '4px 0 0' }}>Deze melding komt van een gedragsregel. Een uitzondering helpt daar niet tegen. Komt hij vaker terug, vraag de tweede lijn dan om een onderdrukkingsregel in Datto EDR.</div>}
        {!inQ && <div className="hint" style={{ margin: '4px 0 0' }}>Er staat voor deze melding geen bestand in quarantaine (volgens Datto).</div>}
      </div>}
      <label className="f">Wat heb je beoordeeld of gedaan?{nodig ? ' (verplicht)' : ''}</label>
      <><textarea rows={3} autoFocus value={note} onChange={(e) => setNote(e.target.value)} placeholder={voorstel?.bekend ? 'Bijv. Claude Code was op dat moment voor mij aan het werk.' : reden === 'valsalarm' ? 'Bijv. Bestand is de boekhoudsoftware van de klant (bevestigd door de gebruiker).' : 'Bijv. Datto AV heeft het bestand in quarantaine gezet; volledige scan schoon.'} /><Schrijfhulp tekst={note} soort={'notitie'} titel={''} onVervang={setNote} /></>
      {tickets.length > 0 && <>
        <label className="f">Autotask-tickets van deze melding ook afronden (Complete, oplossing = de tekst hierboven)</label>
        {tickets.map((t) => <Check key={t.id} checked={sluit.includes(t.id)} onChange={(v) => setSluit((x) => (v ? [...x, t.id] : x.filter((y) => y !== t.id)))}>{`${t.number} ${t.title}${t.status ? ` (${t.status})` : ''}`}</Check>)}
        {sluit.length > 0 && <div className="btns" style={{ alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Tijd per ticket</span>
          <select value={min} onChange={(e) => setMin(+e.target.value)} style={{ width: 'auto' }}>{[15, 30, 45, 60, 90, 120].map((m) => <option key={m} value={m}>{m} min</option>)}</select></div>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={nodig && note.trim().length < 5} onClick={() => close({ reason: reden, note: note.trim(), closeTickets: sluit, minutes: min, restore: terug, exclusion: excl })}>Afhandelen</button></div>
    </>);
}

// snelle knoppen voor bekende respons-acties (namen verschillen per omgeving: op naam herkend)
const SNEL = [
  [/evidence|collect/i, 'Bewijs verzamelen', FileSearch, 'Evidence Collector: verzamelt forensische gegevens (processen, verbindingen, logboeken) van het apparaat voor onderzoek.'],
  [/terminate|kill/i, 'Proces stoppen', XCircle, 'Beëindigt het proces van de melding.'],
  [/delete file|remove file|verwijder/i, 'Bestand verwijderen', Trash2, 'Verwijdert het bestand van de melding definitief.'],
  [/reboot|restart/i, 'Herstarten', Power, 'Herstart het apparaat geforceerd (de gebruiker verliest niet-opgeslagen werk).'],
];
// Respons-acties in gewone taal (de Engelse naam van Datto EDR staat er klein onder)
const NAMEN = [
  [/^host isolation(?! restore)/i, 'Apparaat isoleren', Lock, 'Haalt het apparaat van het netwerk; alleen nog verbinding met Datto EDR.'],
  [/isolation restore/i, 'Isolatie opheffen', Unlock, 'Het apparaat krijgt weer gewoon netwerktoegang.'],
  [/evidence|collect/i, 'Bewijs verzamelen', FileSearch, 'Verzamelt logboeken, gebeurtenissen en geschiedenis van het apparaat in een zip voor onderzoek.'],
  [/terminate|kill/i, 'Proces stoppen', XCircle, 'Beëindigt het proces van de melding.'],
  [/unquarantin/i, 'Terugzetten uit quarantaine', RotateCcw, 'Zet een bestand uit quarantaine terug op zijn plek.'],
  [/quarantin/i, 'In quarantaine zetten', Archive, 'Zet het bestand van de melding apart, zodat het niet meer kan starten.'],
  [/restore file|release/i, 'Terugzetten uit quarantaine', RotateCcw, 'Zet een bestand uit quarantaine terug op zijn plek.'],
  [/delete|remove/i, 'Bestand verwijderen', Trash2, 'Verwijdert het bestand van de melding definitief van het apparaat.'],
  [/reboot|restart/i, 'Apparaat herstarten', Power, 'Herstart het apparaat geforceerd; de gebruiker verliest niet-opgeslagen werk.'],
  [/scan/i, 'Apparaat scannen', ShieldCheck, 'Start een scan op het apparaat.'],
];
export const actieNaam = (naam) => { const x = NAMEN.find(([re]) => re.test(naam || '')); return x ? { label: x[1], icon: x[2], uitleg: x[3] } : { label: naam, icon: Zap, uitleg: '' }; };

const STATE = { bezig: ['b', 'loopt'], klaar: ['g', 'klaar'], mislukt: ['r', 'mislukt'], onbekend: ['mu', 'status onbekend'] };

function Tijdlijn({ d, a }) {
  const items = [];
  if (a.event && a.event !== a.created) items.push({ at: a.event, k: 'mu', t: 'Gebeurd op het apparaat' });
  items.push({ at: a.created, k: KLEUR[a.severity] === 'r' ? 'r' : 'o', t: `Melding door ${a.bron?.naam || a.source || 'Datto EDR'}`, x: a.threat ? `${a.threat}${a.dreiging ? ` (${a.dreiging.soort})` : ''}` : '' });
  const dd = a.uitkomst?.bron === 'Justdata beheer' ? a.uitkomstDatto : a.uitkomst;   // wat wij zelf deden staat als eigen actie in de tijdlijn
  if (dd?.code) items.push({ at: a.created, k: dd.kleur, t: `Datto: ${dd.label}`, x: 'Automatisch door Datto, direct bij de detectie.' });
  (d.dossier?.history || []).filter((h) => !/^respons-actie /.test(h.t)).forEach((h) => items.push({ at: h.at, k: 'mu', t: `${h.by}: ${h.t}` }));
  (d.dossier?.notes || []).forEach((n) => items.push({ at: n.at, k: 'b', t: `Notitie van ${n.by}`, x: n.t }));
  (d.comments || []).forEach((n) => items.push({ at: n.at, k: 'b', t: `Opmerking in Datto EDR van ${n.by}`, x: n.t }));
  (d.acties || []).forEach((x) => {
    const [kl, lab] = STATE[x.state] || STATE.onbekend;
    items.push({ at: x.at, k: kl, bezig: x.state === 'bezig', t: `${actieNaam(x.extension).label} (${lab}) · gestart door ${x.by}${x.origin === 'edr' ? ' in Datto EDR' : ''}`,
      x: [x.status && x.status !== lab ? `Status: ${x.status}` : '', x.done ? `Klaar: ${x.done}` : '', x.message].filter(Boolean).join(' · '), actie: x });
  });
  if (d.dossier?.handledAt) items.push({ at: d.dossier.handledAt, k: 'g', t: `Afgehandeld door ${d.dossier.handledBy}: ${d.dossier.reason || ''}`, x: d.dossier.handledNote });
  const sleutel = (t) => { const m = String(t || '').match(/(\d{2})-(\d{2})-(\d{4}) (\d{2}):(\d{2})/); return m ? `${m[3]}-${m[2]}-${m[1]} ${m[4]}:${m[5]}` : String(t || ''); };
  items.sort((x, y) => sleutel(x.at).localeCompare(sleutel(y.at)));
  return (
    <div className="edr-tijdlijn">{items.map((it, i) => (
      <div key={i} className="edr-tl"><i className={(it.k || '') + (it.bezig ? ' bezig' : '')} />
        <div className="m"><b>{it.t}</b><small>{nlTijd(it.at)}</small>{it.x && <div>{it.x}</div>}
          {it.actie && <Uitvoer x={it.actie} />}</div></div>))}</div>);
}

const BULK_TEKST = {
  quarantaine: { knop: 'In quarantaine', gevaar: false, vraag: (n, h) => `Het bestand van ${n} melding(en) op ${h} apparaat/apparaten in quarantaine zetten?`,
    uitleg: 'Bestanden die al in quarantaine staan worden overgeslagen. Het gebeurt bij de volgende check-in van de agent.' },
  terugzetten: { knop: 'Terugzetten', gevaar: false, vraag: (n, h) => `Het bestand van ${n} melding(en) op ${h} apparaat/apparaten terugzetten uit quarantaine?`,
    uitleg: 'Doe dit alleen als het om vals alarm gaat. Het bestand komt terug op de oorspronkelijke plek; maak ook een exclusion, anders meldt Datto AV het opnieuw.' },
  verwijderen: { knop: 'Bestand verwijderen', gevaar: true, vraag: (n, h) => `Het bestand van ${n} melding(en) op ${h} apparaat/apparaten definitief verwijderen?`,
    uitleg: 'Staat het in quarantaine, dan wordt het daar verwijderd; anders van het apparaat zelf. Dit kan niet ongedaan worden gemaakt.' },
  stoppen: { knop: 'Proces stoppen', gevaar: true, vraag: (n, h) => `Het proces van ${n} melding(en) op ${h} apparaat/apparaten stoppen?`,
    uitleg: 'De gebruiker kan niet-opgeslagen werk in dat programma verliezen.' },
};

function AlertDetail({ id, onKlaar, onWijzig, openApparaat }) {
  const [d, setD] = useState(null);
  const [alles, setAlles] = useState(false);
  const [notitie, setNotitie] = useState('');
  const [alleQ, setAlleQ] = useState(false);
  const [meer, setMeer] = useState(false);
  const [feiten, setFeiten] = useState(false);
  const [teller, setTeller] = useState(0);
  const [du, laadDuiding] = useDuiding(id, teller);
  const beheer = useBeheerder();
  const tm = useRef(null);
  const laad = () => api('edr.alert', { id }, { quiet: true }).then((x) => {
    setD(x);
    setTeller((n) => n + 1);   // na elke wijziging opnieuw duiden: de volgende stap hangt ervan af
    clearTimeout(tm.current);
    if ((x.acties || []).some((y) => y.state === 'bezig')) tm.current = setTimeout(laad, 8000);   // lopende acties live volgen
  }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); return () => clearTimeout(tm.current); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading text="Melding ophalen..." /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const a = d.alert;
  const g = d.agent || {};
  const isolatie = !!g.isolated;
  const kanIsoleren = (d.actions || []).some((e) => e.name === ISOLEER);
  const kanHerstel = (d.actions || []).some((e) => e.name === HERSTEL);
  const overige = (d.actions || []).filter((e) => !EIGEN_KNOP.includes(e.name));
  const snel = SNEL.map(([re, label, icon, uitleg]) => ({ e: overige.find((x) => re.test(x.name) && kanActie(x)), label, icon, uitleg })).filter((x) => x.e);
  const zitVast = (d.quarantine || []).some((q) => q.alertMatch);   // het bestand van deze melding staat al in quarantaine
  const ticketId = (d.tickets.find((t) => t.match) || d.tickets[0] || {}).id || null;
  const dos = d.dossier || {};
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b style={{ wordBreak: 'break-all' }}>{w}</b></div> : null);
  const oordeel = du?.oordeel;
  const afhandelen = async () => {
    const voorstel = oordeel ? { reden: du.route.reden, note: du.route.notitie, gevaar: oordeel.code === 'gevaar' ? 'waarschijnlijk echt gevaarlijk' : oordeel.code === 'verdacht' ? 'verdacht' : '' } : null;
    const r = await openModal((close) => <Afhandelen n={1} tickets={d.tickets} meldingen={[a]} quarantaine={d.quarantine || []} voorstel={voorstel} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids: [a.id], ...r, ticketId }, { msg: 'Melding afhandelen...' });
    if (x && !x.errors.length) {
      toast(`Melding afgehandeld${x.restored ? `, terugzetten van ${x.restored} bestand(en) uit quarantaine aangevraagd` : ''}${x.tickets?.ok ? ` en ${x.tickets.ok} ticket(s) afgerond` : ''}.${ticketFout(x)}`, x.tickets?.failed ? 'o' : 'g');
      if (r.exclusion) await openModal((close) => <ExclusieMaken hostname={a.hostname} agentId={a.agentId} alert={a} close={close} />, { wide: true });
      onKlaar();
    } else if (x) toast(x.errors.join('; '), 'e');
  };
  const actie = async (naam, args = {}) => { if (await responsActie(a.hostname, naam, args, ticketId, [a.id], a.agentId)) { laad(); onWijzig(); } };
  const overig = async () => {
    const r = await openModal((close) => <ActieKiezen lijst={overige} alert={a} close={close} />, { wide: true });
    if (r) actie(r.name, r.args);
  };
  const snelStart = (x) => actie(x.e.name, argsVan(x.e, a));
  const quarantaine = async (item, wat) => {
    const tekst = wat === 'restore' ? `${item.path || 'Dit bestand'} terugzetten uit quarantaine?\n\nDoe dit alleen als het bestand onschuldig is (vals alarm). Het bestand komt terug op de oorspronkelijke plek en Datto AV kan het opnieuw melden; maak daarom ook een exclusion.`
      : `${item.path || 'Dit bestand'} definitief verwijderen uit quarantaine? Dit kan niet ongedaan worden gemaakt.`;
    if (!await ask(tekst, wat === 'restore' ? 'Terugzetten' : 'Verwijderen', wat !== 'restore')) return;
    const r = await act('edr.quarantaine.actie', { ids: [item.id], paths: [item.path], action: wat, hostname: a.hostname, alertIds: item.alertMatch ? [a.id] : [] }, { msg: wat === 'restore' ? 'Terugzetten uit quarantaine...' : 'Verwijderen...' });
    if (r) { toast(r.message || (wat === 'restore' ? 'Terugzetten aangevraagd.' : 'Verwijderen aangevraagd.'), r.errors?.length ? 'e' : 'g'); laad(); onWijzig(); }
  };
  const knop = (code) => ({
    herstel: kanHerstel && <Btn s icon={Unlock} onClick={() => actie(HERSTEL)}>Isolatie opheffen</Btn>,
    isoleer: kanIsoleren && !isolatie && <Btn s v="d" icon={Lock} onClick={() => actie(ISOLEER)}>Isoleren</Btn>,
    respons: overige.some(kanActie) && <Btn s icon={Zap} onClick={overig}>Respons-actie kiezen</Btn>,
    apparaat: a.hostname && openApparaat && <Btn s icon={Laptop} onClick={() => openApparaat(sleutelVan(a.hostname, a.agentId))}>Alle meldingen van dit apparaat</Btn>,
    quarantaine: null,
  }[code] || null);
  const opslaanNotitie = async () => { const r = await act('edr.notitie', { ids: [a.id], text: notitie }, { msg: 'Notitie opslaan...' }); if (r) { toast(r.inEdr ? 'Notitie opgeslagen (ook als opmerking bij de melding in Datto EDR).' : 'Notitie opgeslagen in de app.', 'g'); setNotitie(''); laad(); onWijzig(); } };
  // de controle leest alleen: daarom start hij vanzelf als iemand de melding oppakt en de app hem nodig heeft
  const pcControle = async () => { if (await act('edr.pccontrole', { id: a.id }, { msg: 'Controle op de computer starten...' })) { toast('De computer wordt gecontroleerd. De gebruiker merkt er niets van.', 'g'); laad(); onWijzig(); } };
  const oppakken = async (los) => {
    if (!await act('edr.oppakken', { ids: [a.id], los }, { msg: los ? 'Loslaten...' : 'Oppakken...' })) return;
    if (!los && du?.route?.nu?.actie === 'pc') { await pcControle(); return; }
    laad(); onWijzig();
  };
  const naarL2 = async () => {
    const r = await openModal((close) => <NaarL2 host={a.hostname} close={close} />);
    if (!r) return;
    const x = await act('edr.naarl2', { id: a.id, note: r.note }, { msg: 'Doorzetten naar de tweede lijn...' });
    if (x) { toast(`Ticket ${x.number} ligt bij de tweede lijn.${x.phone ? ' Bel ze nu ook: dit heeft haast.' : ''}`, 'g'); laad(); onWijzig(); }
  };
  // zelf zeker weten wat het was: de app vult niets in, want de medewerker moet opschrijven hoe die dat weet
  const bekend = async () => {
    const r = await openModal((close) => <Afhandelen n={1} tickets={d.tickets} meldingen={[a]} voorstel={{ reden: 'geaccepteerd', note: '', bekend: true, gevaar: oordeel?.code === 'gevaar' ? 'waarschijnlijk echt gevaarlijk' : oordeel?.code === 'verdacht' ? 'verdacht' : '' }} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids: [a.id], ...r, ticketId }, { msg: 'Melding afhandelen...' });
    if (x && !x.errors.length) { toast(`Melding afgehandeld.${ticketFout(x)}`, x.tickets?.failed ? 'o' : 'g'); onKlaar(); } else if (x) toast(x.errors.join('; '), 'e');
  };
  const naarQuarantaine = async () => { if (await zetInQuarantaine(a.hostname, { agentId: a.agentId, pad: zitVast ? '' : a.path || '', alertIds: [a.id], ticketId, gereed: d.quarantineReady })) { laad(); onWijzig(); } };
  const bevestigd = async () => { if (await act('edr.gevraagd', { id: a.id }, { msg: 'Vastleggen...' })) laad(); };
  const doeStap = (wat) => ({ bekend, pc: pcControle, l2: naarL2, isoleer: () => actie(ISOLEER), afhandelen, vraag: bevestigd, quarantaine: naarQuarantaine }[wat] || laadDuiding)();
  const u = a.uitkomst || {};
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0, wordBreak: 'break-word' }}>{titelVan(a)}</h3><Chip k={KLEUR[a.severity]}>{a.severityLabel}</Chip></div>
      <div className="hint">{[a.created, a.bron?.naam || a.source, a.rule && a.name !== a.rule ? a.name : '', a.score != null && a.score !== '' && !a.rule ? `dreigingsscore ${a.score}` : ''].filter(Boolean).join(' · ')}</div>
      <div className="btns" style={{ alignItems: 'center', marginTop: 6 }}>
        <Uitkomst u={u} />
        {a.archived ? <Chip k="g" title={dos.handledNote || ''}>afgehandeld{dos.handledBy ? ` door ${dos.handledBy}` : ''}{dos.handledAt ? ` op ${nlTijd(dos.handledAt)}` : ''}{dos.reason ? ` · ${dos.reason}` : ''}</Chip>
          : dos.status === 'bezig' ? <><Chip k="b">in behandeling{dos.by ? ` door ${dos.by}` : ''}</Chip><button type="button" className="linkknop" onClick={() => oppakken(true)}>loslaten</button></>
            : <><Chip k="o">nieuw: niemand mee bezig</Chip><Btn s icon={UserCheck} onClick={() => oppakken(false)}>Ik pak dit op</Btn></>}
        {isolatie && <Chip k="r"><Lock size={11} /> apparaat geïsoleerd</Chip>}
      </div>

      <Duiding d={du} doe={doeStap} />

      <button type="button" className="linkknop edrd-uit" aria-expanded={feiten} onClick={() => setFeiten(!feiten)}>{feiten ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Wat zag Datto EDR precies? (technische gegevens)</button>
      {feiten && <div className="edr-sectie">
        <h4><Info size={15} /> Wat zag Datto EDR precies?</h4>
        <p><b>{a.bron?.naam}:</b> {a.bron?.uitleg}</p>
        {a.threat && <p><span className="edr-dreiging">{a.threat}</span> {a.dreiging ? <><b>{a.dreiging.soort}</b>{a.dreiging.platform ? ` voor ${a.dreiging.platform}` : ''}. {a.dreiging.uitleg}</> : null}</p>}
        {a.rated && <p><b>Datto kent dit bestand als:</b> {a.rated}. Dat gaat over het programma zelf, niet over wat ermee gedaan is.</p>}
        {a.site && <p><b>Geblokkeerd adres:</b> {a.site}</p>}
        {a.plek && <p><b>Plek: {a.plek.naam}.</b> {a.plek.uitleg}</p>}
        {a.mitre && <p><b>Techniek (MITRE):</b> {a.mitre}</p>}
        {a.description && a.description !== a.name && <p style={{ whiteSpace: 'pre-wrap' }}>{a.description}</p>}
        <div style={{ marginTop: 6 }}>
          {rij('Bestand / pad', a.path)}{rij('Proces', a.process)}{rij('Gebruiker', a.user)}{rij('Hash', a.sha1)}
          {a.signed != null && rij('Digitaal ondertekend', a.signed ? 'ja (door een bekende uitgever)' : 'nee')}
          {rij('Herkend door virusscanners', a.avRatio)}
          {rij('Regel', a.rule)}{rij('Opdracht', du?.feiten?.cmd)}{rij('Opdracht, leesbaar gemaakt', du?.feiten?.decoded)}{rij('Gestart door', (du?.feiten?.chain || []).map((x) => x.name).filter(Boolean).join(' > '))}
        </div>
      </div>}

      <div className="edr-sectie">
        <h4><ShieldCheck size={15} /> Wat is er al gedaan?</h4>
        <p><Uitkomst u={u} /> {/aangevraagd/.test(u.label || '') ? `${u.code === 'teruggezet' ? 'Terugzetten' : 'Verwijderen'} is aangevraagd: Datto EDR doet het bij de volgende check-in van de agent (meestal binnen enkele minuten).${a.uitkomstDatto ? ` Datto deed eerst: ${a.uitkomstDatto.label.toLowerCase()}.` : ''}`
          : u.code === 'teruggezet' ? `Het bestand is teruggezet uit quarantaine (vals alarm).${a.uitkomstDatto ? ` Datto deed eerst: ${a.uitkomstDatto.label.toLowerCase()}.` : ''}`
          : u.code === 'verwijderd' && u.bron !== 'Datto AV' && a.uitkomstDatto ? 'Het bestand is definitief verwijderd uit quarantaine.'
          : u.code === 'quarantaine' ? 'Het bestand is in quarantaine gezet: het kan niets meer doen, maar is nog terug te zetten als het vals alarm is.'
          : u.mislukt ? 'Datto probeerde in te grijpen maar dat is mislukt: het bestand of proces is mogelijk nog actief.'
            : u.code ? 'Datto heeft automatisch ingegrepen.' : 'Datto heeft dit alleen gemeld. Het bestand of proces is niet automatisch aangepakt: volg de stap hierboven.'}</p>
        {(d.quarantine || []).length > 0 && (d.quarantine.some((q) => q.alertMatch) || !['teruggezet', 'verwijderd'].includes(u.code) || alleQ) && <div style={{ marginTop: 6 }}><b style={{ fontSize: 13 }}>{d.quarantine.some((q) => q.alertMatch) ? 'Het bestand van deze melding in quarantaine' : `In quarantaine op ${a.hostname}`}</b>
          {(d.quarantine.some((q) => q.alertMatch) && !alleQ ? d.quarantine.filter((q) => q.alertMatch) : d.quarantine).map((q) => (
            <div key={q.id} className="edr-q"><Archive size={14} /><span className="m">{q.path || q.name}<small className="hint" style={{ display: 'block', margin: 0 }}>{[q.threat, q.at, q.state].filter(Boolean).join(' · ')}</small></span>
              {q.canRestore !== false && <Btn s icon={RotateCcw} onClick={() => quarantaine(q, 'restore')}>Terugzetten</Btn>}
              {q.canDelete !== false && <Btn s icon={Trash2} onClick={() => quarantaine(q, 'delete')}>Verwijderen</Btn>}</div>))}
          {d.quarantine.some((q) => q.alertMatch) && d.quarantine.some((q) => !q.alertMatch) && <button type="button" className="linkknop" onClick={() => setAlleQ(!alleQ)}>
            {alleQ ? 'Alleen het bestand van deze melding' : `Nog ${d.quarantine.filter((q) => !q.alertMatch).length} bestand(en) van ${a.hostname} in quarantaine tonen`}</button>}</div>}
        {(d.quarantine || []).length > 0 && !d.quarantine.some((q) => q.alertMatch) && ['teruggezet', 'verwijderd'].includes(u.code) && !alleQ
          && <button type="button" className="linkknop" onClick={() => setAlleQ(true)}>Nog {d.quarantine.length} ander(e) bestand(en) van {a.hostname} in quarantaine tonen</button>}
        {d.quarantineError && <div className="hint" style={{ margin: '4px 0 0' }}>{d.quarantineError}</div>}
      </div>

      {du?.error && <div className="edr-sectie advies">
        <h4><ListChecks size={15} /> Wat moet je nu doen?</h4>
        <ol>{(d.advies || []).map((x, i) => <li key={i}><b>{x.t}</b><p>{x.x}</p>{x.actie && knop(x.actie) && <div className="edr-knoppen">{knop(x.actie)}</div>}</li>)}</ol>
      </div>}

      <div className="edr-blok">
        <div className="headrow" style={{ margin: 0 }}><b><Laptop size={15} style={{ verticalAlign: -2 }} /> {a.hostname || 'Onbekend apparaat'}</b>
          {isolatie ? <Chip k="r"><Lock size={11} /> geïsoleerd</Chip> : g.id ? <Chip k={g.active ? 'g' : 'mu'}>{g.active ? 'agent actief' : 'agent offline'}</Chip> : <Chip k="mu">geen agent gevonden</Chip>}</div>
        <div style={{ marginTop: 4 }}>
          {rij('Klant', d.company?.name || a.org || d.rmm?.site)}{rij('Besturingssysteem', g.os)}{rij('IP', g.ip || a.ip)}{rij('Laatst gezien (EDR)', g.lastSeen)}
          {rij('Datto RMM', d.rmm ? `${d.rmm.site} · ${d.rmm.online ? 'online' : 'offline'}` : 'niet gevonden in Datto RMM')}
          {d.others > 0 && <div className="mk-rij"><span>Andere open meldingen</span><b><button type="button" className="linkknop" onClick={() => openApparaat && openApparaat(sleutelVan(a.hostname, a.agentId))}>{d.others} op dit apparaat</button></b></div>}
        </div>
        {isolatie && !meer && kanHerstel && <div className="btns" style={{ marginTop: 8 }}><Btn s icon={Unlock} onClick={() => actie(HERSTEL)}>Isolatie opheffen</Btn></div>}
        <button type="button" className="linkknop edrd-uit" aria-expanded={meer} onClick={() => setMeer(!meer)}>{meer ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Andere acties (alleen in overleg met de tweede lijn)</button>
        {meer && <><div className="hint" style={{ margin: '4px 0 2px' }}>De app wijst hierboven de juiste stap aan. De status van een actie volg je hieronder bij Acties en tijdlijn.</div>
        <div className="btns">
          {!isolatie && kanIsoleren && <Btn s v="d" icon={Lock} onClick={() => actie(ISOLEER)} title="Apparaat van het netwerk halen; alleen nog verbinding met Datto EDR">Isoleren</Btn>}
          {(isolatie || !kanIsoleren) && kanHerstel && <Btn s icon={Unlock} onClick={() => actie(HERSTEL)}>Isolatie opheffen</Btn>}
          {g.id && (d.quarantineReady || beheer) && <Btn s icon={Archive} onClick={naarQuarantaine}
            title="Bestand opsluiten zodat het niets meer kan doen; later weer terug te zetten">In quarantaine zetten</Btn>}
          {snel.map((x) => { const mist = argMist(x.e, argsVan(x.e, a)); return <Btn key={x.e.id} s icon={x.icon} disabled={mist} onClick={() => snelStart(x)} title={mist ? `Deze melding noemt geen ${x.e.doel}; vul het in bij Andere respons-actie.` : x.uitleg}>{x.label}</Btn>; })}
          {overige.some(kanActie) && <Btn s icon={Zap} onClick={overig}>Andere respons-actie</Btn>}
          {a.kind === 'av' && <Btn s icon={ShieldOff} onClick={() => openModal((close) => <ExclusieMaken hostname={a.hostname} agentId={a.agentId} alert={a} close={close} />, { wide: true })} title="Vals alarm: Datto AV dit bestand voortaan laten overslaan">Uitzondering (exclusion) maken</Btn>}
        </div>
        <NietVanafHier acties={overige} opsluiten={!g.id || d.quarantineReady || beheer} /></>}
        <div className="btns" style={{ marginTop: 6 }}>
          {a.hostname && openApparaat && <Btn s icon={Laptop} onClick={() => openApparaat(sleutelVan(a.hostname, a.agentId))}>Apparaat</Btn>}
          {d.rmm && <Btn s icon={MonitorSmartphone} onClick={() => naarDatto(d.rmm.name)}>Openen in Datto RMM</Btn>}
          {d.rmm && <Btn s icon={MonitorPlay} onClick={() => import('./Rmm.jsx').then((m) => m.meekijkenApparaat({ uid: d.rmm.uid, name: d.rmm.name }))} disabled={!d.rmm.online}>Meekijken</Btn>}
          {d.company && <Btn s icon={Building2} {...naast('bedrijf', d.company.id)} onClick={() => openBedrijf(d.company.id)}>Bedrijf</Btn>}
        </div>
      </div>

      <div className="edr-sectie">
        <h4><History size={15} /> Acties en tijdlijn</h4>
        <Tijdlijn d={d} a={a} />
        <textarea rows={2} value={notitie} onChange={(e) => setNotitie(e.target.value)} placeholder="Notitie toevoegen (wat heb je gedaan of afgesproken?)" style={{ marginTop: 6 }} />
        {notitie.trim().length > 1 && <div className="btns" style={{ marginTop: 4 }}><Btn s v="p" icon={MessageSquare} onClick={opslaanNotitie}>Notitie opslaan</Btn></div>}
        {d.evidenceHint && <div className="hint" style={{ margin: '6px 0 0' }}>{d.evidenceHint}</div>}
      </div>

      <div className="edr-blok">
        <b><Ticket size={15} style={{ verticalAlign: -2 }} /> Autotask-tickets bij deze melding</b>
        {d.tickets.length ? d.tickets.map((t) => (
          <div key={t.id} className="db-regel" role="button" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)}>
            <span className="m"><b>{t.title}</b><small>{[t.number, t.status, t.created].filter(Boolean).join(' · ')}</small></span>{t.match && <Chip k="g">past</Chip>}</div>))
          : <div className="hint" style={{ margin: '4px 0' }}>Geen open ticket met {a.hostname || 'dit apparaat'} in het onderwerp gevonden.</div>}
      </div>

      <div className="btns" style={{ marginTop: 12 }}>
        {a.archived ? <Btn v="p" icon={RotateCcw} onClick={async () => { if (await act('edr.afhandelen', { ids: [a.id], undo: true }, { msg: 'Terugzetten...' })) { toast('Melding staat weer open.', 'g'); onKlaar(); } }}>Weer openzetten</Btn>
          : <Btn icon={CheckCircle2} onClick={afhandelen}>Afhandelen</Btn>}
        <Btn icon={ExternalLink} onClick={() => openUrl(d.url)}>Openen in Datto EDR</Btn>
      </div>
      {d.fields?.length > 0 && <>
        <button type="button" className="linkknop" style={{ marginTop: 10 }} onClick={() => setAlles(!alles)}>{alles ? <ChevronDown size={13} /> : <ChevronRight size={13} />} Alle gegevens van Datto EDR</button>
        {alles && <div className="edr-velden">{d.fields.map((f) => <div key={f.k} className="mk-rij"><span>{f.k}</span><b style={{ wordBreak: 'break-all', fontWeight: 500 }}>{f.v}</b></div>)}</div>}
      </>}
    </div>);
}

// Eenmalig: EDR heeft zelf geen actie om een bestand in quarantaine te zetten; de app-beheerder zet twee eigen acties in EDR
function QuarantaineInrichten({ close }) {
  const [beheer, setBeheer] = useState(null);
  const [fout, setFout] = useState(null);
  useEffect(() => { api('app.rol', {}, { quiet: true }).then((x) => setBeheer(!!x?.admin)).catch(() => setBeheer(false)); }, []);
  const toevoegen = async () => {
    const r = await act('edr.quarantaine.inrichten', {}, { msg: 'Acties toevoegen aan Datto EDR...' });
    if (r?.ok) { toast('EDR kan nu zelf bestanden in quarantaine zetten en terugzetten.', 'g'); close(true); } else if (r) setFout(r);
  };
  return (
    <>
      <h3><Archive size={18} style={{ verticalAlign: -3 }} /> Quarantaine klaarzetten in EDR</h3>
      <p>EDR kan een bestand in quarantaine zetten, maar heeft daar zelf geen kant-en-klare actie voor. Daarom komen er eenmalig twee eigen acties bij in jullie EDR-omgeving:</p>
      <ul><li><b>{Q_IN}</b>: een bestand opsluiten</li><li><b>{Q_UIT}</b>: het weer terugzetten</li></ul>
      <p>Ze doen niets tot iemand bij Justdata ze start. Probeer het daarna eerst op een testcomputer.</p>
      {beheer === false && <Msg kind="info">Alleen de app-beheerder kan dit klaarzetten. Daarna werkt het voor iedereen.</Msg>}
      {fout && <><Msg kind="warn">{fout.error}</Msg>
        <div className="btns">{(fout.scripts || []).map((x) => <Btn key={x.name} s onClick={() => navigator.clipboard?.writeText(x.body).then(() => toast('Gekopieerd.', 'g'))}>Tekst van '{x.name}' kopiëren</Btn>)}</div></>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!beheer} onClick={toevoegen}>{fout ? 'Opnieuw proberen' : 'Toevoegen aan EDR'}</button></div>
    </>);
}

function InQuarantaine({ hostname, pad, gereed, close }) {
  const [klaar, setKlaar] = useState(gereed !== false);
  const [p, setP] = useState(pad || '');
  if (!klaar) return <QuarantaineInrichten close={(x) => (x ? setKlaar(true) : close(null))} />;
  const schoon = p.trim().replace(/^"|"$/g, '');
  const goed = /^([a-z]:\\.*[^\\]|\/.*[^/])$/i.test(schoon);
  return (
    <>
      <h3><Archive size={18} style={{ verticalAlign: -3 }} /> In quarantaine zetten op {hostname}</h3>
      <label className="f">Bestand (volledig pad)</label>
      <input value={p} onChange={(e) => setP(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && goed) close(schoon); }} placeholder="C:\Users\naam\Downloads\bestand.exe" style={{ width: '100%' }} autoFocus />
      <div className="hint">Het bestand wordt versleuteld opgesloten en kan niet meer starten. Draait het, dan wordt het eerst gestopt (niet-opgeslagen werk in dat programma gaat verloren). Terughalen kan met Terugzetten in de lijst In quarantaine.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!goed} onClick={() => close(schoon)}>In quarantaine zetten</button></div>
    </>);
}

// Vooraf uitleggen wat er vanuit de app niet kan, in plaats van een knop die een fout geeft
function NietVanafHier({ acties, opsluiten }) {
  const niet = acties.filter((e) => !kanActie(e));
  return (<>
    {niet.length > 0 && <div className="hint" style={{ margin: '6px 0 0' }}>{niet.map((e) => `${actieNaam(e.name).label} (${e.name})`).join(' en ')}: niet vanuit de app, want Datto EDR vertelt niet hoe het bestand of proces moet worden meegegeven. Doe dit in Datto EDR zelf (Respond).</div>}
    {!opsluiten && <div className="hint" style={{ margin: '6px 0 0' }}>In quarantaine zetten kan zodra de app-beheerder de twee quarantaine-acties heeft klaargezet (Instellingen &gt; Datto EDR).</div>}
  </>);
}

// start: deze actie staat meteen gekozen (dan alleen nog het bestand of proces invullen)
function ActieKiezen({ lijst, alert, start = null, close }) {
  const [kies, setKies] = useState(start);
  const [args, setArgs] = useState(() => (start ? argsVan(start, alert) : {}));
  const voorinvullen = (e) => { setKies(e); setArgs(argsVan(e, alert)); };
  const gezien = new Set();
  const uniek = lijst.filter(kanActie).filter((e) => { const k = e.name.trim().toLowerCase(); if (gezien.has(k)) return false; gezien.add(k); return true; });
  const nk = kies && actieNaam(kies.name);
  return (
    <>
      <h3><Zap size={18} style={{ verticalAlign: -3 }} /> Respons-actie op {alert.hostname}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Kies wat er op het apparaat moet gebeuren. De actie start bij de volgende check-in van de agent.</div>
      <div className="edr-keus">{uniek.map((e) => {
        const n = actieNaam(e.name); const I = n.icon;
        return (
          <button type="button" key={e.id} className={'edr-keus-k' + (kies?.id === e.id ? ' on' : '')} onClick={() => voorinvullen(e)} title={e.description || ''}>
            <I size={18} /><span><b>{n.label}</b>{n.label !== e.name && <small>{e.name}</small>}</span></button>);
      })}</div>
      {kies && <div className="edr-keus-uitleg"><b>{nk.label}</b><p>{nk.uitleg || kies.description}</p>{nk.uitleg && kies.description && <small>{kies.description}</small>}</div>}
      {kies && (kies.args || []).map((k) => (
        <div key={k}><label className="f">{kies.doel === 'proces' && DOEL_ARG.proces.test(k) ? `Proces (${k})` : /path|file/i.test(k) ? 'Bestand (volledig pad)' : k}</label><input value={args[k] || ''} onChange={(ev) => setArgs({ ...args, [k]: ev.target.value })} style={{ width: '100%' }} /></div>))}
      {kies && argMist(kies, args) && <div className="hint">{kies.doel === 'proces' ? 'Vul eerst het proces in dat moet stoppen.' : 'Vul eerst het volledige pad van het bestand in.'}</div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!kies || argMist(kies, args)} onClick={() => close({ name: kies.name, args })}>Uitvoeren</button></div>
    </>);
}

// ---------------------------------------------------------------- per klant (EDR-locatie) de apparaten, en één apparaat
function Apparaten({ kop, gekozen, setGekozen, naarMelding }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(() => new Set());
  const [alleenMeldingen, setAlleenMeldingen] = useState(false);
  const [sel, setSel] = useState([]);
  const [licFilter, setLicFilter] = useState('');
  const laad = (fresh) => api('edr.apparaten', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, devices: [] }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <div className="klanten breed"><h2 style={{ margin: '0 0 8px' }}>Datto EDR</h2>{kop}<Loading text="Apparaten ophalen uit Datto EDR..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><h2>Datto EDR</h2><Msg kind="info">Datto EDR is nog niet gekoppeld (Instellingen &gt; Datto EDR).</Msg></div>;
  const c = d.counts || {};
  const licOk = (x) => !licFilter || (licFilter === 'geen' ? x.licenses && !x.licenses.edr && !x.licenses.av : licFilter === 'zonderav' ? x.licenses?.av === false : x.licenses?.edr === false);
  const lijst = (d.devices || []).filter((x) => (!alleenMeldingen || x.open || x.isolated) && licOk(x) && (!q || `${x.hostname} ${x.klant} ${x.ip} ${x.os}`.toLowerCase().includes(q.toLowerCase())));
  const groepen = {};
  lijst.forEach((x) => { (groepen[x.klant] = groepen[x.klant] || []).push(x); });
  const namen = Object.keys(groepen).sort((a, b) => ((groepen[b].some((x) => x.open) - groepen[a].some((x) => x.open)) || a.localeCompare(b, 'nl')));
  const allesOpen = !!q.trim() || alleenMeldingen || namen.length <= 3;
  const wissel = (n) => setOpen((s) => { const t = new Set(s); if (t.has(n)) t.delete(n); else t.add(n); return t; });
  return (
    <div className="klanten breed">
      <Hero icon={Laptop} titel="Datto EDR · Per klant en apparaat" sub={`Per klant (locatie in Datto EDR) de apparaten met een EDR-agent. Bijgewerkt ${d.at}.`}
        acties={<Vernieuw onClick={() => laad(true)} />}>
        <div className="db-tegel" style={{ cursor: 'default' }}><Building2 size={20} /><b>{c.klanten || 0}</b><span>Klanten</span></div>
        <div className="db-tegel" style={{ cursor: 'default' }}><Laptop size={20} /><b>{c.devices || 0}</b><span>Apparaten</span>{c.offline ? <small>{c.offline} agent offline</small> : null}</div>
        <button type="button" className={'db-tegel' + (c.withAlerts ? ' rood' : '') + (alleenMeldingen ? ' on' : '')} onClick={() => setAlleenMeldingen(!alleenMeldingen)}>
          <ShieldAlert size={20} /><b>{c.withAlerts || 0}</b><span>Met open meldingen</span><small>{alleenMeldingen ? 'alleen deze getoond' : 'klik: alleen deze'}</small></button>
        <div className={'db-tegel' + (c.isolated ? ' rood' : '')} style={{ cursor: 'default' }}><Lock size={20} /><b>{c.isolated || 0}</b><span>Geïsoleerd</span></div>
      </Hero>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <div className="sd-twee">
        <div>
          <SearchBox value={q} onChange={setQ} placeholder="Zoek computer, klant, IP of besturingssysteem..." />
          <div className="btns" style={{ alignItems: 'center', marginTop: 6 }}>
            <span className="hint" style={{ margin: 0 }}>Licentie:</span>
            <div className="rk-pills" style={{ margin: 0 }}>{[['', 'Alle'], ['zonderedr', 'Zonder EDR'], ['zonderav', 'Zonder AV'], ['geen', 'Zonder licentie']].map(([k, l]) => <button type="button" key={k} className={licFilter === k ? 'on' : ''} onClick={() => setLicFilter(k)}>{l}</button>)}</div>
          </div>
          <div className="btns sdq-bulk" style={{ alignItems: 'center', marginTop: 6 }}>
            <AllesVink ids={lijst.filter((x) => x.id).map((x) => x.id)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
            {sel.length > 0 && <><b>{sel.length} gekozen</b>
              <LicKnoppen stand={d.licentie} ids={sel} klaar={() => { setSel([]); laad(true); }} />
              <button className="linkknop" onClick={() => setSel([])}>selectie wissen</button></>}
          </div>
          <div className="mk-groepen" style={{ marginTop: 8 }}>
            {namen.map((n) => {
              const g = groepen[n];
              const isOpen = allesOpen || open.has(n);
              const meld = g.reduce((t, x) => t + x.open, 0);
              return (
                <div key={n} className="mk-groep">
                  <button type="button" className="mk-kop" onClick={() => wissel(n)}>
                    <input type="checkbox" title="Alle apparaten van deze klant selecteren" checked={g.every((x) => sel.includes(x.id))} onClick={(e) => e.stopPropagation()}
                      onChange={(e) => { const ids = g.map((x) => x.id).filter(Boolean); setSel((s) => (e.target.checked ? [...new Set([...s, ...ids])] : s.filter((x) => !ids.includes(x)))); }} />
                    {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<b>{n}</b>
                    <span className="hint" style={{ margin: 0 }}>{g.length} apparaat/apparaten</span>
                    {meld > 0 && <Chip k="r">{meld} melding(en)</Chip>}{g.some((x) => x.isolated) && <Chip k="r"><Lock size={11} /> isolatie</Chip>}
                  </button>
                  {isOpen && <div className="list" style={{ border: 0, borderRadius: 0, margin: 0 }}>{g.map((x) => (
                    <div key={x.id || x.hostname} className={'li' + (gekozen && (gekozen.includes('|') ? gekozen.split('|')[1] === x.id : gekozen.toLowerCase() === x.hostname.toLowerCase()) ? ' on' : '')} onClick={() => setGekozen(sleutelVan(x.hostname, x.id))}>
                      <input type="checkbox" checked={sel.includes(x.id)} disabled={!x.id} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel((s) => (e.target.checked ? [...s, x.id] : s.filter((y) => y !== x.id)))} />
                      <Laptop size={15} /><span className="m"><b>{x.hostname}</b><div className="hint" style={{ margin: 0 }}>{[x.os, x.ip, x.lastSeen && `laatst ${x.lastSeen}`].filter(Boolean).join(' · ')}</div></span>
                      <LicChips l={x.licenses} />
                      {x.isolated && <Chip k="r"><Lock size={11} /> geïsoleerd</Chip>}
                      {x.open > 0 && <Chip k={KLEUR[x.worst] || 'o'}>{x.open}</Chip>}
                      {x.rmm ? <Chip k="g" title="Ook in Datto RMM">RMM</Chip> : x.inRmm === false ? <Chip k="o" title="Deze computer staat niet (meer) in Datto RMM: zie het tabblad Opruimen">niet in RMM</Chip> : null}
                      {!x.active && <Chip k="mu">offline</Chip>}
                    </div>))}</div>}
                </div>);
            })}
            {!namen.length && <Leeg klein icon={SearchX} titel={q ? `Geen apparaat gevonden voor '${q}'` : 'Geen apparaten in deze selectie'} uitleg="Zoek op computernaam, klant of gebruiker. Staat een computer er niet bij, dan draait de Datto EDR-agent er (nog) niet.">
              <Btn s onClick={() => { setQ(''); setAlleenMeldingen(false); setLicFilter(''); }}>Alle apparaten tonen</Btn></Leeg>}
          </div>
        </div>
        <div>{gekozen ? <ApparaatDetail key={gekozen} hostname={gekozen} naarMelding={naarMelding} onWijzig={() => laad(true)} />
          : <div className="hint" style={{ padding: 20 }}><Laptop size={16} /> Kies een apparaat.</div>}</div>
      </div>
    </div>);
}

function ApparaatDetail({ hostname: wie, naarMelding, onWijzig }) {
  const [hostname, agentId = ''] = String(wie).split('|');
  const beheer = useBeheerder();
  const [d, setD] = useState(null);
  const tm = useRef(null);
  const laad = () => api('edr.apparaat', { hostname, agentId, full: true }, { quiet: true }).then((x) => {
    setD(x);
    clearTimeout(tm.current);
    if ((x.acties || []).some((y) => y.state === 'bezig')) tm.current = setTimeout(laad, 8000);   // lopende acties live volgen
  }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); return () => clearTimeout(tm.current); }, [wie]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading text="Apparaat ophalen..." /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const g = d.agent || {};
  const naam = d.hostname || hostname;
  const kanIsoleren = (d.actions || []).some((e) => e.name === ISOLEER);
  const kanHerstel = (d.actions || []).some((e) => e.name === HERSTEL);
  const overige = (d.actions || []).filter((e) => !EIGEN_KNOP.includes(e.name));
  const snel = SNEL.map(([re, label, icon, uitleg]) => ({ e: overige.find((x) => re.test(x.name) && kanActie(x)), label, icon, uitleg })).filter((x) => x.e);
  const mag = !!g.id && !d.duplicate;   // zonder te weten welke computer het is: geen acties
  const opsluiten = async () => { if (await zetInQuarantaine(naam, { agentId: g.id, gereed: d.quarantineReady })) { laad(); onWijzig(); } };
  const alertIds = (d.alerts || []).map((a) => a.id);
  const actie = async (n, args = {}) => { if (await responsActie(naam, n, args, null, alertIds, g.id)) { laad(); onWijzig(); } };
  const kiesActie = async (start = null) => {
    const r = await openModal((close) => <ActieKiezen lijst={overige} start={start} alert={{ hostname: naam, path: '', process: '' }} close={close} />, { wide: true });
    if (r) actie(r.name, r.args);
  };
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b>{w}</b></div> : null);
  const meekijken = () => import('./Rmm.jsx').then((m) => m.meekijkenApparaat({ uid: d.rmm.uid, name: d.rmm.name }));
  const afhandelen = async (ids) => {   // meldingen van dit apparaat direct afhandelen (zonder eerst naar Meldingen te gaan)
    const gekozen = (d.alerts || []).filter((a) => ids.includes(a.id));
    const r = await openModal((close) => <Afhandelen n={ids.length} tickets={d.tickets || []} meldingen={gekozen} quarantaine={d.quarantine || []} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids, ...r }, { msg: ids.length > 1 ? `${ids.length} meldingen afhandelen...` : 'Melding afhandelen...' });
    if (x && !x.errors.length) {
      toast(`${ids.length > 1 ? `${ids.length} meldingen` : 'Melding'} afgehandeld${x.restored ? `, ${x.restored} bestand(en) teruggezet` : ''}${x.tickets?.ok ? ` en ${x.tickets.ok} ticket(s) afgerond` : ''}.${ticketFout(x)}`, x.tickets?.failed ? 'o' : 'g');
      if (r.exclusion && gekozen[0]) await openModal((close) => <ExclusieMaken hostname={naam} agentId={g.id} alert={gekozen[0]} close={close} />, { wide: true });
      laad(); onWijzig();
    } else if (x) toast(x.errors.join('; '), 'e');
  };
  const quarantaine = async (item, wat) => {
    if (!await ask(wat === 'restore' ? `${item.path || 'Dit bestand'} terugzetten uit quarantaine?\n\nAlleen doen als het onschuldig is (vals alarm). Maak daarna een exclusion, anders kan Datto AV het opnieuw melden.`
      : `${item.path || 'Dit bestand'} definitief verwijderen? Dit kan niet ongedaan worden gemaakt.`, wat === 'restore' ? 'Terugzetten' : 'Verwijderen', wat !== 'restore')) return;
    const r = await act('edr.quarantaine.actie', { ids: [item.id], paths: [item.path], action: wat, hostname: naam, alertIds: [] }, { msg: 'Bezig...' });
    if (r) { toast(r.message || (wat === 'restore' ? 'Terugzetten aangevraagd.' : 'Verwijderen aangevraagd.'), r.errors?.length ? 'e' : 'g'); laad(); onWijzig(); }
  };
  const bezig = (d.acties || []).filter((x) => x.state === 'bezig');
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0, display: 'flex', gap: 8, alignItems: 'center' }}><Laptop size={18} />{naam}</h3>
        {g.isolated ? <Chip k="r"><Lock size={11} /> geïsoleerd</Chip> : g.id ? <Chip k={g.active ? 'g' : 'mu'}>{g.active ? 'agent actief' : 'agent offline'}</Chip> : <Chip k="mu">geen EDR-agent</Chip>}</div>
      {d.duplicate && <Msg kind="warn">Er staan meer computers met de naam {naam} in Datto EDR; dit is degene die het laatst is gezien. Open de juiste via Per klant en apparaat om er een actie op te starten.</Msg>}
      {g.isolated && <Msg kind="warn">Dit apparaat is geïsoleerd: het heeft alleen nog verbinding met Datto EDR (geen internet, mail of server). Hef de isolatie op zodra het apparaat schoon is (knop Isolatie opheffen).</Msg>}
      {bezig.length > 0 && <Msg kind="info">{bezig.length} actie(s) lopen nog: {bezig.map((x) => x.extension).join(', ')}. De status wordt hieronder live bijgewerkt.</Msg>}
      <div style={{ marginTop: 8 }}>
        {rij('Klant (EDR-locatie)', d.klant)}{rij('Autotask-bedrijf', d.company?.name)}{rij('Besturingssysteem', g.os)}{rij('IP', g.ip)}
        {rij('Laatst gezien (EDR)', g.lastSeen)}{rij('Agentversie', g.version)}
        {g.id && <div className="mk-rij"><span>Licenties</span><b><LicChips l={g.licenses} />{g.licenses && g.licenses.edr == null && g.licenses.av == null && <span className="hint" style={{ margin: 0 }}>niet af te leiden</span>}</b></div>}
        {rij('Datto RMM', d.rmm ? `${d.rmm.site} · ${d.rmm.online ? 'online' : 'offline'}` : 'niet gevonden in Datto RMM')}
      </div>
      <div className="hint" style={{ margin: '8px 0 2px' }}>Respons-acties (de status volg je hieronder bij Acties op dit apparaat):</div>
      <div className="btns">
        {!g.isolated && kanIsoleren && mag && <Btn s v="d" icon={Lock} onClick={() => actie(ISOLEER)}>Isoleren</Btn>}
        {(g.isolated || !kanIsoleren) && kanHerstel && mag && <Btn s v={g.isolated ? 'p' : ''} icon={Unlock} onClick={() => actie(HERSTEL)}>Isolatie opheffen</Btn>}
        {mag && snel.map((x) => <Btn key={x.e.id} s icon={x.icon} onClick={() => (x.e.doel || x.e.args?.length ? kiesActie(x.e) : actie(x.e.name))} title={x.uitleg}>{x.label}</Btn>)}
        {overige.some(kanActie) && mag && <Btn s icon={Zap} onClick={() => kiesActie()}>Andere respons-actie</Btn>}
        {g.id && <Btn s icon={ShieldOff} onClick={() => openModal((close) => <ExclusieMaken hostname={naam} agentId={g.id} close={close} />, { wide: true })}>Exclusion maken</Btn>}
      </div>
      {g.id && <NietVanafHier acties={overige} opsluiten={d.quarantineReady || beheer} />}
      <div className="btns" style={{ marginTop: 6 }}>
        {d.rmm && <Btn s icon={MonitorSmartphone} onClick={() => naarDatto(d.rmm.name)}>Openen in Datto RMM</Btn>}
        {d.rmm && <Btn s icon={MonitorPlay} disabled={!d.rmm.online} onClick={meekijken}>Meekijken</Btn>}
        {d.company && <Btn s icon={Building2} {...naast('bedrijf', d.company.id)} onClick={() => openBedrijf(d.company.id)}>Bedrijf</Btn>}
        {mag && <LicKnoppen stand={d.licentie} ids={[g.id]} klaar={() => { laad(); onWijzig(); }} />}
        <Btn s icon={ExternalLink} onClick={() => openUrl(d.url)}>Datto EDR openen</Btn>
      </div>
      <div className="edr-blok">
        <div className="headrow" style={{ margin: 0 }}><b><ShieldAlert size={15} style={{ verticalAlign: -2 }} /> Open meldingen ({d.open})</b>
          {d.alerts.length > 1 && <Btn s v="p" icon={CheckCircle2} onClick={() => afhandelen(d.alerts.map((a) => a.id))}>Alle {d.alerts.length} afhandelen</Btn>}</div>
        {d.alerts.length ? d.alerts.map((a) => (
          <div key={a.id} className="db-regel">
            <span className="m" role="button" style={{ cursor: 'pointer' }} onClick={() => naarMelding(a.id)} title="Melding openen (uitleg, wat Datto deed, wat je moet doen, acties)">
              <b>{titelVan(a)}</b><small>{[a.created, a.threat, a.path || a.process].filter(Boolean).join(' · ')}</small>
              <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 2 }}><Uitkomst u={a.uitkomst} /><DossierChip x={d.dossiers?.[a.id]} /></span></span>
            <Chip k={KLEUR[a.severity]}>{a.severityLabel}</Chip>
            <Btn s icon={CheckCircle2} onClick={() => afhandelen([a.id])}>Afhandelen</Btn></div>))
          : <div className="hint" style={{ margin: '4px 0' }}>Geen open meldingen voor dit apparaat.</div>}
      </div>
      <div className="edr-sectie">
        <h4><Archive size={15} /> In quarantaine</h4>
        {mag && (d.quarantineReady || beheer) && <div className="btns" style={{ margin: '0 0 6px' }}><Btn s icon={Archive} onClick={opsluiten} title="Zelf een bestand op dit apparaat opsluiten; later weer terug te zetten">Bestand in quarantaine zetten</Btn></div>}
        {(d.quarantine || []).length ? d.quarantine.map((q) => (
          <div key={q.id} className="edr-q"><Archive size={14} /><span className="m">{q.path || q.name}<small className="hint" style={{ display: 'block', margin: 0 }}>{[q.threat, q.at, q.state].filter(Boolean).join(' · ')}</small></span>
            {q.canRestore !== false && <Btn s icon={RotateCcw} onClick={() => quarantaine(q, 'restore')}>Terugzetten</Btn>}
            {q.canDelete !== false && <Btn s icon={Trash2} onClick={() => quarantaine(q, 'delete')}>Verwijderen</Btn>}</div>))
          : <div className="hint" style={{ margin: 0 }}>{d.quarantineError || 'Geen bestanden van dit apparaat in quarantaine (volgens Datto EDR).'}</div>}
      </div>
      <div className="edr-sectie">
        <h4><History size={15} /> Acties op dit apparaat</h4>
        <ActieLijst acties={d.acties || []} />
        {d.evidenceHint && <div className="hint" style={{ margin: '6px 0 0' }}>{d.evidenceHint}</div>}
      </div>
    </div>);
}

// Wat een actie opleverde: eerst in gewone taal, dan de volledige uitvoer (log) inklapbaar, kopiëren en opslaan in Downloads.
function Uitvoer({ x }) {
  const [open, setOpen] = useState(false);
  const uitleg = x.uitleg || [];
  if (!uitleg.length && !x.output && !x.link) return null;
  const opslaan = async () => { const r = await act('edr.uitvoer.opslaan', { id: x.origin === 'edr' ? '' : x.id, task: x.task }, { msg: 'Opslaan...' }); if (r) toast(`Opgeslagen in Downloads: ${r.name}`, 'g'); };
  return (
    <div className="edr-uitvoer">
      {uitleg.length > 0 && <ul>{uitleg.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      <div className="btns" style={{ gap: 10 }}>
        {x.link && <button type="button" className="linkknop" onClick={() => openUrl(x.link)}><ExternalLink size={12} /> Resultaat openen (bewijspakket)</button>}
        {x.output && <button type="button" className="linkknop" onClick={() => setOpen(!open)}>{open ? <ChevronDown size={12} /> : <ChevronRight size={12} />} Volledige uitvoer (log)</button>}
        {x.output && open && <button type="button" className="linkknop" onClick={() => navigator.clipboard?.writeText(x.output).then(() => toast('Gekopieerd.', 'g'))}>Kopiëren</button>}
        {x.output && open && x.origin !== 'edr' && <button type="button" className="linkknop" onClick={opslaan}>Opslaan in Downloads</button>}
      </div>
      {x.output && open && <pre>{x.output}</pre>}
    </div>);
}

function ActieLijst({ acties, toonHost, openApparaat }) {
  if (!acties.length) return <div className="hint" style={{ margin: 0 }}>Nog geen respons-acties vanuit de app gestart. Acties die je hier start, zie je met hun status (loopt / klaar / mislukt) en wie ze startte.</div>;
  return (
    <div className="edr-tijdlijn">{acties.map((x) => {
      const [kl, lab] = STATE[x.state] || STATE.onbekend;
      return (
        <div key={x.id} className="edr-tl"><i className={kl + (x.state === 'bezig' ? ' bezig' : '')} />
          <div className="m">
            <b>{actieNaam(x.extension).label} <Chip k={kl}>{lab}</Chip>{toonHost && x.host && <> op <button type="button" className="linkknop" onClick={() => openApparaat && openApparaat(sleutelVan(x.host, x.agentId))}>{x.host}</button></>}</b>
            <small>{nlTijd(x.at)} · gestart door {x.by}{x.origin === 'edr' ? ' (in Datto EDR)' : ''}{x.done ? ` · klaar ${nlTijd(x.done)}` : ''}</small>
            {(x.status && x.status !== lab) || x.message ? <div>{[x.status && x.status !== lab ? `Status: ${x.status}` : '', x.message].filter(Boolean).join(' · ')}</div> : null}
            {x.args && Object.keys(x.args).length > 0 && <div className="hint" style={{ margin: 0 }}>{Object.entries(x.args).map(([k, v]) => `${k}=${Array.isArray(v) ? v.length + ' item(s)' : v}`).join(', ')}</div>}
            <Uitvoer x={x} />
            {x.extension === ISOLEER && x.state !== 'mislukt' && !acties.some((y) => y.extension === HERSTEL && hostKey(y.host) === hostKey(x.host) && String(y.at || '') >= String(x.at || '') && y.state !== 'mislukt')
              && <div className="hint" style={{ margin: 0 }}>Vergeet niet de isolatie op te heffen als het apparaat schoon is.</div>}
          </div></div>);
    })}</div>);
}

// ---------------------------------------------------------------- alle acties vanuit de app en de geïsoleerde apparaten
function Acties({ kop, openApparaat, naarMelding }) {
  const [d, setD] = useState(null);
  const [f, setF] = useState('');
  const tm = useRef(null);
  const laad = (fresh) => api('edr.acties', { fresh: !!fresh }, { quiet: true }).then((x) => {
    setD(x);
    clearTimeout(tm.current);
    tm.current = setTimeout(() => laad(false), (x.counts?.bezig ? 10 : 60) * 1000);
  }).catch((e) => setD((o) => o || { error: e.message, actions: [] }));
  useEffect(() => { laad(true); return () => clearTimeout(tm.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><h2 style={{ margin: '0 0 8px' }}>Datto EDR</h2>{kop}<Loading text="Acties ophalen..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><h2>Datto EDR</h2><Msg kind="info">Datto EDR is nog niet gekoppeld (Instellingen &gt; Datto EDR).</Msg></div>;
  const c = d.counts || {};
  const lijst = (d.actions || []).filter((x) => !f || x.state === f);
  return (
    <div className="klanten breed">
      <Hero icon={History} titel="Datto EDR · Acties en isolatie" sub={`Alle respons-acties die vanuit de app zijn gestart (door iedereen), met live status. Bijgewerkt ${d.at}.`}
        acties={<><Btn icon={ExternalLink} onClick={() => openUrl(d.url)}>Datto EDR openen</Btn><Vernieuw onClick={() => laad(true)} /></>}>
        {[['bezig', 'Lopen nog', RefreshCw], ['klaar', 'Klaar', CheckCircle2], ['mislukt', 'Mislukt', XCircle]].map(([k, l, I]) => (
          <button key={k} type="button" className={'db-tegel' + (k === 'mislukt' && c[k] ? ' rood' : '') + (f === k ? ' on' : '')} onClick={() => setF(f === k ? '' : k)}><I size={20} /><b>{c[k] || 0}</b><span>{l}</span></button>))}
        <div className={'db-tegel' + ((d.isolated || []).length ? ' rood' : '')} style={{ cursor: 'default' }}><Lock size={20} /><b>{(d.isolated || []).length}</b><span>Nu geïsoleerd</span></div>
      </Hero>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {(d.isolated || []).length > 0 && <div className="card" style={{ padding: 14, marginBottom: 12 }}>
        <h3 style={{ marginTop: 0 }}><Lock size={17} style={{ verticalAlign: -3 }} /> Geïsoleerde apparaten: opvolgen</h3>
        <div className="hint" style={{ marginTop: 0 }}>Deze apparaten hebben alleen nog verbinding met Datto EDR. Controleer of ze schoon zijn en hef de isolatie dan op, anders kan de gebruiker niet werken.</div>
        {d.isolated.map((g) => (
          <div key={g.id} className="db-regel"><Lock size={14} /><span className="m"><b>{g.hostname}</b><small>{[g.since && `geïsoleerd sinds ${nlTijd(g.since)}`, g.lastSeen && `laatst gezien ${g.lastSeen}`].filter(Boolean).join(' · ') || 'in Datto EDR geïsoleerd'}</small></span>
            <Btn s icon={Laptop} onClick={() => openApparaat(sleutelVan(g.hostname, g.id))}>Apparaat</Btn>
            <Btn s icon={Unlock} onClick={async () => { if (await responsActie(g.hostname, HERSTEL, {}, null, [], g.id)) laad(true); }}>Isolatie opheffen</Btn></div>))}
      </div>}
      <div className="card" style={{ padding: 14 }}>
        <h3 style={{ marginTop: 0 }}><History size={17} style={{ verticalAlign: -3 }} /> Gestarte acties{f ? ` (${f === 'bezig' ? 'lopen nog' : f})` : ''}</h3>
        <ActieLijst acties={lijst} toonHost openApparaat={openApparaat} />
        {lijst.some((x) => (x.alertIds || []).length) && <div className="hint" style={{ margin: '8px 0 0' }}>Een actie hoort bij de melding(en) waarvandaan hij is gestart; daar staat hij ook in de tijdlijn.
          {' '}<button type="button" className="linkknop" onClick={() => naarMelding(lijst.find((x) => (x.alertIds || []).length).alertIds[0])}>Naar de melding van de laatste actie</button></div>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- uitleg voor iedereen (L1 en L2)
function EdrUitleg({ kop }) {
  const blok = (t, x) => <div className="edr-sectie"><h4>{t}</h4>{x}</div>;
  return (
    <div className="klanten breed">
      <Hero icon={Info} titel="Datto EDR · Hoe werkt het?" sub="Wat de onderdelen betekenen en wat je bij een melding doet." />
      {kop}
      <div className="card" style={{ padding: 16, maxWidth: 980 }}>
        {blok('Wat is een melding (alert)?', <p>Datto EDR (met Datto AV) bewaakt de computers van klanten. Ziet het iets verdachts (een virus, een verdacht script, een onbekend programma op een gevaarlijke plek), dan maakt het een melding. De ernst (kritiek, hoog, middel, laag) zegt hoe gevaarlijk het lijkt. Vaak staan er veel meldingen tegelijk voor hetzelfde voorval op één computer; daarom groepeert de app per apparaat.</p>)}
        {blok('Wat heeft Datto al gedaan?', <><p>Bij elke melding staat een gekleurde chip:</p><ul>
          <li><span className="edr-uitkomst g">In quarantaine gezet</span> Datto AV heeft het bestand opgesloten. Het kan niets meer doen. Is het onterecht (vals alarm), dan zet je het terug.</li>
          <li><span className="edr-uitkomst g">Verwijderd / Proces gestopt / Geblokkeerd</span> Datto heeft zelf ingegrepen.</li>
          <li><span className="edr-uitkomst o">Alleen gemeld, nog niets gedaan</span> Datto heeft alleen gewaarschuwd. Jij moet beoordelen wat er moet gebeuren.</li>
          <li><span className="edr-uitkomst r">Ingrijpen mislukt</span> Datto probeerde iets maar dat lukte niet: dit heeft voorrang.</li></ul></>)}
        {blok('Wat moet ik doen?', <ol>
          <li><b>Pak de melding op</b> (Ik pak dit op), zodat collega's zien dat jij ermee bezig bent.</li>
          <li><b>Lees het gekleurde vak</b>: daar staat wat er volgens de app echt speelt, hoe zeker dat is en waarom. De app combineert hiervoor Datto EDR, Datto RMM en een controle op de computer zelf.</li>
          <li><b>Doe wat er bij 'Doe nu dit' staat.</b> Er is steeds maar één stap met één knop. Daarna wijst de app vanzelf de volgende aan.</li>
          <li><b>Ga niet zelf op de computer processen bekijken of stoppen.</b> Dat kost tijd en kan bewijs wissen. Is het niet duidelijk, dan stuurt de app je naar de tweede lijn. Twijfel is geen fout.</li>
          <li><b>Handel af met de juiste uitkomst</b>: Opgelost, Vals alarm (bestand terugzetten + exclusion), Bekend en geaccepteerd of Dubbel. De uitkomst en jouw notitie blijven bij de melding zichtbaar.</li></ol>)}
        {blok('Is het een aanval of een AI-programma?', <><p>Programma's als Claude, ChatGPT, Cursor en Copilot voeren soms zelf opdrachten uit op een computer. Voor Datto EDR lijkt dat op een aanvaller. De app kijkt daarom of het echt dat programma is (de handtekening van de maker en de plek op de computer) en wat het deed.</p>
          <p>Heet een programma alleen zo, maar klopt de maker of de plek niet, dan is dat juist verdacht. En leest een AI-programma wachtwoorden uit of zet het de beveiliging uit, dan kijkt altijd de tweede lijn: dat verschil is van buitenaf niet te zien.</p></>)}
        {blok('Respons-acties', <ul>
          <li><b>Isoleren</b>: het apparaat kan alleen nog met Datto EDR praten. De gebruiker kan niet werken. Gaat in bij de volgende check-in van de agent. <b>Altijd opvolgen</b>: hef de isolatie op als het apparaat schoon is (tabblad Acties en isolatie toont alle geïsoleerde apparaten).</li>
          <li><b>Bewijs verzamelen (Evidence Collector)</b>: verzamelt gegevens van het apparaat (processen, verbindingen, logboeken) voor onderzoek. Duurt enkele minuten; de status zie je bij Acties. Het resultaat bewaart Datto EDR zelf; staat er een link bij de actie, dan open je het daarmee, anders in Datto EDR bij de taak.</li>
          <li><b>In quarantaine zetten</b>: sluit een bestand op zodat het niet meer kan starten. Bij een melding is het pad al ingevuld; bij een apparaat vul je zelf een pad in. Met <b>Terugzetten</b> in de lijst In quarantaine haal je het weer terug. De app meldt het pas als gelukt wanneer op het apparaat is gecontroleerd dat het bestand echt weg of terug is.</li>
          <li><b>Proces stoppen / Bestand verwijderen / Herstarten</b>: alleen als je zeker weet dat het kwaadaardig is.</li>
          <li>Elke actie komt met naam, tijd en status in de tijdlijn van de melding en bij het apparaat; de status wordt vanzelf bijgewerkt (loopt, klaar, mislukt).</li></ul>)}
        {blok('Vals alarm (onterecht)', <p>Is het een bekend, onschuldig programma van de klant? Kies bij Afhandelen 'Vals alarm'. De app zet het bestand dan terug uit quarantaine (als Datto het opsloot) en helpt je daarna een uitzondering (exclusion) te maken, zodat Datto AV het voortaan overslaat. De app kiest zelf het juiste beleid en laat zien voor welke klanten de uitzondering geldt. Kwam de melding van een gedragsregel en niet van de antivirus, dan helpt een uitzondering niet; de tweede lijn maakt dan een onderdrukkingsregel in Datto EDR.</p>)}
        {blok('Notities en wie doet wat', <p>Notities, 'opgepakt door' en de uitkomst van het afhandelen zijn gedeeld: iedereen bij Justdata ziet ze. Notities, gestarte acties en het afhandelen komen ook als opmerking ([Justdata beheer] ...) bij de melding in Datto EDR zelf, zodat het daar ook duidelijk is. Opmerkingen en acties die collega's in Datto EDR zelf maakten, zie je hier in de tijdlijn. Tickets die Datto EDR in Autotask maakte, rond je af bij het afhandelen.</p>)}
      </div>
    </div>);
}

// ---------------------------------------------------------------- in Datto RMM (apparaatdetail): EDR van dezelfde computer
export function EdrBlok({ hostname, rmmUid = '' }) {
  const [d, setD] = useState(null);
  const laad = () => api('edr.apparaat', { hostname, rmmUid }, { quiet: true }).then(setD).catch(() => setD(null));
  useEffect(() => { setD(null); if (hostname) laad(); }, [hostname, rmmUid]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || d.configured === false) return null;
  const g = d.agent;
  return (
    <div className="edr-blok">
      <div className="headrow" style={{ margin: 0 }}><b><ShieldAlert size={15} style={{ verticalAlign: -2 }} /> Datto EDR</b>
        {!g ? <Chip k="mu">geen EDR-agent</Chip> : g.isolated ? <Chip k="r"><Lock size={11} /> geïsoleerd</Chip> : <Chip k={g.active ? 'g' : 'mu'}>{g.active ? 'agent actief' : 'agent offline'}</Chip>}</div>
      {g && <div className="hint" style={{ margin: '2px 0' }}>Laatst gezien {g.lastSeen || '-'}{g.version ? ` · agent ${g.version}` : ''}</div>}
      <div style={{ margin: '4px 0' }}>{d.open ? <Chip k={KLEUR[d.worst] || 'o'}>{d.open} open melding(en)</Chip> : <span className="hint" style={{ margin: 0 }}>Geen open meldingen.</span>}</div>
      {d.alerts.slice(0, 3).map((a) => <div key={a.id} className="hint" style={{ margin: 0 }}>· {a.severityLabel}: {titelVan(a)} ({a.created})</div>)}
      {d.duplicate && <div className="hint" style={{ margin: 0 }}>Er staan meer computers met deze naam in Datto EDR. Kies de juiste bij Datto EDR &gt; Per klant en apparaat.</div>}
      <div className="btns" style={{ marginTop: 6 }}>
        <Btn s icon={ShieldAlert} onClick={() => naarEdr(g && !d.duplicate ? sleutelVan(hostname, g.id) : hostname)}>Openen in Datto EDR</Btn>
        {g && !d.duplicate && !g.isolated && <Btn s v="d" icon={Lock} onClick={async () => { if (await responsActie(g.hostname, ISOLEER, {}, null, [], g.id)) laad(); }}>Isoleren</Btn>}
        {g && !d.duplicate && g.isolated && <Btn s icon={Unlock} onClick={async () => { if (await responsActie(g.hostname, HERSTEL, {}, null, [], g.id)) laad(); }}>Isolatie opheffen</Btn>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- koppeling (Instellingen, alleen app-beheerder)
export function EdrKoppeling() {
  const [s, setS] = useState(null);
  const [v, setV] = useState({ url: '', token: '' });
  const laad = () => api('edr.status', {}, { quiet: true }).then(setS).catch(() => setS({ configured: false }));
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  const bewaar = async () => { if (await act('edr.keys.set', v, { msg: 'Datto EDR-koppeling controleren...' })) { toast('Datto EDR gekoppeld.', 'g'); setV({ url: '', token: '' }); laad(); } };
  const weg = async () => { if (await ask('Datto EDR ontkoppelen? Niemand ziet dan nog meldingen in de app.', 'Ontkoppelen', true) && await act('edr.keys.delete', {}, { msg: 'Ontkoppelen...' })) laad(); };
  return (
    <div className="card" style={{ padding: 18 }}>
      <h3 style={{ marginTop: 0 }}><ShieldAlert size={18} /> Datto EDR</h3>
      <div className="hint" style={{ marginTop: 0 }}>Meldingen en respons-acties onder Bewaking &gt; Datto EDR, voor iedereen bij Justdata. Het API-token maak je in Datto EDR via je profiel &gt; Admin &gt; Users &amp; Tokens &gt; API Tokens (geldig een jaar; wordt één keer getoond). Adres = de adresbalk van jullie EDR-omgeving.</div>
      {s.configured ? <div className="btns" style={{ alignItems: 'center' }}><Chip k="g">gekoppeld</Chip><span className="hint" style={{ margin: 0 }}>{s.url}</span>{s.admin && <Btn s icon={Archive} onClick={() => openModal((close) => <QuarantaineInrichten close={close} />, { wide: true })} title="Twee eigen acties in EDR zetten of bijwerken">Quarantaine-acties in EDR</Btn>}{s.admin && <Btn s onClick={weg}>Ontkoppelen</Btn>}</div>
        : !s.admin ? <Msg kind="info">Alleen de app-beheerder kan Datto EDR koppelen.</Msg> : (
          <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div><label className="f">Adres van de omgeving</label><input value={v.url} onChange={(e) => setV({ ...v, url: e.target.value })} placeholder="https://jouwbedrijf.infocyte.com" style={{ width: 300 }} /></div>
            <div><label className="f">API-token</label><input type="password" value={v.token} onChange={(e) => setV({ ...v, token: e.target.value })} style={{ width: 300 }} autoComplete="off" /></div>
            <Btn v="p" icon={CheckCircle2} disabled={!v.url || v.token.length < 20} onClick={bewaar}>Koppelen</Btn>
          </div>)}
    </div>);
}
