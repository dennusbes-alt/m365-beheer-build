// v2.122: Pax8 als eigen onderdeel (startscherm, groep Commercieel), alleen voor de inkoop (rechten.PAX8_INKOOP).
// Tabbladen: Bestellen (klant -> producten -> winkelmand -> controleren bij Pax8 -> bestellen), Klantenoverzicht (alle licenties per klant,
// per looptijd en betaalperiode, met het verschil met vorige maand), Abonnementen (aantal wijzigen, opzeggen, historie) en Bestelhistorie.
// Een Pax8-bedrijf aanmaken (`Pax8BedrijfNieuw`) wordt ook gebruikt in Sales (nieuwe klant) en in het bedrijfsvenster.
import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, ArrowUpDown, Building2, CalendarClock, CheckCircle2, ChevronDown, ChevronRight, List as ListIcon, ClipboardCheck, Euro, History, KeyRound, Link2, Minus, Package, Plus, RefreshCw, Search, ShoppingCart, Sparkles, Trash2, Users, XCircle, UserX, Ticket } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Kies } from './ui.jsx';
import { Hero, Kpi, KpiRij } from './Rijk.jsx';
import { DataTabel } from './MgInzicht.jsx';
import { doorgeven, openBedrijf, openTicket, startTab } from './store.jsx';
import { KoppelRegel } from './ActiefTicket.jsx';
import { pax8BedrijfMaken } from './Pax8Bedrijf.jsx';
import { Gepland, Toekomst, opzeggen } from './Pax8Opzeggen.jsx';
import { lopendeAbonnementen, ophogen } from './Pax8Ophogen.jsx';
import Ongebruikt from './Pax8Ongebruikt.jsx';
import { VrijWaarschuwing } from './VrijeLicenties.jsx';

