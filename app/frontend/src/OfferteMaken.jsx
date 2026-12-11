// v2.141: offerte maken en versturen in één scherm (was: 4 stappen verkooptraject + 5 stappen offerte + een verzendvenster).
// Links vul je in (voor wie, wat lever je, afspraken, bericht), rechts zie je meteen wat de klant krijgt en wat er nog mist; onderaan één knop Versturen.
// - Soort (eenmalige opdracht of doorlopend contract) volgt uit de regels (afgeleideSoort); met de hand kiezen kan altijd (o.soortAuto = afgeleid).
// - De kans in Autotask komt er vanzelf bij het eerste opslaan of versturen (offerteNieuw); het bedrag van de kans volgt de offerte (sa.kans.bedrag).
// - Sluiten bewaart altijd wat je invulde. De gegevens zelf staan in sa.docs.* (document 'offerte'), zoals voorheen.
import { useEffect, useRef, useState } from 'react';
import { AlertCircle, Building2, CheckCircle2, ChevronDown, ChevronRight, FileSignature, FileText, FolderOpen, History, Mail, Receipt, Search, Send, UserPlus } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading } from './ui.jsx';
import { BERICHT_MAX, ContactKeuze, KlantBericht, berichtTekst, contactVoorstel, signifyStatus } from './Signify.jsx';
import { OfferteRegels, eur, groepVan, isKlus, klusAbo, klusRegels, naarKlus, offerteTotalen, productVan } from './OfferteRegels.jsx';
import { NieuweKlant, nieuweKlantMaken } from './Sales.jsx';

const datumNl = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');
const leeg = (w) => w === undefined || w === null || String(w).trim() === '';
const MAIL = /^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$/i;
const letter = (r) => String(r.code || '').slice(0, 1).toUpperCase();
const DOCNAMEN = { offerte: 'Offerte', nda: 'Geheimhoudingsovereenkomst (NDA)', vwo: 'Verwerkersovereenkomst', sla: 'Service Level Agreement (SLA)' };
export const totaalTekst = (t) => [t.eenmalig && `${eur(t.eenmalig)} eenmalig`, t.maand && `${eur(t.maand)} per maand`, t.jaar && `${eur(t.jaar)} per jaar`].filter(Boolean).join(' + ');

export function offerteMaken({ companyId, company, opportunityId, soort }) {
  return openModal((close) => <OfferteScherm companyId={companyId} company={company} opportunityId={opportunityId} soort={soort} close={close} />, { xl: true });
}

// Nieuwe offerte: klant kiezen en meteen door in hetzelfde scherm
export function offerteNieuw(klant) {
  return openModal((close) => <OfferteNieuw klant={klant} close={close} />, { xl: true });
}

/** Welke soort hoort bij deze regels? Pakket = contract. Alleen eenmalig = opdracht. Doorlopend naast hardware of werk: bij een bestaande klant een
 *  eenmalige opdracht (het abonnement komt op zijn standaardcontract), bij een nieuwe klant een contract. Twijfel = contract, want in een
 *  eenmalige opdracht zou een gewone regel 'per maand' eenmalig worden. */
export function afgeleideSoort(regels, nieuweKlant) {
  const r = (regels || []).filter((x) => !leeg(x.naam));
  if (!r.length) return 'klus';
  if (r.some((x) => ['B', 'V', 'E'].includes(letter(x)))) return 'contract';
  const door = r.filter((x) => ['maand', 'jaar'].includes(x.periode || 'maand') && letter(x) !== 'P' && letter(x) !== 'L');
  if (!door.length) return 'klus';
  if (door.length === r.length || nieuweKlant || door.some((x) => !['A', 'M', 'T', 'D'].includes(letter(x)))) return 'contract';
  return 'klus';
}

function soortZetten(o, soort, auto) {
  return { ...o, soort, soortAuto: !!auto, ...(soort === 'klus' ? { verlengen: false, regels: naarKlus(o.regels) }
    : { verlengen: o.soort === 'contract' && typeof o.verlengen === 'boolean' ? o.verlengen : undefined }) };
}

