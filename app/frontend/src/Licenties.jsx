// Licentieaanvragen (Pax8-abonnementen): aanvragen vanuit een ticket (+N of -N), de directie pakt op, bestelt in Pax8 en rondt af
// door de dienst of het pakket op het standaard-servicedeskcontract van de klant te plussen of te minnen.
import { useEffect, useState } from 'react';
import { CheckCircle2, Hand, KeyRound, Minus, Plus, RefreshCw, Ticket, Trash2 } from 'lucide-react';
import { doorgeven, openTicket } from './store.jsx';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading } from './ui.jsx';

const wat = (x) => `${x.qty > 0 ? '+' : ''}${x.qty} ${x.product}`;

// Vanuit een ticket of afvinklijst: {id, number, companyId, company}; teken +1 (nieuw) of -1 (uit dienst)
export async function licentieAanvragen(t, teken = 1) {
  const r = await openModal((close) => <Aanvraag t={t} teken={teken} close={close} />);
  if (!r) return false;
  const x = await act('lic.aanvragen', r, { msg: 'Licentie aanvragen...' });
  if (!x) return false;
  toast(x.waitError ? `Aangevraagd. ${x.waitError}` : r.qty > 0 ? 'Licentie aangevraagd; het ticket wacht op de bestelling (wachten op collega).'
    : 'Aanvraag om licenties af te zeggen is doorgegeven aan de directie.', x.waitError ? 'e' : 'g');
  return true;
}

