// Microsoft 365 > Apparaten > Printers: status en uitrol (prt.*, v2.146). Universal Print + printserver (Datto) in één overzicht,
// problemen met uitleg en een knop 'Oplossen', printers per gebruikers- of apparaatgroep uitrollen via Intune, en op één computer zetten.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Cloud, Info, Laptop, MapPin, Monitor, Pencil, Plus, Printer, RefreshCw, Send, Server, Tag, Trash2, Users, Wrench, XCircle } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { Btn, CheckList, Chip, Loading, Tabs, dt } from '../ui.jsx';
import { startTab, useApp } from '../store.jsx';
import { KlantLogin } from './Printen.jsx';
import Bewerkprinter from './Bewerkprinter.jsx';

const SOORT = { 'up-direct': ['Universal Print (direct)', Cloud], 'up-connector': ['Universal Print via printserver', Cloud], server: ['Printserver', Server], lokaal: ['Uitgelezen bij de computers (Datto)', Monitor] };
const NIV = { err: [XCircle, 'r', 'Fout'], warn: [AlertTriangle, 'o', 'Aandacht'], info: [Info, 'b', 'Info'], ok: [CheckCircle2, 'g', 'In orde'] };
const wacht = (ms) => new Promise((r) => setTimeout(r, ms));
// v2.161: rustige badge met de uitrolweg (Intune of Datto RMM)
const ViaBadge = ({ via, title }) => (via ? <span className={`prb-via ${via}`} title={title}>{via === 'intune' ? 'Intune' : 'Datto RMM'}</span> : null);

export default function Printers() {
  const app = useApp();
  const [d, setD] = useState(null);
  const [tab, setTab] = useState(() => startTab('printers', 'status'));
  const [bezig, setBezig] = useState('');
  const tm = useRef(null);
  const laad = (fresh) => api('prt.status', { fresh: !!fresh }, { quiet: true }).then((r) => { setD(r); if (!r.printers.length && !r.server) setTab((t) => (t === 'status' ? 'computers' : t)); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); return () => clearTimeout(tm.current); }, []);
  useEffect(() => {   // controle van de printserver loopt: blijven vragen
    clearTimeout(tm.current);
    if (d?.serverState?.running) tm.current = setTimeout(() => laad(false), 4000);
  }, [d]);
  // de bewerkprinter staat los van de andere printers: ook te gebruiken als hun status niet te lezen is
  if (tab === 'bewerk' && d?.error) return <div className="prb"><Kop laad={laad} /><Bewerkprinter /></div>;
  if (!d) return <Loading text="Printers ophalen..." />;
  if (d.error) return <><Kop laad={laad} /><Msg kind="err">{d.error}</Msg><Btn s icon={Tag} onClick={() => setTab('bewerk')}>Naar de bewerkprinter voor labels</Btn></>;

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
        <Tegel n={d.printers.length + (d.local || []).length} l="printers" k="" />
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
      <Tabs value={tab} onChange={(t) => { setTab(t); if (t === 'groepen') laad(false); }} tabs={[['computers', 'Bij de computers', Monitor], ['status', 'Status', Printer], ['problemen', `Problemen (${d.problems.length})`, Wrench], ['groepen', 'Groepen en uitrol', Users], ['server', 'Printserver', Server], ['bewerk', 'Bewerkprinter', Tag]]} />
      {tab === 'status' && <div className="prb-kaarten">{d.printers.map((p) => <Kaart key={p.key} p={p} d={d} oplossen={oplossen} laad={laad} />)}
        {!d.printers.length && <div className="hint">Geen printers gevonden in Universal Print{d.server ? ' en nog geen controle van de printserver' : ''}.</div>}</div>}
      {tab === 'problemen' && <Problemen lijst={d.problems} oplossen={oplossen} />}
      {tab === 'groepen' && <Groepen d={d} laad={laad} />}
      {tab === 'server' && <PrintServer d={d} laad={laad} controle={controle} />}
      {tab === 'computers' && <BijComputers />}
      {tab === 'bewerk' && <Bewerkprinter />}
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
// v2.161.1: eigen netwerkprinters eerst (bijna geen klant heeft Universal Print); per printer via Intune of Datto RMM
const soortVan = (p) => (p.kind === 'lokaal' ? `${p.manual ? 'Zelf toegevoegd' : 'Uitgelezen'} · ${p.sub === 'share' ? 'printserver' : 'netwerkprinter'}` : (SOORT[p.kind] || [''])[0]);
const kortNaam = (n) => n.replace(/^Printers - /, '');

function Groepen({ d, laad }) {
  const alle = [...(d.local || []), ...d.printers];
  const intune = !!d.intune?.ok;
  return (<div className="prb-groepen">
    <AppGroepen />
    <h3 style={{ marginTop: 22 }}>Per printer naar Entra-groepen</h3>
    <div className="hint" style={{ marginTop: 0 }}>Zonder printergroep: kies per printer welke Entra-groepen hem krijgen.{' '}
      {intune ? <>Eigen netwerkprinters gaan per printer via <b>Intune</b> (script op de groep) of via <b>Datto RMM</b> (op de computers van de groep).</>
        : d.site ? <>Eigen netwerkprinters gaan via <b>Datto RMM</b> op de computers van de groep ({d.intune?.reason?.replace(/:.*$/, '') || 'geen Intune'}).</>
          : <>Kies eerst de Datto-site (tabblad Bij de computers) om eigen printers uit te rollen.</>}
      {' '}Universal Print gaat alleen via Intune, per gebruiker.</div>
    <div className="btns" style={{ margin: '0 0 10px' }}><Btn s icon={Plus} onClick={() => nieuweGroep().then((r) => r && laad(true))}>Losse Entra-groep maken</Btn></div>
    <table className="prb-tabel"><thead><tr><th>Printer</th><th>Soort</th><th>Uitgerold naar</th><th /></tr></thead><tbody>
      {alle.map((p) => {
        const vias = [...new Set((p.rollout || []).map((g) => g.via || 'intune'))];
        return (<tr key={p.key}><td><b>{p.name}</b>{p.status === 'standaard' && <> <Chip k="g">standaard</Chip></>}{p.kind === 'lokaal' && p.ip && <div className="hint" style={{ margin: 0 }}>{p.ip}</div>}</td><td>{soortVan(p)}</td>
          <td>{(p.rollout || []).length ? <>{vias.map((v) => <ViaBadge key={v} via={v} />)} {p.rollout.map((g) => kortNaam(g.name)).join(', ')}</> : <span className="hint" style={{ margin: 0 }}>nog nergens</span>}</td>
          <td><Btn s icon={Users} onClick={() => uitrolKiezen(p, d).then((r) => r && laad(true))}>{p.kind === 'lokaal' ? 'Uitrollen' : 'Groepen kiezen'}</Btn></td></tr>);
      })}
      {!alle.length && <tr><td colSpan={4} className="hint">Nog geen printers. Voeg ze toe met Nieuwe printer of lees de computers uit (tabblad Bij de computers).</td></tr>}
    </tbody></table>
    <EntraGroepen d={d} alle={alle} laad={laad} />
  </div>);
}

