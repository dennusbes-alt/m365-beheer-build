// Schrijfhulp onder een tekstvak (v2.103.3). Leest automatisch mee na een typpauze:
// - de AI (als die werkt) beoordeelt de INHOUD (is duidelijk wat er speelde, wat er gedaan is en wat het resultaat is), geeft echte
//   spelfouten met de verbetering (klik = verbeteren) en een verbeterde versie;
// - zonder AI de lokale regels (schrijfhulp.js: vage woorden, oordelen, afkortingen, bekende spelfouten).
// Nooit blokkerend: opslaan/versturen werkt altijd. Overnemen vervangt de tekst; 'Terug naar mijn tekst' zet hem terug.
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Lightbulb, Loader2, Sparkles, Undo2, X } from 'lucide-react';
import { api } from './api.js';
import { controleer } from './schrijfhulp.js';

let aiStand = null;   // gedeeld: één keer per sessie vragen of de AI werkt
const aiBeschikbaar = () => {
  if (!aiStand) aiStand = api('adv.status', {}, { quiet: true, achter: true }).then((r) => !!r.available).catch(() => false);
  return aiStand;
};
const AI_CACHE = new Map();   // tekst -> antwoord (zelfde tekst nooit twee keer laten nalezen)
const genoeg = (t) => t.trim().length >= 12 && t.trim().split(/\s+/).length >= 3;

