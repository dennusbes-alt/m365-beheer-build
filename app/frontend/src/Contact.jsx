// Contactgegevens bij een ticket: contactpersoon, klant en locatie (bellen, mailen, langsgaan), elk met een kopieerknop.
import { useEffect, useState } from 'react';
import { Contact as ContactIcoon, Copy, UserPlus } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

export const contactInfo = (t) => openModal((close) => <ContactInfo t={t} close={close} />);

function Regel({ l, w }) {
  if (!w) return null;
  const kopie = async () => { try { await navigator.clipboard.writeText(w); toast('Gekopieerd.', 'g'); } catch { toast('Kopiëren lukt niet; selecteer de tekst.', 'e'); } };
  return <div className="mk-rij" style={{ alignItems: 'center' }}><span>{l}</span><span style={{ display: 'flex', gap: 8, alignItems: 'center' }}><b style={{ userSelect: 'text', color: 'var(--sl)' }}>{w}</b><Btn s icon={Copy} onClick={kopie} title="Kopiëren" /></span></div>;
}

function ContactInfo({ t, close }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('sd.contact', { id: t.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, [t.id]);
  const c = d?.contact; const b = d?.company; const l = d?.location;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ContactIcoon size={18} />Contactgegevens</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number || t.ref} · {t.title}</div>
      {!d ? <Loading text="Contactgegevens ophalen uit Autotask..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        {c ? <><label className="f">Contactpersoon</label><Regel l="Naam" w={c.name} /><Regel l="Functie" w={c.title} /><Regel l="Mobiel" w={c.mobile} /><Regel l="Telefoon" w={c.phone} /><Regel l="Telefoon 2" w={c.phone2} />
          <Regel l="E-mail" w={c.email} /><Regel l="E-mail 2" w={c.email2} /><Regel l="Adres" w={c.address} /><Regel l="Kamer" w={c.room} /></>
          : <Msg kind="info">Dit ticket heeft geen contactpersoon in Autotask.</Msg>}
        {l && <><label className="f">Locatie</label><Regel l="Naam" w={l.name} /><Regel l="Adres" w={l.address} /><Regel l="Kamer" w={l.room} /><Regel l="Telefoon" w={l.phone} /></>}
        <label className="f">Klant</label><Regel l="Naam" w={b.name} /><Regel l="Telefoon" w={b.phone} /><Regel l="Adres" w={b.address} /><Regel l="Website" w={b.web} />
      </>}
      <div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div>
    </>);
}

// Snel een contactpersoon aanmaken in Autotask (in een venster of formulier): alleen naam verplicht, e-mail en telefoon optioneel.
// onKlaar(contact) na aanmaken; onAnnuleer() terug.
export function ContactSnel({ bedrijf, onKlaar, onAnnuleer, start = '' }) {
  const w = start.trim().split(/\s+/);
  const [v, setV] = useState({ firstName: start.includes('@') ? '' : w[0] || '', lastName: start.includes('@') ? '' : w.slice(1).join(' '),
    email: start.includes('@') ? start.trim() : '', phone: '' });
  const [bezig, setBezig] = useState(false);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const mailOk = !v.email.trim() || /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email.trim());
  const maak = async () => {
    setBezig(true);
    const r = await act('at.contact.nieuw', { ...v, companyId: bedrijf.id, companyName: bedrijf.name }, { msg: 'Contactpersoon aanmaken in Autotask...' });
    setBezig(false);
    if (r) onKlaar(r.contact);
  };
  return (
    <div className="card" style={{ padding: 12, marginTop: 6 }}>
      <b>Nieuwe contactpersoon bij {bedrijf.name}</b>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <div><label className="f">Voornaam</label><input value={v.firstName} onChange={z('firstName')} autoFocus style={{ width: '100%' }} /></div>
        <div><label className="f">Achternaam</label><input value={v.lastName} onChange={z('lastName')} style={{ width: '100%' }} /></div>
        <div><label className="f">Telefoon of 06-nummer (optioneel)</label><input type="text" inputMode="tel" value={v.phone} onChange={z('phone')} style={{ width: '100%' }} /></div>
        <div><label className="f">E-mailadres (optioneel)</label><input type="text" inputMode="email" value={v.email} onChange={z('email')} style={{ width: '100%' }} /></div>
      </div>
      <div className="btns" style={{ marginTop: 8 }}><Btn s onClick={onAnnuleer}>Annuleren</Btn>
        <Btn s v="p" icon={UserPlus} disabled={bezig || !v.firstName.trim() || !v.lastName.trim() || !mailOk} onClick={maak}>Aanmaken en kiezen</Btn></div>
    </div>);
}

