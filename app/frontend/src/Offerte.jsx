// Offerte van een kans: de stand (offerteStand), de kaart op de kanspagina en 'definitief terugdraaien'.
// Maken en versturen staat sinds v2.141 in OfferteMaken.jsx (één scherm), verwerken na akkoord in Akkoord.jsx (alles in één keer).
// De offerte is een document van dezelfde soort als de contractdocumenten (sa.docs.*, document 'offerte'): de gegevens staan in data.offerte,
// PDF/Word maken, bijlage bij de kans, Signify of e-mail en 'akkoord' (getekend) werken hetzelfde.
import { useState } from 'react';
import { CheckCircle2, Receipt } from 'lucide-react';
import { act } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip } from './ui.jsx';
import { openTicket } from './store.jsx';
import { DocStatus } from './ContractDocs.jsx';
import { isKlus, klusRegels, offerteTotalen } from './OfferteRegels.jsx';
import { offerteMaken } from './OfferteMaken.jsx';

const eur = (n) => `€ ${Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const datumNl = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');
const totaalTekst = (t) => [t.eenmalig && `${eur(t.eenmalig)} eenmalig`, t.maand && `${eur(t.maand)} p/m`, t.jaar && `${eur(t.jaar)} per jaar`].filter(Boolean).join(' · ') || 'nog geen bedragen';

// Stand van de offerte in één woord (uit de gegevens van sa.docs.lees)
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
        <Btn s style={{ marginLeft: 'auto' }} onClick={open}>{['geen', ''].includes(st.k) ? 'Offerte maken' : 'Offerte openen'}</Btn>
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
          {!['geen', 'concept', ''].includes(st.k) && <div style={{ marginTop: 6 }}>
            <DocStatus companyId={o.companyId} company={o.company} opportunityId={o.id} staat={s.docState || {}} docs={['offerte']} namen={{ offerte: 'Offerte' }} herlaad={herlaad} aanvullen={offerteMaken} compact />
          </div>}
          {st.k === 'akkoord' && !off.contract && <div className="btns" style={{ marginTop: 6 }}><Btn s onClick={() => akkoord(false)} title="Daarna kun je de offerte aanpassen en opnieuw versturen">Akkoord weghalen</Btn></div>}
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
