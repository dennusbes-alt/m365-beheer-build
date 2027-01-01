// Licentieaanvragen (Pax8-abonnementen): aanvragen vanuit een ticket (+N of -N), de directie pakt op, bestelt in Pax8 en rondt af
// door de dienst of het pakket op het standaard-servicedeskcontract van de klant te plussen of te minnen.
import { Suspense, lazy, useEffect, useState } from 'react';
import { CalendarRange, CheckCircle2, ChevronDown, ChevronRight, Hand, KeyRound, ShoppingCart, Minus, Phone, Plus, RefreshCw, Smartphone, Sparkles, Ticket, Trash2 } from 'lucide-react';
import { doorgeven, naast, openTicket } from './store.jsx';
import { act, api, lees, opWijziging } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Leeg, Loading, SearchBox, Vernieuw } from './ui.jsx';
import { Filterbalk, KpiStrook, StatusPill, Uitlegblok, UitlegKnop, WbKeuze } from './Rijk.jsx';
import { VrijWaarschuwing } from './VrijeLicenties.jsx';

const isTel = (x) => x && x.soort === 'telefonie';
const wat = (x) => `${x.upgrade ? `Upgrade van ${x.upgrade.from} naar ${x.upgrade.to}: ${x.qty > 0 ? 'nieuwe erbij +' : 'oude eraf '}` : (x.qty > 0 ? 'Bestellen: +' : 'Opzeggen: ')}${x.qty} ${x.product}${x.termLabel && !String(x.product).includes('(') ? ` (${x.termLabel})` : ''}${x.forWho ? ` voor ${x.forWho}` : ''}`;

// ---------------------------------------------------------------- Telefonie (IPOne): aanvragen zoals licenties
// Eerstelijns medewerkers weten vaak niet welk IPOne-product het moet zijn. Daarom eerst de vraag 'wat is er nodig?' en per
// soort het voorstel dat het meest logisch is voor deze klant (wat de klant al het meest heeft, anders het meest gekozen product).
const SOORT_TEL = [
  { k: 'vast', icon: Phone, titel: 'Vaste telefonie', sub: 'Toestel/gebruiker op de telefooncentrale (bijv. nieuwe medewerker)', kinds: ['Vaste telefonie - gebruikers'] },
  { k: 'mobiel', icon: Smartphone, titel: 'Mobiel abonnement', sub: 'Simkaart met bellen en data', kinds: ['Mobiel - abonnementen'] },
  { k: 'anders', icon: Plus, titel: 'Iets anders', sub: 'Nummer, wachtrij, IVR, extra databundel, opties', kinds: null },
];
export function TelefonieKeuze({ t, value, onChange }) {
  const [k, setK] = useState(null);
  const [soort, setSoort] = useState('');
  const [alles, setAlles] = useState(false);
  useEffect(() => {
    let weg = false;
    api('tel.keuze', { companyId: t.companyId, company: t.company || '' }, { quiet: true }).then((r) => { if (!weg) setK(r); }).catch((e) => { if (!weg) setK({ products: [], error: e.message }); });
    return () => { weg = true; };
  }, [t.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!k) return <Loading text="Telefonieproducten en het voorstel voor deze klant ophalen..." />;
  if (k.error) return <Msg kind="warn">{k.error}</Msg>;
  const per = Object.fromEntries(k.products.map((p) => [p.key, p]));
  const S = SOORT_TEL.find((s) => s.k === soort);
  const kies = (key) => onChange({ key, product: per[key]?.name || '' });
  const sug = S && k.suggest?.[soort];
  const kaart = (p, tekst, hoofd) => (
    <button key={p.key} type="button" className={`tel-kaart${value.key === p.key ? ' on' : ''}${hoofd ? ' hoofd' : ''}`} onClick={() => kies(p.key)}>
      <span className="tel-vink">{value.key === p.key ? <CheckCircle2 size={18} /> : <i />}</span>
      <span className="tel-tekst"><b>{p.name}</b><small>{tekst}</small></span>
      {p.price != null && <span className="tel-prijs">{eur(p.price)}<small>p/m</small></span>}
    </button>);
  const lijst = S && S.kinds ? k.products.filter((p) => S.kinds.includes(p.kind)) : k.products;
  const groepen = [...new Set(lijst.map((p) => p.kind))];
  return (
    <div className="tel-keuze">
      <div className="tel-soorten">
        {SOORT_TEL.map((s) => (
          <button key={s.k} type="button" className={`tel-soort${soort === s.k ? ' on' : ''}`} onClick={() => { setSoort(s.k); setAlles(s.k === 'anders');
            const sg = k.suggest?.[s.k]; if (sg) kies(sg.key); else onChange({ key: '', product: '' }); }}>
            <s.icon size={20} /><b>{s.titel}</b><small>{s.sub}</small></button>))}
      </div>
      {S && sug && per[sug.key] && <>
        <div className="tel-kop"><Sparkles size={15} /> Voorstel voor {t.company || 'deze klant'}</div>
        {kaart(per[sug.key], `${sug.why}${per[sug.key].atCustomer ? '' : ''}. Kies dit als je twijfelt.`, true)}
        {(sug.also || []).filter((x) => per[x]).map((x) => kaart(per[x], `${t.company || 'Klant'} heeft dit ook (${per[x].atCustomer}x)`))}
      </>}
      {S && <button type="button" className="linkknop" style={{ marginTop: 6 }} onClick={() => setAlles(!alles)}>{alles ? 'Minder tonen' : `Ander ${S.k === 'mobiel' ? 'abonnement' : 'product'} kiezen`}</button>}
      {S && alles && <div className="tel-alles">
        {groepen.map((g) => (
          <div key={g}><div className="tel-groep">{g}</div>
            {lijst.filter((p) => p.kind === g).sort((a, b) => (a.old - b.old) || (b.atCustomer - a.atCustomer)).map((p) => kaart(p,
              [p.atCustomer ? `${t.company || 'klant'} heeft er ${p.atCustomer}` : '', p.old ? 'ouder product: alleen voor bestaande aansluitingen' : '', p.price === 0 ? 'inbegrepen (geen extra kosten)' : ''].filter(Boolean).join(' · ') || ' '))}
          </div>))}
      </div>}
      {!k.customerKnown && S && <div className="hint" style={{ margin: '6px 0 0' }}>Van deze klant is nog niet bekend wat hij bij IPOne heeft; het voorstel is wat bij onze klanten het meest wordt gekozen.</div>}
    </div>);
}

// Klant met een vaste telefonie-werkwijze (nieuwe medewerker / uit dienst): die opent vanzelf in plaats van de gewone aanvraag.
// gewoon = toch de gewone aanvraag (bijv. extra nummer).
export async function telefonieAanvragen(t, teken = 1, gewoon = false) {
  if (!gewoon && t.id) {
    const w = await api('tel.proc.info', { companyId: t.companyId, company: t.company || '', ticketId: t.id }, { quiet: true }).catch(() => null);
    if (w?.variant === 'tel') return (await import('./TelProc.jsx')).telefonieWerkwijze(t, { soort: teken < 0 ? 'uit' : 'nieuw' });
  }
  const r = await openModal((close) => <TelefonieVenster t={t} teken={teken} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('lic.aanvragen', r, { msg: 'Telefonie aanvragen...' });
  if (!x) return false;
  toast(x.waitError ? `Aangevraagd. ${x.waitError}` : r.qty > 0 ? 'Telefonie aangevraagd; het ticket wacht tot de directie het bij IPOne heeft besteld.'
    : 'Opzegging doorgegeven aan de directie.', x.waitError ? 'e' : 'g');
  return true;
}

function TelefonieVenster({ t, teken: begin, close }) {
  const [teken, setTeken] = useState(begin < 0 ? -1 : 1);
  return (<><Richting teken={teken} zet={setTeken} /><TelefonieAanvraag key={teken} t={t} teken={teken} close={close} /></>);
}

function TelefonieAanvraag({ t, teken, close }) {
  const [p, setP] = useState({ key: '', product: '' });
  const [qty, setQty] = useState(teken < 0 ? -1 : 1);
  const [voor, setVoor] = useState('');
  const [note, setNote] = useState('');
  const n = parseInt(qty, 10) || 0;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Phone size={18} />{teken < 0 ? 'Telefonie opzeggen' : 'Telefonie aanvragen (IPOne)'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number ? `Ticket ${t.number} · ` : ''}{t.company}. Kies wat er nodig is; de directie bestelt het bij IPOne en zet het op het contract van de klant.</div>
      <label className="f">1. Wat is er nodig?</label>
      <TelefonieKeuze t={t} value={p} onChange={setP} />
      {p.key && <>
        <label className="f">2. Voor wie of welk nummer?</label>
        <input value={voor} onChange={(e) => setVoor(e.target.value)} placeholder="Bijv. Jan de Vries, toestel 214 of 06-12345678" style={{ width: '100%' }} />
        <label className="f">3. Aantal</label>
        <div className="btns" style={{ margin: 0, alignItems: 'center' }}>
          <Btn s icon={Minus} onClick={() => setQty(n - 1 === 0 ? -1 : n - 1)} />
          <input type="number" value={qty} onChange={(e) => setQty(e.target.value)} style={{ width: 90, textAlign: 'center' }} />
          <Btn s icon={Plus} onClick={() => setQty(n + 1 === 0 ? 1 : n + 1)} />
          <span className="hint" style={{ margin: 0 }}>{n > 0 ? `${n} erbij` : n < 0 ? `${-n} eraf (opzeggen)` : ''}</span>
        </div>
        <label className="f">Opmerking (optioneel)</label>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. nummer overzetten van KPN, per 1 januari" style={{ width: '100%' }} />
        {n > 0 && t.id && <div className="hint">Het ticket gaat op <b>Wachten op collega</b> tot het besteld is; dan gaat het vanzelf weer verder.</div>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!p.key || !n} onClick={() => close({ soort: 'telefonie', iponeKey: p.key, product: p.product, qty: n, forWho: voor.trim(), note: note.trim(),
          ticketId: t.id || null, ticketNumber: t.number || '', companyId: t.companyId, companyName: t.company || '' })}>Aanvragen</button></div>
    </>);
}

// Afronden van een telefonieaanvraag: contract kiezen; de dienst 'IPOne - product' komt erop met prijs 0 (facturatie buiten Autotask)
function TelefonieAfronden({ x, close }) {
  const [o, setO] = useState(null);
  const [cid, setCid] = useState(null);
  const [qty, setQty] = useState(x.qty);
  const [note, setNote] = useState('');
  const laad = (c) => api('lic.opties', { companyId: x.companyId, contractId: c && c !== 'nieuw-tm' ? c : null, requestId: x.id, product: x.product }, { quiet: true }).then((r) => {
    setO(r); setCid(c === 'nieuw-tm' || !r.contracts.length ? 'nieuw-tm' : r.contractId);
  }).catch((e) => setO({ error: e.message }));
  useEffect(() => { laad(null); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!o) return <Loading text="Contract ophalen uit Autotask..." />;
  if (o.error) return <><Msg kind="warn">{o.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const ip = o.ipone || {};
  const nu = (ip.onContract || []).find((s) => String(s.id) === String(ip.serviceId));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Besteld bij IPOne: afronden</h3>
      <div className="hint" style={{ marginTop: 0 }}>{wat(x)} bij <b>{x.company}</b>{x.ticketNumber ? ` · ticket ${x.ticketNumber}` : ''} · aangevraagd door {x.by}</div>
      <div className="card" style={{ padding: '8px 12px', margin: '6px 0', background: 'var(--bg)' }}>
        <b>{ip.name}</b>
        <div className="hint" style={{ margin: '2px 0 0' }}>IPOne: inkoop {eur(ip.cost)} · verkoop {eur(ip.price)} p/m. Op het contract komt dit met prijs € 0: telefonie wordt buiten Autotask gefactureerd.</div>
      </div>
      <label className="f">Contract</label>
      <select value={cid || ''} onChange={(ev) => { const v = ev.target.value === 'nieuw-tm' ? 'nieuw-tm' : +ev.target.value; setO(null); laad(v); }}>
        {o.contracts.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.kind === 'full' ? 'Full Service / Recurring Service' : c.kind === 'tm' ? 'Time & Materials' : c.typeLabel || 'contract'}){c.default ? ' · standaard' : ''}</option>)}
        <option value="nieuw-tm">+ Nieuw Time &amp; Materials-contract aanmaken</option>
      </select>
      <div className="hint" style={{ margin: '4px 0 0' }}>{nu ? `Op dit contract: nu ${nu.units ?? '?'}; wordt ${nu.units != null ? nu.units + (parseInt(qty, 10) || 0) : '?'}.` : 'Staat nog niet op dit contract: de dienst wordt toegevoegd (en zo nodig in Autotask aangemaakt).'}
        {' '}Weigert een Time &amp; Materials-contract de dienst, dan komt hij op 'Diensten - {x.company}'.</div>
      {(ip.onContract || []).length > 0 && <div className="hint" style={{ margin: '4px 0 0' }}>Telefonie op dit contract: {ip.onContract.map((s) => `${s.name.replace(/^IPOne - /, '')} (${s.units ?? '?'})`).join(', ')}</div>}
      <label className="f">Aantal</label>
      <input type="number" value={qty} onChange={(ev) => setQty(ev.target.value)} style={{ width: 90 }} />
      <label className="f">Notitie op het ticket (optioneel)</label>
      <input value={note} onChange={(ev) => setNote(ev.target.value)} placeholder="Bijv. besteld in het IPOne-portaal, nummer 085-..." style={{ width: '100%' }} />
      <div className="hint">Afronden: notitie op het ticket op jouw naam, het ticket gaat verder en {x.by} krijgt een melding.</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!cid || !(parseInt(qty, 10) || 0)} onClick={() => close({ id: x.id, contractId: cid, qty: x.qty, note: note.trim(),
          items: [{ kind: 'ipone', key: x.iponeKey, qty: parseInt(qty, 10) || 0, name: ip.name }] })}>Afronden</button></div>
    </>);
}
const eur = (n) => (n == null || n === '' ? '-' : `€ ${Number(n).toFixed(2).replace('.', ',')}`);

