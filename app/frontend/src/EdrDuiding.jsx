// Datto EDR: wat speelt er echt bij een melding, hoe zeker is dat en wat is de ene volgende stap. Backend: h_edrduiding.py (combineert Datto EDR met
// Datto RMM en een controle op de computer die alleen leest). Bewust precies een hoofdknop: collega's hoeven niet zelf te bedenken wat er moet gebeuren.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Archive, Bot, CheckCircle2, ChevronDown, ChevronRight, CircleHelp, Info, Lock, MonitorCheck, PhoneCall, ShieldAlert, ShieldCheck, UserCheck, Wrench } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';

const ICOON = { gevaar: ShieldAlert, verdacht: AlertTriangle, gestopt: ShieldCheck, ai: Bot, beheer: Wrench, vals: CheckCircle2, ongewenst: Archive, test: CheckCircle2, onbekend: CircleHelp };
const KNOP = { bekend: Bot, pc: MonitorCheck, l2: PhoneCall, isoleer: Lock, vraag: UserCheck, afhandelen: CheckCircle2, quarantaine: Archive };
const REDEN = { alarm: ['r', AlertTriangle, 'Alarm'], let: ['o', Info, 'Let op'], goed: ['g', CheckCircle2, 'Geruststellend'], info: ['mu', Info, 'Info'] };

// De duiding van een melding ophalen; volgt vanzelf een lopende controle op de computer
export function useDuiding(id, teller) {
  const [d, setD] = useState(null);
  const tm = useRef(null);
  const nu = useRef(id);
  const laad = () => api('edr.duiding', { id }, { quiet: true }).then((x) => {
    if (nu.current !== id) return;
    setD(x);
    clearTimeout(tm.current);
    if (x.pc?.state === 'bezig') tm.current = setTimeout(laad, 10000);
  }).catch((e) => { if (nu.current === id) setD({ error: e.message }); });
  useEffect(() => { nu.current = id; setD(null); }, [id]);
  useEffect(() => { laad(); return () => clearTimeout(tm.current); }, [id, teller]); // eslint-disable-line react-hooks/exhaustive-deps
  return [d, laad];
}

// Naar de tweede lijn: de app zet alle bevindingen in het ticket, de medewerker hoeft alleen iets toe te voegen als hij iets weet
export function NaarL2({ host, close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3><PhoneCall size={18} style={{ verticalAlign: -3 }} /> Naar de tweede lijn{host ? ` · ${host}` : ''}</h3>
      <p>De app zet alle bevindingen in het ticket (of maakt er een als dat er nog niet is) en zet het bij de tweede lijn. Je hoeft zelf niets uit te zoeken.</p>
      <label className="f">Weet je zelf nog iets dat helpt? (optioneel)</label>
      <textarea rows={3} autoFocus value={t} onChange={(e) => setT(e.target.value)} placeholder="Bijv. de gebruiker had net een bijlage geopend" />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" onClick={() => close({ note: t.trim() })}>Doorzetten</button></div>
    </>);
}

// Veel meldingen van hetzelfde AI-programma op een computer samen afhandelen. De app heeft het programma herkend en de opdrachten gelezen, dus de gebruiker
// hoeft niets te bevestigen. Wat er niet eenduidig bij hoort blijft staan (de server kijkt bij het afhandelen zelf opnieuw).
export function GroepAi({ host, items, rest, periode, close }) {
  const [extra, setExtra] = useState('');
  const namen = [...new Set(items.map((a) => a.oordeel.ai))].join(' en ');
  const tel = {};
  items.forEach((a) => { const k = a.rule || a.name; tel[k] = (tel[k] || 0) + 1; });
  const soorten = Object.entries(tel).sort((x, y) => y[1] - x[1]);
  const note = `${namen} (AI-programma) werkte op deze computer, ${periode}. De app herkende het programma en las de opdrachten: niets gevaarlijks gevonden.${extra.trim() ? ` ${extra.trim()}` : ''}`;
  return (
    <>
      <h3><Bot size={18} style={{ verticalAlign: -3 }} /> {items.length} meldingen van {namen} op {host}</h3>
      <p>De app herkende {namen} en las alle opdrachten: er staat niets gevaarlijks in. Je hoeft ze niet los te bekijken en de gebruiker niet te bellen.</p>
      <p style={{ marginBottom: 4 }}>Waar Datto op aansloeg:</p>
      <ul className="edrd-soorten">{soorten.slice(0, 5).map(([k, n]) => <li key={k}>{n}x {k}</li>)}{soorten.length > 5 && <li>en nog {soorten.length - 5} andere soorten</li>}</ul>
      {rest > 0 && <Msg kind="info">{rest === 1 ? 'Eén andere melding van deze computer blijft' : `${rest} andere meldingen van deze computer blijven`} gewoon staan. Die bekijk je apart.</Msg>}
      <label className="f">Opmerking (mag leeg)</label>
      <input value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="Komt bij de melding te staan" />
      <div className="hint" style={{ marginTop: 8 }}>Hoort {namen} niet op deze computer? Sluit dit venster, open een van de meldingen en zet hem door naar de tweede lijn.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ note })}>{items.length} samen afhandelen</button></div>
    </>);
}

