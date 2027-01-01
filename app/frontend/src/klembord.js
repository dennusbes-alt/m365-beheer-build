// Kopiëren werkt overal hetzelfde (v2.170): eerst de browser, lukt dat niet (Mac: niet toegestaan als de tekst eerst opgehaald moest worden,
// of het venster heeft geen focus) dan de oude manier, en anders zet de app zelf de tekst op het klembord. Alle knoppen gebruiken
// navigator.clipboard.writeText; die vervangen we hier een keer bij het starten.
import { api } from './api.js';

const eigen = navigator.clipboard?.writeText?.bind(navigator.clipboard);

function oudeManier(t) {
  const el = document.createElement('textarea');
  el.value = t; el.setAttribute('readonly', ''); el.style.cssText = 'position:fixed;left:-9999px;top:0';
  const actief = document.activeElement;
  document.body.append(el); el.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { /* dan via de app */ }
  el.remove(); actief?.focus?.();
  return ok;
}

export async function zetKlembord(t) {
  const tekst = String(t ?? '');
  if (eigen) { try { await eigen(tekst); return; } catch { /* volgende manier */ } }
  if (document.hasFocus() && oudeManier(tekst)) return;
  await api('app.klembord', { text: tekst }, { quiet: true, nobusy: true });
}

try {
  if (navigator.clipboard) Object.defineProperty(navigator.clipboard, 'writeText', { configurable: true, value: zetKlembord });
  else Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: zetKlembord } });
} catch { /* browser staat het niet toe: dan zoals het was */ }
