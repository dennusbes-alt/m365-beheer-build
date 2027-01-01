// Ontwerpen voor handtekeningen (v2.170): per thema een paar uitgewerkte ontwerpen in de huiskleuren, het voorbeeld op het scherm, en het voorstel om een bestaande
// handtekening mooier te maken. Alles hier is ook echt zo in INKY in te stellen (twee kolommen, stijl per veld, ronde foto, footerafbeelding): zie h_handtekening.py.
import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Check as Vink, Sparkles, X } from 'lucide-react';
import { Btn, Card, Kies } from './ui.jsx';
import { heelhouden } from './handtekeningLezen.js';
import { hex, leesbaar, licht, opWit, tekenBanner, verschil } from './HandtekeningBanner.jsx';

const GRIJS = '#5b6670';
export const NEP = { id: '', name: 'Anna Voorbeeld', title: 'Medewerker binnendienst', dept: 'Verkoop', mail: 'anna@voorbeeld.nl', mobile: '+31 6 12345678', phone: '+31 20 1234567', days: 'Aanwezig op maandag, dinsdag en donderdag' };
const opDonker = (h) => { let c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); for (let i = 0; i < 20 && licht(hex(c)) < 0.25; i += 1) c = c.map((x) => x + (255 - x) * 0.18); return hex(c); };

