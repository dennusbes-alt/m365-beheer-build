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
import { OfferteRegels, isKlus, offerteTotalen } from './OfferteRegels.jsx';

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

export function offerteMaken({ companyId, company, opportunityId }) {
  return openModal((close) => <OfferteVenster companyId={companyId} company={company} opportunityId={opportunityId} close={close} />, { xl: true });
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
  const t = offerteTotalen(off.regels);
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
                {off.contract.workTicket && <> · werkticket <a href="#" onClick={(e) => { e.preventDefault(); openTicket(off.contract.workTicket.id); }}>{off.contract.workTicket.ticketNumber || off.contract.workTicket.title}</a></>}
                {off.contract.deliveryTicket && <> · leverticket <a href="#" onClick={(e) => { e.preventDefault(); openTicket(off.contract.deliveryTicket.id); }}>{off.contract.deliveryTicket.ticketNumber || off.contract.deliveryTicket.title}</a></>}</div>
              : <div>Contract in Autotask: <b>{(off.contract.contracts || []).map((x) => x.name).join(', ')}</b> · op Ready to Invoice voor Exact</div>}
            {(off.contract.errors || []).length > 0 && <Msg kind="warn">Controleer in Autotask: {off.contract.errors.join('; ')}</Msg>}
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

// ---------------------------------------------------------------- definitief maken: contract in Autotask
export function offerteDefinitief({ o, s }) {
  return openModal((close) => <DefinitiefOfferte o={o} s={s} close={close} />);
}

function DefinitiefOfferte({ o, s, close }) {
  const off = s?.data?.offerte || {};
  if (isKlus(off)) return <DefinitiefKlus o={o} s={s} close={close} />;
  return <DefinitiefContract o={o} s={s} close={close} />;
}