function Aanvraag({ t, teken, close }) {
  const [v, setV] = useState({ product: '', qty: teken < 0 ? -1 : 1, note: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const n = parseInt(v.qty, 10) || 0;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />{teken < 0 ? 'Licentie(s) afzeggen aanvragen' : 'Licentie aanvragen'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number ? `Ticket ${t.number} · ` : ''}{t.company}. De directie bestelt het in Pax8 en past het contract aan.</div>
      <label className="f">Welke licentie?</label>
      <input value={v.product} onChange={z('product')} autoFocus placeholder="Bijv. Microsoft 365 Business Premium" style={{ width: '100%' }} />
      <label className="f">Aantal</label>
      <div className="btns" style={{ margin: 0, alignItems: 'center' }}>
        <Btn s icon={Minus} onClick={() => setV({ ...v, qty: n - 1 === 0 ? -1 : n - 1 })} />
        <input type="number" value={v.qty} onChange={z('qty')} style={{ width: 90, textAlign: 'center' }} />
        <Btn s icon={Plus} onClick={() => setV({ ...v, qty: n + 1 === 0 ? 1 : n + 1 })} />
        <span className="hint" style={{ margin: 0 }}>{n > 0 ? `${n} erbij` : n < 0 ? `${-n} eraf (bijv. uit dienst)` : ''}</span>
      </div>
      <label className="f">Opmerking (optioneel)</label>
      <input value={v.note} onChange={z('note')} placeholder="Bijv. voor nieuwe medewerker Jan, per maandag" style={{ width: '100%' }} />
      {n > 0 && t.id && <div className="hint">Het ticket gaat op <b>Wachten op collega</b> tot de licentie besteld is; dan gaat het vanzelf weer verder.</div>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!v.product.trim() || !n} onClick={() => close({ product: v.product.trim(), qty: n, note: v.note.trim(), ticketId: t.id || null,
          ticketNumber: t.number || '', companyId: t.companyId, companyName: t.company || '' })}>Aanvragen</button></div>
    </>);
}

function Afronden({ x, close }) {
  const [o, setO] = useState(null);
  const [cid, setCid] = useState(null);
  const [soort, setSoort] = useState('service');
  const [item, setItem] = useState('');
  const [nieuw, setNieuw] = useState({ name: x.product, price: '', cost: '' });
  const [qty, setQty] = useState(x.qty);
  const [note, setNote] = useState('');
  const laad = (c) => api('lic.opties', { companyId: x.companyId, contractId: c || null, requestId: x.id, product: x.product }, { quiet: true }).then((r) => {
    setO(r); setCid(r.contractId);
    if (r.suggest) { setSoort(r.suggest.kind); setItem(String(r.suggest.itemId)); }   // voorstel: de dienst die bij de licentie past
  }).catch((e) => setO({ error: e.message }));
  useEffect(() => { laad(null); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!o) return <Loading text="Contract en diensten ophalen uit Autotask..." />;
  if (o.error) return <><Msg kind="warn">{o.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const opC = soort === 'bundle' ? o.onContract.bundles : o.onContract.services;
  const alle = soort === 'bundle' ? o.bundles : o.services;
  const opIds = new Set(opC.map((s) => s.id));
  const kan = soort === 'none' || (cid && (item === 'nieuw' ? nieuw.name.trim() && nieuw.price !== '' : item));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Licentie besteld: afronden</h3>
      <div className="hint" style={{ marginTop: 0 }}>{wat(x)} voor <b>{x.company}</b>{x.ticketNumber ? ` · ticket ${x.ticketNumber}` : ''} · aangevraagd door {x.by}</div>
      <label className="f">Contract</label>
      {o.contracts.length ? <select value={cid || ''} onChange={(e) => { setItem(''); setO(null); laad(+e.target.value); }}>
        {o.contracts.map((c) => <option key={c.id} value={c.id}>{c.name}{c.default ? ' (standaard servicedeskcontract)' : ''}</option>)}</select>
        : <Msg kind="warn">Deze klant heeft geen actief contract in Autotask.</Msg>}
      <label className="f">Wat {x.qty > 0 ? 'plussen' : 'minnen'} op het contract?</label>
      <div className="btns" style={{ margin: 0 }}>
        <Btn s v={soort === 'service' ? 'p' : ''} onClick={() => { setSoort('service'); setItem(''); }}>Dienst (service)</Btn>
        <Btn s v={soort === 'bundle' ? 'p' : ''} onClick={() => { setSoort('bundle'); setItem(''); }}>Pakket (service bundle)</Btn>
        <Btn s v={soort === 'none' ? 'p' : ''} onClick={() => setSoort('none')}>Geen contractwijziging</Btn>
      </div>
      {soort !== 'none' && <>
        <select value={item} onChange={(e) => setItem(e.target.value)} style={{ marginTop: 8 }}>
          <option value="" disabled>Kies {soort === 'bundle' ? 'het pakket' : 'de dienst'}</option>
          {opC.length > 0 && <optgroup label="Staat al op dit contract">{opC.map((s) => <option key={s.id} value={s.id}>{s.name}{s.units != null ? ` · nu ${s.units}` : ''}{s.price != null ? ` · € ${Number(s.price).toFixed(2)}` : ''}</option>)}</optgroup>}
          <optgroup label={soort === 'bundle' ? 'Pakketten van Justdata' : (opC.length ? 'Andere' : 'Alle')}>{alle.filter((s) => !opIds.has(s.id)).map((s) => <option key={s.id} value={s.id}>{s.name}{s.pax8 ? ` · Pax8 ${s.pax8.termLabel}` : ''}{s.price != null ? ` (€ ${s.price})` : ''}</option>)}</optgroup>
          {soort === 'service' && x.qty > 0 && <option value="nieuw">+ Nieuwe dienst aanmaken</option>}
        </select>
        {soort === 'bundle' && o.bundleError && <div className="hint" style={{ margin: '4px 0 0', color: 'var(--rd)' }}>Pakket nog niet aangemaakt in Autotask: {o.bundleError}</div>}
        {(() => { const g = opC.find((s) => String(s.id) === String(item)); return g ? <div className="hint" style={{ margin: '4px 0 0' }}>Op dit contract: nu {g.units ?? '?'} stuks{g.price != null ? ` à € ${Number(g.price).toFixed(2)}` : ''}; wordt {g.units != null ? g.units + (parseInt(qty, 10) || 0) : '?'}.{g.contains?.length ? ` Pakket bevat: ${g.contains.join(', ')}.` : ''}</div>
          : item && item !== 'nieuw' ? <div className="hint" style={{ margin: '4px 0 0' }}>Staat nog niet op dit contract: wordt toegevoegd met {parseInt(qty, 10) || 0} stuks.</div> : null; })()}
        {soort === 'service' && (() => { const g = [...opC, ...alle].find((s) => String(s.id) === String(item)); const p = g && g.pax8; return p ? (
          <div className="card" style={{ padding: '6px 10px', marginTop: 6, background: 'var(--bg)' }}>
            <b>Pax8:</b> {p.productName} · {p.termLabel} · inkoop € {p.buy != null ? Number(p.buy).toFixed(2) : '-'} · verkoop € {p.sell != null ? Number(p.sell).toFixed(2) : '-'} p/m
            {p.pax8Qty != null && <> · bij deze klant in Pax8: <b>{p.pax8Qty}</b></>}
            {[...opC, ...alle].some((s) => s.pax8 && s.pax8.productName === p.productName && s.pax8.term !== p.term) && <div className="hint" style={{ margin: 0 }}>Andere termijn? Kies in de lijst dezelfde licentie met {p.term === 'month' ? 'jaarcommitment' : 'maandelijks opzegbaar'}.</div>}
          </div>) : null; })()}
        {o.suggest && String(o.suggest.itemId) === String(item) && <div className="hint" style={{ margin: '2px 0 0' }}>Voorgesteld omdat de naam past bij {x.product}. Licenties zijn losse services naast het pakket.</div>}
        {item === 'nieuw' && <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 220 }}><label className="f">Naam</label><input value={nieuw.name} onChange={(e) => setNieuw({ ...nieuw, name: e.target.value })} style={{ width: '100%' }} /></div>
          <div><label className="f">Verkoopprijs p/m</label><input type="number" step="0.01" value={nieuw.price} onChange={(e) => setNieuw({ ...nieuw, price: e.target.value })} style={{ width: 130 }} /></div>
          <div><label className="f">Inkoopprijs p/m</label><input type="number" step="0.01" value={nieuw.cost} onChange={(e) => setNieuw({ ...nieuw, cost: e.target.value })} style={{ width: 130 }} /></div>
        </div>}
        <label className="f">Aantal (+ erbij, - eraf)</label>
        <input type="number" value={qty} onChange={(e) => setQty(e.target.value)} style={{ width: 90 }} />
      </>}
      <label className="f">Notitie op het ticket (optioneel)</label>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. besteld met jaarcontract" style={{ width: '100%' }} />
      <div className="hint">Afronden: notitie op het ticket op jouw naam, het ticket gaat verder (niet meer wachten op collega) en {x.by} krijgt een melding.</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!kan || !(parseInt(qty, 10) || 0)} onClick={() => close({ id: x.id, contractId: cid, kind: soort, qty: parseInt(qty, 10),
          ...(item === 'nieuw' ? { newService: { name: nieuw.name.trim(), price: Number(nieuw.price || 0), cost: Number(nieuw.cost || 0) } } : { itemId: item ? +item : null }),
          note: note.trim() })}>Afronden</button></div>
    </>);
}

