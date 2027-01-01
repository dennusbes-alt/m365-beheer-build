// Contracten vanuit Sales (snelle invoer): vaste prijs-ticket (product + vaste prijs installatie), vaste prijs bij een project
// (bijv. migratie) en Full Service (Recurring Service-contract waar alles onder valt behalve after hours / emergency).
import { useEffect, useRef, useState } from 'react';
import { FileSignature, PackagePlus, Plus, Receipt, Search, ShieldCheck, Ticket, Trash2, CheckIcon } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, Kies } from './ui.jsx';
import { eur } from './Voorraad.jsx';
import { GebruikerKiezen } from './Contact.jsx';

const naam = (p) => `${p.brand ? `${p.brand} ` : ''}${p.name}`;

function KlantZoeken({ waarde, onKies }) {
  const [zoek, setZoek] = useState('');
  const [bedr, setBedr] = useState([]);
  const t = useRef(null);
  useEffect(() => {
    clearTimeout(t.current);
    if (zoek.trim().length < 2) { setBedr([]); return undefined; }
    t.current = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => setBedr(r.companies)).catch(() => {}), 300);
    return () => clearTimeout(t.current);
  }, [zoek]);
  if (waarde) return <div className="btns" style={{ alignItems: 'center' }}><b>{waarde.name}</b><button className="linkknop" onClick={() => onKies(null)}>andere klant</button></div>;
  return (
    <>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Zoek klant in Autotask..." /></div>
      <div style={{ display: 'grid', gap: 4, marginTop: 6 }}>{bedr.map((b) => <button key={b.id} type="button" className="ts-proj" onClick={() => onKies(b)}><b>{b.name}</b></button>)}</div>
    </>);
}

// ================================================================ vaste prijs-ticket (bijv. Nieuwe computer = product + 2 uur installatie)
export async function vastePrijsTicket(vooraf) {
  // vooraf = {id, name, contactId?}: klant al gekozen (bijv. in het verkooptraject), nooit opnieuw vragen
  const r = await openModal((close) => <VastePrijs close={close} vooraf={vooraf} />, { wide: true });
  if (!r) return null;
  const x = await act('sa.vasteprijs', r, { msg: vooraf?.ticket ? 'Vaste prijs-contract maken en aan het ticket koppelen...' : 'Contract, ticket en producten aanmaken in Autotask...' });
  if (x) {
    toast(`Ticket ${x.ticket.number} ${vooraf?.ticket ? 'staat nu op een vaste prijs-contract' : `aangemaakt${x.contract ? ' met vaste prijs-contract' : ''}`}.${x.ordered?.length ? ` Op de bestellijst: ${x.ordered.join(', ')}.` : ''}${x.onTheWay?.length ? ` Onderweg: ${x.onTheWay.join(', ')}.` : ''}${x.linked?.length ? ` Gekoppeld: ${x.linked.join(', ')}.` : ''}${x.services?.length ? ` Op het contract: ${x.services.join('; ')}.` : ''}${x.errors?.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`,
      x.errors?.length ? 'e' : 'g');
    if (x.contract?.milestoneError) toast(`De vaste prijs (mijlpaal) kon niet aan het contract worden toegevoegd: ${x.contract.milestoneError}`, 'e');
  }
  return x;
}

