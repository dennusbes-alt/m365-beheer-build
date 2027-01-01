// Offerteaanvragen (v2.118): een medewerker vraagt vanuit een ticket of project een offerte aan bij sales; sales maakt hem, de directie
// stuurt hem naar de klant, de klant geeft akkoord en daarna gaat elke regel zijn eigen, factuurveilige weg (zie h_offerteaanvraag.py).
// Eén overzicht voor iedereen (Servicedesk > Offertes en Sales > Offerteaanvragen) met per aanvraag wie aan zet is.
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Ban, Check, CheckCircle2, ClipboardList, FileText, FolderPlus, Hourglass, MessageSquare, PackagePlus, Phone, Plus, RefreshCw, Send, ThumbsUp, Ticket, UserCheck, X, KeyRound, Package, PackageCheck, PackageX, ScrollText, Truck, Undo2 } from 'lucide-react';
import { act, api, lees } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Leeg, Loading, SearchBox, Vernieuw } from './ui.jsx';
import { OfferteRegels, eur, productVan } from './OfferteRegels.jsx';
import { doorgeven, openTicket } from './store.jsx';
import { Verzendingen, loopt, offerteVersturen } from './OfferteVerzend.jsx';
import { Levering } from './Pakbonnen.jsx';
import { historieTonen } from './BestelHistorie.jsx';
import { Filterbalk, KpiStrook, StatusPill } from './Rijk.jsx';
import { Meer } from './SalesWerk.jsx';
import { akkoordMelden, bestellingLoopt, bestellingStoppen, geleverdMelden } from './BestelActies.jsx';

// audit C10: 'wordt uitgevoerd' na 10 minuten nog niet klaar = vastgelopen (app gesloten of onverwachte fout); dan met de hand afronden
const blijftHangen = (o) => !!(o.execution?.busy && Date.now() - new Date(String(o.execution.at || '').replace(' ', 'T')).getTime() > 600000);

export const STAPPEN = [['aangevraagd', 'Aangevraagd'], ['in_behandeling', 'Sales maakt offerte'], ['verstuurd', 'Bij de klant'], ['afgerond', 'Akkoord: afgerond']];
const KLEUR = { aangevraagd: 'o', in_behandeling: '', verstuurd: '', in_uitvoering: 'g', afgerond: 'mu', afgewezen: 'r', ingetrokken: 'mu' };
const ONDERWERP = [['product', 'Producten / hardware'], ['licentie', 'Licenties'], ['abonnement', 'Abonnementen'], ['telefonie', 'Telefonie'],
  ['pakket', 'Beheerpakket'], ['arbeid', 'Arbeid'], ['anders', 'Iets anders']];
const SOORT = { P: 'product', M: 'licentie', A: 'abonnement', D: 'abonnement', T: 'telefonie', B: 'pakket', V: 'pakket', E: 'pakket', L: 'arbeid', S: 'eenmalig', X: 'eenmalig' };
export const soortRegel = (r) => SOORT[String(r.code || '').trim().slice(0, 1).toUpperCase()] || (r.periode === 'eenmalig' ? 'eenmalig' : 'abonnement');
const waar = (o) => (o.ticketNumber ? `Ticket ${o.ticketNumber}` : o.projectName ? `Project ${o.projectName}${o.taskTitle ? ` · ${o.taskTitle}` : ''}` : '');

// ---------------------------------------------------------------- aanvragen (iedereen, vanuit ticket of project)
export async function offerteAanvragen(t) {
  const r = await openModal((close) => <AanvraagVenster t={t} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('oa.nieuw', r, { msg: 'Offerte aanvragen bij sales...' });
  if (!x) return false;
  toast(`Offerte aangevraagd (${x.request.nr}). Sales heeft een melding${x.mailError ? '' : ' en een e-mail'} gekregen; je volgt de stand in het ticket en onder Servicedesk > Offertes.`, 'g');
  return x.request;
}

function AanvraagVenster({ t, close }) {
  const [v, setV] = useState({ title: '', need: '', subjects: [], wanted: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const wissel = (k) => setV({ ...v, subjects: v.subjects.includes(k) ? v.subjects.filter((x) => x !== k) : [...v.subjects, k] });
  const ok = v.title.trim().length >= 3 && v.need.trim().length >= 10;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ClipboardList size={18} />Offerte aanvragen bij sales</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number ? `Ticket ${t.number}` : t.projectName ? `Project ${t.projectName}` : ''}{t.taskTitle ? ` · taak ${t.taskTitle}` : ''} · {t.company}.
        Gebruik dit als de prijs eerst met de klant moet worden afgesproken. Weet je de prijs al en is de klant akkoord? Gebruik dan direct Voorraad / bestellen, Licentie of Telefonie.</div>
      <div className="oa-flow">{['Jij vraagt aan', 'Sales maakt de offerte', 'Klant akkoord', 'Bestellen, contract en facturatie gaan vanzelf goed'].map((s, i) => (
        <span key={s}>{i > 0 && <ArrowRight size={13} />}{s}</span>))}</div>
      <label className="f">Korte titel</label>
      <input autoFocus value={v.title} onChange={z('title')} placeholder="Bijv. Wifi kantoor 1e verdieping, of 1 Yealink-telefoon voor de receptie" style={{ width: '100%' }} />
      <label className="f">Waar gaat het over? (meer mag)</label>
      <div className="btns">{ONDERWERP.map(([k, l]) => <button key={k} type="button" className={`btn s${v.subjects.includes(k) ? ' p' : ''}`} onClick={() => wissel(k)}>{l}</button>)}</div>
      <label className="f">Wat is er nodig?</label>
      <textarea value={v.need} onChange={z('need')} rows={6} style={{ width: '100%' }}
        placeholder={'Wat, hoeveel, waar en voor wie. Bijv.:\n- 3 access points (kantoor 40 m2, 2 verdiepingen)\n- ophangen en inrichten, ca. 4 uur\n- extra licentie Business Premium voor de nieuwe collega'} />
      <label className="f">Gewenst klaar (optioneel)</label>
      <input type="date" value={v.wanted} onChange={z('wanted')} />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close({ ...v, title: v.title.trim(), need: v.need.trim(), ticketId: t.id || null, projectId: t.projectId || null,
          taskId: t.taskId || null, companyId: t.companyId, companyName: t.company || '', contactId: t.contactId || null, contactName: (typeof t.contact === 'object' ? t.contact?.name : t.contact) || t.contactName || '' })}>Aanvragen bij sales</button></div>
    </>);
}