const KAAL = { kolom2: [], foto: '', stijl: {}, banner: null, lijn: false, lijnDikte: 2, socialKleur: '', breedte: 450, linkStreep: false, naamVet: true, logoAntwoord: false, grootte: 10 };
const klein = { kleur: GRIJS, pt: 9 };
const ALLES = ['naam', 'functie', 'wit', 'mobiel', 'vast', 'email', 'website', 'wit', 'adres', 'social'];   // een volledige handtekening
const KOP = ['naam', 'functie', 'wit', 'adres', 'social']; const CONTACT = ['mobiel', 'vast', 'email', 'website'];   // verdeeld over twee kolommen
// Elk ontwerp: [naam, (k1, k2) => instellingen]. k1 = hoofdkleur, k2 = tweede kleur. banner: [vorm, hoogte]; tekst en link komen uit de gegevens van de klant.
export const THEMAS = {
  zakelijk: { l: 'Zakelijk', u: 'Strak en rustig. Past bij advocaten, accountants, zorg en overheid.', antwoord: ['naam', 'functie', 'vast', 'mobiel'],
    ontwerpen: [
      ['Sluitbalk', (k1, k2) => ({ logoPlek: 'links', lijn: true, lijnKleur: k2, logoHoogte: 64, naamGrootte: 13, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, adres: klein }, socialKleur: k1,
        nieuw: ['naam', 'functie', 'wit', 'vast', 'mobiel', 'email', 'website', 'wit', 'adres', 'social'], banner: ['balk', 45] })],
      ['Twee kolommen', (k1, k2) => ({ breedte: 600, logoPlek: 'links', lijn: true, lijnKleur: k1, logoHoogte: 60, naamGrootte: 13, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, afdeling: { kleur: GRIJS }, adres: klein }, socialKleur: k1,
        nieuw: ['naam', 'functie', 'afdeling', 'wit', 'adres', 'social'], kolom2: ['vast', 'mobiel', 'email', 'website'] })],
      ['Klassieke letter', (k1) => ({ logoPlek: 'rechts', logoHoogte: 70, naamGrootte: 14, naamKleur: k1, linkKleur: k1, naamVet: false, stijl: { naam: { letter: 'Georgia' }, functie: { letter: 'Georgia', kleur: GRIJS, pt: 11 }, adres: klein }, socialKleur: k1,
        nieuw: ['naam', 'functie', 'wit', 'vast', 'mobiel', 'email', 'website', 'wit', 'adres', 'social'], banner: ['lijnen', 45] })],
      ['Briefpapier', (k1, k2) => ({ breedte: 600, logoPlek: 'rechts', logoHoogte: 66, naamGrootte: 13, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: GRIJS, pt: 11 }, adres: klein }, socialKleur: k2,
        nieuw: KOP, kolom2: ['vast', 'mobiel', 'email', 'website'], banner: ['kader', 62] })],
      ['Met foto', (k1, k2) => ({ logoPlek: 'rechts', foto: 'tegenover', fotoHoogte: 90, logoHoogte: 54, breedte: 600, naamGrootte: 13, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, adres: klein }, socialKleur: k1,
        nieuw: ['naam', 'functie', 'wit', 'vast', 'mobiel', 'email', 'website', 'adres', 'social'], banner: ['lijnen', 60] })],
      ['Ringen', (k1, k2) => ({ logoPlek: 'links', lijn: true, lijnKleur: k1, logoHoogte: 70, naamGrootte: 13, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, adres: klein }, socialKleur: k2, nieuw: ALLES, banner: ['ringen', 72] })],
      ['Zonder banner', (k1, k2) => ({ logoPlek: 'rechts', logoHoogte: 76, naamGrootte: 13, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, adres: klein }, socialKleur: k1, nieuw: ALLES })]] },
  modern: { l: 'Modern', u: 'Grote naam, kleurvlakken en twee kolommen. Past bij techniek, bouw, marketing en winkels.', antwoord: ['naam', 'functie', 'mobiel'],
    ontwerpen: [
      ['Schuine vlakken', (k1, k2) => ({ logoPlek: 'rechts', logoHoogte: 70, naamGrootte: 14, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: k2, vet: true, pt: 11 }, adres: klein }, socialKleur: k1, nieuw: ALLES, banner: ['schuin', 80] })],
      ['Kleurverloop', (k1, k2) => ({ logoPlek: 'links', lijn: true, lijnKleur: k2, logoHoogte: 76, naamGrootte: 14, naamKleur: k2, linkKleur: k1, stijl: { functie: { kleur: k1, vet: true }, adres: klein }, socialKleur: k2, nieuw: ALLES, banner: ['verloop', 84] })],
      ['Mozaïek', (k1, k2) => ({ breedte: 600, logoPlek: 'links', lijn: true, lijnKleur: k1, logoHoogte: 66, naamGrootte: 14, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true, pt: 11 }, adres: klein }, socialKleur: k2,
        nieuw: KOP, kolom2: CONTACT, banner: ['blokken', 84] })],
      ['Pijlen', (k1, k2) => ({ breedte: 600, logoPlek: 'rechts', logoHoogte: 70, naamGrootte: 14, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: k2, vet: true, pt: 11 }, mobiel: { vet: true }, adres: klein }, socialKleur: k1,
        nieuw: KOP, kolom2: CONTACT, banner: ['pijlen', 72] })],
      ['Stippen', (k1, k2) => ({ logoPlek: 'links', lijn: true, lijnKleur: k2, logoHoogte: 72, naamGrootte: 14, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true, pt: 11 }, adres: klein }, socialKleur: k1, nieuw: ALLES, banner: ['punten', 78] })],
      ['Ringen', (k1, k2) => ({ logoPlek: 'rechts', logoHoogte: 74, naamGrootte: 14, naamKleur: k2, linkKleur: k1, stijl: { functie: { kleur: k1, vet: true, pt: 11 }, adres: klein }, socialKleur: k2, nieuw: ALLES, banner: ['ringen', 84] })],
      ['Zonder banner', (k1, k2) => ({ logoPlek: 'links', lijn: true, lijnKleur: k1, logoHoogte: 84, naamGrootte: 14, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: k2, vet: true, pt: 11 }, mobiel: { vet: true }, adres: klein }, socialKleur: k1, nieuw: ALLES })]] },
  persoonlijk: { l: 'Persoonlijk', u: 'Warm, met foto, zachte vormen en een uitnodiging om contact te maken. Past bij advies, coaching en horeca.', antwoord: ['naam', 'mobiel', 'cta'],
    ontwerpen: [
      ['Foto en knop', (k1, k2) => ({ logoPlek: 'rechts', foto: 'tegenover', fotoHoogte: 96, logoHoogte: 56, breedte: 600, naamGrootte: 14, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: k2 }, mobiel: { vet: true }, adres: klein }, socialKleur: k2, nieuw: ALLES, banner: ['knop', 64] })],
      ['Golven', (k1, k2) => ({ logoPlek: 'links', logoHoogte: 72, naamGrootte: 14, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, mobiel: { vet: true }, adres: klein }, socialKleur: k1, nieuw: ALLES, banner: ['golf', 92] })],
      ['Sierlijke naam', (k1, k2) => ({ logoPlek: 'rechts', logoHoogte: 70, naamGrootte: 14, naamVet: false, naamKleur: k2, linkKleur: k1, stijl: { naam: { letter: 'Georgia' }, functie: { letter: 'Georgia', kleur: GRIJS }, adres: klein }, socialKleur: k2, nieuw: ALLES, banner: ['knop', 60] })],
      ['Gezicht voorop', (k1, k2) => ({ logoPlek: 'links', foto: 'plaats', fotoHoogte: 104, lijn: true, lijnKleur: k2, logoHoogte: 60, naamGrootte: 14, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, adres: klein }, socialKleur: k1, nieuw: ALLES, banner: ['golf', 76] })],
      ['Foto met stippen', (k1, k2) => ({ logoPlek: 'rechts', foto: 'tegenover', fotoHoogte: 100, logoHoogte: 58, breedte: 600, naamGrootte: 14, naamKleur: k2, linkKleur: k1, stijl: { functie: { kleur: k1, vet: true }, adres: klein }, socialKleur: k1, nieuw: ALLES, banner: ['punten', 74] })],
      ['Foto zonder banner', (k1, k2) => ({ logoPlek: 'rechts', foto: 'tegenover', fotoHoogte: 110, logoHoogte: 62, breedte: 600, naamGrootte: 14, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true }, mobiel: { vet: true }, adres: klein }, socialKleur: k2, nieuw: ALLES })]] },
  compact: { l: 'Compact', u: 'Kort, alleen het nodige. Past bij wie veel korte e-mails stuurt.', antwoord: ['naam', 'mobiel'],
    ontwerpen: [
      ['In één oogopslag', (k1, k2) => ({ grootte: 9, breedte: 600, logoPlek: 'links', lijn: true, lijnKleur: k2, logoHoogte: 46, naamGrootte: 12, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: k2, vet: true } }, nieuw: ['naam', 'functie', 'website'], kolom2: ['mobiel', 'vast', 'email'] })],
      ['Smalle balk', (k1, k2) => ({ grootte: 9, logoPlek: 'rechts', logoHoogte: 44, naamGrootte: 12, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: GRIJS } }, nieuw: ['naam', 'functie', 'mobiel', 'vast', 'email'], banner: ['verloop', 45] })],
      ['Met knop', (k1, k2) => ({ grootte: 9, logoPlek: 'links', lijn: true, lijnKleur: k1, logoHoogte: 48, naamGrootte: 12, naamKleur: k1, linkKleur: k2, stijl: { functie: { kleur: k2, vet: true } }, nieuw: ['naam', 'functie', 'mobiel', 'vast', 'email'], banner: ['knop', 46] })],
      ['Kleurlijn', (k1) => ({ grootte: 9, logoPlek: 'links', lijn: true, lijnKleur: k1, logoHoogte: 52, naamGrootte: 12, naamKleur: k1, linkKleur: k1, stijl: { functie: { kleur: GRIJS } }, nieuw: ['naam', 'functie', 'mobiel', 'vast', 'email', 'website'] })]] },
};

