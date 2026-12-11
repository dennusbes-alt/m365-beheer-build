// Offerte (v2.104.12): eerste stap in het salestraject. Kans -> Offerte -> Akkoord -> Contractdocumenten (NDA, VWO, SLA) -> Contract -> Project.
// v2.105: 'Definitief maken' (sa.offerte.definitief) maakt van de getekende offerte automatisch het contract in Autotask: Full Service
// (Recurring Service met het pakket als Service Bundle) of Time & Materials (uurtje factuurtje), met dezelfde regels en prijzen.
// Het nieuwe contract komt op Ready to Invoice (Facturatie > Abonnementswijzigingen, Exact).
// De offerte is een document van dezelfde soort als de contractdocumenten (sa.docs.*, document 'offerte'): de gegevens staan in data.offerte,
// PDF/Word maken, bijlage bij de kans, Signify of e-mail en 'akkoord' (getekend) werken hetzelfde.
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, FileSignature, FileText, FolderOpen, Mail, Receipt } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { SignifyVersturen, signifyStatus } from './Signify.jsx';
import { openTicket } from './store.jsx';
import { DocStatus, MailVersturen, contractDocs, klantKiezenOfNieuw } from './ContractDocs.jsx';
import { OfferteRegels, isKlus, klusAbo, klusRegels, naarKlus, offerteTotalen, productVan } from './OfferteRegels.jsx';

