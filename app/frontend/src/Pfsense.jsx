// Bewaking > Netwerk > Servernetwerken (pfSense), los van de klantnetwerken van UniFi. Alles loopt via een Datto-job op een server van de
// klant (component 'Justdata pfSense'), versleuteld; de beheerkant van de pfSense hoeft niet open op internet. Een opdracht duurt daardoor
// 30-90 seconden: het scherm toont direct de laatste stand en volgt lopende opdrachten in een balk bovenaan.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Ban, CheckCircle2, Download, FileText, Laptop, Mail, FolderOpen, Key, KeyRound, Lock, Network, Plus, Power, RefreshCw, RotateCcw, Server, Shield,
  ShieldCheck, Trash2, Unlock, UserPlus, Users, X } from 'lucide-react';
import { act, api } from './api.js';
import { ask, askType, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Chip, Loading, SearchBox, SubNav } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { vpnMailen } from './VpnMail.jsx';

const pct = (v) => (v == null || v === '' ? '-' : `${String(Math.round(+v * 10) / 10).replace('.', ',')}%`);
const KLEUR = (v) => (v == null ? '' : v > 85 ? 'r' : v > 65 ? 'o' : 'g');
const certChip = (c) => (!c ? <Chip k="mu">geen certificaat</Chip> : c.days < 0 ? <Chip k="r">verlopen {c.notAfter}</Chip> : c.days <= 30 ? <Chip k="o">verloopt {c.notAfter}</Chip> : <Chip k="g">geldig tot {c.notAfter}</Chip>);
const besteCert = (u) => [...(u.certs || [])].sort((a, b) => (b.days ?? -1e9) - (a.days ?? -1e9))[0];
const kopieerScript = async () => { const r = await act('pf.script', {}); if (r) navigator.clipboard.writeText(r.text).then(() => toast('Script gekopieerd. Plak het in Datto RMM in het component Justdata pfSense, over het oude heen.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'r')); };
// pfSense let op hoofdletters in de gebruikersnaam en meldt anders 'onjuist wachtwoord'
function LogIn({ naam }) {
  return (
    <div className="pf-login"><span>Inloggen met gebruikersnaam</span><code>{naam}</code>
      <Btn s onClick={() => navigator.clipboard?.writeText(naam).then(() => toast('Gekopieerd.', 'g'))}>Kopiëren</Btn>
      {naam !== naam.toLowerCase() && <small>Let op de hoofdletter: anders meldt OpenVPN 'onjuiste gebruikersnaam of wachtwoord'.</small>}</div>);
}
const nieuwWw = () => { const t = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'; const a = new Uint32Array(14); crypto.getRandomValues(a); const w = [...a].map((x) => t[x % t.length]).join(''); return /[A-Z]/.test(w) && /[a-z]/.test(w) && /\d/.test(w) ? w : nieuwWw(); };

// ---------------------------------------------------------------- lopende Datto-opdrachten volgen
function useOpdrachten(naKlaar) {
  const [lijst, setLijst] = useState([]);
  const ref = useRef(lijst);
  ref.current = lijst;
  useEffect(() => {
    if (!lijst.some((x) => x.state === 'wacht')) return undefined;
    const t = setInterval(async () => {
      const nieuw = await Promise.all(ref.current.map(async (x) => {
        if (x.state !== 'wacht') return x;
        try {
          const r = await api('pf.job', { job: x.job }, { quiet: true });
          if (r.state === 'klaar' && r.result?.next) return { ...x, job: r.result.next, seconds: r.seconds };
          if (r.state === 'klaar') { toast(`${x.label}: klaar.${r.result?.failed?.length ? ` Niet gelukt: ${r.result.failed.join('; ')}` : ''}`, r.result?.failed?.length ? 'o' : 'g'); x.klaar?.(r.result); naKlaar?.(x); }
          if (r.state === 'fout') toast(`${x.label}: ${r.error}`, 'r');
          const fout = r.state === 'onbekend' ? 'De uitkomst is onbekend (de app is intussen herstart). Ververs en kijk of het gelukt is.' : r.error;
          return { ...x, state: r.state === 'onbekend' ? 'fout' : r.state, error: fout, seconds: r.seconds };
        } catch { return x; }
      }));
      // D11: een mislukte opdracht blijft staan tot je hem wegklikt (de melding verwijst bijv. naar 'Script kopiëren')
      setLijst(nieuw.filter((x) => x.state === 'wacht' || x.state === 'fout' || Date.now() - x.t < 20000));
    }, 3000);
    return () => clearInterval(t);
  }, [lijst]);
  const volg = (job, label, klaar) => job && setLijst((l) => [...l, { job, label, klaar, state: 'wacht', t: Date.now() }]);
  const weg = (job) => setLijst((l) => l.filter((x) => x.job !== job));
  return [lijst, volg, weg];
}

function OpdrachtBalk({ lijst, weg }) {
  if (!lijst.length) return null;
  return (
    <div className="pf-opdrachten">{lijst.map((x) => (
      <div key={x.job} className={`pf-opdracht ${x.state}`}>
        {x.state === 'wacht' ? <RefreshCw size={13} className="spin-ic" /> : x.state === 'klaar' ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
        <b>{x.label}</b>
        <span>{x.state === 'wacht' ? `via Datto op de server van de klant${x.seconds ? ` · ${x.seconds} s` : ''} (meestal 30-90 s)` : x.state === 'klaar' ? 'klaar' : x.error}</span>
        {x.state === 'fout' && /Script kopiëren/.test(x.error || '') && <Btn s onClick={kopieerScript}>Script kopiëren</Btn>}
        {x.state === 'fout' && weg && <Btn s icon={X} onClick={() => weg(x.job)} title="Melding sluiten" />}
      </div>))}
    </div>);
}

// ---------------------------------------------------------------- hoofdscherm
export default function Pfsense({ wissel }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [kies, setKies] = useState('');
  const [beginTab, setBeginTab] = useState('');
  const [blok, setBlok] = useState('');   // welk cijfer bovenaan open staat
  const open = (id, tab) => { setBeginTab(tab || ''); setKies(id); setBlok(''); };
  const laad = (fresh) => api('pf.lijst', { fresh }, { quiet: !!d }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); const t = setInterval(() => laad(false), 60000); return () => clearInterval(t); }, []);
  const wacht = !!d?.loading || !!d?.firewalls?.some((f) => f.setup?.state === 'wacht');
  useEffect(() => { if (!wacht) return undefined; const t = setInterval(() => laad(false), 5000); return () => clearInterval(t); }, [wacht]);
  if (!d) return <div className="klanten breed"><Loading text="Servernetwerken ophalen..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="warn">{d.error}</Msg></div>;
  const fws = d.firewalls.filter((f) => !q || `${f.companyName} ${f.name} ${f.address} ${f.deviceName}`.toLowerCase().includes(q.toLowerCase()));
  const gek = d.firewalls.find((f) => f.id === kies);
  const aandacht = d.firewalls.filter((f) => (f.nPunten != null ? f.nPunten > 0   // D12: dezelfde punten als de lijst achter de tegel
    : f.summary?.gwDown || f.summary?.gwWarn || f.summary?.servicesDown || f.summary?.certsSoon || f.state !== 'gekoppeld'));
  const toon = (b) => setBlok(blok === b ? '' : b);
  const toevoegen = () => openModal((close) => <Toevoegen close={close} component={d.component} />, { wide: true }).then((r) => { if (r) { laad(true); setKies(r.id); } });
  return (
    <div className="klanten breed">
      <Hero icon={Server} titel="Servernetwerken (pfSense)" sub="Firewalls van serveromgevingen, veilig via Datto op een server van de klant. Los van de klantnetwerken in UniFi."
        acties={<>{wissel}{d.directie && <Btn icon={Plus} onClick={toevoegen}>pfSense toevoegen</Btn>}<Btn icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></>}>
        <Kpi icon={Server} n={d.firewalls.length} l="firewalls" s={`${d.firewalls.filter((f) => f.state === 'gekoppeld').length} gekoppeld`} k="b" on={blok === 'fw'} onClick={() => toon('fw')} />
        <Kpi icon={AlertTriangle} n={aandacht.length} l="vragen aandacht" s="gateway, dienst, certificaat, update of koppeling" k={aandacht.length ? 'o' : 'g'} on={blok === 'punten'} onClick={() => toon('punten')} />
        <Kpi icon={KeyRound} n={d.firewalls.reduce((n, f) => n + (f.summary?.certsSoon || 0), 0)} l="VPN-certificaten" s="verlopen of binnen 30 dagen" k={d.firewalls.some((f) => f.summary?.certsSoon) ? 'o' : 'g'} on={blok === 'certs'} onClick={() => toon('certs')} />
        <Kpi icon={Users} n={d.firewalls.reduce((n, f) => n + (f.summary?.vpn || 0), 0)} l="VPN-verbindingen" s="nu verbonden (OpenVPN)" k="c" on={blok === 'vpn'} onClick={() => toon('vpn')} />
      </Hero>
      {!d.component && <Msg kind="info">Het Datto-component <b>Justdata pfSense</b> staat nog niet in de Datto ComStore. Zonder dat component kan de app geen pfSense bereiken. {d.directie ? 'Kies pfSense toevoegen voor de uitleg.' : 'Vraag de directie om het aan te maken.'}</Msg>}
      {blok && <CijferOverzicht blok={blok} open={open} sluit={() => setBlok('')} herlaad={() => laad(false)} />}
      <div className="dc-raster">
        <div className="card dc-klanten">
          <SearchBox value={q} onChange={setQ} placeholder="Zoek klant, firewall of adres..." />
          <div className="list dc-klantlijst" style={{ marginTop: 8 }}>
            {fws.map((f) => (
              <div key={f.id} className={`li dc-org${kies === f.id ? ' on' : ''}`} onClick={() => open(f.id)}>
                <span className={`un-stip ${f.state !== 'gekoppeld' ? 'warn' : f.summary?.gwDown || f.summary?.servicesDown ? 'err' : f.summary?.certsSoon || f.summary?.gwWarn ? 'warn' : 'ok'}`} />
                <span className="m"><b>{f.companyName}</b><div className="hint" style={{ margin: 0 }}>{f.name} · {f.address}{f.version ? ` · ${f.version}` : ''}</div></span>
                {f.setup?.state === 'wacht' ? <Chip k="b">{f.setup.soort === 'koppelen' ? 'koppelen...' : 'voorbereiden...'}</Chip> : f.state !== 'gekoppeld' ? <Chip k={f.prepError && !f.prepared ? 'r' : 'o'}>{f.state === 'sleutel' ? 'sleutel nodig' : f.prepError && !f.prepared ? 'voorbereiden mislukt' : 'voorbereiden'}</Chip> : f.summary?.gwDown ? <Chip k="r">lijn los</Chip> : f.summary?.gwWarn ? <Chip k="o">controleer lijn</Chip> : f.summary?.certsSoon ? <Chip k="o">{f.summary.certsSoon} cert.</Chip> : null}
              </div>))}
            {!fws.length && <div className="hint">{d.firewalls.length ? 'Geen firewalls gevonden.' : 'Nog geen pfSense toegevoegd.'}</div>}
          </div>
        </div>
        <div className="dc-rechts">
          {gek ? <Firewall key={`${gek.id}|${beginTab}`} begin={beginTab} f={gek} alle={d.firewalls} directie={d.directie} herlaad={() => laad(true)} weg={() => { setKies(''); laad(true); }} />
            : <Card title="Servernetwerken" icon={Server}><div className="hint">Kies links een firewall. Alles wat je hier doet, gaat als versleutelde Datto-job naar een server in hetzelfde netwerk als de pfSense; die voert het uit en stuurt het antwoord versleuteld terug. Datto en internet zien geen sleutels of wachtwoorden.</div></Card>}
        </div>
      </div>
    </div>);
}

// ---------------------------------------------------------------- het overzicht achter de vier cijfers bovenaan
function CijferOverzicht({ blok, open, sluit, herlaad }) {
  const [o, setO] = useState(null);
  const [q, setQ] = useState('');
  const laad = () => api('pf.overzicht', {}, { quiet: true }).then(setO).catch((e) => setO({ error: e.message }));
  useEffect(() => { laad(); }, []);
  const loopt = !!o && (o.loading || (o.firewalls || []).some((f) => f.busy));
  useEffect(() => { if (!loopt) return undefined; const t = setInterval(laad, 4000); return () => { clearInterval(t); herlaad(); }; }, [loopt]);
  const ververs = async () => { const r = await act('pf.ververs', {}, { msg: 'Firewalls uitlezen...' }); if (r) { toast(r.started ? `${r.started} firewall(s) worden uitgelezen via Datto (30-90 s).` : 'Alle firewalls worden al uitgelezen.', 'g'); laad(); } };
  const past = (...t) => !q || t.join(' ').toLowerCase().includes(q.toLowerCase());
  const titel = { fw: 'Alle firewalls', punten: 'Vragen aandacht', certs: 'VPN-certificaten', vpn: 'Nu verbonden via VPN' }[blok];
  const dagen = (n) => (n < 0 ? `${-n} ${n === -1 ? 'dag' : 'dagen'} verlopen` : n === 0 ? 'verloopt vandaag' : `nog ${n} ${n === 1 ? 'dag' : 'dagen'}`);
  let inhoud = null;
  if (o && !o.error) {
    const fws = o.firewalls.filter((f) => past(f.companyName, f.name, f.address, f.deviceName));
    if (blok === 'fw') {
      inhoud = fws.length ? <div className="un-tabel"><div className="un-th pf-of"><span>Klant</span><span>Firewall</span><span>Versie</span><span>Processor / geheugen</span><span>VPN</span><span>Stand van</span><span>Status</span></div>
        {fws.map((f) => <button type="button" key={f.id} className="un-tr pf-of klik" onClick={() => open(f.id)}><span><b>{f.companyName}</b></span><span>{f.name} <small className="hint">{f.address}</small></span><span>{f.version || '-'}</span>
          <span>{pct(f.cpu)} / {pct(f.mem)}</span><span>{f.vpn}</span><span>{f.busy ? 'wordt uitgelezen...' : f.at || '-'}</span>
          <span>{f.state !== 'gekoppeld' ? <Chip k="o">niet gekoppeld</Chip> : !f.at ? <Chip k="mu">nog geen stand</Chip> : f.issues.length ? <Chip k={f.issues.some((x) => x.level === 'err') ? 'r' : 'o'}>{f.issues.length} {f.issues.length === 1 ? 'punt' : 'punten'}</Chip> : <Chip k="g">in orde</Chip>}</span></button>)}</div>
        : <div className="hint">Geen firewalls gevonden.</div>;
    } else if (blok === 'punten') {
      const l = o.firewalls.flatMap((f) => f.issues.map((x, i) => ({ ...x, f, key: `${f.id}${i}` }))).filter((x) => past(x.f.companyName, x.f.name, x.text)).sort((a, b) => (a.level === 'err' ? 0 : 1) - (b.level === 'err' ? 0 : 1));
      inhoud = l.length ? <div className="un-tabel">{l.map((x) => <button type="button" key={x.key} className="un-tr pf-op klik" onClick={() => open(x.f.id, x.tab)}>
        <span>{x.level === 'err' ? <Chip k="r">oplossen</Chip> : <Chip k="o">let op</Chip>}</span><span><b>{x.f.companyName}</b> <small className="hint">{x.f.name}</small></span><span>{x.text}</span></button>)}</div>
        : <Msg kind="ok">Niets dat aandacht vraagt.</Msg>;
    } else if (blok === 'certs') {
      const l = o.certs.filter((x) => past(x.company, x.firewall, x.user, x.descr));
      const groep = (t, w) => w.length > 0 && <div key={t}><div className="pf-okop">{t} ({w.length})</div><div className="un-tabel">{w.map((x) => <button type="button" key={`${x.fw}${x.user}`} className="un-tr pf-oc klik" onClick={() => open(x.fw, 'vpn')}>
        <span><b>{x.user}</b> <small className="hint">{x.descr}</small></span><span>{x.company} <small className="hint">{x.firewall}</small></span><span>{x.notAfter}</span><span><Chip k={x.days < 0 ? 'r' : x.days <= o.soon ? 'o' : 'g'}>{dagen(x.days)}</Chip></span></button>)}</div></div>;
      inhoud = l.length ? <>{groep('Verlopen', l.filter((x) => x.days < 0))}{groep(`Verloopt binnen ${o.soon} dagen`, l.filter((x) => x.days >= 0 && x.days <= o.soon))}{groep('Geldig', l.filter((x) => x.days > o.soon))}</>
        : <div className="hint">Geen VPN-gebruikers met een certificaat gevonden.</div>;
    } else {
      const l = o.conns.filter((x) => past(x.company, x.firewall, x.user, x.server));
      inhoud = l.length ? <div className="un-tabel"><div className="un-th pf-oc"><span>Gebruiker</span><span>Klant</span><span>VPN-server</span><span>Stand van</span></div>
        {l.map((x, i) => <button type="button" key={i} className="un-tr pf-oc klik" onClick={() => open(x.fw, 'vpn')}><span><b>{x.user}</b></span><span>{x.company} <small className="hint">{x.firewall}</small></span><span>{x.server}</span><span>{x.at}</span></button>)}</div>
        : <div className="hint">Niemand was verbonden toen de firewalls voor het laatst werden uitgelezen.</div>;
    }
  }
  return (
    <div className="card pf-overzicht">
      <div className="pf-kop"><div className="pf-kop-t"><h3>{titel}</h3><div className="hint" style={{ margin: 0 }}>Laatst uitgelezen stand van elke firewall. Klik op een regel om de firewall te openen.</div></div>
        <div className="pf-kop-a">{loopt && <span className="pf-bezig"><RefreshCw size={13} className="spin-ic" /> bijwerken...</span>}<Btn s icon={RefreshCw} disabled={loopt} onClick={ververs}>Alles opnieuw uitlezen</Btn><Btn s data-paneel onClick={sluit}>Sluiten</Btn></div></div>
      {!o ? <Loading text="Overzicht ophalen..." /> : o.error ? <Msg kind="warn">{o.error}</Msg> : <><SearchBox value={q} onChange={setQ} placeholder="Zoek klant, firewall of gebruiker..." /><div className="pf-olijst">{inhoud}</div></>}
    </div>);
}

// ---------------------------------------------------------------- toevoegen en koppelen (directie)
function Toevoegen({ close, component }) {
  const [v, setV] = useState({ companyId: null, companyName: '', name: 'pfSense', address: '', scheme: 'https', port: '' });
  const [q, setQ] = useState('');
  const [bedrijven, setBedrijven] = useState([]);
  const [servers, setServers] = useState(null);
  useEffect(() => {
    if (v.companyId != null || q.trim().length < 2) { setBedrijven([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setBedrijven(r.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q, v.companyId]);
  useEffect(() => {
    if (v.companyId == null) return;
    setServers(null);
    api('rmm.siteapparaten', { companyId: v.companyId, companyName: v.companyName, servers: true }, { quiet: true }).then((r) => setServers(r.devices || [])).catch(() => setServers([]));
  }, [v.companyId]);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const opslaan = async () => {
    const r = await act('pf.toevoegen', v, { msg: 'Toevoegen...' });
    if (r) { toast('Toegevoegd. De server wordt nu voorbereid via Datto; daarna vul je de API-sleutel in.', 'g'); close(r); }
  };
  return (<>
    <h3>pfSense toevoegen</h3>
    {!component && <Msg kind="warn">Maak eerst in Datto RMM het component: Components &gt; New Component &gt; Scripts &gt; PowerShell, naam precies <b>Justdata pfSense</b>, met twee variabelen (String): <b>Actie</b> en <b>Verzoek</b>. Plak het script en kies daarna Vernieuwen. <Btn s onClick={kopieerScript}>Script kopiëren</Btn></Msg>}
    <div className="pf-stappen">
      <div><b>1. Klant</b>
        {v.companyId != null ? <div className="pf-gekozen">{v.companyName} <button type="button" className="un-link" onClick={() => setV({ ...v, companyId: null, deviceUid: '' })}>wijzigen</button></div> : (<>
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek het bedrijf in Autotask..." />
          <div className="list" style={{ maxHeight: 180, overflow: 'auto' }}>{bedrijven.map((b) => <div key={b.id} className="li" onClick={() => setV({ ...v, companyId: b.id, companyName: b.name })}><span className="m"><b>{b.name}</b></span></div>)}</div>
        </>)}
      </div>
      <div><b>2. Server van de klant (Datto)</b>
        <div className="hint" style={{ marginTop: 0 }}>Een Windows-server in hetzelfde netwerk als de pfSense. Die voert de opdrachten uit. Staat de beheerkant van de pfSense op IP beperkt, geef dan het LAN-adres van deze server toegang.</div>
        {v.companyId == null ? <div className="hint">Kies eerst de klant.</div> : !servers ? <Loading /> : !servers.length ? <Msg kind="warn">Geen apparaten van deze klant in Datto RMM gevonden.</Msg> : (
          <select value={v.deviceUid || ''} onChange={(e) => { const s = servers.find((x) => x.uid === e.target.value); setV({ ...v, deviceUid: s?.uid || '', deviceName: s?.name || '' }); }}>
            <option value="">Kies de server...</option>
            {servers.map((s) => <option key={s.uid} value={s.uid}>{s.name}{s.online ? '' : ' (offline)'} · {s.os || s.type}{s.ip ? ` · ${s.ip}` : ''}</option>)}
          </select>)}
      </div>
      <div><b>3. De pfSense</b>
        <div className="pf-velden">
          <span><label className="f">Naam</label><input value={v.name} onChange={z('name')} placeholder="bijv. pfSense serverruimte" /></span>
          <span><label className="f">LAN-adres (vanaf de server)</label><input value={v.address} onChange={z('address')} placeholder="192.168.10.1" /></span>
          <span><label className="f">Verbinding</label><select value={v.scheme} onChange={z('scheme')}><option value="https">https (ook met eigen certificaat)</option><option value="http">http</option></select></span>
          <span><label className="f">Poort</label><input value={v.port} onChange={z('port')} placeholder={v.scheme === 'http' ? '80' : '443'} /></span>
        </div>
        <div className="hint">Een eigen certificaat van de pfSense (melding 'verbinding onveilig' in de browser) is prima: de app legt het bij het koppelen vast en vertrouwt daarna alleen die pfSense.</div>
      </div>
    </div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={v.companyId == null || !v.deviceUid || !v.address || !component} onClick={opslaan}>Toevoegen en server voorbereiden</Btn></div>
  </>);
}

function Koppelen({ f, volg, herlaad, setup, weg }) {
  const [key, setKey] = useState('');
  const [adr, setAdr] = useState({ scheme: f.scheme || 'https', address: f.address || '', port: String(f.port || '') });
  const standaard = (s) => (s === 'http' ? '80' : '443');
  const zetSchema = (s) => setAdr((a) => ({ ...a, scheme: s, port: !a.port || a.port === standaard(a.scheme) ? standaard(s) : a.port }));
  const anders = adr.scheme !== (f.scheme || 'https') || adr.address.trim() !== (f.address || '') || String(adr.port).trim() !== String(f.port || '');
  const adresOk = adr.address.trim() && (!String(adr.port).trim() || /^\d{1,5}$/.test(String(adr.port).trim()));
  const koppel = async () => {
    const body = { id: f.id, apiKey: key.trim(), ...(anders ? { address: adr.address.trim(), scheme: adr.scheme, port: String(adr.port).trim() } : {}) };
    const r = await act('pf.koppel', body, { msg: 'Versleuteld versturen...' });
    if (r) { setKey(''); volg(r.job, 'Koppelen en testen', () => herlaad()); herlaad(); }
  };
  const verwijder = async () => { if (await askType(`${f.name} van ${f.companyName} uit de app halen? De pfSense zelf verandert niet. Daarna kun je hem opnieuw toevoegen.`, 'VERWIJDER', 'Verwijderen') && await act('pf.verwijder', { id: f.id }, { msg: 'Verwijderen...' })) weg(); };
  const opnieuw = async () => { const r = await act('pf.voorbereiden', { id: f.id }, { msg: 'Voorbereiden...' }); if (r) { volg(r.job, 'Server voorbereiden', () => herlaad()); herlaad(); } };
  const bereidt = setup?.state === 'wacht' && setup.soort === 'init';
  if (setup?.state === 'wacht' && !bereidt) return (
    <Card title="Koppelen" icon={Key}>
      <Msg kind="info">{setup.fase === 'klok' ? <>De klok van {f.deviceName} loopt voor; de app probeert het nu met een ruimere tijd. </> : setup.fase === 'voorbereiden' ? <>De app heeft de API-sleutel. De server {f.deviceName} wordt eerst nog voorbereid; daarna koppelt de app vanzelf. Laat de app open staan.</>
        : <>De API-sleutel is verstuurd naar {f.deviceName}. De app test nu de verbinding met de pfSense.</>} Je hoeft niets meer in te vullen (nu {setup.seconds} s, meestal 1-3 minuten).</Msg>
    </Card>);
  return (
    <Card title={f.state === 'gekoppeld' ? 'Opnieuw koppelen' : 'Koppelen'} icon={Key}>
      {f.prepared && setup?.state === 'fout' && setup.soort === 'koppelen' && <Msg kind="warn">Koppelen is mislukt: {setup.error}</Msg>}
      {bereidt ? <Msg kind="info">De server {f.deviceName} wordt voorbereid via Datto (nu {setup.seconds} s, meestal 30-90 s). Je kunt de API-sleutel alvast invullen; de app koppelt vanzelf zodra de server klaar is.</Msg>
        : !f.prepared && <Msg kind="warn">{f.prepError ? <>De vorige voorbereiding op {f.deviceName} is mislukt: {f.prepError}</> : <>De server {f.deviceName} is nog niet voorbereid.</>} Vul de API-sleutel in en kies Koppelen: de app bereidt de server dan eerst opnieuw voor.</Msg>}
        <ol className="pf-uitleg">
          <li>Installeer op de pfSense het REST API-pakket (eenmalig): <i>Diagnostics &gt; Command Prompt</i>, en voer uit:<br />
            <code>pkg-static add https://github.com/pfrest/pfSense-pkg-RESTAPI/releases/latest/download/pfSense-&lt;versie&gt;-pkg-RESTAPI.pkg</code><br />
            met &lt;versie&gt; = jouw pfSense-versie van het dashboard (2.8.1 of nieuwer). Voor <b>2.7.2</b>, 24.03 en 24.11 werkt 'latest' niet; gebruik dan:<br />
            <code>pkg-static add https://github.com/pfrest/pfSense-pkg-RESTAPI/releases/download/v2.4.3/pfSense-2.7.2-pkg-RESTAPI.pkg</code><br />
            Voor <b>2.8.0</b>: <code>pkg-static add https://github.com/pfrest/pfSense-pkg-RESTAPI/releases/download/v2.7.7/pfSense-2.8.0-pkg-RESTAPI.pkg</code><br />
            Na een pfSense-update het pakket opnieuw installeren.</li>
          <li><i>System &gt; REST API &gt; Settings</i>: aan, Read Only uit, Allowed Interfaces alleen <b>LAN</b>, Authentication Methods alleen <b>Key</b>. Expose Sensitive Fields en Override Sensitive Fields niet aanzetten (niet nodig).</li>
          <li><i>System &gt; REST API &gt; Keys</i>: nieuwe sleutel (bijv. voor admin), kopieer de sleutel en plak hem hieronder.</li>
          <li>Staat de beheerkant op IP beperkt: het LAN-adres van {f.deviceName} moet erbij.</li>
        </ol>
        <label className="f">Adres van de pfSense (vanaf {f.deviceName})</label>
        <div className="pf-velden">
          <span><label className="f">Verbinding</label><select value={adr.scheme} onChange={(e) => zetSchema(e.target.value)}><option value="https">https (ook met eigen certificaat)</option><option value="http">http</option></select></span>
          <span><label className="f">LAN-adres</label><input value={adr.address} onChange={(e) => setAdr({ ...adr, address: e.target.value })} placeholder="192.168.10.1" /></span>
          <span><label className="f">Poort</label><input value={adr.port} onChange={(e) => setAdr({ ...adr, port: e.target.value })} placeholder={standaard(adr.scheme)} /></span>
        </div>
        <div className="hint">Zo opent de beheerpagina in de browser op de server (bijv. http://192.168.6.1 zonder 's' als de browser 'Niet beveiligd' toont zonder certificaatmelding).{anders ? ' Wordt bij Koppelen en testen opgeslagen.' : ''}</div>
        <label className="f">API-sleutel</label>
        <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="plak de sleutel" autoComplete="off" />
        <div className="hint">De sleutel gaat versleuteld voor {f.deviceName} via Datto en wordt alleen daar bewaard (Windows-beveiliging van de server). Niet in Datto, niet in de app.</div>
        <div className="un-app-acties"><Btn v="p" icon={Lock} disabled={key.trim().length < 16 || !adresOk} onClick={koppel}>Koppelen en testen</Btn><Btn s icon={RefreshCw} disabled={bereidt} onClick={opnieuw}>Server opnieuw voorbereiden</Btn>{weg && f.state !== 'gekoppeld' && <Btn s v="d" icon={Trash2} onClick={verwijder}>Uit de app halen</Btn>}</div>
    </Card>);
}

// ---------------------------------------------------------------- een firewall
const bezig = (d) => !!d?.busy || d?.setup?.state === 'wacht';
function Firewall({ begin, f, alle, directie, herlaad, weg }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState(begin || 'overzicht');
  const [pakketten, setPakketten] = useState([]);   // gemaakte VPN-pakketten (inline config alleen hier, tot je hem sluit)
  const laad = (vers) => api('pf.status', { id: f.id, vers }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  const [opdrachten, volg, wegOpdracht] = useOpdrachten(() => { laad(false); herlaad(); });
  const wasBezig = useRef(false);
  useEffect(() => { if (wasBezig.current && d && !bezig(d)) herlaad(); wasBezig.current = bezig(d); }, [d]);
  useEffect(() => { laad(false); }, [f.id]);
  useEffect(() => { if (!bezig(d)) return undefined; const t = setTimeout(() => laad(false), 4000); return () => clearTimeout(t); }, [d]);
  if (!d) return <Loading />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const fw = d.firewall;
  const st = d.stand;
  const doe = async (body, label, opts = {}) => {
    const r = await act('pf.actie', { id: f.id, ...body }, { msg: 'Versturen naar de server...' });
    if (r) volg(r.job, label, opts.klaar);
    return r;
  };
  const props = { exe: d.exe, pakketten, setPakketten, f: fw, setup: d.setup, st, doe, volg, directie, laad, alle: (alle || []).filter((x) => x.state === 'gekoppeld') };
  return (<>
    <div className="card pf-kop">
      <div className="pf-kop-t">
        <h3><Shield size={18} /> {fw.name} <span className="hint" style={{ fontWeight: 400 }}>{fw.companyName}</span></h3>
        <div className="hint" style={{ margin: 0 }}>{fw.scheme || 'https'}://{fw.address}:{fw.port} · via {fw.deviceName} (Datto){fw.version ? ` · pfSense ${fw.version}` : ''}{st?.at ? ` · stand ${st.at}` : ''}{fw.lastBackup ? ` · back-up ${fw.lastBackup}` : ''}</div>
      </div>
      <div className="pf-kop-a">
        {d.busy && <span className="pf-bezig"><RefreshCw size={13} className="spin-ic" /> wordt bijgewerkt via Datto...</span>}
        {fw.state === 'gekoppeld' && <Btn s icon={RefreshCw} disabled={d.busy} onClick={() => laad(true)}>Vernieuwen</Btn>}
      </div>
    </div>
    <OpdrachtBalk lijst={opdrachten} weg={wegOpdracht} />
    {fw.update?.plan?.loopt && tab !== 'update' && <Msg kind="info"><div className="dty-balk"><span><b>{fw.update.plan.state === 'gepland' ? `Update naar ${fw.update.plan.versie} gepland op ${fw.update.plan.when}` : `Update naar ${fw.update.plan.versie} loopt`}</b>{fw.update.plan.state === 'gepland' ? '' : `: ${fw.update.plan.tekst}`}</span><Btn s onClick={() => setTab('update')}>Bekijken</Btn></div></Msg>}
    {pakketten.map((p) => <PakketKlaar key={p.id} p={p} weg={() => setPakketten((l) => l.filter((x) => x.id !== p.id))} />)}
    {fw.scriptOud && fw.scheme === 'http' && <Msg kind="warn"><div className="dty-balk"><span><b>Back-up, bijwerken en wijzigen kunnen hier nog niet.</b> In Datto RMM staat nog het oude script. Kopieer het nieuwe, open in Datto het bestaande component Justdata pfSense (Edit), vervang het hele script en klik op Save. Maak daarna hier een back-up: lukt die, dan verdwijnt deze melding.</span><Btn s onClick={kopieerScript}>Script kopiëren</Btn></div></Msg>}
    {!!fw.klokMarge && <Msg kind="warn">De klok van {fw.deviceName} loopt voor. De app houdt er rekening mee en werkt gewoon, maar zet de datum en tijd van die server goed (aanmelden en certificaten hebben daar ook last van).</Msg>}
    {d.job?.state === 'fout' && <Msg kind="warn">Laatste opvraging mislukt: {d.job.error}</Msg>}
    {fw.state !== 'gekoppeld' ? (directie ? <Koppelen key={`${fw.scheme}${fw.address}${fw.port}`} f={fw} setup={d.setup} volg={volg} weg={weg} herlaad={() => { laad(false); herlaad(); }} /> : <Msg kind="info">Deze firewall is nog niet gekoppeld. De directie maakt de koppeling af.</Msg>) : !st ? <Loading text="Eerste stand ophalen via Datto (30-90 s)..." /> : (<>
      {Object.keys(st.errors || {}).length > 0 && <Msg kind="warn">Niet alles kon worden gelezen: {Object.entries(st.errors).map(([k, v]) => `${k}: ${v}`).join(' · ')}</Msg>}
      <SubNav value={tab} onChange={setTab} items={[['overzicht', 'Overzicht'], ['dhcp', `DHCP (${(st.leases || []).length})`], ['firewall', `Firewall (${(st.rules || []).length})`],
        ['nat', `NAT (${(st.nat || []).length})`], ['vpn', `OpenVPN (${(st.users || []).filter((u) => u.name !== 'admin').length})`], ['diensten', 'Diensten'], ['update', fw.update?.beste && !fw.update.plan?.loopt ? 'Update (nieuw)' : 'Update'], ['backup', "Back-ups"],
        directie && ['instellingen', 'Instellingen']]} />
      {tab === 'overzicht' ? <Overzicht {...props} /> : tab === 'dhcp' ? <Dhcp {...props} /> : tab === 'firewall' ? <Regels {...props} />
        : tab === 'nat' ? <Nat {...props} /> : tab === 'vpn' ? <Vpn {...props} /> : tab === 'diensten' ? <Diensten {...props} />
          : tab === 'update' ? <Bijwerken {...props} /> : tab === 'backup' ? <Backups {...props} /> : <Instellingen {...props} herlaad={herlaad} weg={weg} />}
    </>)}
  </>);
}

function Overzicht({ st }) {
  const meter = (l, v) => <div className="pf-meter"><span>{l}</span><div><i className={`k-${KLEUR(v)}`} style={{ width: `${Math.min(100, +v || 0)}%` }} /></div><b>{pct(v)}</b></div>;
  return (<>
    <Card title="Systeem" icon={Server}>
      <div className="pf-twee">
        <div>
          <div className="un-regel"><span>Versie</span><b>{st.version || '-'}{st.patch && st.patch !== '0' ? ` p${st.patch}` : ''}</b></div>
          <div className="un-regel"><span>Platform</span><b>{st.platform || '-'}{st.cpuModel ? ` · ${st.cpuModel}` : ''}{st.cpuCount ? ` (${st.cpuCount} kernen)` : ''}</b></div>
          <div className="un-regel"><span>Aan sinds</span><b>{st.uptime || '-'}</b></div>
          {st.temp != null && <div className="un-regel"><span>Temperatuur</span><b>{st.temp} °C</b></div>}
          <div className="un-regel"><span>Uitgevoerd via</span><b>{st.server || '-'}</b></div>
        </div>
        <div>{meter('Processor', st.cpu)}{meter('Geheugen', st.mem)}{meter('Schijf', st.disk)}{st.swap != null && meter('Swap', st.swap)}</div>
      </div>
    </Card>
    <Card title="Internet (gateways)" icon={Network}>
      {(st.gateways || []).length ? <div className="un-tabel"><div className="un-th pf-g"><span>Gateway</span><span>Adres</span><span>Controle-IP</span><span>Vertraging</span><span>Verlies</span><span>Status</span></div>
        {st.gateways.map((g) => <div key={g.name} className="un-tr pf-g"><span><b>{g.name}</b></span><span>{g.ip || '-'}</span><span>{g.monitor || '-'}</span><span>{g.delay || '-'}</span><span>{g.loss || '-'}</span>
          <span><Chip k={{ ok: 'g', info: 'mu', warn: 'o', err: 'r' }[g.check] || 'mu'}>{{ ok: 'online', info: 'ping zonder antwoord', warn: 'antwoordt niet', err: 'geen verbinding' }[g.check] || g.status}</Chip></span>
          {g.note && <small className="hint" style={{ gridColumn: '1 / -1' }}>{g.note}</small>}</div>)}</div> : <div className="hint">Geen gateways gelezen.</div>}
    </Card>
    <Card title="Interfaces en VLAN's" icon={Network}>
      <div className="un-tabel"><div className="un-th pf-i"><span>Interface</span><span>Poort</span><span>Adres</span><span>VLAN</span><span>Snelheid</span><span>Status</span></div>
        {(st.interfaces || []).map((i) => <div key={i.id} className="un-tr pf-i"><span><b>{i.name}</b> <small className="hint">{i.id}</small></span><span>{i.if || '-'}</span>
          <span>{i.ip ? `${i.ip}/${i.subnet}` : i.type || '-'}{i.gateway ? <small> gw {i.gateway}</small> : ''}</span><span>{i.vlan || (st.vlans || []).find((x) => x.if === i.if)?.tag || '-'}</span>
          <span>{i.media || '-'}</span><span>{String(i.status).toLowerCase() === 'up' ? <Chip k="g">up</Chip> : <Chip k="mu">{i.status || '-'}</Chip>}</span></div>)}</div>
    </Card>
    {((st.vpn?.ipsec || []).length > 0 || (st.vpn?.wireguard || []).length > 0 || (st.vpn?.openvpnClients || []).length > 0) && (
      <Card title="Site-to-site VPN" icon={Lock}>
        {(st.vpn.ipsec || []).map((x) => <div key={x.name} className="un-regel"><span>IPsec {x.name} ({x.remote})</span><b>{String(x.state).toUpperCase() === 'ESTABLISHED' ? <Chip k="g">verbonden · {x.child} tunnels</Chip> : <Chip k="r">{x.state || 'niet verbonden'}</Chip>}</b></div>)}
        {(st.vpn.openvpnClients || []).map((x) => <div key={x.name} className="un-regel"><span>OpenVPN-client {x.name}</span><b>{x.status}</b></div>)}
        {(st.vpn.wireguard || []).map((x) => <div key={x.name} className="un-regel"><span>WireGuard {x.name}{x.descr ? ` (${x.descr})` : ''}</span><b>{x.enabled ? `aan · poort ${x.port}` : 'uit'}</b></div>)}
      </Card>)}
  </>);
}

// ---------------------------------------------------------------- DHCP: verbonden apparaten en vaste adressen
function Dhcp({ st, doe }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [vsel, setVsel] = useState([]);
  const ifn = (id) => (st.interfaces || []).find((i) => i.id === id)?.name || id;
  const leases = (st.leases || []).filter((l) => !q || `${l.hostname} ${l.ip} ${l.mac} ${ifn(l.iface)}`.toLowerCase().includes(q.toLowerCase()));
  const vast = (st.dhcp || []).flatMap((d) => (d.static || []).map((m) => ({ ...m, iface: d.iface, key: `${d.iface}|${m.id}` })));
  const vastZelfde = async () => {
    const items = leases.filter((l) => sel.includes(l.mac) && !l.static).map((l) => ({ iface: l.iface, mac: l.mac, ip: l.ip, hostname: l.hostname }));
    if (!items.length) { toast('Deze apparaten hebben al een vast adres.', 'o'); return; }
    const binnen = items.filter((x) => { const d = (st.dhcp || []).find((y) => y.iface === x.iface); return d && d.from && ipNr(x.ip) >= ipNr(d.from) && ipNr(x.ip) <= ipNr(d.to); });
    if (binnen.length) { toast(`${binnen.map((x) => x.hostname || x.ip).join(', ')} zit(ten) in de DHCP-reeks; geef die een adres buiten de reeks via 'Vast adres...'.`, 'o'); return; }
    if (await ask(`Huidig adres vastzetten voor ${items.length} apparaat/apparaten?\n\n${items.map((x) => `• ${x.hostname || x.mac}: ${x.ip}`).join('\n')}`, 'Vastzetten')) {
      doe({ soort: 'dhcp.vast', items }, `Vast adres voor ${items.length} apparaat/apparaten`); setSel([]);
    }
  };
  const vastKiezen = (l) => openModal((close) => <VastVenster l={l} st={st} close={close} />).then((x) => x && doe({ soort: 'dhcp.vast', items: [x] }, `Vast adres ${x.ip} voor ${x.hostname || x.mac}`));
  const weg = async () => {
    const items = vast.filter((m) => vsel.includes(m.key)).map((m) => ({ iface: m.iface, id: m.id, mac: m.mac, label: m.hostname || m.ip }));
    if (await ask(`${items.length} vaste toewijzing(en) weghalen?\n\n${items.map((x) => `• ${x.label}`).join('\n')}\n\nDe apparaten krijgen bij de volgende verlenging een adres uit de DHCP-reeks.`, 'Weghalen', true)) {
      doe({ soort: 'dhcp.weg', items }, `${items.length} vaste toewijzing(en) weghalen`); setVsel([]);
    }
  };
  return (<>
    <Card title="Verbonden apparaten (DHCP)" icon={Network}>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, IP- of MAC-adres..." />
      <div className="bulkbalk un-bulk">
        <AllesVink ids={leases.map((l) => l.mac)} value={sel} onChange={setSel} label={sel.length ? `${sel.length} gekozen` : 'Alles selecteren'} />
        {sel.length > 0 ? <Btn s icon={Lock} onClick={vastZelfde}>Huidig adres vastzetten</Btn> : <span className="hint" style={{ margin: 0 }}>Vink apparaten aan om hun adres in bulk vast te zetten, of kies 'Vast adres...' per apparaat.</span>}
      </div>
      <div className="un-tabel">
        <div className="un-th pf-l"><span /><span>Naam</span><span>IP-adres</span><span>MAC-adres</span><span>Netwerk</span><span>Status</span><span /></div>
        {leases.map((l) => (
          <div key={`${l.mac}${l.ip}`} className="un-tr pf-l"><span><input type="checkbox" checked={sel.includes(l.mac)} onChange={(e) => setSel(e.target.checked ? [...sel, l.mac] : sel.filter((x) => x !== l.mac))} /></span>
            <span><b>{l.hostname || '-'}</b>{l.static && <Chip k="b">vast</Chip>}</span><span>{l.ip}</span><span>{l.mac}</span><span>{ifn(l.iface)}</span>
            <span>{l.online ? <Chip k="g">online</Chip> : <Chip k="mu">offline</Chip>}</span>
            <span>{!l.static && <Btn s onClick={() => vastKiezen(l)}>Vast adres...</Btn>}</span></div>))}
      </div>
    </Card>
    <Card title={`Vaste adressen (${vast.length})`} icon={Lock}>
      {vast.length > 0 && <div className="bulkbalk un-bulk"><AllesVink ids={vast.map((m) => m.key)} value={vsel} onChange={setVsel} label={vsel.length ? `${vsel.length} gekozen` : 'Alles selecteren'} />{vsel.length > 0 && <Btn s v="d" icon={Trash2} onClick={weg}>Weghalen</Btn>}</div>}
      <div className="un-tabel">
        <div className="un-th pf-l"><span /><span>Naam</span><span>IP-adres</span><span>MAC-adres</span><span>Netwerk</span><span>Omschrijving</span><span /></div>
        {vast.map((m) => <div key={m.key} className="un-tr pf-l"><span><input type="checkbox" checked={vsel.includes(m.key)} onChange={(e) => setVsel(e.target.checked ? [...vsel, m.key] : vsel.filter((x) => x !== m.key))} /></span>
          <span><b>{m.hostname || '-'}</b></span><span>{m.ip}</span><span>{m.mac}</span><span>{ifn(m.iface)}</span><span>{m.descr || ''}</span><span /></div>)}
      </div>
      <div className="hint">DHCP-reeksen: {(st.dhcp || []).filter((x) => x.enable).map((x) => `${ifn(x.iface)} ${x.from} - ${x.to}`).join(' · ') || '-'}</div>
    </Card>
  </>);
}
const ipNr = (ip) => String(ip || '').split('.').reduce((n, x) => n * 256 + (+x || 0), 0);

function VastVenster({ l, st, close }) {
  const d = (st.dhcp || []).find((x) => x.iface === l.iface);
  const [v, setV] = useState({ ip: '', hostname: l.hostname || '', descr: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (<>
    <h3>Vast adres voor {l.hostname || l.mac}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Nu {l.ip} op {l.iface}. {d?.from ? `Kies een adres buiten de DHCP-reeks (${d.from} - ${d.to}).` : ''} Het nieuwe adres geldt als het apparaat zijn adres verlengt (of na opnieuw verbinden).</div>
    <div className="pf-velden">
      <span><label className="f">IP-adres</label><input autoFocus value={v.ip} onChange={z('ip')} placeholder={l.ip} /></span>
      <span><label className="f">Naam</label><input value={v.hostname} onChange={z('hostname')} /></span>
    </div>
    <label className="f">Omschrijving</label><input value={v.descr} onChange={z('descr')} placeholder="bijv. SQL-server ERP" />
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!/^(\d{1,3}\.){3}\d{1,3}$/.test(v.ip.trim())} onClick={() => close({ iface: l.iface, mac: l.mac, ip: v.ip.trim(), hostname: v.hostname, descr: v.descr })}>Vastzetten</Btn></div>
  </>);
}

// ---------------------------------------------------------------- firewallregels: inzien, nieuw, bewerken, kopieren (ook naar een andere pfSense), verwijderen
const REGEL_ACTIE = { pass: ['g', 'toestaan'], block: ['r', 'blokkeren'], reject: ['o', 'weigeren'] };
const regelNaam = (r) => r.descr || `${r.src} -> ${r.dst}`;

function Regels({ f, st, doe, volg, alle }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const lijst = st.rules || [];
  const ifn = (id) => String(id || '').split(', ').map((x) => (st.interfaces || []).find((i) => i.id === x)?.name || x).join(', ');
  const zicht = lijst.filter((r) => !q || `${r.descr} ${r.src} ${r.dst} ${r.dstPort || ''} ${ifn(r.iface)}`.toLowerCase().includes(q.toLowerCase()));
  const gekozen = lijst.filter((r) => sel.includes(r.id));
  const venster = async (soort, r) => {
    const v = await openModal((close) => <RegelVenster soort={soort} r={r} st={st} f={f} alle={alle} close={close} />, { wide: true });
    if (!v) return;
    const naam = regelNaam(v.regel);
    setSel([]);   // regelnummers kunnen verschuiven
    if (soort === 'wijzig') { doe({ soort: 'regel.wijzig', ruleId: r.id, regel: v.regel, plek: v.plek }, `Firewallregel '${naam}' wijzigen`); return; }
    if (v.doel === f.id) { doe({ soort: 'regel.nieuw', regel: v.regel, plek: v.plek }, `Firewallregel '${naam}' aanmaken`); return; }
    const naar = alle.find((x) => x.id === v.doel);
    const res = await act('pf.actie', { id: v.doel, soort: 'regel.nieuw', regel: v.regel }, { msg: 'Versturen naar de server...' });
    if (res) volg(res.job, `Firewallregel '${naam}' naar ${naar?.companyName} - ${naar?.name}`);
  };
  const zet = async (uit) => {
    if (await ask(`${gekozen.length} regel(s) ${uit ? 'uitzetten' : 'aanzetten'} en direct toepassen?\n\n${gekozen.map((r) => `• ${regelNaam(r)}`).join('\n')}${uit ? '\n\nVerkeer dat via deze regels liep, stopt direct.' : ''}`, uit ? 'Uitzetten' : 'Aanzetten', uit)) {
      doe({ soort: 'regel', items: gekozen.map((r) => r.id), disabled: uit, labels: gekozen.map(regelNaam) }, `${gekozen.length} regel(s) ${uit ? 'uit' : 'aan'}`); setSel([]);
    }
  };
  const weg = async (rs) => {
    const nat = rs.filter((r) => r.assoc).length;
    if (await ask(`${rs.length} firewallregel(s) verwijderen en direct toepassen?\n\n${rs.map((r) => `• ${ifn(r.iface)}: ${regelNaam(r)} (${REGEL_ACTIE[r.type]?.[1] || r.type}, ${r.src} -> ${r.dst}${r.dstPort ? ` poort ${r.dstPort}` : ''})`).join('\n')}${nat ? `\n\nLet op: ${nat} hiervan hoort bij een port forward. Die port forward werkt zonder deze regel niet meer.` : ''}\n\nDit kan niet ongedaan worden gemaakt. Twijfel je, zet de regel dan eerst uit.`, 'Verwijderen', true)) {
      doe({ soort: 'regel.weg', items: rs.map((r) => r.id), labels: rs.map(regelNaam) }, `${rs.length} firewallregel(s) verwijderen`); setSel([]);
    }
  };
  const groepen = Object.entries(zicht.reduce((g, r) => { (g[r.floating ? 'Floating' : ifn(r.iface)] ||= []).push(r); return g; }, {}));
  return (
    <Card title="Firewallregels" icon={ShieldCheck} right={<Btn icon={Plus} onClick={() => venster('nieuw', null)}>Nieuwe regel</Btn>}>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op omschrijving, adres of poort..." />
      <div className="bulkbalk un-bulk">
        <AllesVink ids={zicht.map((r) => r.id)} value={sel} onChange={setSel} label={sel.length ? `${sel.length} gekozen` : 'Alles selecteren'} />
        {sel.length > 0 ? <><Btn s icon={CheckCircle2} onClick={() => zet(false)}>Aanzetten</Btn><Btn s icon={Ban} onClick={() => zet(true)}>Uitzetten</Btn><Btn s v="d" icon={Trash2} onClick={() => weg(gekozen)}>Verwijderen</Btn></>
          : <span className="hint" style={{ margin: 0 }}>Per interface geldt de bovenste regel die past. Alles wordt direct toegepast.</span>}
      </div>
      {groepen.map(([g, rs]) => (
        <div key={g} style={{ marginTop: 6 }}>
          {g && <div className="pf-groep">{g}</div>}
          <div className="un-tabel">
            <div className="un-th pf-r"><span /><span>Omschrijving</span><span>Actie</span><span>Bron</span><span>Bestemming</span><span>Poort</span><span>Status</span><span /></div>
            {rs.map((r) => (
              <div key={r.id} className={`un-tr pf-r${r.disabled ? ' uit' : ''}`}>
                <span><input type="checkbox" checked={sel.includes(r.id)} onChange={(e) => setSel(e.target.checked ? [...sel, r.id] : sel.filter((x) => x !== r.id))} /></span>
                <span><b>{r.descr || '(geen omschrijving)'}</b>{r.assoc && <small>hoort bij een port forward</small>}</span>
                <span><Chip k={REGEL_ACTIE[r.type]?.[0] || 'o'}>{REGEL_ACTIE[r.type]?.[1] || r.type}</Chip></span><span>{r.src}</span><span>{r.dst}</span><span>{r.proto}{r.dstPort ? ` ${r.dstPort}` : ''}</span>
                <span>{r.disabled ? <Chip k="mu">uit</Chip> : <Chip k="g">aan</Chip>}</span>
                <span className="pf-knoppen"><Btn s onClick={() => venster('wijzig', r)}>Bewerken</Btn><Btn s onClick={() => venster('kopie', r)}>Kopiëren</Btn><Btn s v="d" icon={Trash2} title="Verwijderen" onClick={() => weg([r])} /></span></div>))}
          </div>
        </div>))}
      {!zicht.length && <div className="hint">Geen firewallregels.</div>}
    </Card>);
}

const PROTOCOLLEN = [['any', 'alles'], ['tcp', 'TCP'], ['udp', 'UDP'], ['tcp/udp', 'TCP/UDP'], ['icmp', 'ICMP (ping)'], ['esp', 'ESP'], ['ah', 'AH'], ['gre', 'GRE'], ['igmp', 'IGMP']];

function RegelVenster({ soort, r, st, f, alle, close }) {
  const ifs = (st.interfaces || []).filter((i) => i.id).map((i) => [i.id, i.name]);
  (st.rules || []).forEach((x) => { if (!x.floating && x.iface && !ifs.some(([id]) => id === x.iface)) ifs.push([x.iface, x.iface]); });   // bijv. openvpn of een groep
  const [v, setV] = useState({ type: r?.type || 'pass', iface: r?.iface || 'wan', ipv: r?.ipv || 'inet', proto: r?.proto || 'tcp', src: r?.src || 'any', srcPort: r?.srcPort || '', dst: r?.dst || (r ? 'any' : 'wan:ip'),
    dstPort: r?.dstPort || '', descr: soort === 'kopie' ? `${r?.descr || ''} (kopie)`.trim() : r?.descr || '', disabled: !!r?.disabled, log: !!r?.log, ...(soort === 'kopie' ? { gw: r?.gw || '', sched: r?.sched || '' } : {}) });
  const [doel, setDoel] = useState(f.id);
  const [plek, setPlek] = useState('');
  const z = (k) => (e) => setV({ ...v, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const hier = doel === f.id;
  const poorten = ['tcp', 'udp', 'tcp/udp'].includes(v.proto);
  const poortOk = (x) => !String(x).trim() || /^\d{1,5}(\s*[:-]\s*\d{1,5})?$|^[A-Za-z_][A-Za-z0-9_]{0,31}$/.test(String(x).trim());
  const ok = v.iface && v.src.trim() && v.dst.trim() && (!poorten || (poortOk(v.srcPort) && poortOk(v.dstPort)));
  const buren = (st.rules || []).filter((x) => x.iface === v.iface && !x.floating && x.id !== (soort === 'wijzig' ? r.id : null));
  const alles = v.src.trim() === 'any' && !v.disabled;
  return (<>
    <h3>{soort === 'wijzig' ? 'Firewallregel bewerken' : soort === 'kopie' ? 'Firewallregel kopiëren' : 'Nieuwe firewallregel'}</h3>
    <div className="hint" style={{ marginTop: 0 }}>De regel geldt voor verkeer dat binnenkomt op de gekozen interface. Wordt direct toegepast op de pfSense.</div>
    {soort === 'kopie' && alle.length > 1 && (<><label className="f">Op firewall</label>
      <select value={doel} onChange={(e) => { setDoel(e.target.value); setPlek(''); }}>{alle.map((x) => <option key={x.id} value={x.id}>{x.companyName} - {x.name}{x.id === f.id ? ' (deze)' : ''}</option>)}</select></>)}
    <datalist id="pf-adressen"><option value="any">alles</option>{ifs.flatMap(([id, n]) => [<option key={id} value={id}>{n}: heel het netwerk</option>, <option key={`${id}:ip`} value={`${id}:ip`}>{n}: adres van de pfSense</option>])}
      <option value="(self)">alle adressen van de pfSense</option>{(st.aliases || []).filter((a) => !/port/.test(a.type || '')).map((a) => <option key={a.name} value={a.name}>alias{a.descr ? `: ${a.descr}` : ''}</option>)}</datalist>
    <datalist id="pf-poorten">{[['443', 'HTTPS'], ['80', 'HTTP'], ['3389', 'RDP'], ['1194', 'OpenVPN'], ['53', 'DNS'], ['25', 'SMTP'], ['22', 'SSH']].map(([p, n]) => <option key={p} value={p}>{n}</option>)}{(st.aliases || []).filter((a) => /port/.test(a.type || '')).map((a) => <option key={a.name} value={a.name}>alias</option>)}</datalist>
    <div className="pf-velden">
      <span><label className="f">Omschrijving</label><input autoFocus value={v.descr} onChange={z('descr')} placeholder="bijv. Beheer vanaf kantoor" /></span>
      <span><label className="f">Actie</label><select value={v.type} onChange={z('type')}><option value="pass">Toestaan</option><option value="block">Blokkeren (stil)</option><option value="reject">Weigeren (met antwoord)</option></select></span>
      <span><label className="f">Interface</label>{r?.floating && soort === 'wijzig' ? <input disabled value={`Floating: ${v.iface}`} /> : hier ? <select value={v.iface} onChange={(e) => { setV({ ...v, iface: e.target.value }); setPlek(''); }}>{ifs.map(([id, n]) => <option key={id} value={id}>{n} ({id})</option>)}</select> : <input value={v.iface} onChange={z('iface')} />}</span>
      <span><label className="f">Protocol</label><select value={v.proto} onChange={z('proto')}>{PROTOCOLLEN.map(([k, l]) => <option key={k} value={k}>{l}</option>)}{!PROTOCOLLEN.some(([k]) => k === v.proto) && <option value={v.proto}>{v.proto}</option>}</select></span>
      <span><label className="f">Bron</label><input list="pf-adressen" value={v.src} onChange={z('src')} placeholder="any, IP, netwerk of alias" /></span>
      <span><label className="f">Bronpoort</label><input list="pf-poorten" disabled={!poorten} value={poorten ? v.srcPort : ''} onChange={z('srcPort')} placeholder="alle (bijna altijd goed)" /></span>
      <span><label className="f">Bestemming</label><input list="pf-adressen" value={v.dst} onChange={z('dst')} placeholder="any, IP, netwerk, alias of interface" /></span>
      <span><label className="f">Poort van de bestemming</label><input list="pf-poorten" disabled={!poorten} value={poorten ? v.dstPort : ''} onChange={z('dstPort')} placeholder="443, 8000:8010 of leeg = alle" /></span>
      <span><label className="f">IP-versie</label><select value={v.ipv} onChange={z('ipv')}><option value="inet">IPv4</option><option value="inet6">IPv6</option><option value="inet46">IPv4 en IPv6</option></select></span>
      {hier && !(r?.floating && soort === 'wijzig') && <span><label className="f">Plek in de lijst</label><select value={plek} onChange={(e) => setPlek(e.target.value)}>
        <option value="">{soort === 'wijzig' ? 'Niet wijzigen' : 'Onderaan'}</option>{buren.length > 0 && <option value="boven">Bovenaan</option>}{soort === 'wijzig' && buren.length > 0 && <option value="onder">Onderaan</option>}
        {buren.slice(1).map((x) => <option key={x.id} value={x.id}>Boven: {regelNaam(x)}</option>)}</select></span>}
    </div>
    <label className="pf-vink"><input type="checkbox" checked={!v.disabled} onChange={(e) => setV({ ...v, disabled: !e.target.checked })} /> Aan</label>
    <label className="pf-vink"><input type="checkbox" checked={v.log} onChange={z('log')} /> Verkeer dat past in het logboek van pfSense zetten</label>
    {soort === 'wijzig' && r.assoc && <Msg kind="warn">Deze regel hoort bij een port forward. Wijzig je die port forward later, dan zet pfSense bron, bestemming en poort van deze regel weer gelijk.</Msg>}
    {soort === 'kopie' && !hier && <Msg kind="info">Interface, adressen en aliassen moeten op de andere firewall ook bestaan. De regel komt daar onderaan.</Msg>}
    {v.iface === 'wan' && v.type === 'pass' && alles && (v.proto === 'any' || (poorten && !String(v.dstPort).trim()) || /^(3389|22|445|1433|3306|80)$/.test(String(v.dstPort).trim())) && <Msg kind="warn">Dit staat open voor heel internet. Beperk de bron tot vaste IP-adressen of een alias.</Msg>}
    {v.iface !== 'wan' && v.type !== 'pass' && !v.disabled && ['any', v.iface, `${v.iface}:ip`, '(self)'].includes(v.dst.trim()) && <Msg kind="warn">Dit kan ook de verbinding van de server met de pfSense blokkeren. De app kan de regel dan niet meer terugdraaien.</Msg>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!ok} onClick={() => close({ doel, plek, regel: { ...v, ...(hier ? {} : { gw: '', sched: '' }), src: v.src.trim(), dst: v.dst.trim(), srcPort: poorten ? String(v.srcPort).trim() : '', dstPort: poorten ? String(v.dstPort).trim() : '' } })}>{soort === 'wijzig' ? 'Opslaan en toepassen' : 'Aanmaken en toepassen'}</Btn></div>
  </>);
}

// ---------------------------------------------------------------- port forwards: inzien, nieuw, bewerken, kopieren (ook naar een andere pfSense), verwijderen
function Nat({ f, st, doe, volg, alle }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const lijst = st.nat || [];
  const ifn = (id) => (st.interfaces || []).find((i) => i.id === id)?.name || id;
  const zicht = lijst.filter((r) => !q || `${r.descr} ${r.src} ${r.port} ${r.target} ${r.localPort} ${ifn(r.iface)}`.toLowerCase().includes(q.toLowerCase()));
  const gekozen = lijst.filter((r) => sel.includes(r.id));
  const venster = async (soort, r) => {
    const v = await openModal((close) => <NatVenster soort={soort} r={r} st={st} f={f} alle={alle} close={close} />, { wide: true });
    if (!v) return;
    if (soort === 'wijzig') { doe({ soort: 'nat.wijzig', natId: r.id, nat: v.nat }, `Port forward '${v.nat.descr || v.nat.port}' wijzigen`); return; }
    if (v.doel === f.id) { doe({ soort: 'nat.nieuw', nat: v.nat }, `Port forward '${v.nat.descr || v.nat.port}' aanmaken`); return; }
    const naar = alle.find((x) => x.id === v.doel);
    const res = await act('pf.actie', { id: v.doel, soort: 'nat.nieuw', nat: v.nat }, { msg: 'Versturen naar de server...' });
    if (res) volg(res.job, `Port forward '${v.nat.descr || v.nat.port}' naar ${naar?.companyName} - ${naar?.name}`);
  };
  const zet = async (uit) => {
    if (await ask(`${gekozen.length} port forward(s) ${uit ? 'uitzetten' : 'aanzetten'} en direct toepassen?\n\n${gekozen.map((r) => `• ${r.descr || r.port}`).join('\n')}`, uit ? 'Uitzetten' : 'Aanzetten', uit)) {
      doe({ soort: 'nat', items: gekozen.map((r) => r.id), disabled: uit, labels: gekozen.map((r) => r.descr || r.id) }, `${gekozen.length} port forward(s) ${uit ? 'uit' : 'aan'}`); setSel([]);
    }
  };
  const weg = async (rs) => {
    if (await ask(`${rs.length} port forward(s) verwijderen en direct toepassen?\n\n${rs.map((r) => `• ${r.descr || '(geen omschrijving)'}: ${r.proto} ${r.port} -> ${r.target}:${r.localPort}`).join('\n')}\n\nVerkeer via deze poorten stopt direct. De bijbehorende firewallregels blijven staan (verwijder die zo nodig onder Firewall).`, 'Verwijderen', true)) {
      doe({ soort: 'nat.weg', items: rs.map((r) => r.id), labels: rs.map((r) => r.descr || r.port) }, `${rs.length} port forward(s) verwijderen`); setSel([]);
    }
  };
  return (
    <Card title="Port forwards (NAT)" icon={ShieldCheck} right={<Btn icon={Plus} onClick={() => venster('nieuw', null)}>Nieuwe port forward</Btn>}>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op omschrijving, poort of intern adres..." />
      <div className="bulkbalk un-bulk">
        <AllesVink ids={zicht.map((r) => r.id)} value={sel} onChange={setSel} label={sel.length ? `${sel.length} gekozen` : 'Alles selecteren'} />
        {sel.length > 0 ? <><Btn s icon={CheckCircle2} onClick={() => zet(false)}>Aanzetten</Btn><Btn s icon={Ban} onClick={() => zet(true)}>Uitzetten</Btn><Btn s v="d" icon={Trash2} onClick={() => weg(gekozen)}>Verwijderen</Btn></>
          : <span className="hint" style={{ margin: 0 }}>Bewerken, kopiëren (ook naar een andere pfSense) of verwijderen per regel; aan/uit en verwijderen ook in bulk. Alles wordt direct toegepast.</span>}
      </div>
      <div className="un-tabel">
        <div className="un-th pf-n"><span /><span>Omschrijving</span><span>Interface</span><span>Poort extern</span><span>Naar</span><span>Bron</span><span>Status</span><span /></div>
        {zicht.map((r) => (
          <div key={r.id} className={`un-tr pf-n${r.disabled ? ' uit' : ''}`}>
            <span><input type="checkbox" checked={sel.includes(r.id)} onChange={(e) => setSel(e.target.checked ? [...sel, r.id] : sel.filter((x) => x !== r.id))} /></span>
            <span><b>{r.descr || '(geen omschrijving)'}</b></span><span>{ifn(r.iface)}</span><span>{r.proto} {r.port}</span><span>{r.target}:{r.localPort}</span><span>{r.src}</span>
            <span>{r.disabled ? <Chip k="mu">uit</Chip> : <Chip k="g">aan</Chip>}</span>
            <span className="pf-knoppen"><Btn s onClick={() => venster('wijzig', r)}>Bewerken</Btn><Btn s onClick={() => venster('kopie', r)}>Kopiëren</Btn><Btn s v="d" icon={Trash2} onClick={() => weg([r])} /></span>
          </div>))}
        {!zicht.length && <div className="hint">Geen port forwards.</div>}
      </div>
    </Card>);
}

function NatVenster({ soort, r, st, f, alle, close }) {
  const ifs = (st.interfaces || []).filter((i) => i.id);
  const [v, setV] = useState({ iface: r?.iface || 'wan', proto: r?.proto || 'tcp', src: r?.srcRaw || (r?.src === 'any' ? 'any' : r?.src) || 'any', port: r?.port || '', target: r?.target || '',
    localPort: r?.localPort || '', descr: soort === 'kopie' ? `${r?.descr || ''} (kopie)`.trim() : r?.descr || '', disabled: !!r?.disabled, rule: true });
  const [doel, setDoel] = useState(f.id);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const poortOk = (x) => /^\d{1,5}(:\d{1,5})?$|^[A-Za-z_][A-Za-z0-9_]{0,31}$/.test(String(x).trim());
  const ok = poortOk(v.port) && (!v.localPort || poortOk(v.localPort)) && v.target.trim();
  const dubbel = soort !== 'wijzig' && doel === f.id && (st.nat || []).find((x) => x.iface === v.iface && String(x.port) === v.port.trim() && x.proto === v.proto);
  return (<>
    <h3>{soort === 'wijzig' ? 'Port forward bewerken' : soort === 'kopie' ? 'Port forward kopiëren' : 'Nieuwe port forward'}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Verkeer van buiten op de externe poort gaat naar het interne adres. Wordt direct toegepast op de pfSense.</div>
    {soort === 'kopie' && alle.length > 1 && (<><label className="f">Op firewall</label>
      <select value={doel} onChange={(e) => setDoel(e.target.value)}>{alle.map((x) => <option key={x.id} value={x.id}>{x.companyName} - {x.name}{x.id === f.id ? ' (deze)' : ''}</option>)}</select></>)}
    <div className="pf-velden">
      <span><label className="f">Omschrijving</label><input autoFocus value={v.descr} onChange={z('descr')} placeholder="bijv. RDP Gateway" /></span>
      <span><label className="f">Interface</label>{doel === f.id ? <select value={v.iface} onChange={z('iface')}>{ifs.map((i) => <option key={i.id} value={i.id}>{i.name} ({i.id})</option>)}</select> : <input value={v.iface} onChange={z('iface')} />}</span>
      <span><label className="f">Protocol</label><select value={v.proto} onChange={z('proto')}>{['tcp', 'udp', 'tcp/udp'].map((x) => <option key={x}>{x}</option>)}</select></span>
      <span><label className="f">Externe poort</label><input value={v.port} onChange={z('port')} placeholder="443 of 8000:8010" /></span>
      <span><label className="f">Intern adres</label><input value={v.target} onChange={z('target')} placeholder="192.168.10.22 of alias" /></span>
      <span><label className="f">Interne poort</label><input value={v.localPort} onChange={z('localPort')} placeholder={v.port || 'zelfde'} /></span>
      <span><label className="f">Alleen vanaf (bron)</label><input value={v.src} onChange={z('src')} placeholder="any, IP, netwerk of alias" /></span>
    </div>
    <label className="pf-vink"><input type="checkbox" checked={!v.disabled} onChange={(e) => setV({ ...v, disabled: !e.target.checked })} /> Aan</label>
    {soort !== 'wijzig' && <label className="pf-vink"><input type="checkbox" checked={v.rule} onChange={z('rule')} /> Bijbehorende firewallregel aanmaken (anders komt het verkeer er niet door)</label>}
    {v.src === 'any' && /^(3389|22|445|1433|3306)$/.test(v.port.trim()) && <Msg kind="warn">Poort {v.port} open voor de hele wereld is riskant. Beperk de bron tot vaste IP-adressen of een alias.</Msg>}
    {dubbel && <Msg kind="warn">Er is al een port forward op {v.iface} {v.proto} {v.port}: '{dubbel.descr}'.</Msg>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!ok} onClick={() => close({ doel, nat: { ...v, port: v.port.trim(), localPort: (v.localPort || v.port).trim(), target: v.target.trim(), src: v.src.trim() || 'any' } })}>{soort === 'wijzig' ? 'Opslaan en toepassen' : 'Aanmaken en toepassen'}</Btn></div>
  </>);
}

// ---------------------------------------------------------------- OpenVPN-gebruikers en certificaten
const VPN_SOORTEN = [['exe', 'Windows-installer (.exe)', 'installeert OpenVPN en zet de verbinding er direct in'], ['inline', 'Inline config (Mac)', 'één .ovpn-bestand voor Mac, iPhone, iPad, Android en Linux'],
  ['windows', 'Windows, alleen config', '.ovpn voor wie OpenVPN al heeft'], ['viscosity', 'Mac, Viscosity', 'bundel voor het programma Viscosity']];

function PakketKeuze({ value, onChange, exe }) {
  return (
    <div className="pf-soorten">{VPN_SOORTEN.filter(([k]) => k !== 'exe' || exe).map(([k, l, h]) => (
      <label key={k} className={value.includes(k) ? 'on' : ''}>
        <input type="checkbox" checked={value.includes(k)} onChange={(e) => onChange(e.target.checked ? [...value, k] : value.filter((x) => x !== k))} />
        <span><b>{l}</b><small>{h}</small></span>
      </label>))}
    </div>);
}

function PakketKlaar({ p, weg }) {
  const [open, setOpen] = useState(false);
  const [plek, setPlek] = useState({});   // bestand -> {path, name} na 'Opslaan als'
  const ref = useRef(null);
  useEffect(() => { ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }, []);
  const opslaan = async (file) => { const r = await act('pf.vpn.opslaan', { job: p.exportJob, file }, { msg: 'Kies waar je het bestand wilt opslaan...' }); if (r?.name) { setPlek((x) => ({ ...x, [file]: r })); toast(`Opgeslagen: ${r.name}`, 'g'); } };
  return (<div ref={ref}>
    <Card title={`VPN-pakket voor ${p.user} is klaar`} icon={CheckCircle2} right={<Btn s onClick={weg}>Sluiten</Btn>}>
      <LogIn naam={p.user} />
      {(p.files || []).map((file) => (
        <div key={file} className="pf-bestand"><span><b>{plek[file]?.name || file}</b><small>{plek[file]?.path || p.path}</small></span>
          <span><Btn s v="p" icon={Download} onClick={() => opslaan(file)}>Opslaan als...</Btn><Btn s icon={FolderOpen} onClick={() => act('pf.vpn.tonen', { job: p.exportJob, file })}>Tonen in map</Btn></span></div>))}
      {p.inline && <>
        <div className="un-app-acties"><Btn s v="p" icon={FileText} onClick={() => navigator.clipboard.writeText(p.inline).then(() => toast('Inline config gekopieerd.', 'g'), () => { setOpen(true); toast('Kopiëren lukte niet; selecteer de tekst zelf.', 'o'); })}>Inline config kopiëren</Btn>
          <Btn s onClick={() => setOpen(!open)}>{open ? 'Verbergen' : 'Tekst tonen'}</Btn></div>
        {open && <textarea className="pf-inline" readOnly value={p.inline} onFocus={(e) => e.target.select()} />}
      </>}
      {(p.files || []).some((x) => x.endsWith('.exe')) && <div className="hint">De installer is niet digitaal ondertekend. Windows kan daarom 'Windows heeft uw pc beschermd' tonen: kies Meer informatie en dan Toch uitvoeren. Er zijn beheerrechten nodig.</div>}
      <div className="hint">{p.valid ? `Certificaat geldig tot ${p.valid}. ` : ''}Hier zit de private sleutel van de gebruiker in: deel het via een veilige weg, en het wachtwoord apart. 'Opslaan als' verplaatst het bestand, zodat er geen kopie in Downloads blijft.</div>
    </Card></div>);
}

function Vpn({ f, st, doe, volg, setPakketten, exe, laad }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const users = (st.users || []).filter((u) => u.name !== 'admin' && (!q || `${u.name} ${u.descr}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) => (besteCert(a)?.days ?? -1e9) - (besteCert(b)?.days ?? -1e9));
  const servers = (st.ovpnServers || []).filter((x) => !x.disabled);
  const verbonden = new Set((st.vpn?.openvpn || []).flatMap((x) => x.users || []));
  const gekozen = users.filter((u) => sel.includes(u.id));
  const maak = async (naam, body) => {
    const r = await act('pf.vpn.export', { id: f.id, ...body }, { msg: 'Pakket aanvragen...' });
    if (r) volg(r.job, `OpenVPN-pakket ${naam}`, (x) => { if (!x?.files) return; setPakketten((l) => [{ ...x, id: r.job }, ...l]); toast(`VPN-bestand staat in Downloads: ${x.files.join(', ')}. Bovenaan kun je het ergens anders opslaan.`, 'g'); });
  };
  const exporteer = async (u) => {
    const v = await openModal((close) => <ExportVenster u={u} f={f} st={st} exe={exe} close={close} />);
    if (v) maak(u.name, { userId: u.id, ...v });
  };
  const mailen = (u) => vpnMailen({ firewall: f, gebruiker: u?.name }).then(() => laad(false));
  const vernieuw = async (lijst) => {
    const r = await openModal((close) => <VernieuwVenster lijst={lijst} close={close} />);
    if (r) { doe({ soort: 'cert.vernieuw', items: lijst.map((u) => ({ userId: u.id, refid: besteCert(u)?.refid })), days: r.days, labels: lijst.map((u) => u.name) }, `Certificaat vernieuwen: ${lijst.map((u) => u.name).join(', ')}`); setSel([]); }
  };
  const aanuit = async (uit) => {
    if (await ask(`${gekozen.length} gebruiker(s) ${uit ? 'uitzetten (kunnen niet meer inloggen op de VPN)' : 'aanzetten'}?\n\n${gekozen.map((u) => `• ${u.name}`).join('\n')}`, uit ? 'Uitzetten' : 'Aanzetten', uit)) {
      doe({ soort: 'gebruiker', items: gekozen.map((u) => u.id), disabled: uit, labels: gekozen.map((u) => u.name) }, `${gekozen.length} gebruiker(s) ${uit ? 'uit' : 'aan'}`); setSel([]);
    }
  };
  const verwijder = async (lijst) => {
    const alleen = await openModal((close) => <VerwijderVenster lijst={lijst} servers={servers} verbonden={verbonden} close={close} />);
    if (!alleen) return;
    doe({ soort: 'vpn.weg', items: lijst.map((u) => u.id), alleen: alleen === 'cert' ? 'cert' : undefined, labels: lijst.map((u) => u.name) },
      `${alleen === 'cert' ? 'Certificaat' : 'VPN-gebruiker'} verwijderen: ${lijst.map((u) => u.name).join(', ')}`); setSel([]);
  };
  const bezet = new Set((st.users || []).flatMap((u) => u.certrefs || []));
  const los = (st.certs || []).filter((c) => c.type === 'user' && !bezet.has(c.refid));
  const [selC, setSelC] = useState([]);
  const losWeg = async (lijst) => {
    if (!await ask(`${lijst.length} los(se) certificaat/certificaten verwijderen?\n\n${lijst.map((c) => `• ${c.descr || c.cn}`).join('\n')}\n\nDit kan niet ongedaan worden gemaakt. Certificaten die nog ergens op de pfSense in gebruik zijn, weigert pfSense zelf.`, 'Verwijderen', true)) return;
    doe({ soort: 'cert.weg', items: lijst.map((c) => c.refid), labels: lijst.map((c) => c.descr || c.cn) }, `${lijst.length} certificaat/certificaten verwijderen`); setSelC([]);
  };
  const vreemd = servers.map((x) => x.auth).filter((a) => a?.length).map(String).find((a) => !/local database/i.test(a));   // VPN controleert bij bijv. AD
  const wachtwoord = async (u) => {
    const pw = await openModal((close) => <WachtwoordVenster u={u} extern={vreemd} close={close} />);
    if (pw) doe({ soort: 'wachtwoord', items: [u.id], password: pw, labels: [u.name] }, `Wachtwoord ${u.name}`, { klaar: (r) => { if (!r?.failed?.length) toast(`Het nieuwe wachtwoord werkt nu. Inloggen met gebruikersnaam ${u.name}.`, 'g'); } });
  };
  const nieuw = async () => {
    const v = await openModal((close) => <NieuwVpn f={f} st={st} exe={exe} close={close} />, { wide: true });
    if (!v) return;
    const { soorten, host, ...rest } = v;
    // D5: het pakket maakt de backend meteen na het aanmaken (vervolgstap), ook als je intussen van firewall of tabblad wisselt
    doe({ soort: 'vpn.nieuw', ...rest, pakket: soorten.length ? { host, soorten } : undefined }, `Nieuwe VPN-gebruiker ${v.name}`, { klaar: (r) => {
      if (r?.failed?.length) return;
      if (r?.files) { setPakketten((l) => [{ ...r, id: r.exportJob || `${v.name}-${Date.now()}` }, ...l]); toast(`VPN-bestand staat in Downloads: ${r.files.join(', ')}. Bovenaan kun je het ergens anders opslaan.`, 'g'); }
      else if (!soorten.length) toast(`${v.name} is aangemaakt. Kies 'Pakket' om het VPN-bestand te maken.`, 'g');
    } });
  };
  return (<>
    <Card title="OpenVPN-gebruikers" icon={Users} right={<><Btn icon={Laptop} onClick={() => mailen()}>Thuiswerken regelen</Btn> <Btn icon={UserPlus} onClick={nieuw}>Nieuwe VPN-gebruiker</Btn></>}>
      {!servers.length && <Msg kind="info">Geen actieve OpenVPN-server gelezen op deze pfSense.</Msg>}
      <SearchBox value={q} onChange={setQ} placeholder="Zoek gebruiker..." />
      <div className="bulkbalk un-bulk">
        <AllesVink ids={users.map((u) => u.id)} value={sel} onChange={setSel} label={sel.length ? `${sel.length} gekozen` : 'Alles selecteren'} />
        {sel.length > 0 ? <><Btn s icon={RotateCcw} onClick={() => vernieuw(gekozen)}>Certificaat vernieuwen</Btn><Btn s icon={CheckCircle2} onClick={() => aanuit(false)}>Aanzetten</Btn><Btn s icon={Ban} onClick={() => aanuit(true)}>Uitzetten</Btn><Btn s v="d" icon={Trash2} onClick={() => verwijder(gekozen)}>Verwijderen</Btn></>
          : <span className="hint" style={{ margin: 0 }}>Verlopen en bijna verlopen certificaten staan bovenaan. Vink ze aan om ze in een keer te vernieuwen.</span>}
      </div>
      <div className="un-tabel">
        <div className="un-th pf-u"><span /><span>Gebruiker</span><span>Certificaat</span><span>Status</span><span /></div>
        {users.map((u) => { const c = besteCert(u); return (
          <div key={u.id} className={`un-tr pf-u${u.disabled ? ' uit' : ''}`}>
            <span><input type="checkbox" checked={sel.includes(u.id)} onChange={(e) => setSel(e.target.checked ? [...sel, u.id] : sel.filter((x) => x !== u.id))} /></span>
            <span><b>{u.name}</b>{u.descr && <small>{u.descr}</small>}</span>
            <span>{certChip(c)}{(u.certs || []).length > 1 && <small>{u.certs.length} certificaten</small>}</span>
            <span>{u.disabled ? <Chip k="mu">uit</Chip> : verbonden.has(u.name) ? <Chip k="g">nu verbonden</Chip> : <Chip k="b">aan</Chip>}</span>
            <span className="pf-knoppen"><Btn s icon={Download} disabled={!c} onClick={() => exporteer(u)}>Pakket</Btn><Btn s icon={Mail} disabled={!c || u.disabled} title="VPN-bestand en de verbinding met de server (.rdp) mailen naar een contactpersoon" onClick={() => mailen(u)}>Mailen</Btn><Btn s icon={RotateCcw} onClick={() => vernieuw([u])}>Vernieuwen</Btn><Btn s icon={Key} onClick={() => wachtwoord(u)}>Wachtwoord</Btn><Btn s icon={Trash2} onClick={() => verwijder([u])}>Verwijderen</Btn></span>
          </div>); })}
      </div>
    </Card>
    {los.length > 0 && <Card title={`Losse gebruikerscertificaten (${los.length})`} icon={KeyRound}>
      <div className="hint" style={{ marginTop: 0 }}>Deze certificaten horen niet (meer) bij een gebruiker, bijvoorbeeld van iemand die al weg is of van voor een vernieuwing.</div>
      {los.length > 1 && <div className="bulkbalk un-bulk">
        <AllesVink ids={los.map((c) => c.refid)} value={selC} onChange={setSelC} label={selC.length ? `${selC.length} gekozen` : 'Alles selecteren'} />
        {selC.length > 0 && <Btn s v="d" icon={Trash2} onClick={() => losWeg(los.filter((c) => selC.includes(c.refid)))}>Verwijderen</Btn>}
      </div>}
      <div className="un-tabel">{los.map((c) => (
        <div key={c.refid} className="un-tr pf-los">
          <span><input type="checkbox" checked={selC.includes(c.refid)} onChange={(e) => setSelC(e.target.checked ? [...selC, c.refid] : selC.filter((x) => x !== c.refid))} /></span>
          <span><b>{c.descr || c.cn}</b>{c.cn && c.cn !== c.descr && <small>{c.cn}</small>}</span><span>{certChip(c)}</span>
          <span className="pf-knoppen"><Btn s icon={Trash2} onClick={() => losWeg([c])}>Verwijderen</Btn></span>
        </div>))}</div>
    </Card>}
    <Card title="OpenVPN-servers" icon={Server}>
      {(st.ovpnServers || []).map((x) => { const s_ = (st.vpn?.openvpn || []).find((y) => y.name === x.name); return (
        <div key={x.id} className="un-regel"><span>{x.name} · {String(x.proto || '').toUpperCase()} {x.port} · {x.mode}</span><b>{x.disabled ? 'uit' : `${s_?.conns ?? 0} verbonden`}</b></div>); })}
      {!(st.ovpnServers || []).length && <div className="hint">Geen OpenVPN-servers.</div>}
    </Card>
  </>);
}

const vpnAdres = (f, st) => f.vpnHost || (st.interfaces || []).find((i) => i.id === ((st.ovpnServers || []).find((x) => !x.disabled)?.iface || 'wan'))?.ip || '';

function NieuwVpn({ f, st, exe, close }) {
  const servers = (st.ovpnServers || []).filter((x) => !x.disabled);
  const [v, setV] = useState({ name: '', descr: '', password: nieuwWw(), days: 3650, serverId: servers[0]?.id ?? '', soorten: [exe ? 'exe' : 'inline'], host: vpnAdres(f, st) });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const ca = (st.cas || []).find((c) => c.refid === servers.find((s_) => String(s_.id) === String(v.serverId))?.caref) || (st.cas || [])[0];
  return (<>
    <h3>Nieuwe VPN-gebruiker</h3>
    <div className="hint" style={{ marginTop: 0 }}>Maakt de gebruiker en een eigen gebruikerscertificaat (zelfde naam, CA van de gekozen OpenVPN-server) in een keer, en daarna meteen de VPN-bestanden die je hieronder kiest.</div>
    <div className="pf-velden">
      <span><label className="f">Gebruikersnaam</label><input autoFocus value={v.name} onChange={(e) => setV({ ...v, name: e.target.value.toLowerCase() })} placeholder="bijv. j.jansen" /></span>
      <span><label className="f">Omschrijving</label><input value={v.descr} onChange={z('descr')} placeholder="naam of functie" /></span>
      <span><label className="f">Wachtwoord</label><span className="pf-pw"><input value={v.password} onChange={z('password')} /><Btn s onClick={() => setV({ ...v, password: nieuwWw() })}>Nieuw</Btn><Btn s onClick={() => { navigator.clipboard?.writeText(v.password); toast('Gekopieerd.', 'g'); }}>Kopiëren</Btn></span></span>
      <span><label className="f">OpenVPN-server</label><select value={v.serverId} onChange={z('serverId')}>{servers.map((s_) => <option key={s_.id} value={s_.id}>{s_.name}</option>)}</select></span>
      <span><label className="f">Certificaat geldig</label><select value={v.days} onChange={z('days')}>{[[365, '1 jaar'], [730, '2 jaar'], [1095, '3 jaar'], [1825, '5 jaar'], [3650, '10 jaar (standaard pfSense)']].map(([d, l]) => <option key={d} value={d}>{l}</option>)}</select></span>
      <span><label className="f">Adres waarop de VPN bereikbaar is</label><input value={v.host} onChange={z('host')} placeholder="vpn.klant.nl of extern IP" /></span>
    </div>
    <label className="f">VPN-bestanden meteen maken voor</label>
    <PakketKeuze exe={exe} value={v.soorten} onChange={(soorten) => setV({ ...v, soorten })} />
    <div className="hint">CA: {ca ? `${ca.descr || ca.cn}${ca.notAfter ? ` (geldig tot ${ca.notAfter})` : ''}` : 'onbekend - ververs eerst'}. Het wachtwoord gaat versleuteld naar de pfSense en wordt nergens bewaard; geef het via een veilige weg door.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!/^[A-Za-z0-9._-]{2,32}$/.test(v.name) || v.password.length < 12 || !ca || (v.soorten.length > 0 && !v.host.trim())} onClick={() => close({ ...v, host: v.host.trim(), days: +v.days, caref: ca?.refid })}>Aanmaken</Btn></div>
  </>);
}

function VernieuwVenster({ lijst, close }) {
  const [days, setDays] = useState(3650);
  return (<>
    <h3>Certificaat vernieuwen</h3>
    <div className="hint" style={{ marginTop: 0 }}>Voor {lijst.map((u) => u.name).join(', ')}. Er komt een nieuw certificaat bij dezelfde CA; het oude hangt daarna niet meer aan de gebruiker. Daarna moet de gebruiker het nieuwe VPN-pakket krijgen (knop 'Pakket').</div>
    <label className="f">Geldig</label>
    <select value={days} onChange={(e) => setDays(+e.target.value)}>{[[365, '1 jaar'], [730, '2 jaar'], [1095, '3 jaar'], [1825, '5 jaar'], [3650, '10 jaar (standaard pfSense)']].map(([d, l]) => <option key={d} value={d}>{l}</option>)}</select>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" onClick={() => close({ days })}>Vernieuwen</Btn></div>
  </>);
}

function ExportVenster({ u, f, st, exe, close }) {
  const servers = (st.ovpnServers || []).filter((x) => !x.disabled);
  const [host, setHost] = useState(vpnAdres(f, st));
  const [soorten, setSoorten] = useState([exe ? 'exe' : 'inline']);
  const [serverId, setServerId] = useState(servers.find((s_) => s_.caref === besteCert(u)?.caref)?.id ?? servers[0]?.id ?? '');
  return (<>
    <h3>VPN-pakket voor {u.name}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Kies voor welk apparaat. Alles zit erin (CA, certificaat, sleutel en TLS-sleutel); de gebruiker logt in met gebruikersnaam en wachtwoord. De bestanden komen in Downloads; daarna kun je ze met 'Opslaan als' op een andere plek zetten.</div>
    <PakketKeuze exe={exe} value={soorten} onChange={setSoorten} />
    <div className="pf-velden">
      <span><label className="f">Adres waarop de VPN bereikbaar is</label><input value={host} onChange={(e) => setHost(e.target.value)} placeholder="vpn.klant.nl of extern IP" /></span>
      <span><label className="f">OpenVPN-server</label><select value={serverId} onChange={(e) => setServerId(e.target.value)}>{servers.map((s_) => <option key={s_.id} value={s_.id}>{s_.name} ({String(s_.proto || '').toUpperCase()} {s_.port})</option>)}</select></span>
    </div>
    <div className="hint">Certificaat: {besteCert(u)?.notAfter ? `geldig tot ${besteCert(u).notAfter}` : 'onbekend'}. Het adres wordt onthouden voor deze firewall.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Download} disabled={!host.trim() || !soorten.length} onClick={() => close({ host: host.trim(), serverId, soorten })}>Pakket maken</Btn></div>
  </>);
}

// uit dienst: gebruiker en certificaat samen weg (standaard), of alleen het certificaat
function VerwijderVenster({ lijst, servers, verbonden, close }) {
  const [wat, setWat] = useState('alles');
  const beheer = lijst.filter((u) => (u.priv || []).length);
  const nu = lijst.filter((u) => verbonden.has(u.name));
  const alleenCert = servers.filter((x) => x.mode === 'server_tls');
  const geen = lijst.filter((u) => !(u.certs || []).length);
  return (<>
    <h3>{lijst.length === 1 ? `${lijst[0].name} verwijderen` : `${lijst.length} gebruikers verwijderen`}</h3>
    {lijst.length > 1 && <div className="hint" style={{ marginTop: 0 }}>{lijst.map((u) => u.name).join(', ')}</div>}
    <label className="pf-kies"><input type="radio" name="pfweg" checked={wat === 'alles'} onChange={() => setWat('alles')} /> <span><b>Gebruiker en certificaat</b> (uit dienst): kan niet meer inloggen op de VPN</span></label>
    <label className="pf-kies"><input type="radio" name="pfweg" disabled={geen.length > 0} checked={wat === 'cert'} onChange={() => setWat('cert')} /> <span><b>Alleen het certificaat</b>: de gebruiker blijft bestaan</span></label>
    {beheer.length > 0 && wat === 'alles' && <Msg kind="warn">{beheer.map((u) => u.name).join(', ')} heeft ook rechten op de pfSense zelf. Hangt de API-sleutel van deze app aan dit account, dan werkt de koppeling daarna niet meer.</Msg>}
    {alleenCert.length > 0 && <Msg kind="warn">{alleenCert.map((x) => x.name).join(', ')} controleert alleen het certificaat. Verwijderen houdt iemand met een kopie van het VPN-bestand daar niet tegen: trek het certificaat eerst in op de pfSense (System &gt; Certificates &gt; Revocation).</Msg>}
    {nu.length > 0 && <Msg kind="info">{nu.map((u) => u.name).join(', ')} is nu verbonden. Die verbinding kan nog even openblijven; herstart OpenVPN bij Diensten om hem direct te verbreken.</Msg>}
    <div className="hint">Dit kan niet ongedaan worden gemaakt. Een nieuw account krijgt een nieuw certificaat en een nieuw VPN-bestand.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="d" icon={Trash2} onClick={() => close(wat)}>Verwijderen</Btn></div>
  </>);
}

function WachtwoordVenster({ u, extern, close }) {
  const [pw, setPw] = useState(nieuwWw());
  return (<>
    <h3>Wachtwoord van {u.name}</h3>
    <span className="pf-pw"><input value={pw} onChange={(e) => setPw(e.target.value)} /><Btn s onClick={() => setPw(nieuwWw())}>Nieuw</Btn><Btn s onClick={() => { navigator.clipboard?.writeText(pw); toast('Gekopieerd.', 'g'); }}>Kopiëren</Btn></span>
    <LogIn naam={u.name} />
    {extern && <Msg kind="warn">De VPN controleert wachtwoorden bij {extern}, niet (alleen) op de pfSense. Wijzig het wachtwoord dan daar.</Msg>}
    <div className="hint">Minimaal 12 tekens met hoofdletter, kleine letter en cijfer. Het wijzigen duurt ongeveer een minuut: log pas in als de app 'klaar' meldt. Het wachtwoord wordt nergens bewaard.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={pw.length < 12} onClick={() => close(pw)}>Wijzigen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- diensten, back-ups, instellingen
function Diensten({ st, doe }) {
  const [sel, setSel] = useState([]);
  const lijst = st.services || [];
  const herstart = async (items) => {
    if (await ask(`${items.map((x) => x.descr || x.name).join(', ')} herstarten?\n\nDe dienst is een paar seconden weg (bijv. DNS of VPN).`, 'Herstarten', true)) {
      doe({ soort: 'dienst', items: items.map((x) => x.id), action: 'restart', labels: items.map((x) => x.descr || x.name) }, `Herstarten: ${items.map((x) => x.name).join(', ')}`); setSel([]);
    }
  };
  return (
    <Card title="Diensten" icon={Server}>
      <div className="bulkbalk un-bulk"><AllesVink ids={lijst.map((x) => x.id)} value={sel} onChange={setSel} label={sel.length ? `${sel.length} gekozen` : 'Alles selecteren'} />{sel.length > 0 && <Btn s icon={RefreshCw} onClick={() => herstart(lijst.filter((x) => sel.includes(x.id)))}>Herstarten</Btn>}</div>
      <div className="un-tabel"><div className="un-th pf-d"><span /><span>Dienst</span><span>Naam</span><span>Status</span><span /></div>
        {lijst.map((x) => <div key={x.id} className="un-tr pf-d"><span><input type="checkbox" checked={sel.includes(x.id)} onChange={(e) => setSel(e.target.checked ? [...sel, x.id] : sel.filter((y) => y !== x.id))} /></span>
          <span><b>{x.descr || x.name}</b></span><span>{x.name}</span><span>{x.running ? <Chip k="g">draait</Chip> : <Chip k="r">gestopt</Chip>}</span><span><Btn s icon={RefreshCw} onClick={() => herstart([x])}>Herstarten</Btn></span></div>)}
      </div>
    </Card>);
}

// Update binnen de huidige versie of overstap naar een nieuwe uitgave. De firewall voert hem zelf uit: de app mag intussen dicht.
function Bijwerken({ f, laad, volg }) {
  const u = f.update || {};
  const k = u.check;
  const p = u.plan;
  const [kies, setKies] = useState('');
  const gekozen = (k?.opties || []).find((o) => o.versie === (kies || u.beste));
  useEffect(() => { if (!p?.loopt) return undefined; const t = setInterval(() => laad(false), 20000); return () => clearInterval(t); }, [p?.loopt]);
  const controleer = async () => { const r = await act('pf.update.kijk', { id: f.id }, { msg: 'Controle starten...' }); if (r) volg(r.job, 'Controleren op updates', () => laad(false)); };
  const start = async () => {
    const w = await openModal((close) => <UpdateMoment f={f} k={k} o={gekozen} close={close} />, { wide: true });
    if (!w) return;
    const r = await act('pf.update.start', { id: f.id, versie: gekozen.versie, at: w.at }, { msg: 'Update klaarzetten...' });
    if (r) { volg(r.job, w.at ? `Back-up maken en update naar ${gekozen.versie} plannen` : `Back-up maken en update naar ${gekozen.versie} starten`, () => laad(false)); laad(false); }
  };
  const annuleer = async () => {
    if (p.loopt && !await ask(`De geplande update van ${f.name} naar ${p.versie} annuleren?`, 'Update annuleren')) return;
    const r = await act('pf.update.weg', { id: f.id }, { msg: 'Even geduld...' });
    if (r?.job) volg(r.job, 'Geplande update annuleren', () => laad(false)); else if (r) laad(false);
  };
  return (<>
    {p && <Card title="Update" icon={RefreshCw} right={<Chip k={{ klaar: 'g', fout: 'r', gemist: 'r', weg: 'mu' }[p.state] || 'b'}>{{ klaarzetten: 'wordt klaargezet', gepland: 'gepland', bezig: 'bezig', herstart: 'herstarten', klaar: 'gelukt', fout: 'niet gelukt', gemist: 'overgeslagen', weg: 'geannuleerd' }[p.state] || p.state}</Chip>}>
      <div className="un-regel"><span>Versie</span><b>{p.van} naar {p.versie}</b></div>
      <div className="un-regel"><span>{p.state === 'gepland' ? 'Gepland op' : 'Gestart'}</span><b>{p.when === 'nu' ? 'direct' : p.when}{p.by ? ` door ${p.by}` : ''}</b></div>
      {p.tekst && <div className="un-regel"><span>Stand</span><b>{p.tekst}</b></div>}
      {p.loopt && p.state !== 'gepland' && <div className="hint">De firewall voert de update zelf uit, start een of meer keren opnieuw op en zet daarna het beheerpakket terug. Dat duurt meestal 10 tot 40 minuten. De app mag intussen dicht.</div>}
      {p.state === 'gepland' && <div className="hint">De firewall wacht zelf tot dit moment. De app hoeft dan niet open te staan.</div>}
      {(p.state === 'gepland' || !p.loopt) && <div className="un-app-acties"><Btn s onClick={annuleer}>{p.state === 'gepland' ? 'Update annuleren' : 'Melding weghalen'}</Btn></div>}
    </Card>}
    {!p?.loopt && <Card title="Beschikbare versies" icon={Download} right={<Btn s icon={RefreshCw} onClick={controleer}>Controleren op updates</Btn>}>
      <div className="un-regel"><span>Draait nu</span><b>pfSense {k?.versie || f.version || '-'}</b></div>
      {!k ? <div className="hint">Nog niet gecontroleerd. De app doet dat ook vanzelf, elke drie dagen. Controleren wijzigt niets aan de firewall.</div> : (<>
        <div className="un-regel"><span>Gecontroleerd</span><b>{k.at}</b></div>
        {k.fout && <Msg kind="warn">{k.fout}{/Script kopiëren/.test(k.fout) && <> <Btn s onClick={kopieerScript}>Script kopiëren</Btn></>}</Msg>}
        {(k.blok || []).map((x) => <Msg key={x} kind="warn">{x}</Msg>)}
        {!k.opties?.length ? !k.fout && <div className="hint">Deze firewall is helemaal bijgewerkt. Er is geen nieuwere stabiele versie.</div> : <div className="pf-soorten">{k.opties.map((o) => (
          <label key={o.versie} className={gekozen === o ? 'on' : ''} style={o.ok ? undefined : { opacity: 0.65 }}>
            <input type="radio" name="pf-versie" disabled={!o.ok} checked={gekozen === o} onChange={() => setKies(o.versie)} />
            <span><b>pfSense {o.versie}{o.versie === u.beste ? ' (aanbevolen)' : ''}</b><small>{o.ok ? o.soort === 'uitgave' ? 'Nieuwe uitgave: grotere stap, plan hem buiten werktijd.' : 'Update binnen de huidige uitgave.' : o.waarom}</small></span>
          </label>))}</div>}
        {gekozen && !k.blok?.length && <div className="un-app-acties">{k.oud ? <span className="hint" style={{ margin: 0 }}>De controle is ouder dan een dag. Controleer eerst opnieuw.</span> : <Btn v="p" icon={RefreshCw} onClick={start}>Bijwerken naar {gekozen.versie}...</Btn>}</div>}
      </>)}
      <div className="hint">De app maakt altijd eerst een back-up van de configuratie. Lukt die niet, dan gaat de update niet door. Alleen stabiele versies worden aangeboden.</div>
    </Card>}
  </>);
}

function UpdateMoment({ f, k, o, close }) {
  const d0 = new Date(); if (d0.getHours() >= 21) d0.setDate(d0.getDate() + 1);
  const [nu, setNu] = useState(false);
  const [dag, setDag] = useState(`${d0.getFullYear()}-${String(d0.getMonth() + 1).padStart(2, '0')}-${String(d0.getDate()).padStart(2, '0')}`);
  const [tijd, setTijd] = useState('21:00');
  return (<><h3>{f.companyName}: pfSense bijwerken naar {o.versie}</h3>
    <Msg kind="warn">Alle servers achter deze firewall zijn tijdens de update zonder internet en VPN. Reken op 10 tot 40 minuten. Doe dit buiten werktijd en zorg dat iemand er zo nodig bij kan.</Msg>
    {(k.letop || []).map((x) => <div key={x} className="hint">{x}</div>)}
    <div className="pf-soorten">
      <label className={nu ? '' : 'on'}><input type="radio" checked={!nu} onChange={() => setNu(false)} /><span><b>Plannen</b><small>De firewall voert de update zelf uit; de app hoeft niet open te blijven.</small></span></label>
      <label className={nu ? 'on' : ''}><input type="radio" checked={nu} onChange={() => setNu(true)} /><span><b>Nu bijwerken</b><small>Direct na de back-up.</small></span></label>
    </div>
    {!nu && <div className="pf-pw" style={{ marginTop: 10 }}><input type="date" value={dag} onChange={(e) => setDag(e.target.value)} /><input type="time" value={tijd} onChange={(e) => setTijd(e.target.value)} /></div>}
    <div className="acties" style={{ marginTop: 14, display: 'flex', gap: 8, justifyContent: 'flex-end' }}><Btn onClick={() => close(null)}>Niet doen</Btn>
      <Btn v={nu ? 'd' : 'p'} disabled={!nu && (!dag || !tijd)} onClick={() => close({ at: nu ? '' : `${dag}T${tijd}` })}>{nu ? 'Nu bijwerken' : 'Update plannen'}</Btn></div></>);
}

function Backups({ f, directie, volg }) {
  const [l, setL] = useState(null);
  const laad = () => api('pf.backups', { id: f.id }, { quiet: true }).then((r) => setL(r.items)).catch((e) => setL({ error: e.message }));
  useEffect(() => { laad(); }, [f.id]);
  const nu = async () => { const r = await act('pf.backup', { id: f.id }, { msg: 'Back-up starten...' }); if (r) volg(r.job, 'Configuratieback-up', (x) => { toast(x?.changed === false ? 'Back-up gemaakt: niets gewijzigd sinds de vorige.' : 'Nieuwe back-up opgeslagen.', 'g'); laad(); }); };
  const download = async (x) => {
    if (!await ask(`Back-up ${x.name} opslaan in Downloads?\n\nDe configuratie bevat wachtwoord-hashes, VPN-sleutels en certificaten. Bewaar of deel hem alleen veilig.`, 'Opslaan')) return;
    const r = await act('pf.backup.download', { id: f.id, name: x.name }, { msg: 'Ontsleutelen...' });
    if (r) toast(`${r.name} staat in Downloads.`, 'g');
  };
  return (
    <Card title="Configuratieback-ups" icon={FileText} right={<Btn icon={Download} onClick={nu}>Nu back-up maken</Btn>}>
      <div className="hint" style={{ marginTop: 0 }}>Elke dag automatisch (een nieuwe versie alleen als er iets is gewijzigd), versleuteld opgeslagen in SharePoint van Justdata. {f.backupChanged ? `Laatste wijziging gezien: ${f.backupChanged}.` : ''}</div>
      {!l ? <Loading /> : l.error ? <Msg kind="warn">{l.error}</Msg> : !l.length ? <div className="hint">Nog geen back-ups.</div> : (
        <div className="un-tabel"><div className="un-th pf-b"><span>Back-up</span><span>Grootte</span><span /></div>
          {l.map((x) => <div key={x.name} className="un-tr pf-b"><span><b>{x.name.replace(/^config-(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)\.xml$/, '$3-$2-$1 $4:$5')}</b> <small>{x.name}</small></span><span>{Math.round((x.size || 0) / 1024)} kB</span>
            <span>{directie ? <Btn s icon={Download} onClick={() => download(x)}>Opslaan</Btn> : <small className="hint">alleen directie</small>}</span></div>)}
        </div>)}
    </Card>);
}

function Instellingen({ f, setup, laad, st, doe, volg, herlaad, weg }) {
  const [naam, setNaam] = useState(f.name);
  const [rdp, setRdp] = useState(f.rdpHost || '');
  const bewaarRdp = async () => { if (await act('pf.wijzig', { id: f.id, rdpHost: rdp }, { msg: 'Opslaan...' })) { toast('Opgeslagen.', 'g'); laad(false); } };
  const bewaar = async () => { if (await act('pf.wijzig', { id: f.id, name: naam }, { msg: 'Opslaan...' })) { toast('Opgeslagen.', 'g'); herlaad(); } };
  const verwijder = async () => { if (await askType(`${f.name} van ${f.companyName} uit de app halen? De pfSense zelf verandert niet; de API-sleutel blijft op ${f.deviceName} tot je die intrekt in pfSense.`, 'VERWIJDER', 'Verwijderen') && await act('pf.verwijder', { id: f.id }, { msg: 'Verwijderen...' })) weg(); };
  const herstart = async () => { if (await askType(`${f.name} van ${f.companyName} herstarten? Alle servers van de klant zijn 1-3 minuten zonder internet en VPN.`, 'HERSTART', 'Herstarten')) doe({ soort: 'herstart' }, 'pfSense herstarten'); };
  return (<>
    <Card title="Instellingen" icon={Key}>
      <label className="f">Naam</label><span className="pf-pw"><input value={naam} onChange={(e) => setNaam(e.target.value)} /><Btn s onClick={bewaar} disabled={!naam.trim() || naam === f.name}>Opslaan</Btn></span>
      <label className="f">Adres van de server voor thuiswerkers (.rdp)</label><span className="pf-pw"><input value={rdp} onChange={(e) => setRdp(e.target.value)} placeholder="bijv. 10.0.0.10" /><Btn s onClick={bewaarRdp} disabled={rdp.trim() === (f.rdpHost || '')}>Opslaan</Btn></span>
      <div className="hint">Dit adres komt in het verbindingsbestand dat met de VPN wordt meegemaild.</div>
      <div className="un-regel"><span>Klant</span><b>{f.companyName}</b></div>
      <div className="un-regel"><span>Adres</span><b>{f.scheme || 'https'}://{f.address}:{f.port}</b></div>
      <div className="un-regel"><span>Uitgevoerd via</span><b>{f.deviceName}</b></div>
      <div className="un-regel"><span>Certificaat pfSense (vastgelegd)</span><b>{f.pin ? `${f.pin.slice(0, 16)}...` : '-'}</b></div>
      <div className="un-regel"><span>Gekoppeld</span><b>{f.linkedAt || '-'}{f.linkedBy ? ` door ${f.linkedBy}` : ''}</b></div>
      {(f.missing || []).length > 0 && <div className="hint">Niet aanwezig in de REST API van deze pfSense: {f.missing.join(', ')}.</div>}
      <div className="un-app-acties"><Btn s v="d" icon={Power} onClick={herstart}>pfSense herstarten</Btn><Btn s v="d" icon={Trash2} onClick={verwijder}>Uit de app halen</Btn></div>
    </Card>
    <Koppelen key={`${f.scheme}${f.address}${f.port}`} f={f} setup={setup} volg={volg} herlaad={() => { laad(false); herlaad(); }} />
  </>);
}
