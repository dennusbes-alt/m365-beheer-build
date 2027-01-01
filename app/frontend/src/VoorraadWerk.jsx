// Voorraad als werklijst (v2.142): wat moet ik doen? Bovenaan wat op jou wacht, met per regel één knop voor de volgende stap.
// Zelfde opbouw en huisstijl als Sales (sw-klassen). Regels: bestellingen (aanvraag -> besteld -> onderweg -> binnen -> geleverd aan de
// klant; met afwijking, annuleren, retour en beschadigd via BestelActies.jsx) en
// producten die aandacht vragen (prijs nog invullen). Onder de minimumvoorraad komt een product vanzelf op de bestellijst (backend).
// Rechten: iedereen vraagt aan en meldt binnen; bestellen en prijzen doen sales/administratie (d.canEdit / d.canPrice).
import { useState } from 'react';
import { AlertTriangle, Ban, CalendarClock, CheckCircle2, ChevronDown, ChevronRight, Euro, FileText, History, Hourglass, Link2, ListChecks, Mail, Package, PackageCheck, PackageX, Search, ShoppingCart, Split, ThumbsUp, Ticket, Truck, Undo2, UserCheck, Zap } from 'lucide-react';
import { act } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { openBedrijf, openTicket } from './store.jsx';
import { AllesVink, Btn, Chip } from './ui.jsx';
import { Filterbalk, StatusPill, WbKeuze, WbSchakel } from './Rijk.jsx';
import { Meer } from './SalesWerk.jsx';
import { KoppelVenster, bestemming, fase } from './Bestelproces.jsx';
import { ControleVenster, meldLevering } from './Pakbonnen.jsx';
import { historieTonen } from './BestelHistorie.jsx';
import { GESTOPT, afwijkingAfhandelen, akkoordMelden, bestellingStoppen, gegevensWijzigen, geleverdMelden, inkooporderNagelopen, stopTerug } from './BestelActies.jsx';

const naam = (p) => `${p.brand ? `${p.brand} ` : ''}${p.name}`;
const dag = (s) => (s ? `${String(s).slice(8, 10)}-${String(s).slice(5, 7)}` : '');
const DOCSOORT = { pakbon: 'Pakbon', factuur: 'Factuur', orderbevestiging: 'Orderbevestiging', orderoverzicht: 'Orderoverzicht', zending: 'Verzendmail', anders: 'Document' };
const STAP = { aangevraagd: 1, besteld: 2, bevestigd: 2, onderweg: 3, bezorgd: 4, binnen: 5 };
const dagenSinds = (s) => (s ? Math.max(0, Math.floor((Date.now() - new Date(s).getTime()) / 86400000)) : null);


// Hier moet nog iets mee gebeuren (anders: afgerond, alleen de laatste 30 dagen)
const teDoen = (o) => ['open', 'besteld'].includes(o.status) || (o.chargeError && !o.charged && o.status === 'binnen') || o.toDeliver || o.poCheck || !!o.openDeviations?.length;
const klaarOp = (o) => String(o?.stoppedAt || o?.deliveredAt || o?.receivedAt || '');

