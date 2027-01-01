// Wat er buiten het ticket loopt (v2.121.4): bestellingen en offertes per ticket als chip in de ticketlijsten en de kop van het ticketvenster.
// Gegevens: 'orders' (h_voorraad.voor_tickets) en 'offers' (h_offerteaanvraag.voor_tickets) in elke ticketlijst.
import { ClipboardList, Package } from 'lucide-react';
import { Chip } from './ui.jsx';

export function BestelChip({ o, mini }) {
  if (!o) return null;
  const k = o.late ? 'r' : o.open ? 'o' : o.ordered || o.toDeliver ? 'b' : 'g';
  const titel = [o.open && `${o.open} nog te bestellen door sales`, o.ordered && `${o.ordered} besteld en onderweg`, o.received && `${o.received} binnen`, o.toDeliver && `${o.toDeliver} nog leveren aan de klant`, o.late && `${o.late} te laat`].filter(Boolean).join(', ');
  if (mini) return <span className="mt-mini" title={`Bestelling: ${titel}`}><Package size={11} /> {o.label}</span>;
  return <Chip k={k} title={`Bestelling voor dit ticket: ${titel}`}><Package size={11} /> {o.label}</Chip>;
}

export function OfferteChip({ o, mini }) {
  if (!o?.length) return null;
  const tekst = o.length === 1 ? `offerte ${o[0].nr}: ${o[0].label}` : `${o.length} offertes lopen`;
  if (mini) return <span className="mt-mini" title={tekst}><ClipboardList size={11} /> {tekst}</span>;
  return <Chip k="o" title={o.map((x) => `${x.nr}: ${x.label}`).join('\n')}><ClipboardList size={11} /> {tekst}</Chip>;
}

export function LopendChips({ t, mini }) {
  return <><BestelChip o={t.orders} mini={mini} /><OfferteChip o={t.offers} mini={mini} /></>;
}
