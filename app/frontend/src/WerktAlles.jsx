// Instellingen > Werkt alles? (alleen de app-beheerder): per product bewijzen dat de app echt werkt, en de fouten die collega's kregen.
// 'Alleen kijken' haalt overal echt gegevens op. 'Ook aanmaken en opruimen' maakt eigen testobjecten in de Justdata-omgeving en ruimt ze weer op.
import { useEffect, useRef, useState } from 'react';
import { Activity, AlertTriangle, Check as Vink, CheckCircle2, ClipboardCopy, Eye, FlaskConical, MinusCircle, RefreshCw, Square, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Kies, Leeg, Loading } from './ui.jsx';

const ICOON = { ok: [CheckCircle2, '#2e8b57'], let: [AlertTriangle, '#c77700'], fout: [XCircle, '#c0392b'], over: [MinusCircle, '#8a929c'] };
const NAAM = { ok: 'gelukt', let: 'let op', fout: 'niet gelukt', over: 'overgeslagen', wacht: 'wacht', bezig: 'bezig' };
const duur = (ms) => (ms >= 60000 ? `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s` : `${(ms / 1000).toFixed(1).replace('.', ',')} s`);
const moment = (t) => (t ? new Date(t).toLocaleString('nl-NL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
const meldFout = (e) => String(e?.message || e);

const Telling = ({ t }) => (
  <span style={{ display: 'inline-flex', gap: 5, flexWrap: 'wrap' }}>
    {t.fout > 0 && <Chip k="r">{t.fout} niet gelukt</Chip>}{t.let > 0 && <Chip k="o">{t.let} let op</Chip>}
    {t.ok > 0 && <Chip k="g">{t.ok} gelukt</Chip>}{t.over > 0 && <Chip k="mu">{t.over} overgeslagen</Chip>}
  </span>);

function Stap({ s }) {
  const [I, kleur] = ICOON[s.status] || [];
  return (
    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 9, padding: '6px 4px' }}>
      <span style={{ width: 17, flex: 'none', marginTop: 1 }} title={NAAM[s.status]}>{s.status === 'bezig' ? <span className="spin" /> : I ? <I size={17} color={kleur} aria-label={NAAM[s.status]} /> : null}</span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ color: s.status === 'wacht' ? '#8a929c' : undefined }}><b>{s.naam}</b>{s.soort === 'schrijven' && <> <Chip k="pu">aanmaken</Chip></>}</div>
        {s.tekst && <div className="hint" style={{ margin: '2px 0 0', overflowWrap: 'anywhere' }}>{s.tekst}</div>}
        {s.technisch && s.status === 'fout' && (
          <details style={{ marginTop: 3 }}><summary className="hint" style={{ cursor: 'pointer', margin: 0 }}>Technische details</summary>
            <div className="hint" style={{ fontFamily: 'Consolas, monospace', overflowWrap: 'anywhere', margin: '3px 0 0' }}>{s.technisch}</div></details>)}
      </div>
      {s.ms > 0 && <span className="hint" style={{ margin: 0, whiteSpace: 'nowrap' }}>{duur(s.ms)}</span>}
    </div>);
}

