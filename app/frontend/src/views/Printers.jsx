// Microsoft 365 > Apparaten > Printers: status en uitrol (prt.*, v2.146). Universal Print + printserver (Datto) in één overzicht,
// problemen met uitleg en een knop 'Oplossen', printers per gebruikers- of apparaatgroep uitrollen via Intune, en op één computer zetten.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Cloud, Info, Laptop, MapPin, Monitor, Plus, Printer, RefreshCw, Server, Users, Wrench, XCircle } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { Btn, CheckList, Chip, Loading, Tabs, dt } from '../ui.jsx';
import { useApp } from '../store.jsx';
import { KlantLogin } from './Printen.jsx';

const SOORT = { 'up-direct': ['Universal Print (direct)', Cloud], 'up-connector': ['Universal Print via printserver', Cloud], server: ['Printserver', Server], lokaal: ['Uitgelezen bij de computers (Datto)', Monitor] };
const NIV = { err: [XCircle, 'r', 'Fout'], warn: [AlertTriangle, 'o', 'Aandacht'], info: [Info, 'b', 'Info'], ok: [CheckCircle2, 'g', 'In orde'] };
const wacht = (ms) => new Promise((r) => setTimeout(r, ms));

export default function Printers() {
  const app = useApp();
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('status');
  const [bezig, setBezig] = useState('');
  const tm = useRef(null);
  const laad = (fresh) => api('prt.status', { fresh: !!fresh }, { quiet: true }).then((r) => { setD(r); if (!r.printers.length && !r.server) setTab((t) => (t === 'status' ? 'computers' : t)); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); return () => clearTimeout(tm.current); }, []);
  useEffect(() => {   // controle van de printserver loopt: blijven vragen
    clearTimeout(tm.current);
    if (d?.serverState?.running) tm.current = setTimeout(() => laad(false), 4000);
  }, [d]);
  if (!d) return <Loading text="Printers ophalen..." />;
  if (d.error) return <><Kop laad={laad} /><Msg kind="err">{d.error}</Msg></>;

  const controle = async () => { if (await act('prt.server.controle', {}, { msg: 'Printserver controleren via Datto...' })) laad(false); };
  const oplossen = async (f) => {
    if (f.action === 'open-share') { app?.setView('print'); return; }
    if (f.action === 'server' && !await ask(`${f.label}${f.printer ? ` (${f.printer})` : ''} op de printserver ${d.server?.name || ''}?${f.actie === 'spooler' ? '\n\nAfdrukken die nu bezig zijn, gaan verloren; daarna print alles weer.' : ''}`, 'Oplossen')) return;
    setBezig(f.label);
    try {
      const r = await act('prt.oplossen', f, { msg: `${f.label}...` });
      if (!r) return;
      if (r.text && !r.job) toast(r.text, 'g');
      if (r.job) {
        for (let i = 0; i < 60; i += 1) {
          await wacht(3000);
          const j = await api('prt.job', { job: r.job, device: r.device }, { quiet: true }).catch(() => null);
          if (j?.done) { toast(j.text || (j.ok ? 'Gelukt.' : 'Niet gelukt.'), j.ok ? 'g' : 'e'); break; }
        }
        await api('prt.server.controle', {}, { quiet: true }).catch(() => null);   // meteen opnieuw kijken
      }
      laad(true);
    } finally { setBezig(''); }
  };
  const fouten = d.problems.filter((p) => p.level === 'err').length;
  const aandacht = d.problems.filter((p) => p.level === 'warn').length;
  const sv = d.serverState?.server || {};
  return (
    <div className="prb">
      <Kop laad={laad} />
      <div className="prb-tegels">
        <Tegel n={d.printers.length} l="printers" k="" />
        <Tegel n={fouten} l="fouten" k={fouten ? 'r' : 'g'} onClick={() => setTab('problemen')} />
        <Tegel n={aandacht} l="aandacht" k={aandacht ? 'o' : 'g'} onClick={() => setTab('problemen')} />
        <div className={`prb-tegel ${!d.server ? '' : sv.spooler && sv.spooler !== 'Running' ? 'r' : sv.spooler ? 'g' : ''}`}>
          <b><Server size={16} /> {d.server?.name || 'Printserver'}</b>
          <span>{!d.server ? 'nog niet gekozen' : d.serverState?.running ? 'wordt gecontroleerd...' : d.serverState?.at ? `gecontroleerd ${d.serverState.at}` : 'nog niet gecontroleerd'}</span>
          {d.server && <Btn s icon={RefreshCw} disabled={!!d.serverState?.running} onClick={controle}>Controleren</Btn>}
        </div>
      </div>
      {bezig && <Msg kind="info">{bezig} loopt...</Msg>}
      {d.serverState?.error && <Msg kind="warn">{d.serverState.error}</Msg>}
      {d.rolloutError && <Msg kind="warn">Uitrol via Intune is niet te lezen: {d.rolloutError}</Msg>}
      {d.upError?.startsWith('KLANTLOGIN: ') && <KlantLogin tekst={'Universal Print: ' + d.upError.slice(12) + ' Printers bij de computers werkt los daarvan via Datto RMM.'} klaar={() => laad(true)} />}
      {d.upError && !d.upError.startsWith('KLANTLOGIN: ') && <div className="hint" style={{ margin: 0 }}>Universal Print is bij deze klant niet beschikbaar ({d.upError.replace(/^TOESTEMMING: /, '')}). Printers bij de computers werkt via Datto RMM.</div>}
      <Tabs value={tab} onChange={setTab} tabs={[['computers', 'Bij de computers', Monitor], ['status', 'Status', Printer], ['problemen', `Problemen (${d.problems.length})`, Wrench], ['groepen', 'Groepen en uitrol', Users], ['server', 'Printserver', Server]]} />
      {tab === 'status' && <div className="prb-kaarten">{d.printers.map((p) => <Kaart key={p.key} p={p} d={d} oplossen={oplossen} laad={laad} />)}
        {!d.printers.length && <div className="hint">Geen printers gevonden in Universal Print{d.server ? ' en nog geen controle van de printserver' : ''}.</div>}</div>}
      {tab === 'problemen' && <Problemen lijst={d.problems} oplossen={oplossen} />}
      {tab === 'groepen' && <Groepen d={d} laad={laad} />}
      {tab === 'server' && <PrintServer d={d} laad={laad} controle={controle} />}
      {tab === 'computers' && <BijComputers />}
    </div>);
}

