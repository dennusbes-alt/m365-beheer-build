// Schrijfhulp onder een tekstvak (v2.99): verschijnt pas na een typpauze, als een smalle, lichte regel. Nooit blokkerend:
// opslaan/versturen werkt altijd. Tips komen uit lokale regels (schrijfhulp.js, geen AI-tegoed); 'Met AI verbeteren' alleen op
// een klik en alleen als de AI werkt. Overnemen vervangt de tekst; met Ctrl+Z (of 'Terug') krijg je je eigen tekst terug.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Lightbulb, Sparkles, Undo2, X } from 'lucide-react';
import { api } from './api.js';
import { controleer } from './schrijfhulp.js';

let aiStand = null;   // gedeeld: één keer per sessie vragen of de AI werkt
const aiBeschikbaar = () => {
  if (!aiStand) aiStand = api('adv.status', {}, { quiet: true, achter: true }).then((r) => !!r.available).catch(() => false);
  return aiStand;
};

export default function Schrijfhulp({ tekst, soort = 'notitie', titel = '', onVervang }) {
  const [rustig, setRustig] = useState(tekst);
  const [open, setOpen] = useState(false);
  const [weg, setWeg] = useState(false);
  const [ai, setAi] = useState(false);
  const [aiUit, setAiUit] = useState(null);
  const [aiBezig, setAiBezig] = useState(false);
  const [vorige, setVorige] = useState(null);
  const tm = useRef(null);
  useEffect(() => {   // pas na een korte typpauze controleren: geen geflikker tijdens het typen
    clearTimeout(tm.current);
    tm.current = setTimeout(() => setRustig(tekst), 900);
    return () => clearTimeout(tm.current);
  }, [tekst]);
  useEffect(() => { aiBeschikbaar().then(setAi); }, []);
  useEffect(() => { if (aiUit && tekst !== aiUit.van) setAiUit(null); }, [tekst]); // eslint-disable-line react-hooks/exhaustive-deps
  const r = useMemo(() => controleer(rustig, soort), [rustig, soort]);
  const neem = (nieuw) => { setVorige({ eigen: tekst, nieuw }); onVervang(nieuw); setAiUit(null); setOpen(false); };
  const terug = vorige && tekst === vorige.nieuw;
  const vraagAi = async () => {
    setAiBezig(true);
    try { const x = await api('adv.schrijfhulp', { text: tekst, kind: soort, title: titel }, { quiet: true }); setAiUit({ ...x, van: tekst }); setOpen(true); } catch { setAiUit({ fout: true, van: tekst }); } finally { setAiBezig(false); }
  };
  const heeft = r.punten.length > 0 || aiUit;
  if (weg || (!heeft && !terug) || !String(tekst || '').trim()) return null;
  return (
    <div className={'sh' + (open ? ' open' : '')} aria-live="polite">
      {heeft && <div className="sh-regel">
        <Lightbulb size={14} />
        <button type="button" className="sh-tip" onClick={() => setOpen(!open)}>
          {r.punten.length ? <><b>Schrijftip:</b> {r.punten[0].t.split(/(?<=\.)\s/)[0]}{r.punten.length > 1 && !open ? <span className="sh-meer"> +{r.punten.length - 1}</span> : null}</> : <b>Voorstel van de AI</b>}
        </button>
        {r.voorstel && <button type="button" className="sh-knop" onClick={() => neem(r.voorstel)} title={r.voorstel}>Voorstel overnemen</button>}
        {ai && soort !== 'tijd' && <button type="button" className="sh-knop" disabled={aiBezig} onClick={vraagAi}><Sparkles size={12} /> {aiBezig ? 'Bezig...' : 'Met AI verbeteren'}</button>}
        <button type="button" className="sh-x" onClick={() => setWeg(true)} aria-label="Tips verbergen"><X size={13} /></button>
      </div>}
      {!heeft && terug && <div className="sh-regel"><Lightbulb size={14} /><span className="sh-tip">Overgenomen.</span>
        <button type="button" className="sh-knop" onClick={() => { onVervang(vorige.eigen); setVorige(null); }}><Undo2 size={12} /> Terug naar mijn tekst</button></div>}
      {open && <div className="sh-uitleg">
        {r.punten.map((p) => <div key={p.k + p.t}>{p.t}</div>)}
        {r.voorstel && <div className="sh-voorstel"><span>Je kan er beter dit van maken:</span><p>{r.voorstel}</p>
          <button type="button" className="sh-knop" onClick={() => neem(r.voorstel)}>Overnemen</button></div>}
        {aiUit && !aiUit.fout && <div className="sh-voorstel ai"><span><Sparkles size={12} /> Voorstel van de AI:</span><p>{aiUit.text}</p>
          {aiUit.tips?.length > 0 && <ul>{aiUit.tips.map((x) => <li key={x}>{x}</li>)}</ul>}
          <button type="button" className="sh-knop" onClick={() => neem(aiUit.text)}>Overnemen</button></div>}
        {aiUit?.fout && <div className="hint" style={{ margin: 0 }}>De AI kon nu geen voorstel maken.</div>}
      </div>}
    </div>);
}
