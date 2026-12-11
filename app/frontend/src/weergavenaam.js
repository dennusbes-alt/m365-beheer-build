// Weergavenaam-standaard van een klant (v2.143): veel klanten geven alle medewerkers dezelfde vorm, bijv. "Voornaam | Bedrijf" of
// "Voornaam Achternaam - Afdeling". De app leest die vorm uit de bestaande gebruikers en stelt hem voor bij een nieuwe medewerker.

const SCHEIDERS = [' | ', '|', ' - ', ' – ', ' — ', ' / ', ' @ '];
const kl = (s) => String(s || '').trim().toLowerCase();

// Staart van een naam: vanaf de laatste scheider, of een afsluitend deel tussen haakjes.
function staart(naam) {
  const n = String(naam || '').trim();
  const h = n.match(/\s\([^()]+\)$/);
  if (h) return h[0];
  let beste = -1;
  for (const s of SCHEIDERS) { const i = n.lastIndexOf(s); if (i > 0 && i > beste) beste = i; }
  while (beste > 0 && n[beste - 1] === ' ') beste -= 1;   // 'Naam | X': de spatie voor de scheider hoort bij de staart
  return beste > 0 ? n.slice(beste) : '';
}

// Vorm van het deel vóór de staart, als voor- en achternaam bekend zijn.
function vormVan(kern, given, sur) {
  const k = kl(kern); const g = kl(given); const s = kl(sur);
  if (!g) return null;
  if (s && k === `${g} ${s}`) return 'vol';
  if (s && k === `${s}, ${g}`) return 'achter';
  if (s && k === `${s} ${g}`) return 'achtervoor';
  if (s && k === `${g} ${s[0]}.`) return 'voorletter';
  if (k === g) return 'voor';
  return null;
}

export const VORMEN = { vol: 'Voornaam Achternaam', voor: 'Voornaam', achter: 'Achternaam, Voornaam', achtervoor: 'Achternaam Voornaam', voorletter: 'Voornaam A.' };

function kernVan(vorm, given, sur) {
  const g = String(given || '').trim(); const s = String(sur || '').trim();
  if (vorm === 'voor') return g;
  if (vorm === 'achter') return s ? `${s}, ${g}` : g;
  if (vorm === 'achtervoor') return [s, g].filter(Boolean).join(' ');
  if (vorm === 'voorletter') return s ? `${g} ${s[0].toUpperCase()}.` : g;
  return [g, s].filter(Boolean).join(' ');
}

// users: [{name, given, sur, guest, on, lic}]. Geeft null als er geen duidelijke standaard is.
export function standaard(users) {
  const mensen = (users || []).filter((u) => !u.guest && u.on !== false && u.name && !/^(admin|beheer|noreply|no-reply|info|test|nood|break|sync|scan)/i.test(u.name));
  const metLic = mensen.filter((u) => (u.lic || []).length);
  const basis = metLic.length >= 2 ? metLic : mensen;
  if (basis.length < 2) return null;
  // 1. staart (bijv. " | Justdata B.V.") die bij de meeste medewerkers gelijk is
  const tel = {};
  for (const u of basis) { const t = staart(u.name); tel[t] = (tel[t] || 0) + 1; }
  const [suffix, n] = Object.entries(tel).sort((a, b) => b[1] - a[1])[0];
  if (!suffix || n < 2 || n / basis.length < 0.5) {
    // geen gezamenlijke staart: alleen een afwijkende vorm (bijv. "Achternaam, Voornaam") telt als standaard
    const vt = {};
    for (const u of basis) { const v = vormVan(u.name, u.given, u.sur); if (v) vt[v] = (vt[v] || 0) + 1; }
    const top = Object.entries(vt).sort((a, b) => b[1] - a[1])[0];
    if (!top || top[0] === 'vol' || top[1] < 2 || top[1] / basis.length < 0.6) return null;
    return { vorm: top[0], suffix: '', count: top[1], total: basis.length, voorbeeld: basis.find((u) => vormVan(u.name, u.given, u.sur) === top[0])?.name || '' };
  }
  // 2. vorm vóór de staart (voornaam, of voor- en achternaam)
  const vt = {};
  const met = basis.filter((u) => staart(u.name) === suffix);
  for (const u of met) { const v = vormVan(u.name.slice(0, u.name.length - suffix.length), u.given, u.sur); if (v) vt[v] = (vt[v] || 0) + 1; }
  const top = Object.entries(vt).sort((a, b) => b[1] - a[1])[0];
  const vorm = top ? top[0] : (met.every((u) => !u.name.slice(0, u.name.length - suffix.length).trim().includes(' ')) ? 'voor' : 'vol');
  return { vorm, suffix, count: n, total: basis.length, voorbeeld: met[0].name };
}

export function naamVolgens(std, given, sur) {
  const kern = kernVan(std?.vorm || 'vol', given, sur);
  if (!kern) return '';
  return std ? kern + std.suffix : kern;
}

export function beschrijf(std) {
  return std ? `${VORMEN[std.vorm] || 'Voornaam Achternaam'}${std.suffix}` : '';
}

// Wijkt een ingevulde naam af van de standaard?
export function wijktAf(std, naam) {
  if (!std || !String(naam || '').trim()) return false;
  return std.suffix ? !String(naam).trim().endsWith(std.suffix) : false;
}
