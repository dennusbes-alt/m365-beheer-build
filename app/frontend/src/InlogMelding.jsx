// Nieuw account gemaakt: staan gebruikersnaam en wachtwoord op het ticket? Altijd zichtbaar; geen ticket of een fout = hier oplossen.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, KeyRound, Loader2, X } from 'lucide-react';
import { act, api } from './api.js';
import { openTicket } from './store.jsx';
import { Btn } from './ui.jsx';

function KiesTicket({ x, klaar }) {
  const [q, setQ] = useState('');
  const [r, setR] = useState(null);
  useEffect(() => {
    if (q.trim().length < 3) { setR(null); return undefined; }
    let weg = false;
    const t = setTimeout(() => api('sd.zoek', { q: q.trim() }, { quiet: true }).then((d) => { if (!weg) setR(d.tickets); }).catch(() => {}), 350);
    return () => { weg = true; clearTimeout(t); };
  }, [q]);
  return (
    <div style={{ marginTop: 6 }}>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ticketnummer of onderwerp" style={{ width: '100%' }} />
      {r && <div className="list" style={{ maxHeight: 180, marginTop: 4 }}>
        {r.map((t) => <div key={t.id} className="li" onClick={() => klaar(x, { id: t.id, number: t.number })}><span className="m"><b>{t.number}</b><small>{t.title} · {t.company}</small></span></div>)}
        {!r.length && <div className="li empty">Niets gevonden.</div>}</div>}
    </div>);
}

export function InlogMelding() {
  const [items, setItems] = useState([]);
  const [weg, setWeg] = useState({});
  const [bezig, setBezig] = useState('');
  const sinds = useRef(0);
  const tot = useRef(0);
  const tik = useRef(null);
  const haal = () => api('at.inlog.stand', { sinds: sinds.current }, { quiet: true, nobusy: true, tenant: '' }).then((r) => setItems(r.items)).catch(() => null);
  useEffect(() => {
    const lus = async () => { tik.current = null; await haal(); if (Date.now() < tot.current) tik.current = setTimeout(lus, 3000); };
    const start = () => {
      const nu = Date.now();
      if (nu > tot.current) sinds.current = nu / 1000 - 2;
      tot.current = nu + 20 * 60000;
      if (!tik.current) tik.current = setTimeout(lus, 1500);
    };
    window.addEventListener('jd-inlog', start);
    return () => { window.removeEventListener('jd-inlog', start); clearTimeout(tik.current); tik.current = null; };
  }, []);
  const noteer = async (x, ticket) => {
    setBezig(x.key);
    await act('at.inlog.noteer', { key: x.key, ...(ticket ? { ticket } : {}) }, { tenant: '' });
    setBezig('');
    haal();
  };
  // weggeklikt blijft weg, behalve als het daarna misgaat
  const l = items.filter((x) => weg[x.key] !== x.state);
  if (!l.length) return null;
  return (
    <div className="inlogmeld">
      {l.slice(-6).map((x) => {
        const ok = x.state === 'ok'; const fout = x.state === 'fout'; const nr = x.ticket ? (x.ticket.number || (x.ticket.soort === 'taak' ? 'de projecttaak' : 'het ticket')) : '';
        const druk = x.state === 'bezig' || bezig === x.key;
        const Ic = druk ? Loader2 : ok ? CheckCircle2 : fout ? AlertTriangle : KeyRound;
        return (
          <div key={x.key} className={`im ${ok ? 'ok' : fout ? 'fout' : ''}`}>
            <Ic size={18} style={druk ? { animation: 'rot 1s linear infinite' } : undefined} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <b>{x.title}</b>
              <div>{druk ? 'Wordt op het ticket gezet...' : ok ? <>Gebruikersnaam en wachtwoord staan als interne notitie op {x.ticket.soort === 'taak' ? nr : <a onClick={() => openTicket(x.ticket.id)}>{nr}</a>}.</>
                : fout ? <>Niet op {nr} gezet: {x.error}</> : 'Nog geen ticket bekend. Op welk ticket moeten gebruikersnaam en wachtwoord?'}</div>
              {fout && !druk && <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" onClick={() => noteer(x)}>Opnieuw proberen</Btn></div>}
              {(x.state === 'wacht' || fout) && !druk && <KiesTicket x={x} klaar={noteer} />}
            </div>
            <button type="button" className="imx" title="Sluiten" onClick={() => setWeg((w) => ({ ...w, [x.key]: x.state }))}><X size={15} /></button>
          </div>);
      })}
    </div>);
}
