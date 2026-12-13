// Bewaking > Netwerk (UniFi): per klant het netwerk inzichtelijk. Links alle klanten (status, apparaten, clients), rechts per
// locatie (UniFi-site): overzicht met internetverbinding en aandachtspunten, apparaten (poorten, radio's, belasting, herstarten,
// PoE uit/aan), verbonden apparaten, wifi (wachtwoord inzien/wijzigen), netwerken/VLAN's (adresbereik, DHCP, DNS wijzigen), VPN en firewall. Netwerkrapport (PDF) voor de klant.
// Koppeling (API-sleutel) alleen de app-beheerder (UnifiKoppeling, Instellingen). Openen vanuit het bedrijfsvenster: naarNetwerk().
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArrowLeft, Ban, Building2, CheckCircle2, Copy, ExternalLink, Eye, EyeOff, FileText, Globe, Link2, Lock, Network, Pencil, Plug, Power, RadioTower, RefreshCw, RotateCcw, Router,
  Search, Server, Shield, Trash2, Unlock, UserCheck, UserX, Users, Wifi, WifiOff, X } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Check, Chip, Loading, SearchBox, SubNav } from './ui.jsx';
import { Avatar, Hero, Kpi } from './Rijk.jsx';
import { Lijn } from './Grafiek.jsx';
import { doorgeven, openBedrijf } from './store.jsx';

const NAAM = { err: 'Geen verbinding', warn: 'Internet niet goed', ok: 'Werkt', rust: 'Niet in gebruik' };
const naamVan = (s) => (s.state === 'rust' && !s.unused ? (s.counts.devices ? 'Al langer uit' : 'Leeg') : NAAM[s.state]);
const toonLocatie = (g, s) => g.sites.length > 1 || !g.name.toLowerCase().startsWith(s.name.toLowerCase());   // zelfde naam niet twee keer tonen
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });
const BEV = { WPA2_PERSONAL: 'WPA2', WPA3_PERSONAL: 'WPA3', WPA2_WPA3_PERSONAL: 'WPA2/WPA3', WPA2_ENTERPRISE: 'WPA2 Enterprise', WPA3_ENTERPRISE: 'WPA3 Enterprise', OPEN: 'Open' };
const pct = (v) => (v == null ? '-' : `${String(v).replace('.', ',')}%`);
const snel = (bps) => (bps == null ? '-' : bps > 1e6 ? `${(bps / 1e6).toFixed(1).replace('.', ',')} Mbit/s` : `${Math.round(bps / 1e3)} kbit/s`);
const duur = (s) => { if (!s) return '-'; const d = Math.floor(s / 86400); const u = Math.floor((s % 86400) / 3600); return d ? `${d} d ${u} u` : `${u} u ${Math.floor((s % 3600) / 60)} m`; };
const sinds = (t) => { const x = Date.parse(t || ''); return isNaN(x) ? '' : new Date(x).toLocaleString('nl-NL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };

const Pfsense = lazy(() => import('./Pfsense.jsx'));
const Draytek = lazy(() => import('./Draytek.jsx'));
const Orbi = lazy(() => import('./Orbi.jsx'));

// Netwerk heeft twee delen: klantnetwerken (UniFi) en servernetwerken (pfSense, via Datto). Keuze onthouden.
export default function Netwerk() {
  const [soort, setSoort] = useState(() => (doorgeven.unifiKlant != null ? 'unifi' : localStorage.getItem('net.soort') || 'unifi'));
  const kies = (x) => { setSoort(x); localStorage.setItem('net.soort', x); };
  const wissel = (
    <span className="pf-wissel">
      <button type="button" className={soort === 'unifi' ? 'on' : ''} onClick={() => kies('unifi')}><Wifi size={14} /> Klantnetwerken</button>
      <button type="button" className={soort === 'pfsense' ? 'on' : ''} onClick={() => kies('pfsense')}><Server size={14} /> Servernetwerken</button>
      <button type="button" className={soort === 'draytek' ? 'on' : ''} onClick={() => kies('draytek')}><Router size={14} /> DrayTek</button>
      <button type="button" className={soort === 'orbi' ? 'on' : ''} onClick={() => kies('orbi')}><Wifi size={14} /> Orbi</button>
    </span>);
  useEffect(() => { const h = () => kies('unifi'); window.addEventListener('jd-unifi', h); return () => window.removeEventListener('jd-unifi', h); }, []);
  useEffect(() => { const h = (e) => kies(e.detail); window.addEventListener('jd-net', h); return () => window.removeEventListener('jd-net', h); }, []);
  if (soort === 'orbi') return <Suspense fallback={<div className="klanten breed"><Loading /></div>}><Orbi wissel={wissel} /></Suspense>;
  if (soort === 'draytek') return <Suspense fallback={<div className="klanten breed"><Loading /></div>}><Draytek wissel={wissel} /></Suspense>;
  return soort === 'pfsense' ? <Suspense fallback={<div className="klanten breed"><Loading /></div>}><Pfsense wissel={wissel} /></Suspense> : <Unifi wissel={wissel} />;
}

const IN_GEBRUIK = { ok: 0, warn: 1, err: 2 };
const som = (rijen, k) => rijen.reduce((a, { s }) => a + (s.counts[k] || 0), 0);
const isUit = (x) => x.status && x.status !== 'online';

function Unifi({ wissel }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [beeld, setBeeld] = useState('');   // welk overzicht: '' = alle netwerken, anders de sleutel van het getal waarop is geklikt
  const [klant, setKlant] = useState(doorgeven.unifiKlant != null ? `${doorgeven.unifiKlant}` : '');
  const [site, setSite] = useState('');
  const [naar, setNaar] = useState(null);   // {tab, soort}: direct op het juiste tabblad van een locatie openen
  const laad = (fresh) => api('un.overzicht', { fresh }, { quiet: !!d }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); doorgeven.unifiKlant = undefined; const t = setInterval(() => laad(false), 120000); return () => clearInterval(t); }, []);
  useEffect(() => { const h = (e) => { setKlant(`${e.detail.companyId}`); setSite(''); setNaar(null); }; window.addEventListener('jd-unifi', h); return () => window.removeEventListener('jd-unifi', h); }, []);
  if (!d) return <div className="klanten breed"><Loading text="Netwerken ophalen uit UniFi..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="warn">{d.error}</Msg></div>;
  if (!d.configured) return <div className="klanten breed"><Hero icon={Network} titel="Netwerk (UniFi)" sub="Netwerken van alle klanten via UniFi." acties={wissel} />{d.admin ? <UnifiKoppeling klaar={() => laad(true)} /> : <Msg kind="info">UniFi is nog niet gekoppeld. De app-beheerder koppelt dit onder Instellingen &gt; UniFi.</Msg>}</div>;
  const gekozen = d.customers.find((g) => g.id === klant || `${g.companyId}` === klant);
  const open = (g, s, tab, soort) => { setKlant(g.id); setSite(s?.key || ''); setNaar(tab ? { tab, soort } : null); window.scrollTo?.(0, 0); };
  const ververs = <Btn icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>;
  if (gekozen) return (
    <div className="klanten breed">
      <div className="unl-terug"><Btn icon={ArrowLeft} onClick={() => { setKlant(''); setSite(''); setNaar(null); }}>Alle netwerken</Btn>
        <select aria-label="Andere klant kiezen" value={gekozen.id} onChange={(e) => { setKlant(e.target.value); setSite(''); setNaar(null); }}>{d.customers.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}</select><span /></div>
      <Klant g={gekozen} site={site} setSite={(k) => { setSite(k); setNaar(null); }} naar={naar} herlaad={() => laad(true)} />
    </div>);
  const zoek = ({ g, s }) => !q || `${g.name} ${s.name} ${s.host} ${s.isp} ${s.gateway.model} ${(s.devices || []).map((x) => `${x.name} ${x.ip}`).join(' ')}`.toLowerCase().includes(q.toLowerCase());
  const alles = d.customers.flatMap((g) => g.sites.map((s) => ({ g, s })));
  const actief = alles.filter(({ s }) => s.state !== 'rust');
  const werkt = actief.filter(({ s }) => s.state !== 'err');
  const rust = alles.filter(({ s }) => s.state === 'rust').filter(zoek);
  const mis = actief.length - werkt.length;
  const getal = { werkt: werkt.length, err: mis, clients: som(werkt, 'wifiClients') + som(werkt, 'wiredClients'), apparaten: som(werkt, 'devices'), uit: som(werkt, 'offline'), updates: som(werkt, 'updates') };
  const kies = (k) => { setBeeld(beeld === k ? '' : k); };
  const kpi = (k) => ({ n: getal[k].toLocaleString('nl-NL'), on: beeld === k, onClick: () => kies(k) });
  const gebruik = async (s, unused) => { if (await act('un.gebruik', { key: s.key, unused }, { msg: 'Opslaan...' })) { toast(unused ? `${s.name} staat nu onder Niet in gebruik.` : `${s.name} telt weer mee.`, 'g'); laad(false); } };
  const TITEL = { '': 'Alle netwerken', werkt: 'Netwerken die werken', err: 'Geen verbinding', clients: 'Waar zitten de meeste apparaten op', apparaten: 'Netwerkapparatuur per netwerk', uit: 'Apparatuur die uit staat', updates: 'Firmware-updates die klaarstaan' };
  const basis = (beeld === 'err' ? actief.filter(({ s }) => s.state === 'err') : beeld ? werkt : actief).filter(zoek)
    .sort((a, b) => IN_GEBRUIK[a.s.state] - IN_GEBRUIK[b.s.state] || a.g.name.localeCompare(b.g.name, 'nl') || a.s.name.localeCompare(b.s.name, 'nl'));
  const kaarten = (rijen) => <div className="unn-raster">{rijen.map(({ g, s }) => <NetKaart key={s.key} g={g} s={s} open={open} gebruik={gebruik} />)}</div>;
  const groep = (st, titel) => { const r = basis.filter(({ s }) => s.state === st); return r.length > 0 && <section key={st}><h3 className={`unn-kop ${st}`}><span className={`un-stip ${st}`} />{titel}<em>{r.length}</em></h3>{kaarten(r)}</section>; };
  return (
    <div className="klanten breed">
      <Hero icon={Network} titel="Klantnetwerken" sub={`${d.totals.customers} klanten, stand van ${d.at}. Klik op een getal voor dat overzicht.`} acties={<>{wissel}{ververs}</>}>
        <Kpi icon={CheckCircle2} l="netwerken werken" s={`van de ${actief.length} in gebruik`} k="g" {...kpi('werkt')} />
        <Kpi icon={WifiOff} l="zonder verbinding" s={mis ? 'bekijk welke' : 'alles is bereikbaar'} k={mis ? 'r' : 'g'} {...kpi('err')} />
        <Kpi icon={Users} l="verbonden apparaten" s="per netwerk" k="c" {...kpi('clients')} />
        <Kpi icon={Router} l="netwerkapparaten" s="routers, switches, wifi" k="b" {...kpi('apparaten')} />
        <Kpi icon={Power} l="apparaten uit" s={getal.uit ? 'welke en waar' : 'alles staat aan'} k={getal.uit ? 'o' : 'g'} {...kpi('uit')} />
        <Kpi icon={RotateCcw} l="firmware-updates" s="klaar om te installeren" k="p" {...kpi('updates')} />
      </Hero>
      <div className="unn-balk"><h2>{TITEL[beeld]}</h2>{beeld && <Btn s icon={X} onClick={() => setBeeld('')}>Alle netwerken tonen</Btn>}
        <SearchBox value={q} onChange={setQ} placeholder="Zoek klant, locatie, provider of apparaat..." /></div>
      {beeld === 'clients' ? <Ranglijst rijen={basis} open={open} />
        : ['apparaten', 'uit', 'updates'].includes(beeld) ? <Apparatuur rijen={basis} soort={beeld} open={open} />
          : <>{groep('ok', 'Werkt')}{groep('warn', 'Werkt, maar het internet is niet goed')}{groep('err', 'Geen verbinding')}</>}
      {!basis.length && <div className="card unn-leeg">{q ? 'Niets gevonden. Pas de zoekterm aan.' : beeld === 'err' ? 'Alle netwerken zijn bereikbaar.' : 'Geen netwerken.'}</div>}
      {!beeld && rust.length > 0 && <details className="card unl-rust" open={!!q || undefined}>
        <summary><b>Niet in gebruik, leeg of al langer uit ({rust.length})</b></summary>
        {rust.map(({ g, s }) => (
          <div key={s.key} className="unl-mis"><button type="button" className="unl-naam" onClick={() => open(g, s)}><b>{g.name}{toonLocatie(g, s) ? ` · ${s.name}` : ''}</b><small>{s.reasons[0]}{s.since ? `, sinds ${s.since}` : ''}</small></button>
            {s.unused ? <Btn s onClick={() => gebruik(s, false)}>Weer in gebruik</Btn> : s.counts.devices > 0 && <Btn s onClick={() => gebruik(s, true)}>Niet meer in gebruik</Btn>}</div>))}
      </details>}
    </div>);
}