let _keuzes = null;
function useKeuzes() {   // Pax8-licenties zoals ze in Autotask staan (product + termijn = dienst), een keer per venster opgehaald
  const [k, setK] = useState(_keuzes);
  useEffect(() => {
    let weg = false;
    api('px.keuze', {}, { quiet: true }).then((r) => { _keuzes = r || { products: [] }; if (!weg) setK(_keuzes); }).catch(() => { if (!weg) setK({ products: [] }); });
    return () => { weg = true; };
  }, []);
  return k;
}

// Licentie kiezen: Pax8-product + termijn (maand-maand / maand-jaar / jaar-jaar) = precies een Autotask-dienst.
// value/onChange: {product, serviceId, productId, term, termLabel}. Zonder Pax8-koppeling of 'Ander product': vrije tekst.
export function LicentieKeuze({ value, onChange, autoFocus }) {
  const k = useKeuzes();
  const prods = (k && k.products) || [];
  const [vrij, setVrij] = useState(false);
  if (!k) return <div className="hint" style={{ margin: 0 }}><Loading /> Licenties ophalen...</div>;
  if (!prods.length || vrij) return (
    <div>
      <input value={value.product || ''} onChange={(e) => onChange({ product: e.target.value })} autoFocus={autoFocus} placeholder="Bijv. Microsoft 365 Business Premium" style={{ width: '100%' }} />
      {prods.length > 0 && <div className="hint" style={{ margin: '3px 0 0' }}><a href="#" onClick={(e) => { e.preventDefault(); setVrij(false); onChange({ product: '' }); }}>Terug naar de lijst met licenties</a></div>}
    </div>);
  const p = prods.find((x) => x.productId === value.productId);
  const kiesProduct = (pid) => {
    if (pid === '__vrij') { setVrij(true); onChange({ product: '' }); return; }
    const q = prods.find((x) => x.productId === pid);
    if (!q) { onChange({ product: '' }); return; }
    const t = q.terms.find((x) => x.term === value.term) || q.terms.find((x) => x.term === 'year') || q.terms[0];
    onChange({ product: q.name, productId: q.productId, serviceId: t.serviceId, term: t.term, termLabel: t.short });
  };
  return (
    <div>
      <select value={value.productId || ''} onChange={(e) => kiesProduct(e.target.value)} autoFocus={autoFocus} style={{ width: '100%' }}>
        <option value="">Kies de licentie...</option>
        {prods.map((x) => <option key={x.productId} value={x.productId}>{x.name}</option>)}
        <option value="__vrij">Ander product (zelf invullen)</option>
      </select>
      {p && <div className="seg" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
        {p.terms.map((t) => <button key={t.term} type="button" className={`btn s${value.term === t.term ? ' p' : ''}`}
          onClick={() => onChange({ ...value, serviceId: t.serviceId, term: t.term, termLabel: t.short })} title={t.serviceName}>
          {t.short}{t.sell != null ? ` · ${eur(t.sell)} ${t.perYear ? 'per jaar' : 'p/m'}` : ''}</button>)}
      </div>}
      {p && <div className="hint" style={{ margin: '3px 0 0' }}>{(p.terms.find((t) => t.term === value.term) || {}).label || ''}. Maand-maand = maandelijks opzegbaar; maand-jaar = jaarcontract, per maand betaald; jaar-jaar = jaarcontract, per jaar vooraf.</div>}
    </div>);
}