// De ene volgende stap van een bestelling: {groep, k, l, t (in gewone taal), stap}
export function volgendeBestelling(o, d, voorraad) {
  const f = fase(o);
  const stap = STAP[f] || 1;
  const afw = (o.openDeviations || []).map((x) => x.text).join('; ');
  if (o.poCheck) return { groep: 'jij', k: 'nalopen', l: 'Inkooporder nagelopen', stap, t: `${o.stateLabel}: inkooporder ${o.poNumber || ''} staat nog in Autotask. De app kan die niet annuleren; loop hem daar na en zeg hem af bij ${o.supplier || 'de leverancier'}` };
  if (afw && !['open', 'besteld'].includes(o.status)) return { groep: 'jij', k: 'afwijking', l: 'Afwijking afhandelen', stap, t: afw };
  if (GESTOPT.includes(o.status)) return { groep: 'klaar', k: '', l: '', stap, t: `${o.stateLabel} ${dag(o.stoppedAt)}${o.stopReason ? `: ${o.stopReason}` : ''}` };
  if (f === 'binnen' && o.chargeError && !o.charged) return { groep: 'jij', k: 'opticket', l: o.ticketId ? 'Alsnog op ticket zetten' : 'Alsnog op project zetten', stap, t: `Binnen, maar ${o.chargeError}` };   // audit C2
  if (o.toDeliver) return { groep: 'leveren', k: 'geleverd', l: 'Geleverd aan klant', stap, t: `Binnen ${dag(o.receivedAt)}: nog leveren aan de klant. Tot die tijd wacht de factuur` };
  if (o.deliveredAt) return { groep: 'klaar', k: o.ticketId ? 'ticket' : '', l: o.ticketId ? 'Ticket openen' : '', stap, t: `${o.stateLabel} (${dag(o.deliveredAt)}${o.deliveredBy ? ` door ${o.deliveredBy}` : ''})` };
  if (f === 'binnen') return { groep: 'klaar', k: o.ticketId ? 'ticket' : '', l: o.ticketId ? 'Ticket openen' : '', stap, t: `Binnen ${dag(o.receivedAt)}${o.charged ? (o.ticketId ? ', op het ticket gezet' : o.projectId ? ', op het project gezet' : '') : (o.ticketId || o.projectId ? '' : ', op voorraad')}` };
  if (f === 'bezorgd') return { groep: 'jij', k: 'binnen', l: 'Binnen melden', stap, t: 'Bezorgd volgens de vervoerder: controleer en meld binnen' };
  if (o.status === 'open' && o.approval === 'wacht') return { groep: 'akkoord', k: 'akkoord', l: 'Klant akkoord?', stap, t: 'Wacht op akkoord van de klant; daarna kan sales het bestellen' };
  if (f === 'aangevraagd') {
    if ((o.ticketId || o.projectId) && voorraad >= (o.qty || 1)) return { groep: 'jij', k: 'uitvoorraad', l: 'Uit voorraad leveren', stap, t: `Ligt al op voorraad (${voorraad}): niets bestellen` };
    if (d.canEdit) return { groep: 'jij', k: 'bestellen', l: 'Bestellen', stap, t: o.source === 'minimum' ? 'Voorraad onder het minimum' : 'Moet nog besteld worden' };
    return { groep: 'wacht', k: 'herinner', l: 'Sales herinneren', stap, t: 'Sales bestelt het' };
  }
  const waar = f === 'onderweg' ? 'Onderweg' : f === 'bevestigd' ? 'Bevestigd door de leverancier' : `Besteld${o.supplier ? ` bij ${o.supplier}` : ''}`;
  return { groep: 'onderweg', k: 'binnen', l: 'Binnen melden', stap, t: `${o.partly ? 'Deels binnen; de rest: ' : ''}${waar}${o.expected ? `, verwacht ${dag(o.expected)}` : ''}${afw ? `. Afwijking: ${afw}` : ''}` };
}

