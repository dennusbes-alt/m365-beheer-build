// Netwerkscan vanaf een computer (v2.171): welke apparaten zitten er in het netwerk van de klant. Onderdeel van het consolevenster; er wordt niets geïnstalleerd.
// Backend h_hulpmiddelen con.netten / con.netscan. Alleen netwerken van de klant zelf, hooguit 1024 adressen per keer.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Copy, Download, Network, Radar } from 'lucide-react';
import { api } from './api.js';
import { toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const csvVeld = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
const ipNr = (x) => x.split('.').reduce((a, b) => a * 256 + Number(b), 0);

export default function Netwerkscan({ id, aan, computer }) {
  const [net, setNet] = useState(null);
  const [bereik, setBereik] = useState('');
  const [d, setD] = useState(null);
  const [sec, setSec] = useState(-1);   // -1 = er loopt geen scan
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [dienst, setDienst] = useState(0);
  const [sort, setSort] = useState('ip');
  const weg = useRef(false);
  useEffect(() => { weg.current = false; return () => { weg.current = true; }; }, []);
  useEffect(() => {
    if (!aan || net) return;
    api('con.netten', { id }, { quiet: true, nobusy: true, tenant: '' }).then((r) => { setNet(r.l); setBereik((o) => o || r.l[0]?.scan || ''); }).catch((e) => { setNet([]); setFout(e.message); });
  }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const scan = async () => {
    if (sec >= 0 || !bereik.trim()) return;
    setFout(''); setSec(0); const t0 = Date.now(); const t = setInterval(() => setSec(Math.round((Date.now() - t0) / 1000)), 1000);
    try { const r = await api('con.netscan', { id, bereik }, { quiet: true, nobusy: true, tenant: '' }); if (!weg.current) { setD(r); setDienst(0); } } catch (e) { if (!weg.current) setFout(e.message); } finally { clearInterval(t); if (!weg.current) setSec(-1); }
  };
  const diensten = useMemo(() => { const m = new Map(); (d?.l || []).forEach((x) => x.ports.forEach((p) => m.set(p.p, { ...p, c: (m.get(p.p)?.c || 0) + 1 }))); return [...m.values()].sort((a, b) => b.c - a.c); }, [d]);
  const lijst = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const l = (d?.l || []).filter((x) => (!dienst || x.ports.some((p) => p.p === dienst)) && w.every((z) => `${x.ip} ${x.name} ${x.mac} ${x.vendor} ${x.ports.map((p) => `${p.n} ${p.p}`).join(' ')}`.toLowerCase().includes(z)));
    return sort === 'ip' ? l.sort((a, b) => ipNr(a.ip) - ipNr(b.ip)) : l.sort((a, b) => (!a[sort] - !b[sort]) || String(a[sort]).localeCompare(String(b[sort]), 'nl', { numeric: true }));
  }, [d, q, dienst, sort]);
  const csv = () => {
    const t = [['IP-adres', 'Naam', 'Fabrikant', 'MAC-adres', 'Diensten', 'Reactie (ms)'], ...lijst.map((x) => [x.ip, x.name, x.vendor, x.mac, x.ports.map((p) => `${p.n} (${p.p})`).join(', '), x.ping ? x.ms : ''])].map((r) => r.map(csvVeld).join(';')).join('\r\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([`\uFEFF${t}`], { type: 'text/csv;charset=utf-8' })); a.download = `Netwerkscan-${computer}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast(`Gekopieerd: ${t}`, 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));
  const Kop = ({ k, children }) => <button type="button" className={sort === k ? 'on' : ''} onClick={() => setSort(k)} title="Hierop sorteren">{children}</button>;
  const gekozen = (net || []).find((n) => n.scan === bereik);
  return (
    <div className="bh ns">
      <div className="vk-nav">
        <span className="bh-titel"><Network size={17} /> Netwerkscan</span>
        {(net || []).length > 1 && <select aria-label="Netwerk van deze computer" style={{ width: 'auto', maxWidth: 260 }} value={gekozen ? bereik : ''} onChange={(e) => e.target.value && setBereik(e.target.value)}>
          {!gekozen && <option value="">Eigen bereik</option>}{net.map((n) => <option key={n.ip} value={n.scan}>{n.n} ({n.ip})</option>)}</select>}
        <input aria-label="Netwerk of bereik" style={{ width: 230 }} value={bereik} onChange={(e) => setBereik(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') scan(); }} placeholder="192.168.1.0/24 of 192.168.1.10-50" />
        <Btn s v="p" icon={Radar} disabled={sec >= 0 || !bereik.trim()} onClick={scan}>{d ? 'Opnieuw scannen' : 'Scannen'}</Btn>
        {gekozen?.gw && <span className="hint" style={{ margin: 0 }}>Router: {gekozen.gw}{gekozen.deel ? ` · het hele netwerk is ${gekozen.net}` : ''}</span>}
        {!net && <span className="hint" style={{ margin: 0 }}>Netwerk ophalen...</span>}
      </div>
      {fout && <div className="con-fout" role="alert">{fout}</div>}
      {sec >= 0 && <div className="vk-leeg" role="status"><span className="spin" /><b>{bereik} scannen vanaf {computer}</b><span>Meestal klaar binnen een halve minuut · {sec} s</span></div>}
      {sec < 0 && !d && !fout && <div className="vk-leeg"><Network size={34} /><b>Kijk welke apparaten in dit netwerk zitten</b><span>Computers, printers, telefoons, switches en andere apparaten, met IP-adres, naam, MAC-adres en open diensten. Er wordt niets geïnstalleerd.</span></div>}
      {sec < 0 && d && <>
        <div className="vk-nav sr-balk">
          <div className="bh-filters"><button type="button" className={!dienst ? 'on' : ''} onClick={() => setDienst(0)}>Alles <em>{d.l.length}</em></button>
            {diensten.map((p) => <button key={p.p} type="button" className={dienst === p.p ? 'on' : ''} onClick={() => setDienst(dienst === p.p ? 0 : p.p)}>{p.n} <em>{p.c}</em></button>)}</div>
          <span className="lb-velden"><input aria-label="Zoeken" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Zoeken op naam, IP of merk" /><Btn s icon={Download} onClick={csv}>Excel (CSV)</Btn></span>
        </div>
        <div className="sr-lijst">
          <div className="ns-rij kop"><Kop k="ip">IP-adres</Kop><Kop k="name">Naam</Kop><Kop k="vendor">Merk</Kop><Kop k="mac">MAC-adres</Kop><span>Diensten</span></div>
          {lijst.map((x) => <div key={x.ip} className="ns-rij">
            <span className="ns-kop"><button type="button" title="Kopiëren" onClick={() => kopieer(x.ip)}>{x.ip} <Copy size={12} /></button></span>
            <span className="ns-naam">{x.name || <em>geen naam</em>}{x.self && <small>deze computer</small>}{!x.ping && !x.self && <small title="Beantwoordt geen ping, maar is wel aanwezig in het netwerk">reageert niet op ping</small>}</span>
            <span>{x.vendor || <em>onbekend</em>}</span>
            <span className="ns-kop">{x.mac ? <button type="button" title="Kopiëren" onClick={() => kopieer(x.mac)}>{x.mac} <Copy size={12} /></button> : ''}</span>
            <span className="ns-p">{x.ports.map((p) => <i key={p.p} title={`Poort ${p.p}`}>{p.n}</i>)}</span></div>)}
          {!lijst.length && <div className="vk-leeg"><span>{d.l.length ? 'Niets gevonden met dit filter.' : 'Geen apparaten gevonden. Klopt het netwerk?'}</span></div>}
        </div>
      </>}
    </div>);
}