function VastePrijs({ close, vooraf }) {
  const [klant, setKlant] = useState(vooraf?.id != null ? { id: vooraf.id, name: vooraf.name } : null);
  const [contacten, setContacten] = useState([]);
  const [opt, setOpt] = useState(null);
  const [prods, setProds] = useState(null);
  const [orders, setOrders] = useState([]);
  const [nieuw, setNieuw] = useState(null);   // formulier nieuw product
  const [v, setV] = useState({ contactId: vooraf?.contactId ? String(vooraf.contactId) : '', title: vooraf?.ticket?.title || '', description: '', hours: 2, amount: null, level: 'l2', assign: 'queue' });
  const [regels, setRegels] = useState([]);   // [{p?, nieuw?, order?, qty, status: voorraad|bestellen|besteld}]
  const [q, setQ] = useState('');
  // v2.124.5: licenties/diensten (maandelijks op het contract van de klant), bijv. 2x tabletbeheer
  const [lo, setLo] = useState(null);          // sa.vp.opties: contracten, diensten, pakketten
  const [diensten, setDiensten] = useState([]);   // [{kind, id, name, price, qty}]
  const [dq, setDq] = useState('');
  const [sCon, setSCon] = useState('');
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  useEffect(() => {
    setLo(null); setDiensten([]); setSCon('');
    if (klant) api('sa.vp.opties', { companyId: klant.id }, { quiet: true }).then((r) => { setLo(r); const d = (r.contracts || []).find((c) => c.default && c.kind !== 'other') || (r.contracts || []).find((c) => c.kind !== 'other'); setSCon(d ? String(d.id) : 'nieuw-tm'); })
      .catch((e) => setLo({ error: e.message, contracts: [], services: [], bundles: [] }));
  }, [klant]);
  useEffect(() => {
    api('vr.overzicht', {}, { quiet: true }).then((r) => { setProds(r.products); setOrders((r.orders || []).filter((o) => o.status === 'open' || o.status === 'besteld')); }).catch(() => setProds([]));
    api('sa.contract.opties', {}, { quiet: true }).then(setOpt).catch(() => setOpt({}));
  }, []);
  useEffect(() => { if (klant) api('at.contacten', { companyId: klant.id }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([])); }, [klant]);
  // Standaard vaste prijs = uren x tarief (als het tarief bekend is), daarna vrij aan te passen
  // v2.124.4: tarief Level 1 of Level 2 kiezen; het bedrag volgt het voorstel tot je het zelf aanpast (dan blijft jouw bedrag
  // staan, ook leeg tijdens het typen). 'Voorstel overnemen' zet het terug.
  const tarieven = { l1: opt?.rateL1, l2: opt?.rateL2 ?? opt?.rate };
  const tarief = tarieven[v.level] || null;
  const voorstel = tarief ? Math.round(Number(v.hours || 0) * tarief * 100) / 100 : '';
  const eigen = v.amount !== null;
  const bedrag = eigen ? v.amount : voorstel;
  const prijsVan = (r) => Number(r.p?.price ?? r.nieuw?.price ?? (r.order && (prods || []).find((p) => p.id === r.order.productId)?.price) ?? 0);
  const producten = regels.reduce((s, r) => s + prijsVan(r) * (parseInt(r.qty, 10) || 1), 0);
  const zoekIn = (t) => q && t.toLowerCase().includes(q.toLowerCase());
  const gevonden = (prods || []).filter((p) => zoekIn(`${p.brand} ${p.name} ${p.model} ${p.sku}`)).slice(0, 8);
  const gevondenO = orders.filter((o) => zoekIn(`${o.brand} ${o.name} ${o.company || ''} ${o.ticketNumber || ''}`) && !regels.some((r) => r.order?.id === o.id)).slice(0, 6);
  const zet = (i, x) => setRegels(regels.map((r, j) => (j === i ? { ...r, ...x } : r)));
  const tk = vooraf?.ticket;   // v2.126.9: bestaand ticket omzetten naar vaste prijs
  const ok = klant && v.title.trim() && (!tk || Number(bedrag || 0) > 0);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Receipt size={18} />{tk ? `Vaste prijs voor ticket ${tk.number}` : 'Vaste prijs-ticket'}</h3>
      {tk && <Msg kind="info">Het ticket blijft hetzelfde: de app maakt een vaste prijs-contract (met mijlpaal) en zet het ticket daarop. Eerder geboekte tijd blijft op het vorige contract. Producten en diensten hieronder komen op dit ticket.</Msg>}
      <div className="hint" style={{ marginTop: 0 }}>Bijvoorbeeld <b>Nieuwe computer</b> = de computer uit de voorraad + installatie voor een vaste prijs. De app maakt een vaste prijs-contract (nooit het standaardcontract), het ticket op dat contract en zet de producten erop. Uren op dit ticket worden niet apart gefactureerd.</div>
      {!tk && <label className="f">Klant</label>}
      {!tk && <KlantZoeken waarde={klant} onKies={(b) => { setKlant(b); setContacten([]); setV({ ...v, contactId: '' }); }} />}
      {klant && <>
        <label className="f">Contactpersoon</label>
        <select value={v.contactId} onChange={z('contactId')} style={{ width: 'auto', minWidth: 260 }}>
          <option value="">Geen</option>{contacten.map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}
        </select></>}
      <label className="f">Onderwerp</label>
      <input value={v.title} onChange={z('title')} placeholder="Bijv. Nieuwe computer receptie" style={{ width: '100%' }} />
      <label className="f">Producten uit de voorraad</label>
      {regels.map((r, i) => (
        <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '4px 0', flexWrap: 'wrap' }}>
          <input type="number" min={1} value={r.qty} onChange={(e) => zet(i, { qty: e.target.value })} style={{ width: 70 }} disabled={!!r.order} />
          <span style={{ flex: 1, minWidth: 200 }}>{r.order ? <>{naam(r.order)} <Chip k={r.order.status === 'besteld' ? 'g' : 'o'}>{r.order.status === 'besteld' ? 'onderweg' : 'aangevraagd, nog niet besteld'}</Chip>{r.order.ticketNumber ? <span className="hint" style={{ margin: 0 }}> nu bij {r.order.ticketNumber}</span> : null}</>
            : <>{r.nieuw ? <>{naam(r.nieuw)} <Chip k="o">nieuw product</Chip></> : naam(r.p)} · {eur(prijsVan(r))} p/st</>}</span>
          {!r.order && <select value={r.status} onChange={(e) => zet(i, { status: e.target.value })} style={{ width: 'auto' }} title="Bestelstatus">
            {!r.nieuw && <option value="voorraad">Uit de voorraad{r.p && r.p.stock < (parseInt(r.qty, 10) || 1) ? ` (maar ${r.p.stock}: rest bestellen)` : ''}</option>}
            <option value="bestellen">Nog bestellen</option>
            <option value="besteld">Al besteld (onderweg)</option>
          </select>}
          {!r.order && r.p && r.status !== 'voorraad' && orders.some((o) => o.productId === r.p.id && !regels.some((x) => x.order?.id === o.id)) && (
            <div className="vp-onderweg">Dit product is al besteld of aangevraagd. Hoort het bij een van deze bestellingen? Koppel die dan, anders wordt het dubbel besteld:
              {orders.filter((o) => o.productId === r.p.id && !regels.some((x) => x.order?.id === o.id)).map((o) => (
                <Btn key={o.id} s v="p" onClick={() => zet(i, { order: o, qty: o.qty, status: o.status, p: null })}>{o.qty}x {o.status === 'besteld' ? `onderweg${o.supplier ? ` (${o.supplier})` : ''}` : 'aangevraagd'}{o.ticketNumber ? ` · nu bij ${o.ticketNumber}` : ''}</Btn>))}
            </div>)}
          {r.status === 'besteld' && !r.order && <input value={r.supplier || ''} onChange={(e) => zet(i, { supplier: e.target.value })} placeholder="Leverancier (optioneel)" style={{ width: 170 }} />}
          <Btn s icon={Trash2} onClick={() => setRegels(regels.filter((_, j) => j !== i))} />
          {klant && <div style={{ flexBasis: '100%', paddingLeft: 78 }}><GebruikerKiezen companyId={klant.id} company={klant.name} value={r.contactId} onChange={(cid) => zet(i, { contactId: cid })} label="" /></div>}
        </div>))}
      {prods === null ? <Loading text="Voorraad ophalen..." /> : (
        <div style={{ position: 'relative' }}>
          <div className="btns" style={{ margin: 0 }}>
            <div className="ts-zoek" style={{ flex: 1 }}><PackagePlus size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in voorraad, aanvragen en bestellingen onderweg..." /></div>
            <Btn s icon={Plus} onClick={() => setNieuw({ brand: '', name: q, model: '', cost: '', price: '' })}>Nieuw product</Btn>
          </div>
          {(gevonden.length > 0 || gevondenO.length > 0) && <div style={{ display: 'grid', gap: 4, marginTop: 4 }}>
            {gevonden.map((p) => (
              <button key={p.id} type="button" className="ts-proj" onClick={() => { setRegels((l) => (l.some((x) => x.p?.id === p.id) ? l : [...l, { p, qty: 1, status: p.stock > 0 ? 'voorraad' : 'bestellen' }])); setQ(''); }}>
                <b>{naam(p)}</b> · {eur(p.price)} · {p.stock > 0 ? `${p.stock} op voorraad` : 'niet op voorraad'}</button>))}
            {gevondenO.map((o) => (
              <button key={o.id} type="button" className="ts-proj" onClick={() => { setRegels((l) => [...l, { order: o, qty: o.qty, status: o.status }]); setQ(''); }}>
                <b>{o.qty}x {naam(o)}</b> · {o.status === 'besteld' ? `onderweg${o.supplier ? ` (${o.supplier})` : ''}` : 'aangevraagd, nog niet besteld'} · {o.ticketNumber ? `voor ${o.ticketNumber}` : 'zonder ticket'}{o.company ? ` · ${o.company}` : ''}</button>))}
          </div>}
          {q && !gevonden.length && !gevondenO.length && <div className="hint">Niet gevonden in de voorraad of bestellingen. <button className="linkknop" onClick={() => setNieuw({ brand: '', name: q, model: '', cost: '', price: '' })}>Als nieuw product aanmaken</button></div>}
        </div>)}
      {nieuw && (
        <div className="card" style={{ padding: 10, marginTop: 6, background: 'var(--bg)' }}>
          <b>Nieuw product</b> <span className="hint" style={{ margin: 0 }}>wordt aangemaakt in Autotask bij het aanmaken van het ticket</span>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            {[['brand', 'Merk', 130], ['name', 'Product', 230], ['model', 'Type / artikelnr.', 150], ['cost', 'Inkoop', 90], ['price', 'Verkoop', 90]].map(([k, l, w]) => (
              <div key={k}><label className="f">{l}</label><input value={nieuw[k]} type={k === 'cost' || k === 'price' ? 'number' : 'text'} step="0.01" onChange={(e) => setNieuw({ ...nieuw, [k]: e.target.value })} style={{ width: w }} autoFocus={k === 'name'} /></div>))}
          </div>
          <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" disabled={!nieuw.name.trim() || nieuw.price === ''} onClick={() => { setRegels([...regels, { nieuw: { ...nieuw, cost: Number(nieuw.cost || 0), price: Number(nieuw.price || 0) }, qty: 1, status: 'bestellen' }]); setNieuw(null); setQ(''); }}>Toevoegen</Btn>
            <Btn s onClick={() => setNieuw(null)}>Annuleren</Btn></div>
        </div>)}
      {klant && <>
        <label className="f">Licenties en diensten <span className="hint" style={{ display: 'inline', margin: 0 }}>(maandwijziging op het servicedeskcontract van de klant, nooit op het vaste prijs-contract; staan daarna bij Facturatie &gt; Maandwijzigingen)</span></label>
        {lo === null ? <Loading text="Contracten en diensten ophalen..." /> : lo.error ? <Msg kind="warn">{lo.error}</Msg> : <>
          {diensten.map((d, i) => (
            <div key={`${d.kind}${d.id}`} style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '4px 0' }}>
              <input type="number" min={1} value={d.qty} onChange={(e) => setDiensten(diensten.map((x, j) => (j === i ? { ...x, qty: e.target.value } : x)))} style={{ width: 70 }} />
              <span style={{ flex: 1 }}>{d.name}{d.kind === 'bundle' ? <> <Chip k="b">pakket</Chip></> : null}{d.price != null ? <span className="hint" style={{ margin: 0 }}> · {eur(d.price)} p/m per stuk</span> : null}</span>
              <Btn s icon={Trash2} onClick={() => setDiensten(diensten.filter((_, j) => j !== i))} />
            </div>))}
          <div className="ts-zoek"><Search size={14} /><input value={dq} onChange={(e) => setDq(e.target.value)} placeholder="Zoek licentie of dienst, bijv. tabletbeheer, Business Premium..." /></div>
          {dq.trim().length > 1 && <div style={{ display: 'grid', gap: 4, marginTop: 4 }}>
            {[...(lo.bundles || []).map((x) => ({ ...x, kind: 'bundle' })), ...(lo.services || []).map((x) => ({ ...x, kind: 'service' }))]
              .filter((x) => dq.toLowerCase().split(/\s+/).every((w) => x.name.toLowerCase().includes(w)) && !diensten.some((d) => d.kind === x.kind && d.id === x.id)).slice(0, 10)
              .map((x) => <button key={`${x.kind}${x.id}`} type="button" className="ts-proj" onClick={() => { setDiensten([...diensten, { kind: x.kind, id: x.id, name: x.name, price: x.pax8?.sell ?? x.price ?? null, qty: Math.max(1, regels.reduce((s2, r) => s2 + (parseInt(r.qty, 10) || 0), 0)) }]); setDq(''); }}>
                <b>{x.name}</b>{x.kind === 'bundle' ? ' · pakket' : ''}{(x.pax8?.sell ?? x.price) != null ? ` · ${eur(x.pax8?.sell ?? x.price)} p/m` : ''}</button>)}
          </div>}
          {diensten.length > 0 && <div className="row" style={{ gap: 8, alignItems: 'center', marginTop: 6 }}>
            <span className="hint" style={{ margin: 0 }}>Op contract</span>
            <select value={sCon} onChange={(e) => setSCon(e.target.value)} style={{ width: 'auto', minWidth: 260 }}>
              {(lo.contracts || []).filter((c) => c.kind !== 'other').map((c) => <option key={c.id} value={c.id}>{c.name}{c.default ? ' (standaard)' : ''}{c.typeLabel ? ` · ${c.typeLabel}` : ''}</option>)}
              <option value="nieuw-tm">+ Nieuw Time & Materials-contract</option>
            </select>
            <span className="hint" style={{ margin: 0 }}>· maandelijks <b>{eur(diensten.reduce((s2, d) => s2 + Number(d.price || 0) * (parseInt(d.qty, 10) || 0), 0))}</b> excl. btw</span>
          </div>}
        </>}
      </>}
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Installatie (uren)</label><input type="number" step="0.25" min={0} value={v.hours} onChange={z('hours')} style={{ width: 110 }} /></div>
        <div><label className="f">Tarief</label>
          <div className="btns" style={{ margin: 0 }}>
            <Kies on={v.level === 'l1'} onClick={() => setV({ ...v, level: 'l1' })}>Level 1{tarieven.l1 ? ` · ${eur(tarieven.l1)}/u` : ''}</Kies>
            <Kies on={v.level === 'l2'} onClick={() => setV({ ...v, level: 'l2' })}>Level 2{tarieven.l2 ? ` · ${eur(tarieven.l2)}/u` : ''}</Kies>
          </div></div>
        <div><label className="f">Vaste prijs installatie (excl. btw)</label><input type="number" step="0.01" min={0} value={bedrag} onChange={(e) => setV({ ...v, amount: e.target.value })} style={{ width: 170 }} placeholder="leeg of 0 = geen vaste prijs" /></div>
        <div style={{ alignSelf: 'flex-end', paddingBottom: 8 }}>
          {tarief ? <span className="hint" style={{ margin: 0 }}>voorstel {v.hours || 0} uur x {eur(tarief)} = {eur(voorstel)}{eigen && Number(bedrag) !== voorstel ? <> · <button className="linkknop" onClick={() => setV({ ...v, amount: null })}>voorstel overnemen</button></> : null} · </span>
            : <span className="hint" style={{ margin: 0 }}>{v.level === 'l1' ? 'Level 1' : 'Level 2'}-tarief onbekend: vul het bedrag zelf in · </span>}
          Totaal <b>{eur(Number(bedrag || 0) + producten)}</b> excl. btw</div>
      </div>
      <label className="f">Omschrijving / afspraken (optioneel)</label>
      <textarea rows={3} value={v.description} onChange={z('description')} placeholder="Wat is er afgesproken, wanneer, waar?" />
      {!tk && <><label className="f">Ticket</label>
      <div className="btns">
        <Kies on={v.assign === 'queue'} onClick={() => setV({ ...v, assign: 'queue' })}>In de servicedeskqueue</Kies>
        <Kies on={v.assign === 'me'} onClick={() => setV({ ...v, assign: 'me' })}>Op mijn naam</Kies>
      </div>
      <div className="hint">Een gewoon ticket (geen project){v.assign === 'queue' ? ', status New in de L1-queue: de servicedesk pakt het op' : ', op jouw naam (In Progress)'}.
        {Number(bedrag || 0) > 0 ? ' Met de vaste prijs maakt de app een Fixed Price-contract (met mijlpaal) en koppelt dat aan het ticket.' : ' Vul een vaste prijs in, dan komt er een Fixed Price-contract aan het ticket.'}</div></>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close({ ticketId: tk?.id || null, companyId: klant.id, contactId: v.contactId ? +v.contactId : null, title: v.title.trim(), description: v.description,
          hours: Number(v.hours || 0), amount: Number(bedrag || 0), level: v.level, assign: v.assign,
          services: diensten.map((d) => ({ kind: d.kind, id: d.id, name: d.name, qty: Math.max(1, parseInt(d.qty, 10) || 1) })), serviceContractId: diensten.length ? sCon : null,
          products: regels.map((r) => ({ productId: r.p?.id || null, new: r.nieuw || null, orderId: r.order?.id || null, qty: Math.max(1, parseInt(r.qty, 10) || 1), status: r.status, supplier: r.supplier || '', contactId: r.contactId || null })) })}>
          <Ticket size={14} /> {tk ? 'Vaste prijs maken' : 'Aanmaken'}</button></div>
    </>);
}

