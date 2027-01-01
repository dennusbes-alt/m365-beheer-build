// Contractdocumenten voor een nieuwe klant (Sales): geheimhoudingsovereenkomst (NDA), verwerkersovereenkomst en SLA.
// Alles wat Autotask al weet staat voorgevuld (bedrijf, contactpersonen, kans, pakket uit de contractsamenstelling); de medewerker
// vult aan wat ontbreekt (bijv. KvK-nummer en ondertekenaar) en maakt de documenten als PDF (om te tekenen) en/of Word (om te bewerken).
import { useEffect, useRef, useState } from 'react';
import { BellRing, CheckCircle2, ChevronDown, ChevronRight, FileSignature, FileText, FolderOpen, History, Mail, Pencil, Plus, Search, Send, Trash2 } from 'lucide-react';
import { Filterbalk, KpiStrook, StatusPill } from './Rijk.jsx';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Leeg, Loading, Vernieuw } from './ui.jsx';
import { berichtTekst, ContactKeuze, contactVoorstel, KlantBericht, SignifyLijst, signifyStatus, SignifyVersturen } from './Signify.jsx';
import { OfferteRegels, eur as eurNl, offerteTotalen } from './OfferteRegels.jsx';

const DOC_KORT = { offerte: 'Offerte', nda: 'NDA', vwo: 'Verwerkersovereenkomst', sla: 'SLA' };
const contractdoc = (d) => d.key !== 'offerte';   // de offerte heeft een eigen venster (Offerte.jsx)
const VERSIE_SOORT = { bestand: 'PDF/Word gemaakt', mail: 'per e-mail verstuurd', signify: 'via Signify verstuurd', weg: 'Signify-envelop weggehaald' };
const datumNl = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');

// Venster openen vanuit een kans, na een nieuwe klant of via de knop in Sales
export function contractDocs({ companyId, company, opportunityId }) {
  return openModal((close) => <ContractDocsVenster companyId={companyId} company={company} opportunityId={opportunityId} close={close} />, { wide: true });
}

// Eerst een klant kiezen (knop 'Contractdocumenten' bovenin Sales)
export async function contractDocsKiezen() {
  const k = await klantKiezenOfNieuw();
  if (k) contractDocs({ companyId: k.id, company: k.name });
}

// Klant kiezen, of (v2.109) meteen een nieuwe klant aanmaken in Autotask. Geeft {id, name} of null.
export async function klantKiezenOfNieuw(titel, uitleg) {
  const k = await openModal((close) => <KlantKiezen close={close} titel={titel} uitleg={uitleg} nieuw />);
  if (!k?.nieuw) return k || null;
  const { NieuweKlant, nieuweKlantMaken } = await import('./Sales.jsx');
  const r = await openModal((close) => <NieuweKlant naam={k.naam} close={close} vervolgKeuze={false} />, { wide: true });
  if (!r) return null;
  const x = await nieuweKlantMaken(r, 'Nieuwe klant (sales)');
  return x ? { id: x.company.id, name: x.company.name } : null;
}

export function KlantKiezen({ close, titel = 'Contractdocumenten: klant kiezen', uitleg, nieuw = false }) {
  const [q, setQ] = useState('');
  const [lijst, setLijst] = useState(null);   // null = nog niet gezocht of zoeken mislukt: dan nooit 'geen klant gevonden' (anders maak je hem dubbel aan)
  const t = useRef(null);
  useEffect(() => {
    clearTimeout(t.current);
    setLijst(null);
    if (q.trim().length < 2) return undefined;
    t.current = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch((e) => toast(`Klanten zoeken lukte niet: ${e.message}`, 'e')), 300);
    return () => clearTimeout(t.current);
  }, [q]);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />{titel}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{uitleg || <>Voor welke klant maak je de NDA, verwerkersovereenkomst en SLA? Nieuwe klant? Klik op <b>Nieuwe klant</b>: die wordt eerst in Autotask aangemaakt.</>}</div>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant in Autotask..." /></div>
      <div className="list" style={{ maxHeight: 320, marginTop: 8 }}>
        {(lijst || []).map((c) => <div key={c.id} className="li" onClick={() => close(c)}><span className="m"><b>{c.name}</b></span></div>)}
        {lijst && !lijst.length && <div className="hint" style={{ padding: 10 }}>Geen klant gevonden.{nieuw ? ' Maak hem aan met Nieuwe klant.' : ''}</div>}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        {nieuw && <Btn v="p" icon={Plus} onClick={() => close({ nieuw: true, naam: q.trim() })}>Nieuwe klant{q.trim() ? `: ${q.trim()}` : ''}</Btn>}</div>
    </>);
}

// Kaart op de kanspagina: stand van de documenten van deze klant
export function ContractDocsKaart({ o }) {
  const [s, setS] = useState(null);
  const [gen, setGen] = useState(0);
  const laad = () => { setGen((g) => g + 1); if (o.companyId) api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then(setS).catch((e) => setS({ error: e.message })); };
  useEffect(laad, [o.companyId]);
  if (!o.companyId) return null;
  const laatst = s?.history?.[0];
  const open = async () => { await contractDocs({ companyId: o.companyId, company: o.company, opportunityId: o.id }); laad(); };
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <FileText size={16} color="var(--navy)" /><b style={{ color: 'var(--navy)' }}>Contractdocumenten</b>
        <Btn s v="p" style={{ marginLeft: 'auto' }} onClick={open}>{laatst ? 'Bekijken / opnieuw maken' : 'Documenten maken'}</Btn>
      </div>
      <div className="hint" style={{ marginTop: 6 }}>NDA, verwerkersovereenkomst en SLA, specifiek voor {o.company}. Alle versies en de stand van ondertekenen: Sales &gt; Contractdocumenten.</div>
      {!s ? <div className="hint">Laden...</div> : s.error ? <Msg kind="warn">De stand kon niet worden opgehaald: {s.error}</Msg> : (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {(s.docs || []).filter(contractdoc).map((d) => s.signed?.[d.key] ? <Chip key={d.key} k="g">{DOC_KORT[d.key]} getekend</Chip>
            : laatst?.docs?.includes(d.key) ? <Chip key={d.key} k="b">{DOC_KORT[d.key]} gemaakt</Chip> : <Chip key={d.key}>{DOC_KORT[d.key]} nog niet</Chip>)}
          {laatst && <span className="hint" style={{ margin: 0 }}>laatst {datumNl(laatst.at)}{laatst.concept ? ' (concept)' : ''}{laatst.by ? ` door ${laatst.by}` : ''}</span>}
          {s.missing?.filter((m) => m.field !== 'offerte').length > 0 && <Chip k="o">{s.missing.filter((m) => m.field !== 'offerte').length} gegeven(s) ontbreken</Chip>}
        </div>)}
      <SignifyLijst companyId={o.companyId} kaal opnieuw={gen} />
    </>);
}

function Veld({ l, v, on, w = 220, type = 'text', ph, mist }) {
  return (
    <div style={{ width: w, maxWidth: '100%', minWidth: 0 }}><label className="f" style={mist ? { color: 'var(--or)' } : undefined}>{l}{mist ? ' *' : ''}</label>
      <input type={type} value={v ?? ''} placeholder={ph} onChange={(e) => on(type === 'number' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value)}
        style={{ width: '100%', minWidth: 0, boxSizing: 'border-box', ...(mist ? { borderColor: 'var(--or)' } : {}) }} /></div>);
}

