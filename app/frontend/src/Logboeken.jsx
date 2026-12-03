// Windows-logboeken op een computer (v2.96): onderdeel van het consolevenster, zoals Logboeken (Event Viewer) en de Datto agent browser.
// Alleen lezen, live via het versleutelde kanaal van de verkenner (backend h_apparaatbeheer con.evt / con.evt.logs).
import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, AlertTriangle, Copy, Download, Info, ListTree, OctagonX, RefreshCw, Search, ShieldCheck, X } from 'lucide-react';
import { api } from './api.js';
import { toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const NAAM = { System: 'Systeem', Application: 'Toepassing', Security: 'Beveiliging', Setup: 'Installatie (Setup)' };
const NIVEAUS = [[1, 'Kritiek'], [2, 'Fout'], [3, 'Waarschuwing'], [4, 'Informatie'], [5, 'Uitgebreid']];
const PERIODES = [[1, '1 uur'], [24, '24 uur'], [168, '7 dagen'], [720, '30 dagen'], [0, 'Alles']];
const niveau = (x) => (x.a === 'fout' ? 'Controle mislukt' : x.a === 'ok' ? 'Controle geslaagd' : ({ 1: 'Kritiek', 2: 'Fout', 3: 'Waarschuwing', 5: 'Uitgebreid' }[x.l] || 'Informatie'));
const soort = (x) => (x.a === 'fout' ? 'fout' : x.a === 'ok' ? 'ok' : ({ 1: 'krit', 2: 'fout', 3: 'waar' }[x.l] || 'info'));
const ICOON = { krit: OctagonX, fout: AlertCircle, waar: AlertTriangle, info: Info, ok: ShieldCheck };
const tijd = (t) => (t ? `${t.slice(8, 10)}-${t.slice(5, 7)}-${t.slice(0, 4)} ${t.slice(11, 19)}` : '');
const eerste = (m) => (m || '').split(/\r?\n/).find((r) => r.trim()) || '';
const csvVeld = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;

export default function Logboeken({ id, aan, computer }) {
  const [logs, setLogs] = useState(null);
  const [log, setLog] = useState('System');
  const [uren, setUren] = useState(24);
  const [lv, setLv] = useState([1, 2, 3]);   // standaard: wat aandacht vraagt
  const [audit, setAudit] = useState([]);    // Beveiliging: 'ok' en/of 'fout'
  const [bron, setBron] = useState('');
  const [eid, setEid] = useState('');
  const [q, setQ] = useState('');
  const [max, setMax] = useState(500);
  const [l, setL] = useState(null);
  const [meer, setMeer] = useState(false);
  const [bezig, setBezig] = useState(false);
  const [fout, setFout] = useState('');
  const [lokaal, setLokaal] = useState('');
  const [sel, setSel] = useState(null);
  const beveiliging = log.toLowerCase() === 'security';
  const laad = (over = {}) => {
    const f = { log, uren, lv, audit, bron, eid, q, max, ...over };
    setBezig(true); setFout(''); setSel(null);
    api('con.evt', { id, log: f.log, hours: f.uren, levels: f.log.toLowerCase() === 'security' ? [] : f.lv, audit: f.log.toLowerCase() === 'security' ? f.audit : [], source: f.bron, eventId: f.eid, q: f.q, max: f.max }, { quiet: true, nobusy: true, tenant: '' })
      .then((r) => { setL(r.l); setMeer(r.meer); }).catch((e) => { setFout(e.message); setL([]); }).finally(() => setBezig(false));
  };
  useEffect(() => {
    if (!aan || logs) return;
    api('con.evt.logs', { id }, { quiet: true, nobusy: true, tenant: '' }).then((r) => setLogs(r.l)).catch(() => setLogs(Object.keys(NAAM).map((n) => ({ n }))));
    laad();
  }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (over) => {   // filter wijzigen = direct opnieuw ophalen
    if ('log' in over) setLog(over.log); if ('uren' in over) setUren(over.uren); if ('lv' in over) setLv(over.lv); if ('audit' in over) setAudit(over.audit);
    if ('bron' in over) setBron(over.bron); if ('eid' in over) setEid(over.eid); if ('q' in over) setQ(over.q); if ('max' in over) setMax(over.max);
    laad(over);
  };
  const lijst = useMemo(() => {
    const w = lokaal.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return (l || []).filter((x) => w.every((z) => `${x.b} ${x.id} ${x.k} ${x.u} ${x.m} ${niveau(x)}`.toLowerCase().includes(z)));
  }, [l, lokaal]);
  const tel = useMemo(() => { const t = {}; (l || []).forEach((x) => { const s = soort(x); t[s] = (t[s] || 0) + 1; }); return t; }, [l]);
  const x = sel != null && (l || []).find((y) => y.r === sel);
  const hoofd = (logs || []).filter((y) => NAAM[y.n]);
  const rest = (logs || []).filter((y) => !NAAM[y.n]);
  const csv = () => {
    const kop = ['Niveau', 'Datum en tijd', 'Bron', 'Event-ID', 'Categorie', 'Gebruiker', 'Computer', 'Bericht'];
    const t = [kop.map(csvVeld).join(';'), ...lijst.map((y) => [niveau(y), tijd(y.t), y.b, y.id, y.k, y.u, y.c, y.m].map(csvVeld).join(';'))].join('\r\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['﻿' + t], { type: 'text/csv;charset=utf-8' }));
    a.download = `Logboek-${computer}-${log.replace(/[^\w-]+/g, '_')}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const kopieer = (y) => navigator.clipboard.writeText(`${niveau(y)}  ${tijd(y.t)}\nBron: ${y.b}\nEvent-ID: ${y.id}${y.k ? `\nCategorie: ${y.k}` : ''}${y.u ? `\nGebruiker: ${y.u}` : ''}\nComputer: ${y.c}\nLogboek: ${log}\n\n${y.m}`).then(() => toast('Gekopieerd.', 'g'));
  const wisselNiveau = (n) => { const v = lv.includes(n) ? lv.filter((z) => z !== n) : [...lv, n].sort(); zet({ lv: v.length ? v : NIVEAUS.map((y) => y[0]) }); };
  const wisselAudit = (n) => zet({ audit: audit.includes(n) ? audit.filter((z) => z !== n) : [...audit, n] });
  const zoekVeld = (val, setter, sleutel, ph, w) => (
    <input value={val} style={{ width: w }} placeholder={ph} onChange={(e) => setter(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') laad({ [sleutel]: e.target.value }); }} />);
  const filterAan = bron || eid || q;
  return (
    <div className={`bh lb${x ? ' met-detail' : ''}`}>
      <div className="vk-nav">
        <span className="bh-titel"><ListTree size={17} /> Logboeken</span>
        <select value={log} onChange={(e) => zet({ log: e.target.value })} style={{ width: 'auto', maxWidth: 300 }}>
          {(hoofd.length ? hoofd : Object.keys(NAAM).map((n) => ({ n }))).map((y) => <option key={y.n} value={y.n}>{NAAM[y.n]}{y.c != null ? ` (${y.c.toLocaleString('nl-NL')})` : ''}</option>)}
          {rest.length > 0 && <optgroup label="Logboeken van toepassingen en services">{rest.map((y) => <option key={y.n} value={y.n}>{y.n} ({(y.c || 0).toLocaleString('nl-NL')})</option>)}</optgroup>}
          {!logs && <option disabled>Logboeken ophalen...</option>}
        </select>
        <div className="bh-filters">{PERIODES.map(([u, t]) => <button key={u} type="button" className={uren === u ? 'on' : ''} onClick={() => zet({ uren: u })}>{t}</button>)}</div>
        <Btn s icon={RefreshCw} disabled={bezig} onClick={() => laad()} title="Opnieuw ophalen">Vernieuwen</Btn>
      </div>
      <div className="vk-nav lb-filter">
        <div className="bh-filters">
          {beveiliging
            ? [['fout', 'Controle mislukt', 'fout'], ['ok', 'Controle geslaagd', 'ok']].map(([k, t, s]) => <button key={k} type="button" className={audit.includes(k) || !audit.length ? 'on' : ''} onClick={() => wisselAudit(k)}>{t} <em>{l ? tel[s] || 0 : '…'}</em></button>)
            : NIVEAUS.map(([n, t]) => <button key={n} type="button" className={lv.includes(n) ? 'on' : ''} onClick={() => wisselNiveau(n)}>{t}{lv.includes(n) && <em>{l ? tel[{ 1: 'krit', 2: 'fout', 3: 'waar', 4: 'info', 5: 'info' }[n]] || 0 : '…'}</em>}</button>)}
        </div>
        <span className="lb-velden">
          {zoekVeld(bron, setBron, 'bron', 'Bron (bijv. Disk)', 150)}
          {zoekVeld(eid, setEid, 'eid', 'Event-ID (bijv. 41, 6008)', 170)}
          {zoekVeld(q, setQ, 'q', 'Tekst in het bericht', 180)}
          <Btn s icon={Search} disabled={bezig} onClick={() => laad()} title="Filter op de computer toepassen">Toepassen</Btn>
          {filterAan && <Btn s icon={X} onClick={() => zet({ bron: '', eid: '', q: '' })}>Wissen</Btn>}
        </span>
      </div>
      <div className="vk-lijf">
        <div className="vk-vak">
          <div className="vk-rij lb-rij vk-kop"><span>Niveau</span><span>Datum en tijd</span><span>Bron</span><span>Event-ID</span><span>Bericht</span></div>
          <div className="vk-scrol">
            {bezig && <div className="vk-leeg"><span className="spin" />Logboek {NAAM[log] || log} van {computer} ophalen...</div>}
            {!bezig && fout && <div className="vk-fout"><X size={18} /><div>{fout}</div><Btn s onClick={() => laad()}>Opnieuw</Btn></div>}
            {!bezig && l && !lijst.length && !fout && <div className="vk-leeg">Geen gebeurtenissen gevonden{uren ? ` in de laatste ${PERIODES.find((p) => p[0] === uren)?.[1]}` : ''}.{!beveiliging && lv.length < 5 ? ' Zet eventueel meer niveaus aan.' : ''}</div>}
            {!bezig && lijst.map((y) => { const s = soort(y); const I = ICOON[s]; return (
              <div key={y.r} className={`vk-rij lb-rij${sel === y.r ? ' on' : ''}`} onClick={() => setSel(y.r)}>
                <span className={`lb-niv ${s}`}><I size={15} />{niveau(y)}</span>
                <span className="t">{tijd(y.t)}</span>
                <span className="t" title={y.b}>{y.b}</span>
                <span className="t">{y.id}</span>
                <span className="t lb-m" title={eerste(y.m)}>{eerste(y.m)}</span>
              </div>); })}
          </div>
        </div>
        {x && (
          <div className="bh-detail lb-detail">
            <div className="bh-dkop"><span className={`lb-niv ${soort(x)}`}>{(() => { const I = ICOON[soort(x)]; return <I size={18} />; })()}</span><div><b>{x.b} · {x.id}</b><small>{niveau(x)} · {tijd(x.t)}</small></div><button type="button" onClick={() => setSel(null)} title="Sluiten"><X size={15} /></button></div>
            <div className="vk-info">
              <div><span>Logboek</span><b>{NAAM[log] || log}</b></div>
              <div><span>Bron</span><b>{x.b}</b></div>
              <div><span>Event-ID</span><b>{x.id}</b></div>
              {x.k && <div><span>Categorie</span><b>{x.k}</b></div>}
              {x.u && <div><span>Gebruiker</span><b>{x.u}</b></div>}
              <div><span>Computer</span><b>{x.c}</b></div>
            </div>
            <div className="ap-groep-l">Bericht</div>
            <pre className="lb-bericht">{x.m}</pre>
            <div className="btns">
              <Btn s icon={Copy} onClick={() => kopieer(x)}>Kopiëren</Btn>
              <Btn s onClick={() => zet({ bron: x.b, eid: String(x.id) })} title="Alleen gebeurtenissen met deze bron en dit event-ID">Alleen deze</Btn>
            </div>
          </div>)}
      </div>
      <div className="vk-voet">
        {l ? <>{lokaal ? `${lijst.length} van ${l.length}` : l.length} gebeurtenissen{meer ? ` (de nieuwste ${max}; filter verder of haal meer op)` : ''}</> : ''}
        {meer && max < 2000 && <> · <button type="button" onClick={() => zet({ max: 2000 })}>Tot 2000 ophalen</button></>}
        <span className="lb-voet-r">
          <span className="vk-zoek lb-zoek"><Search size={14} /><input value={lokaal} onChange={(e) => setLokaal(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Snel zoeken in deze lijst" />{lokaal && <button type="button" onClick={() => setLokaal('')}><X size={13} /></button>}</span>
          <button type="button" disabled={!lijst.length} onClick={csv}><Download size={13} /> CSV downloaden</button>
        </span>
      </div>
    </div>);
}