const UUR = ['niet gemeten', 'goed', 'matig', 'geen internet'];
// De laatste 24 uur in blokjes, zoals een statuspagina
function Uren({ u }) {
  if (!u?.some(Boolean)) return <div className="unn-uren" title="Nog geen metingen per uur">{Array.from({ length: 24 }, (_, i) => <i key={i} />)}</div>;
  const nu = new Date();
  return <div className="unn-uren" role="img" aria-label={`Internet laatste 24 uur: ${u.filter((x) => x === 1).length} uur goed, ${u.filter((x) => x > 1).length} uur niet goed`}>{u.map((x, i) => { const t = new Date(nu - (23 - i) * 36e5); return <i key={i} className={`u${x}`} title={`rond ${String(t.getHours()).padStart(2, '0')}:00: ${UUR[x]}`} />; })}</div>;
}

// Een locatie: stand, internet van de laatste dag en de aantallen. Elk getal opent het bijbehorende tabblad.
function NetKaart({ g, s, open, gebruik }) {
  const n = s.counts;
  const m = s.metrics || {};
  const weg = s.state === 'err';
  const G = ({ icon: I, v, l, tab, soort }) => <button type="button" className={v ? '' : 'nul'} onClick={() => open(g, s, tab, soort)} title={`${l} bekijken`}><I size={15} /><b>{v}</b><span>{l}</span></button>;
  const up = s.wanUptime ?? m.uptime;
  return (
    <article className={`unn-kaart ${s.state}`}>
      <button type="button" className="unn-titel" onClick={() => open(g, s)}>
        <Avatar t={g.name} /><span><b>{g.name}</b><small>{[toonLocatie(g, s) && s.name, s.isp].filter(Boolean).join(' · ') || s.host}</small></span>
        <em>{weg ? 'Geen verbinding' : s.state === 'warn' ? 'Internet matig' : 'Werkt'}</em>
      </button>
      {weg ? <p className="unn-weg">{s.reasons[0]}{s.since ? `, sinds ${s.since}` : ''}.</p> : n.gateways > 0 ? <div className="unn-net">
        <Uren u={m.hours} />
        <div><span>Internet <b>{pct(up)}</b></span>{m.latency != null && <span>Vertraging <b>{String(m.latency).replace('.', ',')} ms</b></span>}{m.loss != null && <span>Verlies <b>{pct(m.loss)}</b></span>}</div>
      </div> : <div className="unn-net"><div><span>Geen UniFi-router: het internet wordt hier niet gemeten.</span></div></div>}
      <div className="unn-getal">
        <G icon={Wifi} v={n.wifiClients} l="via wifi" tab="clients" soort="WIRELESS" /><G icon={Plug} v={n.wiredClients} l="via kabel" tab="clients" soort="WIRED" />
        <G icon={RadioTower} v={n.wifiDevices} l="wifi-punten" tab="apparaten" /><G icon={Server} v={n.wiredDevices} l="switches" tab="apparaten" />
      </div>
      <div className="unn-voet">
        <span>{n.gateways ? s.gateway.model || 'UniFi-router' : 'geen UniFi-router'}</span>
        {n.gateways > 0 && <span>{s.gateway.ips && s.gateway.ips !== 'disabled' ? 'inbraakdetectie aan' : 'inbraakdetectie uit'}</span>}
        {n.ssids > 0 && <span>{n.ssids} {n.ssids === 1 ? 'wifi-netwerk' : 'wifi-netwerken'}</span>}
        {n.guests > 0 && <span>{n.guests} {n.guests === 1 ? 'gast' : 'gasten'}</span>}
        {!weg && n.offline > 0 && <button type="button" className="uit" onClick={() => open(g, s, 'apparaten')}>{n.offline} uit</button>}
        {n.updates > 0 && <button type="button" onClick={() => open(g, s, 'apparaten')}>{n.updates} {n.updates === 1 ? 'update' : 'updates'}</button>}
        {weg && <button type="button" onClick={() => gebruik(s, true)} title="Bestaat dit netwerk niet meer? Dan telt het niet langer mee als storing. In UniFi verandert niets.">Niet meer in gebruik</button>}
      </div>
    </article>);
}

// Verbonden apparaten per netwerk, meeste bovenaan
function Ranglijst({ rijen, open }) {
  const r = rijen.map((x) => ({ ...x, n: x.s.counts.wifiClients + x.s.counts.wiredClients })).sort((a, b) => b.n - a.n);
  const max = Math.max(1, ...r.map((x) => x.n));
  return (
    <div className="card unn-rang">
      <div className="unn-legenda"><span className="wifi">via wifi</span><span className="kabel">via kabel</span></div>
      {r.map(({ g, s, n }) => (
        <button type="button" key={s.key} onClick={() => open(g, s, 'clients')} title={`${s.counts.wifiClients} via wifi, ${s.counts.wiredClients} via kabel`}>
          <span><b>{g.name}</b>{toonLocatie(g, s) && <small>{s.name}</small>}</span>
          <i><u className="wifi" style={{ width: `${(s.counts.wifiClients / max) * 100}%` }} /><u className="kabel" style={{ width: `${(s.counts.wiredClients / max) * 100}%` }} /></i>
          <strong>{n}</strong><small>{s.counts.wifiClients} wifi · {s.counts.wiredClients} kabel{s.counts.guests ? ` · ${s.counts.guests} gast` : ''}</small>
        </button>))}
    </div>);
}