const licKlaar = (v) => !!(v.serviceId || (v.product || '').trim());
const licVelden = (v) => ({ product: (v.product || '').trim(), ...(v.serviceId ? { serviceId: v.serviceId, productId: v.productId, term: v.term, termLabel: v.termLabel } : {}), ...(v.row ? { subscription: { ...v.row, termLabel: v.row.short } } : {}) });
export { licKlaar, licVelden };

// Erbij: eerst de licenties die de klant al heeft lopen (ophogen, bijv. van 2 naar 3), anders een andere licentie kiezen.
// value/onChange: {row?, product, serviceId, ...}; row = het lopende Pax8-abonnement.
export function LicentieBijKeuze({ t, value, onChange }) {
  const [d, setD] = useState(null);
  const [anders, setAnders] = useState(false);
  useEffect(() => { let weg = false; setD(null); api('lic.klant', { companyId: t.companyId, company: t.company || '', email: t.contact?.email || '' }, { quiet: true }).then((r) => !weg && setD(r)).catch(() => !weg && setD({ licenses: [] })); return () => { weg = true; }; }, [t.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text={`Licenties van ${t.company || 'de klant'} ophalen...`} />;
  const l = d.licenses.filter((x) => x.source === 'pax8' && !x.ending).sort((a, b) => (b.used ?? -1) - (a.used ?? -1));
  if (!l.length) return <LicentieKeuze value={value} onChange={(x) => onChange({ ...x, row: null })} />;
  const kies = (x) => { setAnders(false); onChange({ row: x, product: x.product, productId: x.productId, serviceId: x.serviceId || undefined, term: x.term, termLabel: x.short }); };
  return (
    <div className="lo">
      <div className="lo-kop"><span>Dit heeft {t.company || 'de klant'} al. Klik erop om er licenties bij te zetten op het abonnement dat al loopt.</span></div>
      <div className="lo-groep">{l.map((x) => { const on = value.row?.key === x.key; return (
        <button key={x.key} type="button" className={`lo-rij${on ? ' on' : ''}`} onClick={() => kies(x)}>
          <span className="lo-vink">{on ? <CheckCircle2 size={17} /> : <i />}</span>
          <span className="lo-aantal"><b>{x.qty}</b> stuks</span>
          <span className="lo-vorm"><b>{x.product}</b><small>{x.short || OPZEGBAAR[x.termGuess] || ''}{x.end && JAAR.includes(x.termGuess) ? `, loopt tot ${dmj(x.end)}` : ''}</small></span>
          <span className="lo-eind" />
          {x.free != null ? <Chip k={x.free > 0 ? 'g' : 'mu'}>{x.free > 0 ? `${x.free} nog vrij` : 'geen vrij'}</Chip> : <span />}
        </button>); })}
        <button type="button" className={`lo-rij${anders ? ' on' : ''}`} onClick={() => { setAnders(true); onChange({ row: null, product: '' }); }}>
          <span className="lo-vink">{anders ? <CheckCircle2 size={17} /> : <i />}</span><span className="lo-aantal"><Plus size={16} /></span><span className="lo-vorm"><b>Andere licentie</b><small>Nieuw abonnement bestellen</small></span><span /><span /></button></div>
      {anders && <LicentieKeuze value={value} onChange={(x) => onChange({ ...x, row: null })} autoFocus />}
      {value.row && JAAR.includes(value.row.termGuess) && <div className="hint" style={{ margin: 0 }}>Jaarcontract: de extra licentie loopt mee{value.row.end ? ` tot ${dmj(value.row.end)}` : ''} en kan er niet eerder af. Laat de klant dit weten.</div>}
    </div>);
}

const dmj = (d) => String(d || '').slice(0, 10).split('-').reverse().join('-');

// Opzeggen: alle licenties die de klant nu heeft (Pax8 + Microsoft 365), per abonnement met vorm, aantal, in gebruik, vrij en looptijd.
// Klikken = kiezen. value/onChange: {row, qty}. onLeeg(true) = niets gevonden (dan vrije invoer).
export function LicentieOpzegKeuze({ t, value, onChange }) {
  const [d, setD] = useState(null);
  const [vrij, setVrij] = useState(false);
  const laad = (fresh) => { api('lic.klant', { companyId: t.companyId, company: t.company || '', email: t.contact?.email || '', fresh }, { quiet: true }).then(setD).catch((e) => setD({ licenses: [], messages: [e.message] })); };
  useEffect(() => { laad(true); }, [t.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text={`Licenties van ${t.company || 'de klant'} ophalen uit Microsoft 365 en Pax8...`} />;
  // meest gebruikt bovenaan: de licentie die de meeste medewerkers hebben (vaak die van een medewerker die uit dienst gaat)
  const gebruikVan = (g) => d.licenses.find((x) => x.product === g)?.used ?? -1;
  const groepen = [...new Set(d.licenses.map((x) => x.product))].sort((a, b) => gebruikVan(b) - gebruikVan(a));
  const maxGebruik = Math.max(1, ...groepen.map(gebruikVan));
  const meerdere = groepen.filter((g) => gebruikVan(g) > 0).length > 1;
  if (vrij || !d.licenses.length) return (
    <div>
      {(d.messages || []).map((m) => <Msg key={m} kind="warn">{m}</Msg>)}
      {!d.licenses.length && <div className="hint" style={{ marginTop: 0 }}>Er zijn geen licenties van deze klant gevonden. Vul in welke licentie eraf moet.</div>}
      <LicentieKeuze value={value.vrij || { product: '' }} onChange={(x) => onChange({ row: null, vrij: x, qty: value.qty || 1 })} autoFocus />
      {d.licenses.length > 0 && <button type="button" className="linkknop" onClick={() => { setVrij(false); onChange({ row: null, qty: 1 }); }}>Terug naar de licenties van de klant</button>}
    </div>);
  const kies = (x) => onChange({ row: x, qty: 1 });
  return (
    <div className="lo">
      <div className="lo-kop"><span>Klik op de licentie die eraf moet. Meest gebruikt bovenaan: de balk laat zien hoeveel medewerkers hem in Microsoft 365 hebben. Stand van nu ({d.at}).</span><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>
      {groepen.map((g) => {
        const l = d.licenses.filter((x) => x.product === g);
        const een = l[0];
        return (
          <div key={g} className="lo-groep">
            <div className="lo-naam"><b>{g}</b>{meerdere && g === groepen[0] && een.used > 0 && <span className="oz-meest">meest gebruikt</span>}
              {een.used != null ? <span className="lo-gebruik"><span className="oz-gbalk"><i style={{ width: `${Math.round((een.used / maxGebruik) * 100)}%` }} /></span>
                <Chip k="mu">{een.used} in gebruik</Chip><Chip k={een.free > 0 ? 'g' : 'o'}>{een.free > 0 ? `${een.free} vrij` : 'geen vrij'}</Chip></span>
                : <span className="hint" style={{ margin: 0 }}>gebruik niet te zien</span>}</div>
            {l.map((x) => (
              <button key={x.key} type="button" className={'lo-rij' + (value.row?.key === x.key ? ' on' : '')} disabled={!!x.ending} onClick={() => kies(x)}>
                <span className="lo-vink">{value.row?.key === x.key ? <CheckCircle2 size={17} /> : <i />}</span>
                <span className="lo-aantal"><b>{x.qty}</b> stuks</span>
                <span className="lo-vorm"><b>{x.short || (x.termGuess === 'year?' ? 'vermoedelijk jaarcontract' : x.termGuess === 'month?' ? 'vermoedelijk per maand' : 'vorm onbekend')}</b>
                  <small>{OPZEGBAAR[x.termGuess] || 'de directie ziet de vorm in Pax8'}</small></span>
                <span className="lo-eind">{x.end ? <>{JAAR.includes(x.termGuess) ? 'vast tot' : 'loopt tot'}<br /><b>{dmj(x.end)}</b></> : ''}</span>
                {x.ending ? <Chip k="o">al opgezegd per {dmj(x.ending)}</Chip> : x.pending > 0 && <Chip k="o">{x.pending} al aangevraagd</Chip>}
              </button>))}
          </div>);
      })}
      {(d.messages || []).map((m) => <div key={m} className="hint">{m}</div>)}
      <button type="button" className="linkknop" onClick={() => { setVrij(true); onChange({ row: null, vrij: { product: '' }, qty: 1 }); }}>Staat de licentie er niet bij?</button>
    </div>);
}
const JAAR = ['year', 'yearUpfront', 'year?'];
const OPZEGBAAR = { month: 'opzegbaar per maand', 'month?': 'opzegbaar per maand', year: 'opzegbaar per jaar (per maand betaald)', yearUpfront: 'opzegbaar per jaar (per jaar vooraf)',
  'year?': 'opzegbaar per jaar' };
// Uitleg bij de keuze: wat gebeurt er, en waar moet je op letten
export function LicentieOpzegUitleg({ v }) {
  const x = v.row;
  if (!x) return null;
  const over = x.free != null && (Number(v.qty) || 0) > x.free;
  return (
    <>
      {over && <Msg kind="warn">Er {x.free === 1 ? 'is' : 'zijn'} maar {x.free} van deze licentie vrij. Haal de licentie eerst bij de medewerker weg in Microsoft 365 (en klik op Vernieuwen), anders kan hij er niet af.</Msg>}
      {x.until && <Msg kind={JAAR.includes(x.termGuess) ? 'warn' : 'info'}><b>{JAAR.includes(x.termGuess) ? 'Jaarlicentie. ' : ''}</b>{x.until}
        {JAAR.includes(x.termGuess) ? ' Laat de klant dit weten: tot die datum blijft de licentie op de factuur staan.' : ''}<div className="hint" style={{ margin: '2px 0 0' }}>Dit komt ook in de notitie op het ticket.</div></Msg>}
    </>);
}
export const opzegKlaar = (v) => (v.row ? (Number(v.qty) || 0) >= 1 && Number(v.qty) <= v.row.qty : !!(v.vrij && licKlaar(v.vrij)));
export const opzegVelden = (v) => (v.row
  ? { product: `${v.row.product}`, ...(v.row.serviceId ? { serviceId: v.row.serviceId, productId: v.row.productId, term: v.row.term, termLabel: v.row.short } : {}), subscription: { ...v.row, termLabel: v.row.short } }
  : licVelden(v.vrij || {}));

// Vanuit een ticket of afvinklijst: {id, number, companyId, company}; teken +1 (nieuw) of -1 (uit dienst)
// Bestellen of opzeggen in hetzelfde venster: wat besteld kan worden, kan altijd ook weer worden opgezegd (v2.110.4)
function Richting({ teken, zet }) {
  return (
    <div className="lic-richting">
      <button type="button" className={teken > 0 ? 'on' : ''} onClick={() => zet(1)}><Plus size={15} /> Bestellen (erbij)</button>
      <button type="button" className={teken < 0 ? 'on' : ''} onClick={() => zet(-1)}><Minus size={15} /> Opzeggen (eraf)</button>
    </div>);
}
function LicentieVenster({ t, teken: begin, close }) {
  const [teken, setTeken] = useState(begin < 0 ? -1 : 1);
  return (
    <>
      <Richting teken={teken} zet={setTeken} />
      {teken < 0 ? <Opzeggen key="weg" t={t} close={close} /> : <Aanvraag key="bij" t={t} teken={1} close={close} />}
    </>);
}

export async function licentieAanvragen(t, teken = 1) {
  const r = await openModal((close) => <LicentieVenster t={t} teken={teken} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('lic.aanvragen', r, { msg: 'Licentie aanvragen...' });
  if (!x) return false;
  toast(x.waitError ? `Aangevraagd. ${x.waitError}` : r.qty > 0 ? 'Licentie aangevraagd; het ticket wacht op de bestelling (wachten op collega).'
    : 'Aanvraag om licenties af te zeggen is doorgegeven aan de directie.', x.waitError ? 'e' : 'g');
  return true;
}

function Opzeggen({ t, close }) {
  const [v, setV] = useState({ row: null, qty: 1 });
  const [note, setNote] = useState('');
  const n = Math.max(1, parseInt(v.qty, 10) || 1);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />Licentie opzeggen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number ? `Ticket ${t.number} · ` : ''}{t.company}. Je ziet wat de klant nu heeft; de directie zegt het op in Pax8 en past het contract aan.</div>
      <LicentieOpzegKeuze t={t} value={v} onChange={setV} />
      {(v.row || v.vrij) && <>
        <label className="f">Hoeveel moeten eraf?</label>
        <div className="btns" style={{ margin: 0, alignItems: 'center' }}>
          <Btn s icon={Minus} onClick={() => setV({ ...v, qty: Math.max(1, n - 1) })} />
          <input type="number" min={1} max={v.row?.qty} value={v.qty} onChange={(e) => setV({ ...v, qty: e.target.value })} style={{ width: 80, textAlign: 'center' }} />
          <Btn s icon={Plus} onClick={() => setV({ ...v, qty: Math.min(v.row?.qty || 500, n + 1) })} />
          {v.row && <span className="hint" style={{ margin: 0 }}>van {v.row.qty}: daarna nog {Math.max(0, v.row.qty - n)}</span>}
        </div>
        <LicentieOpzegUitleg v={v} />
        <label className="f">Opmerking (optioneel)</label>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. Jan de Vries uit dienst per 31 december" style={{ width: '100%' }} />
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!opzegKlaar(v)} onClick={() => close({ ...opzegVelden(v), qty: -n, note: note.trim(), ticketId: t.id || null, ticketNumber: t.number || '', companyId: t.companyId,
          companyName: t.company || '' })}>Opzegging doorgeven{v.row ? ` (${n}x)` : ''}</button></div>
    </>);
}

function Aanvraag({ t, teken, close }) {
  const [v, setV] = useState({ product: '', qty: teken < 0 ? -1 : 1, note: '' });
  const [l, setL] = useState({ product: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const n = parseInt(v.qty, 10) || 0;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />{teken < 0 ? 'Licentie(s) afzeggen aanvragen' : 'Licentie aanvragen'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number ? `Ticket ${t.number} · ` : ''}{t.company}. De directie bestelt het in Pax8 en past het contract aan.</div>
      <label className="f">Welke licentie?</label>
      {teken > 0 && t.companyId != null ? <LicentieBijKeuze t={t} value={l} onChange={setL} /> : <LicentieKeuze value={l} onChange={setL} autoFocus />}
      {teken > 0 && t.companyId != null && (l.product || '').trim() && <VrijWaarschuwing companyId={t.companyId} company={t.company} product={l.product} />}
      <label className="f">Aantal</label>
      <div className="btns" style={{ margin: 0, alignItems: 'center' }}>
        <Btn s icon={Minus} onClick={() => setV({ ...v, qty: n - 1 === 0 ? -1 : n - 1 })} />
        <input type="number" value={v.qty} onChange={z('qty')} style={{ width: 90, textAlign: 'center' }} />
        <Btn s icon={Plus} onClick={() => setV({ ...v, qty: n + 1 === 0 ? 1 : n + 1 })} />
        <span className="hint" style={{ margin: 0 }}>{n > 0 && l.row ? `erbij: van ${l.row.qty} naar ${l.row.qty + n}` : n > 0 ? `${n} erbij` : n < 0 ? `${-n} eraf (bijv. uit dienst)` : ''}</span>
      </div>
      <label className="f">Opmerking (optioneel)</label>
      <input value={v.note} onChange={z('note')} placeholder="Bijv. voor nieuwe medewerker Jan, per maandag" style={{ width: '100%' }} />
      {n > 0 && t.id && <div className="hint">Het ticket gaat op <b>Wachten op collega</b> tot de licentie besteld is; dan gaat het vanzelf weer verder.</div>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!licKlaar(l) || !n} onClick={() => close({ ...licVelden(l), qty: n, note: v.note.trim(), ticketId: t.id || null,
          ticketNumber: t.number || '', companyId: t.companyId, companyName: t.company || '' })}>Aanvragen</button></div>
    </>);
}

// Microsoft-licenties staan in Autotask per termijn als aparte dienst ('Business Premium (maand-jaar)' e.d.). In keuzelijsten
// tonen we het product een keer; de termijn kies je daarna (maand-maand / maand-jaar / jaar-jaar).
const TERM_RE = /\s*\((maand-maand|maand-jaar|jaar-jaar|jaarcommitment[^)]*|maandelijks opzegbaar)\)\s*$/i;
const TERM_UIT_NAAM = (n) => { const m = String(n || '').match(TERM_RE); if (!m) return ''; const t = m[1].toLowerCase();
  return t.startsWith('jaarcommitment') ? (t.includes('vooraf') ? 'jaar-jaar' : 'maand-jaar') : t === 'maandelijks opzegbaar' ? 'maand-maand' : t; };
const VOLGORDE = { 'maand-maand': 0, 'maand-jaar': 1, 'jaar-jaar': 2 };
export function licentieGroepen(diensten) {
  const per = new Map();
  for (const y of diensten) {
    const kort = y.pax8?.short || TERM_UIT_NAAM(y.name);
    if (!y.pax8 && !kort) continue;
    const naam = y.pax8?.productName || String(y.name).replace(TERM_RE, '');
    const key = y.pax8 ? `p:${y.pax8.productId}` : `n:${naam.toLowerCase()}`;
    if (!per.has(key)) per.set(key, { key, name: naam, terms: [] });
    per.get(key).terms.push({ ...y, short: kort || 'termijn onbekend' });
  }
  const uit = [...per.values()];
  uit.forEach((g) => g.terms.sort((a, b) => (VOLGORDE[a.short] ?? 9) - (VOLGORDE[b.short] ?? 9)));
  return uit.sort((a, b) => a.name.localeCompare(b.name));
}

// audit C9: is het contract bij het bestellen in Pax8 al aangepast, dan alleen afronden (geen keuzes die toch niets doen);
// 'Toch contract aanpassen' opent de gewone keuze en past het contract wel aan (forceContract).
function Afronden({ x, close }) {
  const [toch, setToch] = useState(false);
  const [note, setNote] = useState('');
  if (!x.pax8Contract || toch) return <AfrondenKeuze x={x} close={close} force={toch} />;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Licentie besteld: afronden</h3>
      <div className="hint" style={{ marginTop: 0 }}>{wat(x)} voor <b>{x.company}</b>{x.ticketNumber ? ` · ticket ${x.ticketNumber}` : ''} · aangevraagd door {x.by}</div>
      <Msg kind="info">Het contract is bij het bestellen in Pax8 al aangepast{x.pax8Order?.by ? ` (door ${x.pax8Order.by}, ${x.pax8Order.at})` : ''}: {x.pax8Contract} Afronden past het contract niet nog eens aan.</Msg>
      <label className="f">Notitie (optioneel)</label>
      <textarea rows={2} value={note} onChange={(ev) => setNote(ev.target.value)} style={{ width: '100%' }} />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn" onClick={() => setToch(true)} title="Alleen als het contract bij het bestellen niet goed is aangepast">Toch contract aanpassen</button>
        <button className="btn p" onClick={() => close({ id: x.id, contractId: null, qty: x.qty, items: [], note: note.trim() })}>Afronden</button></div>
    </>);
}

function AfrondenKeuze({ x, close, force = false }) {
  const [o, setO] = useState(null);
  const [cid, setCid] = useState(null);           // contract-id of 'nieuw-tm'
  const [lics, setLics] = useState([{ dienst: '', qty: x.qty, nieuw: { name: x.product, price: '', cost: '' } }]);   // losse licenties
  const [pakket, setPakket] = useState('');        // pakket (service bundle), '' = niet aanpassen
  const [pQty, setPQty] = useState(0);
  const [note, setNote] = useState('');
  const [extra, setExtra] = useState([]);          // Kaseya per gebruiker
  const [overig, setOverig] = useState(false);      // ook niet-gekoppelde Autotask-diensten tonen
  const rest = x.contractOpen || [];                // vorige keer deels gelukt: alleen wat er nog op het contract moet
  const teken = x.qty > 0 ? 1 : -1;
  const laad = (c) => api('lic.opties', { companyId: x.companyId, contractId: c && c !== 'nieuw-tm' ? c : null, requestId: x.id, product: x.product }, { quiet: true }).then((r) => {
    setO(r);
    setCid(c === 'nieuw-tm' || !r.contracts.length ? 'nieuw-tm' : r.contractId);
    const sug = r.suggest && r.suggest.kind === 'service' ? String(r.suggest.itemId) : '';
    const gSug = sug && licentieGroepen(r.services).find((g) => g.terms.some((t) => String(t.id) === sug));
    setLics([{ dienst: sug, groep: gSug ? gSug.key : '', qty: x.qty, nieuw: { name: x.product, price: '', cost: '' } }]);
    const opB = (r.onContract.bundles || [])[0];
    if (x.newUser && x.qty > 0 && opB) { setPakket(String(opB.id)); setPQty(1); } else { setPakket(''); setPQty(0); }
    setExtra(x.newUser && x.qty > 0 ? (r.extraOptions || []).filter((y) => y.kind === 'service').map((y) => String(y.id)) : []);
    if (rest.length) {
      const b = rest.find((y) => y.kind === 'bundle');
      const groepVan = (id) => licentieGroepen([...r.onContract.services, ...r.services]).find((g) => g.terms.some((t) => String(t.id) === String(id)))?.key || '';
      setPakket(b ? String(b.itemId) : ''); setPQty(b ? b.qty : 0); setExtra([]);
      setLics(rest.filter((y) => y.kind !== 'bundle').map((y) => (y.newService ? { dienst: 'nieuw', groep: '', qty: y.qty, nieuw: { name: '', price: '', cost: '', ...y.newService } }
        : { dienst: String(y.itemId), groep: groepVan(y.itemId), qty: y.qty, nieuw: { name: '', price: '', cost: '' } })));
    }
  }).catch((err) => setO({ error: err.message }));
  useEffect(() => { laad(null); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!o) return <Loading text="Contract en diensten ophalen uit Autotask..." />;
  if (o.error) return <><Msg kind="warn">{o.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const contract = o.contracts.find((c) => String(c.id) === String(cid));
  const nieuwTm = cid === 'nieuw-tm';
  const opS = nieuwTm ? [] : o.onContract.services, opB = nieuwTm ? [] : o.onContract.bundles;
  const opSIds = new Set(opS.map((y) => y.id)), opBIds = new Set(opB.map((y) => y.id));
  const alleS = o.services, alleB = o.bundles;
  const vind = (id) => [...opS, ...alleS].find((y) => String(y.id) === String(id));
  const gekozenB = [...opB, ...alleB].find((y) => String(y.id) === String(pakket));
  const kaseyaExtra = nieuwTm ? [] : (o.extraOptions || []).filter((y) => y.kind === 'service');
  const prijs = (y) => (y ? Number(y.price ?? y.pax8?.sell ?? 0) / (y.pax8?.perYear ? 12 : 1) : 0);   // per maand (jaar-jaar omgerekend)
  const items = [
    ...(pakket ? [{ kind: 'bundle', itemId: +pakket, qty: parseInt(pQty, 10) || 0, name: gekozenB?.name, price: prijs(gekozenB) }] : []),
    ...lics.filter((l) => l.dienst).map((l) => (l.dienst === 'nieuw'
      ? { kind: 'service', qty: parseInt(l.qty, 10) || 0, newService: { name: l.nieuw.name.trim(), price: Number(l.nieuw.price || 0), cost: Number(l.nieuw.cost || 0) }, name: l.nieuw.name.trim(), price: Number(l.nieuw.price || 0) }
      : { kind: 'service', itemId: +l.dienst, qty: parseInt(l.qty, 10) || 0, name: vind(l.dienst)?.name, price: prijs(vind(l.dienst)) })),
    ...kaseyaExtra.filter((y) => extra.includes(String(y.id))).map((y) => ({ kind: 'service', itemId: y.id, qty: teken, name: y.name, price: prijs(vind(y.id)) })),
  ].filter((y) => y.qty);
  const totaal = items.reduce((t, y) => t + y.qty * (y.price || 0), 0);
  const kan = !items.length || (cid && !lics.some((l) => l.dienst === 'nieuw' && (!l.nieuw.name.trim() || l.nieuw.price === '')));
  const stand = (lijst, id, n) => { const g = lijst.find((y) => String(y.id) === String(id)); return g ? `Op dit contract: nu ${g.units ?? '?'}; wordt ${g.units != null ? g.units + (parseInt(n, 10) || 0) : '?'}.` : id && id !== 'nieuw' ? `Staat nog niet op dit contract: wordt toegevoegd met ${parseInt(n, 10) || 0}.` : ''; };
  const zetLic = (i, w) => setLics((l) => l.map((y, j) => (j === i ? { ...y, ...w } : y)));
  // licenties per product (de termijn kies je daarna); diensten op het contract staan in dezelfde groep (met 'nu N')
  const groepen = licentieGroepen([...opS, ...alleS.filter((y) => !opSIds.has(y.id) && !y.kaseya && (y.logical || y.pax8))])
    .map((g) => ({ ...g, terms: g.terms.map((t) => ({ ...t, op: opS.find((y) => y.id === t.id) })) }));
  const inGroep = new Set(groepen.flatMap((g) => g.terms.map((t) => t.id)));
  const groepOp = groepen.filter((g) => g.terms.some((t) => t.op)), groepRest = groepen.filter((g) => !g.terms.some((t) => t.op));
  const vanaf = (g) => { const p = g.terms.map((t) => (t.pax8?.perYear ? Number(t.price ?? t.pax8?.sell) / 12 : Number(t.price ?? t.pax8?.sell))).filter((n) => n > 0); return p.length ? ` · vanaf € ${Math.min(...p).toFixed(2)} p/m` : ''; };
  const dienstOpties = (
    <>
      {(groepOp.length > 0 || opS.some((y) => !inGroep.has(y.id))) && <optgroup label="Staat al op dit contract">
        {groepOp.map((g) => <option key={g.key} value={g.key}>{g.name} · nu {g.terms.filter((t) => t.op).map((t) => `${t.op.units ?? '?'} ${t.short}`).join(', ')}</option>)}
        {opS.filter((y) => !inGroep.has(y.id)).map((y) => <option key={y.id} value={y.id}>{y.name}{y.units != null ? ` · nu ${y.units}` : ''}{y.price != null ? ` · € ${Number(y.price).toFixed(2)}` : ''}</option>)}</optgroup>}
      {groepRest.length > 0 && <optgroup label="Licenties (kies daarna de termijn)">{groepRest.map((g) => <option key={g.key} value={g.key}>{g.name}{vanaf(g)}</option>)}</optgroup>}
      {alleS.some((y) => y.kaseya && !opSIds.has(y.id)) && <optgroup label="Kaseya-diensten">{alleS.filter((y) => y.kaseya && !opSIds.has(y.id)).map((y) => <option key={y.id} value={y.id}>{y.name}{y.price != null ? ` (€ ${y.price})` : ''}</option>)}</optgroup>}
      {overig && <optgroup label="Overige Autotask-diensten">{alleS.filter((y) => !y.logical && !y.kaseya && !inGroep.has(y.id) && !opSIds.has(y.id)).map((y) => <option key={y.id} value={y.id}>{y.name}{y.price != null ? ` (€ ${y.price})` : ''}</option>)}</optgroup>}
      {x.qty > 0 && <option value="nieuw">+ Nieuwe dienst aanmaken</option>}
    </>);
  const kiesRegel = (i, w) => {   // product gekozen: termijn van de aanvraag, anders die al op het contract staat, anders maand-jaar
    const g = groepen.find((y) => y.key === w);
    if (!g) { zetLic(i, { dienst: w, groep: '' }); return; }
    const t = g.terms.find((y) => y.pax8?.term && y.pax8.term === x.term) || g.terms.find((y) => y.op) || g.terms.find((y) => y.short === 'maand-jaar') || g.terms[0];
    zetLic(i, { groep: g.key, dienst: String(t.id) });
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Licentie besteld: afronden</h3>
      <div className="hint" style={{ marginTop: 0 }}>{wat(x)} voor <b>{x.company}</b>{x.ticketNumber ? ` · ticket ${x.ticketNumber}` : ''} · aangevraagd door {x.by}</div>
      {rest.length > 0 && <Msg kind="warn">De vorige keer lukte niet alles. Al gedaan: {(x.contractDeels || []).join(' ')} Hieronder staat alleen wat er nog op het contract moet.</Msg>}

      <label className="f">Contract</label>
      <select value={cid || ''} onChange={(ev) => { const v = ev.target.value === 'nieuw-tm' ? 'nieuw-tm' : +ev.target.value; setO(null); laad(v); }}>
        {o.contracts.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.kind === 'full' ? 'Full Service / Recurring Service' : c.kind === 'tm' ? 'Time & Materials' : c.typeLabel || 'contract'}){c.default ? ' · standaard' : ''}</option>)}
        <option value="nieuw-tm">+ Nieuw Time &amp; Materials-contract aanmaken</option>
      </select>
      {nieuwTm && <div className="hint" style={{ margin: '4px 0 0' }}>{o.contracts.length ? '' : 'Deze klant heeft nog geen contract. '}Bij afronden maakt de app een Time &amp; Materials-contract (standaardcontract, tarief L1/L2) en zet de licenties daarop.</div>}
      {contract?.kind === 'tm' && <div className="hint" style={{ margin: '4px 0 0' }}>Time &amp; Materials: de losse licenties komen op dit contract (staat Autotask dat niet toe, dan op 'Diensten - {x.company}' ernaast). Een pakket hoort bij een Full Service-contract.</div>}

      <label className="f">1. Pakket (service bundle)</label>
      <div className="row" style={{ gap: 10, alignItems: 'center' }}>
        <select value={pakket} onChange={(ev) => { setPakket(ev.target.value); if (ev.target.value && !parseInt(pQty, 10)) setPQty(teken); }} style={{ flex: 1 }} disabled={nieuwTm}>
          <option value="">Pakket niet aanpassen</option>
          {opB.length > 0 && <optgroup label="Staat al op dit contract">{opB.map((y) => <option key={y.id} value={y.id}>{y.name}{y.units != null ? ` · nu ${y.units}` : ''}{y.price != null ? ` · € ${Number(y.price).toFixed(2)}` : ''}</option>)}</optgroup>}
          <optgroup label="Pakketten van Justdata">{alleB.filter((y) => !opBIds.has(y.id)).map((y) => <option key={y.id} value={y.id}>{y.name}{y.price != null ? ` (€ ${y.price})` : ''}</option>)}</optgroup>
        </select>
        {pakket && <span>Aantal <input type="number" value={pQty} onChange={(ev) => setPQty(ev.target.value)} style={{ width: 80 }} /></span>}
      </div>
      {pakket && <div className="hint" style={{ margin: '4px 0 0' }}>{stand(opB, pakket, pQty)}{gekozenB?.contains?.length ? ` Pakket bevat: ${gekozenB.contains.join(', ')}.` : ''}</div>}
      {o.bundleError && <div className="hint" style={{ margin: '4px 0 0', color: 'var(--rd)' }}>Pakket nog niet aangemaakt in Autotask: {o.bundleError}</div>}

      <label className="f">2. Losse licenties {pakket ? '(naast het pakket, bijv. Basis + Business Premium)' : ''}</label>
      {lics.map((l, i) => { const g = vind(l.dienst); const pax = g && g.pax8; const gr = groepen.find((y) => y.key === l.groep); return (
        <div key={i} style={{ marginBottom: 6 }}>
          <div className="row" style={{ gap: 10, alignItems: 'center' }}>
            <select value={l.groep || l.dienst} onChange={(ev) => kiesRegel(i, ev.target.value)} style={{ flex: 1 }}>
              <option value="">{i === 0 ? 'Geen losse licentie' : 'Kies de licentie'}</option>{dienstOpties}</select>
            {l.dienst && <span>Aantal <input type="number" value={l.qty} onChange={(ev) => zetLic(i, { qty: ev.target.value })} style={{ width: 80 }} /></span>}
            {lics.length > 1 && <button className="linkknop" onClick={() => setLics(lics.filter((_, j) => j !== i))}>weg</button>}
          </div>
          {gr && <div className="btns" style={{ margin: '5px 0 0', alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Termijn:</span>
            {gr.terms.map((t) => <button key={t.id} type="button" className={`btn s${String(t.id) === String(l.dienst) ? ' p' : ''}`} onClick={() => zetLic(i, { dienst: String(t.id) })}
              title={t.name}>{t.short}{Number(t.price ?? t.pax8?.sell) ? ` · € ${Number(t.price ?? t.pax8?.sell).toFixed(2)}${t.pax8?.perYear ? ' per jaar' : ' p/m'}` : ''}{t.op ? ` · nu ${t.op.units ?? '?'}` : ''}</button>)}</div>}
          {l.dienst && l.dienst !== 'nieuw' && <div className="hint" style={{ margin: '3px 0 0' }}>{stand(opS, l.dienst, l.qty)}{i === 0 && o.suggest && String(o.suggest.itemId) === String(l.dienst) ? ` Voorgesteld omdat de naam past bij ${x.product}.` : ''}</div>}
          {pax && <div className="hint" style={{ margin: '2px 0 0' }}><b>Pax8:</b> {pax.termLabel}{pax.buy != null ? ` · inkoop € ${Number(pax.buy).toFixed(2)}` : ''} · verkoop € {Number(pax.sell ?? g.price ?? 0).toFixed(2)} {pax.perYear ? 'per jaar (jaarlijks vooraf)' : 'p/m'}{pax.pax8Qty != null ? ` · bij deze klant in Pax8: ${pax.pax8Qty}` : ''}</div>}
          {l.dienst === 'nieuw' && <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 220 }}><label className="f">Naam</label><input value={l.nieuw.name} onChange={(ev) => zetLic(i, { nieuw: { ...l.nieuw, name: ev.target.value } })} style={{ width: '100%' }} /></div>
            <div><label className="f">Verkoopprijs p/m</label><input type="number" step="0.01" value={l.nieuw.price} onChange={(ev) => zetLic(i, { nieuw: { ...l.nieuw, price: ev.target.value } })} style={{ width: 130 }} /></div>
            <div><label className="f">Inkoopprijs p/m</label><input type="number" step="0.01" value={l.nieuw.cost} onChange={(ev) => zetLic(i, { nieuw: { ...l.nieuw, cost: ev.target.value } })} style={{ width: 130 }} /></div>
          </div>}
        </div>); })}
      <div className="btns" style={{ margin: 0, alignItems: 'center' }}><button className="linkknop" onClick={() => setLics([...lics, { dienst: '', groep: '', qty: teken, nieuw: { name: '', price: '', cost: '' } }])}>+ Losse licentie toevoegen</button>
        <label className="chk" style={{ marginLeft: 'auto' }}><input type="checkbox" checked={overig} onChange={(ev) => setOverig(ev.target.checked)} /><span>Ook overige Autotask-diensten tonen</span></label></div>

      {kaseyaExtra.length > 0 && <>
        <label className="f">3. Kaseya per gebruiker ({teken > 0 ? '+1' : '-1'})</label>
        {kaseyaExtra.map((y) => (
          <label key={y.id} className="chk"><input type="checkbox" checked={extra.includes(String(y.id))} onChange={(ev) => setExtra((l) => (ev.target.checked ? [...l, String(y.id)] : l.filter((z) => z !== String(y.id))))} />
            <span>{y.name}{y.units != null ? ` (nu ${y.units})` : ''}</span></label>))}
      </>}

      {items.length > 0 && <div className="card" style={{ padding: '8px 12px', marginTop: 10, background: 'var(--bg)' }}>
        {items.map((y, i) => <div key={i} className="sm-regel"><span>{y.qty > 0 ? '+' : ''}{y.qty}x {y.name || 'nieuwe dienst'}{y.price ? ` (€ ${Number(y.price).toFixed(2)})` : ''}</span><b>€ {(y.qty * (y.price || 0)).toFixed(2)}</b></div>)}
        <div className="sm-totaal"><span>Maandbedrag {totaal >= 0 ? 'erbij' : 'eraf'}</span><b>€ {Math.abs(totaal).toFixed(2)}</b></div>
      </div>}
      <label className="f">Notitie op het ticket (optioneel)</label>
      <input value={note} onChange={(ev) => setNote(ev.target.value)} placeholder="Bijv. besteld met jaarcontract" style={{ width: '100%' }} />
      <div className="hint">{items.length ? '' : 'Geen contractwijziging. '}Afronden: notitie op het ticket op jouw naam, het ticket gaat verder en {x.by} krijgt een melding.</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!kan} onClick={() => close({ id: x.id, contractId: items.length ? cid : null, qty: x.qty, items: items.map(({ price, ...y }) => y), note: note.trim(), ...(force ? { forceContract: true } : {}) })}>Afronden</button></div>
    </>);
}

