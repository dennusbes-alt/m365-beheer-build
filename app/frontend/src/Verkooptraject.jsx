// Alle stappen van een verkoop (tabblad 'Alle stappen' op de kanspagina): voor wie het hele verloop wil zien of iets wil corrigeren.
// De gewone weg is korter (v2.141): offerte maken en versturen in één scherm (OfferteMaken.jsx) en na akkoord alles in één keer (Akkoord.jsx).
// Elke stap is te corrigeren: offerte opnieuw maken of terugzetten, akkoord weghalen, definitief terugdraaien.
import { CheckCircle2, ChevronRight, UserPlus } from 'lucide-react';
import { act } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { contractDocs } from './ContractDocs.jsx';
import { definitiefTerug, offerteStand } from './Offerte.jsx';
import { offerteMaken } from './OfferteMaken.jsx';
import { TakenLijst, klantAkkoord, useKlantWorden, useTaken } from './Akkoord.jsx';
import { isKlus } from './OfferteRegels.jsx';
import { openTicket } from './store.jsx';

const heeftKlant = (id) => id !== null && id !== undefined && id !== '';
const SOORT = { contract: 'Doorlopend contract', klus: 'Eenmalige opdracht' };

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
        : 'Vul in wat je levert; de app ziet zelf of het een eenmalige opdracht of een doorlopend contract is.' },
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
    definitief: async () => { if (await klantAkkoord({ o, s, onProject })) { herlaad(); onOpslaan?.(); } },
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
        <b style={{ color: 'var(--navy)' }}>Alle stappen</b>
        {soort ? <Chip k={soort === 'klus' ? 'b' : 'g'}>{SOORT[soort]}</Chip> : <Chip k="o">soort nog niet gekozen</Chip>}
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
  const kw = useKlantWorden(o, true);
  const t = useTaken();
  const klaar = t.begonnen && !t.loopt;
  const fouten = klaar && kw.taken.some((x) => t.stand[x.k]?.st !== 'ok');
  return (
    <div data-geen-concept>
      <h3 className="so-kop"><UserPlus size={18} />Van prospect naar klant: {o.company}</h3>
      {t.begonnen ? <TakenLijst taken={kw.taken} stand={t.stand} /> : <>
        <div className="hint" style={{ marginTop: 0 }}>Het bedrijf wordt klant in Autotask. Vink aan wat meteen mee moet.</div>
        <div className="so-in">{kw.blok}</div></>}
      <div className="foot">
        {!t.begonnen && <button className="btn" onClick={() => close(null)}>Annuleren</button>}
        {(!t.begonnen || fouten) && <Btn v="p" disabled={!kw.klaar || t.loopt} onClick={() => t.start(kw.taken)}>{fouten ? 'Opnieuw proberen' : 'Klant maken'}</Btn>}
        {t.begonnen && <button className={`btn${fouten ? '' : ' p'}`} disabled={t.loopt} onClick={() => close(t.stand.klant?.st === 'ok')}>{fouten ? 'Sluiten' : 'Klaar'}</button>}
      </div>
    </div>);
}
