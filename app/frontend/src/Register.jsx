// Register op een computer (v2.88): onderdeel van het consolevenster. Lezen, bewerken, toevoegen en verwijderen, live via het versleutelde
// kanaal van de verkenner (backend h_apparaatbeheer). Wijzigingen (met de oude waarde) komen als notitie op het ticket.
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowUp, Binary, ChevronRight, Copy, Database, Folder, FolderPlus, Hash, Pencil, Plus, RefreshCw, Search, Star, Trash2, Type, UserRound, X } from 'lucide-react';
import { api } from './api.js';
import { ask, openModal, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const O = { quiet: true, nobusy: true, tenant: '' };
const LANG = { HKLM: 'HKEY_LOCAL_MACHINE', HKU: 'HKEY_USERS', HKCR: 'HKEY_CLASSES_ROOT', HKCC: 'HKEY_CURRENT_CONFIG' };
const voluit = (p) => (p ? p.replace(/^[A-Z]+/, (h) => LANG[h] || h) : 'Computer');
const ouder = (p) => { const i = p.lastIndexOf('\\'); return i < 0 ? '' : p.slice(0, i); };
const bij = (p, n) => (p ? `${p}\\${n}` : n);
const SOORT = { String: 'REG_SZ', ExpandString: 'REG_EXPAND_SZ', MultiString: 'REG_MULTI_SZ', DWord: 'REG_DWORD', QWord: 'REG_QWORD', Binary: 'REG_BINARY', None: 'REG_NONE', Unknown: 'REG_ONBEKEND' };
const SOORTEN = [['String', 'Tekst (REG_SZ)'], ['ExpandString', 'Tekst met variabelen (REG_EXPAND_SZ)'], ['MultiString', 'Meerdere regels (REG_MULTI_SZ)'], ['DWord', 'Getal 32-bits (REG_DWORD)'], ['QWord', 'Getal 64-bits (REG_QWORD)'], ['Binary', 'Binair (REG_BINARY)']];
const SNEL = [
  ['Opstarten (alle gebruikers)', 'HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run'],
  ['Geïnstalleerde programma\'s', 'HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall'],
  ['Geïnstalleerd (32-bits)', 'HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall'],
  ['Services', 'HKLM\\SYSTEM\\CurrentControlSet\\Services'],
  ['Aanmelden (Winlogon)', 'HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon'],
  ['Windows-versie', 'HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion'],
  ['Beleid (Policies)', 'HKLM\\SOFTWARE\\Policies'],
  ['Extern bureaublad', 'HKLM\\SYSTEM\\CurrentControlSet\\Control\\Terminal Server'],
  ['Gebruikers (HKEY_USERS)', 'HKU'],
];
const isIcoon = (k) => (k === 'DWord' || k === 'QWord' ? Hash : k === 'Binary' || k === 'None' || k === 'Unknown' ? Binary : Type);
const hex8 = (s, n) => { try { return `0x${BigInt(s).toString(16).padStart(n, '0')}`; } catch { return s; } };
function toon(w) {
  if (w.k === 'DWord') return `${hex8(w.w, 8)} (${w.w})`;
  if (w.k === 'QWord') return `${hex8(w.w, 16)} (${w.w})`;
  if (w.k === 'MultiString') return (w.w || []).join(' ¶ ');
  if (w.k === 'Binary' || w.k === 'None' || w.k === 'Unknown') return w.w ? `${w.w.match(/.{1,2}/g).slice(0, 64).join(' ')}${w.lang > 64 ? ` ... (${w.lang} bytes)` : ''}` : '(leeg)';
  return w.lang ? `${w.w}... (${w.lang} tekens)` : w.w;
}

function Bewerk({ w, nieuw, close }) {
  const [naam, setNaam] = useState(w?.n ?? '');
  const [soort, setSoort] = useState(w?.k && SOORT[w.k] && !['None', 'Unknown'].includes(w.k) ? w.k : 'String');
  const [hex, setHex] = useState(true);
  const begin = () => {
    if (!w || nieuw) return soort === 'DWord' || soort === 'QWord' ? '0' : '';
    if (w.k === 'MultiString') return (w.w || []).join('\n');
    if (w.k === 'DWord' || w.k === 'QWord') return BigInt(w.w).toString(16);
    if (w.k === 'Binary') return (w.w || '').match(/.{1,2}/g)?.join(' ') || '';
    return w.w ?? '';
  };
  const [x, setX] = useState(begin);
  const r = useRef(null);
  useEffect(() => { r.current?.focus(); }, []);
  const getal = soort === 'DWord' || soort === 'QWord';
  const wissel = (h) => { try { const n = hex ? BigInt(`0x${x.trim() || '0'}`) : BigInt(x.trim() || '0'); setX(h ? n.toString(16) : n.toString()); } catch { /* laat staan */ } setHex(h); };
  const waarde = () => (getal ? (hex ? `0x${x.trim() || '0'}` : x.trim() || '0') : x);
  const ok = () => close({ naam, soort, w: waarde() });
  const groot = soort === 'MultiString' || soort === 'Binary' || String(x).length > 120;
  return <>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} /> {nieuw ? 'Nieuwe waarde' : `Waarde bewerken: ${w.n || '(Standaard)'}`}</h3>
    <div className="bh-form">
      <label>Naam<input value={naam} disabled={!nieuw && w?.n === ''} placeholder="(Standaard)" onChange={(e) => setNaam(e.target.value)} onKeyDown={(e) => e.stopPropagation()} /></label>
      <label>Soort<select value={soort} disabled={!nieuw} onChange={(e) => { setSoort(e.target.value); setX(['DWord', 'QWord'].includes(e.target.value) ? '0' : ''); }}>{SOORTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
      <label>Gegevens
        {groot ? <textarea ref={r} rows={soort === 'MultiString' ? 8 : 5} value={x} spellCheck={false} onChange={(e) => setX(e.target.value)} onKeyDown={(e) => e.stopPropagation()} className="bh-mono" />
          : <input ref={r} value={x} spellCheck={false} className="bh-mono" onChange={(e) => setX(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') ok(); }} />}</label>
      {getal && <div className="bh-basis"><button type="button" className={hex ? 'on' : ''} onClick={() => wissel(true)}>Hexadecimaal</button><button type="button" className={hex ? '' : 'on'} onClick={() => wissel(false)}>Decimaal</button></div>}
      <div className="hint">{soort === 'MultiString' ? 'Elke regel is een aparte tekst.' : soort === 'Binary' ? 'Hexadecimaal in paren, bijvoorbeeld 01 00 FF.' : soort === 'ExpandString' ? 'Variabelen zoals %SystemRoot% blijven staan zoals je ze typt.' : getal ? `Maximaal ${soort === 'DWord' ? 'FFFFFFFF (4294967295)' : 'FFFFFFFFFFFFFFFF'}.` : ''}</div>
    </div>
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="button" className="btn p" onClick={ok}>Opslaan</button></div>
  </>;
}

function Vraag({ titel, close }) {
  const [x, setX] = useState('');
  return <><h3>{titel}</h3><input autoFocus value={x} style={{ width: '100%' }} onChange={(e) => setX(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && x.trim()) close(x.trim()); if (e.key === 'Escape') close(null); }} />
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="button" className="btn p" disabled={!x.trim()} onClick={() => close(x.trim())}>Aanmaken</button></div></>;
}

export default function Register({ id, aan, computer }) {
  const [pad, setPad] = useState('');
  const [d, setD] = useState(null);          // {p, sub, w, labels}
  const [laadt, setLaadt] = useState(false);
  const [fout, setFout] = useState('');
  const [adres, setAdres] = useState(null);  // typen in de adresbalk
  const [terug, setTerug] = useState([]);
  const [sel, setSel] = useState(() => new Set());
  const [qs, setQs] = useState('');          // filter op subsleutels
  const [zoek, setZoek] = useState(null);    // {q, l, bezig}
  const gestart = useRef(false);
  const gebruikers = useRef({});   // SID -> naam (van HKEY_USERS), voor de adresbalk
  const ga = async (p, opTerug = true) => {
    setLaadt(true); setFout('');
    try {
      const r = await api('con.reg', { id, p }, O);
      if (opTerug && d && r.p !== d.p) setTerug((t) => [...t.slice(-50), d.p]);
      if (r.p === 'HKU') gebruikers.current = { ...gebruikers.current, ...r.labels };
      setD(r); setPad(r.p); setSel(new Set()); setQs(''); setAdres(null); setZoek(null);
    } catch (e) { setFout(e.message); } finally { setLaadt(false); }
  };
  useEffect(() => { if (aan && !gestart.current) { gestart.current = true; ga('', false); } }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const herlaad = () => ga(pad, false);
  const bewerk = async (w, nieuw) => {
    const r = await openModal((close) => <Bewerk w={w} nieuw={nieuw} close={close} />, { wide: true });
    if (!r) return;
    try {
      await api('con.reg.zet', { id, p: pad, naam: r.naam, soort: r.soort, w: r.w, ...(nieuw ? { nieuw: true } : { oud: w.n }) }, O);
      toast(nieuw ? 'Waarde toegevoegd.' : 'Waarde opgeslagen.', 'g'); herlaad();
    } catch (e) { toast(e.message, 'e'); }
  };
  const nieuweSleutel = async () => {
    const n = await openModal((close) => <Vraag titel={`Nieuwe sleutel in ${voluit(pad)}`} close={close} />);
    if (!n) return;
    try { const r = await api('con.reg.nieuw', { id, p: pad, naam: n }, O); toast('Sleutel aangemaakt.', 'g'); ga(r.p); } catch (e) { toast(e.message, 'e'); }
  };
  const wegWaarden = async () => {
    const l = [...sel];
    if (!await ask(`${l.length === 1 ? `Waarde ${l[0] || '(Standaard)'}` : `${l.length} waarden`} verwijderen uit ${voluit(pad)} op ${computer}?\n\nDe oude waarde komt in de notitie op het ticket.`, 'Verwijderen', true, 'Register')) return;
    try { const r = await api('con.reg.weg', { id, p: pad, l }, O); if (r.f.length) toast(`Niet gelukt: ${r.f.join('; ')}`, 'e'); else toast(`${r.n} verwijderd.`, 'g'); herlaad(); } catch (e) { toast(e.message, 'e'); }
  };
  const wegSleutel = async (p) => {
    if (!await ask(`De sleutel ${voluit(p)} met alles eronder verwijderen op ${computer}?\n\nEerst wordt een reservekopie (.reg) gemaakt op de computer zelf, in ProgramData\\Justdata\\Registerbackup.`, 'Sleutel verwijderen', true, 'Register')) return;
    try { const r = await api('con.reg.weg', { id, p, sleutel: true }, O); toast(`Verwijderd. Reservekopie: ${r.backup}`, 'g'); if (p === pad) ga(ouder(p)); else herlaad(); } catch (e) { toast(e.message, 'e'); }
  };
  const zoeken = async (q) => {
    setZoek({ q, l: null, bezig: true });
    try { const r = await api('con.reg.zoek', { id, p: pad, q }, O); setZoek({ q, l: r.l, meer: r.meer }); } catch (e) { setZoek(null); toast(e.message, 'e'); }
  };
  const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast('Gekopieerd.', 'g'));
  const delen = pad ? pad.split('\\') : [];
  const subs = (d?.sub || []).filter((s) => !qs || `${s} ${d.labels?.[s] || ''}`.toLowerCase().includes(qs.toLowerCase()));
  const waarden = d ? (d.w.some((w) => w.n === '') || !pad || !pad.includes('\\') ? d.w : [{ n: '', k: 'String', w: null, leeg: true }, ...d.w]) : [];
  const wortel = !pad;
  return (
    <div className="bh">
      <div className="vk-nav">
        <Btn s icon={ArrowLeft} disabled={!terug.length} title="Terug" onClick={() => { const t = terug[terug.length - 1]; setTerug(terug.slice(0, -1)); ga(t, false); }} />
        <Btn s icon={ArrowUp} disabled={wortel} title="Naar boven" onClick={() => ga(ouder(pad))} />
        <div className="vk-adres" onClick={() => adres === null && setAdres(voluit(pad))}>
          {adres !== null ? <input autoFocus value={adres} onChange={(e) => setAdres(e.target.value)} onBlur={() => setAdres(null)} placeholder="Plak of typ een pad, bijvoorbeeld HKEY_LOCAL_MACHINE\SOFTWARE"
            onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') ga(adres); if (e.key === 'Escape') setAdres(null); }} />
            : <><span><button type="button" title="Computer" onClick={(e) => { e.stopPropagation(); ga(''); }}><Database size={14} />{delen.length ? '' : ' Computer'}</button></span>{delen.map((n, i) => {
              // lang pad: begin (HKLM), dan ..., dan de laatste twee volledig. Klik op de balk om het hele pad te zien of te plakken.
              if (delen.length > 4 && i > 0 && i < delen.length - 2) return i === 1 ? <span key={i}><ChevronRight size={13} /><button type="button" title={voluit(delen.slice(0, delen.length - 2).join('\\'))} onClick={(e) => { e.stopPropagation(); ga(delen.slice(0, delen.length - 2).join('\\')); }}>…</button></span> : null;
              return <span key={i} className={i === delen.length - 1 ? 'bh-laatst' : ''}><ChevronRight size={13} /><button type="button" title={voluit(delen.slice(0, i + 1).join('\\'))} onClick={(e) => { e.stopPropagation(); ga(delen.slice(0, i + 1).join('\\')); }}>{(i === 1 && delen[0] === 'HKU' && gebruikers.current[n]) || n}</button></span>;
            })}</>}
        </div>
        <Btn s icon={Copy} disabled={wortel} title="Pad kopiëren" onClick={() => kopieer(voluit(pad))} />
        <div className="vk-zoek"><Search size={15} /><input placeholder={wortel ? 'Kies eerst een sleutel' : 'Zoeken hieronder (Enter)'} disabled={wortel} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && e.currentTarget.value.trim().length > 1) zoeken(e.currentTarget.value.trim()); }} /></div>
        <Btn s icon={RefreshCw} onClick={herlaad} title="Vernieuwen" />
      </div>
      <div className="vk-acties">
        <Btn s icon={FolderPlus} disabled={wortel || !pad.includes('\\')} onClick={nieuweSleutel}>Nieuwe sleutel</Btn>
        <Btn s icon={Plus} disabled={wortel || !pad.includes('\\')} onClick={() => bewerk(null, true)}>Nieuwe waarde</Btn>
        <i />
        <Btn s icon={Pencil} disabled={sel.size !== 1} onClick={() => bewerk(waarden.find((w) => w.n === [...sel][0]), false)}>Bewerken</Btn>
        <Btn s v="d" icon={Trash2} disabled={!sel.size || waarden.some((w) => sel.has(w.n) && w.leeg)} onClick={wegWaarden}>Waarde verwijderen</Btn>
        <Btn s icon={Trash2} disabled={wortel || pad.split('\\').length < 3} onClick={() => wegSleutel(pad)} title="Deze sleutel met alles eronder (eerst een reservekopie op de computer)">Sleutel verwijderen</Btn>
        {laadt && <span className="spin" style={{ width: 15, height: 15 }} />}
        <select className="bh-snel" value="" onChange={(e) => e.target.value && ga(e.target.value)} title="Snel naar een veelgebruikte sleutel">
          <option value="">Snel naar...</option>{SNEL.map(([t, p]) => <option key={p} value={p}>{t}</option>)}</select>
      </div>
      {fout && <div className="vk-fout"><X size={18} /><div>{fout}</div><Btn s onClick={() => ga(pad, false)}>Opnieuw</Btn></div>}
      <div className="vk-lijf">
        <div className="vk-zij bh-zij">
          <div className="bh-zkop"><Star size={13} /> Snel naar</div>
          {SNEL.map(([t, p]) => <button key={p} type="button" className={pad === p ? 'on' : ''} onClick={() => ga(p)} title={voluit(p)}><Star size={14} /><span>{t}</span></button>)}
        </div>
        <div className="vk-vak bh-reg">
          {zoek ? (
            <div className="bh-sleutels" style={{ flex: 1 }}>
              <div className="bh-zkop"><Search size={13} /> Zoeken naar "{zoek.q}" in {voluit(pad)} <button type="button" className="linkknop" onClick={() => setZoek(null)}>sluiten</button></div>
              {zoek.bezig ? <div className="vk-leeg"><span className="spin" />Zoeken (maximaal 45 seconden)...</div> : !zoek.l.length ? <div className="vk-leeg">Niets gevonden.</div> : <>
                {zoek.l.map((t, i) => <button key={i} type="button" className="bh-treffer" onClick={() => ga(t.p)}>{t.s ? <Folder size={15} className="vk-map" /> : <Type size={15} />}<span><b>{t.s ? t.p.split('\\').pop() : t.n || '(Standaard)'}</b>{!t.s && t.t ? <> = {t.t}</> : ''}<small>{voluit(t.s ? ouder(t.p) : t.p)}</small></span></button>)}
                {zoek.meer && <div className="hint" style={{ padding: '6px 12px' }}>Er zijn meer treffers of het zoeken is na 45 seconden gestopt. Zoek in een kleinere sleutel.</div>}</>}
            </div>) : <>
            <div className="bh-sleutels">
              <div className="bh-zkop"><Folder size={13} /> Sleutels {d ? `(${d.sub.length}${d.meer ? '+' : ''})` : ''}
                {d && d.sub.length > 12 && <input value={qs} onChange={(e) => setQs(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="filter" />}</div>
              <div className="vk-scrol">
                {!d && !fout && <div className="vk-leeg"><span className="spin" />Register van {computer} openen...</div>}
                {d && !subs.length && <div className="vk-leeg">{qs ? 'Geen sleutels met deze naam.' : 'Geen subsleutels.'}</div>}
                {subs.slice(0, 3000).map((s) => (
                  <div key={s} className="bh-sleutel" onDoubleClick={() => ga(bij(pad, s))} onClick={() => ga(bij(pad, s))} title={bij(voluit(pad), s)}>
                    {d.labels?.[s] && !wortel ? <UserRound size={15} className="vk-map" /> : <Folder size={15} className="vk-map" fill="currentColor" fillOpacity={0.25} />}
                    <span>{wortel ? LANG[s] : d.labels?.[s] || s}{d.labels?.[s] && !wortel && <small>{s}</small>}</span>
                    {!wortel && pad.split('\\').length >= 2 && <button type="button" className="bh-weg" title="Sleutel verwijderen" onClick={(e) => { e.stopPropagation(); wegSleutel(bij(pad, s)); }}><Trash2 size={13} /></button>}
                  </div>))}
                {subs.length > 3000 && <div className="hint" style={{ padding: 10 }}>Eerste 3000 van {subs.length}. Gebruik het filter.</div>}
              </div>
            </div>
            <div className="bh-waarden">
              <div className="vk-rij bh-wrij vk-kop"><span className="vk-k n">Naam</span><span className="vk-k">Soort</span><span className="vk-k">Gegevens</span></div>
              <div className="vk-scrol">
                {wortel && <div className="vk-leeg"><Database size={28} /><b>Register van {computer}</b><span>Kies een hoofdsleutel of een snelkoppeling links. HKEY_CURRENT_USER is hier SYSTEM: open HKEY_USERS en kies de gebruiker (alleen aangemelde gebruikers staan erin).</span></div>}
                {!wortel && d && waarden.map((w) => {
                  const I = isIcoon(w.k);
                  return (
                    <div key={`v-${w.n}`} className={`vk-rij bh-wrij${sel.has(w.n) ? ' on' : ''}`} onClick={(e) => setSel((s) => { const n = new Set(e.ctrlKey || e.metaKey ? s : []); if (n.has(w.n) && (e.ctrlKey || e.metaKey)) n.delete(w.n); else n.add(w.n); return n; })}
                      onDoubleClick={() => bewerk(w.leeg ? { n: '', k: 'String', w: '' } : w, false)}>
                      <span className="n"><I size={15} className={w.k === 'String' || w.k === 'ExpandString' || w.k === 'MultiString' ? 'vk-doc' : 'vk-code'} /><span>{w.n || '(Standaard)'}</span></span>
                      <span className="t">{SOORT[w.k] || w.k}</span>
                      <span className="t bh-mono" title={w.leeg ? '' : toon(w)}>{w.leeg ? '(geen waarde ingesteld)' : toon(w)}</span>
                    </div>);
                })}
                {!wortel && d && !waarden.length && <div className="vk-leeg">Geen waarden.</div>}
              </div>
            </div></>}
        </div>
      </div>
      <div className="vk-voet">{wortel ? 'Computer' : voluit(pad)}{sel.size > 1 ? ` · ${sel.size} geselecteerd` : ''} · dubbelklik op een waarde om te bewerken, Ctrl+klik om meer te kiezen</div>
    </div>);
}
