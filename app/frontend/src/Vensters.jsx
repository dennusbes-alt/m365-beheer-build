// Lichte hosts voor het ticket- en bedrijfsvenster: de vensters zelf (met alle acties) worden pas geladen als je er een opent,
// zodat de app snel start. Openen: openTicket(id) / openBedrijf(id) (events 'jd-ticket' / 'jd-bedrijf').
import { Suspense, lazy, useEffect, useState } from 'react';
import { Loading } from './ui.jsx';

const TicketVenster = lazy(() => import('./TicketVenster.jsx'));
const BedrijfVenster = lazy(() => import('./Bedrijven.jsx').then((m) => ({ default: m.BedrijfVenster })));
export const vensterVooraf = () => { import('./TicketVenster.jsx'); import('./Bedrijven.jsx'); };

const Wacht = () => <div className="tv"><div className="tv-body"><Loading text="Openen..." /></div></div>;

export function TicketVensterHost() {
  const [open, setOpen] = useState(null);
  useEffect(() => {
    const op = (e) => setOpen({ ...e.detail, k: Date.now() });
    const dicht = () => setOpen(null);
    window.addEventListener('jd-ticket', op);
    window.addEventListener('jd-m365-nieuw', dicht);   // naar het Microsoft 365-scherm: venster dicht (komt terug via 'Terug naar het ticket')
    window.addEventListener('jd-m365-open', dicht);
    window.addEventListener('jd-start', dicht);
    return () => { window.removeEventListener('jd-ticket', op); window.removeEventListener('jd-m365-nieuw', dicht); window.removeEventListener('jd-m365-open', dicht); window.removeEventListener('jd-start', dicht); };
  }, []);
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) setOpen(null); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [open]);
  if (!open) return null;
  return <Suspense fallback={<Wacht />}><TicketVenster key={open.k} id={open.id} vers={open.vers} onClose={() => { setOpen(null); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); }} /></Suspense>;
}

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