// ---------------------------------------------------------------- disclaimer
/** Voorbeeldteksten; {b} = de bedrijfsnaam. Gewone taal, geen juridisch advies: de klant beslist. */
const DISC = {
  kort: ['Kort', 'Deze e-mail is alleen bedoeld voor de ontvanger. Heeft u hem per ongeluk gekregen? Laat het ons weten en verwijder het bericht.'],
  uitgebreid: ['Uitgebreid', 'Deze e-mail en de bijlagen zijn vertrouwelijk en alleen bestemd voor de geadresseerde. Is dit bericht niet voor u bedoeld, dan verzoeken wij u de afzender te informeren, het bericht te verwijderen en de inhoud niet te gebruiken of te delen. {b} is niet aansprakelijk voor schade door onjuiste, onvolledige of te late overkomst van dit bericht.'],
  tweetalig: ['Nederlands en Engels', 'Deze e-mail is vertrouwelijk en alleen bestemd voor de geadresseerde. Is dit bericht niet voor u bedoeld, laat het ons dan weten en verwijder het.\nThis e-mail is confidential and intended only for the addressee. If you received it in error, please let us know and delete it.'],
  zorg: ['Zorg en persoonsgegevens', 'Dit bericht kan vertrouwelijke of medische persoonsgegevens bevatten en is alleen bestemd voor de geadresseerde. Heeft u het ten onrechte ontvangen, open dan geen bijlagen, laat het {b} direct weten en verwijder het bericht.'],
  milieu: ['Kort, met milieutekst', 'Deze e-mail is alleen bedoeld voor de ontvanger. Heeft u hem per ongeluk gekregen? Laat het ons weten en verwijder het bericht.\nDenk aan het milieu voordat u deze e-mail print.'],
};
export const discTekst = (k, f) => (DISC[k] ? DISC[k][1].replaceAll('{b}', f.bedrijf || 'De afzender') : '');
/** w = '' (zonder), 'eigen' (de tekst die de klant al had) of een van de voorbeelden. */
export function DisclaimerKeuze({ w, zet, eigen }) {
  return (
    <div className="ht-disc"><span>Disclaimer:</span><div className="btns" role="radiogroup" aria-label="Disclaimer"><Kies on={!w} onClick={() => zet('')}>Zonder</Kies><Kies on={!!w} onClick={() => zet(w || (eigen ? 'eigen' : 'kort'))}>Met disclaimer</Kies></div>
      {w && <select value={w} aria-label="Tekst van de disclaimer" onChange={(e) => zet(e.target.value)}>{eigen && <option value="eigen">De tekst van de klant zelf</option>}{Object.entries(DISC).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>}</div>);
}

// ---------------------------------------------------------------- voorbeeldpersoon
const VOORBEELD = { title: ['Medewerker binnendienst', 'functie'], mobile: ['06 12345678', '06-nummer'], phone: ['020 1234567', 'vaste nummer'], mail: ['naam@voorbeeld.nl', 'e-mailadres'], days: ['Aanwezig op maandag, dinsdag en donderdag', 'werkdagen'] };
/** Een voorbeeld laat altijd een volledige handtekening zien. Wat bij deze medewerker ontbreekt, is ingevuld met een voorbeeld; `nep` noemt wat. */
export function volledig(u, f, telefoon) {
  const uit = { ...u, nep: [] }; const int = f.tel !== 'nat';
  Object.entries(VOORBEELD).forEach(([k, [w, naam]]) => { if (!uit[k] && (k !== 'days' || [...f.nieuw, ...(f.kolom2 || [])].includes('werkdagen'))) { uit[k] = k === 'phone' && telefoon ? telefoon : /^0/.test(w) && int ? `+31 ${w.slice(1)}` : w; if (k !== 'phone' || !telefoon) uit.nep.push(naam); } });
  return uit;
}

const KLEURLOOS = (h) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); return Math.max(...c) - Math.min(...c) < 28; };
const LINKBLAUW = ['#0563c1', '#0000ff', '#0000ee', '#0078d7', '#0078d4', '#467886', '#1155cc'];   // standaardkleur van links in Word en Outlook: geen huiskleur
/** Huiskleuren: eerst wat er in het logo zit, dan de website, dan wat er al in het ontwerp staat. */
export function huiskleuren(logo, site, f) {
  const uit = [];
  [...(logo?.kleuren || []), ...(site?.kleuren || []), ...(f ? [f.naamKleur, f.linkKleur, f.lijnKleur].filter((k) => k && !KLEURLOOS(k) && !LINKBLAUW.includes(k)) : [])].map(leesbaar).forEach((k) => { if (uit.every((u) => verschil(u, k) > 60)) uit.push(k); });
  return uit.length ? uit : ['#003f6b', '#1b7ea9'];
}

