// Verkenner op een computer (v2.82): onderdeel van het consolevenster. Alles gebeurt in de app zelf: Windows Verkenner en Finder doen niet mee,
// behalve als bron om bestanden vanuit te slepen. Werkt op Windows en Mac hetzelfde.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ArrowUpToLine, CheckCircle2, ChevronRight, ClipboardPaste, Copy, Download, File, FileArchive, FileCode2, FileImage, FileText, Folder, FolderPlus, FolderUp, HardDrive, Home, Info,
  Link2, Monitor, Pencil, RefreshCw, Scissors, Search, Square, Trash2, Upload, UserRound, X, XCircle } from 'lucide-react';
import { api } from './api.js';
import { ask, openModal, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const RIJ = 34;
const STUK = 1048576;
export const maat = (n) => { if (n < 0 || n == null) return ''; const e = ['B', 'kB', 'MB', 'GB', 'TB']; let i = 0; let x = n; while (x >= 1024 && i < 4) { x /= 1024; i += 1; } return `${x.toLocaleString('nl-NL', { maximumFractionDigits: i && x < 100 ? 1 : 0 })} ${e[i]}`; };
const datum = (t) => (t > 0 ? new Date(t * 1000).toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const bij = (map, n) => (map.endsWith('\\') ? map + n : `${map}\\${n}`);
const ouder = (p) => { const x = p.replace(/\\+$/, ''); const i = x.lastIndexOf('\\'); if (i < 0) return ''; const o = x.slice(0, i); return /^[A-Za-z]:$/.test(o) ? `${o}\\` : /^\\\\[^\\]*$/.test(o) ? '' : o; };
const basis = (p) => p.replace(/\\+$/, '').split('\\').pop() || p;
const ext = (n) => { const i = n.lastIndexOf('.'); return i > 0 ? n.slice(i + 1).toLowerCase() : ''; };
const SOORT = { zip: 'Zipbestand', '7z': 'Archief', rar: 'Archief', png: 'Afbeelding', jpg: 'Afbeelding', jpeg: 'Afbeelding', gif: 'Afbeelding', bmp: 'Afbeelding', svg: 'Afbeelding', txt: 'Tekst', log: 'Logboek', csv: 'CSV', pdf: 'PDF', docx: 'Word', doc: 'Word', xlsx: 'Excel', xls: 'Excel', pptx: 'PowerPoint',
  exe: 'Programma', msi: 'Installatieprogramma', dll: 'Systeemonderdeel', lnk: 'Snelkoppeling', ps1: 'PowerShell-script', bat: 'Opdrachtbestand', cmd: 'Opdrachtbestand', reg: 'Registerbestand', ini: 'Instellingen', json: 'JSON', xml: 'XML', pst: 'Outlook-gegevens', ost: 'Outlook-gegevens' };
const soort = (x) => (x.m ? (x.a & 1024 ? 'Koppeling' : 'Map') : SOORT[ext(x.n)] || (ext(x.n) ? `${ext(x.n).toUpperCase()}-bestand` : 'Bestand'));
function Icoon({ x }) {
  if (x.m) return x.a & 1024 ? <Link2 size={17} className="vk-map" /> : <Folder size={17} className="vk-map" fill="currentColor" fillOpacity={0.25} />;
  const e = ext(x.n);
  if (/^(zip|7z|rar|cab|gz)$/.test(e)) return <FileArchive size={17} className="vk-zip" />;
  if (/^(png|jpe?g|gif|bmp|svg|ico|webp|tiff?)$/.test(e)) return <FileImage size={17} className="vk-img" />;
  if (/^(ps1|bat|cmd|vbs|js|py|xml|json|html?|css|reg|ini|config|yml|yaml)$/.test(e)) return <FileCode2 size={17} className="vk-code" />;
  if (/^(txt|log|csv|docx?|xlsx?|pdf|md|rtf|pptx?)$/.test(e)) return <FileText size={17} className="vk-doc" />;
  return <File size={17} className="vk-file" />;
}
const coll = new Intl.Collator('nl', { numeric: true, sensitivity: 'base' });

// Slepen: ook mappen, met hun hele inhoud
async function uitSleep(items) {
  const uit = []; const mappen = [];
  const loop = async (e, pad) => {
    if (e.isFile) uit.push({ f: await new Promise((ok, nee) => e.file(ok, nee)), rel: pad + e.name });   // eslint-disable-line no-await-in-loop
    else if (e.isDirectory) {
      mappen.push(pad + e.name);
      const r = e.createReader(); let l;
      do { l = await new Promise((ok, nee) => r.readEntries(ok, nee)); for (const y of l) await loop(y, `${pad}${e.name}/`); } while (l.length);   // eslint-disable-line no-await-in-loop, no-restricted-syntax
    }
  };
  for (const e of items) await loop(e, '');   // eslint-disable-line no-await-in-loop, no-restricted-syntax
  return { bestanden: uit, mappen };
}
const b64 = (blob) => new Promise((ok, nee) => { const r = new FileReader(); r.onload = () => ok(String(r.result).slice(String(r.result).indexOf(',') + 1)); r.onerror = () => nee(new Error('Het bestand kon niet gelezen worden.')); r.readAsDataURL(blob); });
const vraag = (titel, beginwaarde, knop, hint) => openModal((close) => <Vraag titel={titel} begin={beginwaarde} knop={knop} hint={hint} close={close} />);
function Vraag({ titel, begin, knop, hint, close }) {
  const [x, setX] = useState(begin || '');
  const r = useRef(null);
  useEffect(() => { const e = r.current; e?.focus(); const i = (begin || '').lastIndexOf('.'); e?.setSelectionRange(0, i > 0 ? i : e.value.length); }, [begin]);
  return <><h3>{titel}</h3><input ref={r} value={x} onChange={(e) => setX(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && x.trim()) close(x.trim()); if (e.key === 'Escape') close(null); }} style={{ width: '100%' }} />
    {hint && <div className="hint">{hint}</div>}
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="button" className="btn p" disabled={!x.trim()} onClick={() => close(x.trim())}>{knop}</button></div></>;
}

export default function Verkenner({ id, open, aan, naar, computer }) {
  const [start, setStart] = useState(null);
  const [pad, setPad] = useState('');
  const [lijst, setLijst] = useState(null);
  const [meta, setMeta] = useState({});
  const [fout, setFout] = useState('');
  const [laadt, setLaadt] = useState(false);
  const [sel, setSel] = useState(() => new Set());
  const [sort, setSort] = useState({ k: 'n', op: 1 });
  const [verborgen, setVerborgen] = useState(false);
  const [filter, setFilter] = useState('');
  const [resultaat, setResultaat] = useState(null);   // zoeken in submappen
  const [adres, setAdres] = useState(null);
  const [klem, setKlem] = useState(null);
  const [menu, setMenu] = useState(null);
  const [sleep, setSleep] = useState(false);
  const [bezig, setBezig] = useState('');
  const [over, setOver] = useState([]);
  const [wachtrij, setWachtrij] = useState(0);
  const [paneel, setPaneel] = useState(true);
  const [scroll, setScroll] = useState(0);
  const [hoog, setHoog] = useState(500);
  const gesch = useRef({ l: [], i: -1 }); const nr = useRef(0); const anker = useRef(0); const el = useRef(null); const kies = useRef(null); const kiesMap = useRef(null); const padRef = useRef(''); const rij = useRef([]); const loopt = useRef(0); const weg = useRef(false); const klaarN = useRef(new Set()); const poll = useRef(null); const typ = useRef({ t: 0, x: '' }); const gestopt = useRef(new Set()); const uploads = useRef(new Map());
  const doe = useCallback((a, x = {}) => api('con.best', { id, a, ...x }, { quiet: true, nobusy: true, tenant: '' }), [id]);
  const meld = (e) => toast(e.message, 'e');

  const ga = useCallback(async (p, opt = {}) => {
    nr.current += 1; const mijn = nr.current;
    setLaadt(true); setFout(''); if (!opt.stil) { setResultaat(null); setFilter(''); setMenu(null); }
    try {
      const r = await doe('ls', { p });
      if (mijn !== nr.current || weg.current) return false;
      setPad(r.p); padRef.current = r.p; setLijst(r.l); setMeta({ meer: r.meer, vrij: r.vrij });
      if (!opt.stil) { setSel(new Set(opt.kies ? [opt.kies] : [])); setScroll(0); if (el.current) el.current.scrollTop = 0; } else setSel((o) => new Set([...o].filter((n) => r.l.some((x) => x.n === n))));
      if (opt.kies) setSel(new Set([opt.kies]));
      if (!opt.stil && !opt.gesch) { const g = gesch.current; if (g.l[g.i] !== r.p) { g.l = [...g.l.slice(0, g.i + 1), r.p].slice(-100); g.i = g.l.length - 1; } }
      return true;
    } catch (e) { if (mijn === nr.current && !weg.current) { if (opt.stil) meld(e); else setFout(e.message); } return false; } finally { if (mijn === nr.current) setLaadt(false); }
  }, [doe]);
  const naarStart = useCallback(() => { nr.current += 1; setPad(''); padRef.current = ''; setLijst(null); setResultaat(null); setFout(''); setSel(new Set()); setLaadt(false); const g = gesch.current; if (g.l[g.i] !== '') { g.l = [...g.l.slice(0, g.i + 1), '']; g.i = g.l.length - 1; } }, []);
  const begin = useCallback(async () => {
    setFout(''); setLaadt(true);
    try { const r = await doe('start'); if (weg.current) return; setStart(r); if (!padRef.current && gesch.current.i < 0) { gesch.current = { l: [''], i: 0 }; } } catch (e) { if (!weg.current) setFout(e.message); } finally { setLaadt(false); }
  }, [doe]);
  useEffect(() => { weg.current = false; return () => { weg.current = true; clearTimeout(poll.current); rij.current = []; }; }, []);
  useEffect(() => { if (aan && open && !start && !laadt && !fout) begin(); }, [aan, open]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (naar) { setVerborgen(true); ga(/^[a-z]:$/i.test(naar.p) ? `${naar.p}\\` : naar.p, { kies: naar.n }); } }, [naar]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!el.current) return undefined; const o = new ResizeObserver(() => el.current && setHoog(el.current.clientHeight)); o.observe(el.current); return () => o.disconnect(); }, [pad, !!lijst, !!resultaat]); // eslint-disable-line react-hooks/exhaustive-deps
  const stap = (d) => { const g = gesch.current; if (g.i + d < 0 || g.i + d >= g.l.length) return; g.i += d; const p = g.l[g.i]; if (p) ga(p, { gesch: true }); else { nr.current += 1; setPad(''); padRef.current = ''; setLijst(null); setResultaat(null); setFout(''); setSel(new Set()); } };
  const omhoog = () => { if (resultaat) { setResultaat(null); return; } const o = ouder(pad); if (o) ga(o, { kies: basis(pad) }); else naarStart(); };
  const vernieuw = () => (padRef.current ? ga(padRef.current, { stil: true }) : begin());

  const bron = resultaat ? resultaat.l : lijst;
  const items = useMemo(() => {
    if (!bron) return [];
    const q = filter.trim().toLowerCase();
    const l = bron.filter((x) => (verborgen || !(x.a & 6)) && (!q || resultaat || x.n.toLowerCase().includes(q)));
    const f = { n: (a, b) => coll.compare(a.n, b.n), t: (a, b) => a.t - b.t, g: (a, b) => a.g - b.g, s: (a, b) => coll.compare(soort(a), soort(b)) }[sort.k];
    return l.sort((a, b) => (a.m !== b.m ? (a.m ? -1 : 1) : f(a, b) * sort.op || coll.compare(a.n, b.n)));
  }, [bron, verborgen, filter, sort, resultaat]);
  const sleutel = (x) => (x.p ? bij(x.p, x.n) : x.n);
  const volledig = (x) => bij(x.p || pad, x.n);
  const gekozen = items.filter((x) => sel.has(sleutel(x)));
  const verb = bron ? bron.length - items.length : 0;

  // ---------------------------------------------------------------- overdracht
  const peil = useCallback(async () => {
    clearTimeout(poll.current);
    let r; try { r = await api('con.best.stand', { id }, { quiet: true, nobusy: true, tenant: '' }); } catch { return; }
    if (weg.current) return;
    setOver(r.x);
    let verversen = false;
    r.x.forEach((x) => { if (!['wacht', 'bezig'].includes(x.stand) && !klaarN.current.has(x.id)) { klaarN.current.add(x.id); if (x.stand === 'klaar' && x.soort === 'op') verversen = true; if (x.stand === 'klaar' && x.soort === 'neer') toast(`${x.naam} staat in Downloads.`, 'g'); } });
    if (verversen && padRef.current && !rij.current.length) ga(padRef.current, { stil: true });
    if (r.x.some((x) => ['wacht', 'bezig'].includes(x.stand)) || loopt.current || rij.current.length) poll.current = setTimeout(peil, 600);
  }, [id, ga]);
  const upload = useCallback(async (u) => {
    let x = null;
    try {
      const r = await api('con.best.op', { id, dir: u.dir, rel: u.rel, groot: u.f.size, tijd: u.f.lastModified, mode: u.mode }, { quiet: true, nobusy: true, tenant: '' });
      x = r.x; uploads.current.set(x, u);
      let i = 0;
      const werk = async () => { while (i < r.n && !weg.current && !gestopt.current.has(x)) { const n = i; i += 1; const d = await b64(u.f.slice(n * STUK, (n + 1) * STUK)); await api('con.best.stuk', { id, x, i: n, d }, { quiet: true, nobusy: true, tenant: '' }); } };   // eslint-disable-line no-await-in-loop
      await Promise.all([werk(), werk(), werk(), werk()]);
    } catch (e) {
      if (x && !gestopt.current.has(x)) { gestopt.current.add(x); api('con.best.stop', { id, x }, { quiet: true, nobusy: true, tenant: '' }).catch(() => {}); }
      if (!weg.current && !/gestopt/.test(e.message)) toast(`${u.rel}: ${e.message}`, 'e');
    }
  }, [id]);
  const pomp = useCallback(() => {
    while (loopt.current < 2 && rij.current.length && !weg.current) {
      const u = rij.current.shift(); loopt.current += 1; setWachtrij(rij.current.length);
      upload(u).finally(() => { loopt.current -= 1; setWachtrij(rij.current.length); pomp(); peil(); });
    }
    if (!poll.current || loopt.current) { clearTimeout(poll.current); poll.current = setTimeout(peil, 300); }
  }, [upload, peil]);
  const uploaden = async (bestanden, mappen, dir) => {
    if (!dir) { toast('Open eerst de map waar de bestanden naartoe moeten.', 'e'); return; }
    if (!bestanden.length && !mappen.length) return;
    setBezig('Voorbereiden...');
    try {
      if (mappen.length) for (let i = 0; i < mappen.length; i += 1000) await doe('mkpad', { l: mappen.slice(i, i + 1000).map((m) => bij(dir, m.replace(/\//g, '\\'))) }); // eslint-disable-line no-await-in-loop
      const paden = bestanden.map((b) => bij(dir, b.rel.replace(/\//g, '\\')));
      const best = new Set();
      for (let i = 0; i < paden.length; i += 2000) (await doe('bestaat', { l: paden.slice(i, i + 2000) })).l.forEach((p) => best.add(p)); // eslint-disable-line no-await-in-loop
      let mode = '';
      if (best.size) {
        mode = await openModal((close) => <><h3>{best.size === 1 ? `${basis([...best][0])} bestaat al` : `${best.size} bestanden bestaan al`}</h3><div className="hint">Wat wil je doen?</div>
          <div className="foot"><button type="button" className="btn" onClick={() => close('stop')}>Annuleren</button><button type="button" className="btn" onClick={() => close('sla')}>Overslaan</button><button type="button" className="btn" onClick={() => close('beide')}>Beide houden</button><button type="button" className="btn p" onClick={() => close('over')}>Vervangen</button></div></>);
        if (!mode || mode === 'stop') return;
      }
      bestanden.forEach((b, i) => { if (!(mode === 'sla' && best.has(paden[i]))) rij.current.push({ ...b, dir, mode: best.has(paden[i]) ? mode : '' }); });
      setPaneel(true); pomp(); if (!bestanden.length) vernieuw();
    } catch (e) { meld(e); } finally { setBezig(''); }
  };
  const gekozenBestanden = (e, map) => { const l = [...e.target.files].map((f) => ({ f, rel: map ? f.webkitRelativePath || f.name : f.name })); e.target.value = ''; const m = new Set(); if (map) l.forEach((x) => { const d = x.rel.split('/').slice(0, -1); d.forEach((_, i) => m.add(d.slice(0, i + 1).join('/'))); }); uploaden(l, [...m], padRef.current); };
  const laatVallen = async (e) => {
    e.preventDefault(); e.stopPropagation(); setSleep(false);
    const dir = resultaat ? '' : padRef.current;   // meteen vastleggen en loslaten: het venster waar je uit sleept wacht nooit op de app
    const ent = [...e.dataTransfer.items].filter((i) => i.kind === 'file').map((i) => i.webkitGetAsEntry()).filter(Boolean);
    if (!ent.length) return;
    if (!dir) { toast('Open eerst de map waar de bestanden naartoe moeten.', 'e'); return; }
    setTimeout(() => uitSleep(ent).then((r) => uploaden(r.bestanden, r.mappen, dir)).catch(() => toast('Het gesleepte kon niet gelezen worden. Gebruik de knop Uploaden.', 'e')), 0);
  };
  const download = async (l = gekozen, zip = false) => {
    if (!l.length) return;
    const z = zip || l.some((x) => x.m);
    if (!z && l.length > 20 && !await ask(`${l.length} losse bestanden downloaden? Als één zipbestand gaat sneller.`, 'Los downloaden')) return;
    try { await api('con.best.neer', { id, l: l.map(volledig), zip: z, naam: l.length === 1 ? l[0].n : basis(pad).replace(':', '') || 'bestanden' }, { quiet: true, nobusy: true, tenant: '' }); setPaneel(true); peil(); } catch (e) { meld(e); }
  };
  const stopX = (x) => { gestopt.current.add(x.id); api('con.best.stop', { id, x: x.id }, { quiet: true, nobusy: true, tenant: '' }).then(peil).catch(() => {}); };

  // ---------------------------------------------------------------- acties
  const lang = async (tekst, a, x) => { setBezig(tekst); try { const r = await doe(a, x); if (r.f?.length) toast(`Niet gelukt: ${r.f.slice(0, 4).join(' · ')}${r.f.length > 4 ? ` en ${r.f.length - 4} andere` : ''}`, 'e'); return r; } catch (e) { meld(e); return null; } finally { setBezig(''); vernieuw(); } };
  const nieuweMap = async () => { const n = await vraag('Nieuwe map', 'Nieuwe map', 'Maken'); if (!n) return; try { await doe('mkdir', { p: pad, naam: n }); ga(pad, { stil: true, kies: n }); } catch (e) { meld(e); } };
  const hernoem = async (x) => { const n = await vraag('Naam wijzigen', x.n, 'Wijzigen'); if (!n || n === x.n) return; try { await doe('naam', { p: volledig(x), naam: n }); setResultaat(null); ga(pad, { stil: true, kies: n }); } catch (e) { meld(e); } };
  const verwijder = async (l = gekozen) => {
    if (!l.length) return;
    if (!await ask(`${l.length === 1 ? `"${l[0].n}"` : `${l.length} onderdelen`} definitief verwijderen van ${computer}?\n\nDit gaat niet naar de prullenbak en is niet terug te draaien.${l.some((x) => x.m) ? ' Mappen gaan weg met alles wat erin zit.' : ''}`, 'Definitief verwijderen')) return;
    const r = await lang('Verwijderen...', 'weg', { l: l.map(volledig) });
    if (r) { if (resultaat) setResultaat((o) => o && ({ ...o, l: o.l.filter((y) => !l.includes(y)) })); if (r.n) toast(`${r.n} verwijderd.`, 'g'); }
  };
  const naarKlem = (soortK, l = gekozen) => { if (!l.length) return; setKlem({ a: soortK, l: l.map(volledig) }); toast(`${l.length} ${soortK === 'zet' ? 'geknipt' : 'gekopieerd'}. Ga naar de doelmap en kies Plakken.`, 'g'); };
  const plakken = async () => { if (!klem || !pad) return; const r = await lang(klem.a === 'zet' ? 'Verplaatsen...' : 'Kopiëren...', klem.a, { p: pad, l: klem.l }); if (r && klem.a === 'zet') setKlem(null); };
  const zip = async (l = gekozen) => { const n = await vraag('Inpakken', `${l.length === 1 ? l[0].n.replace(/\.[^.]+$/, '') : basis(pad).replace(':', '')}.zip`, 'Inpakken'); if (!n) return; const r = await lang('Inpakken...', 'zip', { p: pad, naam: /\.zip$/i.test(n) ? n : `${n}.zip`, l: l.map(volledig) }); if (r?.overN) toast(`${r.overN} bestand(en) overgeslagen (in gebruik of geen toegang).`, 'e'); };
  const bekijk = async (x) => {
    setBezig('Openen...');
    try {
      const r = await doe('lees', { p: volledig(x) });
      if (r.binair) { setBezig(''); if (await ask(`${x.n} is geen tekstbestand. Downloaden naar deze computer?`, 'Downloaden')) download([x]); return; }
      openModal((close) => <><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} /> {x.n}</h3><pre className="vk-lees">{r.x}</pre>{r.groot > 262144 && <div className="hint">Alleen de eerste 256 kB van {maat(r.groot)}.</div>}
        <div className="foot"><button type="button" className="btn" onClick={() => navigator.clipboard.writeText(r.x).then(() => toast('Gekopieerd.', 'g'))}><Copy size={14} /> Kopiëren</button><button type="button" className="btn p" onClick={() => { close(); download([x]); }}><Download size={14} /> Downloaden</button></div></>, { xl: true });
    } catch (e) { meld(e); } finally { setBezig(''); }
  };
  const openen = (x) => { if (x.m) ga(volledig(x)); else bekijk(x); };
  const eigenschappen = async (l = gekozen) => {
    const paden = l.length ? l.map(volledig) : [pad];
    setBezig('Eigenschappen ophalen...');
    try {
      const r = await doe('info', { l: paden });
      const R = ([a, b]) => (b ? <div key={a}><span>{a}</span><b>{b}</b></div> : null);
      openModal(() => <><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Info size={18} /> {paden.length === 1 ? basis(paden[0]) : `${paden.length} onderdelen`}</h3><div className="vk-info">
        {[['Plaats', paden.length === 1 ? ouder(paden[0]) : pad], ['Grootte', `${r.deel ? 'minstens ' : ''}${maat(r.groot)} (${Number(r.groot).toLocaleString('nl-NL')} bytes)`], ['Inhoud', r.mappen ? `${r.bestanden.toLocaleString('nl-NL')} bestanden, ${r.mappen.toLocaleString('nl-NL')} mappen${r.fouten ? `, ${r.fouten} niet leesbaar` : ''}` : ''], ['Gemaakt', r.gemaakt], ['Gewijzigd', r.gewijzigd], ['Eigenaar', r.eigenaar], ['Versie', r.versie], ['Uitgever', r.bedrijf]].map(R)}</div>
        {r.rechten?.length > 0 && <><label className="f">Rechten</label><div className="vk-rechten">{r.rechten.map((x) => <div key={x}>{x}</div>)}</div></>}</>, { wide: true });
    } catch (e) { meld(e); } finally { setBezig(''); }
  };
  const zoek = async () => { const q = filter.trim(); if (q.length < 2 || !pad) return; setBezig(`Zoeken naar "${q}" in ${basis(pad)} en submappen...`); try { const r = await doe('zoek', { p: pad, q }); setResultaat({ l: r.l, q, meer: r.meer }); setSel(new Set()); if (el.current) el.current.scrollTop = 0; } catch (e) { meld(e); } finally { setBezig(''); } };
  const stopActie = () => api('con.best.stopactie', { id }, { quiet: true, nobusy: true, tenant: '' }).catch(() => {});

  const klik = (x, i, e) => {
    const k = sleutel(x);
    if (e.shiftKey) { const a = Math.min(anker.current, i); const b = Math.max(anker.current, i); setSel(new Set(items.slice(a, b + 1).map(sleutel))); return; }
    anker.current = i;
    if (e.ctrlKey || e.metaKey) setSel((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n; }); else setSel(new Set([k]));
  };
  const toon = (i) => { const c = el.current; if (!c) return; if (i * RIJ < c.scrollTop) c.scrollTop = i * RIJ; else if ((i + 1) * RIJ > c.scrollTop + c.clientHeight) c.scrollTop = (i + 1) * RIJ - c.clientHeight; };
  const toets = (e) => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
    const mod = e.ctrlKey || e.metaKey; const t = e.key;
    const pak = (f) => { e.preventDefault(); e.stopPropagation(); f(); };
    if (mod && t.toLowerCase() === 'a') pak(() => setSel(new Set(items.map(sleutel))));
    else if (mod && t.toLowerCase() === 'c' && !window.getSelection().toString()) pak(() => naarKlem('kopie'));
    else if (mod && t.toLowerCase() === 'x') pak(() => naarKlem('zet'));
    else if (mod && t.toLowerCase() === 'v') pak(plakken);
    else if (mod && t.toLowerCase() === 'l') pak(() => setAdres(pad));
    else if (t === 'F2' && gekozen.length === 1) pak(() => hernoem(gekozen[0]));
    else if (t === 'F5') pak(vernieuw);
    else if (t === 'Delete') pak(() => verwijder());
    else if (t === 'Backspace') pak(omhoog);
    else if (e.altKey && t === 'ArrowLeft') pak(() => stap(-1));
    else if (e.altKey && t === 'ArrowRight') pak(() => stap(1));
    else if (t === 'Enter' && gekozen.length === 1) pak(() => openen(gekozen[0]));
    else if (t === 'Escape' && (menu || sel.size || resultaat)) pak(() => { if (menu) setMenu(null); else if (sel.size) setSel(new Set()); else setResultaat(null); });
    else if (['ArrowDown', 'ArrowUp', 'Home', 'End', 'PageDown', 'PageUp'].includes(t) && items.length) pak(() => {
      const nu = items.findIndex((x) => sel.has(sleutel(x))); const n = Math.floor(hoog / RIJ) - 1;
      const i = Math.max(0, Math.min(items.length - 1, t === 'Home' ? 0 : t === 'End' ? items.length - 1 : nu < 0 ? 0 : nu + { ArrowDown: 1, ArrowUp: -1, PageDown: n, PageUp: -n }[t]));
      anker.current = i; setSel(new Set([sleutel(items[i])])); toon(i);
    });
    else if (t.length === 1 && !mod && !e.altKey) pak(() => {   // beginletters typen = ernaartoe
      const nu = Date.now(); typ.current = { t: nu, x: (nu - typ.current.t < 900 ? typ.current.x : '') + t.toLowerCase() };
      const i = items.findIndex((x) => x.n.toLowerCase().startsWith(typ.current.x)); if (i >= 0) { anker.current = i; setSel(new Set([sleutel(items[i])])); toon(i); }
    });
  };
  const rechts = (e, x, i) => { e.preventDefault(); e.stopPropagation(); if (x && !sel.has(sleutel(x))) { anker.current = i; setSel(new Set([sleutel(x)])); } const k = e.currentTarget.closest('.vk').getBoundingClientRect(); setMenu({ x: Math.min(e.clientX - k.left, k.width - 235), y: Math.min(e.clientY - k.top, Math.max(0, k.height - (x ? 350 : 210))), item: !!x }); };
  const kolom = (k, l) => <button type="button" className={`vk-k ${k}`} onClick={() => setSort((s) => ({ k, op: s.k === k ? -s.op : 1 }))}>{l}{sort.k === k && (sort.op > 0 ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}</button>;
  const van = Math.max(0, Math.floor(scroll / RIJ) - 8); const tot = Math.min(items.length, van + Math.ceil(hoog / RIJ) + 20);
  const kruimels = useMemo(() => { const m = /^(\\\\[^\\]+\\[^\\]+|[A-Za-z]:)\\?(.*)$/.exec(pad); if (!m) return []; let p = /:$/.test(m[1]) ? `${m[1]}\\` : m[1]; const u = [{ n: m[1], p }]; m[2].split('\\').filter(Boolean).forEach((d) => { p = bij(p, d); u.push({ n: d, p }); }); return u; }, [pad]);
  const actief = over.filter((x) => ['wacht', 'bezig'].includes(x.stand));
  const doorvoer = actief.reduce((a, x) => a + x.snel, 0);
  const een = gekozen.length === 1 ? gekozen[0] : null;
  const M = ({ i: I, l, f, uit, t, rood }) => <button type="button" disabled={uit} className={rood ? 'rood' : ''} onClick={() => { setMenu(null); f(); }}><I size={15} /><span>{l}</span>{t && <em>{t}</em>}</button>;
  if (!open) return null;
  return (
    <div className="vk" role="application" aria-label="Verkenner" tabIndex={-1} onKeyDown={toets} onClick={() => menu && setMenu(null)}
      onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; if (!sleep) setSleep(true); }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setSleep(false); }} onDrop={laatVallen}>
      <div className="vk-nav">
        <Btn s icon={ArrowLeft} title="Terug (Alt+pijl links)" disabled={gesch.current.i <= 0} onClick={() => stap(-1)} /><Btn s icon={ArrowRight} title="Vooruit (Alt+pijl rechts)" disabled={gesch.current.i >= gesch.current.l.length - 1} onClick={() => stap(1)} />
        <Btn s icon={ArrowUp} title="Bovenliggende map (Backspace)" disabled={!pad} onClick={omhoog} /><Btn s icon={RefreshCw} title="Vernieuwen (F5)" onClick={vernieuw} />
        <div className="vk-adres" onClick={() => adres === null && setAdres(pad)}>
          {adres !== null ? <input autoFocus value={adres} onFocus={(e) => e.target.select()} onChange={(e) => setAdres(e.target.value)} onBlur={() => setAdres(null)} placeholder="C:\map of \\server\share"
            onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Escape') setAdres(null); if (e.key === 'Enter') { let p = adres.trim().replace(/^"|"$/g, '').replace(/\//g, '\\'); if (/^[a-z]:$/i.test(p)) p += '\\'; setAdres(null); if (p) ga(p); else naarStart(); } }} />
            : <><button type="button" onClick={(e) => { e.stopPropagation(); naarStart(); }} title="Deze computer"><Monitor size={14} /> {pad ? '' : computer}</button>
              {kruimels.map((k) => <span key={k.p}><ChevronRight size={13} /><button type="button" onClick={(e) => { e.stopPropagation(); ga(k.p); }}>{k.n}</button></span>)}</>}
        </div>
        <div className="vk-zoek"><Search size={14} /><input value={filter} disabled={!pad} onChange={(e) => setFilter(e.target.value)} placeholder="Filter, Enter = ook submappen" onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') zoek(); if (e.key === 'Escape') { setFilter(''); setResultaat(null); } }} />{(filter || resultaat) && <button type="button" onClick={() => { setFilter(''); setResultaat(null); }}><X size={13} /></button>}</div>
      </div>
      <div className="vk-acties">
        <Btn s v="p" icon={Upload} disabled={!pad || !!resultaat} onClick={() => kies.current.click()} title={pad ? 'Bestanden van deze computer naar deze map (slepen kan ook)' : 'Open eerst een map'}>Uploaden</Btn>
        <Btn s icon={FolderUp} disabled={!pad || !!resultaat} onClick={() => kiesMap.current.click()} title="Een hele map uploaden">Map uploaden</Btn>
        <Btn s v="p" icon={Download} disabled={!gekozen.length} onClick={() => download()} title="Naar Downloads op deze computer; mappen als zip">Downloaden</Btn>
        <i />
        <Btn s icon={FolderPlus} disabled={!pad || !!resultaat} onClick={nieuweMap}>Nieuwe map</Btn><Btn s icon={Pencil} disabled={!een} onClick={() => hernoem(een)} title="Naam wijzigen (F2)" /><Btn s icon={Copy} disabled={!gekozen.length} onClick={() => naarKlem('kopie')} title="Kopiëren (Ctrl+C)" /><Btn s icon={Scissors} disabled={!gekozen.length} onClick={() => naarKlem('zet')} title="Knippen (Ctrl+X)" />
        <Btn s icon={ClipboardPaste} disabled={!klem || !pad || !!resultaat} onClick={plakken} title="Plakken (Ctrl+V)" /><Btn s icon={FileArchive} disabled={!gekozen.length || !!resultaat} onClick={() => zip()} title="Inpakken als zip" /><Btn s icon={Info} disabled={!pad} onClick={() => eigenschappen()} title="Eigenschappen" /><Btn s icon={Trash2} disabled={!gekozen.length} onClick={() => verwijder()} title="Verwijderen (Delete)" />
        <label className="vk-vink"><input type="checkbox" checked={verborgen} onChange={(e) => setVerborgen(e.target.checked)} /> Verborgen items</label>
        <input ref={kies} type="file" multiple hidden onChange={(e) => gekozenBestanden(e, false)} /><input ref={kiesMap} type="file" webkitdirectory="" hidden onChange={(e) => gekozenBestanden(e, true)} />
      </div>
      <div className="vk-lijf">
        <nav className="vk-zij">
          <button type="button" className={!pad ? 'on' : ''} onClick={naarStart}><Monitor size={15} /> Deze computer</button>
          {start?.schijven.filter((s) => s.klaar).map((s) => <button type="button" key={s.p} className={pad.toLowerCase().startsWith(s.p.toLowerCase()) ? 'on' : ''} onClick={() => ga(s.p)}><HardDrive size={15} /> <span>{s.naam || 'Schijf'} ({s.p.slice(0, 2)})</span></button>)}
          {start?.profielen.map((p) => <div key={p.p} className="vk-prof"><button type="button" className={pad === p.p ? 'on' : ''} onClick={() => ga(p.p)} title={p.p}><UserRound size={15} /> <span>{p.naam}</span>{p.nu && <em>nu</em>}</button>
            {p.nu && Object.entries(p.m).map(([n, q]) => <button type="button" key={n} className={`sub${pad === q ? ' on' : ''}`} onClick={() => ga(q)} title={q}><Folder size={14} /> <span>{n}</span></button>)}</div>)}
        </nav>
        <div className="vk-vak">
          {fout && <div className="vk-fout"><XCircle size={18} /><div>{fout}</div><Btn s onClick={() => (start ? ga(pad || 'C:\\') : begin())}>Opnieuw</Btn></div>}
          {!start && !fout && <div className="vk-leeg"><span className="spin" /><b>Verkenner starten op {computer}</b></div>}
          {start && !pad && !fout && <div className="vk-start">
            <h4>Schijven</h4><div className="vk-tegels">{start.schijven.map((s) => <button type="button" key={s.p} disabled={!s.klaar} onClick={() => ga(s.p)}><HardDrive size={26} /><span><b>{s.naam || (s.soort === 'Network' ? 'Netwerkschijf' : s.soort === 'CDRom' ? 'Cd/dvd' : 'Lokale schijf')} ({s.p.slice(0, 2)})</b>
              {s.klaar ? <><span className={`vk-balk${s.vrij / s.groot < 0.1 ? ' vol' : ''}`}><i style={{ width: `${100 - (s.vrij / s.groot) * 100}%` }} /></span><small>{maat(s.vrij)} vrij van {maat(s.groot)}</small></> : <small>niet beschikbaar</small>}</span></button>)}</div>
            {start.profielen.length > 0 && <><h4>Gebruikers</h4><div className="vk-tegels">{start.profielen.map((p) => <button type="button" key={p.p} onClick={() => ga(p.m.Bureaublad && p.nu ? p.p : p.p)}><UserRound size={26} /><span><b>{p.naam}</b><small>{p.nu ? 'nu aangemeld' : p.p}</small></span></button>)}</div></>}
            {start.wie && <div className="hint">Aangemeld: {start.wie}. De verkenner werkt als SYSTEM: netwerkschijven van de gebruiker zie je hier niet; typ in de adresbalk eventueel \\server\share.</div>}
          </div>}
          {pad && !fout && <>
            <div className="vk-rij vk-kop">{kolom('n', 'Naam')}{kolom('t', 'Gewijzigd')}{kolom('s', 'Soort')}{kolom('g', 'Grootte')}</div>
            <div className={`vk-scrol${laadt && !lijst ? ' laadt' : ''}`} ref={el} onScroll={(e) => setScroll(e.currentTarget.scrollTop)} onClick={(e) => { if (e.target === e.currentTarget) setSel(new Set()); }} onContextMenu={(e) => rechts(e, null)}>
              <div style={{ height: items.length * RIJ, position: 'relative' }} onClick={(e) => { if (e.target === e.currentTarget) setSel(new Set()); }}>
                {items.slice(van, tot).map((x, j) => { const i = van + j; const k = sleutel(x); return (
                  <div key={k} className={`vk-rij${sel.has(k) ? ' on' : ''}${x.a & 6 ? ' verb' : ''}${klem?.a === 'zet' && klem.l.includes(volledig(x)) ? ' knip' : ''}`} style={{ position: 'absolute', top: i * RIJ, left: 0, right: 0 }}
                    onClick={(e) => klik(x, i, e)} onDoubleClick={() => openen(x)} onContextMenu={(e) => rechts(e, x, i)}>
                    <span className="n" title={x.n}><input type="checkbox" checked={sel.has(k)} onClick={(e) => e.stopPropagation()} onChange={() => { anker.current = i; setSel((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n; }); }} aria-label={`${x.n} kiezen`} /><Icoon x={x} /><span>{x.n}{x.p && <small>{x.p}</small>}</span></span>
                    <span className="t">{datum(x.t)}</span><span className="s">{soort(x)}</span><span className="g">{x.m ? '' : maat(x.g)}</span>
                  </div>); })}
              </div>
              {!items.length && !laadt && <div className="vk-leeg">{resultaat ? 'Niets gevonden.' : filter ? 'Niets met deze naam in deze map. Enter = ook in submappen zoeken.' : verb ? 'Alleen verborgen items in deze map.' : <><FolderUp size={30} /><b>Deze map is leeg</b><span>Sleep bestanden hierheen om ze te uploaden.</span></>}</div>}
            </div></>}
        </div>
      </div>
      {(over.length > 0 || wachtrij > 0) && <div className="vk-over">
        <button type="button" className="vk-overkop" onClick={() => setPaneel((x) => !x)}><ArrowUpToLine size={14} /> <b>{actief.length || wachtrij ? `${actief.length + wachtrij} overdracht(en) bezig` : 'Overdrachten klaar'}</b>{doorvoer > 0 && <span>{maat(doorvoer)}/s</span>}<em>{paneel ? 'inklappen' : 'tonen'}</em></button>
        {paneel && <div className="vk-overlijst">{[...over].reverse().slice(0, 60).map((x) => { const p = x.groot ? Math.min(100, (x.af / x.groot) * 100) : x.stand === 'klaar' ? 100 : 0; const druk = ['wacht', 'bezig'].includes(x.stand); const rest = druk && x.snel ? Math.ceil((x.groot - x.af) / x.snel) : 0; return (
          <div key={x.id} className={`vk-x ${x.stand}`}>{x.soort === 'op' ? <Upload size={15} /> : <Download size={15} />}<span className="nm" title={x.pad}>{x.naam}</span><span className="vk-balk"><i style={{ width: `${p}%` }} /></span>
            <span className="st">{x.stand === 'klaar' ? <><CheckCircle2 size={14} /> {maat(x.groot)}{x.fout ? ` · ${x.fout}` : ''}</> : x.stand === 'fout' ? <><XCircle size={14} /> {x.fout}</> : x.stand === 'gestopt' ? 'gestopt' : x.stand === 'wacht' ? 'wacht' : x.groot ? `${maat(x.af)} van ${maat(x.groot)}${rest ? ` · nog ${rest > 90 ? `${Math.round(rest / 60)} min` : `${rest} s`}` : ''}` : 'inpakken...'}</span>
            {druk ? <button type="button" title="Stoppen" onClick={() => stopX(x)}><Square size={13} /></button> : x.lokaal ? <button type="button" title="Aanwijzen in Downloads" onClick={() => api('con.best.tonen', { id, x: x.id }, { nobusy: true, tenant: '' }).catch(() => {})}><Folder size={14} /></button> : <span />}</div>); })}</div>}
      </div>}
      <div className="vk-voet">{bezig ? <><span className="spin" /> {bezig} <button type="button" onClick={stopActie}>stoppen</button></> : <>{resultaat ? `${items.length} gevonden voor "${resultaat.q}"${resultaat.meer ? ' (niet alles doorzocht)' : ''}` : pad ? `${items.length.toLocaleString('nl-NL')} items${meta.meer ? ' (de eerste 20.000)' : ''}${verb && !filter ? ` · ${verb} verborgen` : ''}` : ''}
        {gekozen.length > 0 && <b>{gekozen.length} gekozen{gekozen.some((x) => !x.m) ? ` (${maat(gekozen.reduce((a, x) => a + Math.max(0, x.g), 0))})` : ''}</b>}{laadt && lijst && <span className="spin" />}<span style={{ marginLeft: 'auto' }}>{pad && meta.vrij ? `${maat(meta.vrij)} vrij` : ''}</span></>}</div>
      {menu && <div className="vk-menu" style={{ left: menu.x, top: menu.y }} onClick={(e) => e.stopPropagation()}>
        {menu.item ? <>{een && <M i={een.m ? Folder : FileText} l={een.m ? 'Openen' : 'Bekijken'} t="Enter" f={() => openen(een)} />}<M i={Download} l="Downloaden" f={() => download()} /><M i={FileArchive} l="Downloaden als zip" f={() => download(gekozen, true)} /><hr />
          <M i={Copy} l="Kopiëren" t="Ctrl+C" f={() => naarKlem('kopie')} /><M i={Scissors} l="Knippen" t="Ctrl+X" f={() => naarKlem('zet')} />{een && <M i={Pencil} l="Naam wijzigen" t="F2" f={() => hernoem(een)} />}<M i={Link2} l="Pad kopiëren" f={() => navigator.clipboard.writeText(gekozen.map(volledig).join('\r\n')).then(() => toast('Pad gekopieerd.', 'g'))} /><hr />
          {!resultaat && <M i={FileArchive} l="Inpakken" f={() => zip()} />}{een && ext(een.n) === 'zip' && !een.m && <M i={FolderUp} l="Uitpakken" f={() => lang('Uitpakken...', 'unzip', { p: volledig(een) })} />}<M i={Info} l="Eigenschappen" f={() => eigenschappen()} /><M i={Trash2} l="Verwijderen" t="Del" rood f={() => verwijder()} /></>
          : <><M i={RefreshCw} l="Vernieuwen" t="F5" f={vernieuw} /><M i={FolderPlus} l="Nieuwe map" uit={!!resultaat} f={nieuweMap} /><M i={ClipboardPaste} l="Plakken" t="Ctrl+V" uit={!klem || !!resultaat} f={plakken} /><M i={Upload} l="Uploaden" uit={!!resultaat} f={() => kies.current.click()} /><M i={Info} l="Eigenschappen van deze map" f={() => eigenschappen([])} /></>}
      </div>}
      {sleep && <div className="vk-drop"><Upload size={38} /><b>{pad && !resultaat ? `Loslaten om te uploaden naar ${basis(pad)}` : 'Open eerst een map'}</b></div>}
    </div>);
}