// v2.161: de stand als pill in plaats van 4 streepjes (bij 'Bezorgd' stond het streepje 'Binnen' al aan). Kleur per fase;
// deellevering, 'ligt al op voorraad' en 'binnen, maar niet op het ticket' apart. De volledige uitleg (v.t) staat in de tooltip.
const PIL = { aangevraagd: ['Te bestellen', 'o'], besteld: ['Besteld', 'gb'], bevestigd: ['Bevestigd', 'gb'], onderweg: ['Onderweg', 'b'], bezorgd: ['Bezorgd: meld binnen', 'lg'], binnen: ['Binnengekomen', 'g'] };
export function statusPil(r) {
  if (r.soort === 'prijs') return { l: 'Prijs ontbreekt', k: 'o', I: Euro };
  const { o, v } = r;
  const f = fase(o);
  if (o.openDeviations?.length) return { l: 'Afwijking', k: 'r', I: AlertTriangle };
  if (GESTOPT.includes(o.status)) return { l: o.stateLabel, k: o.status === 'beschadigd' ? 'r' : 'mu', I: o.status === 'geannuleerd' ? Ban : o.status === 'retour' ? Undo2 : PackageX };
  if (o.status === 'open' && o.approval === 'wacht') return { l: 'Wacht op akkoord', k: 'o', I: ThumbsUp };
  if (f === 'binnen' && o.chargeError && !o.charged) return { l: o.ticketId ? 'Binnen, niet op ticket' : 'Binnen, niet op project', k: 'r', I: AlertTriangle };
  if (o.toDeliver) return { l: 'Binnen, nog leveren', k: 'b', I: PackageCheck };
  if (o.state === 'gefactureerd') return { l: 'Gefactureerd', k: 'g', I: CheckCircle2 };
  if (o.deliveredAt) return { l: o.state === 'factureerbaar' ? 'Geleverd, naar facturatie' : 'Geleverd', k: 'g', I: CheckCircle2 };
  if (o.partly && o.status === 'besteld') return { l: 'Deels binnen', k: 'o', I: Split };
  if (o.partOf && o.status !== 'binnen') return { l: 'Deellevering', k: 'o', I: Split };
  if (v.k === 'uitvoorraad') return { l: 'Ligt op voorraad', k: 'lg', I: Package };
  const [l, k] = PIL[f] || PIL.besteld;
  return { l, k, I: f === 'onderweg' ? Truck : f === 'bezorgd' ? PackageCheck : f === 'binnen' ? CheckCircle2 : null };
}
const looptijd = (n) => (n === null ? '' : n === 0 ? 'sinds vandaag' : n === 1 ? 'sinds gisteren' : `al ${n} dagen`);
const VOORRAAD = '__voorraad';   // klantfilter: bestellingen zonder klant (voor de voorraad)
const openUrl = (url) => url && act('open.url', { url }, { nobusy: true, quiet: true });
const sorteerNl = (a, b) => String(a).localeCompare(String(b), 'nl');

const GROEPEN = [
  ['jij', 'Jij bent aan zet', UserCheck, 'Doe eerst dit'],
  ['leveren', 'Nog leveren aan de klant', PackageCheck, 'Binnen. Meld het als het bij de klant is: daarna gaat het naar Facturatie'],
  ['akkoord', 'Wacht op akkoord van de klant', ThumbsUp, 'Pas daarna bestellen'],
  ['wacht', 'Wacht op bestellen', Hourglass, 'Sales of de administratie bestelt het'],
  ['onderweg', 'Onderweg', Truck, 'Besteld, komt eraan. Meld het binnen als het er is'],
  ['klaar', 'Afgerond', CheckCircle2, 'Binnen, geleverd, geannuleerd of retour in de laatste 30 dagen'],
];
const MAX = 8;

