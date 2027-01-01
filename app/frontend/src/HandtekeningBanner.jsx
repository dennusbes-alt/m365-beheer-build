// Banner onder een handtekening (v2.170): de app tekent hem zelf in de huiskleuren van de klant. In INKY heet dit 'Footer Image': PNG, hooguit 10 keer zo breed als hoog,
// onder 300 kB, twee keer zo scherp als nodig en met een link eronder. Zie ook h_handtekening.py (BANNERS).
import { laadBeeld, rand, teken } from './views/Huisstijl.jsx';

const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
export const hex = (r) => '#' + r.map((x) => Math.max(0, Math.min(255, Math.round(x))).toString(16).padStart(2, '0')).join('');
export const licht = (h) => { const [r, g, b] = rgb(h).map((v) => { const x = v / 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
export const opWit = (h) => 1.05 / (licht(h) + 0.05);   // contrast met wit; vanaf 4,5 goed leesbaar
export function leesbaar(h) { let c = rgb(h); for (let i = 0; i < 20 && opWit(hex(c)) < 4.5; i += 1) c = c.map((x) => x * 0.9); return hex(c); }
export const meng = (a, b, deel) => hex(rgb(a).map((v, i) => v + (rgb(b)[i] - v) * deel));   // deel 0 = a, 1 = b
export const verschil = (a, b) => rgb(a).reduce((n, v, i) => n + Math.abs(v - rgb(b)[i]), 0);

export const BANNERS = { balk: 'Strakke balk', lijnen: 'Licht met accent', verloop: 'Kleurverloop', schuin: 'Schuine vlakken', blokken: 'Mozaïek', golf: 'Golven', ringen: 'Ringen', punten: 'Stippen', pijlen: 'Pijlen', kader: 'Wit met kader', knop: 'Met knop' };

const rond = (x, l, t, b, h, r) => { x.beginPath(); x.moveTo(l + r, t); x.arcTo(l + b, t, l + b, t + h, r); x.arcTo(l + b, t + h, l, t + h, r); x.arcTo(l, t + h, l, t, r); x.arcTo(l, t, l + b, t, r); x.closePath(); };
const vlak = (x, kleur, ...p) => { x.fillStyle = kleur; x.beginPath(); p.forEach(([a, b], i) => (i ? x.lineTo(a, b) : x.moveTo(a, b))); x.closePath(); x.fill(); };
const CACHE = new Map();

/** {vorm, tekst, sub, k1, k2, hoogte} -> {url, w, h}. Dezelfde invoer geeft altijd hetzelfde beeld. */
export function tekenBanner(b, breedte, letter) {
  const sleutel = JSON.stringify([b.vorm, b.tekst, b.sub, b.k1, b.k2, b.hoogte, breedte, letter]);
  if (CACHE.has(sleutel)) return CACHE.get(sleutel);
  const W = breedte * 2; const H = Math.max(b.hoogte, Math.ceil(breedte / 10)) * 2;
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const x = cv.getContext('2d'); const k1 = leesbaar(b.k1); const k2 = b.k2; const d2 = leesbaar(k2);
  rond(x, 0, 0, W, H, Math.min(16, H * 0.16)); x.clip();
  const zacht = meng(k1, '#ffffff', 0.91);
  let inkt = '#ffffff'; let tot = W * 0.92; let knop = '';   // tot = tot waar de tekst mag lopen
  if (b.vorm === 'balk') {
    x.fillStyle = k1; x.fillRect(0, 0, W, H); x.fillStyle = k2; x.fillRect(0, H * 0.92, W, H * 0.08);
  } else if (b.vorm === 'lijnen') {
    x.fillStyle = zacht; x.fillRect(0, 0, W, H); x.fillStyle = k1; x.fillRect(0, 0, H * 0.11, H); x.fillStyle = k2; x.fillRect(H * 0.11, 0, H * 0.05, H); inkt = k1;
  } else if (b.vorm === 'verloop') {
    const g = x.createLinearGradient(0, 0, W, H); g.addColorStop(0, k1); g.addColorStop(0.55, meng(k1, d2, 0.5)); g.addColorStop(1, d2); x.fillStyle = g; x.fillRect(0, 0, W, H);
    [[0.84, 0.15, 1.1, 0.10], [0.95, 0.95, 0.9, 0.13], [0.72, 1.15, 0.75, 0.08]].forEach(([a, y, r, o]) => { x.fillStyle = `rgba(255,255,255,${o})`; x.beginPath(); x.arc(W * a, H * y, H * r, 0, 7); x.fill(); });
  } else if (b.vorm === 'schuin') {
    x.fillStyle = k1; x.fillRect(0, 0, W, H); const s = H * 0.55;
    [[0.70, 0.045, meng(k1, '#ffffff', 0.22)], [0.765, 0.13, k2], [0.915, 0.03, meng(k2, '#ffffff', 0.45)], [0.965, 0.2, meng(k1, '#000000', 0.22)]].forEach(([a, br, k]) => vlak(x, k, [W * a + s, 0], [W * (a + br) + s, 0], [W * (a + br), H], [W * a, H]));
    tot = W * 0.69;
  } else if (b.vorm === 'blokken') {
    x.fillStyle = k1; x.fillRect(0, 0, W, H); const n = 3; const z = H / n; const kol = Math.round((W * 0.32) / z);
    const tinten = [k2, meng(k1, '#ffffff', 0.18), meng(k2, '#ffffff', 0.35), meng(k1, '#000000', 0.18), meng(k1, k2, 0.5)];
    for (let i = 0; i < kol; i += 1) for (let j = 0; j < n; j += 1) {   // dichter naar rechts; vast patroon, dus elke keer gelijk
      const g = (i * 7 + j * 13 + i * j * 5) % 11; if (g > 2 + (9 * i) / kol) continue;
      const l = W - (kol - i) * z; const t = j * z; const k = tinten[(i * 3 + j * 2) % tinten.length];
      if (g % 3 === 0) vlak(x, k, [l, t], [l + z, t], [l, t + z]); else if (g % 3 === 1) vlak(x, k, [l + z, t], [l + z, t + z], [l, t + z]); else { x.fillStyle = k; x.fillRect(l, t, z + 0.5, z + 0.5); }
    }
    tot = W * 0.7;
  } else if (b.vorm === 'golf') {
    x.fillStyle = zacht; x.fillRect(0, 0, W, H); inkt = k1;
    const golf = (k, y, hoog, fase) => { x.fillStyle = k; x.beginPath(); x.moveTo(W * 0.3, H); for (let i = 0; i <= 60; i += 1) { const p = i / 60; x.lineTo(W * (0.3 + 0.7 * p), H * (1 - p * y) + Math.sin(p * 6.5 + fase) * H * hoog * p); } x.lineTo(W, H); x.closePath(); x.fill(); };
    golf(meng(k2, '#ffffff', 0.55), 0.85, 0.15, 0); golf(k2, 0.6, 0.13, 1.4); golf(k1, 0.32, 0.1, 2.6);
    tot = W * 0.72;
  } else if (b.vorm === 'ringen') {
    x.fillStyle = k1; x.fillRect(0, 0, W, H);
    [[1.55, meng(k1, '#ffffff', 0.1)], [1.2, meng(k1, '#ffffff', 0.2)], [0.87, k2], [0.5, meng(k2, '#ffffff', 0.5)]].forEach(([r, k]) => { x.fillStyle = k; x.beginPath(); x.arc(W * 0.94, H * 0.62, H * r, 0, 7); x.fill(); });
    tot = W * 0.94 - H * 1.3;
  } else if (b.vorm === 'punten') {
    x.fillStyle = zacht; x.fillRect(0, 0, W, H); x.fillStyle = k1; x.fillRect(0, H * 0.94, W, H * 0.06); inkt = k1; const z = H / 6;
    for (let i = 0; i < 16; i += 1) for (let j = 0; j < 5; j += 1) { x.fillStyle = (i + j * 2) % 5 === 0 ? k1 : k2; x.globalAlpha = 0.25 + (0.75 * i) / 15; x.beginPath(); x.arc(W - (16 - i) * z + z * 0.3, z * (j + 0.9), z * (0.1 + (0.24 * i) / 15), 0, 7); x.fill(); }
    x.globalAlpha = 1; tot = W - z * 17;
  } else if (b.vorm === 'pijlen') {
    const g = x.createLinearGradient(0, 0, W, 0); g.addColorStop(0, meng(k1, '#000000', 0.15)); g.addColorStop(1, k1); x.fillStyle = g; x.fillRect(0, 0, W, H); const br = H * 0.3; const p = H * 0.42;
    [[2.5, k2, 1], [1.95, meng(k2, '#ffffff', 0.35), 0.9], [1.4, meng(k1, '#ffffff', 0.45), 0.75]].forEach(([a, k, o]) => { const s = W - H * a; x.globalAlpha = o; vlak(x, k, [s, 0], [s + br, 0], [s + br + p, H / 2], [s + br, H], [s, H], [s + p, H / 2]); }); x.globalAlpha = 1;
    tot = W - H * 2.6;
  } else if (b.vorm === 'kader') {
    x.fillStyle = '#ffffff'; x.fillRect(0, 0, W, H); rond(x, 2, 2, W - 4, H - 4, Math.min(14, H * 0.14)); x.lineWidth = 3; x.strokeStyle = meng(k1, '#ffffff', 0.45); x.stroke();
    x.fillStyle = k1; x.fillRect(H * 0.26, H * 0.24, 6, H * 0.52); vlak(x, k2, [W - H * 0.8, H], [W, H], [W, H * 0.2]); inkt = k1; tot = W - H * 0.95;
  } else {   // knop
    x.fillStyle = zacht; x.fillRect(0, 0, W, H); inkt = k1; knop = b.sub || 'Lees meer';
  }
  const f = (p, vet) => { x.font = `${vet ? 700 : 400} ${p}px "${letter}", Lato, Arial, sans-serif`; };
  const pas = (t, p, ruimte, vet) => { let s = p; f(s, vet); while (s > 12 && x.measureText(t).width > ruimte) { s -= 1; f(s, vet); } return s; };
  x.textBaseline = 'middle'; const l = ['lijnen', 'kader'].includes(b.vorm) ? H * 0.42 : H * 0.34;
  if (knop) {
    const kh = Math.min(H * 0.56, 68); const s = pas(knop, kh * 0.46, W * 0.34, true); const kb = x.measureText(knop).width + kh * 0.95;
    rond(x, W - kb - H * 0.26, (H - kh) / 2, kb, kh, kh / 2); x.fillStyle = k1; x.fill(); x.fillStyle = '#ffffff'; f(s, true); x.fillText(knop, W - kb - H * 0.26 + kh * 0.475, H / 2 + 1);
    tot = W - kb - H * 0.5;
  }
  x.fillStyle = inkt;
  const plat = H < 110; const sub = knop ? '' : b.sub;
  if (sub && plat && b.tekst) {   // smalle balk: naast elkaar
    const s2 = pas(sub, H * 0.3, (tot - l) * 0.45, false); const sb = x.measureText(sub).width;
    x.globalAlpha = 0.92; x.fillText(sub, tot - sb, H / 2 + 1); x.globalAlpha = 1; pas(b.tekst, H * 0.36, tot - l - sb - H * 0.4, true); x.fillText(b.tekst, l, H / 2 + 1); void s2;
  } else if (sub && b.tekst) {
    pas(b.tekst, H * 0.3, tot - l, true); x.fillText(b.tekst, l, H * 0.37); pas(sub, H * 0.2, tot - l, false); x.globalAlpha = 0.9; x.fillText(sub, l, H * 0.68); x.globalAlpha = 1;
  } else if (b.tekst || sub) { pas(b.tekst || sub, H * (plat ? 0.36 : 0.32), tot - l, true); x.fillText(b.tekst || sub, l, H / 2 + 1); }
  const uit = { url: cv.toDataURL('image/png'), w: W, h: H };
  if (CACHE.size > 120) CACHE.clear();
  CACHE.set(sleutel, uit);
  return uit;
}

/** Losse logo's onder een handtekening (partners, keurmerken) -> een rij in een afbeelding; INKY heeft maar een plek voor een plaatje onderaan. Elk logo krijgt ongeveer evenveel oppervlak. */
export async function logoRij(bronnen, breed = 440) {
  const l = [];
  for (const b of bronnen) { const { img, w, h } = await laadBeeld(b); const k = rand(img, w, h); const v = k.w / k.h; const hoog = Math.min(52, Math.max(22, Math.sqrt(3600 / v))); l.push({ img, k, h: hoog, w: hoog * v }); }
  const gat = 26; const som = l.reduce((n, x) => n + x.w, 0); const f = Math.min(1, (breed - gat * (l.length - 1)) / som) * 2; const W = som * f + gat * 2 * (l.length - 1); const top = Math.max(...l.map((x) => x.h)) * f; const H = Math.max(top, W / 9.8);
  const cv = document.createElement('canvas'); cv.width = Math.ceil(Math.max(W, H)); cv.height = Math.ceil(H); const x = cv.getContext('2d'); x.fillStyle = '#ffffff'; x.fillRect(0, 0, cv.width, cv.height);
  let p = 0; l.forEach((y) => { x.drawImage(teken(y, y.w * f, y.h * f, 'contain'), p, (H - y.h * f) / 2); p += y.w * f + gat * 2; });
  return { url: cv.toDataURL('image/png'), w: cv.width, h: cv.height, rij: l.length };
}

/** Eigen afbeelding als banner: rand eraf, hooguit 1200 breed, tussen vierkant en 10 keer zo breed als hoog, onder 290 kB. */
export async function eigenBanner(bron) {
  const { img, w, h } = await laadBeeld(bron);
  const k = rand(img, w, h);
  if (k.w / k.h > 10.05 || k.w < k.h) throw new Error('Deze afbeelding heeft niet de goede vorm voor een banner. Kies een liggende afbeelding, hooguit 10 keer zo breed als hoog.');
  for (let i = 0, s = Math.min(1, 1200 / k.w); i < 9; i += 1, s *= 0.85) {
    const cv = teken({ img, k }, k.w * s, k.h * s, 'contain'); const url = cv.toDataURL('image/png');
    if (url.length * 0.75 < 290 * 1024) return { url, w: cv.width, h: cv.height };
  }
  throw new Error('Deze afbeelding blijft te groot. Kies een eenvoudiger plaatje, bijvoorbeeld zonder foto.');
}
