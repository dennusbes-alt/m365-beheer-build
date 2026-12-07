// 'Koppel aan ticket' bovenin de app (overal, optioneel): kies het ticket waar je mee bezig bent; alles wat je daarna in de app
// doet zonder eigen ticket komt met tekst en tijd in dat ticket (backend h_ticketlog.koppel_actie). Uitzetten = het kruisje.
import { useEffect, useRef, useState } from 'react';
import { BriefcaseBusiness, Link2, Search, Ticket, X } from 'lucide-react';
import { act, api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Chip, Loading } from './ui.jsx';
import { openTicket } from './store.jsx';
import { useActiefKlok } from './Klok.jsx';

export const zetActiefTicket = async (t) => {
  const r = await act('tl.actief.set', { ticket: t }, { quiet: true, nobusy: true });
  window.dispatchEvent(new CustomEvent('jd-actief', { detail: r?.ticket || null }));
  window.dispatchEvent(new CustomEvent('jd-klok'));   // koppelen = de timer van dat ticket loopt
  if (t && r) toast(t.soort === 'taak' ? `Je werkt nu aan de projecttaak '${t.title}': de timer loopt; acties in de app komen op deze taak.` : `Je werkt nu aan ${t.number}: de timer loopt; acties in de app komen in dit ticket.`, 'g');
};

// Regel in een onderdeel (bijv. Pax8 bestellen/opzeggen): waar komt deze actie terecht (gekozen ticket of projecttaak bovenin),
// met een knop om te koppelen of te wisselen. ticket = vast ticket van het onderdeel zelf (dan alleen ter info).
export function useActief() {
  const [t, setT] = useState(undefined);
  useEffect(() => {
    let weg = false;
    api('tl.actief', {}, { quiet: true, achter: true }).then((r) => { if (!weg) setT(r.ticket || null); }).catch(() => { if (!weg) setT(null); });
    const op = (e) => setT(e.detail || null);
    window.addEventListener('jd-actief', op);
    return () => { weg = true; window.removeEventListener('jd-actief', op); };
  }, []);
  return t;
}

export function KoppelRegel({ wat = 'Deze actie', ticket = null }) {
  const t = useActief();
  const kies = async () => {
    const r = await openModal((close) => <TicketKiezen close={close} titel="Koppelen aan ticket of project" uitleg={`${wat} komt met tijd en een notitie op het ticket of de projecttaak die je kiest.`} />, { wide: true });
    if (r) zetActiefTicket(r);
  };
  if (ticket) return null;
  if (t === undefined) return null;
  const taak = t?.soort === 'taak';
  return (
    <div className={`koppelregel${t ? ' aan' : ''}`}>
      {t ? (taak ? <BriefcaseBusiness size={15} /> : <Ticket size={15} />) : <Link2 size={15} />}
      <span>{t ? <>{wat} komt met tijd en notitie op {taak ? <>projecttaak <b>{t.title}</b>{t.project ? ` (${t.project})` : ''}</> : <>ticket <b>{t.number || t.id}</b>{t.title ? ` · ${t.title}` : ''}</>}.</>
        : <>{wat} is nog niet gekoppeld aan een ticket of project. Koppel het, dan komen tijd en een notitie daar vanzelf op.</>}</span>
      <button type="button" className="btn s" onClick={kies}>{t ? 'Ander ticket of project' : 'Koppelen aan ticket of project'}</button>
      {t && <button type="button" className="btn s" onClick={() => zetActiefTicket(null)}>Loskoppelen</button>}
    </div>);
}

export default function ActiefTicket() {
  const [t, setT] = useState(null);
  const [s, setS] = useState(null);
  useEffect(() => {
    const laad = () => api('tl.actief', {}, { quiet: true, achter: true }).then((r) => { setT(r.ticket); setS(r.session); }).catch(() => {});
    laad();
    const op = (e) => { setT(e.detail); laad(); };
    window.addEventListener('jd-actief', op);
    const x = setInterval(laad, 30000);
    return () => { window.removeEventListener('jd-actief', op); clearInterval(x); };
  }, []);
  const alsTimer = useActiefKlok();
  const kies = async () => { const r = await openModal((close) => <TicketKiezen close={close} />, { wide: true }); if (r) zetActiefTicket(r); };
  if (t && alsTimer) return null;   // staat al bovenin als timer (met koppelicoon): niet dubbel tonen
  if (!t) return <button type="button" className="topbtn" onClick={kies} title="Optioneel: kies het ticket of de projecttaak waar je mee bezig bent; je acties in de app komen dan met tijd daarop"><Link2 size={15} /><span className="lbl"> Koppel aan ticket of taak</span></button>;
  const taak = t.soort === 'taak';
  return (
    <span className="topbtn actief-tk" title={`${t.title}${t.project ? ` · ${t.project}` : ''}${t.company ? ` · ${t.company}` : ''}`}>
      <button type="button" onClick={() => (taak ? window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: t.projectId } })) : openTicket(t.id))}>
        {taak ? <BriefcaseBusiness size={14} /> : <Ticket size={14} />} {taak ? String(t.title).slice(0, 24) : t.number}{s ? ` · ${s.minutes} min` : ''}</button>
      <button type="button" onClick={() => zetActiefTicket(null)} title="Ontkoppelen"><X size={13} /></button>
    </span>);
}

