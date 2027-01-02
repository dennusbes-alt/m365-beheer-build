// Schijfruimte op een computer (v2.171): wat neemt de ruimte in, per map en per bestand. Onderdeel van het consolevenster; er wordt niets geïnstalleerd.
// Meten is alleen lezen (con.ruimte). Opruimen (v2.173, con.ruimte.weg) gaat hier ook: per regel of meerdere tegelijk. Wat niet weg mag bepaalt de backend (veld x = reden).
import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Download, File, Folder, FolderOpen, HardDrive, OctagonX, PieChart, RefreshCw, Search, Trash2 } from 'lucide-react';
import { api } from './api.js';
import { ask, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

export const maat = (b) => { let x = Number(b) || 0; const e = ['B', 'kB', 'MB', 'GB', 'TB']; let i = 0; while (x >= 1024 && i < 4) { x /= 1024; i += 1; } return `${x.toLocaleString('nl-NL', { maximumFractionDigits: i > 1 && x < 100 ? 1 : 0 })} ${e[i]}`; };
const getal = (n) => (n || 0).toLocaleString('nl-NL');
const dag = (t) => (t ? new Date(t * 1000).toLocaleDateString('nl-NL') : '');
const csvVeld = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
// bekende plekken: wat is het, en mag het weg (k: 'ja' | 'let' | 'nee')
const BEKEND = [
  [/^[a-z]:\\\$recycle\.bin$/i, 'Prullenbak', 'ja'], [/^[a-z]:\\windows\\temp$/i, 'Tijdelijke bestanden', 'ja'], [/\\appdata\\local\\temp$/i, 'Tijdelijke bestanden van deze gebruiker', 'ja'],
  [/^[a-z]:\\windows\\softwaredistribution\\download$/i, 'Gedownloade updates', 'ja'], [/^[a-z]:\\windows\.old$/i, 'Vorige Windows: weghalen met Schijfopruiming', 'let'], [/\\downloads$/i, 'Overleg eerst met de gebruiker', 'let'],
  [/^[a-z]:\\windows\\winsxs$/i, 'Hoort bij Windows, niet weghalen', 'nee'], [/^[a-z]:\\windows\\installer$/i, 'Nodig voor updates en verwijderen van programma\'s, niet weghalen', 'nee'],
  [/^[a-z]:\\pagefile\.sys$/i, 'Wisselbestand van Windows, niet weghalen', 'nee'], [/^[a-z]:\\hiberfil\.sys$/i, 'Sluimerstand van Windows, niet weghalen', 'nee'], [/^[a-z]:\\system volume information$/i, 'Herstelpunten van Windows, niet weghalen', 'nee'],
  [/\.(ost)$/i, 'Kopie van het postvak: Outlook maakt hem opnieuw aan', 'let'], [/\.(pst)$/i, 'Outlook-archief: kan de enige kopie zijn', 'nee'], [/\.(vhdx?|avhdx)$/i, 'Schijf van een virtuele computer, niet weghalen', 'nee'],
];
const bekend = (p) => BEKEND.find(([r]) => r.test(p));
const Hint = ({ p }) => { const b = bekend(p); return b ? <span className={`sr-hint ${b[2]}`}>{b[1]}</span> : null; };

export default function Schijfruimte({ id, aan, computer, openMap }) {
  const [sch, setSch] = useState(null);
  const [r, setR] = useState(null);
  const [stand, setStand] = useState(null);   // tijdens het meten
  const [fout, setFout] = useState('');
  const [tab, setTab] = useState('mappen');
  const [open, setOpen] = useState(() => new Set());
  const [q, setQ] = useState('');
  const [kies, setKies] = useState(() => new Map());   // pad -> {g, l: alleen leegmaken}
  const [ruimt, setRuimt] = useState(null);
  const weg = useRef(false); const nr = useRef(0);
  const schijven = () => api('con.schijven', { id }, { quiet: true, nobusy: true, tenant: '' }).then((x) => setSch(x.l)).catch((e) => { setSch([]); setFout(e.message); });
  useEffect(() => { weg.current = false; return () => { weg.current = true; }; }, []);
  useEffect(() => { if (aan && !sch) schijven(); }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const meet = async (p) => {
    nr.current += 1; const mijn = nr.current; const t0 = Date.now();
    setFout(''); setR(null); setQ(''); setKies(new Map()); setStand({ p, n: 0, m: 0, g: 0, sec: 0 });
    const t = setInterval(() => { if (!weg.current) api('con.ruimte.stand', { id }, { quiet: true, nobusy: true, tenant: '' }).then((s) => { if (mijn === nr.current && !weg.current) setStand((o) => o && { ...o, ...(s.fase ? s : {}), sec: Math.round((Date.now() - t0) / 1000) }); }).catch(() => {}); }, 1500);
    try {
      const x = await api('con.ruimte', { id, p }, { quiet: true, nobusy: true, tenant: '' });
      if (!weg.current) { setR(x); setOpen(new Set(x.mappen.length ? [x.mappen.find((m) => m.o === -1)?.i] : [])); setTab('mappen'); }
    } catch (e) { if (!weg.current) setFout(e.message); } finally { clearInterval(t); if (!weg.current) setStand(null); }
  };
  const stop = () => { setStand((o) => o && { ...o, stopt: true }); api('con.ruimte.stand', { id, stop: true }, { quiet: true, nobusy: true, tenant: '' }).catch(() => {}); };
  const boom = useMemo(() => {
    const kind = new Map(); const opId = new Map(); let wortel = null;
    (r?.mappen || []).forEach((m) => { opId.set(m.i, m); if (m.o === -1) wortel = m; else { if (!kind.has(m.o)) kind.set(m.o, []); kind.get(m.o).push(m); } });
    const pad = (m) => { const l = []; for (let x = m; x; x = opId.get(x.o)) l.unshift(x.n); return l.join('\\'); };
    return { kind, wortel, pad };
  }, [r]);
  const rijen = useMemo(() => {
    if (!boom.wortel) return [];
    const z = q.trim().toLowerCase();
    if (z) return r.mappen.filter((m) => m.n.toLowerCase().includes(z)).slice(0, 300).map((m) => ({ m, d: 0, pad: boom.pad(m), los: true }));
    const uit = [];
    const loop = (m, d, pad) => {
      const k = boom.kind.get(m.i) || [];
      uit.push({ m, d, pad, k: k.length, van: m });
      if (!open.has(m.i)) return;
      k.slice(0, 200).forEach((x) => loop(x, d + 1, `${pad}\\${x.n}`));
      const rest = m.g - k.reduce((a, x) => a + x.g, 0);
      if (k.length && rest > 0) uit.push({ rest, d: d + 1, pad: `${pad}|rest`, ouder: m });
    };
    loop(boom.wortel, 0, boom.wortel.n);
    return uit;
  }, [boom, open, q, r]);
  const bestanden = useMemo(() => { const z = q.trim().toLowerCase(); return (r?.bestanden || []).filter((x) => !z || x.p.toLowerCase().includes(z)); }, [r, q]);
  const wissel = (i) => setOpen((o) => { const n = new Set(o); if (n.has(i)) n.delete(i); else n.add(i); return n; });
  const basis = r?.g || 1;
  const heel = r && /^[a-z]:$/i.test(r.p);
  const ongemeten = heel && !r.half ? r.totaal - r.vrij - r.g : 0;
  const vink = (p, x) => setKies((o) => { const n = new Map(o); if (n.has(p)) n.delete(p); else n.set(p, { g: x.g, l: !!x.l }); return n; });
  const onder = (p, q2) => p.toLowerCase().startsWith(`${q2.toLowerCase()}\\`);
  const ruimOp = async (lijst) => {   // [[pad, {g, l}]]
    const los = lijst.filter(([p]) => !lijst.some(([q2]) => q2 !== p && onder(p, q2)));
    const som = los.reduce((n, [, x]) => n + x.g, 0);
    const raak = (r.bestanden || []).filter((f) => /\.(pst|a?vhdx?)$/i.test(f.p) && los.some(([p]) => onder(f.p, p)));
    const wolk = los.filter(([p]) => (r.wolk || []).some((w) => p.toLowerCase() === w.toLowerCase() || onder(p, w) || onder(w, p)));
    const eigen = los.filter(([p]) => /^[a-z]:\\users\\/i.test(p) && !/\\appdata\\/i.test(p));
    const tekst = [`Op ${computer} ruim je dit op (${maat(som)}):`, los.slice(0, 12).map(([p, x]) => `• ${p}${x.l ? ' (alleen de inhoud, de map blijft)' : ''}`).join('\n') + (los.length > 12 ? `\n• en nog ${los.length - 12}` : ''),
      'Dit gaat niet naar de prullenbak en is niet terug te halen.',
      wolk.length ? `LET OP: ${wolk.length === 1 ? wolk[0][0] : 'een deel hiervan'} staat in OneDrive of SharePoint. Verwijderen hier verwijdert het ook online en bij collega's.` : '',
      raak.length ? `LET OP: hierin zit ook ${raak.slice(0, 3).map((f) => f.p.slice(f.p.lastIndexOf('\\') + 1)).join(', ')}. Dat kan de enige kopie zijn.` : '',
      eigen.length && !wolk.length ? 'Dit zijn bestanden van de gebruiker. Overleg eerst of ze weg mogen.' : ''].filter(Boolean).join('\n\n');
    if (!await ask(tekst, 'Definitief verwijderen', true, 'Opruimen')) return;
    setRuimt({ n: 0, g: 0 });
    const t = setInterval(() => { if (!weg.current) api('con.ruimte.stand', { id }, { quiet: true, nobusy: true, tenant: '' }).then((s) => setRuimt((o) => o && { ...o, n: s.n, g: s.g })).catch(() => {}); }, 1500);
    try {
      const u = await api('con.ruimte.weg', { id, l: los.map(([p]) => p) }, { quiet: true, nobusy: true, tenant: '' });
      if (weg.current) return;
      setR((o) => bijgewerkt(o, u.l)); setKies(new Map()); schijven();
      toast(`${maat(u.g)} vrijgemaakt.${u.niet ? ` ${getal(u.niet)} ${u.niet === 1 ? 'onderdeel is' : 'onderdelen zijn'} in gebruik of afgeschermd en ${u.niet === 1 ? 'staat' : 'staan'} er nog.` : ''}${u.stop ? ' Het opruimen is gestopt.' : ''}`, u.niet || u.stop ? 'i' : 'g');
      setFout(u.niet && u.f.length ? `Niet gelukt: ${u.f.join(' | ')}` : '');
    } catch (e) { if (!weg.current) setFout(e.message); } finally { clearInterval(t); if (!weg.current) setRuimt(null); }
  };
  const gekozen = [...kies.entries()]; const gekozenG = gekozen.filter(([p]) => !gekozen.some(([q2]) => q2 !== p && onder(p, q2))).reduce((n, [, x]) => n + x.g, 0);
  const Vink = ({ p, x }) => <input type="checkbox" className="sr-vink" aria-label={`${p} kiezen`} disabled={!!x.x || !!ruimt} title={x.x || 'Kiezen om op te ruimen'} checked={kies.has(p)} onChange={() => vink(p, x)} />;
  const Weg = ({ p, x }) => <Btn s icon={Trash2} disabled={!!x.x || !!ruimt} onClick={() => ruimOp([[p, { g: x.g, l: !!x.l }]])} title={x.x || (x.l ? 'Leegmaken: de map zelf blijft' : 'Definitief verwijderen')} aria-label={x.l ? 'Leegmaken' : 'Verwijderen'} />;
  const csv = () => {
    const l = tab === 'mappen' ? [['Map', 'Grootte (MB)', 'Bestanden', 'Mappen', 'Laatst gewijzigd'], ...r.mappen.map((m) => [boom.pad(m), Math.round(m.g / 1048576), m.c, m.d, dag(m.t)])]
      : [['Bestand', 'Grootte (MB)', 'Gewijzigd'], ...bestanden.map((x) => [x.p, Math.round(x.g / 1048576), dag(x.t)])];
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([`\uFEFF${l.map((x) => x.map(csvVeld).join(';')).join('\r\n')}`], { type: 'text/csv;charset=utf-8' }));
    a.download = `Schijfruimte-${computer}-${tab}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const ouder = (p) => p.slice(0, p.lastIndexOf('\\')) || p;
  return (
    <div className="bh sr">
      <div className="vk-nav">
        <span className="bh-titel"><PieChart size={17} /> Schijfruimte</span>
        {(sch || []).map((s) => { const vol = s.g ? (s.g - s.v) / s.g : 0; return (
          <button key={s.p} type="button" className={`sr-schijf${vol > 0.9 ? ' vol' : ''}${(stand?.p || r?.p) === s.p ? ' on' : ''}`} disabled={!!stand} onClick={() => meet(s.p)} title={`${s.p} meten`}>
            <HardDrive size={18} /><span><b>{s.p} {s.n}</b><i><u style={{ width: `${Math.round(vol * 100)}%` }} /></i><small>{maat(s.v)} vrij van {maat(s.g)}</small></span></button>); })}
        {!sch && <span className="hint" style={{ margin: 0 }}>Schijven ophalen...</span>}
        {r && !stand && <Btn s icon={RefreshCw} onClick={() => { schijven(); meet(r.p); }}>Opnieuw meten</Btn>}
      </div>
      {fout && <div className="con-fout" role="alert">{fout}</div>}
      {stand && <div className="vk-leeg" role="status"><span className="spin" /><b>{stand.stopt ? 'Stoppen...' : `${stand.p} meten`}</b>
        <span>{getal(stand.n)} bestanden in {getal(stand.m)} mappen, {maat(stand.g)} · {stand.sec} s</span>
        <Btn s icon={OctagonX} disabled={stand.stopt} onClick={stop}>Stoppen en tonen wat er al is</Btn></div>}
      {!r && !stand && !fout && <div className="vk-leeg"><HardDrive size={34} /><b>Kies een schijf om te meten</b><span>Je ziet daarna welke mappen en bestanden de meeste ruimte innemen. Wat weg mag, kun je hier meteen opruimen. Er wordt niets geïnstalleerd.</span></div>}
      {r && !stand && <>
        <div className="vk-nav sr-balk">
          <div className="bh-filters" role="tablist">{[['mappen', 'Mappen', r.m], ['bestanden', 'Grootste bestanden', r.bestanden.length]].map(([k, l, n]) => <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l} <em>{getal(n)}</em></button>)}</div>
          <span className="sr-tot"><b>{maat(r.g)}</b> gemeten in {getal(r.n)} bestanden</span>
          <span className="lb-velden"><input aria-label="Zoeken" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder={tab === 'mappen' ? 'Map zoeken' : 'Bestand zoeken'} /><Btn s icon={Download} onClick={csv}>Excel (CSV)</Btn></span>
        </div>
        {(gekozen.length > 0 || ruimt) && <div className="sr-kies" role="status">{ruimt ? <><span className="spin" /><b>Opruimen...</b><span>{getal(ruimt.n)} bestanden weg, {maat(ruimt.g)} vrij</span><Btn s icon={OctagonX} onClick={stop}>Stoppen</Btn></>
          : <><b>{getal(gekozen.length)} gekozen, {maat(gekozenG)}</b><Btn s v="d" icon={Trash2} onClick={() => ruimOp(gekozen)}>Verwijderen</Btn><Btn s onClick={() => setKies(new Map())}>Keuze wissen</Btn></>}</div>}
        {(r.half || r.over > 0 || r.dicht > 0 || ongemeten > 2 ** 30 || boom.wortel?.w > 0) && <div className="sr-opm">
          {r.half && <span><b>Nog niet compleet:</b> het meten is eerder gestopt.</span>}
          {r.over > 0 && <span>{getal(r.over)} OneDrive- of SharePoint-mappen overgeslagen, omdat Windows die eerst moet ophalen.</span>}
          {boom.wortel?.w > 0 && <span>{maat(boom.wortel.w)} staat alleen online (OneDrive) en neemt hier geen ruimte in.</span>}
          {ongemeten > 2 ** 30 && <span>{maat(ongemeten)} is van Windows zelf, zoals herstelpunten, en kan niet per map getoond worden.</span>}
          {r.dicht > 0 && <span>{getal(r.dicht)} mappen zijn afgeschermd.</span>}</div>}
        <div className="sr-lijst" role={tab === 'mappen' ? 'tree' : 'list'}>
          {tab === 'mappen' ? rijen.map((x) => (x.rest ? (
            <div key={x.pad} className="sr-rij rest" style={{ '--d': x.d }}><span /><span className="sr-naam"><File size={15} /> Losse bestanden en kleine mappen</span><Balk deel={x.rest / (x.ouder.g || 1)} /><span className="sr-g">{maat(x.rest)}</span><span /><span /><span /></div>) : (
            <div key={x.m.i} role="treeitem" aria-expanded={x.k ? open.has(x.m.i) : undefined} className={`sr-rij${kies.has(x.pad) ? ' gek' : ''}`} style={{ '--d': x.d }}>
              <Vink p={x.pad} x={x.m} />
              <button type="button" className="sr-naam" disabled={!x.k} onClick={() => wissel(x.m.i)} title={x.pad}>{x.k ? open.has(x.m.i) ? <ChevronDown size={15} /> : <ChevronRight size={15} /> : <i />}<Folder size={16} /><span>{x.los ? x.pad : x.m.n}<Hint p={x.pad} /></span></button>
              <Balk deel={x.los || x.d === 0 ? x.m.g / basis : x.m.g / (rijOuder(r, x.m)?.g || basis)} /><span className="sr-g">{maat(x.m.g)}</span><span className="sr-k">{getal(x.m.c)} bestanden</span><span className="sr-k">{dag(x.m.t)}</span>
              <span className="sr-knop"><Btn s icon={FolderOpen} onClick={() => openMap(x.pad)} title="Openen in Bestanden">Openen</Btn><Btn s icon={Search} onClick={() => meet(x.pad)} title="Alleen deze map meten: toont ook de kleinere mappen" aria-label="Alleen deze map meten" /><Weg p={x.pad} x={x.m} /></span></div>)))
            : bestanden.map((x) => (
              <div key={x.p} role="listitem" className={`sr-rij best${kies.has(x.p) ? ' gek' : ''}`}><Vink p={x.p} x={x} /><span className="sr-naam" title={x.p}><File size={16} /><span><b>{x.p.slice(x.p.lastIndexOf('\\') + 1)}</b><small>{ouder(x.p)}</small><Hint p={x.p} /></span></span>
                <Balk deel={x.g / (bestanden[0]?.g || 1)} zonder /><span className="sr-g">{maat(x.g)}</span><span /><span className="sr-k">{dag(x.t)}</span>
                <span className="sr-knop"><Btn s icon={FolderOpen} onClick={() => openMap(ouder(x.p), x.p.slice(x.p.lastIndexOf('\\') + 1))} title="Openen in Bestanden">Openen</Btn><Weg p={x.p} x={x} /></span></div>))}
          {((tab === 'mappen' && !rijen.length) || (tab === 'bestanden' && !bestanden.length)) && <div className="vk-leeg"><span>{q ? 'Niets gevonden.' : 'Geen bestanden groter dan 1 MB.'}</span></div>}
        </div>
      </>}
    </div>);
}

// de meting bijwerken zonder opnieuw te meten: wat weg is eraf, ook bij de mappen erboven
function bijgewerkt(r, l) {
  const op = new Map(r.mappen.map((m) => [m.i, { ...m }]));
  const pad = (m) => { const d = []; for (let x = m; x; x = op.get(x.o)) d.unshift(x.n); return d.join('\\').toLowerCase(); };
  const per = new Map([...op.values()].map((m) => [pad(m), m])); let { bestanden } = r; let g = 0;
  l.forEach((x) => {
    const p = x.p.toLowerCase(); let m = per.get(p); g += x.g;
    const mapje = m; if (!m) m = per.get(p.slice(0, p.lastIndexOf('\\')));
    for (let o = m; o; o = op.get(o.o)) { o.g = Math.max(0, o.g - x.g); }
    if (mapje || !x.er) bestanden = bestanden.filter((f) => f.p.toLowerCase() !== p && !f.p.toLowerCase().startsWith(`${p}\\`));
    if (mapje) [...per.entries()].forEach(([q, k]) => { if (q.startsWith(`${p}\\`) || (q === p && !x.er)) op.delete(k.i); });
  });
  return { ...r, mappen: [...op.values()], bestanden, g: Math.max(0, r.g - g), vrij: r.vrij + g };
}

const ouders = new WeakMap();
function rijOuder(r, m) { let k = ouders.get(r); if (!k) { k = new Map(r.mappen.map((x) => [x.i, x])); ouders.set(r, k); } return k.get(m.o); }
function Balk({ deel, zonder }) { const p = Math.min(100, Math.max(0, deel * 100)); return <span className="sr-deel"><i><u style={{ width: `${p}%` }} /></i>{!zonder && <small>{p < 1 && p > 0 ? '<1' : Math.round(p)}%</small>}</span>; }
