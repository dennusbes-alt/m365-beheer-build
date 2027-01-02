// Datto RMM: apparaten zoeken (ook op de ingelogde gebruiker), basisinformatie, en meekijken via web remote.
// Meekijken gaat op een ticket (bestaand of nieuw), of bij uitzondering zonder ticket (geen tijd, wel in het logboek); de tijd van de sessie wordt geboekt (per kwartier naar boven) met een
// omschrijving van de medewerker, daarna afronden of open laten.
import { useEffect, useState } from 'react';
import { CloudUpload, UserRound, Activity, BellRing, Cog, Database, Download, ListTree, FolderOpen, MonitorUp, SquareTerminal, Terminal, Building2, CheckCircle2, ChevronDown, Clock, KeyRound, ChevronRight, ExternalLink, Laptop, MonitorPlay, Pencil, Play, Printer, Trash2, RotateCcw, MonitorSmartphone, Search, Server, Ticket, UserPlus, Wifi, WifiOff, SearchX, Zap, Network, PieChart, BadgeCheck, SlidersHorizontal, Table2, X } from 'lucide-react';
import { act, api, lees, rust } from './api.js';
import { ContactSnel } from './Contact.jsx';
import { pcBackup } from './PcBackup.jsx';
import { componentUitvoeren, hernoemen, justdataAccount, uitRmm, verplaatsen } from './DattoJobs.jsx';
import { naarM365, useM365 } from './koppelingen.js';
import { Goedkeuren, InfoBlok, INFO_TABS, KlantBeleid } from './RmmInfo.jsx';
import { Meldingen, MeldingenBlok, patchNu } from './RmmMeldingen.jsx';
import { printerToevoegen } from './PrintersApparaat.jsx';
import { ApparaatKiezer } from './Apparaatkiezer.jsx';
import { openConsole, useConsole } from './consoleKnop.js';
import { doorgeven, naast, openBedrijf, startTab } from './store.jsx';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { openAgent } from './Agent.jsx';
import { Btn, Chip, Loading, SearchBox, Leeg, SubNav, Vernieuw, MeerMenu, csv } from './ui.jsx';

// ---------------------------------------------------------------- lopende sessies (balk onderin, ook als je verder werkt)
// Alleen LOPENDE sessies; de backend is de bron (rmm.sessies). Klaar (knop of venster dicht) = sessie weg en de tijd staat op de timer
// van het ticket (de enige tijdregistratie): boeken gaat via de timerstrook bovenin, nooit via een eigen venster.
let lijstNu = [];
const luisteraars = new Set();
const meld = (l) => { lijstNu = l; luisteraars.forEach((f) => f(l)); };

function klaarMelding(k) {
  if (!k) return;
  if (k.noTicket) toast(`Meekijken op ${k.device} beëindigd (zonder ticket, geen tijd).`, 'g');
  else if (k.timer === 'weg') toast(`Meekijken op ${k.device} beëindigd na minder dan een minuut: er is geen tijd te boeken.`, 'g');
  else if (!k.timer) toast(`Meekijken op ${k.device} klaar.`, 'g');
  else toast(`Meekijken op ${k.device} klaar. De tijd staat op de timer van ticket ${k.ticketNumber} (op pauze): boek hem bovenin of werk verder.`, 'g');
}

async function verversSessies() {
  try {
    const r = await api('rmm.sessies', {}, { quiet: true, achter: true, nobusy: true });
    (r.klaar || []).forEach(klaarMelding);
    meld(r.items || []);
  } catch { /* backend even niet bereikbaar: volgende keer */ }
}

function sessieGestart(s) { meld([...lijstNu.filter((x) => x.id !== s.id), { ...s, minutes: 0 }]); }

export function MeekijkBalk() {
  const [lijst, setLijst] = useState(lijstNu);
  useEffect(() => { luisteraars.add(setLijst); verversSessies(); return () => luisteraars.delete(setLijst); }, []);
  useEffect(() => {
    if (!lijst.length) return undefined;
    const t = setInterval(verversSessies, 3000);
    return () => clearInterval(t);
  }, [lijst.length]);
  const klaar = async (id) => {
    meld(lijstNu.filter((x) => x.id !== id));   // direct uit beeld
    const r = await act('rmm.sessie.stop', { id }, { nobusy: true, quiet: true });
    klaarMelding(r?.klaar);
  };
  if (!lijst.length) return null;
  return (
    <div className="mk-balk">
      {lijst.map((s) => (
        <div key={s.id} className="mk-sessie">
          <MonitorPlay size={16} /><span><b>Meekijken</b> {s.device} · {s.noTicket ? `zonder ticket · ${Math.floor(s.minutes || 0)} min`
            : s.timerMin == null ? `ticket ${s.ticketNumber} · ${Math.floor(s.minutes || 0)} min`
              : `ticket ${s.ticketNumber} · timer ${Math.floor(s.timerMin)} min${s.timerLoopt ? '' : ' (gepauzeerd: je werkt nu aan een ander ticket)'}`}</span>
          {s.window && <Btn s icon={ExternalLink} onClick={async () => { const r = await act('rmm.sessie.browser', { id: s.id }, { nobusy: true, quiet: true }); if (r) { meld(lijstNu.map((x) => (x.id === s.id ? { ...x, window: false } : x))); toast('Verder in je browser. Klik hier op Klaar als je klaar bent.', 'g'); } }}
            title="Web remote in Edge/Chrome openen: veel vloeiender; de tijd loopt door">In browser openen</Btn>}
          <Btn s icon={RotateCcw} onClick={() => act('rmm.sessie.opnieuw', { id: s.id }, { nobusy: true, quiet: true })} title="Web remote van deze pc opnieuw openen (bijv. na inloggen bij Datto)">Web remote opnieuw</Btn>
          <Btn s v="p" icon={CheckCircle2} onClick={() => klaar(s.id)} title="Meekijken beëindigen; de tijd staat op de timer van het ticket">Klaar</Btn>
        </div>))}
    </div>);
}

