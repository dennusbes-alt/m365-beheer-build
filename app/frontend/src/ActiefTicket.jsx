// 'Koppel aan ticket' bovenin de app (overal, optioneel): kies het ticket waar je mee bezig bent; alles wat je daarna in de app
// doet zonder eigen ticket komt met tekst en tijd in dat ticket (backend h_ticketlog.koppel_actie). Uitzetten = het kruisje.
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, BriefcaseBusiness, CheckCircle2, Link2, Search, Ticket, X } from 'lucide-react';
import { act, api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Chip, Loading } from './ui.jsx';
import { openTicket } from './store.jsx';
import { fmtKlok, klokActie, useActiefKlok, useKlok } from './Klok.jsx';

export const zetActiefTicket = async (t) => {
  const r = await act('tl.actief.set', { ticket: t }, { quiet: true, nobusy: true });
  window.dispatchEvent(new CustomEvent('jd-actief', { detail: r?.ticket || null }));
  if (t && r) toast(t.soort === 'taak' ? `Je werkt nu aan de projecttaak '${t.title}': acties in de app komen met tijd op deze taak.` : `Je werkt nu aan ${t.number}: acties in de app komen met tijd in dit ticket.`, 'g');
};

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
      {uitleg ? <div className="hint" style={{ marginTop: 0 }}>{uitleg}</div> : <div className="hint" style={{ marginTop: 0 }}>Optioneel. Wat je daarna in de app doet zonder eigen ticket (bijv. bij Bedrijven, Voorraad, Datto of Microsoft 365) komt met tekst en tijd in dit ticket of op deze projecttaak, per kwartier. Ontkoppelen kan altijd met het kruisje bovenin.</div>}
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

// Zwevende balk zolang je met een actief ticket elders in de app werkt (bijv. na meekijken, Microsoft 365 of Datto EDR vanuit het
// ticket): 'Terug naar ticket' of 'Klaar': tijd boeken met optioneel wat je gedaan hebt en een status (bijv. opgelost).
export function TerugNaarTicket() {
  const [t, setT] = useState(null);
  const [s, setS] = useState(null);
  const [venster, setVenster] = useState(false);
  const [klein, setKlein] = useState(false);
  useEffect(() => {
    const laad = () => api('tl.actief', {}, { quiet: true, achter: true }).then((r) => { setT(r.ticket); setS(r.session); }).catch(() => {});
    laad();
    const op = (e) => { setT(e.detail); setKlein(false); laad(); };
    const open = () => setVenster(true);
    const dicht = () => setVenster(false);
    window.addEventListener('jd-actief', op);
    window.addEventListener('jd-ticket', open);
    window.addEventListener('jd-ticket-dicht', dicht);
    ['jd-start', 'jd-m365-open', 'jd-m365-nieuw'].forEach((n) => window.addEventListener(n, dicht));
    const x = setInterval(laad, 30000);
    return () => { window.removeEventListener('jd-actief', op); window.removeEventListener('jd-ticket', open); window.removeEventListener('jd-ticket-dicht', dicht);
      ['jd-start', 'jd-m365-open', 'jd-m365-nieuw'].forEach((n) => window.removeEventListener(n, dicht)); clearInterval(x); };
  }, []);
  const klok = useKlok('ticket', t?.id);
  if (!t || t.soort === 'taak' || venster) return null;
  const klaar = async () => {
    const { TijdBoeken } = await import('./Servicedesk.jsx');
    const { klokMinuten, klokGeboekt } = await import('./Klok.jsx');
    const r = await openModal((close) => <TijdBoeken t={t} ai vrij close={close} sessie={s} minuten={klokMinuten('ticket', t.id)} />, { wide: true });
    if (!r) return;
    const x = await act('sd.tijd', { id: t.id, ...r, klok: true }, { msg: 'Tijd boeken in Autotask...' });
    if (x) klokGeboekt('ticket', t.id);
    if (!x) return;
    toast(`${t.number}: ${x.done.join(', ')}.`, 'g');
    await zetActiefTicket(null);
  };
  if (klein) return <button type="button" className="terug-tk klein" onClick={() => setKlein(false)} title={`Je werkt aan ${t.number}`}><Ticket size={14} /> {t.number}</button>;
  return (
    <div className="terug-tk">
      <Ticket size={16} style={{ flex: 'none' }} />
      <div style={{ minWidth: 0 }}><b>Je werkt aan {t.number}</b>{s ? <span className="hint" style={{ margin: 0 }}> · {s.minutes} min{s.count ? `, ${s.count} actie(s)` : ''}</span> : ''}
        <div className="hint" style={{ margin: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 360 }}>{t.title}{t.company ? ` · ${t.company}` : ''}</div></div>
      <button type="button" className="btn s" onClick={() => openTicket(t.id)}><ArrowLeft size={14} /> Terug naar ticket</button>
      <button type="button" className="btn s p" onClick={klaar}><CheckCircle2 size={14} /> Klaar: tijd boeken</button>
      {klok && <span className={`klok kltop${klok.running ? ' loopt' : ' pauze'}`} style={{ marginLeft: 4 }}><span className="klok-tijd">{fmtKlok(klok.sec)}</span></span>}
      {klok?.running
        ? <button type="button" className="btn s" onClick={() => klokActie('ticket', t.id, 'pauze')} title="Timer pauzeren en later verder">Pauzeren</button>
        : <button type="button" className="btn s" onClick={() => klokActie('ticket', t.id, 'start')} title="Timer (weer) laten lopen">{klok ? 'Hervatten' : 'Timer starten'}</button>}
      <button type="button" className="linkknop" onClick={() => setKlein(true)} title="Kleiner maken"><X size={14} /></button>
    </div>);
}

