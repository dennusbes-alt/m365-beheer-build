// Lichte hosts voor het ticket- en bedrijfsvenster: de vensters zelf (met alle acties) worden pas geladen als je er een opent,
// zodat de app snel start. Openen: openTicket(id) / openBedrijf(id) (events 'jd-ticket' / 'jd-bedrijf').
import { Suspense, lazy, useEffect, useState } from 'react';
import { BriefcaseBusiness, Ticket } from 'lucide-react';
import { Loading } from './ui.jsx';

const TicketVenster = lazy(() => import('./TicketVenster.jsx'));
const TaakVenster = lazy(() => import('./TaakVenster.jsx'));
const BedrijfVenster = lazy(() => import('./Bedrijven.jsx').then((m) => ({ default: m.BedrijfVenster })));
export const vensterVooraf = () => { import('./TicketVenster.jsx'); import('./Bedrijven.jsx'); };

const Wacht = () => <div className="tv"><div className="tv-body"><Loading text="Openen..." /></div></div>;

// Tickets en projecttaken als vensters (v2.71): meerdere tegelijk open, één groot; de rest staat geminimaliseerd in de balk
// onderin (klik = weer groot, kruisje = sluiten). Naar een ander onderdeel gaan (Microsoft 365, Datto, EDR, ...) minimaliseert
// het venster in plaats van het te sluiten, zodat de informatie bij de hand blijft. Esc = minimaliseren.
const MAX_VENSTERS = 8;
export function TicketVensterHost() {
  const [lijst, setLijst] = useState([]);   // [{key, soort: 'ticket'|'taak', id, projectId, vers, k, label}]
  const [actief, setActief] = useState(null);
  useEffect(() => {
    const open = (soort) => (e) => {
      const x = e.detail || {};
      const key = soort === 'ticket' ? `t${x.id}` : `k${x.taskId}`;
      if (!x.id && !x.taskId) return;
      setLijst((l) => {
        const bestaand = l.find((v) => v.key === key);
        if (bestaand) return l.map((v) => (v.key === key ? { ...v, vers: x.vers, k: x.vers ? Date.now() : v.k } : v));
        const nieuw = { key, soort, id: x.id, taskId: x.taskId, projectId: x.projectId, vers: x.vers, k: Date.now(), label: x.label || '' };
        return [...l, nieuw].slice(-MAX_VENSTERS);
      });
      setActief(key);
    };
    const opTicket = open('ticket');
    const opTaak = open('taak');
    const min = () => setActief(null);
    window.addEventListener('jd-ticket', opTicket);
    window.addEventListener('jd-taak', opTaak);
    ['jd-m365-nieuw', 'jd-m365-open', 'jd-start', 'jd-venster-min'].forEach((n) => window.addEventListener(n, min));
    return () => { window.removeEventListener('jd-ticket', opTicket); window.removeEventListener('jd-taak', opTaak);
      ['jd-m365-nieuw', 'jd-m365-open', 'jd-start', 'jd-venster-min'].forEach((n) => window.removeEventListener(n, min)); };
  }, []);
  useEffect(() => {
    if (!actief) return undefined;
    const esc = (e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) minimaliseer(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [actief]); // eslint-disable-line react-hooks/exhaustive-deps
  const minimaliseer = () => { setActief(null); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); };
  const sluit = (key) => {
    setLijst((l) => l.filter((v) => v.key !== key));
    if (actief === key) { setActief(null); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); }
  };
  const groot = (v) => window.dispatchEvent(new CustomEvent(v.soort === 'ticket' ? 'jd-ticket' : 'jd-taak', { detail: { id: v.id, taskId: v.taskId, projectId: v.projectId } }));
  const label = (key, info) => setLijst((l) => l.map((v) => (v.key === key ? { ...v, label: `${info.number ? `${info.number} · ` : ''}${info.title || ''}` } : v)));
  const klein = lijst.filter((v) => v.key !== actief);
  return (
    <>
      {lijst.map((v) => (
        <div key={v.key} style={v.key === actief ? undefined : { display: 'none' }}>
          <Suspense fallback={<Wacht />}>
            {v.soort === 'ticket'
              ? <TicketVenster key={v.k} id={v.id} vers={v.vers} onClose={() => sluit(v.key)} onMin={minimaliseer} onInfo={(i) => label(v.key, i)} />
              : <TaakVenster key={v.k} projectId={v.projectId} taskId={v.taskId} onClose={() => sluit(v.key)} onMin={minimaliseer} onInfo={(i) => label(v.key, i)} />}
          </Suspense>
        </div>))}
      {klein.length > 0 && (
        <div className="vensterdock" role="toolbar" aria-label="Geminimaliseerde vensters">
          {klein.map((v) => (
            <span key={v.key} className={`vd-item ${v.soort}`}>
              <button type="button" onClick={() => groot(v)} title="Weer groot maken">{v.soort === 'ticket' ? <Ticket size={13} style={{ verticalAlign: -2 }} /> : <BriefcaseBusiness size={13} style={{ verticalAlign: -2 }} />} {v.label || (v.soort === 'ticket' ? 'Ticket' : 'Projecttaak')}</button>
              <button type="button" className="vd-x" onClick={() => sluit(v.key)} title="Sluiten">×</button>
            </span>))}
        </div>)}
    </>);
}

export const openTaak = (projectId, taskId, label = '') => { if (taskId) window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId, taskId, label } })); };

export function BedrijfVensterHost() {
  const [open, setOpen] = useState(null);
  useEffect(() => {
    const op = (e) => setOpen({ id: e.detail.id, k: Date.now() });
    const dicht = () => setOpen(null);
    window.addEventListener('jd-bedrijf', op);
    window.addEventListener('jd-ticket', dicht);   // een ticket openen vanuit het bedrijf: bedrijfsvenster dicht
    window.addEventListener('jd-m365-open', dicht);
    window.addEventListener('jd-start', dicht);   // naar een ander onderdeel (bijv. Apparaten (Datto)): venster dicht, anders zie je niets gebeuren
    return () => { window.removeEventListener('jd-bedrijf', op); window.removeEventListener('jd-ticket', dicht); window.removeEventListener('jd-m365-open', dicht); window.removeEventListener('jd-start', dicht); };
  }, []);
  if (!open) return null;
  return <Suspense fallback={<Wacht />}><BedrijfVenster key={open.k} id={open.id} onClose={() => setOpen(null)} /></Suspense>;
}