const webtekst = (f) => f.websiteTekst || f.websiteUrl.replace(/^https?:\/\/|\/$/g, '');
/** Tekst en link op de banner: de actielink als die er is, anders de bedrijfsnaam met de website. */
export function bannerInhoud(f, vorm) {
  if (f.banner && f.banner.vorm !== 'eigen' && f.banner.tekst) return { tekst: f.banner.tekst, sub: f.banner.sub, url: f.banner.url };   // zelf ingevuld: blijft staan
  const bedrijf = f.bedrijf || f.adres.split(',')[0] || webtekst(f);
  const wa = /wa\.me\//.test(f.ctaUrl);   // WhatsApp is een contactknop, geen slagzin
  if (wa) return vorm === 'knop' ? { tekst: bedrijf, sub: 'App ons', url: f.ctaUrl } : { tekst: bedrijf, sub: webtekst(f) === bedrijf ? '' : webtekst(f), url: f.websiteUrl };
  const zin = /^(.{6,45}?[?!.])\s+(\S.{4,})$/.exec(f.ctaTekst);   // 'Werken bij ons? Bekijk de vacatures': kop en regel eronder
  if (f.ctaUrl && zin) return { tekst: zin[1].replace(/\.$/, ''), sub: zin[2], url: f.ctaUrl };
  if (vorm === 'knop' && f.ctaTekst.length > 28) return { tekst: f.ctaTekst, sub: 'Lees meer', url: f.ctaUrl };
  if (vorm === 'knop') return f.ctaUrl ? { tekst: bedrijf, sub: f.ctaTekst, url: f.ctaUrl } : { tekst: bedrijf, sub: 'Bekijk onze website', url: f.websiteUrl };
  return f.ctaUrl ? { tekst: f.ctaTekst, sub: webtekst(f), url: f.ctaUrl } : { tekst: bedrijf, sub: webtekst(f) === bedrijf ? '' : webtekst(f), url: f.websiteUrl };
}