// Product toewijzen aan een gebruiker (contactpersoon) van het bedrijf; bestaat die nog niet, dan hier aanmaken (inline, geen tweede venster)
export function GebruikerKiezen({ companyId, company, value, onChange, label = 'Voor welke gebruiker (optioneel)' }) {
  const [lijst, setLijst] = useState(null);
  const [nieuw, setNieuw] = useState(false);
  useEffect(() => {
    if (companyId == null) { setLijst([]); return; }
    api('at.contacten', { companyId, companyName: company }, { quiet: true }).then((r) => setLijst(r.contacts || [])).catch(() => setLijst([]));
  }, [companyId, company]);
  if (companyId == null) return null;
  return (
    <div style={{ marginTop: 6 }}>
      {label && <label className="f">{label}</label>}
      {nieuw ? <ContactSnel bedrijf={{ id: companyId, name: company }} onAnnuleer={() => setNieuw(false)}
        onKlaar={(c) => { setLijst((l) => [c, ...(l || [])]); onChange(c.id); setNieuw(false); }} /> : (
        <div className="btns" style={{ margin: 0 }}>
          <select value={value || ''} onChange={(e) => onChange(e.target.value ? +e.target.value : null)} style={{ minWidth: 240 }}>
            <option value="">{lijst === null ? 'Ophalen...' : 'Niet aan een gebruiker toewijzen'}</option>
            {(lijst || []).map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}
          </select>
          <Btn s icon={UserPlus} onClick={() => setNieuw(true)}>Nieuwe gebruiker</Btn>
        </div>)}
    </div>);
}

// Contactpersoon bewerken (bedrijfsvenster en ticketvenster): alle gegevens, actief en primair
export const CVELDEN = [['firstName', 'Voornaam'], ['lastName', 'Achternaam'], ['title', 'Functie'], ['emailAddress', 'E-mail'], ['mobilePhone', 'Mobiel'], ['phone', 'Telefoon'],
  ['extension', 'Toestel'], ['alternatePhone', 'Ander nummer'], ['emailAddress2', 'Tweede e-mail'], ['roomNumber', 'Kamer']];

export function ContactBewerken({ c, close }) {
  const [v, setV] = useState(() => Object.fromEntries(CVELDEN.map(([k]) => [k, c?.[k] || ''])));
  const [actief, setActief] = useState(c ? c.active : true);
  const [primair, setPrimair] = useState(!!c?.primary);
  return (
    <>
      <h3>{c ? c.name : 'Nieuwe contactpersoon'}</h3>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '2px 12px' }}>
        {CVELDEN.map(([k, l]) => <div key={k}><label className="f">{l}</label><input value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} autoFocus={k === 'firstName'} /></div>)}
      </div>
      {c && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={actief} onChange={(e) => { setActief(e.target.checked); if (!e.target.checked) setPrimair(false); }} /><span>Actief (uit dienst = uitvinken)</span></label>}
      <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={primair} disabled={!actief} onChange={(e) => setPrimair(e.target.checked)} />
        <span>Primaire contactpersoon{c?.primary ? '' : ' (de huidige primaire wordt dan een gewone contactpersoon)'}</span></label>
      {c?.primary && !primair && <div className="hint" style={{ margin: '4px 0 0' }}>Het bedrijf heeft daarna geen primaire contactpersoon meer.</div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!v.firstName.trim() || !v.lastName.trim()} onClick={() => close({ fields: v, active: actief, primary: primair })}>Opslaan</button></div>
    </>);
}

// v2.126.6: vanuit een ticket de gegevens van de contactpersoon aanpassen (naam, telefoon, e-mail, ...)
export async function contactBewerken(companyId, contactId) {
  const c = await api('bd.contact.lees', { id: contactId }, { quiet: true }).catch((e) => { toast(e.message, 'e'); return null; });
  if (!c) return false;
  const r = await openModal((close) => <ContactBewerken c={c} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('bd.contact.opslaan', { companyId: c.companyId ?? companyId, id: contactId, fields: r.fields, active: r.active, primary: r.primary }, { msg: 'Opslaan in Autotask...' });
  if (x) toast(x.changed ? 'Contactpersoon bijgewerkt in Autotask.' : 'Er was niets gewijzigd.', 'g');
  return !!x;
}
