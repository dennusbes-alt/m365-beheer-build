// Een geplakte handtekening uitlezen (v2.170). Uitgangspunt: er valt NIETS stil weg. Elke regel krijgt een plek in het ontwerp, of staat in `niet` met de reden.
// Losse functies zonder scherm; test: Scripts/tests/test_handtekening_plak.py (draait dit bestand in node).
const SOCIAL = [['LinkedIn', /linkedin\.com\/(company|school|showcase)\//i, /linked-?in/i], ['Facebook', /(facebook|fb)\.com\//i, /facebook|(^|[^a-z])fb([^a-z]|$)/i], ['Instagram', /instagram\.com\//i, /instagram|insta\b/i],
  ['YouTube', /(youtube\.com|youtu\.be)\//i, /youtube/i], ['Twitter (X)', /(twitter|\/\/(www\.)?x)\.com\//i, /twitter|(^|[^a-z])x[-_ ]?(logo|icon)/i], ['TikTok', /tiktok\.com\//i, /tiktok/i]];
const BLOK = /^(P|DIV|TR|LI|H[1-6]|TABLE|UL|OL|BLOCKQUOTE)$/;
export const net = (t) => String(t || '').replace(/[\u00a0\u200b\u200c\u200d\ufeff\s]+/g, ' ').trim();
export const plat = (t) => net(t).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
/** Een nummer of postcode breekt niet halverwege af: vaste spaties ertussen. */
export const heelhouden = (t) => String(t || '').replace(/\b(\d{4}) ([A-Z]{2})\b/g, '$1\u00a0$2').replace(/(?:\+|\b0)\d[\d ().-]{7,18}\d/g, (x) => x.replace(/ /g, '\u00a0'));
export const cijfers = (t) => String(t || '').replace(/\(0\)/g, '').replace(/\D/g, '').replace(/^(0031|31)0?(?=\d{9}$)/, '0');

/** Veel e-mail heeft beveiligde links (Outlook, INKY, Proofpoint): het echte adres eruit halen. heel = false: alleen de website is bekend, niet de pagina. */
export function echteLink(h) {
  let w = String(h || '').trim();
  for (let i = 0; i < 4; i += 1) {
    let u; try { u = new URL(w); } catch { return { url: '', heel: false }; }
    const q = u.searchParams;
    if (/safelinks\.protection\.(outlook|office365)\.(com|us)$/i.test(u.hostname) && q.get('url')) { w = q.get('url'); continue; }
    if (/(^|\.)google\.[a-z.]+$/i.test(u.hostname) && u.pathname === '/url' && (q.get('q') || q.get('url'))) { w = q.get('q') || q.get('url'); continue; }
    const pp = /^\/v3\/__(.+?)__;/.exec(u.pathname + u.search); if (/urldefense\.(com|proofpoint\.com)$/i.test(u.hostname) && pp) { w = pp[1].replace(/^(https?):\/(?!\/)/, '$1://'); continue; }
    if (/(^|\.)inky\.com$/i.test(u.hostname) && q.get('domain')) return { url: `https://${q.get('domain')}/`, heel: false };
    return { url: w, heel: true };
  }
  return { url: '', heel: false };
}
const WA = /(wa\.me|whatsapp\.com)\//i;
/** Hoort dit plaatje of deze link bij een platform? Kijkt naar de link en anders naar de naam van het plaatje. */
export function platformVan(link, alt = '', src = '') {
  const l = echteLink(link); const naam = `${alt} ${/^data:/.test(src) ? '' : src.split(/[\\/]/).pop()}`;
  if (WA.test(l.url) || /whats-?app/i.test(naam)) return { p: 'WhatsApp', url: l.heel && WA.test(l.url) ? l.url : '' };
  const s = SOCIAL.find(([, re]) => re.test(l.url)) || (!l.heel || !l.url || /logo|ic(o|oo)n/i.test(naam) ? SOCIAL.find(([, , re]) => re.test(naam) || (l.url && !l.heel && re.test(l.url))) : null);
  if (!s) return null;
  return { p: s[0], url: l.heel && s[1].test(l.url) ? l.url.replace(/^http:/i, 'https:') : '' };
}

export function kleur(w) {   // elke schrijfwijze (rgb, naam, #abc) naar #rrggbb; onbekend = ''
  if (!w || /inherit|initial|windowtext|transparent|currentcolor|var\(/i.test(w)) return '';
  const x = document.createElement('canvas').getContext('2d');
  x.fillStyle = '#010203'; x.fillStyle = w;
  return /^#[0-9a-f]{6}$/i.test(x.fillStyle) && x.fillStyle !== '#010203' ? x.fillStyle.toLowerCase() : '';
}
const donkerGenoeg = (k) => (k && [1, 3, 5].reduce((n, i) => n + parseInt(k.slice(i, i + 2), 16), 0) > 590 ? '' : k);   // bijna wit: kleur van de donkere modus, niet van de handtekening
const punten = (w) => { const m = /^([\d.]+)(pt|px)?$/.exec(String(w || '').trim()); return m ? Math.round(m[2] === 'px' ? m[1] * 0.75 : +m[1]) : 0; };

function opmaak(el) {   // opmaak staat bij e-mail op het element zelf of op een van de ouders
  const o = { kleur: '', punt: 0, letter: '', vet: false, streep: false, link: '' };
  for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
    const s = e.style || {};
    o.kleur = o.kleur || donkerGenoeg(kleur(e.getAttribute('data-ogsc') || s.color || (e.tagName === 'FONT' && e.getAttribute('color'))));   // data-ogsc: de echte kleur als Outlook in de donkere modus stond
    o.punt = o.punt || punten(s.fontSize);
    o.letter = o.letter || net((s.fontFamily || (e.tagName === 'FONT' && e.getAttribute('face')) || '').split(',')[0].replace(/["']/g, ''));
    o.vet = o.vet || /^(B|STRONG)$/.test(e.tagName) || /bold|[6-9]00/.test(s.fontWeight || '');
    o.streep = o.streep || e.tagName === 'U' || /underline/.test(s.textDecoration || s.textDecorationLine || '');
    if (!o.link && e.tagName === 'A') o.link = e.getAttribute('href') || '';
  }
  return o;
}

/** Staat een plaatje in een tabel naast de tekst? Dan telt die plek, ook als er een groet boven staat. */
const naast = (n) => {
  for (let c = n.closest('td,th'); c; c = c.parentElement?.closest('td,th')) {
    const heeft = (r) => { for (let x = c[r]; x; x = x[r]) if (net(x.textContent)) return true; return false; };
    if (net(c.textContent)) return '';   // tekst in dezelfde cel: geen aparte logokolom
    if (heeft('nextElementSibling')) return 'links';
    if (heeft('previousElementSibling')) return 'rechts';
  }
  return '';
};
/** Geplakte HTML -> {regels: [{t, stukken, iconen}], beelden: [{nr, src, alt, link, plek, b, h}], lijn}. nr = volgnummer van de afbeelding in de HTML. */
export function ontleedPlak(html) {
  const doc = new DOMParser().parseFromString(html, 'text/html');   // losstaand document: er wordt niets geladen of uitgevoerd
  doc.querySelectorAll('style, script, head, title, xml').forEach((e) => e.remove());
  const regels = [], beelden = []; let nu = [], iconen = [], lijn = '', nr = 0;
  const klaar = (leeg) => { const t = net(nu.map((x) => x.t).join('')); if (t || iconen.length || leeg) regels.push({ t, stukken: nu.filter((x) => net(x.t)), iconen }); nu = []; iconen = []; };
  const vol = () => net(nu.map((x) => x.t).join(''));
  const loop = (n) => {
    if (n.nodeType === 3) { if (n.data) nu.push({ t: n.data.replace(/[\r\n\t]+/g, ' '), ...opmaak(n.parentElement) }); return; }
    if (n.nodeType !== 1 || /none/.test(n.style?.display || '') || /^(hide|all)/.test(n.style?.msoHide || '')) return;
    if (n.tagName === 'BR') { klaar(!vol() && !iconen.length); return; }
    if (n.tagName === 'IMG') {
      const a = n.closest('a')?.getAttribute('href') || ''; const src = n.getAttribute('src') || ''; const alt = net(`${n.getAttribute('alt') || ''} ${n.getAttribute('title') || ''}`);
      const maat = (k) => parseFloat(n.style[k]) * (/pt$/.test(n.style[k]) ? 4 / 3 : 1) || parseFloat(n.getAttribute(k)) || 0;
      const p = platformVan(a, alt, src);
      beelden.push({ nr, src, alt, link: a, platform: p?.p || '', plek: naast(n) || (regels.some((r) => r.t) || vol() ? (n.closest('td') && !n.closest('p')?.previousElementSibling ? 'rechts' : 'onder') : 'links'), b: maat('width'), h: maat('height') });
      if (p) iconen.push(p);
      nr += 1; return;
    }
    if (n.tagName === 'TD') {
      const s = n.style; const zij = ['Left', 'Right'].find((k) => parseFloat(s[`border${k}Width`]) > 0 && s[`border${k}Style`] !== 'none');
      if (zij) lijn = lijn || kleur(s[`border${zij}Color`]) || '#cccccc';
    }
    const blok = BLOK.test(n.tagName) || n.tagName === 'TD';
    if (blok && vol()) klaar();
    const voor = regels.length;
    n.childNodes.forEach(loop);
    if (blok) klaar(n.tagName === 'P' && regels.length === voor && !n.querySelector('img'));   // een alinea zonder tekst is een witregel
  };
  loop(doc.body);
  const leeg = (r) => !r.t && !r.iconen.length;
  while (regels.length && leeg(regels[0])) regels.shift();
  while (regels.length && leeg(regels[regels.length - 1])) regels.pop();
  return { regels: regels.slice(0, 250), beelden, lijn };
}

/** Outlook voor Windows plakt plaatjes als verwijzing naar een bestand op de pc; de plaatjes zelf zitten in de RTF op hetzelfde klembord. -> [data-url | ''] op volgorde. */
export function rtfBeelden(rtf) {
  const kop = /{\\pict[\s\S]+?\\bliptag-?\d+(\\blipupi-?\d+)?({\\\*\\blipuid\s?[\da-fA-F]+)?[\s}]*?/;
  const uit = [];
  for (const m of String(rtf || '').matchAll(new RegExp(`(?:(${kop.source}))([\\da-fA-F\\s]+)\\}`, 'g'))) {
    const soort = m[1].includes('\\pngblip') ? 'image/png' : m[1].includes('\\jpegblip') ? 'image/jpeg' : ''; const h = m[m.length - 1].replace(/[^\da-fA-F]/g, '');
    if (!soort || h.length < 200) { uit.push(''); continue; }
    let b = ''; for (let i = 0; i + 1 < h.length; i += 2) b += String.fromCharCode(parseInt(h.substr(i, 2), 16));
    uit.push(`data:${soort};base64,${btoa(b)}`);
  }
  return uit;
}

const MAG = /^(P|DIV|SPAN|TABLE|TBODY|THEAD|TFOOT|TR|TD|TH|COL|COLGROUP|BR|B|STRONG|I|EM|U|FONT|A|IMG|UL|OL|LI|H[1-6]|HR|SMALL|SUP|SUB|CENTER|BLOCKQUOTE)$/;
/** De oude handtekening om te laten zien: zelfde opmaak en plaatjes, zonder links, scripts of iets dat geladen wordt. beelden: {volgnummer: data-url}. */
export function origineel(html, beelden) {
  const doc = new DOMParser().parseFromString(html, 'text/html'); let nr = 0;
  doc.querySelectorAll('style, script, head, title, xml, iframe, object, embed, form, link, meta, svg').forEach((e) => e.remove());
  [...doc.body.querySelectorAll('*')].forEach((e) => {
    const img = e.tagName === 'IMG' ? beelden[nr] || '' : null; if (e.tagName === 'IMG') nr += 1;
    if (!MAG.test(e.tagName)) { e.replaceWith(...e.childNodes); return; }
    const og = e.getAttribute('data-ogsc');
    [...e.attributes].forEach((a) => { if (!/^(style|width|height|align|valign|color|face|size|bgcolor|border|cellpadding|cellspacing|colspan|rowspan|alt)$/i.test(a.name)) e.removeAttribute(a.name); });
    if (e.style.length) { [...e.style].forEach((k) => { if (/url\(|expression/i.test(e.style.getPropertyValue(k)) || /^(position|z-index)$/.test(k)) e.style.removeProperty(k); }); if (og !== null) e.style.color = og; if (og !== null || /rgb\((\d|[1-4]\d), /.test(e.style.backgroundColor)) e.style.removeProperty('background-color'); }
    if (img === null) return;
    if (img) e.setAttribute('src', img); else { const s = doc.createElement('span'); s.textContent = net(e.getAttribute('alt')) || 'plaatje'; s.setAttribute('style', 'border:1px dashed #b8c4cd;color:#5b6670;font-size:11px;padding:2px 5px'); e.replaceWith(s); }
  });
  return `<!doctype html><meta charset="utf-8"><style>body{margin:16px;font:10pt Arial,sans-serif;color:#222;background:#fff;overflow-wrap:anywhere}p{margin:0}img{max-width:100%}a{color:#0563c1;text-decoration:underline}</style>${doc.body.innerHTML}`;
}

// ---------------------------------------------------------------- herkennen
const TEL = /(?:\+|\b00)?\(?\d[\d\s().\-/\u2011\u2013]{6,20}\d/g;
const MAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
const WEB = /(?:https?:\/\/)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:nl|com|eu|org|net|be|de|nu|info|online|shop|amsterdam|frl|fr|uk|io|app|tech|care|biz|test)(?:\/[^\s|,]*)?(?=$|[\s|,;)\]])/gi;
const LABEL = /^(t|m|f|e|w|i|a|p|b|tel|telefoon|telefoonnummer|telephone|phone|telefon|mob|mobiel|mobil|mobile|gsm|cell|handy|fax|faxnummer|e-?mail|mail|web|website|site|internet|url|app|whats-?app|wa|adres|address|of|en|or)$/;
const GROET = /^((met|mit|with|kind|best|warm|beste|hartelijke|vriendelijke|vriendelijk|freundliche|freundlichen|viele|liebe|cordiales?|bien|sincerely|yours|regards|groet|groeten|groetjes|cordialement|mvg|m\.v\.g|hoogachtend|salutations|saludos|een (fijne|goede)|alvast)\b)/;
const KLEIN = /vertrouwelijk|confidential|geen rechten|rechten worden ontle|ontleend|ontleent|disclaimer|aansprakelijk|liab|voorbehoud|behouden ons|uitsluitend bestemd|only for|intended (solely|only|for)|geadresseerde|addressee|algemene voorwaarden|vrijblijvend|virus|kennisneming|milieu|environment|print(en|ing)? (this|deze)/i;
const RECHTSVORM = /(^|\s)(b\.?\s?v\.?|n\.?\s?v\.?|v\.?\s?o\.?\s?f\.?|gmbh|ltd\.?|stichting|holding|maatschap|vereniging|co(ö|o)peratie)($|[\s,.])/i;
const ALGEMEEN = /^(info|contact|sales|verkoop|service|servicedesk|support|helpdesk|administratie|admin|planning|receptie|balie|office|kantoor|mail|facturen|boekhouding|orders?|bestel\w*|magazijn|werkplaats|hr|personeel|hallo|hello|welkom)\b/;
const VASTNUMMER = /(direct|doorkies)/i;
const VANBEDRIJF = /(algemeen|kantoor|service|storing|balie|receptie|magazijn|werkplaats|spoed|hoofd|centrale|support|helpdesk|administratie|planning|24)/i;
const PERDAG = /^(aanwezig|werkdagen|werkzaam|ik werk|mijn werkdagen|available|working days|niet aanwezig|vrij op)/;
const STRAAT = /^[a-zà-ÿ'’][\wà-ÿ.'’\- ]{2,45}\s\d{1,5}\s?[a-z]?([-/+ ]{1,3}[\da-z]{1,4})?$/i;
const POSTCODE = /\b[1-9]\d{3}\s?[A-Z]{2}\b(?=\s|,|$)|^(?:[A-Z]{1,2}-)?\d{4,5}\s+[A-Z][a-zà-ÿ]/;
const LAND = /^(nederland|the netherlands|netherlands|belgie|belgium|duitsland|germany|deutschland)$/;

const voornaam = (x) => plat(x.name.split(/[|,(]| - /)[0]);
function persoonZoeken(regels, kandidaat, users) {
  const alles = plat(regels.map((r) => r.t).join('\n')); const k = plat(kandidaat?.split('|')[0]);
  const een = (l) => (l.length === 1 ? l[0] : null);
  return users.find((x) => x.mail && alles.includes(plat(x.mail))) || users.find((x) => voornaam(x) === k || regels.some((r) => plat(r.t) === voornaam(x) || plat(r.t) === plat(x.name)))
    || (k ? een(users.filter((x) => voornaam(x).split(' ')[0] === k)) || een(users.filter((x) => k.includes(' ') && voornaam(x).split(' ')[0] === k.split(' ')[0] && voornaam(x).split(' ').pop() === k.split(' ').pop())) : null) || null;
}

/** Regels herkennen -> {naam, persoon, nummers, adressen, bedrijf, ...}; maakOntwerp() maakt er het ontwerp van. */
export function leesHandtekening({ regels, lijn }, users, f, letters) {
  const delen = [];   // elke regel opgeknipt bij | en bolletjes
  regels.forEach((r) => {
    if (!r.t && !r.iconen.length) { delen.push({ wit: true }); return; }
    const t = r.t.replace(/\[([^\][]{3,80})\]\s*(?=\1)/g, '').replace(/<(mailto:|https?:)[^>]*>/gi, '').replace(/\[cid:[^\]]*\]/gi, '').trim();
    const st = t.split(/\s*[|•·▪■◦●]\s*/).map(net).filter(Boolean);
    st.forEach((x, i) => delen.push({ t: x, r, kop: !i, iconen: i ? [] : r.iconen }));
    if (!st.length && r.iconen.length) delen.push({ t: '', r, iconen: r.iconen });
  });
  const alleenSocial = (t) => { const w = plat(t).replace(/\b(logo|icoon|icon|afbeelding|image|volg ons( op)?|follow us( on)?)\b|[^a-z() ]/g, ' ').split(/\s+/).filter(Boolean); return w.length > 0 && w.every((x) => /^(linkedin|facebook|instagram|youtube|twitter|\(x\)|x|tiktok|whatsapp|en|and)$/.test(x)) && w.some((x) => x.length > 3); };
  // de naam: de eerste gewone regel na de groet, anders de eerste regel die een naam kan zijn
  let g = -1; delen.slice(0, 25).forEach((d, i) => { if (d.t && GROET.test(plat(d.t)) && d.t.length < 60) g = i; });
  const kan = (d) => d.t && !/[\d@!?:]/.test(d.t) && d.t.length < 50 && !GROET.test(plat(d.t)) && !alleenSocial(d.t) && !/^logo[_ ]/i.test(d.t) && !/\.(nl|com)\b/.test(d.t);
  const isBedrijf = (t) => { const a = plat(t).replace(/[^a-z0-9 ]/g, ''), b = plat(f.bedrijf).replace(/[^a-z0-9 ]/g, ''); return RECHTSVORM.test(t) || (b.length > 3 && (a === b || (a.length > 3 && (b.startsWith(a) || a.startsWith(b)) && t.length < f.bedrijf.length + 14))); };
  const volgVolle = users.map(voornaam);
  let n = g >= 0 ? delen.findIndex((d, i) => i > g && d.t) : delen.findIndex((d) => d.t && volgVolle.includes(plat(d.t)));
  if (g >= 0 && n >= 0 && !kan(delen[n])) n = -1;
  if (g < 0 && n < 0) n = delen.findIndex((d) => kan(d) && !isBedrijf(d.t));
  if (n >= 0 && isBedrijf(delen[n].t) && !volgVolle.includes(plat(delen[n].t))) n = -1;
  const u = persoonZoeken(regels, n >= 0 ? delen[n].t : '', users);
  const naamDeel = n >= 0 ? delen[n] : null;
  const L = { naam: naamDeel ? naamDeel.t : '', u, groet: [], persoon: {}, nummers: [], mails: [], adressen: [], bedrijf: '', web: null, webs: [], socials: [], cta: null, voet: [], klein: [], niet: [], volg: [], regels: [], stijl: { lijn }, lidLinkedin: '' };
  const zet = (v) => { if (!L.volg.includes(v)) L.volg.push(v); };
  const social = (p) => {
    if (p.p === 'WhatsApp') { const c = /(?:wa\.me\/|phone=)\+?(\d{8,15})/.exec(p.url); L.whatsapp = L.whatsapp || { url: p.url, c: c ? cijfers(c[1]) : '' }; return; }
    const al = L.socials.find((x) => x.p === p.p); if (al) al.url = al.url || p.url; else L.socials.push({ p: p.p, url: p.url }); zet('social');
  };
  const link = (d) => d.r.stukken.find((x) => x.link && net(x.t)) || d.r.stukken[0] || {};
  let label = '', sinds = 0, straat = null, kopAdres = '';
  const overhoud = (t, d) => {
    const st = d.r.stukken.filter((x) => x.link && /^https?:/i.test(echteLink(x.link).url) && echteLink(x.link).heel && t.includes(net(x.t)) && net(x.t).length > 2 && !WEB.test(net(x.t))); WEB.lastIndex = 0;
    const een = st[0]; const adres = een && echteLink(een.link).url;
    if (een && !L.cta && net(een.t) === t && t.length < 60 && !KLEIN.test(t)) { L.cta = { t, url: adres }; zet('cta'); return; }
    const tekst = een ? t.replace(net(een.t), `[${net(een.t).replace(/[[\]]/g, '')}](${adres})`) : t;
    if (KLEIN.test(t) || (L.klein.length && t.length > 90)) L.klein.push(een ? t.replace(net(een.t), `${net(een.t)} (${adres})`) : t); else L.voet.push(tekst);
  };
  const straatKwijt = () => { if (straat) { if (straat.zeker) { L.adressen.push(straat.t); zet('adres'); } else overhoud(straat.t, straat.d); straat = null; } };
  delen.forEach((d, i) => {
    if (d.wit) { if (L.volg.length && L.volg[L.volg.length - 1] !== 'wit' && !L.voet.length && !L.klein.length && i > n) L.volg.push('wit'); return; }
    d.iconen.forEach(social);
    if (!d.t) return;
    let t = d.t; const p = plat(t);
    if (/^logo[_ ]\S+$/i.test(t)) return;   // de naam van een plaatje, geen tekst
    if (i <= g && GROET.test(p) && t.length < 60) { L.groet.push(t); return; }
    L.regels.push(t);
    if (i === n) { zet('naam'); sinds = 1; return; }
    if (alleenSocial(t)) { ['LinkedIn', 'Facebook', 'Instagram', 'YouTube', 'Twitter (X)', 'TikTok'].map((x) => [p.indexOf(plat(x).split(' ')[0]), x]).filter(([a]) => a >= 0).sort((a, b) => a[0] - b[0]).map(([, x]) => x).forEach((x) => { const s = d.r.stukken.map((y) => platformVan(y.link)).find((y) => y?.p === x); social({ p: x, url: s?.url || '' }); }); return; }
    if (d.r.stukken.length) d.r.stukken.forEach((x) => { const s = x.link && platformVan(x.link); if (s && t.includes(net(x.t))) { if (/linkedin\.com\/in\//i.test(x.link)) return; social(s); if (s.p !== 'WhatsApp' && t.length < 45) t = net(t.replace(net(x.t), ' ').replace(/\b(volg ons|follow us)( op| on)?\b:?/i, ' ')); } });
    if (d.r.stukken.some((x) => /linkedin\.com\/in\//i.test(echteLink(x.link).url)) && /linked/i.test(t)) { zet('linkedin'); L.persoon.linkedin = true; return; }
    if (!t) return;
    if (PERDAG.test(p)) { L.niet.push({ t, reden: 'geldt alleen voor deze medewerker' }); return; }
    if (i < n) { overhoud(t, d); return; }   // mededeling boven de naam
    // stukjes eruit halen: e-mail, telefoon, website. Wat overblijft is het label of echte tekst.
    const kvk = /\b(kvk|k\.v\.k|kamer van koophandel|btw|vat|iban|bic|swift|ust|rek\.?\s?nr)\b/i.test(t);
    const vondst = [];
    if (!kvk) {
      for (const m of t.matchAll(MAIL)) vondst.push({ s: 'mail', a: m.index, t: m[0] });
      for (const m of t.matchAll(WEB)) if (!vondst.some((v) => m.index < v.a + v.t.length && m.index + m[0].length > v.a)) vondst.push({ s: 'web', a: m.index, t: m[0] });
      for (const m of t.matchAll(TEL)) {
        const raw = m[0].trim(); const c = cijfers(raw);
        if (!(/^0[1-9]\d{8}$/.test(c) || (/^(\+|00)/.test(raw) && c.length >= 8 && c.length <= 15) || /^0(800|900)\d{4,6}$/.test(c)) || /[a-z]$/i.test(t.slice(0, m.index)) || vondst.some((v) => m.index < v.a + v.t.length && m.index + m[0].length > v.a)) continue;
        vondst.push({ s: 'tel', a: m.index, t: raw, c });
      }
    }
    vondst.sort((a, b) => a.a - b.a);
    if (!vondst.length && plat(t).replace(/[^a-z -]/g, '').split(/\s+/).filter(Boolean).every((w) => LABEL.test(w))) { label = t; return; }   // 'Telefoon:' in een eigen vak, het nummer volgt
    let over = '', eind = 0;
    const los = (tussen) => { const s = net(tussen.replace(/^[\s,;:/)\]-]+|[\s,;/([-]+$/g, '')); return s; };
    vondst.forEach((v) => {
      let lab = los(t.slice(eind, v.a)); eind = v.a + v.t.length;
      if (!lab && label) { lab = label; }
      label = '';
      const w = plat(lab).replace(/[^a-z -]/g, '').split(/\s+/).filter(Boolean); const puur = w.every((x) => LABEL.test(x));
      if (v.s === 'tel') {
        if (!puur && lab.length > 34) { over += ` ${lab}`; lab = ''; }
        const wa = /whats-?app|(^|\s)(app|wa)($|\W)/i.test(lab); const fax = /fax/i.test(lab) || /^f\W*$/i.test(lab); const mob = /^06/.test(v.c);
        if (L.nummers.some((x) => x.c === v.c && !wa)) return;
        const eigen = u && [u.mobile, u.phone].some((x) => x && cijfers(x) === v.c); const gedeeld = users.filter((x) => [x.mobile, x.phone].some((y) => y && cijfers(y) === v.c)).length > 1;
        const soort = wa ? 'app' : fax ? 'fax' : mob ? 'mobiel' : 'vast';
        const alEigen = L.nummers.some((x) => x.van === 'persoon' && x.soort === soort);
        const van = soort === 'app' || soort === 'fax' || alEigen ? 'bedrijf' : eigen && !(gedeeld && !mob) ? 'persoon' : VASTNUMMER.test(lab) ? 'persoon' : VANBEDRIJF.test(lab) ? 'bedrijf' : mob && L.naam ? 'persoon' : 'bedrijf';
        L.nummers.push({ c: v.c, t: v.t, label: lab.replace(/\s*[:.]$/, ''), soort, van }); zet(soort === 'mobiel' ? 'mobiel' : 'vast');
      } else if (v.s === 'mail') {
        if (!puur) over += ` ${lab}`;
        const m = v.t.toLowerCase(); const woorden = plat(L.naam || u?.name || '').split(/[\s-]+/).filter((x) => x.length > 2);
        if ((u && m === plat(u.mail)) || (!ALGEMEEN.test(m) && L.naam && (woorden.some((x) => m.split('@')[0].includes(x)) || !L.persoon.mail))) { L.persoon.mail = L.persoon.mail || v.t; zet('email'); } else if (!L.mails.includes(v.t)) { L.mails.push(v.t); zet('adres'); }
        L.stijl.link = L.stijl.link || link(d);
      } else {
        if (!puur) over += ` ${lab}`;
        const kaal = v.t.replace(/^https?:\/\//i, '').replace(/\/$/, ''); const h = d.r.stukken.filter((x) => net(x.t).includes(v.t)).map((x) => echteLink(x.link)).find((x) => x.heel && /^https?:/i.test(x.url));
        if (L.web && plat(L.web.t).replace(/^www\./, '') === plat(kaal).replace(/^www\./, '')) return;
        const w2 = { t: kaal, url: (h?.url || `https://${kaal}`).replace(/^http:/i, 'https:') };
        if (!L.web) { L.web = w2; zet('website'); L.stijl.link = L.stijl.link || link(d); } else L.webs.push(w2);
      }
    });
    if (vondst.length) { over = net(`${over} ${los(t.slice(eind))}`); } else over = t;
    if (!vondst.length && label) { over = `${label} ${t}`; label = ''; }
    if (!/[a-z0-9]/i.test(over) || (vondst.length && plat(over).replace(/[^a-z ]/g, '').split(/\s+/).filter(Boolean).every((w) => LABEL.test(w)) && !/\d/.test(over))) return;
    const q = plat(over);
    if (i <= n + 6 && /(bezoek|post|vestiging|kantoor)\w*adres\W*$|^(vestiging|locatie)\b.{0,30}$/i.test(over) && !/\d/.test(over)) { kopAdres = over.replace(/\W+$/, ''); return; }
    if (!kvk && POSTCODE.test(over) && over.length < 140) {
      const a = [straat ? straat.t : '', over].filter(Boolean).join(', '); straat = null;
      L.adressen.push(`${kopAdres ? `${kopAdres}: ` : ''}${a}`); kopAdres = ''; zet('adres'); return;
    }
    straatKwijt();
    if (!kvk && STRAAT.test(over) && !/\b(tot|t\/m|jaar|sinds)\b/i.test(over)) { straat = { t: over, d, zeker: /(straat|weg|laan|kade|plein|dijk|hof|singel|park|steeg|pad|kolk|baan|dreef|gracht|ring|poort|markt|strasse|street|road)\b/i.test(over) }; return; }
    if (LAND.test(q) && L.adressen.length) { L.adressen[L.adressen.length - 1] += `, ${over}`; return; }
    if (isBedrijf(over) && over.length < 70) { if (!L.bedrijf) L.bedrijf = over; else if (plat(L.bedrijf) !== q) L.voet.push(over); zet('adres'); return; }
    if (u?.title && q === plat(u.title)) { zet('functie'); L.persoon.title = over; sinds = 2; return; }
    if (u?.dept && q === plat(u.dept)) { zet('afdeling'); L.persoon.dept = over; return; }
    if (u?.title && u?.dept && q.includes(plat(u.title)) && q.includes(plat(u.dept))) { zet('functie'); zet('afdeling'); return; }
    if (n >= 0 && sinds === 1 && !L.persoon.title && !/\d/.test(over) && over.length < 70 && !/[!?]$|:$/.test(over) && !vondst.length && !L.adressen.length && !L.nummers.length && !L.web && !d.r.stukken.some((x) => x.link)) { zet('functie'); L.persoon.title = over; L.functieStijl = d.r.stukken[0]; return; }
    overhoud(over, d);
  });
  straatKwijt();
  if (L.whatsapp) { const al = L.nummers.find((x) => x.c === L.whatsapp.c || x.soort === 'app'); if (al) { al.soort = 'app'; al.van = 'bedrijf'; } else if (L.whatsapp.c) L.nummers.push({ c: L.whatsapp.c, t: L.whatsapp.c.replace(/^06/, '+31 6 ').replace(/^31/, '+31 '), label: 'WhatsApp', soort: 'app', van: 'bedrijf' }); }
  if (L.volg.filter((v) => v !== 'wit').length + (L.voet.length + L.klein.length ? 1 : 0) < 2) return null;
  // letters en kleuren
  const naam = naamDeel?.r.stukken[0]; const gewoon = regels.flatMap((r) => r.stukken).filter((x) => x !== naam && !x.link);
  const vaak = (k) => { const c = {}; gewoon.forEach((x) => { if (x[k]) c[x[k]] = (c[x[k]] || 0) + x.t.length; }); return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0]; };
  const letter = letters.find((x) => x.toLowerCase() === String(vaak('letter') || naam?.letter || '').toLowerCase());
  const grens = (x, laag, hoog) => Math.min(hoog, Math.max(laag, x));
  L.opmaak = { kleur: vaak('kleur') || '#333333', ...(+vaak('punt') ? { grootte: grens(+vaak('punt'), 7, 12) } : {}), ...(letter ? { letter } : {}), naamVet: naam ? naam.vet : true,
    ...(naam?.kleur ? { naamKleur: naam.kleur } : { naamKleur: vaak('kleur') || '#333333' }), ...(naam?.punt ? { naamGrootte: grens(naam.punt, 7, 14) } : {}), ...(L.stijl.link?.kleur ? { linkKleur: L.stijl.link.kleur } : {}), linkStreep: !!L.stijl.link?.streep,
    ...(L.functieStijl && (L.functieStijl.vet || L.functieStijl.kleur) ? { stijl: { functie: { ...(L.functieStijl.kleur ? { kleur: L.functieStijl.kleur } : {}), ...(L.functieStijl.vet ? { vet: true } : {}) } } } : {}) };
  return L;
}

const KORTLABEL = { app: 'WhatsApp', fax: 'Fax', mobiel: 'Mobiel', vast: 'Tel' };
const internationaal = (c) => (/^0[1-9]/.test(c) ? `31${c.slice(1)}` : c.replace(/^00/, ''));
/** Wat er gelezen is -> ontwerp. nummers: eventueel aangepaste keuze per nummer (van: persoon | bedrijf). */
export function maakOntwerp(L, nummers = L.nummers, f = {}) {
  const o = { ...L.opmaak }; const persoon = { ...L.persoon, name: L.u?.name || L.naam, id: L.u?.id || '' };
  let volg = L.volg.filter((v) => !['vast', 'mobiel', 'cta'].includes(v));
  const plek = L.volg.findIndex((v) => v === 'vast' || v === 'mobiel'); const voor = plek < 0 ? 0 : L.volg.slice(0, plek).filter((v) => !['vast', 'mobiel', 'cta'].includes(v)).length;
  const eigen = []; const extra = []; let cta = L.cta; const voet = [...L.voet];
  nummers.forEach((x) => {
    if (x.van === 'persoon') { const k = x.soort === 'vast' ? 'vast' : 'mobiel'; if (!eigen.includes(k)) { eigen.push(k); persoon[k === 'vast' ? 'phone' : 'mobile'] = x.t; o[`${k}Label`] = x.label && x.label.length < 6 ? `${x.label}:` : x.label ? { vast: 'T:', mobiel: 'M:' }[k] : ''; return; } }
    if (x.soort === 'app' && !cta) { cta = { t: `WhatsApp ${x.t}`, url: `https://wa.me/${internationaal(x.c)}` }; return; }
    extra.push(`${x.soort === 'app' || !x.label || /^[a-z]$/i.test(x.label) ? KORTLABEL[x.soort] : x.label}: ${x.t}`);
  });
  volg.splice(voor, 0, ...eigen);
  if (cta) { const na = Math.max(...['website', 'adres', 'email', 'vast', 'mobiel', 'functie', 'naam'].map((v) => volg.indexOf(v))); volg.splice(na + 1, 0, 'cta'); o.ctaTekst = cta.t; o.ctaUrl = cta.url; }
  if (!volg.includes('naam')) volg.unshift('naam');
  const adres = [[L.bedrijf || (L.adressen.length ? f.bedrijf : ''), L.adressen[0]].filter(Boolean).join(', '), ...L.adressen.slice(1), ...extra, ...L.mails.map((m) => `E-mail: ${m}`)].filter(Boolean);
  let regel = ''; const teVeel = []; adres.forEach((x) => { const y = regel ? `${regel} | ${x}` : x; if (y.length <= 300) regel = y; else teVeel.push(x); });
  if (teVeel.length) voet.unshift(teVeel.join(' | '));
  if (regel) { o.adres = heelhouden(regel); if (!volg.includes('adres')) volg.push('adres'); } else volg = volg.filter((v) => v !== 'adres');
  if (L.bedrijf) o.bedrijf = L.bedrijf;
  if (L.web) { o.websiteTekst = L.web.t; o.websiteUrl = L.web.url; }
  if (L.webs.length) voet.push(L.webs.map((w) => `[${w.t}](${w.url})`).join(' | '));
  if (L.socials.length) { o.socials = L.socials.map((s) => ({ ...s })); o.socialVorm = 'icoon'; if (!volg.includes('social')) volg.push('social'); }
  o.voettekst = voet.join('\n'); o.disclaimer = L.klein.join('\n');
  o.nieuw = volg.filter((v, i, l) => v !== 'wit' || (i && l[i - 1] !== 'wit')); while (o.nieuw[o.nieuw.length - 1] === 'wit') o.nieuw.pop();
  return { ontwerp: o, persoon };
}

/** Regels uit de oude handtekening die (nog) niet in dit ontwerp staan. */
export function watMist(L, f, persoon) {
  const velden = [...f.nieuw, ...(f.kolom2 || [])]; const heeft = (v) => velden.includes(v);
  const tekst = [L.naam, persoon.name, heeft('functie') && persoon.title, heeft('afdeling') && persoon.dept, heeft('email') && persoon.mail, heeft('vast') && persoon.phone, heeft('mobiel') && persoon.mobile, heeft('adres') && f.adres, heeft('website') && `${f.websiteTekst} ${f.websiteUrl}`,
    heeft('cta') && `${f.ctaTekst} ${f.ctaUrl}`, heeft('linkedin') && 'linkedin', heeft('social') && f.socials.map((s) => s.p).join(' '), f.voettekst, f.disclaimer].filter(Boolean).join(' \n ');
  const blob = plat(tekst); const nummers = tekst.replace(/\u00a0/g, ' ').split(/[|\n]|(?<=\d) (?=[a-z])/i).map(cijfers).join(' ');
  const niet = new Set(L.niet.map((x) => x.t));
  return L.regels.filter((r) => !niet.has(r)).filter((r) => {
    const tel = [...r.matchAll(TEL)].map((m) => cijfers(m[0])).filter((c) => /^0[1-9]\d{8}$/.test(c)); if (tel.some((c) => !nummers.includes(c))) return true;
    const w = plat(r.replace(TEL, ' ')).split(/[^a-z0-9]+/).filter((x) => x.length > 2 && !LABEL.test(x) && !/^(logo|icoon|icon|volg|ons|follow)$/.test(x)); if (!w.length || (tel.length && w.length === 1)) return false;
    return w.filter((x) => blob.includes(x)).length / w.length < 0.75;
  });
}
