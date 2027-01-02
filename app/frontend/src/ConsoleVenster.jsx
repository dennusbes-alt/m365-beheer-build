// Justdata console (v2.81): interactieve PowerShell en CMD (als SYSTEM) op een computer, in een venster van de app. De app praat versleuteld
// met het Datto-component op de computer (backend h_console). Venster dicht = sessie op de computer stopt.
import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { Activity, ClipboardCopy, Cog, Database, Eraser, FolderOpen, ListTree, MonitorPlay, OctagonX, Search, ShieldCheck, SquareTerminal, Terminal, UserRound, X, Network, PieChart } from 'lucide-react';
import { act, api } from './api.js';
import { toast } from './overlays.jsx';
import { Btn } from './ui.jsx';
import { openTicket } from './store.jsx';

const Verkenner = lazy(() => import('./Verkenner.jsx'));
const Rdp = lazy(() => import('./Rdp.jsx'));
const Services = lazy(() => import('./Services.jsx'));
const Register = lazy(() => import('./Register.jsx'));
const Logboeken = lazy(() => import('./Logboeken.jsx'));
const Schijfruimte = lazy(() => import('./Schijfruimte.jsx'));
const Netwerkscan = lazy(() => import('./Netwerkscan.jsx'));
const Taakbeheer = lazy(() => import('./Taakbeheer.jsx'));
const AlsGebruiker = lazy(() => import('./AlsGebruiker.jsx'));
const ANSI = /\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\x07/g;   // eslint-disable-line no-control-regex
// Uitvoer achter elkaar: losse \r (voortgang) overschrijft de regel, \b wist een teken
function plak(oud, x) {
  const t = oud + x.replace(ANSI, '').replace(/\r+\n/g, '\n');
  if (!/[\r\b]/.test(t)) return t;
  return t.split('\n').map((r) => { let u = r.endsWith('\r') ? r.slice(0, -1) : r; u = u.slice(u.lastIndexOf('\r') + 1); while (/[^\b]\b/.test(u)) u = u.replace(/[^\b]\b/, ''); return u; }).join('\n');
}
const MAX = 400000;   // tekens op het scherm per shell
const geschiedenis = { ps: [], cmd: [] };   // alleen in het geheugen, nooit op schijf

// Zonder ticket is er geen plek voor een verslag: dan die zin weglaten en dat eerlijk zeggen
const voet = (ticket, t) => (ticket?.id ? t : `Zonder ticket geopend: er komt geen verslag. ${t.replace(' en komt als interne notitie op het ticket', '').split(/(?<=\.) /).filter((z) => !/op het ticket/.test(z)).join(' ')}`);