// ================================================================ contracten bij een kans (klant): vaste prijs voor het project, Full Service
export function ContractKaart({ o, mag }) {
  const [d, setD] = useState(null);
  const [vorm, setVorm] = useState(null);   // 'fixed' | 'full'
  const laad = () => (o.companyId ? api('sa.contract.opties', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, contracts: [] })) : null);
  useEffect(() => { laad(); }, [o.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!o.companyId) return null;
  return (
    <>
      <div className="headrow" style={{ margin: '0 0 6px' }}><b style={{ display: 'flex', gap: 6, alignItems: 'center' }}><FileSignature size={15} /> Contracten van {o.company}</b></div>
      {!d ? <Loading text="Contracten ophalen..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 6 }}>
          {d.fullService ? <Chip k="g"><ShieldCheck size={11} /> Full Service-klant</Chip> : <Chip k="mu">geen Full Service-contract</Chip>}
          {d.projectContract && <Chip k="g" title="Het project van deze kans krijgt dit contract">vaste prijs voor het project vastgelegd</Chip>}
        </div>
        {(d.contracts || []).map((c) => (
          <div key={c.id} className="hint" style={{ margin: '2px 0' }}><b>{c.name}</b> · {c.type}{c.default ? ' · standaardcontract' : ''} · {c.start} t/m {c.end}{c.amount ? ` · ${eur(c.amount)}` : ''}</div>))}
        {mag && !vorm && (
          <div className="btns" style={{ marginTop: 8 }}>
            {!d.projectContract && <Btn s icon={Plus} onClick={() => setVorm('fixed')}>Vaste prijs-contract voor het project</Btn>}
            {!d.fullService && <Btn s icon={ShieldCheck} onClick={() => setVorm('full')}>Full Service-contract</Btn>}
            {!d.fullService && <Btn s icon={Receipt} onClick={() => setVorm('tm')}>Geen pakket: uurtje factuurtje + losse diensten</Btn>}
          </div>)}
        {vorm === 'fixed' && <VastProject o={o} close={(ok) => { setVorm(null); if (ok) laad(); }} />}
        {(vorm === 'full' || vorm === 'tm') && <FullService o={o} pakket={vorm === 'full'} uitgesloten={d.excluded || []} close={(ok) => { setVorm(null); if (ok) laad(); }} />}
      </>}
    </>);
}

