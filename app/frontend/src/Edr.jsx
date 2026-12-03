// Bewaking > Datto EDR: meldingen (alerts) bekijken en afhandelen, en respons-acties op apparaten (isoleren, isolatie opheffen,
// en de andere respons-extensies van de eigen EDR-omgeving). Iedereen bij Justdata (L1 en L2) ziet alles en mag alles.
// Koppeling met Datto RMM op computernaam: vanuit een melding naar het apparaat (meekijken, componenten, bedrijf) en vanuit
// Datto RMM naar de meldingen hier (EdrBlok, naarEdr in koppelingen.js).
import { useEffect, useRef, useState } from 'react';
import { Archive, BarChart3, Building2, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, Laptop, Lock, MonitorPlay, MonitorSmartphone, RefreshCw, RotateCcw, ShieldAlert,
  ShieldCheck, ShieldOff, Ticket, Unlock, Zap } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Check, Chip, Loading, SearchBox } from './ui.jsx';
import { doorgeven, naast, openBedrijf, openTicket } from './store.jsx';
import { naarDatto, naarEdr } from './koppelingen.js';
import { ExclusieMaken, LicChips, Policies, licentiesWijzigen } from './EdrBeleid.jsx';
import Analyse from './Analyse.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const KLEUR = { critical: 'r', high: 'o', medium: 'b', low: 'mu', info: 'mu' };
const ERNST = [['critical', 'Kritiek'], ['high', 'Hoog'], ['medium', 'Middel'], ['low', 'Laag']];
const ISOLEER = 'Host Isolation';
const HERSTEL = 'Host Isolation Restore';
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });
export { naarEdr };
const VOLG = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
// Datto EDR noemt veel meldingen alleen 'security' of 'alert': dan is de omschrijving de echte titel
const GENERIEK = /^(security|alert|melding|detection|threat|suspicious|unknown|-)?$/i;
export const titelVan = (a) => (GENERIEK.test(String(a.name || '').trim()) && a.description ? String(a.description).split(/\r?\n|\. /)[0].slice(0, 140) : a.name || 'Melding');
const tijdVan = (a) => { const t = Date.parse(a.createdRaw || ''); if (!isNaN(t)) return t; const n = Number(a.createdRaw); return n ? (n < 1e12 ? n * 1000 : n) : 0; };
const PERIODE = [['', 'Hele periode'], ['1', 'Laatste 24 uur'], ['3', 'Laatste 3 dagen'], ['7', 'Laatste 7 dagen'], ['14', 'Laatste 14 dagen']];
const SORTEER = [['nieuw', 'Nieuwste eerst'], ['oud', 'Oudste eerst'], ['ernst', 'Ernst (kritiek eerst)'], ['score', 'Hoogste score'], ['apparaat', 'Apparaat (A-Z)'], ['klant', 'Klant (A-Z)']];

// Respons-actie starten (bevestigen, uitvoeren, status volgen); geeft true als hij gestart is
export async function responsActie(hostname, extensie, args = {}, ticketId = null) {
  const isoleren = extensie === ISOLEER;
  const tekst = isoleren
    ? `${hostname} isoleren?\n\nHet apparaat houdt alleen nog verbinding met Datto EDR; de gebruiker kan niet meer bij internet, mail of de server. Gaat in bij de volgende check-in van de agent.`
    : extensie === HERSTEL ? `Isolatie van ${hostname} opheffen? Het apparaat krijgt weer gewoon netwerktoegang.` : `Respons-actie '${extensie}' uitvoeren op ${hostname}?`;
  if (!await ask(tekst, isoleren ? 'Isoleren' : 'Uitvoeren', isoleren)) return false;
  const r = await act('edr.actie', { hostname, extension: extensie, args, ticketId }, { msg: `${extensie} op ${hostname}...` });
  if (!r) return false;
  toast(isoleren ? `${hostname} wordt geïsoleerd.` : extensie === HERSTEL ? `Isolatie van ${hostname} wordt opgeheven.` : `${extensie} gestart op ${hostname}.`, 'g');
  if (r.task) volgTaak(r.task, `${extensie} op ${hostname}`);
  return true;
}

function volgTaak(id, wat, n = 0) {
  if (n > 20) return;
  setTimeout(() => api('edr.taak', { id }, { quiet: true, achter: true }).then((t) => {
    if (t.done || /complet|done|success|fail|error/i.test(t.status || '')) toast(`${wat}: ${t.status || 'klaar'}${t.message ? ` (${t.message})` : ''}`, /fail|error/i.test(t.status || '') ? 'e' : 'g');
    else volgTaak(id, wat, n + 1);
  }).catch(() => {}), 6000);
}

