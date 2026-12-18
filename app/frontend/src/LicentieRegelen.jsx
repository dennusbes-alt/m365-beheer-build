// Licentie of abonnement regelen (v2.144): één knop bij een ticket. Kies de situatie, de app stelt voor wat er moet gebeuren
// (al aangevinkt, in gewone taal) en regelt het in één keer: aanvraag bij de directie (Pax8/IPOne), pakket of abonnement direct
// op het contract, of niets bestellen als er nog een licentie vrij is. Backend: h_licentieregelen.py (lic.regelen.voorstel, lic.regelen).
import { useEffect, useState } from 'react';
import { CircleArrowUp, HelpCircle, KeyRound, Minus, Phone, Plus, Smartphone, Trash2, UserMinus, UserPlus, Wand2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';
import { LicentieKeuze } from './Licenties.jsx';

const ICOON = { nieuw: UserPlus, weg: UserMinus, toestel: Smartphone, extra: Plus };
const CHIP = { vrij: ['Niets bestellen', 'lr-c-vrij'], bestellen: ['Wordt besteld', 'lr-c-best'], contract: ['Op contract', 'lr-c-con'], eraf: ['Gaat eraf', 'lr-c-eraf'] };
const NA = {
  nieuw: 'Wat besteld moet worden, regelt de directie; het ticket wacht tot dat klaar is. Pakket en contract gaan direct, facturatie gaat vanzelf mee.',
  weg: 'De opzeggingen gaan naar de directie. Tot wanneer een licentie loopt, staat in de notitie, zodat je het aan de klant kunt doorgeven.',
  toestel: 'Staat direct op het contract. Er hoeft niets besteld te worden.',
  extra: 'De app kijkt eerst of er nog een licentie vrij is. Wat besteld moet worden, regelt de directie; abonnementen gaan direct op het contract.',
};
const kern = (s) => String(s || '').toLowerCase().replace(/\[[^\]]*\]|\(.*?\)|microsoft 365|office 365|microsoft/g, ' ').replace(/[^a-z0-9+]+/g, ' ').trim();

export function licentieRegelen(t) {
  return openModal((close) => <RegelVenster t={t} close={close} />, { xl: true });
}