const gevuld = (f, v) => ({ adres: f.adres, website: f.websiteUrl, cta: f.ctaUrl, social: f.socials.some((x) => x.url) }[v]);
/** Ontwerp nr van een thema toepassen. Teksten die er al staan blijven staan. bestaand = er is al een handtekening: elk veld daarvan blijft, en wat ontbreekt maar wel bekend is komt erbij
 *  (bestaand = de medewerker in het voorbeeld, om te zien of er een functie bekend is). */
export function volgensThema(f, thema, nr, logo, site, bestaand) {
  const t = THEMAS[thema]; const [k1, k2 = '#4b5560'] = huiskleuren(logo, site, f);   // een merk met een kleur: antraciet erbij
  const soc = (x) => (x.url ? x : { ...x, url: site?.socials.find((y) => y.p === x.p)?.url || '' });
  const g = site ? { ...f, letter: bestaand ? f.letter : site.letter, socials: f.socials.length ? f.socials.map(soc) : site.socials, adres: f.adres || [f.bedrijf, site.adres].filter(Boolean).join(', '), ...(!f.ctaUrl && site.cta && !bestaand ? { ctaTekst: site.cta.tekst, ctaUrl: site.cta.url } : {}) } : f;
  const o = { ...KAAL, antwoord: t.antwoord, ...t.ontwerpen[nr][1](k1, k2) };
  if (bestaand) {
    const oud = [...f.nieuw, ...(f.kolom2 || [])].filter((v) => v !== 'wit');
    const had = [...oud.filter((v) => v !== 'werkdagen'), ...['functie', 'email', 'website', 'cta', 'adres', 'social'].filter((v) => !oud.includes(v) && (v === 'functie' ? bestaand.title : v === 'email' ? bestaand.mail : gevuld(g, v)))];
    const in2 = o.kolom2.filter((v) => had.includes(v));
    o.nieuw = [...o.nieuw.filter((v) => v === 'wit' || v === 'naam' || had.includes(v))]; const los = had.filter((v) => !o.nieuw.includes(v) && !o.kolom2.includes(v));
    const plek = o.nieuw.indexOf('social'); o.nieuw.splice(plek < 0 ? o.nieuw.length : plek, 0, ...los);
    o.kolom2 = in2.length > 1 ? in2 : []; if (in2.length === 1) { const i = o.nieuw.findIndex((v) => ['website', 'adres', 'cta', 'social'].includes(v)); o.nieuw.splice(i < 0 ? o.nieuw.length : i, 0, in2[0]); }
    if (oud.includes('werkdagen')) { o.nieuw.splice(Math.max(o.nieuw.indexOf('naam'), o.nieuw.indexOf('functie'), o.nieuw.indexOf('afdeling')) + 1, 0, 'werkdagen'); o.stijl = { ...o.stijl, werkdagen: klein }; }   // een rustige regel onder de functie
    o.antwoord = o.antwoord.filter((v) => v === 'naam' || [...had, ...f.antwoord].includes(v));
  }
  o.nieuw = o.nieuw.filter((v, i, l) => v !== 'wit' || (i && i < l.length - 1 && l[i - 1] !== 'wit'));
  const eigen = f.banner?.vorm === 'eigen';
  if (eigen && (o.banner || bestaand)) o.banner = f.banner;   // de eigen afbeelding van de klant (of de logo's van partners) gaat voor een getekende, en valt nooit weg
  else if (o.banner) { const [vorm, hoogte] = o.banner; const i = bannerInhoud(g, vorm); o.banner = { vorm, hoogte: Math.max(hoogte, Math.ceil(o.breedte / 10)), k1, k2, ...i }; }
  if (bestaand && o.banner && !eigen && g.ctaUrl && o.banner.url === g.ctaUrl && !/wa\.me\//.test(g.ctaUrl)) {   // de actie staat al groot op de banner: niet nog een keer erboven
    const zonder = (l) => l.filter((v) => v !== 'cta').filter((v, i, r) => v !== 'wit' || (i && i < r.length - 1 && r[i - 1] !== 'wit')); o.nieuw = zonder(o.nieuw); o.kolom2 = zonder(o.kolom2);
  }
  if (o.foto === 'plaats' ? false : logo) o.logoHoogte = Math.max(30, Math.min(o.logoHoogte, Math.round(((o.breedte === 600 ? 170 : 150) * logo.h) / logo.w)));   // een breed logo mag de tekst niet wegdrukken
  if (o.nieuw.includes('adres') && !o.stijl.adres) o.stijl = { ...o.stijl, adres: { kleur: GRIJS } };
  if (!o.socialKleur) o.socialKleur = k1;   // icoontjes in de huiskleur
  return { ...g, ...o, adres: heelhouden(g.adres), kleur: '#333333' };
}