export default function Edr() {
  const [weergave, setWeergave] = useState(() => (doorgeven.edrApparaat ? 'apparaten' : 'meldingen'));
  const [apparaat, setApparaat] = useState(() => { const x = doorgeven.edrApparaat; delete doorgeven.edrApparaat; return x || null; });
  useEffect(() => {   // vanuit Datto RMM: direct het apparaat in EDR
    const z = (e) => { if (e.detail?.hostname) { setApparaat(e.detail.hostname); setWeergave('apparaten'); } };
    window.addEventListener('jd-edr', z);
    return () => window.removeEventListener('jd-edr', z);
  }, []);
  const kop = (
    <div className="btns" style={{ margin: '0 0 10px' }}>
      <Btn s v={weergave === 'meldingen' ? 'p' : ''} icon={ShieldAlert} onClick={() => setWeergave('meldingen')}>Meldingen</Btn>
      <Btn s v={weergave === 'analyse' ? 'p' : ''} icon={BarChart3} onClick={() => setWeergave('analyse')}>Analyse</Btn>
      <Btn s v={weergave === 'apparaten' ? 'p' : ''} icon={Laptop} onClick={() => setWeergave('apparaten')}>Per klant en apparaat</Btn>
      <Btn s v={weergave === 'policies' ? 'p' : ''} icon={ShieldCheck} onClick={() => setWeergave('policies')}>Policies en exclusions</Btn>
    </div>);
  if (weergave === 'policies') return <Policies kop={kop} />;
  if (weergave === 'analyse') return <EdrAnalyse kop={kop} naarMelding={(id) => { doorgeven.edrMelding = id; setWeergave('meldingen'); }} />;
  return weergave === 'apparaten'
    ? <Apparaten kop={kop} gekozen={apparaat} setGekozen={setApparaat} naarMelding={(id) => { doorgeven.edrMelding = id; setWeergave('meldingen'); }} />
    : <Meldingen kop={kop} openApparaat={(h) => { setApparaat(h); setWeergave('apparaten'); }} />;
}