// Alle apparatuur, wat uit staat of waar een update voor is, per netwerk
function Apparatuur({ rijen, soort, open }) {
  const f = { uit: isUit, updates: (x) => x.update, apparaten: () => true }[soort];
  const tel = { uit: 'offline', updates: 'updates', apparaten: 'devices' }[soort];
  const r = rijen.filter(({ s }) => s.counts[tel] > 0).sort((a, b) => a.g.name.localeCompare(b.g.name, 'nl'));
  if (!r.length) return <div className="card unn-leeg">{soort === 'uit' ? 'Alle apparatuur staat aan.' : soort === 'updates' ? 'Er staan geen updates klaar.' : 'Geen apparatuur gevonden.'}</div>;
  return <div className="unn-lijst">{r.map(({ g, s }) => {
    const l = (s.devices || []).filter(f);
    return (
      <div key={s.key} className="card">
        <button type="button" className="unn-titel" onClick={() => open(g, s, 'apparaten')}><Avatar t={g.name} klein /><span><b>{g.name}</b>{toonLocatie(g, s) && <small>{s.name}</small>}</span><em>{s.counts[tel]}</em></button>
        {l.map((x) => <div key={x.id} className="unn-app"><span className={`un-stip ${isUit(x) ? 'err' : 'ok'}`} /><b>{x.name}</b><span>{x.model}</span><span>{soort === 'updates' ? `${x.version || '?'}${x.updateTo ? ` naar ${x.updateTo}` : ''}` : soort === 'uit' ? `staat uit${x.ip ? ` · ${x.ip}` : ''}` : `${x.ip || ''}`}</span></div>)}
        {!l.length && <div className="hint" style={{ margin: 0 }}>Klik op de naam om te zien welke apparaten dit zijn.</div>}
      </div>);
  })}</div>;
}

function Klant({ g, site, setSite, naar, herlaad }) {
  const s = g.sites.find((x) => x.key === site) || g.sites[0];
  const rapport = async () => {
    const r = await openModal((close) => <RapportKeuze g={g} close={close} />);
    const x = r && await act('un.pdf', { keys: r.keys, clients: r.clients, company: g.name }, { msg: 'Netwerkrapport maken (alle details ophalen)...' });
    if (x) toast(`Netwerkrapport gemaakt en geopend${x.path ? `: ${x.path}` : ''}.`, 'g');
  };
  return <Site s={s} g={g} naar={naar} setSite={setSite} rapport={rapport} herlaad={herlaad} key={`${s.key}${naar?.tab || ''}${naar?.soort || ''}`} />;
}

function RapportKeuze({ g, close }) {
  const [keys, setKeys] = useState(g.sites.map((s) => s.key));
  const [clients, setClients] = useState(false);
  return (<>
    <h3>Netwerkrapport voor {g.name}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Een PDF in de huisstijl om met de klant te delen: internetverbinding (beschikbaarheid, vertraging, pakketverlies), netwerkapparatuur met firmware, wifi-netwerken, interne netwerken en VPN. Wordt opgeslagen in Downloads.</div>
    {g.sites.length > 1 && g.sites.map((s) => <Check key={s.key} checked={keys.includes(s.key)} onChange={(v) => setKeys(v ? [...keys, s.key] : keys.filter((k) => k !== s.key))}>{s.name}</Check>)}
    <Check checked={clients} onChange={setClients}>Ook de lijst met verbonden apparaten (namen en IP-adressen)</Check>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={FileText} disabled={!keys.length} onClick={() => close({ keys, clients })}>Rapport maken</Btn></div>
  </>);
}

function Site({ s, g, naar, setSite, rapport, herlaad }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState(naar?.tab || 'overzicht');
  const [soort, setSoort] = useState(naar?.soort || '');
  const ga = (t2, k = '') => { setSoort(k); setTab(t2); };
  const laad = (fresh) => api('un.site', { key: s.key, fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); }, [s.key]);
  // details (poorten, radio's, belasting, adresbereik) vullen zich op de achtergrond aan: elke 2,5 s bijwerken zolang dat loopt
  useEffect(() => {
    if (!d?.detailsBusy || (d.detailsFout || 0) >= 5) return undefined;   // D11: na een fout opnieuw proberen; na 5 keer stoppen met een melding
    const t = setTimeout(() => api('un.site.details', { key: s.key }, { quiet: true }).then((r) => setD((o) => (o ? { ...o, devices: r.devices.length ? r.devices : o.devices, networks: r.networks.length ? r.networks : o.networks, clients: r.clients?.length ? r.clients : o.clients, vlanError: r.vlanError, vlanPorts: r.vlanPorts, netconf: r.netconf, manage: r.manage, detailsBusy: r.detailsBusy, progress: r.progress, detailsFout: 0 } : o))).catch(() => setD((o) => (o ? { ...o, detailsFout: (o.detailsFout || 0) + 1 } : o))), 2500);
    return () => clearTimeout(t);
  }, [d, s.key]);
  const koppel = async () => {
    const r = await openModal((close) => <BedrijfKiezen s={s} close={close} />);
    if (r && await act('un.toewijzen', { key: s.key, companyId: r.id ?? '', companyName: r.name || '' }, { msg: 'Koppeling opslaan...' })) { toast(r.id != null ? `Gekoppeld aan ${r.name}.` : 'Koppeling opgeheven.', 'g'); herlaad(); }
  };
  const n = s.counts;
  return (<>
    <Hero icon={Router} titel={`${g.name}${toonLocatie(g, s) ? ` · ${s.name}` : ''}`} sub={[naamVan(s) + (s.since ? ` sinds ${s.since}` : ''), s.isp, s.gateway.model, s.hostIp, s.hostVersion && `UniFi OS ${s.hostVersion}`].filter(Boolean).join(' · ')}
      acties={<><Btn v="p" icon={FileText} onClick={rapport} title="PDF voor de klant: internetverbinding, apparaten, wifi en netwerken">Netwerkrapport</Btn>
        {g.companyId != null && <Btn icon={Building2} onClick={() => openBedrijf(g.companyId)}>Bedrijf</Btn>}
        <Btn icon={Link2} onClick={koppel} title={`Aan welk Autotask-bedrijf hoort deze locatie?${s.company ? ` Nu: ${s.company}${s.assigned ? '' : ' (op naam gevonden)'}` : ''}`}>{s.company ? 'Koppeling' : 'Koppelen aan bedrijf'}</Btn>
        <Btn icon={ExternalLink} onClick={() => openUrl(d?.url || `https://unifi.ui.com/consoles/${s.hostId}/network/default/dashboard`)}>UniFi</Btn>
        <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }} title="Vernieuwen" /></>}>
      <Kpi icon={Globe} n={pct(s.wanUptime)} l="internet (24 uur)" s={s.isp || 'provider onbekend'} k={s.wanUptime != null && s.wanUptime < 99 ? 'o' : 'g'} onClick={() => ga('overzicht')} />
      <Kpi icon={Wifi} n={n.wifiClients} l="via wifi" s={n.guests ? `waarvan ${n.guests} gasten` : 'nu verbonden'} k="c" onClick={() => ga('clients', 'WIRELESS')} />
      <Kpi icon={Plug} n={n.wiredClients} l="via kabel" s="nu verbonden" k="b" onClick={() => ga('clients', 'WIRED')} />
      <Kpi icon={Router} n={`${n.devices - n.offline}/${n.devices}`} l="netwerkapparaten aan" s={`${n.wifiDevices} wifi-punten, ${n.wiredDevices} switches`} k={n.offline ? 'o' : 'g'} onClick={() => ga('apparaten')} />
      <Kpi icon={RotateCcw} n={n.updates} l="firmware-updates" s={n.updates ? 'klaar om te installeren' : 'alles is bijgewerkt'} k={n.updates ? 'p' : 'g'} onClick={() => ga('apparaten', 'let')} />
    </Hero>
    {g.sites.length > 1 && <SubNav items={g.sites.map((x) => [x.key, <><span className={`un-stip ${x.state}`} /> {x.name}</>])} value={s.key} onChange={setSite} />}
    {s.multi && <div className="hint">Deze console beheert {s.siblings} locaties van meerdere klanten; de klant is op de naam van de locatie gezocht.</div>}
    {!d ? <Loading text="Gegevens ophalen bij de console..." /> : d.error && d.connector !== false ? <Msg kind="warn">{d.error}</Msg> : <>
      {!d.connector && <Msg kind="info">{d.error || 'Van deze console zijn alleen de basisgegevens beschikbaar.'}</Msg>}
      <SubNav items={[['overzicht', 'Overzicht'], ['apparaten', `Apparaten (${d.devices.length})`], ...(d.connector ? [['clients', `Verbonden (${d.clients.length})`], ['wifi', `Wifi (${d.wifi.length})`], ['netwerken', `Netwerken (${d.networks.length})`]] : [])]} value={tab} onChange={(k) => ga(k)} />
      {d.detailsFout >= 5 && <Msg kind="warn"><div className="dty-balk"><span>Details aanvullen (poorten, radio's en adresbereik) lukt nu niet.</span><Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw</Btn></div></Msg>}
      {d.detailsBusy && d.progress?.todo > 0 && <div className="un-voortgang"><RefreshCw size={12} className="un-draai" /> Details aanvullen ({d.progress.stage === 'vlans' ? "VLAN's per poort" : d.progress.stage === 'netwerken' ? 'adresbereik van de netwerken' : d.progress.stage === 'apparaten' ? 'poorten en radio\'s' : 'belasting en uptime'}) · {Math.round((d.progress.done / d.progress.todo) * 100)}%<span style={{ width: `${Math.round((d.progress.done / d.progress.todo) * 100)}%` }} /></div>}
      {tab === 'overzicht' ? <Overzicht d={d} />
        : tab === 'apparaten' ? <Apparaten key={soort} d={d} s={s} laad={laad} let={soort === 'let'} />
          : tab === 'clients' ? <Clients key={soort} d={d} s={s} laad={laad} begin={soort} />
            : tab === 'wifi' ? <WifiLijst d={d} s={s} laad={laad} />
              : <Netwerken d={d} s={s} laad={laad} />}
    </>}
  </>);
}

const Tegel = ({ icon: I, n, l, s, k }) => <div className={`un-tegel k-${k}`}><I size={16} /><b>{n}</b><span>{l}</span><small>{s}</small></div>;