// ---------------------------------------------------------------- stappenbalk
export function Stappen({ o }) {
  const stap = STAPPEN.findIndex(([k]) => k === (o.status === 'in_uitvoering' ? 'afgerond' : o.status));   // akkoord: alleen nog controleren als er iets misging
  if (stap < 0) return <div className="oa-stappen"><Chip k={KLEUR[o.status]}>{o.statusLabel}</Chip></div>;
  return (
    <div className="oa-stappen">{STAPPEN.map(([k, l], i) => (
      <span key={k} className={i < stap ? 'af' : i === stap ? 'nu' : ''}>{i < stap ? <Check size={12} /> : <b>{i + 1}</b>}{l}</span>))}</div>);
}

// ---------------------------------------------------------------- per ticket of project: alles wat de klant afneemt
export function AfnameKaart({ t, project, onActie, verbergLeeg }) {
  const [d, setD] = useState(null);
  const laad = () => api('oa.afname', project ? { projectId: project.id } : { ticketId: t.id }, { quiet: true }).then(setD).catch((e) => setD({ offers: [], orders: [], licenses: [], error: e.message }));
  useEffect(() => { laad(); }, [t?.id, project?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const bron = project ? { projectId: project.id, projectName: project.name, companyId: project.companyId, company: project.company, taskId: project.taskId, taskTitle: project.taskTitle } : t;
  const aanvragen = async () => { if (await offerteAanvragen(bron)) { laad(); if (onActie) onActie(); } };
  const leeg = d && !d.error && !d.offers.length && !d.orders.length && !d.licenses.length;
  const klaarMet = (gelukt) => { if (gelukt) { laad(); if (onActie) onActie(); } };
  const teLeveren = d ? d.orders.filter((x) => x.toDeliver) : [];
  const bij = { ticketId: project ? null : t?.id };   // vanuit een ticket: de app zet het in de registratie van dat ticket
  const lopend = d ? d.orders.filter(bestellingLoopt).length + d.licenses.filter((x) => x.status !== 'afgerond').length
    + d.offers.filter((o) => !['afgerond', 'afgewezen', 'ingetrokken'].includes(o.status)).length : 0;
  // v2.156: in het ticketvenster staat 'nog niets' al in de strook bovenaan en de knoppen onder Acties > Klant wil iets afnemen
  if (verbergLeeg && (!d || leeg)) return null;
  return (
    <Card title={leeg || !d ? 'Klant wil iets afnemen' : `Loopt buiten dit ${project ? 'project' : 'ticket'}: bestellingen, offertes en licenties`} icon={PackagePlus}
      className={lopend ? 'oa-lopend' : ''}
      right={<div className="btns">{lopend > 0 && <Chip k="o">{lopend} lopend</Chip>}
        {teLeveren.length > 1 && <Btn s v="p" icon={PackageCheck} onClick={async () => klaarMet(await geleverdMelden(teLeveren.map((x) => x.id), bij))} title={teLeveren.map((x) => x.what).join(', ')}>Alles geleverd aan klant ({teLeveren.length})</Btn>}<Btn s icon={ClipboardList} onClick={aanvragen}>Offerte aanvragen</Btn></div>}>
      {lopend > 0 ? <div className="hint" style={{ marginTop: 0 }}>Dit loopt nog buiten {project ? 'het project' : 'het ticket'} om; hieronder de stand en wie aan zet is.</div> :
      <div className="hint" style={{ marginTop: 0 }}>Prijs nog afspreken of een grotere klus? <b>Offerte aanvragen</b>: sales maakt de offerte, stuurt hem naar de klant en na akkoord
        van de klant regelt de app bestellen, contract en facturatie. Prijs bekend en klant akkoord? {project ? 'Zet producten via Voorraad op het project' : 'Gebruik Voorraad / bestellen, Licentie of Telefonie bij Acties'}.</div>}
      {!d ? <Loading text="Ophalen..." /> : d.error ? <Msg kind="warn">Dit kon niet worden opgehaald: {d.error} <button type="button" className="linkknop" onClick={laad}>Opnieuw</button></Msg> : leeg ? <div className="hint">Nog niets aangevraagd of besteld voor {project ? 'dit project' : 'dit ticket'}.</div> : (
        <div className="oa-afname">
          {d.offers.map((o) => (
            <button key={o.id} type="button" className="oa-regel" onClick={() => naarOfferte(o.id)} title="Openen in het overzicht">
              <FileText size={15} /><span className="oa-wat"><b>Offerte {o.nr}</b> {o.title}<small>{o.next?.text || o.statusLabel}</small></span>
              <Chip k={KLEUR[o.status]}>{o.statusLabel}</Chip></button>))}
          {d.orders.map((x) => (
            <div key={x.id} className="oa-regel"><PackagePlus size={15} /><span className="oa-wat"><b>{x.what}</b>{x.quote ? ` · offerte ${x.quote}` : ''}
              <small>{[x.at && `aangevraagd ${x.at}${x.by ? ` door ${x.by}` : ''}`,
                x.orderedAt && `besteld ${x.orderedAt}${x.orderedBy ? ` door ${x.orderedBy}` : ''}${x.supplier ? ` bij ${x.supplier}` : ''}`,
                x.po && `inkooporder ${x.po}`, x.supplierRef && `kenmerk ${x.supplierRef}`,
                x.status === 'besteld' && x.expected && `verwacht ${x.expected}`,
                x.receivedAt && `binnen ${x.receivedAt}${x.receivedBy ? ` (${x.receivedBy})` : ''}`,
                x.deliveredAt && `geleverd aan de klant ${x.deliveredAt}${x.deliveredBy ? ` (${x.deliveredBy})` : ''}`,
                x.wanted && !x.deliveredAt && `klant wil het op ${x.wanted}`, x.responsible && `verantwoordelijk: ${x.responsible}`].filter(Boolean).join(' · ')}</small>
              {x.late && <small style={{ color: 'var(--rd)' }}>Te laat: {x.late}</small>}
              {x.deviations?.map((a) => <small key={a} style={{ color: 'var(--rd)' }}>Afwijking: {a}</small>)}
              {x.reason && <small>Reden: {x.reason}</small>}
              {x.status === 'besteld' && (x.delivery || !project) && <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 2 }}>
                {x.delivery && <Levering d={x.delivery} />}
                {!x.delivery?.code && <Btn s icon={Truck} onClick={async () => { if (await ttInvullen(x)) { laad(); if (onActie) onActie(); } }}>{x.delivery ? 'Track & trace aanvullen' : 'Track & trace invullen'}</Btn>}</span>}
              {x.note && <small>Opmerking: {x.note}</small>}
              <small>{x.next ? `Volgende stap: ${x.next}` : x.status === 'binnen' ? (x.charged ? 'Staat op het ' + (project ? 'project' : 'ticket') + ' en wordt gefactureerd' : 'Op voorraad') : ''}{x.price != null ? ` · offerteprijs ${eur(x.price)}` : ''}
                {x.history?.length > 0 && <>{' · '}<button type="button" className="linkknop" onClick={() => historieTonen(x.what, x.history)} title="Wat er met deze bestelling gebeurde, wanneer en door wie">Historie</button></>}</small></span>
              {x.approval === 'wacht' && x.status === 'open' && <Btn s icon={ThumbsUp} onClick={async () => klaarMet(await akkoordMelden(x, bij))}>Klant akkoord?</Btn>}
              {x.toDeliver && <Btn s v="p" icon={PackageCheck} onClick={async () => klaarMet(await geleverdMelden([x.id], bij))}>Geleverd aan klant</Btn>}
              <Chip k={x.color || (x.status === 'binnen' ? 'g' : x.status === 'open' ? 'o' : '')}>{x.statusLabel}</Chip>
              <Meer s label="" items={[
                x.canDeliver && !x.toDeliver && ['Geleverd aan klant', PackageCheck, async () => klaarMet(await geleverdMelden([x.id], bij))],
                x.status === 'binnen' && x.deliveredAt && ['Toch nog niet geleverd', Undo2, async () => klaarMet(await geleverdMelden([x.id], { ...bij, undo: true })), { uitleg: 'Kan zolang het niet gefactureerd is' }],
                ['binnen', 'beschadigd'].includes(x.status) && ['Retour', Undo2, async () => klaarMet(await bestellingStoppen(x, 'retour', bij)), { uitleg: 'Naar de leverancier of terug op onze voorraad' }],
                ['besteld', 'binnen'].includes(x.status) && ['Beschadigd', PackageX, async () => klaarMet(await bestellingStoppen(x, 'beschadigd', bij))],
                ['open', 'besteld'].includes(x.status) && ['Bestelling annuleren', Ban, async () => klaarMet(await bestellingStoppen(x, 'geannuleerd', bij)), { gevaar: true }],
              ]} /></div>))}
          {d.licenses.map((x) => (
            <div key={x.id} className="oa-regel">{/telefonie/i.test(x.what) ? <Phone size={15} /> : <KeyRound size={15} />}<span className="oa-wat"><b>{x.what}</b>{x.offer ? ` · offerte ${x.offer}` : ''}
              <small>{x.status === 'afgerond' ? 'Op het contract en bij de abonnementswijzigingen voor Exact' : 'De directie bestelt en zet het op het contract'}</small></span>
              <Chip k={x.status === 'afgerond' ? 'g' : 'o'}>{x.statusLabel}</Chip></div>))}
        </div>)}
    </Card>);
}

