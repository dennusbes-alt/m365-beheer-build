// Werken als de aangemelde gebruiker (v2.172): PowerShell en CMD met diens eigen rechten, en een certificaat (PFX) bij die gebruiker zetten.
// Backend h_taken (con.als.*, con.pfx*). Elke opdracht is een los proces; de map waarin je staat blijft bewaard. Het wachtwoord van de PFX staat alleen in dit venster.
import { useEffect, useRef, useState } from 'react';
import { Award, Check, Eye, EyeOff, OctagonX, RefreshCw, SquareTerminal, Terminal, UserRound } from 'lucide-react';
import { api } from './api.js';
import { toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const Q = { quiet: true, nobusy: true, tenant: '' };
const kort = (u) => (u || '').split('\\').pop();
const datum = (x) => new Date(`${x}T12:00`).toLocaleDateString('nl-NL', { day: 'numeric', month: 'long', year: 'numeric' });
const oud = { ps: [], cmd: [] };   // eerdere opdrachten, alleen in het geheugen
const LEEG = { naam: '', data: '', w: '', zien: false, exp: false, wortel: false };

function Pfx({ id, s, computer }) {
  const [f, setF] = useState(LEEG);
  const [inh, setInh] = useState(null);
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  const [klaar, setKlaar] = useState(null);
  const [l, setL] = useState(null);
  const veld = useRef(null); const beurt = useRef(0);
  const lijst = () => { setL(null); api('con.certs', { id, sid: s.sid }, Q).then((r) => setL(r.l)).catch((e) => setL({ fout: e.message })); };
  useEffect(() => { lijst(); setKlaar(null); }, [s.sid]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // kijken of het wachtwoord past; er gaat nog niets naar de computer
    setInh(null); setFout(''); if (!f.data) return undefined;
    const n = ++beurt.current;
    const t = setTimeout(() => api('con.pfx.lees', { id, data: f.data, password: f.w }, Q).then((r) => n === beurt.current && setInh(r)).catch((e) => n === beurt.current && setFout(e.message)), f.w ? 350 : 0);
    return () => clearTimeout(t);
  }, [f.data, f.w]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = (file) => {
    if (!file) return; setKlaar(null);
    if (file.size > 2e6) { setFout('Dit bestand is te groot voor een certificaat.'); return; }
    const r = new FileReader(); r.onload = () => setF({ ...LEEG, naam: file.name, data: String(r.result).split(',')[1] || '' }); r.onerror = () => setFout('Het bestand is niet te lezen.'); r.readAsDataURL(file);
  };
  const zet = async () => {
    setBezig(true); setFout('');
    try {
      const r = await api('con.pfx', { id, sid: s.sid, wie: s.u, data: f.data, password: f.w, exportable: f.exp, root: f.wortel }, Q);
      setKlaar(r); setF(LEEG); if (veld.current) veld.current.value = ''; lijst();
    } catch (e) { setFout(e.message); } finally { setBezig(false); }
  };
  const c = inh?.cert;
  return (
    <div className="ag-pfx">
      <div className="ag-form">
        <h3>Certificaat bij {kort(s.u)} zetten</h3>
        <label className={`ag-bestand${f.data ? ' vol' : ''}`} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); kies(e.dataTransfer.files[0]); }}>
          <Award size={22} /><span><b>{f.naam || 'Kies het certificaatbestand'}</b><small>{f.naam ? 'Klik om een ander bestand te kiezen' : 'Een .pfx- of .p12-bestand, of sleep het hierheen'}</small></span>
          <input ref={veld} type="file" accept=".pfx,.p12" onChange={(e) => kies(e.target.files[0])} /></label>
        <label>Wachtwoord van het certificaat<span className="ag-w"><input type={f.zien ? 'text' : 'password'} autoComplete="new-password" spellCheck={false} value={f.w} disabled={!f.data} onChange={(e) => setF({ ...f, w: e.target.value })} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && inh) zet(); }} placeholder="Plak hier het wachtwoord" />
          <button type="button" onClick={() => setF({ ...f, zien: !f.zien })} aria-label={f.zien ? 'Wachtwoord verbergen' : 'Wachtwoord tonen'}>{f.zien ? <EyeOff size={16} /> : <Eye size={16} />}</button></span></label>
        {fout && <div className={f.w || !f.data ? 'note err' : 'note'} role="alert">{fout}</div>}
        {inh && !c && <div className="note">De app kan niet in dit oude soort bestand kijken. Windows op de computer van de gebruiker controleert het wachtwoord.</div>}
        {c && <div className={`note ${c.expired ? 'err' : 'ok'}`}><b>{c.name}</b><br />Uitgegeven door {c.issuer}. {c.expired ? `Verlopen op ${datum(c.to)}.` : `Geldig tot en met ${datum(c.to)}${c.days < 30 ? ` (nog ${c.days} dagen)` : ''}.`}</div>}
        {inh?.roots?.length > 0 && <label className="ag-vink"><input type="checkbox" checked={f.wortel} onChange={(e) => setF({ ...f, wortel: e.target.checked })} /><span>Uitgever {inh.roots.map((r) => r.name).join(', ')} ook vertrouwen op deze computer<small>Alleen als je zeker weet dat dit de eigen uitgever van de klant of leverancier is. Geldt voor iedereen op {computer}.</small></span></label>}
        {inh && <label className="ag-vink"><input type="checkbox" checked={f.exp} onChange={(e) => setF({ ...f, exp: e.target.checked })} /><span>De gebruiker mag het certificaat later met sleutel exporteren<small>Meestal niet nodig; uit is veiliger.</small></span></label>}
        <div className="btns"><Btn v="p" icon={Award} disabled={!inh || bezig} onClick={zet}>{bezig ? 'Bezig...' : `Bij ${kort(s.u)} zetten`}</Btn></div>
        {klaar && <div className="note ok" role="status"><Check size={16} /> <b>{klaar.name}</b> staat bij {kort(s.u)}, met persoonlijke sleutel. Sluit programma's die het certificaat nodig hebben (zoals de browser) en open ze opnieuw.
          {klaar.untrusted.length > 0 && <><br />De uitgever {klaar.untrusted.join(', ')} wordt op deze computer nog niet vertrouwd. Is dat nodig, kies het bestand dan opnieuw en zet het vinkje bij de uitgever.</>}</div>}
        <p className="hint">Bestand en wachtwoord gaan versleuteld naar de computer en komen daar niet op de schijf. Het wachtwoord komt ook niet in het verslag op het ticket.</p>
      </div>
      <div className="ag-lijst"><h3>Certificaten van {kort(s.u)} <button type="button" onClick={lijst} title="Opnieuw ophalen" aria-label="Certificaten opnieuw ophalen"><RefreshCw size={14} /></button></h3>
        {!l && <div className="vk-leeg"><span className="spin" />Ophalen...</div>}
        {l?.fout && <div className="note err">{l.fout}</div>}
        {Array.isArray(l) && !l.length && <p className="hint">Deze gebruiker heeft nog geen persoonlijke certificaten.</p>}
        {Array.isArray(l) && l.map((x) => <div key={x.thumb} className={`ag-cert${x.expired ? ' uit' : ''}`}><b>{x.name}</b><span>{x.issuer}</span><small>{x.expired ? 'Verlopen op' : 'Geldig tot en met'} {datum(x.to)}</small></div>)}
      </div>
    </div>);
}