function Overzicht({ d }) {
  const [p, setP] = useState('24h');
  const m = d[`isp${p}`] || {};
  const pts = (m.points || []).filter((x) => x.lat != null);
  const stap = Math.max(1, Math.ceil(pts.length / 120));
  const reeks = pts.filter((_, i) => i % stap === 0);
  const lab = reeks.map((x) => { const t = new Date(x.t); return p === '24h' ? t.toLocaleTimeString('nl-NL', { hour: '2-digit', minute: '2-digit' }) : `${t.getDate()}-${t.getMonth() + 1}`; });
  return (<>
    <Card title="Internetverbinding" icon={Globe} right={<SubNav items={[['24h', '24 uur'], ['7d', '7 dagen']]} value={p} onChange={setP} />}>
      <div className="un-tegels">
        <Tegel icon={Globe} n={pct(m.uptime)} l="beschikbaar" s={m.isp || d.site.isp || ''} k={m.uptime != null && m.uptime < 99.5 ? 'o' : 'g'} />
        <Tegel icon={RefreshCw} n={m.latency != null ? `${String(m.latency).replace('.', ',')} ms` : '-'} l="gemiddelde vertraging" s={m.maxLatency ? `hoogste ${m.maxLatency} ms` : ''} k={m.latency >= 60 ? 'o' : 'g'} />
        <Tegel icon={AlertTriangle} n={pct(m.loss)} l="pakketverlies" s="hoort 0% te zijn" k={m.loss >= 1 ? 'o' : 'g'} />
        <Tegel icon={Server} n={d.wans.length || d.site.counts.wans || '-'} l="internetlijnen" s={d.wans.map((w) => w.name).join(', ')} k="b" />
      </div>
      {reeks.length > 3 ? <Lijn labels={lab} reeksen={[{ naam: 'Vertraging', kleur: 'hd', waarden: reeks.map((x) => x.lat) }]} eenheid=" ms" hoogte={200} />
        : <div className="hint">Nog geen metingen van de internetverbinding.</div>}
    </Card>
    <div className="un-twee">
      <Card title="Beveiliging en toegang" icon={Shield}>
        <Regel l="Inbraakdetectie (IPS)" v={d.site.gateway.ips && d.site.gateway.ips !== 'disabled' ? `aan (${d.site.gateway.ips})` : 'uit'} />
        <Regel l="Firewallregels" v={d.firewall ?? '-'} />
        <Regel l="VPN-servers" v={(d.vpn || []).map((v) => `${v.name}${v.type ? ` (${v.type.toLowerCase()})` : ''}`).join(', ') || 'geen'} />
        <Regel l="Site-to-site VPN" v={(d.tunnels || []).map((v) => v.name).join(', ') || 'geen'} />
        <Regel l="Open wifi zonder wachtwoord" v={(d.wifi || []).filter((w) => String(w.security).toUpperCase() === 'OPEN').map((w) => w.name).join(', ') || 'geen'} />
      </Card>
      <Card title="Opbouw" icon={Network}>
        <Regel l="Netwerken (VLAN's)" v={(d.networks || []).map((x) => `${x.name}${x.vlan ? ` (${x.vlan})` : ''}`).join(', ') || '-'} />
        <Regel l="Wifi-netwerken" v={(d.wifi || []).map((w) => w.name).join(', ') || '-'} />
        <Regel l="Gateway" v={d.site.gateway.model || '-'} />
        <Regel l="Tijdzone" v={d.site.timezone || '-'} />
      </Card>
    </div>
  </>);
}

const Regel = ({ l, v }) => <div className="un-regel"><span>{l}</span><b>{v}</b></div>;

const STAAT = { ONLINE: ['g', 'online'], OFFLINE: ['r', 'offline'], UPDATING: ['b', 'wordt bijgewerkt'], PENDING_ADOPTION: ['o', 'nog toevoegen'], ADOPTING: ['b', 'wordt toegevoegd'], GETTING_READY: ['b', 'start op'] };
const SOORT = [['gateway', 'Router en gateway', Router], ['switch', 'Switches', Server], ['ap', 'Wifi-punten', Wifi], ['overig', 'Overige apparaten', Plug]];
const procent = (v) => (v == null ? null : Math.round(v));