// Voorkeur per computer: web remote in de eigen browser (sneller) of in een venster van de app
export const inBrowser = () => { try { return localStorage.getItem('mk.browser') === '1'; } catch { return false; } };
const zetInBrowser = (aan) => { try { localStorage.setItem('mk.browser', aan ? '1' : '0'); } catch { /* geen opslag */ } };

export function BrowserKeuze() {
  const [aan, setAan] = useState(inBrowser());
  return (
    <label style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 13 }} title="Web remote opent dan in Edge/Chrome: veel vloeiender. De tijd boek je met Klaar in de balk onderin.">
      <input type="checkbox" checked={aan} onChange={(e) => { setAan(e.target.checked); zetInBrowser(e.target.checked); }} /> Altijd in mijn browser openen (sneller)</label>);
}

// Console (PowerShell / CMD) op een computer: vanaf een apparaat eerst het ticket, vanaf een ticket eerst het apparaat
export async function consoleApparaat(device, shell) {
  const d = await api('rmm.apparaat', { uid: device.uid }, { quiet: true }).catch(() => ({ device, company: null }));
  const ticket = await openModal((close) => <TicketKiezen d={d} close={close} wat="Console" />, { wide: true });
  if (ticket) openConsole(d.device || device, shell, ticket.geen ? null : ticket);
}
export async function consoleTicket(t) {
  const r = await openModal((close) => <ApparaatKiezen t={t} close={close} console />, { xl: true });
  if (r) openConsole(r.dev, r.shell, { id: t.id, number: t.number, title: t.title, company: t.company });
}
export function ConsoleKnoppen({ x }) {
  const s = useConsole();
  if (!s || (!s.allowed && !s.directie)) return null;
  const mac = !!x.os && !/windows/i.test(x.os);
  const uit = !s.ready || mac || !x.online;
  const reden = mac ? 'Alleen voor Windows-computers' : !s.ready ? s.reason : !x.online ? 'Het apparaat is offline' : '';
  return <>{[['ps', 'PowerShell', Terminal], ['cmd', 'CMD', SquareTerminal], ['als', 'Als gebruiker', UserRound], ['taak', 'Taakbeheer', Activity], ['best', 'Bestanden', FolderOpen], ['rdp', 'Extern bureaublad', MonitorUp], ['svc', 'Services', Cog], ['reg', 'Register', Database], ['evt', 'Logboeken', ListTree], ['ruimte', 'Schijfruimte', PieChart], ['net', 'Netwerkscan', Network]].map(([k, l, I]) => <Btn key={k} icon={I} disabled={uit} onClick={() => consoleApparaat(x, k)} title={reden || (k === 'rdp' ? 'Extern bureaublad (RDP) naar deze server, in een Justdata-venster' : k === 'best' ? 'Verkenner van deze computer in de app: bladeren, uploaden en downloaden' : k === 'svc' ? 'Services van deze computer: bekijken, starten, stoppen, herstarten en opstarttype' : k === 'taak' ? 'Taakbeheer van deze computer: programma\'s stoppen, prestaties, opstarten en aangemelde gebruikers' : k === 'als' ? 'PowerShell en CMD als de aangemelde gebruiker, en een certificaat (PFX) bij die gebruiker zetten' : k === 'reg' ? 'Register van deze computer: lezen, bewerken, toevoegen en verwijderen' : `${l} als beheerder (SYSTEM) op deze computer, in een venster van de app`)}>{k === 'rdp' ? 'RDP' : l}</Btn>)}</>;
}

async function start(device, ticket) {
  // D15: offline = web remote werkt (nog) niet; wel waarschuwen voordat de timer gaat lopen
  if (device.online === false && !await ask(`${device.name} is offline. Web remote werkt pas als de computer weer online is; de timer van het ticket gaat wel lopen.\n\nToch openen?`, 'Toch openen')) return;
  const x = await act('rmm.sessie.start', ticket.geen
    ? { uid: device.uid, name: device.name, noTicket: true, company: ticket.company || '', browser: false }
    : { uid: device.uid, name: device.name, ticketId: ticket.id, ticketNumber: ticket.number, title: ticket.title, company: ticket.company || '', browser: false },
  { msg: 'Web remote openen...' });
  if (x) {
    sessieGestart(x.session);
    toast(x.session.window ? 'Meekijken gestart. Sluit het venster als je klaar bent; dan boek je de tijd.' : 'Web remote geopend in de browser. Klik onderin op Klaar als je klaar bent.', 'g');
  }
}

// ---------------------------------------------------------------- meekijken vanaf een apparaat: eerst het ticket
export async function meekijkenApparaat(device) {
  const d = await api('rmm.apparaat', { uid: device.uid }, { quiet: true }).catch(() => ({ device, company: null }));
  const ticket = await openModal((close) => <TicketKiezen d={d} close={close} />, { wide: true });
  if (ticket) await start(d.device || device, ticket);
}

