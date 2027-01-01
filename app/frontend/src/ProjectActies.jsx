// Acties bij projecten en projecttaken (v2.116.20): producten uit de voorraad op het project (of een taak, bijv. de oplevering), laten
// bestellen voor het project, en alle ticketacties (licenties, telefonie, abonnement/pakket, nieuwe medewerker met serveraccount,
// uit dienst) bij een projecttaak. Die lopen via één werkticket per taak (pr.taak.ticket); de tijd komt op de projecttaak.
import { useEffect, useState } from 'react';
import { Boxes, Briefcase, KeyRound, Package, PackageCheck, PackagePlus, Phone, Search, Server, ShoppingCart, Smartphone, Trash2, UserMinus, UserPlus, Wrench, ClipboardList } from 'lucide-react';
import { offerteAanvragen } from './Offertes.jsx';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { openTicket } from './store.jsx';
import { BestelVenster, eur } from './Voorraad.jsx';
import { fase } from './Bestelproces.jsx';
import { bestellingLoopt, geleverdMelden } from './BestelActies.jsx';
import { licentieAanvragen, telefonieAanvragen } from './Licenties.jsx';
import { abonnementWijzigen } from './Abonnementen.jsx';
import { nieuweGebruiker, uitDienst, useOmgevingen } from './TicketActies.jsx';

const naam = (p) => `${p.brand ? `${p.brand} ` : ''}${p.name}`;

/** Kaart in het project: producten op het project, bestellingen onderweg, product toevoegen of laten bestellen. */
export function ProjectProducten({ project, taken }) {
  const [d, setD] = useState(null);
  const laad = () => api('vr.project', { projectId: project.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, charges: [], orders: [], products: [] }));
  useEffect(() => { laad(); }, [project.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const open = async (taak = null) => { if (await openModal((close) => <ProductenVenster project={project} taken={taken} taak={taak} close={close} />, { wide: true })) laad(); };
  useEffect(() => {   // v2.143: knop 'Producten op dit project' bij een taak
    const h = (e) => { if (String(e.detail?.projectId) === String(project.id)) open(e.detail.taskId ? String(e.detail.taskId) : null); };
    window.addEventListener('jd-producten', h);
    return () => window.removeEventListener('jd-producten', h);
  }); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null;
  const onderweg = d.orders.filter(bestellingLoopt);
  const teLeveren = onderweg.filter((o) => o.toDeliver);
  const geleverd = async (ids) => { if (await geleverdMelden(ids)) laad(); };
  return (
    <div className="mg-kaart prd-producten">
      <div className="headrow" style={{ marginBottom: 6 }}>
        <h3 style={{ margin: 0 }}><span><Boxes size={17} />Producten en bestellingen</span></h3>
        {teLeveren.length > 1 && <Btn s v="p" icon={PackageCheck} onClick={() => geleverd(teLeveren.map((o) => o.id))}>Alles geleverd aan klant ({teLeveren.length})</Btn>}
        <Btn s icon={PackagePlus} onClick={() => open()}>Product / bestellen</Btn></div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.deliveryTicket?.id && <div className="hint" style={{ margin: '0 0 6px' }}>Hardware uit de offerte loopt via ticket{' '}
        <button type="button" className="linkknop" onClick={() => openTicket(d.deliveryTicket.id)}>{d.deliveryTicket.ticketNumber || d.deliveryTicket.title}</button>: bij binnenkomst komt het daarop en wordt het gefactureerd.</div>}
      {!d.charges.length && !onderweg.length && <div className="hint" style={{ margin: 0 }}>Nog geen producten op dit project. Zet hardware uit de voorraad op het project of een taak (bijv. de oplevering), of laat het bestellen: bij binnenkomst komt het hier vanzelf op.</div>}
      {onderweg.map((o) => { const f = fase(o); return (
        <div key={o.id} className={`bp-rij bp-${f}`} style={{ marginBottom: 5 }}>
          <div className="bp-hoofd"><div className="bp-r1"><b className="bp-naam">{o.qty}x {naam(o)}</b><span className={`bp-label bp-${f}`}>{o.stateLabel}</span>
            {o.late && <Chip k="r" title={o.late}>te laat</Chip>}
            {o.toDeliver && <Btn s icon={PackageCheck} onClick={() => geleverd([o.id])}>Geleverd aan klant</Btn>}
            {o.taskTitle && <Chip k="mu">taak {o.taskTitle}</Chip>}{o.viaQuote && <Chip k="b">uit de offerte</Chip>}{o.delivery?.code && <Chip k="b">track &amp; trace {o.delivery.code}</Chip>}</div></div></div>); })}
      {d.charges.length > 0 && <table style={{ width: '100%', marginTop: 6 }}><thead><tr><th>Product</th><th>Taak / ticket</th><th style={{ textAlign: 'right' }}>Aantal</th><th style={{ textAlign: 'right' }}>Bedrag</th><th>Datum</th><th /></tr></thead>
        <tbody>{d.charges.map((c) => <tr key={c.id}><td>{c.name}</td><td>{c.ticketId ? <button type="button" className="linkknop" onClick={() => openTicket(c.ticketId)}>leverticket {c.ticketNumber}</button> : (c.task || '-')}</td><td style={{ textAlign: 'right' }}>{c.qty}</td><td style={{ textAlign: 'right' }}>{eur(c.amount)}</td><td>{c.date.split('-').reverse().join('-')}</td>
          <td style={{ textAlign: 'right' }}>{c.billed ? <Chip k="mu">gefactureerd</Chip> : c.ticketId ? null : <Btn s icon={Trash2} title="Van het project (terug op voorraad)" onClick={async () => {
            const x = await ask(`${c.name} van het project halen? Het gaat terug op voorraad.`, 'Weghalen') && await act('vr.project.product.weg', { projectId: project.id, id: c.id }, { msg: 'Bijwerken...' });
            if (x) { if (x.stockError) toast(x.stockError, 'w'); laad(); }
          }} />}</td></tr>)}</tbody></table>}
    </div>);
}

