// Contractdocumenten voor een nieuwe klant (Sales): geheimhoudingsovereenkomst (NDA), verwerkersovereenkomst en SLA.
// Alles wat Autotask al weet staat voorgevuld (bedrijf, contactpersonen, kans, pakket uit de contractsamenstelling); de medewerker
// vult aan wat ontbreekt (bijv. KvK-nummer en ondertekenaar) en maakt de documenten als PDF (om te tekenen) en/of Word (om te bewerken).
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, FileSignature, FileText, FolderOpen, Plus, Search, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { SignifyLijst, SignifyVersturen, signifyStatus } from './Signify.jsx';

const DOC_KORT = { nda: 'NDA', vwo: 'Verwerkersovereenkomst', sla: 'SLA' };
const datumNl = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');

// Venster openen vanuit een kans, na een nieuwe klant of via de knop in Sales
export function contractDocs({ companyId, company, opportunityId }) {
  return openModal((close) => <ContractDocsVenster companyId={companyId} company={company} opportunityId={opportunityId} close={close} />, { wide: true });
}

// Eerst een klant kiezen (knop 'Contractdocumenten' bovenin Sales)
export async function contractDocsKiezen() {
  const k = await openModal((close) => <KlantKiezen close={close} />);
  if (k) contractDocs({ companyId: k.id, company: k.name });
}