function TicketKiezen({ d, close, wat = 'Meekijken' }) {
  const [bedrijf, setBedrijf] = useState(d.company);
  const [zoek, setZoek] = useState('');
  const [bedrijven, setBedrijven] = useState([]);
  const [tickets, setTickets] = useState(null);
  const [nieuw, setNieuw] = useState(false);
  const [contacten, setContacten] = useState([]);
  const [v, setV] = useState({ contactId: '', title: '', description: '' });
  const [nieuwContact, setNieuwContact] = useState(false);
  useEffect(() => {
    if (!bedrijf) return;
    api('at.tickets', { companyId: bedrijf.id, fresh: true }, { quiet: true }).then((r) => setTickets(r.tickets || [])).catch(() => setTickets([]));
    api('at.contacten', { companyId: bedrijf.id }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([]));
  }, [bedrijf]);
  useEffect(() => {
    if (bedrijf || zoek.trim().length < 2) { setBedrijven([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => setBedrijven(r.companies)).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [zoek, bedrijf]);
  const maak = async () => {
    const x = await act('rmm.ticket', { companyId: bedrijf.id, contactId: v.contactId ? +v.contactId : null, title: v.title.trim(), description: v.description.trim() }, { msg: 'Ticket aanmaken...' });
    if (x) close({ ...x.ticket, company: bedrijf.name });
  };
  const dev = d.device || {};
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><MonitorPlay size={18} />{wat} op {dev.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{dev.user ? `Ingelogd: ${dev.user} · ` : ''}{dev.site}. Kies het ticket waarop de tijd komt.</div>
      <label className="f">Bedrijf</label>
      {bedrijf ? <div className="btns" style={{ alignItems: 'center' }}><b>{bedrijf.name}</b>{d.company && <Chip k="g">uit Datto RMM</Chip>}
        <button className="linkknop" onClick={() => { setBedrijf(null); setTickets(null); }}>ander bedrijf</button></div> : <>
        <div className="ts-zoek"><Search size={14} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Zoek het bedrijf in Autotask..." /></div>
        <div style={{ display: 'grid', gap: 4, marginTop: 6 }}>{bedrijven.map((b) => <button key={b.id} type="button" className="ts-proj" onClick={() => setBedrijf(b)}><b>{b.name}</b></button>)}</div>
        {!d.company && <div className="hint">De Datto-site <b>{dev.site}</b> is niet aan een Autotask-bedrijf gekoppeld; kies het bedrijf.</div>}</>}
      {bedrijf && (nieuw ? (
        <div className="card" style={{ padding: 12, marginTop: 10 }}>
          <b>Nieuw ticket</b>
          <label className="f">Contactpersoon</label>
          {nieuwContact ? <ContactSnel bedrijf={bedrijf} onAnnuleer={() => setNieuwContact(false)}
            onKlaar={(c) => { setContacten((l) => [c, ...l.filter((x) => x.id !== c.id)]); setV((w) => ({ ...w, contactId: String(c.id) })); setNieuwContact(false); }} />
            : <div className="btns" style={{ alignItems: 'center', margin: 0 }}>
              <select value={v.contactId} onChange={(e) => setV({ ...v, contactId: e.target.value })} style={{ width: 'auto', minWidth: 260 }}>
                <option value="">Geen</option>{contacten.map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}</select>
              <Btn s icon={UserPlus} onClick={() => setNieuwContact(true)}>Nieuwe contactpersoon</Btn></div>}
          <label className="f">Onderwerp</label><input autoFocus value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} style={{ width: '100%' }} placeholder="Bijv. Printer installeren via meekijken" />
          <label className="f">Korte beschrijving</label><textarea rows={3} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} />
          <div className="btns" style={{ marginTop: 8 }}><Btn s onClick={() => setNieuw(false)}>Terug</Btn><Btn s v="p" icon={Ticket} disabled={!v.title.trim()} onClick={maak}>Ticket aanmaken en {wat === 'Meekijken' ? 'meekijken' : 'console openen'}</Btn></div>
        </div>) : <>
        <div className="headrow" style={{ margin: '12px 0 6px' }}><b>Bestaand ticket</b><Btn s v="p" icon={UserPlus} onClick={() => setNieuw(true)}>Nieuw ticket</Btn></div>
        {!tickets ? <Loading text="Open tickets ophalen..." /> : tickets.length ? (
          <div className="list" style={{ maxHeight: 260 }}>{tickets.map((t) => (
            <div key={t.id} className="li" onClick={() => close({ ...t, company: bedrijf.name })}><span className="m"><b>{t.number}</b> {t.title}</span>{t.status && <Chip>{t.status}</Chip>}</div>))}</div>
        ) : <div className="hint">Geen open tickets bij dit bedrijf. Maak een nieuw ticket.</div>}
      </>)}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn" onClick={() => close({ geen: true, company: bedrijf?.name || dev.site || '' })}
          title="Voor een enkele keer: er wordt geen tijd geboekt. Het komt wel in het logboek.">{wat === 'Meekijken' ? 'Zonder ticket meekijken' : 'Zonder ticket openen'}</button></div>
    </>);
}

// ---------------------------------------------------------------- meekijken vanuit een ticket: eerst het apparaat
export async function meekijkenTicket(t) {
  const dev = await openModal((close) => <ApparaatKiezen t={t} close={close} />, { xl: true });
  if (dev) await start(dev, t);
}

function ApparaatKiezen({ t, close, console: con = false }) {
  const [x, setX] = useState(null);
  const mac = x && x.os && !/windows/i.test(x.os);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{con ? <SquareTerminal size={18} /> : <MonitorPlay size={18} />}{con ? 'Console' : 'Meekijken'} voor ticket {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.title}{t.company ? ` · ${t.company}` : ''}. Kies de computer; de timer van het ticket loopt mee.</div>
      <ApparaatKiezer companyId={t.companyId ?? null} company={t.company} value={x} onChange={setX} onKies={con ? null : close} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        {con && [['ps', 'PowerShell', Terminal], ['cmd', 'CMD', SquareTerminal], ['als', 'Als gebruiker', UserRound], ['taak', 'Taakbeheer', Activity], ['best', 'Bestanden', FolderOpen], ['rdp', 'Extern bureaublad', MonitorUp], ['svc', 'Services', Cog], ['reg', 'Register', Database], ['evt', 'Logboeken', ListTree], ['ruimte', 'Schijfruimte', PieChart], ['net', 'Netwerkscan', Network]].map(([k, l, I]) => <button key={k} className="btn p" disabled={!x || !x.online || mac} title={mac ? 'Alleen voor Windows-computers' : x && !x.online ? 'Het apparaat is offline' : ''} onClick={() => close({ dev: x, shell: k })}><I size={15} /> {l}</button>)}
        {!con && <button className="btn p" disabled={!x} onClick={() => close(x)}><MonitorPlay size={15} /> {x ? `Meekijken op ${x.name}` : 'Meekijken'}{x && !x.online ? ' (offline)' : ''}</button>}</div>
    </>);
}