// v2.161: een aanvraag als tabelregel: soort · omschrijving · klant + ticket · status · acties (alle knoppen van voorheen)
function Rij({ x, d, laad, focus }) {
  const status = x.status === 'open' ? <StatusPill k="r">Te bestellen</StatusPill> : x.status === 'opgepakt' ? <StatusPill k="o" title={`Opgepakt door ${x.pickedBy}`}>Opgepakt door {x.pickedBy}</StatusPill>
    : <StatusPill k="g" title={`${x.qty > 0 ? 'Besteld' : 'Afgezegd'} door ${x.doneBy}`}>{x.qty > 0 ? 'Besteld' : 'Afgezegd'} door {x.doneBy}</StatusPill>;
  const oppakken = async () => { if (await act('lic.oppakken', { id: x.id }, { msg: 'Oppakken...' })) { toast('Opgepakt; er staat een notitie op het ticket.', 'g'); laad(); } };
  const afronden = async () => {
    const r = await openModal((close) => (isTel(x) ? <TelefonieAfronden x={x} close={close} /> : <Afronden x={x} close={close} />), { wide: true });
    if (!r) return;
    const y = await act('lic.afronden', r, { msg: 'Contract aanpassen en afronden...' });
    if (y) toast(`Afgerond.${y.resumed ? ` Ticket hervat (${y.resumed}).` : ''}`, 'g');
    laad(true);   // ook na een fout: de aanvraag kan deels op het contract staan
  };
  const lopend = x.subscription?.source === 'pax8' && x.subscription.key;   // v2.135: gaat over een abonnement dat al loopt
  const ref = { ticketId: x.ticketId || null, ticketNumber: x.ticketNumber || '', requestId: x.id };
  const hoogOp = async () => { const m = await import('./Pax8Ophogen.jsx'); if (await m.ophogen({ companyId: x.companyId, company: x.company, subId: lopend, aantal: x.qty, ...ref })) laad(); };
  const minder = async () => {
    const m = await import('./Pax8Opzeggen.jsx');
    const titel = `${wat(x)} bij ${x.company}`;
    if (lopend ? await m.opzeggen([{ id: lopend, remove: -x.qty }], { ...ref, titel }) : await m.zelfOpzeggen({ ...ref, id: x.ticketId, number: x.ticketNumber, companyId: x.companyId, company: x.company })) laad();
  };
  const weg = async () => { if (await ask(`Aanvraag ${wat(x)} intrekken?`, 'Intrekken') && await act('lic.weg', { id: x.id }, { msg: 'Intrekken...' })) laad(); };
  const sub = [`aangevraagd door ${x.by} op ${x.at}`, x.note].filter(Boolean).join(' · ');
  return (
    <tr id={`lic-${x.id}`} className={focus ? 'kt-focus' : undefined}>
      <td>{isTel(x) ? <StatusPill k="b" icon={Phone}>Telefonie (IPOne)</StatusPill> : <StatusPill k="mu" icon={KeyRound}>Licentie (Pax8)</StatusPill>}</td>
      <td><div className="kt-hoofd"><b title={wat(x)}>{wat(x)}</b>
        {x.newUser && <span className="kt-sub">nieuwe medewerker {x.newUser.given} {x.newUser.sur}</span>}
        <span className="kt-sub" title={sub}>{sub}</span>
        {x.result && <span className="kt-sub" title={x.result}>{x.result}</span>}</div></td>
      <td><div className="kt-hoofd"><span>{x.company}</span>
        {x.ticketId ? <button type="button" className="linkknop kt-ticket" {...naast('ticket', x.ticketId)} onClick={() => openTicket(x.ticketId)} title="Ticket openen"><Ticket size={12} />{x.ticketNumber || 'Ticket openen'}</button>
          : x.ticketNumber ? <span className="kt-sub">{x.ticketNumber}</span> : null}</div></td>
      <td>{status}</td>
      <td className="kt-acties"><div className="kt-knoppen">
        {d.canOrder && x.status === 'open' && <Btn s icon={Hand} onClick={oppakken}>Oppakken</Btn>}
        {d.pax8Inkoop && !isTel(x) && x.status !== 'afgerond' && (x.qty || 0) > 0 && !x.pax8Order && lopend && <Btn s icon={Plus} onClick={hoogOp}>Ophogen in Pax8 ({x.subscription.qty} naar {x.subscription.qty + x.qty})</Btn>}
        {d.pax8Inkoop && !isTel(x) && x.status !== 'afgerond' && (x.qty || 0) < 0 && !x.pax8Order && <Btn s icon={Minus} onClick={minder}>{x.subscription?.qty > -x.qty ? `Minderen in Pax8 (${x.subscription.qty} naar ${x.subscription.qty + x.qty})` : 'Opzeggen in Pax8'}</Btn>}
        {d.pax8Inkoop && !isTel(x) && x.status !== 'afgerond' && (x.qty || 0) > 0 && !x.pax8Order && !lopend && <Btn s icon={ShoppingCart} title="Naar Pax8 > Bestellen, klant en product al ingevuld" onClick={() => {
          doorgeven.pax8 = { autotaskId: x.companyId, productId: x.productId || '', qty: x.qty, what: wat(x), requestId: x.id };
          window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'pax8' } })); setTimeout(() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })), 50); }}>Bestellen in Pax8</Btn>}
        {!x.pax8Order && x.pax8Busy && Date.now() / 1000 - (x.pax8Busy.ts || 0) < 600 && <Chip k="o" title="Even wachten; daarna staat hij op besteld">Wordt besteld in Pax8{x.pax8Busy.by ? ` door ${x.pax8Busy.by}` : ''}</Chip>}
        {x.pax8Order && <Chip k="g" title={`Door ${x.pax8Order.by} op ${x.pax8Order.at}: ${x.pax8Order.what || ''}`}>Verwerkt in Pax8</Chip>}
        {d.canOrder && x.status !== 'afgerond' && <Btn s v={x.status === 'opgepakt' ? 'p' : ''} icon={CheckCircle2} onClick={afronden}>{isTel(x) ? 'Besteld bij IPOne' : 'Licentie besteld'}</Btn>}
        {x.status !== 'afgerond' && (x.byMail === d.me || d.canOrder) && <Btn s icon={Trash2} onClick={weg} title="Intrekken" />}
      </div></td>
    </tr>);
}