// v2.122.11: eenmalige klus: geen contract met looptijd of verlenging. Werk = vaste prijs + werkticket; hardware = bestellijst + leverticket.
function DefinitiefKlus({ o, s, close }) {
  const off = s?.data?.offerte || {};
  const regels = (off.regels || []).filter((r) => String(r.naam || '').trim());
  const bedrag = (r) => (Number(r.prijs) || 0) * (Number(r.aantal) || 0);
  const hw = regels.filter((r) => String(r.code || '').toUpperCase().startsWith('P'));
  const werk = regels.filter((r) => !String(r.code || '').toUpperCase().startsWith('P'));
  const [start, setStart] = useState(String(off.uitvoerdatum || new Date().toISOString()).slice(0, 10));
  const [won, setWon] = useState(!!o.id && !o.final);
  const [uit, setUit] = useState(null);
  const maak = async () => {
    const r = await act('sa.offerte.definitief', { companyId: o.companyId, opportunityId: o.id || null, kind: 'klus', start, won }, { msg: 'Opdracht verwerken in Autotask...' });
    if (r) { setUit(r); toast('Opdracht verwerkt in Autotask.', r.errors?.length ? 'o' : 'g'); }
  };
  if (uit) {
    const c = uit.contract || {};
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Opdracht definitief: {o.company}</h3>
        <div className="list">
          {(c.contracts || []).map((x) => <div key={x.id} className="li"><FileText size={15} /><span className="m"><b>{x.name}</b><div className="hint" style={{ margin: 0 }}>Vaste prijs (eenmalig), geen looptijd en niet het standaardcontract</div></span></div>)}
          {c.workTicket && <div className="li" onClick={() => openTicket(c.workTicket.id)}><FileText size={15} /><span className="m"><b>{c.workTicket.ticketNumber} {c.workTicket.title}</b><div className="hint" style={{ margin: 0 }}>Werkticket in de L1-queue; uren hierop vallen onder de vaste prijs</div></span></div>}
          {c.deliveryTicket && <div className="li" onClick={() => openTicket(c.deliveryTicket.id)}><FileText size={15} /><span className="m"><b>{c.deliveryTicket.ticketNumber} {c.deliveryTicket.title}</b><div className="hint" style={{ margin: 0 }}>Leverticket: hardware komt hierop bij binnenkomst</div></span></div>}
        </div>
        {uit.ordered > 0 && <Msg kind="info">{uit.ordered} hardwareproduct(en) staan op de bestellijst in Voorraad, gekoppeld aan deze offerte.</Msg>}
        {(uit.errors || []).length > 0 && <Msg kind="warn">Controleer in Autotask: {uit.errors.join('; ')}</Msg>}
        <div className="foot"><button className="btn p" onClick={() => close(uit)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3>Opdracht definitief maken: {o.company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Dit is een <b>eenmalige klus</b> ({off.nummer || 'offerte'}): er komt geen contract met een looptijd of verlenging, en het standaardcontract van de klant blijft zoals het is.</div>
      <div className="list" style={{ margin: '8px 0' }}>
        <div className="li"><Receipt size={15} /><span className="m"><b>Werk en eenmalige kosten: {eur(werk.reduce((a, r) => a + bedrag(r), 0))}</b>
          <div className="hint" style={{ margin: 0 }}>{werk.length ? `Vaste prijs-opdracht in Autotask met een werkticket (${werk.map((r) => r.naam).join(', ')})` : 'Geen werk in de offerte'}</div></span></div>
        <div className="li"><Receipt size={15} /><span className="m"><b>Hardware: {eur(hw.reduce((a, r) => a + bedrag(r), 0))}</b>
          <div className="hint" style={{ margin: 0 }}>{hw.length ? `Op de bestellijst met een leverticket; gefactureerd bij levering (${hw.map((r) => `${r.aantal}x ${r.naam}`).join(', ')})` : 'Geen hardware in de offerte'}</div></span></div>
      </div>
      <div><label className="f">Gewenste uitvoering</label><input type="date" value={start} onChange={(e) => setStart(e.target.value)} style={{ width: 160 }} /></div>
      {o.id && !o.final && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={won} onChange={(e) => setWon(e.target.checked)} />Kans op gewonnen (definitief) zetten</label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={maak}>Opdracht verwerken in Autotask</button></div>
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
  const maak = async () => {
    const r = await act('sa.offerte.definitief', { companyId: o.companyId, opportunityId: o.id || null, kind, start, months: maanden, default: std, won }, { msg: 'Contract maken in Autotask...' });
    if (r) { setUit(r); toast(`Contract gemaakt: ${(r.contract.contracts || []).map((x) => x.name).join(', ')}.`, r.errors?.length ? 'o' : 'g'); }
  };
  if (uit) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Offerte definitief: {o.company}</h3>
        <div className="list">{(uit.contract.contracts || []).map((x) => <div key={x.id} className="li"><FileText size={15} /><span className="m"><b>{x.name}</b>
          <div className="hint" style={{ margin: 0 }}>{x.kind === 'full' ? 'Full Service (Recurring Service), standaardcontract' : x.kind === 'tm' ? 'Time & Materials (uurtje factuurtje)' : 'Losse diensten (Recurring Service)'}</div></span></div>)}</div>
        <div className="hint">Het nieuwe contract staat op Ready to Invoice: Facturatie &gt; Abonnementswijzigingen om in Exact te verwerken.{uit.won ? ' De kans staat op gewonnen.' : ''}</div>
        {uit.ordered > 0 && <Msg kind="info">{uit.ordered} hardwareproduct(en) uit de offerte staan op de bestellijst in Voorraad, gekoppeld aan deze offerte en klant. Pakbonnen, verzendmails en binnenkomst komen daar vanzelf bij; koppel ze in Voorraad aan het project of de projecttaak (bijv. de oplevering).</Msg>}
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
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={maak}>Contract maken in Autotask</button></div>
    </>);
}

// ---------------------------------------------------------------- venster
function OfferteVenster({ companyId, company, opportunityId, close }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  const [vorm, setVorm] = useState(['pdf', 'docx']);
  const [klaar, setKlaar] = useState(null);
  const [stap, setStap] = useState('');
  const [sign, setSign] = useState(null);
  const [samenDocs, setSamenDocs] = useState(false);   // offerte + NDA, verwerkersovereenkomst en SLA in één envelop / e-mail
  const bewaard = useRef('');
  const huidig = useRef(null);
  useEffect(() => { signifyStatus().then(setSign); }, []);
  useEffect(() => {
    api('sa.docs.lees', { companyId, opportunityId }).then((x) => {
      setS(x); bewaard.current = JSON.stringify(x.data);
      // eenmalige klus zonder expliciete keuze (bijv. een offerte van voor v2.122.11): vastleggen en alles eenmalig (geen 'per maand' meer)
      const of = x.data?.offerte;
      setV(of && !of.soort && isKlus(of) ? { ...x.data, offerte: { ...of, soort: 'klus', verlengen: false, regels: (of.regels || []).map((r) => ({ ...r, periode: 'eenmalig' })) } } : x.data);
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
  const zetSoort = (soort) => setV({ ...v, offerte: { ...o, soort, ...(soort === 'klus' ? { verlengen: false, regels: (o.regels || []).map((r) => ({ ...r, periode: 'eenmalig' })) } : { verlengen: o.verlengen ?? true }) } });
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
  const verstuurDocs = samenDocs ? ['offerte', 'nda', 'vwo', 'sla'] : ['offerte'];
  const docsMist = samenDocs ? (s.missing || []).filter((m) => (m.docs || []).some((d) => d !== 'offerte') && !(m.docs || []).includes('offerte')).map((m) => m.label) : [];
  const bewaar = async () => {
    const r = await act('sa.docs.opslaan', { companyId, opportunityId, data: v }, { msg: 'Offerte opslaan...' });
    if (r) { bewaard.current = JSON.stringify(v); setS({ ...s, missing: r.missing, saved: true }); }
    return !!r;
  };
  const maken = async (concept) => {
    const r = await act('sa.docs.maken', { companyId, opportunityId, data: v, docs: ['offerte'], formats: vorm, attach: true, concept: !!concept }, { msg: 'Offerte maken...' });
    if (r) { bewaard.current = JSON.stringify(v); setKlaar(r); toast(r.concept ? 'Concept van de offerte gemaakt.' : 'Offerte gemaakt.', 'g'); }
  };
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

  return (
    <div data-geen-concept>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Receipt size={18} />Offerte voor {company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Wat je hier invult wordt bij de klant bewaard (ook als je het venster sluit). Na akkoord volgen de contractdocumenten.</div>

      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <b style={{ color: 'var(--navy)' }}>Aan</b>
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
      </div>

      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <b style={{ color: 'var(--navy)' }}>Offerte</b>
        <div className="sm-pakketten" style={{ margin: '6px 0 8px' }}>
          <button type="button" className={`sm-pakket${klus ? ' on' : ''}`} onClick={() => zetSoort('klus')}>
            <b>Eenmalige klus</b><span>Producten, hardware, werk of inrichting (bijv. wifi, router, pc): eenmalig, geen looptijd of verlenging</span></button>
          <button type="button" className={`sm-pakket${!klus ? ' on' : ''}`} onClick={() => zetSoort('contract')}>
            <b>Doorlopend contract</b><span>Beheerpakket, licenties en abonnementen: maandelijks, met looptijd en verlenging</span></button>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {fld('Titel', o.titel, zo('titel'), { w: 240, flex: 1 })}
          {fld('Offertenummer', o.nummer, zo('nummer'), { w: 160 })}
          {fld('Datum', v.documentdatum, z('documentdatum'), { type: 'date', w: 140 })}
          {fld('Geldig (dagen)', o.geldigDagen, zo('geldigDagen'), { type: 'number', w: 100 })}
          {klus ? fld('Gewenste uitvoering', o.uitvoerdatum, zo('uitvoerdatum'), { type: 'date', w: 150 })
            : <>{fld('Looptijd (maanden)', o.looptijdMaanden, zo('looptijdMaanden'), { type: 'number', w: 120 })}
              {fld('Gewenste ingangsdatum', v.ingangsdatum, z('ingangsdatum'), { type: 'date', w: 150 })}</>}
        </div>
        {klus ? <div className="hint" style={{ margin: '6px 0 0' }}>Eenmalige klus: geen looptijd, ingangsdatum of verlenging. Alle regels zijn eenmalig; hardware wordt na akkoord besteld, het werk komt als vaste prijs op een werkticket.</div>
          : <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 6 }}><input type="checkbox" checked={o.verlengen !== false} onChange={(e) => zo('verlengen')(e.target.checked)} />Na de looptijd stilzwijgend verlengen</label>}
        <label className="f">Inleiding (leeg = standaardtekst)</label>
        <textarea rows={3} value={o.intro || ''} onChange={(e) => zo('intro')(e.target.value)} style={{ width: '100%' }} placeholder="Bedankt voor het prettige gesprek ..." />
      </div>

      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <b style={{ color: 'var(--navy)' }}>Producten, diensten en arbeid</b>
        <OfferteRegels v={v} setV={setV} />
      </div>

      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 260 }}><label className="f">Wat is inbegrepen (één per regel)</label>
            <textarea rows={5} value={(o.inbegrepen || []).join('\n')} onChange={(e) => zo('inbegrepen')(e.target.value.split('\n'))} style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 260 }}><label className="f">Toelichting / afspraken</label>
            <textarea rows={5} value={o.opmerkingen || ''} onChange={(e) => zo('opmerkingen')(e.target.value)} style={{ width: '100%' }} /></div>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
        <b>Bestanden:</b>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('pdf')} onChange={() => setVorm(vorm.includes('pdf') ? vorm.filter((x) => x !== 'pdf') : [...vorm, 'pdf'])} />PDF (om te versturen)</label>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('docx')} onChange={() => setVorm(vorm.includes('docx') ? vorm.filter((x) => x !== 'docx') : [...vorm, 'docx'])} />Word (om te bewerken)</label>
        <span className="hint" style={{ margin: 0 }}>De PDF komt ook als bijlage bij de {opportunityId ? 'kans' : 'klant'} in Autotask.</span>
      </div>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={samenDocs} onChange={(e) => setSamenDocs(e.target.checked)} />
        NDA, verwerkersovereenkomst en SLA meesturen (één envelop in Signify / één e-mail: de klant tekent alles in één keer)</label>
      {samenDocs && docsMist.length > 0 && <Msg kind="warn"><b>Voor de contractdocumenten nog nodig:</b> {docsMist.join(', ')}. Vul dit aan via de contractdocumenten (kanspagina) of verstuur eerst alleen de offerte.</Msg>}
      {alles.length > 0 && <Msg kind="warn"><b>Nog nodig:</b> {alles.join(', ')}.{jMist.length > 0 && !s.canSettings ? ' De gegevens van Justdata vult de directie aan (Sales > Contractdocumenten).' : ''}</Msg>}
      <div className="foot" style={{ flexWrap: 'wrap' }}>
        <button className="btn" onClick={() => close(null)}>Sluiten</button>
        <Btn onClick={async () => { if (await bewaar()) toast('Offerte bewaard.', 'g'); }}>Opslaan</Btn>
        {alles.length > 0 && <Btn disabled={!vorm.length} onClick={() => maken(true)}>Als concept maken</Btn>}
        <Btn icon={Mail} disabled={alles.length > 0 || docsMist.length > 0} onClick={async () => { if (await bewaar()) setStap('mail'); }}>Per e-mail naar de klant</Btn>
        {sign?.configured && <Btn icon={FileSignature} disabled={alles.length > 0 || docsMist.length > 0} onClick={async () => { if (await bewaar()) setStap('signify'); }}>Via Signify laten tekenen</Btn>}
        <button className="btn p" disabled={alles.length > 0 || !vorm.length} onClick={() => maken(false)}>Offerte maken</button>
      </div>
    </div>);
}