// v2.109: wat de klant afneemt (zelfde regels als de offerte): pakket, licenties, abonnementen, telefonie, producten, arbeid
function DienstenBlok({ v, setV }) {
  const regels = ((v.offerte || {}).regels || []).filter((r) => String(r.naam || '').trim());
  const [open, setOpen] = useState(!regels.length);
  const t = offerteTotalen(regels);
  const bedrag = [t.maand && `${eurNl(t.maand)} p/m`, t.jaar && `${eurNl(t.jaar)} per jaar`, t.eenmalig && `${eurNl(t.eenmalig)} eenmalig`].filter(Boolean).join(' · ');
  return (
    <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <b style={{ color: 'var(--navy)' }}>Dienstverlening: pakket, licenties, abonnementen, telefonie, producten en arbeid</b>
        <span className="hint" style={{ margin: 0 }}>{regels.length ? `${regels.length} onderdeel/onderdelen · ${bedrag}` : 'nog niets gekozen'}</span>
        <Btn s style={{ marginLeft: 'auto' }} onClick={() => setOpen(!open)}>{open ? 'Inklappen' : 'Samenstellen / wijzigen'}</Btn>
      </div>
      <div className="hint" style={{ margin: '2px 0 0' }}>Gelijk aan de offerte van deze klant. Komt in de SLA (bijlage A: afgenomen diensten) en wordt met de documenten bewaard.</div>
      {open && <OfferteRegels v={v} setV={setV} />}
    </div>);
}

function Sectie({ titel, children, open = true, extra }) {
  return (
    <details id={`cd-sec-${String(titel).split('.')[0]}`} open={open} className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
      <summary style={{ cursor: 'pointer', fontWeight: 700, color: 'var(--navy)' }}>{titel}{extra}</summary>
      <div style={{ marginTop: 6 }}>{children}</div>
    </details>);
}

function ContactLijst({ lijst, on, beschikbaar, mist }) {
  const zet = (i, k, w) => on(lijst.map((c, n) => (n === i ? { ...c, [k]: w } : c)));
  return (
    <>
      {lijst.map((c, i) => (
        <div key={i} className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <Veld l="Naam" v={c.naam} on={(w) => zet(i, 'naam', w)} w={190} />
          <Veld l="Rol" v={c.rol} on={(w) => zet(i, 'rol', w)} w={150} ph="bijv. ICT-contact" />
          <Veld l="Telefoon" v={c.tel} on={(w) => zet(i, 'tel', w)} w={140} />
          <Veld l="E-mail" v={c.email} on={(w) => zet(i, 'email', w)} w={210} />
          <Btn s icon={Trash2} title="Weghalen" style={{ flex: 'none', width: 'auto' }} onClick={() => on(lijst.filter((_, n) => n !== i))} />
        </div>))}
      {mist && <div className="hint" style={{ color: 'var(--or)' }}>Vul minstens één contactpersoon met naam en telefoon in.</div>}
      <div className="btns" style={{ marginTop: 6 }}>
        <Btn s icon={Plus} onClick={() => on([...lijst, { naam: '', rol: '', tel: '', email: '' }])}>Contactpersoon toevoegen</Btn>
        {beschikbaar?.length > 0 && <select value="" onChange={(e) => { const c = beschikbaar[+e.target.value]; if (c) on([...lijst, c]); }}>
          <option value="">Uit Autotask toevoegen...</option>
          {beschikbaar.map((c, i) => <option key={i} value={i}>{c.naam}{c.rol ? ` (${c.rol})` : ''}</option>)}
        </select>}
      </div>
    </>);
}

// Gegevens van Justdata: wat je hier typt telt direct mee (ook voor de knoppen onderaan) en wordt bij maken/versturen vanzelf opgeslagen.
function JustdataGegevens({ v, setV, mag, mist, gewijzigd, onSaved }) {
  const z = (k) => (w) => setV({ ...v, [k]: w });
  const m = (k) => mist.includes(k);
  const opslaan = async () => { const r = await act('sa.docs.instellingen', { settings: v }, { msg: 'Gegevens van Justdata opslaan...' }); if (r) { toast('Gegevens van Justdata opgeslagen.', 'g'); onSaved(r.settings); } };
  if (!mag) {
    return (
      <div className="hint" style={{ marginTop: 0 }}>{v.naam}, {v.adres}, {v.postcode} {v.plaats}, KvK {v.kvk}. Ondertekenaar: {v.ondertekenaar || <b style={{ color: 'var(--or)' }}>nog niet ingevuld</b>}.
        {mist.length > 0 && ' Vraag de directie dit aan te vullen.'}</div>);
  }
  return (
    <>
      <div className="hint" style={{ marginTop: 0 }}>Geldt voor alle klanten (alleen de directie wijzigt dit). Namen van personen staan alleen hier, niet in de app zelf.</div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
        <Veld l="Naam" v={v.naam} on={z('naam')} w={170} mist={m('naam')} /><Veld l="Handelsnaam" v={v.handelsnaam} on={z('handelsnaam')} w={150} />
        <Veld l="Adres" v={v.adres} on={z('adres')} w={170} mist={m('adres')} /><Veld l="Postcode" v={v.postcode} on={z('postcode')} w={90} />
        <Veld l="Plaats" v={v.plaats} on={z('plaats')} w={130} /><Veld l="KvK-nummer" v={v.kvk} on={z('kvk')} w={110} mist={m('kvk')} />
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
        <Veld l="Website (offerte)" v={v.website} on={z('website')} w={170} /><Veld l="Algemeen e-mailadres (offerte)" v={v.email} on={z('email')} w={190} />
        <Veld l="Btw-nummer (offerte)" v={v.btw} on={z('btw')} w={150} /><Veld l="IBAN (offerte)" v={v.iban} on={z('iban')} w={190} />
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
        <Veld l="Ondertekenaar (bijv. voorletters en achternaam)" v={v.ondertekenaar} on={z('ondertekenaar')} w={260} mist={m('ondertekenaar')} />
        <Veld l="Functie" v={v.functie} on={z('functie')} w={160} mist={m('functie')} />
      </div>
      <label className="f" style={{ marginTop: 8, ...(m('contacten') ? { color: 'var(--or)' } : {}) }}><b>Incidentcontacten van Justdata</b> (verwerkersovereenkomst, bijlage 4)</label>
      <ContactLijst lijst={v.contacten || []} on={z('contacten')} />
      <label className="f" style={{ marginTop: 8 }}><b>Standaard ICT-contact van klanten</b> (komt bij een nieuw document vanzelf bij de contactpersonen van de klant)</label>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        {[['naam', 'Naam', 190], ['rol', 'Rol', 150], ['tel', 'Telefoon', 140], ['email', 'E-mail', 210]].map(([k, l, w]) => (
          <Veld key={k} l={l} v={(v.ictContact || {})[k]} on={(x) => z('ictContact')({ rol: 'ICT-contact', ...(v.ictContact || {}), [k]: x })} w={w} />))}
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginTop: 6 }}>
        <Veld l="Telefoon servicedesk" v={v.servicedeskTel} on={z('servicedeskTel')} w={130} mist={m('servicedeskTel')} />
        <Veld l="E-mail servicedesk" v={v.servicedeskMail} on={z('servicedeskMail')} w={180} mist={m('servicedeskMail')} />
        <Veld l="Escalatielijn" v={v.escalatieTel} on={z('escalatieTel')} w={130} />
        <Veld l="Calamiteitennummer (P1 buiten kantoortijd)" v={v.calamiteitTel} on={z('calamiteitTel')} w={150} />
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
        <Veld l="Openingstijden servicedesk" v={v.openingstijden} on={z('openingstijden')} w={330} />
        <Veld l="Uurtarief meerwerk (excl. btw)" v={v.tariefRegulier} on={z('tariefRegulier')} w={110} type="number" mist={m('tariefRegulier')} />
        <Veld l="Uurtarief calamiteit" v={v.tariefCalamiteit} on={z('tariefCalamiteit')} w={110} type="number" mist={m('tariefCalamiteit')} />
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
        <Veld l="Algemene voorwaarden (titel)" v={v.avTitel} on={z('avTitel')} w={330} />
        <Veld l="Van toepassing vanaf" v={v.avDatum} on={z('avDatum')} w={150} type="date" mist={m('avDatum')} />
        <Veld l="Artikelen geheimhouding in de AV" v={v.avGeheimArtikelen} on={z('avGeheimArtikelen')} w={160} />
        <Veld l="SLA-versie" v={v.slaVersie} on={z('slaVersie')} w={70} />
        <Veld l="Meldtermijn datalek (uur)" v={v.meldtermijnUren} on={z('meldtermijnUren')} w={90} type="number" />
      </div>
      <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}><Btn s v={gewijzigd ? 'p' : ''} onClick={opslaan}>Gegevens van Justdata opslaan</Btn>
        {gewijzigd && <span className="hint" style={{ margin: 0 }}>Nog niet opgeslagen; gebeurt ook vanzelf bij maken of versturen.</span>}</div>
    </>);
}