function Kop({ laad }) {
  return (<div className="prb-kop"><Printer size={22} /><div><h2>Printers: status en uitrol</h2>
    <span>Universal Print en de printserver samen: wat er mis is, oplossen met één klik, en welke groep welke printer krijgt.</span></div>
    <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>);
}

function Tegel({ n, l, k, onClick }) {
  return <button type="button" className={`prb-tegel ${k}`} onClick={onClick} disabled={!onClick}><b>{n}</b><span>{l}</span></button>;
}

function Regel({ l, children }) {
  if (children == null || children === '' || children === false) return null;
  return <div className="prb-regel"><span>{l}</span><div>{children}</div></div>;
}

function Kaart({ p, d, oplossen, laad }) {
  const [soort, Icoon] = SOORT[p.kind] || ['', Printer];
  const [I, k] = NIV[p.state] || NIV.ok;
  const u = p.up || {};
  const s = p.srv || {};
  const mijn = d.problems.filter((x) => x.printer === p.name && x.fix);
  return (
    <div className={`prb-kaart ${p.state}`}>
      <header><span className="prb-ic"><Icoon size={18} /></span><div><b>{p.name}</b><small>{soort}</small></div>
        <span className={`prb-staat ${k}`}><I size={14} />{p.stateText}</span></header>
      <div className="prb-regels">
        <Regel l="Merk en model">{[u.manufacturer, u.model].filter(Boolean).join(' ') || s.driver}</Regel>
        <Regel l="Plek">{(u.location || s.location) && <><MapPin size={12} /> {u.location || s.location}</>}</Regel>
        <Regel l="IP-adres">{s.ip && <>{s.ip} {s.ping === false && s.tcp === false ? <Chip k="r">niet bereikbaar</Chip> : s.tcp ? <Chip k="g">bereikbaar{s.tcpPort ? ` (poort ${s.tcpPort})` : ''}</Chip> : <Chip k="o">printpoort dicht</Chip>}</>}</Regel>
        <Regel l="Pad">{p.path && <code>{p.path}</code>}</Regel>
        <Regel l="Driver">{s.driver && `${s.driver}${s.driverVersion ? ` (${s.driverVersion}, ${s.driverType})` : ''}`}</Regel>
        <Regel l="Connector">{u.connector && <>{u.connector}{u.connectorSeen ? ` · laatst verbonden ${dt(u.connectorSeen)}` : ''}{u.connectorOffline && <> <Chip k="r">offline</Chip></>}</>}</Regel>
        <Regel l="Afdruktaken">{(p.up || p.srv) && <>{(u.waiting || 0) + (s.jobs || 0)} in de wachtrij{(u.stuck || s.jobsProblem) ? <> · <Chip k="o">{(u.stuck || 0) + (s.jobsProblem || 0)} vast</Chip></> : ''}{u.failed24 ? ` · ${u.failed24} mislukt (24 uur)` : ''}{u.lastJob ? ` · laatste ${dt(u.lastJob)}` : ''}</>}</Regel>
        <Regel l="Wie mag printen">{p.up && ((u.access || []).length ? u.access.map((a) => a.all ? 'iedereen' : [...a.groups, ...a.users].join(', ') || 'niemand').join(' · ') : <Chip k="o">niet gedeeld</Chip>)}</Regel>
        <Regel l="Uitgerold naar">{(p.rollout || []).length ? p.rollout.map((g) => <Chip key={g.id + g.kind} k={g.kind === 'devices' ? 'b' : ''}>{g.kind === 'devices' ? <Monitor size={11} /> : <Users size={11} />} {g.name.replace(/^Printers - /, '')}</Chip>) : <span className="hint" style={{ margin: 0 }}>nog nergens</span>}</Regel>
      </div>
      {mijn.length > 0 && <div className="prb-fix">{mijn.map((x) => <Btn key={x.key} s icon={Wrench} onClick={() => oplossen(x.fix)}>{x.fix.label}</Btn>)}</div>}
      <footer>
        <Btn s icon={Users} onClick={() => uitrolKiezen(p, d).then((r) => r && laad(true))}>Groepen kiezen</Btn>
        <Btn s icon={Laptop} onClick={() => opComputer(p).then((r) => r && laad(true))}>Op een computer zetten</Btn>
      </footer>
    </div>);
}