/** Banner bij dit ontwerp: de opgeslagen afbeelding zolang er niets aan veranderd is, anders opnieuw getekend. */
export function bannerVan(f, eigen, opgeslagen) {
  if (!f.banner) return null;
  if (f.banner.vorm === 'eigen') return eigen;
  if (opgeslagen?.beeld && opgeslagen.sleutel === bannerSleutel(f)) return opgeslagen.beeld;
  return tekenBanner(f.banner, f.breedte, f.letter);
}
export const bannerSleutel = (f) => (f?.banner ? JSON.stringify([f.banner.vorm, f.banner.tekst, f.banner.sub, f.banner.k1, f.banner.k2, f.banner.hoogte, f.breedte, f.letter]) : '');

// ---------------------------------------------------------------- voorbeeld
const SOC = { LinkedIn: ['in', '#0a66c2'], Facebook: ['f', '#1877f2'], Instagram: ['ig', '#d62976'], YouTube: ['▶', '#ff0000'], 'Twitter (X)': ['X', '#111111'], TikTok: ['t', '#111111'] };
function regels(f, soort, u, velden) {
  const t = { naam: u.name, functie: u.title, afdeling: u.dept, werkdagen: u.days, email: u.mail, vast: u.phone && `${f.vastLabel} ${u.phone}`.trim(), mobiel: u.mobile && `${f.mobielLabel} ${u.mobile}`.trim(),
    linkedin: 'LinkedIn', adres: f.adres, website: f.websiteUrl && (f.websiteTekst || f.websiteUrl), cta: f.ctaUrl && f.ctaTekst, social: f.socials.length ? 'social' : '' };
  const uit = [];
  (velden || f[soort]).forEach((v) => { if (v === 'wit') { if (uit.length && uit[uit.length - 1][0] !== 'wit') uit.push(['wit']); } else if (t[v]) uit.push([v, t[v]]); });
  while (uit.length && uit[uit.length - 1][0] === 'wit') uit.pop();
  return uit;
}

const metLinks = (t, stijl) => t.split(/(\[[^\]\n]+\]\(https?:[^\s)]+\))/).map((x, i) => { const m = /^\[(.+)\]\((.+)\)$/.exec(x); return m ? <span key={i} style={{ ...stijl, textDecoration: 'underline' }} title={m[2]}>{m[1]}</span> : x; });   // [tekst](adres)