function VastProject({ o, close }) {
  const [v, setV] = useState({ name: `Vaste prijs - ${o.title}`.slice(0, 100), amount: '', hours: '', months: 3 });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const maak = async () => {
    const x = await act('sa.contract.vast', { companyId: o.companyId, opportunityId: o.id, name: v.name.trim(), amount: Number(v.amount), hours: Number(v.hours || 0), months: Number(v.months || 3),
      description: o.description || '' }, { msg: 'Vaste prijs-contract aanmaken...' });
    if (x) { toast((x.project ? `Contract aangemaakt en gekoppeld aan project ${x.project}.` : 'Contract aangemaakt; het project van deze kans krijgt dit contract.') + (x.errors?.length ? ` Let op: ${x.errors.join('; ')}` : ''), x.errors?.length ? 'e' : 'g'); close(true); }
  };
  return (
    <div className="card" style={{ padding: 12, marginTop: 8 }}>
      <b>Vaste prijs voor het project</b>
      <div className="hint" style={{ marginTop: 2 }}>Bijv. een afgesproken migratieprijs. Fixed Price-contract met de vaste prijs als mijlpaal, gekoppeld aan het project. Nooit het standaardcontract.</div>
      <label className="f">Naam</label><input value={v.name} onChange={z('name')} style={{ width: '100%' }} />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Vaste prijs (excl. btw)</label><input type="number" step="0.01" autoFocus value={v.amount} onChange={z('amount')} style={{ width: 150 }} /></div>
        <div><label className="f">Geschatte uren</label><input type="number" step="0.5" value={v.hours} onChange={z('hours')} style={{ width: 110 }} /></div>
        <div><label className="f">Looptijd (maanden)</label><input type="number" min={1} value={v.months} onChange={z('months')} style={{ width: 110 }} /></div>
      </div>
      <div className="btns" style={{ marginTop: 8 }}><Btn s onClick={() => close(false)}>Annuleren</Btn><Btn s v="p" disabled={!(Number(v.amount) > 0) || !v.name.trim()} onClick={maak}>Contract maken</Btn></div>
    </div>);
}

// Wordt dit het standaardcontract van de servicedesk? huidig = naam van het huidige standaardcontract ('' = geen)
export function StandaardKeuze({ value, onChange, huidig }) {
  return (
    <div className="std-keuze">
      <b>Standaardcontract van de servicedesk</b>
      <div className="hint" style={{ margin: '2px 0 4px' }}>{huidig ? <>Nu komen tickets en tijd op <b>{huidig}</b></> : 'Deze klant heeft nog geen standaardcontract.'}</div>
      <label><input type="radio" checked={value === true} onChange={() => onChange(true)} /><span><b>Ja, dit wordt het standaardcontract</b><div className="hint" style={{ margin: 0 }}>Nieuwe tickets en tijd komen op dit contract.{huidig ? ` ${huidig} blijft bestaan, maar is niet meer het standaardcontract.` : ''}</div></span></label>
      <label><input type="radio" checked={value === false} onChange={() => onChange(false)} /><span><b>Nee, extra contract naast het standaardcontract</b><div className="hint" style={{ margin: 0 }}>{huidig ? `Tickets en tijd blijven op ${huidig.replace(/\.$/, '')}.` : 'Let op: tickets van deze klant hebben dan geen contract.'}</div></span></label>
    </div>);
}

