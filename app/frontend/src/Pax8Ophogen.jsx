// Lopende Pax8-abonnementen ophogen (van 2 naar 3), zonder een tweede abonnement te bestellen. Overal te gebruiken:
// ophogen({pax8Id | companyId, company, subId?, aantal?, ticketId?, ticketNumber?, requestId?}). Minderen en opzeggen: Pax8Opzeggen.jsx.
import { useState } from 'react';
import { CheckCircle2, KeyRound, Minus, Plus, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';
import { KoppelRegel } from './ActiefTicket.jsx';

const eur = (n) => new Intl.NumberFormat('nl-NL', { style: 'currency', currency: 'EUR' }).format(n || 0);
const nl = (d) => (d ? String(d).slice(0, 10).split('-').reverse().join('-') : '');
const kort = (t) => String(t || '').replace(/\s*\[New Commerce Experience\]\s*/i, '');
const jaar = (s) => /^\d* ?jaar/.test(s.termLabel || '');
// alleen wat echt doorloopt: een opgezegd abonnement ophogen heeft geen zin
export const loopt = (s) => s.status === 'Active' && !s.endingOn && s.qty > 0;

export async function lopendeAbonnementen(pax8Id, quiet) {
  const r = await api('px.inkoop.abonnementen', { companyId: pax8Id }, quiet ? { quiet: true } : { msg: 'Licenties ophalen bij Pax8...' });
  return (r?.subscriptions || []).filter(loopt);
}

export async function ophogen(o) {
  try {
    let { pax8Id, company } = o;
    if (!pax8Id) {
      const st = await api('px.inkoop.start', {}, { msg: 'Pax8-klant zoeken...' });
      const k = (st.companies || []).find((x) => x.autotaskId != null && String(x.autotaskId) === String(o.companyId));
      if (!k) { toast(`${company || 'Deze klant'} is in Pax8 niet gekoppeld aan het Autotask-bedrijf. Koppel hem in Pax8 > Bestellen (Niet gekoppeld).`, 'o'); return null; }
      pax8Id = k.id; company = k.name;
    }
    let subs = await lopendeAbonnementen(pax8Id);
    if (o.requestId && o.subId) subs = subs.filter((s) => String(s.id) === String(o.subId));   // een aanvraag gaat over precies dit abonnement
    if (!subs.length) { toast(`${company || 'Deze klant'} heeft in Pax8 geen lopend abonnement om op te hogen. Bestel de licentie dan nieuw.`, 'o'); return null; }
    return await openModal((close) => <Venster o={o} company={company} subs={subs} close={close} />, { wide: true });
  } catch (e) { toast(e.message || String(e), 'e'); return null; }
}

function Venster({ o, company, subs, close }) {
  const [bij, setBij] = useState(() => (o.subId ? { [o.subId]: Math.max(1, Number(o.aantal) || 1) } : {}));
  const [uit, setUit] = useState(null);
  const [bezig, setBezig] = useState(false);
  const zet = (id, n) => setBij({ ...bij, [id]: Math.max(0, Math.min(500, n || 0)) });
  const gekozen = subs.filter((s) => bij[s.id] > 0);
  const stuk = (s) => (s.monthCost != null && s.qty ? s.monthCost / s.qty : 0);
  const erbij = gekozen.reduce((a, s) => a + stuk(s) * bij[s.id], 0);
  const doe = async () => {
    setBezig(true);
    const l = [];
    for (const s of gekozen) {
      const r = await act('px.inkoop.wijzig', { id: s.id, delta: bij[s.id], ticketId: o.ticketId || null, ticketNumber: o.ticketNumber || '', requestId: o.requestId || '', requestMore: s !== gekozen[gekozen.length - 1] }, { msg: `${kort(s.product)} ophogen in Pax8...` });
      l.push({ id: s.id, ok: !!r, text: r ? r.what : `${kort(s.product)}: niet opgehoogd. De melding van Pax8 staat rechtsonder.` });
    }
    setBezig(false); setUit(l);
  };
  if (uit) return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />{uit.every((x) => x.ok) ? 'Opgehoogd in Pax8' : 'Niet alles is gelukt'}</h3>
      <div className="oz-uitkomst">{uit.map((x) => <div key={x.id} className={x.ok ? 'ok' : 'fout'}>{x.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}<span>{x.text}</span></div>)}</div>
      {o.requestId && uit.some((x) => x.ok) && <div className="hint">Rond de aanvraag nog af in Servicedesk &gt; Licenties: dan gaat het ticket verder.</div>}
      <div className="foot"><button className="btn p" onClick={() => close(uit.some((x) => x.ok) || null)}>Klaar</button></div>
    </>);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />Lopende licenties ophogen: {company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>De licenties komen erbij op het abonnement dat al loopt. Er komt dus geen tweede abonnement.</div>
      <KoppelRegel wat="Het ophogen" ticket={o.ticketId} />
      <div className="po-lijst">{subs.map((s) => {
        const n = bij[s.id] || 0;
        return (
          <div key={s.id} className={n ? 'on' : ''}>
            <span className="po-naam"><b>{kort(s.product)}</b><small>{s.termLabel}{s.commitmentEnd ? ` · termijn tot ${nl(s.commitmentEnd)}` : ''}{stuk(s) ? ` · ${eur(stuk(s))} inkoop p/m per stuk` : ''}</small></span>
            <span className="po-stand">nu <b>{s.qty}</b>{n > 0 && <> · wordt <b>{s.qty + n}</b></>}</span>
            <span className="po-knop"><button type="button" className="btn s" aria-label="Een minder erbij" disabled={!n} onClick={() => zet(s.id, n - 1)}><Minus size={13} /></button>
              <input type="number" min={0} max={500} value={n} aria-label={`Aantal erbij voor ${kort(s.product)}`} onChange={(e) => zet(s.id, parseInt(e.target.value, 10))} />
              <button type="button" className="btn s" aria-label="Een erbij" onClick={() => zet(s.id, n + 1)}><Plus size={13} /></button></span>
          </div>);
      })}</div>
      {gekozen.some(jaar) && <Msg kind="warn">Een extra jaarlicentie loopt mee tot het einde van de termijn. Minderen kan daarna alleen rond de verlenging, behalve in de eerste 7 dagen.</Msg>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <Btn v="p" icon={Plus} disabled={!gekozen.length || bezig} onClick={doe}>{gekozen.length ? `${gekozen.reduce((a, s) => a + bij[s.id], 0)} erbij in Pax8${erbij ? ` (${eur(erbij)} p/m)` : ''}` : 'Kies hoeveel erbij'}</Btn></div>
    </>);
}