// In één oogopslag: contract van het ticket, producten erop, bestellingen, licenties/abonnementen en offertes (ja of nee).
export function AfnameStrip({ t, gen }) {
  const [d, setD] = useState(null);
  useEffect(() => { if (t?.id) api('oa.afname', { ticketId: t.id }, { quiet: true }).then(setD).catch(() => setD(null)); }, [t?.id, gen]);
  if (!d) return null;
  const lic = d.licenses.filter((x) => !/telefonie/i.test(x.what));
  const tel = d.licenses.filter((x) => /telefonie/i.test(x.what));
  const licTekst = (l) => l.map((x) => `${x.what.replace(/^[^:]*:\s*/, '')} (${x.status === 'afgerond' ? 'op het contract, maandelijks' : x.status === 'opgepakt' ? 'opgepakt' : 'aangevraagd'})`).join(', ');
  const lopendeOrders = d.orders.filter(bestellingLoopt);
  const offertes = d.offers.filter((o) => !['afgewezen', 'ingetrokken'].includes(o.status));
  const c = d.contract;
  const regels = [
    [ScrollText, 'Contract', c ? `${c.name || 'contract'}${c.type ? ` (${c.type})` : ''}` : d.contract === null ? 'geen (uurtje factuurtje)' : '', c ? (c.fixed ? 'b' : 'g') : ''],
    [Package, 'Producten', d.charges?.length ? d.charges.map((x) => x.what + (x.billed ? ' (gefactureerd)' : '')).join(', ') : d.charges ? 'geen' : '', d.charges?.length ? 'g' : ''],
    [Truck, 'Bestelling', lopendeOrders.length ? lopendeOrders.map((x) => `${x.what} (${x.statusLabel.toLowerCase()}${x.status === 'besteld'
      ? (x.delivery?.code || x.delivery?.url ? ` · ${[x.delivery.carrier, x.delivery.code].filter(Boolean).join(' ') || 'track & trace'}` : ' · nog geen track & trace') : ''})`).join(', ')
      : d.orders.length ? (d.orders.some((x) => x.status === 'binnen') ? 'alles binnen en geleverd' : 'loopt niet meer') : 'geen', lopendeOrders.length ? 'o' : d.orders.length ? 'g' : '', lopendeOrders.find((x) => x.delivery?.url)?.delivery.url],
    [KeyRound, 'Licentie / abonnement', lic.length ? licTekst(lic) : 'geen', lic.some((x) => x.status !== 'afgerond') ? 'o' : lic.length ? 'g' : ''],
    ...(tel.length ? [[Phone, 'Telefonie', licTekst(tel), tel.some((x) => x.status !== 'afgerond') ? 'o' : 'g']] : []),
    [FileText, 'Offerte', offertes.length ? offertes.map((o) => `${o.nr} (${o.statusLabel.toLowerCase()})`).join(', ') : 'geen', offertes.length ? 'b' : ''],
  ].filter((r) => r[2]);
  return (
    <div className="oa-samen">{regels.map(([Icoon, l, v, k, url]) => {
      const inhoud = <><i><Icoon size={15} /></i><span><small>{l}</small><b>{v}</b></span></>;
      return url
        ? <button type="button" key={l} className={'oa-samen-r klik ' + (k || 'leeg')} title={`${l}: ${v}. Klik om de zending te volgen.`} onClick={() => act('open.url', { url }, { nobusy: true, quiet: true })}>{inhoud}</button>
        : <div key={l} className={'oa-samen-r ' + (k || 'leeg')} title={`${l}: ${v}`}>{inhoud}</div>;
    })}</div>);
}

