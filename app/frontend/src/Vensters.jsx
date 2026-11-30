// Lichte hosts voor het ticket- en bedrijfsvenster: de vensters zelf (met alle acties) worden pas geladen als je er een opent,
// zodat de app snel start. Openen: openTicket(id) / openBedrijf(id) (events 'jd-ticket' / 'jd-bedrijf').
import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { klokActie, klokBijSluiten } from './Klok.jsx';
import { BriefcaseBusiness, Building2, Ticket } from 'lucide-react';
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
  const [lijst, setLijst] = useState([]);   // [{key, soort: 'ticket'|'taak'|'bedrijf', id, projectId, vers, k, label, tab}]
  const [actief, setActief] = useState(null);
  const [opnieuw, setOpnieuw] = useState(0);
  useEffect(() => {
    const open = (soort) => (e) => {
      const x = e.detail || {};
      if (window.__jdNaast && !x.vers) {   // Ctrl-klik (of middenklik) op een ticket, taak of klant: in een nieuw venster van de app
        window.__jdNaast = false;
        const doel = soort === 'taak' ? `taak:${x.projectId}:${x.taskId}` : `${soort}:${x.id}${x.tab ? `:${x.tab}` : ''}`;
        if (window.__jdNieuwVenster) { window.__jdNieuwVenster(doel); return; }
      }
      const key = soort === 'ticket' ? `t${x.id}` : soort === 'bedrijf' ? `b${x.id}` : `k${x.taskId}`;
      if ((x.id == null || x.id === '') && !x.taskId) return;
      setLijst((l) => {
        const bestaand = l.find((v) => v.key === key);
        if (bestaand) return l.map((v) => (v.key === key ? { ...v, vers: x.vers, tab: x.tab || v.tab, k: x.vers || (x.tab && x.tab !== v.tab) ? Date.now() : v.k } : v));
        const nieuw = { key, soort, id: x.id, taskId: x.taskId, projectId: x.projectId, vers: x.vers, k: Date.now(), label: x.label || '', tab: x.tab };
        return [...l, nieuw].slice(-MAX_VENSTERS);
      });
      setActief(key);
      setOpnieuw((x) => x + 1);   // ook hetzelfde venster opnieuw geopend: timer weer laten lopen (bijv. na weggooien)
    };
    const opTicket = open('ticket');
    const opTaak = open('taak');
    const opBedrijf = open('bedrijf');
    const min = () => setActief(null);   // zelf minimaliseren: timer op pauze
    const weg = () => { doorlopen.current = true; setActief(null); };   // actie vanuit het ticket (Microsoft 365, Datto, EDR, ...): je werkt nog aan het ticket, timer loopt door
    window.addEventListener('jd-ticket', opTicket);
    window.addEventListener('jd-taak', opTaak);
    window.addEventListener('jd-bedrijf', opBedrijf);
    ['jd-m365-nieuw', 'jd-m365-open', 'jd-start'].forEach((n) => window.addEventListener(n, weg));
    window.addEventListener('jd-venster-min', min);
    return () => { window.removeEventListener('jd-ticket', opTicket); window.removeEventListener('jd-taak', opTaak); window.removeEventListener('jd-bedrijf', opBedrijf);
      ['jd-m365-nieuw', 'jd-m365-open', 'jd-start'].forEach((n) => window.removeEventListener(n, weg)); window.removeEventListener('jd-venster-min', min); };
  }, []);
  useEffect(() => {
    if (!actief) return undefined;
    const esc = (e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) minimaliseer(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [actief]); // eslint-disable-line react-hooks/exhaustive-deps
  const minimaliseer = () => { setActief(null); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); };
  // Timer: het ticket of de taak op de voorgrond telt mee (indicatief, exact per seconde); geminimaliseerd of een ander venster = pauze
  const vorig = useRef(null);
  const doorlopen = useRef(false);   // venster weg door een actie vanuit het ticket: timer niet pauzeren
  const loopt = useRef(null);        // dat venster (timer loopt door tot je een ander ticket/taak opent of hem zelf pauzeert)
  const klokVan = (v) => (v && (v.soort === 'ticket' || v.soort === 'taak') ? [v.soort, v.soort === 'ticket' ? v.id : v.taskId] : null);
  useEffect(() => {
    const nu = lijst.find((v) => v.key === actief) || null;
    const oud = vorig.current;
    const pauze = (v) => { const k = klokVan(v); if (k) klokActie(k[0], k[1], 'pauze'); };
    if (oud && (!nu || oud.key !== nu.key) && lijst.some((v) => v.key === oud.key)) {
      if (!nu && doorlopen.current && klokVan(oud)) loopt.current = oud;   // je werkt elders verder aan dit ticket
      else pauze(oud);
    }
    doorlopen.current = false;
    if (nu && loopt.current && loopt.current.key !== nu.key) { pauze(loopt.current); loopt.current = null; }   // ander ticket/taak open: de vorige op pauze
    if (nu && loopt.current && loopt.current.key === nu.key) loopt.current = null;
    if (nu) { const k = klokVan(nu); if (k) klokActie(k[0], k[1], 'start', { ...(nu.label ? { label: nu.label } : {}), ...(nu.soort === 'taak' ? { projectId: nu.projectId } : {}) }); }
    vorig.current = nu;
  }, [actief, opnieuw]); // eslint-disable-line react-hooks/exhaustive-deps
  const sluit = async (key) => {
    const v = lijst.find((x) => x.key === key);
    const k = klokVan(v);
    if (k) {
      const keus = await klokBijSluiten(k[0], k[1], v.label);
      if (keus === null) { setActief(key); return; }   // terug naar het ticket
      if (keus === 'boek') {   // venster open laten en het boekvenster openen
        setActief(key);
        setTimeout(() => window.dispatchEvent(new CustomEvent('jd-klok-boek', { detail: { key: k[0] === 'taak' ? `taak:${k[1]}` : String(k[1]) } })), 300);
        return;
      }
    }
    if (vorig.current && vorig.current.key === key) vorig.current = null;
    setLijst((l) => l.filter((x) => x.key !== key));
    if (actief === key) { setActief(null); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); }
  };
  const groot = (v) => window.dispatchEvent(new CustomEvent(v.soort === 'ticket' ? 'jd-ticket' : v.soort === 'bedrijf' ? 'jd-bedrijf' : 'jd-taak', { detail: { id: v.id, taskId: v.taskId, projectId: v.projectId } }));
  const label = (key, info) => {
    const tekst = `${info.number ? `${info.number} · ` : ''}${info.title || ''}`;
    const v = lijst.find((x) => x.key === key);
    if (v && v.label !== tekst) { const k = klokVan(v); if (k) klokActie(k[0], k[1], 'stand', { label: tekst }); }
    setLijst((l) => l.map((x) => (x.key === key && x.label !== tekst ? { ...x, label: tekst } : x)));
  };
  const klein = lijst.filter((v) => v.key !== actief);
  return (
    <>
      {lijst.map((v) => (
        <div key={v.key} style={v.key === actief ? undefined : { display: 'none' }}>
          <Suspense fallback={<Wacht />}>
            {v.soort === 'ticket'
              ? <TicketVenster key={v.k} id={v.id} vers={v.vers} onClose={() => sluit(v.key)} onMin={minimaliseer} onInfo={(i) => label(v.key, i)} />
              : v.soort === 'bedrijf'
                ? <BedrijfVenster key={v.k} id={v.id} tab={v.tab} onClose={() => sluit(v.key)} onMin={minimaliseer} onInfo={(i) => label(v.key, i)} />
                : <TaakVenster key={v.k} projectId={v.projectId} taskId={v.taskId} onClose={() => sluit(v.key)} onMin={minimaliseer} onInfo={(i) => label(v.key, i)} />}
          </Suspense>
        </div>))}
      {klein.length > 0 && (
        <div className="vensterdock" role="toolbar" aria-label="Geminimaliseerde vensters">
          {klein.map((v) => (
            <span key={v.key} className={`vd-item ${v.soort}`}>
              <button type="button" onClick={() => groot(v)} title="Weer groot maken">{v.soort === 'ticket' ? <Ticket size={13} style={{ verticalAlign: -2 }} /> : v.soort === 'bedrijf' ? <Building2 size={13} style={{ verticalAlign: -2 }} /> : <BriefcaseBusiness size={13} style={{ verticalAlign: -2 }} />} {v.label || (v.soort === 'ticket' ? 'Ticket' : v.soort === 'bedrijf' ? 'Klant' : 'Projecttaak')}</button>
              <button type="button" className="vd-x" onClick={() => sluit(v.key)} title="Sluiten">×</button>
            </span>))}
        </div>)}
    </>);
}

