// Netwerkscan vanaf een computer (v2.171, v2.174 met namen, soorten en beheren): welke apparaten zitten er in het netwerk van de klant. Onderdeel van het
// consolevenster; er wordt niets geïnstalleerd. Backend: h_netwerk (scan, namen, ping, inschakelen) en h_netweb (webpagina, extern bureaublad, SSH via de computer van de klant).
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Camera, ChevronDown, CircleHelp, Copy, Download, ExternalLink, Globe, HardDrive, Laptop, Lightbulb, MonitorUp, Network, Pencil, Phone, Power, Printer, Radar, Router, Server, Smartphone, SquareTerminal, Wifi } from 'lucide-react';
import { api } from './api.js';
import { naarDatto } from './koppelingen.js';
import { toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const csvVeld = (v) => `"${String(v ?? '').replace(/^([=+@-])/, "'$1").replace(/"/g, '""')}"`;
const ipNr = (x) => x.split('.').reduce((a, b) => a * 256 + Number(b), 0);
const SOORT = { router: ['Router of firewall', Router], server: ['Server', Server], computer: ['Computer', Laptop], printer: ['Printer', Printer], nas: ['NAS (opslag)', HardDrive], camera: ['Camera', Camera], telefoon: ['Telefoontoestel', Phone],
  wifi: ['Wifi-punt', Wifi], switch: ['Switch', Network], netwerk: ['Netwerkapparaat', Network], slim: ['Slim apparaat', Lightbulb], mobiel: ['Telefoon of tablet', Smartphone], '': ['Onbekend', CircleHelp] };
const soortNaam = (x) => SOORT[x.soort]?.[0] || 'Onbekend';
const stil = { quiet: true, nobusy: true, tenant: '' };
const OPEN = { web: ['Webpagina openen', Globe, 'Webpagina'], webs: ['Webpagina openen', Globe, 'Webpagina'], rdp: ['Extern bureaublad openen', MonitorUp, 'Bureaublad'], ssh: ['SSH openen', SquareTerminal, 'SSH'] };
// In de regel een knop per soort (beveiligde webpagina gaat voor); alle diensten staan bij de details
const hoofd = (x) => [x.ports.find((p) => p.k === 'webs') || x.ports.find((p) => p.k === 'web'), x.ports.find((p) => p.k === 'rdp'), x.ports.find((p) => p.k === 'ssh')].filter(Boolean);
function Dienst({ x, p, bezig, onOpen, naam }) {
  const o = OPEN[p.k]; if (!o) return <i title={`Poort ${p.p} staat open`}>{p.n}</i>;
  const J = o[1];
  return <button type="button" disabled={!!bezig} title={`${o[0]} (poort ${p.p})`} onClick={() => onOpen(x, p)}>{bezig === `${x.ip}:${p.p}` ? <span className="spin" /> : <J size={13} />}{naam || p.n}</button>;
}
const zonderNaam = (x) => (x.vendor ? `${x.vendor.replace(/ \(.*/, '')}, zonder naam` : x.wissel ? 'Telefoon of tablet, zonder naam' : 'Zonder naam');

export default function Netwerkscan({ id, aan, computer }) {
  const [net, setNet] = useState(null);
  const [bereik, setBereik] = useState('');
  const [d, setD] = useState(null);
  const [sec, setSec] = useState(-1);   // -1 = er loopt geen scan
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [soort, setSoort] = useState(null);
  const [sort, setSort] = useState('ip');
  const [uit, setUit] = useState('');   // uitgeklapt apparaat (ip)
  const [bezig, setBezig] = useState('');
  const [uitleg, setUitleg] = useState(null);   // na het openen: wat je nu ziet
  const weg = useRef(false);
  useEffect(() => { weg.current = false; return () => { weg.current = true; }; }, []);
  useEffect(() => {
    if (!aan || net) return;
    api('con.netten', { id }, stil).then((r) => { setNet(r.l); setBereik((o) => o || r.l[0]?.scan || ''); }).catch((e) => { setNet([]); setFout(e.message); });
  }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const scan = async () => {
    if (sec >= 0 || !bereik.trim()) return;
    setFout(''); setUitleg(null); setSec(0); const t0 = Date.now(); const t = setInterval(() => setSec(Math.round((Date.now() - t0) / 1000)), 1000);
    try { const r = await api('con.netscan', { id, bereik }, stil); if (!weg.current) { setD(r); setSoort(null); setUit(''); } } catch (e) { if (!weg.current) setFout(e.message); } finally { clearInterval(t); if (!weg.current) setSec(-1); }
  };
  const doe = async (sleutel, actie, b) => {
    if (bezig) return null;
    setBezig(sleutel);
    try { return await api(actie, { id, ...b }, stil); } catch (e) { toast(e.message, 'e'); return null; } finally { if (!weg.current) setBezig(''); }
  };
  const open = async (x, p, user) => {
    if (p.k === 'ssh' && !user) { setUit(x.ip); return; }
    const web = p.k === 'web' || p.k === 'webs';
    const r = await doe(`${x.ip}:${p.p}`, web ? 'con.netweb' : 'con.netopen', { ip: x.ip, port: p.p, user });
    if (!r || weg.current) return;
    const n = x.name || x.ip;
    if (web) setUitleg({ t: `${n} is geopend in een apart browservenster, via ${computer}.`, h: r.https ? 'Ziet de browser het certificaat niet als veilig? Dat is normaal bij apparaten in een eigen netwerk: kies Geavanceerd en dan Doorgaan.' : '', x: x.ports.some((y) => y.k === 'web') && r.https ? 'Opent de pagina niet? Kies dan via het pijltje de gewone webpagina.' : '' });
    else if (r.gestart) setUitleg({ t: `${p.k === 'rdp' ? 'Extern bureaublad' : 'SSH'} naar ${n} is geopend.`, h: 'Meld je daar zelf aan. De app ziet het wachtwoord niet.' });
    else setUitleg({ t: `De verbinding naar ${n} staat klaar op deze pc.`, h: p.k === 'ssh' ? 'Plak deze opdracht in een terminal:' : 'Verbind met je eigen programma voor extern bureaublad met:', c: r.opdracht || r.adres });
  };
  const noem = async (x, naam) => {
    const r = await doe(`naam${x.ip}`, 'con.netnaam', { mac: x.mac, ip: x.ip, name: naam });
    if (!r || weg.current) return;
    toast(r.name ? `Naam bewaard: ${r.name}` : 'Eigen naam weggehaald. Scan opnieuw voor de gevonden naam.', 'g');
    setD((o) => ({ ...o, l: o.l.map((y) => (y.ip === x.ip ? { ...y, name: r.name || y.rmm?.name || '', naamBron: r.name ? 'zelf ingevuld' : y.rmm ? 'Datto RMM' : '', eigen: r.name } : y)) }));
  };
  const ping = async (x) => {
    const r = await doe(`ping${x.ip}`, 'con.netping', { ip: x.ip });
    if (r) toast(r.ok ? `${x.ip} antwoordt: ${r.ok} van ${r.n} keer, gemiddeld ${r.ms < 1 ? 'minder dan 1' : r.ms} ms` : `${x.ip} beantwoordt geen ping. Sommige apparaten blokkeren dat.`, r.ok ? 'g' : '');
  };
  const wek = async (x) => {
    const r = await doe(`wek${x.mac}`, 'con.netwek', { mac: x.mac, name: x.name });
    if (r) toast('Het signaal om in te schakelen is verstuurd. Staat dit aan op het apparaat, dan is het binnen een paar minuten te vinden.', 'g');
  };
  const soorten = useMemo(() => { const m = new Map(); (d?.l || []).forEach((x) => m.set(x.soort, (m.get(x.soort) || 0) + 1)); return [...m.entries()].sort((a, b) => (!a[0] - !b[0]) || b[1] - a[1]); }, [d]);
  const lijst = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const l = (d?.l || []).filter((x) => (soort === null || x.soort === soort) && w.every((z) => `${x.ip} ${x.name} ${x.mac} ${x.vendor} ${x.model} ${x.domein} ${soortNaam(x)} ${x.ports.map((p) => `${p.n} ${p.p}`).join(' ')}`.toLowerCase().includes(z)));
    const s = (x) => (sort === 'soort' ? (x.soort ? soortNaam(x) : '') : x[sort]);
    return sort === 'ip' ? l.sort((a, b) => ipNr(a.ip) - ipNr(b.ip)) : l.sort((a, b) => (!s(a) - !s(b)) || String(s(a)).localeCompare(String(s(b)), 'nl', { numeric: true }));
  }, [d, q, soort, sort]);
  const csv = () => {
    const t = [['IP-adres', 'Naam', 'Soort', 'Merk', 'Model of systeem', 'MAC-adres', 'Diensten', 'Reactie (ms)'], ...lijst.map((x) => [x.ip, x.name, x.soort ? soortNaam(x) : '', x.vendor, x.model, x.mac, x.ports.map((p) => `${p.n} (${p.p})`).join(', '), x.ping ? x.ms : ''])].map((r) => r.map(csvVeld).join(';')).join('\r\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([`\uFEFF${t}`], { type: 'text/csv;charset=utf-8' })); a.download = `Netwerkscan-${computer}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast(`Gekopieerd: ${t}`, 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));
  const Kop = ({ k, children }) => <button type="button" className={sort === k ? 'on' : ''} onClick={() => setSort(k)} title="Hierop sorteren">{children}</button>;
  const gekozen = (net || []).find((n) => n.scan === bereik);
  return (
    <div className="bh ns">
      <div className="vk-nav">
        {(net || []).length > 1 && <select aria-label="Netwerk van deze computer" style={{ width: 'auto', maxWidth: 220 }} value={gekozen ? bereik : ''} onChange={(e) => e.target.value && setBereik(e.target.value)}>
          {!gekozen && <option value="">Eigen bereik</option>}{net.map((n) => <option key={n.ip} value={n.scan}>{n.n} ({n.ip})</option>)}</select>}
        <input aria-label="Netwerk of bereik" style={{ width: 180 }} value={bereik} onChange={(e) => setBereik(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') scan(); }} placeholder="192.168.1.0/24 of 192.168.1.10-50" />
        <Btn s v="p" icon={Radar} disabled={sec >= 0 || !bereik.trim()} onClick={scan}>{d ? 'Opnieuw scannen' : 'Scannen'}</Btn>
        {gekozen?.gw && <span className="hint" style={{ margin: 0 }}>Router: {gekozen.gw}{gekozen.deel ? ` · het hele netwerk is ${gekozen.net}` : ''}</span>}
        {!net && <span className="hint" style={{ margin: 0 }}>Netwerk ophalen...</span>}
      </div>
      {fout && <div className="con-fout" role="alert">{fout}</div>}
      {sec >= 0 && <div className="vk-leeg" role="status"><span className="spin" /><b>{bereik} scannen vanaf {computer}</b><span>Apparaten zoeken, en vragen hoe ze heten en wat ze zijn. Meestal klaar binnen een minuut · {sec} s</span></div>}
      {sec < 0 && !d && !fout && <div className="vk-leeg"><Network size={34} /><b>Kijk welke apparaten in dit netwerk zitten</b><span>Computers, printers, telefoons, switches en andere apparaten, met naam, merk en soort. De webpagina, het externe bureaublad of SSH van een apparaat open je direct vanuit de lijst. Er wordt niets geïnstalleerd.</span></div>}
      {sec < 0 && d && <>
        <div className="vk-nav sr-balk ns-balk">
          <select aria-label="Soort apparaat" value={soort === null ? '*' : soort} onChange={(e) => setSoort(e.target.value === '*' ? null : e.target.value)}>
            <option value="*">Alle apparaten ({d.l.length})</option>{soorten.map(([k, n]) => <option key={k} value={k}>{SOORT[k]?.[0] || k} ({n})</option>)}</select>
          <input aria-label="Zoeken" className="ns-zoek" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Zoeken op naam, IP of merk" />
          <Btn s icon={Download} title="Deze lijst opslaan voor Excel" onClick={csv}>CSV</Btn>
        </div>
        {d.beperkt && <div className="sr-opm"><span>Deze computer staat het uitgebreide kijken niet toe. Je ziet daarom minder namen en geen open diensten.</span></div>}
        {uitleg && <div className="sr-opm ns-uitleg" role="status"><span><b>{uitleg.t}</b> {uitleg.h} {uitleg.x}</span>{uitleg.c && <button type="button" className="linkknop" onClick={() => kopieer(uitleg.c)}><Copy size={12} /> {uitleg.c}</button>}<button type="button" className="linkknop" onClick={() => setUitleg(null)}>Verbergen</button></div>}
        <div className="sr-lijst">
          <div className="ns-rij kop"><Kop k="name">Apparaat</Kop><Kop k="ip">IP-adres</Kop><Kop k="vendor">Merk en model</Kop><Kop k="soort">Soort</Kop><span>Openen</span><span /></div>
          {lijst.map((x) => {
            const I = (SOORT[x.soort] || SOORT[''])[1]; const isUit = uit === x.ip;
            const extra = [x.self && 'deze computer', x.gw && 'router van dit netwerk', x.naamBron === 'zelf ingevuld' && 'eigen naam'].filter(Boolean).join(' · ');
            return <Fragment key={x.ip}>
              <div className={`ns-rij${isUit ? ' uit' : ''}`} onDoubleClick={(e) => { if (!e.target.closest('button')) setUit(isUit ? '' : x.ip); }}>
                <span className="ns-wie"><I size={18} className={`ns-ic ${x.soort || 'geen'}`} aria-hidden /><span className="ns-naam">{x.name || <em>{zonderNaam(x)}</em>}{extra && <small>{extra}</small>}</span></span>
                <span className="ns-kop"><button type="button" title="Kopiëren" onClick={() => kopieer(x.ip)}>{x.ip} <Copy size={12} /></button></span>
                <span className="ns-merk">{x.vendor || <em>{x.wissel ? 'wisselend adres (privacy)' : 'onbekend'}</em>}{x.model && <small title={x.model}>{x.model}</small>}</span>
                <span className="ns-soort">{x.soort ? soortNaam(x) : <em>onbekend</em>}</span>
                <span className="ns-p">{hoofd(x).map((p) => <Dienst key={p.p} x={x} p={p} bezig={bezig} onOpen={open} naam={OPEN[p.k][2]} />)}{!hoofd(x).length && x.ports.length > 0 && <small>{x.ports.map((p) => p.n).join(', ')}</small>}</span>
                <span className="ns-meer"><button type="button" aria-expanded={isUit} aria-label={`Meer over ${x.name || x.ip}`} title="Gegevens en acties" onClick={() => setUit(isUit ? '' : x.ip)}><ChevronDown size={16} /></button></span>
              </div>
              {isUit && <Detail x={x} bezig={bezig} kan={d.kanNoemen} onNaam={noem} onOpen={open} onPing={ping} onWek={wek} kopieer={kopieer} />}
            </Fragment>;
          })}
          {!lijst.length && <div className="vk-leeg"><span>{d.l.length ? 'Niets gevonden met dit filter.' : 'Geen apparaten gevonden. Klopt het netwerk?'}</span></div>}
          {d.weg?.length > 0 && soort === null && !q && <div className="ns-weg"><b>Nu niet gevonden</b><span>Deze apparaten kregen eerder een eigen naam, maar reageren nu niet.</span>
            {d.weg.map((w) => <div key={w.mac}><strong>{w.name}</strong><span>{w.ip}{w.vendor ? ` · ${w.vendor}` : ''}</span><Btn s icon={Power} disabled={!!bezig} title="Alleen als het apparaat dit zelf toestaat (Wake-on-LAN)" onClick={() => wek(w)}>Inschakelen</Btn></div>)}</div>}
        </div>
      </>}
    </div>);
}

function Detail({ x, bezig, kan, onNaam, onOpen, onPing, onWek, kopieer }) {
  const [naam, setNaam] = useState(x.eigen || '');
  const [user, setUser] = useState('');
  const sshVeld = useRef(null);
  const ssh = x.ports.find((p) => p.k === 'ssh');
  const R = (l, w) => (w ? <div key={l}><dt>{l}</dt><dd>{w}</dd></div> : null);
  return (
    <div className="ns-detail">
      <dl>
        {R('Naam komt uit', x.naamBron)}{R('Merk', x.vendor)}{R('Model of systeem', x.model)}{R('Domein of werkgroep', x.domein)}{R('Titel van de webpagina', x.titel && x.titel !== x.name ? x.titel : '')}
        {R('MAC-adres', x.mac && <button type="button" className="linkknop" title="Kopiëren" onClick={() => kopieer(x.mac)}>{x.mac}</button>)}
        {R('Reactie', x.ping ? `${x.ms < 1 ? 'minder dan 1' : x.ms} ms` : 'beantwoordt geen ping, maar is wel aanwezig')}
      </dl>
      <div className="ns-acties">
        {x.ports.length > 0 && <div><span className="ns-lbl">Open diensten</span><span className="ns-p">{x.ports.map((p) => <Dienst key={p.p} x={x} p={p} bezig={bezig} onOpen={(y, z) => (z.k === 'ssh' ? sshVeld.current?.focus() : onOpen(y, z))} />)}</span></div>}
        {!x.wissel && x.mac && kan && <form onSubmit={(e) => { e.preventDefault(); onNaam(x, naam.trim()); }}><label>Eigen naam, voor iedereen zichtbaar bij deze klant<input value={naam} maxLength={60} onChange={(e) => setNaam(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Bijvoorbeeld Printer receptie" /></label>
          <Btn s icon={Pencil} type="submit" disabled={!!bezig || naam.trim() === (x.eigen || '')}>Bewaren</Btn></form>}
        {ssh && <form onSubmit={(e) => { e.preventDefault(); if (user.trim()) onOpen(x, ssh, user.trim()); }}><label>Gebruikersnaam voor SSH<input ref={sshVeld} value={user} maxLength={100} autoCapitalize="off" autoComplete="off" spellCheck={false} onChange={(e) => setUser(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Bijvoorbeeld admin" /></label>
          <Btn s icon={SquareTerminal} type="submit" disabled={!!bezig || !user.trim()}>SSH openen</Btn></form>}
        <div className="ns-knoppen">
          <Btn s icon={Activity} disabled={!!bezig} onClick={() => onPing(x)}>Ping</Btn>
          {x.mac && !x.wissel && !x.self && <Btn s icon={Power} disabled={!!bezig} title="Voor als het apparaat uit staat. Het moet dit zelf toestaan (Wake-on-LAN)." onClick={() => onWek(x)}>Inschakelen</Btn>}
          {x.ports.some((p) => p.k === 'deel') && <Btn s icon={Copy} onClick={() => kopieer(`\\\\${x.ip}`)}>{`Kopieer \\\\${x.ip}`}</Btn>}
          {x.rmm && !x.self && <Btn s icon={ExternalLink} onClick={() => naarDatto(x.rmm.name)}>Openen in Datto RMM</Btn>}
        </div>
      </div>
    </div>);
}
