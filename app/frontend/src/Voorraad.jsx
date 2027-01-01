// Voorraad: producten (merk, product, inkoop- en verkoopprijs) uit Autotask met het aantal op voorraad, de bestellijst
// (wat er besteld moet worden, voor sales duidelijk bovenaan) en producten op een ticket zetten.
// v2.116.11: aantallen staan in Autotask Inventory, 'Besteld' maakt een inkooporder in Autotask en 'Binnen' ontvangt die.
import { useEffect, useRef, useState } from 'react';
import { productenImporteren } from './ProductImport.jsx';
import { Boxes, Euro, CheckCircle2, Eraser, FileText, FileUp, Gauge, ListChecks, Minus, Package, PackageCheck, PackagePlus, Pencil, Plus, RefreshCw, ShoppingCart, Trash2, Truck, Upload, SearchX } from 'lucide-react';
import { act, api, lees } from './api.js';
import { GebruikerKiezen } from './Contact.jsx';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox, SubNav, Leeg } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import { KpiStrook } from './Rijk.jsx';
import { PakbonKaart } from './Pakbonnen.jsx';
import { Meer } from './SalesWerk.jsx';
import VoorraadWerk, { telWerk } from './VoorraadWerk.jsx';
import { startTab } from './store.jsx';
import { BestelCheck, StopFormulier, Verantwoordelijke, bestellingStoppen, stopUitvoeren, useMedewerkers } from './BestelActies.jsx';

export const eur = (v) => `€ ${nl(Number(v || 0), 2)}`;
const naam = (p) => `${p.brand ? `${p.brand} ` : ''}${p.name}`;
const dt = (s) => (s ? String(s).slice(0, 16).replace('T', ' ').split(' ').map((x, i) => (i ? x : x.split('-').reverse().join('-'))).join(' ') : '');