function Meldingen({ kop, openApparaat }) {
  const [d, setD] = useState(null);
  const [archief, setArchief] = useState(false);
  const [ernst, setErnst] = useState('');
  const [org, setOrg] = useState('');
  const [f, setF] = useState({ periode: '', soort: '', vlag: '', gebruiker: '', apparaat: '', rmm: '', iso: '', sorteer: 'nieuw' });
  const zetF = (k, w) => setF((o) => ({ ...o, [k]: w }));
  const [q, setQ] = useState(() => { const x = doorgeven.edrZoek; delete doorgeven.edrZoek; return x || ''; });
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(() => { const x = doorgeven.edrMelding; delete doorgeven.edrMelding; return x || null; });
  const tm = useRef(null);
  const laad = (fresh) => {
    clearTimeout(tm.current);
    return api('edr.alerts', { archived: archief, fresh: !!fresh }, { quiet: true, achter: !fresh })
      .then((x) => setD(x)).catch((e) => setD((o) => o || { error: e.message, alerts: [] }))
      .finally(() => { tm.current = setTimeout(() => { if (!document.hidden) laad(false); }, 60000); });   // live: elke minuut
  };
  useEffect(() => { setD(null); setSel([]); laad(false); return () => clearTimeout(tm.current); }, [archief]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Meldingen ophalen uit Datto EDR..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><h2>Datto EDR</h2><Msg kind="info">Datto EDR is nog niet gekoppeld. De app-beheerder doet dit onder Instellingen &gt; Datto EDR (adres van de omgeving + API-token).</Msg></div>;
  const c = d.counts || {};
  const alle = d.alerts || [];
  const waarden = (fn) => [...new Set(alle.map(fn).filter(Boolean))].sort((a, b) => String(a).localeCompare(String(b), 'nl'));
  const soorten = waarden((a) => a.type); const vlaggen = waarden((a) => a.flag); const gebruikers = waarden((a) => a.user); const apparaten = waarden((a) => a.hostname);
  const grens = f.periode ? Date.now() - Number(f.periode) * 86400000 : 0;
  const lijst = alle.filter((a) => (!ernst || a.severity === ernst) && (!org || a.org === org)
    && (!grens || tijdVan(a) >= grens) && (!f.soort || a.type === f.soort) && (!f.vlag || a.flag === f.vlag) && (!f.gebruiker || a.user === f.gebruiker)
    && (!f.apparaat || a.hostname === f.apparaat) && (!f.rmm || (f.rmm === 'ja' ? !!a.rmm : !a.rmm)) && (!f.iso || (f.iso === 'ja' ? !!a.isolated : !a.isolated))
    && (!q || `${a.name} ${a.description} ${a.hostname} ${a.org} ${a.path} ${a.process} ${a.user} ${a.sha1} ${a.type} ${a.flag}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) => {
      const nieuw = tijdVan(b) - tijdVan(a);
      if (f.sorteer === 'oud') return -nieuw;
      if (f.sorteer === 'ernst') return (VOLG[a.severity] ?? 5) - (VOLG[b.severity] ?? 5) || nieuw;
      if (f.sorteer === 'score') return (Number(b.score) || 0) - (Number(a.score) || 0) || nieuw;
      if (f.sorteer === 'apparaat') return String(a.hostname || '').localeCompare(String(b.hostname || ''), 'nl') || nieuw;
      if (f.sorteer === 'klant') return String(a.org || '').localeCompare(String(b.org || ''), 'nl') || nieuw;
      return nieuw;
    });
  const filtersAan = Object.entries(f).filter(([k, w]) => k !== 'sorteer' && w).length + (org ? 1 : 0) + (ernst ? 1 : 0);
  const afhandelen = async (ids, undo = false) => {
    const r = undo ? { note: '' } : await openModal((close) => <Afhandelen n={ids.length} close={close} />);
    if (!r) return;
    const x = await act('edr.afhandelen', { ids, undo, note: r.note }, { msg: undo ? 'Terugzetten...' : 'Meldingen afhandelen in Datto EDR...' });
    if (x) { toast(`${x.ok} melding(en) ${undo ? 'weer open' : 'afgehandeld'}.${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g'); setSel([]); if (ids.includes(open)) setOpen(null); laad(true); }
  };
  return (
    <div className="klanten breed">
      <div className="headrow" style={{ marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
        <div className="m"><h2 style={{ margin: 0 }}>Datto EDR</h2>
          <div className="hint" style={{ margin: 0 }}>Meldingen van Datto EDR: beoordelen, afhandelen en reageren (isoleren e.d.). Bijgewerkt {d.at} · elke minuut live.</div></div>
        <div className="btns">
          <Btn s v={!archief ? 'p' : ''} onClick={() => setArchief(false)}>Open meldingen</Btn>
          <Btn s v={archief ? 'p' : ''} icon={Archive} onClick={() => setArchief(true)}>Afgehandeld (30 dagen)</Btn>
          <Btn s icon={ExternalLink} onClick={() => openUrl(d.url)}>Datto EDR openen</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        </div>
      </div>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <div className="db-tegels">
        {ERNST.map(([k, l]) => (
          <button key={k} type="button" className={'db-tegel' + (k === 'critical' && c[k] ? ' rood' : '') + (ernst === k ? ' on' : '')} onClick={() => setErnst(ernst === k ? '' : k)}>
            <ShieldAlert size={20} /><b>{c[k] || 0}</b><span>{l}</span></button>))}
        <div className="db-tegel" style={{ cursor: 'default' }}><Laptop size={20} /><b>{c.hosts || 0}</b><span>Apparaten met meldingen</span></div>
        <div className={'db-tegel' + (c.isolated ? ' rood' : '')} style={{ cursor: 'default' }}><Lock size={20} /><b>{c.isolated || 0}</b><span>Geïsoleerd</span></div>
      </div>
      <div className="headrow" style={{ margin: '4px 0 8px', flexWrap: 'wrap', gap: 8 }}>
        <div className="btns" style={{ alignItems: 'center' }}>
          <select value={ernst} onChange={(e) => setErnst(e.target.value)} style={{ width: 'auto' }}><option value="">Alle ernst</option>{ERNST.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {(d.orgs || []).length > 1 && <select value={org} onChange={(e) => setOrg(e.target.value)} style={{ width: 'auto', maxWidth: 240 }}>
            <option value="">Alle klanten (EDR-locaties)</option>{d.orgs.map((o) => <option key={o} value={o}>{o}</option>)}</select>}
          <select value={f.periode} onChange={(e) => zetF('periode', e.target.value)} style={{ width: 'auto' }}>{PERIODE.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {soorten.length > 1 && <select value={f.soort} onChange={(e) => zetF('soort', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle soorten</option>{soorten.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {vlaggen.length > 0 && <select value={f.vlag} onChange={(e) => zetF('vlag', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle vlaggen</option>{vlaggen.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {gebruikers.length > 1 && <select value={f.gebruiker} onChange={(e) => zetF('gebruiker', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle gebruikers</option>{gebruikers.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          {apparaten.length > 1 && <select value={f.apparaat} onChange={(e) => zetF('apparaat', e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle apparaten</option>{apparaten.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
          <select value={f.rmm} onChange={(e) => zetF('rmm', e.target.value)} style={{ width: 'auto' }}><option value="">In en buiten Datto RMM</option><option value="ja">Alleen in Datto RMM</option><option value="nee">Niet in Datto RMM</option></select>
          <select value={f.iso} onChange={(e) => zetF('iso', e.target.value)} style={{ width: 'auto' }}><option value="">Geïsoleerd of niet</option><option value="ja">Alleen geïsoleerd</option><option value="nee">Niet geïsoleerd</option></select>
          <select value={f.sorteer} onChange={(e) => zetF('sorteer', e.target.value)} style={{ width: 'auto' }} aria-label="Sorteren">{SORTEER.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {filtersAan > 0 && <button type="button" className="linkknop" onClick={() => { setF((o) => ({ periode: '', soort: '', vlag: '', gebruiker: '', apparaat: '', rmm: '', iso: '', sorteer: o.sorteer })); setOrg(''); setErnst(''); }}>Filters wissen ({filtersAan})</button>}
        </div>
        <div style={{ width: 320 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek melding, computer, klant, bestand, hash, gebruiker..." /></div>
      </div>
      <div className="sd-twee">
        <div>
          <div className="sdq-bulk">
            <AllesVink ids={lijst.map((a) => a.id)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
            {sel.length > 0 && <><b>{sel.length} gekozen</b>
              {archief ? <Btn s icon={RotateCcw} onClick={() => afhandelen(sel, true)}>Weer openzetten</Btn>
                : <Btn s v="p" icon={CheckCircle2} onClick={() => afhandelen(sel)}>Afhandelen</Btn>}</>}
          </div>
          <div className="sdq-lijst">
            {lijst.map((a) => (
              <div key={a.id} className={'sdq-rij edr-rij' + (open === a.id ? ' gekozen' : '') + ` edr-${a.severity}`} onClick={() => setOpen(a.id)}>
                <input type="checkbox" checked={sel.includes(a.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel((s) => (e.target.checked ? [...s, a.id] : s.filter((x) => x !== a.id)))} />
                <div className="sdq-hoofd">
                  <div className="sdq-titel"><Chip k={KLEUR[a.severity]}>{a.severityLabel}</Chip> {titelVan(a)}</div>
                  <div className="sdq-meta">
                    <b>{a.hostname || 'onbekend apparaat'}</b>{a.org && <span>{a.org}</span>}<span>{a.created}</span>
                    {a.user && <span>{a.user}</span>}{a.flag && <Chip k="mu">{a.flag}</Chip>}{a.score != null && a.score !== '' && <span>score {a.score}</span>}
                    {a.isolated && <Chip k="r"><Lock size={11} /> geïsoleerd</Chip>}
                    {a.rmm ? <Chip k="g" title={`In Datto RMM: ${a.rmm.site}`}><MonitorSmartphone size={11} /> Datto RMM</Chip> : <Chip k="mu" title="Geen apparaat met deze naam in Datto RMM">niet in RMM</Chip>}
                  </div>
                  {(a.path || a.process) && <div className="sdq-tekst" style={{ marginTop: 2 }}>{a.path || a.process}</div>}
                </div>
              </div>))}
            {!lijst.length && <div className="hint" style={{ padding: 14 }}>{archief ? 'Geen afgehandelde meldingen in de laatste 30 dagen.' : (d.alerts || []).length ? 'Geen meldingen in deze selectie.' : 'Geen open meldingen. Mooi zo.'}</div>}
          </div>
        </div>
        <div>{open ? <AlertDetail key={open} id={open} onKlaar={() => { setOpen(null); laad(true); }} onWijzig={() => laad(true)} openApparaat={openApparaat} />
          : <div className="hint" style={{ padding: 20 }}><ShieldAlert size={16} /> Kies een melding voor de details en acties.</div>}</div>
      </div>
    </div>);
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
      <div className="headrow" style={{ marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
        <div className="m"><h2 style={{ margin: 0 }}>Datto EDR · Analyse</h2><div className="hint" style={{ margin: 0 }}>Waar komen de meldingen vandaan? Klik in een lijst om te filteren; klik een melding om hem te openen.</div></div>
        <Check checked={archief} onChange={setArchief}>Ook afgehandelde (30 dagen)</Check>
      </div>
      {kop}
      {!d ? <Loading text="Meldingen ophalen..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <Analyse items={items} velden={velden} ernsten={[['critical', 'Kritiek', 'rd', 'r'], ['high', 'Hoog', 'or', 'o'], ['medium', 'Middel', 'hd', 'b'], ['low', 'Laag', 'mu2', 'mu']]}
          naamVan={titelVan} onOpen={(a) => (a.stand === 'Open' ? naarMelding(a.id) : toast('Deze melding is al afgehandeld.'))} csvNaam="edr-analyse.csv" />
      </>}
    </div>);
}

function Afhandelen({ n, tickets = [], close }) {
  const [note, setNote] = useState('');
  const [sluit, setSluit] = useState(() => tickets.filter((t) => t.match).map((t) => t.id));
  const [min, setMin] = useState(15);
  return (
    <>
      <h3><CheckCircle2 size={18} style={{ verticalAlign: -3 }} /> {n === 1 ? 'Melding afhandelen' : `${n} meldingen afhandelen`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>De melding wordt in Datto EDR afgehandeld (gearchiveerd). Schrijf kort wat je hebt beoordeeld of gedaan.</div>
      <label className="f">Wat is er gedaan / beoordeeld?</label>
      <><textarea rows={4} autoFocus value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. Onschuldig: bekende tool van de klant. Of: proces beëindigd, bestand verwijderd, scan schoon." /><Schrijfhulp tekst={note} soort={'notitie'} titel={''} onVervang={setNote} /></>
      {tickets.length > 0 && <>
        <label className="f">Autotask-tickets van deze melding ook afronden (Complete, oplossing = de tekst hierboven)</label>
        {tickets.map((t) => <Check key={t.id} checked={sluit.includes(t.id)} onChange={(v) => setSluit((s) => (v ? [...s, t.id] : s.filter((x) => x !== t.id)))}>{`${t.number} ${t.title}${t.status ? ` (${t.status})` : ''}`}</Check>)}
        {sluit.length > 0 && <div className="btns" style={{ alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Tijd per ticket</span>
          <select value={min} onChange={(e) => setMin(+e.target.value)} style={{ width: 'auto' }}>{[15, 30, 45, 60, 90, 120].map((m) => <option key={m} value={m}>{m} min</option>)}</select></div>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={sluit.length > 0 && note.trim().length < 5} onClick={() => close({ note: note.trim(), closeTickets: sluit, minutes: min })}>Afhandelen</button></div>
    </>);
}

function AlertDetail({ id, onKlaar, onWijzig, openApparaat }) {
  const [d, setD] = useState(null);
  const [alles, setAlles] = useState(false);
  const laad = () => api('edr.alert', { id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading text="Melding ophalen..." /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const a = d.alert;
  const g = d.agent || {};
  const isolatie = !!g.isolated;
  const kanIsoleren = (d.actions || []).some((e) => e.name === ISOLEER);
  const kanHerstel = (d.actions || []).some((e) => e.name === HERSTEL);
  const overige = (d.actions || []).filter((e) => e.name !== ISOLEER && e.name !== HERSTEL);
  const ticketId = (d.tickets.find((t) => t.match) || d.tickets[0] || {}).id || null;
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b style={{ wordBreak: 'break-all' }}>{w}</b></div> : null);
  const afhandelen = async () => {
    const r = await openModal((close) => <Afhandelen n={1} tickets={d.tickets} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids: [a.id], ...r, ticketId }, { msg: 'Melding afhandelen...' });
    if (x && !x.errors.length) { toast(`Melding afgehandeld${x.tickets?.ok ? ` en ${x.tickets.ok} ticket(s) afgerond` : ''}.`, 'g'); onKlaar(); }
    else if (x) toast(x.errors.join('; '), 'e');
  };
  const actie = async (naam, args = {}) => { if (await responsActie(a.hostname, naam, args, ticketId)) { laad(); onWijzig(); } };
  const overig = async () => {
    const r = await openModal((close) => <ActieKiezen lijst={overige} alert={a} close={close} />, { wide: true });
    if (r) actie(r.name, r.args);
  };
  const meekijken = () => import('./Rmm.jsx').then((m) => m.meekijkenApparaat({ uid: d.rmm.uid, name: d.rmm.name }));
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0 }}>{titelVan(a)}</h3><Chip k={KLEUR[a.severity]}>{a.severityLabel}</Chip></div>
      <div className="hint">{a.created}{a.type ? ` · ${a.type}` : ''}{a.score != null ? ` · dreigingsscore ${a.score}` : ''}{a.archived ? ' · afgehandeld' : ''}</div>
      {a.description && <div className="sdq-tekst" style={{ whiteSpace: 'pre-wrap' }}>{a.description}</div>}
      <div style={{ marginTop: 8 }}>
        {rij('Bestand / pad', a.path)}{rij('Proces', a.process)}{rij('Gebruiker', a.user)}{rij('SHA1', a.sha1)}
      </div>

      <div className="edr-blok">
        <div className="headrow" style={{ margin: 0 }}><b><Laptop size={15} style={{ verticalAlign: -2 }} /> {a.hostname || 'Onbekend apparaat'}</b>
          {isolatie ? <Chip k="r"><Lock size={11} /> geïsoleerd</Chip> : g.id ? <Chip k={g.active ? 'g' : 'mu'}>{g.active ? 'agent actief' : 'agent offline'}</Chip> : <Chip k="mu">geen agent gevonden</Chip>}</div>
        <div style={{ marginTop: 4 }}>
          {rij('Klant', d.company?.name || a.org || d.rmm?.site)}{rij('Besturingssysteem', g.os)}{rij('IP', g.ip)}{rij('Laatst gezien (EDR)', g.lastSeen)}
          {rij('Datto RMM', d.rmm ? `${d.rmm.site} · ${d.rmm.online ? 'online' : 'offline'}` : 'niet gevonden in Datto RMM')}
        </div>
        <div className="btns" style={{ marginTop: 8 }}>
          {!isolatie && kanIsoleren && <Btn s v="d" icon={Lock} onClick={() => actie(ISOLEER)}>Isoleren</Btn>}
          {(isolatie || !kanIsoleren) && kanHerstel && <Btn s icon={Unlock} onClick={() => actie(HERSTEL)}>Isolatie opheffen</Btn>}
          {overige.length > 0 && <Btn s icon={Zap} onClick={overig}>Andere respons-actie</Btn>}
          <Btn s icon={ShieldOff} onClick={() => openModal((close) => <ExclusieMaken hostname={a.hostname} alert={a} close={close} />, { wide: true })} title="Vals alarm: Datto AV dit bestand, proces of deze hash voortaan laten overslaan">Exclusion maken</Btn>
          {a.hostname && openApparaat && <Btn s icon={Laptop} onClick={() => openApparaat(a.hostname)}>Apparaat in EDR</Btn>}
          {d.rmm && <Btn s icon={MonitorSmartphone} onClick={() => naarDatto(d.rmm.name)}>Openen in Datto RMM</Btn>}
          {d.rmm && <Btn s icon={MonitorPlay} onClick={meekijken} disabled={!d.rmm.online}>Meekijken</Btn>}
          {d.company && <Btn s icon={Building2} {...naast('bedrijf', d.company.id)} onClick={() => openBedrijf(d.company.id)}>Bedrijf</Btn>}
        </div>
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
          : <Btn v="p" icon={CheckCircle2} onClick={afhandelen}>Afhandelen</Btn>}
        <Btn icon={ExternalLink} onClick={() => openUrl(d.url)}>Openen in Datto EDR</Btn>
      </div>
      {d.fields?.length > 0 && <>
        <button type="button" className="linkknop" style={{ marginTop: 10 }} onClick={() => setAlles(!alles)}>{alles ? <ChevronDown size={13} /> : <ChevronRight size={13} />} Alle gegevens van Datto EDR</button>
        {alles && <div className="edr-velden">{d.fields.map((f) => <div key={f.k} className="mk-rij"><span>{f.k}</span><b style={{ wordBreak: 'break-all', fontWeight: 500 }}>{f.v}</b></div>)}</div>}
      </>}
    </div>);
}

function ActieKiezen({ lijst, alert, close }) {
  const [kies, setKies] = useState(null);
  const [args, setArgs] = useState({});
  const voorinvullen = (e) => {
    const v = {};
    (e.args || []).forEach((k) => { v[k] = /path|file|bestand/i.test(k) ? alert.path : /process|proces|pid/i.test(k) ? alert.process.split(' ')[0] : ''; });
    setKies(e); setArgs(v);
  };
  return (
    <>
      <h3><Zap size={18} style={{ verticalAlign: -3 }} /> Respons-actie op {alert.hostname}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Dit zijn de respons-acties die in jullie Datto EDR-omgeving actief zijn.</div>
      <div className="list" style={{ maxHeight: 300 }}>{lijst.map((e) => (
        <div key={e.id} className={'li' + (kies?.id === e.id ? ' on' : '')} onClick={() => voorinvullen(e)}>
          <ShieldCheck size={15} /><span className="m"><b>{e.name}</b>{e.description && <small>{e.description}</small>}</span></div>))}</div>
      {kies && (kies.args || []).map((k) => (
        <div key={k}><label className="f">{k}</label><input value={args[k] || ''} onChange={(ev) => setArgs({ ...args, [k]: ev.target.value })} style={{ width: '100%' }} /></div>))}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!kies} onClick={() => close({ name: kies.name, args })}>Uitvoeren</button></div>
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
      <div className="headrow" style={{ marginBottom: 8 }}><div className="m"><h2 style={{ margin: 0 }}>Datto EDR</h2>
        <div className="hint" style={{ margin: 0 }}>Per klant (locatie in Datto EDR) de apparaten met een EDR-agent. Bijgewerkt {d.at}.</div></div>
        <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></div>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <div className="db-tegels">
        <div className="db-tegel" style={{ cursor: 'default' }}><Building2 size={20} /><b>{c.klanten || 0}</b><span>Klanten</span></div>
        <div className="db-tegel" style={{ cursor: 'default' }}><Laptop size={20} /><b>{c.devices || 0}</b><span>Apparaten</span>{c.offline ? <small>{c.offline} agent offline</small> : null}</div>
        <button type="button" className={'db-tegel' + (c.withAlerts ? ' rood' : '') + (alleenMeldingen ? ' on' : '')} onClick={() => setAlleenMeldingen(!alleenMeldingen)}>
          <ShieldAlert size={20} /><b>{c.withAlerts || 0}</b><span>Met open meldingen</span><small>{alleenMeldingen ? 'alleen deze getoond' : 'klik: alleen deze'}</small></button>
        <div className={'db-tegel' + (c.isolated ? ' rood' : '')} style={{ cursor: 'default' }}><Lock size={20} /><b>{c.isolated || 0}</b><span>Geïsoleerd</span></div>
      </div>
      <div className="sd-twee">
        <div>
          <SearchBox value={q} onChange={setQ} placeholder="Zoek computer, klant, IP of besturingssysteem..." />
          <div className="btns" style={{ alignItems: 'center', marginTop: 6 }}>
            <span className="hint" style={{ margin: 0 }}>Licentie:</span>
            {[['', 'alle'], ['zonderedr', 'zonder EDR'], ['zonderav', 'zonder AV'], ['geen', 'zonder licentie']].map(([k, l]) => <Btn key={k} s v={licFilter === k ? 'p' : ''} onClick={() => setLicFilter(k)}>{l}</Btn>)}
          </div>
          <div className="btns sdq-bulk" style={{ alignItems: 'center', marginTop: 6 }}>
            <AllesVink ids={lijst.filter((x) => x.id).map((x) => x.id)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
            {sel.length > 0 && <><b>{sel.length} gekozen</b>
              <Btn s v="p" icon={ShieldCheck} onClick={async () => { if (await licentiesWijzigen(sel, true)) { setSel([]); laad(true); } }}>Licentie toevoegen</Btn>
              <Btn s icon={ShieldOff} onClick={async () => { if (await licentiesWijzigen(sel, false)) { setSel([]); laad(true); } }}>Licentie weghalen</Btn>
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
                    <div key={x.id || x.hostname} className={'li' + (gekozen && gekozen.toLowerCase() === x.hostname.toLowerCase() ? ' on' : '')} onClick={() => setGekozen(x.hostname)}>
                      <input type="checkbox" checked={sel.includes(x.id)} disabled={!x.id} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel((s) => (e.target.checked ? [...s, x.id] : s.filter((y) => y !== x.id)))} />
                      <Laptop size={15} /><span className="m"><b>{x.hostname}</b><div className="hint" style={{ margin: 0 }}>{[x.os, x.ip, x.lastSeen && `laatst ${x.lastSeen}`].filter(Boolean).join(' · ')}</div></span>
                      <LicChips l={x.licenses} />
                      {x.isolated && <Chip k="r"><Lock size={11} /> geïsoleerd</Chip>}
                      {x.open > 0 && <Chip k={KLEUR[x.worst] || 'o'}>{x.open}</Chip>}
                      {x.rmm ? <Chip k="g" title="Ook in Datto RMM">RMM</Chip> : null}
                      {!x.active && <Chip k="mu">offline</Chip>}
                    </div>))}</div>}
                </div>);
            })}
            {!namen.length && <div className="hint" style={{ padding: 10 }}>Geen apparaten gevonden.</div>}
          </div>
        </div>
        <div>{gekozen ? <ApparaatDetail key={gekozen} hostname={gekozen} naarMelding={naarMelding} onWijzig={() => laad(true)} />
          : <div className="hint" style={{ padding: 20 }}><Laptop size={16} /> Kies een apparaat.</div>}</div>
      </div>
    </div>);
}

function ApparaatDetail({ hostname, naarMelding, onWijzig }) {
  const [d, setD] = useState(null);
  const laad = () => api('edr.apparaat', { hostname, full: true }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, [hostname]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading text="Apparaat ophalen..." /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const g = d.agent || {};
  const naam = d.hostname || hostname;
  const kanIsoleren = (d.actions || []).some((e) => e.name === ISOLEER);
  const kanHerstel = (d.actions || []).some((e) => e.name === HERSTEL);
  const overige = (d.actions || []).filter((e) => e.name !== ISOLEER && e.name !== HERSTEL);
  const actie = async (n, args = {}) => { if (await responsActie(naam, n, args)) { laad(); onWijzig(); } };
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b>{w}</b></div> : null);
  const meekijken = () => import('./Rmm.jsx').then((m) => m.meekijkenApparaat({ uid: d.rmm.uid, name: d.rmm.name }));
  const afhandelen = async (ids) => {   // meldingen van dit apparaat direct afhandelen (zonder eerst naar Meldingen te gaan)
    const r = await openModal((close) => <Afhandelen n={ids.length} tickets={d.tickets || []} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('edr.afhandelen', { ids, ...r }, { msg: ids.length > 1 ? `${ids.length} meldingen afhandelen...` : 'Melding afhandelen...' });
    if (x && !x.errors.length) { toast(`${ids.length > 1 ? `${ids.length} meldingen` : 'Melding'} afgehandeld${x.tickets?.ok ? ` en ${x.tickets.ok} ticket(s) afgerond` : ''}.`, 'g'); laad(); onWijzig(); }
    else if (x) toast(x.errors.join('; '), 'e');
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0, display: 'flex', gap: 8, alignItems: 'center' }}><Laptop size={18} />{naam}</h3>
        {g.isolated ? <Chip k="r"><Lock size={11} /> geïsoleerd</Chip> : g.id ? <Chip k={g.active ? 'g' : 'mu'}>{g.active ? 'agent actief' : 'agent offline'}</Chip> : <Chip k="mu">geen EDR-agent</Chip>}</div>
      <div style={{ marginTop: 8 }}>
        {rij('Klant (EDR-locatie)', d.klant)}{rij('Autotask-bedrijf', d.company?.name)}{rij('Besturingssysteem', g.os)}{rij('IP', g.ip)}
        {rij('Laatst gezien (EDR)', g.lastSeen)}{rij('Agentversie', g.version)}
        {g.id && <div className="mk-rij"><span>Licenties</span><b><LicChips l={g.licenses} />{g.licenses && g.licenses.edr == null && g.licenses.av == null && <span className="hint" style={{ margin: 0 }}>niet af te leiden</span>}</b></div>}
        {rij('Datto RMM', d.rmm ? `${d.rmm.site} · ${d.rmm.online ? 'online' : 'offline'}` : 'niet gevonden in Datto RMM')}
      </div>
      <div className="btns" style={{ marginTop: 10 }}>
        {d.rmm && <Btn s v="p" icon={MonitorSmartphone} onClick={() => naarDatto(d.rmm.name)}>Openen in Datto RMM</Btn>}
        {d.rmm && <Btn s icon={MonitorPlay} disabled={!d.rmm.online} onClick={meekijken}>Meekijken</Btn>}
        {d.company && <Btn s icon={Building2} {...naast('bedrijf', d.company.id)} onClick={() => openBedrijf(d.company.id)}>Bedrijf</Btn>}
        {!g.isolated && kanIsoleren && g.id && <Btn s v="d" icon={Lock} onClick={() => actie(ISOLEER)}>Isoleren</Btn>}
        {(g.isolated || !kanIsoleren) && kanHerstel && g.id && <Btn s icon={Unlock} onClick={() => actie(HERSTEL)}>Isolatie opheffen</Btn>}
        {overige.length > 0 && g.id && <Btn s icon={Zap} onClick={async () => {
          const r = await openModal((close) => <ActieKiezen lijst={overige} alert={{ hostname: naam, path: '', process: '' }} close={close} />, { wide: true });
          if (r) actie(r.name, r.args);
        }}>Andere respons-actie</Btn>}
        {g.id && <Btn s icon={ShieldCheck} onClick={async () => { if (await licentiesWijzigen([g.id], true)) { laad(); onWijzig(); } }}>Licentie toevoegen</Btn>}
        {g.id && <Btn s icon={ShieldOff} onClick={async () => { if (await licentiesWijzigen([g.id], false)) { laad(); onWijzig(); } }}>Licentie weghalen</Btn>}
        {g.id && <Btn s icon={ShieldOff} onClick={() => openModal((close) => <ExclusieMaken hostname={naam} close={close} />, { wide: true })}>Exclusion maken</Btn>}
        <Btn s icon={ExternalLink} onClick={() => openUrl(d.url)}>Datto EDR openen</Btn>
      </div>
      <div className="edr-blok">
        <div className="headrow" style={{ margin: 0 }}><b><ShieldAlert size={15} style={{ verticalAlign: -2 }} /> Open meldingen ({d.open})</b>
          {d.alerts.length > 1 && <Btn s v="p" icon={CheckCircle2} onClick={() => afhandelen(d.alerts.map((a) => a.id))}>Alle {d.alerts.length} afhandelen</Btn>}</div>
        {d.alerts.length ? d.alerts.map((a) => (
          <div key={a.id} className="db-regel">
            <span className="m" role="button" style={{ cursor: 'pointer' }} onClick={() => naarMelding(a.id)} title="Melding openen (details, tickets, respons-acties)">
              <b>{titelVan(a)}</b><small>{[a.created, a.path || a.process].filter(Boolean).join(' · ')}</small></span>
            <Chip k={KLEUR[a.severity]}>{a.severityLabel}</Chip>
            <Btn s icon={CheckCircle2} onClick={() => afhandelen([a.id])}>Afhandelen</Btn></div>))
          : <div className="hint" style={{ margin: '4px 0' }}>Geen open meldingen voor dit apparaat.</div>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- in Datto RMM (apparaatdetail): EDR van dezelfde computer
export function EdrBlok({ hostname }) {
  const [d, setD] = useState(null);
  const laad = () => api('edr.apparaat', { hostname }, { quiet: true }).then(setD).catch(() => setD(null));
  useEffect(() => { setD(null); if (hostname) laad(); }, [hostname]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || d.configured === false) return null;
  const g = d.agent;
  return (
    <div className="edr-blok">
      <div className="headrow" style={{ margin: 0 }}><b><ShieldAlert size={15} style={{ verticalAlign: -2 }} /> Datto EDR</b>
        {!g ? <Chip k="mu">geen EDR-agent</Chip> : g.isolated ? <Chip k="r"><Lock size={11} /> geïsoleerd</Chip> : <Chip k={g.active ? 'g' : 'mu'}>{g.active ? 'agent actief' : 'agent offline'}</Chip>}</div>
      {g && <div className="hint" style={{ margin: '2px 0' }}>Laatst gezien {g.lastSeen || '-'}{g.version ? ` · agent ${g.version}` : ''}</div>}
      <div style={{ margin: '4px 0' }}>{d.open ? <Chip k={KLEUR[d.worst] || 'o'}>{d.open} open melding(en)</Chip> : <span className="hint" style={{ margin: 0 }}>Geen open meldingen.</span>}</div>
      {d.alerts.slice(0, 3).map((a) => <div key={a.id} className="hint" style={{ margin: 0 }}>· {a.severityLabel}: {titelVan(a)} ({a.created})</div>)}
      <div className="btns" style={{ marginTop: 6 }}>
        <Btn s icon={ShieldAlert} onClick={() => naarEdr(hostname)}>Openen in Datto EDR</Btn>
        {g && !g.isolated && <Btn s v="d" icon={Lock} onClick={async () => { if (await responsActie(g.hostname, ISOLEER)) laad(); }}>Isoleren</Btn>}
        {g && g.isolated && <Btn s icon={Unlock} onClick={async () => { if (await responsActie(g.hostname, HERSTEL)) laad(); }}>Isolatie opheffen</Btn>}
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
      {s.configured ? <div className="btns" style={{ alignItems: 'center' }}><Chip k="g">gekoppeld</Chip><span className="hint" style={{ margin: 0 }}>{s.url}</span>{s.admin && <Btn s onClick={weg}>Ontkoppelen</Btn>}</div>
        : !s.admin ? <Msg kind="info">Alleen de app-beheerder kan Datto EDR koppelen.</Msg> : (
          <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div><label className="f">Adres van de omgeving</label><input value={v.url} onChange={(e) => setV({ ...v, url: e.target.value })} placeholder="https://jouwbedrijf.infocyte.com" style={{ width: 300 }} /></div>
            <div><label className="f">API-token</label><input type="password" value={v.token} onChange={(e) => setV({ ...v, token: e.target.value })} style={{ width: 300 }} autoComplete="off" /></div>
            <Btn v="p" icon={CheckCircle2} disabled={!v.url || v.token.length < 20} onClick={bewaar}>Koppelen</Btn>
          </div>)}
    </div>);
}