function KlantKiezen({ close }) {
  const [q, setQ] = useState('');
  const [lijst, setLijst] = useState([]);
  const t = useRef(null);
  useEffect(() => {
    clearTimeout(t.current);
    if (q.trim().length < 2) { setLijst([]); return undefined; }
    t.current = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(t.current);
  }, [q]);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />Contractdocumenten: klant kiezen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor welke klant maak je de NDA, verwerkersovereenkomst en SLA? Nieuwe klant? Maak die eerst aan met <b>Nieuwe klant</b>.</div>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant in Autotask..." /></div>
      <div className="list" style={{ maxHeight: 320, marginTop: 8 }}>
        {lijst.map((c) => <div key={c.id} className="li" onClick={() => close(c)}><span className="m"><b>{c.name}</b></span></div>)}
        {q.trim().length >= 2 && !lijst.length && <div className="hint" style={{ padding: 10 }}>Geen klant gevonden.</div>}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

// Kaart op de kanspagina: stand van de documenten van deze klant
export function ContractDocsKaart({ o }) {
  const [s, setS] = useState(null);
  const [gen, setGen] = useState(0);
  const laad = () => { setGen((g) => g + 1); if (o.companyId) api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then(setS).catch(() => setS({ error: true })); };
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
      <div className="hint" style={{ marginTop: 6 }}>NDA, verwerkersovereenkomst en SLA, specifiek voor {o.company}.</div>
      {!s ? <div className="hint">Laden...</div> : s.error ? null : (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {(s.docs || []).map((d) => s.signed?.[d.key] ? <Chip key={d.key} k="g">{DOC_KORT[d.key]} getekend</Chip>
            : laatst?.docs?.includes(d.key) ? <Chip key={d.key} k="b">{DOC_KORT[d.key]} gemaakt</Chip> : <Chip key={d.key}>{DOC_KORT[d.key]} nog niet</Chip>)}
          {laatst && <span className="hint" style={{ margin: 0 }}>laatst {datumNl(laatst.at)}{laatst.concept ? ' (concept)' : ''}{laatst.by ? ` door ${laatst.by}` : ''}</span>}
          {s.missing?.length > 0 && <Chip k="o">{s.missing.length} gegeven(s) ontbreken</Chip>}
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

function Sectie({ titel, children, open = true, extra }) {
  return (
    <details open={open} className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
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

function JustdataGegevens({ s, mag, mist, onSaved }) {
  const [v, setV] = useState(s);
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
        <Veld l="Ondertekenaar (bijv. voorletters en achternaam)" v={v.ondertekenaar} on={z('ondertekenaar')} w={260} mist={m('ondertekenaar')} />
        <Veld l="Functie" v={v.functie} on={z('functie')} w={160} mist={m('functie')} />
      </div>
      <label className="f" style={{ marginTop: 8, ...(m('contacten') ? { color: 'var(--or)' } : {}) }}><b>Incidentcontacten van Justdata</b> (verwerkersovereenkomst, bijlage 4)</label>
      <ContactLijst lijst={v.contacten || []} on={z('contacten')} />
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
      <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" onClick={opslaan}>Gegevens van Justdata opslaan</Btn></div>
    </>);
}

function ContractDocsVenster({ companyId, company, opportunityId, close }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState(null);
  const [docs, setDocs] = useState(['nda', 'vwo', 'sla']);
  const [vorm, setVorm] = useState(['pdf', 'docx']);
  const [bijlage, setBijlage] = useState(true);
  const [klaar, setKlaar] = useState(null);
  const [fout, setFout] = useState('');
  const [sign, setSign] = useState(null);
  const [signGen, setSignGen] = useState(0);
  const [signOpen, setSignOpen] = useState(false);
  useEffect(() => { signifyStatus().then(setSign); }, []);
  const laad = () => api('sa.docs.lees', { companyId, opportunityId }).then((x) => { setS(x); setV(x.data); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []);
  if (fout) return <><h3>Contractdocumenten</h3><Msg kind="warn">{fout}</Msg><div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div></>;
  if (!s || !v) return <><h3>Contractdocumenten voor {company}</h3><Loading text="Gegevens ophalen uit Autotask..." /></>;
  const z = (k) => (w) => setV({ ...v, [k]: w });
  const zb = (groep, k) => (w) => setV({ ...v, [groep]: { ...(v[groep] || {}), [k]: w } });
  // Ontbrekend live berekenen (zelfde regels als de server) zodat het formulier direct meeloopt
  const mist = [];
  const leeg = (w) => w === undefined || w === null || String(w).trim() === '';
  [['naam', 'Statutaire naam'], ['kort', 'Korte naam'], ['adres', 'Adres'], ['postcode', 'Postcode'], ['plaats', 'Plaats'], ['kvk', 'KvK-nummer'],
    ['ondertekenaar', 'Ondertekenaar klant'], ['functie', 'Functie ondertekenaar'], ['ingangsdatum', 'Ingangsdatum']].forEach(([k, l]) => { if (leeg(v[k])) mist.push({ k, l, who: 'klant' }); });
  if (v.kvk && String(v.kvk).replace(/\D/g, '').length !== 8) mist.push({ k: 'kvk', l: 'KvK-nummer heeft geen 8 cijfers', who: 'klant' });
  if (!(v.contacten || []).some((c) => !leeg(c.naam) && !leeg(c.tel)) && (docs.includes('vwo') || docs.includes('sla'))) mist.push({ k: 'contacten', l: 'Incidentcontact klant', who: 'klant' });
  if (docs.includes('vwo') && !(v.subverwerkers || []).length) mist.push({ k: 'subverwerkers', l: 'Subverwerkers', who: 'klant' });
  const j = s.settings;
  const jMist = [];
  [['naam', 'Naam Justdata'], ['adres', 'Adres Justdata'], ['kvk', 'KvK Justdata'], ['ondertekenaar', 'Ondertekenaar Justdata'], ['functie', 'Functie ondertekenaar Justdata']]
    .forEach(([k, l]) => { if (leeg(j[k])) jMist.push({ k, l, who: 'justdata' }); });
  if (docs.includes('vwo') && !(j.contacten || []).some((c) => !leeg(c.naam) && !leeg(c.tel))) jMist.push({ k: 'contacten', l: 'Incidentcontacten Justdata', who: 'justdata' });
  const alles = [...mist, ...jMist];
  const m = (k) => mist.some((x) => x.k === k);
  const kies = (lijst, set, k) => set(lijst.includes(k) ? lijst.filter((x) => x !== k) : [...lijst, k]);
  const subs = s.subprocessors || [];
  const standaardSubs = () => {
    const orde = { none: 0, extra: 1, extraPlus: 2 };
    const n = v.pakket in orde ? orde[v.pakket] : -1;
    z('subverwerkers')(subs.filter((x) => x.altijd || (x.niveau && n >= orde[x.niveau])).map((x) => x.key));
  };

  const maken = async (concept) => {
    const r = await act('sa.docs.maken', { companyId, opportunityId, data: v, docs, formats: vorm, attach: bijlage, concept: !!concept },
      { msg: 'Contractdocumenten maken...' });
    if (r) { setKlaar(r); toast(r.concept ? 'Concept gemaakt.' : 'Contractdocumenten gemaakt.', 'g'); }
  };
  const opslaan = async () => { if (await act('sa.docs.opslaan', { companyId, data: v }, { msg: 'Opslaan...' })) toast('Gegevens bewaard.', 'g'); };
  const viaSignify = () => setSignOpen(true);
  const getekend = async (key, aan) => { const r = await act('sa.docs.getekend', { companyId, doc: key, signed: aan }, { nobusy: true }); if (r) setS({ ...s, signed: r.signed }); };

  if (signOpen) {
    return <SignifyVersturen companyId={companyId} company={company} opportunityId={opportunityId} data={v} docs={docs}
      docNamen={Object.fromEntries((s.docs || []).map((d) => [d.key, d.name]))}
      close={(r) => { setSignOpen(false); if (r) { setSignGen((g) => g + 1); laad(); } }} />;
  }
  if (klaar) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Contractdocumenten voor {v.kort || company}</h3>
        {klaar.concept && <Msg kind="warn">Gemaakt als <b>concept</b>: ontbrekende gegevens staan als [invullen] in de documenten. Vul ze aan en maak de documenten opnieuw voordat je ze laat tekenen.</Msg>}
        <div className="list" style={{ marginTop: 6 }}>
          {klaar.files.map((f) => <div key={f.path} className="li"><FileText size={15} /><span className="m"><b>{f.name}</b><div className="hint" style={{ margin: 0 }}>{f.format === 'pdf' ? (klaar.concept ? 'PDF (concept, niet laten tekenen)' : 'PDF, om te laten tekenen') : 'Word, om nog te bewerken'}</div></span></div>)}
        </div>
        <div className="hint">Opgeslagen in {klaar.folder}{klaar.attached ? '; de PDF\'s staan ook als bijlage bij de ' + (opportunityId ? 'kans' : 'klant') + ' in Autotask.' : '.'}</div>
        {klaar.attachError && <Msg kind="warn">Bijlage in Autotask niet gelukt: {klaar.attachError}</Msg>}
        <div className="hint">{sign?.configured ? 'Laten tekenen gaat het makkelijkst met Ter ondertekening via Signify (terug naar de gegevens). ' : ''}Stuur de PDF's anders zelf naar de klant om te tekenen. Is een getekend document terug, vink het dan aan in dit venster (open het opnieuw vanuit de kans) of zet het als bijlage bij de kans.</div>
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
        De gegevens worden per klant bewaard, zodat je de documenten later opnieuw kunt maken.</div>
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
        extra={jMist.length ? <Chip k="o" style={{ marginLeft: 8 }}>aanvullen</Chip> : null}>
        <JustdataGegevens s={j} mag={s.canSettings} mist={jMist.map((x) => x.k)} onSaved={(nieuw) => setS({ ...s, settings: nieuw })} />
      </Sectie>

      <div className="card" style={{ padding: '8px 12px', marginTop: 10, background: 'var(--acl)' }}>
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center' }}>
          <b>Maken:</b>
          {(s.docs || []).map((d) => (
            <label key={d.key} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input type="checkbox" checked={docs.includes(d.key)} onChange={() => kies(docs, setDocs, d.key)} />{d.name}
              {s.signed?.[d.key] ? <Chip k="g" title={`Getekend binnen ${s.signed[d.key].at}`}>getekend</Chip> : null}</label>))}
        </div>
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 }}>
          <b>Als:</b>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('pdf')} onChange={() => kies(vorm, setVorm, 'pdf')} />PDF (om te tekenen)</label>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={vorm.includes('docx')} onChange={() => kies(vorm, setVorm, 'docx')} />Word (om te bewerken)</label>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={bijlage} onChange={(e) => setBijlage(e.target.checked)} />PDF's ook als bijlage bij de {opportunityId ? 'kans' : 'klant'} in Autotask (niet bij een concept)</label>
        </div>
        {s.history?.length > 0 && (
          <div style={{ marginTop: 6, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="hint" style={{ margin: 0 }}>Laatst gemaakt {datumNl(s.history[0].at)}{s.history[0].by ? ` door ${s.history[0].by}` : ''}. Getekend terug?</span>
            {(s.docs || []).map((d) => <label key={d.key} style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
              <input type="checkbox" checked={!!s.signed?.[d.key]} onChange={(e) => getekend(d.key, e.target.checked)} />{DOC_KORT[d.key]}</label>)}
          </div>)}
      </div>
      {sign?.configured && <div style={{ marginTop: 10 }}><SignifyLijst companyId={companyId} kaal opnieuw={signGen} /></div>}
      <div className="foot">
        <button className="btn" onClick={() => close(null)}>Sluiten</button>
        <Btn onClick={opslaan}>Alleen opslaan</Btn>
        {sign?.configured && <Btn icon={FileSignature} disabled={!docs.length || alles.length > 0} onClick={viaSignify}
          title={alles.length ? 'Vul eerst de ontbrekende gegevens aan' : 'De PDF\'s als één envelop via Signify ter ondertekening naar de klant sturen'}>Ter ondertekening via Signify</Btn>}
        {alles.length > 0 && <Btn disabled={!docs.length || !vorm.length} onClick={() => maken(true)} title="Met [invullen] op de open plekken; niet om te laten tekenen">Als concept maken</Btn>}
        <button className="btn p" disabled={!docs.length || !vorm.length || alles.length > 0} onClick={() => maken(false)}
          title={alles.length ? 'Vul eerst de ontbrekende gegevens aan' : ''}>Documenten maken</button>
      </div>
    </>);
}