export default function ConsoleVenster({ uid, name, shell: shell0, ticket, onClose, onMin, onInfo }) {
  const [id, setId] = useState(null);
  const [fout, setFout] = useState('');
  const [st, setSt] = useState({ state: 'start', info: {} });
  const [shell, setShell] = useState(['cmd', 'best', 'rdp', 'svc', 'reg', 'evt', 'ruimte', 'net', 'taak', 'als'].includes(shell0) ? shell0 : 'ps');
  const [svc, setSvc] = useState(shell0 === 'svc');   // services en register: net als de verkenner na openen blijven bestaan
  const [reg, setReg] = useState(shell0 === 'reg');
  const [evt, setEvt] = useState(shell0 === 'evt');
  const [ruimte, setRuimte] = useState(shell0 === 'ruimte');
  const [net, setNet] = useState(shell0 === 'net');
  const [taak, setTaak] = useState(shell0 === 'taak');
  const [als, setAls] = useState(shell0 === 'als');
  const [alsKeuze, setAlsKeuze] = useState(null);   // gebruiker en soort, gekozen in Taakbeheer
  const [naar, setNaar] = useState(null);   // map (en bestand) uit Schijfruimte openen in Bestanden
  const [rdp, setRdp] = useState(shell0 === 'rdp');
  const [best, setBest] = useState(shell0 === 'best');   // verkenner geopend: blijft daarna bestaan, ook als je naar PowerShell gaat
  const [t, setT] = useState({ ps: '', cmd: '' });
  const [prompt, setPrompt] = useState('PS> ');
  const [bezig, setBezig] = useState(false);   // PowerShell-opdracht loopt
  const [cmdAan, setCmdAan] = useState(false);
  const [regel, setRegel] = useState('');
  const [zoek, setZoek] = useState(null);
  const [sec, setSec] = useState(0);
  const pos = useRef({ ps: -1, cmd: -1, concept: '' });
  const inv = useRef(null); const scherm = useRef(null); const volg = useRef(true); const idRef = useRef(null); const weg = useRef(false);
  const erbij = (s, x) => setT((o) => { const n = plak(o[s], x); return { ...o, [s]: n.length > MAX ? n.slice(-MAX) : n }; });
  useEffect(() => {
    if (onInfo) onInfo({ number: '', title: `Console ${name}` });
    let na = 0;
    const stroom = async () => {
      let mis = 0;
      while (!weg.current) {
        try {
          const r = await api('con.stroom', { id: idRef.current, na }, { quiet: true, nobusy: true, tenant: '' });   // eslint-disable-line no-await-in-loop
          mis = 0; na = r.last;
          if (weg.current) return;
          for (const l of r.lines) {
            if (l.t === 'out') erbij(l.s, l.x);
            else if (l.t === 'prompt') { setPrompt(l.x); setBezig(false); }
            else if (l.t === 'klaar') { setCmdAan(false); erbij('cmd', '\n[CMD is afgesloten. Typ een opdracht om opnieuw te beginnen.]\n'); } else if (l.t === 'einde') setFout(`Sessie beëindigd: ${l.x}.`);
            else if (l.t === 'melding') toast(l.x, 'e');
          }
          setSt({ state: r.state, info: r.info });
          if (r.state === 'klaar') return;
        } catch { mis += 1; if (mis > 5) { setFout('De verbinding met de console is weg.'); setSt((o) => ({ ...o, state: 'klaar' })); return; } await new Promise((k) => setTimeout(k, 600)); }   // eslint-disable-line no-await-in-loop
      }
    };
    api('con.start', { uid, name, ticketId: ticket?.id || null, noTicket: !ticket?.id, ticketNumber: ticket?.number || '', company: ticket?.company || '' }, { quiet: true, nobusy: true, tenant: '' }).then((r) => {
      if (weg.current) { api('con.sluit', { id: r.id }, { quiet: true, nobusy: true, tenant: '' }).catch(() => {}); return; }
      idRef.current = r.id; setId(r.id); window.dispatchEvent(new CustomEvent('jd-klok')); stroom();
    }).catch((e) => { setFout(e.message); setSt({ state: 'klaar', info: {} }); });
    const k = setInterval(() => setSec((x) => x + 1), 1000);
    return () => {
      weg.current = true; clearInterval(k);
      if (!idRef.current) return;
      api('con.sluit', { id: idRef.current }, { quiet: true, nobusy: true, tenant: '' }).then((r) => {   // D7/D8: einde zoals bij meekijken, verslag gemeld
        if (!r) return;
        window.dispatchEvent(new CustomEvent('jd-klok'));
        if (r.verslag === false) toast(`Het verslag van de console op ${r.device} staat niet op ticket ${r.ticketNumber}. Zet zelf een notitie met wat je hebt gedaan.`, 'e');
        else if (r.timer === 'pauze') toast(`Console op ${r.device} gesloten. De tijd staat op de timer van ticket ${r.ticketNumber} (op pauze): boek hem bovenin of werk verder.`, 'g');
        else if (r.timer === 'weg') toast(`Console op ${r.device} gesloten na minder dan een minuut: er is geen tijd te boeken.`, 'g');
      }).catch(() => {});
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const open = st.state === 'open';
  useEffect(() => {   // CMD pas starten als je hem opent
    if (open && shell === 'cmd' && !cmdAan) { setCmdAan(true); act('con.invoer', { id, shell: 'cmd', open: true }, { nobusy: true, tenant: '' }); }
    if (shell === 'best') setBest(true);
    if (shell === 'rdp') setRdp(true);
    if (shell === 'svc') setSvc(true);
    if (shell === 'reg') setReg(true);
    if (shell === 'evt') setEvt(true);
    if (shell === 'ruimte') setRuimte(true);
    if (shell === 'net') setNet(true);
    if (shell === 'taak') setTaak(true);
    if (shell === 'als') setAls(true);
    if (open) inv.current?.focus();
  }, [open, shell]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (volg.current && scherm.current) scherm.current.scrollTop = scherm.current.scrollHeight; }, [t, shell, regel, prompt, bezig]);
  const stop = () => act('con.stop', { id, shell }, { nobusy: true, tenant: '' });
  const voer = async () => {
    const x = regel; const g = geschiedenis[shell];
    if (!open || (shell === 'ps' && bezig)) return;
    setRegel(''); volg.current = true; pos.current[shell] = -1;
    if (x.trim() && g[g.length - 1] !== x) { g.push(x); if (g.length > 300) g.shift(); }
    if (/^\s*(cls|clear|clear-host)\s*$/i.test(x)) { setT((o) => ({ ...o, [shell]: '' })); if (shell === 'cmd') act('con.invoer', { id, shell, text: '' }, { nobusy: true, tenant: '' }); return; }
    if (shell === 'ps') {
      erbij('ps', `${prompt}${x.replace(/\n/g, '\n>> ')}\n`);
      if (!x.trim()) return;
      if (/^\s*exit\s*$/i.test(x)) { onClose(); return; }
      setBezig(true);
      if (!await act('con.invoer', { id, shell, text: x }, { nobusy: true, tenant: '' })) setBezig(false);
    } else act('con.invoer', { id, shell, text: x }, { nobusy: true, tenant: '' });   // cmd toont de regel zelf
  };
  const toets = (e) => {
    e.stopPropagation();   // Esc en sneltoetsen van de app niet vanuit de console
    const g = geschiedenis[shell]; const p = pos.current;
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); voer(); } else if (e.ctrlKey && e.key.toLowerCase() === 'c' && !window.getSelection().toString() && inv.current.selectionStart === inv.current.selectionEnd) { e.preventDefault(); setRegel(''); stop(); } else if (e.ctrlKey && e.key.toLowerCase() === 'l') { e.preventDefault(); setT((o) => ({ ...o, [shell]: '' })); } else if (e.ctrlKey && e.key.toLowerCase() === 'f') { e.preventDefault(); setZoek(''); } else if (e.key === 'Escape') setRegel('');
    else if (e.key === 'ArrowUp' && !regel.slice(0, inv.current.selectionStart).includes('\n') && g.length) {
      e.preventDefault(); if (p[shell] === -1) { p.concept = regel; p[shell] = g.length; } p[shell] = Math.max(0, p[shell] - 1); setRegel(g[p[shell]]);
    } else if (e.key === 'ArrowDown' && p[shell] !== -1 && !regel.slice(inv.current.selectionEnd).includes('\n')) {
      e.preventDefault(); p[shell] += 1; if (p[shell] >= g.length) { p[shell] = -1; setRegel(p.concept); } else setRegel(g[p[shell]]);
    } else if (e.key === 'Tab') { e.preventDefault(); const i = inv.current.selectionStart; setRegel(regel.slice(0, i) + '    ' + regel.slice(inv.current.selectionEnd)); }
  };
  const bestanden = ['best', 'rdp', 'svc', 'reg', 'evt', 'ruimte', 'net', 'taak', 'als'].includes(shell);
  const tekst = t[shell] || '';
  const treffers = zoek && zoek.length > 1 ? tekst.toLowerCase().split(zoek.toLowerCase()).length - 1 : 0;
  const delen = () => { if (!zoek || zoek.length < 2 || !treffers) return tekst; const u = []; const l = tekst.toLowerCase(); const z = zoek.toLowerCase(); let i = 0; let n = l.indexOf(z); while (n >= 0 && u.length < 2000) { u.push(tekst.slice(i, n), <mark key={n}>{tekst.slice(n, n + z.length)}</mark>); i = n + z.length; n = l.indexOf(z, i); } u.push(tekst.slice(i)); return u; };
  const mm = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
  return (
    <div className="con">
      <div className="con-kop">
        <span className="con-ic"><SquareTerminal size={20} /></span>
        <div className="con-naam"><b>{st.info.host || name}</b><small>{open ? <>{st.info.user} · {st.info.os}</> : st.state === 'klaar' ? 'niet verbonden' : 'verbinden...'}{ticket?.number ? <> · <button type="button" onClick={() => openTicket(ticket.id)}>{ticket.number}</button></> : ticket?.geen || !ticket?.id ? ' · zonder ticket' : ''}</small></div>
        <span className={`con-stand ${st.state}`}><i />{open ? 'verbonden' : st.state === 'klaar' ? 'gesloten' : 'wacht op de computer'}</span>
        <span className="con-veilig" title="Versleuteld van de app tot de computer; de server ertussen kan niet meelezen of opdrachten geven"><ShieldCheck size={14} /> versleuteld</span>
        <div className="btns">
          {/* v2.159: in een venster doet de titelbalk minimaliseren (sessie loopt door) en sluiten */}
          {!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten" aria-label="Sluiten" />}</div>
      </div>
      <div className="con-tabs">
        <button type="button" className={shell === 'ps' ? 'on' : ''} onClick={() => setShell('ps')}><Terminal size={14} /> PowerShell{bezig ? <i className="con-loopt" /> : null}</button>
        <button type="button" className={shell === 'cmd' ? 'on' : ''} onClick={() => setShell('cmd')}><SquareTerminal size={14} /> CMD</button>
        <button type="button" className={shell === 'als' ? 'on licht' : ''} onClick={() => setShell('als')} title="Opdrachten en certificaten als de aangemelde gebruiker"><UserRound size={14} /> Als gebruiker</button>
        <button type="button" className={shell === 'taak' ? 'on licht' : ''} onClick={() => setShell('taak')}><Activity size={14} /> Taakbeheer</button>
        <button type="button" className={shell === 'best' ? 'on licht' : ''} onClick={() => setShell('best')}><FolderOpen size={14} /> Bestanden</button>
        <button type="button" className={shell === 'rdp' ? 'on licht' : ''} onClick={() => setShell('rdp')}><MonitorPlay size={14} /> Extern bureaublad</button>
        <button type="button" className={shell === 'svc' ? 'on licht' : ''} onClick={() => setShell('svc')}><Cog size={14} /> Services</button>
        <button type="button" className={shell === 'reg' ? 'on licht' : ''} onClick={() => setShell('reg')}><Database size={14} /> Register</button>
        <button type="button" className={shell === 'evt' ? 'on licht' : ''} onClick={() => setShell('evt')}><ListTree size={14} /> Logboeken</button>
        <button type="button" className={shell === 'ruimte' ? 'on licht' : ''} onClick={() => setShell('ruimte')}><PieChart size={14} /> Schijfruimte</button>
        <button type="button" className={shell === 'net' ? 'on licht' : ''} onClick={() => setShell('net')}><Network size={14} /> Netwerkscan</button>
        {!bestanden && <span className="con-acties">
          {zoek !== null && <span className="con-zoek"><Search size={13} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Escape') { setZoek(null); inv.current?.focus(); } }} placeholder="Zoeken in de uitvoer" /><em>{treffers || ''}</em><button type="button" onClick={() => setZoek(null)}><X size={12} /></button></span>}
          {zoek === null && <button type="button" onClick={() => setZoek('')} title="Zoeken (Ctrl+F)"><Search size={14} /></button>}
          <button type="button" onClick={() => navigator.clipboard.writeText(tekst).then(() => toast('Uitvoer gekopieerd.', 'g'))} title="Alle uitvoer kopiëren"><ClipboardCopy size={14} /></button>
          <button type="button" onClick={() => setT((o) => ({ ...o, [shell]: '' }))} title="Scherm leegmaken (Ctrl+L)"><Eraser size={14} /></button>
          <button type="button" className="con-stop" disabled={!open} onClick={stop} title="Lopende opdracht stoppen (Ctrl+C)"><OctagonX size={14} /> Stop</button>
        </span>}
      </div>
      {best && open && <div className="con-best" style={shell === 'best' ? undefined : { display: 'none' }}><Suspense fallback={null}><Verkenner id={id} open={open} aan={shell === 'best'} naar={naar} computer={st.info.host || name} /></Suspense></div>}
      {rdp && open && <div className="con-best" style={shell === 'rdp' ? undefined : { display: 'none' }}><Suspense fallback={null}><Rdp id={id} aan={shell === 'rdp'} computer={st.info.host || name} /></Suspense></div>}
      {svc && open && <div className="con-best" style={shell === 'svc' ? undefined : { display: 'none' }}><Suspense fallback={null}><Services id={id} aan={shell === 'svc'} computer={st.info.host || name} /></Suspense></div>}
      {reg && open && <div className="con-best" style={shell === 'reg' ? undefined : { display: 'none' }}><Suspense fallback={null}><Register id={id} aan={shell === 'reg'} computer={st.info.host || name} /></Suspense></div>}
      {evt && open && <div className="con-best" style={shell === 'evt' ? undefined : { display: 'none' }}><Suspense fallback={null}><Logboeken id={id} aan={shell === 'evt'} computer={st.info.host || name} /></Suspense></div>}
      {ruimte && open && <div className="con-best" style={shell === 'ruimte' ? undefined : { display: 'none' }}><Suspense fallback={null}><Schijfruimte id={id} aan={shell === 'ruimte'} computer={st.info.host || name} openMap={(p, n) => { setNaar({ p, n }); setShell('best'); }} /></Suspense></div>}
      {net && open && <div className="con-best" style={shell === 'net' ? undefined : { display: 'none' }}><Suspense fallback={null}><Netwerkscan id={id} aan={shell === 'net'} computer={st.info.host || name} /></Suspense></div>}
      {taak && open && <div className="con-best" style={shell === 'taak' ? undefined : { display: 'none' }}><Suspense fallback={null}><Taakbeheer id={id} aan={shell === 'taak'} computer={st.info.host || name} openMap={(p, n) => { setNaar({ p, n }); setShell('best'); }} alsGebruiker={(sid, soort) => { setAlsKeuze({ sid, soort }); setShell('als'); }} /></Suspense></div>}
      {als && open && <div className="con-best" style={shell === 'als' ? undefined : { display: 'none' }}><Suspense fallback={null}><AlsGebruiker id={id} aan={shell === 'als'} computer={st.info.host || name} keuze={alsKeuze} /></Suspense></div>}
      <div className="con-scherm" style={bestanden && open ? { display: 'none' } : undefined} ref={scherm} onScroll={(e) => { const el = e.currentTarget; volg.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}
        onMouseUp={() => { if (!window.getSelection().toString()) inv.current?.focus(); }}>
        {!open && st.state !== 'klaar' && <div className="con-wacht"><span className="spin" /><b>Wachten tot {name} zich meldt</b><span>Datto start het component op de computer. Hoe snel dat gaat bepaalt Datto ({mm}). Is de computer offline of bezig met een andere job, dan duurt het langer.</span></div>}
        {open && shell === 'ps' && !tekst && <div className="con-hint">PowerShell {st.info.ps} als {st.info.user}. Variabelen, map en modules blijven bewaard. Shift+Enter = nieuwe regel, pijltje omhoog = eerdere opdracht, Ctrl+C = stoppen.</div>}
        <pre>{delen()}{open && !bestanden && <span className="con-inv">{shell === 'ps' ? <span className="con-prompt">{bezig ? '' : prompt}</span> : null}
          {shell === 'ps' && bezig ? <span className="con-cursor" /> : <textarea ref={inv} value={regel} rows={Math.max(1, regel.split('\n').length)} spellCheck={false} autoCapitalize="off" autoCorrect="off" aria-label="Opdracht"
            onChange={(e) => setRegel(e.target.value)} onKeyDown={toets} />}</span>}</pre>
        {fout && <div className="con-fout">{fout}</div>}
      </div>
      <div className="con-voet">{voet(ticket, bestanden ? shell === 'taak' ? 'Wat je stopt, wijzigt of afmeldt komt als interne notitie op het ticket. Onderdelen die Windows of deze verbinding nodig hebben, zijn beschermd.' : shell === 'als' ? 'Opdrachten, en welk certificaat je bij wie zet, komen als interne notitie op het ticket. Het wachtwoord van een certificaat nooit.' : shell === 'ruimte' ? 'Meten is alleen lezen. Wat je opruimt is niet terug te halen en komt als interne notitie op het ticket. Wat Windows nodig heeft, is beschermd.' : shell === 'net' ? 'De scan kijkt alleen in het netwerk van de klant en verandert niets. Het bereik, het aantal apparaten en wat je opent komen als interne notitie op het ticket.' : shell === 'evt' ? 'Logboeken zijn alleen lezen (als SYSTEM, dus ook Beveiliging). Welke logboeken je bekeek komt als interne notitie op het ticket.' : shell === 'svc' || shell === 'reg' ? 'Wat je aan services of in het register wijzigt (met de oude waarde) komt als interne notitie op het ticket. Werkt als SYSTEM.' : 'Wat je uploadt, downloadt, bekijkt of wijzigt, en een extern bureaublad, komt als interne notitie op het ticket. De verkenner werkt als SYSTEM.' : 'Opdrachten komen als interne notitie op het ticket. Herkende wachtwoorden worden weggelaten, maar dat is niet waterdicht: typ liever geen wachtwoorden in een opdracht.')}</div>
    </div>);
}
