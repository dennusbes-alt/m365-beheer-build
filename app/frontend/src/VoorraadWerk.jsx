// Voorraad als werklijst (v2.142): wat moet ik doen? Bovenaan wat op jou wacht, met per regel één knop voor de volgende stap.
// Zelfde opbouw en huisstijl als Sales (sw-klassen). Regels: bestellingen (aanvraag -> besteld -> onderweg -> binnen) en
// producten die aandacht vragen (prijs nog invullen). Onder de minimumvoorraad komt een product vanzelf op de bestellijst (backend).
// Rechten: iedereen vraagt aan en meldt binnen; bestellen en prijzen doen sales/administratie (d.canEdit / d.canPrice).
import { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronRight, Euro, FileText, Hourglass, Link2, Mail, Package, PackageCheck, Search, ShoppingCart, Ticket, Trash2, Truck, Undo2, UserCheck, Warehouse, Zap } from 'lucide-react';
import { act } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { openTicket } from './store.jsx';
import { Btn, Chip } from './ui.jsx';
import { Avatar } from './Rijk.jsx';
import { Meer } from './SalesWerk.jsx';
import { KoppelVenster, bestemming, fase } from './Bestelproces.jsx';
import { ControleVenster, meldLevering } from './Pakbonnen.jsx';

const naam = (p) => `${p.brand ? `${p.brand} ` : ''}${p.name}`;
const dag = (s) => (s ? `${String(s).slice(8, 10)}-${String(s).slice(5, 7)}` : '');
const DOCSOORT = { pakbon: 'Pakbon', factuur: 'Factuur', orderbevestiging: 'Orderbevestiging', orderoverzicht: 'Orderoverzicht', zending: 'Verzendmail', anders: 'Document' };
export const STAPPEN = ['Aangevraagd', 'Besteld', 'Onderweg', 'Binnen'];
const STAP = { aangevraagd: 1, besteld: 2, bevestigd: 2, onderweg: 3, bezorgd: 4, binnen: 5 };
const dagenSinds = (s) => (s ? Math.max(0, Math.floor((Date.now() - new Date(s).getTime()) / 86400000)) : null);
const dagen = (n) => (n === null ? '' : n === 0 ? 'vandaag' : n === 1 ? 'gisteren' : `${n} dagen`);

export function Streep({ stap }) {
  return <span className="sw-streep" title={stap >= 5 ? 'Binnen' : `Nu: ${STAPPEN[Math.min(stap, 4) - 1]}`}>{STAPPEN.map((l, i) => <i key={l} className={i < stap - 1 || stap >= 5 ? 'af' : i === stap - 1 ? 'nu' : ''} />)}</span>;
}

// De ene volgende stap van een bestelling: {groep, k, l, t (in gewone taal), stap}
export function volgendeBestelling(o, d, voorraad) {
  const f = fase(o);
  const stap = STAP[f] || 1;
  if (f === 'binnen' && o.chargeError && !o.charged) return { groep: 'jij', k: 'opticket', l: o.ticketId ? 'Alsnog op ticket zetten' : 'Alsnog op project zetten', stap, t: `Binnen, maar ${o.chargeError}` };   // audit C2
  if (f === 'binnen') return { groep: 'klaar', k: o.ticketId ? 'ticket' : '', l: o.ticketId ? 'Ticket openen' : '', stap, t: `Binnen ${dag(o.receivedAt)}${o.charged ? (o.ticketId ? ', op het ticket gezet' : o.projectId ? ', op het project gezet' : '') : (o.ticketId || o.projectId ? '' : ', op voorraad')}` };
  if (f === 'bezorgd') return { groep: 'jij', k: 'binnen', l: 'Binnen melden', stap, t: 'Bezorgd volgens de vervoerder: controleer en meld binnen' };
  if (f === 'aangevraagd') {
    if ((o.ticketId || o.projectId) && voorraad >= (o.qty || 1)) return { groep: 'jij', k: 'uitvoorraad', l: 'Uit voorraad leveren', stap, t: `Ligt al op voorraad (${voorraad}): niets bestellen` };
    if (d.canEdit) return { groep: 'jij', k: 'bestellen', l: 'Bestellen', stap, t: o.source === 'minimum' ? 'Voorraad onder het minimum' : 'Moet nog besteld worden' };
    return { groep: 'wacht', k: 'herinner', l: 'Sales herinneren', stap, t: 'Sales bestelt het' };
  }
  const waar = f === 'onderweg' ? 'Onderweg' : f === 'bevestigd' ? 'Bevestigd door de leverancier' : `Besteld${o.supplier ? ` bij ${o.supplier}` : ''}`;
  return { groep: 'onderweg', k: 'binnen', l: 'Binnen melden', stap, t: `${waar}${o.expected ? `, verwacht ${dag(o.expected)}` : ''}` };
}

