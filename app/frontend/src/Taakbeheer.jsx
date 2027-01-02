// Taakbeheer op een computer (v2.172): programma's, prestaties, opstartprogramma's en aangemelde gebruikers. Onderdeel van het consolevenster.
// Backend h_taken (con.taken e.d.), live via het versleutelde kanaal van de verkenner. Zolang dit tabblad open staat komt er elke paar seconden een nieuw beeld.
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Award, ChevronDown, ChevronRight, CircleStop, Copy, FolderOpen, LogOut, MessageSquare, MonitorOff, Play, Search, SquareTerminal, X } from 'lucide-react';
import { api } from './api.js';
import { ask, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const Q = { quiet: true, nobusy: true, tenant: '' };
const coll = new Intl.Collator('nl', { sensitivity: 'base', numeric: true });
const getal = (x, n = 0) => x.toLocaleString('nl-NL', { minimumFractionDigits: n, maximumFractionDigits: n });
const maat = (b) => (b >= 1073741824 ? `${getal(b / 1073741824, 1)} GB` : b >= 1048576 ? `${getal(b / 1048576, b < 10485760 ? 1 : 0)} MB` : `${getal(b / 1024)} kB`);
const snel = (b) => (b == null ? '' : b < 1024 ? '0' : `${maat(b)}/s`);
const proc = (x) => (x == null ? '…' : x < 0.1 ? '0%' : `${getal(x, 1)}%`);
const kort = (u) => (u || '').split('\\').pop();
const sl = (x) => `${x.i}-${x.s}`;
const PRIO = [['High', 'Hoog', 13], ['AboveNormal', 'Hoger dan normaal', 10], ['Normal', 'Normaal', 8], ['BelowNormal', 'Lager dan normaal', 6], ['Idle', 'Laag', 4]];
const SYS = /^(NT AUTHORITY|NT-AUTORITEIT|NT SERVICE|Window Manager|Font Driver Host)\\/i;
const ONDERDELEN = [['taken', 'Programma\'s'], ['prest', 'Prestaties'], ['opstart', 'Opstarten met Windows'], ['wie', 'Aangemelde gebruikers']];
const duur = (s) => { const d = Math.floor(s / 86400); const u = Math.floor((s % 86400) / 3600); const m = Math.floor((s % 3600) / 60); return [d ? `${d} ${d === 1 ? 'dag' : 'dagen'}` : '', u ? `${u} uur` : '', `${m} min`].filter(Boolean).slice(0, 2).join(' en '); };

function Verloop({ titel, groot, onder, waarden, top = 100 }) {
  const m = Math.max(top, ...waarden.map((x) => x || 0)) || 1; const n = 60; const l = waarden.slice(-n);
  const p = l.map((w, i) => `${((n - l.length + i) / (n - 1)) * 300},${72 - ((w || 0) / m) * 68}`);
  return (
    <div className="tb-kaart">
      <div><b>{titel}</b><span>{groot}</span></div>
      <svg viewBox="0 0 300 74" preserveAspectRatio="none" role="img" aria-label={`${titel}: ${groot}`}>
        {[21, 38, 55].map((y) => <line key={y} x1="0" x2="300" y1={y} y2={y} className="r" />)}
        {p.length > 1 && <><polygon className="v" points={`${p[0].split(',')[0]},74 ${p.join(' ')} 300,74`} /><polyline points={p.join(' ')} /></>}
      </svg>
      <small>{onder}</small>
    </div>);
}

export default function Taakbeheer({ id, aan, computer, openMap, alsGebruiker }) {
  const [deel, setDeel] = useState('taken');
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [hist, setHist] = useState([]);
  const [q, setQ] = useState('');
  const [wie, setWie] = useState('alle');
  const [sort, setSort] = useState({ k: 'cpu', op: false });
  const [open, setOpen] = useState({});
  const [sel, setSel] = useState(null);
  const [bezig, setBezig] = useState('');
  const [start, setStart] = useState(null);      // nieuwe taak: {text, sid}
  const [ses, setSes] = useState(null);
  const [ops, setOps] = useState(null);
  const [bericht, setBericht] = useState(null);  // {z, text}
  const weg = useRef(false); const nu = useRef(null);
  useEffect(() => { weg.current = false; return () => { weg.current = true; }; }, []);
  const haal = async () => {
    try {
      const r = await api('con.taken', { id }, Q); if (weg.current) return;
      setD(r); setFout('');
      setHist((o) => [...o, { cpu: r.pc.cpu, mem: ((r.pc.mt - r.pc.mv) / r.pc.mt) * 100, schijf: Math.min(100, Math.max(0, ...(r.pc.schijf || []).map((x) => x.a))), net: (r.pc.net || []).reduce((a, x) => a + x.o + x.v, 0) }].slice(-60));
    } catch (e) { if (!weg.current) setFout(e.message); }
  };
  nu.current = haal;
  const live = aan && deel !== 'opstart';
  useEffect(() => {
    if (!live) return undefined;
    let stop = false; let t;
    const lus = async () => { if (!document.hidden) await nu.current(); if (!stop) t = setTimeout(lus, 2500); };
    lus(); return () => { stop = true; clearTimeout(t); };
  }, [live]);
  const haalSes = () => api('con.sessies', { id }, Q).then((r) => !weg.current && setSes(r.l)).catch((e) => !weg.current && setFout(e.message));
  useEffect(() => { if (aan && (deel === 'wie' || !ses)) haalSes(); if (aan && deel === 'opstart' && !ops) api('con.opstart', { id }, Q).then((r) => setOps(r.l)).catch((e) => setFout(e.message)); }, [aan, deel]); // eslint-disable-line react-hooks/exhaustive-deps

  const l = d?.l || [];
  const rijen = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const past = l.filter((x) => x.i !== 0 && (wie === 'alle' || (wie === 'mens' ? x.u && !SYS.test(x.u) : !x.u || SYS.test(x.u))) && w.every((z) => `${x.n} ${x.d} ${x.b} ${x.u} ${x.i} ${x.k}`.toLowerCase().includes(z)));
    const m = new Map(); past.forEach((x) => { const k = `${x.n}|${x.u}`; if (!m.has(k)) m.set(k, { k, l: [] }); m.get(k).l.push(x); });
    const som = (g, v) => (g.l.every((x) => x[v] == null) ? null : g.l.reduce((a, x) => a + (x[v] || 0), 0));
    const g = [...m.values()].map((y) => ({ ...y, naam: y.l[0].d || y.l[0].n, n: y.l[0].n, u: y.l[0].u, cpu: som(y, 'cpu'), m: som(y, 'm'), ios: som(y, 'ios') }));
    const v = sort.k; const cmp = (a, b) => (v === 'naam' ? coll.compare(a.naam || a.d || a.n, b.naam || b.d || b.n) : v === 'u' ? coll.compare(kort(a.u), kort(b.u)) : (a[v] || 0) - (b[v] || 0));
    g.forEach((y) => y.l.sort((a, b) => (sort.op ? 1 : -1) * cmp(a, b) || a.i - b.i));
    return g.sort((a, b) => (sort.op ? 1 : -1) * cmp(a, b) || (b.m || 0) - (a.m || 0));
  }, [l, q, wie, sort]);
  const x = sel && l.find((y) => sl(y) === sel);
  const eind = async (lijst, boom, naam) => {
    const n = lijst.length;
    if (!await ask(`${naam} stoppen op ${computer}?\n\n${boom ? 'Ook alles wat dit programma zelf heeft gestart, stopt. ' : ''}Wat de gebruiker niet heeft opgeslagen, gaat verloren.`, n > 1 ? `Ja, stop alle ${n}` : 'Ja, stoppen', true, 'Programma stoppen')) return;
    setBezig(naam); let goed = 0; const mis = [];
    for (const p of lijst) { try { const r = await api('con.taak.eind', { id, pid: p.i, start: p.s, boom }, Q); goed += r.n; mis.push(...r.fouten); } catch (e) { if (!/al gestopt/.test(e.message)) mis.push(e.message); } }   // eslint-disable-line no-await-in-loop
    setBezig(''); if (goed) toast(`${naam} is gestopt.`, 'g'); if (mis.length) toast(mis[0], 'e');
    nu.current();
  };
  const groepEind = (g) => { const ids = new Set(g.l.map((y) => y.i)); eind(g.l.filter((y) => !ids.has(y.o)), true, `${g.naam}${g.l.length > 1 ? ` (${g.l.length}x)` : ''}`); };
  const prio = async (v) => { try { await api('con.taak.prio', { id, pid: x.i, start: x.s, naam: x.n, prio: v }, Q); toast('Prioriteit gewijzigd.', 'g'); nu.current(); } catch (e) { toast(e.message, 'e'); } };
  const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast('Gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));
  const nieuw = async () => {
    const s = (ses || []).find((y) => y.sid === start.sid) || (ses || [])[0]; if (!s || !start.text.trim()) return;
    setBezig('nieuw');
    try { await api('con.als.start', { id, sid: s.sid, wie: s.u, text: start.text, open: true }, Q); toast(`Gestart bij ${kort(s.u)}.`, 'g'); setStart(null); setTimeout(() => nu.current(), 1200); } catch (e) { toast(e.message, 'e'); } finally { setBezig(''); }
  };
  const sessie = async (s, actie, tekst) => {
    if (actie === 'afmelden' && !await ask(`${kort(s.u)} afmelden op ${computer}?\n\nAlle programma's van deze gebruiker sluiten. Wat niet is opgeslagen, gaat verloren.`, 'Ja, afmelden', true, 'Gebruiker afmelden')) return;
    if (actie === 'verbreek' && !await ask(`De sessie van ${kort(s.u)} verbreken?\n\nProgramma's blijven open staan. De gebruiker ziet het aanmeldscherm en kan zo weer verder.`, 'Ja, verbreken', false, 'Sessie verbreken')) return;
    setBezig(actie + s.z);
    try { await api('con.sessie.doe', { id, sessie: s.z, actie, tekst }, Q); toast({ bericht: 'Het bericht staat op het scherm.', verbreek: 'De sessie is verbroken.', afmelden: 'De gebruiker wordt afgemeld.' }[actie], 'g'); setBericht(null); setTimeout(haalSes, 2000); } catch (e) { toast(e.message, 'e'); } finally { setBezig(''); }
  };
  const schakel = async (y) => {
    setBezig(y.id);
    try { const r = await api('con.opstart.zet', { id, item: y.id, aan: !y.aan }, Q); setOps((o) => o.map((z) => (z.id === y.id ? { ...z, aan: r.x.aan } : z))); toast(`${y.n}: start ${r.x.aan ? 'weer' : 'niet meer'} mee met Windows.`, 'g'); } catch (e) { toast(e.message, 'e'); } finally { setBezig(''); }
  };
  const kop = (k, t) => <button type="button" className={`vk-k ${k === 'naam' ? '' : 'r'}`} onClick={() => setSort((o) => ({ k, op: o.k === k ? !o.op : k === 'naam' || k === 'u' }))}>{t}{sort.k === k ? (sort.op ? ' ▲' : ' ▼') : ''}</button>;
  const warm = (v, a, b) => (v >= b ? ' heet' : v >= a ? ' warm' : '');
  const pc = d?.pc; const gebruikt = pc ? pc.mt - pc.mv : 0;
  const cel = (y) => <><span className={`r${warm(y.cpu, 5, 25)}`}>{proc(y.cpu)}</span><span className={`r${warm(y.m, 5e8, 2e9)}`}>{maat(y.m)}</span><span className="r">{snel(y.ios)}</span></>;
  const h = hist.length ? hist : [];
  return (
    <div className={`bh tb${x && deel === 'taken' ? ' met-detail' : ''}`}>
      <div className="vk-nav">
        <span className="bh-titel"><Activity size={17} /> Taakbeheer</span>
        <div className="bh-filters">{ONDERDELEN.map(([k, t]) => <button key={k} type="button" className={deel === k ? 'on' : ''} onClick={() => setDeel(k)}>{t}{k === 'wie' && ses ? <em>{ses.length}</em> : null}</button>)}</div>
        {pc && <span className="tb-kort">Processor <b>{pc.cpu < 0 ? '…' : `${pc.cpu}%`}</b> Geheugen <b>{Math.round((gebruikt / pc.mt) * 100)}%</b> Schijf <b>{Math.round(h[h.length - 1]?.schijf || 0)}%</b></span>}
      </div>
      {fout && <div className="con-fout" role="alert">{fout}</div>}
      {deel === 'taken' && <>
        <div className="vk-nav sr-balk">
          <div className="vk-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Zoek op programma, gebruiker of nummer" />{q && <button type="button" onClick={() => setQ('')} aria-label="Zoekveld leegmaken"><X size={14} /></button>}</div>
          <div className="bh-filters">{[['alle', 'Alles'], ['mens', 'Van gebruikers'], ['sys', 'Van Windows']].map(([k, t]) => <button key={k} type="button" className={wie === k ? 'on' : ''} onClick={() => setWie(k)}>{t}</button>)}</div>
          <Btn s icon={Play} onClick={() => { setStart(start ? null : { text: '', sid: (ses || [])[0]?.sid || '' }); if (!ses) haalSes(); }}>Programma starten</Btn>
        </div>
        {start && <div className="tb-start">
          {ses && !ses.length ? <span>Er is niemand aangemeld op {computer}, dus een programma is nu niet zichtbaar te starten.</span> : <>
            <label>Programma<input autoFocus value={start.text} onChange={(e) => setStart({ ...start, text: e.target.value })} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') nieuw(); }} placeholder="outlook, notepad, control printers of een volledig pad" /></label>
            <label>Bij<select value={start.sid} onChange={(e) => setStart({ ...start, sid: e.target.value })}>{(ses || []).map((s) => <option key={s.z} value={s.sid}>{kort(s.u)}</option>)}</select></label>
            <Btn s v="p" disabled={!start.text.trim() || !!bezig || !ses} onClick={nieuw}>Starten</Btn><small>Opent zichtbaar op het scherm van de gebruiker, met diens eigen rechten.</small></>}
        </div>}
        <div className="vk-lijf">
          <div className="vk-vak">
            <div className="vk-rij tb-rij vk-kop">{kop('naam', 'Naam')}{kop('u', 'Gebruiker')}{kop('cpu', 'Processor')}{kop('m', 'Geheugen')}{kop('ios', 'Lezen/schrijven')}<span /></div>
            <div className="vk-scrol">
              {!d && !fout && <div className="vk-leeg"><span className="spin" />Programma's van {computer} ophalen...</div>}
              {d && !rijen.length && <div className="vk-leeg">Geen programma's gevonden.</div>}
              {rijen.map((g) => { const een = g.l.length === 1; const uit = open[g.k] && !een; const eerste = g.l[0];
                return <Fragment key={g.k}>
                  <div className={`vk-rij tb-rij${een && sel === sl(eerste) ? ' on' : ''}`} onClick={() => (een ? setSel(sl(eerste)) : setOpen({ ...open, [g.k]: !uit }))}>
                    <span className="n">{een ? <i /> : uit ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<span title={g.n}>{g.naam}{een ? '' : ` (${g.l.length})`}<small>{g.n}</small></span></span>
                    <span className="t" title={g.u}>{kort(g.u) || 'Windows'}</span>{cel(g)}
                    <span className="bh-knoppen"><Btn s icon={CircleStop} disabled={!!bezig} title={`${g.naam} stoppen`} aria-label={`${g.naam} stoppen`} onClick={(e) => { e.stopPropagation(); groepEind(g); }} /></span>
                  </div>
                  {uit && g.l.map((y) => <div key={sl(y)} className={`vk-rij tb-rij kind${sel === sl(y) ? ' on' : ''}`} onClick={() => setSel(sl(y))}>
                    <span className="n"><i /><span title={y.k}>{y.i} <small>{y.k.replace(/^("[^"]*"|\S+)\s*/, '') || y.n}</small></span></span><span className="t" />{cel(y)}
                    <span className="bh-knoppen"><Btn s icon={CircleStop} disabled={!!bezig} title="Alleen deze stoppen" aria-label={`Nummer ${y.i} stoppen`} onClick={(e) => { e.stopPropagation(); eind([y], false, `${y.d || y.n} (nummer ${y.i})`); }} /></span></div>)}
                </Fragment>; })}
            </div>
          </div>
          {x && <div className="bh-detail">
            <div className="bh-dkop"><div><b>{x.d || x.n}</b><small>{x.n} · nummer {x.i}</small></div><button type="button" onClick={() => setSel(null)} title="Sluiten" aria-label="Details sluiten"><X size={15} /></button></div>
            <div className="btns" style={{ margin: '12px 0' }}><Btn s v="d" icon={CircleStop} disabled={!!bezig} onClick={() => eind([x], false, x.d || x.n)}>Stoppen</Btn>
              {l.some((y) => y.o === x.i && y.s >= x.s) && <Btn s disabled={!!bezig} onClick={() => eind([x], true, x.d || x.n)} title="Ook alles wat dit programma zelf startte">Met onderliggende stoppen</Btn>}
              {x.p && <Btn s icon={FolderOpen} onClick={() => openMap(x.p.slice(0, x.p.lastIndexOf('\\')) || x.p, x.p.split('\\').pop())}>Map openen</Btn>}</div>
            <div className="vk-info">
              <div><span>Gebruiker</span><b>{x.u || 'Windows'}</b></div>
              {x.b && <div><span>Maker</span><b>{x.b}</b></div>}
              <div><span>Gestart</span><b>{x.s ? new Date(x.s).toLocaleString('nl-NL', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }) : ''}</b></div>
              <div><span>Gestart door</span><b>{l.find((y) => y.i === x.o && y.s <= x.s)?.n || 'programma dat al weg is'}</b></div>
              <div><span>Processor</span><b>{proc(x.cpu)} · {getal(x.c / 1000)} s in totaal</b></div>
              <div><span>Geheugen</span><b>{maat(x.m)}</b></div>
              {x.p && <div><span>Bestand</span><b className="bh-pad">{x.p}<button type="button" title="Kopiëren" aria-label="Pad kopiëren" onClick={() => kopieer(x.p)}><Copy size={12} /></button></b></div>}
              {x.k && <div><span>Opdrachtregel</span><b className="bh-pad">{x.k}<button type="button" title="Kopiëren" aria-label="Opdrachtregel kopiëren" onClick={() => kopieer(x.k)}><Copy size={12} /></button></b></div>}
            </div>
            <div className="ap-groep-l">Prioriteit</div>
            <div className="bh-opstart">{PRIO.map(([k, t, n]) => <button key={k} type="button" className={x.pr === n ? 'on' : ''} disabled={x.pr === n} onClick={() => prio(k)}>{t}</button>)}</div>
          </div>}
        </div>
        <div className="vk-voet">{d ? `${l.length - 1} programma's en onderdelen · wordt elke paar seconden bijgewerkt` : ''}{bezig && bezig !== 'nieuw' ? <><span className="spin" /> bezig...</> : ''}</div>
      </>}
      {deel === 'prest' && (pc ? <div className="tb-prest">
        <Verloop titel="Processor" groot={pc.cpu < 0 ? '…' : `${pc.cpu}%`} onder={`${pc.naam} · ${pc.kern} kernen (logisch)`} waarden={h.map((y) => y.cpu)} />
        <Verloop titel="Geheugen" groot={`${maat(gebruikt)} van ${maat(pc.mt)}`} onder={`${maat(pc.mv)} vrij · toegezegd ${maat(pc.ct - pc.cv)} van ${maat(pc.ct)}`} waarden={h.map((y) => y.mem)} />
        <Verloop titel="Schijf (tijd bezig)" groot={`${Math.round(h[h.length - 1]?.schijf || 0)}%`} onder={(pc.schijf || []).map((y) => `${y.n.replace(/^\d+ /, '')} ${y.a}% · lezen ${snel(y.l) || 0} · schrijven ${snel(y.s) || 0}`).join(' | ')} waarden={h.map((y) => y.schijf)} />
        <Verloop titel="Netwerk" groot={snel(h[h.length - 1]?.net || 0) === '0' ? 'stil' : snel(h[h.length - 1]?.net || 0)} onder={(pc.net || []).map((y) => `${y.n}: ontvangen ${snel(y.o)}, verzonden ${snel(y.v)}`).join(' | ') || 'Nu geen verkeer'} waarden={h.map((y) => y.net)} top={1e6} />
        <p>Deze computer staat {duur(pc.aan)} aan.{pc.aan > 14 * 86400 ? ' Opnieuw opstarten kan helpen bij trage of vreemde problemen.' : ''}</p>
      </div> : !fout && <div className="vk-leeg"><span className="spin" />Ophalen...</div>)}
      {deel === 'opstart' && <div className="sr-lijst">
        {!ops && !fout && <div className="vk-leeg"><span className="spin" />Ophalen...</div>}
        {ops && !ops.length && <div className="vk-leeg">Er start niets extra's mee met Windows.</div>}
        {ops && !!ops.length && <div className="tb-op kop"><span>Programma</span><span>Voor wie</span><span>Opdracht</span><span>Start mee</span></div>}
        {(ops || []).map((y) => <div key={y.id} className={`tb-op${y.aan ? '' : ' uit'}`}><b>{y.n}</b><span>{y.u ? kort(y.u) : 'Iedereen'}</span><span className="bh-mono" title={y.c}>{y.c}</span>
          <label className="tb-aan"><input type="checkbox" checked={y.aan} disabled={!!bezig} onChange={() => schakel(y)} aria-label={`${y.n} start mee met Windows`} />{y.aan ? 'Ja' : 'Nee'}</label></div>)}
        {ops && <p className="hint" style={{ padding: '4px 14px' }}>Uitzetten verwijdert niets: het programma start alleen niet meer vanzelf. Van gebruikers die niet zijn aangemeld, zie je hier niets.</p>}
      </div>}
      {deel === 'wie' && <div className="sr-lijst">
        {!ses && !fout && <div className="vk-leeg"><span className="spin" />Ophalen...</div>}
        {ses && !ses.length && <div className="vk-leeg">Er is nu niemand aangemeld op {computer}.</div>}
        {(ses || []).map((s) => { const eigen = l.filter((y) => y.z === s.z);
          return <div key={s.z} className="tb-wie"><div><b>{kort(s.u)}</b><small>{s.u} · {s.aan ? 'nu actief' : 'aangemeld, maar niet actief (verbroken of vergrendeld op afstand)'}{/^rdp/i.test(s.st) ? ' · via extern bureaublad' : ''}{eigen.length ? ` · ${eigen.length} programma's, ${maat(eigen.reduce((a, y) => a + y.m, 0))} geheugen` : ''}</small></div>
            <div className="btns">
              <Btn s icon={MessageSquare} disabled={!!bezig} onClick={() => setBericht(bericht?.z === s.z ? null : { z: s.z, text: '' })}>Bericht sturen</Btn>
              {s.sid && <Btn s icon={SquareTerminal} onClick={() => alsGebruiker(s.sid, 'ps')}>Opdracht als deze gebruiker</Btn>}
              {s.sid && <Btn s icon={Award} onClick={() => alsGebruiker(s.sid, 'pfx')}>Certificaat</Btn>}
              <Btn s icon={MonitorOff} disabled={!!bezig} onClick={() => sessie(s, 'verbreek')}>Verbreken</Btn>
              <Btn s v="d" icon={LogOut} disabled={!!bezig} onClick={() => sessie(s, 'afmelden')}>Afmelden</Btn></div>
            {bericht?.z === s.z && <div className="tb-bericht"><textarea autoFocus rows={3} maxLength={1000} aria-label="Bericht" value={bericht.text} onChange={(e) => setBericht({ ...bericht, text: e.target.value })} onKeyDown={(e) => e.stopPropagation()} placeholder="Dit bericht verschijnt meteen op het scherm van de gebruiker" /><Btn s v="p" disabled={!bericht.text.trim() || !!bezig} onClick={() => sessie(s, 'bericht', bericht.text)}>Versturen</Btn></div>}
          </div>; })}
      </div>}
    </div>);
}