function Rij({ x, d, laad, focus }) {
  const status = x.status === 'open' ? <Chip k="r">Te bestellen</Chip> : x.status === 'opgepakt' ? <Chip k="o">Opgepakt door {x.pickedBy}</Chip>
    : <Chip k="g">{x.qty > 0 ? 'Besteld' : 'Afgezegd'} door {x.doneBy}</Chip>;
  const oppakken = async () => { if (await act('lic.oppakken', { id: x.id }, { msg: 'Oppakken...' })) { toast('Opgepakt; er staat een notitie op het ticket.', 'g'); laad(); } };
  const afronden = async () => {
    const r = await openModal((close) => <Afronden x={x} close={close} />, { wide: true });
    if (!r) return;
    const y = await act('lic.afronden', r, { msg: 'Contract aanpassen en afronden...' });
    if (y) { toast(`Afgerond.${y.resumed ? ` Ticket hervat (${y.resumed}).` : ''}`, 'g'); laad(); }
  };
  const weg = async () => { if (await ask(`Aanvraag ${wat(x)} intrekken?`, 'Intrekken') && await act('lic.weg', { id: x.id }, { msg: 'Intrekken...' })) laad(); };
  return (
    <div className="li" id={`lic-${x.id}`} style={{ cursor: 'default', alignItems: 'flex-start', ...(focus ? { outline: '2px solid var(--cy)', background: '#eef7fc' } : {}) }}>
      <span className="m"><b>{wat(x)}</b> · {x.company}{x.newUser ? ` · nieuwe medewerker ${x.newUser.given} ${x.newUser.sur}` : ''}
        <div className="hint" style={{ margin: '3px 0 0' }}>{x.ticketNumber ? `Ticket ${x.ticketNumber} · ` : ''}aangevraagd door {x.by} op {x.at}{x.note ? ` · ${x.note}` : ''}</div>
        {x.result && <div className="hint" style={{ margin: '3px 0 0' }}>{x.result}</div>}</span>
      <span className="btns" style={{ margin: 0, alignItems: 'center' }}>{status}
        {x.ticketId && <Btn s icon={Ticket} onClick={() => openTicket(x.ticketId)}>Ticket openen</Btn>}
        {d.canOrder && x.status === 'open' && <Btn s v="p" icon={Hand} onClick={oppakken}>Oppakken</Btn>}
        {d.canOrder && x.status !== 'afgerond' && <Btn s v={x.status === 'opgepakt' ? 'p' : ''} icon={CheckCircle2} onClick={afronden}>Licentie besteld</Btn>}
        {x.status !== 'afgerond' && (x.byMail === d.me || d.canOrder) && <Btn s icon={Trash2} onClick={weg} title="Intrekken" />}
      </span>
    </div>);
}