function Tabel({ rijen, d, focus, laad, label }) {
  return (
    <div className="kt-wrap">
      <table className="kt" aria-label={label}>
        <colgroup><col style={{ width: 146 }} /><col /><col style={{ width: '19%' }} /><col style={{ width: 150 }} /><col style={{ width: '32%' }} /></colgroup>
        <thead><tr><th>Soort</th><th>Aanvraag</th><th>Klant en ticket</th><th>Status</th><th className="kt-acties">Acties</th></tr></thead>
        <tbody>{rijen.map((x) => <Rij key={x.id} x={x} d={d} focus={focus === x.id} laad={laad} />)}</tbody>
      </table>
    </div>);
}

// Maandwijzigingen (Wijzigingen.jsx; lazy: Wijzigingen.jsx gebruikt zelf LicentieKeuze uit dit bestand)
const Maandwijzigingen = lazy(() => import('./Wijzigingen.jsx'));
const VrijeExtensies = lazy(() => import('./TelProc.jsx').then((m) => ({ default: m.VrijeExtensies })));

// v2.161: de drie onderdelen zijn een schakelaar in de werkbalk (bij Aanvragen) of in een smalle regel erboven (de andere twee)
const WEERGAVEN = [['open', 'Aanvragen', KeyRound, 'Licenties en telefonie'], ['maand', 'Maandwijzigingen', CalendarRange, 'Maandwijzigingen (Exact)'], ['vrij', 'Vrije extensies', Phone, 'Vrije extensies (telefonie)']];
export default function Licenties() {
  const [weergave, setWeergave] = useState('open');
  const schakel = (
    <div className="rk-pills lic-schakel" role="group" aria-label="Onderdeel van Licenties">
      {WEERGAVEN.map(([k, l, I, t]) => <button key={k} type="button" className={weergave === k ? 'on' : ''} aria-pressed={weergave === k} title={t} onClick={() => setWeergave(k)}><I size={13} /> {l}</button>)}
    </div>);
  if (weergave === 'open') return <Aanvragen schakel={schakel} />;
  return (
    <>
      <div className="lic-boven">{schakel}</div>
      <Suspense fallback={<Loading text="Laden..." />}>{weergave === 'vrij' ? <VrijeExtensies /> : <Maandwijzigingen />}</Suspense>
    </>);
}