const eur = (v) => (v == null || v === '' ? '-' : `€ ${Number(v).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');
const maandNaam = (m) => (m ? new Date(`${m}-01T12:00:00`).toLocaleDateString('nl-NL', { month: 'long', year: 'numeric' }) : '');
// volgorde en kleur van de soorten (looptijd-betaling)
const SOORT_VOLG = ['maand-maand', 'jaar-maand', 'jaar-jaar', '2 jaar-maand', '2 jaar-2 jaar', '3 jaar-maand', '3 jaar-jaar', '3 jaar-3 jaar'];
const soortSort = (a, b) => { const i = SOORT_VOLG.indexOf(a); const j = SOORT_VOLG.indexOf(b); return (i < 0 ? 99 : i) - (j < 0 ? 99 : j) || a.localeCompare(b); };
const SOORT_UITLEG = {
  'maand-maand': 'maandelijks opzegbaar, per maand betalen',
  'jaar-maand': 'jaarverbintenis, per maand betalen',
  'jaar-jaar': 'jaarverbintenis, per jaar vooraf betalen',
};

const STATUS_NL = { Active: 'actief', PendingCancel: 'loopt af', Cancelled: 'opgezegd', Converted: 'omgezet', Trial: 'proef', Inactive: 'inactief' };
const verbintenis = (t) => { const s = String(t || '').toLowerCase(); const n = (s.match(/\d+/) || [])[0];
  return !s || /month/.test(s) ? 'maandelijks opzegbaar' : /year/.test(s) ? `verbintenis ${n && n !== '1' ? `${n} jaar` : '1 jaar'}` : `verbintenis ${t}`; };

// initialen en een vaste kleur per naam (klant- en leverancierslogo's)
const KLEUREN = ['#1b7ea9', '#00aeef', '#1b8a55', '#7c4dbd', '#c2410c', '#0f766e', '#b45309', '#be185d', '#003f6b', '#4f46e5'];
const kleurVan = (t) => KLEUREN[[...String(t || '?')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7) % KLEUREN.length];
const initialen = (t) => String(t || '?').replace(/\b(b\.?v\.?|bv|holding|de|het|van)\b/gi, '').trim().split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
const LEV_KLEUR = { microsoft: '#0078d4', inky: '#6d28d9', acronis: '#d22630', foxit: '#ea580c', adobe: '#dc2626', dropbox: '#0061ff', google: '#1a73e8', sophos: '#005bc8' };
const levKleur = (v) => LEV_KLEUR[String(v || '').toLowerCase().split(/\s/)[0]] || kleurVan(v);
export function Logo({ t, kleur, klein }) { return <span className={`px-logo${klein ? ' klein' : ''}`} style={{ background: kleur || kleurVan(t) }}>{initialen(t)}</span>; }
export const Pills = ({ v, set, opties }) => (
  <div className="rk-pills px-pills">{opties.map(([k, l, n, I]) => <button type="button" key={k} className={v === k ? 'on' : ''} onClick={() => set(k)}>{I && <I size={14} />}{l}{n != null && <span>{n}</span>}</button>)}</div>);
const termKleur = (s) => (s === 'maand-maand' ? 'mm' : /-jaar$|^jaar-jaar/.test(s) ? 'jj' : 'jm');
const Termen = ({ lijst, r }) => <span className={`px-termen${r ? ' r' : ''}`}>{lijst.map(([s, n]) => <span key={s} className={`px-term t-${termKleur(s)}`} title={SOORT_UITLEG[s] || s}>{n}x {s}</span>)}</span>;

export function Delta({ n, title }) {
  if (n == null) return null;
  const k = n > 0 ? 'plus' : n < 0 ? 'min' : 'nul';
  return <span className={`px-delta ${k}`} title={title || 'Verschil met vorige maand'}>{n > 0 ? `+${n}` : n < 0 ? `${n}` : '0'}</span>;
}

// Vanuit een ticket (directie bestelt zelf): alle Pax8-acties gaan met ticketId, zodat tijd en acties in het ticket komen.
export const PX_TICKET = { t: null };
const zetPxTicket = (t) => { PX_TICKET.t = t; window.dispatchEvent(new CustomEvent('px-ticket')); };
const tk = () => (PX_TICKET.t ? { ticketId: PX_TICKET.t.id, ticketNumber: PX_TICKET.t.number } : {});

function TerugNaarTicket() {
  const [t, setT] = useState(PX_TICKET.t);
  useEffect(() => { const f = () => setT(PX_TICKET.t); f(); window.addEventListener('px-ticket', f); return () => window.removeEventListener('px-ticket', f); }, []);
  if (!t) return <KoppelRegel wat="Bestellen, wijzigen en opzeggen in Pax8" />;
  return (
    <div className="px-ticketbalk"><Ticket size={16} /><span>Je werkt voor ticket <b>{t.number || t.id}</b>{t.title ? ` · ${t.title}` : ''}. Bestellen, wijzigen en opzeggen komen met tijd en notitie vanzelf in het ticket.</span>
      <Btn s v="p" icon={Ticket} onClick={() => terugNaarTicket()}>Terug naar ticket</Btn><Btn s onClick={() => zetPxTicket(null)}>Loskoppelen</Btn></div>);
}

async function terugNaarTicket() {
  const t = PX_TICKET.t;
  if (!t) return;
  const r = await api('tl.stand', { id: t.id }, { quiet: true }).catch(() => null);
  const s = r?.session;
  const ok = await openModal((close) => <>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Ticket size={18} />Geregistreerd op ticket {t.number || t.id}</h3>
    {s ? <><div className="hint" style={{ marginTop: 0 }}>Sinds {s.start}: <b>{s.minutes} minuten</b> (per kwartier naar boven){s.saved ? ', opgeslagen in Autotask' : ', wordt opgeslagen'}.</div>
      <div className="oz-uitkomst">{s.items.map((i, n) => <div key={n} className="ok"><CheckCircle2 size={15} /><span>{i.at} {i.text}</span></div>)}</div>
      <div className="hint">Klopt iets niet? In het ticket kun je de tijdregel en notities corrigeren.</div></>
      : <div className="hint">Er is nog niets geregistreerd op dit ticket.</div>}
    <div className="foot"><button className="btn" onClick={() => close(null)}>Hier blijven</button><button className="btn p" onClick={() => close(true)}>Naar het ticket</button></div></>);
  if (ok) { zetPxTicket(null); openTicket(t.id); }
}

export default function Pax8Inkoop() {
  const [tab, setTab] = useState(() => startTab('pax8', 'bestellen'));
  const [gen, setGen] = useState(0);
  const [start, setStart] = useState(null);   // px.inkoop.start: Pax8-klanten met tellers (kopband en Bestellen)
  const laad = (fresh) => api('px.inkoop.start', { fresh }, { quiet: !fresh, msg: fresh ? 'Pax8 vernieuwen...' : undefined }).then(setStart).catch((e) => setStart({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const ga = (e) => { const t = e.detail?.pax8; if (t) setTab((oud) => { if (doorgeven.pax8 || oud !== t) setGen((g) => g + 1); return t; }); };
    window.addEventListener('jd-naar', ga);
    return () => window.removeEventListener('jd-naar', ga);
  }, []);
  const c = start?.companies || [];
  const met = c.filter((x) => x.qty > 0);
  const tot = c.reduce((a, x) => ({ subs: a.subs + (x.subs || 0), qty: a.qty + (x.qty || 0) }), { subs: 0, qty: 0 });
  const nieuw = async () => { if (await pax8BedrijfMaken({})) { await laad(true); setGen((g) => g + 1); } };
  const TABS = [['bestellen', 'Bestellen', null, ShoppingCart], ['klanten', 'Klantenoverzicht', null, Users], ['abonnementen', 'Abonnementen', null, KeyRound], ['ongebruikt', 'Ongebruikt', null, UserX], ['historie', 'Bestelhistorie', null, History]];
  return (
    <div className="px8 klanten breed">
      <Hero icon={Package} titel="Pax8" sub="Licenties bestellen, per klant overzien en abonnementen beheren, rechtstreeks in Pax8"
        acties={<><Btn icon={RefreshCw} onClick={() => { laad(true); setGen((g) => g + 1); }}>Vernieuwen</Btn><Btn v="p" icon={Plus} onClick={nieuw}>Nieuw Pax8-bedrijf</Btn></>}>
        <Kpi icon={ShoppingCart} n={c.length || (start ? 0 : '…')} l="Pax8-klanten" s="klik: bestellen voor een klant" k="c" on={tab === 'bestellen'} onClick={() => setTab('bestellen')} />
        <Kpi icon={Users} n={start ? met.length : '…'} l="Klanten met licenties" s={start ? `${c.length - met.length} zonder abonnement` : 'ophalen...'} k="b" on={tab === 'klanten'} onClick={() => setTab('klanten')} />
        <Kpi icon={KeyRound} n={start ? tot.qty : '…'} l="Licenties" s={start ? `${tot.subs} lopende abonnementen` : ''} k="g" on={tab === 'abonnementen'} onClick={() => setTab('abonnementen')} />
        <Kpi icon={History} n={<ArrowRight size={20} />} l="Bestelhistorie" s="bestellingen en logboek" k="p" on={tab === 'historie'} onClick={() => setTab('historie')} />
      </Hero>
      <TerugNaarTicket />
      <Pills v={tab} set={setTab} opties={TABS} />
      {start?.error && <Msg kind="err">{start.error}</Msg>}
      {tab === 'bestellen' && <Bestellen key={gen} naar={setTab} d={start} laad={laad} nieuw={nieuw} />}
      {tab === 'klanten' && <Klantenoverzicht key={gen} />}
      {tab === 'abonnementen' && <Abonnementen key={gen} />}
      {tab === 'ongebruikt' && <Ongebruikt key={gen} />}
      {tab === 'historie' && <Historie key={gen} />}
    </div>);
}

// ---------------------------------------------------------------- 1. Bestellen
// Sales (v2.122.5): licenties bestellen voor de klant van een definitieve offerte. sa.offerte.pax8 geeft de licentieregels en het
// Pax8-bedrijf en opent voor sales tijdelijk het bestellen voor alleen die klant. Het contract staat er al (gemaakt bij 'definitief').
export async function offerteBestellen({ companyId, opportunityId, company }) {
  const r = await api('sa.offerte.pax8', { companyId, opportunityId: opportunityId || null }, { msg: 'Offerte en Pax8-klant ophalen...' }).catch((e) => { toast(e.message || String(e), 'r'); return null; });
  if (!r) return null;
  if (!r.pax8) {
    return openModal((close) => <><h3>Licenties bestellen: {company || r.company}</h3>
      <Msg kind="warn">Deze klant staat nog niet (gekoppeld) in Pax8. Maak het Pax8-bedrijf aan, of vraag de inkoop hem in Pax8 te koppelen aan het Autotask-bedrijf.</Msg>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button>
        <button className="btn p" onClick={async () => { close(null); if (await pax8BedrijfMaken({ autotaskCompanyId: companyId, naam: company || r.company })) offerteBestellen({ companyId, opportunityId, company }); }}>Pax8-bedrijf aanmaken</button></div></>);
  }
  return openModal((close) => <div className="px8 px-offerte"><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ShoppingCart size={18} />Licenties bestellen volgens offerte {r.number}: {r.pax8.name}</h3>
    <div className="hint" style={{ marginTop: 0 }}>De offerte is definitief ({r.definitief}); het contract in Autotask staat er al. Bestel hier de licenties in Pax8: Pax8 levert en factureert.</div>
    <Bestellen naar={() => close(true)} d={{ companies: [r.pax8] }} laad={() => {}} nieuw={() => {}} offer={{ ...r, autotaskId: companyId, opportunityId }} />
    <div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div></div>, { wide: true });
}

function Bestellen({ naar, d, laad, nieuw, offer = null }) {
  const [klant, setKlant] = useState(null);
  const [q, setQ] = useState('');
  const [mand, setMand] = useState([]);
  const [aanvraagKlaar, setAanvraagKlaar] = useState(false);   // audit C4: aanvraag is besteld; een volgende bestelling hier hoort er niet meer bij
  const [vooraf] = useState(() => { if (offer) return { pax8Id: offer.pax8.id }; const x = doorgeven.pax8; delete doorgeven.pax8; if (x?.ticketId) zetPxTicket({ id: x.ticketId, number: x.ticketNumber, title: x.ticketTitle }); return x || null; });
  const [check, setCheck] = useState(null);   // {ok, error} van de proefbestelling
  useEffect(() => {   // voorinvulling (licentieaanvraag, bedrijfsvenster, klantenoverzicht)
    if (!vooraf || klant || !d?.companies) return;
    const k = d.companies.find((x) => (vooraf.pax8Id && x.id === vooraf.pax8Id) || (vooraf.autotaskId != null && x.autotaskId === Number(vooraf.autotaskId)));
    if (k) setKlant(k);
  }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  const [lopend, setLopend] = useState([]);   // abonnementen die al lopen: ophogen gaat voor een tweede abonnement
  const laadLopend = () => { if (klant && !offer) lopendeAbonnementen(klant.id, true).then(setLopend).catch(() => setLopend([])); };
  useEffect(() => { setLopend([]); laadLopend(); }, [klant?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const hoogOp = async (s) => { if (await ophogen({ pax8Id: klant.id, company: klant.name, subId: s?.id, aantal: vooraf?.qty, requestId: aanvraagKlaar ? undefined : vooraf?.requestId, ...tk() })) { laadLopend(); if (laad) laad(true); } };
  useEffect(() => { setCheck(null); }, [mand, klant]);
  if (!d) return <Loading text="Pax8-klanten ophalen..." />;
  if (d.error) return null;
  const regels = mand.map((x, i) => ({ ...x, lineItemNumber: i + 1 }));
  const totaal = regels.reduce((s, x) => ({ buy: s.buy + (Number(x.option.buy) || 0) * x.quantity, sell: s.sell + (Number(x.option.sell) || 0) * x.quantity }), { buy: 0, sell: 0 });
  const body = () => ({ companyId: klant.id, companyName: klant.name, requestId: (!aanvraagKlaar && vooraf?.requestId) || '', ...tk(), ...(offer ? { offerte: { companyId: offer.autotaskId, opportunityId: offer.opportunityId || null } } : {}),
    lines: regels.map((x) => ({ productId: x.productId, name: x.name, quantity: x.quantity, billingTerm: x.option.billingTerm, commitmentTermId: x.option.commitmentTermId, provisioning: x.provisioning, termLabel: x.option.label })) });
  const controleer = async () => { const r = await act('px.inkoop.controleer', body(), { msg: 'Pax8 controleert de bestelling...' }); if (r) setCheck(r); };
  const bestel = async () => {
    const tekst = `Bestellen bij Pax8 voor ${klant.name}:\n\n${regels.map((x) => `${x.quantity}x ${x.name} (${x.option.label})`).join('\n')}\n\nInkoop ${eur(totaal.buy)} per termijn. Dit is een echte bestelling: Pax8 levert en factureert.`;
    if (!await ask(tekst, 'Nu bestellen')) return;
    const r = await act('px.inkoop.bestel', { ...body(), confirm: true }, { msg: 'Bestellen bij Pax8...' });
    if (r) {
      setMand([]); setCheck(null);
      if (r.request) setAanvraagKlaar(true);
      openModal((close) => <><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--ok, #16a34a)" />Besteld bij Pax8</h3>
        <div className="pre">{r.what}{r.orderId ? `\n\nBestelnummer: ${r.orderId}` : ''}{r.request ? (r.contractDone ? '\n\nDe licentieaanvraag staat op besteld en het contract in Autotask is al aangepast. Rond de aanvraag af in Servicedesk > Licenties; daar wordt het contract niet nog eens aangepast.'
          : '\n\nDe licentieaanvraag staat op besteld. Rond hem af in Servicedesk > Licenties: dan wordt het contract in Autotask aangepast.') : ''}</div>
        {r.contract && <div className="hint">{r.contract}</div>}
        {offer ? null : PX_TICKET.t ? <div className="hint">Staat met tijd en notitie op ticket {PX_TICKET.t.number || PX_TICKET.t.id}.</div> : <KoppelRegel wat="De bestelling" />}
        <div className="foot"><button className="btn" onClick={() => { close(true); naar('historie'); }}>Naar bestelhistorie</button>
          {PX_TICKET.t ? <button className="btn p" onClick={() => { close(true); terugNaarTicket(); }}>Terug naar ticket</button> : <button className="btn p" onClick={() => close(true)}>Klaar</button>}</div></>);
    }
  };
  return (
    <>
      <div className="px-stappen">
        {[['Klant', klant ? 'klaar' : 'nu', Building2], ['Producten', klant ? (mand.length ? 'klaar' : 'nu') : '', Package],
          ['Controleren bij Pax8', mand.length ? (check?.ok ? 'klaar' : 'nu') : '', ClipboardCheck], ['Bestellen', check?.ok ? 'nu' : '', ShoppingCart]].map(([l, st, I], i) => (
          <div key={l} className={`px-stap ${st}`}><span className="px-stap-nr">{st === 'klaar' ? <CheckCircle2 size={16} /> : i + 1}</span><span className="px-stap-l"><I size={14} />{l}</span></div>))}
      </div>
      {vooraf?.requestId && aanvraagKlaar && <Msg kind="info">De licentieaanvraag{vooraf.what ? ` (${vooraf.what})` : ''} is besteld. Een volgende bestelling in dit scherm telt niet meer voor die aanvraag.</Msg>}
      {vooraf?.requestId && !aanvraagKlaar && <Msg kind="info">Bestelling voor een licentieaanvraag{vooraf.what ? `: ${vooraf.what}` : ''}. Na het bestellen staat de aanvraag op besteld.</Msg>}
      {!klant ? <KlantKiezen d={d} q={q} setQ={setQ} kies={setKlant} nieuw={nieuw} ververs={() => laad(true)} />
        : <>
          <div className="px-klantbalk">
            <Logo t={klant.name} />
            <div className="px-klantbalk-t"><b>{klant.name}</b>
              <span className="px-klantbalk-chips"><Chip k={klant.status === 'Active' ? 'g' : 'o'}>{klant.status === 'Active' ? 'actief in Pax8' : klant.status}</Chip>
                {klant.autotaskId == null && <Chip title="Nog niet gekoppeld aan een Autotask-bedrijf">geen koppeling</Chip>}{klant.city && <span className="hint" style={{ margin: 0 }}>{klant.city}</span>}</span></div>
            <div className="px-cijfer"><b>{klant.subs || 0}</b><span>abonnementen</span></div>
            <div className="px-cijfer"><b>{klant.qty || 0}</b><span>licenties</span></div>
            <div className="px-klantbalk-act">
              {klant.autotaskId != null && <Btn s icon={Building2} onClick={() => openBedrijf(klant.autotaskId)}>Bedrijf openen</Btn>}
              {!offer && <Btn s onClick={async () => { if (!mand.length || await ask('Winkelmand leegmaken en een andere klant kiezen?', 'Leegmaken')) { setKlant(null); setMand([]); } }}>Andere klant</Btn>}
            </div>
          </div>
          {klant.status !== 'Active' && <Msg kind="warn">Dit Pax8-bedrijf is niet actief ({klant.status}). Pax8 laat pas bestellen als er een contactpersoon voor Admin, Billing en Technical is: vul die aan in Pax8 of maak het bedrijf opnieuw aan via 'Nieuw Pax8-bedrijf'.</Msg>}
          {lopend.length > 0 && <div className="po-lopend"><KeyRound size={16} /><span><b>Heeft {klant.name} de licentie al?</b> Zet er dan een bij op het abonnement dat loopt, in plaats van een nieuw abonnement te bestellen.</span>
            <Btn s v="p" icon={Plus} onClick={() => hoogOp(null)}>Lopende licenties ophogen ({lopend.length})</Btn></div>}
          <div className="px-bestel">
            <Catalogus lopend={lopend} hoogOp={hoogOp} klant={klant} vooraf={vooraf} offer={offer} mand={mand} voegToe={(x) => setMand((m) => [...m, x])} />
            <Card title={`Winkelmand${mand.length ? ` (${mand.length})` : ''}`} icon={ShoppingCart} className="px-mand">
              {!mand.length ? <div className="px-leeg"><ShoppingCart size={30} /><b>Nog leeg</b><span>Kies links een product. Wat {klant.name} al afneemt staat bovenaan.</span></div>
                : <>
                  {regels.map((x, i) => (
                    <div key={i} className="px-mandregel">
                      <div className="px-mandnaam"><b>{x.name}</b><span className="hint" style={{ margin: 0 }}>{x.option.label} · {x.option.billingLabel}{` · ${verbintenis(x.option.commitmentTerm)}`}</span>
                        {Object.values(x.provisioning || {}).filter(Boolean).length > 0 && <span className="hint" style={{ margin: 0 }} title={Object.entries(x.provisioning).filter(([, w]) => w).map(([k, w]) => `${k}: ${w}`).join(' · ')}>Gegevens voor Pax8 ingevuld ({Object.values(x.provisioning).filter(Boolean).length})</span>}</div>
                      <div className="px-aantal">
                        <button className="btn s" onClick={() => setMand(mand.map((y, j) => (j === i ? { ...y, quantity: Math.max(1, y.quantity - 1) } : y)))}><Minus size={13} /></button>
                        <input type="number" min={1} value={x.quantity} onChange={(e) => setMand(mand.map((y, j) => (j === i ? { ...y, quantity: Math.max(1, Number(e.target.value) || 1) } : y)))} />
                        <button className="btn s" onClick={() => setMand(mand.map((y, j) => (j === i ? { ...y, quantity: y.quantity + 1 } : y)))}><Plus size={13} /></button>
                      </div>
                      <div className="px-bedrag">{eur((Number(x.option.buy) || 0) * x.quantity)}<span className="hint" style={{ margin: 0 }}>verkoop {eur((Number(x.option.sell) || 0) * x.quantity)}</span></div>
                      <button className="btn s" title="Weghalen" onClick={() => setMand(mand.filter((_, j) => j !== i))}><Trash2 size={13} /></button>
                    </div>))}
                  <div className="px-totaal"><span>Totaal inkoop per termijn</span><b>{eur(totaal.buy)}</b><span>verkoop {eur(totaal.sell)} · marge {eur(totaal.sell - totaal.buy)}</span></div>
                  {check && (check.ok ? <Msg kind="ok">Pax8 heeft de bestelling gecontroleerd: alles klopt. Je kunt bestellen.</Msg> : <Msg kind="err">Pax8 keurt de bestelling af: {check.error}</Msg>)}
                  <div className="btns" style={{ marginTop: 8 }}>
                    <Btn icon={ClipboardCheck} v={check?.ok ? '' : 'p'} onClick={controleer} disabled={klant.status !== 'Active'}>Controleren bij Pax8</Btn>
                    <Btn icon={ShoppingCart} v="p" onClick={bestel} disabled={!check?.ok}>Bestellen</Btn>
                  </div>
                  {!check?.ok && <div className="hint">Eerst controleren: Pax8 kijkt dan zonder te bestellen of alles klopt (termijn, verbintenis, gegevens).</div>}
                </>}
            </Card>
          </div>
        </>}
    </>);
}

// Pax8-bedrijf handmatig aan een Autotask-bedrijf koppelen (zoeken; voorstel op naam)
async function koppelAutotask(x) {
  return openModal((close) => <KoppelVenster x={x} close={close} />);
}
function KoppelVenster({ x, close }) {
  const [q, setQ] = useState(x.name.replace(/\s+(b\.?v\.?|bv|holding|groep)\.?$/i, ''));
  const [lijst, setLijst] = useState(null);
  useEffect(() => {
    if (q.trim().length < 2) { setLijst([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => setLijst([])), 250);
    return () => clearTimeout(t);
  }, [q]);
  const koppel = async (a) => { if (await act('px.inkoop.bedrijf.koppel', { autotaskCompanyId: a.id, pax8Id: x.id }, { msg: 'Koppelen...' })) { toast(`${x.name} gekoppeld aan ${a.name}.`, 'g'); close(true); } };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Link2 size={18} />{x.name} koppelen aan Autotask</h3>
      <div className="hint" style={{ marginTop: 0 }}>Kies het Autotask-bedrijf dat bij dit Pax8-bedrijf hoort{x.website ? ` (website ${x.website})` : ''}.</div>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek in Autotask..." autoFocus />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
        {lijst === null ? <Loading /> : !lijst.length ? <div className="hint">Niets gevonden. Probeer een deel van de naam.</div>
          : lijst.slice(0, 10).map((a) => <button key={a.id} className="px-optie" onClick={() => koppel(a)}><Building2 size={14} />{a.name}</button>)}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

function KlantKiezen({ d, q, setQ, kies, nieuw, ververs }) {
  const [f, setF] = useState('alle');
  const FILTER = { alle: () => true, met: (x) => x.qty > 0, zonder: (x) => !x.qty, los: (x) => x.autotaskId == null, inact: (x) => x.status !== 'Active' };
  const zicht = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return d.companies.filter((x) => FILTER[f](x) && w.every((y) => `${x.name} ${x.city} ${x.website}`.toLowerCase().includes(y)))
      .sort((a, b) => (f === 'met' ? b.qty - a.qty : 0) || a.name.localeCompare(b.name, 'nl'));
  }, [d, q, f]); // eslint-disable-line react-hooks/exhaustive-deps
  const n = (k) => d.companies.filter(FILTER[k]).length;
  return (
    <Card title="Voor welke klant bestel je?" icon={Building2} right={<div className="btns"><Btn s icon={RefreshCw} onClick={ververs}>Vernieuwen</Btn><Btn s icon={Plus} onClick={nieuw}>Nieuw Pax8-bedrijf</Btn></div>}>
      <div className="px-zoekrij">
        <SearchBox value={q} onChange={setQ} placeholder="Zoek de klant in Pax8 (naam, plaats, website)..." autoFocus />
        <Pills v={f} set={setF} opties={[['alle', 'Alle', n('alle')], ['met', 'Met licenties', n('met')], ['zonder', 'Zonder abonnement', n('zonder')], ['los', 'Niet gekoppeld', n('los')], ['inact', 'Niet actief', n('inact')]].filter(([k, , c]) => k === 'alle' || c)} />
      </div>
      {f === 'los' && <div className="px-uitleg"><Link2 size={16} /><span>Deze Pax8-bedrijven zijn nog niet aan een Autotask-bedrijf gekoppeld. Gekoppeld weet de app de Microsoft-tenant, het contract en de contactpersoon,
        zodat bestellen bijna vanzelf gaat. De app koppelt automatisch op website en naam; wat niet zeker is, koppel je hier met een klik.</span>
        <Btn s v="p" icon={Link2} onClick={async () => { const r = await act('px.inkoop.koppel.auto', {}, { msg: 'Koppelen op website en naam...' }); if (r) { toast(r.count ? `${r.count} bedrijf/bedrijven gekoppeld. ${r.open.length} nog handmatig.` : `Geen nieuwe zekere koppelingen gevonden; ${r.open.length} nog handmatig.`, r.count ? 'g' : 'i'); ververs(); } }}>Automatisch koppelen</Btn></div>}
      <div className="px-klanten">
        {zicht.slice(0, 150).map((x) => (
          <button key={x.id} className={`px-klant${x.status !== 'Active' ? ' inact' : ''}`} onClick={() => kies(x)}>
            <Logo t={x.name} />
            <span className="px-klant-t"><b>{x.name}</b>
              <span className="px-klant-sub">{x.city || x.website || 'Pax8-bedrijf'}</span>
              <span className="px-klant-chips">{x.status !== 'Active' && <Chip k="o">{x.status}</Chip>}{x.autotaskId == null && <span role="button" tabIndex={0} className="px-koppelknop" title="Aan een Autotask-bedrijf koppelen"
                onClick={(e) => { e.stopPropagation(); koppelAutotask(x).then((ok) => ok && ververs()); }}><Link2 size={11} /> koppelen</span>}</span></span>
            <span className={`px-klant-n${x.qty ? '' : ' nul'}`}><b>{x.qty || 0}</b><span>{x.subs ? `${x.subs} abo` : 'geen abo'}</span></span>
          </button>))}
        {!zicht.length && <div className="px-leeg"><Search size={28} /><b>Niets gevonden</b><span>Staat de klant nog niet in Pax8? Gebruik 'Nieuw Pax8-bedrijf'.</span></div>}
      </div>
    </Card>);
}

const TERM_LABEL = { month: ['maand', 'maand-maand'], year: ['jaar-maand'], yearUpfront: ['jaar-jaar'] };

function Catalogus({ lopend = [], hoogOp, klant, vooraf, voegToe, offer = null, mand = [] }) {
  const [q, setQ] = useState('');
  const [lev, setLev] = useState('');
  const [toon, setToon] = useState('alle');   // alle | klant | wij
  const af = toon === 'wij';
  const alleenKlant = toon === 'klant';
  const [d, setD] = useState(null);
  const [sort, setSort] = useState(['', 'asc']);
  const [tik, setTik] = useState(0);   // catalogus wordt nog geladen: over 3 seconden opnieuw vragen
  useEffect(() => {
    let weg = false;
    const t = setTimeout(() => api('px.inkoop.catalogus', { q, vendor: lev, alleenAfgenomen: af, alleenKlant, companyId: klant.id }, { quiet: true }).then((r) => { if (!weg) setD(r); }).catch((e) => !weg && setD({ error: e.message || String(e) })), 250);
    return () => { weg = true; clearTimeout(t); };
  }, [q, lev, af, alleenKlant, klant.id, tik]);
  useEffect(() => { if (d?.loading) { const t = setTimeout(() => setTik((x) => x + 1), 3000); return () => clearTimeout(t); } return undefined; }, [d]);
  useEffect(() => { if (vooraf?.productId) kies({ id: vooraf.productId, name: vooraf.what || '' }, vooraf.qty); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = async (p, qty, term) => {
    const r = await openModal((close) => <ProductVenster p={p} klant={klant} qty={qty} term={term} lopend={lopend.filter((s) => s.productId === p.id)} close={close} />, { wide: true });
    if (r?.ophogen) { hoogOp(r.ophogen); return; }
    if (r) { voegToe(r); toast(`${r.quantity}x ${r.name} in de winkelmand.`, 'g'); }
  };
  const rijen = useMemo(() => {
    const x = [...(d?.products || [])];
    const [k, r] = sort;
    if (k) x.sort((a, b) => { const u = typeof a[k] === 'number' ? a[k] - b[k] : String(a[k] || '').localeCompare(String(b[k] || ''), 'nl'); return r === 'asc' ? u : -u; });
    return x;
  }, [d, sort]);
  const SORT = [['', 'Aanbevolen (klant eerst)'], ['name', 'Naam'], ['vendor', 'Leverancier'], ['ownCustomers', 'Meeste klanten'], ['ownQty', 'Meeste licenties']];
  const nKlant = d?.customerTop?.length || 0;
  return (
    <Card title="Producten" icon={Search}>
      <div className="px-zoekrij">
        <label className="mgi-zoek px-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product, leverancier of SKU..." autoFocus /></label>
        <select value={lev} onChange={(e) => setLev(e.target.value)} className={`px-select${lev ? ' aan' : ''}`}><option value="">Alle leveranciers</option>{(d?.vendors || []).map(([k, n]) => <option key={k} value={k}>{k} ({n})</option>)}</select>
        <select value={sort[0]} onChange={(e) => setSort([e.target.value, ['ownCustomers', 'ownQty'].includes(e.target.value) ? 'desc' : 'asc'])} className="px-select">{SORT.map(([k, l]) => <option key={k} value={k}>Sorteren: {l}</option>)}</select>
        {d && <span className="px-telling">{d.total > rijen.length ? `${rijen.length} van ${d.total}` : rijen.length} producten</span>}
      </div>
      <Pills v={toon} set={setToon} opties={[['alle', 'Alle producten', null, Package], ['klant', `Bij ${klant.name}`, nKlant, Building2], ['wij', 'Wat Justdata afneemt', null, Sparkles]]} />
      {d?.loading && <div className="hint">De volledige Pax8-catalogus wordt op de achtergrond geladen{d.source === 'zoeken' ? '; tot die tijd zoekt de app rechtstreeks in Pax8 (typ minstens 2 tekens)' : ''}.</div>}
      {d?.error && <Msg kind="err">{d.error}</Msg>}
      {offer && (offer.lines || []).length > 0 && (
        <div className="px-top">
          <div className="px-top-kop"><Sparkles size={16} />Licenties in offerte {offer.number}<span>klik om te bestellen (aantal en termijn uit de offerte)</span></div>
          <div className="px-top-lijst">
            {offer.lines.map((x, i) => {
              const al = mand.some((m) => m.productId === x.productId);
              return x.productId ? (
                <button key={i} type="button" className={`px-top-kaart${al ? ' on' : ''}`} onClick={() => kies({ id: x.productId, name: x.productName || x.name }, x.qty, x.term)} title={al ? 'Staat al in de winkelmand' : 'Kiezen'}>
                  <span className="px-top-nr">{al ? <CheckCircle2 size={13} /> : i + 1}</span>
                  <span className="px-top-tekst"><b>{x.name}</b>{x.termLabel && <small>{x.termLabel}</small>}</span>
                  <span className="px-top-aantal">{x.qty}</span>
                </button>)
                : <div key={i} className="px-top-kaart" title="Niet aan een Pax8-product gekoppeld: zoek het product hieronder">
                  <span className="px-top-nr">{i + 1}</span><span className="px-top-tekst"><b>{x.name}</b><small>zoek hieronder in de catalogus</small></span><span className="px-top-aantal">{x.qty}</span></div>;
            })}
          </div>
        </div>)}
      {d?.customerTop?.length > 0 && !q && (
        <div className="px-top">
          <div className="px-top-kop"><Sparkles size={16} />Meest afgenomen door {klant.name}<span>klik om opnieuw te bestellen</span></div>
          <div className="px-top-lijst">
            {d.customerTop.slice(0, 8).map((p, i) => (
              <button key={p.id} type="button" className="px-top-kaart" onClick={() => kies({ id: p.id, name: p.name })} title="Kiezen">
                <span className="px-top-nr">{i + 1}</span>
                <span className="px-top-tekst"><b>{p.name}</b><Termen lijst={p.terms} /></span>
                <span className="px-top-aantal">{p.qty}</span>
              </button>))}
          </div>
        </div>)}
      {!d ? <Loading text="Catalogus..." /> : (
        <div className="px-cat">
          {rijen.map((p) => (
            <div key={p.id} className={`px-prod${p.customerQty ? ' heeft' : ''}`} onClick={() => kies(p)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') kies(p); }}>
              <Logo t={p.vendor || p.name} kleur={levKleur(p.vendor)} />
              <div className="px-prod-t">
                <div className="px-prod-naam"><b>{p.name}</b>{p.commit && <Chip title="Vereist een verbintenis (commitment)">verbintenis</Chip>}</div>
                <div className="px-prod-sub">{[p.vendor, p.sku].filter(Boolean).join(' · ')}{p.ownCustomers ? ` · bij ${p.ownCustomers} klant${p.ownCustomers === 1 ? '' : 'en'} (${p.ownQty} licenties)` : ''}</div>
                {p.desc && <div className="px-prod-desc">{p.desc.slice(0, 140)}</div>}
              </div>
              {p.customerQty > 0 && <div className="px-prod-klant"><b>{p.customerQty}</b><span>bij {klant.name}</span><Termen lijst={p.customerTerms} r /></div>}
              <Btn s icon={Plus} onClick={(e) => { e.stopPropagation(); kies(p); }}>Kiezen</Btn>
            </div>))}
          {!rijen.length && <div className="px-leeg"><Search size={28} /><b>{q.length < 2 && d.source === 'zoeken' ? 'Typ om te zoeken' : 'Niets gevonden'}</b>{toon !== 'alle' && <span>Zoek eventueel in 'Alle producten'.</span>}</div>}
        </div>)}
    </Card>);
}

// Gegevens die Pax8 bij het bestellen vraagt: Nederlandse titel + uitleg, automatisch ingevuld waar de app het weet
// (vorige bestelling van de klant, klantkoppeling, partner-ID van Justdata). Ingevulde velden staan ingeklapt.
const HERKOMST = { vorige: 'van de vorige bestelling', koppeling: 'uit de klantkoppeling', contact: 'primaire contactpersoon in Autotask', partner: 'Justdata-gegeven (voor elke klant gelijk)', vandaag: 'vandaag' };
const hostVan = (u) => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return u; } };

function Pax8Veld({ v, w, zet, auto }) {
  const [meer, setMeer] = useState(false);
  return (
    <div className={`pv-veld${w ? ' ok' : ''}`}>
      <div className="pv-kop">
        {w ? <CheckCircle2 size={17} className="pv-ic ok" /> : <span className="pv-ic open" />}
        <div className="pv-titel"><b>{v.title}</b>{auto && w && <span className="pv-auto"><Sparkles size={12} />{HERKOMST[auto] || 'automatisch'}</span>}</div>
      </div>
      {v.help && <div className="pv-uitleg">{v.info && v.kind === 'gdap' ? 'Pax8 biedt aan een GDAP-relatie aan te vragen. Justdata regelt GDAP zelf in deze app, dus dit is alleen ter informatie.' : v.help}</div>}
      {v.info ? (
        <label className="pv-akkoord"><input type="checkbox" checked={w === v.options[0]} onChange={(e) => zet(e.target.checked ? v.options[0] : '')} />
          <span><b>Gelezen</b><small>{v.optionLabels?.[0]}</small></span></label>
      ) : v.options?.length ? (
        <div className="pv-keuzes">{v.options.map((o, i) => { const l = v.optionLabels?.[i] || o; return <button type="button" key={o} className={w === o ? 'on' : ''} onClick={() => zet(o)}>{/^yes\b/i.test(l) ? <b>Ja</b> : /^no\b/i.test(l) ? <b>Nee</b> : null}{l.replace(/^(yes|no)\b[,:]?\s*/i, '') || l}</button>; })}</div>
      ) : <input className="pv-invoer" type={v.kind === 'mca_datum' || /date/i.test(v.key) ? 'date' : (v.kind === 'mca_mail' || v.kind === 'ct_mail') ? 'email' : 'text'} value={w || ''} onChange={(e) => zet(e.target.value)}
        placeholder={v.kind === 'kvk' ? 'Bijv. 12345678' : v.kind === 'tenant' ? 'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx' : ''} />}
      {(v.pax8Text || v.links?.length > 0) && <button type="button" className="pv-meer" onClick={() => setMeer(!meer)}>{meer ? <ChevronDown size={13} /> : <ChevronRight size={13} />}Toelichting van Pax8</button>}
      {meer && <div className="pv-pax8"><i>{v.pax8Label}</i>{v.pax8Text && <span>{v.pax8Text}</span>}
        {v.links?.map((l) => <button type="button" key={l.url} className="pv-link" onClick={async () => { if (!await act('open.url', { url: l.url }, { quiet: true, nobusy: true })) { navigator.clipboard?.writeText(l.url); toast('De app opent deze site niet zelf; de link is gekopieerd.', 'o'); } }} title={l.url}><Link2 size={12} />{hostVan(l.url)}</button>)}</div>}
    </div>);
}

function Pax8Gegevens({ velden, optioneel = [], prov, setProv, herkomst, klant }) {
  // velden = wat Pax8 echt vraagt (optional false) + wat de app al wist en meestuurt (optional true, ingevuld)
  const gevuld = (v) => String(prov[v.key] ?? '').trim();
  const nodig = velden.filter((v) => !v.optional);
  const auto = velden.filter((v) => v.optional || (herkomst[v.key] && gevuld(v)));
  const rest = nodig.filter((v) => !auto.includes(v));
  const [open, setOpen] = useState(false);
  const [meer, setMeer] = useState(false);
  const zet = (k) => (w) => setProv({ ...prov, [k]: w });
  const leeg = nodig.filter((v) => !gevuld(v)).length;
  const k = klant.replace(/\.$/, '');
  return (
    <div className="pv-blok">
      {nodig.length ? (
        <div className="pv-blokkop"><ClipboardCheck size={18} /><div><b>Gegevens die Pax8 nodig heeft</b>
          <span>{leeg ? `Nog ${leeg} van ${nodig.length} in te vullen voor ${k}.` : `Alles is ingevuld voor ${k}. Controleer het eventueel en zet het in de winkelmand.`}</span></div>
          <span className={`pv-teller${leeg ? '' : ' ok'}`}>{nodig.length - leeg}/{nodig.length}</span></div>
      ) : (
        <div className="pv-blokkop"><CheckCircle2 size={18} /><div><b>Niets in te vullen</b>
          <span>Pax8 heeft geen extra gegevens nodig voor {k}{auto.length ? '; wat de app al weet gaat vanzelf mee' : ''}.</span></div></div>
      )}
      {rest.map((v) => <Pax8Veld key={v.key} v={v} w={prov[v.key]} zet={zet(v.key)} auto={herkomst[v.key]} />)}
      {auto.length > 0 && <>
        <button type="button" className="pv-autokop" onClick={() => setOpen(!open)}>{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
          <Sparkles size={15} /><b>{auto.length} al bekend</b><span>{auto.map((v) => v.title.replace(/ \(.*\)$/, '')).join(' · ')}</span><em>{open ? 'Verbergen' : 'Bekijken of wijzigen'}</em></button>
        {open && auto.map((v) => <Pax8Veld key={v.key} v={v} w={prov[v.key]} zet={zet(v.key)} auto={herkomst[v.key]} />)}
      </>}
      {optioneel.length > 0 && <button type="button" className="pv-meer" onClick={() => setMeer(!meer)}>{meer ? <ChevronDown size={13} /> : <ChevronRight size={13} />}Niet nodig voor deze klant ({optioneel.length} optionele velden)</button>}
      {meer && optioneel.map((v) => <Pax8Veld key={v.key} v={v} w={prov[v.key]} zet={zet(v.key)} auto={herkomst[v.key]} />)}
      {nodig.length > 0 && <div className="pv-voet">De app onthoudt wat je hier invult: bij de volgende bestelling voor {klant} staat het al klaar, het partner-ID van Justdata voor elke klant.</div>}
    </div>);
}

function ProductVenster({ p, klant, qty, term, lopend = [], close }) {
  const [d, setD] = useState(null);
  const [opt, setOpt] = useState('');
  const [n, setN] = useState(Math.max(1, Number(qty) || 1));
  const [prov, setProv] = useState({});
  useEffect(() => {
    api('px.inkoop.product', { productId: p.id, companyId: klant.id, autotaskCompanyId: klant.autotaskId }, { msg: 'Bestelopties ophalen bij Pax8...' }).then((r) => {
      setD(r); setProv(r.defaults || {});
      const meest = [...r.options].sort((a, b) => (b.customerQty || 0) - (a.customerQty || 0))[0];
      const uitOfferte = term ? r.options.find((o) => (TERM_LABEL[term] || []).includes(o.label)) : null;
      const voorkeur = uitOfferte || (meest?.customerQty ? meest : null) || r.options.find((o) => o.label === 'jaar-maand') || r.options[0];
      if (voorkeur) setOpt(voorkeur.key);
    }).catch((e) => setD({ error: e.message || String(e) }));
  }, [p.id, klant.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Bestelopties..." />;
  if (d.error) return <><Msg kind="err">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div></>;
  const o = d.options.find((x) => x.key === opt);
  const bestaat = String(prov[d.provisioning.find((v) => v.kind === 'bestaat')?.key] || prov.msCustExists || '');
  const geldig = d.provisioning.filter((v) => !((v.kind === 'domein' || v.key === 'msDomain') && /^yes/i.test(bestaat)) && !((v.kind === 'tenant' || v.key === 'msTenantId') && /^no/i.test(bestaat)));
  const verplicht = geldig.filter((v) => !v.optional);   // alleen wat Pax8 bij de proefbestelling echt vroeg
  const optioneel = geldig.filter((v) => v.optional && !(d.sources?.[v.key] && String(prov[v.key] ?? '').trim()));
  const zichtbaar = [...verplicht, ...geldig.filter((v) => v.optional && d.sources?.[v.key] && String(prov[v.key] ?? '').trim())];
  const leeg = verplicht.filter((v) => !String(prov[v.key] ?? '').trim());
  const ok = o && n >= 1 && (!d.requiresCommitment || o.commitmentTermId) && !leeg.length;
  return (
    <>
      <div className="px-vkop"><Logo t={d.vendor || d.name} kleur={levKleur(d.vendor)} /><div><h3>{d.name || p.name}</h3>
        <div className="px-vkop-sub">{d.vendor}{d.sku ? ` · ${d.sku}` : ''} · voor <b>{klant.name}</b></div></div></div>
      {d.desc && <div className="hint">{d.desc}</div>}
      <VrijWaarschuwing pax8Id={klant.id} companyId={klant.autotaskId} company={klant.name} product={d.name || p.name} />
      {lopend.length > 0 ? <Msg kind="info"><b>{klant.name} heeft dit al lopen.</b> Meestal wil je dat abonnement ophogen en geen tweede bestellen.
        <div className="btns" style={{ marginTop: 6 }}>{lopend.map((s) => <Btn key={s.id} s v="p" icon={Plus} onClick={() => close({ ophogen: s })}>Ophogen: nu {s.qty} stuks, {s.termLabel}</Btn>)}</div></Msg>
        : d.customerTerms?.length > 0 && <Msg kind="info">{klant.name} neemt dit al af: {d.customerTerms.map(([s, n]) => `${n}x ${s}`).join(', ')}. De termijn die de klant het meest heeft staat voorgekozen.</Msg>}
      <label className="f">Termijn en betaling</label>
      {!d.options.length && <Msg kind="warn">Pax8 geeft geen prijzen voor dit product bij deze klant.</Msg>}
      <div className="px-opties">
        {d.options.map((x) => (
          <label key={x.key} className={`px-optiekaart ${opt === x.key ? 'on' : ''}`}>
            <input type="radio" checked={opt === x.key} onChange={() => setOpt(x.key)} />
            <span><b>{x.label}</b>{x.customerQty > 0 && <span className="px-term aan" title={`${klant.name} heeft dit al`}>al {x.customerQty} bij klant</span>}<span className="hint" style={{ margin: 0 }}>{x.billingLabel}{` · ${verbintenis(x.commitmentTerm)}`}</span>
              {x.rules && <span className="hint" style={{ margin: 0 }}>{x.rules.down === false ? 'minderen niet tijdens de termijn' : 'minderen mag'}{x.rules.earlyCancel === false ? ' · niet tussentijds opzeggen' : ''}{x.rules.autoRenew ? ' · verlengt automatisch' : ''}</span>}</span>
            <span className="px-prijs">{eur(x.buy)}<span className="hint" style={{ margin: 0 }}>verkoop {eur(x.sell)}</span></span>
          </label>))}
      </div>
      {o && d.requiresCommitment && !o.commitmentTermId && <Msg kind="warn">Dit product vraagt een verbintenis, maar Pax8 gaf voor deze termijn geen verbintenis-id. Kies een andere termijn of bestel deze in Pax8 zelf.</Msg>}
      {o?.tiers?.length > 1 && <div className="hint">Staffel: {o.tiers.map((t) => `${t.from}${t.to ? `-${t.to}` : '+'}: ${eur(t.buy)}`).join(' · ')}</div>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'end', marginTop: 8 }}>
        <div><label className="f">Aantal</label><input type="number" min={1} value={n} onChange={(e) => setN(Math.max(1, Number(e.target.value) || 1))} style={{ width: 90 }} /></div>
        {o && <div className="hint" style={{ margin: 0 }}>Inkoop {eur((Number(o.buy) || 0) * n)} · verkoop {eur((Number(o.sell) || 0) * n)} per termijn</div>}
      </div>
      {d.provisioning.length > 0 && <Pax8Gegevens velden={zichtbaar} optioneel={optioneel} prov={prov} setProv={setProv} herkomst={d.sources || {}} klant={klant.name} />}
      {d.dependencies?.length > 0 && <Msg kind="info">Afhankelijk van: {d.dependencies.map((g) => `${g.name}${g.products.length ? ` (${g.products.map((y) => y.name).join(', ')})` : ''}`).join('; ')}. Zorg dat de klant dat al heeft of bestel het mee.</Msg>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close({ productId: d.productId, name: d.name || p.name, quantity: n, option: o, provisioning: Object.fromEntries(geldig.filter((v) => String(prov[v.key] ?? '').trim()).map((v) => [v.key, prov[v.key]])) })}>In winkelmand</button></div>
    </>);
}

// ---------------------------------------------------------------- 2. Klantenoverzicht
function Klantenoverzicht() {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState(null);
  const [wg, setWg] = useState('klanten');
  const laad = (fresh) => api('px.inkoop.klanten', { fresh }, { msg: fresh ? 'Pax8 ophalen...' : undefined, quiet: !fresh }).then(setD).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <Loading text="Licenties van alle klanten ophalen bij Pax8..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const soorten = [...new Set(d.lines.map((x) => x.soort))].sort(soortSort);
  const tot = d.customers.reduce((s, x) => ({ qty: s.qty + x.qty, prev: s.prev + x.prev, cost: s.cost + x.monthCost, price: s.price + x.monthPrice }), { qty: 0, prev: 0, cost: 0, price: 0 });
  const gewijzigd = d.customers.filter((x) => x.diff !== 0).length;
  const perSoort = Object.fromEntries(soorten.map((s) => [s, d.lines.filter((x) => x.soort === s).reduce((a, x) => a + x.qty, 0)]));
  const basis = d.estimated ? 'Er is nog geen bewaarde stand van vorige maand: het verschil is geschat uit de start- en opzegdatums (nieuwe en opgezegde abonnementen; aantalwijzigingen worden pas vanaf volgende maand zichtbaar).'
    : `Verschil t.o.v. ${maandNaam(d.base)}${d.baseAt ? ` (stand van ${datum(d.baseAt.slice(0, 10))} ${d.baseAt.slice(11)})` : ''}. De app legt de stand elke maand vast bij het openen van dit overzicht.`;
  const kolKlant = [
    { k: 'name', l: 'Klant', f: (r) => <span className="px-klantnaam"><b>{r.name}</b>{r.status && r.status !== 'Active' && <Chip k="o">{r.status}</Chip>}{r.pendingCancel > 0 && <Chip k="o" title="Abonnement(en) met een geplande opzegging">{r.pendingCancel} opzegging</Chip>}</span> },
    { k: 'diff', l: 'Verschil', r: true, t: 'Aantal licenties nu min vorige maand', f: (r) => <Delta n={r.diff} title={`Vorige maand ${r.prev}, nu ${r.qty}`} /> },
    { k: 'qty', l: 'Licenties', r: true, som: 'n' },
    { k: 'prev', l: 'Vorige maand', r: true, som: 'n' },
    ...soorten.map((s) => ({ k: `s:${s}`, l: s, r: true, t: SOORT_UITLEG[s] || s, v: (r) => r.perSoort[s] || 0, f: (r) => r.perSoort[s] || '', som: 'n' })),
    { k: 'products', l: 'Producten', r: true },
    { k: 'monthCost', l: 'Inkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthCost) },
    { k: 'monthPrice', l: 'Verkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthPrice) },
    { k: 'marge', l: 'Marge p/m', r: true, som: 'eur', v: (r) => Math.round((r.monthPrice - r.monthCost) * 100) / 100, f: (r) => eur(r.monthPrice - r.monthCost) },
  ];
  const kolRegel = (metKlant) => [
    ...(metKlant ? [{ k: 'company', l: 'Klant' }] : []),
    { k: 'product', l: 'Product', f: (r) => <span><b>{r.product}</b>{r.gone && <Chip k="r">weg sinds vorige maand</Chip>}{(r.status === 'PendingCancel' || r.endingOn) && <Chip k="o">loopt af{r.endingOn || r.cancelDate ? ` ${datum(r.endingOn || r.cancelDate)}` : ''}</Chip>}</span> },
    { k: 'soort', l: 'Soort', t: 'Looptijd-betaling', f: (r) => <Chip k={r.soort === 'maand-maand' ? '' : r.soort.endsWith('-jaar') ? 'g' : 'b'} title={SOORT_UITLEG[r.soort] || ''}>{r.soort}</Chip> },
    { k: 'looptijdLabel', l: 'Looptijd' },
    { k: 'betalingLabel', l: 'Betaling' },
    { k: 'diff', l: 'Verschil', r: true, v: (r) => r.qty - r.prev, f: (r) => <Delta n={r.qty - r.prev} title={`Vorige maand ${r.prev}`} /> },
    { k: 'qty', l: 'Aantal', r: true, som: 'n' },
    { k: 'prev', l: 'Vorige maand', r: true, som: 'n' },
    { k: 'start', l: 'Sinds', f: (r) => datum(r.start) },
    { k: 'commitmentEnd', l: 'Einde termijn', f: (r) => datum(r.commitmentEnd) },
    { k: 'monthCost', l: 'Inkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthCost) },
    { k: 'monthPrice', l: 'Verkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthPrice) },
  ];
  const filterSoort = { k: 'soort', l: 'Soort', opties: soorten.map((s) => [s, s]), fn: (r, w) => r.soort === w };
  const filterLooptijd = { k: 'lt', l: 'Looptijd', opties: [...new Set(d.lines.map((x) => x.looptijdLabel))].map((s) => [s, s]), fn: (r, w) => r.looptijdLabel === w };
  const filterBetaling = { k: 'bt', l: 'Betaling', opties: [...new Set(d.lines.map((x) => x.betalingLabel))].map((s) => [s, s]), fn: (r, w) => r.betalingLabel === w };
  const filterVerschil = (veld) => ({ k: 'vs', l: 'Verschil', opties: [['meer', 'Meer dan vorige maand'], ['minder', 'Minder dan vorige maand'], ['gelijk', 'Gelijk'], ['anders', 'Gewijzigd']],
    fn: (r, w) => { const n = veld(r); return w === 'meer' ? n > 0 : w === 'minder' ? n < 0 : w === 'gelijk' ? n === 0 : n !== 0; } });
  const k = kies && d.customers.find((x) => x.id === kies);
  return (
    <>
      <KpiRij>
        <Kpi icon={Users} n={d.customers.length} l="Klanten" s={gewijzigd ? `${gewijzigd} met een wijziging` : 'geen wijzigingen'} k="b" />
        <Kpi icon={KeyRound} n={<>{tot.qty} <Delta n={tot.qty - tot.prev} /></>} l="Licenties" s={`vorige maand ${tot.prev}`} k="c" />
        {soorten.slice(0, 4).map((s) => <Kpi key={s} n={perSoort[s]} l={s} s={SOORT_UITLEG[s] || ''} k={s === 'maand-maand' ? 'o' : s.endsWith('-jaar') ? 'g' : 'p'} />)}
        <Kpi n={eur(tot.cost)} l="Inkoop per maand" s={`verkoop ${eur(tot.price)}`} k="n" />
      </KpiRij>
      <div className="px-uitleg"><CalendarClock size={16} /><span>{basis}</span><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>
      <Pills v={wg} set={setWg} opties={[['klanten', 'Per klant', d.customers.length, Users], ['tabel', 'Tabel per klant', null, ListIcon], ['regels', 'Alle licenties', d.lines.length, KeyRound]]} />
      {wg === 'klanten' ? <KlantKaarten d={d} soorten={soorten} kies={kies} setKies={setKies} kolRegel={kolRegel} filterSoort={filterSoort} />
        : wg === 'tabel' ? <>
        <DataTabel titel="Pax8-licenties per klant" sub={`stand ${maandNaam(d.month)}`} kolommen={kolKlant} rijen={d.customers} zoek={['name']} sort={['name', 'asc']} max={200}
          filters={[filterVerschil((r) => r.diff), { k: 'st', l: 'Status', opties: [['opz', 'Met opzegging'], ['inact', 'Niet actief in Pax8'], ['leeg', 'Zonder licenties']], fn: (r, w) => (w === 'opz' ? r.pendingCancel > 0 : w === 'inact' ? r.status && r.status !== 'Active' : r.qty === 0) },
            { k: 'heeft', l: 'Heeft', opties: soorten.map((s) => [s, s]), fn: (r, w) => (r.perSoort[w] || 0) > 0 }]}
          onRij={(r) => setKies(r.id === kies ? null : r.id)} leeg="Geen klanten." />
        {k && <Card title={k.name} icon={Building2} className="px-detail" right={<div className="btns"><Delta n={k.diff} /><span className="hint" style={{ margin: 0 }}>{k.prev} → {k.qty}</span>{k.autotaskId != null && <Btn s onClick={() => openBedrijf(k.autotaskId)}>Bedrijf openen</Btn>}
          <Btn s v="p" icon={ShoppingCart} onClick={() => { doorgeven.pax8 = { pax8Id: k.id }; window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })); }}>Bestellen</Btn><Btn s icon={XCircle} onClick={() => setKies(null)}>Sluiten</Btn></div>}>
          <DataTabel titel={`Pax8-licenties ${k.name}`} sub={maandNaam(d.month)} kolommen={kolRegel(false)} rijen={d.lines.filter((x) => x.companyId === k.id)} zoek={['product']} sort={['product', 'asc']} filters={[filterSoort]} max={200} onRij={zegOpRegel} />
        </Card>}
      </> : <DataTabel titel="Alle Pax8-licenties" sub={`stand ${maandNaam(d.month)} · klik op een regel om op te zeggen of te minderen`} kolommen={kolRegel(true)} rijen={d.lines} zoek={['company', 'product']} sort={['company', 'asc']} max={100} onRij={zegOpRegel}
        filters={[{ k: 'kl', l: 'Klant', opties: d.customers.map((x) => [x.id, x.name]), fn: (r, w) => r.companyId === w }, filterSoort, filterLooptijd, filterBetaling, filterVerschil((r) => r.qty - r.prev),
          { k: 'pr', l: 'Product', opties: [...new Set(d.lines.map((x) => x.product))].sort().map((s) => [s, s]), fn: (r, w) => r.product === w }]} />}
    </>);
}

// Klantenoverzicht als kaarten: per klant licenties (nu en vorige maand), mix van termijnen, inkoop/verkoop/marge; openklikken = licenties van de klant
const KL_FILTERS = [['alle', 'Alle'], ['gewijzigd', 'Gewijzigd'], ['meer', 'Meer'], ['minder', 'Minder'], ['opz', 'Opzegging gepland'], ['inact', 'Niet actief'], ['leeg', 'Zonder licenties']];
const KL_FN = { alle: () => true, gewijzigd: (r) => r.diff !== 0, meer: (r) => r.diff > 0, minder: (r) => r.diff < 0, opz: (r) => r.pendingCancel > 0,
  inact: (r) => r.status && r.status !== 'Active', leeg: (r) => r.qty === 0 };
const KL_SORT = { naam: ['Naam', (a, b) => a.name.localeCompare(b.name)], qty: ['Meeste licenties', (a, b) => b.qty - a.qty], diff: ['Grootste wijziging', (a, b) => Math.abs(b.diff) - Math.abs(a.diff)],
  verkoop: ['Hoogste verkoop p/m', (a, b) => b.monthPrice - a.monthPrice], marge: ['Hoogste marge p/m', (a, b) => (b.monthPrice - b.monthCost) - (a.monthPrice - a.monthCost)] };
const zegOpRegel = (x) => { if (!String(x.id).startsWith('weg-') && x.status !== 'PendingCancel' && !x.endingOn) opzeggen([{ id: x.id }], tk()); };
function KlantKaarten({ d, soorten, kies, setKies, kolRegel, filterSoort }) {
  const [q, setQ] = useState('');
  const [f, setF] = useState('alle');
  const [sort, setSort] = useState('naam');
  const [meer, setMeer] = useState(60);
  const zoek = q.trim().toLowerCase();
  const n = (k) => d.customers.filter(KL_FN[k]).length;
  const lijst = d.customers.filter(KL_FN[f]).filter((r) => !zoek || r.name.toLowerCase().includes(zoek)).sort(KL_SORT[sort][1]);
  const maxPrijs = Math.max(1, ...d.customers.map((r) => r.monthPrice || 0));
  return (
    <>
      <div className="cd-balk px-klbalk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant..." /></div>
        <div className="rk-pills" style={{ margin: 0 }}>{KL_FILTERS.filter(([k]) => k === 'alle' || n(k)).map(([k, l]) => <button type="button" key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{l}<span>{n(k)}</span></button>)}</div>
        <label className="px-sort"><ArrowUpDown size={14} /><select value={sort} onChange={(e) => setSort(e.target.value)}>{Object.entries(KL_SORT).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></label>
      </div>
      <div className="cd-lijst">
        {!lijst.length && <div className="rk-leeg"><Users size={34} /><b>Geen klanten in deze selectie</b><span>Kies een ander filter of wis het zoeken.</span></div>}
        {lijst.slice(0, meer).map((r) => {
          const open = kies === r.id;
          const marge = r.monthPrice - r.monthCost;
          const mix = soorten.filter((s) => r.perSoort[s]).map((s) => [s, r.perSoort[s]]);
          return (
            <div key={r.id} className={`cd-kaart px-klkaart ${r.diff > 0 ? 's-plus' : r.diff < 0 ? 's-min' : r.qty ? 's-gelijk' : 's-leeg'}${open ? ' open' : ''}`}>
              <div className="cd-rij" onClick={() => setKies(open ? null : r.id)}>
                <Logo t={r.name} />
                <span className="cd-naam"><b>{r.name}</b>
                  <small>{r.products} product{r.products === 1 ? '' : 'en'}{r.status && r.status !== 'Active' ? ` · ${r.status} in Pax8` : ''}{r.pendingCancel > 0 ? ` · ${r.pendingCancel} opzegging gepland` : ''}</small></span>
                <span className="px-klmix">{mix.length ? <Termen lijst={mix} /> : <span className="hint" style={{ margin: 0 }}>geen licenties</span>}</span>
                <span className="px-klqty"><b>{r.qty}</b><small>licenties</small></span>
                <span className="px-kldelta"><Delta n={r.diff} title={`Vorige maand ${r.prev}, nu ${r.qty}`} /><small>was {r.prev}</small></span>
                <span className="px-klgeld" title={`Inkoop ${eur(r.monthCost)} · verkoop ${eur(r.monthPrice)} · marge ${eur(marge)} per maand`}>
                  <b>{eur(r.monthPrice)}</b><small>p/m · marge <em className={marge < 0 ? 'neg' : ''}>{eur(marge)}</em></small>
                  <i className="px-klbar"><i style={{ width: `${Math.max(2, (r.monthPrice / maxPrijs) * 100)}%` }} /></i></span>
                {open ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
              </div>
              {open && (
                <div className="cd-detail">
                  <div className="btns" style={{ margin: '0 0 10px' }}>
                    <Btn s v="p" icon={ShoppingCart} onClick={() => { doorgeven.pax8 = { pax8Id: r.id }; window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })); }}>Bestellen voor {r.name}</Btn>
                    <Btn s v="d" icon={Trash2} onClick={() => opzeggen(d.lines.filter((x) => x.companyId === r.id && !String(x.id).startsWith('weg-') && x.status !== 'PendingCancel' && !x.endingOn).map((x) => ({ id: x.id })), { kiezen: true, ...tk(), titel: `Opzeggen of minderen bij ${r.name}` })}>Opzeggen / minderen</Btn>
                    {r.autotaskId != null && <Btn s icon={Building2} onClick={() => openBedrijf(r.autotaskId)}>Bedrijf openen</Btn>}
                    <span className="hint" style={{ margin: '0 0 0 auto' }}>Inkoop {eur(r.monthCost)} · verkoop {eur(r.monthPrice)} per maand</span>
                  </div>
                  <DataTabel titel={`Pax8-licenties ${r.name}`} sub={maandNaam(d.month)} kolommen={kolRegel(false)} rijen={d.lines.filter((x) => x.companyId === r.id)} zoek={['product']} sort={['product', 'asc']} filters={[filterSoort]} max={200} onRij={zegOpRegel} />
                </div>)}
            </div>);
        })}
        {lijst.length > meer && <div style={{ textAlign: 'center' }}><Btn onClick={() => setMeer(meer + 100)}>Meer tonen ({lijst.length - meer} over)</Btn></div>}
      </div>
    </>);
}

// ---------------------------------------------------------------- 3. Abonnementen (wijzigen, opzeggen, historie)
function Abonnementen() {
  const [d, setD] = useState(null);
  const [opgezegd, setOpgezegd] = useState(false);
  const [snel, setSnel] = useState('alle');
  const [weergave, setWeergave] = useState('kaarten');
  const laad = (fresh) => api('px.inkoop.abonnementen', { cancelled: opgezegd, fresh }, { quiet: !fresh }).then(setD).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, [opgezegd]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Abonnementen ophalen..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const alle = d.subscriptions;
  const SNEL = { alle: () => true, venster: (x) => x.nceWindow, opzeg: (x) => x.status === 'PendingCancel' || !!x.endingOn, mm: (x) => x.termLabel === 'maand-maand', jaar: (x) => x.termLabel !== 'maand-maand' };
  const subs = alle.filter(SNEL[snel]);
  const open = async (s) => { if (await openModal((close) => <AboVenster s={s} close={close} />, { wide: true })) laad(true); };
  const uniek = (k) => [...new Set(subs.map((x) => x[k]).filter(Boolean))].sort().map((x) => [x, x]);
  const n = (k) => alle.filter(SNEL[k]).length;
  const kosten = alle.filter((x) => x.status !== 'Cancelled').reduce((a, x) => a + (x.monthCost || 0), 0);
  return (
    <>
      <KpiRij>
        <Kpi icon={KeyRound} n={alle.length} l="Abonnementen" s={`${alle.reduce((a, x) => a + x.qty, 0)} licenties`} k="b" on={snel === 'alle'} onClick={() => setSnel('alle')} />
        <Kpi icon={CheckCircle2} n={n('venster')} l="In 7-dagenvenster" s="minderen/opzeggen kan nog" k="g" on={snel === 'venster'} onClick={() => setSnel(snel === 'venster' ? 'alle' : 'venster')} />
        <Kpi icon={XCircle} n={n('opzeg')} l="Loopt af" s="opgezegd, nog actief" k="o" on={snel === 'opzeg'} onClick={() => setSnel(snel === 'opzeg' ? 'alle' : 'opzeg')} />
        <Kpi icon={CalendarClock} n={n('jaar')} l="Met jaarverbintenis" s={`${n('mm')} maand-maand`} k="p" on={snel === 'jaar'} onClick={() => setSnel(snel === 'jaar' ? 'alle' : 'jaar')} />
        <Kpi icon={Euro} n={eur(kosten)} l="Inkoop per maand" s="lopende abonnementen" k="c" />
      </KpiRij>
      <div className="px-uitleg"><KeyRound size={16} /><span>Klik op een abonnement om het aantal te wijzigen, op te zeggen of de historie te zien. Microsoft (NCE): minderen of opzeggen kan alleen in de eerste 7 dagen na bestellen of verlengen; daarna per einde termijn.</span>
        <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>
      <Toekomst ver={d} />
      <div className="px-abobalk">
        <Pills v={weergave} set={setWeergave} opties={[['kaarten', 'Per klant', null, Users], ['tabel', 'Tabel', null, ListIcon]]} />
        <Pills v={opgezegd ? 'ook' : 'lopend'} set={(k) => setOpgezegd(k === 'ook')} opties={[['lopend', 'Lopend'], ['ook', 'Ook opgezegde']]} />
      </div>
      {weergave === 'kaarten' ? <AboKaarten subs={subs} open={open} /> : <DataTabel titel="Pax8-abonnementen" kolommen={[
        { k: 'company', l: 'Klant' }, { k: 'product', l: 'Product', f: (r) => <span><b>{r.product}</b>{r.nceWindow && <Chip k="g" title="Binnen 7 dagen na bestellen/verlengen: minderen en opzeggen kan nog">7-dagenvenster</Chip>}</span> },
        { k: 'termLabel', l: 'Termijn', f: (r) => <span className={`px-term t-${termKleur(r.termLabel)}`} title={SOORT_UITLEG[r.termLabel] || ''}>{r.termLabel}</span> }, { k: 'qty', l: 'Aantal', r: true, som: 'n' },
        { k: 'status', l: 'Status', f: (r) => (r.endingOn ? <Chip k="o">loopt af {datum(r.endingOn)}</Chip> : <Chip k={r.status === 'Active' ? 'g' : r.status === 'Cancelled' ? 'r' : ''}>{STATUS_NL[r.status] || r.status}</Chip>) }, { k: 'start', l: 'Sinds', f: (r) => datum(r.start) },
        { k: 'commitmentEnd', l: 'Einde termijn', f: (r) => datum(r.commitmentEnd) }, { k: 'monthCost', l: 'Inkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthCost) }]}
        rijen={subs} zoek={['company', 'product']} sort={['company', 'asc']} max={150} onRij={open}
        filters={[{ k: 'c', l: 'Klant', opties: uniek('company'), fn: (r, w) => r.company === w }, { k: 't', l: 'Termijn', opties: uniek('termLabel'), fn: (r, w) => r.termLabel === w },
          { k: 's', l: 'Status', opties: uniek('status'), fn: (r, w) => r.status === w }, { k: 'p', l: 'Product', opties: uniek('product'), fn: (r, w) => r.product === w }]} />}
    </>);
}

// Abonnementen per klant als kaarten; klik op een regel = wijzigen, opzeggen, historie
function AboKaarten({ subs, open }) {
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  const [meer, setMeer] = useState(40);
  const zoek = q.trim().toLowerCase();
  const termen = [...new Set(subs.map((x) => x.termLabel).filter(Boolean))].sort(soortSort);
  const gefilterd = subs.filter((x) => (!term || x.termLabel === term) && (!zoek || `${x.company} ${x.product}`.toLowerCase().includes(zoek)));
  const groepen = Object.values(gefilterd.reduce((m, x) => { (m[x.company] = m[x.company] || { naam: x.company, subs: [] }).subs.push(x); return m; }, {}))
    .sort((a, b) => a.naam.localeCompare(b.naam));
  const kort = (t) => String(t || '').replace(/\s*\[New Commerce Experience\]\s*/i, '');
  return (
    <>
      <div className="cd-balk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant of product..." /></div>
        <div className="rk-pills" style={{ margin: 0 }}>
          <button type="button" className={!term ? 'on' : ''} onClick={() => setTerm('')}>Alle termijnen<span>{subs.length}</span></button>
          {termen.map((t) => <button type="button" key={t} className={term === t ? 'on' : ''} onClick={() => setTerm(term === t ? '' : t)}>{t}<span>{subs.filter((x) => x.termLabel === t).length}</span></button>)}
        </div>
        <span className="hint" style={{ margin: '0 0 0 auto' }}>{groepen.length} klant(en) · {gefilterd.length} abonnement(en)</span>
      </div>
      <div className="cd-lijst">
        {!groepen.length && <div className="rk-leeg"><KeyRound size={34} /><b>Geen abonnementen in deze selectie</b><span>Kies een andere tegel of termijn, of wis het zoeken.</span></div>}
        {groepen.slice(0, meer).map((g) => {
          const qty = g.subs.reduce((a, x) => a + (x.qty || 0), 0);
          const kosten = g.subs.reduce((a, x) => a + (x.monthCost || 0), 0);
          const mix = Object.entries(g.subs.reduce((m, x) => { m[x.termLabel] = (m[x.termLabel] || 0) + (x.qty || 0); return m; }, {})).sort((a, b) => soortSort(a[0], b[0]));
          return (
            <div key={g.naam} className="cd-kaart px-abokaart">
              <div className="px-abokop">
                <Logo t={g.naam} />
                <span className="cd-naam"><b>{g.naam}</b><small>{g.subs.length} abonnement{g.subs.length === 1 ? '' : 'en'} · {qty} licentie{qty === 1 ? '' : 's'}</small></span>
                <Termen lijst={mix} r />
                <span className="px-klgeld"><b>{eur(kosten)}</b><small>inkoop p/m</small></span>
              </div>
              <div className="px-aborijen">
                {g.subs.map((x) => (
                  <button type="button" key={x.id} className={`px-abo st-${x.status}`} onClick={() => open(x)} title="Aantal wijzigen, opzeggen of historie">
                    <span className="px-abo-prod"><b>{kort(x.product)}</b>
                      <small>sinds {datum(x.start)}{x.commitmentEnd ? ` · termijn tot ${datum(x.commitmentEnd)}` : ''}</small></span>
                    <span className="px-abo-chips">
                      {x.nceWindow && <Chip k="g" title="Binnen 7 dagen na bestellen/verlengen: minderen en opzeggen kan nog">7-dagenvenster</Chip>}
                      {x.endingOn ? <Chip k="o" title="Opgezegd; tot deze datum actief en betaald">loopt af {datum(x.endingOn)}</Chip> : x.status !== 'Active' && <Chip k={x.status === 'Cancelled' ? 'r' : ''}>{STATUS_NL[x.status] || x.status}</Chip>}
                      <span className={`px-term t-${termKleur(x.termLabel)}`} title={SOORT_UITLEG[x.termLabel] || ''}>{x.termLabel}</span>
                    </span>
                    <span className="px-abo-qty"><b>{x.qty}</b><small>stuks</small></span>
                    <span className="px-abo-eur">{eur(x.monthCost)}<small>p/m</small></span>
                    <ChevronRight size={16} className="px-abo-pijl" />
                  </button>))}
              </div>
            </div>);
        })}
        {groepen.length > meer && <div style={{ textAlign: 'center' }}><Btn onClick={() => setMeer(meer + 60)}>Meer klanten tonen ({groepen.length - meer} over)</Btn></div>}
      </div>
    </>);
}

function AboVenster({ s, close }) {
  const [n, setN] = useState(s.qty);
  const [wanneer, setWanneer] = useState(s.nceWindow ? 'nu' : 'einde');
  const [dat, setDat] = useState('');
  const [hist, setHist] = useState(null);
  useEffect(() => { api('px.inkoop.historie', { id: s.id }, { quiet: true }).then((r) => setHist(r.history)).catch(() => setHist([])); }, [s.id]);
  const wijzig = async () => {
    if (n < s.qty && !s.nceWindow && !await ask(`Minderen van ${s.qty} naar ${n}? Buiten het 7-dagenvenster weigert Pax8 dit bij Microsoft-jaarlicenties meestal.`, 'Toch proberen')) return;
    const r = await act('px.inkoop.wijzig', { id: s.id, quantity: n, ...tk() }, { msg: 'Aantal wijzigen in Pax8...' });
    if (r) { toast(r.what || `${s.product}: nu ${n}.`, /niet aangepast/.test(r.contract || '') ? 'o' : 'g'); close(true); }
  };
  const af = ['Cancelled', 'PendingCancel'].includes(s.status) || !!s.endingOn;
  const zegOp = async () => {
    const w = wanneer === 'datum' ? dat : wanneer;
    if (!await ask(`${s.product} (${s.qty}) bij ${s.company} opzeggen ${w === 'nu' ? 'per direct' : w === 'einde' ? `per einde termijn${s.commitmentEnd ? ` (${datum(s.commitmentEnd)})` : ''}` : `per ${datum(w)}`}?`, 'Opzeggen', true)) return;
    const r = await act('px.inkoop.opzeggen', { id: s.id, when: w, confirm: true, ...tk() }, { msg: 'Opzeggen in Pax8...' });
    if (r) { toast(r.what || 'Opzegging doorgegeven aan Pax8.', r.confirmed === false || /niet aangepast/.test(r.contract || '') ? 'o' : 'g'); close(true); }
  };
  return (
    <>
      <div className="px-vkop"><Logo t={s.company} /><div><h3>{s.product}</h3>
        <div className="px-vkop-sub"><b>{s.company}</b> · <span className={`px-term t-${termKleur(s.termLabel)}`}>{s.termLabel}</span> · {STATUS_NL[s.status] || s.status}{s.commitmentEnd ? ` · termijn tot ${datum(s.commitmentEnd)}` : ''}</div></div>
        <div className="px-cijfer"><b>{s.qty}</b><span>licenties</span></div></div>
      {s.endingOn || s.status === 'PendingCancel' ? <Msg kind="info">Dit abonnement is al opgezegd en loopt af{s.endingOn ? ` op ${datum(s.endingOn)}` : ''}. Wijzigen of nog eens opzeggen kan niet meer.</Msg> : s.nceWindow ? <Msg kind="ok">Binnen 7 dagen na bestellen of verlengen: minderen en opzeggen kan nu nog.</Msg> : null}
      <Card title="Aantal wijzigen" icon={Plus}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <button className="btn s" onClick={() => setN(Math.max(1, n - 1))}><Minus size={13} /></button>
          <input type="number" min={1} value={n} onChange={(e) => setN(Math.max(1, Number(e.target.value) || 1))} style={{ width: 80 }} />
          <button className="btn s" onClick={() => setN(n + 1)}><Plus size={13} /></button>
          <span className="hint" style={{ margin: 0 }}>nu {s.qty}{n !== s.qty ? ` → ${n} (${n > s.qty ? '+' : ''}${n - s.qty})` : ''}</span>
          <Btn s v="p" disabled={n === s.qty || af} title={af && s.endingOn ? `Loopt al af op ${datum(s.endingOn)}` : undefined} onClick={wijzig}>Wijzigen in Pax8</Btn>
        </div>
      </Card>
      <Card title="Opzeggen of minderen" icon={Trash2}>
        <div className="oz-cta"><span>De app kijkt wat kan: per direct (binnen 7 dagen of zonder termijn), per einde termijn, of minderen klaarzetten tot na de verlenging. Met tijdlijn en wat het bespaart.</span>
          <Btn v="p" icon={Trash2} disabled={af} onClick={async () => { if (await opzeggen([{ id: s.id }], tk())) close(true); }}>Begeleid opzeggen of minderen</Btn></div>
        <details><summary className="hint">Zelf kiezen (handmatig)</summary>
        <div className="btns">
          {[['nu', 'Per direct'], ['einde', 'Einde termijn'], ['datum', 'Op datum']].map(([k, l]) => <Kies key={k} on={wanneer === k} onClick={() => setWanneer(k)}>{l}</Kies>)}
          {wanneer === 'datum' && <input type="date" value={dat} onChange={(e) => setDat(e.target.value)} />}
          <Btn s v="d" disabled={af || (wanneer === 'datum' && !dat)} title={af && s.endingOn ? `Loopt al af op ${datum(s.endingOn)}` : undefined} onClick={zegOp}>Opzeggen</Btn>
        </div></details>
      </Card>
      <Card title="Historie" icon={History}>
        {!hist ? <Loading /> : !hist.length ? <div className="hint" style={{ margin: 0 }}>Geen historie.</div>
          : <table className="px-hist"><thead><tr><th>Datum</th><th className="r">Aantal</th><th>Status</th><th>Betaling</th></tr></thead>
            <tbody>{hist.map((h, i) => <tr key={i}><td>{datum(h.date)}</td><td className="r">{h.qty}</td><td>{h.status}</td><td>{h.billingTerm}</td></tr>)}</tbody></table>}
      </Card>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div>
    </>);
}

// ---------------------------------------------------------------- 4. Bestelhistorie
// Wie bestelde: medewerker (e-mailadres), via de app, of automatisch door Pax8 ('systemadmin': geen persoon)
const WIE = {
  app: ['Via de app', 'g', 'Besteld met deze app; de medewerker staat erbij.'],
  persoon: ['Medewerker in de Pax8-portal', 'b', 'Door een medewerker in de Pax8-portal besteld.'],
  systeem: ['Automatisch door Pax8', 'mu', 'Niet door een medewerker: Pax8 maakte deze bestelling zelf ("systemadmin"). Meestal een automatische verlenging of omzetting (bijv. naar New Commerce), een proefversie die overgaat, of een bestelling via een koppeling.'],
};
const MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december'];
const kortProduct = (t) => String(t || '').replace(/\s*\[New Commerce Experience\]\s*/i, '');

function Historie() {
  const [d, setD] = useState(null);
  const [wg, setWg] = useState('orders');
  const [wie, setWie] = useState('');
  const [per, setPer] = useState('365');
  const [klant, setKlant] = useState('');
  const [q, setQ] = useState('');
  const [meer, setMeer] = useState(80);
  const laad = (fresh) => api('px.inkoop.bestellingen', { fresh }, { quiet: !fresh }).then(setD).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <Loading text="Bestellingen ophalen..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const klanten = [...new Set(d.orders.map((x) => x.company).filter(Boolean))].sort();
  const soorten = { bestelling: 'Bestelling', wijziging: 'Aantal gewijzigd', opzegging: 'Opzegging', bedrijf: 'Bedrijf aangemaakt' };
  const dagen = (r) => (r.date ? (Date.now() - new Date(r.date).getTime()) / 864e5 : 99999);
  const soortVan = (r) => r.byKind || (r.viaApp ? 'app' : 'persoon');
  const tel = (k) => d.orders.filter((r) => soortVan(r) === k).length;
  const zk = q.trim().toLowerCase();
  const lijst = d.orders.filter((r) => (!wie || (wie === 'mens' ? soortVan(r) !== 'systeem' : soortVan(r) === wie)) && (!per || dagen(r) <= Number(per))
    && (!klant || r.company === klant) && (!zk || `${r.company} ${r.what} ${r.by} ${r.id}`.toLowerCase().includes(zk)));
  const groepen = [];
  lijst.slice(0, meer).forEach((r) => {
    const m = (r.date || '').slice(0, 7);
    if (!groepen.length || groepen[groepen.length - 1].m !== m) groepen.push({ m, rijen: [] });
    groepen[groepen.length - 1].rijen.push(r);
  });
  const maandNaam2 = (m) => (m ? `${MAANDEN[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}` : 'Zonder datum');
  return (
    <>
      <KpiRij>
        <Kpi icon={ShoppingCart} n={d.orders.length} l="Bestellingen" s={d.orders.length ? `nieuwste ${datum(d.orders[0].date)}` : 'uit Pax8'} k="b" on={wg === 'orders' && !wie} onClick={() => { setWg('orders'); setWie(''); }} />
        <Kpi icon={CalendarClock} n={d.orders.filter((r) => dagen(r) <= 30).length} l="Laatste 30 dagen" s="bestellingen" k="c" on={wg === 'orders' && per === '30'} onClick={() => { setWg('orders'); setPer(per === '30' ? '365' : '30'); }} />
        <Kpi icon={Users} n={tel('persoon') + tel('app')} l="Door medewerkers" s={`${tel('app')} via de app · ${tel('persoon')} in de portal`} k="g" on={wg === 'orders' && wie === 'mens'} onClick={() => { setWg('orders'); setWie(wie === 'mens' ? '' : 'mens'); }} />
        <Kpi icon={RefreshCw} n={tel('systeem')} l="Automatisch door Pax8" s="verlenging, omzetting, koppeling" k="n" on={wg === 'orders' && wie === 'systeem'} onClick={() => { setWg('orders'); setWie(wie === 'systeem' ? '' : 'systeem'); }} />
        <Kpi icon={History} n={d.log.length} l="Logboek app" s="besteld, gewijzigd, opgezegd" k="p" on={wg === 'log'} onClick={() => setWg('log')} />
      </KpiRij>
      <div className="px-abobalk">
        <Pills v={wg} set={setWg} opties={[['orders', 'Bestellingen', d.orders.length, ShoppingCart], ['tabel', 'Tabel (export)', null, ListIcon], ['log', 'Logboek app', d.log.length, History]]} />
        <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
      </div>
      {wg === 'orders' && <>
        <div className="cd-balk">
          <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant, product, besteller of bestelnummer..." /></div>
          <div className="rk-pills" style={{ margin: 0 }}>
            {[['', 'Iedereen'], ['mens', 'Medewerkers'], ['app', 'Via de app'], ['systeem', 'Automatisch (Pax8)']].map(([k, l]) => <button type="button" key={k} className={wie === k ? 'on' : ''} onClick={() => setWie(k)}>{l}</button>)}
          </div>
          <div className="rk-pills" style={{ margin: 0 }}>
            {[['30', '30 dagen'], ['90', '3 maanden'], ['365', 'Jaar'], ['', 'Alles']].map(([k, l]) => <button type="button" key={k} className={per === k ? 'on' : ''} onClick={() => setPer(k)}>{l}</button>)}
          </div>
          <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', maxWidth: 240 }}><option value="">Alle klanten</option>{klanten.map((k) => <option key={k} value={k}>{k}</option>)}</select>
        </div>
        {wie === 'systeem' && <div className="px-uitleg"><RefreshCw size={16} /><span><b>Automatisch door Pax8</b> (in Pax8 heet dat "systemadmin"): {WIE.systeem[2].replace(/^Niet door een medewerker: Pax8 maakte deze bestelling zelf \("systemadmin"\)\. /, '')} Er hoeft niemand iets te doen; controleer alleen of het aantal en de termijn nog kloppen.</span></div>}
        <div className="cd-lijst">
          {!lijst.length && <div className="rk-leeg"><History size={34} /><b>Geen bestellingen in deze selectie</b><span>Kies een andere periode of wie, of wis het zoeken.</span></div>}
          {groepen.map((g) => (
            <div key={g.m} className="ph-maand">
              <div className="ph-maandkop"><CalendarClock size={15} />{maandNaam2(g.m)}<span>{lijst.filter((r) => (r.date || '').slice(0, 7) === g.m).length} bestelling(en)</span></div>
              {g.rijen.map((r) => {
                const sw = soortVan(r);
                return (
                  <div key={r.id} className={`ph-order w-${sw}`}>
                    <span className="ph-datum"><b>{(r.date || '').slice(8, 10)}</b><small>{MAANDEN[Number((r.date || '').slice(5, 7)) - 1]?.slice(0, 3)}</small></span>
                    <Logo t={r.company || '?'} klein />
                    <span className="ph-wat"><b>{r.company || 'Onbekende klant'}</b>
                      <span className="ph-regels">{(r.lines || []).map((y, i) => <span key={i} className="ph-regel"><em>{y.qty}x</em>{kortProduct(y.product)}{y.billingTerm && <small>{y.billingTerm === 'Annual' ? 'jaar' : y.billingTerm === 'Monthly' ? 'maand' : y.billingTerm}</small>}</span>)}</span></span>
                    <span className={`ph-wie w-${sw}`} title={WIE[sw][2]}>
                      {sw === 'systeem' ? <RefreshCw size={14} /> : sw === 'app' ? <Sparkles size={14} /> : <Users size={14} />}
                      <span><b>{sw === 'systeem' ? 'Automatisch door Pax8' : r.by || 'onbekend'}</b><small>{sw === 'systeem' ? 'geen medewerker (systemadmin)' : WIE[sw][0]}{r.at && r.at.length > 10 ? ` · ${r.at.slice(11, 16)}` : ''}</small></span>
                    </span>
                    <button type="button" className="ph-nr" title="Bestelnummer kopiëren" onClick={() => { navigator.clipboard?.writeText(r.id); toast('Bestelnummer gekopieerd.', 'g'); }}>#{String(r.id).slice(0, 8)}</button>
                  </div>);
              })}
            </div>))}
          {lijst.length > meer && <div style={{ textAlign: 'center' }}><Btn onClick={() => setMeer(meer + 150)}>Meer tonen ({lijst.length - meer} over)</Btn></div>}
        </div>
      </>}
      {wg === 'tabel' && <DataTabel titel="Pax8-bestellingen" kolommen={[
        { k: 'date', l: 'Datum', f: (r) => datum(r.date) }, { k: 'company', l: 'Klant' }, { k: 'what', l: 'Wat' },
        { k: 'by', l: 'Besteld door', f: (r) => (soortVan(r) === 'systeem' ? 'Automatisch door Pax8' : r.by) },
        { k: 'byKind', l: 'Soort', v: (r) => WIE[soortVan(r)][0], f: (r) => <Chip k={WIE[soortVan(r)][1]} title={WIE[soortVan(r)][2]}>{WIE[soortVan(r)][0]}</Chip> },
        { k: 'id', l: 'Bestelnummer', f: (r) => <span className="hint">{r.id}</span> }]}
        rijen={d.orders} zoek={['company', 'what', 'by', 'id']} sort={['date', 'desc']} max={100}
        filters={[{ k: 'c', l: 'Klant', opties: klanten.map((x) => [x, x]), fn: (r, w) => r.company === w },
          { k: 'w', l: 'Wie', opties: Object.entries(WIE).map(([k, [l]]) => [k, l]), fn: (r, w) => soortVan(r) === w },
          { k: 'p', l: 'Periode', opties: [['30', 'Laatste 30 dagen'], ['90', 'Laatste 90 dagen'], ['365', 'Laatste jaar']], fn: (r, w) => dagen(r) <= Number(w) }]} />}
      {wg === 'log' && <DataTabel titel="Pax8-logboek app" kolommen={[
          { k: 'at', l: 'Wanneer', f: (r) => `${datum(r.at.slice(0, 10))} ${r.at.slice(11)}` }, { k: 'by', l: 'Wie' }, { k: 'kind', l: 'Soort', f: (r) => soorten[r.kind] || r.kind }, { k: 'text', l: 'Wat' }]}
          rijen={d.log.map((x, i) => ({ ...x, id: i }))} zoek={['text', 'by']} sort={['at', 'desc']} max={100}
          filters={[{ k: 's', l: 'Soort', opties: Object.entries(soorten), fn: (r, w) => r.kind === w }, { k: 'w', l: 'Wie', opties: [...new Set(d.log.map((x) => x.by).filter(Boolean))].map((x) => [x, x]), fn: (r, w) => r.by === w }]} />}
    </>);
}