function ProductenVenster({ project, taken, taak: taak0, close }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [taak, setTaak] = useState(taak0 ? String(taak0.id) : '');
  const [kies, setKies] = useState(null);
  const [gewijzigd, setGewijzigd] = useState(false);
  const [bestel, setBestel] = useState(null);
  useEffect(() => { api('vr.project', { projectId: project.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, products: [] })); }, [project.id]);
  if (!d) return <div style={{ minWidth: 480 }}><Loading text="Voorraad ophalen..." /></div>;
  const lijst = (d.products || []).filter((p) => !q || `${p.brand} ${p.name} ${p.model} ${p.sku}`.toLowerCase().includes(q.toLowerCase())).slice(0, 40);
  const tk = taken.find((t) => String(t.id) === taak);
  const toevoegen = async (force) => {
    const x = await act('vr.project.product', { projectId: project.id, taskId: taak ? +taak : null, productId: kies.p.id, qty: Math.max(1, parseInt(kies.qty, 10) || 1), force: !!force }, { msg: 'Product op het project zetten...' });
    if (x) { toast(`${naam(kies.p)} op het project gezet (${eur(x.amount)}).${x.stockError ? ` ${x.stockError}` : ''}`, x.stockError ? 'w' : 'g'); setKies(null); setGewijzigd(true); }
  };
  const bestellen = (p) => setBestel({ p });
  const doeBestellen = async (r) => {
    setBestel(null);
    const x = r && await act('vr.bestellen', { ...r, projectId: project.id, taskId: taak ? +taak : null, projectName: project.name, taskTitle: tk?.title || '', company: project.company }, { msg: 'Op de bestellijst zetten...' });
    if (x) { toast(`Op de bestellijst gezet voor project ${project.name}${tk ? ` (taak ${tk.title})` : ''}. Bij binnenkomst komt het vanzelf op het project.`, 'g'); setGewijzigd(true); }
  };
  if (bestel) return <div style={{ minWidth: 560 }}><BestelVenster p={bestel.p} standaard={q} project={project} close={doeBestellen} /></div>;
  return (<div style={{ minWidth: 560 }}>
    <h3 style={{ marginTop: 0, display: 'flex', gap: 8, alignItems: 'center' }}><Package size={18} />Product voor project {project.name}</h3>
    <label className="f">Bij welke taak hoort het? (optioneel, bijv. de oplevering)</label>
    <select value={taak} onChange={(e) => setTaak(e.target.value)}><option value="">Het project zelf</option>{taken.filter((t) => !t.done || String(t.id) === taak).map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select>
    <label className="f" style={{ marginTop: 10 }}>Zoek in de voorraad</label>
    <label className="bp-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setKies(null); }} placeholder="Merk, product of artikelnummer" /></label>
    <div className="list" style={{ maxHeight: 260, overflow: 'auto', marginTop: 6 }}>{lijst.map((p) => (
      <button type="button" key={p.id} className={`li ${kies?.p.id === p.id ? 'on' : ''}`} style={{ width: '100%', textAlign: 'left' }} onClick={() => setKies({ p, qty: 1 })}>
        <Package size={14} /><span className="m"><b>{naam(p)}</b> <span className="hint" style={{ margin: 0 }}>{eur(p.price)}</span></span>
        <Chip k={p.stock > 0 ? 'g' : 'o'}>{p.stock > 0 ? `${p.stock} op voorraad` : 'niet op voorraad'}</Chip></button>))}</div>
    {kies && <div className="row" style={{ gap: 10, alignItems: 'flex-end', marginTop: 8 }}>
      <div><label className="f">Aantal</label><input type="number" min={1} value={kies.qty} onChange={(e) => setKies({ ...kies, qty: e.target.value })} style={{ width: 90 }} /></div>
      {kies.p.stock >= (parseInt(kies.qty, 10) || 1)
        ? <Btn v="p" icon={PackagePlus} onClick={() => toevoegen(false)}>Op het project</Btn>
        : <><Btn v="p" icon={ShoppingCart} onClick={() => bestellen(kies.p)}>Laten bestellen</Btn><Btn onClick={() => toevoegen(true)}>Toch op het project</Btn></>}
    </div>}
    <div className="foot"><Btn icon={ShoppingCart} onClick={() => bestellen(null)}>Iets anders laten bestellen</Btn><button className="btn p" onClick={() => close(gewijzigd)}>Klaar</button></div>
  </div>);
}

