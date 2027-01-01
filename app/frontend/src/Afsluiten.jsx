// Ticket afronden (v2.170, adviesrapport 5.2.4 en 5.8.6): zonder tijd alleen met een reden, en staat er nog iets open
// (bestelling, licentieaanvraag, offerte, to-do), dan vraagt de app of het ticket toch dicht mag. Zelfde regels als h_afsluiten.py.
import React from 'react';
import { act, api } from './api.js';
import { ask, toast } from './overlays.jsx';

export const GEEN_TIJD = [['', 'Kies waarom...'], ['geboekt', 'De tijd staat al op dit ticket'], ['mededeling', 'Mededeling, er hoefde niets te gebeuren'],
  ['auto', 'Automatische melding, geen actie nodig'], ['dubbel', 'Dubbel ticket'], ['ander', 'De tijd staat op een ander ticket of project'],
  ['spam', 'Spam of reclame'], ['ingetrokken', 'Aanvraag ingetrokken']];

export const geenTijdOk = (min, reden) => +min > 0 || !!reden;

export function GeenTijdReden({ min, value, onChange }) {
  if (+min > 0) return null;
  return (
    <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
      <span className="hint" style={{ margin: 0 }}>Waarom geen tijd?</span>
      <select aria-label="Waarom geen tijd" value={value || ''} onChange={(e) => onChange(e.target.value)} style={{ width: 'auto' }}>
        {GEEN_TIJD.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
    </label>);
}

const VRAAG = 'Je kunt het ticket toch afronden. Wat openstaat blijft dan gewoon staan en moet iemand nog afhandelen.';

// Een actie die een ticket afrondt. Staat er nog iets open, dan eerst vragen; bij ja opnieuw met 'toch'. Geeft null bij een fout of nee.
export async function metToch(naam, body, opts = {}) {
  try { return await api(naam, body, { ...opts, quiet: true }); } catch (e) {
    if (!e.toch) { toast(e.message, 'e'); return null; }
    if (!await ask(`${e.message}\n\n${VRAAG}`, 'Toch afronden', false, 'Er staat nog iets open')) return null;
    return act(naam, { ...body, toch: true }, opts);
  }
}

// Een of meer tickets afronden; geeft {results, ok, failed} of null.
export async function afsluiten(items, msg) {
  const r = await act('sd.afsluiten', { items }, { msg });
  const open = r?.results?.filter((x) => !x.ok && x.toch) || [];
  if (!open.length) return r;
  const tekst = open.length === 1 ? open[0].error : `Bij ${open.length} tickets staat nog iets open:\n${open.map((x) => `- ${x.error}`).join('\n')}`;
  if (!await ask(`${tekst}\n\n${open.length === 1 ? VRAAG : VRAAG.replace('het ticket', 'de tickets')}`, 'Toch afronden', false, 'Er staat nog iets open')) return r;
  const ids = new Set(open.map((x) => x.id));
  const r2 = await act('sd.afsluiten', { items: items.filter((x) => ids.has(x.id)).map((x) => ({ ...x, toch: true })) }, { msg });
  if (!r2) return r;
  const res = [...r.results.filter((x) => !ids.has(x.id)), ...r2.results];
  return { ...r, results: res, ok: res.filter((x) => x.ok).length, failed: res.filter((x) => !x.ok).length };
}
