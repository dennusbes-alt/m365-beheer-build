// Bewaking > Netwerk (UniFi): per klant het netwerk inzichtelijk. Links alle klanten (status, apparaten, clients), rechts per
// locatie (UniFi-site): overzicht met internetverbinding en aandachtspunten, apparaten (poorten, radio's, belasting, herstarten,
// PoE uit/aan), verbonden apparaten, wifi, netwerken/VLAN's, VPN en firewall. Netwerkrapport (PDF) voor de klant.
// Koppeling (API-sleutel) alleen de app-beheerder (UnifiKoppeling, Instellingen). Openen vanuit het bedrijfsvenster: naarNetwerk().
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Building2, CheckCircle2, ExternalLink, FileText, Globe, Link2, Network, Plug, Power, RefreshCw, RotateCcw, Router,
  Search, Server, Shield, Users, Wifi, WifiOff } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Loading, SearchBox, SubNav } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { Lijn } from './Grafiek.jsx';
import { doorgeven, openBedrijf } from './store.jsx';

const KL = { err: 'r', warn: 'o', ok: 'g' };
const NAAM = { err: 'Storing', warn: 'Aandacht', ok: 'In orde' };
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });
const BEV = { WPA2_PERSONAL: 'WPA2', WPA3_PERSONAL: 'WPA3', WPA2_WPA3_PERSONAL: 'WPA2/WPA3', WPA2_ENTERPRISE: 'WPA2 Enterprise', WPA3_ENTERPRISE: 'WPA3 Enterprise', OPEN: 'Open' };
const pct = (v) => (v == null ? '-' : `${String(v).replace('.', ',')}%`);
const snel = (bps) => (bps == null ? '-' : bps > 1e6 ? `${(bps / 1e6).toFixed(1).replace('.', ',')} Mbit/s` : `${Math.round(bps / 1e3)} kbit/s`);
const duur = (s) => { if (!s) return '-'; const d = Math.floor(s / 86400); const u = Math.floor((s % 86400) / 3600); return d ? `${d} d ${u} u` : `${u} u ${Math.floor((s % 3600) / 60)} m`; };
const sinds = (t) => { const x = Date.parse(t || ''); return isNaN(x) ? '' : new Date(x).toLocaleString('nl-NL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };

export default function Unifi() {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('');
  const [klant, setKlant] = useState(doorgeven.unifiKlant != null ? `${doorgeven.unifiKlant}` : '');
  const [site, setSite] = useState('');
  const laad = (fresh) => api('un.overzicht', { fresh }, { quiet: !!d }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); doorgeven.unifiKlant = undefined; const t = setInterval(() => laad(false), 120000); return () => clearInterval(t); }, []);
  useEffect(() => { const h = (e) => { setKlant(`${e.detail.companyId}`); setSite(''); }; window.addEventListener('jd-unifi', h); return () => window.removeEventListener('jd-unifi', h); }, []);
  if (!d) return <div className="klanten breed"><Loading text="Netwerken ophalen uit UniFi..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="warn">{d.error}</Msg></div>;
  if (!d.configured) return <div className="klanten breed"><Hero icon={Network} titel="Netwerk (UniFi)" sub="Netwerken van alle klanten via UniFi." />{d.admin ? <UnifiKoppeling klaar={() => laad(true)} /> : <Msg kind="info">UniFi is nog niet gekoppeld. De app-beheerder koppelt dit onder Instellingen &gt; UniFi.</Msg>}</div>;
  const t = d.totals;
  const lijst = d.customers.filter((g) => (!q || `${g.name} ${g.sites.map((s) => `${s.name} ${s.host} ${s.isp}`).join(' ')}`.toLowerCase().includes(q.toLowerCase()))
    && (!filter || (filter === 'aandacht' ? g.state !== 'ok' : filter === 'los' ? !g.linked : filter === 'updates' ? g.updates > 0 : filter === 'offline' ? g.offline > 0 : true)));
  const gekozen = d.customers.find((g) => g.id === klant || `${g.companyId}` === klant);
  const kiesFilter = (f) => setFilter(filter === f ? '' : f);
  return (
    <div className="klanten breed">
      <Hero icon={Network} titel="Netwerk (UniFi)" sub={<>Alle netwerken van klanten uit UniFi · stand {d.at}. Internetverbinding, apparaten, wifi en netwerken per locatie.</>}
        acties={<Btn icon={RefreshCw} onClick={() => { setD({ ...d }); laad(true); }}>Vernieuwen</Btn>}>
        <Kpi icon={Building2} n={t.customers} l="klanten" s={`${t.sites} locaties · ${t.consoles} consoles`} k="b" on={!filter} onClick={() => setFilter('')} />
        <Kpi icon={AlertTriangle} n={t.problems + t.attention} l="vragen aandacht" s={t.problems ? `${t.problems} met storing` : 'geen storingen'} k={t.problems ? 'r' : t.attention ? 'o' : 'g'} on={filter === 'aandacht'} onClick={() => kiesFilter('aandacht')} />
        <Kpi icon={WifiOff} n={t.offline} l="apparaten offline" s={`van ${t.devices} apparaten`} k={t.offline ? 'r' : 'g'} on={filter === 'offline'} onClick={() => kiesFilter('offline')} />
        <Kpi icon={RotateCcw} n={t.updates} l="firmware-updates" s="klaar om te installeren" k={t.updates ? 'o' : 'g'} on={filter === 'updates'} onClick={() => kiesFilter('updates')} />
        <Kpi icon={Users} n={t.clients} l="verbonden apparaten" s="wifi en kabel, nu" k="c" />
        {t.unlinked > 0 && <Kpi icon={Link2} n={t.unlinked} l="niet gekoppeld" s="aan een Autotask-bedrijf" k="p" on={filter === 'los'} onClick={() => kiesFilter('los')} />}
      </Hero>
      <div className="dc-raster">
        <div className="card dc-klanten">
          <SearchBox value={q} onChange={setQ} placeholder="Zoek klant, locatie of provider..." />
          <div className="list dc-klantlijst" style={{ marginTop: 8 }}>
            {lijst.map((g) => (
              <div key={g.id} className={`li dc-org${gekozen?.id === g.id ? ' on' : ''}`} onClick={() => { setKlant(g.id); setSite(''); }}>
                <span className={`un-stip ${g.state}`} />
                <span className="m"><b>{g.name}</b><div className="hint" style={{ margin: 0 }}>{g.sites.length > 1 ? `${g.sites.length} locaties · ` : ''}{g.devices} apparaten · {g.clients} verbonden{!g.linked ? ' · niet gekoppeld' : ''}</div></span>
                {g.offline > 0 && <Chip k="r">{g.offline} offline</Chip>}
              </div>))}
            {!lijst.length && <div className="hint">Geen klanten gevonden.</div>}
          </div>
        </div>
        <div className="dc-rechts">
          {!gekozen ? <Aandacht d={d} kies={(g, s) => { setKlant(g.id); setSite(s?.key || ''); }} /> : <Klant g={gekozen} site={site} setSite={setSite} herlaad={() => laad(true)} />}
        </div>
      </div>
    </div>);
}