/** Knop bij een projecttaak: alle acties die ook bij een ticket kunnen. */
export function TaakActiesKnop({ project, t, taken }) {
  const omg = useOmgevingen();
  const werkticket = async () => {
    const r = await act('pr.taak.ticket', { projectId: project.id, taskId: t.id }, { msg: 'Werkticket voor deze taak ophalen...' });
    if (r?.created) toast(`Werkticket ${r.ticket.number || ''} gemaakt bij deze taak (gekoppeld aan het project); de tijd komt op de taak.`, 'g');
    return r?.ticket || null;
  };
  const via = (fn) => async () => { const tk = await werkticket(); if (tk) await fn(tk); };
  const groepen = [
    ['Medewerkers', [
      [UserPlus, 'Nieuwe medewerker', 'Microsoft 365-account, licentie en serveraccount (Datto), zoals bij een ticket', via((tk) => nieuweGebruiker(tk, omg))],
      [Server, 'Serveraccount aanmaken', 'Active Directory-account op de domeincontroller van de klant via Datto RMM', via((tk) => nieuweGebruiker(tk, omg, { alleenServer: true }))],
      [UserMinus, 'Medewerker uit dienst', 'Blokkeren, postvak, licenties en serveraccount uitschakelen', via((tk) => uitDienst(tk, omg))]]],
    ['Klant wil iets afnemen', [
      [ClipboardList, 'Offerte aanvragen bij sales', 'Prijs nog afspreken: sales maakt de offerte (gekoppeld aan deze taak) en stuurt hem naar de klant, na akkoord regelt de app bestellen, contract en facturatie',
        () => offerteAanvragen({ projectId: project.id, projectName: project.name, taskId: t.id, taskTitle: t.title, companyId: project.companyId, company: project.company })],
      [KeyRound, 'Licentie aanvragen (Pax8)', '', via((tk) => licentieAanvragen(tk, 1))],
      [KeyRound, 'Licentie opzeggen (Pax8)', '', via((tk) => licentieAanvragen(tk, -1))],
      [Phone, 'Telefonie aanvragen (IPOne)', 'Vaste telefonie of mobiel, bijv. voor de oplevering', via((tk) => telefonieAanvragen(tk, 1))],
      [Phone, 'Telefonie opzeggen (IPOne)', '', via((tk) => telefonieAanvragen(tk, -1))],
      [Smartphone, 'Abonnement of pakket +/-', '', via((tk) => abonnementWijzigen(tk))],
      [PackagePlus, 'Voorraad / bestellen', 'Product uit de voorraad op deze taak, of laten bestellen voor deze taak',
        () => openModal((close) => <ProductenVenster project={project} taken={taken} taak={t} close={close} />, { wide: true })]]],
  ];
  const open = () => openModal((close) => (
    <div style={{ minWidth: 520 }}>
      <h3 style={{ marginTop: 0, display: 'flex', gap: 8, alignItems: 'center' }}><Wrench size={18} />Acties bij taak: {t.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Project {project.name}{project.company ? ` · ${project.company}` : ''}. Deze acties werken net als bij een ticket. Ze lopen via één werkticket per taak (gekoppeld aan het project); de tijd komt op deze projecttaak.</div>
      {groepen.map(([g, knoppen]) => <div key={g} style={{ marginTop: 10 }}><b className="hint" style={{ margin: 0, textTransform: 'uppercase', letterSpacing: '.04em', fontSize: 11 }}>{g}</b>
        <div className="btns" style={{ marginTop: 4 }}>{knoppen.map(([I, l, tip, fn]) => <Btn key={l} s icon={I} title={tip || undefined} onClick={() => { close(); fn(); }}>{l}</Btn>)}</div></div>)}
      <div className="foot"><Btn icon={Briefcase} onClick={async () => { const tk = await werkticket(); if (tk) { close(); window.dispatchEvent(new CustomEvent('jd-ticket', { detail: { id: tk.id } })); } }}>Werkticket openen (alle ticketacties)</Btn>
        <button className="btn" onClick={() => close()}>Sluiten</button></div>
    </div>), { wide: true });
  return <Btn s icon={Wrench} onClick={open} title="Licenties, telefonie, nieuwe medewerkers, serveraccounts en voorraad bij deze taak">Acties</Btn>;
}