export function Voorbeeld({ f, logo, banner, u, soort, donker, kaal }) {
  const kl = (h) => (donker ? opDonker(h) : h);
  const vak = useRef(null); const [schaal, setSchaal] = useState(1);   // past hij niet op ware grootte, dan in zijn geheel kleiner: zo breken regels net als in de e-mail
  useLayoutEffect(() => {
    const e = vak.current; if (!e) return undefined;
    const meet = () => { const s = getComputedStyle(e); setSchaal(Math.min(1, Math.max(0.3, (e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight)) / f.breedte))); };
    meet(); const o = new ResizeObserver(meet); o.observe(e); return () => o.disconnect();
  }, [f.breedte]);
  const metBeeld = soort === 'nieuw' || f.logoAntwoord;
  const initialen = u.name.split(/\s+/).map((x) => x[0]).filter((x) => /[A-Z]/.test(x || '')).join('').slice(0, 2);
  const foto = metBeeld && f.foto ? <span key="f" className="ht-foto" title="Foto uit Microsoft 365" style={{ width: f.fotoHoogte, height: f.fotoHoogte, fontSize: f.fotoHoogte * 0.34 }}>{initialen}</span> : null;
  const merk = metBeeld && logo && f.foto !== 'plaats' ? <img key="l" src={logo.url} alt="" style={{ height: Math.min(f.logoHoogte, logo.h || 999), maxWidth: f.breedte * 0.45, objectFit: 'contain', flex: 'none' }} /> : null;
  const opLogo = f.foto === 'plaats' ? foto : merk; const tegen = f.foto === 'tegenover' ? foto : null;   // de foto staat op de plek van het logo of ertegenover
  const [links, rechts] = f.logoPlek === 'links' ? [opLogo, tegen] : [tegen, opLogo];
  const link = { color: kl(f.linkKleur), textDecoration: f.linkStreep ? 'underline' : 'none' };
  const lijst = (rij) => rij.map(([v, t], i) => {
    const e = f.stijl?.[v] || {};
    const eigen = { ...(e.kleur ? { color: kl(e.kleur) } : {}), ...(e.pt ? { fontSize: `${e.pt}pt` } : {}), ...(e.vet ? { fontWeight: 700 } : {}), ...(e.letter ? { fontFamily: `"${e.letter}", serif` } : {}) };
    if (v === 'wit') return <div key={i} style={{ height: `${f.grootte * 0.9}pt` }} />;
    if (v === 'naam') return <div key={i} style={{ color: kl(f.naamKleur), fontSize: `${f.naamGrootte}pt`, fontWeight: f.naamVet ? 700 : 400, ...eigen }}>{t}</div>;
    if (v === 'social') return <div key={i} className="ht-soc">{f.socials.map((s) => (f.socialVorm === 'icoon'
      ? <i key={s.p} className={s.url ? '' : 'leeg'} title={s.url ? s.p : `${s.p}: de link ontbreekt nog`} style={{ background: f.socialKleur || SOC[s.p]?.[1] || f.linkKleur }}>{SOC[s.p]?.[0] || s.p[0]}</i> : <span key={s.p} style={link}>{s.p}</span>))}</div>;
    return <div key={i} style={{ ...(['email', 'website', 'cta', 'linkedin'].includes(v) ? link : {}), ...eigen }}>{t}</div>;
  });
  const een = regels(f, soort, u); const twee = soort === 'nieuw' && f.kolom2?.length ? regels(f, soort, u, f.kolom2) : [];
  const metBanner = banner && f.banner && (soort === 'nieuw' || f.bannerAntwoord);
  return (
    <div ref={vak} className={`ht-mail${donker ? ' donker' : ''}${kaal ? ' kaal' : ''}`}>
      {!kaal && <div className="ht-nep"><i /><i />{soort === 'nieuw' && <i />}</div>}
      <div style={{ width: f.breedte, zoom: schaal, fontFamily: `"${f.letter}", Arial, sans-serif`, fontSize: `${f.grootte}pt`, lineHeight: 1.35, color: kl(f.kleur) }}>
        <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
          {links}
          <div style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere', ...(links && f.lijn && f.logoPlek === 'links' ? { borderLeft: `${f.lijnDikte || 1}px solid ${f.lijnKleur}`, paddingLeft: 14 } : {}), ...(twee.length ? { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 18 } : {}) }}>
            {twee.length ? <><div>{lijst(een)}</div><div>{lijst(twee)}</div></> : lijst(een)}</div>
          {rechts}</div>
        {metBanner && <img src={banner.url} alt="" title={f.banner.url || undefined} style={{ display: 'block', marginTop: 12, maxWidth: '100%', maxHeight: f.banner.hoogte }} />}
        {f.voettekst && (soort === 'nieuw' || f.voetAntwoord) && <div style={{ marginTop: 10, whiteSpace: 'pre-wrap', fontSize: kaal && f.voettekst.length > 160 ? '9pt' : undefined }}>{metLinks(f.voettekst, link)}</div>}
        {f.disclaimer && <div style={{ marginTop: 12, whiteSpace: 'pre-wrap', fontSize: '8pt', lineHeight: 1.4, color: donker ? '#a9b4bc' : '#6b7780' }}>{f.disclaimer}</div>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- mooier maken
const PAST = (f) => { const v = [...f.nieuw, ...(f.kolom2 || [])]; return f.foto ? 'persoonlijk' : v.includes('social') || f.ctaUrl ? 'modern' : 'zakelijk'; };   // nooit vanzelf compact: dan lijkt het alsof er iets weg is
const VELD = { functie: 'functie', email: 'e-mailadres', website: 'website', adres: 'adres', social: 'social media' };

/** Wat is er beter aan n dan aan f? In gewone taal, alleen wat echt anders is. */
export function verbeterpunten(f, n, u) {
  const uit = []; const velden = [...f.nieuw, ...(f.kolom2 || [])]; const nu = [...n.nieuw, ...n.kolom2];
  const erbij = Object.keys(VELD).filter((v) => nu.includes(v) && !velden.includes(v) && (v !== 'functie' || u?.title));
  if (erbij.length) uit.push(`Completer: ook ${erbij.map((v) => VELD[v]).join(', ').replace(/, ([^,]*)$/, ' en $1')}`);
  if (n.naamGrootte > f.naamGrootte || n.naamKleur !== f.naamKleur) uit.push('De naam valt meteen op, in de huiskleur');
  if (n.stijl.functie && !f.stijl?.functie && velden.includes('functie') && u?.title) uit.push('De functie heeft een eigen kleur');
  if (n.kolom2.length && !f.kolom2?.length) uit.push('De contactgegevens staan in een eigen kolom');
  if (n.banner && !f.banner) uit.push(n.banner.url ? 'Eronder staat een banner die je kunt aanklikken' : 'Eronder staat een banner in de huiskleuren');
  if (n.foto && !f.foto) uit.push('De foto uit Microsoft 365 maakt hem persoonlijk');
  if ([f.naamKleur, f.linkKleur, f.kleur].some((k) => opWit(k) < 4.5)) uit.push('Te lichte kleuren zijn nu goed leesbaar');
  if (n.disclaimer && !f.disclaimer) uit.push('Met een nette disclaimer eronder');
  if (n.antwoord.length < f.antwoord.length) uit.push('Onder antwoorden komt een korte versie');
  return uit;
}

/** Automatisch voorstel voor een mooiere handtekening, naast de huidige. Nooit verplicht: overnemen of de huidige houden. oud = de geplakte handtekening zelf (Oud + Meegenomen). */
export function MooierMaken({ f, logo, banner, u, neem, houd, nieuw, site, oud, meegenomen }) {
  const [thema, setThema] = useState(() => PAST(f));
  const [nr, setNr] = useState(0);
  const [disc, setDisc] = useState(f.disclaimer ? 'eigen' : '');
  const klaar = site && !site.bezig && !site.fout ? site : null;
  const maak = (i) => ({ ...volgensThema(f, thema, i, logo, klaar, u), disclaimer: disc === 'eigen' ? f.disclaimer : discTekst(disc, f) });
  const alle = useMemo(() => THEMAS[thema].ontwerpen.map((_, i) => maak(i)), [f, thema, logo, klaar, disc, u]); // eslint-disable-line react-hooks/exhaustive-deps
  const n = alle[nr]; const ban = (x) => (x.banner?.vorm === 'eigen' ? banner : bannerVan(x, null, null));
  const punten = verbeterpunten(f, n, u);
  return (
    <Card title={nieuw ? 'Voorstel: zo wordt hij mooier' : 'Ander ontwerp kiezen'} icon={Sparkles}>
      <p style={{ marginTop: 0 }}>Alle gegevens uit de huidige handtekening zitten erin, in de huiskleuren van de klant. Kies wat je mooi vindt, of houd de huidige. Daarna kun je alles nog aanpassen.</p>
      <div className="btns" role="radiogroup" aria-label="Thema">{Object.entries(THEMAS).map(([k, x]) => <Kies key={k} on={thema === k} onClick={() => { setThema(k); setNr(0); }}>{x.l}</Kies>)}</div>
      <DisclaimerKeuze w={disc} zet={setDisc} eigen={f.disclaimer} />
      <div className="ht-naast">
        <section><h4>Huidige handtekening</h4>{oud || <Voorbeeld f={f} logo={logo} banner={banner} u={u} soort="nieuw" kaal />}
          <Btn s icon={X} onClick={houd}>{nieuw ? 'Nee, de huidige houden' : 'De huidige houden'}</Btn></section>
        <section className="nieuw"><h4>Voorstel: {THEMAS[thema].ontwerpen[nr][0]}</h4><Voorbeeld f={n} logo={logo} banner={ban(n)} u={u} soort="nieuw" kaal />
          <Btn s v="p" icon={Vink} onClick={() => neem(n)}>Voorstel overnemen</Btn></section>
      </div>
      {punten.length > 0 && <ul className="ht-punten">{punten.map((x) => <li key={x}><Vink size={14} />{x}</li>)}</ul>}
      {!logo && !n.foto && <p className="hint">Er is nog geen logo. Voeg het toe bij Logo; dan kiest de app ook de kleuren daaruit.</p>}
      <p style={{ margin: '16px 0 0' }}><b>Meer ontwerpen in deze stijl</b></p>
      <div className="ht-voorstel">{alle.map((x, i) => (i === nr ? null : <div key={THEMAS[thema].ontwerpen[i][0]}><div className="ht-klein"><Voorbeeld f={x} logo={logo} banner={ban(x)} u={u} soort="nieuw" kaal /></div>
        <div className="ht-voet"><b>{THEMAS[thema].ontwerpen[i][0]}</b><Btn s onClick={() => { setNr(i); document.querySelector('.ht-naast')?.scrollIntoView({ block: 'center' }); }}>Vergelijken</Btn></div></div>))}</div>
      {meegenomen}
    </Card>);
}