export function TicketKiezen({ close, titel = 'Waar werk je aan?', uitleg = null }) {
  const [soort, setSoort] = useState('ticket');
  const [taken, setTaken] = useState(null);
  useEffect(() => { if (soort === 'taak' && !taken) api('dash.mijn', {}, { quiet: true }).then((r) => setTaken(r.tasks || [])).catch(() => setTaken([])); }, [soort]); // eslint-disable-line react-hooks/exhaustive-deps
  const [mijn, setMijn] = useState(null);
  const [q, setQ] = useState('');
  const [res, setRes] = useState(null);
  const tm = useRef(null);
  useEffect(() => { api('sd.mijn', {}, { quiet: true }).then((r) => setMijn(r.tickets || [])).catch(() => setMijn([])); }, []);
  useEffect(() => {
    clearTimeout(tm.current);
    if (q.trim().length < 3) { setRes(null); return undefined; }
    tm.current = setTimeout(() => api('sd.zoek', { q: q.trim() }, { quiet: true }).then((r) => setRes(r.tickets || [])).catch(() => setRes([])), 350);
    return () => clearTimeout(tm.current);
  }, [q]);
  const lijst = res || mijn;
  return (
    <>
      <h3>{titel}</h3>
      <div className="tv-filter" style={{ marginBottom: 8 }}><button className={soort === 'ticket' ? 'on' : ''} onClick={() => setSoort('ticket')}>Ticket</button><button className={soort === 'taak' ? 'on' : ''} onClick={() => setSoort('taak')}>Projecttaak</button></div>
      {soort === 'taak' ? <>
        <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter op taak, project of klant..." /></div>
        {!taken ? <Loading text="Je projecttaken ophalen..." /> : (
          <div className="list" style={{ maxHeight: 360, marginTop: 6 }}>
            {taken.filter((x) => !q || `${x.title} ${x.project} ${x.company}`.toLowerCase().includes(q.toLowerCase())).map((x) => (
              <div key={x.id} className="li" onClick={() => close({ id: x.id, soort: 'taak', number: x.number, title: x.title, project: x.project, projectId: x.projectId, company: x.company })}>
                <BriefcaseBusiness size={15} /><span className="m"><b>{x.title}</b><small>{[x.project, x.company, x.end && `einde ${x.end}`].filter(Boolean).join(' · ')}</small></span>{x.late && <Chip k="r">te laat</Chip>}</div>))}
            {!taken.length && <div className="li empty">Geen open projecttaken op jouw naam.</div>}
          </div>)}
      </> : <>
      {uitleg ? <div className="hint" style={{ marginTop: 0 }}>{uitleg}</div> : <div className="hint" style={{ marginTop: 0 }}>Optioneel. Wat je daarna in de app doet zonder eigen ticket (bijv. bij Bedrijven, Voorraad, Datto of Microsoft 365) komt in dit ticket of op deze projecttaak. De timer van het ticket (bovenin) loopt mee en is de enige tijdregistratie: boeken, pauzeren of weggooien doe je daar.</div>}
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek ticketnummer of onderwerp (ook van collega's)..." /></div>
      {!lijst ? <Loading text="Je tickets ophalen..." /> : (
        <div className="list" style={{ maxHeight: 360, marginTop: 6 }}>
          {!res && <div className="hint" style={{ margin: '4px 8px' }}>Mijn open tickets</div>}
          {lijst.map((t) => (
            <div key={t.id} className="li" onClick={() => close({ id: t.id, number: t.number, title: t.title, company: t.company, companyId: t.companyId, soort: 'ticket' })}>
              <Ticket size={15} /><span className="m"><b>{t.title}</b><small>{[t.number, t.company, t.status].filter(Boolean).join(' · ')}</small></span></div>))}
          {!lijst.length && <div className="li empty">Geen tickets gevonden.</div>}
        </div>)}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}