const eur = (n) => `€ ${Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const datumNl = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');
export { offerteTotalen };
const totaalTekst = (t) => [t.eenmalig && `${eur(t.eenmalig)} eenmalig`, t.maand && `${eur(t.maand)} p/m`, t.jaar && `${eur(t.jaar)} per jaar`].filter(Boolean).join(' · ') || 'nog geen bedragen';

// Stand van de offerte uit sa.docs.lees: geen / concept / gemaakt / verstuurd / akkoord
export function offerteStand(s) {
  if (!s || s.error) return { k: '', l: '' };
  if (s.signed?.offerte) return { k: 'akkoord', l: `Akkoord ${s.signed.offerte.at || ''}`.trim(), c: 'g' };
  const ds = s.docState?.offerte;   // v2.104.13: stand uit de historie (Signify werkt zichzelf bij)
  if (ds && ds.state === 'wacht') return { k: 'verstuurd', l: ds.label, c: 'b' };
  if (ds && ['geweigerd', 'ingetrokken', 'verlopen'].includes(ds.state)) return { k: 'verstuurd', l: ds.label, c: ds.color || 'o' };
  const h = (s.history || []).find((x) => (x.docs || []).includes('offerte'));
  if (h && (h.kind === 'signify' || h.kind === 'mail')) return { k: 'verstuurd', l: h.kind === 'signify' ? 'Verstuurd via Signify' : 'Per e-mail verstuurd', c: 'b' };
  if (h && !h.concept) return { k: 'gemaakt', l: `Gemaakt ${datumNl(h.at)}`, c: 'b' };
  if ((s.data?.offerte?.regels || []).some((r) => String(r.naam || '').trim()) && s.saved) return { k: 'concept', l: 'In bewerking', c: 'o' };
  return { k: 'geen', l: 'Nog geen offerte', c: '' };
}

export function offerteMaken({ companyId, company, opportunityId, soort }) {
  return openModal((close) => <OfferteVenster companyId={companyId} company={company} opportunityId={opportunityId} soort={soort} close={close} />, { xl: true });
}

export async function offerteKiezen() {
  const k = await klantKiezenOfNieuw('Offerte: klant kiezen', 'Voor welke klant maak je de offerte? Nieuwe klant (prospect)? Klik op Nieuwe klant: die wordt eerst in Autotask aangemaakt.');
  if (k) offerteMaken({ companyId: k.id, company: k.name });
}

// ---------------------------------------------------------------- stappen van het salestraject (kanspagina)
const SALES_STAPPEN = [
  { k: 'kans', l: 'Kans' }, { k: 'offerte', l: 'Offerte' }, { k: 'akkoord', l: 'Akkoord klant' },
  { k: 'docs', l: 'NDA · VWO · SLA' }, { k: 'contract', l: 'Contract' }, { k: 'project', l: 'Project' },
];
export function SalesStappen({ o, s }) {
  const st = offerteStand(s);
  const ondertekend = ['nda', 'vwo', 'sla'].filter((d) => s?.signed?.[d]).length;
  const klaar = {
    kans: true,
    offerte: ['gemaakt', 'verstuurd', 'akkoord'].includes(st.k),
    akkoord: st.k === 'akkoord' || !!o.final,
    docs: ondertekend === 3,
    contract: !!s?.data?.offerte?.contract || (!!o.final && !!o.project),
    project: !!o.project,
  };
  const klus = isKlus(s?.data?.offerte);
  const stappen = klus ? SALES_STAPPEN.filter((x) => x.k !== 'docs').map((x) => (x.k === 'contract' ? { ...x, l: 'Opdracht in Autotask' } : x)) : SALES_STAPPEN;
  const huidig = stappen.find((x) => !klaar[x.k])?.k;
  const uitleg = {
    offerte: 'Maak de offerte (pakket, licenties, bedragen) en stuur hem naar de klant.',
    akkoord: 'Wacht op akkoord: laat tekenen via Signify of vink af als de klant per e-mail akkoord gaf.',
    docs: `Maak de contractdocumenten (NDA, verwerkersovereenkomst, SLA) en laat ze tekenen${ondertekend ? ` (${ondertekend} van 3 getekend)` : ''}.`,
    contract: klus ? "Klik bij de offerte op 'Definitief maken': de app bestelt de hardware en maakt het werkticket met de vaste prijs (geen contract of looptijd)."
      : "Klik bij de offerte op 'Definitief maken': de app maakt het contract in Autotask (Full Service of Time & Materials) en zet het op Ready to Invoice voor Exact.",
    project: 'Maak het project voor de uitvoering.',
  }[huidig];
  return (
    <div className="mg-kaart" style={{ marginBottom: 12, padding: '10px 14px' }}>
      <div className="sa-stappen">
        {stappen.map((x, i) => (
          <div key={x.k} className={'sa-stap' + (klaar[x.k] ? ' klaar' : huidig === x.k ? ' nu' : '')}>
            <span className="nr">{klaar[x.k] ? <CheckCircle2 size={14} /> : i + 1}</span>{x.l}
          </div>))}
      </div>
      {uitleg && <div className="hint" style={{ margin: '6px 0 0' }}><b>Volgende stap:</b> {uitleg}</div>}
    </div>);
}

// ---------------------------------------------------------------- kaart op de kanspagina
export function OfferteKaart({ o, s, herlaad }) {
  if (!o.companyId) return null;
  const st = offerteStand(s);
  const off = s?.data?.offerte || {};
  const klus = isKlus(off);
  const t = offerteTotalen(klus ? klusRegels(off.regels) : off.regels);
  const open = async () => { await offerteMaken({ companyId: o.companyId, company: o.company, opportunityId: o.id }); herlaad(); };
  const akkoord = async (aan) => {
    if (!aan && !await ask('Akkoord op de offerte weer weghalen?', 'Weghalen')) return;
    if (await act('sa.docs.getekend', { companyId: o.companyId, opportunityId: o.id || null, doc: 'offerte', signed: aan }, { nobusy: true })) { toast(aan ? 'Offerte staat op akkoord.' : 'Akkoord weggehaald.', 'g'); herlaad(); }
  };
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Receipt size={16} color="var(--navy)" /><b style={{ color: 'var(--navy)' }}>Offerte</b>
        {st.l && <Chip k={st.c}>{st.l}</Chip>}
        <Btn s v="p" style={{ marginLeft: 'auto' }} onClick={open}>{['geen', ''].includes(st.k) ? 'Offerte maken' : 'Offerte openen'}</Btn>
      </div>
      {!s ? <div className="hint">Laden...</div> : s.error ? null : (
        <>
          <div className="hint" style={{ marginTop: 6 }}>
            {st.k === 'geen' ? `Eerste stap na het gesprek: pakket, licenties en bedragen voor ${o.company}, als PDF om te laten tekenen.`
              : `${off.nummer || ''} ${off.titel || ''} · ${(off.regels || []).filter((r) => String(r.naam || '').trim()).length} regel(s) · ${totaalTekst(t)}`}
          </div>
          {off.contract && <div className="card" style={{ padding: '6px 10px', marginTop: 6, borderColor: 'var(--gr)' }}>
            <b style={{ color: 'var(--gr)' }}><CheckCircle2 size={14} /> Definitief</b> <span className="hint" style={{ margin: 0 }}>{off.contract.at} door {off.contract.by}</span>
            {off.contract.kind === 'klus'
              ? <div>Eenmalige opdracht: {(off.contract.contracts || []).length ? <>vaste prijs <b>{off.contract.contracts.map((x) => x.name).join(', ')}</b></> : 'geen werk met een bedrag'}
                {off.contract.project ? <> · uitgevoerd via project <b>{`${off.contract.project.number || ''} ${off.contract.project.name || ''}`.trim()}</b></>
                  : off.contract.workTicket && <> · uitgevoerd via ticket <a href="#" onClick={(e) => { e.preventDefault(); openTicket(off.contract.workTicket.id); }}>{off.contract.workTicket.ticketNumber || off.contract.workTicket.title}</a>{off.contract.workTicket.assignee ? ` (${off.contract.workTicket.assignee})` : ''}</>}
                {off.contract.deliveryTicket && String(off.contract.deliveryTicket.id) !== String(off.contract.workTicket?.id) && <> · hardware op ticket <a href="#" onClick={(e) => { e.preventDefault(); openTicket(off.contract.deliveryTicket.id); }}>{off.contract.deliveryTicket.ticketNumber || off.contract.deliveryTicket.title}</a></>}</div>
              : <div>Contract in Autotask: <b>{(off.contract.contracts || []).map((x) => x.name).join(', ')}</b> · op Ready to Invoice voor Exact</div>}
            {(off.contract.errors || []).length > 0 && <Msg kind="warn">Controleer in Autotask: {off.contract.errors.join('; ')}</Msg>}
            {!off.contract.project && !o.project && <div className="hint" style={{ margin: '4px 0 0' }}>Ging dit verkeerd (bijv. contract terwijl het een eenmalige opdracht is)? <button type="button" className="linkknop" onClick={async () => { if (await definitiefTerug({ o, off })) herlaad(); }}>Definitief terugdraaien</button></div>}
            {(off.regels || []).some((r) => String(r.key || '').startsWith('lic.') || String(r.code || '').toUpperCase().startsWith('M')) && <div className="btns" style={{ marginTop: 6 }}>
              <Btn s v="p" icon={Receipt} onClick={async () => { const { offerteBestellen } = await import('./Pax8Inkoop.jsx'); offerteBestellen({ companyId: o.companyId, opportunityId: o.id, company: o.company }); }}
                title="De offerte is goedgekeurd: bestel de licenties uit de offerte in Pax8 voor deze klant">Licenties bestellen in Pax8</Btn></div>}</div>}
          {['gemaakt', 'verstuurd', 'akkoord'].includes(st.k) && !off.contract && <div className="btns" style={{ marginTop: 6 }}>
            <Btn s v="p" icon={FileSignature} onClick={async () => { if (await offerteDefinitief({ o, s })) herlaad(); }}
              title={klus ? 'De klant gaat akkoord: hardware bestellen en het werk inplannen (geen contract)' : 'De klant gaat akkoord: maak het contract in Autotask volgens deze offerte'}>{klus ? 'Definitief maken: opdracht in Autotask' : 'Definitief maken: contract in Autotask'}</Btn>
            {st.k !== 'akkoord' && <Btn s icon={CheckCircle2} onClick={() => akkoord(true)} title="Alleen vastleggen dat de klant akkoord ging (nog geen contract)">Alleen akkoord vastleggen</Btn>}</div>}
          {!['geen', 'concept', ''].includes(st.k) && <div style={{ marginTop: 6 }}>
            <DocStatus companyId={o.companyId} company={o.company} opportunityId={o.id} staat={s.docState || {}} docs={['offerte']} namen={{ offerte: 'Offerte' }} herlaad={herlaad} compact />
          </div>}
          {st.k === 'akkoord' && !klus && <div className="btns" style={{ marginTop: 6 }}>
            <Btn s v="p" icon={FileText} onClick={async () => { await contractDocs({ companyId: o.companyId, company: o.company, opportunityId: o.id }); herlaad(); }}>Volgende stap: contractdocumenten</Btn>
            <Btn s onClick={() => akkoord(false)}>Akkoord weghalen</Btn></div>}
        </>)}
    </>);
}

// v2.123: definitief terugdraaien (alles moet te corrigeren zijn): offerte weer niet definitief, contracten eventueel op inactief
export function definitiefTerug({ o, off }) {
  return openModal((close) => <DefinitiefTerug o={o} off={off} close={close} />);
}

function DefinitiefTerug({ o, off, close }) {
  const k = off.contract || {};
  const [inactief, setInactief] = useState((k.contracts || []).length > 0);
  const [uit, setUit] = useState(null);
  const doe = async () => {
    const r = await act('sa.offerte.definitief.terug', { companyId: o.companyId, opportunityId: o.id || null, inactive: inactief }, { msg: 'Terugdraaien...' });
    if (r) { setUit(r); toast('Definitief teruggedraaid.', r.errors?.length ? 'o' : 'g'); }
  };
  if (uit) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Teruggedraaid: {off.nummer || 'offerte'}</h3>
        <div className="hint" style={{ marginTop: 0 }}>De offerte is weer niet definitief. Pas hem zo nodig aan (soort, regels, looptijd), maak hem opnieuw en maak hem daarna opnieuw definitief.</div>
        {uit.inactive.length > 0 && <Msg kind="info">Op inactief gezet in Autotask: {uit.inactive.join(', ')}.</Msg>}
        {uit.errors.length > 0 && <Msg kind="warn">Niet gelukt (doe dit in Autotask): {uit.errors.join('; ')}</Msg>}
        {(uit.tickets || []).length > 0 && <Msg kind="warn">Kijk zelf deze tickets na (afronden of laten staan): {uit.tickets.map((t) => <a key={t.id} href="#" style={{ marginRight: 8 }} onClick={(e) => { e.preventDefault(); openTicket(t.id); }}>{t.ticketNumber || t.title}</a>)}</Msg>}
        <div className="hint">Hardware die toen op de bestellijst kwam blijft daar staan: haal hem zo nodig weg in Voorraad.</div>
        <div className="foot"><button className="btn p" onClick={() => close(true)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3>Definitief terugdraaien: {off.nummer || 'offerte'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Gemaakt op {k.at} door {k.by}{(k.contracts || []).length ? `: ${k.contracts.map((x) => x.name).join(', ')}` : ''}. Na terugdraaien kun je de offerte corrigeren en opnieuw definitief maken.</div>
      {(k.contracts || []).length > 0 && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={inactief} onChange={(e) => setInactief(e.target.checked)} />
        De contracten die toen gemaakt zijn op inactief zetten in Autotask (Autotask kan contracten niet verwijderen)</label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p d" onClick={doe}>Terugdraaien</button></div>
    </>);
}

// ---------------------------------------------------------------- definitief maken: contract in Autotask
export function offerteDefinitief({ o, s }) {
  return openModal((close) => <DefinitiefOfferte o={o} s={s} close={close} />);
}

function DefinitiefOfferte({ o, s, close }) {
  const off = s?.data?.offerte || {};
  if (isKlus(off)) return <DefinitiefKlus o={o} s={s} close={close} />;
  return <DefinitiefContract o={o} s={s} close={close} />;
}

// v2.122.11: eenmalige opdracht: geen contract met looptijd of verlenging. Werk = vaste prijs via een ticket OF een project (v2.123.14, altijd met wie het uitvoert);
// hardware gaat mee naar dat ticket of project (alleen hardware = leverticket).
// v2.123.8: hardware van de offerte die al op voorraad ligt, gaat direct op het leverticket (niets bestellen)
function useHardwareVoorraad(hw) {
  const [stock, setStock] = useState(null);   // {productId: aantal}
  const [uitV, setUitV] = useState([]);   // codes van regels die uit de voorraad komen
  useEffect(() => {
    if (!hw.some((r) => r.productId)) { setStock({}); return; }
    api('vr.overzicht', {}, { quiet: true }).then((d) => {
      const m = {}; (d.products || []).forEach((p) => { m[p.id] = Number(p.stock) || 0; });
      setStock(m);
      setUitV(hw.filter((r) => r.productId && (m[r.productId] || 0) >= (Number(r.aantal) || 1)).map((r) => String(r.code)));
    }).catch(() => setStock({}));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const blok = hw.length > 0 && (
    <div style={{ margin: '8px 0' }}>
      <b style={{ fontSize: 13 }}>Hardware: uit voorraad of bestellen?</b>
      {stock === null ? <Loading text="Voorraad bekijken..." /> : hw.map((r) => {
        const n = r.productId ? stock[r.productId] || 0 : null;
        const genoeg = n !== null && n >= (Number(r.aantal) || 1);
        const aan = uitV.includes(String(r.code));
        return (
          <label key={r.code} className="chk" style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 4, opacity: genoeg ? 1 : 0.75 }}>
            <input type="checkbox" checked={aan} disabled={!genoeg} onChange={(e) => setUitV(e.target.checked ? [...uitV, String(r.code)] : uitV.filter((x) => x !== String(r.code)))} />
            <span>{r.aantal}x {r.naam} · {n === null ? 'niet gekoppeld aan een voorraadproduct: wordt besteld (ligt het er al? Daarna in Voorraad op "Uit voorraad")'
              : genoeg ? (aan ? `uit de voorraad (${n} op voorraad), direct geleverd` : `bestellen (${n} op voorraad)`) : `bestellen (${n} op voorraad, te weinig)`}</span>
          </label>);
      })}
    </div>);
  return { blok, uitV, klaar: stock !== null };
}

function useUitvoering(o, nodig, { werk = false, hw = false, vast = false } = {}) {
  const [via, setVia] = useState('');
  const [wie, setWie] = useState('');
  const [tpl, setTpl] = useState('');
  const [eind, setEind] = useState('');
  const [keuzes, setKeuzes] = useState(null);
  useEffect(() => { if (nodig) api('pr.templates', { opportunityId: o.id || null }, { quiet: true }).then(setKeuzes).catch(() => setKeuzes({ templates: [], people: [] })); }, [nodig]); // eslint-disable-line react-hooks/exhaustive-deps
  const wat = werk && hw ? 'het werk en de hardware' : hw ? 'de hardware (levering en installatie)' : 'het werk';
  const blok = nodig && (
    <div style={{ margin: '8px 0' }}>
      <b style={{ fontSize: 13 }}>Hoe wordt {wat} uitgevoerd?</b>
      <div className="sm-pakketten" style={{ margin: '6px 0' }}>
        <button type="button" className={`sm-pakket${via === 'ticket' ? ' on' : ''}`} onClick={() => { setVia('ticket'); setWie(''); }}>
          <b>Via een ticket</b><span>Klein werk. Eén ticket{vast ? ' op de vaste prijs' : ''}{hw ? ', de hardware komt erop' : ''}, op naam van wie het uitvoert. Geen project.</span></button>
        <button type="button" className={`sm-pakket${via === 'project' ? ' on' : ''}`} disabled={!o.id} onClick={() => { setVia('project'); setWie(''); }}>
          <b>Via een project</b><span>{o.id ? `Groter werk met fasen en taken. Eén project${vast ? ' op de vaste prijs' : ''}${hw ? ', de hardware komt erbij' : ''}. Geen ticket.` : 'Kan alleen bij een saleskans'}</span></button>
      </div>
      {via && (!keuzes ? <Loading text="Medewerkers ophalen..." /> : <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div style={{ minWidth: 240 }}><label className="f">{via === 'ticket' ? 'Wie voert het uit?' : 'Projectleider (voert het uit)'}</label>
          <select value={wie} onChange={(e) => setWie(e.target.value)}><option value="">{via === 'ticket' ? 'Kies wie het uitvoert...' : 'Kies de projectleider...'}</option>
            {(keuzes.people || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
        {via === 'project' && <div style={{ minWidth: 220 }}><label className="f">Template</label>
          <select value={tpl} onChange={(e) => setTpl(e.target.value)}><option value="">Geen template (leeg project)</option>
            {(keuzes.templates || []).map((x) => <option key={x.id} value={x.id}>{x.name}{x.std ? ' (wordt aangemaakt)' : ''}</option>)}</select></div>}
        {via === 'project' && <div><label className="f">Einddatum (optioneel)</label><input type="date" value={eind} onChange={(e) => setEind(e.target.value)} style={{ width: 160 }} /></div>}
      </div>)}
      {via && !wie && keuzes && <div className="hint">{via === 'ticket' ? 'Een ticket zonder behandelaar ziet niemand: kies wie het uitvoert.' : 'Een project zonder projectleider is voor niemand vindbaar: kies wie het uitvoert.'}</div>}
    </div>);
  const body = nodig ? { via, assignee: via === 'ticket' ? wie : null, leadId: via === 'project' ? wie : null, templateId: via === 'project' ? tpl || null : null,
    end: via === 'project' ? eind || null : null } : {};
  return { blok, body, via: nodig ? via : '', klaar: !nodig || (!!via && !!wie) };
}

function DefinitiefKlus({ o, s, close }) {
  const off = s?.data?.offerte || {};
  const regels = (off.regels || []).filter((r) => String(r.naam || '').trim());
  const bedrag = (r) => (Number(r.prijs) || 0) * (Number(r.aantal) || 0);
  const abos = regels.filter(klusAbo);   // v2.139: per maand / per jaar: op het standaardcontract, niet op de vaste prijs of de bestellijst
  const hw = regels.filter((r) => !klusAbo(r) && String(r.code || '').toUpperCase().startsWith('P'));
  const werk = regels.filter((r) => !klusAbo(r) && !String(r.code || '').toUpperCase().startsWith('P'));
  const [start, setStart] = useState(String(off.uitvoerdatum || new Date().toISOString()).slice(0, 10));
  const [won, setWon] = useState(!!o.id && !o.final);
  const [uit, setUit] = useState(null);
  const hv = useHardwareVoorraad(hw);
  // v2.123.14/15: werk en hardware lopen via een ticket OF via een project, altijd met iemand die het uitvoert; geen losse hardwaretickets
  const werkBedrag = werk.reduce((a, r) => a + bedrag(r), 0);
  const uv = useUitvoering(o, werkBedrag > 0 || hw.length > 0, { werk: werkBedrag > 0, hw: hw.length > 0, vast: werkBedrag > 0 });
  const kanMaken = hv.klaar && uv.klaar;
  const via = uv.via;
  const maak = async () => {
    const r = await act('sa.offerte.definitief', { companyId: o.companyId, opportunityId: o.id || null, kind: 'klus', start, won, fromStock: hv.uitV,
      ...uv.body }, { msg: via === 'project' ? 'Opdracht en project maken in Autotask...' : 'Opdracht verwerken in Autotask...' });
    if (r) { setUit(r); toast('Opdracht verwerkt in Autotask.', r.errors?.length ? 'o' : 'g'); }
  };
  if (uit) {
    const c = uit.contract || {};
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Opdracht definitief: {o.company}</h3>
        <div className="list">
          {(c.contracts || []).map((x) => <div key={x.id} className="li"><FileText size={15} /><span className="m"><b>{x.name}</b><div className="hint" style={{ margin: 0 }}>Vaste prijs (eenmalig), geen looptijd en niet het standaardcontract</div></span></div>)}
          {c.project && <div className="li"><FileText size={15} /><span className="m"><b>Project {c.project.number} {c.project.name}</b><div className="hint" style={{ margin: 0 }}>Het werk{hw.length ? ' en de hardware' : ''} lopen via dit project, op naam van de projectleider (die kreeg een e-mail). Er is geen ticket gemaakt{(c.contracts || []).length ? '; uren in het project vallen onder de vaste prijs' : ''}.</div></span></div>}
          {c.workTicket && <div className="li" onClick={() => openTicket(c.workTicket.id)}><FileText size={15} /><span className="m"><b>{c.workTicket.ticketNumber} {c.workTicket.title}</b><div className="hint" style={{ margin: 0 }}>Ticket{c.workTicket.assignee ? ` op naam van ${c.workTicket.assignee}` : ''}{(c.contracts || []).length ? '; uren hierop vallen onder de vaste prijs' : ''}{hw.length ? '. De hardware komt op dit ticket.' : ''}</div></span></div>}
          {c.deliveryTicket && c.deliveryTicket.id !== c.workTicket?.id && <div className="li" onClick={() => openTicket(c.deliveryTicket.id)}><FileText size={15} /><span className="m"><b>{c.deliveryTicket.ticketNumber} {c.deliveryTicket.title}</b><div className="hint" style={{ margin: 0 }}>Leverticket: hardware komt hierop bij binnenkomst</div></span></div>}
        </div>
        {(c.abos || []).length > 0 && <Msg kind="ok">Op het contract en bij Facturatie &gt; Abonnementswijzigingen (voor Exact): {c.abos.map((x) => `${x.qty}x ${x.name}, ${eur(x.price)} per ${x.period === 'jaar' ? 'jaar' : 'maand'}, op ${x.where}`).join('; ')}.</Msg>}
        {uit.fromStock?.length > 0 && <Msg kind="ok">Uit de voorraad op het ticket: {uit.fromStock.map((x) => `${x.qty}x ${x.name}`).join(', ')}.</Msg>}
        {uit.ordered > 0 && <Msg kind="info">{uit.ordered} hardwareproduct(en) staan op de bestellijst in Voorraad, gekoppeld aan deze offerte.</Msg>}
        {(uit.errors || []).length > 0 && <Msg kind="warn">Controleer in Autotask: {uit.errors.join('; ')}</Msg>}
        <div className="foot"><button className="btn p" onClick={() => close(uit)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3>Opdracht definitief maken: {o.company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Dit is een <b>eenmalige opdracht</b> ({off.nummer || 'offerte'}): {abos.length ? <>er komt geen nieuw contract met een looptijd of verlenging. De abonnementen komen op het <b>standaardcontract</b> van de klant.</> : 'er komt geen contract met een looptijd of verlenging, en het standaardcontract van de klant blijft zoals het is.'}</div>
      <div className="list" style={{ margin: '8px 0' }}>
        <div className="li"><Receipt size={15} /><span className="m"><b>Werk en eenmalige kosten: {eur(werk.reduce((a, r) => a + bedrag(r), 0))}</b>
          <div className="hint" style={{ margin: 0 }}>{werk.length ? `Vaste prijs-opdracht in Autotask (${werk.map((r) => r.naam).join(', ')})` : 'Geen werk in de offerte'}</div></span></div>
        <div className="li"><Receipt size={15} /><span className="m"><b>Hardware: {eur(hw.reduce((a, r) => a + bedrag(r), 0))}</b>
          <div className="hint" style={{ margin: 0 }}>{!hw.length ? 'Geen hardware in de offerte'
            : `Op de bestellijst; bij binnenkomst ${via === 'project' ? 'op het project' : via === 'ticket' ? 'op het ticket' : 'op het ticket of project dat je hieronder kiest'} (${hw.map((r) => `${r.aantal}x ${r.naam}`).join(', ')})`}</div></span></div>
        {abos.length > 0 && <div className="li"><Receipt size={15} /><span className="m"><b>Abonnementen: {[['maand', 'per maand'], ['jaar', 'per jaar']].map(([k, l]) => [abos.filter((r) => r.periode === k).reduce((a, r) => a + bedrag(r), 0), l]).filter(([n]) => n > 0).map(([n, l]) => `${eur(n)} ${l}`).join(' + ') || eur(0)}</b>
          <div className="hint" style={{ margin: 0 }}>Vanaf vandaag op het standaardcontract van de klant en bij de abonnementswijzigingen voor Exact ({abos.map((r) => `${r.aantal}x ${r.naam}`).join(', ')})</div></span></div>}
      </div>
      {uv.blok}
      {hv.blok}
      <div><label className="f">Gewenste uitvoering</label><input type="date" value={start} onChange={(e) => setStart(e.target.value)} style={{ width: 160 }} /></div>
      {o.id && !o.final && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={won} onChange={(e) => setWon(e.target.checked)} />Kans op gewonnen (definitief) zetten</label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!kanMaken} onClick={maak}>{via === 'project' ? 'Opdracht en project maken in Autotask' : 'Opdracht verwerken in Autotask'}</button></div>
    </>);
}

function DefinitiefContract({ o, s, close }) {
  const off = s?.data?.offerte || {};
  const regels = (off.regels || []).filter((r) => String(r.naam || '').trim());
  const heeftPakket = regels.some((r) => /^[BVE]/i.test(String(r.code || '')) || /^(base|extra)/.test(String(r.key || '')));
  const [kind, setKind] = useState(off.niveau === 'tm' || !heeftPakket ? 'tm' : 'full');
  const [start, setStart] = useState(String(s?.data?.ingangsdatum || new Date().toISOString().slice(0, 8) + '01').slice(0, 10));
  const [maanden, setMaanden] = useState(off.looptijdMaanden || 12);
  const [std, setStd] = useState(true);
  const [won, setWon] = useState(!!o.id && !o.final);
  const [uit, setUit] = useState(null);
  const t = offerteTotalen(regels);
  const hwRegels = regels.filter((r) => String(r.code || '').toUpperCase().startsWith('P') && !['maand', 'jaar'].includes(r.periode));
  const hv = useHardwareVoorraad(hwRegels);
  const uv = useUitvoering(o, hwRegels.length > 0, { hw: true });   // v2.123.15: hardware altijd via een ticket of project
  const maak = async () => {
    const r = await act('sa.offerte.definitief', { companyId: o.companyId, opportunityId: o.id || null, kind, start, months: maanden, default: std, won, fromStock: hv.uitV, ...uv.body }, { msg: 'Contract maken in Autotask...' });
    if (r) { setUit(r); toast(`Contract gemaakt: ${(r.contract.contracts || []).map((x) => x.name).join(', ')}.`, r.errors?.length ? 'o' : 'g'); }
  };
  if (uit) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Offerte definitief: {o.company}</h3>
        <div className="list">{(uit.contract.contracts || []).map((x) => <div key={x.id} className="li"><FileText size={15} /><span className="m"><b>{x.name}</b>
          <div className="hint" style={{ margin: 0 }}>{x.kind === 'full' ? 'Full Service (Recurring Service), standaardcontract' : x.kind === 'tm' ? 'Time & Materials (uurtje factuurtje)' : 'Losse diensten (Recurring Service)'}</div></span></div>)}</div>
        <div className="hint">Het nieuwe contract staat op Ready to Invoice: Facturatie &gt; Abonnementswijzigingen om in Exact te verwerken.{uit.won ? ' De kans staat op gewonnen.' : ''}</div>
        {uit.fromStock?.length > 0 && <Msg kind="ok">Uit de voorraad op het ticket: {uit.fromStock.map((x) => `${x.qty}x ${x.name}`).join(', ')}.</Msg>}
        {uit.contract?.project && <Msg kind="ok">De hardware loopt via project {uit.contract.project.number} {uit.contract.project.name}.</Msg>}
        {uit.contract?.workTicket && <Msg kind="ok">De hardware loopt via ticket <a href="#" onClick={(e) => { e.preventDefault(); openTicket(uit.contract.workTicket.id); }}>{uit.contract.workTicket.ticketNumber}</a>{uit.contract.workTicket.assignee ? ` (${uit.contract.workTicket.assignee})` : ''}.</Msg>}
        {uit.ordered > 0 && <Msg kind="info">{uit.ordered} hardwareproduct(en) uit de offerte staan op de bestellijst in Voorraad; bij binnenkomst komen ze op dat ticket of project.</Msg>}
        {(uit.errors || []).length > 0 && <Msg kind="warn">Controleer in Autotask: {uit.errors.join('; ')}</Msg>}
        <div className="hint"><b>Volgende stap:</b> contractdocumenten (NDA, verwerkersovereenkomst, SLA) laten tekenen en het project maken.</div>
        <div className="foot"><button className="btn p" onClick={() => close(uit)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3>Offerte definitief maken: {o.company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>De klant gaat akkoord met {off.nummer || 'de offerte'} ({regels.length} regel(s): {eur(t.maand)} p/m{t.jaar ? ` + ${eur(t.jaar)} per jaar` : ''}{t.eenmalig ? `, eenmalig ${eur(t.eenmalig)}` : ''}).
        De app maakt het contract in Autotask met precies deze regels en prijzen.</div>
      <div className="sm-pakketten" style={{ margin: '8px 0' }}>
        <button type="button" className={`sm-pakket${kind === 'full' ? ' on' : ''}`} disabled={!heeftPakket} onClick={() => setKind('full')}>
          <b>Full Service (Recurring Service)</b><span>{heeftPakket ? 'Pakket als Service Bundle, licenties en abonnementen als losse diensten; support valt onder het contract' : 'Er staat geen pakket in de offerte'}</span></button>
        <button type="button" className={`sm-pakket${kind === 'tm' ? ' on' : ''}`} onClick={() => setKind('tm')}>
          <b>Time &amp; Materials (uurtje factuurtje)</b><span>Support tegen het tarief Level 1 / Level 2; licenties en abonnementen op 'Diensten - klant'</span></button>
      </div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Ingangsdatum</label><input type="date" value={start} onChange={(e) => setStart(e.target.value)} style={{ width: 160 }} /></div>
        <div><label className="f">Looptijd (maanden)</label><input type="number" min={1} value={maanden} onChange={(e) => setMaanden(Math.max(1, parseInt(e.target.value, 10) || 12))} style={{ width: 110 }} /></div>
      </div>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={std} onChange={(e) => setStd(e.target.checked)} />Standaard servicedeskcontract van de klant (nieuwe tickets, tijd en elke +/- komen hierop)</label>
      {o.id && !o.final && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 4 }}><input type="checkbox" checked={won} onChange={(e) => setWon(e.target.checked)} />Kans op gewonnen (definitief) zetten</label>}
      {kind === 'tm' && heeftPakket && <Msg kind="warn">De pakketregels uit de offerte gaan niet op een Time &amp; Materials-contract.</Msg>}
      {hv.blok}
      {uv.blok}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!hv.klaar || !uv.klaar} onClick={maak}>Contract maken in Autotask</button></div>
    </>);
}

// ---------------------------------------------------------------- venster
function OfferteVenster({ companyId, company, opportunityId, soort: soortVooraf, close }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  const [vorm, setVorm] = useState(['pdf', 'docx']);
  const [klaar, setKlaar] = useState(null);
  const [stap, setStap] = useState('');
  const [sign, setSign] = useState(null);
  const [samenDocs, setSamenDocs] = useState(false);   // offerte + NDA, verwerkersovereenkomst en SLA in één envelop / e-mail
  const [deel, setDeel] = useState('soort');   // stap in het stappenplan
  const [vraag, setVraag] = useState(null);   // bevestigen binnen het venster (een gewoon venster zou de offerte sluiten)
  const bevestigHier = (tekst, knop = 'Doorgaan') => new Promise((res) => setVraag({ tekst, knop, res }));
  const [toonVersies, setToonVersies] = useState(false);
  const bewaard = useRef('');
  const huidig = useRef(null);
  useEffect(() => { signifyStatus().then(setSign); }, []);
  useEffect(() => {
    api('sa.docs.lees', { companyId, opportunityId }).then((x) => {
      setS(x); bewaard.current = JSON.stringify(x.data);
      const off = x.data?.offerte || {};
      if (!off.soort && soortVooraf) {   // v2.123: soort al gekozen in het verkooptraject (Nieuw verkooptraject)
        setV({ ...x.data, offerte: { ...off, soort: soortVooraf, ...(soortVooraf === 'klus' ? { verlengen: false, regels: naarKlus(off.regels) } : {}) } });
        setDeel('klant');
        return;
      }
      setV(x.data);
      setDeel(off.soort ? 'controle' : 'soort');   // zonder gekozen soort altijd eerst stap 1 (ook bij oudere offertes)
    }).catch((e) => setFout(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  huidig.current = v;
  // Sluiten zonder op te slaan (Esc, Sluiten): wat je invulde wordt toch bewaard bij de klant (zoals een concept)
  useEffect(() => () => {
    const w = huidig.current;
    if (w && JSON.stringify(w) !== bewaard.current) api('sa.docs.opslaan', { companyId, opportunityId, data: w }, { quiet: true }).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout) return <><h3>Offerte</h3><Msg kind="warn">{fout}</Msg><div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div></>;
  if (!s || !v) return <><h3>Offerte voor {company}</h3><Loading text="Gegevens ophalen uit Autotask..." /></>;
  const o = v.offerte || {};
  const klus = isKlus(o);
  // klus: alles eenmalig, geen verlenging. Contract: verlenging bewust kiezen in stap 4 (niet stil op 'verlengen').
  const zetSoort = (soort) => setV({ ...v, offerte: { ...o, soort, ...(soort === 'klus' ? { verlengen: false, regels: naarKlus(o.regels) }
    : { verlengen: o.soort === 'contract' && typeof o.verlengen === 'boolean' ? o.verlengen : undefined }) } });
  const zo = (k) => (w) => setV({ ...v, offerte: { ...o, [k]: w } });
  const z = (k) => (w) => setV({ ...v, [k]: w });
  const regels = o.regels || [];
  const leeg = (w) => w === undefined || w === null || String(w).trim() === '';
  const mist = [];
  if (leeg(v.naam)) mist.push('naam van de klant');
  if (leeg(v.ondertekenaar)) mist.push('contactpersoon / ondertekenaar');
  if (!regels.some((r) => !leeg(r.naam))) mist.push('minstens één regel');
  const jMist = (s.missing || []).filter((m) => m.who === 'justdata' && (m.docs || []).includes('offerte')).map((m) => m.label);
  const alles = [...mist, ...jMist];
  const docNamen = { offerte: 'Offerte', nda: 'Geheimhoudingsovereenkomst (NDA)', vwo: 'Verwerkersovereenkomst', sla: 'Service Level Agreement (SLA)' };
  const verstuurDocs = samenDocs && !klus ? ['offerte', 'nda', 'vwo', 'sla'] : ['offerte'];
  const docsMist = samenDocs ? (s.missing || []).filter((m) => (m.docs || []).some((d) => d !== 'offerte') && !(m.docs || []).includes('offerte')).map((m) => m.label) : [];
  const bewaar = async () => {
    const r = await act('sa.docs.opslaan', { companyId, opportunityId, data: v }, { msg: 'Offerte opslaan...' });
    if (r) { bewaard.current = JSON.stringify(v); setS({ ...s, missing: r.missing, saved: true }); }
    return !!r;
  };
  const maken = async (concept, data = v) => {
    const r = await act('sa.docs.maken', { companyId, opportunityId, data, docs: ['offerte'], formats: vorm.length ? vorm : ['pdf'], attach: true, concept: !!concept }, { msg: 'Offerte maken...' });
    if (r) { bewaard.current = JSON.stringify(data); setKlaar(r); toast(r.concept ? 'Concept van de offerte gemaakt.' : 'Offerte gemaakt.', 'g'); }
  };
  // v2.123: alles makkelijk te corrigeren: elke eerder gemaakte versie bekijken, terugzetten, of terugzetten en meteen opnieuw maken (nieuwe PDF)
  const versies = (s.history || []).filter((h) => h.snapshot && (h.docs || []).includes('offerte'));
  const wanneer = (h) => `${datumNl(h.at)} ${String(h.at || '').slice(11, 16)}`;
  const terugzetten = async (h, opnieuw) => {
    if (!await bevestigHier(opnieuw ? `Terugzetten naar de versie van ${wanneer(h)} en daarvan meteen een nieuwe offerte (PDF) maken? Wat je daarna wijzigde gaat verloren.`
      : `De offerte terugzetten naar de versie van ${wanneer(h)}? Wat je daarna wijzigde gaat verloren. Daarna kun je alles nog aanpassen.`, opnieuw ? 'Terugzetten en opnieuw maken' : 'Terugzetten')) return;
    const r = await act('sa.docs.versie.terug', { companyId, opportunityId, id: h.id }, { msg: 'Terugzetten...' });
    if (!r) return;
    const nieuw = { ...v, ...r.data, beschikbareContacten: v.beschikbareContacten };
    setV(nieuw); bewaard.current = JSON.stringify(nieuw); setToonVersies(false);
    if (opnieuw) { await maken(false, nieuw); return; }
    setDeel('controle');
    toast('Offerte teruggezet. Controleer de stappen en klik op Offerte opnieuw maken.', 'g');
  };
  const VersieLijst = () => (
    <div className="card" style={{ padding: '8px 12px', marginBottom: 10 }}>
      <b style={{ color: 'var(--navy)', fontSize: 13 }}>Eerder gemaakte versies: bekijken, terugzetten of opnieuw maken</b>
      <div className="hint" style={{ margin: '0 0 4px' }}>Ging er iets mis? Zet de offerte terug naar een eerdere versie (regels, bedragen, soort, looptijd) en maak hem zo nodig meteen opnieuw. Of pas de stappen aan en klik op Offerte opnieuw maken. Klantgegevens blijven zoals ze nu zijn.</div>
      <div className="list">{versies.slice(0, 8).map((h) => (
        <div key={h.id} className="li"><FileText size={15} /><span className="m"><b>{wanneer(h)}</b>
          <div className="hint" style={{ margin: 0 }}>{h.by || ''}{h.concept ? ' · concept' : ''}{h.mailedTo ? ' · per e-mail verstuurd' : ''}{h.kind === 'signify' ? ' · via Signify' : ''}</div></span>
          <Btn s icon={FolderOpen} onClick={() => act('sa.docs.versie.open', { companyId, company, id: h.id }, { msg: 'Openen...' })} title="De PDF van deze versie openen">Bekijken</Btn>
          <Btn s onClick={() => terugzetten(h, false)}>Terugzetten</Btn>
          <Btn s v="p" onClick={() => terugzetten(h, true)} title="Terugzetten en er meteen een nieuwe PDF van maken">Terugzetten en opnieuw maken</Btn></div>))}</div>
    </div>);
  const contactKiezen = (id) => {
    const c = (v.beschikbareContacten || []).find((x) => String(x.id) === String(id));
    if (c) setV({ ...v, ondertekenaar: c.naam, functie: c.rol || v.functie, offerte: { ...o, email: c.email || '', telefoon: c.tel || '' } });
  };
  const fld = (l, w, on, p = {}) => (
    <div style={{ minWidth: p.w || 180, flex: p.flex }}><label className="f">{l}</label>
      <input type={p.type || 'text'} value={w ?? ''} onChange={(e) => on(p.type === 'number' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value)} placeholder={p.ph} style={{ width: '100%' }} /></div>);

  if (stap === 'signify') {
    return <SignifyVersturen companyId={companyId} company={company} opportunityId={opportunityId} data={v} docs={verstuurDocs} docNamen={docNamen}
      close={(r) => { setStap(''); if (r) close(r); }} />;
  }
  if (stap === 'mail') {
    return <MailVersturen companyId={companyId} company={company} opportunityId={opportunityId} data={v} docs={verstuurDocs} docNamen={docNamen}
      close={(r) => { setStap(''); if (r) close(r); }} />;
  }
  if (klaar) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Offerte voor {v.kort || company}</h3>
        {klaar.concept && <Msg kind="warn">Gemaakt als <b>concept</b>: ontbrekende gegevens staan als [invullen] in de offerte. Niet zo versturen.</Msg>}
        <div className="list" style={{ marginTop: 6 }}>
          {klaar.files.map((f) => <div key={f.path} className="li"><FileText size={15} /><span className="m"><b>{f.name}</b><div className="hint" style={{ margin: 0 }}>{f.format === 'pdf' ? 'PDF, om te versturen en te laten tekenen' : 'Word, om nog te bewerken'}</div></span></div>)}
        </div>
        <div className="hint">Opgeslagen in {klaar.folder}{klaar.attached ? `; de PDF staat ook als bijlage bij de ${opportunityId ? 'kans' : 'klant'} in Autotask.` : '.'}</div>
        {klaar.attachError && <Msg kind="warn">Bijlage in Autotask niet gelukt: {klaar.attachError}</Msg>}
        {!klaar.concept && <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
          <b style={{ color: 'var(--navy)' }}>Volgende stap: naar de klant voor akkoord</b>
          <div className="btns" style={{ marginTop: 6 }}>
            {sign?.configured && <Btn v="p" icon={FileSignature} onClick={() => setStap('signify')}>Ter ondertekening via Signify</Btn>}
            <Btn icon={Mail} onClick={() => setStap('mail')}>Per e-mail naar de klant</Btn>
          </div>
          <div className="hint" style={{ margin: '4px 0 0' }}>Akkoord binnen? Klik op de kanspagina op <b>Klant is akkoord</b> (bij Signify gaat dat vanzelf). Daarna volgen de NDA, verwerkersovereenkomst en SLA.</div>
        </div>}
        <div className="foot">
          <Btn icon={FolderOpen} onClick={() => act('sa.docs.map', { name: v.kort || v.naam || company }, { nobusy: true, quiet: true })}>Map openen</Btn>
          <Btn onClick={() => setKlaar(null)}>Terug naar de offerte</Btn>
          <button className="btn p" onClick={() => close(klaar)}>Klaar</button>
        </div>
      </>);
  }

  // v2.122.12: de offerte in vaste stappen (feedback: één groot formulier was onduidelijk; soort, ingangsdatum en verlenging gingen mis).
  // 1 Soort (verplicht: eenmalige opdracht of doorlopend contract) · 2 Klant · 3 Regels · 4 Afspraken (datums/looptijd per soort) · 5 Controleren
  const STAPPEN = [{ k: 'soort', l: 'Soort offerte' }, { k: 'klant', l: 'Klant' }, { k: 'regels', l: 'Producten en diensten' }, { k: 'afspraken', l: klus ? 'Uitvoering' : 'Looptijd en ingang' }, { k: 'controle', l: 'Controleren en maken' }];
  const nu = Math.max(0, STAPPEN.findIndex((x) => x.k === deel));
  const eur2 = (n) => `€ ${Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const tot = offerteTotalen(klus ? klusRegels(regels) : regels);
  const doorlopend = regels.filter((r) => String(r.naam || '').trim() && !klusAbo(r) && ['B', 'V', 'E'].includes(String(r.code || '').slice(0, 1).toUpperCase()));   // pakket hoort in een contract
  const metAbo = klus && regels.some((r) => String(r.naam || '').trim() && klusAbo(r));
  const stapKlaar = {
    soort: !!o.soort,
    klant: !leeg(v.naam) && !leeg(v.ondertekenaar),
    regels: regels.some((r) => !leeg(r.naam)),
    afspraken: klus || (!leeg(v.ingangsdatum) && Number(o.looptijdMaanden) > 0 && typeof o.verlengen === 'boolean'),
    controle: false,
  };
  if (!o.soort) mist.unshift('soort offerte (eenmalige opdracht of doorlopend contract)');
  if (!klus && o.soort && !stapKlaar.afspraken) mist.push('ingangsdatum, looptijd en verlenging (stap 4)');
  const signalen = [];
  if (klus && doorlopend.length) signalen.push(`Er staat een beheerpakket in een eenmalige opdracht (${doorlopend.map((r) => r.naam).join(', ')}). Is dit toch een contract? Kies dan bij stap 1 'Doorlopend contract', of haal deze regels weg.`);
  const geenDoorlopend = o.soort === 'contract' && klus;
  if (geenDoorlopend) signalen.push('Je koos een doorlopend contract, maar er staat geen enkele regel per maand of per jaar in (alleen eenmalige regels zoals arbeid en producten). Daarom wordt dit een eenmalige opdracht: geen looptijd, ingangsdatum of verlenging. Is het toch een contract? Voeg dan het pakket, een licentie of een abonnement toe.');
  const allesNu = [...mist, ...jMist];
  const Rij = ({ l, w, sterk }) => <tr><td style={{ color: 'var(--grijs, #6b7785)', width: 200, padding: '3px 8px 3px 0' }}>{l}</td><td style={{ padding: '3px 0', fontWeight: sterk ? 700 : 400 }}>{w}</td></tr>;
  return (
    <div data-geen-concept>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Receipt size={18} />Offerte voor {company}
        {versies.length > 0 && <Btn s style={{ marginLeft: 'auto' }} onClick={() => setToonVersies(!toonVersies)} title="Eerdere versies bekijken, terugzetten of opnieuw maken">{toonVersies ? 'Versies verbergen' : `Versies en corrigeren (${versies.length})`}</Btn>}</h3>
      {['verstuurd', 'akkoord'].includes(offerteStand(s).k) && <Msg kind="info">Deze offerte is al {offerteStand(s).k === 'akkoord' ? 'akkoord gegeven' : 'naar de klant gestuurd'}. Pas je iets aan, maak hem dan opnieuw en stuur de nieuwe versie opnieuw{offerteStand(s).k === 'akkoord' ? '; haal zo nodig het akkoord weg op de kanspagina' : ''}.</Msg>}
      {(toonVersies || (deel === 'soort' && versies.length > 0)) && <VersieLijst />}
      <div className="sa-stappen" style={{ margin: '4px 0 10px' }}>
        {STAPPEN.map((x, i) => (
          <button key={x.k} type="button" onClick={() => (i === 0 || o.soort) && setDeel(x.k)} disabled={i > 0 && !o.soort}
            className={'sa-stap' + (i === nu ? ' nu' : stapKlaar[x.k] ? ' klaar' : '')} style={{ border: 0, background: 'transparent', cursor: i > 0 && !o.soort ? 'not-allowed' : 'pointer' }}>
            <span className="nr">{stapKlaar[x.k] && i !== nu ? <CheckCircle2 size={14} /> : i + 1}</span>{x.l}
          </button>))}
      </div>

      {deel === 'soort' && <div className="card" style={{ padding: '10px 12px' }}>
        <b style={{ color: 'var(--navy)' }}>Wat voor offerte is dit?</b>
        <div className="hint" style={{ marginTop: 2 }}>Dit bepaalt wat er in de offerte staat. Kies bewust: een eenmalige opdracht heeft nooit een looptijd of verlenging.</div>
        <div className="sm-pakketten" style={{ margin: '8px 0 4px' }}>
          <button type="button" className={`sm-pakket${o.soort === 'klus' ? ' on' : ''}`} onClick={() => zetSoort('klus')}>
            <b>Eenmalige opdracht</b><span>Producten, hardware, werk of inrichting (bijv. wifi, router, pc, uren Level 1/2). Eén keer leveren en uitvoeren: geen looptijd, ingangsdatum of verlenging. Een abonnement bij een product (per maand of per jaar) kan er gewoon bij.</span></button>
          <button type="button" className={`sm-pakket${o.soort === 'contract' ? ' on' : ''}`} onClick={() => zetSoort('contract')}>
            <b>Doorlopend contract</b><span>Beheerpakket, Microsoft-licenties en abonnementen: maandelijks gefactureerd, met een ingangsdatum, looptijd en (eventueel) verlenging.</span></button>
        </div>
        {o.soort === 'contract' && klus && <Msg kind="warn">Er staan alleen eenmalige regels in (bijv. arbeid en producten). Zonder pakket, licentie of abonnement per maand is dit een <b>eenmalige opdracht</b>: de offerte krijgt geen looptijd of verlenging.</Msg>}
        {!o.soort && regels.some((r) => !leeg(r.naam)) && <Msg kind="info">Op basis van de regels lijkt dit een <b>{isKlus({ ...o, soort: undefined }) ? 'eenmalige opdracht' : 'doorlopend contract'}</b>. Kies hierboven om te bevestigen.</Msg>}
      </div>}

      {deel === 'klant' && <div className="card" style={{ padding: '8px 12px' }}>
        <b style={{ color: 'var(--navy)' }}>Aan wie gaat de offerte?</b>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          {fld('Bedrijf', v.naam, z('naam'), { w: 220, flex: 1 })}
          {(v.beschikbareContacten || []).length > 0 && <div style={{ minWidth: 200 }}><label className="f">Contactpersoon uit Autotask</label>
            <select value={(v.beschikbareContacten.find((c) => c.naam === v.ondertekenaar) || {}).id || ''} onChange={(e) => contactKiezen(e.target.value)} style={{ width: '100%' }}>
              <option value="">Kies...</option>{v.beschikbareContacten.map((c) => <option key={c.id} value={c.id}>{c.naam}{c.rol ? ` (${c.rol})` : ''}</option>)}</select></div>}
          {fld('Ter attentie van (ondertekenaar)', v.ondertekenaar, z('ondertekenaar'), { w: 200 })}
          {fld('E-mail', o.email, zo('email'), { w: 200 })}
          {fld('Telefoon', o.telefoon, zo('telefoon'), { w: 140 })}
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {fld('Adres', v.adres, z('adres'), { w: 220, flex: 1 })}{fld('Postcode', v.postcode, z('postcode'), { w: 100 })}{fld('Plaats', v.plaats, z('plaats'), { w: 160 })}
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 6 }}>
          {fld('Titel van de offerte', o.titel, zo('titel'), { w: 240, flex: 1, ph: klus ? 'bijv. Offerte nieuwe pc en wifi' : 'bijv. Offerte systeembeheer' })}
          {fld('Offertenummer', o.nummer, zo('nummer'), { w: 160 })}
          {fld('Datum', v.documentdatum, z('documentdatum'), { type: 'date', w: 140 })}
          {fld('Geldig (dagen)', o.geldigDagen, zo('geldigDagen'), { type: 'number', w: 100 })}
        </div>
      </div>}

      {deel === 'regels' && <div className="card" style={{ padding: '8px 12px' }}>
        <b style={{ color: 'var(--navy)' }}>{klus ? 'Wat lever en doe je?' : 'Producten, diensten en arbeid'}</b>
        <OfferteRegels v={v} setV={setV} />
      </div>}

      {deel === 'afspraken' && <div className="card" style={{ padding: '8px 12px' }}>
        {klus ? <>
          <b style={{ color: 'var(--navy)' }}>Wanneer wordt het uitgevoerd?</b>
          <div className="hint" style={{ marginTop: 2 }}>Eenmalige opdracht: er komt <b>geen</b> looptijd, ingangsdatum of verlenging in de offerte. Hardware wordt na akkoord besteld; het werk komt als vaste prijs op een werkticket.{metAbo ? ' De abonnementen lopen door en komen na akkoord op het standaardcontract van de klant.' : ''}</div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>{fld('Gewenste uitvoering (optioneel)', o.uitvoerdatum, zo('uitvoerdatum'), { type: 'date', w: 190 })}</div>
        </> : <>
          <b style={{ color: 'var(--navy)' }}>Wanneer gaat het contract in en hoe lang loopt het?</b>
          <div className="hint" style={{ marginTop: 2 }}>Dit komt zo in de offerte en later in het contract in Autotask. Alle drie verplicht.</div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            {fld('Ingangsdatum contract', v.ingangsdatum, z('ingangsdatum'), { type: 'date', w: 170 })}
            {fld('Looptijd (maanden)', o.looptijdMaanden, zo('looptijdMaanden'), { type: 'number', w: 140 })}
          </div>
          <div className="hint" style={{ margin: '2px 0 6px' }}>De ingangsdatum staat standaard op de 1e van de volgende maand: pas hem aan als het contract op een andere datum ingaat.</div>
          <label className="f">Na de looptijd</label>
          <div className="btns">
            <button type="button" className={`btn s${o.verlengen === true ? ' p' : ''}`} onClick={() => zo('verlengen')(true)}>Stilzwijgend verlengen met dezelfde periode</button>
            <button type="button" className={`btn s${o.verlengen === false ? ' p' : ''}`} onClick={() => zo('verlengen')(false)}>Niet verlengen (stopt na de looptijd)</button>
          </div>
        </>}
        <label className="f" style={{ marginTop: 8 }}>Inleiding (leeg = standaardtekst)</label>
        <textarea rows={3} value={o.intro || ''} onChange={(e) => zo('intro')(e.target.value)} style={{ width: '100%' }} placeholder="Bedankt voor het prettige gesprek ..." />
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 260 }}><label className="f">Wat is inbegrepen (één per regel)</label>
            <textarea rows={4} value={(o.inbegrepen || []).join('\n')} onChange={(e) => zo('inbegrepen')(e.target.value.split('\n'))} style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 260 }}><label className="f">Toelichting / afspraken</label>
            <textarea rows={4} value={o.opmerkingen || ''} onChange={(e) => zo('opmerkingen')(e.target.value)} style={{ width: '100%' }} /></div>
        </div>
      </div>}

      {deel === 'controle' && <>
        <div className="card" style={{ padding: '8px 12px' }}>
          <b style={{ color: 'var(--navy)' }}>Zo komt het in de offerte</b>
          <table style={{ marginTop: 4, fontSize: 13 }}><tbody>
            <Rij l="Soort" w={!o.soort ? 'nog niet gekozen' : klus ? `Eenmalige opdracht ${metAbo ? 'met abonnement' : '(geen looptijd of verlenging)'}${o.soort === 'contract' ? ': er staan geen doorlopende regels in' : ''}` : 'Doorlopend contract'} sterk />
            <Rij l="Aan" w={`${v.naam || '—'}${v.ondertekenaar ? `, t.a.v. ${v.ondertekenaar}` : ''}`} />
            <Rij l="Titel / nummer" w={`${o.titel || '—'} · ${o.nummer || '—'}`} />
            {klus ? <Rij l="Gewenste uitvoering" w={o.uitvoerdatum ? datumNl(o.uitvoerdatum) : 'niet ingevuld (staat niet in de offerte)'} />
              : <><Rij l="Ingangsdatum" w={v.ingangsdatum ? datumNl(v.ingangsdatum) : 'niet ingevuld'} sterk />
                <Rij l="Looptijd" w={Number(o.looptijdMaanden) > 0 ? `${o.looptijdMaanden} maanden` : 'niet ingevuld'} sterk />
                <Rij l="Verlenging" w={o.verlengen === true ? 'stilzwijgend met dezelfde periode' : o.verlengen === false ? 'niet verlengen' : 'nog niet gekozen'} sterk /></>}
            {klus ? <Rij l="Totaal" w={`${[`${eur2(tot.eenmalig)} eenmalig`, tot.maand && `${eur2(tot.maand)} per maand`, tot.jaar && `${eur2(tot.jaar)} per jaar`].filter(Boolean).join(' · ')} (excl. btw)`} sterk />
              : <Rij l="Totaal" w={[tot.eenmalig && `${eur2(tot.eenmalig)} eenmalig`, `${eur2(tot.maand)} per maand`, tot.jaar && `${eur2(tot.jaar)} per jaar`].filter(Boolean).join(' · ')} sterk />}
          </tbody></table>
          <table className="tbl" style={{ width: '100%', marginTop: 8 }}>
            <thead><tr><th>Regel</th><th style={{ width: 70 }}>Aantal</th><th style={{ width: 110 }}>Prijs</th><th style={{ width: 130, textAlign: 'right' }}>Totaal</th></tr></thead>
            <tbody>{regels.filter((r) => !leeg(r.naam)).map((r, i) => {
              const per = (klus && !klusAbo(r)) || r.periode === 'eenmalig' ? '' : r.periode === 'jaar' ? '/jaar' : '/mnd';
              const bij = productVan(r, regels);
              return <tr key={i}><td>{r.code ? `${r.code} ` : ''}{r.naam}{bij ? <div className="hint" style={{ margin: 0 }}>Hoort bij {bij.naam}</div> : null}</td><td>{r.aantal}{String(r.code || '').toUpperCase().startsWith('L') ? ' uur' : ''}</td><td>{eur2(r.prijs)}</td><td style={{ textAlign: 'right' }}>{eur2((Number(r.prijs) || 0) * (Number(r.aantal) || 0))}{per}</td></tr>;
            })}</tbody>
          </table>
        </div>
        {signalen.map((x) => <Msg key={x} kind="warn">{x}</Msg>)}
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
          <b>Bestanden:</b>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('pdf')} onChange={() => setVorm(vorm.includes('pdf') ? vorm.filter((x) => x !== 'pdf') : [...vorm, 'pdf'])} />PDF (om te versturen)</label>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('docx')} onChange={() => setVorm(vorm.includes('docx') ? vorm.filter((x) => x !== 'docx') : [...vorm, 'docx'])} />Word (om te bewerken)</label>
          <span className="hint" style={{ margin: 0 }}>De PDF komt ook als bijlage bij de {opportunityId ? 'kans' : 'klant'} in Autotask.</span>
        </div>
        {!klus && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={samenDocs} onChange={(e) => setSamenDocs(e.target.checked)} />
          NDA, verwerkersovereenkomst en SLA meesturen (één envelop in Signify / één e-mail: de klant tekent alles in één keer)</label>}
        {samenDocs && !klus && docsMist.length > 0 && <Msg kind="warn"><b>Voor de contractdocumenten nog nodig:</b> {docsMist.join(', ')}. Vul dit aan via de contractdocumenten (kanspagina) of verstuur eerst alleen de offerte.</Msg>}
      </>}

      {vraag && <div className="or-vraag"><span>{vraag.tekst}</span>
        <Btn s onClick={() => { vraag.res(false); setVraag(null); }}>Annuleren</Btn>
        <button type="button" className="btn s d" onClick={() => { vraag.res(true); setVraag(null); }}>{vraag.knop}</button></div>}
      {allesNu.length > 0 && deel === 'controle' && <Msg kind="warn"><b>Nog nodig:</b> {allesNu.join(', ')}.{jMist.length > 0 && !s.canSettings ? ' De gegevens van Justdata vult de directie aan (Sales > Contractdocumenten).' : ''}</Msg>}
      <div className="foot" style={{ flexWrap: 'wrap' }}>
        <button className="btn" onClick={() => close(null)}>Sluiten</button>
        <Btn onClick={async () => { if (await bewaar()) toast('Offerte bewaard.', 'g'); }}>Opslaan</Btn>
        {nu > 0 && <Btn onClick={() => setDeel(STAPPEN[nu - 1].k)}>Vorige</Btn>}
        {deel !== 'controle' && <button className="btn p" disabled={!o.soort} title={!o.soort ? 'Kies eerst de soort offerte' : undefined} onClick={() => setDeel(STAPPEN[nu + 1].k)}>Volgende: {STAPPEN[nu + 1].l}</button>}
        {deel === 'controle' && <>
          {allesNu.length > 0 && <Btn disabled={!vorm.length || !o.soort} onClick={() => maken(true)}>Als concept maken</Btn>}
          <Btn icon={Mail} disabled={allesNu.length > 0 || (samenDocs && !klus && docsMist.length > 0)} onClick={async () => { if (await bewaar()) setStap('mail'); }}>Per e-mail naar de klant</Btn>
          {sign?.configured && <Btn icon={FileSignature} disabled={allesNu.length > 0 || (samenDocs && !klus && docsMist.length > 0)} onClick={async () => { if (await bewaar()) setStap('signify'); }}>Via Signify laten tekenen</Btn>}
          <button className="btn p" disabled={allesNu.length > 0 || !vorm.length} onClick={() => maken(false)}>{versies.length ? 'Offerte opnieuw maken' : 'Offerte maken'}</button>
        </>}
      </div>
    </div>);
}