function Apparaten({ d, s, laad, let: let_ }) {
  const [q, setQ] = useState('');
  const [alleenProblemen, setAP] = useState(!!let_);
  const herstart = async (x) => {
    if (!await ask(`${x.name} herstarten?\n\nHet apparaat is ongeveer 2 minuten weg. ${x.kind === 'gateway' ? 'Dit is de router: de hele locatie is zo lang zonder internet.' : 'Apparaten die erop aangesloten zijn, verliezen zo lang de verbinding.'}`, 'Herstarten', true)) return;
    if (await act('un.device.restart', { key: s.key, deviceId: x.id, name: x.name, localSiteId: d.localSiteId }, { msg: 'Herstart sturen...' })) toast(`${x.name} wordt herstart.`, 'g');
  };
  const poe = async (x, p) => {
    if (!await ask(`Stroom (PoE) van poort ${p.idx} op ${x.name} uit en weer aan zetten?\n\nHet apparaat op die poort (wifi-punt, camera, telefoon) start daardoor opnieuw.`, 'Uit en aan', true)) return;
    if (await act('un.port.cycle', { key: s.key, deviceId: x.id, port: p.idx, name: x.name, localSiteId: d.localSiteId }, { msg: 'PoE uit en aan...' })) toast(`Poort ${p.idx} start opnieuw.`, 'g');
  };
  const lijst = d.devices.filter((x) => (!q || `${x.name} ${x.model} ${x.ip} ${x.mac} ${x.uplink || ''}`.toLowerCase().includes(q.toLowerCase()))
    && (!alleenProblemen || x.state !== 'ONLINE' || x.updatable))
    .sort((a, b) => (a.state === 'ONLINE' ? 1 : 0) - (b.state === 'ONLINE' ? 1 : 0) || String(a.name).localeCompare(b.name, 'nl', { numeric: true }));
  const off = d.devices.filter((x) => x.state !== 'ONLINE').length;
  const upd = d.devices.filter((x) => x.updatable).length;
  return (<>
    <div className="card un-appbalk">
      <SearchBox value={q} onChange={setQ} placeholder="Zoek apparaat op naam, model, IP- of MAC-adres..." />
      <Check checked={alleenProblemen} onChange={setAP}>Alleen offline of met update ({off + upd})</Check>
      <span className="hint" style={{ margin: 0 }}>{d.devices.length} apparaten · {off} offline · {upd} met update</span>
      <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
    </div>
    {SOORT.map(([k, titel, I]) => { const groep = lijst.filter((x) => (x.kind || 'overig') === k); return !groep.length ? null : (
      <Card key={k} title={`${titel} (${groep.length})`} icon={I}>
        <div className="un-apps">{groep.map((x) => <ApparaatKaart key={x.id} x={x} d={d} herstart={herstart} poe={poe} />)}</div>
      </Card>); })}
    {!lijst.length && <Msg kind="info">Geen apparaten gevonden.</Msg>}
    {!d.connector && <div className="hint">Poorten, radio's en belasting komen via de UniFi-cloud van de console; die geeft deze console niet.</div>}
    {d.connector && !d.detailsBusy && !d.vlanPorts && d.vlanError && <Msg kind="info">VLAN's per poort zijn niet op te halen bij deze console: {d.vlanError}. De VLAN bij verbonden apparaten wordt afgeleid uit hun IP-adres.</Msg>}
  </>);
}

function ApparaatKaart({ x, d, herstart, poe }) {
  const [k, l] = STAAT[x.state] || ['mu', String(x.state || '-').toLowerCase()];
  const cpu = procent(x.cpu);
  const mem = procent(x.mem);
  const up = (x.ports || []).filter((p) => p.state === 'UP').length;
  return (
    <div className={`un-app ${x.state === 'ONLINE' ? '' : 'uit'}`}>
      <div className="un-app-kop">
        <span className={`un-stip ${x.state === 'ONLINE' ? 'ok' : 'err'}`} />
        <div className="m"><b>{x.name}</b><small>{x.model}{x.uplink ? ` · via ${x.uplink}` : ''}</small></div>
        <Chip k={k}>{l}</Chip>
      </div>
      <div className="un-app-regels">
        <span>IP-adres</span><b>{x.ip || '-'}</b>
        <span>MAC-adres</span><b>{x.mac || '-'}</b>
        <span>Firmware</span><b>{x.version || '-'}{x.updatable && <Chip k="o">update beschikbaar</Chip>}</b>
        <span>Aan sinds</span><b>{x.stats ? duur(x.uptime) : x.state === 'ONLINE' && d.detailsBusy ? '...' : '-'}</b>
        {x.kind !== 'switch' && <><span>Verbonden</span><b>{x.clients || 0} apparaten</b></>}
        {x.kind === 'switch' && <><span>Poorten</span><b>{x.ports?.length ? `${up} van ${x.ports.length} in gebruik` : x.state === 'ONLINE' && d.detailsBusy ? '...' : '-'}</b></>}
        {(x.rx != null || x.tx != null) && <><span>Uplink</span><b>{snel(x.rx)} in · {snel(x.tx)} uit</b></>}
        {x.radios?.length > 0 && <><span>Radio's</span><b>{x.radios.map((r) => `${String(r.ghz).replace('.', ',')} GHz${r.channel ? ` kan. ${r.channel}` : ''}${r.width ? ` ${r.width} MHz` : ''}`).join(' · ')}</b></>}
      </div>
      {cpu != null && (
        <div className="un-meters">
          <span>CPU <i><em style={{ width: `${cpu}%` }} className={cpu > 85 ? 'hoog' : ''} /></i> {cpu}%</span>
          <span>Geheugen <i><em style={{ width: `${mem}%` }} className={mem > 85 ? 'hoog' : ''} /></i> {mem}%</span>
        </div>)}
      {x.ports?.length > 0 && <Poorten x={x} poe={poe} />}
      {!x.basic && x.state === 'ONLINE' && <div className="un-app-acties"><Btn s icon={Power} onClick={() => herstart(x)}>Herstarten</Btn></div>}
    </div>);
}

const VKLEUR = ['#1b7ea9', '#1b8a55', '#a86400', '#7b3fa0', '#c0392b', '#00838f', '#5d6d7e', '#b03a8c', '#2e7d32', '#6d4c41'];
const vkleur = (v) => (v == null ? '#8a97a5' : v === 1 ? '#003f6b' : VKLEUR[v % VKLEUR.length]);
const taggedTekst = (t) => (t === 'alle' ? "alle VLAN's (trunk)" : t === 'geen' || !t ? 'geen' : Array.isArray(t) ? (t.length ? t.map((v) => `VLAN ${v}`).join(', ') : 'geen') : String(t));
const reeks = (nrs) => { const a = [...nrs].sort((x, y) => x - y); const r = []; for (let i = 0; i < a.length; i++) { let j = i; while (j + 1 < a.length && a[j + 1] === a[j] + 1) j++; r.push(j > i + 1 ? `${a[i]}-${a[j]}` : j === i + 1 ? `${a[i]}, ${a[j]}` : `${a[i]}`); i = j; } return r.join(', '); };

function Poorten({ x, poe }) {
  const [lijst, setLijst] = useState(false);
  const metVlan = x.ports.some((p) => p.native !== undefined);
  const groepen = {};
  x.ports.forEach((p) => { if (p.native === undefined) return; const k = `${p.native ?? '-'}|${p.nativeName || ''}`; (groepen[k] = groepen[k] || []).push(p.idx); });
  const trunks = x.ports.filter((p) => p.tagged && p.tagged !== 'geen' && !(Array.isArray(p.tagged) && !p.tagged.length));
  const titel = (p) => [`Poort ${p.idx}${p.label ? ` (${p.label})` : ''}: ${p.state === 'UP' ? `${p.speed || '?'} Mbit/s` : 'niet in gebruik'}`,
    p.native !== undefined ? `VLAN ${p.native ?? '-'}${p.nativeName ? ` ${p.nativeName}` : ''} (untagged)` : '',
    p.tagged ? `Tagged: ${taggedTekst(p.tagged)}` : '', p.profile ? `Profiel: ${p.profile}` : '',
    p.poe ? `PoE ${p.poe === 'UP' ? 'levert stroom' : 'uit'}` : '', p.clients?.length ? `Aangesloten: ${p.clients.join(', ')}` : ''].filter(Boolean).join('\n');
  return (<>
    <div className="un-poorten">{x.ports.map((p) => (
      <div key={p.idx} className={`un-poort ${p.state === 'UP' ? 'up' : 'down'}`} title={titel(p)} style={p.native !== undefined ? { borderBottom: `3px solid ${vkleur(p.native)}` } : undefined}>
        <b>{p.idx}</b><small>{p.state === 'UP' ? (p.speed >= 1000 ? `${p.speed / 1000}G` : `${p.speed || '?'}M`) : '-'}</small>
        {p.native !== undefined && <small className="un-pv" style={{ color: vkleur(p.native) }}>{p.tagged === 'alle' ? 'trunk' : `V${p.native ?? '-'}`}{p.tagged && p.tagged !== 'alle' && p.tagged !== 'geen' && p.tagged.length ? '+' : ''}</small>}
        {p.poeOn && p.poe === 'UP' && <button type="button" title="PoE uit en weer aan" onClick={() => poe(x, p)}><Power size={10} /></button>}
      </div>))}</div>
    {metVlan && (
      <div className="un-vlegenda">
        {Object.entries(groepen).sort((a, b) => (+a[0].split('|')[0] || 0) - (+b[0].split('|')[0] || 0)).map(([k, nrs]) => { const [v, n] = k.split('|'); return (
          <span key={k}><i style={{ background: vkleur(v === '-' ? null : +v) }} /><b>VLAN {v}{n ? ` ${n}` : ''}</b> poort {reeks(nrs)}</span>); })}
        {trunks.length > 0 && <span><i style={{ background: 'transparent', border: '1px dashed #5b6775' }} /><b>Tagged</b> {trunks.map((p) => `${p.idx}: ${taggedTekst(p.tagged)}`).join(' · ')}</span>}
        <button type="button" className="un-link" onClick={() => setLijst(!lijst)}>{lijst ? 'Lijst verbergen' : 'Alle poorten als lijst'}</button>
      </div>)}
    {lijst && (
      <div className="un-tabel un-ptabel">
        <div className="un-th p"><span>Poort</span><span>Status</span><span>VLAN (untagged)</span><span>Tagged</span><span>Profiel</span><span>Aangesloten</span></div>
        {x.ports.map((p) => (
          <div key={p.idx} className="un-tr p"><span><b>{p.idx}</b>{p.label && <small>{p.label}</small>}</span>
            <span>{p.state === 'UP' ? `${p.speed >= 1000 ? `${p.speed / 1000} Gbit/s` : `${p.speed || '?'} Mbit/s`}${p.poe === 'UP' ? ' · PoE' : ''}` : 'niet in gebruik'}{p.uplinkPort && <Chip k="b">uplink</Chip>}</span>
            <span style={{ color: vkleur(p.native) }}><b>{p.native != null ? `VLAN ${p.native}` : '-'}</b>{p.nativeName ? ` ${p.nativeName}` : ''}</span>
            <span>{taggedTekst(p.tagged)}</span><span>{p.profile || '-'}</span><span>{(p.clients || []).join(', ') || '-'}</span></div>))}
      </div>)}
  </>);
}

const bytes = (b) => (b == null ? '-' : b > 1e9 ? `${(b / 1e9).toFixed(1).replace('.', ',')} GB` : b > 1e6 ? `${Math.round(b / 1e6)} MB` : `${Math.round(b / 1e3)} kB`);
const BULK = [['vastip', 'Vast IP (huidig adres)', Lock], ['reconnect', 'Opnieuw laten verbinden', RefreshCw], ['guest', 'Gasttoegang geven', UserCheck],
  ['unguest', 'Gasttoegang intrekken', UserX], ['block', 'Blokkeren', Ban], ['unblock', 'Deblokkeren', CheckCircle2], ['vastipuit', 'Vast IP weghalen', Unlock], ['forget', 'Vergeten', Trash2]];

function Clients({ d, s, laad, begin }) {
  const [q, setQ] = useState('');
  const [soort, setSoort] = useState(begin || '');
  const [sel, setSel] = useState([]);
  const lijst = useMemo(() => d.clients.filter((c) => (!soort || (soort === 'gast' ? c.guest : soort === 'vast' ? c.fixed : soort === 'blok' ? c.blocked : c.type === soort))
    && (!q || `${c.name} ${c.ip} ${c.mac} ${c.uplink} ${c.vendor || ''} ${c.hostname || ''} ${c.network || ''} ${c.vlan != null ? `vlan ${c.vlan}` : ''}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) => (a.offline ? 1 : 0) - (b.offline ? 1 : 0) || String(a.name).localeCompare(b.name, 'nl', { numeric: true })), [d, q, soort]);
  const tel = (f) => d.clients.filter(f).length;
  const zicht = lijst.slice(0, 400);
  const gekozen = d.clients.filter((c) => sel.includes(c.mac));
  const namen = Object.fromEntries(gekozen.map((c) => [c.mac, c.name]));
  const bulk = async (a) => {
    const n = gekozen.length;
    const [, label] = BULK.find((x) => x[0] === a);
    let minutes;
    if (a === 'guest') { minutes = await openModal((close) => <GastDuur close={close} n={n} />); if (!minutes) return; }
    else if (!await ask(`${label}: ${n} ${n === 1 ? 'apparaat' : 'apparaten'}?\n\n${gekozen.slice(0, 12).map((c) => `• ${c.name}${c.ip ? ` (${c.ip})` : ''}`).join('\n')}${n > 12 ? `\n• en ${n - 12} meer` : ''}${UITLEG[a] ? `\n\n${UITLEG[a]}` : ''}`, label, ['block', 'forget', 'vastipuit'].includes(a))) return;
    const r = a === 'vastip' || a === 'vastipuit'
      ? await act('un.client.vastip', { key: s.key, macs: sel, off: a === 'vastipuit' }, { msg: `${label}...` })
      : await act('un.client.actie', { key: s.key, macs: sel, action: a, minutes, names: namen }, { msg: `${label}...` });
    if (r) {
      toast(`${label}: ${r.ok} gelukt${r.failed?.length ? `, ${r.failed.length} niet (${r.failed.map((f) => `${f.name || f.mac}: ${f.error}`).slice(0, 3).join('; ')})` : ''}.`, r.failed?.length ? 'o' : 'g');
      setSel([]); laad(false);
    }
  };
  const open = (c) => openModal((close) => <ClientVenster c={c} d={d} s={s} close={close} laad={laad} />, { wide: true });
  return (
    <Card title="Verbonden apparaten" icon={Users} right={<SubNav items={[['', `Alles (${d.clients.length})`], ['WIRELESS', `Wifi (${tel((c) => c.type === 'WIRELESS')})`], ['WIRED', `Kabel (${tel((c) => c.type === 'WIRED')})`], ['gast', `Gasten (${tel((c) => c.guest)})`],
      ...(d.manage ? [['vast', `Vast IP (${tel((c) => c.fixed)})`], ['blok', `Geblokkeerd (${tel((c) => c.blocked)})`]] : [])]} value={soort} onChange={setSoort} />}>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, IP-, MAC-adres, fabrikant of VLAN..." />
      {d.manage && (
        <div className="bulkbalk un-bulk">
          <AllesVink ids={zicht.map((c) => c.mac)} value={sel} onChange={setSel} label={sel.length ? `${sel.length} gekozen` : 'Alles selecteren'} />
          {sel.length > 0 && BULK.map(([k, l, I]) => <Btn key={k} s v={['block', 'forget'].includes(k) ? 'd' : undefined} icon={I} onClick={() => bulk(k)}>{l}</Btn>)}
          {!sel.length && <span className="hint" style={{ margin: 0 }}>Vink apparaten aan voor acties in bulk, of klik op een apparaat voor alle gegevens en acties.</span>}
        </div>)}
      {!d.manage && d.connector && !d.detailsBusy && <Msg kind="info">Acties per apparaat (vast IP, blokkeren, naam) lopen via de console zelf; die geeft deze gegevens niet via de UniFi-cloud{d.vlanError ? ` (${d.vlanError})` : ''}.</Msg>}
      <div className="un-tabel" style={{ marginTop: 8 }}>
        <div className={`un-th c${d.manage ? ' k' : ''}`}>{d.manage && <span />}<span>Naam</span><span>IP-adres</span><span>MAC-adres</span><span>VLAN / netwerk</span><span>Verbinding</span><span>Via</span><span>Sinds</span></div>
        {zicht.map((c) => (
          <div key={c.id} className={`un-tr c${d.manage ? ' k' : ''}${c.offline ? ' uit' : ''}`} onClick={() => open(c)} style={{ cursor: 'pointer' }}>
            {d.manage && <span onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.includes(c.mac)} onChange={(e) => setSel(e.target.checked ? [...sel, c.mac] : sel.filter((x) => x !== c.mac))} /></span>}
            <span><b>{c.name || '-'}</b>{c.guest && <Chip k="p">gast</Chip>}{c.fixed && <Chip k="b" title={`Vast IP ${c.fixedIp}`}>vast IP</Chip>}{c.blocked && <Chip k="r">geblokkeerd</Chip>}{c.offline && <Chip k="mu">niet verbonden</Chip>}{c.vendor && <small>{c.vendor}</small>}</span>
            <span>{c.fixed && c.fixedIp && c.fixedIp !== c.ip ? <>{c.ip || '-'} <small>vast: {c.fixedIp}</small></> : c.ip || '-'}</span><span>{c.mac}</span>
            <span style={{ color: vkleur(c.vlan) }}>{c.vlan != null ? <><b>VLAN {c.vlan}</b> {c.network}</> : '-'}</span>
            <span>{c.type === 'WIRELESS' ? <><Wifi size={12} /> wifi</> : c.type === 'WIRED' ? <><Plug size={12} /> kabel</> : String(c.type || '-').toLowerCase()}</span>
            <span>{c.uplink || c.ap || c.switch || '-'}{c.port != null && c.switch ? ` poort ${c.port}` : ''}</span><span>{c.offline ? '' : sinds(c.since)}</span></div>))}
      </div>
      {lijst.length > 400 && <div className="hint">De eerste 400 van {lijst.length}; zoek om te filteren.</div>}
    </Card>);
}

const UITLEG = {
  block: 'Het apparaat kan geen verbinding meer maken met dit netwerk (wifi en kabel via UniFi) tot het weer gedeblokkeerd wordt.',
  forget: 'UniFi vergeet de apparaten: naam, notitie, vast IP en geschiedenis verdwijnen. Verbonden apparaten komen terug als nieuw apparaat.',
  reconnect: 'Wifi-apparaten worden even losgekoppeld en verbinden direct opnieuw (handig na een wijziging of bij een vastgelopen verbinding).',
  vastip: 'Het huidige IP-adres van elk apparaat wordt vast toegewezen in zijn eigen netwerk. Het adres verandert dan niet meer.',
  vastipuit: 'Het vaste IP-adres vervalt; het apparaat krijgt bij de volgende verbinding weer een adres uit DHCP.',
  unguest: 'Gasten moeten zich opnieuw aanmelden op het gastportaal.',
};

function GastDuur({ close, n }) {
  const [u, setU] = useState(8);
  return (<>
    <h3>Gasttoegang geven aan {n} {n === 1 ? 'apparaat' : 'apparaten'}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Voor apparaten op een gastnetwerk met gastportaal: ze krijgen direct toegang zonder aanmelden.</div>
    <label className="f">Hoe lang</label>
    <select value={u} onChange={(e) => setU(+e.target.value)}>{[[1, '1 uur'], [4, '4 uur'], [8, '8 uur (werkdag)'], [24, '1 dag'], [168, '1 week'], [720, '30 dagen']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" onClick={() => close(u * 60)}>Toegang geven</Btn></div>
  </>);
}

function ClientVenster({ c, d, s, close, laad }) {
  const netten = d.netconf || [];
  const huidig = netten.find((n) => n.id === (c.fixedNet || c.networkId)) || netten.find((n) => n.vlan === c.vlan) || netten[0];
  const [v, setV] = useState({ name: c.alias || '', note: c.note || '', fixed: !!c.fixed, fixedIp: c.fixedIp || c.ip || '', networkId: huidig?.id || '', dns: c.dns || '' });
  const [bezig, setBezig] = useState(false);
  const z = (k) => (e) => setV({ ...v, [k]: e?.target ? (e.target.type === 'checkbox' ? e.target.checked : e.target.value) : e });
  const net = netten.find((n) => n.id === v.networkId);
  const gewijzigd = v.name !== (c.alias || '') || v.note !== (c.note || '') || v.fixed !== !!c.fixed || (v.fixed && (v.fixedIp !== (c.fixedIp || '') || v.networkId !== (c.fixedNet || ''))) || v.dns !== (c.dns || '');
  const opslaan = async () => {
    setBezig(true);
    const body = { key: s.key, mac: c.mac, label: c.name };
    if (v.name !== (c.alias || '')) body.name = v.name;
    if (v.note !== (c.note || '')) body.note = v.note;
    if (v.fixed !== !!c.fixed || (v.fixed && (v.fixedIp !== (c.fixedIp || '') || v.networkId !== (c.fixedNet || '')))) Object.assign(body, { fixed: v.fixed, fixedIp: v.fixedIp.trim(), networkId: v.networkId });
    if (v.dns !== (c.dns || '')) body.dns = v.dns;
    const r = await act('un.client.opslaan', body, { msg: 'Opslaan in UniFi...' });
    setBezig(false);
    if (r) { toast(`${v.name || c.name} is bijgewerkt.${body.fixed && c.ip !== v.fixedIp ? ' Het nieuwe adres geldt zodra het apparaat opnieuw verbindt.' : ''}`, 'g'); laad(false); close(true); }
  };
  const actie = async (a, label, gevaar) => {
    let minutes;
    if (a === 'guest') { minutes = await openModal((cl) => <GastDuur close={cl} n={1} />); if (!minutes) return; }
    else if (!await ask(`${c.name}: ${label.toLowerCase()}?${UITLEG[a] ? `\n\n${UITLEG[a]}` : ''}`, label, gevaar)) return;
    if (await act('un.client.actie', { key: s.key, macs: [c.mac], action: a, minutes, names: { [c.mac]: c.name } }, { msg: `${label}...` })) { toast(`${c.name}: ${label.toLowerCase()}.`, 'g'); laad(false); close(true); }
  };
  const poort = d.devices.find((x) => x.name === c.switch);
  const poe = async () => {
    if (!await ask(`Stroom (PoE) van poort ${c.port} op ${poort.name} uit en weer aan zetten?\n\n${c.name} start daardoor opnieuw.`, 'Uit en aan', true)) return;
    if (await act('un.port.cycle', { key: s.key, deviceId: poort.id, port: c.port, name: poort.name, localSiteId: d.localSiteId }, { msg: 'PoE uit en aan...' })) toast(`Poort ${c.port} start opnieuw.`, 'g');
  };
  const ipFout = v.fixed && net?.subnet && !/^(\d{1,3}\.){3}\d{1,3}$/.test(v.fixedIp.trim()) ? 'Geen geldig IP-adres.' : '';
  return (<>
    <h3>{c.name}</h3>
    <div className="un-cv">
      <div>
        <div className="un-cv-kop">{c.offline ? <Chip k="mu">niet verbonden</Chip> : <Chip k="g">verbonden</Chip>}{c.blocked && <Chip k="r">geblokkeerd</Chip>}{c.guest && <Chip k="p">gast</Chip>}{c.fixed && <Chip k="b">vast IP</Chip>}</div>
        <Regel l="IP-adres" v={c.ip || '-'} />
        <Regel l="MAC-adres" v={c.mac} />
        {c.vendor && <Regel l="Fabrikant" v={c.vendor} />}
        {c.hostname && <Regel l="Hostnaam" v={c.hostname} />}
        <Regel l="VLAN / netwerk" v={c.vlan != null ? `VLAN ${c.vlan} ${c.network || ''}` : '-'} />
        <Regel l="Verbinding" v={c.type === 'WIRELESS' ? `wifi${c.ssid ? ` · ${c.ssid}` : ''}${c.radio ? ` · ${c.radio}` : ''}${c.channel ? ` · kanaal ${c.channel}` : ''}` : c.type === 'WIRED' ? 'kabel' : '-'} />
        <Regel l="Via" v={`${c.uplink || c.ap || c.switch || '-'}${c.port != null && c.switch ? ` · poort ${c.port}` : ''}`} />
        {c.signal != null && <Regel l="Signaal" v={`${c.signal} dBm${c.signal > -60 ? ' (goed)' : c.signal > -72 ? ' (redelijk)' : ' (zwak)'}`} />}
        {c.satisfaction != null && <Regel l="Kwaliteit" v={`${c.satisfaction}%`} />}
        {c.uptime != null && <Regel l="Verbonden sinds" v={`${duur(c.uptime)} geleden`} />}
        {(c.rxBytes != null || c.txBytes != null) && <Regel l="Verkeer" v={`${bytes(c.rxBytes)} ontvangen · ${bytes(c.txBytes)} verstuurd`} />}
        <div className="un-cv-acties">
          {c.type === 'WIRELESS' && !c.offline && <Btn s icon={RefreshCw} onClick={() => actie('reconnect', 'Opnieuw laten verbinden')}>Opnieuw verbinden</Btn>}
          {poort && c.port != null && <Btn s icon={Power} onClick={poe}>PoE-poort {c.port} uit/aan</Btn>}
          {c.guest && <><Btn s icon={UserCheck} onClick={() => actie('guest', 'Gasttoegang geven')}>Gasttoegang</Btn><Btn s icon={UserX} onClick={() => actie('unguest', 'Gasttoegang intrekken')}>Intrekken</Btn></>}
          {c.blocked ? <Btn s icon={CheckCircle2} onClick={() => actie('unblock', 'Deblokkeren')}>Deblokkeren</Btn> : <Btn s v="d" icon={Ban} onClick={() => actie('block', 'Blokkeren', true)}>Blokkeren</Btn>}
          <Btn s v="d" icon={Trash2} onClick={() => actie('forget', 'Vergeten', true)}>Vergeten</Btn>
        </div>
      </div>
      <div>
        <label className="f">Naam in UniFi</label><input value={v.name} onChange={z('name')} placeholder={c.hostname || c.mac} />
        <label className="f">Notitie</label><textarea rows={2} value={v.note} onChange={z('note')} placeholder="Bijv. printer receptie, eigenaar, serienummer" />
        <Check checked={v.fixed} onChange={z('fixed')}>Vast IP-adres</Check>
        {v.fixed && (
          <div className="un-velden">
            <span><label className="f">Netwerk (VLAN)</label>
              <select value={v.networkId} onChange={z('networkId')}>{netten.map((n) => <option key={n.id} value={n.id}>{n.vlan != null ? `VLAN ${n.vlan} · ` : ''}{n.name}{n.subnet ? ` (${n.subnet})` : ''}</option>)}</select></span>
            <span><label className="f">IP-adres</label><input value={v.fixedIp} onChange={z('fixedIp')} placeholder={net?.subnet?.split('/')[0] || ''} /></span>
          </div>)}
        <label className="f">Lokale DNS-naam <span className="hint">(optioneel, bijv. printer-receptie)</span></label><input value={v.dns} onChange={z('dns')} />
        {ipFout && <Msg kind="warn">{ipFout}</Msg>}
        {v.fixed && net && c.vlan != null && net.vlan !== c.vlan && <Msg kind="warn">Het apparaat zit nu op VLAN {c.vlan}; het vaste adres geldt in {net.name}. Dat werkt alleen als het apparaat op dat netwerk verbindt.</Msg>}
      </div>
    </div>
    <div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn><Btn v="p" disabled={!gewijzigd || !!ipFout || bezig} onClick={opslaan}>Opslaan in UniFi</Btn></div>
  </>);
}

const kopieer = (t) => { navigator.clipboard?.writeText(t); toast('Gekopieerd.', 'g'); };

function WifiLijst({ d, s, laad }) {
  const [pw, setPw] = useState({});
  const toon = async (w) => {
    if (pw[w.id]) { setPw({ ...pw, [w.id]: undefined }); return; }
    const r = await act('un.wifi.lees', { key: s.key, id: w.id, localSiteId: d.localSiteId }, { msg: 'Wachtwoord ophalen...', quiet: true });
    if (r) setPw({ ...pw, [w.id]: r });
  };
  const wijzig = async (w) => {
    const r = await act('un.wifi.lees', { key: s.key, id: w.id, localSiteId: d.localSiteId, doel: 'wijzigen' }, { msg: 'Wifi-instellingen ophalen...', quiet: true });
    if (!r) return;
    const nieuw = await openModal((close) => <WifiVenster w={r} close={close} />);
    if (nieuw && await act('un.wifi.opslaan', { key: s.key, id: w.id, localSiteId: d.localSiteId, ...nieuw }, { msg: 'Wifi wijzigen...' })) {
      toast(`${r.name} is gewijzigd. Apparaten maken opnieuw verbinding.`, 'g'); setPw({}); laad(true);
    }
  };
  return (
    <Card title="Wifi-netwerken" icon={Wifi}>
      {d.wifi.map((w) => { const open = String(w.security).toUpperCase() === 'OPEN'; const p = pw[w.id]; return (
        <div key={w.id || w.name} className="un-wifi">
          <div className="un-rij">
            <span className={`un-ic ${w.enabled ? (open && !w.guest ? 'warn' : 'ok') : 'mu'}`}><Wifi size={16} /></span>
            <span className="m"><b>{w.name}</b><div className="hint" style={{ margin: 0 }}>{BEV[String(w.security).toUpperCase()] || w.security || 'beveiliging onbekend'}{w.network ? ` · netwerk ${w.network}` : ''}{w.bands?.length ? ` · ${w.bands.map((b) => `${String(b).replace('.', ',')} GHz`).join(' + ')}` : ''}{w.hidden ? ' · verborgen' : ''}</div></span>
            {open && <Chip k={w.guest ? 'mu' : 'o'}>{w.guest ? 'open gastnetwerk' : 'geen wachtwoord'}</Chip>}
            <Chip k={w.enabled ? 'g' : 'mu'}>{w.enabled ? 'aan' : 'uit'}</Chip>
            {d.connector && w.id && <div className="btns">
              {!open && <Btn s icon={p ? EyeOff : Eye} onClick={() => toon(w)}>{p ? 'Verbergen' : 'Wachtwoord'}</Btn>}
              <Btn s icon={Pencil} onClick={() => wijzig(w)}>Wijzigen</Btn>
            </div>}
          </div>
          {p && (
            <div className="un-pw">
              {p.passphrase ? <><span>Wachtwoord</span><code>{p.passphrase}</code><Btn s icon={Copy} onClick={() => kopieer(p.passphrase)}>Kopiëren</Btn></>
                : p.keys?.length ? <><span>Wachtwoorden (per groep)</span><code>{p.keys.join('  ·  ')}</code></>
                  : <span className="hint" style={{ margin: 0 }}>{p.personal ? 'UniFi geeft het wachtwoord niet terug via de API; bekijk het in UniFi zelf.' : 'Dit netwerk gebruikt geen gewoon wachtwoord (bijv. enterprise met RADIUS).'}</span>}
            </div>)}
        </div>); })}
      {!d.wifi.length && <div className="hint">Geen wifi-netwerken.</div>}
      {d.wifi.length > 0 && <div className="hint">Het inzien van een wachtwoord wordt vastgelegd in het activiteitenlog en de registratie van het ticket.</div>}
    </Card>);
}

function WifiVenster({ w, close }) {
  const [naam, setNaam] = useState(w.name || '');
  const [pw, setPwd] = useState('');
  const [aan, setAan] = useState(!!w.enabled);
  const [verborgen, setVerborgen] = useState(!!w.hidden);
  const [iso, setIso] = useState(!!w.isolation);
  const fout = pw && (pw.length < 8 || pw.length > 63) ? 'Een wifi-wachtwoord is 8 tot 63 tekens.' : !naam.trim() ? 'Vul een naam in.' : '';
  return (<>
    <h3>Wifi '{w.name}' wijzigen</h3>
    <div className="hint" style={{ marginTop: 0 }}>Na opslaan zet UniFi de wijziging op alle wifi-punten. Bij een nieuwe naam of een nieuw wachtwoord moeten apparaten opnieuw verbinden.</div>
    <label className="f">Naam (SSID)</label><input value={naam} maxLength={32} onChange={(e) => setNaam(e.target.value)} />
    {w.personal && <><label className="f">Nieuw wachtwoord <span className="hint">(leeg = niet wijzigen)</span></label>
      <div className="un-pwrij"><input value={pw} onChange={(e) => setPwd(e.target.value)} placeholder="Minimaal 8 tekens" />
        <Btn s onClick={() => setPwd(nieuwWachtwoord())}>Bedenk er een</Btn></div></>}
    <Check checked={aan} onChange={setAan}>Netwerk aan</Check>
    <Check checked={verborgen} onChange={setVerborgen}>Naam verbergen (niet zichtbaar in de lijst met netwerken)</Check>
    <Check checked={iso} onChange={setIso}>Apparaten van elkaar scheiden (gastnetwerk: gebruikers zien elkaar niet)</Check>
    {!aan && w.enabled && <Msg kind="warn">Uitzetten: alle apparaten op dit netwerk verliezen direct de verbinding.</Msg>}
    {fout && <Msg kind="warn">{fout}</Msg>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn>
      <Btn v="p" disabled={!!fout} onClick={() => close({ name: naam, passphrase: pw || undefined, enabled: aan, hidden: verborgen, isolation: iso })}>Opslaan</Btn></div>
  </>);
}

function nieuwWachtwoord() {
  const w = ['Zon', 'Maan', 'Wolk', 'Boom', 'Fiets', 'Haven', 'Molen', 'Duin', 'Brug', 'Toren', 'Polder', 'Tulp'];
  const r = (n) => { const a = new Uint32Array(1); crypto.getRandomValues(a); return a[0] % n; };
  return `${w[r(w.length)]}${w[r(w.length)]}${w[r(w.length)]}-${1000 + r(9000)}`;
}

function Netwerken({ d, s, laad }) {
  const wijzig = async (x) => {
    const r = await act('un.net.lees', { key: s.key, id: x.id, localSiteId: d.localSiteId }, { msg: 'Netwerk ophalen...', quiet: true });
    if (!r) return;
    const nieuw = await openModal((close) => <NetVenster n={r} close={close} />);
    if (nieuw && await act('un.net.opslaan', { key: s.key, id: x.id, localSiteId: d.localSiteId, ...nieuw }, { msg: 'Netwerk wijzigen...' })) { toast(`${r.name} is gewijzigd.`, 'g'); laad(true); }
  };
  return (
    <Card title="Netwerken en VLAN's" icon={Network}>
      <div className="un-tabel">
        <div className="un-th n"><span>Naam</span><span>VLAN</span><span>Adresbereik</span><span>Gateway</span><span>DHCP</span><span>DNS</span><span>Verbonden</span><span>Status</span><span /></div>
        {d.networks.map((x) => (
          <div key={x.id || x.name} className="un-tr n">
            <span><i className="un-vstip" style={{ background: vkleur(x.vlan ?? 1) }} /><b>{x.name}</b>{x.default && <Chip k="b">standaard</Chip>}{x.isolation && <Chip k="p">geïsoleerd</Chip>}{x.internet === false && <Chip k="o">geen internet</Chip>}</span>
            <span>{x.vlan ?? '-'}</span><span>{x.subnet || (d.detailsBusy ? '...' : '-')}</span><span>{x.gatewayIp || '-'}</span>
            <span>{x.dhcp === 'SERVER' ? `${x.dhcpStart || '?'} - ${x.dhcpStop || '?'}` : x.dhcp === 'RELAY' ? `doorgestuurd naar ${(x.relay || []).join(', ')}` : x.detail ? 'uit' : '-'}</span>
            <span>{x.dns?.length ? x.dns.join(', ') : x.detail ? 'automatisch' : '-'}</span>
            <span>{x.clients ?? '-'}</span>
            <span><Chip k={x.enabled ? 'g' : 'mu'}>{x.enabled ? 'aan' : 'uit'}</Chip></span>
            <span>{d.connector && x.id && String(x.management).toUpperCase() === 'GATEWAY' && <Btn s icon={Pencil} onClick={() => wijzig(x)}>Wijzigen</Btn>}</span>
          </div>))}
      </div>
      <div className="hint">Netwerken die door de gateway beheerd worden kun je hier wijzigen; de rest in UniFi zelf.</div>
    </Card>);
}

function NetVenster({ n, close }) {
  const [v, setV] = useState({ name: n.name || '', gatewayIp: n.gatewayIp || '', prefix: n.prefix || '', dhcpStart: n.dhcpStart || '', dhcpStop: n.dhcpStop || '',
    dns: (n.dns || []).join(', '), lease: n.lease ? Math.round(n.lease / 3600) : '', enabled: !!n.enabled, internet: n.internet !== false, isolation: !!n.isolation });
  const z = (k) => (e) => setV({ ...v, [k]: e?.target ? e.target.value : e });
  const ipOk = (t) => !t || /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.test(t.trim()) && t.split('.').every((x) => +x <= 255);
  const fout = !v.name.trim() ? 'Vul een naam in.' : ![v.gatewayIp, v.dhcpStart, v.dhcpStop].every(ipOk) ? 'Een IP-adres klopt niet.' : v.prefix && (+v.prefix < 8 || +v.prefix > 30) ? 'Subnet tussen /8 en /30.' : '';
  return (<>
    <h3>Netwerk '{n.name}' wijzigen</h3>
    <div className="hint" style={{ marginTop: 0 }}>Wijzigingen aan adressen en DHCP gelden direct op de gateway. Apparaten krijgen een nieuw adres zodra hun lease afloopt of ze opnieuw verbinden.</div>
    <label className="f">Naam</label><input value={v.name} onChange={z('name')} />
    <div className="un-velden">
      <span><label className="f">Gateway-adres</label><input value={v.gatewayIp} onChange={z('gatewayIp')} placeholder="192.168.1.1" /></span>
      <span><label className="f">Subnet (/)</label><input value={v.prefix} onChange={z('prefix')} placeholder="24" /></span>
    </div>
    {n.dhcp === 'SERVER' ? <>
      <div className="un-velden">
        <span><label className="f">DHCP vanaf</label><input value={v.dhcpStart} onChange={z('dhcpStart')} /></span>
        <span><label className="f">DHCP tot</label><input value={v.dhcpStop} onChange={z('dhcpStop')} /></span>
      </div>
      <div className="un-velden">
        <span><label className="f">DNS-servers <span className="hint">(leeg = automatisch)</span></label><input value={v.dns} onChange={z('dns')} placeholder="1.1.1.1, 8.8.8.8" /></span>
        <span><label className="f">Leasetijd (uur)</label><input value={v.lease} onChange={z('lease')} /></span>
      </div></> : <div className="hint">DHCP: {n.dhcp === 'RELAY' ? `doorgestuurd naar ${(n.relay || []).join(', ')}` : 'uit'} (wijzigen in UniFi zelf).</div>}
    <Check checked={v.enabled} onChange={z('enabled')}>Netwerk aan</Check>
    <Check checked={v.internet} onChange={z('internet')}>Toegang tot internet</Check>
    <Check checked={v.isolation} onChange={z('isolation')}>Geïsoleerd (geen verkeer naar andere netwerken)</Check>
    {(!v.enabled && n.enabled) && <Msg kind="warn">Uitzetten: alles op dit netwerk verliest direct de verbinding.</Msg>}
    {n.default && <Msg kind="warn">Dit is het standaardnetwerk: een fout adres kan de toegang tot de apparatuur zelf afsluiten.</Msg>}
    {fout && <Msg kind="warn">{fout}</Msg>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn>
      <Btn v="p" disabled={!!fout} onClick={() => close({ ...v, prefix: v.prefix ? +v.prefix : undefined, lease: v.lease ? +v.lease : undefined })}>Opslaan</Btn></div>
  </>);
}

function BedrijfKiezen({ s, close }) {
  const [q, setQ] = useState(s.name || '');
  const [lijst, setLijst] = useState([]);
  useEffect(() => {
    if (q.trim().length < 2) { setLijst([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q]);
  return (<>
    <h3>Bij welk bedrijf hoort {s.name}?</h3>
    <div className="hint" style={{ marginTop: 0 }}>De koppeling geldt voor iedereen. Zonder koppeling zoekt de app het bedrijf op naam van de locatie of console.</div>
    <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek het bedrijf..." /></div>
    <div className="list" style={{ maxHeight: 300, overflow: 'auto', marginTop: 8 }}>
      {lijst.map((b) => <div key={b.id} className="li" onClick={() => close({ id: b.id, name: b.name })}><span className="m"><b>{b.name}</b></span></div>)}
    </div>
    <div className="foot">{s.assigned && <Btn v="d" onClick={() => close({ id: null })}>Koppeling opheffen</Btn>}<Btn onClick={() => close(null)}>Annuleren</Btn></div>
  </>);
}

export function UnifiKoppeling({ klaar }) {
  const [s, setS] = useState(null);
  const [key, setKey] = useState('');
  const laad = () => api('un.status', {}, { quiet: true }).then(setS).catch(() => setS({ configured: false }));
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  const bewaar = async () => { const r = await act('un.keys.set', { key }, { msg: 'UniFi-sleutel controleren...' }); if (r) { toast('UniFi gekoppeld.', 'g'); setKey(''); laad(); klaar?.(); } };
  const weg = async () => { if (await ask('UniFi ontkoppelen? Niemand ziet dan nog netwerken in de app.', 'Ontkoppelen', true) && await act('un.keys.delete', {}, { msg: 'Ontkoppelen...' })) laad(); };
  return (
    <div className="card" style={{ padding: 18 }}>
      <h3 style={{ marginTop: 0 }}><Network size={18} /> UniFi</h3>
      <div className="hint" style={{ marginTop: 0 }}>Netwerken van alle klanten onder Bewaking &gt; Netwerk, voor iedereen bij Justdata. De sleutel maak je in unifi.ui.com &gt; API (Site Manager API). Gebruik bij voorkeur een sleutel van de organisatie: een persoonlijke sleutel ziet alleen de consoles van die persoon. Details per locatie (apparaten, clients, wifi) vragen console-firmware 5.0.3 of hoger.</div>
      {s.configured ? <div className="btns" style={{ alignItems: 'center' }}><Chip k="g">gekoppeld</Chip>{s.admin && <Btn s onClick={weg}>Ontkoppelen</Btn>}</div>
        : !s.admin ? <Msg kind="info">Alleen de app-beheerder kan UniFi koppelen.</Msg> : (
          <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div><label className="f">API-sleutel</label><input type="password" value={key} onChange={(e) => setKey(e.target.value)} style={{ width: 360 }} autoComplete="off" /></div>
            <Btn v="p" icon={CheckCircle2} disabled={key.trim().length < 20} onClick={bewaar}>Koppelen</Btn>
          </div>)}
    </div>);
}