function RegelVenster({ t, close }) {
  const [sit, setSit] = useState('');
  const [d, setD] = useState(null);
  const [aan, setAan] = useState({});
  const [keuze, setKeuze] = useState({});            // licentie kiezen als de app niet weet welke
  const [extra, setExtra] = useState([]);            // situatie 'extra': zelf gekozen onderdelen
  const [voor, setVoor] = useState(t.contact?.name || t.contactName || '');
  const [note, setNote] = useState('');
  const [bezig, setBezig] = useState(false);
  const [uit, setUit] = useState(null);
  const [zelf, setZelf] = useState(false);   // situatie zelf gekozen (niet meer 'voorgekozen')
  const [concept, setConcept] = useState(null);   // v2.161.8: ingevuld maar nog niet 'Toevoegen' geklikt: Regelen neemt het mee
  const laad = (s) => {
    setD(null);
    api('lic.regelen.voorstel', { companyId: t.companyId, company: t.company || '', title: t.title || '', description: t.description || '', email: t.contact?.email || '', situation: s || '' }, { quiet: true })
      .then((r) => { setD(r); setSit(r.situation); setAan(Object.fromEntries((r.items || []).map((x) => [x.key, x.checked]))); })
      .catch((e) => setD({ error: e.message, items: [], situations: {} }));
  };
  useEffect(() => { laad(''); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = (s) => { if (s !== sit) { setZelf(true); setSit(s); setExtra([]); setKeuze({}); setConcept(null); laad(s); } };

  const items = (d?.items || []).map((x) => (x.choose ? { ...x, title: keuze.product || 'Licentie kiezen', action: { ...x.action, product: keuze.product, ...(keuze.serviceId ? { serviceId: keuze.serviceId, productId: keuze.productId, term: keuze.term, termLabel: keuze.termLabel } : {}) } } : x));
  const gekozen = [...items.filter((x) => aan[x.key]), ...extra, ...(concept ? [concept] : [])];
  const onvolledig = gekozen.some((x) => x.action && x.action.kind === 'aanvraag' && !x.action.product);
  const regelen = async () => {
    setBezig(true);
    const r = await act('lic.regelen', { ticketId: t.id, ticketNumber: t.number || '', companyId: t.companyId, company: t.company || '', situation: sit, forWho: voor.trim(), note: note.trim(),
      items: gekozen.map((x) => ({ title: x.title, state: x.state, action: x.action })) }, { msg: 'Licenties en abonnementen regelen...' });
    setBezig(false);
    if (!r) return;
    setUit(r);
    toast(r.failed ? `${r.ok} geregeld, ${r.failed} niet gelukt: zie het overzicht.` : `${r.ok} onderde${r.ok === 1 ? 'el' : 'len'} geregeld. Er staat een notitie op het ticket.`, r.failed ? 'e' : 'g');
  };

  if (uit) return (
    <>
      <h3 className="lr-kop"><KeyRound size={18} />Geregeld</h3>
      <div className="lr-lijst">{uit.results.map((x, i) => (
        <div key={i} className={`lr-uit ${x.ok ? 'ok' : 'fout'}`}><b>{x.title}</b><small>{x.text}</small></div>))}</div>
      {uit.failed > 0 && <Msg kind="warn">Wat niet gelukt is, kun je opnieuw proberen of via Meer &gt; losse knoppen regelen.</Msg>}
      <div className="foot"><button className="btn p" onClick={() => close(uit)}>Sluiten</button></div>
    </>);

  return (
    <>
      <h3 className="lr-kop"><KeyRound size={18} />Licentie of abonnement regelen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.company}{t.title ? ` · ticket "${t.title}"` : ''}</div>
      <div className="lr-label">Wat is er aan de hand?{d && !d.error && !zelf && <span> (voorgekozen op basis van het ticket)</span>}</div>
      <div className="lr-sit">
        {Object.entries(d?.situations && Object.keys(d.situations).length ? d.situations : { nieuw: 'Nieuwe medewerker', weg: 'Medewerker gaat weg', toestel: 'Telefoon of tablet beheren', extra: 'Iemand heeft iets extra nodig' }).map(([k, l]) => {
          const I = ICOON[k] || Plus;
          return <button key={k} type="button" aria-pressed={sit === k} onClick={() => kies(k)}><I size={20} />{l}</button>;
        })}
      </div>
      <div className="lr-label">Voor wie?</div>
      <input value={voor} onChange={(e) => setVoor(e.target.value)} placeholder="Naam van de medewerker of het toestel" style={{ width: '100%' }} />
      <div className="lr-label">Dit regelt de app</div>
      {!d && <div className="hint"><Loading /> Kijken wat de klant heeft (licenties, pakket, telefonie)...</div>}
      {d?.error && <Msg kind="err">{d.error}</Msg>}
      {d && !d.error && <>
        {(d.messages || []).map((m, i) => <div key={i} className="hint" style={{ margin: '0 0 4px' }}>{m}</div>)}
        <div className="lr-lijst">
          {items.map((x) => (
            <label key={x.key} className={`lr-regel${aan[x.key] ? '' : ' uit'}`}>
              <input type="checkbox" checked={!!aan[x.key]} onChange={(e) => setAan({ ...aan, [x.key]: e.target.checked })} />
              <span className="lr-tekst"><b>{x.title}</b><small>{x.why}</small>
                {x.choose && aan[x.key] && <span className="lr-keuze" onClick={(e) => e.preventDefault()}><LicentieKeuze value={keuze} onChange={setKeuze} /></span>}</span>
              <Chip st={x.state} />
            </label>))}
          {extra.map((x, i) => (
            <div key={i} className="lr-regel">
              <span className="lr-tekst"><b>{x.title}</b><small>{x.why}</small></span>
              <Chip st={x.state} />
              <button type="button" className="btn s" title="Weghalen" onClick={() => setExtra(extra.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
            </div>))}
          {!items.length && !extra.length && sit !== 'extra' && <div className="hint">Er is voor deze situatie niets voor te stellen bij deze klant. Kies hieronder zelf wat er nodig is, of vraag een collega.</div>}
        </div>
        {(sit === 'extra' || !items.length) && <ExtraToevoegen t={t} licenties={d.licenses || []} voeg={(x) => setExtra([...extra, x])} setConcept={setConcept} />}
        {concept && <div className="hint" style={{ margin: '4px 0 0' }}>Regelen neemt ook mee wat je hierboven hebt ingevuld: <b>{concept.title}</b>.</div>}
        {sit && <div className="lr-na">Daarna: {NA[sit]}</div>}
        <textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Opmerking voor de directie of in de notitie (optioneel)" rows={2} style={{ width: '100%', marginTop: 8 }} />
      </>}
      <div className="foot">
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn" onClick={async () => { close(null); const m = await import('./Collega.jsx'); m.collegaInschakelen(t); }} title="Het voorstel gaat naar een ervaren collega; jij hoeft niets te kiezen">
          <HelpCircle size={15} /> Ik twijfel, vraag een collega</button>
        <button className="btn p" disabled={!d || d.error || !gekozen.length || onvolledig || bezig} onClick={regelen}><Wand2 size={15} /> Regelen</button>
      </div>
    </>);
}

function Chip({ st }) {
  const c = CHIP[st] || CHIP.contract;
  return <span className={`lr-chip ${c[1]}`}>{c[0]}</span>;
}

const licNaam = (x) => `${x.product}${x.short ? ` (${x.short})` : ''}`;
const licSleutel = (x, i) => String(x.key || `${x.product}|${x.short || ''}|${i}`);
const DIENST = (x) => (x && x.serviceId ? { serviceId: x.serviceId, productId: x.productId, term: x.term, termLabel: x.termLabel || x.short } : {});

// Situatie 'Iemand heeft iets extra nodig': licentie (Pax8), upgrade van een bestaande licentie, telefonie (IPOne) of abonnement, met een aantal.
function ExtraToevoegen({ t, licenties, voeg, setConcept }) {
  const [soort, setSoort] = useState('licentie');
  const [lic, setLic] = useState({});
  const [van, setVan] = useState('');                // upgrade: sleutel van de licentie die de klant nu heeft
  const [qty, setQty] = useState(1);
  const [tel, setTel] = useState(null);
  const [abo, setAbo] = useState(null);
  const [keus, setKeus] = useState('');
  useEffect(() => {
    if (soort === 'telefonie' && !tel) api('tel.keuze', { companyId: t.companyId, company: t.company || '' }, { quiet: true }).then(setTel).catch(() => setTel({ products: [] }));
    if (soort === 'abonnement' && !abo) api('abo.lijst', {}, { quiet: true }).then(setAbo).catch(() => setAbo({ items: [] }));
  }, [soort]); // eslint-disable-line react-hooks/exhaustive-deps
  const n = parseInt(qty, 10) || 0;
  const vrij = soort === 'licentie' && lic.product ? licenties.find((x) => (x.free || 0) > 0 && kern(x.product) && (kern(x.product) === kern(lic.product) || kern(lic.product).includes(kern(x.product)) || kern(x.product).includes(kern(lic.product)))) : null;
  const bron = soort === 'upgrade' ? licenties.find((x, i) => licSleutel(x, i) === van) : null;
  const zelfde = bron && lic.product && kern(bron.product) === kern(lic.product) && (!lic.term || !bron.term || lic.term === bron.term);
  // het onderdeel zoals het nu is ingevuld (null = nog niet compleet)
  const maak = () => {
    if (soort === 'licentie') {
      if (!(lic.product || '').trim() || n === 0) return null;
      if (vrij && n > 0 && n <= vrij.free) return { title: `${lic.product} (${n}x)`, state: 'vrij', why: `Er ${vrij.free === 1 ? 'is' : 'zijn'} er nog ${vrij.free} vrij in Microsoft 365: niets bestellen, alleen toewijzen.`, action: null };
      return { title: `${lic.product}${lic.termLabel ? ` (${lic.termLabel})` : ''}: ${n > 0 ? `${n} erbij` : `${-n} eraf`}`, state: n > 0 ? 'bestellen' : 'eraf',
        why: n > 0 ? 'De directie bestelt dit in Pax8; het ticket wacht zolang.' : 'De directie zegt dit op in Pax8.',
        action: { kind: 'aanvraag', product: lic.product, qty: n, ...DIENST(lic) } };
    }
    if (soort === 'upgrade') {
      if (!bron || !(lic.product || '').trim() || n <= 0 || zelfde) return null;
      return { title: `Upgrade: ${n}x ${licNaam(bron)} naar ${lic.product}${lic.termLabel ? ` (${lic.termLabel})` : ''}`, state: 'bestellen',
        why: 'De directie zet dit in Pax8 om (upgrade): de oude licentie gaat eraf, de nieuwe erbij, en het contract gaat mee. Het ticket wacht zolang.',
        action: { kind: 'upgrade', qty: n, product: lic.product, ...DIENST(lic),
          from: { product: bron.product, ...DIENST(bron), subscription: Object.fromEntries(['key', 'source', 'product', 'productId', 'term', 'short', 'qty', 'used', 'free', 'end', 'serviceId', 'until'].map((k) => [k, bron[k]])) } } };
    }
    if (soort === 'telefonie') {
      const p = (tel?.products || []).find((x) => x.key === keus);
      if (!p || n === 0) return null;
      return { title: `${p.name}: ${n > 0 ? `${n} erbij` : `${-n} eraf`}`, state: n > 0 ? 'bestellen' : 'eraf', why: n > 0 ? 'De directie bestelt dit bij IPOne.' : 'De directie zegt dit op bij IPOne.', action: { kind: 'telefonie', iponeKey: p.key, qty: n } };
    }
    const a = (abo?.items || []).find((x) => x.key === keus);
    if (!a || n === 0) return null;
    return { title: `${a.name}: ${n > 0 ? `${n} erbij` : `${-n} eraf`}`, state: n > 0 ? 'contract' : 'eraf', why: 'Gaat direct op het standaardcontract van de klant.', action: { kind: 'abo', type: 'abonnement', key: a.key, qty: n } };
  };
  const nu = maak();
  const nuSleutel = nu ? JSON.stringify(nu) : '';
  useEffect(() => { if (setConcept) setConcept(nu); }, [nuSleutel]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { if (setConcept) setConcept(null); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const toevoegen = () => {
    if (!nu) return;
    voeg(nu);
    if (soort === 'licentie' || soort === 'upgrade') { setLic({}); setVan(''); }
    setKeus(''); setQty(1);
  };
  const klaar = !!nu;
  const kiesSoort = (k) => { if (k !== soort) { setLic({}); setVan(''); } setSoort(k); setKeus(''); if (k === 'upgrade' && n < 1) setQty(1); };
  return (
    <div className="lr-extra">
      <div className="lr-label" style={{ marginTop: 0 }}>Wat is er nodig?</div>
      <div className="btns" style={{ margin: '0 0 6px' }}>
        <button type="button" className={`btn s${soort === 'licentie' ? ' p' : ''}`} onClick={() => kiesSoort('licentie')}><KeyRound size={14} /> Licentie (bijv. Visio, Copilot, groter postvak)</button>
        <button type="button" className={`btn s${soort === 'upgrade' ? ' p' : ''}`} onClick={() => kiesSoort('upgrade')}><CircleArrowUp size={14} /> Bestaande licentie upgraden</button>
        <button type="button" className={`btn s${soort === 'telefonie' ? ' p' : ''}`} onClick={() => kiesSoort('telefonie')}><Phone size={14} /> Telefonie of mobiel</button>
        <button type="button" className={`btn s${soort === 'abonnement' ? ' p' : ''}`} onClick={() => kiesSoort('abonnement')}><Smartphone size={14} /> Abonnement (bijv. beveiligd mailen)</button>
      </div>
      {soort === 'licentie' && <LicentieKeuze value={lic} onChange={setLic} />}
      {soort === 'upgrade' && (!licenties.length
        ? <div className="hint" style={{ margin: 0 }}>Van deze klant zijn geen lopende licenties te lezen. Kies 'Licentie' en zet de oude op min en de nieuwe op plus, of vraag een collega.</div>
        : <div className="lr-upgrade">
          <label className="lr-sub">Van (wat de klant nu heeft)</label>
          <select value={van} onChange={(e) => setVan(e.target.value)} style={{ width: '100%' }}>
            <option value="">Kies de huidige licentie...</option>
            {licenties.map((x, i) => <option key={licSleutel(x, i)} value={licSleutel(x, i)}>{licNaam(x)} · {x.qty ?? '?'} stuks{x.used != null ? `, ${x.used} in gebruik` : ''}</option>)}
          </select>
          <label className="lr-sub">Naar (de nieuwe licentie)</label>
          <LicentieKeuze value={lic} onChange={setLic} />
          {zelfde && <div className="hint" style={{ margin: '4px 0 0' }}>Dit is dezelfde licentie. Kies een andere licentie of een andere looptijd.</div>}
          {bron && n > (bron.qty || 0) && bron.qty != null && <div className="hint" style={{ margin: '4px 0 0' }}>De klant heeft er nu {bron.qty}; je upgradet er {n}. Klopt dat?</div>}
          {bron?.until && <div className="hint" style={{ margin: '4px 0 0' }}>Huidige licentie: {bron.until} Upgraden naar een hogere licentie kan bij Microsoft wel binnen de looptijd.</div>}
        </div>)}
      {soort === 'telefonie' && (!tel ? <Loading /> : <select value={keus} onChange={(e) => setKeus(e.target.value)} style={{ width: '100%' }}>
        <option value="">Kies het telefonieproduct...</option>
        {(tel.products || []).filter((x) => !x.old).map((x) => <option key={x.key} value={x.key}>{x.group ? `${x.group}: ` : ''}{x.name}{x.atCustomer ? ` (klant heeft er ${x.atCustomer})` : ''}</option>)}
      </select>)}
      {soort === 'abonnement' && (!abo ? <Loading /> : <select value={keus} onChange={(e) => setKeus(e.target.value)} style={{ width: '100%' }}>
        <option value="">Kies het abonnement...</option>
        {(abo.items || []).map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
      </select>)}
      {vrij && n > 0 && <div className="hint" style={{ margin: '4px 0 0' }}>Er {vrij.free === 1 ? 'is' : 'zijn'} er nog {vrij.free} vrij bij de klant: er hoeft niets besteld te worden.</div>}
      <div className="btns" style={{ margin: '8px 0 0', alignItems: 'center' }}>
        <Btn s icon={Minus} onClick={() => setQty(soort === 'upgrade' ? Math.max(1, n - 1) : (n - 1 === 0 ? -1 : n - 1))} title={soort === 'upgrade' ? 'Minder' : 'Eraf'} />
        <input type="number" value={qty} onChange={(e) => setQty(e.target.value)} style={{ width: 70, textAlign: 'center' }} />
        <Btn s icon={Plus} onClick={() => setQty(n + 1 === 0 ? 1 : n + 1)} title="Erbij" />
        <Btn s v="p" icon={Plus} disabled={!klaar} onClick={toevoegen}>Toevoegen</Btn>
      </div>
    </div>);
}