// Contract op maat (v2.122.6, directie): Recurring Service met eigen regels en prijzen per eenheid. Voor historische klanten met oude
// tarieven (die wel een nieuw aanbod krijgen, maar nu correct in Autotask moeten staan) en voor maatwerk. bd.contract.opmaat.
export function ContractOpMaat({ o, close }) {
  const [opt, setOpt] = useState(null);
  const vandaag = new Date().toISOString().slice(0, 10);
  const [v, setV] = useState({ name: `Contract op maat - ${o.company || ''}`.replace(/ - $/, ''), start: vandaag, months: 12, default: false, setup: '', description: '' });
  const [regels, setRegels] = useState([{ key: 'r0', kind: 'service', itemId: '', qty: 1, price: '' }]);
  const [uit, setUit] = useState(null);
  useEffect(() => { api('bd.contract.opties', {}, { quiet: true }).then(setOpt).catch((e) => setOpt({ error: e.message || String(e) })); }, []);
  if (!opt) return <Loading text="Diensten en pakketten ophalen uit Autotask..." />;
  if (opt.error) return <><Msg kind="err">{opt.error}</Msg><div className="foot"><Btn onClick={() => close(false)}>Sluiten</Btn></div></>;
  const z = (k) => (e) => setV({ ...v, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const zet = (i, x) => setRegels(regels.map((r, j) => (j === i ? { ...r, ...x } : r)));
  const lijst = (k) => (k === 'bundle' ? opt.bundles : opt.services);
  const kies = (i, r, id) => {
    if (id === 'nieuw') { zet(i, { itemId: 'nieuw', newName: '' }); return; }
    const x = lijst(r.kind).find((y) => String(y.id) === String(id));
    zet(i, { itemId: id, name: x?.name || '', price: r.price === '' && x?.price != null ? String(x.price) : r.price, std: x?.price });
  };
  const geldig = regels.filter((r) => Number(r.qty) > 0 && (r.itemId === 'nieuw' ? (r.newName || '').trim() : r.itemId));
  const maand = geldig.reduce((a, r) => a + (Number(String(r.price).replace(',', '.')) || 0) * (Number(r.qty) || 0), 0);
  const maak = async () => {
    const lines = geldig.map((r) => ({ kind: r.itemId === 'nieuw' ? 'service' : r.kind, qty: Number(r.qty), price: r.price === '' ? null : Number(String(r.price).replace(',', '.')),
      name: r.itemId === 'nieuw' ? r.newName : r.name, ...(r.itemId === 'nieuw' ? { newService: { name: r.newName, price: Number(String(r.price).replace(',', '.')) || 0 } } : { itemId: Number(r.itemId) }) }));
    const x = await act('bd.contract.opmaat', { companyId: o.companyId, companyName: o.company, ...v, setup: Number(String(v.setup).replace(',', '.')) || 0, lines }, { msg: 'Contract maken in Autotask...' });
    if (x) { setUit(x); toast(`Contract '${x.contract.name}' aangemaakt.`, x.errors?.length ? 'o' : 'g'); }
  };
  if (uit) return (
    <div className="card" style={{ padding: 12 }}>
      <h3 style={{ marginTop: 0 }}>Contract aangemaakt: {uit.contract.name}</h3>
      <div className="list">{uit.lines.map((l) => <div key={l} className="li"><span className="m">{l}</span></div>)}</div>
      <div className="hint">{eur(uit.monthly)} per maand. Het nieuwe contract staat bij de abonnementswijzigingen voor Exact.</div>
      {uit.errors?.length > 0 && <Msg kind="warn">Niet gelukt: {uit.errors.join('; ')}</Msg>}
      <div className="btns"><Btn v="p" onClick={() => close(true)}>Klaar</Btn></div>
    </div>);
  return (
    <div className="card" style={{ padding: 12 }}>
      <h3 style={{ marginTop: 0 }}>Contract op maat (Recurring Service)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor klanten met eigen afspraken of oude tarieven: kies de diensten en pakketten en vul per regel de prijs per eenheid in die deze klant betaalt. Leeg = de standaardprijs van de dienst.</div>
      <div className="frm2">
        <label className="f">Naam van het contract<input value={v.name} onChange={z('name')} /></label>
        <label className="f">Start<input type="date" value={v.start} onChange={z('start')} /></label>
        <label className="f">Looptijd (maanden)<input type="number" min={1} max={120} value={v.months} onChange={z('months')} /></label>
        <label className="f">Eenmalig / setup (€, optioneel)<input value={v.setup} onChange={z('setup')} placeholder="0" /></label>
      </div>
      <label className="f">Omschrijving (optioneel)<input value={v.description} onChange={z('description')} placeholder="Bijv. historische tarieven volgens afspraak van 2021" style={{ width: '100%' }} /></label>
      <table className="tbl opmaat-tbl" style={{ marginTop: 10 }}><thead><tr><th>Soort</th><th>Dienst of pakket</th><th>Aantal</th><th>Prijs per eenheid p/m</th><th>Per maand</th><th /></tr></thead>
        <tbody>{regels.map((r, i) => (
          <tr key={r.key}>
            <td><select value={r.kind} onChange={(e) => zet(i, { kind: e.target.value, itemId: '', name: '' })}><option value="service">Dienst</option><option value="bundle">Pakket</option></select></td>
            <td>{r.itemId === 'nieuw' ? <input value={r.newName || ''} onChange={(e) => zet(i, { newName: e.target.value })} placeholder="Naam van de nieuwe dienst" autoFocus />
              : <select value={r.itemId} onChange={(e) => kies(i, r, e.target.value)} style={{ width: '100%' }}>
                <option value="">Kies...</option>
                {lijst(r.kind).map((x) => <option key={x.id} value={x.id}>{x.name}{x.price != null ? ` (standaard ${eur(x.price)})` : ''}</option>)}
                {r.kind === 'service' && <option value="nieuw">+ Nieuwe dienst aanmaken</option>}</select>}</td>
            <td><input type="number" min={1} value={r.qty} onChange={(e) => zet(i, { qty: e.target.value })} style={{ width: 70 }} /></td>
            <td><input value={r.price} onChange={(e) => zet(i, { price: e.target.value })} placeholder={r.std != null ? String(r.std) : 'prijs'} style={{ width: 100 }} />
              {r.std != null && r.price !== '' && Number(String(r.price).replace(',', '.')) !== Number(r.std) && <div className="hint" style={{ margin: 0 }}>afwijkend (standaard {eur(r.std)})</div>}</td>
            <td>{eur((Number(String(r.price).replace(',', '.')) || 0) * (Number(r.qty) || 0))}</td>
            <td>{regels.length > 1 && <Btn s icon={Trash2} onClick={() => setRegels(regels.filter((_, j) => j !== i))} />}</td>
          </tr>))}</tbody></table>
      <div className="btns" style={{ alignItems: 'center' }}>
        <Btn s icon={Plus} onClick={() => setRegels([...regels, { key: `r${Date.now()}`, kind: 'service', itemId: '', qty: 1, price: '' }])}>Regel toevoegen</Btn>
        <span style={{ marginLeft: 'auto' }}>Totaal <b>{eur(maand)}</b> per maand{Number(String(v.setup).replace(',', '.')) ? ` + ${eur(Number(String(v.setup).replace(',', '.')))} eenmalig` : ''}</span>
      </div>
      <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={v.default} onChange={z('default')} /><span>Standaardcontract van de klant (nieuwe tickets, tijd en licenties komen hierop; het vinkje gaat bij het huidige standaardcontract weg)</span></label>
      <div className="btns" style={{ marginTop: 8 }}>
        <Btn onClick={() => close(false)}>Annuleren</Btn>
        <Btn v="p" icon={FileSignature} disabled={!geldig.length || !v.name.trim()} onClick={maak}>Contract aanmaken in Autotask</Btn>
      </div>
    </div>);
}

export function FullService({ o, uitgesloten = [], close, pakket = true, huidig: huidig0 = null }) {
  const [huidig, setHuidig] = useState(huidig0);
  const [std, setStd] = useState(huidig0 ? null : huidig0 === '' ? true : null);   // is er al een standaardcontract, dan bewust kiezen
  const [naam2, setNaam2] = useState('');
  useEffect(() => { if (huidig0 === null) api('sa.contract.opties', { companyId: o.companyId }, { quiet: true }).then((r) => { setHuidig(r.defaultContract || ''); if (!r.defaultContract) setStd(true); }).catch(() => { setHuidig(''); setStd(true); }); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const eerste = new Date(); eerste.setDate(1);
  const [cfg, setCfg] = useState({ ...STANDAARD_CFG, pakket });
  const [per, setPer] = useState({ start: eerste.toISOString().slice(0, 10), months: 12 });
  const maak = async () => {
    const x = await act('sa.contract.samenstellen', { companyId: o.companyId, companyName: o.company, cfg, ...per, default: !!std, name: naam2.trim() }, { msg: 'Contract samenstellen in Autotask...' });
    if (x) { toast(`Aangemaakt: ${x.contracts.map((k) => k.name + (k.default ? ' (standaardcontract)' : '')).join(' en ')} (${eur(x.calc.monthly)} per maand)${x.excluded.length ? `; buiten het contract: ${x.excluded.join(', ')}` : ''}.${x.errors.length ? ` Let op: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g'); close(true); }
  };
  return (
    <div className="card" style={{ padding: 12, marginTop: 8 }}>
      <b>Contract samenstellen voor {o.company}</b>
      <div className="hint" style={{ marginTop: 2 }}>Met pakket: <b>Full Service - {o.company}</b> (alles behalve after hours / emergency{uitgesloten.length ? `: ${uitgesloten.map((u) => u.name).join(', ')}` : ''}), het pakket als Service Bundle. Geen pakket: <b>Time &amp; Materials</b> (uurtje factuurtje) met losse diensten apart.</div>
      <Samensteller cfg={cfg} onChange={setCfg} periode={per} onPeriode={setPer} />
      {huidig !== null && <StandaardKeuze value={std} onChange={setStd} huidig={huidig} />}
      <label className="f">Naam van het contract (leeg = {cfg.pakket !== false ? 'Full Service' : 'Time & Materials'} - {o.company})</label>
      <input value={naam2} onChange={(e) => setNaam2(e.target.value)} style={{ width: '100%', maxWidth: 520 }} />
      <div className="btns" style={{ marginTop: 8 }}><Btn s onClick={() => close(false)}>Annuleren</Btn><Btn s v="p" disabled={std === null} onClick={maak}>Contract maken{std ? ' (standaardcontract)' : std === false ? ' (extra contract)' : ''}</Btn>
        {std === null && huidig !== null && <span className="hint" style={{ margin: 0 }}>Kies eerst of dit het standaardcontract wordt.</span>}</div>
    </div>);
}

function LosseDiensten({ cfg, onChange }) {
  const [lijst, setLijst] = useState(null);
  const [q, setQ] = useState('');
  useEffect(() => { api('sa.diensten', {}, { quiet: true }).then((r) => setLijst(r.services)).catch(() => setLijst([])); }, []);
  const gekozen = cfg.services || [];
  const zet = (n) => onChange({ ...cfg, services: n });
  const gevonden = (lijst || []).filter((x) => q && x.name.toLowerCase().includes(q.toLowerCase()) && !gekozen.some((g) => g.id === x.id)).slice(0, 8);
  return (
    <div style={{ marginTop: 8 }}>
      <label className="f">Andere diensten uit Autotask (bijv. back-up, firewallbeheer)</label>
      {gekozen.map((g, i) => (
        <div key={g.id} style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '4px 0' }}>
          <input type="number" min={1} value={g.qty} onChange={(e) => zet(gekozen.map((x, j) => (j === i ? { ...x, qty: Math.max(1, parseInt(e.target.value, 10) || 1) } : x)))} style={{ width: 70 }} />
          <span style={{ flex: 1 }}>{g.name}</span>
          <input type="number" step="0.01" value={g.price} onChange={(e) => zet(gekozen.map((x, j) => (j === i ? { ...x, price: e.target.value } : x)))} style={{ width: 100 }} title="Prijs per stuk per maand" />
          <Btn s icon={Trash2} onClick={() => zet(gekozen.filter((_, j) => j !== i))} /></div>))}
      {lijst === null ? <Loading text="Diensten ophalen..." /> : <>
        <div className="ts-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Dienst zoeken en toevoegen..." /></div>
        {gevonden.length > 0 && <div style={{ display: 'grid', gap: 4, marginTop: 4 }}>{gevonden.map((x) => (
          <button key={x.id} type="button" className="ts-proj" onClick={() => { zet([...gekozen, { id: x.id, name: x.name, price: x.price, qty: 1 }]); setQ(''); }}><b>{x.name}</b> · {eur(x.price)} p/m</button>))}</div>}
      </>}
    </div>);
}

// ================================================================ contract samenstellen zoals de offertepagina (pakket, servers, DMARC, licenties)
export const STANDAARD_CFG = { users: 5, hasServers: false, servers: 1, level: 'none', dmarc: false, domains: 1, licenses: {} };

// Licenties = de Pax8-diensten in Autotask. Een lijst met gekozen licenties: eerst de licentie kiezen, dan de termijn
// (maand-maand / maand-jaar / jaar-jaar) en het aantal. Zet cfg.pax8 = [{serviceId, productId, term, qty, price, name}];
// de backend maakt er losse services van op het contract (ook naast een pakket).
function Pax8Licenties({ px, cfg, onChange }) {
  const [kies, setKies] = useState('');
  const regels = cfg.pax8 || [];
  const product = (r) => px.products.find((x) => x.productId === r.productId) || px.products.find((x) => x.terms.some((t) => t.serviceId === r.serviceId));
  const regel = (prod, t, qty) => ({ serviceId: t.serviceId, productId: prod.productId, term: t.term, qty, price: t.sell || 0, name: `${prod.name} (${t.short})`, perYear: !!t.perYear });
  const zetRegels = (n) => onChange({ ...cfg, pax8: n });
  const toevoegen = (pid) => {
    const prod = px.products.find((x) => x.productId === pid);
    if (!prod) return;
    const t = prod.terms.find((y) => y.term === 'year') || prod.terms[0];
    zetRegels([...regels, regel(prod, t, 1)]);
    setKies('');
  };
  const totaal = regels.filter((r) => r.term !== 'yearUpfront').reduce((t, r) => t + (Number(r.price) || 0) * (r.qty || 0), 0);
  const perJaar = regels.filter((r) => r.term === 'yearUpfront').reduce((t, r) => t + (Number(r.price) || 0) * (r.qty || 0), 0);
  return (
    <>
      <div className="hint" style={{ marginTop: 0 }}>Kies de licentie en daarna de termijn: <b>maand-maand</b> = maandelijks opzegbaar, <b>maand-jaar</b> = jaarcontract per maand betaald,
        <b> jaar-jaar</b> = jaarcontract per jaar vooraf (prijs per jaar). Prijzen uit Pax8.</div>
      {regels.length > 0 && <div style={{ display: 'grid', gap: 8, margin: '6px 0 8px' }}>
        {regels.map((r, i) => {
          const prod = product(r);
          return (
            <div key={`${r.serviceId}-${i}`} className="card" style={{ padding: '8px 10px', margin: 0 }}>
              <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <b style={{ flex: '1 1 220px', minWidth: 0 }}>{prod ? prod.name : r.name}</b>
                <span style={{ flex: 'none' }}>Aantal <input type="number" min={1} value={r.qty} style={{ width: 70 }}
                  onChange={(e) => zetRegels(regels.map((y, j) => (j === i ? { ...y, qty: Math.max(1, parseInt(e.target.value, 10) || 1) } : y)))} /></span>
                <span style={{ flex: 'none', minWidth: 90, textAlign: 'right' }}><b>{eur((Number(r.price) || 0) * r.qty)}</b> {r.term === 'yearUpfront' ? 'per jaar' : 'p/m'}</span>
                <button className="linkknop" style={{ flex: 'none' }} onClick={() => zetRegels(regels.filter((_, j) => j !== i))}>weg</button>
              </div>
              {prod && <div className="btns" style={{ margin: '6px 0 0', alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Termijn:</span>
                {['month', 'year', 'yearUpfront'].map((term) => {
                  const t = prod.terms.find((y) => y.term === term);
                  return t ? <button key={term} type="button" className={`btn s${r.serviceId === t.serviceId ? ' p' : ''}`}
                    onClick={() => zetRegels(regels.map((y, j) => (j === i ? regel(prod, t, y.qty) : y)))}>{t.short} · {eur(t.sell)}{t.perYear ? ' per jaar' : ' p/m'}</button> : null;
                })}</div>}
            </div>);
        })}
        <div className="hint" style={{ margin: 0, textAlign: 'right' }}>Licenties samen <b>{eur(totaal)}</b> per maand{perJaar ? <> + <b>{eur(perJaar)}</b> per jaar (jaar-jaar, jaarlijks vooraf)</> : null}</div>
      </div>}
      <select value={kies} onChange={(e) => toevoegen(e.target.value)} style={{ maxWidth: 520 }}>
        <option value="">{regels.length ? '+ Nog een licentie toevoegen...' : '+ Licentie toevoegen...'}</option>
        {px.products.map((x) => { const pr = x.terms.map((t) => Number(t.sell)).filter((n) => n > 0);
          const pm = x.terms.map((t) => Number(t.sell) / (t.perYear ? 12 : 1)).filter((n) => n > 0);
          return <option key={x.productId} value={x.productId}>{x.name}{pm.length ? ` · vanaf ${eur(Math.min(...pm))} p/m` : pr.length ? '' : ''}</option>; })}
      </select>
    </>);
}

export function Samensteller({ cfg, onChange, periode, onPeriode }) {
  const [p, setP] = useState(null);
  const [px, setPx] = useState(null);
  useEffect(() => { api('px.keuze', {}, { quiet: true }).then(setPx).catch(() => setPx({ products: [] })); }, []);
  const t = useRef(null);
  useEffect(() => {
    clearTimeout(t.current);
    t.current = setTimeout(() => api('sa.prijzen', { cfg }, { quiet: true }).then(setP).catch((e) => setP((x) => ({ ...(x || {}), error: e.message }))), p ? 250 : 0);
    return () => clearTimeout(t.current);
  }, [JSON.stringify(cfg)]); // eslint-disable-line react-hooks/exhaustive-deps
  const z = (k, w) => onChange({ ...cfg, [k]: w });
  const pakket = cfg.pakket !== false;
  const lic = (k, soort, w) => onChange({ ...cfg, licenses: { ...cfg.licenses, [k]: { ...(cfg.licenses[k] || {}), [soort]: Math.max(0, parseInt(w, 10) || 0) } } });
  if (!p) return <Loading text="Prijzen van de offertepagina ophalen..." />;
  const c = p.calc || { lines: [] };
  const pax8Lic = px && px.products.length > 0;
  const inbegrepen = p.included?.[cfg.level] || {};
  return (
    <div className="sm-raster">
      <div>
        {p.error && <Msg kind="warn">{p.error}</Msg>}
        <div className="hint" style={{ marginTop: 0 }}>Prijzen en berekening zoals op de <button className="linkknop" onClick={() => act('open.url', { url: p.site }, { nobusy: true, quiet: true })}>offertepagina</button>
          {p.source !== 'site' && <b> (offertepagina niet bereikbaar: {p.source === 'bewaard' ? 'laatst gelezen prijzen' : 'standaardprijzen'})</b>}.</div>
        <div className="sm-pakketten" style={{ marginBottom: 10 }}>
          <button type="button" className={`sm-pakket${pakket ? ' on' : ''}`} onClick={() => z('pakket', true)}><b>Met pakket (Full Service)</b><span>Basis, Extra Veilig of Extra Veilig++ als Service Bundle; support valt onder het contract</span></button>
          <button type="button" className={`sm-pakket${!pakket ? ' on' : ''}`} onClick={() => z('pakket', false)}><b>Geen pakket (uurtje factuurtje)</b><span>Time &amp; Materials-contract met de tarieven Level 1 en Level 2; losse diensten apart</span></button>
        </div>
        {pakket && <>
        <div className="sm-stap"><span>1</span> Pakket <em>systeembeheer per organisatie, gebruiker en server</em></div>
        <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div><label className="f">Aantal gebruikers</label><input type="number" min={1} max={150} value={cfg.users} onChange={(e) => z('users', Math.max(1, parseInt(e.target.value, 10) || 1))} style={{ width: 110 }} /></div>
          <div><label className="f">Servers</label>
            <div className="btns" style={{ alignItems: 'center' }}><label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={cfg.hasServers} onChange={(e) => z('hasServers', e.target.checked)} /> Heeft servers</label>
              {cfg.hasServers && <input type="number" min={1} value={cfg.servers} onChange={(e) => z('servers', Math.max(1, parseInt(e.target.value, 10) || 1))} style={{ width: 80 }} />}</div></div>
        </div>
        <label className="f">Pakket (beveiligingsniveau)</label>
        <div className="sm-pakketten">{Object.entries(p.levels).map(([k, l]) => (
          <button key={k} type="button" className={`sm-pakket${cfg.level === k ? ' on' : ''}`} onClick={() => z('level', k)}>
            <b>{l}</b><span>{{ none: 'Systeembeheer en monitoring', extra: 'Basis + Microsoft 365-beheer, DMARC, awareness', extraPlus: 'Extra Veilig + Managed SOC, pentest, password manager, firewall' }[k]}</span>
          </button>))}</div>
        </>}
        {!pakket && <div className="sm-stap"><span>1</span> Losse diensten <em>wat de klant afneemt zonder pakket</em></div>}
        {(!pakket || cfg.level === 'none') && (
          <div className="btns" style={{ alignItems: 'center', marginTop: 6 }}>
            <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={cfg.dmarc} onChange={(e) => z('dmarc', e.target.checked)} /> EasyDMARC-bescherming</label>
            {cfg.dmarc && <>domeinen <input type="number" min={1} value={cfg.domains} onChange={(e) => z('domains', Math.max(1, parseInt(e.target.value, 10) || 1))} style={{ width: 70 }} /></>}
          </div>)}
        {!pakket && <LosseDiensten cfg={cfg} onChange={onChange} />}
        <div className="sm-stap" style={{ marginTop: 14 }}><span>2</span> Licenties <em>altijd los van het pakket, elk een eigen service met een eigen aantal</em></div>
        <div className="hint" style={{ marginTop: 0 }}>Niet gekoppeld aan het aantal gebruikers: bijv. <b>Exchange Online</b> voor een gedeeld postvak of een extra licentie voor één persoon. Vul per licentie het aantal in.</div>
        {pax8Lic ? <Pax8Licenties px={px} cfg={cfg} onChange={onChange} /> : <>
        {Object.values(p.licenses).some((l) => l.pax8) && <div className="hint" style={{ marginTop: 0 }}>Prijzen van Pax8 (actueel). Jaar vooraf = jaarcontract, jaarlijks vooruit betaald: de goedkoopste.</div>}
        <table className="sm-lic"><thead><tr><th>Licentie</th><th style={{ textAlign: 'right' }}>Jaar, maandelijks (p/m)</th><th>Aantal</th>
          {Object.values(p.licenses).some((l) => l.upfront) && <><th style={{ textAlign: 'right' }}>Jaar vooraf (per jaar)</th><th>Aantal</th></>}
          <th style={{ textAlign: 'right' }}>Maand (p/m)</th><th>Aantal</th></tr></thead>
          <tbody>{Object.entries(p.licenses).map(([k, l]) => (
            <tr key={k}><td>{l.name}</td><td style={{ textAlign: 'right' }}>{eur(l.year)}</td>
              <td><input type="number" min={0} value={cfg.licenses[k]?.yearly || 0} onChange={(e) => lic(k, 'yearly', e.target.value)} style={{ width: 70 }} /></td>
              {Object.values(p.licenses).some((x) => x.upfront) && <><td style={{ textAlign: 'right' }}>{l.upfront != null ? eur(l.upfront) : '-'}</td>
                <td>{l.upfront != null && <input type="number" min={0} value={cfg.licenses[k]?.upfront || 0} onChange={(e) => lic(k, 'upfront', e.target.value)} style={{ width: 70 }} />}</td></>}
              <td style={{ textAlign: 'right' }}>{eur(l.flex)}</td>
              <td><input type="number" min={0} value={cfg.licenses[k]?.flexible || 0} onChange={(e) => lic(k, 'flexible', e.target.value)} style={{ width: 70 }} /></td></tr>))}</tbody></table></>}
        {(p.subscriptions || []).length > 0 && <>
          <div className="sm-stap" style={{ marginTop: 14 }}><span>3</span> Abonnementen <em>elk een eigen service op het contract, met een eigen aantal</em></div>
          <table className="sm-lic"><thead><tr><th>Abonnement</th><th style={{ textAlign: 'right' }}>Prijs (p/m)</th><th>Aantal</th></tr></thead>
            <tbody>{p.subscriptions.map((a) => (
              <tr key={a.key}><td>{a.name}<div className="hint" style={{ margin: 0 }}>{a.unitLabel || `per ${a.unit}`}{a.note ? ` · ${a.note}` : ''}</div></td>
                <td style={{ textAlign: 'right' }}>{eur(a.price)}</td>
                <td><input type="number" min={0} value={(cfg.abonnementen || {})[a.key] || 0}
                  onChange={(e) => onChange({ ...cfg, abonnementen: { ...(cfg.abonnementen || {}), [a.key]: Math.max(0, parseInt(e.target.value, 10) || 0) } })} style={{ width: 70 }} /></td></tr>))}</tbody></table></>}
        {pakket && <><div className="sm-stap" style={{ marginTop: 14 }}><span>4</span> Losse diensten <em>naast het pakket (optioneel)</em></div><LosseDiensten cfg={cfg} onChange={onChange} /></>}
        {periode && <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div><label className="f">Start contract</label><input type="date" value={periode.start} onChange={(e) => onPeriode({ ...periode, start: e.target.value })} style={{ width: 160 }} /></div>
          <div><label className="f">Looptijd (maanden)</label><input type="number" min={1} value={periode.months} onChange={(e) => onPeriode({ ...periode, months: Math.max(1, parseInt(e.target.value, 10) || 12) })} style={{ width: 110 }} /></div>
        </div>}
      </div>
      <div className="sm-offerte">
        {(() => {
          const pakketR = c.lines.filter((l) => !l.key.startsWith('lic.') && !l.key.startsWith('abo.'));
          const abo = c.lines.filter((l) => l.key.startsWith('abo.'));
          const prod = c.lines.filter((l) => l.key.startsWith('lic.'));
          const som = (l) => l.reduce((s, x) => s + x.amount, 0);
          const namen = [...new Set(prod.map((l) => l.name.replace(/^Microsoft /, '').replace(/ \(.*\)$/, '')))];
          const regel = (l) => <div key={l.key} className="sm-regel"><span>{l.unit === 'organisatie' ? '' : `${l.qty}x `}{l.name.replace(/^(Basis pakket|Extra Veilig\+\+|Extra Veilig|EasyDMARC) - /, '')}{l.unit === 'licentie' ? '' : ` (${eur(l.price)})`}</span><b>{eur(l.amount)}</b></div>;
          return <>
            <div className="sm-titel">{pakket ? (c.bundle || 'Basis') : 'Geen pakket'}{namen.length ? ` + ${namen.join(' + ')}` : ''}</div>
            <div className="sm-kop">{pakket ? <>{c.bundle} <span className="hint" style={{ margin: 0 }}>(Service Bundle, {cfg.users} gebruiker(s))</span></> : 'Support: uurtje factuurtje (Time & Materials, tarief L1 / L2)'}</div>
            {pakketR.filter((l) => l.key.startsWith('base.')).length > 0 && <div className="hint" style={{ margin: '2px 0 0' }}>Basis pakket</div>}
            {pakketR.filter((l) => l.key.startsWith('base.')).map(regel)}
            {pakketR.filter((l) => /^extra/.test(l.key)).length > 0 && <div className="hint" style={{ margin: '4px 0 0' }}>{c.levelName} (bovenop Basis)</div>}
            {pakketR.filter((l) => /^extra/.test(l.key)).map(regel)}
            {pakketR.filter((l) => l.key.startsWith('dmarc.')).length > 0 && <div className="hint" style={{ margin: '4px 0 0' }}>EasyDMARC</div>}
            {pakketR.filter((l) => l.key.startsWith('dmarc.')).map(regel)}
            {pakketR.filter((l) => l.key.startsWith('svc.')).length > 0 && <div className="hint" style={{ margin: '4px 0 0' }}>Losse diensten</div>}
            {pakketR.filter((l) => l.key.startsWith('svc.')).map((l) => <div key={l.key} className="sm-regel"><span>{l.qty}x {l.name} ({eur(l.price)})</span><b>{eur(l.amount)}</b></div>)}
            {pakketR.length > 0 && <div className="sm-regel sub"><span>Subtotaal {pakket ? 'pakket' : 'diensten'}</span><b>{eur(som(pakketR))}</b></div>}
            <div className="sm-kop" style={{ marginTop: 8 }}>Licenties (los)</div>
            {prod.length ? prod.map((l) => <div key={l.key} className="sm-regel"><span>{l.qty}x {l.name} ({eur(l.price)}{l.period === 'year' ? ' per jaar' : ''})</span><b>{eur(l.amount)}{l.period === 'year' ? ' /jaar' : ''}</b></div>) : <div className="hint" style={{ margin: 0 }}>Geen licenties gekozen</div>}
            {prod.some((l) => l.period !== 'year') && <div className="sm-regel sub"><span>Subtotaal producten per maand</span><b>{eur(som(prod.filter((l) => l.period !== 'year')))}</b></div>}
            {abo.length > 0 && <><div className="sm-kop" style={{ marginTop: 8 }}>Abonnementen</div>
              {abo.map((l) => <div key={l.key} className="sm-regel"><span>{l.qty}x {l.name} ({eur(l.price)})</span><b>{eur(l.amount)}</b></div>)}
              <div className="sm-regel sub"><span>Subtotaal abonnementen</span><b>{eur(som(abo))}</b></div></>}
          </>;
        })()}
        <div className="sm-totaal"><span>Totaal per maand</span><b>{eur(c.monthly)}</b></div>
        {c.yearly > 0 && <div className="sm-totaal" style={{ marginTop: 4 }}><span>Per jaar vooraf (jaar-jaar-licenties)</span><b>{eur(c.yearly)}</b></div>}
        {pakket && c.kaseya && <div className="card" style={{ padding: '6px 10px', margin: '6px 0', background: 'var(--bg)' }}>
          <div className="hint" style={{ margin: 0 }}><b>Intern (niet op de offerte):</b> Kaseya-inkoop in dit pakket {eur(c.kaseya.total)} p/m{c.kaseya.lines.length ? ` (${c.kaseya.lines.map((l) => `${l.qty}x ${l.name}`).join(', ')})` : ''} · marge op het pakket <b>{eur(c.kaseya.margin)}</b> p/m
            {c.kaseya.missing.length > 0 && <> · nog geen inkoopprijs: {c.kaseya.missing.join(', ')} (Instellingen &gt; Kaseya-producten)</>}</div></div>}
        {c.setup > 0 && <div className="sm-regel"><span>Eenmalige setup ({c.setupPerUser ? `${cfg.users}x ${eur(c.setupPerUser)}` : ''}{c.dmarcSetup ? `${c.setupPerUser ? ' + ' : ''}DMARC ${eur(c.dmarcSetup)}` : ''})</span><b>{eur(c.setup)}</b></div>}
        {!pakket && <div className="hint">Contracten: <b>Time &amp; Materials</b> (standaardcontract, tarief Level 1 en Level 2 support){c.lines.length ? <> + <b>Diensten</b> (Recurring Service met de losse diensten)</> : ''}. Excl. btw.</div>}
        {pakket && <div className="hint">Excl. btw · staffel {c.tier === 'small' ? '1-10' : c.tier === 'medium' ? '11-50' : '51-150'} gebruikers{c.countedUsers > cfg.users ? ` (minimaal ${c.countedUsers} gebruikers gerekend)` : ''}</div>}
        {pakket && <><div className="sm-kop" style={{ marginTop: 10 }}>Inbegrepen</div>
        {['org', 'user', 'server'].filter((k) => inbegrepen[k]).map((k) => (
          <div key={k} style={{ marginBottom: 6 }}><div className="hint" style={{ margin: 0 }}>{{ org: 'Per organisatie', user: 'Per gebruiker', server: 'Per server' }[k]}</div>
            {inbegrepen[k].map((x) => <div key={x} className="sm-incl"><CheckIcon size={14} style={{ verticalAlign: -2, color: 'var(--gr)' }} /> {x}</div>)}</div>))}
        {cfg.level !== 'none' && <div className="hint">Plus alles uit het Basis pakket.</div>}
        <div className="hint">After hours / emergency vallen buiten het contract en kies je bij tijd boeken (Soort werk).</div></>}
      </div>
    </div>);
}