const GROEPEN = [
  ['jij', 'Jij bent aan zet', UserCheck, 'Doe eerst dit'],
  ['wacht', 'Wacht op bestellen', Hourglass, 'Sales of de administratie bestelt het'],
  ['onderweg', 'Onderweg', Truck, 'Besteld, komt eraan. Meld het binnen als het er is'],
  ['klaar', 'Binnengekomen', CheckCircle2, 'Laatste 30 dagen'],
];
const MAX = 8;

export default function VoorraadWerk({ d, laad, acties, startGroep, onFilter }) {
  const [q, setQ] = useState('');
  const [dicht, setDicht] = useState({ klaar: true });
  const [alle, setAlle] = useState({});
  const docs = d.docs || {};
  const voorraad = Object.fromEntries((d.products || []).map((p) => [p.id, p.stock]));
  const maand = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 16);
  const orders = (d.orders || []).filter((o) => o.status !== 'binnen' || (o.chargeError && !o.charged) || (o.receivedAt || '') >= maand);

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
        zoek: `${o.ticketNumber} ${o.ticketTitle} ${o.projectName} ${o.quoteNumber} ${o.supplier} ${o.supplierRef} ${o.kenmerk} ${o.delivery?.code || ''}` };
    }),
    ...Object.entries(d.priceOpen || {}).map(([pid, x]) => ({ id: `p${pid}`, soort: 'prijs', pid: +pid, x, bk: 'los', titel: x.name, sub: `Binnen gemeld door ${x.by || 'een collega'}${x.tickets?.length ? ` · op ${x.tickets.length} ticket(s)` : ''}`,
      v: d.canPrice ? { groep: 'jij', k: 'prijs', l: 'Prijs invullen', stap: 5, t: 'Nieuw product: verkoopprijs ontbreekt' } : { groep: 'wacht', k: '', l: '', stap: 5, t: 'Sales vult de prijs in' }, dagen: null, zoek: '' })),
  ];
  const zoek = q.trim().toLowerCase();
  const lijst = regels.filter((r) => !zoek || `${r.titel} ${r.sub} ${r.zoek}`.toLowerCase().includes(zoek));
  const groepen = GROEPEN.filter(([g]) => g !== 'wacht' || !d.canEdit);   // wie bestelt, ziet niets 'wachten op bestellen': dat staat bij jou
  const volgorde = (a, b) => (a.v.groep === 'jij' ? (b.v.k === 'binnen') - (a.v.k === 'binnen') || (b.dagen ?? -1) - (a.dagen ?? -1)
    : a.v.groep === 'klaar' ? String(b.o?.receivedAt || '').localeCompare(String(a.o?.receivedAt || '')) : (b.dagen ?? -1) - (a.dagen ?? -1));
  const teBestellen = lijst.filter((r) => r.v.k === 'bestellen').map((r) => r.id);

  const doe = async (r, k) => {
    const o = r.o;
    if (k === 'prijs') return acties.prijs(r.pid, r.x.name);
    if (k === 'bestellen') return acties.besteld([o.id]);
    if (k === 'uitvoorraad') return acties.ontvangen(o, true);
    if (k === 'binnen') { const lv = levering(o); if (lv && await meldLevering(lv.mee, `${DOCSOORT[docs[lv.id].kind]} ${docs[lv.id].number || ''}`.trim())) laad(true); else if (!lv) acties.ontvangen(o); return undefined; }
    if (k === 'herinner') { if (await act('vr.bestelmail', { id: o.id }, { msg: 'E-mail aan sales versturen...' })) toast('Sales is per e-mail herinnerd.', 'g'); return undefined; }
    if (k === 'opticket') { const y = await act('vr.opticket', { id: o.id }, { msg: 'Op het ticket zetten...' }); if (y) { toast(`Op ${y.where} gezet.`, 'g'); laad(true); } return undefined; }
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
    const I = { bestellen: ShoppingCart, binnen: PackageCheck, uitvoorraad: Package, prijs: Euro, herinner: Mail, ticket: Ticket, opticket: Ticket }[v.k] || ChevronRight;
    const lang = r.dagen !== null && r.dagen >= 7 && v.groep !== 'klaar';
    const meer = o ? [
      o.status !== 'binnen' && ['Hoort bij...', Link2, () => koppel(o), { uitleg: 'Ticket, project(taak), offerte of de voorraad: bij binnenkomst gaat het daar vanzelf heen' }],
      o.status === 'open' && (o.ticketId || o.projectId) && v.k !== 'uitvoorraad' && ['Uit voorraad leveren', Package, () => acties.ontvangen(o, true), { uitleg: 'Ligt al op voorraad: niets bestellen' }],
      o.status === 'open' && v.k !== 'herinner' && ['Sales mailen', Mail, () => doe(r, 'herinner'), { uitleg: 'Sales (opnieuw) per e-mail laten weten dat dit besteld moet worden' }],
      o.status === 'besteld' && v.k !== 'binnen' && ['Binnen melden', PackageCheck, () => acties.ontvangen(o)],
      lv && ['Alleen dit product binnen melden', PackageCheck, () => acties.ontvangen(o), { uitleg: 'In plaats van de hele levering' }],
      d.canEdit && o.status === 'besteld' && ['Terug naar te bestellen', Undo2, () => acties.besteld([o.id], true)],
      ...(o.docs || []).filter((id) => docs[id]).map((id) => [`${DOCSOORT[docs[id].kind] || 'Document'}${docs[id].number ? ` ${docs[id].number}` : ''}`, FileText, () => openDoc(id), { uitleg: `${docs[id].supplier || ''}` }]),
      o.ticketId && v.k !== 'ticket' && ['Ticket openen', Ticket, () => openTicket(o.ticketId)],
      o.status !== 'binnen' && ['Van de lijst halen', Trash2, () => acties.weg(o), { gevaar: true }],
    ] : [];
    return (
      <div key={r.id} className={`sw-rij g-${v.groep}`}>
        {r.bk === 'los' ? <span className="px-logo vw-logo"><Warehouse size={17} /></span> : <Avatar t={o?.company || r.titel} />}
        <div className="sw-wat">
          <b className="sw-titel vw-titel">{r.titel}</b>
          <small>{r.sub}</small>
        </div>
        <span className="sw-chips">
          {o?.source === 'minimum' && <Chip k="b" title="Automatisch op de lijst: de voorraad zakte onder het minimum">automatisch</Chip>}
          {o && !o.productId && <Chip k="mu" title="Nog geen product in de lijst; bij binnenkomst vul je de prijzen in">nieuw product</Chip>}
          {o?.partOf && o.status !== 'binnen' && <Chip k="o" title="Deellevering: dit deel moet nog komen">deellevering</Chip>}
        </span>
        <span className="sw-nu"><span className={lang ? 'lang' : ''}>{v.t}{r.dagen !== null && v.groep !== 'klaar' ? `, ${dagen(r.dagen)}` : ''}</span><Streep stap={v.stap} /></span>
        <span className="sw-bedrag vw-extra">{o?.delivery?.code ? <small title="Track & trace">{o.delivery.carrier || 'track & trace'} {o.delivery.code}</small> : o?.poNumber ? <small>inkooporder {o.poNumber}</small> : o?.by ? <small>{o.by}</small> : null}</span>
        <span className="sw-doe">
          {v.l && <Btn icon={lv ? PackageCheck : I} onClick={() => doe(r, v.k)}>{lv ? `Hele levering binnen (${lv.mee.length})` : v.l}</Btn>}
          <Meer s items={meer} label="" />
        </span>
      </div>);
  };

  return (
    <div className="vw">
      <div className="sw-balk">
        <div className="ts-zoek sw-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product, ticket, klant, leverancier of track & trace..." /></div>
      </div>
      {groepen.filter(([g]) => !startGroep || startGroep === g).map(([g, l, Icoon, u]) => {
        const rs = lijst.filter((r) => r.v.groep === g).sort(volgorde);
        if (!rs.length && g !== 'jij' && startGroep !== g) return null;
        const isDicht = dicht[g] && !zoek && startGroep !== g;
        const toon = alle[g] || zoek ? rs : rs.slice(0, MAX);
        return (
          <section key={g} className={`sw-groep g-${g}`}>
            <button type="button" className="sw-kop" aria-expanded={!isDicht} onClick={() => setDicht({ ...dicht, [g]: !isDicht })}><Icoon size={17} /><b>{l}</b><em>{rs.length}</em><small>{u}</small>{isDicht ? <ChevronRight size={17} /> : <ChevronDown size={17} />}</button>
            {!isDicht && <div className="sw-lijst">
              {g === 'jij' && teBestellen.length > 1 && <div className="vw-alles"><Zap size={15} /><span><b>{teBestellen.length} producten te bestellen.</b> Bestel ze in één keer bij dezelfde leverancier.</span><Btn s icon={Truck} onClick={() => acties.besteld(teBestellen)}>Alles bestellen</Btn></div>}
              {toon.map(rij)}
              {!rs.length && <div className="sw-niets"><CheckCircle2 size={20} /><span>{zoek ? 'Niets gevonden met deze zoekterm.' : g === 'jij' ? 'Er wacht niets op jou.' : 'Hier staat nu niets.'}</span>{g === 'jij' && !zoek && <Btn s icon={ShoppingCart} onClick={() => acties.bestellen(null)}>Iets laten bestellen</Btn>}</div>}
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
  const g = (d.orders || []).filter((o) => o.status !== 'binnen' || (o.chargeError && !o.charged)).map((o) => volgendeBestelling(o, d, voorraad[o.productId] || 0).groep);
  const prijs = Object.keys(d.priceOpen || {}).length;
  return { jij: g.filter((x) => x === 'jij').length + (d.canPrice ? prijs : 0), wacht: g.filter((x) => x === 'wacht').length, onderweg: g.filter((x) => x === 'onderweg').length, bezorgd: (d.orders || []).filter((o) => fase(o) === 'bezorgd').length };
}
