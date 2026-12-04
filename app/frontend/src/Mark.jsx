// Mark, de AI companion (v2.100): een rond gezichtje rechtsonder. Klik = vragen wat je wilt doen of wat je niet snapt;
// Mark zoekt in de app waar het kan (knoppen om er direct heen te gaan), legt uit en denkt mee bij IT-vragen.
// Niet irritant: opent nooit vanzelf, alleen de allereerste keer één korte begroeting. Minimaliseren (Esc of -) en uitzetten
// (aan/uit per medewerker; weer aanzetten via de zoekbalk: 'Mark'). Werkt de AI niet (geen sleutel of tegoed), dan is Mark er niet.
import { useEffect, useRef, useState } from 'react';
import { Minus, Power, Send, Sparkles, ArrowRight, Trash2 } from 'lucide-react';
import { api } from './api.js';
import { ask, toast } from './overlays.jsx';

const GRAPJES = [
  'Ik weet waar alle knoppen zitten. Ook die ene die je altijd kwijt bent.',
  'Vraag maar raak. Ik heb nog nooit een koffiepauze gehad.',
  'Geen vraag is te dom. Behalve "heb je het al uit- en aangezet?" Die stel ik zelf.',
  'Ik ben de enige collega die nooit zegt: "dat is niet mijn queue".',
  'Kale kop, groot hart, en ik ken de hele app uit mijn hoofd.',
];
const VOORBEELDEN = ['Hoe maak ik een nieuwe medewerker aan?', 'Waar boek ik mijn tijd?', 'Hoe reset ik een wachtwoord?', 'Wat doet de L1-queue?'];

// Gezicht: de foto (public/mark.png) als die er is, anders een getekende Mark (kaal, bril, baard, rode hoodie, zonnestralen)
export function MarkGezicht({ size = 48 }) {
  const [foto, setFoto] = useState(true);
  if (foto) return <img className="mark-gezicht" src="mark.png" alt="Mark" width={size} height={size} onError={() => setFoto(false)} draggable={false} />;
  const stralen = Array.from({ length: 16 }, (_, i) => {
    const a = (i * Math.PI * 2) / 16, b = a + Math.PI / 16;
    return `M50 50 L${50 + 70 * Math.cos(a)} ${50 + 70 * Math.sin(a)} L${50 + 70 * Math.cos(b)} ${50 + 70 * Math.sin(b)} Z`;
  });
  return (
    <svg className="mark-gezicht" width={size} height={size} viewBox="0 0 100 100" aria-label="Mark">
      <defs><clipPath id="mark-rond"><circle cx="50" cy="50" r="50" /></clipPath></defs>
      <g clipPath="url(#mark-rond)">
        <rect width="100" height="100" fill="#ffd23f" />
        {stralen.map((d, i) => <path key={i} d={d} fill={i % 2 ? '#ffb000' : '#ffe27a'} />)}
        <path d="M14 100 Q16 74 50 70 Q84 74 86 100 Z" fill="#d7262e" />
        <path d="M38 72 L50 84 L62 72" fill="none" stroke="#a81c22" strokeWidth="2.5" />
        <rect x="43" y="58" width="14" height="14" fill="#f2c09b" />
        <ellipse cx="50" cy="42" rx="22" ry="25" fill="#f6c9a4" />
        <ellipse cx="27.5" cy="45" rx="3.5" ry="6" fill="#f0b78f" /><ellipse cx="72.5" cy="45" rx="3.5" ry="6" fill="#f0b78f" />
        <path d="M29 47 Q30 70 50 71 Q70 70 71 47 Q66 58 50 59 Q34 58 29 47 Z" fill="#6b4a33" />
        <path d="M42 59 Q50 63 58 59" fill="none" stroke="#3d2a1c" strokeWidth="1.6" strokeLinecap="round" />
        <path d="M41 55 Q50 51 59 55 Q50 54 41 55 Z" fill="#5a3d2a" />
        <ellipse cx="44" cy="25" rx="7" ry="3" fill="#fff" opacity=".45" />
        <circle cx="41" cy="43" r="6.5" fill="#fff" opacity=".35" stroke="#222" strokeWidth="2" />
        <circle cx="59" cy="43" r="6.5" fill="#fff" opacity=".35" stroke="#222" strokeWidth="2" />
        <path d="M47.5 43 L52.5 43 M34.5 42 L29 40 M65.5 42 L71 40" stroke="#222" strokeWidth="2" />
        <circle cx="41" cy="43.5" r="1.8" fill="#222" /><circle cx="59" cy="43.5" r="1.8" fill="#222" />
        <path d="M35 34 Q41 31 46 34 M54 34 Q59 31 65 34" fill="none" stroke="#6b4a33" strokeWidth="2" strokeLinecap="round" />
      </g>
    </svg>
  );
}