// v2.161: printergroepen in de app zelf (afdelingen en locaties): leden (computers en/of gebruikers), standaardprinter, extra printers en
// uitrol met één klik. Zonder Intune altijd via Datto RMM; met Intune per groep of per printer te kiezen.
const tel = (g) => [g.devices && `${g.devices} computer(s)`, g.users && `${g.users} gebruiker(s)`].filter(Boolean).join(' en ') || 'niemand';

function AppGroepen() {
  const [d, setD] = useState(null);
  const [bezig, setBezig] = useState('');
  const laad = () => api('prt.pg.lijst', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Printergroepen ophalen..." />;
  if (d.error) return <Msg kind="err">Printergroepen zijn niet te lezen: {d.error}</Msg>;
  const volg = async (naam, jobs) => {
    setBezig(`${naam}: ${jobs.length} computer(s) krijgen de printers via Datto RMM...`);
    let open = [...jobs];
    const goed = []; const fout = [];
    for (let i = 0; i < 60 && open.length; i += 1) {
      await wacht(5000);
      const res = await Promise.all(open.map((j) => api('prt.job', { job: j.job, device: j.device }, { quiet: true }).catch(() => null)));
      open = open.filter((j, n) => {
        const x = res[n];
        if (!x?.done) return true;
        if (x.ok) goed.push(j.name); else fout.push(`${j.name}: ${x.text || 'niet gelukt'}`);
        return false;
      });
    }
    setBezig('');
    toast(`${naam}: op ${goed.length} computer(s) gelukt${fout.length ? `; niet gelukt: ${fout.join('; ')}` : ''}${open.length ? `; ${open.length} nog geen antwoord` : ''}.`, fout.length ? 'e' : 'g');
  };
  const uitrol = async (g, vragen = true) => {
    if (vragen && !await ask(`Printers van '${g.name}' uitrollen naar ${tel(g)}?\n\n${[g.defaultName && `Standaardprinter: ${g.defaultName}`, g.printerNames.length && `Extra: ${g.printerNames.join(', ')}`].filter(Boolean).join('\n')}`, 'Uitrollen')) return;
    const r = await act('prt.pg.uitrol', { id: g.id }, { msg: `${g.name} uitrollen...` });
    if (!r) return;   // de uitkomst staat al als melding in beeld (activiteitregel van de server)
    laad();
    if (r.jobs?.length) volg(g.name, r.jobs);
  };
  const bewerk = (g) => openModal((close) => <GroepBewerken g={g} d={d} close={close} />, { xl: true }).then((r) => {
    if (!r) return;
    laad();
    if (r.uitrol) uitrol(r.group, false);
  });
  const weg = async (g) => {
    if (!await ask(`Printergroep '${g.name}' verwijderen?\n\nDe printers blijven op de computers staan.${g.entra ? ' De groep en de toewijzingen in Intune worden ook weggehaald.' : ''}`, 'Verwijderen', true)) return;
    const r = await act('prt.pg.weg', { id: g.id }, { msg: 'Groep verwijderen...' });
    if (r) laad();
  };
  return (<div className="prb-appgroepen">
    <div className="btns" style={{ margin: '0 0 6px' }}>
      <h3 style={{ margin: 0, flex: 1 }}>Printergroepen ({d.groups.length})</h3>
      <span className="prb-via-uitleg">{d.intune?.ok ? <>Uitrol: <ViaBadge via="intune" /> of <ViaBadge via="datto" />, per groep of printer te kiezen</> : <>Uitrol via <ViaBadge via="datto" title={d.intune?.reason} /></>}</span>
      <Btn v="p" icon={Plus} onClick={() => bewerk(null)}>Nieuwe printergroep</Btn>
    </div>
    <div className="hint" style={{ marginTop: 0 }}>Een printergroep is een afdeling of locatie (bijv. Receptie of Vestiging Noord) met een standaardprinter en eventueel extra printers.
      Leden zijn computers en/of gebruikers. {d.intune?.ok ? 'Bij deze klant kan de uitrol via Intune of via Datto RMM.' : d.intune?.reason || 'Uitrol via Datto RMM.'}</div>
    {!d.site && !d.intune?.ok && <Msg kind="warn">Er is nog geen Datto-site voor deze klant: kies die eerst op het tabblad Bij de computers.</Msg>}
    {bezig && <Msg kind="info">{bezig}</Msg>}
    {d.groups.length > 0 ? <table className="prb-tabel"><thead><tr><th>Groep</th><th>Leden</th><th>Standaardprinter</th><th>Extra printers</th><th>Uitrol</th><th /></tr></thead><tbody>
      {d.groups.map((g) => <tr key={g.id}>
        <td><b>{g.name}</b><div className="hint" style={{ margin: 0 }}>{g.kind === 'locatie' ? 'locatie' : 'afdeling'}</div></td>
        <td>{tel(g)}</td>
        <td>{g.defaultName || <span className="hint" style={{ margin: 0 }}>geen</span>}</td>
        <td>{g.printerNames.join(', ') || <span className="hint" style={{ margin: 0 }}>geen</span>}
          {g.missing.length > 0 && <div className="hint" style={{ margin: 0 }}>{g.missing.length} printer(s) staan niet meer in de lijst</div>}</td>
        <td>{g.via.map((v) => <ViaBadge key={v} via={v} />)}
          {g.cannot.length > 0 && <div className="hint" style={{ margin: 0 }}>{g.cannot.join('; ')}</div>}
          {g.last && <div className="hint" style={{ margin: 0 }} title={g.last.text}>laatst {dt(g.last.at * 1000)}{g.last.errors?.length ? ` · ${g.last.errors.length} niet gelukt` : ''}</div>}</td>
        <td className="prb-acties"><Btn s icon={Send} disabled={!!bezig || !g.members.length || (!g.default && !g.printers.length)} title={!g.members.length ? 'Nog geen leden' : (!g.default && !g.printers.length) ? 'Nog geen printers' : 'Naar alle leden uitrollen'} onClick={() => uitrol(g)}>Uitrollen</Btn>
          <Btn s icon={Pencil} onClick={() => bewerk(g)}>Bewerken</Btn>
          <button type="button" className="lnk prb-lnk" onClick={() => weg(g)} title="Groep verwijderen (printers blijven op de computers)"><Trash2 size={13} /></button></td>
      </tr>)}
    </tbody></table>
      : <div className="prb-leeg"><b>Nog geen printergroepen</b><span>Maak een groep per afdeling of locatie, kies de standaardprinter en de leden, en rol met één klik uit.</span></div>}
  </div>);
}

function GroepBewerken({ g, d, close }) {
  const intune = !!d.intune?.ok;
  const [f, setF] = useState({ name: g?.name || '', kind: g?.kind || 'afdeling', method: g?.method || 'auto', default: g?.default || '', printers: g?.printers || [] });
  const [leden, setLeden] = useState(() => (g?.members || []).map((m) => m.id));
  const [kand, setKand] = useState(null);
  const [poging, setPoging] = useState(false);
  useEffect(() => { api('prt.pg.kandidaten', {}, { quiet: true }).then(setKand).catch((e) => setKand({ error: e.message, devices: [], users: [] })); }, []);
  const zet = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const per = Object.fromEntries(d.printers.map((p) => [p.key, p]));
  const devIds = new Set((kand?.devices || []).map((x) => x.id));
  const userIds = new Set((kand?.users || []).map((x) => x.id));
  const verdwenen = kand && !kand.error ? (g?.members || []).filter((m) => leden.includes(m.id) && !devIds.has(m.id) && !userIds.has(m.id)) : [];
  const via = (p) => {
    if (!p) return '';
    if (p.conn === 'up') return intune ? 'intune' : '';
    if (!intune) return d.site ? 'datto' : '';
    const m = p.method && p.method !== 'auto' ? p.method : f.method;
    return m === 'datto' ? (d.site ? 'datto' : '') : 'intune';
  };
  const controleer = () => {
    const n = f.name.trim();
    if (!n) return 'Geef de groep een naam (bijv. Receptie, Magazijn of Vestiging Noord).';
    if (n.length > 60) return 'De naam mag hooguit 60 tekens hebben.';
    if (verdwenen.length) return `Haal eerst de leden weg die niet meer bestaan: ${verdwenen.map((m) => m.name).join(', ')}.`;
    if (f.method === 'datto' && !d.site) return 'Er is nog geen Datto-site voor deze klant; kies die eerst op het tabblad Bij de computers.';
    const kan = [f.default, ...f.printers].filter(Boolean).map((k) => per[k]).filter((p) => p && !via(p));
    if (kan.length) return `${kan.map((p) => p.name).join(', ')}: ${kan[0].conn === 'up' ? 'Universal Print kan alleen via Intune' : 'kan bij deze klant niet worden uitgerold'}.`;
    return '';
  };
  const fout = poging ? controleer() : '';
  const opslaan = async (uitrol) => {
    setPoging(true);
    if (controleer()) return;
    const alle = [...(kand?.devices || []), ...(kand?.users || []), ...(g?.members || [])];
    const members = leden.map((id) => ({ id, name: alle.find((x) => x.id === id)?.name || id }));
    const r = await act('prt.pg.zet', { id: g?.id, ...f, name: f.name.trim(), members, printers: f.printers.filter((k) => k !== f.default) }, { msg: 'Printergroep opslaan...' });
    if (r) close({ group: r.group, uitrol });
  };
  const extra = d.printers.filter((p) => p.key !== f.default);
  return (<>
    <h3>{g ? `Printergroep: ${g.name}` : 'Nieuwe printergroep'}</h3>
    <div className="prb-form">
      <label className="f" htmlFor="pg-naam">Naam</label>
      <input id="pg-naam" value={f.name} maxLength={60} onChange={(e) => zet('name', e.target.value)} placeholder="Bijv. Receptie, Magazijn of Vestiging Noord" autoFocus />
      <span className="f">Soort</span>
      <div className="pk-soorten" style={{ margin: 0 }}>{[['afdeling', 'Afdeling'], ['locatie', 'Locatie']].map(([k, l]) => <button key={k} type="button" className={f.kind === k ? 'aan' : ''} onClick={() => zet('kind', k)}>{l}</button>)}</div>
      <label className="f" htmlFor="pg-std">Standaardprinter</label>
      <select id="pg-std" value={f.default} onChange={(e) => { zet('default', e.target.value); zet('printers', f.printers.filter((k) => k !== e.target.value)); }}>
        <option value="">Geen (standaardprinter niet wijzigen)</option>
        {d.printers.map((p) => <option key={p.key} value={p.key}>{p.name}{p.status === 'standaard' ? ' (standaard van de klant)' : ''}{via(p) ? '' : ' - kan hier niet'}</option>)}</select>
      {intune && <><span className="f">Uitrollen via</span>
        <div><div className="pk-soorten" style={{ margin: 0 }}>{[['auto', 'Automatisch (Intune)'], ['intune', 'Intune'], ['datto', 'Datto RMM']].map(([k, l]) => <button key={k} type="button" className={f.method === k ? 'aan' : ''} disabled={k === 'datto' && !d.site} title={k === 'datto' && !d.site ? 'Nog geen Datto-site voor deze klant' : ''} onClick={() => zet('method', k)}>{l}</button>)}</div>
          <div className="hint" style={{ margin: '4px 0 0' }}>Een printer met een eigen keuze (bij Bij de computers &gt; bewerken) gaat voor. Universal Print gaat altijd via Intune.</div></div></>}
    </div>
    {!intune && <div className="hint">Uitrol via <ViaBadge via="datto" />: {d.intune?.reason || 'deze klant heeft geen Intune.'}</div>}
    <label className="f">Extra printers ({f.printers.filter((k) => k !== f.default).length})</label>
    <div className="prb-keuze prb-extra">{extra.map((p) => <label key={p.key} className={`chk ${via(p) ? '' : 'uit'}`}>
      <input type="checkbox" disabled={!via(p)} checked={f.printers.includes(p.key)} onChange={(e) => zet('printers', e.target.checked ? [...f.printers, p.key] : f.printers.filter((k) => k !== p.key))} />
      <span>{p.name} <ViaBadge via={via(p)} /> <small>{[p.ip || p.path, [p.brand, p.model].filter(Boolean).join(' ')].filter(Boolean).join(' · ')}{via(p) ? '' : ` · ${p.reason || 'kan hier niet'}`}</small></span></label>)}
      {!extra.length && <div className="hint">Nog geen (andere) printers in de lijst van deze klant. Voeg ze toe op het tabblad Bij de computers.</div>}</div>
    <label className="f">Leden</label>
    {!kand ? <Loading text="Computers en gebruikers ophalen..." /> : kand.error ? <Msg kind="err">Leden zijn niet te lezen: {kand.error}</Msg> : <>
      <div className="hint" style={{ marginTop: 0 }}>{kand.source === 'intune' ? 'Computers uit Datto RMM en Entra ID, gebruikers uit Microsoft 365.' : 'Zonder Intune komen computers en gebruikers uit Datto RMM (de gebruiker die laatst op een computer was aangemeld). Een gebruiker krijgt de printers op die computer(s).'}</div>
      {verdwenen.length > 0 && <Msg kind="warn">Niet meer gevonden: {verdwenen.map((m) => m.name).join(', ')}. <button type="button" className="lnk prb-lnk" onClick={() => setLeden(leden.filter((id) => !verdwenen.some((m) => m.id === id)))}>Uit de groep halen</button></Msg>}
      <div className="prb-leden">
        <div><b className="prb-lk"><Monitor size={13} /> Computers</b>
          <CheckList items={kand.devices.map((x) => ({ v: x.id, l: x.name, s: x.sub }))} value={leden.filter((id) => devIds.has(id))} onChange={(v) => setLeden([...leden.filter((id) => !devIds.has(id)), ...v])} height={220} placeholder="Zoek een computer..." /></div>
        <div><b className="prb-lk"><Users size={13} /> Gebruikers</b>
          <CheckList items={kand.users.map((x) => ({ v: x.id, l: x.name, s: x.sub }))} value={leden.filter((id) => userIds.has(id))} onChange={(v) => setLeden([...leden.filter((id) => !userIds.has(id)), ...v])} height={220} placeholder="Zoek een gebruiker..." /></div>
      </div></>}
    {fout && <Msg kind="err">{fout}</Msg>}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn>
      <Btn icon={Send} disabled={!kand} onClick={() => opslaan(true)} title="Opslaan en meteen naar alle leden uitrollen">Opslaan en uitrollen</Btn>
      <Btn v="p" disabled={!kand} onClick={() => opslaan(false)}>Opslaan</Btn></div>
  </>);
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

// v2.161.2: Entra-groepen voor printers bewerken (naam en leden), verwijderen en dubbele lege groepen opruimen
const printersVan = (alle, gid) => alle.filter((p) => (p.rollout || []).some((r) => r.id === gid)).map((p) => p.name);

async function groepWeg(g) {
  if (!await ask(`Entra-groep '${kortNaam(g.name)}' verwijderen?\n\nDe groep verdwijnt uit Entra ID. Printers die al op computers staan, blijven staan.`, 'Verwijderen')) return false;
  let r = await act('prt.groep.weg', { id: g.id, name: g.name }, { msg: 'Groep verwijderen...' });
  if (r && !r.deleted) {
    if (!await ask(`'${kortNaam(g.name)}' wordt nog gebruikt voor:\n- ${r.used.join('\n- ')}\n\nDe app haalt die uitrol eerst weg en verwijdert daarna de groep. Printers die al op computers staan, blijven staan.`, 'Toch verwijderen')) return false;
    r = await act('prt.groep.weg', { id: g.id, name: g.name, force: true }, { msg: 'Groep verwijderen...' });
  }
  return !!r?.deleted;
}

function EntraGroepen({ d, alle, laad }) {
  const [bezig, setBezig] = useState(false);
  const telNaam = {};
  d.groups.forEach((g) => { telNaam[g.name.toLowerCase()] = (telNaam[g.name.toLowerCase()] || 0) + 1; });
  // dubbele namen: houd de groep die iets doet (printergroep, uitrol of leden), anders de eerste; lege, ongebruikte kopieën mogen weg
  const overbodig = [];
  Object.keys(telNaam).filter((n) => telNaam[n] > 1).forEach((n) => {
    const zelfde = d.groups.filter((g) => g.name.toLowerCase() === n);
    const nuttig = (g) => g.pg || g.count > 0 || printersVan(alle, g.id).length;
    const houd = zelfde.find(nuttig) || zelfde[0];
    zelfde.filter((g) => g !== houd && !nuttig(g)).forEach((g) => overbodig.push(g));
  });
  const opruimen = async () => {
    if (!await ask(`${overbodig.length} lege dubbele Entra-groep(en) verwijderen (${[...new Set(overbodig.map((g) => kortNaam(g.name)))].join(', ')})? Van elke naam blijft er één over.`, 'Opruimen')) return;
    setBezig(true);
    let n = 0;
    try {
      for (const g of overbodig) { const r = await act('prt.groep.weg', { id: g.id, name: g.name }, { msg: `${kortNaam(g.name)} opruimen...` }); if (r?.deleted) n += 1; }
    } finally { setBezig(false); }
    toast(`${n} dubbele groep(en) verwijderd.`, n ? 'g' : 'o');
    laad(true);
  };
  return (<>
    <h3 style={{ marginTop: 18 }}>Entra-groepen voor printers</h3>
    <div className="hint" style={{ marginTop: 0 }}>Groepen in Entra ID waarvan de naam begint met 'Printers - '. Bewerken = naam en leden; verwijderen haalt eerst de uitrol weg (printers op de computers blijven staan).</div>
    {overbodig.length > 0 && <Msg kind="warn">Er staan groepen met dezelfde naam ({[...new Set(overbodig.map((g) => kortNaam(g.name)))].join(', ')}), leeg en nergens gebruikt.{' '}
      <Btn s icon={Trash2} disabled={bezig} onClick={opruimen}>{overbodig.length} dubbele opruimen</Btn></Msg>}
    <table className="prb-tabel"><thead><tr><th>Groep</th><th>Soort</th><th>Leden</th><th>Printers</th><th /></tr></thead><tbody>
      {d.groups.map((g) => <tr key={g.id}>
        <td><b>{kortNaam(g.name)}</b>{telNaam[g.name.toLowerCase()] > 1 && <> <Chip k="o">dubbel</Chip></>}{g.pg && <div className="hint" style={{ margin: 0 }}>hoort bij printergroep {g.pg}</div>}</td>
        <td>{g.kind === 'devices' ? <><Monitor size={13} /> apparaten</> : <><Users size={13} /> gebruikers</>}</td>
        <td>{g.count ?? '?'}</td>
        <td>{printersVan(alle, g.id).join(', ') || <span className="hint" style={{ margin: 0 }}>geen</span>}</td>
        <td><div className="prb-acties">
          <Btn s icon={Pencil} disabled={bezig} onClick={() => ledenBeheren(g).then((r) => r && laad(true))}>Bewerken</Btn>
          <Btn s icon={Trash2} disabled={bezig || !!g.pg} title={g.pg ? `Hoort bij printergroep ${g.pg}: beheer die bovenaan` : 'Groep verwijderen'} onClick={() => groepWeg(g).then((ok) => ok && laad(true))}>Verwijderen</Btn>
        </div></td>
      </tr>)}
      {!d.groups.length && <tr><td colSpan={5} className="hint">Nog geen Entra-groepen voor printers: maak er een met Losse Entra-groep maken.</td></tr>}
    </tbody></table>
  </>);
}

function ledenBeheren(g) {
  return openModal((close) => <Leden g={g} close={close} />, { xl: true });
}

function Leden({ g, close }) {
  const [items, setItems] = useState(null);
  const [oud, setOud] = useState(null);
  const [nu, setNu] = useState([]);
  const [naam, setNaam] = useState(kortNaam(g.name));
  useEffect(() => {
    api('prt.kandidaten', { kind: g.kind }, { quiet: true }).then((r) => setItems(r.items)).catch(() => setItems([]));
    api('prt.groep.leden', { id: g.id }, { quiet: true }).then((r) => { const ids = r.members.map((m) => m.id); setOud(ids); setNu(ids); }).catch(() => { setOud([]); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const bewaar = async () => {
    const add = nu.filter((x) => !oud.includes(x)); const remove = oud.filter((x) => !nu.includes(x));
    const hernoem = naam.trim() && naam.trim() !== kortNaam(g.name);
    if (!add.length && !remove.length && !hernoem) { close(); return; }
    if (hernoem && !await act('prt.groep.wijzig', { id: g.id, name: naam.trim() }, { msg: 'Naam wijzigen...' })) return;
    if ((add.length || remove.length) && !await act('prt.groep.leden', { id: g.id, name: hernoem ? `Printers - ${naam.trim()}` : g.name, add, remove }, { msg: 'Leden bijwerken...' })) { if (hernoem) close(true); return; }
    close(true);
  };
  return (<>
    <h3>Entra-groep bewerken</h3>
    <label className="f">Naam (wordt 'Printers - {naam.trim() || '...'}')</label>
    <input value={naam} onChange={(e) => setNaam(e.target.value)} maxLength={100} disabled={!!g.pg} title={g.pg ? `Hoort bij printergroep ${g.pg}: de naam volgt die printergroep` : ''} />
    <label className="f">{g.kind === 'devices' ? 'Computers' : 'Medewerkers'} in deze groep ({nu.length})</label>
    <div className="hint" style={{ marginTop: 0 }}>Wijzigingen komen bij de volgende Intune-synchronisatie op de computers; bij uitrol via Datto RMM krijgen nieuwe leden de printer binnen een uur.</div>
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
  const intune = !!d.intune?.ok;
  const [gekozen, setGekozen] = useState(() => (p.rollout || []).map((g) => g.id));
  const [via, setVia] = useState(() => (p.rollout || [])[0]?.via || (['intune', 'datto'].includes(p.method) ? p.method : intune ? 'intune' : 'datto'));
  const weg = lokaal ? (via === 'intune' ? (intune ? '' : 'Deze klant heeft geen Intune; kies Datto RMM.') : (d.site ? '' : 'Kies eerst de Datto-site van deze klant (tabblad Bij de computers).')) : '';
  const bewaar = async () => {
    const groups = d.groups.filter((g) => gekozen.includes(g.id)).map((g) => ({ id: g.id, kind: g.kind, name: kortNaam(g.name) }));
    const r = lokaal ? await act('prt.uitrol.printer', { printerKey: p.key, groups, method: via }, { msg: via === 'intune' ? 'Uitrol in Intune bijwerken...' : 'Uitrollen via Datto RMM...' })
      : await act('prt.uitrol.zet', { printerKey: p.key, groups }, { msg: 'Uitrol in Intune bijwerken...' });
    if (r) { if (!lokaal) toast(`${p.name}: ${r.text}.`, 'g'); close(true); }   // eigen printers: de server meldt het al (geen dubbele melding)
  };
  return (<>
    <h3>{p.name} uitrollen</h3>
    {lokaal && <div className="prb-keuze" style={{ marginBottom: 8 }}>
      {[['intune', 'Via Intune', 'Een script in Intune installeert de printer op de computers van de gekozen groepen (bij de volgende synchronisatie). Nodig: een vaste downloadlink van de driver.'],
        ['datto', 'Via Datto RMM', 'Datto installeert de printer nu op de computers van de gekozen groepen; nieuwe leden en computers die offline waren krijgen hem later vanzelf.']].map(([v, l, u]) => (
        <label key={v} className={`chk ${(v === 'intune' && !intune) || (v === 'datto' && !d.site) ? 'uit' : ''}`} title={u}>
          <input type="radio" name="prb-via" checked={via === v} disabled={(v === 'intune' && !intune) || (v === 'datto' && !d.site)} onChange={() => setVia(v)} />
          <span><ViaBadge via={v} /> {l}</span></label>))}
    </div>}
    <div className="hint" style={{ marginTop: 0 }}>{alleenGebruikers ? 'Dit is een Universal Print-printer: Intune kan hem alleen per gebruiker uitrollen. De gekozen groepen krijgen ook toegang tot de printer.'
      : lokaal ? `${p.sub === 'share' ? 'Printer van de printserver' : 'Netwerkprinter'} (${p.ip}). Apparaatgroepen: die computers; gebruikersgroepen: de computers van die gebruikers. De printer komt voor iedereen op de computer. `
        + (via === 'intune' ? 'Stond hij via Datto RMM uitgerold, dan stopt dat (geïnstalleerde printers blijven staan).' : 'Stond hij via Intune uitgerold, dan haalt de app die toewijzing weg.')
      : p.up ? 'Gebruikersgroepen krijgen hem via Universal Print, apparaatgroepen via de printserver.' : `Printer van de printserver (${p.path}). Gebruikersgroepen: per medewerker; apparaatgroepen: voor iedereen op die computers.`}</div>
    {weg && <Msg kind="warn">{weg}</Msg>}
    <div className="prb-keuze">{d.groups.map((g) => {
      const uit = alleenGebruikers && g.kind === 'devices';
      return (<label key={g.id} className={`chk ${uit ? 'uit' : ''}`} title={uit ? 'Universal Print-printers gaan per gebruiker' : ''}>
        <input type="checkbox" disabled={uit} checked={gekozen.includes(g.id)} onChange={(e) => setGekozen(e.target.checked ? [...gekozen, g.id] : gekozen.filter((x) => x !== g.id))} />
        <span>{g.kind === 'devices' ? <Monitor size={13} /> : <Users size={13} />} {g.name.replace(/^Printers - /, '')} <small>({g.count ?? '?'} {g.kind === 'devices' ? 'apparaten' : 'gebruikers'})</small></span></label>);
    })}
    {!d.groups.length && <div className="hint">Nog geen Entra-groepen voor printers: maak er eerst een met Losse Entra-groep maken, of gebruik een printergroep (bovenaan).</div>}</div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!!weg} onClick={bewaar}>{lokaal ? (via === 'intune' ? 'Opslaan in Intune' : 'Opslaan en uitrollen') : 'Opslaan in Intune'}</Btn></div>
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
  const [std, setStd] = useState('');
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
    const sd = kies.includes(std) ? std : '';
    if (!await ask(`${kies.length} printer(s) op ${dev?.name} zetten?\n\n${d.printers.filter((p) => kies.includes(p.key)).map((p) => `- ${p.name}${p.key === sd ? ' (standaardprinter)' : ''}`).join('\n')}`, 'Installeren')) return;
    const r = await act('prt.installeer', { device: doel, printers: kies, default: sd || undefined }, { msg: 'Printers installeren via Datto...' });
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
      <Btn s v="p" icon={Plus} onClick={() => openModal((close) => <PrinterBewerken intune={!!d.intune?.ok} close={close} />, { wide: true }).then((r) => r && laad())}>Nieuwe printer</Btn>
    </div>
    {d.intune && <div className="hint" style={{ marginTop: 4 }}>{d.intune.ok ? <>Uitrol per printer via <ViaBadge via="intune" /> of <ViaBadge via="datto" /> (kies bij bewerken; automatisch = Intune).</> : <>Uitrol via <ViaBadge via="datto" title={d.intune.reason} />: {d.intune.reason}</>}</div>}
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
          <option value="">-</option><option value="standaard">Standaard</option><option value="actief">Actief</option><option value="vervangen">Vervangen / niet meer</option></select>
          {p.via && p.status !== 'vervangen' && <div style={{ marginTop: 4 }}><ViaBadge via={p.via} title={p.method && p.method !== 'auto' ? 'Zelf gekozen bij deze printer' : 'Automatisch'} /></div>}</td>
        <td>{p.ip || p.path || '-'}{p.conn === 'tcp' && p.port && p.port !== `IP_${p.ip}` && <div className="hint" style={{ margin: 0 }}>poort {p.port}</div>}{p.prefs && <div><Chip k="b" title="Standaard afdrukvoorkeuren worden bij installeren gezet">voorkeuren</Chip></div>}{p.wsdNoIp && <div className="hint" style={{ margin: 0 }}>adres onbekend: werk het component 'Printers inventaris' bij en lees opnieuw uit</div>}</td>
        <td>{p.drivers.slice(0, 2).map((x) => <div key={x.name}>{x.name}{x.versions.length ? <small> ({x.versions.join(', ')}{x.versions.length > 1 ? ' - verschillende versies' : ''})</small> : ''}
          {x.own && <> <Chip k="g">driver van het merk</Chip></>}
          {p.kind !== 'share' && (d.stored?.[x.name] === 'bewaard' ? <> <Chip k="g" title="Het driverpakket staat in de SharePoint van Justdata en kan altijd naar andere computers">bewaard</Chip></>
            : d.stored?.[x.name] === 'bezig' ? <> <Chip k="b">wordt bewaard</Chip></> : d.stored?.[x.name] ? <> <Chip k="o" title={d.stored[x.name]}>bewaren mislukt</Chip> <button type="button" className="lnk" title="Het driverpakket opnieuw via Datto ophalen en in de SharePoint van Justdata bewaren" onClick={() => opnieuwBewaren(x.name)}>opnieuw</button></> : x.url ? <> <Chip k="g" title={x.url}>downloadlink</Chip></> : null)}</div>)}
          {p.genericDriver && <div className="prb-advies">Algemene Windows-driver. Beter: de driver van {p.brand || 'het merk'}{p.model ? ` voor de ${p.model}` : ''}.
            {p.vendorUrl && <> <button type="button" className="lnk" onClick={() => api('open.url', { url: p.vendorUrl }).catch(() => null)}>Drivers van {p.brand}</button></>}</div>}
          {!['usb', 'overig'].includes(p.kind) && <button type="button" className="lnk" onClick={() => openModal((close) => <PrinterBewerken p={p} intune={!!d.intune?.ok} close={close} />, { wide: true }).then((r) => r && laad())}>{p.kind === 'share' || p.drivers.some((x) => x.own) ? 'bewerken' : 'driver van het merk instellen'}</button>}</td>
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
      {kies.length > 0 && <><label className="f" htmlFor="prb-pc-std">Als standaardprinter instellen</label>
        <select id="prb-pc-std" value={kies.includes(std) ? std : ''} onChange={(e) => setStd(e.target.value)}><option value="">Nee, standaardprinter niet wijzigen</option>
          {d.printers.filter((p) => kies.includes(p.key)).map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}</select></>}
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

// v2.148: nieuwe printer (bijv. net geleverd) of de driver van het merk instellen bij een bestaande printer.
// v2.161: volledig formulier: verbindingstype (TCP/IP, printserver, Universal Print), poortnaam (IP_<adres>), RAW/LPR, driver-URL, uitrolweg
// en standaard afdrukvoorkeuren (Set-PrintConfiguration). De backend controleert alles nog een keer (prt.klant.nieuw / prt.klant.zet).
const HOST = /^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$/;
const POORTNAAM = /^[A-Za-z0-9_.:-]{1,64}$/;
const WACHTRIJ = /^[A-Za-z0-9_.-]{1,64}$/;
const UNCPAD = /^\\\\[A-Za-z0-9][A-Za-z0-9.-]{0,62}\\[^\\/:*?"<>|]{1,80}$/;
const stuurteken = (t) => [...String(t || '')].some((ch) => ch.charCodeAt(0) < 32);
const VK = { duplex: [['', 'Standaard van de driver'], ['OneSided', 'Enkelzijdig'], ['TwoSidedLongEdge', 'Dubbelzijdig (lange zijde)'], ['TwoSidedShortEdge', 'Dubbelzijdig (korte zijde)']],
  color: [['', 'Standaard van de driver'], ['mono', 'Zwart-wit'], ['color', 'Kleur']],
  paper: [['', 'Standaard van de driver'], ['A4', 'A4'], ['A3', 'A3'], ['A5', 'A5'], ['Letter', 'Letter'], ['Legal', 'Legal']],
  tray: [['', 'Standaard van de driver'], ['AutoSelect', 'Automatisch kiezen'], ['Manual', 'Handmatige invoer']] };

function adresFout(a) {
  if (!a) return 'Vul het IP-adres of de hostnaam in.';
  if (!HOST.test(a)) return 'Alleen een IP-adres of hostnaam (geen http://, spaties of poortnummer).';
  if (/^[\d.]+$/.test(a)) {
    const delen = a.split('.');
    if (delen.length !== 4 || delen.some((x) => !x || +x > 255)) return 'Geen geldig IP-adres (vier getallen van 0 tot 255, bijv. 192.168.1.50).';
  }
  return '';
}

function xmlFout(x) {
  if (!x) return '';
  if (x.length > 8000) return 'Maximaal 8000 tekens.';
  if (/<!(DOCTYPE|ENTITY)/i.test(x)) return 'Geen DOCTYPE of ENTITY toegestaan.';
  const doc = new DOMParser().parseFromString(x, 'application/xml');
  if (doc.getElementsByTagName('parsererror').length) return 'Geen geldige XML.';
  if (doc.documentElement.localName !== 'PrintTicket') return 'Moet een PrintTicket zijn (<psf:PrintTicket ...>), bijv. uit Get-PrintConfiguration.';
  return '';
}

function PrinterBewerken({ p, intune, close }) {
  const nieuw = !p;
  const own = p?.drivers?.find((x) => x.own);
  const pr = p?.prefs || {};
  const conn0 = p ? (p.conn || (p.kind === 'share' ? 'unc' : p.kind === 'up' ? 'up' : 'tcp')) : 'tcp';
  const [f, setF] = useState({ name: p?.name || '', conn: conn0, ip: p?.ip || '', port: p?.port || '', protocol: p?.protocol || 'raw', rawPort: String(p?.rawPort || 9100),
    lprQueue: p?.lprQueue || '', path: p?.path || '', upShare: p?.upShare || '', brand: p?.brand || '', model: p?.model || '', driver: own?.name || '', driverUrl: own?.url || '',
    location: p?.location || '', status: 'actief', method: p?.method || 'auto', duplex: pr.duplex || '', color: pr.color || '', paper: pr.paper || '', tray: pr.tray || '', ticketXml: pr.ticketXml || '' });
  const [eigenPoort, setEigenPoort] = useState(!!(p?.port && p.port !== `IP_${p.ip}`));
  const [poging, setPoging] = useState(false);
  const zet = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const zetIp = (e) => { const ip = e.target.value.trim(); setF((x) => ({ ...x, ip, port: eigenPoort ? x.port : (ip ? `IP_${ip}` : '') })); };
  const zetPoort = (e) => { const v = e.target.value; setEigenPoort(!!v && v !== `IP_${f.ip}`); setF((x) => ({ ...x, port: v })); };
  const tcp = f.conn === 'tcp';
  const fouten = {};
  if (nieuw) {
    const n = f.name.trim();
    if (!n) fouten.name = 'Vul de printernaam in (zoals medewerkers hem zien).';
    else if (n.length > 100 || /[\\,]/.test(n) || stuurteken(n)) fouten.name = 'Geen \\ of komma, hooguit 100 tekens.';
  }
  if (tcp) {
    const af = adresFout(f.ip);
    if (af) fouten.ip = af;
    if (!POORTNAAM.test(f.port || (f.ip ? `IP_${f.ip}` : ''))) fouten.port = 'Alleen letters, cijfers, _ . : en - (maximaal 64 tekens).';
    if (f.protocol === 'raw' && !(+f.rawPort >= 1 && +f.rawPort <= 65535 && /^\d+$/.test(f.rawPort))) fouten.rawPort = 'Poortnummer tussen 1 en 65535 (meestal 9100).';
    if (f.protocol === 'lpr' && !WACHTRIJ.test(f.lprQueue.trim())) fouten.lprQueue = 'Vul de wachtrij in (bijv. lp of PASSTHRU).';
    if (nieuw && !f.driver.trim() && !f.driverUrl.trim()) fouten.driver = 'Vul de drivernaam of de downloadlink van het driverpakket in.';
    const xf = xmlFout(f.ticketXml.trim());
    if (xf) fouten.ticketXml = xf;
  }
  if (f.driverUrl.trim() && !/^https:\/\/\S+$/i.test(f.driverUrl.trim())) fouten.driverUrl = 'Gebruik een https-link naar het driverpakket (zip).';
  if (f.conn === 'unc' && nieuw && !UNCPAD.test(f.path.trim())) fouten.path = 'Vul het pad in als \\\\SERVER\\Printernaam (bijv. \\\\SERVER01\\Receptie-Ricoh).';
  if (f.conn === 'up') {
    const sh = f.upShare.trim();
    if (!sh || sh.length > 300 || stuurteken(sh)) fouten.upShare = 'Vul de share-link of de sharenaam in.';
    else if (sh.includes('://') && !/^https:\/\//i.test(sh)) fouten.upShare = 'Gebruik een https-link.';
  }
  const fout = (k) => (poging && fouten[k] ? <><span /><small className="prb-fout">{fouten[k]}</small></> : null);
  const opslaan = async () => {
    setPoging(true);
    if (Object.keys(fouten).length) return;
    const basis = { brand: f.brand.trim(), model: f.model.trim(), location: f.location.trim(), ...(intune && f.conn !== 'up' ? { method: f.method } : {}) };
    const tcpDeel = tcp ? { ip: f.ip.trim(), port: (f.port || `IP_${f.ip.trim()}`).trim(), protocol: f.protocol, rawPort: f.protocol === 'raw' ? +f.rawPort : undefined,
      lprQueue: f.protocol === 'lpr' ? f.lprQueue.trim() : '', driver: f.driver.trim(), driverUrl: f.driverUrl.trim(),
      prefs: { duplex: f.duplex, color: f.color, paper: f.paper, tray: f.tray, ticketXml: f.ticketXml.trim() } } : {};
    const r = nieuw
      ? await act('prt.klant.nieuw', { name: f.name.trim(), conn: f.conn, status: f.status, ...basis, ...tcpDeel, ...(f.conn === 'unc' ? { path: f.path.trim() } : {}), ...(f.conn === 'up' ? { upShare: f.upShare.trim() } : {}) }, { msg: 'Opslaan...' })
      : await act('prt.klant.zet', { key: p.key, name: p.name, ...basis, ...tcpDeel, ...(f.conn === 'up' ? { upShare: f.upShare.trim() } : {}) }, { msg: 'Opslaan...' });
    if (r) { if (nieuw) toast(`Uitrollen: met 'Op alle computers' of via een printergroep (Groepen en uitrol).`); close(true); }
  };
  return (<>
    <h3>{nieuw ? 'Nieuwe printer toevoegen' : `Printer bewerken: ${p.name}`}</h3>
    <div className="prb-form">
      {nieuw && <><label className="f" htmlFor="pb-naam">Printernaam</label><input id="pb-naam" value={f.name} onChange={zet('name')} placeholder="Bijv. Receptie Ricoh (zoals medewerkers hem zien)" autoFocus />{fout('name')}</>}
      <label className="f" htmlFor="pb-merk">Merk en model</label>
      <div className="prb-twee"><input id="pb-merk" value={f.brand} onChange={zet('brand')} placeholder="Merk, bijv. Ricoh" /><input value={f.model} onChange={zet('model')} placeholder="Model, bijv. IM C3000" aria-label="Model" /></div>
      <span className="f">Verbindingstype</span>
      {nieuw ? <div className="pk-soorten" style={{ margin: 0 }}>{[['tcp', 'TCP/IP'], ['unc', 'Printserver'], ['up', 'Universal Print']].map(([k, l]) => <button key={k} type="button" className={f.conn === k ? 'aan' : ''}
        disabled={k === 'up' && !intune} title={k === 'up' && !intune ? 'Alleen bij klanten met Intune' : ''} onClick={() => setF((x) => ({ ...x, conn: k }))}>{l}</button>)}</div>
        : <span>{{ tcp: 'TCP/IP', unc: 'Printserver', up: 'Universal Print' }[f.conn]}</span>}
      {tcp && <>
        <label className="f" htmlFor="pb-ip">IP-adres of hostnaam</label><input id="pb-ip" value={f.ip} onChange={zetIp} placeholder="Bijv. 192.168.1.50" />{fout('ip')}
        <label className="f" htmlFor="pb-poort">Poortnaam</label><input id="pb-poort" value={f.port} onChange={zetPoort} placeholder={f.ip ? `IP_${f.ip}` : 'IP_<adres>'} />{fout('port')}
        <span className="f">Protocol</span>
        <div className="prb-twee"><div className="pk-soorten" style={{ margin: 0 }}>{[['raw', 'RAW'], ['lpr', 'LPR']].map(([k, l]) => <button key={k} type="button" className={f.protocol === k ? 'aan' : ''} onClick={() => setF((x) => ({ ...x, protocol: k }))}>{l}</button>)}</div>
          {f.protocol === 'raw' ? <input value={f.rawPort} onChange={zet('rawPort')} inputMode="numeric" aria-label="RAW-poortnummer" placeholder="9100" style={{ maxWidth: 110 }} />
            : <input value={f.lprQueue} onChange={zet('lprQueue')} aria-label="LPR-wachtrij" placeholder="Wachtrij, bijv. lp" style={{ maxWidth: 200 }} />}</div>
        {fout('rawPort')}{fout('lprQueue')}
        <label className="f" htmlFor="pb-drv">Drivernaam</label><input id="pb-drv" value={f.driver} onChange={zet('driver')} placeholder={p?.drivers?.[0]?.name || 'Bijv. RICOH IM C3000 PCL 6 (zoals in het pakket)'} />{fout('driver')}
        <label className="f" htmlFor="pb-url">Driver-URL</label><input id="pb-url" value={f.driverUrl} onChange={zet('driverUrl')} placeholder="https://... (zip met .inf, van het merk)" />{fout('driverUrl')}
      </>}
      {f.conn === 'unc' && <><label className="f" htmlFor="pb-pad">Pad op de printserver</label>
        {nieuw ? <input id="pb-pad" value={f.path} onChange={zet('path')} placeholder="\\SERVER01\Receptie-Ricoh" /> : <code>{f.path}</code>}{fout('path')}</>}
      {f.conn === 'up' && <><label className="f" htmlFor="pb-up">Universal Print-share</label><input id="pb-up" value={f.upShare} onChange={zet('upShare')} placeholder="Sharenaam of https-link" />{fout('upShare')}</>}
      {!tcp && f.driverUrl && fout('driverUrl')}
      <label className="f" htmlFor="pb-plek">Plek (optioneel)</label><input id="pb-plek" value={f.location} onChange={zet('location')} placeholder="Bijv. 1e verdieping, bij de receptie" />
      {nieuw && <><label className="f" htmlFor="pb-st">Status</label><select id="pb-st" value={f.status} onChange={zet('status')}><option value="actief">Actief</option><option value="standaard">Standaard (de printer van de klant)</option></select></>}
      {intune && f.conn !== 'up' && <><span className="f">Uitrollen via</span>
        <div className="pk-soorten" style={{ margin: 0 }}>{[['auto', 'Automatisch (groep)'], ['intune', 'Intune'], ['datto', 'Datto RMM']].map(([k, l]) => <button key={k} type="button" className={f.method === k ? 'aan' : ''} onClick={() => setF((x) => ({ ...x, method: k }))}>{l}</button>)}</div></>}
    </div>
    {!intune && <div className="hint">Deze klant heeft geen Intune: de printer gaat via <ViaBadge via="datto" />.</div>}
    {tcp && <details className="prb-vk" open={!!(f.duplex || f.color || f.paper || f.tray || f.ticketXml)}>
      <summary>Standaard afdrukvoorkeuren (optioneel)</summary>
      <div className="prb-form">
        <label className="f" htmlFor="pb-dup">Dubbelzijdig</label><select id="pb-dup" value={f.duplex} onChange={zet('duplex')}>{VK.duplex.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <label className="f" htmlFor="pb-kl">Kleurmodus</label><select id="pb-kl" value={f.color} onChange={zet('color')}>{VK.color.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <label className="f" htmlFor="pb-pap">Papierformaat</label><select id="pb-pap" value={f.paper} onChange={zet('paper')}>{VK.paper.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <label className="f" htmlFor="pb-lade">Papierlade</label><select id="pb-lade" value={f.tray} onChange={zet('tray')}>{VK.tray.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <label className="f" htmlFor="pb-xml">Geavanceerd: PrintTicket-XML</label>
        <textarea id="pb-xml" rows={4} value={f.ticketXml} onChange={zet('ticketXml')} placeholder="<psf:PrintTicket ...> (bijv. uit Get-PrintConfiguration). Leeg laten als je het niet nodig hebt." spellCheck={false} />{fout('ticketXml')}
      </div>
      <div className="hint" style={{ margin: 0 }}>Wordt na het installeren gezet met Set-PrintConfiguration. Kent de driver een keuze niet, dan meldt de installatie dat (LET OP) en blijft de printer gewoon werken.</div>
    </details>}
    {tcp && <div className="hint">Gebruik de driver van het merk voor het juiste model (niet de algemene Windows-driver): het driverpakket van de fabrikant (zip met .inf, geen setup.exe), bijvoorbeeld via een downloadlink in SharePoint.
      Klopt de drivernaam niet precies, dan kiest de installatie het model in het pakket dat het best bij de printer past.</div>}
    {poging && Object.keys(fouten).length > 0 && <Msg kind="err">Controleer de gemarkeerde velden; er is nog niets opgeslagen.</Msg>}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" onClick={opslaan}>Opslaan</Btn></div>
  </>);
}