// v2.124.11: track & trace met de hand bij een bestelling (als de verzendmail niet vanzelf binnenkwam)
async function ttInvullen(x) {
  return openModal((close) => <TtVenster x={x} close={close} />);
}
function TtVenster({ x, close }) {
  const [v, setV] = useState({ code: '', carrier: '', url: '', postcode: '' });
  const zet = (k) => (e) => setV((o) => ({ ...o, [k]: e.target.value }));
  const ok = v.code.trim().length >= 6 || /^https?:\/\//.test(v.url.trim());
  const opslaan = async () => { const r = await act('vr.tt.zet', { orderId: x.id, ...v }, { msg: 'Track & trace opslaan...' }); if (r) { toast('Track & trace staat bij de bestelling.', 'g'); close(r); } };
  return (<>
    <h3><Truck size={18} /> Track &amp; trace</h3>
    <div className="hint" style={{ marginTop: 0 }}>{x.what}. Komt de verzendmail van de leverancier binnen, dan vult de app dit ook vanzelf aan.</div>
    <label className="f">Track &amp; trace-code</label>
    <input value={v.code} onChange={zet('code')} placeholder="bijv. 3SABCD1234567" autoFocus style={{ width: '100%' }} />
    <label className="f">Vervoerder</label>
    <select value={v.carrier} onChange={zet('carrier')} style={{ width: '100%' }}><option value="">Weet ik niet / staat in de link</option>
      {['PostNL', 'DHL', 'DPD', 'UPS', 'GLS', 'FedEx', 'TNT', 'Budbee', 'Trunkrs'].map((c) => <option key={c}>{c}</option>)}</select>
    {v.carrier === 'PostNL' && <><label className="f">Postcode van het afleveradres (voor de PostNL-link)</label>
      <input value={v.postcode} onChange={zet('postcode')} placeholder="1234AB" style={{ width: '100%' }} /></>}
    <label className="f">Volglink (optioneel)</label>
    <input value={v.url} onChange={zet('url')} placeholder="https://..." style={{ width: '100%' }} />
    <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" disabled={!ok} onClick={opslaan}>Opslaan</button></div>
  </>);
}

export function naarOfferte(id) {
  doorgeven.offerte = id;
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'offertes' } }));
}

// ---------------------------------------------------------------- overzicht
// v2.161: één tellerstrook (filtert de lijst) in plaats van tegels + pillen; de aanvragen als tabel. Het detailvak ernaast is ongewijzigd.
const PILL = { aangevraagd: 'o', in_behandeling: 'b', verstuurd: 'o', in_uitvoering: 'g', afgerond: 'mu', afgewezen: 'r', ingetrokken: 'mu' };
const FILTERS = {
  mij: (o, open_) => o.myAction && open_(o), mijn: (o) => o.mine, sales: (o) => ['aangevraagd', 'in_behandeling'].includes(o.status),
  klant: (o) => o.status === 'verstuurd', uitvoering: (o) => o.status === 'in_uitvoering', open: (o, open_) => open_(o), alle: () => true,
};
const FILTER_NAAM = { mij: 'aan jou', mijn: 'mijn aanvragen', sales: 'bij sales', klant: 'bij de klant', uitvoering: 'uitvoering controleren', open: 'alle open', alle: 'alles' };
export default function Offertes({ sales = false }) {
  const [d, setD] = useState(null);
  const [filter, setFilter] = useState(null);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(() => { const x = doorgeven.offerte; doorgeven.offerte = null; return x || null; });
  const laad = (fresh) => lees('oa.lijst', { fresh: !!fresh }, setD).catch((e) => setD({ error: e.message, requests: [], counts: {} }));
  useEffect(() => { laad(false); const t = setInterval(() => laad(true), 60000); return () => clearInterval(t); }, []);
  useEffect(() => { const naar = () => { if (doorgeven.offerte) { setOpen(doorgeven.offerte); doorgeven.offerte = null; } }; window.addEventListener('jd-naar', naar); return () => window.removeEventListener('jd-naar', naar); }, []);
  if (!d) return <Loading text="Offerteaanvragen ophalen..." />;
  const standaard = d.myActions ? 'mij' : sales ? 'open' : 'mijn';
  const f = filter || standaard;
  const open_ = (o) => !['afgerond', 'afgewezen', 'ingetrokken'].includes(o.status);
  const ql = q.trim().toLowerCase();
  const lijst = d.requests.filter((o) => FILTERS[f](o, open_)
    && (!ql || `${o.nr} ${o.title} ${o.company} ${o.ticketNumber || ''} ${o.projectName || ''} ${o.by}`.toLowerCase().includes(ql)));
  const gekozen = open && d.requests.find((o) => o.id === open);
  const tel = d.counts || {};
  const nSales = (tel.aangevraagd || 0) + (tel.in_behandeling || 0);
  const nOpen = d.requests.filter(open_).length;
  const nMijn = d.requests.filter((o) => o.mine).length;
  const stapNr = (o) => Math.max(0, STAPPEN.findIndex(([k]) => k === (o.status === 'in_uitvoering' ? 'afgerond' : o.status)));
  const kies = (k) => setFilter(k === f && k !== standaard ? standaard : k);   // nog een klik = terug naar de standaardweergave
  const it = (key, l, n, extra) => ({ key, l, n, stil: !n, on: f === key, onClick: () => kies(key), ...extra });
  const items = [
    it('mij', 'Aan jou', d.myActions || 0, { k: d.myActions ? 'r' : 'g', s: d.myActions ? 'jij bent aan zet' : 'niets voor jou', title: 'Klik: alleen aanvragen waar jij aan zet bent' }),
    it('mijn', 'Mijn aanvragen', nMijn, { title: 'Klik: de aanvragen die jij deed' }),
    it('sales', 'Bij sales', nSales, { k: 'b', s: 'offerte maken en versturen', groep: true, title: 'Klik: aanvragen waar sales een offerte voor maakt' }),
    it('klant', 'Bij de klant', tel.verstuurd || 0, { k: 'o', s: 'wacht op akkoord', title: 'Klik: offertes die bij de klant liggen' }),
    it('uitvoering', 'Uitvoering controleren', tel.in_uitvoering || 0, { k: 'r', s: 'akkoord, iets ging mis', title: 'Klik: akkoord gegeven, maar de uitvoering moet nagekeken worden' }),
    it('open', 'Alle open', nOpen, { groep: true, title: 'Klik: alle open aanvragen' }),
    it('alle', 'Alles', d.requests.length, { title: 'Klik: alle aanvragen, ook afgerond' }),
  ];
  const openRij = (o) => setOpen(o.id === open ? null : o.id);
  return (
    <div className="oa oa-nieuw">
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <KpiStrook className="oa-strook" label="Offerteaanvragen in cijfers" items={items} />
      <Filterbalk className="oa-werkbalk" label="Offerteaanvragen zoeken" rechts={<>
        <span className="oa-teller">{lijst.length} {lijst.length === 1 ? 'aanvraag' : 'aanvragen'} · {FILTER_NAAM[f]}</span>
        <Vernieuw s label="" title="Vernieuwen" onClick={() => laad(true)} />
      </>}>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek op nummer, klant, ticket of titel..." />
      </Filterbalk>
      <div className={`oa-split${gekozen ? ' met' : ''}`}>
        <div className="oa-lijst">
          {!lijst.length ? (ql ? <Leeg klein icon={ClipboardList} titel={`Geen aanvraag gevonden voor '${q.trim()}'`}><Btn s onClick={() => setQ('')}>Zoekterm wissen</Btn></Leeg>
            : <Leeg klein icon={ClipboardList} titel={f === 'mij' ? 'Er wacht niets op jou' : 'Geen aanvragen'} uitleg="Een offerte vraag je aan vanuit een ticket (Klant wil iets afnemen) of een project. Sales ziet hem dan hier.">
              {f !== 'alle' && d.requests.length > 0 && <Btn s onClick={() => setFilter('alle')}>Alles tonen ({d.requests.length})</Btn>}</Leeg>)
            : (
              <div className="kt-wrap">
                <table className="kt oa-tabel" aria-label="Offerteaanvragen">
                  <colgroup><col style={{ width: 108 }} /><col /><col style={{ width: '18%' }} /><col style={{ width: '12%' }} /><col style={{ width: 190 }} /><col style={{ width: 120 }} /></colgroup>
                  <thead><tr><th>Nummer</th><th>Aanvraag</th><th>Klant</th><th>Aanvrager</th><th>Status</th><th className="kt-num">Bedrag</th></tr></thead>
                  <tbody>{lijst.map((o) => {
                    const bedrag = [o.totals.eenmalig > 0 && eur(o.totals.eenmalig), o.totals.maand > 0 && `${eur(o.totals.maand)} p/m`].filter(Boolean).join(' + ');
                    const stap = open_(o) ? `Stap ${stapNr(o) + 1} van ${STAPPEN.length}: ${STAPPEN[stapNr(o)][1]}` : o.statusLabel;
                    return (
                      <tr key={o.id} className={`klik${o.id === open ? ' kt-focus' : ''}`} tabIndex={0} aria-selected={o.id === open}
                        onClick={() => openRij(o)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openRij(o); } }}>
                        <td><span className="oa-nr">{o.nr}</span></td>
                        <td><div className="kt-hoofd"><b title={o.title}>{o.title}</b>
                          {open_(o) && o.next?.text && <span className={`kt-sub oa-volgende${o.myAction ? ' oa-jij' : ''}`} title={o.next.text}>{o.myAction ? <UserCheck size={12} /> : <Hourglass size={12} />}{o.myAction ? 'Jij: ' : ''}{o.next.text}</span>}</div></td>
                        <td><div className="kt-hoofd"><span>{o.company}</span>
                          {o.ticketId ? <button type="button" className="linkknop kt-ticket" title="Ticket openen" onClick={(e) => { e.stopPropagation(); openTicket(o.ticketId); }}><Ticket size={12} />{o.ticketNumber || 'Ticket'}</button>
                            : waar(o) ? <span className="kt-sub" title={waar(o)}>{waar(o)}</span> : null}</div></td>
                        <td><span className="kt-sub oa-door" title={`Aangevraagd door ${o.by}`}>{o.by}</span></td>
                        <td><StatusPill k={PILL[o.status] || 'gb'} title={stap}>{o.statusLabel}</StatusPill></td>
                        <td className="kt-num">{bedrag ? <b>{bedrag}</b> : <span className="kt-sub">nog geen bedrag</span>}</td>
                      </tr>);
                  })}</tbody>
                </table>
              </div>)}
        </div>
        {gekozen && <OfferteDetail key={gekozen.id} o={gekozen} d={d} onWijzig={() => laad(true)} sluit={() => setOpen(null)} />}
      </div>
    </div>);
}

