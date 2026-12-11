// v2.123: Sales als één logisch proces. Elke keuze bepaalt de volgende stappen:
//   1 Klant: bestaande klant of nieuwe klant (prospect in Autotask)
//   2 Wat verkoop je: doorlopend servicecontract of eenmalige opdracht (losse artikelen, hardware, werk)
//   3 Kans (titel, verwachte datum, aanlevering)  ->  4 Offerte (soort staat al vast)  ->  5 Naar de klant  ->  6 Akkoord
//   7 Na akkoord, alleen wat bij de keuzes hoort: prospect wordt klant (Customer, Datto RMM-site, Pax8-bedrijf), contract of opdracht in Autotask
//     (met bestellijst voor hardware), NDA/VWO/SLA (contract), licenties bestellen in Pax8 (als er licenties in staan), project (optioneel).
// Elke stap is te corrigeren: offerte opnieuw maken of terugzetten, akkoord weghalen, definitief terugdraaien.
import { useEffect, useRef, useState } from 'react';
import { Building2, CheckCircle2, ChevronRight, Receipt, Search, UserPlus } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { contractDocs } from './ContractDocs.jsx';
import { vastePrijsTicket } from './Contracten.jsx';
import { definitiefTerug, offerteDefinitief, offerteMaken, offerteStand } from './Offerte.jsx';
import { isKlus } from './OfferteRegels.jsx';
import { NieuweKlant, nieuweKlantMaken } from './Sales.jsx';
import { openTicket } from './store.jsx';

const heeftKlant = (id) => id !== null && id !== undefined && id !== '';
const SOORT = {
  contract: { l: 'Doorlopend servicecontract', k: 'Beheerpakket (Full Service) of uurtje-factuurtje, Microsoft-licenties en abonnementen per maand. Met ingangsdatum, looptijd en verlenging. Eenmalige setup of hardware mag erbij.' },
  klus: { l: 'Eenmalige opdracht of losse artikelen', k: 'Hardware, producten of werk (bijv. wifi, router, pc, uren Level 1/2). Eén keer leveren en uitvoeren tegen een vaste prijs: geen looptijd, ingangsdatum of verlenging.' },
};

