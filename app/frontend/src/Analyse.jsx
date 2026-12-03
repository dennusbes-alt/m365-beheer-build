// Analyse van beveiligingsmeldingen (v2.99), gedeeld door Kaseya SIEM / SaaS Alerts en Datto EDR. Bewust eenvoudig gehouden
// (in plaats van de filterbouwer van de portalen): kies periode en ernst, klik in een toplijst om te filteren, zie het verloop
// per dag en de meldingen zelf. Alles in de interface uit de al opgehaalde meldingen; CSV met alles wat in het filter valt.
import { useMemo, useState } from 'react';
import { BarChart3, Download, Filter, X } from 'lucide-react';
import { Kolommen, nl } from './Grafiek.jsx';
import { Btn, Chip, SearchBox, csv } from './ui.jsx';

const DAG = (iso) => String(iso || '').slice(0, 10);
const dagLabel = (d) => { const x = new Date(`${d}T12:00:00`); return isNaN(x) ? d : x.toLocaleDateString('nl-NL', { day: 'numeric', month: 'short' }); };

// items: [{time (iso), severity, ...}]; velden: [{k, l, get}]; ernsten: [[k, label, kleur(css-var), chipklasse]]
export default function Analyse({ items, velden, ernsten, titel, onOpen, naamVan, csvNaam = 'meldingen.csv', extra }) {
  const [filter, setFilter] = useState({});
  const [ernst, setErnst] = useState([]);
  const [q, setQ] = useState('');
  const [toon, setToon] = useState(50);
  const passend = useMemo(() => items.filter((e) => (!ernst.length || ernst.includes(e.severity))
    && Object.entries(filter).every(([k, w]) => String(velden.find((v) => v.k === k)?.get(e) || '(leeg)') === w)
    && (!q || velden.map((v) => v.get(e)).concat(naamVan(e)).join(' ').toLowerCase().includes(q.toLowerCase()))), [items, filter, ernst, q]); // eslint-disable-line react-hooks/exhaustive-deps
  const dagen = useMemo(() => {
    const s = [...new Set(items.map((e) => DAG(e.time)).filter(Boolean))].sort();
    if (!s.length) return [];
    const uit = []; const d = new Date(`${s[0]}T12:00:00`); const eind = new Date(`${s[s.length - 1]}T12:00:00`);
    while (d <= eind && uit.length < 400) { uit.push(d.toISOString().slice(0, 10)); d.setDate(d.getDate() + 1); }
    return uit;
  }, [items]);
  const top = (v) => {
    const n = {};
    passend.forEach((e) => { const w = String(v.get(e) || '(leeg)'); n[w] = (n[w] || 0) + 1; });
    return Object.entries(n).sort((a, b) => b[1] - a[1]).slice(0, 8);
  };
  const zet = (k, w) => setFilter((f) => { const x = { ...f }; if (x[k] === w) delete x[k]; else x[k] = w; return x; });
  const telErnst = (k) => passend.filter((e) => e.severity === k).length;
  const exporteer = () => csv(csvNaam, [['Tijd', 'Ernst', 'Melding', ...velden.map((v) => v.l)],
    ...passend.map((e) => [e.timeText || e.time, ernsten.find(([k]) => k === e.severity)?.[1] || e.severity, naamVan(e), ...velden.map((v) => v.get(e))])]);
  const actief = Object.entries(filter);
  return (
    <div className="an">
      <div className="an-balk">
        <div className="an-ernst">{ernsten.map(([k, l, , chip]) => (
          <button key={k} type="button" className={'an-ek ' + chip + (ernst.includes(k) ? ' on' : '')} onClick={() => setErnst((x) => (x.includes(k) ? x.filter((y) => y !== k) : [...x, k]))}>
            {l}<b>{nl(items.filter((e) => e.severity === k).length)}</b></button>))}</div>
        {extra}
        <div style={{ width: 300, marginLeft: 'auto' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek in de analyse..." /></div>
        <Btn s icon={Download} onClick={exporteer} disabled={!passend.length}>CSV ({nl(passend.length)})</Btn>
      </div>
      {(actief.length > 0 || ernst.length > 0) && <div className="an-filters"><Filter size={14} />
        {ernst.map((k) => <Chip key={k} k="b">{ernsten.find(([x]) => x === k)?.[1]} <button type="button" onClick={() => setErnst((x) => x.filter((y) => y !== k))}><X size={11} /></button></Chip>)}
        {actief.map(([k, w]) => <Chip key={k} k="b">{velden.find((v) => v.k === k)?.l}: {w} <button type="button" onClick={() => zet(k, w)}><X size={11} /></button></Chip>)}
        <button type="button" className="linkknop" onClick={() => { setFilter({}); setErnst([]); }}>Alles wissen</button></div>}
      <div className="an-kpi">
        <div><b>{nl(passend.length)}</b><span>meldingen{titel ? ` · ${titel}` : ''}</span></div>
        {ernsten.map(([k, l, kleur]) => <div key={k} style={{ borderTopColor: `var(--${kleur})` }}><b>{nl(telErnst(k))}</b><span>{l}</span></div>)}
        {velden.filter((v) => v.uniek).map((v) => <div key={v.k}><b>{nl(new Set(passend.map((e) => v.get(e)).filter(Boolean)).size)}</b><span>{v.uniek}</span></div>)}
      </div>
      <div className="card an-kaart">
        <h4><BarChart3 size={16} /> Verloop per dag</h4>
        {dagen.length ? <Kolommen labels={dagen.map(dagLabel)} waarden={dagen.length <= 14} hoogte={200}
          reeksen={ernsten.filter(([k]) => !ernst.length || ernst.includes(k)).map(([k, l, kleur]) => ({ naam: l, kleur, waarden: dagen.map((d) => passend.filter((e) => e.severity === k && DAG(e.time) === d).length) }))} />
          : <div className="hint">Geen meldingen in deze periode.</div>}
      </div>
      <div className="an-tops">
        {velden.filter((v) => !v.geenTop).map((v) => {
          const t = top(v);
          const mx = Math.max(1, ...t.map(([, n]) => n));
          return (
            <div key={v.k} className="card an-top">
              <h4>{v.l}</h4>
              {t.length ? t.map(([w, n]) => (
                <button key={w} type="button" className={'an-rij' + (filter[v.k] === w ? ' on' : '')} onClick={() => zet(v.k, w)} title="Klik om hierop te filteren">
                  <span className="an-l">{w}</span><span className="an-b"><i style={{ width: `${(n * 100) / mx}%` }} /></span><b>{nl(n)}</b></button>))
                : <div className="hint">-</div>}
            </div>);
        })}
      </div>
      <div className="card an-kaart">
        <h4>Meldingen ({nl(passend.length)})</h4>
        <div className="an-tabel">
          {passend.slice(0, toon).map((e) => (
            <button key={e.key || e.id} type="button" className={'an-mrij sev-' + e.severity} onClick={() => onOpen && onOpen(e)}>
              <Chip k={ernsten.find(([k]) => k === e.severity)?.[3] || 'mu'}>{ernsten.find(([k]) => k === e.severity)?.[1] || e.severity}</Chip>
              <span className="an-naam">{naamVan(e)}</span>
              <span className="an-sub">{velden.filter((v) => v.inTabel).map((v) => v.get(e)).filter(Boolean).join(' · ')}</span>
              <span className="an-tijd">{e.timeText || e.time}</span></button>))}
          {passend.length > toon && <Btn s onClick={() => setToon((x) => x + 100)}>Meer tonen ({nl(passend.length - toon)} over)</Btn>}
        </div>
      </div>
    </div>);
}
