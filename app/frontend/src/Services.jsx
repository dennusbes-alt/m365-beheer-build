// Services op een computer (v2.88): onderdeel van het consolevenster. Live via het versleutelde kanaal van de verkenner (backend h_apparaatbeheer).
import { useEffect, useMemo, useState } from 'react';
import { CircleStop, Cog, Copy, Play, RefreshCw, RotateCw, Search, X } from 'lucide-react';
import { api } from './api.js';
import { ask, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const STAND = { Running: 'Actief', Stopped: 'Gestopt', 'Start Pending': 'Wordt gestart', 'Stop Pending': 'Wordt gestopt', Paused: 'Gepauzeerd', 'Pause Pending': 'Wordt gepauzeerd', 'Continue Pending': 'Wordt hervat' };
const opstart = (x) => (x.m === 'Auto' ? (x.v ? 'Automatisch (uitgesteld)' : 'Automatisch') : x.m === 'Manual' ? 'Handmatig' : x.m === 'Disabled' ? 'Uitgeschakeld' : x.m || '');
const probleem = (x) => x.m === 'Auto' && !x.v && x.s === 'Stopped';   // automatisch maar niet actief (uitgesteld start soms later: niet melden)
const coll = new Intl.Collator('nl', { sensitivity: 'base', numeric: true });
const FILTERS = [['alle', 'Alle'], ['aan', 'Actief'], ['uit', 'Gestopt'], ['prob', 'Automatisch maar gestopt']];
const VAST = new Set(['cagservice', 'rpcss', 'rpceptmapper', 'dcomlaunch', 'lsm', 'samss', 'brokerinfrastructure', 'power', 'plugplay', 'systemeventsbroker', 'coremessagingregistrar', 'gpsvc', 'profsvc']);

export default function Services({ id, aan, computer }) {
  const [l, setL] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [f, setF] = useState('alle');
  const [sort, setSort] = useState({ k: 'd', op: true });
  const [sel, setSel] = useState(null);
  const [bezig, setBezig] = useState({});   // naam -> actie
  const laad = () => {
    setFout('');
    api('con.svc', { id }, { quiet: true, nobusy: true, tenant: '' }).then((r) => setL(r.l)).catch((e) => { setFout(e.message); setL((o) => o || []); });
  };
  useEffect(() => { if (aan && !l) laad(); }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const tel = useMemo(() => { const t = { alle: 0, aan: 0, uit: 0, prob: 0 }; (l || []).forEach((x) => { t.alle += 1; if (x.s === 'Running') t.aan += 1; if (x.s === 'Stopped') t.uit += 1; if (probleem(x)) t.prob += 1; }); return t; }, [l]);
  const lijst = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const ok = { alle: () => true, aan: (x) => x.s === 'Running', uit: (x) => x.s === 'Stopped', prob: probleem }[f];
    const r = (l || []).filter((x) => ok(x) && w.every((z) => `${x.d} ${x.n} ${x.u} ${x.b}`.toLowerCase().includes(z)));
    const k = { d: (x) => x.d || x.n, s: (x) => STAND[x.s] || x.s, m: opstart, u: (x) => x.u }[sort.k];
    return r.sort((a, b) => (sort.op ? 1 : -1) * (coll.compare(k(a), k(b)) || coll.compare(a.n, b.n)));
  }, [l, q, f, sort]);
  const x = sel && (l || []).find((y) => y.n === sel);
  const doe = async (s, actie) => {
    const woord = { start: 'starten', stop: 'stoppen', herstart: 'herstarten', auto: 'op automatisch zetten', uitgesteld: 'op automatisch (uitgesteld) zetten', handmatig: 'op handmatig zetten', uit: 'uitschakelen' }[actie];
    if (['stop', 'herstart', 'uit'].includes(actie) && !await ask(`${s.d || s.n} (${s.n}) ${woord} op ${computer}?${actie !== 'herstart' ? '\n\nAndere services die hiervan afhangen stoppen ook.' : ''}`, `Ja, ${woord}`, actie !== 'herstart', 'Service')) return;
    setBezig((o) => ({ ...o, [s.n]: actie }));
    try {
      const r = await api('con.svc.doe', { id, naam: s.n, actie }, { quiet: true, nobusy: true, tenant: '' });
      setL((o) => o.map((y) => (y.n === s.n ? r.s : y)));
      toast(`${s.d || s.n}: ${STAND[r.s.s] || r.s.s}, ${opstart(r.s).toLowerCase()}.`, 'g');
      if (['stop', 'herstart'].includes(actie)) setTimeout(laad, 1500);   // afhankelijke services zijn mogelijk ook gestopt
    } catch (e) { toast(e.message, 'e'); } finally { setBezig((o) => { const n = { ...o }; delete n[s.n]; return n; }); }
  };
  const kop = (k, t) => <button type="button" className={`vk-k ${k}`} onClick={() => setSort((o) => ({ k, op: o.k === k ? !o.op : true }))}>{t}{sort.k === k ? (sort.op ? ' ▲' : ' ▼') : ''}</button>;
  const knoppen = (s, klein) => {
    const b = bezig[s.n]; const vast = VAST.has(s.n.toLowerCase());
    return <>
      {s.s !== 'Running' && <Btn s={klein} icon={Play} disabled={!!b || s.m === 'Disabled'} title={s.m === 'Disabled' ? 'Uitgeschakeld: zet eerst het opstarttype op handmatig of automatisch' : 'Starten'} onClick={(e) => { e.stopPropagation(); doe(s, 'start'); }}>{klein ? '' : 'Starten'}</Btn>}
      {s.s === 'Running' && <Btn s={klein} icon={RotateCw} disabled={!!b || vast} title={vast ? 'Kan hier niet (Windows of de Datto-agent heeft hem nodig)' : 'Herstarten'} onClick={(e) => { e.stopPropagation(); doe(s, 'herstart'); }}>{klein ? '' : 'Herstarten'}</Btn>}
      {s.s === 'Running' && <Btn s={klein} v={klein ? '' : 'd'} icon={CircleStop} disabled={!!b || vast} title={vast ? 'Kan hier niet (Windows of de Datto-agent heeft hem nodig)' : 'Stoppen'} onClick={(e) => { e.stopPropagation(); doe(s, 'stop'); }}>{klein ? '' : 'Stoppen'}</Btn>}
    </>;
  };
  return (
    <div className={`bh${x ? ' met-detail' : ''}`}>
      <div className="vk-nav">
        <span className="bh-titel"><Cog size={17} /> Services</span>
        <div className="vk-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Zoek op naam, omschrijving of account" />{q && <button type="button" onClick={() => setQ('')}><X size={14} /></button>}</div>
        <div className="bh-filters">{FILTERS.map(([k, t]) => <button key={k} type="button" className={`${f === k ? 'on' : ''}${k === 'prob' && tel.prob ? ' let' : ''}`} onClick={() => setF(k)}>{t} <em>{l ? tel[k] : '…'}</em></button>)}</div>
        <Btn s icon={RefreshCw} onClick={() => { setL(null); laad(); }} title="Opnieuw ophalen">Vernieuwen</Btn>
      </div>
      <div className="vk-lijf">
        <div className="vk-vak">
          <div className="vk-rij bh-rij vk-kop">{kop('d', 'Naam')}{kop('s', 'Status')}{kop('m', 'Opstarttype')}{kop('u', 'Aanmelden als')}<span /></div>
          <div className="vk-scrol">
            {!l && !fout && <div className="vk-leeg"><span className="spin" />Services van {computer} ophalen...</div>}
            {fout && <div className="vk-fout"><X size={18} /><div>{fout}</div><Btn s onClick={laad}>Opnieuw</Btn></div>}
            {l && !lijst.length && !fout && <div className="vk-leeg">Geen services gevonden.</div>}
            {lijst.map((s) => (
              <div key={s.n} className={`vk-rij bh-rij${sel === s.n ? ' on' : ''}${probleem(s) ? ' let' : ''}`} onClick={() => setSel(s.n)}>
                <span className="n"><i className={`bh-stip ${s.s === 'Running' ? 'aan' : s.s === 'Stopped' ? 'uit' : 'bezig'}`} /><span title={s.d}>{s.d || s.n}<small>{s.n}</small></span></span>
                <span className="t">{bezig[s.n] ? <><span className="spin" style={{ width: 12, height: 12 }} /> bezig...</> : STAND[s.s] || s.s}</span>
                <span className="t">{opstart(s)}</span>
                <span className="t" title={s.u}>{s.u}</span>
                <span className="bh-knoppen">{knoppen(s, true)}</span>
              </div>))}
          </div>
        </div>
        {x && (
          <div className="bh-detail">
            <div className="bh-dkop"><i className={`bh-stip ${x.s === 'Running' ? 'aan' : x.s === 'Stopped' ? 'uit' : 'bezig'}`} /><div><b>{x.d || x.n}</b><small>{x.n}</small></div><button type="button" onClick={() => setSel(null)} title="Sluiten"><X size={15} /></button></div>
            {x.b && <p className="bh-oms">{x.b}</p>}
            <div className="vk-info">
              <div><span>Status</span><b>{STAND[x.s] || x.s}{x.i ? ` (PID ${x.i})` : ''}</b></div>
              <div><span>Aanmelden als</span><b>{x.u}</b></div>
              <div><span>Programma</span><b className="bh-pad">{x.p}<button type="button" title="Kopiëren" onClick={() => navigator.clipboard.writeText(x.p).then(() => toast('Gekopieerd.', 'g'))}><Copy size={12} /></button></b></div>
            </div>
            <div className="ap-groep-l">Nu</div>
            <div className="btns">{knoppen(x, false)}</div>
            <div className="ap-groep-l">Opstarttype</div>
            <div className="bh-opstart">{[['auto', 'Automatisch', (y) => y.m === 'Auto' && !y.v], ['uitgesteld', 'Automatisch (uitgesteld)', (y) => y.m === 'Auto' && y.v], ['handmatig', 'Handmatig', (y) => y.m === 'Manual'], ['uit', 'Uitgeschakeld', (y) => y.m === 'Disabled']].map(([k, t, is]) => (
              <button key={k} type="button" className={is(x) ? 'on' : ''} disabled={!!bezig[x.n] || is(x) || (VAST.has(x.n.toLowerCase()) && ['handmatig', 'uit'].includes(k))} onClick={() => doe(x, k)}>{t}</button>))}</div>
            {VAST.has(x.n.toLowerCase()) && <div className="hint">{x.n.toLowerCase() === 'cagservice' ? 'Dit is de Datto RMM-agent: daarmee loopt deze console. Stoppen of herstarten kan hier daarom niet.' : 'Windows heeft deze service nodig; stoppen kan hier niet.'}</div>}
          </div>)}
      </div>
      <div className="vk-voet">{l ? `${lijst.length} van ${l.length} services` : ''}{tel.prob ? <> · <button type="button" onClick={() => setF('prob')}>{tel.prob} automatisch maar gestopt</button></> : ''}</div>
    </div>);
}
