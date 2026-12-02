// Kopbalk: nieuwe tickets in de L1-queue (nieuw of nog niemand, precies zoals de queue ze telt). Aanwijzen = een lijst in huisstijl
// (geen zwarte tooltip) met de tickets; klik op een ticket = het ticketvenster, de knop zelf = naar de L1-queue.
import { useEffect, useRef, useState } from 'react';
import { Inbox } from 'lucide-react';
import { openTicket } from './store.jsx';

const leeftijd = (h) => (h == null ? '' : h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : h < 24 ? `${Math.round(h)} uur` : `${Math.round(h / 24)} d`);

export function QueueKnop({ meldingen, naarL1 }) {
  const [open, setOpen] = useState(false);
  const dicht = useRef(null);
  const blok = useRef(null);
  useEffect(() => () => clearTimeout(dicht.current), []);
  useEffect(() => {   // klik buiten de lijst = dicht (aanraakschermen)
    if (!open) return undefined;
    const f = (e) => { if (blok.current && !blok.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', f);
    return () => document.removeEventListener('mousedown', f);
  }, [open]);
  const n = meldingen.nieuw;
  if (!n) return null;
  const in_ = () => { clearTimeout(dicht.current); setOpen(true); };
  const uit = () => { clearTimeout(dicht.current); dicht.current = setTimeout(() => setOpen(false), 250); };
  return (
    <span className="queue-blok" ref={blok} onMouseEnter={in_} onMouseLeave={uit}>
      <button type="button" className="topbtn queue-knop" onClick={naarL1} onFocus={in_} aria-haspopup="true" aria-expanded={open}>
        <Inbox size={16} /><b>{n > 99 ? '99+' : n}</b><span className="queue-tekst">nieuw in de queue</span></button>
      {open && (
        <div className="queue-pop" role="menu">
          <div className="queue-pop-kop"><b>{n} {n === 1 ? 'ticket' : 'tickets'} in de L1-queue</b><span>nieuw of nog niet opgepakt</span></div>
          <div className="queue-pop-lijst">
            {meldingen.tickets.slice(0, 12).map((t) => (
              <button key={t.id} type="button" className="queue-pop-item" role="menuitem" onClick={() => { setOpen(false); openTicket(t.id); }}>
                <span className="r1"><span className="nr">{t.number}</span>
                  {t.isNew ? <i className="lab nieuw">nieuw</i> : t.unassigned ? <i className="lab">niemand</i> : null}
                  {t.hours != null && <span className="oud">{leeftijd(t.hours)}</span>}</span>
                <b>{t.title}</b>
                <small>{[t.company, t.contact].filter(Boolean).join(' · ')}</small>
              </button>))}
          </div>
          <button type="button" className="queue-pop-voet" onClick={() => { setOpen(false); naarL1(); }}>
            {n > 12 ? `Alle ${n} bekijken in de L1-queue` : 'Naar de L1-queue'} &rarr;</button>
        </div>)}
    </span>);
}