// ---------------------------------------------------------------- welke stappen horen bij dit traject
export function trajectStappen({ o, s, soort: soortIn, nieuw: nieuwIn }) {
  const off = s?.data?.offerte || {};
  const st = offerteStand(s);
  const regels = (off.regels || []).filter((r) => String(r.naam || '').trim());
  const soort = soortIn || (regels.length || off.soort ? (isKlus(off) ? 'klus' : 'contract') : '');   // contract zonder doorlopende regel = klus
  const nieuw = nieuwIn ?? (!!o?.prospect || !!s?.data?.nieuweKlant);
  const code = (r) => String(r.code || '').toUpperCase();
  const licenties = regels.some((r) => String(r.key || '').startsWith('lic.') || code(r).startsWith('M'));
  const hardware = regels.filter((r) => code(r).startsWith('P'));
  const def = off.contract;
  const getekend = ['nda', 'vwo', 'sla'].filter((d) => s?.signed?.[d]).length;
  const gemaakt = ['gemaakt', 'verstuurd', 'akkoord'].includes(st.k);
  const akkoord = st.k === 'akkoord' || !!def || !!o?.final;
  const stappen = [
    { k: 'kans', l: 'Kans in Autotask', klaar: true, t: 'Klant, titel, verwachte datum en de aanlevering voor de uitvoering.' },
    { k: 'offerte', l: soort ? `Offerte (${soort === 'klus' ? 'eenmalige opdracht' : 'servicecontract'})` : 'Offerte: kies wat je verkoopt', klaar: gemaakt,
      t: soort === 'klus' ? 'Wat je levert en doet, zonder looptijd of verlenging. Een abonnement bij een product kan erbij.' : soort === 'contract' ? 'Pakket, licenties en abonnementen per maand, met ingangsdatum, looptijd en verlenging.'
        : 'Kies in de offerte eerst: doorlopend servicecontract of eenmalige opdracht. Dat bepaalt de rest van het traject.' },
    { k: 'versturen', l: 'Naar de klant', klaar: ['verstuurd', 'akkoord'].includes(st.k) || akkoord, na: true, t: 'Via Signify laten tekenen of per e-mail versturen.' },
    { k: 'akkoord', l: 'Akkoord van de klant', klaar: akkoord, na: true, t: 'Getekend via Signify werkt zichzelf bij; akkoord per mail of telefoon leg je zelf vast.' },
  ];
  if (nieuw) stappen.push({ k: 'klant', l: 'Prospect wordt klant', klaar: !o?.prospect, na: true, t: 'Klant (Customer) in Autotask, site in Datto RMM en bedrijf in Pax8 (om licenties te kunnen bestellen).' });
  // v2.123.14: een eenmalige opdracht loopt via een ticket OF via een project, nooit allebei
  const tnr = (t) => t?.ticketNumber || 'ticket';
  const proj = def?.project || (soort === 'klus' && o?.project) || null;
  const pnaam = proj ? `${proj.number || ''} ${proj.name || ''}`.trim() : '';
  const eenTicket = def?.workTicket && def?.deliveryTicket && String(def.workTicket.id) === String(def.deliveryTicket.id);
  const dubbel = soort === 'klus' && !!proj && !!def?.workTicket && !def.workTicketClosed;   // van voor v2.123.14: werkticket én project
  const lever = def?.deliveryTicket && !eenTicket && String(def.deliveryTicket.id) !== String(def?.workTicket?.id) ? def.deliveryTicket : null;
  let klusKlaar = null;
  if (def && proj) {
    klusKlaar = `Verwerkt: vaste prijs, uitgevoerd via project ${pnaam}${lever ? `; de hardware staat op ticket ${tnr(lever)}` : hardware.length ? ' (met de hardware)' : ''}.`
      + (def.workTicket && def.workTicketClosed ? ` Werkticket ${tnr(def.workTicket)} is gesloten: het werk loopt via het project.` : '')
      + (dubbel ? ` Let op: werkticket ${tnr(def.workTicket)} staat ook nog open. Sluit het, zodat het werk alleen in het project staat.` : '');
  } else if (def && (def.workTicket || def.deliveryTicket)) {
    klusKlaar = `Verwerkt: vaste prijs, uitgevoerd via ticket ${tnr(def.workTicket || def.deliveryTicket)}${def.workTicket?.assignee ? ` (${def.workTicket.assignee})` : ''}${hardware.length && !lever ? ', met de hardware erop' : ''}${lever ? `; de hardware staat op ticket ${tnr(lever)}` : ''}.`;
  }
  stappen.push({ k: 'definitief', l: soort === 'klus' ? 'Opdracht in Autotask' : 'Contract in Autotask', klaar: !!def, na: true, warn: dubbel,
    t: soort === 'klus' ? (klusKlaar || `Vaste prijs-opdracht. Je kiest hier of het werk via een ticket (klein werk) of via een project (groter werk) loopt, en wie het uitvoert${hardware.length ? `; de hardware (${hardware.length}) gaat mee naar dat ticket of project` : ''}. Kans op gewonnen.`)
      : `Full Service of Time & Materials met precies de offerteregels, op Ready to Invoice voor Exact${hardware.length ? `; hardware (${hardware.length}) op de bestellijst` : ''}. Kans op gewonnen.` });
  if (soort !== 'klus') {
    stappen.push({ k: 'docs', l: 'NDA · verwerkersovereenkomst · SLA', klaar: getekend === 3, na: true, opt: !nieuw,
      t: `${nieuw ? 'Voor een nieuwe klant verplicht' : 'Alleen als ze er nog niet zijn of vernieuwd moeten worden'}${getekend ? ` (${getekend} van 3 getekend)` : ''}.` });
  }
  if (licenties) stappen.push({ k: 'pax8', l: 'Licenties bestellen in Pax8', klaar: false, los: true, na: true, t: 'De licenties uit de offerte bestellen; Pax8 levert en factureert. Kan pas als de klant in Pax8 staat.' });
  if (soort !== 'klus') {   // eenmalige opdracht: ticket of project kies je bij 'Opdracht in Autotask'
    stappen.push({ k: 'project', l: 'Project voor de uitvoering', klaar: !!o?.project, opt: true, na: true,
      t: o?.project ? `Project ${o.project.number || ''} ${o.project.name || ''}`.trim() + ' is gemaakt. Plan en registreer het werk daar.' : 'Onboarding, migratie of inrichting als project met fasen en taken.' });
  }
  const huidig = stappen.find((x) => !x.klaar && !x.opt && !x.los) || stappen.find((x) => !x.klaar && x.opt && !(x.k === 'project' && !def));
  return { stappen, huidig: huidig?.k, soort, nieuw, off, st, def, eenTicket, proj, dubbel, lever };
}