function Problemen({ lijst, oplossen }) {
  if (!lijst.length) return <Msg kind="ok">Geen problemen gevonden. {''}</Msg>;
  return (<div className="prb-problemen">{lijst.map((x) => {
    const [I, k] = NIV[x.level] || NIV.info;
    return (<div key={x.key} className={`prb-probleem ${k}`}>
      <I size={18} /><div><b>{x.title}</b><p>{x.text}</p>
        {x.steps.length > 0 && <ol>{x.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}</div>
      {x.fix && <Btn s icon={Wrench} onClick={() => oplossen(x.fix)}>{x.fix.label}</Btn>}
    </div>);
  })}</div>);
}

// ---------------------------------------------------------------- groepen
function Groepen({ d, laad }) {
  return (<div className="prb-groepen">
    <div className="hint" style={{ marginTop: 0 }}>Maak groepen (bijv. 'Receptie' of 'Magazijn') en kies per printer welke groepen hem krijgen. Intune zet de printer daarna vanzelf op de computers.
      <b> Universal Print-printers gaan per gebruiker</b> (zo werkt het bij Microsoft); printers van de printserver kunnen per gebruiker én per apparaat.
      Uitgelezen netwerkprinters (en zelf toegevoegde, bijv. net geleverd) gaan via Datto naar de computers van de groep, met de driver van het merk; offline computers en nieuwe leden krijgen hem later vanzelf.</div>
    <div className="btns" style={{ margin: '0 0 10px' }}><Btn v="p" icon={Plus} onClick={() => nieuweGroep().then((r) => r && laad(true))}>Nieuwe printergroep</Btn></div>
    <table className="prb-tabel"><thead><tr><th>Groep</th><th>Soort</th><th>Leden</th><th>Printers</th><th /></tr></thead><tbody>
      {d.groups.map((g) => <tr key={g.id}>
        <td><b>{g.name.replace(/^Printers - /, '')}</b></td>
        <td>{g.kind === 'devices' ? <><Monitor size={13} /> apparaten</> : <><Users size={13} /> gebruikers</>}</td>
        <td>{g.count ?? '?'}</td>
        <td>{d.printers.filter((p) => (p.rollout || []).some((r) => r.id === g.id)).map((p) => p.name).join(', ') || <span className="hint" style={{ margin: 0 }}>geen</span>}</td>
        <td><Btn s onClick={() => ledenBeheren(g).then((r) => r && laad(true))}>Leden</Btn></td>
      </tr>)}
      {!d.groups.length && <tr><td colSpan={5} className="hint">Nog geen printergroepen.</td></tr>}
    </tbody></table>
    <h3 style={{ marginTop: 18 }}>Per printer</h3>
    <table className="prb-tabel"><thead><tr><th>Printer</th><th>Soort</th><th>Uitgerold naar</th><th /></tr></thead><tbody>
      {[...d.printers, ...(d.local || [])].map((p) => <tr key={p.key}><td><b>{p.name}</b>{p.status === 'standaard' && <> <Chip k="g">standaard</Chip></>}{p.kind === 'lokaal' && p.ip && <div className="hint" style={{ margin: 0 }}>{p.ip}</div>}</td><td>{(SOORT[p.kind] || [''])[0]}</td>
        <td>{(p.rollout || []).map((g) => g.name.replace(/^Printers - /, '')).join(', ') || <span className="hint" style={{ margin: 0 }}>nog nergens</span>}</td>
        <td><Btn s onClick={() => uitrolKiezen(p, d).then((r) => r && laad(true))}>Groepen kiezen</Btn></td></tr>)}
    </tbody></table>
  </div>);
}

function nieuweGroep() {
  return openModal((close) => <NieuweGroep close={close} />, { xl: true });
}

function NieuweGroep({ close }) {
  const [naam, setNaam] = useState('');
  const [soort, setSoort] = useState('users');
  const [items, setItems] = useState(null);
  const [leden, setLeden] = useState([]);
  useEffect(() => { setItems(null); setLeden([]); api('prt.kandidaten', { kind: soort }, { quiet: true }).then((r) => setItems(r.items)).catch(() => setItems([])); }, [soort]);
  const maak = async () => { const r = await act('prt.groep.nieuw', { name: naam, kind: soort, members: leden }, { msg: 'Groep aanmaken...' }); if (r) { toast(`Groep '${r.group.name}' aangemaakt.`, 'g'); close(true); } };
  return (<>
    <h3>Nieuwe printergroep</h3>
    <label className="f">Naam</label>
    <input value={naam} onChange={(e) => setNaam(e.target.value)} placeholder="Bijv. Receptie of Magazijn (wordt 'Printers - Receptie')" autoFocus />
    <label className="f">Soort</label>
    <div className="pk-soorten"><button type="button" className={soort === 'users' ? 'aan' : ''} onClick={() => setSoort('users')}>Gebruikers</button>
      <button type="button" className={soort === 'devices' ? 'aan' : ''} onClick={() => setSoort('devices')}>Apparaten (computers)</button></div>
    <div className="hint">{soort === 'users' ? 'De printer volgt de medewerker, op elke computer waar hij inlogt. Werkt voor Universal Print en de printserver.' : 'Iedereen die op deze computers inlogt krijgt de printer (bijv. een vaste balie-pc). Alleen voor printers van de printserver.'}</div>
    <label className="f">Leden ({leden.length})</label>
    {items ? <CheckList items={items.map((x) => ({ v: x.id, l: x.name, s: x.sub }))} value={leden} onChange={setLeden} /> : <Loading />}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!naam.trim()} onClick={maak}>Aanmaken</Btn></div>
  </>);
}

function ledenBeheren(g) {
  return openModal((close) => <Leden g={g} close={close} />, { xl: true });
}