// ---------------------------------------------------------------- bewaarkopie (v2.139)
// Wat je invult en nog niet opsloeg, staat meteen op deze computer: ander scherm, update of herstart = gewoon verder waar je was.
const kopieSleutel = (id) => `oa.kopie.${id}`;
const standVan = (o) => `${o.quote?.rev || 0}|${o.quote?.savedAt || ''}`;
function leesKopie(o) {
  try { const k = JSON.parse(localStorage.getItem(kopieSleutel(o.id)) || 'null'); return k && k.stand === standVan(o) ? k : null; } catch { return null; }
}
const zetKopie = (o, w) => { try { if (w) localStorage.setItem(kopieSleutel(o.id), JSON.stringify({ ...w, stand: standVan(o) })); else localStorage.removeItem(kopieSleutel(o.id)); } catch { /* geen opslag */ } };

// ---------------------------------------------------------------- detail met de acties van de stap
// v2.141.1: wie de offerte maakt aanpassen: overdragen aan een collega van sales of terugzetten naar open (per ongeluk opgepakt)
function SalesWie({ o, d, doe }) {
  const [open, setOpen] = useState(false);
  const [mensen, setMensen] = useState(null);
  const kan = d.canSales && ['aangevraagd', 'in_behandeling', 'verstuurd'].includes(o.status);
  useEffect(() => { if (open && !mensen) api('oa.sales.mensen', {}, { quiet: true }).then((x) => setMensen(x.people || [])).catch((e) => { setOpen(false); toast(e.message, 'e'); }); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const naar = async (to, ok) => { if (await doe('oa.overdragen', { to }, to === 'open' ? 'Terugzetten...' : 'Overdragen...', ok)) setOpen(false); };
  if (!open) return <span className="oa-wie"><b>{o.salesBy || (o.status === 'aangevraagd' ? 'Nog niemand' : '-')}</b>
    {kan && <button type="button" className="linkknop" onClick={() => setOpen(true)}>{o.salesBy ? 'Wijzigen' : 'Toewijzen'}</button>}</span>;
  return (
    <div className="oa-wie-kies">
      {!mensen ? <Loading text="Collega's ophalen..." /> : <>
        {mensen.filter((m) => m.name !== o.salesBy).map((m) => <Btn s key={m.id} icon={UserCheck} onClick={() => naar(m.id, `Overgedragen aan ${m.name}: die krijgt een e-mail.`)}>{m.name}</Btn>)}
        {o.status === 'in_behandeling' && <Btn s icon={RefreshCw} title="Terug naar de lijst met nieuwe aanvragen; wat al is ingevuld blijft bewaard" onClick={() => naar('open', 'Teruggezet: de aanvraag staat weer open om op te pakken.')}>Terugzetten naar open</Btn>}
        {mensen.length === 0 && <small>Geen andere collega's van sales gevonden.</small>}
      </>}
      <button type="button" className="linkknop" onClick={() => setOpen(false)}>Annuleren</button>
    </div>);
}

export function OfferteDetail({ o, d, onWijzig, sluit }) {
  const [kopie, setKopie] = useState(() => (d.canSales ? leesKopie(o) : null));
  const [regels, setRegels] = useState(kopie?.regels || o.quote?.regels || []);
  const [tarieven, setTarieven] = useState(kopie?.tarieven || o.quote?.tarieven || {});
  const [labour, setLabour] = useState(kopie ? kopie.labour || '' : o.quote?.labour || '');
  const [intro, setIntro] = useState(kopie ? kopie.intro || '' : o.quote?.intro || '');
  const [vraag, setVraag] = useState(null);   // {soort, tekst}: reden/notitie inline (een tweede venster zou dit sluiten)
  const [bericht, setBericht] = useState('');
  const [uitkomst, setUitkomst] = useState(o.execution && !o.execution.busy ? o.execution : null);
  // Na weigering door de klant (geen lopende verzending meer) mag sales de offerte aanpassen en opnieuw versturen
  const bewerk = d.canSales && !o.execution && (['aangevraagd', 'in_behandeling'].includes(o.status) || (o.status === 'verstuurd' && !o.signed && !(o.sends || []).some(loopt)));
  const invoer = { regels, labour, intro, tarieven };
  const verstuurd = useRef('');   // wat er het laatst is opgeslagen
  const vanServer = () => { setRegels(o.quote?.regels || []); setTarieven(o.quote?.tarieven || {}); setLabour(o.quote?.labour || ''); setIntro(o.quote?.intro || ''); setKopie(null); };
  const gewijzigd = bewerk && (JSON.stringify(regels) !== JSON.stringify(o.quote?.regels || []) || labour !== (o.quote?.labour || '') || intro !== (o.quote?.intro || '')
    || JSON.stringify(tarieven) !== JSON.stringify(o.quote?.tarieven || {}));
  // Na opslaan/indienen bewaart de server de regels opgeschoond: dan de eigen invoer gelijkzetten met wat er echt staat. Staat er iets wat nog
  // niet is opgeslagen (v2.139: bijv. ingevuld voor 'Oppakken'), dan blijft dat altijd staan.
  useEffect(() => {
    if (gewijzigd && JSON.stringify(invoer) !== verstuurd.current) return;
    verstuurd.current = '';
    vanServer();
  }, [o.quote?.savedAt, o.quote?.rev, o.status]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (gewijzigd) zetKopie(o, invoer); else if (bewerk) zetKopie(o, null);
  }, [JSON.stringify(invoer), gewijzigd, bewerk]); // eslint-disable-line react-hooks/exhaustive-deps
  const heeftArbeid = regels.some((r) => soortRegel(r) === 'arbeid' && String(r.naam || '').trim());
  const doe = async (naam, body, msg, ok) => { const x = await act(naam, { id: o.id, ...body }, { msg }); if (x) { if (ok) toast(ok, 'g'); onWijzig(); } return x; };
  const bewaar = async (naam, msg, ok) => {   // opslaan of oppakken: in beide gevallen gaat mee wat er nu in beeld staat
    const was = verstuurd.current;
    verstuurd.current = JSON.stringify(invoer);
    const x = await doe(naam, gewijzigd || naam === 'oa.opslaan' ? invoer : {}, msg, ok);
    if (!x) verstuurd.current = was;
    return x;
  };
  const opslaan = () => bewaar('oa.opslaan', 'Offerte opslaan...', 'Offerte opgeslagen.');
  const oppakken = () => bewaar('oa.oppakken', 'Oppakken...', `Opgepakt${gewijzigd ? ' en wat je al invulde is opgeslagen' : ''}: de aanvrager krijgt bericht. Er staat ook een kans in de pipeline.`);
  // v2.140: in één keer naar de klant; nog niet opgepakt of opgeslagen gaat vanzelf mee. Geeft de bewaarde offerte, of null als er nog iets ontbreekt.
  const klaarmaken = async () => {
    const leeg = regels.filter((r) => String(r.naam || '').trim() && !['arbeid', 'pakket'].includes(soortRegel(r)) && !Number(r.prijs)).map((r) => r.naam);
    if (leeg.length) { toast(`Vul eerst de prijs in bij: ${leeg.slice(0, 5).join(', ')}.`, 'e'); return null; }
    if (heeftArbeid && !labour) { toast('Kies bij Arbeid eerst vaste prijs of nacalculatie.', 'e'); return null; }
    if (o.status !== 'aangevraagd' && !gewijzigd) return o;
    const x = await (o.status === 'aangevraagd' ? oppakken() : opslaan());
    return x ? x.request : null;
  };
  const naarKlant = async () => { const x = await klaarmaken(); if (x && await offerteVersturen(x)) onWijzig(); };
  const reactie = async (ok, tekst, wie) => {
    const x = await doe('oa.reactie', { ok, note: tekst || '', who: wie || '' }, ok ? 'Akkoord vastleggen en uitvoeren...' : 'Vastleggen...');
    setVraag(null);
    if (x && ok) { setUitkomst({ steps: x.steps, errors: x.errors }); toast(x.errors?.length ? 'Uitgevoerd, maar niet alles lukte: zie de uitkomst.' : 'Akkoord: alles is in gang gezet.', x.errors?.length ? 'e' : 'g'); }
  };
  const t = o.totals || {};
  const bijAkkoord = gevolgen(regels, labour);
  return (
    <div className="card oa-detail">
      <h3><FileText size={18} /><span style={{ flex: 1 }}>{o.nr} · {o.title}</span><button type="button" className="ib" title="Sluiten" onClick={sluit}><X size={16} /></button></h3>
      <Stappen o={o} />
      {o.next?.text && !['afgerond', 'afgewezen', 'ingetrokken'].includes(o.status) && (
        <div className={`oa-nu${o.myAction ? ' jij' : ''}`}><ArrowRight size={15} /> {o.myAction ? <b>Jij bent aan zet: </b> : 'Nu: '}{o.next.text}</div>)}
      {o.rejected && o.status === 'in_behandeling' && <Msg kind="warn">Opmerking van de directie: {o.rejected}</Msg>}
      <div className="oa-gegevens">
        <div><small>Klant</small><b>{o.company}</b></div>
        <div><small>Gekoppeld aan</small>{o.ticketId ? <a href="#" onClick={(e) => { e.preventDefault(); openTicket(o.ticketId); }}>{waar(o)}</a> : <b>{waar(o)}</b>}</div>
        <div><small>Aanvrager</small><b>{o.by}</b></div>
        <div><small>Sales</small><SalesWie o={o} d={d} doe={doe} /></div>
        {o.wanted && <div><small>Gewenst</small><b>{o.wanted.split('-').reverse().join('-')}</b></div>}
      </div>
      <div className="oa-vraag"><small>Wat is er nodig</small><div>{o.need}</div>{o.subjects?.length > 0 && <div className="btns" style={{ marginTop: 4 }}>{o.subjects.map((s) => <Chip key={s} k="mu">{(ONDERWERP.find(([k]) => k === s) || [s, s])[1]}</Chip>)}</div>}</div>

      {(bewerk || regels.length > 0) && <>
        <h4 className="oa-kop">Offerte</h4>
        {bewerk && kopie && gewijzigd && <Msg kind="info">Je was hier nog niet klaar: wat je eerder invulde en niet opsloeg staat er weer. <button type="button" className="linkknop" onClick={() => { zetKopie(o, null); vanServer(); }}>Toch weggooien</button></Msg>}
        {bewerk ? <>
          <label className="f">Inleiding op de offerte (optioneel)</label>
          <textarea rows={2} value={intro} onChange={(e) => setIntro(e.target.value)} style={{ width: '100%' }} placeholder="Bijv. Naar aanleiding van uw vraag bieden wij het volgende aan." />
          <OfferteRegels v={{ offerte: { regels, tarieven } }} setV={(w) => { setRegels(w.offerte?.regels || []); setTarieven(w.offerte?.tarieven || {}); }} />
        </> : <OfferteAlleenLezen regels={regels} />}
        {heeftArbeid && <div className="oa-arbeid">
          <b>Arbeid:</b>
          {[['vast', 'Vaste prijs', 'De klant betaalt het bedrag in de offerte. De app maakt een vaste prijs-contract met mijlpaal; de uren op het ticket/project worden niet nog eens gefactureerd.'],
            ['nacalculatie', 'Nacalculatie', 'De uren in de offerte zijn een schatting. Het ticket/project komt op het Time & Materials-contract; Facturatie factureert de werkelijk geboekte uren.']].map(([k, l, u]) => (
            <label key={k} className={`oa-keuze${labour === k ? ' on' : ''}`}><input type="radio" disabled={!bewerk} checked={labour === k} onChange={() => setLabour(k)} /><span><b>{l}</b><small>{u}</small></span></label>))}
        </div>}
        <div className="oa-totaal">{[t.eenmalig > 0 && `Eenmalig ${eur(t.eenmalig)}`, t.maand > 0 && `Per maand ${eur(t.maand)}`, t.jaar > 0 && `Per jaar ${eur(t.jaar)}`,
          labour === 'nacalculatie' && t.arbeid > 0 && `Arbeid (schatting, nacalculatie) ${eur(t.arbeid)}`].filter(Boolean).join(' · ') || 'Nog geen bedragen'}
          {gewijzigd && <span className="hint" style={{ margin: '0 0 0 8px' }}>(niet opgeslagen)</span>}</div>
        {bijAkkoord.length > 0 && o.status !== 'in_uitvoering' && o.status !== 'afgerond' && (
          <div className="oa-gevolgen"><b>Bij akkoord van de klant regelt de app:</b><ul>{bijAkkoord.map((g) => <li key={g}>{g}</li>)}</ul></div>)}
      </>}

      {o.status === 'verstuurd' && o.signed && !o.execution && <div className="oa-getekend"><CheckCircle2 size={16} />
        <span style={{ flex: 1 }}><b>Digitaal ondertekend via Signify</b> door {o.signed.by} ({o.signed.at}). Leg het akkoord vast: daarna regelt de app bestellen, contract en licentieaanvragen.</span>
        {d.canSales && <Btn s v="p" icon={ThumbsUp} onClick={() => reactie(true, `Digitaal ondertekend via Signify door ${o.signed.by}`, o.signed.signer || o.signed.by)}>Akkoord uitvoeren</Btn>}</div>}
      {o.status === 'verstuurd' && o.signRejected && <Msg kind="warn">{o.signRejected.by || 'De klant'} weigerde te tekenen{o.signRejected.reason ? `: ${o.signRejected.reason}` : ''}.
        Pas de offerte aan en verstuur opnieuw, of leg vast dat de klant ervan afziet.</Msg>}
      {((o.sends || []).length > 0 || o.status === 'verstuurd') && <Verzendingen o={o} canSales={d.canSales} onWijzig={onWijzig} />}

      {uitkomst && <div className="oa-gevolgen"><b>Uitgevoerd na akkoord:</b><ul>{(uitkomst.steps || []).map((s) => <li key={s}>{s}</li>)}</ul>
        {(uitkomst.errors || []).length > 0 && <Msg kind="err">Niet gelukt: {uitkomst.errors.join(' · ')}. Los dit op in Autotask of vraag de directie (Servicedesk &gt; Licenties).</Msg>}</div>}

      {vraag && <div className="or-vraag" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
        <span>{vraag.label}</span>
        <textarea rows={2} autoFocus value={vraag.tekst} onChange={(e) => setVraag({ ...vraag, tekst: e.target.value })} />
        <div className="btns"><Btn s onClick={() => setVraag(null)}>Annuleren</Btn>
          <Btn s v={vraag.gevaar ? 'd' : 'p'} disabled={vraag.verplicht && vraag.tekst.trim().length < 3} onClick={() => vraag.ok(vraag.tekst)}>{vraag.knop}</Btn></div>
      </div>}

      <div className="btns oa-knoppen">
        {d.canSales && o.status === 'aangevraagd' && <Btn v={regels.length ? undefined : 'p'} icon={CheckCircle2} onClick={oppakken}>Oppakken</Btn>}
        {bewerk && <Btn icon={Check} disabled={!gewijzigd} onClick={opslaan}>Opslaan</Btn>}
        {d.canSales && (regels.length > 0) && <Btn icon={FileText} onClick={async () => (o.status === 'in_behandeling' && gewijzigd && !await opslaan() ? null : act('oa.pdf', { id: o.id }, { msg: 'PDF maken...' }).then((x) => x && toast(x.concept ? 'Concept-PDF in Downloads: er ontbreken nog regels of prijzen.' : 'PDF staat in Downloads.', 'g')))}>
          PDF bekijken</Btn>}
        {d.canSales && ['aangevraagd', 'in_behandeling'].includes(o.status) && regels.length > 0 && <>
          <Btn v="p" icon={Send} onClick={naarKlant}>Naar de klant sturen</Btn>
          <Btn icon={Check} title="Je stuurde de offerte zelf (bijv. vanuit Outlook of op papier)" onClick={() => setVraag({ label: 'Zelf verstuurd (buiten de app): aan wie en hoe? De app kan dan geen herinnering sturen; liever via Naar de klant sturen.', tekst: '', knop: 'Vastleggen als verstuurd', verplicht: true,
            ok: async (tk) => { if (await klaarmaken()) doe('oa.verstuurd', { to: tk }, 'Vastleggen...', 'Vastgelegd: de offerte is bij de klant.'); setVraag(null); } })}>Al zelf verstuurd</Btn></>}
        {d.canSales && o.status === 'verstuurd' && !o.execution && !o.signed && !(o.sends || []).some(loopt) && <Btn icon={Send} onClick={async () => { if (await offerteVersturen(o)) onWijzig(); }}>Opnieuw naar de klant</Btn>}
        {d.canSales && o.status === 'verstuurd' && !o.signed && <>
          <Btn v="p" icon={ThumbsUp} onClick={() => setVraag({ label: 'Akkoord van de klant: wie gaf akkoord en hoe (optioneel)? Daarna regelt de app bestellen, contract en licentieaanvragen.', tekst: '', knop: 'Akkoord klant: uitvoeren', ok: (tk) => reactie(true, tk) })}>Klant akkoord</Btn>
          <Btn icon={Ban} onClick={() => setVraag({ label: 'Waarom ziet de klant ervan af?', tekst: '', knop: 'Klant heeft afgezien', gevaar: true, ok: (tk) => reactie(false, tk) })}>Klant ziet ervan af</Btn></>}
        {o.status === 'in_uitvoering' && d.canSales && (o.execution?.errors?.length > 0 || blijftHangen(o)) && <Btn v="p" icon={CheckCircle2} onClick={() => doe('oa.afronden', {}, 'Afronden...', 'Offerte afgerond.')}
          title={blijftHangen(o) ? 'Het in gang zetten is na 10 minuten nog niet klaar: controleer ticket/project, contract en bestellingen en rond dan af'
            : 'Controleer eerst wat er bij het in gang zetten misging (zie hieronder); het werk zelf rondt de medewerker af in het ticket of project'}>Gecontroleerd: offerte afronden</Btn>}
        {o.ticketId && !o.projectId && (o.mine || d.canSales) && !['afgerond', 'afgewezen', 'ingetrokken'].includes(o.status) && (
          <Btn icon={FolderPlus} onClick={() => setVraag({ label: 'Project maken van dit ticket (langlopend of meerdere klussen). Naam van het project:', tekst: o.title, knop: 'Project maken', verplicht: true,
            ok: (tk) => { doe('oa.project', { name: tk }, 'Project maken...', 'Project gemaakt en gekoppeld.'); setVraag(null); } })}>Project van maken</Btn>)}
        {(o.mine || d.canSales) && !['in_uitvoering', 'afgerond', 'afgewezen', 'ingetrokken'].includes(o.status) && (
          <Btn icon={X} onClick={() => setVraag({ label: 'Waarom intrekken?', tekst: '', knop: 'Intrekken', gevaar: true, ok: (tk) => { doe('oa.intrekken', { note: tk }, 'Intrekken...', 'Ingetrokken.'); setVraag(null); } })}>Intrekken</Btn>)}
      </div>

      <h4 className="oa-kop">Verloop en berichten</h4>
      <div className="oa-historie">{(o.history || []).slice().reverse().map((h, i) => (
        <div key={i} className={h.kind === 'bericht' ? 'bericht' : ''}><small>{h.at} · {h.by}</small>{h.kind === 'bericht' ? <MessageSquare size={13} /> : null} {h.kind === 'bericht' ? h.note : (h.note || d.statuses?.[h.status] || h.status)}</div>))}</div>
      <div className="row" style={{ gap: 6, marginTop: 6 }}>
        <input value={bericht} onChange={(e) => setBericht(e.target.value)} placeholder={o.mine ? 'Vraag of aanvulling voor sales...' : 'Vraag aan de aanvrager...'} style={{ flex: 1 }}
          onKeyDown={(e) => { if (e.key === 'Enter' && bericht.trim()) { doe('oa.notitie', { text: bericht.trim() }, 'Versturen...').then((x) => x && setBericht('')); } }} />
        <Btn s icon={Plus} disabled={!bericht.trim()} onClick={() => doe('oa.notitie', { text: bericht.trim() }, 'Versturen...').then((x) => x && setBericht(''))}>Bericht</Btn>
      </div>
    </div>);
}

function OfferteAlleenLezen({ regels }) {
  return (
    <table className="tbl" style={{ width: '100%', marginTop: 6 }}>
      <thead><tr><th>Omschrijving</th><th style={{ width: 70, textAlign: 'right' }}>Aantal</th><th style={{ width: 100, textAlign: 'right' }}>Prijs</th><th style={{ width: 120, textAlign: 'right' }}>Totaal</th></tr></thead>
      <tbody>{regels.map((r, i) => (
        <tr key={i}><td>{r.naam}{productVan(r, regels) ? <div className="hint" style={{ margin: 0 }}>Hoort bij {productVan(r, regels).naam}</div> : null}{r.omschrijving ? <div className="hint" style={{ margin: 0 }}>{r.omschrijving}</div> : null}</td><td style={{ textAlign: 'right' }}>{r.aantal}</td>
          <td style={{ textAlign: 'right' }}>{eur(r.prijs)}</td><td style={{ textAlign: 'right' }}>{eur((Number(r.prijs) || 0) * (Number(r.aantal) || 0))}{r.periode && r.periode !== 'eenmalig' ? (r.periode === 'jaar' ? ' p/j' : ' p/m') : ''}</td></tr>))}</tbody>
    </table>);
}

// Wat er bij akkoord gebeurt, in gewone taal (zelfde regels als uitvoeren() in de backend)
function gevolgen(regels, labour) {
  const r = regels.filter((x) => String(x.naam || '').trim());
  const n = (s) => r.filter((x) => soortRegel(x) === s).length;
  const uit = [];
  if (n('product')) uit.push(`${n('product')} product(en) op de bestellijst (Voorraad), bestemd voor dit ticket/project. Bij binnenkomst komen ze er tegen de offerteprijs op; Facturatie factureert ze.`);
  if (n('licentie')) uit.push(`${n('licentie')} licentie(s): aanvraag bij de directie; die bestelt in Pax8, zet het op het juiste contract (offerteprijs) en het komt bij de abonnementswijzigingen voor Exact.`);
  if (n('telefonie')) uit.push(`${n('telefonie')} telefonieregel(s): aanvraag bij de directie (IPOne), op het contract en bij de abonnementswijzigingen voor Exact.`);
  if (n('abonnement') || n('pakket')) uit.push(`${n('abonnement') + n('pakket')} abonnement/pakket: aanvraag bij de directie, op het contract (offerteprijs) en bij de abonnementswijzigingen voor Exact.`);
  if (n('arbeid') && labour === 'vast') uit.push('Arbeid tegen vaste prijs: vaste prijs-contract met mijlpaal, ticket/project daarop (uren niet nog eens gefactureerd).');
  if (n('arbeid') && labour === 'nacalculatie') uit.push('Arbeid op nacalculatie: ticket/project op het Time & Materials-contract; de geboekte uren komen via Facturatie op de factuur.');
  if (n('eenmalig')) uit.push('Eenmalige kosten: mijlpaal op een vaste prijs-contract (Facturatie).');
  if (r.length) uit.push('De verkoopkans gaat op gewonnen en de offerte is daarmee afgerond. De aanvrager krijgt bericht en voert het werk uit en rondt het af in het ticket of project.');
  return uit;
}