function Aanvragen({ schakel }) {
  const [d, setD] = useState(null);
  const [toon, setToon] = useState('');
  const [soort, setSoort] = useState('');
  const [q, setQ] = useState('');
  const [uitleg, setUitleg] = useState(false);
  const [klaarOpen, setKlaarOpen] = useState(false);
  const [focus] = useState(() => { const f = doorgeven.licentie; delete doorgeven.licentie; return f || null; });   // vanuit een melding
  useEffect(() => {
    if (!d || !focus) return;
    if (d.requests?.some((x) => x.id === focus && x.status === 'afgerond')) setKlaarOpen(true);   // melding over een afgeronde aanvraag: sectie open
    setTimeout(() => document.getElementById(`lic-${focus}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 80);
  }, [d, focus]);
  const laad = (fresh) => lees('lic.lijst', { fresh: !!fresh }, (x) => setD(x)).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(true); const t = setInterval(() => laad(false), 60000); return () => clearInterval(t); }, []);
  useEffect(() => opWijziging(() => laad(true)), []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <><Filterbalk className="lic-werkbalk" label="Licenties">{schakel}</Filterbalk><Loading text="Aanvragen ophalen..." /></>;
  if (d.error) return <><Filterbalk className="lic-werkbalk" label="Licenties">{schakel}</Filterbalk><Msg kind="warn">{d.error}</Msg></>;
  const ql = q.trim().toLowerCase();
  const past = (x) => (!soort || (soort === 'tel' ? isTel(x) : !isTel(x))) && (!ql || JSON.stringify([x.company, x.what, x.name, x.by, x.pickedBy, x.ticketNumber, x.product]).toLowerCase().includes(ql));
  const alleOpen = d.requests.filter((x) => x.status !== 'afgerond');
  const open = alleOpen.filter((x) => past(x) && (!toon || x.status === toon));
  const klaarAlle = d.requests.filter((x) => x.status === 'afgerond');
  const klaar = klaarAlle.filter((x) => past(x) && !toon);
  const nOpen = alleOpen.filter((x) => x.status === 'open').length;
  const nOpgepakt = alleOpen.filter((x) => x.status === 'opgepakt').length;
  const nTel = alleOpen.filter(isTel).length;
  const filter = toon || soort || ql;
  const wis = () => { setToon(''); setSoort(''); setQ(''); };
  const items = [
    { key: 'open', l: 'Te bestellen', n: nOpen, s: 'nog niemand heeft hem opgepakt', k: nOpen ? 'r' : 'g', stil: !nOpen, on: toon === 'open', onClick: () => setToon(toon === 'open' ? '' : 'open'), title: 'Klik: alleen deze aanvragen tonen' },
    { key: 'opgepakt', l: 'Opgepakt', n: nOpgepakt, s: 'wordt besteld', k: 'o', stil: !nOpgepakt, on: toon === 'opgepakt', onClick: () => setToon(toon === 'opgepakt' ? '' : 'opgepakt'), title: 'Klik: alleen opgepakte aanvragen tonen' },
    { key: 'tel', l: 'Telefonie open', n: nTel, s: 'IPOne', k: 'b', stil: !nTel, on: soort === 'tel', onClick: () => setSoort(soort === 'tel' ? '' : 'tel'), title: 'Klik: alleen telefonie (zelfde filter als de keuzelijst Soort)' },
    { key: 'klaar', l: 'Afgerond', n: klaarAlle.length, s: 'laatste 30 dagen', k: 'g', stil: !klaarAlle.length, on: klaarOpen, onClick: () => setKlaarOpen(!klaarOpen), title: 'Klik: de afgeronde aanvragen onderaan open- of dichtklappen' },
  ];
  return (
    <div className="lic-pagina">
      <KpiStrook className="lic-strook" label="Licentieaanvragen in cijfers" items={items} rechts={<UitlegKnop open={uitleg} onClick={() => setUitleg(!uitleg)} label="Hoe werken licentieaanvragen?" />} />
      {uitleg && <Uitlegblok regels={[
        d.canOrder ? ['Wat doe jij', 'Aanvragen van collega\'s: pak er een op (iedereen ziet dan dat jij hem doet), bestel in Pax8 (licenties) of het IPOne-portaal (telefonie) en rond af: het contract wordt aangepast.']
          : ['Wat zie je', 'Alle open licentie- en telefonieaanvragen en wie ze oppakt, plus je eigen afgeronde.'],
        ['Aanvragen', 'Een aanvraag doe je in een ticket met de knop Licentie of Telefonie. Het ticket wacht dan op een collega.'],
        d.canOrder ? ['Tijd', 'Je tijd komt als tijdregel in het ticket; het ticket blijft op naam van de behandelaar.'] : null,
        ['Tellers', 'Klik op een teller om de lijst daarop te filteren; nog een keer klikken toont weer alles. Afgerond klapt de afgeronde aanvragen onderaan open.'],
      ]} />}
      <Filterbalk className="lic-werkbalk" label="Licentieaanvragen filteren" rechts={<>
        <span className="lic-teller">{open.length}{filter ? ` van ${alleOpen.length}` : ''} open</span>
        <Vernieuw s label="" title="Vernieuwen" onClick={() => laad(true)} />
      </>}>
        {schakel}
        <WbKeuze value={soort} onChange={setSoort} leeg="Soort" label="Soort aanvraag" opties={[['lic', 'Alleen licenties (Pax8)'], ['tel', 'Alleen telefonie (IPOne)']]} />
        <SearchBox value={q} onChange={setQ} placeholder="Zoek klant, licentie, aanvrager of ticket..." />
      </Filterbalk>
      {open.length ? <Tabel rijen={open} d={d} focus={focus} laad={() => laad(true)} label="Open aanvragen" />
        : filter && alleOpen.length ? <Leeg klein icon={KeyRound} titel="Geen open aanvraag past bij dit filter" uitleg={alleOpen.length === 1 ? 'Er staat 1 aanvraag open.' : `Er staan ${alleOpen.length} aanvragen open.`}><Btn s onClick={wis}>Filter wissen</Btn></Leeg>
          : <Leeg klein icon={CheckCircle2} titel="Geen open aanvragen" uitleg="Een aanvraag doe je vanuit een ticket met de knop Licentie of Telefonie." />}
      {klaar.length > 0 && (
        <section className="lic-klaar">
          <button type="button" className="inklap-kop" aria-expanded={klaarOpen} onClick={() => setKlaarOpen(!klaarOpen)}>
            {klaarOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<CheckCircle2 size={15} /> Afgerond (laatste 30 dagen) <em>{klaar.length}</em></button>
          {klaarOpen && <Tabel rijen={klaar} d={d} focus={focus} laad={() => laad(true)} label="Afgeronde aanvragen" />}
        </section>)}
    </div>);
}