function ApparaatLijst({ lijst, onKies, gekozen, kaal, vink, onVink }) {
  if (!lijst.length) return <Leeg klein icon={SearchX} titel="Geen apparaten gevonden" uitleg="Zoek op computernaam, ingelogde gebruiker, klant of IP-adres. Staat een computer er niet bij, installeer dan de Datto-agent (Agent installeren)." />;
  return (
    <div className="list" style={kaal ? { border: 0, borderRadius: 0, margin: 0 } : { maxHeight: 420, marginTop: 6 }}>{lijst.map((x) => (
      <div key={x.uid} className={`li${gekozen === x.uid ? ' on' : ''}`} onClick={() => onKies(x)}>
        {onVink && <input type="checkbox" checked={vink.has(x.uid)} onClick={(e) => e.stopPropagation()} onChange={() => onVink([x.uid])} title="Selecteren (hernoemen of component uitvoeren voor meerdere tegelijk)" />}
        <span className={`mk-dev${x.online ? ' aan' : ''}`}>{x.type && /server/i.test(x.type) ? <Server size={15} /> : <Laptop size={15} />}</span>
        <span className="m"><b>{x.name}</b>{x.description && x.description !== x.name && <span title="Beschrijving in Datto RMM (bijv. locatie of van wie de laptop is)" style={{ marginLeft: 8, color: 'var(--navy)', fontWeight: 600 }}>{x.description}</span>}<div className="hint" style={{ margin: 0 }}>{[x.user, kaal ? '' : x.site, x.os].filter(Boolean).join(' · ')}</div></span>
        {kaal && <><span className="mk-ip in">{x.ip}</span><span className="mk-ip">{x.extIp}</span></>}
        {x.online ? <Chip k="g"><Wifi size={11} /> online</Chip> : <Chip k="mu" title={x.lastSeen ? `Laatst gezien ${x.lastSeen}` : ''}><WifiOff size={11} /> offline{x.seenDays > 0 ? ` · ${x.seenDays} d` : ''}</Chip>}
      </div>))}</div>);
}

