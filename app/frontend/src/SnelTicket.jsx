// Altijd zichtbaar bovenin: snel een nieuw ticket (bijv. als de telefoon gaat). Klant zoeken, contactpersoon, onderwerp en
// eventueel een beschrijving; daarna opent het ticketvenster. Sneltoets Alt+N. De tijd loopt vanaf het openen van dit venster.
import { useEffect, useRef, useState } from 'react';
import { Plus, Search, Ticket, UserPlus, X } from 'lucide-react';
import { act, api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';
import { openTicket } from './store.jsx';
import { ContactSnel } from './Contact.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

// vooraf (optioneel): {klant, titel, tekst, soort} om het venster ingevuld te openen (bijv. vanuit E-mailbeveiliging). Een klik-event telt niet.
export const nieuwTicketSnel = (vooraf) => openModal((close) => <SnelTicket close={close} vooraf={vooraf && typeof vooraf.titel === 'string' ? vooraf : null} />, { wide: true });

export default function SnelTicketKnop() {
  useEffect(() => {
    const t = (e) => { if (e.altKey && !e.ctrlKey && (e.key === 'n' || e.key === 'N')) { e.preventDefault(); nieuwTicketSnel(); } };
    window.addEventListener('keydown', t);
    // Rechtsklik op de app in de taakbalk > Nieuw ticket (v2.115): de app komt naar voren en hier opent het venster
    const kijk = () => api('app.actie', {}, { quiet: true }).then((r) => { if ((r.acties || []).includes('ticket')) nieuwTicketSnel(); }).catch(() => {});
    kijk();
    window.addEventListener('focus', kijk);
    const iv = setInterval(() => { if (document.hasFocus()) kijk(); }, 4000);
    return () => { window.removeEventListener('keydown', t); window.removeEventListener('focus', kijk); clearInterval(iv); };
  }, []);
  return <button type="button" className="topbtn snel-tk" onClick={nieuwTicketSnel} title="Nieuw ticket (Alt+N)"><Plus size={15} /> Ticket</button>;
}

function SnelTicket({ close, vooraf = null }) {
  const [klanten, setKlanten] = useState([]);
  const [bedrijf, setBedrijf] = useState(null);
  const [q, setQ] = useState('');
  const [gevonden, setGevonden] = useState(null);
  const [contacten, setContacten] = useState(null);
  const [contact, setContact] = useState('');   // '' = nog niet gekozen, 'geen' = geen contactpersoon, anders id
  const [nieuw, setNieuw] = useState(false);
  const [titel, setTitel] = useState(vooraf?.titel || '');
  const [tekst, setTekst] = useState(vooraf?.tekst || '');
  const [soort, setSoort] = useState(vooraf?.soort || 'incident');
  const [bezig, setBezig] = useState(false);
  const gestart = useRef(Date.now() / 1000);
  const tm = useRef(null);
  useEffect(() => {
    api('sd.opties', {}, { quiet: true }).then((r) => {
      setKlanten(r.companies || []);
      if (!vooraf?.klant) return;   // klant vooraf: exacte naam direct kiezen, anders alvast zoeken
      const v = vooraf.klant.toLowerCase();
      const alle = r.companies || [];
      const k = alle.find((x) => x.name.toLowerCase() === v);
      const deels = alle.filter((x) => x.name.toLowerCase().includes(v) || v.includes(x.name.toLowerCase()));
      if (k || deels.length === 1) kies(k || deels[0]); else zoek(vooraf.klant);
    }).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const zoek = (x) => {
    setQ(x); clearTimeout(tm.current);
    if (x.trim().length < 2) { setGevonden(null); return; }
    tm.current = setTimeout(() => api('sd.bedrijven', { q: x }, { quiet: true }).then((r) => setGevonden(r.companies || [])).catch(() => {}), 250);
  };
  const kies = (b) => {
    setBedrijf(b); setQ(''); setGevonden(null); setContact(''); setContacten(null); setNieuw(false);
    api('at.contacten', { companyId: b.id, companyName: b.name }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([]));
  };
  const lokaal = q.trim().length >= 1 ? klanten.filter((k) => k.name.toLowerCase().includes(q.trim().toLowerCase())) : [];
  const lijst = (gevonden || lokaal).slice(0, 12);
  const kan = bedrijf && contact !== '' && titel.trim() && !bezig;
  const maak = async () => {
    setBezig(true);
    const r = await act('sd.ticket', { companyId: bedrijf.id, companyName: bedrijf.name, contactId: contact && contact !== 'geen' ? contact : null,
      title: titel.trim(), description: tekst.trim(), soort, started: gestart.current }, { msg: 'Ticket aanmaken...' });
    setBezig(false);
    if (r?.ticket) { toast(`Ticket ${r.ticket.number} aangemaakt.`, 'g'); close(r.ticket); openTicket(r.ticket.id); }
  };
  return (
    <>
      <h3><Ticket size={18} style={{ verticalAlign: -3 }} /> Nieuw ticket</h3>
      <div className="hint" style={{ marginTop: 0 }}>Producten + installatie voor een vaste prijs (met licenties)?{' '}
        <button className="linkknop" onClick={() => { close(null); import('./Contracten.jsx').then((m) => m.vastePrijsTicket()).then((x) => { if (x?.ticket) openTicket(x.ticket.id); }); }}>Vaste prijs-ticket</button></div>
      <label className="f">Klant</label>
      {bedrijf ? (
        <div className="btns" style={{ margin: 0 }}><b>{bedrijf.name}</b><button className="linkknop" onClick={() => { setBedrijf(null); setContacten(null); setContact(''); }}>andere klant</button></div>
      ) : (
        <>
          <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => zoek(e.target.value)} placeholder="Typ de naam van de klant..." /></div>
          {lijst.length > 0 && <div className="list" style={{ maxHeight: 220, marginTop: 4 }}>{lijst.map((b) => <div key={b.id} className="li" onClick={() => kies(b)}><span className="m"><b>{b.name}</b></span></div>)}</div>}
          {gevonden && !gevonden.length && <div className="hint">Geen klant gevonden.</div>}
        </>)}
      {bedrijf && (
        <>
          <label className="f">Contactpersoon (wie belt er?)</label>
          {nieuw ? <ContactSnel bedrijf={bedrijf} onKlaar={(c) => { if (c) { setContacten((l) => [c, ...(l || [])]); setContact(c.id); } setNieuw(false); }} onAnnuleer={() => setNieuw(false)} /> : (
            <div className="btns" style={{ margin: 0 }}>
              <select value={contact} onChange={(e) => setContact(e.target.value === 'geen' || e.target.value === '' ? e.target.value : Number(e.target.value))} style={{ minWidth: 280 }} autoFocus>
                <option value="">{contacten ? 'Kies...' : 'Contactpersonen ophalen...'}</option>
                <option value="geen">Geen contactpersoon</option>
                {(contacten || []).map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}
              </select>
              <Btn s icon={UserPlus} onClick={() => setNieuw(true)}>Nieuwe contactpersoon</Btn>
            </div>)}
          <label className="f">Onderwerp</label>
          <input value={titel} onChange={(e) => setTitel(e.target.value)} placeholder="Waar gaat het over?" style={{ width: '100%' }} onKeyDown={(e) => { if (e.key === 'Enter' && kan) maak(); }} />
          <label className="f">Beschrijving (optioneel)</label>
          <><textarea value={tekst} onChange={(e) => setTekst(e.target.value)} rows={4} style={{ width: '100%' }} placeholder="Wat vertelt de klant?" /><Schrijfhulp tekst={tekst} soort={'notitie'} titel={''} onVervang={setTekst} /></>
          <label className="f">Soort</label>
          <select value={soort} onChange={(e) => setSoort(e.target.value)}>
            <option value="incident">Incident (er is iets stuk)</option><option value="service">Service request (vraag of verzoek)</option><option value="change">Change (wijziging)</option>
          </select>
        </>)}
      <div className="foot">
        <Btn icon={X} onClick={() => close(null)}>Annuleren</Btn>
        <Btn v="p" icon={Ticket} disabled={!kan} onClick={maak}>Ticket aanmaken en openen</Btn>
      </div>
    </>);
}