// ---------------------------------------------------------------- klant kiezen
function OfferteNieuw({ klant: vooraf, close }) {
  const [klant, setKlant] = useState(vooraf || null);   // {id, name, prospect}
  const [zoek, setZoek] = useState('');
  const [bedr, setBedr] = useState(null);
  const [nieuw, setNieuw] = useState(false);
  useEffect(() => {
    if (zoek.trim().length < 2) { setBedr(null); return undefined; }
    let oud = false;
    const t = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => !oud && setBedr(r.companies || [])).catch(() => !oud && setBedr([])), 250);
    return () => { oud = true; clearTimeout(t); };
  }, [zoek]);
  if (klant) return <OfferteScherm companyId={klant.id} company={klant.name} nieuweKlant={!!klant.prospect} andere={vooraf ? null : () => setKlant(null)} close={close} />;
  return (
    <div data-geen-concept>
      <h3 className="so-kop"><Receipt size={18} />Nieuwe offerte</h3>
      <div className="so-start">
        <b>Voor welke klant is de offerte?</b>
        {!nieuw && <>
          <div className="ts-zoek so-zoek"><Search size={16} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Typ de naam van de klant..." /></div>
          <div className="so-klanten">{(bedr || []).map((b) => <button key={b.id} type="button" onClick={() => setKlant({ id: b.id, name: b.name })}><Building2 size={15} /><b>{b.name}</b><ChevronRight size={15} /></button>)}</div>
          {bedr && !bedr.length && <div className="hint">Geen klant gevonden met deze naam.</div>}
          <div className="so-nieuweklant"><span>Staat de klant er nog niet in?</span><Btn icon={UserPlus} onClick={() => setNieuw(true)}>Nieuwe klant toevoegen</Btn></div>
        </>}
        {nieuw && <div className="card" style={{ padding: 14 }}><NieuweKlant naam={zoek} prospect vervolgKeuze={false} close={async (r) => {
          if (!r) { setNieuw(false); return; }
          const x = await nieuweKlantMaken({ ...r, prospect: true });
          if (x) setKlant({ id: x.company.id, name: x.company.name, prospect: true });
        }} /></div>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- het scherm
function OfferteScherm({ companyId, company, opportunityId, soort: soortVooraf, nieuweKlant, andere, close }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  const [kans, setKans] = useState(opportunityId || null);
  const kansRef = useRef(opportunityId || null);
  const [aan, setAan] = useState({ contactId: null, name: '', email: '', mobile: '' });
  const [via, setVia] = useState('');
  const [sign, setSign] = useState(null);
  const [jd, setJd] = useState(false);
  const [bericht, setBericht] = useState({ eigen: '', heel: null });
  const [mailStd, setMailStd] = useState('');
  const [samenDocs, setSamenDocs] = useState(false);
  const [word, setWord] = useState(false);
  const [open, setOpen] = useState({});
  const [voorstel, setVoorstel] = useState(null);   // regels uit het huidige pakket van de klant: aanbieden, niet ongevraagd invullen
  const [vraag, setVraag] = useState(null);
  const [klaar, setKlaar] = useState(null);
  const bewaard = useRef('');
  const huidig = useRef(null);
  const bezig = useRef(false);
  const vakken = { klant: useRef(null), regels: useRef(null), afspraken: useRef(null), bericht: useRef(null) };

  useEffect(() => {
    signifyStatus().then((r) => { setSign(r); setJd(!!r.settings?.justdataTekent); setVia((w) => w || (r.configured ? 'signify' : 'mail')); });
    api('sa.docs.lees', { companyId, opportunityId, nieuw: !opportunityId }).then((x) => {
      let o = { ...(x.data?.offerte || {}) };
      if (!x.saved) {
        const pakket = (o.regels || []).filter((r) => !leeg(r.naam));
        if (pakket.length) setVoorstel({ regels: o.regels, inbegrepen: o.inbegrepen, niveau: o.niveau, gebruikers: o.gebruikers, servers: o.servers });
        o = { ...o, regels: [], inbegrepen: [], titel: opportunityId ? o.titel : '' };
      }
      if (soortVooraf && !o.soort) o = soortZetten(o, soortVooraf, false);
      else if (!o.soort) o = soortZetten(o, isKlus(o) || !(o.regels || []).length ? 'klus' : 'contract', true);
      const data = { ...x.data, offerte: o };
      const c = contactVoorstel(data);
      setS(x); setV(data); huidig.current = data; bewaard.current = JSON.stringify(data);
      // Bericht dat nog niet verstuurd is, hoort bij het concept; na versturen begint een nieuw bericht leeg
      if (o.bericht && ['', 'geen', 'concept', 'gemaakt'].includes(x.docState?.offerte?.state || '')) setBericht({ eigen: '', heel: null, ...o.bericht });
      setAan({ contactId: c?.id || null, name: c?.naam || data.ondertekenaar || '', email: c?.email || o.email || '', mobile: '' });
    }).catch((e) => setFout(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  huidig.current = v;

  const gevuld = (w) => (w?.offerte?.regels || []).some((r) => !leeg(r.naam));
  // Kans in Autotask: komt er bij het eerste opslaan of versturen. Titel = de titel van de offerte.
  const zorgVoorKans = async (w, opts) => {
    if (kansRef.current) return kansRef.current;
    const t = offerteTotalen(isKlus(w.offerte) ? klusRegels(w.offerte.regels) : w.offerte.regels);
    const body = { title: titelVan(w.offerte, company).replace(/^Offerte\s+/i, '').replace(/^./, (x) => x.toUpperCase()), companyId, contactId: aan.contactId ? Number(aan.contactId) : null,
      probability: 50, onetime: t.eenmalig, description: '' };
    const r = opts?.quiet ? await api('sa.opslaan', body, opts).catch(() => null) : await act('sa.opslaan', body, { msg: 'Kans aanmaken in Autotask...' });
    if (r?.id) { kansRef.current = r.id; return r.id; }
    return null;
  };
  // Sluiten zonder op te slaan (Esc, Sluiten): wat je invulde blijft bewaard, ook bij een nieuwe offerte
  useEffect(() => () => {
    const w = huidig.current;
    if (!w || bezig.current || JSON.stringify(w) === bewaard.current || (!kansRef.current && !gevuld(w))) return;
    (async () => {
      const id = await zorgVoorKans(w, { quiet: true });
      const data = metTitel(w, company);
      if (!id || !await api('sa.docs.opslaan', { companyId, opportunityId: id, data }, { quiet: true }).catch(() => null)) { toast('De offerte kon niet worden bewaard. Open hem opnieuw en klik op Bewaren.', 'e'); return; }
      api('sa.kans.bedrag', { companyId, opportunityId: id }, { quiet: true }).catch(() => {});
      toast('Offerte bewaard: hij staat bij Sales > Werklijst.', 'g');
    })();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const docs = samenDocs && v && !isKlus(v.offerte) ? ['offerte', 'nda', 'vwo', 'sla'] : ['offerte'];
  useEffect(() => {
    if (via !== 'mail' || !v) return;
    api('sa.docs.mail', { companyId, docs, data: v, reminder: false, preview: true }, { quiet: true }).then((r) => setMailStd(r.text || '')).catch(() => {});
  }, [via, samenDocs, !v]); // eslint-disable-line react-hooks/exhaustive-deps

  if (fout) return <><h3>Offerte</h3><Msg kind="warn">{fout}</Msg><div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div></>;
  if (!s || !v) return <><h3>Offerte voor {company}</h3><Loading text="Gegevens van de klant ophalen..." /></>;

  const o = v.offerte || {};
  const klus = isKlus(o);
  const regels = (o.regels || []).filter((r) => !leeg(r.naam));
  const geldend = klus ? klusRegels(regels) : regels;
  const tot = offerteTotalen(geldend);
  const zo = (w) => setV({ ...v, offerte: { ...o, ...w } });
  // Elke wijziging van de regels: de soort loopt mee, tenzij die met de hand gekozen is
  const zetRegels = (nv) => {
    const no = nv.offerte || {};
    if (!no.soortAuto) { setV(nv); return; }
    const w = afgeleideSoort(no.regels, nieuweKlant || !!s.data?.nieuweKlant);
    setV(w === no.soort ? nv : { ...nv, offerte: soortZetten(no, w, true) });
  };
  const zetAan = (w) => {
    setAan(w);
    const c = (v.beschikbareContacten || []).find((x) => x.id && x.id === w.contactId);
    setV({ ...v, ondertekenaar: w.name, functie: c ? c.rol || '' : w.contactId === aan.contactId ? v.functie : '', offerte: { ...o, email: w.email || '', telefoon: c ? c.tel || '' : o.telefoon } });
  };

  // ---- wat mist er nog
  const mist = [];
  if (leeg(aan.name)) mist.push(['klant', 'Kies de contactpersoon']);
  else if (!MAIL.test((aan.email || '').trim())) mist.push(['klant', 'Vul het e-mailadres van de contactpersoon in']);
  if (leeg(v.naam)) mist.push(['klant', 'Vul de naam van de klant in']);
  if (!regels.length) mist.push(['regels', 'Voeg toe wat je levert']);
  if (!klus) {
    if (leeg(v.ingangsdatum)) mist.push(['afspraken', 'Kies de ingangsdatum']);
    if (!(Number(o.looptijdMaanden) > 0)) mist.push(['afspraken', 'Vul de looptijd in']);
    if (typeof o.verlengen !== 'boolean') mist.push(['afspraken', 'Kies wat er na de looptijd gebeurt']);
  }
  const jMist = (s.missing || []).filter((m) => m.who === 'justdata' && (m.docs || []).includes('offerte')).map((m) => m.label);
  const docsMist = docs.length > 1 ? (s.missing || []).filter((m) => m.field !== 'ondertekenaar' && (m.docs || []).some((d) => d !== 'offerte') && !(m.docs || []).includes('offerte')).map((m) => m.label) : [];
  const gratis = regels.filter((r) => !Number(r.prijs)).map((r) => r.naam);
  const stand = s.docState?.offerte || {};
  const sg = sign || {};
  const jdMist = via === 'signify' && jd && (!sg.justdataName || !sg.settings?.justdataMail);
  const voornaam = (aan.name || '').trim().split(' ')[0];
  const standaard = via === 'signify'
    ? String(sg.settings?.bericht || '').replaceAll('{naam}', aan.name || '...').replaceAll('{documenten}', docs.map((d) => DOCNAMEN[d]).join(', ')).replaceAll('{klant}', v.naam || company)
    : mailStd.replaceAll('{naam}', voornaam || '...');
  const teLang = via === 'signify' && berichtTekst(standaard, bericht).length > BERICHT_MAX;
  const kanVersturen = !mist.length && !jMist.length && !docsMist.length && !jdMist && !teLang && !!via && (via !== 'signify' || sg.configured) && (via !== 'mail' || !!mailStd);
  const naarVak = (k) => vakken[k]?.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });

  // ---- bewaren, PDF, versturen
  const bewaar = async () => {
    const data = metTitel(v, company);
    const id = await zorgVoorKans(data);
    if (!id) return null;
    setKans(id);
    const r = await act('sa.docs.opslaan', { companyId, opportunityId: id, data }, { msg: 'Offerte bewaren...' });
    if (!r) return null;
    setV(data); bewaard.current = JSON.stringify(data); setS((x) => ({ ...x, missing: r.missing, saved: true }));
    api('sa.kans.bedrag', { companyId, opportunityId: id }, { quiet: true }).catch(() => {});
    return { id, data };
  };
  const eenKeer = (fn) => async (...a) => { if (bezig.current) return; bezig.current = true; try { await fn(...a); } finally { bezig.current = false; } };
  const maken = async (data0) => {
    const b = data0 ? { id: kansRef.current, data: data0 } : await bewaar();
    if (!b) return;
    const concept = !!(mist.some(([, t]) => !/e-mailadres/.test(t)) || jMist.length) && !data0;
    const r = await act('sa.docs.maken', { companyId, opportunityId: b.id, data: b.data, docs: ['offerte'], formats: word ? ['pdf', 'docx'] : ['pdf'], attach: true, concept }, { msg: 'PDF maken...' });
    if (r) setKlaar({ soort: 'pdf', r });
  };
  const versturen = async () => {
    const b = await bewaar();
    if (!b) return;
    const tekst = berichtTekst(standaard, bericht).trim() || null;
    const wacht = stand.state === 'wacht' ? (stand.channels || [stand]).find((x) => x.via === 'signify' && x.state === 'wacht')?.envelope || null : null;
    const r = via === 'signify'
      ? await act('sa.sign.versturen', { companyId, company, opportunityId: b.id, docs, data: b.data, signer: { ...aan, saveContact: aan.saveContact !== false }, justdataSigns: jd, message: tekst, replaces: wacht },
        { msg: 'PDF maken en naar Signify sturen...' })
      : await act('sa.docs.mail', { companyId, opportunityId: b.id, docs, data: b.data, to: aan, message: tekst, saveContact: aan.saveContact !== false, reminder: false }, { msg: 'PDF maken en mailen...' });
    if (r) setKlaar({ soort: 'verstuurd', r });
  };

  if (klaar) {
    return (
      <div className="so-klaar" data-geen-concept>
        <CheckCircle2 size={46} />
        {klaar.soort === 'verstuurd' ? <>
          <h3>De offerte is verstuurd</h3>
          <p><b>{aan.name}</b> ({aan.email}) krijgt {via === 'signify' ? 'een e-mail van Signify om de offerte te tekenen' : 'de offerte als PDF per e-mail, vanaf jouw adres'}.</p>
          <p>{via === 'signify' ? 'Je hoeft nu niets te doen. Zodra de klant getekend heeft, staat deze offerte in de werklijst bij "Jij bent aan zet" met de knop Verwerken.'
            : 'Geeft de klant akkoord per mail of telefoon? Klik dan in de werklijst op "Klant is akkoord".'}</p>
          {(klaar.r.notes || []).map((n) => <Msg key={n} kind="warn">{n}</Msg>)}
        </> : <>
          <h3>{klaar.r.concept ? 'Concept gemaakt' : 'De PDF is gemaakt'}</h3>
          <p>{(klaar.r.files || []).map((f) => f.name).join(', ')}</p>
          <p>Bewaard in {klaar.r.folder}{klaar.r.attached ? ' en als bijlage bij de kans in Autotask' : ''}. Er is nog niets naar de klant gestuurd.</p>
          {klaar.r.concept && <Msg kind="warn">Ontbrekende gegevens staan als [invullen] in de offerte. Stuur deze versie niet naar de klant.</Msg>}
          {klaar.r.attachError && <Msg kind="warn">Bijlage in Autotask niet gelukt: {klaar.r.attachError}</Msg>}
        </>}
        <div className="foot" style={{ justifyContent: 'center' }}>
          {klaar.soort === 'pdf' && <><Btn icon={FolderOpen} onClick={() => act('sa.docs.map', { name: v.kort || v.naam || company }, { nobusy: true, quiet: true })}>Map openen</Btn>
            <Btn onClick={() => setKlaar(null)}>Terug naar de offerte</Btn></>}
          <button className="btn p" onClick={() => close({ id: kansRef.current, sent: klaar.soort === 'verstuurd' })}>Klaar</button>
        </div>
      </div>);
  }

  // ---- eerdere versies: bekijken, terugzetten of terugzetten en meteen opnieuw maken
  const versies = (s.history || []).filter((h) => h.snapshot && (h.docs || []).includes('offerte'));
  const wanneer = (h) => `${datumNl(h.at)} ${String(h.at || '').slice(11, 16)}`;
  const bevestig = (tekst, knop) => new Promise((res) => setVraag({ tekst, knop, res }));
  const terugzetten = async (h, opnieuw) => {
    if (!await bevestig(`De offerte terugzetten naar de versie van ${wanneer(h)}${opnieuw ? ' en er meteen een nieuwe PDF van maken' : ''}? Wat je daarna wijzigde gaat verloren.`, 'Terugzetten')) return;
    const r = await act('sa.docs.versie.terug', { companyId, opportunityId: kansRef.current, id: h.id }, { msg: 'Terugzetten...' });
    if (!r) return;
    const nieuw = { ...v, ...r.data, beschikbareContacten: v.beschikbareContacten };
    setV(nieuw); bewaard.current = JSON.stringify(nieuw); setOpen({ ...open, versies: false });
    if (opnieuw) await maken(nieuw); else toast('Offerte teruggezet. Je kunt alles nog aanpassen.', 'g');
  };
  const klap = (k) => setOpen({ ...open, [k]: !open[k] });
  const fld = (l, w, on, p = {}) => (
    <div style={{ minWidth: p.w || 180, flex: p.flex }}><label className="f">{l}</label>
      <input type={p.type || 'text'} value={w ?? ''} onChange={(e) => on(p.type === 'number' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value)} placeholder={p.ph} style={{ width: '100%' }} /></div>);
  const pakketInKlus = o.soort === 'klus' && regels.some((r) => ['B', 'V', 'E'].includes(letter(r)));

  return (
    <div data-geen-concept className="so">
      <h3 className="so-kop"><Receipt size={18} />Offerte voor {v.naam || company}
        {nieuweKlant && <Chip k="o">nieuwe klant</Chip>}
        {andere && !kans && <button type="button" className="linkknop" onClick={() => { huidig.current = null; andere(); }}>andere klant</button>}
        {versies.length > 0 && <Btn s icon={History} style={{ marginLeft: 'auto' }} onClick={() => klap('versies')}>Eerdere versies ({versies.length})</Btn>}</h3>
      {o.contract ? <Msg kind="warn">Deze offerte is al verwerkt in Autotask ({o.contract.at}). Wat je hier wijzigt, verandert het contract of de opdracht niet.</Msg>
        : stand.state === 'getekend' ? <Msg kind="warn">De klant is al akkoord met deze offerte. Pas je iets aan, stuur hem dan opnieuw en laat de klant opnieuw akkoord geven.</Msg>
          : stand.state === 'wacht' ? <Msg kind="info">Deze offerte ligt al bij de klant. Verstuur je hem opnieuw, dan geldt de nieuwe versie{stand.via === 'signify' ? '; de vorige wordt ingetrokken bij Signify' : ''}.</Msg> : null}
      {!opportunityId && s.saved && <Msg kind="info">Er lag nog een offerte klaar voor deze klant ({o.nummer}); je gaat daarmee verder.</Msg>}
      {open.versies && <div className="card so-versies">{versies.slice(0, 8).map((h) => (
        <div key={h.id}><FileText size={15} /><span><b>{wanneer(h)}</b><small>{h.by || ''}{h.concept ? ' · concept' : ''}{h.kind === 'mail' ? ' · per e-mail verstuurd' : h.kind === 'signify' ? ' · via Signify verstuurd' : ''}</small></span>
          <Btn s onClick={() => act('sa.docs.versie.open', { companyId, company, id: h.id }, { msg: 'Openen...' })}>Bekijken</Btn>
          <Btn s onClick={() => terugzetten(h, false)}>Terugzetten</Btn>
          <Btn s onClick={() => terugzetten(h, true)}>Terugzetten en PDF maken</Btn></div>))}</div>}

      <div className="so-vlak">
        <div className="so-links">
          <section ref={vakken.klant} className="so-vak">
            <div className="so-vakkop"><i>1</i><b>Voor wie</b></div>
            <ContactKeuze data={v} value={aan} onChange={zetAan} />
            <button type="button" className="so-klap" onClick={() => klap('adres')}>{open.adres ? <ChevronDown size={14} /> : <ChevronRight size={14} />}Bedrijfsgegevens
              {!open.adres && <span>{[v.adres, [v.postcode, v.plaats].filter(Boolean).join(' ')].filter(Boolean).join(', ') || 'nog geen adres'}</span>}</button>
            {open.adres && <><div className="so-velden">{fld('Bedrijf', v.naam, (w) => setV({ ...v, naam: w }), { w: 220, flex: 1 })}{fld('Telefoon contactpersoon', o.telefoon, (w) => zo({ telefoon: w }), { w: 150 })}</div>
              <div className="so-velden">{fld('Adres', v.adres, (w) => setV({ ...v, adres: w }), { w: 220, flex: 1 })}{fld('Postcode', v.postcode, (w) => setV({ ...v, postcode: w }), { w: 100 })}{fld('Plaats', v.plaats, (w) => setV({ ...v, plaats: w }), { w: 160 })}</div></>}
          </section>

          <section ref={vakken.regels} className="so-vak">
            <div className="so-vakkop"><i>2</i><b>Wat lever je</b></div>
            {fld('Titel van de offerte', o.titel, (w) => zo({ titel: w }), { ph: regels.length ? titelVan({ ...o, titel: '' }, company) : 'Leeg laten mag: de app maakt er een titel van' })}
            {voorstel && !regels.length && <div className="so-voorstel"><span>Deze klant heeft al een pakket bij ons ({voorstel.regels.length} regels). Gaat de offerte daarover?</span>
              <Btn s onClick={() => { zetRegels({ ...v, offerte: { ...o, ...voorstel } }); setVoorstel(null); }}>Regels overnemen</Btn></div>}
            <OfferteRegels v={v} setV={zetRegels} />
            {gratis.length > 0 && <Msg kind="warn">Nog zonder prijs: {gratis.slice(0, 5).join(', ')}. Klopt dat?</Msg>}
          </section>

          <section ref={vakken.afspraken} className="so-vak">
            <div className="so-vakkop"><i>3</i><b>Afspraken</b>
              <span className="so-soort">
                <button type="button" className={klus ? 'on' : ''} onClick={() => setV({ ...v, offerte: soortZetten(o, 'klus', false) })} title="Eén keer leveren en uitvoeren, zonder looptijd">Eenmalige opdracht</button>
                <button type="button" className={!klus ? 'on' : ''} onClick={() => setV({ ...v, offerte: soortZetten(o, 'contract', false) })} title="Elke maand gefactureerd, met een looptijd">Doorlopend contract</button>
              </span></div>
            {pakketInKlus && <Msg kind="warn">Er staat een beheerpakket in een eenmalige opdracht: dat wordt dan maar één keer gefactureerd. Kies Doorlopend contract, of haal het pakket weg.</Msg>}
            {o.soort === 'contract' && klus && regels.length > 0 && <Msg kind="warn">Er staat niets per maand of per jaar in. Daarom wordt dit een eenmalige opdracht, zonder looptijd.</Msg>}
            {klus ? <><div className="hint" style={{ marginTop: 0 }}>Geen looptijd of verlenging.{geldend.some(klusAbo) ? ' Het abonnement loopt wel door: dat komt na akkoord op het contract van de klant.' : ''}</div>
              <div className="so-velden">{fld('Gewenste datum (optioneel)', o.uitvoerdatum, (w) => zo({ uitvoerdatum: w }), { type: 'date', w: 170 })}</div></>
              : <div className="so-velden" style={{ alignItems: 'flex-end' }}>
                {fld('Ingangsdatum', v.ingangsdatum, (w) => setV({ ...v, ingangsdatum: w }), { type: 'date', w: 160 })}
                {fld('Looptijd (maanden)', o.looptijdMaanden, (w) => zo({ looptijdMaanden: w }), { type: 'number', w: 120 })}
                <div><label className="f">Na de looptijd</label><div className="btns" style={{ margin: 0 }}>
                  <button type="button" className={`btn${o.verlengen === true ? ' p' : ''}`} onClick={() => zo({ verlengen: true })}>Vanzelf verlengen</button>
                  <button type="button" className={`btn${o.verlengen === false ? ' p' : ''}`} onClick={() => zo({ verlengen: false })}>Stoppen</button></div></div>
              </div>}
            {!klus && <div style={{ marginTop: 8 }}><Check checked={samenDocs} onChange={setSamenDocs}>NDA, verwerkersovereenkomst en SLA meteen meesturen (de klant tekent alles in één keer)</Check>
              {docsMist.length > 0 && <Msg kind="warn">Daarvoor is nog nodig: {docsMist.join(', ')}. Vul dit aan bij Contractdocumenten, of haal het vinkje weg en stuur ze later.</Msg>}</div>}
            <button type="button" className="so-klap" onClick={() => klap('meer')}>{open.meer ? <ChevronDown size={14} /> : <ChevronRight size={14} />}Tekst en nummer van de offerte
              {!open.meer && <span>{o.nummer} · {Number(o.geldigDagen) || 30} dagen geldig</span>}</button>
            {open.meer && <>
              <div className="so-velden">{fld('Offertenummer', o.nummer, (w) => zo({ nummer: w }), { w: 180 })}{fld('Datum', v.documentdatum, (w) => setV({ ...v, documentdatum: w }), { type: 'date', w: 150 })}
                {fld('Geldig (dagen)', o.geldigDagen, (w) => zo({ geldigDagen: w }), { type: 'number', w: 110 })}</div>
              <label className="f">Inleiding in de offerte (leeg = standaardtekst)</label>
              <textarea rows={3} value={o.intro || ''} onChange={(e) => zo({ intro: e.target.value })} style={{ width: '100%' }} />
              <div className="so-velden">
                <div style={{ flex: 1, minWidth: 240 }}><label className="f">Wat is inbegrepen (één per regel)</label><textarea rows={4} value={(o.inbegrepen || []).join('\n')} onChange={(e) => zo({ inbegrepen: e.target.value.split('\n') })} style={{ width: '100%' }} /></div>
                <div style={{ flex: 1, minWidth: 240 }}><label className="f">Toelichting in de offerte</label><textarea rows={4} value={o.opmerkingen || ''} onChange={(e) => zo({ opmerkingen: e.target.value })} style={{ width: '100%' }} /></div>
              </div></>}
          </section>

          <section ref={vakken.bericht} className="so-vak">
            <div className="so-vakkop"><i>4</i><b>Versturen</b></div>
            <div className="so-via">
              <button type="button" className={via === 'signify' ? 'on' : ''} disabled={!sg.configured} onClick={() => setVia('signify')}><FileSignature size={18} /><span><b>Laten tekenen via Signify</b>
                <small>{sg.configured ? 'De klant tekent digitaal, de app ziet dat vanzelf' : 'Signify is niet gekoppeld (Instellingen > Signify)'}</small></span></button>
              <button type="button" className={via === 'mail' ? 'on' : ''} onClick={() => setVia('mail')}><Mail size={18} /><span><b>Per e-mail</b><small>PDF als bijlage, de klant antwoordt jou</small></span></button>
            </div>
            <KlantBericht voornaam={voornaam} standaard={standaard} v={bericht} zet={(b) => { setBericht(b); zo({ bericht: b }); }} max={via === 'signify' ? BERICHT_MAX : 0} />
            {via === 'signify' && <div className="so-velden" style={{ alignItems: 'center', marginTop: 8 }}>
              <Check checked={jd} onChange={setJd}>Justdata tekent ook{sg.justdataName ? ` (${sg.justdataName})` : ''}</Check>
              <label className="so-sms">Mobiel voor sms-code (optioneel) <input value={aan.mobile || ''} onChange={(e) => setAan({ ...aan, mobile: e.target.value })} placeholder="+316..." /></label></div>}
            {jdMist && <Msg kind="warn">{!sg.justdataName ? 'De naam van de ondertekenaar van Justdata ontbreekt (Contractdocumenten > Gegevens van Justdata).' : 'Het e-mailadres van de ondertekenaar van Justdata ontbreekt (Instellingen > Signify).'} Of haal het vinkje weg.</Msg>}
          </section>
        </div>

        <aside className="so-rechts">
          <Voorbeeld v={v} o={o} regels={geldend} klus={klus} tot={tot} aan={aan} titel={titelVan(o, company)} />
          {(mist.length > 0 || jMist.length > 0) ? <div className="so-mist"><b><AlertCircle size={15} />Nog te doen</b>
            {mist.map(([k, t]) => <button key={t} type="button" onClick={() => naarVak(k)}>{t}<ChevronRight size={14} /></button>)}
            {jMist.length > 0 && <div className="hint">Gegevens van Justdata ontbreken ({jMist.join(', ')}); de directie vult die aan bij Contractdocumenten.</div>}</div>
            : <div className="so-goed"><CheckCircle2 size={16} />Alles is ingevuld</div>}
        </aside>
      </div>

      {vraag && <div className="or-vraag"><span>{vraag.tekst}</span><Btn s onClick={() => { vraag.res(false); setVraag(null); }}>Annuleren</Btn>
        <button type="button" className="btn s d" onClick={() => { vraag.res(true); setVraag(null); }}>{vraag.knop}</button></div>}
      <div className="foot so-foot">
        <span className="so-som"><small>Totaal excl. btw</small><b>{totaalTekst(tot) || eur(0)}</b></span>
        {mist.length > 0 && <button type="button" className="linkknop so-nog" onClick={() => naarVak(mist[0][0])}>Nog te doen: {mist[0][1].replace(/^./, (x) => x.toLowerCase())}{mist.length > 1 ? ` (en nog ${mist.length - 1})` : ''}</button>}
        <Btn disabled={!regels.length} onClick={eenKeer(async () => { const b = await bewaar(); if (b) { toast('Offerte bewaard. Hij staat in de werklijst.', 'g'); close({ id: b.id }); } })}>Bewaren voor later</Btn>
        <span className="so-pdf"><Btn icon={FileText} disabled={!regels.length} onClick={eenKeer(() => maken())}>Alleen PDF maken</Btn><label title="Ook een Word-bestand om te bewerken"><input type="checkbox" checked={word} onChange={(e) => setWord(e.target.checked)} />ook Word</label></span>
        <Btn v="p" icon={via === 'signify' ? FileSignature : Send} disabled={!kanVersturen} title={kanVersturen ? undefined : 'Zie rechts wat er nog moet gebeuren'} onClick={eenKeer(versturen)}>
          {voornaam ? `Versturen naar ${voornaam}` : 'Versturen'}{via === 'signify' ? ' via Signify' : via === 'mail' ? ' per e-mail' : ''}</Btn>
      </div>
    </div>);
}

// Titel: wat je zelf typte, anders de eerste regel ("Offerte Laptop en meer")
export function titelVan(o, company) {
  if (!leeg(o.titel)) return String(o.titel).trim();
  const r = (o.regels || []).filter((x) => !leeg(x.naam));
  if (!r.length) return `Offerte ${company || ''}`.trim();
  const pakket = r.find((x) => ['B', 'V', 'E'].includes(letter(x)));
  return `Offerte ${String((pakket || r[0]).naam).split(/[(\n]/)[0].trim().slice(0, 70)}${r.length > 1 ? ' en meer' : ''}`;
}
const metTitel = (v, company) => ({ ...v, offerte: { ...v.offerte, titel: titelVan(v.offerte || {}, company) } });

// Wat de klant krijgt, in het klein (de echte PDF heeft dezelfde inhoud)
export function Voorbeeld({ v, o, regels, klus, tot, aan, titel }) {
  const groepen = [];
  regels.forEach((r) => {
    const g = productVan(r, regels) ? groepVan(productVan(r, regels)) : groepVan(r);
    const x = groepen.find((y) => y[0] === g) || (groepen.push([g, []]), groepen[groepen.length - 1]);
    x[1].push(r);
  });
  const per = (r) => (r.periode === 'eenmalig' ? '' : r.periode === 'jaar' ? ' p/j' : ' p/m');
  const tot2 = () => { const d = new Date(v.documentdatum || Date.now()); d.setDate(d.getDate() + (Number(o.geldigDagen) || 30)); return d.toLocaleDateString('nl-NL', { day: 'numeric', month: 'long', year: 'numeric' }); };
  return (
    <div className="so-papier">
      <div className="so-pkop"><span><small>OFFERTE</small><b>{titel}</b></span><em>Justdata</em></div>
      <div className="so-paan"><span><small>Aan</small>{v.naam}<br />{aan.name ? `t.a.v. ${aan.name}` : <i>nog geen contactpersoon</i>}</span><span><small>Nummer</small>{o.nummer}<br />geldig tot {tot2()}</span></div>
      {!regels.length && <div className="so-pleeg">Hier zie je straks wat de klant krijgt.</div>}
      {groepen.map(([g, rs]) => <div key={g} className="so-pgroep"><small>{g}</small>
        {rs.map((r, i) => <div key={i}><span>{r.aantal}{letter(r) === 'L' ? ' uur' : 'x'} {r.naam}</span><b>{eur((Number(r.prijs) || 0) * (Number(r.aantal) || 0))}{per(r)}</b></div>)}</div>)}
      {regels.length > 0 && <div className="so-ptot">{tot.eenmalig > 0 && <div><span>Eenmalig</span><b>{eur(tot.eenmalig)}</b></div>}{tot.maand > 0 && <div><span>Per maand</span><b>{eur(tot.maand)}</b></div>}
        {tot.jaar > 0 && <div><span>Per jaar</span><b>{eur(tot.jaar)}</b></div>}<small>Bedragen zonder btw</small></div>}
      {regels.length > 0 && <div className="so-pafspraak">{klus ? `Eenmalige opdracht${o.uitvoerdatum ? `, gewenst op ${datumNl(o.uitvoerdatum)}` : ''}`
        : `Contract vanaf ${datumNl(v.ingangsdatum) || '...'}, ${o.looptijdMaanden || '...'} maanden${o.verlengen === true ? ', daarna vanzelf verlengd' : o.verlengen === false ? ', stopt daarna' : ''}`}</div>}
    </div>);
}