export const openTaak = (projectId, taskId, label = '') => { if (taskId) window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId, taskId, label } })); };

export function BedrijfVensterHost() { return null; }   // v2.72: bedrijf is een venster in TicketVensterHost (minimaliseren onderin)

export function BedrijfVensterHostOud() {
  const [open, setOpen] = useState(null);
  useEffect(() => {
    const op = (e) => setOpen({ id: e.detail.id, tab: e.detail.tab, k: Date.now() });
    const dicht = () => setOpen(null);
    window.addEventListener('jd-bedrijf', op);
    window.addEventListener('jd-ticket', dicht);   // een ticket openen vanuit het bedrijf: bedrijfsvenster dicht
    window.addEventListener('jd-m365-open', dicht);
    window.addEventListener('jd-start', dicht);   // naar een ander onderdeel (bijv. Apparaten (Datto)): venster dicht, anders zie je niets gebeuren
    return () => { window.removeEventListener('jd-bedrijf', op); window.removeEventListener('jd-ticket', dicht); window.removeEventListener('jd-m365-open', dicht); window.removeEventListener('jd-start', dicht); };
  }, []);
  if (!open) return null;
  return <Suspense fallback={<Wacht />}><BedrijfVenster key={open.k} id={open.id} tab={open.tab} onClose={() => setOpen(null)} /></Suspense>;
}