export default function AlsGebruiker({ id, aan, computer, keuze }) {
  const [ses, setSes] = useState(null);
  const [fout, setFout] = useState('');
  const [sid, setSid] = useState('');
  const [soort, setSoort] = useState('ps');
  const [t, setT] = useState({});        // sid|soort -> uitvoer
  const [map, setMap] = useState({});    // sid|soort -> map
  const [run, setRun] = useState(null);  // {k, id}
  const [regel, setRegel] = useState('');
  const weg = useRef(false); const inv = useRef(null); const scherm = useRef(null); const pos = useRef(-1); const loopt = useRef(null);
  useEffect(() => { weg.current = false; return () => { weg.current = true; if (loopt.current) api('con.als.stop', { id, run: loopt.current }, Q).catch(() => {}); }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const haal = () => { setFout(''); api('con.sessies', { id }, Q).then((r) => { const l = r.l.filter((x) => x.sid); setSes(l); setSid((o) => (l.some((x) => x.sid === o) ? o : (l.find((x) => x.aan) || l[0])?.sid || '')); }).catch((e) => { setFout(e.message); setSes((o) => o || []); }); };
  useEffect(() => { if (aan) haal(); }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (keuze) { setSid(keuze.sid); setSoort(keuze.soort); } }, [keuze]);
  const s = (ses || []).find((x) => x.sid === sid); const k = `${sid}|${soort}`; const tekst = t[k] || '';
  useEffect(() => { if (scherm.current) scherm.current.scrollTop = scherm.current.scrollHeight; }, [t, k, run]);
  useEffect(() => { if (aan && !run) inv.current?.focus(); }, [aan, k, run, s?.sid]);
  const erbij = (kk, x) => setT((o) => ({ ...o, [kk]: ((o[kk] || '') + x.replace(/\r+\n/g, '\n').replace(/\r/g, '\n')).slice(-400000) }));
  const prompt = soort === 'ps' ? `PS ${map[k] || `~${kort(s?.u)}`}> ` : `${map[k] || `~${kort(s?.u)}`}>`;
  const voer = async () => {
    const x = regel; const kk = k; if (run || !s || !x.trim()) return;
    const g = oud[soort]; if (g[g.length - 1] !== x) g.push(x); pos.current = -1; setRegel('');
    if (/^\s*(cls|clear|clear-host)\s*$/i.test(x)) { setT((o) => ({ ...o, [kk]: '' })); return; }
    erbij(kk, `${prompt}${x.replace(/\n/g, '\n>> ')}\n`); setRun({ k: kk, id: '' });
    try {
      const r = await api('con.als.start', { id, sid: s.sid, wie: s.u, shell: soort, text: x, map: map[kk] || '' }, Q);
      loopt.current = r.run; if (weg.current) { api('con.als.stop', { id, run: r.run }, Q).catch(() => {}); return; }
      setRun({ k: kk, id: r.run }); let van = 0; let mis = 0;
      while (!weg.current && loopt.current === r.run) {
        let q; try { q = await api('con.als.lees', { id, run: r.run, van }, Q); mis = 0; } catch (e) { if (loopt.current !== r.run) break; mis += 1; if (mis > 2) throw e; await new Promise((z) => setTimeout(z, 800)); continue; }   // eslint-disable-line no-await-in-loop, no-continue
        if (q.x) erbij(kk, q.x); van = q.van;
        if (q.done) { if (q.map) setMap((o) => ({ ...o, [kk]: q.map })); if (q.weg) erbij(kk, q.weg === 'gestopt' ? '[De opdracht is op de computer afgebroken.]\n' : '[De opdracht is niet gestart. Is de gebruiker nog aangemeld, of houdt de beveiliging van deze computer het tegen?]\n'); else if (q.code && soort === 'cmd') erbij(kk, `[Klaar met code ${q.code}]\n`); break; }
      }
    } catch (e) { erbij(kk, `[${e.message}]\n`); } finally { loopt.current = null; if (!weg.current) setRun(null); }
  };
  const stop = async () => { const r = loopt.current; if (!r) return; loopt.current = null; erbij(run.k, '[Gestopt]\n'); await api('con.als.stop', { id, run: r }, Q).catch((e) => toast(e.message, 'e')); setRun(null); };
  const toets = (e) => {
    e.stopPropagation(); const g = oud[soort];
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); voer(); }
    else if (e.key === 'ArrowUp' && g.length && !regel.slice(0, e.target.selectionStart).includes('\n')) { e.preventDefault(); pos.current = Math.max(0, pos.current === -1 ? g.length - 1 : pos.current - 1); setRegel(g[pos.current]); }
    else if (e.key === 'ArrowDown' && pos.current !== -1 && !regel.slice(e.target.selectionEnd).includes('\n')) { e.preventDefault(); pos.current += 1; if (pos.current >= g.length) { pos.current = -1; setRegel(''); } else setRegel(g[pos.current]); }
  };
  return (
    <div className="bh ag">
      <div className="vk-nav">
        <span className="bh-titel"><UserRound size={17} /> Als gebruiker</span>
        {ses && !!ses.length && <select aria-label="Gebruiker" style={{ width: 'auto', maxWidth: 300 }} value={sid} disabled={!!run} onChange={(e) => setSid(e.target.value)}>{ses.map((x) => <option key={x.z} value={x.sid}>{x.u}{x.aan ? '' : ' (niet actief)'}</option>)}</select>}
        <Btn s icon={RefreshCw} onClick={haal} disabled={!!run} title="Opnieuw kijken wie er is aangemeld" aria-label="Opnieuw kijken wie er is aangemeld" />
        <div className="bh-filters">{[['ps', 'PowerShell', Terminal], ['cmd', 'CMD', SquareTerminal], ['pfx', 'Certificaat (PFX)', Award]].map(([w, l, I]) => <button key={w} type="button" className={soort === w ? 'on' : ''} disabled={!!run} onClick={() => setSoort(w)}><I size={14} /> {l}</button>)}</div>
        {run && <Btn s v="d" icon={OctagonX} disabled={!run.id} onClick={stop}>Stop</Btn>}
      </div>
      {fout && <div className="con-fout" role="alert">{fout}</div>}
      {!ses && <div className="vk-leeg"><span className="spin" />Kijken wie er is aangemeld op {computer}...</div>}
      {ses && !ses.length && !fout && <div className="vk-leeg"><UserRound size={34} /><b>Er is nu niemand aangemeld</b><span>Een opdracht of certificaat voor een gebruiker kan alleen als die gebruiker op {computer} is aangemeld. Vraag de gebruiker zich aan te melden en klik daarna op vernieuwen.</span></div>}
      {s && soort === 'pfx' && <Pfx id={id} s={s} computer={computer} />}
      {s && soort !== 'pfx' && <div className="con-scherm ag-scherm" ref={scherm} onMouseUp={() => { if (!window.getSelection().toString()) inv.current?.focus(); }}>
        {!tekst && <div className="con-hint">{soort === 'ps' ? 'PowerShell' : 'CMD'} als {s.u}, met de gewone rechten van deze gebruiker (niet als beheerder). Handig voor diens eigen mappen, netwerkstations, printers en instellingen. Elke opdracht staat op zichzelf: de map blijft bewaard, variabelen niet. Zet wat bij elkaar hoort in één opdracht (Shift+Enter = nieuwe regel).</div>}
        <pre>{tekst}<span className="con-inv">{run ? <span className="con-cursor" /> : <><span className="con-prompt">{prompt}</span><textarea ref={inv} value={regel} rows={Math.max(1, regel.split('\n').length)} spellCheck={false} autoCapitalize="off" autoCorrect="off" aria-label={`Opdracht als ${s.u}`} onChange={(e) => setRegel(e.target.value)} onKeyDown={toets} /></>}</span></pre>
      </div>}
    </div>);
}