function Uitkomst({ p, niet, filter, open, zet }) {
  const stappen = p.stappen.filter((s) => filter === 'alles' || s.status === 'fout' || (filter === 'aandacht' && s.status === 'let'));
  const toon = open ?? (filter !== 'alles' || p.telling.fout > 0 || p.telling.bezig > 0);
  return (
    <div style={{ borderTop: '1px solid #e3e8ee', padding: '8px 0' }}>
      <button type="button" aria-expanded={toon} onClick={() => zet(!toon)}
        style={{ border: 0, background: 'none', font: 'inherit', color: 'inherit', textAlign: 'left', padding: 0, cursor: 'pointer', display: 'flex', width: '100%', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <b style={{ flex: 1, minWidth: 160 }}>{toon ? '▾' : '▸'} {p.naam}</b><Telling t={p.telling} />
        <span className="hint" style={{ margin: 0 }}>{moment(p.at)} · {p.schrijven ? 'kijken en aanmaken' : 'alleen kijken'}{p.klant ? ' · bij een klant' : ''} · v{p.versie}</span>
      </button>
      {toon && <div style={{ marginTop: 4 }}>{stappen.map((s) => <Stap key={s.id} s={s} />)}
        {filter === 'alles' && niet?.length > 0 && (
          <details style={{ margin: '4px 0 0 30px' }}><summary className="hint" style={{ cursor: 'pointer', margin: 0 }}>Niet te testen zonder klant of apparaat ({niet.length}): dit kun je zelf proberen</summary>
            {niet.map(({ wat, waarom, zelf }) => <div key={wat} className="hint" style={{ margin: '6px 0 0' }}><b>{wat}.</b> {waarom} {zelf}</div>)}</details>)}
      </div>}
    </div>);
}

const Bevestig = ({ lijst, naam, close }) => (
  <>
    <h3><FlaskConical size={18} /> Aanmaken en opruimen</h3>
    <p>De test maakt alleen eigen testobjecten, met de naam <b>{naam}</b>. Hij leest ze terug, wijzigt ze en verwijdert ze weer. Klanten worden niet geraakt.</p>
    <div style={{ maxHeight: 340, overflow: 'auto' }}>
      {lijst.map((p) => (
        <div key={p.key} style={{ borderTop: '1px solid #e3e8ee', padding: '8px 0' }}>
          <b>{p.naam}</b><div className="hint" style={{ margin: '2px 0' }}>Waar: {p.waar}</div>
          <ul style={{ margin: '2px 0 0 18px', padding: 0 }}>{p.maakt.map((m) => <li key={m}>{m}</li>)}</ul>
        </div>))}
    </div>
    <Msg>Laat de app open tot de test klaar is. Stop je de test, dan ruimt hij eerst nog op. Blijft er toch iets staan, dan probeert de volgende test het opnieuw.</Msg>
    <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" data-bevestig="1" onClick={() => close(true)}>Aanmaken en opruimen</Btn></div>
  </>);

function Test() {
  const [o, setO] = useState(null);
  const [st, setSt] = useState(null);
  const [keuze, setKeuze] = useState(null);
  const [klant, setKlant] = useState('');
  const [filter, setFilter] = useState('alles');
  const [open, setOpen] = useState({});
  const [fout, setFout] = useState('');
  const [start, setStart] = useState(false);
  const weg = useRef(false);
  const opties = () => api('lt.opties', {}, { quiet: true }).then((d) => { if (!weg.current) { setO(d); setKeuze((k) => k || d.producten.map((p) => p.key)); } }).catch((e) => { if (!weg.current) setFout(meldFout(e)); });
  const lees = () => api('lt.stand', {}, { quiet: true }).then((d) => { if (!weg.current) { setSt(d); setFout(''); if (!d.bezig) opties(); } }).catch((e) => { if (!weg.current) setFout(meldFout(e)); });
  useEffect(() => {
    weg.current = false;
    lees();
    return () => { weg.current = true; };
  }, []);
  useEffect(() => {
    if (!st?.bezig) return undefined;
    if (!o) opties();
    const t = setInterval(lees, 1000);
    return () => clearInterval(t);
  }, [st?.bezig]);

  if (!o || !st || !keuze) return fout ? <Msg kind="err">{fout}</Msg> : <Loading text="Livetest laden..." />;
  const alle = o.producten.map((p) => p.key);
  const gekozen = o.producten.filter((p) => keuze.includes(p.key));
  const maakt = gekozen.filter((p) => p.maakt.length);
  const groepen = [...new Set(o.producten.map((p) => p.groep))];
  const zet = (k, aan) => setKeuze((l) => (aan ? [...l, k] : l.filter((x) => x !== k)));
  const begin = async (schrijven) => {
    if (schrijven && !await openModal((close) => <Bevestig lijst={maakt} naam={o.naam} close={close} />, { wide: true })) return;
    setStart(true);
    const d = await act('lt.start', { producten: keuze, schrijven, akkoord: schrijven, tid: schrijven ? '' : klant });
    setStart(false);
    if (d) { setOpen({}); setFilter('alles'); setSt(d); }
  };
  const stop = async () => { const d = await act('lt.stop', {}); if (d) setSt(d); };
  const kopieer = async () => {
    const d = await api('lt.tekst', { fout: filter !== 'alles' }, { quiet: true }).catch(() => null);
    if (!d) { toast('De uitkomst kon niet worden gelezen.', 'e'); return; }
    navigator.clipboard.writeText(d.text).then(() => toast('Uitkomst gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));
  };
  const nu = st.nu;
  const klaar = nu ? st.totaal - nu.wacht - nu.bezig : 0;
  const bezigMet = st.bezig ? st.producten.flatMap((p) => p.stappen.filter((s) => s.status === 'bezig').map((s) => `${p.naam}: ${s.naam}`)) : [];
  const zichtbaar = st.producten.filter((p) => filter === 'alles' || p.telling.fout > 0 || (filter === 'aandacht' && p.telling.let > 0));
  return (
    <>
      <Card title="Werkt alles?" icon={Activity}
        right={!st.bezig && <Btn s onClick={() => setKeuze(keuze.length === alle.length ? [] : alle)}>{keuze.length === alle.length ? 'Niets kiezen' : 'Alles kiezen'}</Btn>}>
        <p className="hint">Test per product of de app echt werkt. <b>Alleen kijken</b> haalt gegevens op en wijzigt niets bij klanten of in jullie systemen (de app bewaart hooguit zijn eigen tussenstand, zoals de Pax8-maandstand). <b>Ook aanmaken en opruimen</b> maakt daarnaast testobjecten in de eigen Justdata-omgeving en haalt ze weer weg.</p>
        {fout && <Msg kind="warn">{fout}</Msg>}
        {o.resten > 0 && !st.bezig && <Msg kind="warn">Van een vorige test {o.resten === 1 ? 'staat nog 1 testobject' : `staan nog ${o.resten} testobjecten`}. Kies 'Ook aanmaken en opruimen' om dat op te ruimen.</Msg>}
        {!st.bezig && <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', gap: '12px 20px', margin: '10px 0' }}>
            {groepen.map((g) => (
              <div key={g}><div className="hint" style={{ margin: '0 0 4px', fontWeight: 700 }}>{g}</div>
                {o.producten.filter((p) => p.groep === g).map((p) => (
                  <Check key={p.key} checked={keuze.includes(p.key)} onChange={(v) => zet(p.key, v)}>{p.naam}{p.maakt.length > 0 && <span title="Kan ook testobjecten maken"><FlaskConical size={13} style={{ marginLeft: 5, verticalAlign: -2, color: '#7a5ea8' }} /></span>}</Check>))}
              </div>))}
          </div>
          {o.klanten.length > 0 && gekozen.some((p) => p.m365) && (
            <label className="hint" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', margin: '0 0 10px' }}>Microsoft 365 bekijken bij
              <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ maxWidth: 280, width: 'auto' }}>
                <option value="">de eigen Justdata-omgeving</option>{o.klanten.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</select>
              {klant && <span>Geldt alleen voor kijken. Aanmaken gebeurt nooit bij een klant.</span>}</label>)}
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <Btn v="p" icon={Eye} disabled={!keuze.length || start} onClick={() => begin(false)}>Alleen kijken</Btn>
            <Btn icon={FlaskConical} disabled={!maakt.length || start} onClick={() => begin(true)}>Ook aanmaken en opruimen</Btn>
            <span className="hint" style={{ margin: 0 }}>{keuze.length ? `${keuze.length} gekozen${maakt.length ? `, waarvan ${maakt.length} ook testobjecten kunnen maken` : ''}` : 'Kies minstens een product.'}</span>
          </div></>}
        {st.bezig && nu && (
          <div role="status">
            <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="spin" /><b>{klaar} van {st.totaal} stappen</b><Telling t={nu} /><span style={{ flex: 1 }} />
              <Btn s v="d" icon={Square} disabled={st.stopt} onClick={stop}>{st.stopt ? (st.schrijven ? 'Stopt, ruimt eerst op...' : 'Stopt...') : 'Stoppen'}</Btn></div>
            <div style={{ height: 7, background: '#e3e8ee', borderRadius: 4, overflow: 'hidden', margin: '10px 0 6px' }}><div style={{ height: '100%', width: `${Math.round(100 * klaar / Math.max(1, st.totaal))}%`, background: '#00aeef', transition: 'width .4s' }} /></div>
            <div className="hint" style={{ margin: 0 }}>{bezigMet.slice(0, 3).join(' · ')}</div>
          </div>)}
        {st.fout && <Msg kind="err">{st.fout}</Msg>}
      </Card>
      <div style={{ height: 14 }} />
      <Card title="Uitkomst" icon={CheckCircle2} right={st.producten.length > 0 && <Btn s icon={ClipboardCopy} onClick={kopieer}>Kopieer als tekst</Btn>}>
        {!st.producten.length ? <Leeg klein titel="Nog niet getest" uitleg="Kies hierboven de producten en klik op Alleen kijken." /> : <>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10 }}>
            <div role="radiogroup" aria-label="Filter"><Kies on={filter === 'alles'} onClick={() => setFilter('alles')}>Alles</Kies>
              <Kies on={filter === 'fout'} onClick={() => setFilter('fout')}>Niet gelukt ({st.telling.fout})</Kies>
              <Kies on={filter === 'aandacht'} onClick={() => setFilter('aandacht')}>Niet gelukt en let op ({st.telling.fout + st.telling.let})</Kies></div>
            <Telling t={st.telling} /></div>
          {zichtbaar.map((p) => <Uitkomst key={p.key} p={p} filter={filter} niet={o.producten.find((x) => x.key === p.key)?.niet} open={open[p.key]} zet={(v) => setOpen((x) => ({ ...x, [p.key]: v }))} />)}
          {!zichtbaar.length && <Leeg klein icon={CheckCircle2} titel="Niets gevonden" uitleg="Bij de geteste producten is geen stap mislukt." />}</>}
      </Card>
    </>);
}

function Collegas() {
  const [l, setL] = useState(null);
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  const laad = () => { setBezig(true); return api('lt.fouten', { fresh: true }, { quiet: true }).then((d) => { setL(d.fouten); setFout(''); }).catch((e) => setFout(meldFout(e))).finally(() => setBezig(false)); };
  useEffect(() => { laad(); }, []);
  const opgelost = async (ids, vraag) => {
    if (vraag && !await ask(`Alle ${ids.length} regels weghalen? Komt een fout terug, dan verschijnt hij vanzelf opnieuw.`, 'Alles opgelost', false, "Fouten bij collega's")) return;
    const d = await act('lt.fout.weg', { ids });
    if (d) setL(d.fouten);
  };
  return (
    <Card title="Fouten bij collega's" icon={AlertTriangle} right={<><Btn s icon={RefreshCw} disabled={bezig} onClick={laad}>Vernieuwen</Btn>{l?.length > 1 && <Btn s onClick={() => opgelost(l.map((r) => r.id), true)}>Alles opgelost</Btn>}</>}>
      <p className="hint">Acties die bij iemand mislukten door een storing of een fout in de app. Adressen, sleutels en klantnamen zijn eruit gehaald.</p>
      {fout && <Msg kind="err">{fout}</Msg>}
      {!l ? !fout && <Loading text="Fouten laden..." /> : !l.length ? <Leeg klein icon={CheckCircle2} titel="Geen fouten" uitleg="Er staan geen mislukte acties open." />
        : l.map((r) => (
          <div key={r.id} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '9px 4px', borderTop: '1px solid #e3e8ee' }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ overflowWrap: 'anywhere' }}><b>{r.melding}</b></div>
              <div className="hint" style={{ margin: '3px 0 0', overflowWrap: 'anywhere' }}>{moment(r.laatst)} · {(r.wie || []).join(', ')} · {r.actie} · {r.technisch} · v{r.versie}</div>
            </div>
            <Chip k={r.n > 4 ? 'r' : 'o'}>{r.n}x</Chip>
            <Btn s icon={Vink} onClick={() => opgelost([r.id])}>Opgelost</Btn>
          </div>))}
    </Card>);
}

export default function WerktAlles() {
  return <><Test /><div style={{ height: 14 }} /><Collegas /></>;
}
