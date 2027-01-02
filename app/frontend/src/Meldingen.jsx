// Meldingencentrum (bel bovenin): to-do's, service calls die bijna beginnen, reacties van klanten, licentieaanvragen, bestellingen
// en tickets die lang wachten. Elke melding is aanklikbaar en springt naar het juiste onderdeel (en het juiste ticket).
// Nieuwe meldingen geven ook een toast en een bureaubladmelding. Gezien = onthouden in localStorage.
import { useEffect, useRef, useState } from 'react';
import { HeartHandshake, AlertTriangle, ListChecks, Router, Wifi, BellRing, CalendarClock, Check, FileSignature, Hourglass, KeyRound, ListTodo, MessageSquareReply, Package, ShieldAlert, ShieldCheck, Ticket, X, ClipboardList } from 'lucide-react';
import { api, rust } from './api.js';
import { toast } from './overlays.jsx';

const ICOON = { todo: ListTodo, servicecall: CalendarClock, reactie: MessageSquareReply, ticket: Ticket, licentie: KeyRound, voorraad: Package, wachten: Hourglass, soc: ShieldAlert, darkweb: KeyRound, draytek: Router, orbi: Wifi, signify: FileSignature, offerte: ClipboardList, baseline: ShieldCheck, klant: HeartHandshake, inuit: ClipboardList, afwijking: AlertTriangle, tijd: CalendarClock, controle: ListChecks };
// Gelezen meldingen staan in de app zelf (meld.gezien, lokaal bestand per gebruiker): localStorage is na een herstart leeg,
// omdat de app elke keer op een andere poort draait.
let _gezien = new Set();
const leesGezien = () => _gezien;
const bewaarGezien = (ids) => { ids.forEach((i) => _gezien.add(i)); api('meld.gezien', { ids }, { quiet: true, achter: true }).catch(() => {}); };

export function useMeldingCentrum(aan, naar) {
  const [items, setItems] = useState([]);
  const [gezien, setGezien] = useState(() => new Set());
  const getoond = useRef(null);
  useEffect(() => {
    if (!aan) return undefined;
    let t;
    const vraag = async () => {
      if (!getoond.current) {   // eerste keer: eerst de bewaarde 'gelezen' ophalen, anders komen gelezen meldingen terug als nieuw
        try { const g = await api('meld.gezien', {}, { quiet: true, achter: true }); _gezien = new Set(g.ids || []); setGezien(new Set(_gezien)); } catch { /* stil */ }
      }
      try {
        const r = await api('meld.lijst', {}, { quiet: true, achter: true });
        const lijst = r.items || [];
        const ids = new Set(lijst.map((x) => x.id));
        if (getoond.current) {
          const gz = leesGezien();
          const nieuw = lijst.filter((x) => !getoond.current.has(x.id) && !gz.has(x.id));
          // Komt er veel tegelijk binnen, dan één melding met het aantal (anders lijkt het alsof er van alles misgaat)
          if (nieuw.length > 2) {
            toast(`${nieuw.length} nieuwe meldingen. Klik op de bel om ze te bekijken.`, 'g');
            try { if (window.Notification && Notification.permission === 'granted') { const n = new Notification('Justdata beheer', { body: `${nieuw.length} nieuwe meldingen`, tag: 'jd-veel' }); n.onclick = () => window.focus(); } } catch { /* geen meldingen */ }
          } else nieuw.forEach((x) => {
            toast(`${x.title}${x.text ? `: ${x.text}` : ''}`, 'g');
            try {
              if (window.Notification && Notification.permission === 'granted') {
                const n = new Notification(x.title, { body: x.text || '', tag: x.id });
                n.onclick = () => { window.focus(); naar(x); };
              }
            } catch { /* geen meldingen */ }
          });
        } else {
          try { if (window.Notification && Notification.permission === 'default') Notification.requestPermission(); } catch { /* geen meldingen */ }
        }
        getoond.current = ids;
        setItems(lijst);
        setGezien(new Set(_gezien));
      } catch { /* stil */ } finally { t = setTimeout(vraag, rust(60000)); }
    };
    vraag();
    return () => clearTimeout(t);
  }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const markeer = (ids) => { bewaarGezien(ids); setGezien(new Set(_gezien)); };
  return { items, ongezien: items.filter((x) => !gezien.has(x.id)), gezien, markeer };
}

export function MeldingenKnop({ centrum, naar }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const klik = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', klik);
    return () => document.removeEventListener('mousedown', klik);
  }, [open]);
  const { items, ongezien, gezien, markeer } = centrum;
  const n = ongezien.length;
  const [oud, setOud] = useState(false);   // gelezen meldingen verdwijnen uit de lijst; hier weer zichtbaar te maken
  const ga = (x) => { markeer([x.id]); setOpen(false); naar(x); };
  return (
    <div ref={ref} style={{ position: 'relative', display: 'inline-flex' }}>
      <button className="topbtn bel" onClick={() => setOpen(!open)} title={n ? `${n} nieuwe melding(en)` : 'Meldingen'}>
        <BellRing size={16} />{n > 0 && <span className="sdq-teller">{n > 99 ? '99+' : n}</span>}</button>
      {open && (
        <div className="card" style={{ position: 'fixed', right: 12, top: 58, width: 'min(420px, calc(100vw - 24px))', maxHeight: 'calc(100vh - 80px)', overflow: 'auto', zIndex: 60, padding: 10, background: '#fff', color: '#323841', boxShadow: 'var(--sh2)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '0 0 6px', gap: 8 }}><b style={{ fontSize: 15, color: 'var(--hd, #003f6b)' }}>Meldingen</b>
            <span style={{ display: 'flex', gap: 10, alignItems: 'center' }}>{n > 0 && <button className="linkknop" onClick={() => { markeer(items.map((x) => x.id)); setOpen(false); setOud(false); }}><Check size={12} /> Alles gelezen</button>}
              <button className="linkknop" onClick={() => setOpen(false)} title="Sluiten"><X size={14} /></button></span></div>
          {!ongezien.length && !oud ? <div className="hint" style={{ margin: 4 }}>Geen nieuwe meldingen. Alles bij!</div> : (oud ? items : ongezien).map((x) => {
            const I = ICOON[x.kind] || BellRing;
            const nieuw = !gezien.has(x.id);
            return (
              <button key={x.id} type="button" onClick={() => ga(x)} title="Openen"
                style={{ width: '100%', textAlign: 'left', display: 'flex', alignItems: 'flex-start', gap: 10, padding: '8px 10px', borderRadius: 6, background: nieuw ? '#f0f9ff' : '#fff', color: '#323841', cursor: 'pointer', border: 0, marginBottom: 2 }}>
                <I size={16} style={{ flex: 'none', marginTop: 2, color: x.urgent ? 'var(--r, #b42318)' : 'var(--hd, #1b7ea9)' }} />
                <span style={{ flex: 1, minWidth: 0 }}><b style={{ display: 'block', color: '#003f6b', fontSize: 13.5 }}>{x.title}</b>{x.text && <small style={{ display: 'block', whiteSpace: 'normal', color: 'var(--mu)', fontSize: 12.5 }}>{x.text}</small>}</span>
                {x.at && <small style={{ flex: 'none', color: 'var(--mu2)' }}>{x.at}</small>}
              </button>);
          })}
          {items.length > ongezien.length && <button className="linkknop" style={{ marginTop: 6 }} onClick={() => setOud(!oud)}>{oud ? 'Alleen nieuwe meldingen' : `Gelezen meldingen tonen (${items.length - ongezien.length})`}</button>}
        </div>)}
    </div>);
}
