// Meldingen van nieuwe servicedesktickets (L1-queue) en de bestellijst: licht, staat los zodat de app snel start.
import { useEffect, useRef, useState } from 'react';
import { api, rust } from './api.js';
import { toast } from './overlays.jsx';

export function useMeldingen(aan) {
  const [stand, setStand] = useState({ tickets: [], nieuw: 0, orders: 0 });
  const gezien = useRef(null);
  const bestel = useRef(null);
  useEffect(() => {
    if (!aan) return undefined;
    let t;
    const vraag = async () => {
      try {
        const r = await api('sd.melding', {}, { quiet: true, achter: true });
        if (r.orders != null) {   // sales: nieuwe aanvragen op de bestellijst
          if (bestel.current != null && r.orders > bestel.current) toast(`Er is iets op de bestellijst gezet (${r.orders} te bestellen). Zie Voorraad.`, 'g');
          bestel.current = r.orders;
          setStand((s) => ({ ...s, orders: r.orders }));
        }
        if (r.lead === false) return;
        const ids = new Set(r.tickets.map((x) => x.id));
        if (gezien.current) {
          const nieuw = r.tickets.filter((x) => !gezien.current.has(x.id));
          if (nieuw.length > 2) {   // veel tegelijk: één melding met het aantal
            toast(`${nieuw.length} nieuwe tickets in de servicedesk.`, 'g');
            try { if (window.Notification && Notification.permission === 'granted') new Notification('Nieuwe servicedesktickets', { body: `${nieuw.length} nieuwe tickets` }); } catch { /* geen meldingen */ }
          } else nieuw.forEach((x) => {
            toast(`Nieuw ticket in de servicedesk: ${x.number} ${x.title}${x.company ? ` (${x.company})` : ''}`, 'g');
            try { if (window.Notification && Notification.permission === 'granted') new Notification('Nieuw servicedeskticket', { body: `${x.title}\n${x.company}` }); } catch { /* geen meldingen */ }
          });
        } else {
          try { if (window.Notification && Notification.permission === 'default') Notification.requestPermission(); } catch { /* geen meldingen */ }
        }
        gezien.current = ids;
        setStand((s) => ({ ...s, tickets: r.tickets, nieuw: r.tickets.length }));
      } catch { /* stil */ } finally { t = setTimeout(vraag, rust(60000)); }
    };
    vraag();
    return () => clearTimeout(t);
  }, [aan]);
  return stand;
}

