// Sales: rapport voor de klant met de staat van alle computers en welke aan vervanging toe zijn (sa.vv.*, v2.137.1).
import { useEffect, useRef, useState } from 'react';
import { FileText, MonitorX, RefreshCw } from 'lucide-react';
import { act, api } from './api.js';
import { KlantKiezen } from './ContractDocs.jsx';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Kies, Loading } from './ui.jsx';

const STAAT = { nu: 'Nu vervangen', plan: 'Vervanging plannen', bij: 'Bijwerken', onb: 'Te weinig gegevens', weg: 'Niet meer gezien', ok: 'In orde' };

function Rapport({ companyId, company, close }) {
  const [d, setD] = useState(null);
  const [jaren, setJaren] = useState(5);
  const [weg, setWeg] = useState([]);
  const [oordeel, setOordeel] = useState({});
  const [toon, setToon] = useState('');
  const [intro, setIntro] = useState('');
  const [prijs, setPrijs] = useState('');
  const leeft = useRef(true);
  const vraag = { companyId, company, years: jaren, verdict: oordeel };
  const volg = async (fresh) => {
    try {
      let r = await api('sa.vv.start', { ...vraag, fresh }, { quiet: true });
      while (leeft.current && r.busy) { setD(r); await new Promise((k) => setTimeout(k, 1200)); r = await api('sa.vv.stand', vraag, { quiet: true, nobusy: true }); }
      if (leeft.current) setD(r);
    } catch (e) { if (leeft.current) setD({ errors: [e.message], devices: [] }); }
  };
  useEffect(() => { leeft.current = true; volg(false); return () => { leeft.current = false; }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d?.ready) api('sa.vv.stand', vraag, { quiet: true, nobusy: true }).then((r) => leeft.current && r.ready && setD(r)).catch(() => {}); }, [jaren, oordeel]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || d.busy) return (<><h3>Vervangingsrapport: {company}</h3><Loading text={`${d?.step || 'Beginnen'}...`} /><div className="bar" style={{ margin: '4px 0 14px' }}><i style={{ width: `${d?.pct || 2}%` }} /></div>
    <div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn></div></>);
  const in_ = d.devices.filter((x) => !weg.includes(x.name));
  const tel = (k) => in_.filter((x) => x.state === k).length;
  const rijen = d.devices.filter((x) => !toon || x.state === toon);
  const maak = async () => {
    const r = await act('sa.vv.pdf', { ...vraag, skip: weg, intro, price: prijs }, { msg: 'Rapport maken...' });
    if (r) toast(`${r.name} staat in Downloads.`, 'g');
  };
  return (<>
    <h3>Vervangingsrapport: {company}</h3>
    {d.errors.map((e) => <Msg key={e} kind="warn">{e}</Msg>)}
    {!d.devices.length ? <Msg kind="info">Bij deze klant zijn geen computers gevonden in Datto RMM of Intune. Controleer of de site in Datto RMM aan dit bedrijf is gekoppeld.</Msg> : <>
      <div className="vv-tel">{['nu', 'plan', 'bij', 'ok', 'weg', 'onb'].filter((k) => k !== 'weg' && k !== 'onb' ? true : tel(k)).map((k) => (
        <button key={k} type="button" className={`${k}${toon === k ? ' on' : ''}`} aria-pressed={toon === k} onClick={() => setToon(toon === k ? '' : k)}><b>{tel(k)}</b>{STAAT[k]}</button>))}</div>
      <div className="vv-vak"><div>
        <div className="vv-kop"><span>Computer</span><span>Waarom</span><span>Oordeel</span></div>
        <div className="vv-lijst">{rijen.map((x) => (
          <div key={x.name} className={weg.includes(x.name) ? 'uit' : ''}>
            <Check checked={!weg.includes(x.name)} onChange={(v) => setWeg(v ? weg.filter((n) => n !== x.name) : [...weg, x.name])}><b>{x.name}</b>
              <small>{[x.user, x.model].filter(Boolean).join(' · ') || 'model onbekend'}</small><small>{x.ageText === 'onbekend' ? 'leeftijd onbekend' : x.ageText} · {x.os}{x.ram ? ` · ${x.ram} GB` : ''}</small></Check>
            <span>{x.reasons.length ? x.reasons.map((r) => <small key={r.t} title={r.d}>{r.t}</small>) : <small>Niets aan de hand</small>}</span>
            <select aria-label={`Oordeel over ${x.name}`} className={x.state} value={x.state} onChange={(e) => setOordeel({ ...oordeel, [x.name]: e.target.value })}>{Object.entries(STAAT).filter(([k]) => ['nu', 'plan', 'bij', 'ok'].includes(k) || k === x.state).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </div>))}</div></div>
        <aside>
          <label className="f" style={{ marginTop: 0 }}>Vervanging plannen vanaf</label>
          <div className="btns">{[4, 5, 6].map((n) => <Kies key={n} on={jaren === n} onClick={() => setJaren(n)}>{n} jaar</Kies>)}</div>
          <div className="hint">Vanaf {jaren + 2} jaar is het advies: nu vervangen.</div>
          <label className="f">Richtprijs per computer (optioneel)</label>
          <input type="text" inputMode="decimal" value={prijs} onChange={(e) => setPrijs(e.target.value.replace(/[^\d.,]/g, ''))} placeholder="Bijvoorbeeld 950" />
          <div className="hint">Exclusief btw. Leeg laten = geen prijzen in het rapport.</div>
          <label className="f">Persoonlijke inleiding (optioneel)</label>
          <textarea rows={4} value={intro} onChange={(e) => setIntro(e.target.value)} placeholder="Komt op de eerste pagina." />
          <div className="hint">Haal het vinkje weg bij een computer die niet in het rapport moet.</div>
        </aside></div></>}
    <div className="foot"><span className="hint" style={{ margin: 0, marginRight: 'auto' }}>{d.at && `Gemeten op ${d.at}`}</span><Btn icon={RefreshCw} onClick={() => { setD(null); volg(true); }}>Opnieuw meten</Btn><Btn onClick={() => close(null)}>Sluiten</Btn>
      <Btn v="p" icon={FileText} disabled={!in_.length} onClick={maak}>Rapport voor de klant (PDF)</Btn></div>
  </>);
}

export async function openVervanging(klant) {
  const k = klant?.companyId != null ? klant : await openModal((close) => <KlantKiezen close={close} titel="Vervangingsrapport: klant kiezen" uitleg="Van welke klant wil je de computers bekijken?" />);
  if (k) openModal((close) => <Rapport companyId={k.companyId ?? k.id} company={k.company || k.name} close={close} />, { xl: true });
}
export const VervangKnop = ({ klant, s }) => <Btn s={s} icon={MonitorX} onClick={() => openVervanging(klant)} title="Rapport voor de klant: de staat van alle computers en welke aan vervanging toe zijn, met uitleg">Vervangingsrapport</Btn>;