export default function Licenties() {
  const [d, setD] = useState(null);
  const [focus] = useState(() => { const f = doorgeven.licentie; delete doorgeven.licentie; return f || null; });   // vanuit een melding
  useEffect(() => { if (d && focus) setTimeout(() => document.getElementById(`lic-${focus}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 50); }, [d, focus]);
  const laad = (fresh) => api('lic.lijst', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(true); const t = setInterval(() => laad(false), 60000); return () => clearInterval(t); }, []);
  if (!d) return <Loading text="Licentieaanvragen ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const open = d.requests.filter((x) => x.status !== 'afgerond');
  const klaar = d.requests.filter((x) => x.status === 'afgerond');
  return (
    <>
      <div className="headrow" style={{ marginBottom: 8 }}>
        <div className="hint" style={{ margin: 0 }}>{d.canOrder ? 'Aanvragen van collega\'s: pak er een op (iedereen ziet dan dat jij hem doet), bestel in Pax8 en rond af (het contract wordt aangepast). Je tijd komt als tijdregel in het ticket; het ticket blijft op naam van de behandelaar.'
          : 'Alle open licentieaanvragen en wie ze oppakt, plus je eigen afgeronde. Aanvragen doe je in een ticket.'}</div>
        <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
      </div>
      <Card title={`Open (${open.length})`} icon={KeyRound}>
        {open.length ? <div className="list">{open.map((x) => <Rij key={x.id} x={x} d={d} focus={focus === x.id} laad={() => laad(true)} />)}</div> : <div className="hint" style={{ margin: 0 }}>Geen open aanvragen.</div>}
      </Card>
      {klaar.length > 0 && <><div style={{ height: 14 }} /><Card title="Afgerond (laatste 30 dagen)" icon={CheckCircle2}>
        <div className="list">{klaar.map((x) => <Rij key={x.id} x={x} d={d} focus={focus === x.id} laad={() => laad(true)} />)}</div></Card></>}
    </>);
}
