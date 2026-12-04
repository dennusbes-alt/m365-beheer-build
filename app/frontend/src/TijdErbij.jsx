// Tijd boeken als onderdeel van een ticketactie (v2.103.6): notitie, klant informeren, to-do, service call, oplossing vastleggen
// en laten wachten hebben een rij 'Tijd' (Geen / 15 / 30 / ...). Na de actie boekt de app die tijd met de actie als omschrijving
// (sd.tijd: neemt het concept en de timer van het ticket mee, dus nooit dubbel). Standaard = de timer van het ticket, anders Geen.
import { Clock } from 'lucide-react';
import { act } from './api.js';
import { MON_MIN, klokGeboekt, klokMinuten } from './Klok.jsx';

export const standaardTijd = (t, sessie = null) => klokMinuten('ticket', t.id, !!t.monitoring) || (sessie?.minutes > 0 ? sessie.minutes : 0);

export function TijdErbij({ t, value, onChange, label = 'Tijd erbij boeken' }) {
  const timer = klokMinuten('ticket', t.id, !!t.monitoring);
  const keuzes = t.monitoring ? MON_MIN.slice(0, 5) : [15, 30, 45, 60, 90];
  const v = +value || 0;
  return (
    <span className="tijd-erbij" title="De tijd komt op dit ticket, met deze actie als omschrijving. Apart boeken is niet nodig.">
      <Clock size={13} /><span className="tijd-erbij-l">{label}</span>
      <button type="button" className={v === 0 ? 'on' : ''} onClick={() => onChange(0)}>Geen</button>
      {keuzes.map((m) => <button type="button" key={m} className={v === m ? 'on' : ''} onClick={() => onChange(m)}>{m < 60 ? `${m} min` : `${m / 60} uur`}</button>)}
      <input type="number" min={0} max={960} value={v || ''} placeholder="min" onChange={(e) => onChange(Math.max(0, +e.target.value || 0))} aria-label="Minuten" />
      {timer ? <span className="tijd-erbij-h">timer {timer} min</span> : null}
    </span>);
}

// Tijd boeken na een geslaagde actie. Geeft de tekst voor de melding terug ('' = niets geboekt, null = boeken mislukt).
export async function boekErbij(t, minuten, omschrijving, sessie = null) {
  if (!(+minuten > 0)) return '';
  const tekst = String(omschrijving || '').trim();
  const r = await act('sd.tijd', { id: t.id, minutes: +minuten, text: tekst.length >= 5 ? tekst.slice(0, 7000) : '', niveau: sessie?.niveau || null }, { msg: 'Tijd boeken in Autotask...' });
  if (!r) return null;
  klokGeboekt('ticket', t.id);
  return ` ${minuten} min geboekt.`;
}