function Leden({ g, close }) {
  const [items, setItems] = useState(null);
  const [oud, setOud] = useState(null);
  const [nu, setNu] = useState([]);
  useEffect(() => {
    api('prt.kandidaten', { kind: g.kind }, { quiet: true }).then((r) => setItems(r.items)).catch(() => setItems([]));
    api('prt.groep.leden', { id: g.id }, { quiet: true }).then((r) => { const ids = r.members.map((m) => m.id); setOud(ids); setNu(ids); }).catch(() => { setOud([]); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const bewaar = async () => {
    const add = nu.filter((x) => !oud.includes(x)); const remove = oud.filter((x) => !nu.includes(x));
    if (!add.length && !remove.length) { close(); return; }
    if (await act('prt.groep.leden', { id: g.id, name: g.name, add, remove }, { msg: 'Leden bijwerken...' })) { toast(`${g.name}: ${add.length} erbij, ${remove.length} eraf.`, 'g'); close(true); }
  };
  return (<>
    <h3>{g.name}</h3>
    <div className="hint" style={{ marginTop: 0 }}>{g.kind === 'devices' ? 'Computers in deze groep' : 'Medewerkers in deze groep'}. Wijzigingen komen bij de volgende Intune-synchronisatie op de computers.</div>
    {items && oud ? <CheckList items={items.map((x) => ({ v: x.id, l: x.name, s: x.sub }))} value={nu} onChange={setNu} height={360} /> : <Loading />}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!oud} onClick={bewaar}>Opslaan</Btn></div>
  </>);
}

function uitrolKiezen(p, d) {
  return openModal((close) => <Uitrol p={p} d={d} close={close} />, { xl: true });
}

function Uitrol({ p, d, close }) {
  const alleenGebruikers = !!p.up && !p.path;
  const lokaal = p.kind === 'lokaal';
  const [gekozen, setGekozen] = useState(() => (p.rollout || []).map((g) => g.id));
  const bewaar = async () => {
    const groups = d.groups.filter((g) => gekozen.includes(g.id)).map((g) => ({ id: g.id, kind: g.kind, name: g.name.replace(/^Printers - /, '') }));
    const r = lokaal ? await act('prt.uitrol.lokaal', { printerKey: p.key, groups }, { msg: 'Uitrollen via Datto...' })
      : await act('prt.uitrol.zet', { printerKey: p.key, groups }, { msg: 'Uitrol in Intune bijwerken...' });
    if (r) { toast(`${p.name}: ${r.text}.`, 'g'); close(true); }
  };
  return (<>
    <h3>Welke groepen krijgen {p.name}?</h3>
    <div className="hint" style={{ marginTop: 0 }}>{alleenGebruikers ? 'Dit is een Universal Print-printer: Intune kan hem alleen per gebruiker uitrollen. De gekozen groepen krijgen ook toegang tot de printer.'
      : lokaal ? `Netwerkprinter (${p.ip}). Apparaatgroepen: die computers; gebruikersgroepen: de computers van die gebruikers. Installeren gaat via Datto, voor iedereen op de computer.`
      : p.up ? 'Gebruikersgroepen krijgen hem via Universal Print, apparaatgroepen via de printserver.' : `Printer van de printserver (${p.path}). Gebruikersgroepen: per medewerker; apparaatgroepen: voor iedereen op die computers.`}</div>
    <div className="prb-keuze">{d.groups.map((g) => {
      const uit = alleenGebruikers && g.kind === 'devices';
      return (<label key={g.id} className={`chk ${uit ? 'uit' : ''}`} title={uit ? 'Universal Print-printers gaan per gebruiker' : ''}>
        <input type="checkbox" disabled={uit} checked={gekozen.includes(g.id)} onChange={(e) => setGekozen(e.target.checked ? [...gekozen, g.id] : gekozen.filter((x) => x !== g.id))} />
        <span>{g.kind === 'devices' ? <Monitor size={13} /> : <Users size={13} />} {g.name.replace(/^Printers - /, '')} <small>({g.count ?? '?'} {g.kind === 'devices' ? 'apparaten' : 'gebruikers'})</small></span></label>);
    })}
    {!d.groups.length && <div className="hint">Nog geen printergroepen: maak er eerst een (tabblad Groepen en uitrol).</div>}</div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" onClick={bewaar}>{lokaal ? 'Opslaan en uitrollen' : 'Opslaan in Intune'}</Btn></div>
  </>);
}

function opComputer(p) {
  return openModal((close) => <OpComputer p={p} close={close} />);
}

function OpComputer({ p, close }) {
  const [items, setItems] = useState(null);
  const [naam, setNaam] = useState('');
  const [bezig, setBezig] = useState('');
  useEffect(() => { api('prt.kandidaten', { kind: 'devices' }, { quiet: true }).then((r) => setItems(r.items)).catch(() => setItems([])); }, []);
  const doe = async () => {
    const r = await act('prt.computer', { printerKey: p.key, device: naam }, { msg: `${p.name} op ${naam} zetten...` });
    if (!r) return;
    if (!r.job) { toast(r.text, 'g'); close(true); return; }
    setBezig(r.text);
    for (let i = 0; i < 60; i += 1) {
      await wacht(3000);
      const j = await api('prt.job', { job: r.job, device: r.device }, { quiet: true }).catch(() => null);
      if (j?.done) { toast(j.text || (j.ok ? 'Gelukt.' : 'Niet gelukt.'), j.ok ? 'g' : 'e'); break; }
    }
    close(true);
  };
  return (<>
    <h3>{p.name} op een computer zetten</h3>
    <div className="hint" style={{ marginTop: 0 }}>{p.path ? 'Gaat direct via Datto RMM: de printer komt voor iedereen op die computer (zichtbaar na opnieuw aanmelden).'
      : 'Universal Print-printer: de hoofdgebruiker van de computer komt in de groep van deze printer en Intune zet hem klaar.'}</div>
    <label className="f">Computer</label>
    <input list="prb-pcs" value={naam} onChange={(e) => setNaam(e.target.value)} placeholder="Naam van de computer" autoFocus />
    <datalist id="prb-pcs">{(items || []).map((x) => <option key={x.id} value={x.name} />)}</datalist>
    {bezig && <Msg kind="info">{bezig}</Msg>}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!naam.trim() || !!bezig} onClick={doe}>Toevoegen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- printserver
function PrintServer({ d, laad, controle }) {
  const [lijst, setLijst] = useState(null);
  const st = d.serverState || {};
  const sv = st.server || {};
  const kiezen = async (dev) => { if (await act('prt.server.kies', { uid: dev.uid, name: dev.name }, { msg: 'Printserver opslaan...' })) { setLijst(null); laad(true); } };
  return (<div className="prb-server">
    <div className="btns" style={{ margin: '0 0 10px' }}>
      <span><b>Printserver:</b> {d.server ? `${d.server.name}${d.server.auto ? ' (automatisch gevonden via de connector)' : ''}` : 'nog niet gekozen'}</span>
      <Btn s onClick={() => api('prt.servers', {}, { quiet: true }).then((r) => setLijst(r.devices)).catch((e) => toast(e.message, 'e'))}>{d.server ? 'Andere server kiezen' : 'Server kiezen'}</Btn>
      {d.server && <Btn s icon={RefreshCw} disabled={!!st.running} onClick={controle}>{st.running ? 'Wordt gecontroleerd...' : 'Nu controleren'}</Btn>}
    </div>
    {lijst && <div className="prb-kies">{lijst.map((x) => <button key={x.uid} type="button" onClick={() => kiezen(x)}><Server size={14} /> {x.name} <small>{x.site} · {x.os}{x.online ? '' : ' · offline'}</small></button>)}
      {!lijst.length && <div className="hint">Geen apparaten in Datto RMM gevonden (is Datto gekoppeld?).</div>}</div>}
    {!d.server && <div className="hint">De printserver is de computer in Datto RMM waar de gedeelde printers op staan. De app vindt hem vanzelf als daar de Universal Print-connector op draait.</div>}
    {sv.host && <>
      <div className="prb-regels prb-srv">
        <Regel l="Gecontroleerd">{st.at}</Regel>
        <Regel l="Printspooler">{sv.spooler === 'Running' ? <Chip k="g">draait</Chip> : <Chip k="r">{sv.spooler}</Chip>} {sv.spoolerStart && `(${sv.spoolerStart})`}</Regel>
        <Regel l="Universal Print-connector">{sv.connectorName ? (sv.connector === 'Running' ? <Chip k="g">draait</Chip> : <Chip k="r">{sv.connector}</Chip>) : 'niet op deze server'}</Regel>
        <Regel l="Spoolmap">{`${sv.spoolFiles ?? 0} bestand(en)${sv.spoolOld ? `, ${sv.spoolOld} ouder dan 30 min` : ''}`}</Regel>
        <Regel l="Schijfruimte">{sv.diskFreeGb != null && `${sv.diskFreeGb} GB vrij`}</Regel>
        <Regel l="Aan sinds">{sv.uptimeH != null && `${Math.round(sv.uptimeH / 24)} dagen`}</Regel>
        <Regel l="Systeem">{sv.os}</Regel>
      </div>
      {(st.jobs || []).length > 0 && <><h3>Vastgelopen afdruktaken</h3>
        <table className="prb-tabel"><thead><tr><th>Printer</th><th>Document</th><th>Van</th><th>Status</th><th>Wacht</th></tr></thead><tbody>
          {st.jobs.map((j) => <tr key={`${j.printer}${j.id}`}><td>{j.printer}</td><td>{j.document}</td><td>{j.user}</td><td>{j.status}</td><td>{j.minutes} min</td></tr>)}</tbody></table></>}
      {(st.events || []).length > 0 && <><h3>Printlogboek (24 uur)</h3>
        <table className="prb-tabel"><thead><tr><th>Tijd</th><th>Soort</th><th>Melding</th></tr></thead><tbody>
          {st.events.map((e, i) => <tr key={i}><td style={{ whiteSpace: 'nowrap' }}>{e.time}</td><td>{e.level}</td><td>{e.message}</td></tr>)}</tbody></table></>}
    </>}
    <div className="hint" style={{ marginTop: 14 }}>Nodig in Datto RMM (eenmalig, Components &gt; New Component &gt; PowerShell): 'Printserver controle', 'Printserver herstellen' en 'Printer toevoegen', met de scripts uit server/datto/.</div>
  </div>);
}

// ---------------------------------------------------------------- printers bij de computers (Datto RMM, ook zonder Universal Print)
const SOORT_PC = { ip: 'Netwerkprinter (IP)', share: 'Printserver', usb: 'USB (lokaal)', wsd: 'WSD (netwerk, automatisch)', ipp: 'IPP (netwerk)', overig: 'Overig' };

function BijComputers() {
  const [d, setD] = useState(null);
  const [sites, setSites] = useState(null);
  const [doel, setDoel] = useState('');
  const [kies, setKies] = useState([]);
  const [bron, setBron] = useState('');
  const [toonOud, setToonOud] = useState(false);
  const [bezig, setBezig] = useState('');
  const tm = useRef(null);
  const laad = () => api('prt.inventaris', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); return () => clearTimeout(tm.current); }, []);
  useEffect(() => { clearTimeout(tm.current); if (d?.running) tm.current = setTimeout(laad, 4000); }, [d]);
  if (!d) return <Loading text="Printers bij de computers ophalen..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const siteKiezen = () => api('prt.sites', {}, { quiet: true }).then((r) => setSites(r.sites)).catch((e) => toast(e.message, 'e'));
  const opnieuwBewaren = async (naam) => { const r = await act('prt.driver.bewaren', { driver: naam }, { msg: 'Driver opnieuw bewaren via Datto...' }); if (r) { toast(r.text, 'g'); laad(); } };
  const kiesSite = async (s) => { if (await act('prt.site.kies', { uid: s.uid, name: s.name }, { msg: 'Opslaan...' })) { setSites(null); laad(); } };
  const uitlezen = async (devices) => { const r = await act('prt.inventaris.start', devices ? { devices } : {}, { msg: 'Printers uitlezen via Datto...' }); if (r) { toast(`${r.started} computer(s) worden uitgelezen${r.offline ? `; ${r.offline} staan offline` : ''}.`, 'g'); laad(); } };
  if (!d.site) {
    return (<div className="prb-server">
      <div className="hint" style={{ marginTop: 0 }}>De app leest via Datto RMM uit welke printers en drivers op de computers van deze klant staan. Kies de Datto-site van deze klant (eenmalig).</div>
      <Btn v="p" icon={Server} onClick={siteKiezen}>Datto-site kiezen</Btn>
      {sites && <div className="prb-kies" style={{ marginTop: 10 }}>{sites.map((s) => <button key={s.uid} type="button" onClick={() => kiesSite(s)}><Server size={14} /> {s.name} <small>{s.devices} apparaten</small></button>)}</div>}
    </div>);
  }
  const vanBron = (naam) => { setBron(naam); const c = d.computers.find((x) => x.name === naam); const ok = new Set(d.printers.filter((p) => p.installable).map((p) => p.key)); setKies((c?.printers || []).filter((k) => ok.has(k))); };
  const installeer = async () => {
    const dev = d.devices.find((x) => x.uid === doel);
    if (!await ask(`${kies.length} printer(s) op ${dev?.name} zetten?\n\n${d.printers.filter((p) => kies.includes(p.key)).map((p) => `- ${p.name}`).join('\n')}`, 'Installeren')) return;
    const r = await act('prt.installeer', { device: doel, printers: kies }, { msg: 'Printers installeren via Datto...' });
    if (!r) return;
    setBezig(r.text);
    try {
      for (let i = 0; i < 80; i += 1) {
        await wacht(3000);
        const j = await api('prt.job', { job: r.job, device: r.device }, { quiet: true }).catch(() => null);
        if (j?.done) { toast(j.text || (j.ok ? 'Gelukt.' : 'Niet gelukt.'), j.ok ? 'g' : 'e'); break; }
      }
      await api('prt.inventaris.start', { devices: [doel] }, { quiet: true }).catch(() => null);
      laad();
    } finally { setBezig(''); }
  };
  const massa = (keys) => openModal((close) => <Massa d={d} keys={keys} close={close} />).then((r) => { if (r) laad(); });
  const linkZetten = async (driver, huidig) => {
    const url = window.prompt(`Downloadlink (https, zip met .inf) voor de driver '${driver}'.\nNodig als een nieuwe computer deze driver nog niet heeft. Leeg = weghalen.`, huidig || '');
    if (url === null) return;
    if (await act('prt.driverlink', { driver, url }, { msg: 'Opslaan...' })) laad();
  };
  const nieuw = d.devices.filter((x) => x.read && !x.printers);
  const status = async (p, st) => {
    let replacedBy;
    if (st === 'vervangen') { replacedBy = window.prompt(`Door welke printer is ${p.name} vervangen? (optioneel)`, '') ?? ''; }
    if (await act('prt.klant.zet', { key: p.key, name: p.name, status: st, ...(replacedBy !== undefined ? { replacedBy } : {}) }, { msg: 'Opslaan...' })) laad();
  };
  const weg = async (p) => { if (await ask(`${p.name} uit de printerlijst van de klant halen? Op de computers verandert niets.`, 'Weghalen', true) && await act('prt.klant.weg', { key: p.key, name: p.name })) laad(); };
  return (<div className="prb-pc">
    <div className="btns" style={{ margin: 0 }}>
      <span><b>Datto-site:</b> {d.site.name}{d.site.auto ? ' (automatisch gevonden)' : ''}{d.at ? ` · uitgelezen ${d.at}` : ''}</span>
      <Btn s onClick={siteKiezen}>Andere site</Btn>
      <Btn s v="p" icon={RefreshCw} disabled={!!d.running} onClick={() => uitlezen()}>{d.running ? `Uitlezen... (${d.total - d.running}/${d.total})` : 'Computers uitlezen'}</Btn>
    </div>
    {sites && <div className="prb-kies">{sites.map((s) => <button key={s.uid} type="button" onClick={() => kiesSite(s)}><Server size={14} /> {s.name} <small>{s.devices} apparaten</small></button>)}</div>}
    {!d.computers.length && !d.running && <Msg kind="info">Nog niet uitgelezen. Klik op 'Computers uitlezen': de app kijkt op alle computers die nu online zijn welke printers en drivers erop staan (alleen lezen).</Msg>}
    {bezig && <Msg kind="info">{bezig} Even geduld...</Msg>}

    <div className="btns" style={{ margin: '14px 0 0' }}>
      <h3 style={{ margin: 0, flex: 1 }}>Printers van deze klant ({d.printers.filter((p) => p.status !== 'vervangen').length})</h3>
      {d.printers.some((p) => p.status === 'vervangen') && <label className="chk"><input type="checkbox" checked={toonOud} onChange={(e) => setToonOud(e.target.checked)} /> Vervangen printers tonen</label>}
      <Btn s v="p" icon={Plus} onClick={() => openModal((close) => <PrinterBewerken close={close} />).then((r) => r && laad())}>Nieuwe printer</Btn>
    </div>
    <div className="hint" style={{ marginTop: 4 }}>Geef per printer aan wat geldt: <b>standaard</b> (de printer van de klant), <b>actief</b> of <b>vervangen</b> (wordt niet meer uitgerold).
      Een net geleverde printer voeg je toe met <b>Nieuwe printer</b> en rol je daarna uit (Op alle computers, of per groep bij Groepen en uitrol). Gebruik altijd de driver van het merk voor het juiste model.</div>
    {d.hidden?.length > 0 && <div className="hint">Niet getoond (software-printers, nooit uitrollen): {d.hidden.join(', ')}.</div>}
    {d.printers.length > 0 && <table className="prb-tabel"><thead><tr><th>Printer</th><th>Status</th><th>Adres</th><th>Driver</th><th>Op computers</th><th /></tr></thead><tbody>
      {d.printers.filter((p) => toonOud || p.status !== 'vervangen').map((p) => <tr key={p.key} className={p.status === 'vervangen' ? 'prb-oud' : ''}>
        <td><b>{p.name}</b>{p.manual && <> <Chip k="b">zelf toegevoegd</Chip></>}
          <div className="hint" style={{ margin: 0 }}>{[SOORT_PC[p.kind] || p.kind, p.brand && `${p.brand} ${p.model}`.trim()].filter(Boolean).join(' · ')}</div>
          {p.names.length > 1 && <div className="hint" style={{ margin: 0 }}>ook: {p.names.filter((n) => n !== p.name).join(', ')}</div>}
          {p.status === 'vervangen' && p.replacedBy && <div className="hint" style={{ margin: 0 }}>vervangen door {p.replacedBy}</div>}</td>
        <td><select value={p.status} onChange={(e) => status(p, e.target.value)} style={{ width: 'auto' }} aria-label="Status">
          <option value="">-</option><option value="standaard">Standaard</option><option value="actief">Actief</option><option value="vervangen">Vervangen / niet meer</option></select></td>
        <td>{p.ip || p.path || '-'}{p.wsdNoIp && <div className="hint" style={{ margin: 0 }}>adres onbekend: werk het component 'Printers inventaris' bij en lees opnieuw uit</div>}</td>
        <td>{p.drivers.slice(0, 2).map((x) => <div key={x.name}>{x.name}{x.versions.length ? <small> ({x.versions.join(', ')}{x.versions.length > 1 ? ' - verschillende versies' : ''})</small> : ''}
          {x.own && <> <Chip k="g">driver van het merk</Chip></>}
          {p.kind !== 'share' && (d.stored?.[x.name] === 'bewaard' ? <> <Chip k="g" title="Het driverpakket staat in de SharePoint van Justdata en kan altijd naar andere computers">bewaard</Chip></>
            : d.stored?.[x.name] === 'bezig' ? <> <Chip k="b">wordt bewaard</Chip></> : d.stored?.[x.name] ? <> <Chip k="o" title={d.stored[x.name]}>bewaren mislukt</Chip> <button type="button" className="lnk" title="Het driverpakket opnieuw via Datto ophalen en in de SharePoint van Justdata bewaren" onClick={() => opnieuwBewaren(x.name)}>opnieuw</button></> : x.url ? <> <Chip k="g" title={x.url}>downloadlink</Chip></> : null)}</div>)}
          {p.genericDriver && <div className="prb-advies">Algemene Windows-driver. Beter: de driver van {p.brand || 'het merk'}{p.model ? ` voor de ${p.model}` : ''}.
            {p.vendorUrl && <> <button type="button" className="lnk" onClick={() => api('open.url', { url: p.vendorUrl }).catch(() => null)}>Drivers van {p.brand}</button></>}</div>}
          {p.kind !== 'share' && <button type="button" className="lnk" onClick={() => openModal((close) => <PrinterBewerken p={p} close={close} />).then((r) => r && laad())}>{p.drivers.some((x) => x.own) ? 'driver wijzigen' : 'driver van het merk instellen'}</button>}</td>
        <td title={p.computers.join(', ')}>{p.count} {p.defaultOn ? <small>(standaard op {p.defaultOn})</small> : ''}{!p.installable && p.status !== 'vervangen' && <div className="hint" style={{ margin: 0 }}>niet op afstand te installeren</div>}</td>
        <td>{p.installable && p.count < d.devices.length && <Btn s icon={Users} disabled={!!bezig} onClick={() => massa([p.key])} title="Op alle computers van deze klant zetten die hem nog niet hebben">Op alle computers</Btn>}
          {p.manual && <button type="button" className="lnk" onClick={() => weg(p)}>weghalen</button>}</td>
      </tr>)}
    </tbody></table>}

    <h3>Op een computer zetten</h3>
    <div className="hint" style={{ marginTop: 0 }}>Bijvoorbeeld een nieuwe laptop die net in Datto staat, of een medewerker die een printer mist. Netwerkprinters krijgen dezelfde driver als op de andere computers; staat die er nog niet op, dan gebruikt de app de downloadlink van die driver.</div>
    {nieuw.length > 0 && <div className="hint">Nog zonder printers: {nieuw.map((x) => <button key={x.uid} type="button" className="lnk" onClick={() => setDoel(x.uid)}>{x.name}</button>).reduce((a, b) => [a, ', ', b])}</div>}
    <div className="prb-op">
      <label className="f">Computer</label>
      <select value={doel} onChange={(e) => setDoel(e.target.value)}><option value="">Kies een computer...</option>
        {d.devices.map((x) => <option key={x.uid} value={x.uid} disabled={!x.online}>{x.name}{x.user ? ` (${x.user})` : ''}{x.online ? '' : ' - offline'}{x.read && !x.printers ? ' - nog geen printers' : ''}</option>)}</select>
      <label className="f">Zelfde printers als</label>
      <select value={bron} onChange={(e) => vanBron(e.target.value)}><option value="">(zelf kiezen)</option>{d.computers.filter((c) => c.printers.length).map((c) => <option key={c.name} value={c.name}>{c.name}{c.user ? ` (${c.user})` : ''}</option>)}</select>
      <label className="f">Printers ({kies.length})</label>
      <div className="prb-keuze">{d.printers.filter((p) => p.installable).map((p) => <label key={p.key} className="chk">
        <input type="checkbox" checked={kies.includes(p.key)} onChange={(e) => setKies(e.target.checked ? [...kies, p.key] : kies.filter((k) => k !== p.key))} />
        <span>{p.name} <small>{SOORT_PC[p.kind]} · {p.ip || p.path}{p.kind === 'ip' && p.drivers[0] && !p.drivers[0].url ? ' · zonder downloadlink' : ''}</small></span></label>)}
        {!d.printers.some((p) => p.installable) && <div className="hint">Nog geen printers om te installeren (eerst de computers uitlezen).</div>}</div>
      <div className="btns"><Btn v="p" icon={Printer} disabled={!doel || !kies.length || !!bezig} onClick={installeer}>Installeren</Btn>
        <Btn icon={Users} disabled={!kies.length || !!bezig} onClick={() => massa(kies)} title="Deze printers op alle (of gekozen) computers van de klant zetten">Op alle computers zetten</Btn></div>
    </div>

    {d.devices.length > 0 && <>
      <h3>Computers ({d.devices.length})</h3>
      <table className="prb-tabel"><thead><tr><th>Computer</th><th>Gebruiker</th><th>Printers</th><th>Uitgelezen</th><th /></tr></thead><tbody>
        {d.devices.map((x) => <tr key={x.uid}><td><b>{x.name}</b>{!x.online && <> <Chip k="mu">offline</Chip></>}</td><td>{x.user}</td>
          <td>{x.read ? x.printers : '-'}{x.error && <div className="hint" style={{ margin: 0 }}>{x.error}</div>}</td><td>{x.read || 'nog niet'}</td>
          <td>{x.online && <Btn s onClick={() => uitlezen([x.uid])}>Uitlezen</Btn>}</td></tr>)}
      </tbody></table>
    </>}
    <div className="hint" style={{ marginTop: 14 }}>Nodig in Datto RMM (eenmalig): de componenten 'Printers inventaris' en 'Printer installeren' met de scripts uit server/datto/.</div>
  </div>);
}

// ---------------------------------------------------------------- massaal uitrollen (Datto)
function Massa({ d, keys, close }) {
  const heeft = Object.fromEntries(d.computers.map((c) => [c.name, new Set(c.printers)]));
  const mist = (x) => keys.some((k) => !heeft[x.name]?.has(k));
  const [kies, setKies] = useState(d.devices.filter((x) => x.online && mist(x)).map((x) => x.uid));
  const [stand, setStand] = useState(null);
  const namen = d.printers.filter((p) => keys.includes(p.key)).map((p) => p.name);
  const start = async () => {
    const r = await act('prt.installeer.massa', { printers: keys, devices: kies }, { msg: 'Printers uitrollen via Datto...' });
    if (!r) return;
    const st = { totaal: r.jobs.length, klaar: [], fout: [...(r.errors || [])], offline: r.offline || [] };
    setStand({ ...st });
    let open = [...r.jobs];
    for (let i = 0; i < 60 && open.length; i += 1) {
      await wacht(5000);
      const res = await Promise.all(open.map((j) => api('prt.job', { job: j.job, device: j.device }, { quiet: true }).catch(() => null)));
      open = open.filter((j, n) => {
        const x = res[n];
        if (!x?.done) return true;
        if (x.ok) st.klaar.push(j.name); else st.fout.push(`${j.name}: ${x.text || 'niet gelukt'}`);
        return false;
      });
      setStand({ ...st, bezig: open.length });
    }
    st.fout.push(...open.map((j) => `${j.name}: nog geen antwoord (kijk later bij de computer)`));
    setStand({ ...st, bezig: 0, klaarAlles: true });
    if (r.jobs.length) api('prt.inventaris.start', { devices: r.jobs.map((j) => j.device) }, { quiet: true }).catch(() => null);
  };
  return (<>
    <h3>Uitrollen: {namen.join(', ')}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Via Datto RMM op elke gekozen computer. Computers die de printer al hebben, worden overgeslagen. Offline computers kunnen later (of via Servicedesk &gt; Apparaten &gt; Printer toevoegen).</div>
    {!stand && <>
      <div className="btns" style={{ margin: '4px 0' }}><button type="button" className="lnk" onClick={() => setKies(d.devices.filter((x) => x.online && mist(x)).map((x) => x.uid))}>alle die hem missen</button>
        <button type="button" className="lnk" onClick={() => setKies([])}>niets</button></div>
      <div className="prb-keuze" style={{ maxHeight: 320, overflow: 'auto' }}>{d.devices.map((x) => <label key={x.uid} className="chk">
        <input type="checkbox" disabled={!x.online || !mist(x)} checked={kies.includes(x.uid)} onChange={(e) => setKies(e.target.checked ? [...kies, x.uid] : kies.filter((u) => u !== x.uid))} />
        <span>{x.name}{x.user ? <small> ({x.user})</small> : ''}{!mist(x) ? <small> - heeft hem al</small> : !x.online ? <small> - offline</small> : !x.read ? <small> - nog niet uitgelezen</small> : ''}</span></label>)}</div>
    </>}
    {stand && <Msg kind={stand.klaarAlles ? (stand.fout.length ? 'warn' : 'ok') : 'info'}>
      {stand.klaarAlles ? 'Klaar.' : `Bezig: ${stand.totaal - (stand.bezig ?? stand.totaal)} van ${stand.totaal} computer(s) klaar...`} Gelukt: {stand.klaar.length}{stand.klaar.length ? ` (${stand.klaar.join(', ')})` : ''}.
      {stand.fout.length > 0 && <div>Niet gelukt: {stand.fout.join('; ')}</div>}
      {stand.offline.length > 0 && <div>Offline (niet gedaan): {stand.offline.join(', ')}</div>}
    </Msg>}
    <div className="foot">{!stand ? <><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={Users} disabled={!kies.length} onClick={start}>Op {kies.length} computer(s) zetten</Btn></>
      : <Btn v="p" disabled={!stand.klaarAlles} onClick={() => close(true)}>Sluiten</Btn>}</div>
  </>);
}

// v2.148: nieuwe printer (bijv. net geleverd) of de driver van het merk instellen bij een bestaande printer
function PrinterBewerken({ p, close }) {
  const nieuw = !p;
  const own = p?.drivers?.find((x) => x.own);
  const [f, setF] = useState({ name: p?.name || '', ip: p?.ip || '', brand: p?.brand || '', model: p?.model || '', driver: own?.name || '', driverUrl: own?.url || '', location: '', status: 'actief' });
  const zet = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const opslaan = async () => {
    const r = nieuw ? await act('prt.klant.nieuw', f, { msg: 'Opslaan...' })
      : await act('prt.klant.zet', { key: p.key, name: p.name, brand: f.brand, model: f.model, driver: f.driver, driverUrl: f.driverUrl }, { msg: 'Opslaan...' });
    if (r) { toast(nieuw ? `${f.name} staat in de printerlijst; rol hem uit met 'Op alle computers' of per groep.` : 'Driver opgeslagen; nieuwe installaties gebruiken deze driver.', 'g'); close(true); }
  };
  return (<>
    <h3>{nieuw ? 'Nieuwe printer' : `Driver van het merk: ${p.name}`}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Gebruik de driver van het merk voor het juiste model (niet de algemene Windows-driver): download het driverpakket bij de fabrikant
      (zip met .inf, geen setup.exe) en zet het bijvoorbeeld in SharePoint of OneDrive met een downloadlink. De drivernaam staat in het pakket (bijv. "RICOH IM C3000 PCL 6");
      klopt hij niet precies, dan kiest de app het model in het pakket dat het best bij de printer past.</div>
    <div className="prb-form">
      {nieuw && <><label className="f">Naam (zoals medewerkers hem zien)</label><input value={f.name} onChange={zet('name')} placeholder="Bijv. Ricoh Kantoor" autoFocus />
        <label className="f">IP-adres of hostnaam</label><input value={f.ip} onChange={zet('ip')} placeholder="192.168.1.50" />
        <label className="f">Plek (optioneel)</label><input value={f.location} onChange={zet('location')} placeholder="Bijv. 1e verdieping" /></>}
      <label className="f">Merk</label><input value={f.brand} onChange={zet('brand')} placeholder="Bijv. Ricoh" />
      <label className="f">Model</label><input value={f.model} onChange={zet('model')} placeholder="Bijv. IM C3000" />
      <label className="f">Drivernaam (uit het pakket van het merk)</label><input value={f.driver} onChange={zet('driver')} placeholder="Bijv. RICOH IM C3000 PCL 6" />
      <label className="f">Downloadlink driverpakket (https, zip)</label><input value={f.driverUrl} onChange={zet('driverUrl')} placeholder="https://..." />
      {nieuw && <><label className="f">Status</label><select value={f.status} onChange={zet('status')}><option value="actief">Actief</option><option value="standaard">Standaard (de printer van de klant)</option></select></>}
    </div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn>
      <Btn v="p" disabled={nieuw ? !f.name || !f.ip || !f.driver : !f.driver} onClick={opslaan}>Opslaan</Btn></div>
  </>);
}