// ---------------------------------------------------------------- stappenplan op de kanspagina
export function Traject({ o, s, herlaad, onProjectMaken, onOpslaan, magProject, onProject }) {
  if (!heeftKlant(o.companyId)) return null;
  if (!s) return <div className="mg-kaart" style={{ marginBottom: 12 }}><Loading text="Stand van het traject ophalen..." /></div>;
  const { stappen, huidig, soort, off, st, def, proj, dubbel, lever } = trajectStappen({ o, s });
  const werkSluiten = async () => {
    if (!await ask(`Werkticket ${def.workTicket.ticketNumber || ''} sluiten? Het werk loopt via project ${proj.number || proj.name || ''}. Bestellingen die nog moeten komen gaan naar het project. Staat er al tijd of hardware op het ticket, dan blijft het open.`, 'Sluiten')) return;
    const r = await act('sa.werk.naarproject', { companyId: o.companyId, opportunityId: o.id }, { msg: 'Werkticket sluiten...' });
    if (r) { toast(r.closed ? 'Werkticket gesloten: het werk loopt via het project.' : `Werkticket blijft open: ${r.reason}.`, r.closed ? 'g' : 'o'); herlaad(); }
  };
  const k = { companyId: o.companyId, company: o.company, opportunityId: o.id };
  const akkoordZet = async (aan) => {
    if (!aan && !await ask('Akkoord op de offerte weghalen? Daarna kun je de offerte aanpassen en opnieuw laten tekenen.', 'Weghalen')) return;
    if (await act('sa.docs.getekend', { companyId: o.companyId, opportunityId: o.id || null, doc: 'offerte', signed: aan }, { nobusy: true })) { toast(aan ? 'Akkoord vastgelegd.' : 'Akkoord weggehaald.', 'g'); herlaad(); }
  };
  const doe = {
    offerte: async () => { await offerteMaken(k); herlaad(); },
    versturen: async () => { await offerteMaken(k); herlaad(); },
    akkoord: () => akkoordZet(true),
    klant: async () => { if (await prospectWordtKlant(o)) { herlaad(); onOpslaan?.(); } },
    definitief: async () => { if (await offerteDefinitief({ o, s })) { herlaad(); onOpslaan?.(); } },
    docs: async () => { await contractDocs(k); herlaad(); },
    pax8: async () => { const { offerteBestellen } = await import('./Pax8Inkoop.jsx'); offerteBestellen(k); },
    project: () => onProjectMaken?.(),
  };
  const knop = {
    offerte: ['geen', ''].includes(st.k) ? 'Offerte maken' : st.k === 'concept' ? 'Offerte afmaken' : 'Offerte openen', versturen: 'Offerte versturen', akkoord: 'Akkoord vastleggen',
    klant: 'Klant aanmaken', definitief: soort === 'klus' ? 'Opdracht verwerken' : 'Contract maken', docs: 'Contractdocumenten', pax8: 'Licenties bestellen', project: 'Project maken',
  };
  // Corrigeren: elke afgeronde stap is terug te draaien of opnieuw te doen
  const corrigeer = {
    offerte: ['Aanpassen / opnieuw maken', doe.offerte],
    akkoord: !def && st.k === 'akkoord' ? ['Akkoord weghalen', () => akkoordZet(false)] : null,
    definitief: def && !o.project && !def.project ? ['Opdracht ongedaan maken', async () => { if (await definitiefTerug({ o, off })) herlaad(); }] : null,
    docs: ['Openen', doe.docs],
  };
  const kanNu = (x) => (x.k === 'project' ? magProject : true) && !(x.na && !['gemaakt', 'verstuurd', 'akkoord'].includes(st.k) && x.k !== 'docs');
  const nu = stappen.find((x) => x.k === huidig);
  return (
    <div className="mg-kaart sa-traject" style={{ marginBottom: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <b style={{ color: 'var(--navy)' }}>Verkooptraject</b>
        {soort ? <Chip k={soort === 'klus' ? 'b' : 'g'}>{SOORT[soort].l}</Chip> : <Chip k="o">soort nog niet gekozen</Chip>}
        {o.prospect ? <Chip k="o">nieuwe klant (prospect)</Chip> : s?.data?.nieuweKlant ? <Chip k="g">nieuwe klant</Chip> : <Chip>bestaande klant</Chip>}
      </div>
      {nu && <div className="sa-volgende">
        <ChevronRight size={18} color="var(--ac)" />
        <span style={{ flex: 1 }}><b>Volgende stap: {nu.l}</b><small>{nu.t}</small></span>
        {doe[nu.k] && kanNu(nu) && <Btn v="p" onClick={doe[nu.k]}>{knop[nu.k]}</Btn>}
      </div>}
      {!nu && <Msg kind="ok">Alle stappen van dit traject zijn klaar.</Msg>}
      <div className="sa-trajectlijst">
        {stappen.map((x, i) => (
          <div key={x.k} className={`sa-tstap${x.klaar ? ' klaar' : x.k === huidig ? ' nu' : ''}`} style={x.warn ? { background: 'var(--oranje-l, #fff4e5)', borderRadius: 8 } : undefined}>
            <span className="nr">{x.klaar ? <CheckCircle2 size={14} /> : i + 1}</span>
            <span className="m"><b>{x.l}</b>{x.opt && !x.klaar && <span className="hint" style={{ margin: '0 0 0 6px' }}>optioneel</span>}<small>{x.t}</small></span>
            <span className="a">
              {!x.klaar && x.k !== huidig && doe[x.k] && kanNu(x) && <Btn s onClick={doe[x.k]}>{knop[x.k]}</Btn>}
              {x.k === 'definitief' && dubbel && <Btn s v="p" onClick={werkSluiten}>Werkticket sluiten</Btn>}
              {x.k === 'definitief' && proj && onProject && <Btn s onClick={() => onProject(proj.id)}>Project openen</Btn>}
              {x.k === 'definitief' && def?.workTicket && !proj && <Btn s onClick={() => openTicket(def.workTicket.id)}>Ticket {def.workTicket.ticketNumber || 'openen'}</Btn>}
              {x.k === 'definitief' && lever && <Btn s onClick={() => openTicket(lever.id)}>Hardware: ticket {lever.ticketNumber || 'openen'}</Btn>}
              {x.k === 'project' && o.project && onProject && <Btn s onClick={() => onProject(o.project.id)}>Project openen</Btn>}
              {x.klaar && corrigeer[x.k] && <button type="button" className="linkknop" style={{ fontSize: 12, opacity: 0.75 }} onClick={corrigeer[x.k][1]}>{corrigeer[x.k][0]}</button>}
            </span>
          </div>))}
      </div>
    </div>);
}

// ---------------------------------------------------------------- prospect wordt klant (na akkoord)
export function prospectWordtKlant(o) {
  return openModal((close) => <KlantWorden o={o} close={close} />, { wide: true });
}

function KlantWorden({ o, close }) {
  const [d, setD] = useState(null);
  const [rmm, setRmm] = useState(null);
  const [px, setPx] = useState(null);
  const [x, setX] = useState({ rmm: true, pax8: true });
  const [v, setV] = useState({});
  const [klaar, setKlaar] = useState(null);
  useEffect(() => {
    api('bd.detail', { id: o.companyId }, { quiet: true }).then((r) => {
      setD(r);
      const c = r.company || {};
      const p = (r.contacts || []).find((k) => k.primary && k.active) || (r.contacts || []).find((k) => k.active) || {};
      setV({ street: c.address1 || '', postalCode: c.postalCode || '', city: c.city || '', phone: c.phone || '', web: c.webAddress || '',
        firstName: p.firstName || '', lastName: p.lastName || '', email: p.emailAddress || '', cphone: p.mobilePhone || p.phone || c.phone || '' });
    }).catch((e) => setD({ error: e.message }));
    api('rmm.status', {}, { quiet: true }).then((s) => setRmm(!!s.configured)).catch(() => setRmm(false));
    api('px.inkoop.bedrijf.stand', {}, { quiet: true }).then((s) => setPx(!!s.allowed)).catch(() => setPx(false));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const pxMist = [['street', 'adres'], ['postalCode', 'postcode'], ['city', 'plaats'], ['phone', 'telefoon'], ['firstName', 'voornaam'], ['lastName', 'achternaam'], ['email', 'e-mail'], ['cphone', 'telefoon contactpersoon']]
    .filter(([k]) => !String(v[k] || '').trim()).map(([, l]) => l);
  const metPx = x.pax8 && px;
  const start = async () => {
    const uit = [];
    if (!await act('sa.klant.activeren', { companyId: o.companyId, company: o.company, opportunityId: o.id }, { msg: 'Klant maken in Autotask...' })) return;
    uit.push({ ok: true, t: `${o.company} is nu klant (Customer) in Autotask` });
    if (x.rmm && rmm) {
      const s = await act('rmm.site.nieuw', { name: o.company, description: o.title }, { msg: 'Site aanmaken in Datto RMM...' });
      uit.push(s ? { ok: true, t: `Site ${s.site.name} ${s.exists ? 'bestond al' : 'aangemaakt'} in Datto RMM` } : { ok: false, t: 'Site in Datto RMM niet aangemaakt (zie melding); kan later via het bedrijfsvenster' });
    }
    if (metPx) {
      const p = await act('px.inkoop.bedrijf.nieuw', { autotaskCompanyId: o.companyId, company: { name: o.company, street: v.street, postalCode: v.postalCode, city: v.city, country: 'NL', phone: v.phone, website: v.web },
        contact: { firstName: v.firstName, lastName: v.lastName, email: v.email, phone: v.cphone } }, { msg: 'Bedrijf aanmaken in Pax8...' });
      uit.push(p ? { ok: true, t: `Bedrijf ${p.name} aangemaakt in Pax8` } : { ok: false, t: 'Bedrijf niet aangemaakt in Pax8 (zie melding); kan later via het bedrijfsvenster > Pax8' });
    }
    setKlaar(uit);
  };
  if (klaar) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />{o.company} is klant</h3>
        <div className="list">{klaar.map((r, i) => <div key={i} className="li">{r.ok ? <CheckCircle2 size={15} color="var(--gr)" /> : <Building2 size={15} color="var(--or)" />}<span className="m">{r.t}</span></div>)}</div>
        <div className="hint"><b>Volgende stap:</b> het contract of de opdracht in Autotask maken volgens de offerte.</div>
        <div className="foot"><button className="btn p" onClick={() => close(true)}>Verder</button></div>
      </>);
  }
  const veld = (k, l, w = 200, type = 'text') => <div><label className="f">{l}</label><input type={type} value={v[k] || ''} onChange={z(k)} style={{ width: w }} className={metPx && !String(v[k] || '').trim() ? 'veld-leeg' : ''} /></div>;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><UserPlus size={18} />Prospect wordt klant: {o.company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>De klant ging akkoord. De app zet het bedrijf in Autotask op <b>Customer</b> en regelt meteen wat nodig is om te leveren.</div>
      {!d ? <Loading text="Bedrijfsgegevens ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked readOnly /><span><b>Klant (Customer) in Autotask</b></span></label>
        <label className="chk"><input type="checkbox" checked={x.rmm && !!rmm} disabled={!rmm} onChange={(e) => setX({ ...x, rmm: e.target.checked })} />
          <span><b>Site aanmaken in Datto RMM</b>{rmm === false && <span className="hint" style={{ margin: 0 }}> (Datto RMM is niet gekoppeld)</span>}</span></label>
        <label className="chk"><input type="checkbox" checked={!!metPx} disabled={!px} onChange={(e) => setX({ ...x, pax8: e.target.checked })} />
          <span><b>Bedrijf aanmaken in Pax8</b> <span className="hint" style={{ margin: 0 }}>(nodig om licenties te bestellen; de contactpersoon wordt Admin, Billing en Technical)</span></span></label>
        {metPx && <>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>{veld('street', 'Adres', 240)}{veld('postalCode', 'Postcode', 110)}{veld('city', 'Plaats', 180)}{veld('phone', 'Telefoon bedrijf', 160)}</div>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>{veld('firstName', 'Voornaam contact', 150)}{veld('lastName', 'Achternaam', 170)}{veld('email', 'E-mail', 230, 'email')}{veld('cphone', 'Telefoon', 150)}</div>
          {pxMist.length > 0 && <div className="px-eis"><b>Nog nodig voor Pax8:</b> {pxMist.join(', ')}. Of zet het vinkje uit en maak het bedrijf later aan.</div>}
        </>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!d || d.error || (metPx && pxMist.length > 0)} onClick={start}>Klant maken</button></div>
    </>);
}

// ---------------------------------------------------------------- nieuw verkooptraject (wizard)
export function nieuwTraject() {
  return openModal((close) => <NieuwTraject close={close} />, { wide: true });
}

const STAPPEN_NT = [['klant', 'Klant'], ['wat', 'Wat verkoop je?'], ['kans', 'Kans'], ['plan', 'Zo gaat het verder']];

function NieuwTraject({ close }) {
  const [stap, setStap] = useState('klant');
  const [soortKlant, setSoortKlant] = useState('');   // bestaand | nieuw
  const [klant, setKlant] = useState(null);   // {id, name, prospect}
  const [zoek, setZoek] = useState('');
  const [bedr, setBedr] = useState([]);
  const [contacten, setContacten] = useState([]);
  const [soort, setSoort] = useState('');
  const [los, setLos] = useState(null);   // lopende offerte van deze klant zonder kans: wordt onderdeel van dit traject
  const morgen30 = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
  const [v, setV] = useState({ title: '', contactId: '', close: morgen30, probability: 50, description: '' });
  const t = useRef(null);
  useEffect(() => {
    clearTimeout(t.current);
    if (zoek.trim().length < 2) { setBedr([]); return undefined; }
    t.current = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => setBedr(r.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(t.current);
  }, [zoek]);
  useEffect(() => {
    if (!klant || !heeftKlant(klant.id) || klant.contact) return;
    api('at.contacten', { companyId: klant.id, fresh: true }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => {});
  }, [klant?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  // Bestaande klant: ligt er al een offerte zonder kans (bijv. gemaakt met de oude losse Offerte-knop)? Die neemt de kans vanzelf over.
  useEffect(() => {
    setLos(null);
    if (!klant || klant.prospect || !heeftKlant(klant.id)) return;
    api('sa.docs.lees', { companyId: klant.id }, { quiet: true }).then((x) => {
      const off = x?.data?.offerte || {};
      if (!(off.regels || []).some((r) => String(r.naam || '').trim()) || off.contract || x?.signed?.offerte) return;
      const sr = isKlus(off) ? 'klus' : 'contract';
      setLos({ nummer: off.nummer || '', titel: off.titel || '', soort: sr, regels: (off.regels || []).filter((r) => String(r.naam || '').trim()).length });
      setSoort((w) => w || sr);
      setV((w) => (w.title.trim() ? w : { ...w, title: off.titel ? `${off.titel} ${klant.name}`.trim() : w.title }));
    }).catch(() => {});
  }, [klant?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = (s) => { setSoort(s); if (!v.title.trim() || /^(Servicecontract|Eenmalige opdracht) /.test(v.title)) setV({ ...v, title: `${s === 'klus' ? 'Eenmalige opdracht' : 'Servicecontract'} ${klant?.name || ''}`.trim() }); };
  const nr = STAPPEN_NT.findIndex(([k]) => k === stap);
  const ok = { klant: !!klant, wat: !!soort, kans: v.title.trim().length >= 3, plan: true };
  const plan = soort ? trajectStappen({ o: { prospect: !!klant?.prospect }, s: null, soort, nieuw: !!klant?.prospect }).stappen : [];
  const maak = async () => {
    const r = await act('sa.opslaan', { title: v.title.trim(), companyId: klant.id, contactId: v.contactId ? +v.contactId : (klant.contact?.id || null), probability: Number(v.probability || 0),
      close: v.close || null, description: v.description, onetime: 0 }, { msg: 'Kans aanmaken in Autotask...' });
    if (r) { toast('Kans aangemaakt. Nu de offerte.', 'g'); close({ id: r.id, soort, companyId: klant.id, company: klant.name }); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Receipt size={18} />Nieuw verkooptraject</h3>
      <div className="sa-stappen" style={{ margin: '0 0 10px' }}>
        {STAPPEN_NT.map(([k, l], i) => <div key={k} className={'sa-stap' + (i < nr ? ' klaar' : i === nr ? ' nu' : '')}><span className="nr">{i < nr ? <CheckCircle2 size={14} /> : i + 1}</span>{l}</div>)}
      </div>

      {stap === 'klant' && <>
        {!klant && <div className="sm-pakketten">
          <button type="button" className={`sm-pakket${soortKlant === 'bestaand' ? ' on' : ''}`} onClick={() => setSoortKlant('bestaand')}><b>Bestaande klant</b><span>Staat al in Autotask (uitbreiding, nieuw contract, hardware of werk).</span></button>
          <button type="button" className={`sm-pakket${soortKlant === 'nieuw' ? ' on' : ''}`} onClick={() => setSoortKlant('nieuw')}><b>Nieuwe klant</b><span>Komt als prospect in Autotask. Pas na akkoord wordt het een klant met Datto RMM-site en Pax8-bedrijf.</span></button>
        </div>}
        {klant ? <div className="card" style={{ padding: 10, marginTop: 8, display: 'flex', gap: 8, alignItems: 'center' }}>
          <Building2 size={16} /><b>{klant.name}</b>{klant.prospect && <Chip k="o">prospect</Chip>}
          <button type="button" className="linkknop" style={{ marginLeft: 'auto' }} onClick={() => { setKlant(null); setContacten([]); }}>andere klant</button></div>
          : soortKlant === 'bestaand' ? <div style={{ marginTop: 10 }}>
            <div className="ts-zoek"><Search size={14} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Zoek de klant in Autotask..." /></div>
            <div style={{ display: 'grid', gap: 4, marginTop: 6 }}>{bedr.map((b) => <button key={b.id} type="button" className="ts-proj" onClick={() => setKlant({ id: b.id, name: b.name })}><b>{b.name}</b></button>)}</div>
          </div>
          : soortKlant === 'nieuw' ? <div className="card" style={{ padding: 12, marginTop: 8 }}><NieuweKlant naam={zoek} prospect vervolgKeuze={false} close={async (r) => {
            if (!r) { setSoortKlant(''); return; }
            const x = await nieuweKlantMaken({ ...r, prospect: true });
            if (x) { setKlant({ id: x.company.id, name: x.company.name, prospect: x.prospect !== false, contact: x.contact }); setContacten([{ id: x.contact.id, name: x.contact.name }]); setV((w) => ({ ...w, contactId: x.contact.id || '' })); }
          }} /></div> : null}
      </>}

      {los && <Msg kind="info"><b>Er ligt al een offerte voor {klant?.name}</b>{los.nummer ? ` (${los.nummer}${los.titel ? `, ${los.titel}` : ''})` : ''} met {los.regels} regel(s), nog zonder kans. Die wordt de offerte van dit traject, met alle eerdere versies; je kunt hem daarna corrigeren of opnieuw maken.</Msg>}
      {stap === 'wat' && <>
        <div className="hint" style={{ marginTop: 0 }}>Dit bepaalt de offerte en alles wat na akkoord gebeurt.</div>
        <div className="sm-pakketten">
          {['contract', 'klus'].map((k) => <button key={k} type="button" className={`sm-pakket${soort === k ? ' on' : ''}`} onClick={() => kies(k)}><b>{SOORT[k].l}</b><span>{SOORT[k].k}</span></button>)}
        </div>
        {!klant?.prospect && <div className="card" style={{ padding: '8px 12px', marginTop: 10 }}>
          <b style={{ fontSize: 13 }}>Geen offerte nodig?</b>
          <div className="hint" style={{ margin: '2px 0 6px' }}>Is de klant al akkoord (bijv. één nieuwe pc met installatie)? Maak dan direct een vaste prijs-ticket. Een licentie erbij of eraf voor een bestaande klant gaat via een ticket &gt; Licentie, niet via sales.</div>
          <Btn s icon={Receipt} onClick={() => { close(null); vastePrijsTicket({ id: klant.id, name: klant.name, contactId: v.contactId || klant.contact?.id || '' }); }}>Vaste prijs-ticket maken</Btn>
        </div>}
      </>}

      {stap === 'kans' && <>
        <label className="f">Titel (wat wordt er verkocht?)</label>
        <input autoFocus value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} style={{ width: '100%' }} />
        <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          {contacten.length > 0 && <div><label className="f">Contactpersoon</label><select value={v.contactId || ''} onChange={(e) => setV({ ...v, contactId: e.target.value })} style={{ width: 'auto', minWidth: 240 }}>
            <option value="">Geen</option>{contacten.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>}
          <div><label className="f">Verwachte afsluitdatum</label><input type="date" value={v.close} onChange={(e) => setV({ ...v, close: e.target.value })} style={{ width: 170 }} /></div>
          <div><label className="f">Slagingskans (%)</label><input type="number" min={0} max={100} value={v.probability} onChange={(e) => setV({ ...v, probability: e.target.value })} style={{ width: 110 }} /></div>
        </div>
        <label className="f">Aanlevering voor de uitvoering (wat is er afgesproken, wensen, contactmomenten)</label>
        <textarea rows={4} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} placeholder="Wordt de omschrijving van het werkticket of project." />
        <div className="hint">Het bedrag van de kans volgt uit de offerte; dat vul je hier niet in.</div>
      </>}

      {stap === 'plan' && <>
        <div className="hint" style={{ marginTop: 0 }}><b>{klant?.name}</b> · {SOORT[soort]?.l} · {klant?.prospect ? 'nieuwe klant (prospect)' : 'bestaande klant'}. Zo verloopt dit traject; op de kanspagina zie je steeds de volgende stap.</div>
        <div className="sa-trajectlijst">{plan.map((x, i) => <div key={x.k} className={`sa-tstap${i === 0 ? ' klaar' : i === 1 ? ' nu' : ''}`}>
          <span className="nr">{i === 0 ? <CheckCircle2 size={14} /> : i + 1}</span><span className="m"><b>{x.l}</b>{x.opt && <span className="hint" style={{ margin: '0 0 0 6px' }}>optioneel</span>}<small>{x.t}</small></span></div>)}</div>
      </>}

      <div className="foot">
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        {nr > 0 && <Btn onClick={() => setStap(STAPPEN_NT[nr - 1][0])}>Vorige</Btn>}
        {stap !== 'plan' ? <button className="btn p" disabled={!ok[stap]} onClick={() => setStap(STAPPEN_NT[nr + 1][0])}>Volgende: {STAPPEN_NT[nr + 1][1]}</button>
          : <button className="btn p" onClick={maak}>{los ? 'Kans aanmaken en de offerte openen' : 'Kans aanmaken en offerte maken'}</button>}
      </div>
    </>);
}

