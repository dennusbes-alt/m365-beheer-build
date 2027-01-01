// Concepten (zie overlays.jsx): een concept hoort bij één onderwerp. Dezelfde venstertitel is daarvoor niet genoeg: 'Melding
// afhandelen' heet bij elke melding zo, en dan stond de tekst (of het e-mailadres) van de vorige melding klaar bij de volgende.

const ID_VELDEN = ['key', 'ticketId', 'id', 'uid', 'tid', 'mac', 'companyId', 'email', 'domain'];
const LIJSTEN = /^(items|ids|keys|sleutels|lekken|meldingen|dev|rijen|apparaten|orders)$/;
const LOS = /^(id|key|sleutel|tid|naam|name)$|(Id|Key|Sleutel)$/;
const kort = (v) => ((typeof v === 'string' && v) || typeof v === 'number' ? String(v) : '');
const idVan = (o) => {
  if (!o || typeof o !== 'object' || Array.isArray(o)) return kort(o);
  const k = ID_VELDEN.find((x) => kort(o[x]));
  return k ? kort(o[k]) : '';
};
const klein = (t) => { let h = 7; for (let i = 0; i < t.length; i += 1) h = (h * 31 + t.charCodeAt(i)) >>> 0; return h.toString(36); };

// Kenmerk van het onderwerp uit de gegevens die het venster meekrijgt (bijv. <Afhandelen items={...} /> of <TijdBoeken t={ticket} />).
// Alleen herkenbare id's; schermgegevens en lijsten met keuzes tellen niet mee, want die verschillen ook bij hetzelfde onderwerp.
export function kenmerkVan(element) {
  const p = element && element.props;
  if (!p) return '';
  const uit = [];
  Object.keys(p).sort().forEach((n) => {
    const w = p[n];
    if (n === 'children' || n === 'close' || typeof w === 'function' || w == null) return;
    if (Array.isArray(w)) {
      if (LIJSTEN.test(n)) { const ids = w.map(idVan).filter(Boolean).sort(); if (ids.length) uit.push(`${n}=${ids.length}:${klein(ids.join('|'))}`); }
    } else if (typeof w === 'object') {
      const id = idVan(w);
      if (id) uit.push(`${n}=${id}`);
    } else if (LOS.test(n) && kort(w)) uit.push(`${n}=${kort(w)}`);
  });
  return uit.join('&').slice(0, 200);
}

// Vooringevulde tekst bij het openen (geen getallen, datums of tijden: die lopen vanzelf door)
export const isOnderwerpTekst = (w) => typeof w === 'string' && !!w.trim() && !/^[\d\s:.,/+-]*$/.test(w);

// Stond er bij het openen in hetzelfde veld een andere tekst dan toen het concept werd gemaakt? Dan gaat het over iets anders.
export function anderOnderwerp(toen, nu) {
  if (!toen || !nu) return false;
  return Object.keys(nu).some((k) => k in toen && toen[k] !== nu[k]);
}