function ContractDocsVenster({ companyId, company, opportunityId, close }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState(null);
  const [jv, setJv] = useState(null);   // gegevens van Justdata zoals nu ingevuld (opslaan gebeurt vanzelf bij maken/versturen)
  const [docs, setDocs] = useState(['nda', 'vwo', 'sla']);
  const [vorm, setVorm] = useState(['pdf', 'docx']);
  const [bijlage, setBijlage] = useState(true);
  const [klaar, setKlaar] = useState(null);
  const [fout, setFout] = useState('');
  const [sign, setSign] = useState(null);
  const [signGen, setSignGen] = useState(0);
  const [stap, setStap] = useState('');   // '' | 'signify' | 'mail'
  useEffect(() => { signifyStatus().then(setSign); }, []);
  const laad = () => api('sa.docs.lees', { companyId, opportunityId }).then((x) => { setS(x); setV(x.data); setJv(x.settings); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []);
  if (fout) return <><h3>Contractdocumenten</h3><Msg kind="warn">{fout}</Msg><div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div></>;
  if (!s || !v || !jv) return <><h3>Contractdocumenten voor {company}</h3><Loading text="Gegevens ophalen uit Autotask..." /></>;
  const z = (k) => (w) => setV({ ...v, [k]: w });
  const zb = (groep, k) => (w) => setV({ ...v, [groep]: { ...(v[groep] || {}), [k]: w } });
  // Ontbrekend live berekenen (zelfde regels als de server) zodat het formulier en de knoppen direct meelopen
  const mist = [];
  const leeg = (w) => w === undefined || w === null || String(w).trim() === '';
  [['naam', 'Statutaire naam', 1], ['kort', 'Korte naam', 1], ['adres', 'Adres', 1], ['postcode', 'Postcode', 1], ['plaats', 'Plaats', 1], ['kvk', 'KvK-nummer', 1],
    ['ondertekenaar', 'Ondertekenaar klant', 2], ['functie', 'Functie ondertekenaar', 2], ['ingangsdatum', 'Ingangsdatum', 3]].forEach(([k, l, sec]) => { if (leeg(v[k])) mist.push({ k, l, sec }); });
  if (v.kvk && String(v.kvk).replace(/\D/g, '').length !== 8) mist.push({ k: 'kvk', l: 'KvK-nummer heeft geen 8 cijfers', sec: 1 });
  if (!(v.contacten || []).some((c) => !leeg(c.naam) && !leeg(c.tel)) && (docs.includes('vwo') || docs.includes('sla'))) mist.push({ k: 'contacten', l: 'Incidentcontact klant (naam en telefoon)', sec: 4 });
  if (docs.includes('vwo') && !(v.subverwerkers || []).length) mist.push({ k: 'subverwerkers', l: 'Subverwerkers', sec: 5 });
  if (docs.includes('offerte') && !(v.offerte?.regels || []).some((r) => !leeg(r.naam))) mist.push({ k: 'offerte', l: 'Minstens een regel in de offerte (offertevenster)', sec: 1 });
  const j = s.canSettings ? jv : s.settings;   // de directie ziet wat ze net typte; de rest de opgeslagen gegevens
  const jMist = [];
  [['naam', 'Naam Justdata'], ['adres', 'Adres Justdata'], ['kvk', 'KvK Justdata'], ['ondertekenaar', 'Ondertekenaar Justdata'], ['functie', 'Functie ondertekenaar Justdata']]
    .forEach(([k, l]) => { if (leeg(j[k])) jMist.push({ k, l, sec: 8 }); });
  if (docs.includes('vwo') && !(j.contacten || []).some((c) => !leeg(c.naam) && !leeg(c.tel))) jMist.push({ k: 'contacten', l: 'Incidentcontact Justdata (naam en telefoon)', sec: 8 });
  const alles = [...mist, ...jMist];
  const jGewijzigd = s.canSettings && JSON.stringify(jv) !== JSON.stringify(s.settings);
  const m = (k) => mist.some((x) => x.k === k);
  const kies = (lijst, set, k) => set(lijst.includes(k) ? lijst.filter((x) => x !== k) : [...lijst, k]);
  const subs = s.subprocessors || [];
  const standaardSubs = () => {
    const orde = { none: 0, extra: 1, extraPlus: 2 };
    const n = v.pakket in orde ? orde[v.pakket] : -1;
    z('subverwerkers')(subs.filter((x) => x.altijd || (x.niveau && n >= orde[x.niveau])).map((x) => x.key));
  };
  // Gegevens van Justdata die net zijn ingetypt eerst opslaan (anders maakt de server de documenten met de oude gegevens)
  const bewaarJ = async () => {
    if (!jGewijzigd) return true;
    const r = await act('sa.docs.instellingen', { settings: jv }, { msg: 'Gegevens van Justdata opslaan...' });
    if (r) { setS((o) => ({ ...o, settings: r.settings })); setJv(r.settings); }
    return !!r;
  };
  const naarSectie = (n) => { const el = document.getElementById(`cd-sec-${n}`); if (el) { el.open = true; el.scrollIntoView({ behavior: 'smooth', block: 'start' }); } };

  const maken = async (concept) => {
    if (!await bewaarJ()) return;
    const r = await act('sa.docs.maken', { companyId, opportunityId, data: v, docs, formats: vorm, attach: bijlage, concept: !!concept },
      { msg: 'Contractdocumenten maken...' });
    if (r) { setKlaar(r); toast(r.concept ? 'Concept gemaakt.' : 'Contractdocumenten gemaakt.', 'g'); }
  };
  const opslaan = async () => { if (await bewaarJ() && await act('sa.docs.opslaan', { companyId, opportunityId, data: v }, { msg: 'Opslaan...' })) toast('Gegevens bewaard.', 'g'); };
  const verder = async (welk) => { if (await bewaarJ()) { setKlaar(null); setStap(welk); } };
  const docNamen = Object.fromEntries((s.docs || []).map((d) => [d.key, d.name]));

  if (stap === 'signify') {
    return <SignifyVersturen companyId={companyId} company={company} opportunityId={opportunityId} data={v} docs={docs} docNamen={docNamen}
      close={(r) => { setStap(''); if (r) { setSignGen((g) => g + 1); laad(); close(r); } }} />;
  }
  if (stap === 'mail') {
    return <MailVersturen companyId={companyId} company={company} opportunityId={opportunityId} data={v} docs={docs} docNamen={docNamen}
      close={(r) => { setStap(''); if (r) { laad(); close(r); } }} />;
  }
  if (klaar) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Contractdocumenten voor {v.kort || company}</h3>
        {klaar.concept && <Msg kind="warn">Gemaakt als <b>concept</b>: ontbrekende gegevens staan als [invullen] in de documenten. Vul ze aan en maak de documenten opnieuw voordat je ze laat tekenen.</Msg>}
        <div className="list" style={{ marginTop: 6 }}>
          {klaar.files.map((f) => <div key={f.path} className="li"><FileText size={15} /><span className="m"><b>{f.name}</b><div className="hint" style={{ margin: 0 }}>{f.format === 'pdf' ? (klaar.concept ? 'PDF (concept, niet laten tekenen)' : 'PDF, om te laten tekenen') : 'Word, om nog te bewerken'}</div></span></div>)}
        </div>
        <div className="hint">Opgeslagen in {klaar.folder}{klaar.attached ? '; de PDF\'s staan ook als bijlage bij de ' + (opportunityId ? 'kans' : 'klant') + ' in Autotask.' : '.'} Terugvinden: <b>Sales &gt; Contractdocumenten</b> (alle versies, status van ondertekenen, opnieuw openen of weghalen).</div>
        {klaar.attachError && <Msg kind="warn">Bijlage in Autotask niet gelukt: {klaar.attachError}</Msg>}
        {!klaar.concept && <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
          <b style={{ color: 'var(--navy)' }}>Volgende stap: laten tekenen</b>
          <div className="btns" style={{ marginTop: 6 }}>
            {sign?.configured && <Btn v="p" icon={FileSignature} onClick={() => verder('signify')}>Ter ondertekening via Signify</Btn>}
            <Btn icon={Mail} onClick={() => verder('mail')}>Per e-mail naar de klant</Btn>
          </div>
          <div className="hint" style={{ margin: '4px 0 0' }}>{sign?.configured ? 'Signify: de klant tekent digitaal en de getekende versie komt vanzelf in Autotask. ' : ''}Per e-mail: de PDF\'s gaan naar een contactpersoon van de klant; vink het getekende exemplaar later af in het overzicht.</div>
        </div>}
        <div className="foot">
          <Btn icon={FolderOpen} onClick={() => act('sa.docs.map', { name: v.kort || v.naam || company }, { nobusy: true, quiet: true })}>Map openen</Btn>
          <Btn onClick={() => setKlaar(null)}>Terug naar de gegevens</Btn>
          <button className="btn p" onClick={() => close(klaar)}>Klaar</button>
        </div>
      </>);
  }

  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />Contractdocumenten voor {company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>NDA, verwerkersovereenkomst en SLA, helemaal op naam van deze klant. Wat Autotask al weet is ingevuld; vul aan wat ontbreekt.
        De gegevens worden per klant bewaard; alle versies en de stand van ondertekenen vind je terug in <b>Sales &gt; Contractdocumenten</b>.</div>
      {alles.length ? <Msg kind="warn">Nog aan te vullen: {alles.map((x) => x.l).join(', ')}.</Msg> : <Msg kind="ok">Alle gegevens zijn compleet.</Msg>}
      <Sectie titel="1. Gegevens van de klant">
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="Statutaire naam (zoals bij de KvK)" v={v.naam} on={z('naam')} w={260} mist={m('naam')} ph="bijv. Stichting Voorbeeld" />
          <Veld l="Korte naam in de tekst (hierna ...)" v={v.kort} on={z('kort')} w={180} mist={m('kort')} />
          <Veld l="KvK-nummer" v={v.kvk} on={z('kvk')} w={110} mist={m('kvk')} ph="8 cijfers" />
        </div>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="Adres" v={v.adres} on={z('adres')} w={240} mist={m('adres')} /><Veld l="Postcode" v={v.postcode} on={z('postcode')} w={100} mist={m('postcode')} />
          <Veld l="Plaats" v={v.plaats} on={z('plaats')} w={160} mist={m('plaats')} />
        </div>
        <Veld l="Omschrijving (optioneel, bijv. 'exploitant van ...')" v={v.omschrijving} on={z('omschrijving')} w={520} />
        {v.kvk === '' && <div className="hint">Het KvK-nummer staat niet in Autotask; zoek het op via kvk.nl en vul het hier in.</div>}
      </Sectie>

      <Sectie titel="2. Ondertekening door de klant">
        <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <Veld l="Naam ondertekenaar" v={v.ondertekenaar} on={z('ondertekenaar')} w={220} mist={m('ondertekenaar')} />
          <Veld l="Functie en bevoegdheid" v={v.functie} on={z('functie')} w={220} mist={m('functie')} ph="bijv. Directeur-bestuurder" />
          <Veld l="Plaats ondertekening" v={v.plaatsTeken} on={z('plaatsTeken')} w={150} />
          {v.beschikbareContacten?.length > 0 && <select value="" onChange={(e) => { const c = v.beschikbareContacten[+e.target.value]; if (c) setV({ ...v, ondertekenaar: c.naam, functie: c.rol || v.functie }); }}>
            <option value="">Kies uit Autotask...</option>
            {v.beschikbareContacten.map((c, i) => <option key={i} value={i}>{c.naam}{c.rol ? ` (${c.rol})` : ''}</option>)}
          </select>}
        </div>
        <div className="hint">Controleer de tekenbevoegdheid in het KvK-uittreksel van de klant.</div>
      </Sectie>

      <Sectie titel="3. Afspraken en dienstverlening">
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="Datum documenten" v={v.documentdatum} on={z('documentdatum')} w={150} type="date" />
          <Veld l="Ingangsdatum dienstverlening" v={v.ingangsdatum} on={z('ingangsdatum')} w={150} type="date" mist={m('ingangsdatum')} />
          <Veld l="Hoofdovereenkomst (offerte of contract)" v={v.overeenkomst} on={z('overeenkomst')} w={300} ph="bijv. Offerte IT-beheer en beveiliging" />
        </div>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div><label className="f">Pakket</label><select value={v.pakket || ''} onChange={(e) => z('pakket')(e.target.value)}>
            <option value="">(niet vermelden)</option>{Object.entries(s.packages || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
          <Veld l="Omvang (bijv. aantal gebruikers en servers)" v={v.omvang} on={z('omvang')} w={260} />
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={!!v.addendum} onChange={(e) => z('addendum')(e.target.checked)} />Er is een addendum bij de hoofdovereenkomst</label>
          {v.addendum && <Veld l="Datum addendum" v={v.addendumDatum} on={z('addendumDatum')} w={150} type="date" />}
        </div>
        {s.autotask?.pakket && <div className="hint">Pakket en omvang komen uit de contractsamenstelling in de app.</div>}
        <DienstenBlok v={v} setV={setV} />
      </Sectie>

      <Sectie titel="4. Contactpersonen van de klant voor incidenten en datalekken">
        <ContactLijst lijst={v.contacten || []} on={z('contacten')} beschikbaar={v.beschikbareContacten} mist={m('contacten')} />
      </Sectie>

      <Sectie titel="5. Subverwerkers (verwerkersovereenkomst, bijlage 3)" open={false}
        extra={<span className="hint" style={{ margin: '0 0 0 8px', fontWeight: 400 }}>{(v.subverwerkers || []).length} gekozen</span>}>
        <div className="hint" style={{ marginTop: 0 }}>Kies wat Justdata voor deze klant inzet. Met ondertekening geeft de klant toestemming voor precies deze lijst.
          <button className="linkknop" onClick={standaardSubs}>Standaard voor het pakket</button></div>
        {['Kaseya', 'Overig'].map((g) => (
          <div key={g}><div style={{ fontWeight: 700, marginTop: 6 }}>{g}</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', gap: 4 }}>
              {subs.filter((x) => x.groep === g).map((x) => (
                <label key={x.key} title={x.gegevens} style={{ display: 'flex', gap: 6, alignItems: 'center', cursor: 'pointer' }}>
                  <input type="checkbox" checked={(v.subverwerkers || []).includes(x.key)} onChange={() => kies(v.subverwerkers || [], z('subverwerkers'), x.key)} />
                  <span>{x.naam} <span className="hint" style={{ margin: 0 }}>· {x.functie}</span></span></label>))}
            </div></div>))}
        <div style={{ fontWeight: 700, marginTop: 8 }}>Andere subverwerker</div>
        {(v.extraSubverwerkers || []).map((x, i) => (
          <div key={i} className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <Veld l="Naam" v={x.naam} on={(w) => z('extraSubverwerkers')(v.extraSubverwerkers.map((y, n) => (n === i ? { ...y, naam: w } : y)))} w={160} />
            <Veld l="Functie" v={x.functie} on={(w) => z('extraSubverwerkers')(v.extraSubverwerkers.map((y, n) => (n === i ? { ...y, functie: w } : y)))} w={150} />
            <Veld l="Welke gegevens" v={x.gegevens} on={(w) => z('extraSubverwerkers')(v.extraSubverwerkers.map((y, n) => (n === i ? { ...y, gegevens: w } : y)))} w={300} />
            <Btn s icon={Trash2} style={{ flex: 'none', width: 'auto' }} onClick={() => z('extraSubverwerkers')(v.extraSubverwerkers.filter((_, n) => n !== i))} />
          </div>))}
        <Btn s icon={Plus} onClick={() => z('extraSubverwerkers')([...(v.extraSubverwerkers || []), { naam: '', functie: '', gegevens: '' }])}>Toevoegen</Btn>
      </Sectie>

      <Sectie titel="6. Back-up en herstel (SLA, bijlage B)" open={false}>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={v.backup?.m365 !== false} onChange={(e) => zb('backup', 'm365')(e.target.checked)} />Back-up van Microsoft 365 (Exchange, SharePoint, OneDrive, Teams)</label>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="Bewaartermijn (dagen)" v={v.backup?.retentieDagen} on={zb('backup', 'retentieDagen')} w={100} type="number" />
          <Veld l="RPO (uur)" v={v.backup?.rpoUren} on={zb('backup', 'rpoUren')} w={80} type="number" />
          <Veld l="RTO losse items (kantooruren)" v={v.backup?.rtoUren} on={zb('backup', 'rtoUren')} w={80} type="number" />
        </div>
        <label className="f">Overige back-upafspraken (bijv. servers of endpoints)</label>
        <textarea rows={2} value={v.backup?.overig || ''} onChange={(e) => zb('backup', 'overig')(e.target.value)} style={{ width: '100%' }} />
      </Sectie>

      <Sectie titel="7. Overige afspraken" open={false}>
        <label className="f">Locaties van verwerking (verwerkersovereenkomst)</label>
        <textarea rows={2} value={v.locaties || ''} onChange={(e) => z('locaties')(e.target.value)} style={{ width: '100%' }} />
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="Betrokkenen (wie zijn de gebruikers)" v={v.betrokkenen} on={z('betrokkenen')} w={300} ph="bijv. Medewerkers, vrijwilligers en ingehuurde krachten" />
          <Veld l="Bijzondere persoonsgegevens" v={v.bijzondereGegevens} on={z('bijzondereGegevens')} w={300} ph="leeg = niet bewust verwerkt" />
          <Veld l="Dagen voor teruggave na einde" v={v.exitDagen} on={z('exitDagen')} w={90} type="number" />
        </div>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="Vestigingen (SLA, bijlage A)" v={v.vestigingen} on={z('vestigingen')} w={300} ph="leeg = het adres hierboven" />
          <Veld l="Calamiteitenroute (P1 buiten kantoortijd)" v={v.calamiteitenroute} on={z('calamiteitenroute')} w={300} ph="leeg = standaardroute van Justdata" />
        </div>
        <label className="f">Afwijkingen van de standaard-SLA</label>
        <textarea rows={2} value={v.afwijkingen || ''} onChange={(e) => z('afwijkingen')(e.target.value)} style={{ width: '100%' }} placeholder="Geen" />
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Veld l="NDA: boete per schending (€)" v={v.nda?.perSchending} on={zb('nda', 'perSchending')} w={110} type="number" />
          <Veld l="per dag (€)" v={v.nda?.perDag} on={zb('nda', 'perDag')} w={90} type="number" />
          <Veld l="maximum (€)" v={v.nda?.maximum} on={zb('nda', 'maximum')} w={110} type="number" />
          <Veld l="geheimhouding na einde (jaar)" v={v.nda?.jaren} on={zb('nda', 'jaren')} w={90} type="number" />
        </div>
      </Sectie>

      <Sectie titel="8. Gegevens van Justdata" open={jMist.length > 0}
        extra={jMist.length ? <Chip k="o" style={{ marginLeft: 8 }}>aanvullen</Chip> : jGewijzigd ? <Chip k="b" style={{ marginLeft: 8 }}>niet opgeslagen</Chip> : null}>
        <JustdataGegevens v={jv} setV={setJv} mag={s.canSettings} mist={jMist.map((x) => x.k)} gewijzigd={jGewijzigd}
          onSaved={(nieuw) => { setS({ ...s, settings: nieuw }); setJv(nieuw); }} />
      </Sectie>

      <div className="card" style={{ padding: '8px 12px', marginTop: 10, background: 'var(--acl)' }}>
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center' }}>
          <b>Documenten:</b>
          {(s.docs || []).map((d) => (
            <label key={d.key} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input type="checkbox" checked={docs.includes(d.key)} onChange={() => kies(docs, setDocs, d.key)} />{d.name}
              {s.signed?.[d.key] ? <Chip k="g" title={`Getekend binnen ${s.signed[d.key].at}`}>getekend</Chip> : null}</label>))}
          <Btn s onClick={() => setDocs(docs.length === (s.docs || []).length ? [] : (s.docs || []).map((d) => d.key))}>
            {docs.length === (s.docs || []).length ? 'Niets' : 'Alles tegelijk'}</Btn>
        </div>
        <div className="hint" style={{ margin: '4px 0 0' }}>Elk document kan los of samen met de andere worden gemaakt en verstuurd (één envelop in Signify of één e-mail).
          {docs.includes('offerte') ? ' De regels van de offerte stel je samen in het offertevenster (kanspagina of Sales > Offerte maken).' : ''}</div>
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 }}>
          <b>Bestanden:</b>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('pdf')} onChange={() => kies(vorm, setVorm, 'pdf')} />PDF (om te tekenen)</label>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('docx')} onChange={() => kies(vorm, setVorm, 'docx')} />Word (om te bewerken)</label>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={bijlage} onChange={(e) => setBijlage(e.target.checked)} />PDF's ook als bijlage bij de {opportunityId ? 'kans' : 'klant'} in Autotask (niet bij een concept)</label>
        </div>
        {s.history?.length > 0 && <div className="hint" style={{ margin: '6px 0 0' }}>Laatst: {datumNl(s.history[0].at)}{s.history[0].by ? ` door ${s.history[0].by}` : ''} ({VERSIE_SOORT[s.history[0].kind] || 'gemaakt'}). {s.history.length} versie(s) in Sales &gt; Contractdocumenten.</div>}
      </div>
      {sign?.configured && <div style={{ marginTop: 10 }}><SignifyLijst companyId={companyId} kaal opnieuw={signGen} /></div>}
      {(alles.length > 0 || !docs.length) && (
        <div className="msg warn" style={{ marginTop: 10 }}>
          <b>Nog nodig voordat je kunt maken of versturen:</b>{' '}
          {!docs.length && <span>kies minstens één document. </span>}
          {alles.map((x) => <button key={`${x.sec}-${x.k}`} type="button" className="linkknop" style={{ marginRight: 10 }} onClick={() => naarSectie(x.sec)}>{x.l} (stap {x.sec})</button>)}
          {jMist.length > 0 && !s.canSettings && <div className="hint" style={{ margin: '4px 0 0' }}>De gegevens van Justdata vult de directie aan.</div>}
        </div>)}
      <div className="foot" style={{ flexWrap: 'wrap' }}>
        <button className="btn" onClick={() => close(null)}>Sluiten</button>
        <Btn onClick={opslaan}>Alleen opslaan</Btn>
        {alles.length > 0 && <Btn disabled={!docs.length || !vorm.length} onClick={() => maken(true)} title="Met [invullen] op de open plekken; niet om te laten tekenen">Als concept maken</Btn>}
        <Btn icon={Mail} disabled={!docs.length || alles.length > 0} onClick={() => verder('mail')} title="De PDF's per e-mail naar een contactpersoon van de klant (zelf laten tekenen)">Per e-mail naar de klant</Btn>
        {sign?.configured && <Btn icon={FileSignature} disabled={!docs.length || alles.length > 0} onClick={() => verder('signify')}
          title="De PDF's als één envelop via Signify ter ondertekening naar de klant sturen">Ter ondertekening via Signify</Btn>}
        <button className="btn p" disabled={!docs.length || !vorm.length || alles.length > 0} onClick={() => maken(false)}
          title="PDF en/of Word maken in Downloads (en als bijlage in Autotask)">Documenten maken</button>
      </div>
    </>);
}