const plekTekst = () => {
  const p = String(window.__jdPlek || '');
  if (p.startsWith('start:')) return `startscherm, tabblad ${p.slice(6)}`;
  if (p.startsWith('m365:')) return `Microsoft 365 beheer bij een klant, scherm ${p.split(':')[2] || ''}`;
  return '';
};

export default function Mark({ functies }) {
  const [stand, setStand] = useState(null);       // {available, on, met}
  const [open, setOpen] = useState(false);
  const [groet, setGroet] = useState(false);       // eenmalige begroeting naast het gezichtje
  const [berichten, setBerichten] = useState([]);
  const [tekst, setTekst] = useState('');
  const [bezig, setBezig] = useState(false);
  const lijst = useRef(null);
  const invoer = useRef(null);
  const grap = useRef(GRAPJES[Math.floor(Math.random() * GRAPJES.length)]);

  useEffect(() => {   // werkt de AI? Nog onbekend (wordt op de achtergrond getest): even later opnieuw, hooguit een paar keer
    let weg = false, n = 0;
    const kijk = () => api('mark.status', {}, { quiet: true, achter: true }).then((r) => {
      if (weg) return;
      setStand(r);
      if (r.pending && n++ < 6) setTimeout(kijk, 8000);
    }).catch(() => {});
    kijk();
    const elkUur = setInterval(kijk, 3600000);   // tegoed bijgekocht of op: binnen een uur zichtbaar/weg
    const wissel = (e) => {   // aan/uit via de zoekbalk
      const aan = e.detail?.on ?? true;
      api('mark.voorkeur', { on: aan }, { quiet: true }).then((r) => { setStand((s) => ({ ...s, ...r })); if (aan) setOpen(true); toast(aan ? 'Mark staat weer aan.' : 'Mark staat uit.'); }).catch(() => {});
    };
    window.addEventListener('jd-mark', wissel);
    return () => { weg = true; clearInterval(elkUur); window.removeEventListener('jd-mark', wissel); };
  }, []);

  const zichtbaar = !!(stand && stand.available && stand.on);
  useEffect(() => {   // allereerste keer: één korte begroeting, verdwijnt vanzelf
    if (!zichtbaar || stand.met) return undefined;
    const a = setTimeout(() => setGroet(true), 2500);
    const b = setTimeout(() => setGroet(false), 14000);
    api('mark.voorkeur', { met: true }, { quiet: true }).catch(() => {});
    return () => { clearTimeout(a); clearTimeout(b); };
  }, [zichtbaar]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    document.body.classList.toggle('met-mark', zichtbaar);
    return () => document.body.classList.remove('met-mark');
  }, [zichtbaar]);
  useEffect(() => { if (lijst.current) lijst.current.scrollTop = lijst.current.scrollHeight; }, [berichten, bezig, open]);
  useEffect(() => {
    if (!open) return undefined;
    setTimeout(() => invoer.current?.focus(), 30);
    const esc = (e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) setOpen(false); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [open]);

  if (!zichtbaar) return null;

  const vraag = async (q) => {
    q = String(q || '').trim();
    if (!q || bezig) return;
    const eerder = berichten.slice(-8).map((m) => ({ r: m.r, t: m.r === 'u' ? m.t : [m.t, ...(m.stappen || [])].join(' ') }));
    setBerichten((b) => [...b, { r: 'u', t: q }]);
    setTekst('');
    setBezig(true);
    try {
      const lijstAi = (functies || []).map((f, nr) => ({ nr, l: f.label, w: '', h: f.sub || '' }));
      const r = await api('mark.vraag', { q, history: eerder, context: { waar: plekTekst() }, functions: lijstAi }, { quiet: true });
      setBerichten((b) => [...b, { r: 'm', t: r.antwoord, stappen: r.stappen, functies: r.functies, vervolg: r.vervolg }]);
    } catch (e) {
      setBerichten((b) => [...b, { r: 'm', t: `Oeps, daar ging iets mis: ${e.message}`, fout: true }]);
      api('mark.status', {}, { quiet: true, achter: true }).then(setStand).catch(() => {});
    } finally { setBezig(false); }
  };
  const ga = (nr) => { const f = functies?.[nr]; if (f) { f.run(); setOpen(false); } };
  const uitzetten = async () => {
    if (!await ask('Mark uitzetten?\n\nJe kunt hem altijd weer aanzetten via de zoekbalk bovenin: typ "Mark".', 'Uitzetten', false, 'Mark uitzetten')) return;
    const r = await api('mark.voorkeur', { on: false }, { quiet: true }).catch(() => null);
    if (r) { setStand((s) => ({ ...s, ...r })); setOpen(false); toast('Mark staat uit. Aanzetten: typ "Mark" in de zoekbalk.'); }
  };

  if (!open) {
    return (
      <div className="mark-dicht">
        {groet && <div className="mark-groet" onClick={() => { setGroet(false); setOpen(true); }}>
          <b>Hallo, ik ben Mark, jouw AI companion!</b> {grap.current}
          <button type="button" aria-label="Sluiten" onClick={(e) => { e.stopPropagation(); setGroet(false); }}>×</button>
        </div>}
        <button type="button" className="mark-bol" onClick={() => { setGroet(false); setOpen(true); }} data-tip="Mark, je AI companion: vraag wat je wilt doen">
          <MarkGezicht size={52} />
        </button>
      </div>
    );
  }

  return (
    <div className="mark-paneel" role="dialog" aria-label="Mark, AI companion">
      <div className="mark-kop">
        <MarkGezicht size={40} />
        <div className="mark-naam"><b>Mark</b><span>jouw AI companion</span></div>
        {berichten.length > 0 && <button type="button" className="mark-knop" onClick={() => setBerichten([])} data-tip="Nieuw gesprek"><Trash2 size={15} /></button>}
        <button type="button" className="mark-knop" onClick={uitzetten} data-tip="Mark uitzetten"><Power size={15} /></button>
        <button type="button" className="mark-knop" onClick={() => setOpen(false)} data-tip="Minimaliseren (Esc)"><Minus size={17} /></button>
      </div>
      <div className="mark-lijst" ref={lijst}>
        <div className="mark-msg m">
          <div><b>Hallo, ik ben Mark, jouw AI companion!</b> {grap.current}</div>
          <div style={{ marginTop: 6 }}>Vertel wat je wilt doen of wat je niet snapt. Ik zoek op waar het in de app zit, leg het uit en denk mee.</div>
          {berichten.length === 0 && <div className="mark-chips">{VOORBEELDEN.map((v) => <button key={v} type="button" onClick={() => vraag(v)}>{v}</button>)}</div>}
        </div>
        {berichten.map((m, i) => (
          <div key={i} className={`mark-msg ${m.r}${m.fout ? ' fout' : ''}`}>
            <div>{m.t}</div>
            {m.stappen?.length > 0 && <ol>{m.stappen.map((s, j) => <li key={j}>{s}</li>)}</ol>}
            {m.functies?.length > 0 && <div className="mark-ga">{m.functies.filter((f) => functies?.[f.nr]).map((f) => (
              <button key={f.nr} type="button" onClick={() => ga(f.nr)}>
                <span><b>{functies[f.nr].label}</b><small>{f.waarom}</small></span><ArrowRight size={15} />
              </button>))}</div>}
            {i === berichten.length - 1 && m.vervolg?.length > 0 && !bezig && <div className="mark-chips">{m.vervolg.map((v) => <button key={v} type="button" onClick={() => vraag(v)}>{v}</button>)}</div>}
          </div>
        ))}
        {bezig && <div className="mark-msg m mark-denkt"><Sparkles size={14} /> Mark denkt na<span className="mark-puntjes"><i /><i /><i /></span></div>}
      </div>
      <form className="mark-invoer" onSubmit={(e) => { e.preventDefault(); vraag(tekst); }}>
        <textarea ref={invoer} rows={1} value={tekst} placeholder="Wat wil je doen? Bijv. 'licentie aanvragen'" spellCheck lang="nl"
          onChange={(e) => setTekst(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); vraag(tekst); } }} />
        <button type="submit" disabled={!tekst.trim() || bezig} aria-label="Versturen"><Send size={16} /></button>
      </form>
    </div>
  );
}