export function Duiding({ d, doe }) {
  const [alles, setAlles] = useState(false);
  if (!d) return <div className="edrd mu"><Loading text="De app zoekt uit wat er speelt..." /></div>;
  if (d.error) return <Msg kind="warn">De app kan nu niet uitzoeken wat er speelt: {d.error} Zet de melding bij twijfel door naar de tweede lijn.</Msg>;
  const { oordeel: o, route: r, pc } = d;
  const Ic = ICOON[o.code] || CircleHelp;
  const nu = r.nu || {};
  const KIc = KNOP[nu.actie];
  const lijst = alles ? o.redenen : o.redenen.slice(0, 4);
  return (
    <>
      <section className={`edrd ${o.kleur}`} aria-label="Wat speelt er">
        <div className="edrd-kop"><Ic size={22} /><h4>{o.titel}</h4><span className="edrd-zeker">zekerheid: <b>{o.zekerheid}</b></span></div>
        <p>{o.uitleg}</p>
        {lijst.length > 0 && <ul>{lijst.map((x, i) => { const [k, I, l] = REDEN[x.k] || REDEN.info; return <li key={i} className={k}><I size={14} aria-label={l} /><span>{x.t}</span></li>; })}</ul>}
        {o.redenen.length > 4 && <button type="button" className="linkknop" onClick={() => setAlles(!alles)}>{alles ? <ChevronDown size={13} /> : <ChevronRight size={13} />} {alles ? 'Minder tonen' : `Nog ${o.redenen.length - 4} ${o.redenen.length === 5 ? 'bevinding' : 'bevindingen'}`}</button>}
      </section>
      <section className="edrd-stap" aria-label="Doe nu dit">
        <small>{nu.actie || !nu.t ? 'Doe nu dit' : 'Stand'}</small>
        <h4>{nu.t}</h4>
        <p>{nu.x}</p>
        {nu.knop && <div className="btns"><Btn v={nu.actie === 'isoleer' ? 'd' : 'p'} icon={KIc} onClick={() => doe(nu.actie)}>{nu.knop}</Btn>
          {nu.actie === 'vraag' && <Btn icon={PhoneCall} onClick={() => doe('l2')}>Nee of geen idee: naar de tweede lijn</Btn>}</div>}
        {r.daarna?.length > 0 && <div className="edrd-daarna"><b>Daarna</b>{r.daarna.map((x, i) => <div key={i}>{x}</div>)}</div>}
        {r.niet && <div className="edrd-niet"><AlertTriangle size={14} /> {r.niet}</div>}
        {r.keuzes?.length > 0 && <div className="edrd-anders"><b>{nu.knop ? 'Of kies zelf iets anders' : 'Je kunt ook'}</b>
          {r.keuzes.map((k) => { const I = KNOP[k.actie]; return (
            <button key={k.actie} type="button" onClick={() => doe(k.actie)}><I size={16} /><span><b>{k.knop}</b><small>{k.x}</small></span></button>); })}</div>}
        {pc?.state === 'klaar' && <div className="hint" style={{ margin: '8px 0 0' }}>Computer gecontroleerd op {pc.at} door {pc.by}. <button type="button" className="linkknop" onClick={() => doe('pc')}>Opnieuw controleren</button></div>}
        {pc?.state === 'mislukt' && <div className="hint" style={{ margin: '8px 0 0' }}>{pc.reason} <button type="button" className="linkknop" onClick={() => doe('pc')}>Opnieuw proberen</button></div>}
        {!pc?.state && pc?.reason && nu.actie && <div className="hint" style={{ margin: '8px 0 0' }}>Controle op de computer kan nu niet: {pc.reason}</div>}
      </section>
    </>);
}

// Instellingen: staat het component voor de controle op de computer in Datto RMM?
export function EdrControleInstellen({ Card }) {
  const [s, setS] = useState(null);
  const laad = (fresh) => api('edr.controle.stand', { fresh: !!fresh }, { quiet: true }).then(setS).catch((e) => setS({ ready: false, error: e.message }));
  useEffect(() => { laad(true); }, []);
  const kopieer = async () => {
    const r = await act('edr.controle.stand', { script: true }, { quiet: true });
    if (r?.text) navigator.clipboard.writeText(r.text).then(() => toast('Script gekopieerd: plak het in het Datto-component.', 'g'), () => toast('Kopiëren is niet gelukt.', 'e'));
  };
  return (
    <Card title="Controle bij Datto EDR-meldingen" icon={ShieldCheck}>
      {!s ? <Loading text="Component controleren..." /> : <>
        {s.error ? <Msg kind="warn">{s.error}</Msg> : s.ready ? <Msg kind="ok">Het component {s.name} staat klaar in Datto RMM.</Msg>
          : <Msg kind="warn">Het component staat nog niet in Datto RMM. Maak het eenmalig aan: Automation &gt; Components &gt; Create Component &gt; Scripts &gt; PowerShell, naam precies <b>Justdata EDR-controle</b>, timeout <b>600</b> seconden
            en de variabelen (String, standaardwaarde -): <b>EdrPath, EdrProcess</b>.</Msg>}
        <div className="hint">Hiermee zoekt de app bij een melding op de computer zelf op wie de maker van een bestand is, waar het vandaan komt en wie het startte. Het script leest alleen en wijzigt niets. {s.ready ? <Chip k="g">klaar</Chip> : null}</div>
        <div className="btns"><Btn s v={s.ready ? '' : 'p'} onClick={kopieer}>Script kopiëren</Btn><Btn s onClick={() => laad(true)}>Opnieuw controleren</Btn></div></>}
    </Card>);
}