// Per klant (Datto-site) uitklapbaar; bij zoeken klappen de klanten met treffers vanzelf open
function ApparaatGroepen({ lijst, zoekt, onKies, gekozen, vink, onVink }) {
  const [open, setOpen] = useState(() => new Set());
  const groepen = {};
  lijst.forEach((x) => { (groepen[x.site || 'Zonder klant'] = groepen[x.site || 'Zonder klant'] || []).push(x); });
  const namen = Object.keys(groepen).sort((a, b) => a.localeCompare(b, 'nl'));
  const allesOpen = zoekt && lijst.length <= 60;
  const wissel = (n) => setOpen((s) => { const t = new Set(s); if (t.has(n)) t.delete(n); else t.add(n); return t; });
  if (!lijst.length) return <Leeg klein icon={SearchX} titel="Geen apparaten gevonden" uitleg="Zoek op computernaam, ingelogde gebruiker, klant of IP-adres. Staat een computer er niet bij, installeer dan de Datto-agent (Agent installeren)." />;
  return (
    <>
      <div className="hint mk-telling">{namen.length} klant(en) · {lijst.length} apparaat/apparaten{zoekt ? ' gevonden' : ''}
        {!allesOpen && <> · <button className="linkknop" onClick={() => setOpen(open.size ? new Set() : new Set(namen))}>{open.size ? 'alles inklappen' : 'alles uitklappen'}</button></>}</div>
      <div className="mk-groepen">
        {namen.map((n) => {
          const g = groepen[n];
          const isOpen = allesOpen || open.has(n);
          const aan = g.filter((x) => x.online).length;
          return (
            <div key={n} className="mk-groep">
              <button type="button" className="mk-kop" onClick={() => wissel(n)}>
                {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                {onVink && <input type="checkbox" checked={g.every((x) => vink.has(x.uid))} onClick={(e) => e.stopPropagation()}
                  onChange={(e) => onVink(g.map((x) => x.uid), e.target.checked)} title="Alle apparaten van deze klant selecteren" />}
                <span className="mk-badge"><Building2 size={14} /></span><b className="mk-naam">{n}</b>
                <span className="mk-teller"><span className="mk-online"><i style={{ width: `${(aan * 100) / g.length}%` }} /></span>{aan}/{g.length} online</span>
              </button>
              {isOpen && <div className="mk-ipkop"><span>Computer</span><span className="mk-ip in">Intern IP</span><span className="mk-ip">Publiek IP</span><span className="st">Status</span></div>}
              {isOpen && <ApparaatLijst lijst={g} onKies={onKies} gekozen={gekozen} kaal vink={vink} onVink={onVink} />}
            </div>);
        })}
      </div>
    </>);
}

// Alle kolommen zoals in Datto zelf, met sorteren op elke kolom
const KOL = [['name', 'Computer'], ['extIp', 'Publiek IP'], ['ip', 'Intern IP'], ['site', 'Klant'], ['user', 'Gebruiker'], ['os', 'Besturingssysteem'], ['type', 'Soort'], ['av', 'Antivirus'], ['patchNL', 'Updates'], ['rebooted', 'Opgestart'], ['lastSeen', 'Laatst gezien'], ['created', 'Toegevoegd'], ['warranty', 'Garantie tot'], ['description', 'Omschrijving']];
const PATCH_NL = { FullyPatched: 'bijgewerkt', ApprovedPending: 'staan klaar', InstallError: 'mislukt', RebootRequired: 'herstart nodig', NoPolicy: 'geen beleid', NoData: 'nog onbekend' };
const AV_NL = { RunningAndUpToDate: 'actief en bijgewerkt', RunningAndNotUpToDate: 'actief, maar niet bijgewerkt', NotRunning: 'staat uit', NotDetected: 'niet gevonden' };
const DATUMS = ['rebooted', 'lastSeen', 'created', 'warranty'];
const sorteerw = (x, k) => { const w = String((k === 'patchNL' ? PATCH_NL[x.patch] || x.patch : x[k]) || ''); return DATUMS.includes(k) ? w.replace(/^(\d\d)-(\d\d)-(\d{4})/, '$3-$2-$1') : ['ip', 'extIp'].includes(k) ? w.split('.').map((n) => n.padStart(3, '0')).join('.') : w.toLowerCase(); };
function ApparaatTabel({ lijst, onKies, gekozen, vink, onVink }) {
  const [[k, r], setSort] = useState(['name', 1]);
  const [max, setMax] = useState(200);
  const rijen = [...lijst].sort((a, b) => { const x = sorteerw(a, k), y = sorteerw(b, k); return !x !== !y ? (x ? -1 : 1) : x.localeCompare(y, 'nl') * r; });
  if (!lijst.length) return <Leeg klein icon={SearchX} titel="Geen apparaten gevonden" />;
  const alles = lijst.every((x) => vink.has(x.uid));
  return <><div className="tbl rmm-tabel"><table className="vastkop"><thead><tr><th style={{ width: 30 }}><input type="checkbox" checked={alles} onChange={() => onVink(lijst.map((x) => x.uid), !alles)} title="Alles selecteren" /></th><th>Status</th>
    {KOL.map(([n, l]) => <th key={n} className="sorteer" onClick={() => setSort(([a, d]) => [n, a === n ? -d : 1])} title="Klik om te sorteren">{l}{k === n ? (r > 0 ? ' ▲' : ' ▼') : ''}</th>)}</tr></thead>
    <tbody>{rijen.slice(0, max).map((x) => <tr key={x.uid} className={`tegelklik${gekozen === x.uid ? ' on' : ''}`} onClick={() => onKies(x)}><td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={vink.has(x.uid)} onChange={() => onVink([x.uid])} /></td>
      <td>{x.online ? <Chip k="g">online</Chip> : <Chip k="mu">offline</Chip>}</td>{KOL.map(([n]) => <td key={n}>{n === 'name' ? <b>{x.name}</b> : n === 'patchNL' ? PATCH_NL[x.patch] || x.patch : x[n]}</td>)}</tr>)}</tbody></table></div>
    {rijen.length > max && <div className="hint">{max} van {rijen.length} getoond. <button type="button" className="linkknop" onClick={() => setMax(max + 500)}>Meer tonen</button></div>}</>;
}
const exportAlles = (lijst) => csv(`datto-apparaten-${new Date().toISOString().slice(0, 10)}.csv`, [['Status', ...KOL.map(([, l]) => l)], ...lijst.map((x) => [x.online ? 'online' : 'offline', ...KOL.map(([n]) => (n === 'patchNL' ? PATCH_NL[x.patch] || x.patch : x[n]) || '')])]);

// Alleen bruikbaar als de klant en het apparaat in Microsoft 365 staan; anders grijs met de reden
function IntuneKnop({ x, bedrijf }) {
  const m = useM365({ companyId: bedrijf?.id, company: bedrijf?.name || x.site, device: x.name });
  return <Btn icon={MonitorSmartphone} disabled={!m?.deviceOk} onClick={() => naarM365({ companyId: bedrijf?.id, company: bedrijf?.name || x.site, view: 'apparaten', zoek: { soort: 'device', q: x.name } })}
    title={m?.deviceOk ? 'Hetzelfde apparaat in Intune (Microsoft 365): BitLocker, compliance, wissen, Autopilot' : m?.reason || 'Controleren...'}>In Intune</Btn>;
}

const DAGEN = [30, 60, 90, 120, 180, 365];
const opWindows = (x) => !x.os || /windows/i.test(x.os);

// ---------------------------------------------------------------- scherm Computers: apparaten en open monitormeldingen
export function Apparaten() {
  const [tab, setTab] = useState(() => { const t = startTab('rmm', 'apparaten'); return doorgeven.rmmZoek || !['meldingen', 'beleid', 'goedkeuren'].includes(t) ? 'apparaten' : t; });
  const naar = (naam) => { doorgeven.rmmZoek = naam; setTab('apparaten'); };
  useEffect(() => { const ga = () => { if (doorgeven.rmmBeleid) setTab('beleid'); }; ga(); window.addEventListener('jd-rmm-beleid', ga); return () => window.removeEventListener('jd-rmm-beleid', ga); }, []);
  return (
    <>
      <SubNav value={tab} onChange={setTab} items={[['apparaten', 'Apparaten', MonitorSmartphone], ['meldingen', 'Meldingen', BellRing, 0, 'Open monitormeldingen uit Datto RMM van alle klanten'], ['beleid', 'Beleid per klant', SlidersHorizontal, 0, 'Patchbeleid, EDR-beleid, dekking, instellingen en variabelen per klant'], ['goedkeuren', 'Nieuw en goedkeuren', BadgeCheck, 0, 'Apparaten die op goedkeuring wachten, en wat er kort geleden bij kwam']]} style={{ marginBottom: 12 }} />
      {tab === 'meldingen' ? <Meldingen onApparaat={(a) => naar(a.device)} /> : tab === 'beleid' ? <KlantBeleid onApparaat={naar} /> : tab === 'goedkeuren' ? <Goedkeuren onKies={naar} /> : <ApparatenLijst />}
    </>);
}

function ApparatenLijst() {
  const [q, setQ] = useState(() => { const z = doorgeven.rmmZoek; delete doorgeven.rmmZoek; return z || ''; });   // vanuit een koppeling (Intune)
  const [zoekNaam] = useState(q);
  const [d, setD] = useState(null);
  const [sel, setSel] = useState(null);
  const [det, setDet] = useState(null);
  const [vink, setVink] = useState(() => new Set());
  const [f, setF] = useState('alle');   // tegelfilter: alle, online, offline, server, herstart
  const [dagen, setDagen] = useState(90);          // opruimen: niet gezien in de laatste N dagen
  const [metServers, setMetServers] = useState(false);
  const [beeld, setBeeld] = useState('klant');   // per klant of als tabel met alle kolommen
  const [blad, setBlad] = useState('overzicht');
  const [magWeg, setMagWeg] = useState(false);   // D15: definitief verwijderen mag de directie of sales (zoals de backend controleert)
  useEffect(() => { api('app.rol', {}, { quiet: true }).then((x) => setMagWeg(!!(x?.admin || x?.sales))).catch(() => {}); }, []);
  // onVink(ids): wisselen; onVink(ids, true/false): alles aan/uit (per klant)
  const onVink = (ids, aan) => setVink((v) => { const n = new Set(v); ids.forEach((i) => { const zet = aan === undefined ? !n.has(i) : aan; if (zet) n.add(i); else n.delete(i); }); return n; });
  const gekozenApp = () => (d?.devices || []).filter((x) => vink.has(x.uid));
  const laad = (fresh) => lees('rmm.apparaten', { q, fresh: !!fresh, all: true }, (x) => setD(x)).catch((e) => setD({ error: e.message, devices: [] }));
  useEffect(() => { const t = setTimeout(() => laad(false), q ? 300 : 0); return () => clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // vanuit een koppeling: één exacte treffer op naam direct openen
    if (!d || !zoekNaam || sel) return;
    const t = (d.devices || []).filter((x) => String(x.name || '').toLowerCase() === zoekNaam.toLowerCase());
    if (t.length === 1) setSel(t[0]);
  }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (sel) { setDet(null); api('rmm.apparaat', { uid: sel.uid }, { quiet: true }).then(setDet).catch(() => setDet({ device: sel, company: null })); } }, [sel]);
  // v2.126.4: online/offline werkt zichzelf bij (lijst elke 30 s, gekozen apparaat elke 15 s), zonder op Vernieuwen te klikken
  useEffect(() => {
    let t; const tik = () => { t = setTimeout(() => { if (!document.hidden) lees('rmm.apparaten', { q, all: true }, (x) => setD(x), { achter: true }).catch(() => {}); tik(); }, rust(30000)); };
    tik(); return () => clearTimeout(t);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!sel) return undefined;
    let t; const tik = () => { t = setTimeout(() => { if (!document.hidden) api('rmm.apparaat', { uid: sel.uid }, { quiet: true, achter: true }).then((n) => setDet((o) => (o && o.device?.uid === sel.uid ? { ...o, ...n } : o))).catch(() => {}); tik(); }, rust(15000)); };
    tik(); return () => clearTimeout(t);
  }, [sel]);
  if (d && d.configured === false) return <Msg kind="info">Datto RMM is nog niet gekoppeld. De app-beheerder doet dit onder Servicedesk &gt; Instellingen.</Msg>;
  const x = det?.device || sel;
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b>{w}</b></div> : null);
  const alle = d?.devices || [];
  const isServer = (y) => /server/i.test(y.type || '') || /server/i.test(y.os || '');
  const klaargezet = alle.filter((y) => d?.cleanupSite && y.site === d.cleanupSite);   // staat al in de opruimsite, nog verwijderen in Datto
  const langWeg = (y) => !y.online && y.seenDays != null && y.seenDays >= dagen && y.site !== d?.cleanupSite;
  const FILTER = { oud: (y) => langWeg(y) && (metServers || !isServer(y)), alle: () => true, online: (y) => y.online, offline: (y) => !y.online, server: isServer, herstart: (y) => y.reboot };
  const getoond = alle.filter(FILTER[f]);
  const tel = (k) => alle.filter(FILTER[k]).length;
  const klanten = new Set(alle.map((y) => y.site || '')).size;
  // Een andere keuze bij het opruimen begint met een lege selectie: zo verwijder je nooit iets dat niet meer in beeld is
  const kiesF = (k) => { if (k === 'oud' || f === 'oud') setVink(new Set()); setF(k); };
  const alleOud = f === 'oud' && getoond.length > 0 && getoond.every((y) => vink.has(y.uid));
  const verwijder = async () => {
    let lijst = gekozenApp();
    if (f === 'oud') {   // eerst de laatste stand: wat intussen weer online kwam, blijft staan
      const r = await act('rmm.apparaten', { all: true, fresh: true }, { msg: 'Laatste stand ophalen uit Datto RMM...' });
      if (!r) return;
      const nu = (r.devices || []).filter((y) => vink.has(y.uid));
      lijst = nu.filter(FILTER.oud);
      if (nu.length > lijst.length) toast(`${nu.length - lijst.length} apparaat/apparaten zijn intussen weer gezien en blijven staan.`);
      if (!lijst.length) { laad(false); return; }
    }
    if (await uitRmm(lijst)) { setVink(new Set()); laad(true); }
  };
  const exporteer = () => csv(`datto-niet-gezien-${dagen}-dagen-${new Date().toISOString().slice(0, 10)}.csv`, [['Klant', 'Computer', 'Omschrijving', 'Laatste gebruiker', 'Soort', 'Besturingssysteem', 'Laatst gezien', 'Dagen niet gezien'],
    ...[...getoond].sort((a, b) => b.seenDays - a.seenDays).map((y) => [y.site, y.name, y.description, y.user, y.type, y.os, y.lastSeen || 'nooit', y.seenDays])]);
  const tegel = (k, I, l, sub, kleur) => (
    <button type="button" className={`qd-tegel mt-tegel${f === k ? ' on' : ''}`} onClick={() => kiesF(f === k ? 'alle' : k)} title="Klik om te filteren">
      <I size={18} /><span className="l">{l}</span><span className="n" style={kleur && tel(k) ? { color: `var(--${kleur})` } : undefined}>{d ? tel(k) : '…'}</span><span className="s">{sub}</span></button>);
  return (
    <>
      <div className="mt-hero">
        <div className="mt-hero-tekst">
          <h2>Apparaten</h2>
          <div className="mt-hero-sub">Datto RMM{d ? ` · ${klanten} klant(en) · ${alle.length} apparaten · ${tel('online')} online` : ' · ophalen...'}</div>
        </div>
        <div className="mt-hero-acties">
          <div className="mt-zoek breed"><SearchBox value={q} onChange={setQ} placeholder="Zoek op computernaam, ingelogde gebruiker, klant of IP..." autoFocus /></div>
          <Btn s icon={Download} onClick={() => openAgent()} title="Datto-agent voor een klant downloaden, de link delen of de installatieopdracht kopiëren (Windows, macOS, Linux)">Agent installeren</Btn>
          <Vernieuw s onClick={() => laad(true)} />
        </div>
      </div>
      <div className="qd-tegels mt-tegels">
        {tegel('alle', MonitorSmartphone, 'Alle apparaten', q ? 'met deze zoekterm' : 'in Datto RMM')}
        {tegel('online', Wifi, 'Online', 'nu bereikbaar', 'gr')}
        {tegel('offline', WifiOff, 'Offline', 'niet bereikbaar')}
        {tegel('server', Server, 'Servers', 'RDP en IT Glue-wachtwoorden')}
        {tegel('herstart', RotateCcw, 'Herstart nodig', 'volgens Datto', 'or')}
        {tegel('oud', Clock, 'Lang niet gezien', `${dagen} dagen of langer`, 'or')}
      </div>
      {f === 'oud' && d && <div className="card rmm-opruim">
        <div className="m"><b>Opruimen: apparaten die Datto lang niet heeft gezien</b>
          <div className="hint" style={{ margin: 0 }}>{getoond.length} apparaat/apparaten bij {new Set(getoond.map((y) => y.site)).size} klant(en){q ? ' (met deze zoekterm)' : ''}.
            {!metServers && alle.some((y) => langWeg(y) && isServer(y)) ? ` ${alle.filter((y) => langWeg(y) && isServer(y)).length} server(s) staan er niet bij.` : ''}</div></div>
        <label>Niet gezien in <select value={dagen} onChange={(e) => { setVink(new Set()); setDagen(Number(e.target.value)); }}>{DAGEN.map((n) => <option key={n} value={n}>{n === 365 ? '1 jaar' : `${n} dagen`}</option>)}</select></label>
        <label><input type="checkbox" checked={metServers} onChange={(e) => { setVink(new Set()); setMetServers(e.target.checked); }} /> Ook servers</label>
        <Btn s v="p" icon={CheckCircle2} disabled={!getoond.length} onClick={() => onVink(getoond.map((y) => y.uid), !alleOud)}>{alleOud ? 'Niets selecteren' : `Alle ${getoond.length} selecteren`}</Btn>
        <Btn s icon={Download} disabled={!getoond.length} onClick={exporteer}>CSV</Btn>
      </div>}
      {magWeg && klaargezet.length > 0 && <Msg kind="info">{klaargezet.length} apparaat/apparaten staan al klaar om te verwijderen, maar zijn nog niet weg uit Datto.{' '}
        <button className="linkknop" onClick={async () => { if (await uitRmm(klaargezet)) laad(true); }}>Nu verwijderen</button></Msg>}
    <div className="headrow" style={{ margin: '0 0 8px' }}><div className="schakel">{[['klant', 'Per klant', Building2], ['tabel', 'Tabel met alle kolommen', Table2]].map(([k, l, I]) => <button key={k} type="button" className={beeld === k ? 'on' : ''} onClick={() => setBeeld(k)}><I size={14} /> {l}</button>)}</div>
      {f !== 'oud' && <Btn s icon={Download} disabled={!getoond.length} onClick={() => exportAlles(getoond)}>CSV</Btn>}</div>
    <div className={`sd-twee rmm-twee${beeld === 'tabel' && !x ? ' breed' : ''}`}>
      <div style={{ minWidth: 0 }}>
        {vink.size > 0 && <div className="btns sdq-bulk" style={{ alignItems: 'center', margin: '8px 0', background: 'var(--acl)' }}>
          <b>{vink.size} geselecteerd</b>
          <Btn s v="p" icon={Pencil} disabled={!gekozenApp().some(opWindows)} title={gekozenApp().some(opWindows) ? undefined : 'Alleen voor Windows-computers'} onClick={() => hernoemen(gekozenApp())}>Hernoemen</Btn>
          <Btn s icon={Play} onClick={() => componentUitvoeren(null, gekozenApp())}>Datto-component uitvoeren</Btn>
          <Btn s icon={CloudUpload} disabled={new Set(gekozenApp().map((x) => x.siteUid)).size !== 1} title={new Set(gekozenApp().map((x) => x.siteUid)).size > 1 ? 'Kies computers van één klant: elke klant heeft een eigen organisatie in UniView' : 'UniView back-up installeren'} onClick={() => pcBackup({ siteUid: gekozenApp()[0].siteUid, site: gekozenApp()[0].site, kies: gekozenApp().map((x) => x.uid) })}>Pc-back-up</Btn>
          <Btn s icon={KeyRound} disabled={!gekozenApp().some(opWindows)} title={gekozenApp().some(opWindows) ? undefined : 'Alleen voor Windows-computers'} onClick={() => justdataAccount(gekozenApp())}>Wachtwoord justdata resetten</Btn>
          <Btn s icon={Building2} onClick={async () => { if (await verplaatsen(gekozenApp())) { setVink(new Set()); laad(true); } }}>Naar andere klant</Btn>
          {magWeg && <Btn s v="d" icon={Trash2} onClick={verwijder}>Definitief verwijderen</Btn>}
          <button className="linkknop" onClick={() => setVink(new Set())}>selectie wissen</button></div>}
        {!d ? <Loading text="Apparaten ophalen uit Datto RMM..." /> : <>
          {d.error && <Msg kind="warn">{d.error}</Msg>}
          {beeld === 'tabel' ? <ApparaatTabel lijst={getoond} onKies={setSel} gekozen={sel?.uid} vink={vink} onVink={onVink} /> : <ApparaatGroepen lijst={getoond} zoekt={!!q.trim() || f !== 'alle'} onKies={setSel} gekozen={sel?.uid} vink={vink} onVink={onVink} />}
        </>}
      </div>
      {(beeld !== 'tabel' || x) && <div className="ap-zij">
        {!x ? <div className="ap-leeg"><MonitorSmartphone size={30} /><b>Kies een apparaat</b><span>Details, meekijken, console, RDP en beheer verschijnen hier.</span></div> : (
          <div className="ap-detail">
            <div className={`ap-detail-kop${x.online ? ' aan' : ''}`}>
              <span className="ap-ikoon">{isServer(x) ? <Server size={20} /> : <Laptop size={20} />}</span>
              <div style={{ minWidth: 0, flex: 1 }}><h3>{x.name}</h3><div className="ap-detail-sub">{[x.site, x.user].filter(Boolean).join(' · ')}</div></div>
              <span className={`ap-stand${x.online ? ' aan' : ''}`}>{x.online ? <><Wifi size={12} /> online</> : <><WifiOff size={12} /> offline</>}</span>
              {beeld === 'tabel' && <Btn s icon={X} title="Sluiten" onClick={() => { setSel(null); setDet(null); }} />}
            </div>
            <div className="ap-detail-body">
            <SubNav value={blad} onChange={setBlad} items={INFO_TABS} />
            {blad !== 'overzicht' ? <InfoBlok tab={blad} x={x} /> : <>
            {x.description && <div className="hint" style={{ marginTop: 0 }}>{x.description}</div>}
            <div>
              {rij('Ingelogde gebruiker', x.user)}{rij('Klant (Datto-site)', x.site)}{rij('Autotask-bedrijf', det?.company?.name || (det ? 'niet gekoppeld' : '...'))}
              {rij('Besturingssysteem', x.os)}{rij('Soort', x.type)}{rij('Intern IP', x.ip)}{rij('Publiek IP', x.extIp)}{rij('Laatst gezien', x.lastSeen)}
              {rij('Antivirus', [x.av !== x.avStatus && x.av, AV_NL[x.avStatus] || x.avStatus].filter(Boolean).join(' · '))}{rij('Updates', PATCH_NL[x.patch] || x.patch)}{rij('Herstart nodig', x.reboot ? 'ja' : '')}
            </div>
            <div className="ap-groep-l">Op afstand</div>
            <div className="btns">
              <Btn v="p" icon={MonitorPlay} disabled={!det} onClick={() => meekijkenApparaat(x)} title={x.online ? 'Web remote: meekijken op deze computer' : 'Het apparaat is offline'}>Meekijken (web remote)</Btn>
              <ConsoleKnoppen x={x} />
            </div>
            <div className="ap-groep-l">Koppelingen</div>
            <div className="btns">
              {det && <IntuneKnop x={x} bedrijf={det.company} />}
              {det?.company && <Btn icon={Building2} {...naast('bedrijf', det.company.id)} onClick={() => openBedrijf(det.company.id)}>Bedrijf</Btn>}
              {x.portal && <Btn icon={ExternalLink} onClick={() => act('open.url', { url: x.portal }, { nobusy: true, quiet: true })}>Openen in Datto RMM</Btn>}
            </div>
            <div className="ap-groep-l">Beheer</div>
            <div className="btns">
              <Btn icon={Play} onClick={() => componentUitvoeren(null, [x])}>Datto-component uitvoeren</Btn>
              <Btn icon={Pencil} disabled={!opWindows(x)} title={opWindows(x) ? undefined : 'Alleen voor Windows-computers'} onClick={() => hernoemen([x])}>Hernoemen</Btn>
              <Btn icon={Zap} disabled={!opWindows(x) || !x.online} title={!opWindows(x) ? 'Alleen voor Windows-computers' : !x.online ? 'Het apparaat is offline' : 'Datto de goedgekeurde updates nu laten installeren; de computer kan daarna herstarten (directie)'} onClick={() => patchNu(x.uid, x.name)}>Updates nu installeren</Btn>
              {/* v2.159: de minder gebruikte acties onder Meer (alleen Windows: grijs bij andere computers) */}
              <MeerMenu s={false} items={[
                { icon: KeyRound, label: 'Wachtwoord justdata resetten', disabled: !!x.os && !/windows/i.test(x.os), onClick: () => justdataAccount([x]),
                  title: x.os && !/windows/i.test(x.os) ? 'Alleen voor Windows-computers' : 'Wachtwoord van het lokale beheeraccount justdata opnieuw instellen (of het account aanmaken als het ontbreekt)' },
                { icon: CloudUpload, label: 'Pc-back-up (UniView)', disabled: !opWindows(x) || !x.siteUid, onClick: () => pcBackup({ siteUid: x.siteUid, site: x.site, kies: [x.uid] }), title: 'UniView back-up installeren, onder de organisatie van deze klant' },
                { icon: Printer, label: 'Printer toevoegen', disabled: !!x.os && !/windows/i.test(x.os), onClick: () => printerToevoegen(x),
                  title: x.os && !/windows/i.test(x.os) ? 'Alleen voor Windows-computers' : 'Een printer van dit bedrijf op deze computer zetten (zelfde printers als bij de collega\'s)' },
                { icon: Download, label: 'Agent van deze klant', hidden: !x.siteUid, onClick: () => openAgent(x.siteUid, x.site), title: 'Agent van deze klant: voor een nieuwe computer bij dezelfde klant' },
              ]} />
            </div>
            {det && !det.window && <div className="hint">Web remote opent in de browser; klik onderin op Klaar als je klaar bent.</div>}
            <MeldingenBlok uid={x.uid} /></>}
            </div>
          </div>)}
      </div>}
    </div>
    </>);
}
