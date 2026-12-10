// Rechtsklik op tekst die je niet kunt selecteren (knop, chip, kolomkop, keuzelijst): eigen menu met 'Kopiëren' (v2.130.1).
// In invoervelden en bij geselecteerde tekst komt het gewone menu van het systeem (knippen, kopiëren, plakken).
import { toast } from './overlays.jsx';

let menu = null;
const weg = () => { if (menu) { menu.remove(); menu = null; } };

export function tekstVan(doel) {
  const el = doel?.closest?.('select,button,a,[role=tab],.btn,.chip,label,td,th,h1,h2,h3,h4,p,li,code') || doel;
  if (!el) return '';
  const t = el.tagName === 'SELECT' ? (el.selectedOptions[0]?.textContent || '') : (el.innerText || '');
  const schoon = t.replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n').trim();
  return schoon.length <= 600 ? schoon : '';   // een heel scherm kopiëren is nooit de bedoeling
}

export async function kopieer(t) {
  try { await navigator.clipboard.writeText(t); toast('Gekopieerd.', 'g'); } catch { toast('Kopiëren lukte niet.', 'r'); }
}

export function kopieMenu(e) {
  weg();
  const t = tekstVan(e.target);
  if (!t) return;
  const kort = t.replace(/\n/g, ' ');
  menu = document.createElement('div');
  menu.className = 'kopm';
  const knop = document.createElement('button');
  knop.type = 'button';
  const b = document.createElement('b'); b.textContent = 'Kopiëren';
  const s = document.createElement('span'); s.textContent = kort.length > 60 ? `${kort.slice(0, 60)}…` : kort;
  knop.append(b, s);
  knop.addEventListener('click', () => { weg(); kopieer(t); });
  menu.append(knop);
  document.body.append(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = `${Math.max(4, Math.min(e.clientX, innerWidth - r.width - 6))}px`;
  menu.style.top = `${Math.max(4, Math.min(e.clientY, innerHeight - r.height - 6))}px`;
}

if (typeof document !== 'undefined') {
  document.addEventListener('mousedown', (e) => { if (menu && !menu.contains(e.target)) weg(); }, true);
  document.addEventListener('keydown', (e) => { if (menu && e.key === 'Escape') { e.stopPropagation(); weg(); } }, true);
  document.addEventListener('scroll', weg, true);
  window.addEventListener('blur', weg);
}