function Aandacht({ d, kies }) {
  const rijen = d.customers.flatMap((g) => g.sites.filter((s) => s.state !== 'ok').map((s) => ({ g, s })));
  return (
    <Card title="Wat vraagt aandacht" icon={AlertTriangle}>
      {!rijen.length ? <Msg kind="ok">Alle netwerken werken zoals het hoort.</Msg>
        : rijen.map(({ g, s }) => (
          <div key={s.key} className="un-rij" onClick={() => kies(g, s)}>
            <span className={`un-stip ${s.state}`} />
            <span className="m"><b>{g.name}{g.sites.length > 1 ? ` · ${s.name}` : ''}</b><div className="hint" style={{ margin: 0 }}>{s.reasons.join(' · ')}</div></span>
            <Chip k={KL[s.state]}>{NAAM[s.state]}</Chip>
          </div>))}
      <div className="hint">Kies links een klant voor alle details van het netwerk.</div>
    </Card>);
}

function Klant({ g, site, setSite, herlaad }) {
  const s = g.sites.find((x) => x.key === site) || g.sites[0];
  const rapport = async () => {
    const r = await openModal((close) => <RapportKeuze g={g} close={close} />);
    if (r) await act('un.pdf', { keys: r.keys, clients: r.clients, company: g.name }, { msg: 'Netwerkrapport maken (alle details ophalen)...' });
  };
  return (<>
    <div className="card un-kop">
      <div className="m"><h2 style={{ margin: 0 }}>{g.name}</h2>
        <div className="hint" style={{ margin: 0 }}>{g.sites.length} locatie(s) · {g.devices} apparaten · {g.clients} verbonden apparaten{g.linked ? '' : ' · nog niet gekoppeld aan een Autotask-bedrijf'}</div></div>
      <div className="btns">
        <Btn s v="p" icon={FileText} onClick={rapport} title="PDF voor de klant: internetverbinding, apparaten, wifi en netwerken">Netwerkrapport</Btn>
        {g.companyId != null && <Btn s icon={Building2} onClick={() => openBedrijf(g.companyId)}>Bedrijf</Btn>}
      </div>
    </div>
    {g.sites.length > 1 && <SubNav items={g.sites.map((x) => [x.key, <><span className={`un-stip ${x.state}`} /> {x.name}</>])} value={s.key} onChange={setSite} />}
    <Site s={s} herlaad={herlaad} key={s.key} />
  </>);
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

function Site({ s, herlaad }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('overzicht');
  const laad = (fresh) => api('un.site', { key: s.key, fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); }, [s.key]);
  const koppel = async () => {
    const r = await openModal((close) => <BedrijfKiezen s={s} close={close} />);
    if (r && await act('un.toewijzen', { key: s.key, companyId: r.id ?? '', companyName: r.name || '' }, { msg: 'Koppeling opslaan...' })) { toast(r.id != null ? `Gekoppeld aan ${r.name}.` : 'Koppeling opgeheven.', 'g'); herlaad(); }
  };
  const n = s.counts;
  return (<>
    <div className="card un-site">
      <div className="un-site-kop">
        <span className={`un-ic ${s.state}`}><Router size={20} /></span>
        <div className="m"><b>{s.name}</b><div className="hint" style={{ margin: 0 }}>Console {s.host}{s.hostIp ? ` · ${s.hostIp}` : ''}{s.hostVersion ? ` · UniFi OS ${s.hostVersion}` : ''}{s.gateway.model ? ` · ${s.gateway.model}` : ''}</div></div>
        <Chip k={KL[s.state]}>{NAAM[s.state]}</Chip>
        <div className="btns">
          <Btn s icon={Link2} onClick={koppel} title="Aan welk Autotask-bedrijf hoort deze locatie?">{s.company ? (s.assigned ? s.company : `${s.company} (op naam)`) : 'Koppelen aan bedrijf'}</Btn>
          <Btn s icon={ExternalLink} onClick={() => openUrl(d?.url || `https://unifi.ui.com/consoles/${s.hostId}/network/default/dashboard`)}>Openen in UniFi</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }} title="Vernieuwen" />
        </div>
      </div>
      {s.reasons.length > 0 && <div className="un-redenen">{s.reasons.map((r) => <span key={r}><AlertTriangle size={13} /> {r}</span>)}</div>}
      <div className="un-tegels">
        <Tegel icon={Globe} n={pct(s.wanUptime)} l="internet (24 uur)" s={s.isp || 'provider onbekend'} k={s.wanUptime != null && s.wanUptime < 99 ? 'o' : 'g'} />
        <Tegel icon={Router} n={`${n.devices - n.offline}/${n.devices}`} l="apparaten online" s={n.offline ? `${n.offline} offline` : 'alles online'} k={n.offline ? 'r' : 'g'} />
        <Tegel icon={Wifi} n={n.wifiClients} l="via wifi" s={`${n.wifiDevices} wifi-punten${n.guests ? ` · ${n.guests} gasten` : ''}`} k="c" />
        <Tegel icon={Plug} n={n.wiredClients} l="met kabel" s={`${n.wiredDevices} switches`} k="b" />
        <Tegel icon={Shield} n={s.gateway.ips && s.gateway.ips !== 'disabled' ? 'Aan' : 'Uit'} l="inbraakdetectie (IPS)" s={s.gateway.rules ? `${s.gateway.rules.toLocaleString('nl-NL')} regels` : 'op de gateway'} k={s.gateway.ips && s.gateway.ips !== 'disabled' ? 'g' : 'o'} />
        <Tegel icon={RotateCcw} n={n.updates} l="firmware-updates" s="klaar om te installeren" k={n.updates ? 'o' : 'g'} />
      </div>
    </div>
    {!d ? <Loading text="Details ophalen bij de console..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
      {!d.connector && <Msg kind="info">{d.error || 'Van deze console zijn alleen de basisgegevens beschikbaar.'}</Msg>}
      <SubNav items={[['overzicht', 'Overzicht'], ['apparaten', `Apparaten (${d.devices.length})`], ...(d.connector ? [['clients', `Verbonden (${d.clients.length})`], ['wifi', `Wifi (${d.wifi.length})`], ['netwerken', `Netwerken (${d.networks.length})`]] : [])]} value={tab} onChange={setTab} />
      {tab === 'overzicht' ? <Overzicht d={d} />
        : tab === 'apparaten' ? <Apparaten d={d} s={s} laad={laad} />
          : tab === 'clients' ? <Clients d={d} />
            : tab === 'wifi' ? <WifiLijst d={d} />
              : <Netwerken d={d} />}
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

function Apparaten({ d, s, laad }) {
  const [open, setOpen] = useState('');
  const herstart = async (x) => {
    if (!await ask(`${x.name} herstarten?\n\nHet apparaat is ongeveer 2 minuten weg. ${/UDM|UCG|UXG|gateway/i.test(`${x.model} ${(x.features || []).join(' ')}`) ? 'Dit is de router: de hele locatie is zo lang zonder internet.' : 'Apparaten die erop aangesloten zijn, verliezen zo lang de verbinding.'}`, 'Herstarten', true)) return;
    if (await act('un.device.restart', { key: s.key, deviceId: x.id, name: x.name, localSiteId: d.localSiteId }, { msg: 'Herstart sturen...' })) toast(`${x.name} wordt herstart.`, 'g');
  };
  const poe = async (x, p) => {
    if (!await ask(`Stroom (PoE) van poort ${p.idx} op ${x.name} uit en weer aan zetten?\n\nHet apparaat op die poort (wifi-punt, camera, telefoon) start daardoor opnieuw.`, 'Uit en aan', true)) return;
    if (await act('un.port.cycle', { key: s.key, deviceId: x.id, port: p.idx, name: x.name, localSiteId: d.localSiteId }, { msg: 'PoE uit en aan...' })) toast(`Poort ${p.idx} start opnieuw.`, 'g');
  };
  const lijst = [...d.devices].sort((a, b) => (a.state === 'OFFLINE' ? 0 : 1) - (b.state === 'OFFLINE' ? 0 : 1) || String(a.name).localeCompare(b.name));
  return (
    <Card title="Netwerkapparatuur" icon={Router} right={<Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>}>
      <div className="un-tabel">
        <div className="un-th"><span>Naam</span><span>Model</span><span>IP-adres</span><span>Firmware</span><span>Belasting</span><span>Status</span><span /></div>
        {lijst.map((x) => { const [k, l] = STAAT[x.state] || ['mu', String(x.state || '-').toLowerCase()]; return (
          <div key={x.id}>
            <div className={`un-tr${open === x.id ? ' on' : ''}`} onClick={() => setOpen(open === x.id ? '' : x.id)}>
              <span><b>{x.name}</b>{x.uplink && <small>via {x.uplink}</small>}</span><span>{x.model}</span><span>{x.ip || '-'}</span>
              <span>{x.version}{x.updatable && <Chip k="o">update</Chip>}</span>
              <span>{x.cpu != null ? `CPU ${Math.round(x.cpu)}% · geh. ${Math.round(x.mem)}%` : '-'}</span>
              <span><Chip k={k}>{l}</Chip></span>
              <span>{!x.basic && x.state === 'ONLINE' && <button type="button" className="btn s" title="Herstarten" onClick={(e) => { e.stopPropagation(); herstart(x); }}><Power size={13} /></button>}</span>
            </div>
            {open === x.id && (
              <div className="un-detail">
                <div className="un-regels">
                  <Regel l="MAC-adres" v={x.mac || '-'} /><Regel l="Aan sinds" v={duur(x.uptime)} /><Regel l="Doorvoer uplink" v={`${snel(x.rx)} in · ${snel(x.tx)} uit`} />
                  {x.adopted && <Regel l="Toegevoegd" v={sinds(x.adopted)} />}
                  {x.radios?.length > 0 && <Regel l="Radio's" v={x.radios.map((r) => `${String(r.ghz).replace('.', ',')} GHz${r.channel ? ` kanaal ${r.channel}` : ''}${r.width ? ` (${r.width} MHz)` : ''}`).join(' · ')} />}
                </div>
                {x.ports?.length > 0 && (
                  <div className="un-poorten">{x.ports.map((p) => (
                    <div key={p.idx} className={`un-poort ${p.state === 'UP' ? 'up' : 'down'}`} title={`Poort ${p.idx}: ${p.state === 'UP' ? `${p.speed || '?'} Mbit/s` : 'niet in gebruik'}${p.poe ? ` · PoE ${p.poe === 'UP' ? 'levert stroom' : 'uit'}` : ''}`}>
                      <b>{p.idx}</b><small>{p.state === 'UP' ? (p.speed >= 1000 ? `${p.speed / 1000}G` : `${p.speed || '?'}M`) : '-'}</small>
                      {p.poeOn && p.poe === 'UP' && <button type="button" title="PoE uit en weer aan" onClick={() => poe(x, p)}><Power size={10} /></button>}
                    </div>))}</div>)}
              </div>)}
          </div>); })}
      </div>
      {!d.connector && <div className="hint">Poorten, radio's en belasting komen via de UniFi-cloud van de console; die geeft deze console niet.</div>}
    </Card>);
}

function Clients({ d }) {
  const [q, setQ] = useState('');
  const [soort, setSoort] = useState('');
  const lijst = useMemo(() => d.clients.filter((c) => (!soort || (soort === 'gast' ? c.guest : c.type === soort))
    && (!q || `${c.name} ${c.ip} ${c.mac} ${c.uplink}`.toLowerCase().includes(q.toLowerCase()))).sort((a, b) => String(a.name).localeCompare(b.name)), [d, q, soort]);
  const tel = (f) => d.clients.filter(f).length;
  return (
    <Card title="Verbonden apparaten" icon={Users} right={<SubNav items={[['', `Alles (${d.clients.length})`], ['WIRELESS', `Wifi (${tel((c) => c.type === 'WIRELESS')})`], ['WIRED', `Kabel (${tel((c) => c.type === 'WIRED')})`], ['gast', `Gasten (${tel((c) => c.guest)})`]]} value={soort} onChange={setSoort} />}>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, IP- of MAC-adres..." />
      <div className="un-tabel" style={{ marginTop: 8 }}>
        <div className="un-th c"><span>Naam</span><span>IP-adres</span><span>MAC-adres</span><span>Verbinding</span><span>Via</span><span>Sinds</span></div>
        {lijst.slice(0, 400).map((c) => (
          <div key={c.id} className="un-tr c"><span><b>{c.name || '-'}</b>{c.guest && <Chip k="p">gast</Chip>}</span><span>{c.ip || '-'}</span><span>{c.mac}</span>
            <span>{c.type === 'WIRELESS' ? <><Wifi size={12} /> wifi</> : c.type === 'WIRED' ? <><Plug size={12} /> kabel</> : c.type.toLowerCase()}</span><span>{c.uplink || '-'}</span><span>{sinds(c.since)}</span></div>))}
      </div>
      {lijst.length > 400 && <div className="hint">De eerste 400 van {lijst.length}; zoek om te filteren.</div>}
    </Card>);
}

function WifiLijst({ d }) {
  return (
    <Card title="Wifi-netwerken" icon={Wifi}>
      {d.wifi.map((w) => { const open = String(w.security).toUpperCase() === 'OPEN'; return (
        <div key={w.name} className="un-rij">
          <span className={`un-ic ${w.enabled ? (open && !w.guest ? 'warn' : 'ok') : 'mu'}`}><Wifi size={16} /></span>
          <span className="m"><b>{w.name}</b><div className="hint" style={{ margin: 0 }}>{BEV[String(w.security).toUpperCase()] || w.security || 'beveiliging onbekend'}{w.network ? ` · netwerk ${w.network}` : ''}{w.bands?.length ? ` · ${w.bands.map((b) => `${String(b).replace('.', ',')} GHz`).join(' + ')}` : ''}{w.hidden ? ' · verborgen' : ''}</div></span>
          {open && <Chip k={w.guest ? 'mu' : 'o'}>{w.guest ? 'open gastnetwerk' : 'geen wachtwoord'}</Chip>}
          <Chip k={w.enabled ? 'g' : 'mu'}>{w.enabled ? 'aan' : 'uit'}</Chip>
        </div>); })}
      {!d.wifi.length && <div className="hint">Geen wifi-netwerken.</div>}
    </Card>);
}

function Netwerken({ d }) {
  return (
    <Card title="Netwerken en VLAN's" icon={Network}>
      <div className="un-tabel">
        <div className="un-th n"><span>Naam</span><span>VLAN</span><span>Adresbereik</span><span>Beheer</span><span>Status</span></div>
        {d.networks.map((x) => (
          <div key={x.name} className="un-tr n"><span><b>{x.name}</b>{x.default && <Chip k="b">standaard</Chip>}</span><span>{x.vlan ?? '-'}</span><span>{x.subnet || '-'}</span><span>{String(x.management || '-').toLowerCase()}</span>
            <span><Chip k={x.enabled ? 'g' : 'mu'}>{x.enabled ? 'aan' : 'uit'}</Chip></span></div>))}
      </div>
    </Card>);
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