export default function Voorraad() {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [toon, setToon] = useState('alle');
  const [sorteer, setSorteer] = useState('merk');
  const [merk, setMerk] = useState('');
  const [sel, setSel] = useState([]);
  const [psel, setPsel] = useState([]);   // gekozen producten (bulk)
  const [deel, setDeel] = useState(() => (startTab('voorraad', 'werk') === 'producten' ? 'producten' : 'werk'));   // v2.142: werklijst of producten
  const [groep, setGroep] = useState('');
  const [postvak, setPostvak] = useState(0);   // pakbonnen/verzendmails uit het postvak te controleren
  const [toonPostvak, setToonPostvak] = useState(false);
  const inbox = useRef(null);
  const postvakRef = useRef(null);
  const laad = (fresh) => lees('vr.overzicht', { fresh: !!fresh }, (x) => setD(x)).catch((e) => setD({ error: e.message, products: [], orders: [], totals: {} }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <div className="mg klanten breed"><Loading text="Voorraad ophalen..." /></div>;
  const t = d.totals || {};
  const marge = (p) => (Number(p.price) && Number(p.cost) != null ? (Number(p.price) - Number(p.cost)) / Number(p.price) : -1);
  const SORT = {
    merk: (a, b) => String(a.brand || '').localeCompare(String(b.brand || ''), 'nl') || String(a.name).localeCompare(String(b.name), 'nl'),
    naam: (a, b) => String(a.name).localeCompare(String(b.name), 'nl'),
    voorraadHoog: (a, b) => (b.stock || 0) - (a.stock || 0),
    voorraadLaag: (a, b) => (a.stock || 0) - (b.stock || 0),
    verkoop: (a, b) => (Number(b.price) || 0) - (Number(a.price) || 0),
    inkoop: (a, b) => (Number(b.cost) || 0) - (Number(a.cost) || 0),
    marge: (a, b) => marge(b) - marge(a),
  };
  const merken = [...new Set(d.products.map((p) => p.brand).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'nl'));
  const lijst = d.products.filter((p) => (toon === 'op' ? p.stock > 0 : toon === 'leeg' ? p.stock <= 0 : true))
    .filter((p) => !merk || p.brand === merk)
    .filter((p) => !q || `${p.brand} ${p.name} ${p.model} ${p.sku}`.toLowerCase().includes(q.toLowerCase()))
    .sort(SORT[sorteer] || SORT.merk);

  const bewerk = async (p) => {
    const r = await openModal((close) => <ProductVenster p={p} close={close} />, { wide: true });
    const x = r && await act('vr.product.opslaan', r, { msg: p ? 'Product opslaan in Autotask...' : 'Product toevoegen in Autotask...' });
    if (x) { toast(x.stockError || (p ? 'Product bijgewerkt.' : 'Product toegevoegd.'), x.stockError ? 'w' : 'g'); laad(true); }
  };
  const weg = async (p) => {
    if (!await ask(`${naam(p)} uit de voorraadlijst halen?\n\nAutotask kan producten niet verwijderen; het product wordt inactief.`, 'Weghalen')) return;
    if (await act('vr.product.weg', { id: p.id }, { msg: 'Bijwerken...' })) laad(true);
  };
  const tel = async (p, delta) => {
    setD((x) => ({ ...x, products: x.products.map((y) => (y.id === p.id ? { ...y, stock: Math.max(0, y.stock + delta) } : y)) }));
    const r = await act('vr.voorraad', { id: p.id, delta }, { nobusy: true });
    if (!r) laad(true);
  };
  const bestellen = async (p) => {
    const r = await openModal((close) => <BestelVenster p={p} close={close} />);
    const x = r && await act('vr.bestellen', { ...r, contactId: r.contactId || null }, { msg: 'Op de bestellijst zetten en sales mailen...' });
    if (x) { toast(bestelTekst(x), x.mail ? 'e' : 'g'); laad(true); }
  };
  const besteld = async (ids, undo) => {
    if (undo) {
      if (await act('vr.besteld', { ids, undo: true }, { msg: 'Bijwerken...' })) { toast('Terug naar te bestellen. Een inkooporder in Autotask blijft staan: annuleer die daar zo nodig.', 'w'); laad(true); }
      return;
    }
    const r = await openModal((close) => <BesteldVenster orders={d.orders.filter((o) => ids.includes(o.id))} producten={d.products} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('vr.besteld', { ids, ...r }, { msg: 'Inkooporder in Autotask aanmaken...' });
    if (x) {
      toast(x.po ? `Besteld: inkooporder ${x.po.number} staat in Autotask.${x.poError ? ` ${x.poError}` : ''}` : `Op besteld gezet, maar geen inkooporder in Autotask: ${x.poError || 'onbekende reden'}.`, x.po && !x.poError ? 'g' : 'w');
      setSel([]); laad(true);
    }
  };
  const opschonen = async () => {
    const r = await openModal((close) => <OpschoonVenster close={close} />, { wide: true });
    if (r) laad(true);
  };
  const prijsInvullen = async (pid, name, p = null) => {
    const r = await openModal((close) => <PrijsVenster name={name} p={p || d.products.find((x) => x.id === pid)} close={close} />);
    if (!r) return;
    const x = await act('vr.prijs', { productId: pid, name, ...r }, { msg: 'Prijs opslaan...' });
    if (x) { toast(`Prijs opgeslagen${x.charges ? `, ook op ${x.charges} ticketregel(s) gezet` : ''}.${x.errors?.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors?.length ? 'e' : 'g'); laad(true); }
  };
  const ontvangen = async (o, uitVoorraad = false) => {
    const r = await openModal((close) => <BinnenVenster o={o} producten={d.products} close={close} uitVoorraad={uitVoorraad} />, { wide: true });
    if (!r) return;
    const x = await act('vr.binnen', { id: o.id, ...r, ...(uitVoorraad ? { fromStock: true } : {}) }, { msg: uitVoorraad ? 'Uit de voorraad leveren...' : 'Op voorraad zetten...' });
    if (x) {
      if (x.chargeError) toast(`Binnen en op voorraad gezet, maar ${x.chargeError}. De bestelling staat bij 'Jij bent aan zet' met 'Alsnog op ticket zetten'.`, 'w');   // audit C2
      else if (x.linkError) toast(`Binnen gezet. Let op: ${x.linkError}.`, 'w');
      else if (x.deviations?.length) toast(`Binnen gemeld met een afwijking: ${x.deviations.join('; ')}. Die staat bij 'Jij bent aan zet' tot hij is nagelopen.`, 'w');
      else toast((x.ticket ? `Binnen en op ticket ${o.ticketNumber} gezet.` : x.project ? `Binnen en op project ${o.projectName || ''} gezet${o.taskTitle ? ` (taak ${o.taskTitle})` : ''}.` : 'Binnen en op voorraad gezet.') + ((x.ticket || x.project) ? (x.delivered ? ' Geleverd aan de klant.' : o.deliver ? ' Meld het als het bij de klant is, dan gaat het naar Facturatie.' : '') : '') + (x.resumed ? ` Ticket hervat (${x.resumed}).` : ''), 'g');
      laad(true);
    }
  };
  const bulkNieuw = async () => {
    const r = await openModal((close) => <BulkNieuw close={close} />, { wide: true });
    if (!r) return;
    const x = await act('vr.product.bulknieuw', { items: r.items, mode: r.mode }, { msg: `${r.items.length} regel(s) verwerken in Autotask...` });
    if (x) { toast(`Verwerkt: ${x.created} nieuw product(en), ${x.stocked} aantal(len) in de Autotask-voorraad.${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g'); laad(true); }
  };
  const bulkWijzig = async () => {
    const r = await openModal((close) => <BulkWijzig lijst={d.products.filter((p) => psel.includes(p.id))} close={close} />, { wide: true });
    if (!r) return;
    if (!r.length) { toast('Niets gewijzigd.', 'g'); return; }
    const x = await act('vr.product.bulkwijzig', { items: r }, { msg: `${r.length} product(en) bijwerken in Autotask...` });
    if (x) { toast(`${x.ok} product(en) bijgewerkt.${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g'); setPsel([]); laad(true); }
  };
  const bulkWeg = async () => {
    if (!await ask(`${psel.length} product(en) uit de voorraadlijst halen?\n\nAutotask kan producten niet verwijderen; ze worden inactief.`, 'Weghalen', true)) return;
    const x = await act('vr.product.bulkweg', { ids: psel }, { msg: 'Producten weghalen...' });
    if (x) { toast(`${x.ok} product(en) weggehaald.${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g'); setPsel([]); laad(true); }
  };
  const bestellingWeg = async (o) => {
    if (await bestellingStoppen(o, 'geannuleerd')) laad(true);
  };

  const minimum = async (p) => {
    const r = await openModal((close) => <MinVenster p={p} close={close} />);
    if (r === null || r === undefined) return;
    if (await act('vr.min', { id: p.id, min: r }, { msg: 'Opslaan...' })) { toast(r ? `Minimum ${r}: zakt de voorraad eronder, dan komt ${naam(p)} vanzelf op de bestellijst.` : 'Geen minimum meer.', 'g'); laad(true); }
  };
  const w = telWerk(d);
  const kaart = (g) => { setDeel('werk'); setGroep(groep === g ? '' : g); };
  const naarPostvak = () => { setToonPostvak(true); setTimeout(() => postvakRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60); };
  const beheer = [
    d.canEdit && ['Nieuw product', Plus, () => bewerk(null), { uitleg: 'Eén product toevoegen aan de lijst' }],
    d.canEdit && ['Producten importeren', FileUp, async () => { const x = await productenImporteren(); if (x) laad(true); }, { uitleg: 'Uit een pakbon, factuur of Excel: ontbrekende producten in één keer' }],
    d.canEdit && ['Voorraad invoeren (veel tegelijk)', Boxes, bulkNieuw, { uitleg: 'Aantallen en producten plakken uit Excel' }],
    ['Postvak nalopen', RefreshCw, () => { setToonPostvak(true); setTimeout(() => inbox.current?.nalopen(), 50); }, { uitleg: 'Nieuwe pakbonnen, facturen en verzendmails nu ophalen (gaat ook vanzelf)' }],
    d.canReset && ['Autotask-voorraad opschonen', Eraser, opschonen, { uitleg: 'Eenmalig: de huidige voorraadregels in Autotask weghalen', gevaar: true }],
    ['Vernieuwen', RefreshCw, () => laad(true)],
  ];

  return (
    <>
      <SubNav los value={deel} onChange={(x) => { setDeel(x); setGroep(''); }} items={[['werk', 'Werklijst', ListChecks, w.jij || 0, 'Wat moet er gebeuren: bestellen, binnen melden, leveren'],
        ['producten', 'Producten', Package, 0, 'Alle producten met het aantal op voorraad']]}
        extra={deel === 'werk' ? 'Van aanvraag tot bij de klant: per regel één knop.' : 'Wat er op de plank ligt.'} />
    <div className="mg klanten breed vr-pagina sw">
      {/* v2.161: geen aparte paginakop meer (het kruimelpad noemt Voorraad al): kerncijfers en de knoppen staan samen in één rij */}
      <h2 className="vw-kop-h">Voorraad</h2>
      <div className="vw-top">
        <KpiStrook label="Voorraad in cijfers" items={[
          { key: 'jij', l: 'Aan jou', n: w.jij, s: w.jij ? 'hier kun je nu iets mee' : 'alles is bij', k: w.jij ? 'o' : 'g', stil: !w.jij, on: deel === 'werk' && groep === 'jij', onClick: () => kaart('jij'), title: 'Alleen tonen wat op jou wacht' },
          d.canEdit ? { key: 'best', l: 'Te bestellen', n: t.toOrder || 0, s: "aangevraagd of automatisch", k: t.toOrder ? 'o' : 'g', stil: !t.toOrder, on: deel === 'werk' && groep === 'jij', onClick: () => kaart('jij'), title: 'Aangevraagd door collega\'s of automatisch onder het minimum' }
            : { key: 'wacht', l: 'Wacht op bestellen', n: w.wacht, s: 'sales bestelt het', k: 'b', stil: !w.wacht, on: deel === 'werk' && groep === 'wacht', onClick: () => kaart('wacht') },
          { key: 'onder', l: 'Onderweg', n: w.onderweg, s: w.bezorgd ? `en ${w.bezorgd} bezorgd: meld binnen` : 'besteld, komt eraan', k: 'b', stil: !w.onderweg, on: deel === 'werk' && groep === 'onderweg', onClick: () => kaart('onderweg') },
          t.late > 0 && { key: 'laat', l: 'Te laat', n: t.late, s: 'verwachte datum is voorbij', k: 'r', on: deel === 'werk' && groep === 'laat', onClick: () => kaart('laat'), title: 'Verwachte of gewenste leverdatum voorbij en nog niet binnen of geleverd' },
          { key: 'leveren', l: 'Nog leveren', n: w.leveren, s: w.leveren ? 'binnen, nog niet bij de klant' : 'alles is bij de klant', k: w.leveren ? 'b' : 'g', stil: !w.leveren, on: deel === 'werk' && groep === 'leveren', onClick: () => kaart('leveren'), title: 'Binnen, maar nog niet geleverd aan de klant. Tot die tijd wacht Facturatie' },
          { key: 'op', l: 'Op voorraad', n: t.units || 0, s: `${t.inStock || 0} producten · ${eur(t.value)} inkoop`, k: 'g', stil: !t.units, on: deel === 'producten' && toon === 'op',
            onClick: () => { if (deel === 'producten' && toon === 'op') setToon('alle'); else { setDeel('producten'); setToon('op'); } }, title: 'Producten die op voorraad liggen' },
        ]} />
        <div className="vw-top-acties">
          <Btn v="p" icon={ShoppingCart} onClick={() => bestellen(null)}>Iets laten bestellen</Btn>
          <Btn icon={Upload} onClick={() => { setToonPostvak(true); setTimeout(() => inbox.current?.inlezen(), 50); }} title="PDF of foto van een pakbon of factuur: de app koppelt hem aan de bestelling">Pakbon inlezen</Btn>
          <Meer items={beheer} /></div>
      </div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.stockError && <Msg kind="warn">{d.stockError}</Msg>}
      {/* v2.161: te controleren pakbonnen en verzendmails: rustige balk bovenaan; bij 0 staat het blok ingeklapt onderaan */}
      {postvak > 0 && <div className="vw-controle" role="status"><FileText size={16} aria-hidden="true" />
        <span><b>{postvak} {postvak === 1 ? 'pakbon of verzendbericht' : 'pakbonnen of verzendberichten'} te controleren.</b> De app verwerkt alleen zelf wat zeker is; de rest wacht op een mens.</span>
        <Btn s icon={ListChecks} onClick={naarPostvak}>Nalopen</Btn></div>}

      {deel === 'werk' ? <VoorraadWerk d={d} laad={laad} startGroep={groep} onFilter={setGroep}
        acties={{ besteld, ontvangen, weg: bestellingWeg, bestellen, prijs: prijsInvullen }} />
        : <Producten d={d} lijst={lijst} q={q} setQ={setQ} toon={toon} setToon={setToon} merk={merk} setMerk={setMerk} merken={merken} sorteer={sorteer} setSorteer={setSorteer}
          psel={psel} setPsel={setPsel} acties={{ bewerk, weg, tel, bestellen, prijs: prijsInvullen, minimum, bulkWijzig, bulkWeg }} />}

      <section ref={postvakRef} className={`sw-groep vw-postvak${toonPostvak ? '' : ' dicht'}`}>
        <button type="button" className="sw-kop" aria-expanded={toonPostvak} onClick={() => setToonPostvak(!toonPostvak)}><FileText size={17} /><b>Pakbonnen en verzendmails</b><em>{postvak}</em><small>Komen vanzelf binnen uit het postvak en worden aan de bestelling gekoppeld</small></button>
        <div className="vw-postvak-in" hidden={!toonPostvak}><PakbonKaart ref={inbox} ingebed onChange={() => laad(true)} onTel={setPostvak} /></div>
      </section>
    </div>
    </>);
}

// v2.142: rustige productenlijst. Inkoop en marge alleen voor wie producten beheert; acties onder Meer.
function Producten({ d, lijst, q, setQ, toon, setToon, merk, setMerk, merken, sorteer, setSorteer, psel, setPsel, acties }) {
  const op = d.products.filter((p) => p.stock > 0).length;
  const laag = d.products.filter((p) => p.min > 0 && p.stock < p.min).length;
  const pas = (p) => (toon === 'laag' ? p.min > 0 && p.stock < p.min : true);
  const rijen = lijst.filter(pas);
  return (
    <div className="mg-kaart vr-producten vw-prod">
      <div className="vw-prodbalk">
        <div className="rk-pills" style={{ margin: 0 }}>{[['alle', `Alle (${d.products.length})`], ['op', `Op voorraad (${op})`], ['leeg', `Op (${d.products.length - op})`], laag > 0 && ['laag', `Onder minimum (${laag})`]].filter(Boolean).map(([k, l]) => <button type="button" key={k} className={toon === k ? 'on' : ''} onClick={() => setToon(k)}>{l}</button>)}</div>
        <div className="ts-zoek sw-zoek"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek merk, product of artikelnummer..." /></div>
        {merken.length > 1 && <select value={merk} onChange={(e) => setMerk(e.target.value)} aria-label="Merk"><option value="">Alle merken</option>{merken.map((m) => <option key={m}>{m}</option>)}</select>}
        <select value={sorteer} onChange={(e) => setSorteer(e.target.value)} aria-label="Sorteren">
          {[['merk', 'Merk (A-Z)'], ['naam', 'Product (A-Z)'], ['voorraadHoog', 'Meeste op voorraad'], ['voorraadLaag', 'Minste op voorraad'], ['verkoop', 'Hoogste prijs'], ...(d.canEdit ? [['marge', 'Hoogste marge']] : [])].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      </div>
      {d.canEdit && psel.length > 0 && <div className="sdq-bulk"><b>{psel.length} gekozen</b>
        <Btn s v="p" icon={Pencil} onClick={acties.bulkWijzig}>Bewerken</Btn><Btn s v="d" icon={Trash2} onClick={acties.bulkWeg}>Weghalen</Btn>
        <button className="linkknop" onClick={() => setPsel([])}>selectie wissen</button></div>}
      <table className="vw-tabel">
        <thead><tr>{d.canEdit && <th style={{ width: 28 }}><AllesVink ids={rijen.map((p) => p.id)} value={psel} onChange={setPsel} label="" /></th>}<th>Product</th><th style={{ textAlign: 'center' }}>Op voorraad</th>
          <th style={{ textAlign: 'right' }}>Prijs</th>{d.canEdit && <th style={{ textAlign: 'right' }}>Inkoop · marge</th>}<th /></tr></thead>
        <tbody>{rijen.map((p) => {
          const onder = p.min > 0 && p.stock < p.min;
          return (
            <tr key={p.id} className={psel.includes(p.id) ? 'gekozen' : ''}>
              {d.canEdit && <td><input type="checkbox" checked={psel.includes(p.id)} onChange={(e) => setPsel(e.target.checked ? [...psel, p.id] : psel.filter((x) => x !== p.id))} /></td>}
              <td><b>{naam(p)}</b><small className="vw-type">{[p.model, p.sku].filter(Boolean).join(' · ')}</small></td>
              <td style={{ textAlign: 'center', whiteSpace: 'nowrap' }}>
                <span className="vr-teller">
                  <button type="button" onClick={() => acties.tel(p, -1)} disabled={p.stock <= 0} title="Eén eraf (bijv. meegenomen zonder ticket)"><Minus size={13} /></button>
                  <b className={p.stock > 0 ? (onder ? 'laag' : '') : 'leeg'}>{p.stock}</b>
                  <button type="button" onClick={() => acties.tel(p, 1)} title="Eén erbij"><Plus size={13} /></button>
                </span>
                {p.min > 0 && <small className={`vw-min${onder ? ' onder' : ''}`} title="Zakt de voorraad onder het minimum, dan komt het vanzelf op de bestellijst">min {p.min}</small>}
              </td>
              <td style={{ textAlign: 'right' }}>{d.priceOpen?.[p.id] ? (d.canPrice ? <button className="linkknop" onClick={() => acties.prijs(p.id, p.name, p)}><Chip k="o">prijs invullen</Chip></button> : <Chip k="o">prijs volgt</Chip>) : <b>{eur(p.price)}</b>}</td>
              {d.canEdit && <td style={{ textAlign: 'right' }} className="vw-inkoop">{eur(p.cost)}<small>{p.price ? `${nl(((p.price - p.cost) / p.price) * 100, 0)}%` : '-'}</small></td>}
              <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                <Btn s icon={ShoppingCart} onClick={() => acties.bestellen(p)}>Laten bestellen</Btn>
                {d.canEdit && <Meer s label="" items={[['Bewerken', Pencil, () => acties.bewerk(p)], ['Minimumvoorraad', Gauge, () => acties.minimum(p), { uitleg: p.min ? `Nu ${p.min}. Daaronder komt het vanzelf op de bestellijst` : 'Daaronder komt het vanzelf op de bestellijst' }],
                  ['Uit de lijst halen', Trash2, () => acties.weg(p), { gevaar: true, uitleg: 'Wordt inactief in Autotask' }]]} />}
              </td>
            </tr>);
        })}</tbody>
      </table>
      {!rijen.length && (d.products.length
        ? <Leeg icon={SearchX} titel="Geen producten in deze selectie" uitleg="Het zoekwoord, merk of filter verbergt de producten."><Btn s onClick={() => { setQ(''); setMerk(''); setToon('alle'); }}>Alle producten tonen</Btn></Leeg>
        : <Leeg icon={Package} titel="Nog geen producten" uitleg={d.canEdit ? 'Voeg een product toe, of lees ze in één keer in uit een pakbon, factuur of Excel (knoppen bovenin).' : 'Sales of de directie voegt producten toe. Iets nodig? Gebruik Iets laten bestellen.'} />)}
    </div>);
}

function MinVenster({ p, close }) {
  const [v, setV] = useState(String(p.min || ''));
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Gauge size={18} />Minimumvoorraad: {naam(p)}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Zakt de voorraad onder dit aantal, dan zet de app het product vanzelf op de bestellijst (aangevuld tot het minimum). Nu op voorraad: {p.stock}. Leeg of 0 = geen minimum.</div>
    <label className="f">Minimum</label><input type="number" min={0} max={999} autoFocus value={v} onChange={(e) => setV(e.target.value)} style={{ width: 100 }} onKeyDown={(e) => e.key === 'Enter' && close(Math.max(0, +v || 0))} />
    <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" onClick={() => close(Math.max(0, +v || 0))}>Opslaan</button></div>
  </>);
}

function ProductVenster({ p, close }) {
  const [v, setV] = useState(p ? { brand: p.brand, name: p.name, model: p.model, sku: p.sku, cost: p.cost, price: p.price, description: p.description }
    : { brand: '', name: '', model: '', sku: '', cost: '', price: '', description: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const marge = Number(v.price) ? ((Number(v.price) - Number(v.cost || 0)) / Number(v.price)) * 100 : null;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Package size={18} />{p ? 'Product wijzigen' : 'Nieuw product'}</h3>
      <p className="hint">Het aantal op voorraad stel je hier niet in: dat volgt vanzelf uit Autotask (binnenmelden boekt bij, leveren op een ticket boekt af).</p>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Merk</label><input autoFocus value={v.brand} onChange={z('brand')} placeholder="Bijv. HP" style={{ width: 180 }} /></div>
        <div style={{ flex: 1, minWidth: 240 }}><label className="f">Productnaam</label><input value={v.name} onChange={z('name')} placeholder="Bijv. EliteBook 840 G11, 16 GB, 512 GB" style={{ width: '100%' }} /></div>
      </div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Type (fabrikant)</label><input value={v.model} onChange={z('model')} style={{ width: 200 }} /></div>
        <div><label className="f">Artikelnummer (SKU)</label><input value={v.sku} onChange={z('sku')} style={{ width: 180 }} /></div>
      </div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Inkoopprijs (excl. btw)</label><input type="number" step="0.01" value={v.cost} onChange={z('cost')} style={{ width: 150 }} /></div>
        <div><label className="f">Verkoopprijs (excl. btw)</label><input type="number" step="0.01" value={v.price} onChange={z('price')} style={{ width: 150 }} /></div>
        {marge != null && <div style={{ alignSelf: 'flex-end', paddingBottom: 8 }}>Marge <b>{nl(marge, 0)}%</b> ({eur(Number(v.price) - Number(v.cost || 0))})</div>}
      </div>
      <label className="f">Omschrijving (optioneel)</label>
      <textarea rows={3} value={v.description} onChange={z('description')} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!v.name.trim()} onClick={() => close({ ...(p ? { id: p.id } : {}), brand: v.brand.trim(), name: v.name.trim(), model: v.model.trim(), sku: v.sku.trim(),
          cost: Number(v.cost || 0), price: Number(v.price || 0), description: v.description })}>{p ? 'Opslaan' : 'Toevoegen'}</button></div>
    </>);
}

// Op de bestellijst: een bestaand product (p) of iets nieuws; optioneel voor een ticket
const bestelTekst = (x) => (x.waitsForApproval ? "Aangevraagd. Het wacht op akkoord van de klant; meld 'Klant akkoord' zodra dat er is, dan gaat de aanvraag naar sales."
  : x.mail ? `Op de bestellijst gezet. ${x.mail}` : 'Op de bestellijst gezet en sales per e-mail ingelicht.');

export function BestelVenster({ p, ticket, project, close, standaard }) {
  const [v, setV] = useState({ brand: p?.brand || '', name: p?.name || standaard || '', qty: 1, note: '', wait: true, wanted: '', responsibleKey: null, approval: false });
  const mw = useMedewerkers();
  const verantw = v.responsibleKey ?? (mw?.people.some((x) => x.key === mw.me) ? mw.me : '');   // standaard wie het aanvraagt
  const voorKlant = !!(ticket || project);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ShoppingCart size={18} />Laten bestellen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Komt op de bestellijst bij Voorraad; sales ziet het direct en bestelt het.{ticket ? <> Als het binnen is, komt het vanzelf op ticket <b>{ticket.number}</b>.</> : null}</div>
      {p ? <div style={{ margin: '8px 0' }}><b>{naam(p)}</b>{p.stock > 0 ? ` · nog ${p.stock} op voorraad` : ' · niet op voorraad'}</div> : (
        <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div><label className="f">Merk</label><input value={v.brand} onChange={z('brand')} style={{ width: 160 }} /></div>
          <div style={{ flex: 1, minWidth: 240 }}><label className="f">Wat moet er besteld worden?</label><input autoFocus value={v.name} onChange={z('name')} placeholder="Bijv. USB-C dockingstation" style={{ width: '100%' }} /></div>
        </div>)}
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Aantal</label><input type="number" min={1} value={v.qty} onChange={z('qty')} style={{ width: 90 }} /></div>
        <div style={{ flex: 1, minWidth: 240 }}><label className="f">Opmerking (optioneel)</label><input value={v.note} onChange={z('note')} placeholder="Bijv. een link naar de leverancier" style={{ width: '100%' }} /></div>
      </div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">{voorKlant ? 'Klant wil het hebben op (optioneel)' : 'Nodig op (optioneel)'}</label><input type="date" value={v.wanted} onChange={z('wanted')} /></div>
        <div><label className="f">Verantwoordelijke (volgt het op)</label><Verantwoordelijke d={mw} value={verantw} onChange={(x) => setV({ ...v, responsibleKey: x })} /></div>
      </div>
      <BestelCheck ticketId={ticket?.id || null} projectId={project?.id || null} productId={p?.id || null} brand={v.brand} name={v.name} qty={v.qty} />
      {voorKlant && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={v.approval} onChange={(e) => setV({ ...v, approval: e.target.checked })} />
        <span>De klant moet nog <b>akkoord</b> geven: pas bestellen als dat er is</span></label>}
      {ticket && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={v.wait} onChange={(e) => setV({ ...v, wait: e.target.checked })} />
        <span>Ticketstatus van {ticket.number} laten meelopen: eerst <b>wachten op collega</b> (sales bestelt), dan <b>wachten op leverancier</b> (onderweg), binnen = weer In Progress</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!p && !v.name.trim()} onClick={() => close({ productId: p?.id || null, brand: v.brand.trim(), name: v.name.trim(), qty: Math.max(1, parseInt(v.qty, 10) || 1),
          note: v.note.trim(), ticketId: ticket?.id || null, ticketNumber: ticket?.number || null, company: ticket?.company || null, wait: !!ticket && v.wait,
          wanted: v.wanted || null, responsibleKey: verantw || null, responsible: mw?.people.find((x) => x.key === verantw)?.name || null, approval: voorKlant && v.approval })}>{voorKlant && v.approval ? 'Aanvragen, wacht op akkoord' : 'Op de bestellijst'}</button></div>
    </>);
}

function PrijsVenster({ name, p, close }) {
  const [v, setV] = useState({ cost: p?.cost ? String(p.cost) : '', price: p?.price ? String(p.price) : '' });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Euro size={18} />Prijs invullen: {name}</h3>
      <div className="row" style={{ gap: 12 }}>
        <div><label className="f">Inkoopprijs (excl. btw)</label><input type="number" step="0.01" value={v.cost} onChange={(e) => setV({ ...v, cost: e.target.value })} style={{ width: 150 }} /></div>
        <div><label className="f">Verkoopprijs (excl. btw)</label><input type="number" step="0.01" value={v.price} autoFocus onChange={(e) => setV({ ...v, price: e.target.value })} style={{ width: 150 }} /></div>
      </div>
      <div className="hint">Ook op de tickets waar dit product nog zonder prijs op staat (niet gefactureerd).</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={v.price === ''} onClick={() => close({ price: Number(v.price), ...(v.cost !== '' ? { cost: Number(v.cost) } : {}) })}><CheckCircle2 size={14} /> Opslaan</button></div>
    </>);
}

// v2.142: bestaat het product (bijna) al in de lijst? Dan voorstellen, zodat er geen dubbele producten ontstaan.
const woorden = (t) => String(t || '').toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 1);
export function lijktOp(o, producten) {
  const w = woorden(`${o.brand} ${o.name}`);
  if (!w.length) return null;
  let best = null;
  for (const p of producten) {
    const pw = new Set(woorden(`${p.brand} ${p.name} ${p.model}`));
    const score = w.filter((x) => pw.has(x)).length / w.length;
    if (score >= 0.75 && (!best || score > best.score)) best = { p, score };
  }
  return best?.p || null;
}

function BinnenVenster({ o, producten, close, uitVoorraad = false }) {
  const bestaand = o.productId ? producten.find((p) => p.id === o.productId) : null;
  const [voorstel] = useState(() => (bestaand ? null : lijktOp(o, producten)));
  const [koppel, setKoppel] = useState(bestaand ? String(bestaand.id) : voorstel ? String(voorstel.id) : '');
  const [v, setV] = useState({ qty: o.qty, brand: o.brand || '', name: o.name || '', model: '', sku: '', cost: o.cost != null ? String(o.cost) : '', price: '' });
  const [hervat, setHervat] = useState(true);
  const [bijKlant, setBijKlant] = useState(false);
  const [extra, setExtra] = useState('');
  const [prijs, setPrijs] = useState('');   // inkoopprijs op de pakbon of factuur (alleen als die er staat)
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const nieuw = !koppel;
  const n = Math.max(1, parseInt(v.qty, 10) || 1);
  const meer = !uitVoorraad && o.qty > 0 && n > o.qty ? n - o.qty : 0;
  const voorKlant = !!(o.ticketId || o.projectId);
  const waarheen = meer ? (!voorKlant || o.charged ? 'voorraad' : extra) : '';
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><PackageCheck size={18} />{uitVoorraad ? 'Uit de voorraad leveren' : 'Binnengekomen'}</h3>
      {uitVoorraad && <Msg kind="info">Het product ligt er al: er wordt niets besteld. {bestaand ? <>Op voorraad volgens de app: <b>{bestaand.stock ?? 0}</b>. </> : null}
        Staat er te weinig in de voorraad (bijv. nog niet ingevoerd), dan vult de app alleen het tekort aan, zodat de voorraad daarna klopt.</Msg>}
      <div className="hint" style={{ marginTop: 0 }}>{o.qty}x {naam(o)}{o.ticketNumber ? <> · gaat direct op ticket <b>{o.ticketNumber}</b>{o.company ? ` (${o.company})` : ''}</> : o.projectId ? <> · gaat direct op project <b>{o.projectName}</b>{o.taskTitle ? ` (taak ${o.taskTitle})` : ''}</> : ' · gaat op voorraad'}{o.price != null && (o.ticketNumber || o.projectId) ? <> · tegen de offerteprijs <b>{`€ ${Number(o.price).toFixed(2).replace('.', ',')}`}</b> per stuk{o.quoteNumber ? ` (offerte ${o.quoteNumber})` : ''}</> : null}</div>
      <label className="f">{uitVoorraad ? "Aantal" : "Aantal binnen"}</label><input type="number" min={1} value={v.qty} onChange={z('qty')} style={{ width: 90 }} />
      {!uitVoorraad && n < o.qty && <div className="hint" style={{ margin: '4px 0 0' }}>Minder dan besteld: de overige {o.qty - n} blijven op de bestellijst staan als 'deels binnen'.</div>}
      {meer > 0 && <Msg kind="warn">Er zijn er <b>{o.qty}</b> besteld en je meldt er <b>{n}</b>. Tel het nog eens na. Klopt het, dan komt het als afwijking bij de bestelling te staan.
        {voorKlant && !o.charged ? <div style={{ marginTop: 6 }}>
          <label className="chk"><input type="radio" name="extra" checked={extra === 'voorraad'} onChange={() => setExtra('voorraad')} /><span>De {meer} extra op voorraad zetten</span></label>
          <label className="chk"><input type="radio" name="extra" checked={extra === 'klant'} onChange={() => setExtra('klant')} /><span>Alles voor de klant ({n} stuks op het ticket of project)</span></label></div>
          : <> De {meer} extra {meer === 1 ? 'gaat' : 'gaan'} op voorraad.</>}</Msg>}
      {!uitVoorraad && !(!bestaand && nieuw) && <><label className="f">Inkoopprijs per stuk volgens de pakbon of factuur (optioneel)</label>
        <input type="number" step="0.01" min={0} value={prijs} onChange={(e) => setPrijs(e.target.value)} placeholder={o.cost != null ? String(o.cost) : ''} style={{ width: 150 }} />
        {o.cost != null && prijs !== '' && Math.abs(Number(prijs) - Number(o.cost)) > 0.05 && <div className="hint" style={{ margin: '4px 0 0' }}>Op de bestelling staat {eur(o.cost)}: het verschil wordt als afwijking vastgelegd.</div>}</>}
      {!bestaand && <>
        <label className="f">Product</label>
        <select value={koppel} onChange={(e) => setKoppel(e.target.value)} style={{ width: 'auto', minWidth: 320 }}>
          <option value="">Nieuw product aanmaken</option>{producten.map((p) => <option key={p.id} value={p.id}>{naam(p)}</option>)}
        </select>
        {voorstel && koppel === String(voorstel.id) && <div className="hint" style={{ margin: '4px 0 0' }}>Voorgesteld: dit product staat al in de lijst. Klopt het niet? Kies Nieuw product aanmaken.</div>}
        {nieuw && <>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
            <div><label className="f">Merk</label><input value={v.brand} onChange={z('brand')} style={{ width: 160 }} /></div>
            <div style={{ flex: 1, minWidth: 220 }}><label className="f">Productnaam</label><input value={v.name} onChange={z('name')} style={{ width: '100%' }} /></div>
          </div>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
            <div><label className="f">Inkoopprijs (excl. btw)</label><input type="number" step="0.01" value={v.cost} onChange={z('cost')} style={{ width: 150 }} /></div>
            <div><label className="f">Verkoopprijs (excl. btw)</label><input type="number" step="0.01" value={v.price} onChange={z('price')} style={{ width: 150 }} /></div>
            <div><label className="f">Artikelnummer</label><input value={v.sku} onChange={z('sku')} style={{ width: 160 }} /></div>
          </div>
          <div className="hint">Het product komt in Autotask (zodat het op tickets en de factuur kan). <b>Weet je de prijs niet? Laat hem leeg</b>: je kunt gewoon verder,
            sales/de administratie krijgt een melding en vult hem later in. De tickets waar het al op staat krijgen de prijs dan vanzelf.</div>
        </>}
      </>}
      {o.ticketNumber && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={hervat} onChange={(e) => setHervat(e.target.checked)} />
        <span>Ticket {o.ticketNumber} <b>hervatten</b> (wachten op leverancier is voorbij)</span></label>}
      {voorKlant && !uitVoorraad && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={bijKlant} onChange={(e) => setBijKlant(e.target.checked)} />
        <span>Is meteen ook <b>geleverd aan de klant</b> (bijv. rechtstreeks daar bezorgd).{o.deliver ? ' Anders wacht de factuur tot je dat meldt.' : ''}</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={(nieuw && !bestaand && !v.name.trim()) || (meer > 0 && !waarheen)}
          onClick={() => close({ resume: !!o.ticketNumber && hervat, qty: n, ...(waarheen ? { extra: waarheen } : {}), ...(bijKlant ? { delivered: true } : {}), ...(!uitVoorraad && prijs !== '' && (bestaand || koppel) ? { cost: Number(prijs) } : {}), ...(bestaand ? {} : koppel ? { productId: +koppel } : { brand: v.brand.trim(), name: v.name.trim(), sku: v.sku.trim(), ...(v.cost !== '' ? { cost: Number(v.cost) } : {}), ...(v.price !== '' ? { price: Number(v.price) } : {}) }) })}>
          <CheckCircle2 size={14} /> {uitVoorraad ? 'Uit voorraad leveren' : 'Binnen melden'}</button></div>
    </>);
}

// ================================================================ product(en) op een ticket
export async function productenOpTicket(t) {
  return openModal((close) => <TicketProducten t={t} close={close} />, { wide: true });
}

function TicketProducten({ t, close }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [kies, setKies] = useState(null);   // {p, qty, price}
  const [bestel, setBestel] = useState(null);
  const [gewijzigd, setGewijzigd] = useState(false);
  const [voor, setVoor] = useState(t.contactId || null);   // gebruiker bij de klant (Configuration Item in Autotask)
  const laad = () => api('vr.ticket', { ticketId: t.id, companyId: t.companyId ?? null }, { quiet: true }).then((r) => { setD(r); if (r.repaired?.length) { setGewijzigd(true); toast('Automatisch rechtgezet: ' + r.repaired.join(' '), 'g'); } }).catch((e) => setD({ error: e.message, charges: [], products: [], orders: [] }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const lijst = (d?.products || []).filter((p) => !q || `${p.brand} ${p.name} ${p.model} ${p.sku}`.toLowerCase().includes(q.toLowerCase())).slice(0, 40);
  const toevoegen = async (force) => {
    const x = await act('vr.ticket.product', { ticketId: t.id, ticketNumber: t.number, productId: kies.p.id, qty: Math.max(1, parseInt(kies.qty, 10) || 1),
      price: kies.price === '' ? null : Number(kies.price), force: !!force, contactId: voor || null }, { msg: 'Product op het ticket zetten...' });
    if (x) { toast(`${naam(kies.p)} op het ticket gezet (${eur(x.amount)})${x.assigned ? `, toegewezen aan ${x.assigned}` : ''}.${[x.assignError, x.stockError, x.priceError].filter(Boolean).map((y) => ` ${y}`).join('')}`, x.assignError ? 'e' : x.stockError || x.priceError ? 'w' : 'g'); setKies(null); setQ(''); setGewijzigd(true); laad(); }
  };
  const bestellen = async (r) => {
    setBestel(null);
    const x = r && await act('vr.bestellen', { ...r, contactId: r.contactId || voor || null }, { msg: 'Op de bestellijst zetten en sales mailen...' });
    if (x) { toast(x.mail || x.waitsForApproval ? bestelTekst(x) : 'Op de bestellijst gezet en sales per e-mail ingelicht. Als het binnen is komt het op dit ticket.', x.mail ? 'e' : 'g'); laad(); }
  };
  const weg = async (ch, vanBestelling) => {
    if (!await ask(`${nl(ch.qty, 0)}x ${ch.name} van het ticket halen?${vanBestelling ? ' Het komt van een bestelling die nog loopt, dus de voorraad verandert niet.' : ' Het gaat terug op voorraad.'}`, 'Weghalen')) return;
    const x = await act('vr.ticket.product.weg', { ticketId: t.id, id: ch.id }, { msg: 'Bijwerken...' });
    if (x) { if (x.stockError) toast(x.stockError, 'w'); setGewijzigd(true); laad(); }
  };
  const tekort = kies && kies.p.stock < (parseInt(kies.qty, 10) || 1);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><PackagePlus size={18} />Product op ticket {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.title}{t.company ? ` · ${t.company}` : ''}. Het product wordt gefactureerd (verkoopprijs) samen met de uren, ook als de uren onder een contract vallen.</div>
      {!d ? <Loading text="Producten ophalen..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <OpTicket t={t} d={d} weg={weg} klaar={() => { setGewijzigd(true); laad(); }} />
        <Corrigeren t={t} d={d} klaar={() => { setGewijzigd(true); laad(); }} />
        {bestel ? <div className="card" style={{ padding: 12 }}><BestelVenster p={bestel.p} standaard={bestel.q} ticket={t} close={bestellen} /></div>
          : kies ? (
            <div className="card" style={{ padding: 12 }}>
              <b>{naam(kies.p)}</b> <span className="hint">· {kies.p.stock > 0 ? `${kies.p.stock} op voorraad` : 'niet op voorraad'}</span>
              <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
                <div><label className="f">Aantal</label><input type="number" min={1} autoFocus value={kies.qty} onChange={(e) => setKies({ ...kies, qty: e.target.value })} style={{ width: 90 }} /></div>
                <div><label className="f">Verkoopprijs per stuk</label><input type="number" step="0.01" value={kies.price} onChange={(e) => setKies({ ...kies, price: e.target.value })} style={{ width: 140 }} /></div>
                <div style={{ alignSelf: 'flex-end', paddingBottom: 8 }}>Samen <b>{eur((parseInt(kies.qty, 10) || 1) * Number(kies.price || 0))}</b></div>
              </div>
              <GebruikerKiezen companyId={t.companyId} company={t.company} value={voor} onChange={setVoor} />
              {tekort && <Msg kind="warn">Niet genoeg op voorraad. Zet het op de bestellijst (het komt dan vanzelf op dit ticket als het binnen is), of voeg het toch toe als het er wel ligt.</Msg>}
              <div className="btns" style={{ marginTop: 8 }}>
                <Btn s onClick={() => setKies(null)}>Terug</Btn>
                {tekort ? <><Btn s v="p" icon={ShoppingCart} onClick={() => { setBestel({ p: kies.p }); setKies(null); }}>Laten bestellen</Btn><Btn s onClick={() => toevoegen(true)}>Toch toevoegen</Btn></>
                  : <Btn s v="p" icon={PackagePlus} onClick={() => toevoegen(false)}>Op het ticket</Btn>}
              </div>
            </div>) : <>
            <SearchBox value={q} onChange={setQ} placeholder="Zoek product uit de voorraad..." />
            <div className="list" style={{ maxHeight: 280, marginTop: 6 }}>
              {lijst.map((p) => (
                <div key={p.id} className="li" onClick={() => setKies({ p, qty: 1, price: p.price })}>
                  <span className="m"><b>{naam(p)}</b>{p.model || p.sku ? <span className="hint" style={{ margin: 0 }}> · {[p.model, p.sku].filter(Boolean).join(' · ')}</span> : null}</span>
                  <span>{eur(p.price)}</span>{p.stock > 0 ? <Chip k="g">{p.stock} op voorraad</Chip> : <Chip k="o">niet op voorraad</Chip>}
                </div>))}
              {!lijst.length && <div className="li empty">{q ? 'Niet gevonden in de voorraad.' : 'Nog geen producten.'}</div>}
            </div>
            <div className="btns" style={{ marginTop: 8 }}><Btn s icon={ShoppingCart} onClick={() => setBestel({ p: null, q })}>Staat er niet bij: laten bestellen</Btn></div>
          </>}
      </>}
      <div className="foot"><button className="btn p" onClick={() => close(gewijzigd)}>Klaar</button></div>
    </>);
}

// v2.126.1: wat er op dit ticket staat, per product: aantal op het ticket, waar het vandaan komt (voorraad, aangevraagd, onderweg)
// en wat er niet klopt (meer besteld dan op het ticket, dubbele regels, naam/prijs wijkt af van de voorraad), met de knop om het op te lossen.
function OpTicket({ t, d, weg, klaar }) {
  const [stop, setStop] = useState(null);   // bestelling annuleren met reden, in ditzelfde venster
  const orders = d.orders || [];
  const groepen = [];
  const per = {};
  (d.charges || []).forEach((c) => {
    const k = c.productId ? `p${c.productId}` : `c${c.id}`;
    if (!per[k]) { per[k] = { k, productId: c.productId, name: c.name, charges: [], orders: [] }; groepen.push(per[k]); }
    per[k].charges.push(c);
  });
  orders.forEach((o) => {
    const k = o.productId ? `p${o.productId}` : `o${o.id}`;
    if (!per[k]) { per[k] = { k, productId: o.productId, name: naam(o), charges: [], orders: [] }; groepen.push(per[k]); }
    per[k].orders.push(o);
  });
  if (!groepen.length) return null;
  const totaal = (d.charges || []).reduce((s2, c) => s2 + (c.billable ? c.amount : 0), 0);
  const bijwerken = async (c) => { if (await act('vr.ticket.product.bijwerken', { ticketId: t.id, id: c.id }, { msg: 'Bijwerken...' })) { toast('Naam en prijs gelijk aan de voorraad.', 'g'); klaar(); } };
  const bestellingWeg = (o) => setStop(o);
  const stopKlaar = async (r) => { const o = stop; setStop(null); if (r && await stopUitvoeren(o, r, { ticketId: t.id })) klaar(); };
  if (stop) return <div className="card" style={{ padding: 12 }}><StopFormulier o={stop} kind="geannuleerd" close={stopKlaar} /></div>;
  return (
    <div className="card vrk-op">
      <b>Op dit ticket</b>
      {groepen.map((g) => {
        const op = g.charges.reduce((s2, c) => s2 + c.qty, 0);
        const besteld = g.orders.filter((o) => o.status === 'besteld').reduce((s2, o) => s2 + (o.qty || 0), 0);
        const aangevraagd = g.orders.filter((o) => o.status !== 'besteld').reduce((s2, o) => s2 + (o.qty || 0), 0);
        // spookbestelling: 'al besteld' ingevoerd zonder leverancier/inkooporder, terwijl er een echte bestelling van hetzelfde product bij dit ticket hoort
        const echt = (o) => !!(o.supplier || o.poNumber || o.poId);
        const spook = g.orders.some(echt) ? g.orders.filter((o) => o.status === 'besteld' && !echt(o)) : [];
        const komt = besteld + aangevraagd - spook.reduce((s2, o) => s2 + (o.qty || 0), 0);
        return (
          <div key={g.k} className="vrk-groep">
            <div className="vrk-kop">
              <b>{g.name}</b>
              <span className="vrk-tel">Op het ticket: <b>{nl(op, 0)}</b></span>
              {komt > 0 && <span className="vrk-tel">{besteld - spook.reduce((s2, o) => s2 + (o.qty || 0), 0) > 0 && <Chip k="g">{besteld - spook.reduce((s2, o) => s2 + (o.qty || 0), 0)} onderweg</Chip>}{aangevraagd > 0 && <Chip k="o">{aangevraagd} aangevraagd</Chip>}</span>}
              {!komt && op > 0 && g.productId && <span className="vrk-tel"><Chip k="mu">uit de voorraad</Chip></span>}
            </div>
            {spook.map((o) => <Msg key={o.id} kind="warn">De bestelling van {o.qty}x zonder leverancier en zonder inkooporder is waarschijnlijk dubbel ingevoerd (als 'al besteld' bij het aanmaken van het ticket); de echte bestelling staat eronder of erboven. Er hoeft niets afgezegd te worden.
              {' '}<Btn s onClick={() => bestellingWeg(o)}>Deze dubbele bestelling weghalen</Btn></Msg>)}
            {g.charges.length > 1 && <Msg kind="warn">Dit product staat {g.charges.length} keer op het ticket (samen {nl(op, 0)}). Haal de regel weg die te veel is.</Msg>}
            {komt > 0 && op > komt && <Msg kind="warn">Er staan er {nl(op, 0)} op het ticket, maar er komen er {komt} via bestellingen. Klopt het aantal op het ticket?</Msg>}
            {komt > 0 && op === 0 && g.productId && <Msg kind="warn">Er {komt === 1 ? 'komt' : 'komen'} er {komt} via bestellingen voor dit ticket, maar het product staat nog niet op het ticket (wordt dus niet gefactureerd).
              {' '}<Btn s onClick={async () => { if (await act('vr.bestelling.koppel', { ticketId: t.id, orderId: g.orders[0].id, charge: true, qty: komt }, { msg: 'Op het ticket zetten...' })) klaar(); }}>{komt}x op het ticket zetten</Btn>
              {g.orders.length > 1 && ' Of haal eerst de bestelling weg die dubbel is.'}</Msg>}
            {komt > op && op > 0 && <Msg kind="warn">Er {komt === 1 ? 'komt' : 'komen'} er {komt} via bestellingen, maar er {op === 1 ? 'staat' : 'staan'} er {nl(op, 0)} op het ticket. Pas het aantal op het ticket aan, of haal de bestelling weg die te veel is.</Msg>}
            {g.charges.map((c) => (
              <div key={c.id} className="vrk-regel">
                <span style={{ flex: 1 }}>Ticketregel{c.name !== g.name ? `: ${c.name}` : ''}{!c.billable && <Chip k="mu">niet factureerbaar</Chip>}{c.billed && <Chip k="g">gefactureerd</Chip>}</span>
                {!c.billed && <AantalWijzig key={c.qty} c={c} t={t} klaar={klaar} />}
                <b>{eur(c.amount)}</b>
                {!c.billed && <Btn s icon={Trash2} onClick={() => weg(c, komt > 0)} title="Deze regel van het ticket halen" />}
                {c.current && <div className="vrk-oud">In de voorraad heet dit nu <b>{c.current.name}</b> ({eur(c.current.price)} per stuk).
                  {' '}<Btn s onClick={() => bijwerken(c)}>Ticketregel bijwerken</Btn></div>}
              </div>))}
            {g.orders.map((o) => (
              <div key={o.id} className="vrk-regel">
                <span style={{ flex: 1 }}>Bestelling {o.qty}x · {o.status === 'besteld' ? `besteld${o.supplier ? ` bij ${o.supplier}` : ''}, onderweg` : o.approval === 'wacht' ? 'wacht op akkoord van de klant' : 'aangevraagd, nog niet besteld'}{o.orderedAt ? ` · ${String(o.orderedAt).slice(0, 10)}` : ''}</span>
                <Btn s icon={Trash2} onClick={() => bestellingWeg(o)} title="Bestelling annuleren (dubbel of niet nodig)" />
              </div>))}
          </div>);
      })}
      <div style={{ textAlign: 'right', marginTop: 6 }}>Producten samen <b>{eur(totaal)}</b> excl. btw</div>
    </div>);
}

// v2.126: aantal van een product op het ticket corrigeren (bijv. 1 i.p.v. 2 gekozen bij het aanmaken)
function AantalWijzig({ c, t, klaar }) {
  const [n, setN] = useState(String(nl(c.qty, 0)));
  const anders = (parseInt(n, 10) || 0) !== Math.round(c.qty);
  const opslaan = async () => {
    const x = await act('vr.ticket.product.aantal', { ticketId: t.id, ticketNumber: t.number, id: c.id, qty: parseInt(n, 10) || 1 }, { msg: 'Aantal aanpassen...' });
    if (x) { toast(x.stockError || `Aantal aangepast naar ${x.qty}.`, x.stockError ? 'e' : 'g'); klaar(); }
  };
  return <span style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
    <input type="number" min={1} value={n} onChange={(e) => setN(e.target.value)} style={{ width: 60 }} title="Aantal wijzigen" />
    {anders && <Btn s v="p" onClick={opslaan}>Opslaan</Btn>}
  </span>;
}

// v2.126: achteraf corrigeren op het ticket: een bestelling die al loopt koppelen, en licenties/diensten op het contract bijstellen
// (bijv. bij een vaste prijs-ticket 1 i.p.v. 2 gekozen).
function Corrigeren({ t, d, klaar }) {
  const [open, setOpen] = useState('');
  const [q, setQ] = useState('');
  const [kies, setKies] = useState(null);   // {o, qty, charge}
  const [lo, setLo] = useState(null);
  const [dq, setDq] = useState('');
  const [dienst, setDienst] = useState(null);   // {kind, id, name, qty}
  const [sCon, setSCon] = useState('');
  const companyId = t.companyId ?? d.companyId;
  useEffect(() => {
    if (open !== 'dienst' || lo || companyId == null) return;
    api('sa.vp.opties', { companyId }, { quiet: true }).then((r) => {
      setLo(r);
      const c = (r.contracts || []).find((x) => x.default && x.kind !== 'other') || (r.contracts || []).find((x) => x.kind !== 'other');
      setSCon(c ? String(c.id) : 'nieuw-tm');
    }).catch((e) => setLo({ error: e.message }));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const lijst = (d.linkable || []).filter((o) => !q || `${o.brand} ${o.name} ${o.company || ''} ${o.ticketNumber || ''} ${o.supplier || ''}`.toLowerCase().includes(q.toLowerCase())).slice(0, 12);
  const koppel = async () => {
    const x = await act('vr.bestelling.koppel', { ticketId: t.id, orderId: kies.o.id, charge: !kies.op, qty: kies.o.qty || 1 }, { msg: 'Bestelling koppelen...' });
    if (x) { toast(`Bestelling gekoppeld aan ${t.number}${x.previous ? ` (stond bij ${x.previous})` : ''}.`, 'g'); setKies(null); setOpen(''); klaar(); }
  };
  const dienstOpslaan = async () => {
    const n = parseInt(dienst.qty, 10) || 0;
    if (!n) return;
    const x = await act('sa.vp.dienst', { ticketId: t.id, services: [{ kind: dienst.kind, id: dienst.id, name: dienst.name, qty: n }], serviceContractId: sCon }, { msg: 'Contract bijwerken...' });
    if (x) { toast(`Op het contract: ${x.services.join('; ')}${x.errors?.length ? ` · niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors?.length ? 'e' : 'g'); setDienst(null); setOpen(''); klaar(); }
  };
  const alle = lo && !lo.error ? [...(lo.bundles || []).map((x) => ({ ...x, kind: 'bundle' })), ...(lo.services || []).map((x) => ({ ...x, kind: 'service' }))] : [];
  return (
    <div className="card vrk-corr">
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <b style={{ marginRight: 'auto' }}>Corrigeren</b>
        <Btn s icon={Truck} v={open === 'order' ? 'p' : ''} onClick={() => setOpen(open === 'order' ? '' : 'order')}>Lopende bestelling koppelen</Btn>
        <Btn s icon={Package} v={open === 'dienst' ? 'p' : ''} onClick={() => setOpen(open === 'dienst' ? '' : 'dienst')}>Licentie / dienst bijstellen</Btn>
      </div>
      {open === 'order' && (kies ? (
        <div style={{ marginTop: 8 }}>
          <b>{kies.o.qty}x {naam(kies.o)}</b> <Chip k={kies.o.status === 'besteld' ? 'g' : 'o'}>{kies.o.status === 'besteld' ? 'onderweg' : 'aangevraagd'}</Chip>
          {kies.o.ticketNumber && <Msg kind="warn">Deze bestelling hoort nu bij ticket {kies.o.ticketNumber}; na koppelen hoort hij bij {t.number}. Staat het product daar al op, haal het daar dan weg.</Msg>}
          <div className="hint" style={{ margin: '6px 0 0' }}>{kies.op
            ? <>Dit product staat al op het ticket ({nl(kies.op, 0)}x); er komt geen tweede regel bij. Klopt het aantal niet, pas het dan aan bij 'Op dit ticket'.</>
            : <>Het product komt met {kies.o.qty}x op het ticket (van de bestelling, niet van de voorraad). Als het binnen is, komt het er niet nog een keer op.</>}</div>
          <div className="btns" style={{ marginTop: 6 }}><Btn s onClick={() => setKies(null)}>Terug</Btn><Btn s v="p" icon={Truck} onClick={koppel}>Koppelen aan {t.number}</Btn></div>
        </div>) : <>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek bestelling (product, klant, ticket, leverancier)..." />
        <div className="list" style={{ maxHeight: 220, marginTop: 6 }}>
          {lijst.map((o) => (
            <div key={o.id} className="li" onClick={() => setKies({ o, qty: o.qty || 1, op: (d.charges || []).filter((c) => o.productId && c.productId === o.productId).reduce((s2, c) => s2 + c.qty, 0) })}>
              <span className="m"><b>{o.qty}x {naam(o)}</b><span className="hint" style={{ margin: 0 }}>{o.company ? ` · ${o.company}` : ''}{o.ticketNumber ? ` · bij ${o.ticketNumber}` : ' · zonder ticket'}{o.supplier ? ` · ${o.supplier}` : ''}</span></span>
              <Chip k={o.status === 'besteld' ? 'g' : 'o'}>{o.status === 'besteld' ? 'onderweg' : 'aangevraagd'}</Chip>
            </div>))}
          {!lijst.length && <div className="li empty">Geen lopende bestellingen{q ? ' gevonden' : ''}.</div>}
        </div></>)}
      {open === 'dienst' && (companyId == null ? <Msg kind="warn">De klant van dit ticket is niet bekend.</Msg> : lo === null ? <Loading text="Contracten en diensten ophalen..." /> : lo.error ? <Msg kind="warn">{lo.error}</Msg> : dienst ? (
        <div style={{ marginTop: 8 }}>
          <b>{dienst.name}</b>
          <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap', marginTop: 4 }}>
            <span>Erbij (+) of eraf (-)</span>
            <input type="number" value={dienst.qty} onChange={(e) => setDienst({ ...dienst, qty: e.target.value })} style={{ width: 70 }} />
            <span>op</span>
            <select value={sCon} onChange={(e) => setSCon(e.target.value)} style={{ width: 'auto', minWidth: 240 }}>
              {(lo.contracts || []).filter((c) => c.kind !== 'other').map((c) => <option key={c.id} value={c.id}>{c.name}{c.default ? ' (standaard)' : ''}</option>)}
              <option value="nieuw-tm">+ Nieuw Time &amp; Materials-contract</option>
            </select>
          </div>
          <div className="hint">Bijv. 1 telefonielicentie gekozen maar het moeten er 2 zijn: vul <b>1</b> in. Komt als maandwijziging bij dit ticket (Facturatie &gt; Maandwijzigingen).</div>
          <div className="btns" style={{ marginTop: 6 }}><Btn s onClick={() => setDienst(null)}>Terug</Btn><Btn s v="p" disabled={!(parseInt(dienst.qty, 10) || 0)} onClick={dienstOpslaan}>Contract bijwerken</Btn></div>
        </div>) : <>
        <SearchBox value={dq} onChange={setDq} placeholder="Zoek licentie of dienst (bijv. telefonie)..." />
        <div className="list" style={{ maxHeight: 220, marginTop: 6 }}>
          {alle.filter((x) => dq.toLowerCase().split(/\s+/).every((w) => x.name.toLowerCase().includes(w))).slice(0, 15).map((x) => (
            <div key={`${x.kind}${x.id}`} className="li" onClick={() => setDienst({ kind: x.kind, id: x.id, name: x.name, qty: 1 })}>
              <span className="m"><b>{x.name}</b>{x.kind === 'bundle' && <Chip k="b">pakket</Chip>}</span>
              {x.qty != null && <span className="hint" style={{ margin: 0 }}>nu {x.qty} op het contract</span>}
            </div>))}
        </div></>)}
    </div>);
}

// ---------------------------------------------------------------- bulk: meerdere producten toevoegen (ook plakken uit Excel) en wijzigen
const LEGE_REGEL = { brand: '', name: '', model: '', sku: '', cost: '', price: '', stock: '' };
const BULK_KOL = [['brand', 'Merk', 110, 'text'], ['name', 'Product', 220, 'text'], ['model', 'Type', 110, 'text'], ['sku', 'Artikelnr.', 110, 'text'],
  ['cost', 'Inkoop', 80, 'number'], ['price', 'Verkoop', 80, 'number'], ['stock', 'Aantal', 70, 'number']];

// Voorraad invoeren in bulk: regels intikken of plakken uit Excel. Bestaat het product al (zelfde artikelnummer, of merk + naam),
// dan komt het aantal erbij (of wordt het de telling); anders wordt het product aangemaakt. Alles in Autotask.
function BulkNieuw({ close }) {
  const [regels, setRegels] = useState([{ ...LEGE_REGEL }, { ...LEGE_REGEL }, { ...LEGE_REGEL }]);
  const [plak, setPlak] = useState('');
  const [mode, setMode] = useState('add');
  const zet = (i, k, w) => setRegels(regels.map((r, j) => (j === i ? { ...r, [k]: w } : r)));
  const getal = (t) => String(t || '').replace(/[€\s]/g, '').replace(/\.(?=\d{3}(\D|$))/g, '').replace(',', '.');
  const verwerk = () => {   // kolommen: merk, product, type, artikelnr., inkoop, verkoop, aantal (tab of ;); 6 kolommen = zonder artikelnr.
    const nieuw = plak.split(/\r?\n/).map((l) => l.split(/\t|;/)).filter((k) => k.some((x) => x.trim()))
      .map((k) => (k.length >= 7
        ? { brand: k[0].trim(), name: (k[1] || '').trim(), model: (k[2] || '').trim(), sku: (k[3] || '').trim(), cost: getal(k[4]), price: getal(k[5]), stock: getal(k[6]) }
        : { brand: (k[0] || '').trim(), name: (k[1] || '').trim(), model: (k[2] || '').trim(), sku: '', cost: getal(k[3]), price: getal(k[4]), stock: getal(k[5]) }))
      .filter((r) => (r.name || r.sku) && !/^product$/i.test(r.name));
    if (nieuw.length) { setRegels([...regels.filter((r) => r.name.trim() || r.sku.trim()), ...nieuw]); setPlak(''); toast(`${nieuw.length} regel(s) overgenomen.`, 'g'); }
  };
  const ok = regels.filter((r) => r.name.trim() || r.sku.trim());
  const stuks = ok.reduce((t, r) => t + (parseInt(r.stock, 10) || 0), 0);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Boxes size={18} />Voorraad invoeren</h3>
      <div className="hint" style={{ marginTop: 0 }}>Tik de regels in of plak ze uit Excel. Staat een product al in de lijst (zelfde artikelnummer, of zelfde merk en naam),
        dan wordt het aantal geboekt en worden ingevulde prijzen bijgewerkt; anders wordt het product aangemaakt. Alles komt in Autotask (producten en Inventory).</div>
      <div className="tv-filter" style={{ margin: '8px 0' }}>
        <button className={mode === 'add' ? 'on' : ''} onClick={() => setMode('add')}>Aantal erbij boeken</button>
        <button className={mode === 'set' ? 'on' : ''} onClick={() => setMode('set')}>Aantal is de telling (vervangt)</button>
      </div>
      <div style={{ maxHeight: 360, overflow: 'auto' }}>
        <table style={{ width: '100%' }}><thead><tr>{BULK_KOL.map(([k, l]) => <th key={k}>{l}{k === 'name' ? ' *' : ''}</th>)}<th /></tr></thead>
          <tbody>{regels.map((r, i) => (
            <tr key={i}>{BULK_KOL.map(([k, , w, type]) => (
              <td key={k}><input value={r[k]} type={type} step={k === 'stock' ? 1 : 0.01} onChange={(e) => zet(i, k, e.target.value)} style={{ width: w }} /></td>))}
              <td><Btn s icon={Trash2} onClick={() => setRegels(regels.filter((_, j) => j !== i))} /></td></tr>))}</tbody></table>
      </div>
      <div className="btns" style={{ marginTop: 6 }}><Btn s icon={Plus} onClick={() => setRegels([...regels, { ...LEGE_REGEL }])}>Regel erbij</Btn>
        <Btn s icon={Plus} onClick={() => setRegels([...regels, ...Array.from({ length: 10 }, () => ({ ...LEGE_REGEL }))])}>10 regels erbij</Btn></div>
      <label className="f">Plakken uit Excel (merk, product, type, artikelnr., inkoop, verkoop, aantal)</label>
      <textarea rows={4} value={plak} onChange={(e) => setPlak(e.target.value)} placeholder={'HP\tEliteBook 840 G11\t9G0K3ET\tHP-840G11\t950\t1299\t2'} style={{ width: '100%', fontFamily: 'monospace', fontSize: 12 }} />
      <div className="btns" style={{ marginTop: 4 }}><Btn s disabled={!plak.trim()} onClick={verwerk}>Overnemen in de regels</Btn></div>
      <div className="foot"><span className="hint" style={{ marginRight: 'auto' }}>{ok.length} regel(s), {stuks} stuks</span>
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok.length} onClick={() => close({ mode, items: ok.map((r) => ({ ...r, cost: r.cost === '' ? null : Number(r.cost), price: r.price === '' ? null : Number(r.price), stock: parseInt(r.stock, 10) || 0 })) })}>Verwerken in Autotask</button></div>
    </>);
}

// Besteld: leverancier kiezen (Autotask, soort Vendor) en inkoopprijzen; er komt één inkooporder in Autotask
function BesteldVenster({ orders, producten, close }) {
  const [lev, setLev] = useState(null);
  const [kies, setKies] = useState('');
  const [nieuw, setNieuw] = useState({ name: '', phone: '' });
  const prod = Object.fromEntries(producten.map((p) => [p.id, p]));
  const [kost, setKost] = useState(() => Object.fromEntries(orders.map((o) => [o.id, o.cost ?? prod[o.productId]?.cost ?? ''])));
  const [np, setNp] = useState(() => Object.fromEntries(orders.filter((o) => !o.productId).map((o) => [o.id, { brand: o.brand || '', name: o.name || '', sku: '', price: '' }])));
  useEffect(() => { api('vr.leveranciers', {}, { quiet: true }).then((x) => setLev(x.suppliers || [])).catch(() => setLev([])); }, []);
  const [verwacht, setVerwacht] = useState('');
  const klaar = kies === 'nieuw' ? nieuw.name.trim() : kies;
  const totaal = orders.reduce((t, o) => t + (Number(kost[o.id]) || 0) * (o.qty || 1), 0);
  const uit = () => close({
    ...(kies === 'nieuw' ? { newSupplier: nieuw } : { supplierId: kies ? Number(kies) : null, supplier: lev?.find((x) => String(x.id) === kies)?.name }),
    costs: kost, ...(verwacht ? { expected: verwacht } : {}),
    newProducts: Object.fromEntries(Object.entries(np).filter(([, v]) => v.name.trim()).map(([k, v]) => [k, { ...v, cost: Number(kost[k] || 0), price: Number(v.price || 0) }])),
  });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Truck size={18} />Besteld</h3>
      <div className="hint" style={{ marginTop: 0 }}>Er komt één inkooporder in Autotask bij de leverancier, met een regel per product naar de voorraad. Als het binnen is, meld je het hier als Binnen: Autotask boekt het dan bij.</div>
      <label className="f">Leverancier</label>
      {!lev ? <Loading text="Leveranciers ophalen..." /> : (
        <select value={kies} onChange={(e) => setKies(e.target.value)} style={{ width: 'auto', minWidth: 320 }}>
          <option value="">Kies de leverancier...</option>{lev.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}<option value="nieuw">+ Nieuwe leverancier in Autotask</option>
        </select>)}
      {kies === 'nieuw' && <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Naam leverancier</label><input autoFocus value={nieuw.name} onChange={(e) => setNieuw({ ...nieuw, name: e.target.value })} style={{ width: 260 }} /></div>
        <div><label className="f">Telefoon</label><input value={nieuw.phone} onChange={(e) => setNieuw({ ...nieuw, phone: e.target.value })} style={{ width: 160 }} /></div></div>}
      <label className="f">Verwachte leverdatum (optioneel, komt anders uit de orderbevestiging of verzendmail)</label>
      <input type="date" value={verwacht} onChange={(e) => setVerwacht(e.target.value)} />
      <table style={{ width: '100%', marginTop: 10 }}>
        <thead><tr><th>Wat</th><th style={{ textAlign: 'right' }}>Aantal</th><th>Inkoop per stuk</th><th>Nieuw product: verkoopprijs</th></tr></thead>
        <tbody>{orders.map((o) => (
          <tr key={o.id}>
            <td><b>{naam(o)}</b>{o.ticketNumber ? <div className="hint" style={{ margin: 0 }}>voor ticket {o.ticketNumber}</div> : null}
              {o.wanted && <div className="hint" style={{ margin: 0 }}>klant wil het op {dt(o.wanted)}</div>}
              {!o.productId && <div className="row" style={{ gap: 6, marginTop: 4 }}>
                <input value={np[o.id].brand} placeholder="Merk" onChange={(e) => setNp({ ...np, [o.id]: { ...np[o.id], brand: e.target.value } })} style={{ width: 90 }} />
                <input value={np[o.id].name} placeholder="Productnaam" onChange={(e) => setNp({ ...np, [o.id]: { ...np[o.id], name: e.target.value } })} style={{ width: 180 }} />
                <input value={np[o.id].sku} placeholder="Artikelnr." onChange={(e) => setNp({ ...np, [o.id]: { ...np[o.id], sku: e.target.value } })} style={{ width: 100 }} /></div>}</td>
            <td style={{ textAlign: 'right' }}>{o.qty}</td>
            <td><input type="number" step="0.01" value={kost[o.id]} onChange={(e) => setKost({ ...kost, [o.id]: e.target.value })} style={{ width: 100 }} /></td>
            <td>{!o.productId ? <input type="number" step="0.01" value={np[o.id].price} onChange={(e) => setNp({ ...np, [o.id]: { ...np[o.id], price: e.target.value } })} style={{ width: 100 }} /> : <span className="hint">bestaand product</span>}</td>
          </tr>))}</tbody>
      </table>
      <div className="foot"><span className="hint" style={{ marginRight: 'auto' }}>Inkoop samen {eur(totaal)} excl. btw</span>
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!klaar} onClick={uit}><Truck size={14} /> Besteld, inkooporder maken</button></div>
    </>);
}

// Eenmalig (directie): de huidige voorraadregels in Autotask weghalen, zodat de voorraad schoon opnieuw kan worden ingevoerd
function OpschoonVenster({ close }) {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState([]);
  const [typ, setTyp] = useState('');
  const [res, setRes] = useState(null);
  useEffect(() => { api('vr.at.inventaris', {}, { quiet: true }).then((x) => { setD(x); setSel(x.items.map((i) => i.id)); }).catch((e) => setD({ error: e.message, items: [] })); }, []);
  const doen = async () => {
    const x = await act('vr.at.leegmaken', { ids: sel, confirm: typ }, { msg: `${sel.length} voorraadregel(s) in Autotask weghalen...` });
    if (x) setRes(x);
  };
  if (res) return (
    <>
      <h3>Autotask-voorraad opgeschoond</h3>
      <p>{res.deleted} regel(s) verwijderd{res.zeroed ? `, ${res.zeroed} op 0 gezet (Autotask weigerde verwijderen, bijv. door historie)` : ''}.</p>
      {res.errors.length > 0 && <Msg kind="warn">Niet gelukt: {res.errors.join('; ')}</Msg>}
      <div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div>
    </>);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Eraser size={18} />Autotask-voorraad opschonen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Dit zijn alle voorraadregels (Inventory items) die nu in Autotask staan, op alle locaties. Wat aangevinkt is wordt verwijderd.
        De producten zelf blijven bestaan; daarna voer je de voorraad schoon in met Voorraad invoeren. <b>Dit kan niet ongedaan worden gemaakt.</b></div>
      {!d ? <Loading text="Voorraad in Autotask ophalen..." /> : d.error ? <Msg kind="err">{d.error}</Msg> : !d.items.length ? <Msg kind="info">Er staat geen voorraad in Autotask.</Msg> : <>
        <AllesVink ids={d.items.map((i) => i.id)} value={sel} onChange={setSel} label={`Alles (${d.items.length} regels, ${d.units} stuks)`} />
        <div style={{ maxHeight: 320, overflow: 'auto', marginTop: 6 }}>
          <table style={{ width: '100%' }}><thead><tr><th /><th>Product</th><th>Locatie</th><th style={{ textAlign: 'right' }}>Op voorraad</th></tr></thead>
            <tbody>{d.items.map((i) => (
              <tr key={i.id}><td><input type="checkbox" checked={sel.includes(i.id)} onChange={(e) => setSel(e.target.checked ? [...sel, i.id] : sel.filter((x) => x !== i.id))} /></td>
                <td>{i.product}</td><td>{i.location}</td><td style={{ textAlign: 'right' }}>{i.onHand}</td></tr>))}</tbody></table>
        </div>
        <label className="f">Typ VERWIJDER om te bevestigen</label>
        <input value={typ} onChange={(e) => setTyp(e.target.value)} style={{ width: 160 }} />
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn d" disabled={!sel.length || typ !== 'VERWIJDER'} onClick={doen}><Trash2 size={14} /> {sel.length} regel(s) verwijderen in Autotask</button></div>
    </>);
}

// Meerdere producten bewerken: per stuk alle velden in een tabel; bovenaan 'voor alle' om een kolom in één keer te vullen
// (merk, inkoop, verkoop, marge op inkoop, aantal). Alleen gewijzigde velden gaan naar Autotask.
const KOL = [['brand', 'Merk', 90], ['name', 'Product', 190], ['model', 'Type', 100], ['sku', 'Artikelnr.', 80], ['cost', 'Inkoop', 70], ['price', 'Verkoop', 70]];
function BulkWijzig({ lijst, close }) {
  const [rijen, setRijen] = useState(() => lijst.map((p) => ({ id: p.id, brand: p.brand || '', name: p.name || '', model: p.model || '', sku: p.sku || '', cost: p.cost ?? '', price: p.price ?? '' })));
  const [alle, setAlle] = useState({ brand: '', cost: '', price: '', pct: '' });
  const zet = (i, k, w) => setRijen((r) => r.map((x, j) => (j === i ? { ...x, [k]: w } : x)));
  const toepassen = () => setRijen((r) => r.map((x) => {
    const y = { ...x };
    if (alle.brand.trim()) y.brand = alle.brand.trim();
    if (alle.cost !== '') y.cost = alle.cost;
    if (alle.price !== '') y.price = alle.price;
    else if (alle.pct !== '') y.price = (Math.round(Number(y.cost || 0) * (1 + Number(alle.pct) / 100) * 100) / 100).toString();
    return y;
  }));
  const oud = Object.fromEntries(lijst.map((p) => [p.id, p]));
  const gewijzigd = rijen.map((x) => {
    const p = oud[x.id] || {};
    const d = { id: x.id };
    ['brand', 'name', 'model', 'sku'].forEach((k) => { if (String(x[k]).trim() !== String(p[k] || '').trim()) d[k] = x[k]; });
    ['cost', 'price'].forEach((k) => { if (x[k] !== '' && Number(x[k]) !== Number(p[k] ?? 0)) d[k] = Number(x[k]); });
    return d;
  }).filter((d) => Object.keys(d).length > 1);
  const leeg = rijen.some((x) => !String(x.name).trim());
  return (
    <>
      <h3>{lijst.length} product(en) bewerken</h3>
      <div className="hint" style={{ marginTop: 0 }}>Pas per product aan wat je wilt. Met <b>Voor alle</b> vul je een kolom in één keer; daarna kun je per stuk nog bijstellen.</div>
      <div className="card" style={{ padding: '8px 10px', margin: '6px 0 10px', background: 'var(--bg)' }}>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <b style={{ alignSelf: 'center' }}>Voor alle:</b>
          <div><label className="f">Merk</label><input value={alle.brand} onChange={(e) => setAlle({ ...alle, brand: e.target.value })} style={{ width: 120 }} /></div>
          <div><label className="f">Inkoop</label><input type="number" step="0.01" value={alle.cost} onChange={(e) => setAlle({ ...alle, cost: e.target.value })} style={{ width: 80 }} /></div>
          <div><label className="f">Verkoop</label><input type="number" step="0.01" value={alle.price} onChange={(e) => setAlle({ ...alle, price: e.target.value })} style={{ width: 80 }} /></div>
          <div><label className="f">of marge %</label><input type="number" step="1" value={alle.pct} disabled={alle.price !== ''} onChange={(e) => setAlle({ ...alle, pct: e.target.value })} style={{ width: 70 }} placeholder="30" /></div>
          <Btn s onClick={toepassen} disabled={!Object.values(alle).some((x) => String(x).trim() !== '')}>Invullen in de tabel</Btn>
        </div>
      </div>
      <div style={{ maxHeight: 420, overflow: 'auto' }}>
        <table className="vastkop vr-stuk">
          <thead><tr>{KOL.map(([k, l]) => <th key={k}>{l}</th>)}<th>Marge</th></tr></thead>
          <tbody>{rijen.map((x, i) => {
            const marge = Number(x.cost) > 0 && x.price !== '' ? Math.round((Number(x.price) / Number(x.cost) - 1) * 100) : null;
            return (
              <tr key={x.id}>{KOL.map(([k, , w]) => (
                <td key={k}><input value={x[k]} type={['cost', 'price', 'stock'].includes(k) ? 'number' : 'text'} step={k === 'stock' ? 1 : 0.01} min={k === 'stock' ? 0 : undefined}
                  onChange={(e) => zet(i, k, e.target.value)} style={{ width: w, borderColor: k === 'name' && !String(x.name).trim() ? 'var(--rd)' : undefined }} /></td>))}
                <td className="hint" style={{ whiteSpace: 'nowrap' }}>{marge != null ? `${marge}%` : ''}</td></tr>);
          })}</tbody>
        </table>
      </div>
      <div className="foot"><span className="hint" style={{ marginRight: 'auto' }}>{gewijzigd.length ? `${gewijzigd.length} product(en) gewijzigd` : 'Nog niets gewijzigd'}</span>
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={leeg || !gewijzigd.length} onClick={() => close(gewijzigd)}>Opslaan</button></div>
    </>);
}