export default function VoorraadWerk({ d, laad, acties, startGroep, onFilter }) {
  const [q, setQ] = useState('');
  const [klant, setKlant] = useState('');   // v2.161: filters klant, leverancier en 'alleen mijn acties'
  const [lev, setLev] = useState('');
  const [mijn, setMijn] = useState(false);
  const [dicht, setDicht] = useState({ klaar: true });
  const [alle, setAlle] = useState({});
  const [sel, setSel] = useState([]);   // gekozen om in één keer als geleverd te melden
  const alleenLaat = startGroep === 'laat';   // tegel Te laat: alle te late bestellingen, in welke groep ze ook staan
  const me = d.me || '';
  const docs = d.docs || {};
  const voorraad = Object.fromEntries((d.products || []).map((p) => [p.id, p.stock]));
  const maand = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 16);
  const orders = (d.orders || []).filter((o) => teDoen(o) || (o.stoppedAt || o.deliveredAt || o.receivedAt || '') >= maand);

  // Bestellingen die met dezelfde pakbon of verzendmail kwamen = één levering, in één keer binnen te melden
  const levering = (o) => {
    const id = (o.docs || []).find((x) => ['pakbon', 'zending'].includes(docs[x]?.kind));
    if (!id || o.status !== 'besteld' || (o.partOf && !o.shipRef && !o.delivery)) return null;
    const mee = d.orders.filter((x) => x.status === 'besteld' && (x.docs || []).includes(id) && !(x.partOf && !x.shipRef && !x.delivery));
    return mee.length > 1 ? { id, mee } : null;
  };
  const regels = [
    ...orders.map((o) => {
      const [bk, bl, bs] = bestemming(o);
      return { id: o.id, soort: 'order', o, bk, v: volgendeBestelling(o, d, voorraad[o.productId] || 0), titel: `${o.qty}x ${naam(o)}`,
        sub: [bk === 'los' ? 'Voor de voorraad' : bl, o.company, bs].filter(Boolean).join(' · '), dagen: dagenSinds(o.status === 'open' ? o.at : o.orderedAt || o.at),
        zoek: `${o.ticketNumber} ${o.ticketTitle} ${o.projectName} ${o.quoteNumber} ${o.supplier} ${o.supplierRef} ${o.kenmerk} ${o.delivery?.code || ''} ${o.responsible || ''}` };
    }),
    ...Object.entries(d.priceOpen || {}).map(([pid, x]) => ({ id: `p${pid}`, soort: 'prijs', pid: +pid, x, bk: 'los', titel: x.name, sub: `Binnen gemeld door ${x.by || 'een collega'}${x.tickets?.length ? ` · op ${x.tickets.length} ticket(s)` : ''}`,
      v: d.canPrice ? { groep: 'jij', k: 'prijs', l: 'Prijs invullen', stap: 5, t: 'Nieuw product: verkoopprijs ontbreekt' } : { groep: 'wacht', k: '', l: '', stap: 5, t: 'Sales vult de prijs in' }, dagen: null, zoek: '' })),
  ];
  const zoek = q.trim().toLowerCase();
  const klanten = [...new Set(orders.map((o) => o.company).filter(Boolean))].sort(sorteerNl);
  const heeftVoorraad = orders.some((o) => bestemming(o)[0] === 'los');
  const leveranciers = [...new Set(orders.map((o) => o.supplier).filter(Boolean))].sort(sorteerNl);
  const past = (r) => {
    if (klant && (r.soort !== 'order' || (klant === VOORRAAD ? r.bk !== 'los' : r.o.company !== klant))) return false;
    if (lev && (r.soort !== 'order' || r.o.supplier !== lev)) return false;
    if (mijn && !(r.v.groep === 'jij' || (me && r.o && [r.o.by, r.o.orderedBy, r.o.responsible].includes(me)))) return false;
    return true;
  };
  const lijst = regels.filter((r) => (!alleenLaat || r.o?.late) && (!zoek || `${r.titel} ${r.sub} ${r.zoek}`.toLowerCase().includes(zoek)) && past(r));
  const filt = !!(zoek || klant || lev || mijn);
  const wis = () => { setQ(''); setKlant(''); setLev(''); setMijn(false); if (onFilter) onFilter(''); };
  const groepen = GROEPEN.filter(([g]) => g !== 'wacht' || !d.canEdit);   // wie bestelt, ziet niets 'wachten op bestellen': dat staat bij jou
  const volgorde = (a, b) => (a.v.groep === 'jij' ? (b.v.k === 'binnen') - (a.v.k === 'binnen') || (b.dagen ?? -1) - (a.dagen ?? -1)
    : a.v.groep === 'klaar' ? klaarOp(b.o).localeCompare(klaarOp(a.o)) : (b.dagen ?? -1) - (a.dagen ?? -1));
  const teBestellen = lijst.filter((r) => r.v.k === 'bestellen').map((r) => r.id);

  const na = (gelukt) => { if (gelukt) { setSel([]); laad(true); } };
  const doe = async (r, k) => {
    const o = r.o;
    if (k === 'prijs') return acties.prijs(r.pid, r.x.name);
    if (k === 'bestellen') return acties.besteld([o.id]);
    if (k === 'uitvoorraad') return acties.ontvangen(o, true);
    if (k === 'binnen') { const lv = levering(o); if (lv && await meldLevering(lv.mee, `${DOCSOORT[docs[lv.id].kind]} ${docs[lv.id].number || ''}`.trim())) laad(true); else if (!lv) acties.ontvangen(o); return undefined; }
    if (k === 'herinner') { if (await act('vr.bestelmail', { id: o.id }, { msg: 'E-mail aan sales versturen...' })) toast('Sales is per e-mail herinnerd.', 'g'); return undefined; }
    if (k === 'opticket') { const y = await act('vr.opticket', { id: o.id }, { msg: 'Op het ticket zetten...' }); if (y) { toast(`${y.already ? `Stond al op ${y.where}: gekoppeld, niet nog eens erop gezet.` : `Op ${y.where} gezet.`}${y.stockError ? ` ${y.stockError}` : ''}`, y.stockError ? 'w' : 'g'); laad(true); } return undefined; }
    if (k === 'geleverd') return na(await geleverdMelden([o.id]));
    if (k === 'akkoord') return na(await akkoordMelden(o));
    if (k === 'afwijking') return na(await afwijkingAfhandelen(o));
    if (k === 'nalopen') return na(await inkooporderNagelopen(o));
    if (k === 'ticket' && o.ticketId) openTicket(o.ticketId);
    return undefined;
  };
  const koppel = async (o) => {
    const x = await openModal((close) => <KoppelVenster o={o} close={close} />, { wide: true });
    if (!x) return;
    const y = await act('vr.koppel', { id: o.id, ...x }, { msg: 'Koppelen...' });
    if (y) { toast(y.warning || 'Gekoppeld.', y.warning ? 'w' : 'g'); laad(true); }
  };
  const openDoc = async (id) => { if (await openModal((close) => <ControleVenster id={id} kan={d.canEdit} close={close} />, { xl: true })) laad(true); };

  const rij = (r) => {
    const { v, o } = r;
    const lv = o && v.k === 'binnen' && levering(o);
    const I = { bestellen: ShoppingCart, binnen: PackageCheck, uitvoorraad: Package, prijs: Euro, herinner: Mail, ticket: Ticket, opticket: Ticket, geleverd: PackageCheck, akkoord: ThumbsUp, afwijking: AlertTriangle, nalopen: ListChecks }[v.k] || ChevronRight;
    const lang = r.dagen !== null && r.dagen >= 7 && v.groep !== 'klaar';
    const loopt = o && ['open', 'besteld'].includes(o.status);
    const wachtAkkoord = o?.status === 'open' && o.approval === 'wacht';
    const meer = o ? [
      o.openDeviations?.length > 0 && v.k !== 'afwijking' && ['Afwijking afhandelen', AlertTriangle, () => doe(r, 'afwijking'), { uitleg: o.openDeviations.map((x) => x.text).join('; ') }],
      o.canDeliver && v.k !== 'geleverd' && ['Geleverd aan klant', PackageCheck, () => doe(r, 'geleverd')],
      loopt && ['Hoort bij...', Link2, () => koppel(o), { uitleg: 'Ticket, project(taak), offerte of de voorraad: bij binnenkomst gaat het daar vanzelf heen' }],
      o.status === 'open' && !wachtAkkoord && (o.ticketId || o.projectId) && v.k !== 'uitvoorraad' && ['Uit voorraad leveren', Package, () => acties.ontvangen(o, true), { uitleg: 'Ligt al op voorraad: niets bestellen' }],
      o.status === 'open' && !wachtAkkoord && v.k !== 'herinner' && ['Sales mailen', Mail, () => doe(r, 'herinner'), { uitleg: 'Sales (opnieuw) per e-mail laten weten dat dit besteld moet worden' }],
      o.status === 'besteld' && v.k !== 'binnen' && ['Binnen melden', PackageCheck, () => acties.ontvangen(o)],
      lv && ['Alleen dit product binnen melden', PackageCheck, () => acties.ontvangen(o), { uitleg: 'In plaats van de hele levering' }],
      d.canEdit && o.status === 'besteld' && ['Terug naar te bestellen', Undo2, () => acties.besteld([o.id], true)],
      ...(o.docs || []).filter((id) => docs[id]).map((id) => [`${DOCSOORT[docs[id].kind] || 'Document'}${docs[id].number ? ` ${docs[id].number}` : ''}`, FileText, () => openDoc(id), { uitleg: `${docs[id].supplier || ''}` }]),
      !GESTOPT.includes(o.status) && !o.deliveredAt && ['Datums en verantwoordelijke', CalendarClock, async () => na(await gegevensWijzigen(o)), { uitleg: [o.responsible && `nu ${o.responsible}`, o.expected && `verwacht ${dag(o.expected)}`, o.wanted && `klant wil het op ${dag(o.wanted)}`].filter(Boolean).join(' · ') || 'Nog niets ingevuld' }],
      o.ticketId && v.k !== 'ticket' && ['Ticket openen', Ticket, () => openTicket(o.ticketId)],
      ['Historie', History, () => historieTonen(r.titel, o.history, openDoc), { uitleg: 'Wat er met deze bestelling gebeurde, wanneer en door wie' }],
      o.status === 'binnen' && o.deliveredAt && o.state !== 'gefactureerd' && ['Toch nog niet geleverd', Undo2, async () => na(await geleverdMelden([o.id], { undo: true }))],
      ['binnen', 'beschadigd'].includes(o.status) && ['Retour', Undo2, async () => na(await bestellingStoppen(o, 'retour')), { uitleg: 'Naar de leverancier of terug op onze voorraad' }],
      ['besteld', 'binnen'].includes(o.status) && ['Beschadigd', PackageX, async () => na(await bestellingStoppen(o, 'beschadigd')), { uitleg: 'Met reden, en zo nodig meteen een vervanging' }],
      o.status === 'geannuleerd' && (d.canEdit || [o.by, o.responsible].includes(me)) && ['Annulering terugdraaien', Undo2, async () => na(await stopTerug(o))],
      loopt && (d.canEdit || [o.by, o.responsible].includes(me)) && ['Annuleren', Ban, () => acties.weg(o), { gevaar: true, uitleg: 'Met reden; de regel blijft bewaard' }],
    ] : [];
    const p = statusPil(r);
    const lv2 = o?.delivery;   // track & trace
    const stand = r.soort === 'prijs' ? (d.canPrice ? 'verkoopprijs invullen' : 'sales vult de prijs in')
      : v.groep === 'klaar' || v.k === 'nalopen' || v.k === 'afwijking' ? v.t.replace(/^Binnen /, 'binnen ')
        : o.chargeError && !o.charged ? o.chargeError
          : o.late ? `te laat: ${o.late}`
            : v.groep === 'leveren' ? [`binnen ${dag(o.receivedAt)}`, o.wanted && `klant wil het op ${dag(o.wanted)}`].filter(Boolean).join(' · ')
          : [looptijd(r.dagen), o.expected && loopt && fase(o) !== 'bezorgd' && `verwacht ${dag(o.expected)}`, o.wanted && `klant wil het op ${dag(o.wanted)}`, v.k === 'uitvoorraad' && 'niets bestellen'].filter(Boolean).join(' · ');
    const [bk, bl, bs] = o ? bestemming(o) : ['los', '', ''];
    const info1 = o ? [o.supplier, o.poNumber && `inkooporder ${o.poNumber}`].filter(Boolean).join(' · ') || (o.by ? `aangevraagd door ${o.by}` : '') : '';
    return (
      <div key={r.id} className={`vw-rij g-${v.groep}`}>
        <div className="vw-wat">
          <span className="vw-titel1">{v.groep === 'leveren' && teLeveren > 1 && <input type="checkbox" checked={sel.includes(r.id)} onChange={(e) => setSel(e.target.checked ? [...sel, r.id] : sel.filter((x) => x !== r.id))} aria-label={`${r.titel} kiezen`} />}<b title={r.titel}>{r.titel}</b>
            {o?.source === 'minimum' && <Chip k="b" title="Automatisch op de lijst: de voorraad zakte onder het minimum">automatisch</Chip>}
            {o && !o.productId && <Chip k="mu" title="Nog geen product in de lijst; bij binnenkomst vul je de prijzen in">nieuw product</Chip>}</span>
          <span className="vw-sub">{!o ? r.sub : <>
            {bk === 'ticket' ? <button type="button" className="vw-link" onClick={() => openTicket(o.ticketId)} title="Ticket openen">{bl}</button> : bk === 'los' ? 'Voor de voorraad' : bl}
            {o.company && <>{' · '}{o.companyId != null ? <button type="button" className="vw-link" onClick={() => openBedrijf(o.companyId)} title="Bedrijf openen">{o.company}</button> : o.company}</>}
            {bs && ` · ${bs}`}</>}</span>
        </div>
        <span className="vw-stand">
          <StatusPill k={p.k} icon={p.I} title={v.t} onClick={fase(o || {}) === 'onderweg' && lv2?.url ? () => openUrl(lv2.url) : undefined}>{p.l}</StatusPill>
          {stand && <small className={lang || o?.late || (o?.chargeError && !o.charged) ? 'lang' : ''} title={v.t}>{stand}</small>}
        </span>
        <span className="vw-info">
          {info1 && <span title={info1}>{info1}</span>}
          {lv2?.code ? (lv2.url ? <button type="button" className="vw-tt" onClick={() => openUrl(lv2.url)} title={`Track & trace${lv2.carrier ? ` van ${lv2.carrier}` : ''} volgen`}><Truck size={12} aria-hidden="true" /> {lv2.carrier || 'track & trace'} {lv2.code}</button>
            : <small title="Track & trace">{lv2.carrier || 'track & trace'} {lv2.code}</small>)
            : (o?.supplierRef || o?.kenmerk) ? <small>kenmerk {o.supplierRef || o.kenmerk}</small>
              : o?.by && info1 && !info1.startsWith('aangevraagd') ? <small>aangevraagd door {o.by}</small> : null}
        </span>
        <span className="vw-doe">
          {v.l && <Btn s icon={lv ? PackageCheck : I} onClick={() => doe(r, v.k)}>{lv ? `Hele levering binnen (${lv.mee.length})` : v.l}</Btn>}
          <Meer s items={meer} label="" />
        </span>
      </div>);
  };
  const teLeveren = lijst.filter((r) => r.v.groep === 'leveren').length;
  const zichtbaar = lijst.filter((r) => !startGroep || alleenLaat || r.v.groep === startGroep).length;

  return (
    <div className="vw">
      <Filterbalk label="Werklijst filteren" rechts={(filt || startGroep) && <><span>{zichtbaar} van {regels.length} regels</span><button type="button" className="linkknop" onClick={wis}>Filters wissen</button></>}>
        <div className="ts-zoek sw-zoek"><Search size={15} aria-hidden="true" /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product, ticket, klant, leverancier of track & trace..." aria-label="Zoeken in de werklijst" /></div>
        {(klanten.length > 0 || heeftVoorraad || klant) && <WbKeuze label="Klant" leeg="Alle klanten" value={klant} onChange={setKlant} opties={[...(heeftVoorraad ? [[VOORRAAD, 'Voor de voorraad']] : []), ...klanten]} />}
        {(leveranciers.length > 0 || lev) && <WbKeuze label="Leverancier" leeg="Alle leveranciers" value={lev} onChange={setLev} opties={leveranciers} />}
        <WbSchakel on={mijn} onChange={setMijn} icon={UserCheck} title="Alleen wat op jou wacht en wat jij aanvroeg of bestelde">Alleen mijn acties</WbSchakel>
      </Filterbalk>
      {groepen.filter(([g]) => !startGroep || alleenLaat || startGroep === g).map(([g, l, Icoon, u]) => {
        const rs = lijst.filter((r) => r.v.groep === g).sort(volgorde);
        if (!rs.length && (g !== 'jij' || alleenLaat) && startGroep !== g) return null;
        const isDicht = dicht[g] && !filt && startGroep !== g;
        const gekozen = g === 'leveren' ? rs.filter((r) => sel.includes(r.id)).map((r) => r.id) : [];
        const toon = alle[g] || filt ? rs : rs.length <= MAX + 7 ? rs : rs.slice(0, MAX);
        return (
          <section key={g} className={`sw-groep g-${g}`}>
            {/* v2.161: 'Alles bestellen' staat in de kop van de sectie in plaats van een eigen balk boven de eerste regel */}
            <div className="vw-kopregel">
              <button type="button" className="sw-kop" aria-expanded={!isDicht} onClick={() => setDicht({ ...dicht, [g]: !isDicht })}><Icoon size={17} /><b>{l}</b><em>{rs.length}</em><small>{u}</small>{isDicht ? <ChevronRight size={17} /> : <ChevronDown size={17} />}</button>
              {g === 'jij' && teBestellen.length > 1 && <Btn s icon={Zap} onClick={() => acties.besteld(teBestellen)}
                title={`${teBestellen.length} producten te bestellen: bestel ze in één keer bij dezelfde leverancier`}>Alles bestellen ({teBestellen.length})</Btn>}
              {g === 'leveren' && rs.length > 1 && !isDicht && <><AllesVink ids={rs.map((r) => r.id)} value={gekozen} onChange={setSel} label="Alles kiezen" />
                <Btn s icon={PackageCheck} disabled={!gekozen.length} onClick={async () => na(await geleverdMelden(gekozen))}>Geleverd aan klant ({gekozen.length})</Btn></>}
            </div>
            {!isDicht && <div className="sw-lijst">
              {toon.map(rij)}
              {!rs.length && <div className="sw-niets"><CheckCircle2 size={20} /><span>{filt ? 'Niets gevonden met deze zoekterm of filters.' : g === 'jij' ? 'Er wacht niets op jou.' : 'Hier staat nu niets.'}</span>{g === 'jij' && !filt && <Btn s icon={ShoppingCart} onClick={() => acties.bestellen(null)}>Iets laten bestellen</Btn>}</div>}
              {toon.length < rs.length && <button type="button" className="sw-alles" onClick={() => setAlle({ ...alle, [g]: true })}>Alle {rs.length} tonen</button>}
            </div>}
          </section>);
      })}
      {startGroep && <button type="button" className="linkknop" onClick={() => onFilter && onFilter('')}>Alles tonen</button>}
    </div>);
}

// Tellingen voor de tegels bovenaan
export function telWerk(d) {
  const voorraad = Object.fromEntries((d.products || []).map((p) => [p.id, p.stock]));
  const g = (d.orders || []).filter(teDoen).map((o) => volgendeBestelling(o, d, voorraad[o.productId] || 0).groep);
  const prijs = Object.keys(d.priceOpen || {}).length;
  return { jij: g.filter((x) => x === 'jij').length + (d.canPrice ? prijs : 0), wacht: g.filter((x) => x === 'wacht').length, onderweg: g.filter((x) => x === 'onderweg').length, leveren: g.filter((x) => x === 'leveren').length, bezorgd: (d.orders || []).filter((o) => fase(o) === 'bezorgd').length };
}