export default function Schrijfhulp({ tekst, soort = 'notitie', titel = '', onVervang }) {
  const t = String(tekst || '');
  const [rustig, setRustig] = useState(t);
  const [open, setOpen] = useState(false);
  const [weg, setWeg] = useState(false);
  const [ai, setAi] = useState(false);
  const [aiUit, setAiUit] = useState(null);     // {verdict, content, errors, tips, text, van}
  const [aiBezig, setAiBezig] = useState(false);
  const [aiFout, setAiFout] = useState(false);
  const [vorige, setVorige] = useState(null);
  const tm = useRef(null);
  const tmAi = useRef(null);
  const laatste = useRef('');
  useEffect(() => {   // lokale regels na een korte typpauze: geen geflikker tijdens het typen
    clearTimeout(tm.current);
    tm.current = setTimeout(() => setRustig(t), 900);
    return () => clearTimeout(tm.current);
  }, [t]);
  useEffect(() => { aiBeschikbaar().then(setAi); }, []);
  const vraagAi = async (van) => {
    if (AI_CACHE.has(van)) { setAiUit(AI_CACHE.get(van)); return; }
    laatste.current = van;
    setAiBezig(true);
    try {
      const x = await api('adv.schrijfhulp', { text: van, kind: soort, title: titel }, { quiet: true, nobusy: true });
      const uit = { ...x, van };
      AI_CACHE.set(van, uit);
      if (laatste.current === van) { setAiUit(uit); setAiFout(false); }
    } catch { if (laatste.current === van) setAiFout(true); } finally { if (laatste.current === van) setAiBezig(false); }
  };
  useEffect(() => {   // AI leest automatisch mee zodra je even stopt met typen
    clearTimeout(tmAi.current);
    if (!ai || weg || !genoeg(t) || (vorige && t === vorige.nieuw)) return undefined;
    tmAi.current = setTimeout(() => vraagAi(t), AI_CACHE.has(t) ? 0 : 2200);
    return () => clearTimeout(tmAi.current);
  }, [t, ai, weg]); // eslint-disable-line react-hooks/exhaustive-deps
  const lokaal = useMemo(() => controleer(rustig, soort), [rustig, soort]);
  const neem = (nieuw) => { setVorige({ eigen: t, nieuw }); onVervang(nieuw); setOpen(false); };
  const verbeter = (fouten) => {
    let n = t;
    for (const f of fouten) n = n.split(f.fout).join(f.goed);
    onVervang(n);
  };
  const terug = vorige && t === vorige.nieuw;
  if (weg || !t.trim()) return null;

  // AI-oordeel (ook als het voor een iets oudere versie van de tekst is: fouten alleen tonen als ze er nog in staan)
  const fouten = (aiUit?.errors || []).filter((f) => t.includes(f.fout));
  const verbeterd = aiUit && aiUit.text && aiUit.text.trim() !== t.trim() ? aiUit.text : null;
  const metAi = ai && !aiFout && genoeg(t);
  const punten = metAi ? lokaal.punten.filter((p) => p.k !== 'spelling') : lokaal.punten;   // spelling doet de AI beter
  if (!metAi && !punten.length && !terug) return null;

  const goed = aiUit?.verdict === 'goed';
  const kop = aiUit
    ? <><b>{goed ? 'Inhoud: goed.' : aiUit.verdict === 'onduidelijk' ? 'Inhoud: nog onduidelijk.' : 'Inhoud: kan beter.'}</b> {aiUit.content}</>
    : aiBezig ? <span className="sh-mu">Schrijfhulp leest mee...</span>
      : punten.length ? <><b>Schrijftip:</b> {punten[0].t.split(/(?<=\.)\s/)[0]}</>
        : <span className="sh-mu">Schrijfhulp leest mee zodra je even stopt met typen.</span>;
  const Icoon = aiUit ? (goed ? CheckCircle2 : AlertTriangle) : aiBezig ? Loader2 : Lightbulb;
  const extra = (aiUit?.tips?.length || 0) + punten.length + (verbeterd ? 1 : 0) + (lokaal.voorstel && !metAi ? 1 : 0);
  return (
    <div className={'sh' + (open ? ' open' : '') + (aiUit ? (goed ? ' ok' : ' let') : '')} aria-live="polite">
      <div className="sh-regel">
        <Icoon size={14} className={aiBezig && !aiUit ? 'sh-draai' : ''} />
        <button type="button" className="sh-tip" onClick={() => setOpen(!open)} title={open ? 'Minder tonen' : 'Meer tonen'}>
          {kop}{aiUit && aiBezig ? <span className="sh-mu"> (leest opnieuw...)</span> : null}
          {!open && extra > 0 ? <span className="sh-meer"> · meer</span> : null}
        </button>
        {terug && <button type="button" className="sh-knop" onClick={() => { onVervang(vorige.eigen); setVorige(null); }}><Undo2 size={12} /> Terug naar mijn tekst</button>}
        <button type="button" className="sh-x" onClick={() => setWeg(true)} aria-label="Schrijfhulp verbergen" title="Schrijfhulp verbergen"><X size={13} /></button>
      </div>
      {fouten.length > 0 && <div className="sh-fouten">
        <span>Spelling:</span>
        {fouten.map((f) => <button type="button" key={f.fout} className="sh-fout" onClick={() => verbeter([f])} title="Klik om te verbeteren">
          <s>{f.fout}</s> <b>{f.goed}</b></button>)}
        {fouten.length > 1 && <button type="button" className="sh-knop" onClick={() => verbeter(fouten)}>Alles verbeteren</button>}
      </div>}
      {open && <div className="sh-uitleg">
        {aiUit?.tips?.length > 0 && <ul className="sh-tips">{aiUit.tips.map((x) => <li key={x}>{x}</li>)}</ul>}
        {punten.map((p) => <div key={p.k + p.t}>{p.t}</div>)}
        {verbeterd && <div className="sh-voorstel ai"><span><Sparkles size={12} /> Verbeterde versie:</span><p>{verbeterd}</p>
          <button type="button" className="sh-knop" onClick={() => neem(verbeterd)}>Overnemen</button></div>}
        {!metAi && lokaal.voorstel && <div className="sh-voorstel"><span>Je kan er beter dit van maken:</span><p>{lokaal.voorstel}</p>
          <button type="button" className="sh-knop" onClick={() => neem(lokaal.voorstel)}>Overnemen</button></div>}
        {aiUit && !verbeterd && !aiUit.tips?.length && !punten.length && <div className="sh-mu">Niets te verbeteren.</div>}
      </div>}
    </div>);
}