// ---------------------------------------------------------------- per e-mail naar een contactpersoon van de klant
// Kiest vanzelf de ondertekenaar (of de primaire contactpersoon) uit Autotask; een nieuw adres kan bij de contactpersoon worden opgeslagen.
export function MailVersturen({ companyId, company, opportunityId, data, docs, docNamen, close, reminder }) {
  const c0 = contactVoorstel(data);
  const [aan, setAan] = useState({ contactId: c0?.id || null, name: c0?.naam || data.ondertekenaar || '', email: c0?.email || '' });
  const [bericht, setBericht] = useState({ eigen: '', heel: null });
  const [std, setStd] = useState('');
  useEffect(() => { api('sa.docs.mail', { companyId, docs, data, reminder: !!reminder, preview: true }, { quiet: true }).then((r) => setStd(r.text || '')).catch(() => {}); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const voornaam = (aan.name || '').trim().split(' ')[0];
  const standaard = std.replaceAll('{naam}', voornaam || '...');
  const namen = docs.map((d) => docNamen[d] || d);
  const mailOk = /^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$/i.test(aan.email.trim());
  const stuur = async () => {
    const r = await act('sa.docs.mail', { companyId, opportunityId, docs, data, to: aan, message: std ? berichtTekst(standaard, bericht).trim() || null : null, saveContact: aan.saveContact !== false, reminder: !!reminder },
      { msg: 'Documenten maken en mailen...' });
    if (r) { toast(`Verstuurd naar ${r.to}.`, 'g'); close(r); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{reminder ? <BellRing size={18} /> : <Mail size={18} />}{reminder ? 'Herinnering per e-mail' : 'Per e-mail naar de klant'}: {data.kort || company}</h3>
      {reminder && <Msg kind="info">De documenten gaan opnieuw mee, met een vriendelijke herinnering om ze getekend terug te sturen. De herinnering komt in de historie.</Msg>}
      <div className="hint" style={{ marginTop: 0 }}>De app maakt de PDF's ({namen.join(', ')}) en mailt ze namens jou (in je Verzonden items). Komt het getekende exemplaar terug, vink het dan af in Sales &gt; Contractdocumenten.
        {data.ondertekenaar ? ` In de documenten staat ${data.ondertekenaar} als ondertekenaar.` : ''}</div>
      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <b style={{ color: 'var(--navy)' }}>Aan</b>
        <ContactKeuze data={data} value={aan} onChange={setAan} />
      </div>
      {std && <KlantBericht voornaam={voornaam} standaard={standaard} v={bericht} zet={setBericht} />}
      <div className="foot">
        <button className="btn" onClick={() => close(null)}>Terug</button>
        <Btn v="p" icon={Send} disabled={!aan.name.trim() || !mailOk} onClick={stuur}>Versturen</Btn>
      </div>
    </>);
}

// ---------------------------------------------------------------- status en historie per document (v2.104.13)
const STAND_ICON = { getekend: CheckCircle2, wacht: Send, geweigerd: Trash2 };
const tijd = (s) => (s ? `${datumNl(s)} ${String(s).slice(11, 16)}`.trim() : '');

// Per document: stand (Signify automatisch, anders de laatste handmatige of e-mailstatus), de hele historie en de acties
// herinnering / opnieuw versturen / status bijwerken. staat = docState uit sa.docs.lees of sa.docs.overzicht.
export function DocStatus({ companyId, company, opportunityId, staat, docs, namen = DOC_KORT, herlaad, compact, aanvullen }) {
  const [open, setOpen] = useState({});
  const lijst = (docs || Object.keys(staat || {})).filter((k) => staat?.[k] || !compact);
  if (!lijst.length) return null;
  // Ontbreekt er nog iets in dit document, dan eerst dat aanvullen: anders schrijf je een hele mail en weigert het versturen pas daarna
  const metGegevens = async (k, fn) => {
    const s = await api('sa.docs.lees', { companyId, opportunityId }).catch((e) => { toast(e.message, 'e'); return null; });
    const mist = (s?.missing || []).filter((m) => m.docs.includes(k));
    if (mist.length) {
      if (await ask(`In dit document ontbreekt nog:\n${mist.map((m) => `- ${m.label}`).join('\n')}\n\nVul dit eerst aan; daarna kun je het versturen.`, 'Nu aanvullen', false, 'Nog niet compleet')) {
        await (aanvullen || contractDocs)({ companyId, company, opportunityId });   // de offerte heeft een eigen venster
        if (herlaad) herlaad();
      }
      return;
    }
    if (s) { const r = await fn(s); if (r && herlaad) herlaad(); }
  };
  const perMail = (k, reminder) => metGegevens(k, (s) => openModal((close) => <MailVersturen companyId={companyId} company={company} opportunityId={opportunityId}
    data={s.data} docs={[k]} docNamen={namen} reminder={reminder} close={close} />, { xl: true }));
  const viaSignify = (k, st) => metGegevens(k, (s) => openModal((close) => <SignifyVersturen companyId={companyId} company={company} opportunityId={opportunityId}
    data={s.data} docs={[k]} docNamen={namen} replaces={st?.via === 'signify' && st?.state === 'wacht' ? st.envelope : null} close={close} />, { xl: true }));
  const herinnerSignify = async (st) => {
    const r = await act('sa.sign.herinneren', { documentId: st.envelope }, { msg: 'Herinnering sturen...' });
    if (r) { toast(r.via === 'signify' ? `Herinnering via Signify naar ${r.to}.` : `Herinnering per e-mail naar ${r.to} (met verwijzing naar de mail van Signify).`, 'g'); if (herlaad) herlaad(); }
  };
  const bijwerken = async (k) => {
    const r = await openModal((close) => <StatusVenster companyId={companyId} opportunityId={opportunityId} doc={k} naam={namen[k] || k} close={close} />);
    if (r && herlaad) herlaad();
  };
  return (
    <div className="list">
      {lijst.map((k) => {
        const st = staat?.[k] || { state: 'geen', label: 'Nog niet gemaakt', color: '' };
        const Icon = STAND_ICON[st.state] || FileText;
        const tl = st.timeline || [];
        // op meer manieren verstuurd (bijv. per e-mail en via Signify): elke verzendwijze met haar eigen stand
        const kanalen = st.channels || [];
        const sig = kanalen.find((x) => x.via === 'signify') || (st.via === 'signify' ? st : null);
        const wachtSig = sig && sig.state === 'wacht' && sig.envelope ? sig : null;
        const wachtMail = kanalen.length ? kanalen.some((x) => x.via !== 'signify' && x.state === 'wacht') : st.state === 'wacht' && st.via !== 'signify';
        const viaMail = kanalen.length ? kanalen.some((x) => x.via === 'e-mail') : st.via === 'e-mail';
        return (
          <div key={k} className="li" style={{ alignItems: 'flex-start', flexDirection: 'column', gap: 4 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', width: '100%' }}>
              <Icon size={15} /><b>{namen[k] || DOC_KORT[k] || k}</b>
              {!kanalen.length && <><Chip k={st.color}>{st.label}</Chip>
                {st.at && st.state !== 'getekend' && <span className="hint" style={{ margin: 0 }}>{tijd(st.at)}</span>}</>}
              {kanalen.length > 0 && <span className="hint" style={{ margin: 0 }}>Op {kanalen.length} manieren verstuurd:</span>}
              {tl.length > 0 && <button type="button" className="linkknop" style={{ marginLeft: 'auto' }} onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))}>
                {open[k] ? <ChevronDown size={12} /> : <ChevronRight size={12} />}<History size={12} /> Historie ({tl.length})</button>}
            </div>
            {kanalen.length > 0 && <div style={{ display: 'flex', flexDirection: 'column', gap: 3, paddingLeft: 23 }}>
              {kanalen.map((x) => <div key={x.via} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                {x.via === 'signify' ? <FileSignature size={13} /> : <Mail size={13} />}<Chip k={x.color}>{x.label}</Chip>
                <span className="hint" style={{ margin: 0 }}>{tijd(x.at)}</span></div>)}
            </div>}
            {open[k] && <div className="sg-tijdlijn" style={{ width: '100%' }}>
              {tl.map((e, i) => <div key={i}><span className="hint" style={{ margin: 0, minWidth: 118, display: 'inline-block' }}>{tijd(e.at)}</span> {e.text}{e.by ? <span className="hint" style={{ margin: 0 }}> · {e.by}</span> : null}</div>)}
            </div>}
            {st.state !== 'geen' && <div className="btns" style={{ margin: 0 }}>
              {wachtSig && <Btn s icon={BellRing} onClick={() => herinnerSignify(wachtSig)}>Herinnering (Signify)</Btn>}
              {wachtMail && <Btn s icon={BellRing} onClick={() => perMail(k, true)}>Herinnering per e-mail</Btn>}
              {!['getekend', 'concept'].includes(st.state) && <Btn s icon={FileSignature} onClick={() => viaSignify(k, st)} title={wachtSig ? 'Nieuwe envelop; de oude wordt ingetrokken' : 'Ter ondertekening via Signify'}>
                {sig ? 'Opnieuw via Signify' : 'Via Signify'}</Btn>}
              {!['getekend', 'concept'].includes(st.state) && <Btn s icon={Mail} onClick={() => perMail(k, false)}>{viaMail ? 'Opnieuw per e-mail' : 'Per e-mail'}</Btn>}
              <Btn s icon={Pencil} onClick={() => bijwerken(k)} title="Buiten Signify: verstuurd per post/eigen e-mail, getekend ontvangen, geweigerd of een notitie">Status bijwerken</Btn>
            </div>}
          </div>);
      })}
    </div>);
}

function StatusVenster({ companyId, opportunityId, doc, naam, close }) {
  const [v, setV] = useState({ kind: 'getekend', via: 'e-mail', date: new Date().toISOString().slice(0, 10), note: '' });
  const z = (k) => (w) => setV({ ...v, [k]: w });
  const opslaan = async () => {
    const r = await act('sa.docs.status', { companyId, opportunityId: opportunityId || null, docs: [doc], ...v }, { msg: 'Status bijwerken...' });
    if (r) { toast('Status bijgewerkt.', 'g'); close(r); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} />Status bijwerken: {naam}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor wat buiten Signify gebeurt. Elke wijziging komt in de historie, met jouw naam.</div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
        <div><label className="f">Wat is er gebeurd?</label>
          <select value={v.kind} onChange={(e) => z('kind')(e.target.value)}>
            <option value="verstuurd">Verstuurd naar de klant</option><option value="herinnerd">Herinnering gestuurd</option>
            <option value="getekend">Getekend exemplaar ontvangen</option><option value="geweigerd">Klant tekent niet / geweigerd</option>
            <option value="open">Terug naar open (getekend weghalen)</option><option value="notitie">Alleen een notitie</option></select></div>
        {['verstuurd', 'herinnerd', 'getekend'].includes(v.kind) && <div><label className="f">Hoe?</label>
          <select value={v.via} onChange={(e) => z('via')(e.target.value)}>
            <option value="e-mail">per e-mail (buiten de app)</option><option value="post">per post</option><option value="persoonlijk">persoonlijk</option><option value="anders">anders</option></select></div>}
        <div><label className="f">Datum</label><input type="date" value={v.date} onChange={(e) => z('date')(e.target.value)} /></div>
      </div>
      <label className="f">Notitie (optioneel)</label>
      <textarea rows={3} value={v.note} onChange={(e) => z('note')(e.target.value)} style={{ width: '100%' }} placeholder="bijv. getekend retour per post, scan opgeslagen in IT Glue" />
      {v.kind === 'getekend' && <div className="hint">Het document staat daarna op <b>getekend</b>. Zet de scan van het getekende exemplaar zo nodig als bijlage bij de kans in Autotask.</div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" onClick={opslaan}>Opslaan</button></div>
    </>);
}

// ---------------------------------------------------------------- Sales > Contractdocumenten: alles terugvinden
// Per klant de stap in het proces (gegevens -> gemaakt -> verstuurd -> getekend = Go), alle versies (openen of weghalen),
// de Signify-enveloppen met historie (weghalen = ook in Signify) en handmatig afvinken wat per e-mail getekend terugkwam.
const STAPPEN = [
  { k: '', l: 'Alle' },
  { k: 'gegevens', l: 'Gegevens / concept', in: ['gegevens', 'concept'] },
  { k: 'gemaakt', l: 'Gemaakt, niet verstuurd' },
  { k: 'tekenen', l: 'Wacht op ondertekening' },
  { k: 'getekend', l: 'Getekend (Go)' },
  { k: 'mislukt', l: 'Geweigerd / ingetrokken' },
];
const STAP_NR = { gegevens: 1, concept: 1, gemaakt: 2, tekenen: 3, mislukt: 3, getekend: 4 };
const STAP_KLEUR = { getekend: 'g', tekenen: 'b', mislukt: 'o', gemaakt: '', concept: '', gegevens: '' };

// v2.161: één statuslabel per klant in plaats van vier streepjes (zelfde stappen)
const STAP_PILL = { gegevens: ['mu', 'Gegevens ingevuld'], concept: ['mu', 'Concept'], gemaakt: ['b', 'Gemaakt, niet verstuurd'], tekenen: ['o', 'Wacht op ondertekening'],
  getekend: ['g', 'Getekend (Go)'], mislukt: ['r', 'Geweigerd / ingetrokken'] };

export function ContractDocsOverzicht({ onTelling }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [filter, setFilter] = useState('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(null);
  const [gen, setGen] = useState(0);
  const laad = (fresh) => api('sa.docs.overzicht', { fresh: !!fresh }, fresh ? {} : { quiet: true })
    .then((r) => { setD(r); setFout(''); setGen((g) => g + 1); if (onTelling) onTelling(r.counts?.tekenen || 0); })
    .catch((e) => setFout(e.message));
  useEffect(() => { laad(false); }, []);
  if (fout && !d) return <Msg kind="warn">{fout}</Msg>;
  if (!d) return <Loading text="Contractdocumenten ophalen..." />;
  const stapIn = (x, f) => !f || (STAPPEN.find((s) => s.k === f)?.in || [f]).includes(x.step);
  const tel = (f) => d.customers.filter((x) => stapIn(x, f)).length;
  const zoek = q.trim().toLowerCase();
  const lijst = d.customers.filter((x) => stapIn(x, filter) && (!zoek || x.company.toLowerCase().includes(zoek)));
  const nieuw = async () => { await contractDocsKiezen(); laad(false); };
  const KPI = { gegevens: ['', 'gegevens ingevuld of concept', 'Gegevens'], gemaakt: ['b', 'klaar om te versturen', 'Gemaakt'], tekenen: ['o', 'verstuurd, nog niet getekend', 'Tekenen'],
    getekend: ['g', 'Go: alles getekend', 'Getekend'], mislukt: ['r', 'opnieuw versturen', 'Mislukt'] };
  return (
    <div className="cd cd-overzicht">
      <KpiStrook className="cd-strook" label="Contractdocumenten per stap" items={[
        { key: 'alle', l: 'Klanten', n: d.customers.length, s: 'met contractdocumenten', on: !filter, onClick: () => setFilter(''), title: 'Klik: alle klanten' },
        ...STAPPEN.filter((s) => s.k).map((s) => { const [k, sub, kort] = KPI[s.k] || ['b', '', s.l]; const n = tel(s.k); return { key: s.k, l: kort, n, s: sub, k: k || undefined, stil: !n, on: filter === s.k, onClick: () => setFilter(filter === s.k ? '' : s.k), title: `${s.l}. Klik: alleen deze stap` }; }),
      ]} rechts={<><Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe documenten</Btn><Vernieuw s label="" title="Vernieuwen (ook de stand bij Signify opnieuw ophalen)" onClick={() => laad(true)} /></>} />
      <Filterbalk className="cd-werkbalk" label="Contractdocumenten zoeken">
        <div className="ts-zoek sw-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant..." aria-label="Zoek klant" /></div>
        <span className="cd-tip">{lijst.length} {lijst.length === 1 ? 'klant' : 'klanten'}{filter ? ` · ${STAPPEN.find((s) => s.k === filter)?.l.toLowerCase()}` : ''} · klik op een klant voor alle versies; verkeerd gemaakt? Haal de versie daar weg en maak hem opnieuw.</span>
      </Filterbalk>
      {fout && <Msg kind="warn">{fout}</Msg>}
      <div className="cd-lijst">
        {!lijst.length && (d.customers.length
          ? <Leeg icon={FileSignature} titel="Geen klanten in deze stap" uitleg={zoek ? 'Niets gevonden met deze zoekterm.' : 'Kies een andere stap in de strook.'}><Btn s onClick={() => { setFilter(''); setQ(''); }}>Alles tonen</Btn></Leeg>
          : <Leeg icon={FileSignature} titel="Nog geen contractdocumenten" uitleg="Begin met Nieuwe documenten (of vanuit een kans)."><Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe documenten</Btn></Leeg>)}
        {lijst.map((x) => {
          const [pk, pl] = STAP_PILL[x.step] || ['mu', x.stepText || 'Gegevens'];
          return (
          <div key={x.companyId} className={`cd-kaart s-${x.step}${open === x.companyId ? ' open' : ''}`}>
            <div className="cd-rij cd-rij2" role="button" tabIndex={0} aria-expanded={open === x.companyId} onClick={() => setOpen(open === x.companyId ? null : x.companyId)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(open === x.companyId ? null : x.companyId); } }}>
              <span className="cd-naam"><b>{x.company}</b><small>{x.step === 'getekend' ? (['nda', 'vwo', 'sla'].every((k) => x.signed?.[k]) ? 'Go: alles getekend' : 'Wat verstuurd is, is getekend') : x.stepText}{x.last ? ` · bijgewerkt ${datumNl(x.last)}` : ''}</small></span>
              <span className="cd-pill"><StatusPill k={pk} title={`Stap ${STAP_NR[x.step] || 1} van 4: gegevens · gemaakt · verstuurd · getekend`}>{pl}</StatusPill></span>
              <span className="cd-docs">
                {Object.keys(d.docs).map((k) => {
                  const env = x.envelopes.find((e) => (e.docs || []).includes(k));
                  const [st, tt, I] = x.signed?.[k] ? ['g', `Getekend ${x.signed[k].at || ''}`, CheckCircle2] : env?.status === 'SHARED' ? ['b', 'Wacht op ondertekening', FileSignature]
                    : x.versions.some((v) => (v.docs || []).includes(k)) ? ['m', 'Gemaakt, niet verstuurd', FileText] : ['x', 'Nog niet gemaakt', null];
                  return <span key={k} className={`cd-doc d-${st}`} title={`${DOC_KORT[k]}: ${tt}`}>{I && <I size={12} />}{k === 'vwo' ? 'VWO' : DOC_KORT[k]}</span>;
                })}
              </span>
              <span className="cd-mist">{x.missing > 0 && <Chip k="o">{x.missing} ontbreekt</Chip>}</span>
              {open === x.companyId ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
            </div>
            {open === x.companyId && <KlantDocs x={x} d={d} gen={gen} herlaad={() => laad(false)} />}
          </div>);
        })}
      </div>
    </div>);
}

function KlantDocs({ x, d, gen, herlaad }) {
  const bewerk = async () => { await contractDocs({ companyId: x.companyId, company: x.company, opportunityId: x.opportunityId }); herlaad(); };
  const openV = (v) => act('sa.docs.versie.open', { companyId: x.companyId, company: x.company, id: v.id }, { msg: 'Openen...' })
    .then((r) => {
      if (!r) return;
      const n = `${r.files.length} bestand(en)`;
      toast(r.source === 'autotask' ? `Opgehaald uit Autotask: ${n}.` : r.source === 'current' ? `Opnieuw gemaakt met de huidige gegevens van de klant: ${n}.`
        : r.remade ? `Opnieuw gemaakt uit de bewaarde gegevens: ${n}.` : 'Map geopend.', 'g');
    });
  const wegV = async (v) => {
    const tekst = `Versie van ${datumNl(v.at)} (${(v.docs || []).map((k) => DOC_KORT[k] || k).join(', ')}) weghalen? `
      + `De bestanden op deze computer${v.attached ? ' en de bijlagen in Autotask' : ''} worden verwijderd.`
      + (v.kind === 'mail' ? ' De e-mail zelf is al verstuurd en blijft bij de klant.' : '');
    if (!await ask(tekst, 'Weghalen', true)) return;
    const r = await act('sa.docs.versie.weg', { companyId: x.companyId, id: v.id }, { msg: 'Weghalen...' });
    if (r) { toast(r.errors?.length ? `Weggehaald, met opmerkingen: ${r.errors.join(' ')}` : 'Versie weggehaald.', r.errors?.length ? 'o' : 'g'); herlaad(); }
  };
  const wis = async () => {
    if (!await ask(`Alles van ${x.company} weghalen uit de contractdocumenten? Gegevens, versies en vinkjes gaan weg; enveloppen die nog niet getekend zijn worden ook in Signify ingetrokken en verwijderd. Getekende enveloppen blijven staan.`, 'Alles weghalen', true)) return;
    const r = await act('sa.docs.wissen', { companyId: x.companyId }, { msg: 'Weghalen...' });
    if (r) { toast(r.errors?.length ? r.errors.join(' ') : 'Alles weggehaald.', r.errors?.length ? 'o' : 'g'); herlaad(); }
  };
  return (
    <div className="cd-detail">
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 14 }}>
        <div>
          <b className="cd-kop"><History size={15} />Versies</b>
          {!x.versions.length && <div className="hint">Nog niets gemaakt; alleen de gegevens zijn bewaard.</div>}
          <div className="list" style={{ marginTop: 4 }}>
            {x.versions.map((v) => (
              <div key={v.id} className="li" style={{ alignItems: 'flex-start' }}>
                {v.kind === 'mail' ? <Mail size={15} /> : v.kind === 'signify' || v.kind === 'weg' ? <FileSignature size={15} /> : <FileText size={15} />}
                <span className="m">
                  <b>{VERSIE_SOORT[v.kind] || 'gemaakt'}</b>{v.concept ? <Chip k="o" style={{ marginLeft: 6 }}>concept</Chip> : null}
                  <div className="hint" style={{ margin: 0 }}>
                    {datumNl(v.at)} {String(v.at || '').slice(11, 16)}{v.by ? ` · ${v.by}` : ''} · {(v.docs || []).map((k) => DOC_KORT[k] || k).join(', ')}
                    {v.mailedTo ? ` · aan ${typeof v.mailedTo === 'object' ? [v.mailedTo.name, v.mailedTo.email && `(${v.mailedTo.email})`].filter(Boolean).join(' ') : v.mailedTo}` : ''}{v.attached ? ' · bijlage in Autotask' : ''}
                    {v.removed ? ` · '${v.removed.title}' (${v.removed.status === 'SHARED' ? 'was verstuurd, ingetrokken' : String(v.removed.status || '').toLowerCase()})` : ''}
                  </div>
                </span>
                {(v.kind === 'bestand' || v.kind === 'mail') && <span style={{ display: 'flex', gap: 4 }}>
                  <Btn s icon={FolderOpen} onClick={() => openV(v)} title={v.snapshot ? 'Map openen; staan de bestanden niet meer op deze computer, dan opnieuw gemaakt uit de bewaarde gegevens' : 'Map openen'}>Openen</Btn>
                  <Btn s icon={Trash2} onClick={() => wegV(v)}>Weghalen</Btn>
                </span>}
              </div>))}
          </div>
          <div style={{ marginTop: 10 }}>
            <b className="cd-kop"><CheckCircle2 size={15} />Status per document</b>
            <div className="hint" style={{ margin: '0 0 4px' }}>Via Signify werkt de status zichzelf bij. Buiten Signify verstuurd (post, eigen e-mail, persoonlijk)? Werk de status hier bij.</div>
            <DocStatus companyId={x.companyId} company={x.company} opportunityId={x.opportunityId} staat={x.docState || {}}
              docs={Object.keys(d.docs)} namen={d.docs} herlaad={herlaad} />
          </div>
        </div>
        <div>
          <b className="cd-kop"><FileSignature size={15} />Signify (digitaal ondertekenen)</b>
          {d.signify ? <SignifyLijst companyId={x.companyId} kaal opnieuw={gen} onWijzig={herlaad} /> : <div className="hint">Signify is niet gekoppeld (Instellingen).</div>}
        </div>
      </div>
      <div className="btns" style={{ marginTop: 10 }}>
        <Btn v="p" icon={FileText} onClick={bewerk}>Gegevens aanpassen / opnieuw maken / versturen</Btn>
        {d.canWipe && <Btn icon={Trash2} onClick={wis} style={{ marginLeft: 'auto' }}>Alles van deze klant weghalen</Btn>}
      </div>
    </div>);
}
