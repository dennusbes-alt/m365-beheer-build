// E-mailbeveiliging > INKY > Handtekeningen (v2.170): per klant een handtekening ontwerpen met voorbeeld, de gegevens van de medewerkers in
// Microsoft 365 aanvullen en alles klaarzetten in de volgorde van de INKY-schermen (INKY heeft hiervoor geen koppeling). Zie h_handtekening.py.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowUp, Check as Vink, ClipboardList, Copy, Download, ExternalLink, FileText, FileUp, Globe, ImageUp, Mail, Palette, Pencil, Phone, Plus, RefreshCw, Save, Sparkles, Trash2, Users, Wand2, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast, vraagTekst } from './overlays.jsx';
import { Btn, Card, Check, Chip, Field, Kies, Leeg, Loading, SearchBox, SubNav, norm } from './ui.jsx';
import { InkyZetten } from './HandtekeningInky.jsx';
import { AlInInky, Meegenomen, Oud, Overnemen } from './HandtekeningPlak.jsx';
import { echteLink, maakOntwerp, plat, platformKleur } from './handtekeningLezen.js';
import { laadBeeld, rand, teken } from './views/Huisstijl.jsx';
import { BANNERS, eigenBanner, hex, leesbaar, logoRij, opWit, tekenBanner } from './HandtekeningBanner.jsx';
import { DisclaimerKeuze, MooierMaken, NEP, THEMAS, Voorbeeld, bannerInhoud, bannerSleutel, bannerVan, discTekst, huiskleuren, volgensThema, volledig } from './HandtekeningThema.jsx';

const STAND = { '': ['nog niet begonnen', 'mu'], ontwerp: ['ontwerp', 'b'], voorgelegd: ['ligt bij de klant', 'o'], akkoord: ['klant is akkoord', 'g'], ingesteld: ['staat in INKY', 'g'] };
const KENMERK = { functie: 'title', afdeling: 'dept', vast: 'phone', mobiel: 'mobile', werkdagen: 'days' };   // veld in de handtekening -> veld van de medewerker
const KOL = [['title', 'Functie'], ['dept', 'Afdeling'], ['phone', 'Vast nummer'], ['mobile', '06-nummer'], ['days', 'Werkdagen']];
const CONCEPT = new Map();   // nog niet opgeslagen ontwerp per klant: blijft staan als je even ergens anders kijkt
const dtm = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : '');

// ---------------------------------------------------------------- kleuren
function kleurenUit(cv) {   // de meest voorkomende echte kleuren in het logo (geen wit, zwart of grijs)
  const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
  const tel = new Map();
  for (let i = 0; i < d.length; i += 16) {
    const [r, g, b, a] = [d[i], d[i + 1], d[i + 2], d[i + 3]];
    if (a < 200 || Math.max(r, g, b) - Math.min(r, g, b) < 28) continue;
    const k = [r, g, b].map((x) => x >> 5).join();
    const t = tel.get(k) || [0, 0, 0, 0];
    tel.set(k, [t[0] + 1, t[1] + r, t[2] + g, t[3] + b]);
  }
  const uit = []; const rij = [...tel.values()].sort((a, b2) => b2[0] - a[0]);
  for (const [n, r, g, b] of rij) {
    if (n < rij[0][0] * 0.06) break;   // randjes tussen twee kleuren zijn geen kleur van het logo
    const c = [r / n, g / n, b / n];
    if (uit.every((u) => Math.abs(u[0] - c[0]) + Math.abs(u[1] - c[1]) + Math.abs(u[2] - c[2]) > 90)) uit.push(c);
    if (uit.length === 4) break;
  }
  return uit.map(hex);
}

/** Kleuren van een logo dat al opgeslagen is. */
async function logoKleuren(url) {
  const { img, w, h } = await laadBeeld(naarBlob(url));
  return kleurenUit(teken({ img, k: rand(img, w, h) }, Math.min(w, 400), Math.min(h, Math.round((400 * h) / w)), 'contain'));
}

const naarBlob = (url) => new Blob([Uint8Array.from(atob(url.split(',')[1]), (c) => c.charCodeAt(0))], { type: url.slice(5, url.indexOf(';')) });

function bekijk(cv) {   // leeg? en: is dit een wit logo op een doorzichtige achtergrond (onzichtbaar op een witte e-mail)?
  const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
  let vol = 0; let som = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 128) { vol += 1; som += (d[i] * 0.3 + d[i + 1] * 0.59 + d[i + 2] * 0.11); }
  const deel = vol / (d.length / 4);
  return { leeg: deel < 0.005, licht: deel < 0.97 && vol > 0 && som / vol > 215 };
}

/** Foto in plaats van een logo? Een logo bestaat uit een paar vlakke kleuren of heeft een egale of doorzichtige achtergrond; een foto niet. */
function lijktFoto(cv) {
  const { width: w, height: h } = cv; const d = cv.getContext('2d').getImageData(0, 0, w, h).data;
  const tel = new Map(); let dicht = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200) { dicht += 1; const k = (d[i] >> 4) * 256 + (d[i + 1] >> 4) * 16 + (d[i + 2] >> 4); tel.set(k, (tel.get(k) || 0) + 1); }
  if (dicht < 0.95 * (d.length / 4)) return false;
  const soort = (i) => (d[i] >> 4) * 256 + (d[i + 1] >> 4) * 16 + (d[i + 2] >> 4); const om = new Map(); let n = 0;   // rondom een egale achtergrond met veel leeg vlak: een logo, ook als er een kleurverloop in zit
  const langs = (x, y) => { const k = soort((y * w + x) * 4); om.set(k, (om.get(k) || 0) + 1); n += 1; }; for (let x = 0; x < w; x += 1) { langs(x, 0); langs(x, h - 1); } for (let y = 0; y < h; y += 1) { langs(0, y); langs(w - 1, y); }
  const [vlakKleur, aantal] = [...om].sort((a, b) => b[1] - a[1])[0]; if (aantal >= 0.85 * n && (tel.get(vlakKleur) || 0) >= 0.35 * dicht) return false;
  const top = [...tel.values()].sort((a, b) => b - a).slice(0, 6).reduce((a, b) => a + b, 0);
  return tel.size > 60 && top < 0.6 * dicht;
}

/** SVG zonder (goede) maat wordt door de browser verkeerd bijgesneden: eerst op een vast, groot formaat tekenen. */
async function svgBeeld(bron) {
  const doc = new DOMParser().parseFromString(await bron.text(), 'image/svg+xml'); const s = doc.documentElement;
  if (s.nodeName !== 'svg') throw new Error('Deze afbeelding kan niet gelezen worden.');
  const vb = (s.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
  const maat = (k) => (/^[\d.]+(px)?$/.test(s.getAttribute(k) || '') ? parseFloat(s.getAttribute(k)) : 0);
  const [b, h] = vb.length === 4 && vb[2] > 0 && vb[3] > 0 ? [vb[2], vb[3]] : [maat('width') || 300, maat('height') || 150];
  if (vb.length !== 4) s.setAttribute('viewBox', `0 0 ${b} ${h}`);
  const f = Math.min(1600 / b, 800 / h); const W = Math.round(b * f); const H = Math.round(h * f);
  s.setAttribute('width', W); s.setAttribute('height', H); s.removeAttribute('style');
  const { img } = await laadBeeld(new Blob([new XMLSerializer().serializeToString(doc)], { type: 'image/svg+xml' }));
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H; cv.getContext('2d').drawImage(img, 0, 0, W, H);
  return { img: cv, w: W, h: H };
}

/** Rand eraf, twee keer zo scherp als nodig, onder 200 kB (advies van INKY). vlak = kleur achter het logo. */
async function logoMaken(bron, { vlak, stil } = {}) {
  const { img, w, h } = await (bron.type === 'image/svg+xml' ? svgBeeld(bron) : laadBeeld(bron));
  const k = rand(img, w, h);
  if (!stil && k.w / k.h > 5) toast('Dit logo is erg breed. INKY raadt hooguit 5 keer zo breed als hoog aan; kies liever een compactere versie.', 'w');
  let s = Math.min(1, 200 / k.h, 800 / k.w);
  for (let i = 0; i < 8; i += 1, s *= 0.85) {
    let cv = teken({ img, k }, k.w * s, k.h * s, 'contain');
    const { leeg, licht: wit } = bekijk(cv);
    if (leeg) throw new Error('Deze afbeelding is leeg.');
    const kleuren = kleurenUit(cv); const foto = lijktFoto(cv);
    if (vlak) {
      const m = Math.round(cv.height * (vlak === '#ffffff' ? 0.08 : 0.22)); const c2 = document.createElement('canvas'); c2.width = cv.width + 2 * m; c2.height = cv.height + 2 * m;
      const x = c2.getContext('2d'); x.fillStyle = vlak; x.fillRect(0, 0, c2.width, c2.height); x.drawImage(cv, m, m); cv = c2;
    }
    const url = cv.toDataURL('image/png');
    if (url.length * 0.75 < 195 * 1024) return { url, w: cv.width, h: cv.height, kleuren, licht: wit && !vlak, foto };
  }
  throw new Error('Dit logo blijft te groot. Kies een eenvoudiger bestand.');
}

/** Logo's van de website bruikbaar maken: te kleine pictogrammen eruit, een wit logo op een vlak in de huiskleur. */
async function logosVan(site) {
  const uit = [];
  for (const l of site.logos) {
    try {
      const b = naarBlob(l.url);
      let x = await logoMaken(b, { stil: true });
      if (x.licht) x = site.kleuren[0] ? { ...await logoMaken(b, { stil: true, vlak: leesbaar(site.kleuren[0]) }), kleuren: [], opVlak: true } : null;
      if (x && x.h >= 40 && x.w / x.h < 9 && !uit.some((y) => y.url === x.url)) uit.push({ ...x, nieuw: true });
    } catch { /* deze afbeelding is niet bruikbaar: volgende */ }
  }
  return [...uit.filter((x) => !x.foto), ...uit.filter((x) => x.foto)];   // een foto nooit vanzelf als logo kiezen
}

// ---------------------------------------------------------------- hoofdscherm
export default function Handtekening({ klant, setKlant }) {
  return klant ? <Klant key={klant} id={klant} terug={() => setKlant('')} /> : <Lijst kies={setKlant} />;
}

function Lijst({ kies }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  useEffect(() => { api('ik.ht.lijst', {}, { quiet: true }).then(setD).catch((e) => setD({ fout: e.message, teams: [] })); }, []);
  if (!d) return <Loading />;
  if (d.fout) return <Msg kind="err">{d.fout}</Msg>;
  const rijen = d.teams.filter((t) => norm(t.name).includes(norm(q)));
  return (
    <Card title="E-mailhandtekeningen per klant" icon={FileText} right={<div style={{ maxWidth: 260 }}><SearchBox value={q} onChange={setQ} placeholder="Klant zoeken..." /></div>}>
      <p className="hint" style={{ marginTop: 0 }}>Kies een klant. Je maakt een ontwerp, vult ontbrekende telefoonnummers en functies aan en laat de app alles daarna in INKY zetten.</p>
      <table className="adm"><thead><tr><th>Klant</th><th>Stand</th><th>In INKY gezet</th><th>Laatst aangepast</th></tr></thead><tbody>
        {rijen.map((t) => <tr key={t.id} className="tegelklik" tabIndex={0} onClick={() => kies(t.id)} onKeyDown={(e) => e.key === 'Enter' && kies(t.id)}>
          <td><b>{t.name}</b></td>
          <td><Chip k={STAND[t.stand][1]}>{STAND[t.stand][0]}</Chip>{t.gewijzigd && <Chip k="o">gewijzigd na akkoord</Chip>}</td>
          <td>{t.totaal ? `${t.klaar} van ${t.totaal}` : '-'}</td><td>{t.at ? `${dtm(t.at)}${t.by ? ` door ${t.by}` : ''}` : '-'}</td></tr>)}
      </tbody></table>
      {!rijen.length && <Leeg klein titel="Geen klanten gevonden" />}
    </Card>);
}

function Klant({ id, terug }) {
  useEffect(() => { document.querySelectorAll('.shell-inhoud').forEach((e) => { e.scrollTop = 0; }); }, []);   // de balk 'Alleen ontwerpen' staat bovenaan
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [f, setF0] = useState(null);
  const [logo, setLogo0] = useState(null);   // {url, w, h, nieuw?, kleuren?}
  const [vuil, setVuil] = useState(false);
  const [tab, setTab] = useState('ontwerp');
  const [pers, setPers] = useState(null);   // {users} | {fout}
  const [overgenomen, setOvergenomen] = useState(false);   // ontwerp komt uit de handtekening die al in INKY staat
  const [wizard, setWizard] = useState(null);   // null = vanzelf open zolang er nog geen ontwerp is
  const [site, setSite] = useState(null);   // null | {bezig} | {fout} | {..., beelden}
  const [eigen, setEigen0] = useState(null);   // zelf gekozen afbeelding als banner
  const [mooier, setMooier] = useState('');   // '' | 'nieuw' (vanzelf na het overnemen) | 'kiezen'
  const [vorig, setVorig] = useState(null);   // ontwerp van voor het voorstel, om terug te kunnen
  const [oud, setOud] = useState(null);   // de geplakte handtekening: {html, beelden, gelezen, nummers, persoon}; alleen in het geheugen
  const stand = useRef({});
  stand.current = { f, logo, eigen, overgenomen, oud, versie: d?.versie };
  const opgeslagen = useMemo(() => ({ sleutel: bannerSleutel(d?.design), beeld: d?.banner }), [d]);
  const banner = f ? bannerVan(f, eigen, opgeslagen) : null;
  const setEigen = (b) => { setEigen0(b); setVuil(true); };
  const setF = (x) => { setF0((o) => ({ ...o, ...x })); setVuil(true); };
  const setLogo = (l) => { setLogo0(l); setVuil(true); };
  const neem = (x, concept) => { setD(x); setF0({ ...x.standaard, ...(x.design || {}), ...(concept?.f || {}) }); setLogo0(concept ? concept.logo : x.logo); setEigen0(concept ? concept.eigen : x.design?.banner?.vorm === 'eigen' ? x.banner : null); setVuil(!!concept); setOvergenomen(!!concept?.overgenomen); if (concept) setOud(concept.oud || null); };
  const laadPers = (tel) => { setPers(null); return api('ik.ht.gebruikers', { teamId: id, tel }, { quiet: true }).then(setPers).catch((e) => setPers({ fout: e.message, users: [] })); };
  const lees = useRef(0);
  const leesSite = async (url, fresh) => {
    const nr = lees.current = lees.current + 1; const actueel = () => lees.current === nr;   // een nieuwe poging of weggaan stopt de vorige
    setSite({ bezig: true });
    try {
      for (let poging = 0; ; poging += 1) {
        const r = await api('ik.ht.website', { teamId: id, url: url || '', fresh: fresh && !poging, genoeg: poging >= 3 }, { quiet: true });
        if (!actueel()) return;
        if (!r.wacht) { const beelden = await logosVan(r); if (actueel()) setSite({ ...r, beelden }); return; }
        if (poging >= 3) { setSite({ fout: 'De website blijft nieuwe bezoeken weigeren. Wat al binnen was, is bewaard: probeer het over een kwartier opnieuw.' }); return; }
        for (let s = r.wacht; s > 0; s -= 1) { setSite({ bezig: true, nog: s }); await new Promise((k) => { setTimeout(k, 1000); }); if (!actueel()) return; }
        setSite({ bezig: true });
      }
    } catch (e) { if (actueel()) setSite({ fout: e.message }); }
  };
  useEffect(() => () => { lees.current = -1; }, []);
  const laad = async (fresh) => {
    try {
      const x = await api('ik.ht.get', { teamId: id, fresh }, { quiet: true });
      const c = fresh ? null : CONCEPT.get(id);
      if (fresh) CONCEPT.delete(id);
      neem(x, c && c.versie === x.versie ? c : null);
      if (c) setWizard(false);
      if (c && c.versie !== x.versie) { CONCEPT.delete(id); toast('Een collega heeft dit ontwerp intussen aangepast. Je ziet nu die versie.', 'w'); }
      laadPers(x.design?.tel || 'int');
      if (x.bestaand && !x.design && !c) setTab('gegevens');   // staat al in INKY: hier gaat het om de gegevens van de medewerkers
      if (!x.design && !c) {   // nieuw: bedrijfsgegevens invullen (alleen wat nog leeg is) en meteen de website uitlezen voor een voorstel
        const b = x.klant ? await api('ik.ht.bedrijf', { teamId: id }, { quiet: true }).catch(() => null) : null;
        if (b) setF0((o) => ({ ...o, ...Object.fromEntries(Object.entries(b).filter(([k, v]) => v && (!o[k] || (k === 'bedrijf' && o[k] === x.standaard.bedrijf)))) }));
        if (!x.bestaand) leesSite(b?.websiteUrl);
      }
    } catch (e) { setFout(e.message); }
  };
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (f) { if (vuil) CONCEPT.set(id, stand.current); else CONCEPT.delete(id); } }, [f, logo, vuil]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // net geplakt en de website is uitgelezen: daar staat vaak het logo in goede kwaliteit en de link van social media
    if (!oud || !f || !site || site.bezig || site.fout) return;
    if (!logo && !overgenomen) { const l = site.beelden.find((x) => !x.foto); if (l) setLogo(l); }
    if (f.socials.some((x) => !x.url && site.socials.some((y) => y.p === x.p))) setF({ socials: f.socials.map((x) => (x.url ? x : { ...x, url: site.socials.find((y) => y.p === x.p)?.url || '' })) });
  }, [oud, site]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // kleuren van een opgeslagen logo: nodig voor een voorstel in de huiskleuren
    if (!logo?.url || logo.kleuren) return;
    logoKleuren(logo.url).then((kleuren) => setLogo0((l) => (l?.url === logo.url ? { ...l, kleuren } : l))).catch(() => setLogo0((l) => (l?.url === logo.url ? { ...l, kleuren: [] } : l)));
  }, [logo]);
  if (fout) return <><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn><Msg kind="err">{fout}</Msg></>;
  if (!d || !f) return <Loading text="Handtekening openen..." />;

  const opslaan = async () => {
    const zonder = f.socials.filter((s) => !s.url).map((s) => s.p);
    if (zonder.length) toast(`Van ${zonder.join(', ')} ontbreekt de link; die ${zonder.length === 1 ? 'is' : 'zijn'} niet opgeslagen. Vul de link in bij Social media.`, 'w');
    const x = await act('ik.ht.opslaan', { teamId: id, design: f, versie: d.versie, dagenVeld: pers?.dagenVeld || 0, ...(overgenomen ? { staatZo: true } : {}), ...(logo?.nieuw ? { logo: logo.url } : !logo && d.logo ? { logo: '' } : {}), ...(banner && banner.url !== d.banner?.url ? { banner: banner.url } : {}) }, { msg: 'Opslaan...' });
    if (x) { neem(x); setOvergenomen(false); if (d.bestaand) setWizard(false); }
    return x;
  };
  const zetBestaand = async (aan) => {
    const x = await act('ik.ht.stand', { teamId: id, stand: 'ingesteld', bestaand: aan });
    if (!x) return;
    lees.current += 1; neem(x); setWizard(null); if (aan) { setSite(null); setTab('gegevens'); }
  };
  /** Plaatjes uit de oude handtekening verdelen: het logo (naast de gegevens), icoontjes van social media, een banner, en losse logo's van partners. Alles krijgt een plek of komt in `overig`. */
  const beeldenKiezen = async (r) => {
    const url = {}; const haal = async (b) => { try { url[b.nr] = /^data:image\//.test(b.src) ? b.src : /^https?:/.test(b.src) ? (await api('ik.ht.website', { teamId: id, beeld: b.src }, { quiet: true })).logo?.url || '' : ''; } catch { url[b.nr] = ''; } };
    const rij = r.beelden.slice(0, 30); for (let i = 0; i < rij.length; i += 4) await Promise.all(rij.slice(i, i + 4).map(haal));
    const site1 = plat(r.ontwerp.websiteUrl || f.websiteUrl).replace(/^https?:\/\/(www\.)?|\/.*$/g, ''); let alle = [];
    for (const b of rij.filter((x) => x.platform || url[x.nr])) {
      if (b.platform) { alle.push({ b, h: b.h || b.b, br: b.b || b.h, icoon: b.platform !== 'WhatsApp' }); continue; }
      try { const l = await logoMaken(naarBlob(url[b.nr]), { stil: true }); const v = l.w / l.h; const h = b.h || (b.b ? b.b / v : l.h); alle.push({ b, l, v, h, br: b.b || h * v }); } catch { /* niet te lezen: volgende */ }
    }
    // icoontjes zonder naam of link: klein en vierkant, na 'Volg ons' of naast een icoontje van dezelfde maat
    const vierkant = (x) => x.h <= 52 && x.br <= 60 && x.h >= 12 && x.v > 0.75 && x.v < 1.34;
    for (let door = true; door;) { door = false; alle.forEach((x, i) => { if (x.icoon || x.b.platform || !vierkant(x) || !x.b.los) return; const naast = [alle[i - 1], alle[i + 1]].some((y) => y?.icoon && (!y.h || Math.abs(y.h - x.h) <= 0.3 * x.h)); if (x.b.volg || naast) { x.icoon = true; door = true; } }); }
    const gehad = r.gelezen.socials.map((x) => x.p); const iconen = alle.filter((x) => x.icoon && !x.b.platform).map((x) => { let p = platformKleur(x.l.kleuren); if (gehad.includes(p)) p = ''; if (p) gehad.push(p); return { nr: x.b.nr, p, url: '' }; });
    alle = alle.filter((x) => !x.icoon && !x.b.platform && x.h >= 14 && x.br >= 14 && !(x.h <= 34 && x.v < 1.4));   // geen telefoontje, envelopje of onzichtbaar plaatje
    alle.forEach((x) => {
      const naam = `${x.b.alt} ${x.b.src.startsWith('data:') ? '' : x.b.src.split('/').pop()}`; x.heetLogo = /logo/i.test(naam); x.opzij = x.b.plek === 'links' || x.b.plek === 'rechts'; x.groot = x.br > 320 && x.h > 110; x.portret = x.l.foto && x.v > 0.6 && x.v < 1.15;
      x.p = (x.heetLogo ? 4 : 0) + (x.opzij ? 3 : 0) - (/banner|actie|campagne|award|keurmerk|certific|partner/i.test(naam) ? 4 : 0) - (x.l.foto ? 4 : 0) - (x.groot ? 5 : 0) + (x.v >= 1.3 && x.v <= 6 ? 2 : 0) - (x.v > 7 ? 2 : 0) + Math.min(2, (x.br * x.h) / 12000) + (site1 && x.b.link.includes(site1) ? 1 : 0);
    });
    const volgorde = [...alle].sort((x, y) => y.p - x.p);
    let logo1 = volgorde.find((x) => (!x.groot || x.heetLogo) && (!x.l.foto || x.heetLogo || (x.opzij && !x.portret))) || null;
    if (!logo1 && r.bestand && !alle.length) { try { logo1 = { l: await logoMaken(r.bestand, { stil: true }), b: {} }; } catch { /* geen logo */ } }
    let rest = alle.filter((x) => x !== logo1); const foto = rest.some((x) => x.portret && x.br < 180); rest = rest.filter((x) => !(x.portret && x.br < 180));
    let banner1 = null; const web = (x) => { const w = echteLink(x.b.link).url; return /^https?:/.test(w) ? w : ''; };
    for (const x of rest.filter((y) => y.v >= 1.3 && y.br >= 180).sort((a, b) => b.br * b.h - a.br * a.h)) {
      try { const e = await eigenBanner(naarBlob(url[x.b.nr])); banner1 = { ...e, link: web(x), hoogte: Math.max(24, Math.min(250, Math.round(Math.min(450, Math.max(300, x.br)) / x.v))) }; rest = rest.filter((y) => y !== x); break; } catch { /* geen banner */ }
    }
    let partners = 0;
    if (!banner1 && rest.length) {
      try { const e = await logoRij(rest.map((x) => naarBlob(url[x.b.nr]))); const links = [...new Set(rest.map(web))]; banner1 = { ...e, link: links.length === 1 ? links[0] : '', hoogte: Math.max(24, Math.round(e.h / 2)) }; partners = rest.length; rest = []; } catch { /* geen rij te maken */ }
    }
    return { url, logo: logo1, banner: banner1, foto, iconen, partners, overig: rest.map((x) => x.b.nr) };
  };
  const plakKlaar = async (r0, inInky) => {   // uit een e-mail overgenomen: ontwerp invullen, logo zoeken, daarna nakijken en opslaan
    const { url, logo: l, banner: b, foto, iconen, partners, overig } = await beeldenKiezen({ ...r0, ontwerp: maakOntwerp(r0.gelezen, r0.gelezen.nummers, f).ontwerp });
    const gelezen = { ...r0.gelezen, socials: [...r0.gelezen.socials, ...iconen.filter((x) => x.p).map((x) => ({ p: x.p, url: x.url }))] };
    const { ontwerp, persoon } = maakOntwerp(gelezen, gelezen.nummers, f); const r = { ...r0, gelezen, ontwerp };
    setVorig(null);
    setF({ kolom2: [], stijl: {}, socialKleur: '', bannerAntwoord: false, ctaTekst: '', ctaUrl: '', socials: [], ...ontwerp, foto: foto ? 'tegenover' : '', lijn: !!r.gelezen.stijl.lijn, ...(r.gelezen.stijl.lijn ? { lijnKleur: r.gelezen.stijl.lijn } : {}),
      ...(l?.b.plek ? { logoPlek: l.b.plek === 'links' ? 'links' : 'rechts', logoHoogte: Math.round(Math.max(30, Math.min(100, l.b.h || (l.b.b ? l.b.b / l.v : 60)))) } : {}),
      banner: b ? { vorm: 'eigen', tekst: '', sub: '', k1: '#003f6b', k2: '#1b7ea9', hoogte: b.hoogte, url: b.link } : null });
    setEigen0(b); setLogo(l ? { ...l.l, nieuw: true } : null);
    setOud({ html: r.html, beelden: url, gelezen: r.gelezen, nummers: r.gelezen.nummers, persoon, iconen, partners, overig });
    setOvergenomen(!!inInky); setWizard(false); setMooier('nieuw'); setTab('ontwerp');
    const web = ontwerp.websiteUrl || f.websiteUrl; if (web && (!site || site.fout || (!site.bezig && !(site.url || '').includes(web.replace(/^https?:\/\/(www\.)?|\/.*$/g, ''))))) leesSite(web);
    toast(`Overgenomen${r.gelezen.u ? ` uit de handtekening van ${r.gelezen.u.name}` : ''}. Alles is aan te passen.${l ? '' : ' Het logo kwam niet mee; de app zoekt het op de website.'}`, l ? 'g' : 'w');
  };
  const zetNummer = (i, van) => {   // nummer van het bedrijf of van de medewerker: alleen de onderdelen met nummers opnieuw invullen
    const nummers = oud.nummers.map((x, j) => (j === i ? { ...x, van } : x)); const { ontwerp: o, persoon } = maakOntwerp(oud.gelezen, nummers, f);
    setOud({ ...oud, nummers, persoon }); setF({ nieuw: o.nieuw, kolom2: [], adres: o.adres || f.adres, voettekst: o.voettekst, ctaTekst: o.ctaTekst || '', ctaUrl: o.ctaUrl || '', ...(o.vastLabel !== undefined ? { vastLabel: o.vastLabel } : {}), ...(o.mobielLabel !== undefined ? { mobielLabel: o.mobielLabel } : {}) });
  };
  const zetIcoon = (i, p) => {   // icoontje zonder naam of link: de medewerker kiest welk platform het is
    const was = oud.iconen[i].p; const url = (site?.socials || []).find((y) => y.p === p)?.url || '';
    setOud({ ...oud, iconen: oud.iconen.map((x, j) => (j === i ? { ...x, p } : x)) });
    const zonder = f.socials.filter((x) => x.p !== was || oud.iconen.some((y, j) => j !== i && y.p === was)); const socials = !p || zonder.some((x) => x.p === p) ? zonder : [...zonder, { p, url }];
    setF({ socials, ...(socials.length && ![...f.nieuw, ...(f.kolom2 || [])].includes('social') ? { nieuw: [...f.nieuw, 'social'] } : {}) });
  };
  const neemVoorstel = async (n) => {
    if (overgenomen && !await opslaan()) return;   // eerst vastleggen wat er nu in INKY staat: daarna staat alleen open wat je echt moet wijzigen
    setVorig({ f, eigen }); setF(n); setMooier('');
    toast('Overgenomen. Je kunt alles nog aanpassen; vergeet niet op te slaan.', 'g');
  };
  const bewerk = () => { setWizard(false); setMooier(''); setTab('ontwerp'); };
  const zetStand = async (s, naam) => {
    if (vuil && !await opslaan()) return;
    const x = await act('ik.ht.stand', { teamId: id, stand: s, naam });
    if (x) neem(x);
    return x;
  };
  // e-mail aan de medewerkers: hij komt er vanzelf onder, en zo zet je je eigen handtekening uit. Er gaat niets weg zonder nakijken en versturen.
  const informeren = async () => { const m = await import('./Aankondigen.jsx'); return m.aankondigen({ product: 'w:handtekening', klant: { tid: d.klant.id, company: d.klant.name } }); };
  const aangezet = async () => { const eerste = d.stand !== 'ingesteld'; if (await zetStand('ingesteld') && eerste && d.klant && d.klant.access !== false) informeren(); };
  const akkoord = async () => { const n = await vraagTekst('Wie van de klant is akkoord met deze handtekening?', { title: 'Klant is akkoord', okText: 'Vastleggen', plek: 'Naam', min: 2 }); if (n) zetStand('akkoord', n); };
  const bedrijfsTel = (site?.telefoon && !site.bezig ? site.telefoon : '') || oud?.nummers.find((x) => x.soort === 'vast' && x.van === 'bedrijf')?.t || '';
  const pdf = async () => {
    if ((vuil || !d.design) && !await opslaan()) return;
    const vol = (u) => KOL.filter(([k]) => u[k]).length;
    const wie = [...(pers?.users || [])].sort((a, b) => vol(b) - vol(a)).slice(0, 2).map((u) => { const v = volledig(u, f, bedrijfsTel); return { ...v, nep: v.nep.length > 0 }; });
    const x = await act('ik.ht.pdf', { teamId: id, personen: wie }, { msg: 'Voorbeeld voor de klant maken...' });
    if (x) toast(`${x.name} staat in Downloads.`, 'g');
  };
  const nodig = [...new Set([...f.nieuw, ...(f.kolom2 || []), ...f.antwoord])].map((v) => KENMERK[v]).filter(Boolean);
  const mist = (pers?.users || []).filter((u) => nodig.some((k) => k !== 'days' && !u[k])).length;   // niet iedereen heeft vaste werkdagen
  const items = d.stappen.flatMap((s) => s.items);
  const open = items.filter((i) => d.klaar[i.key] !== i.merk).length;
  const begin = wizard === false || (wizard === null && d.design) ? 'zelf' : wizard || 'site';   // wizard: null = vanzelf, false = zelf, anders 'plak' of 'site'
  const kiesBegin = (k) => { setWizard(k === 'zelf' ? false : k); if (k === 'site' && !site) leesSite(f.websiteUrl); };
  const echt = pers?.users?.find((x) => x.mobile && x.title) || pers?.users?.[0] || NEP;
  const voorbeeldWie = volledig(echt, f, bedrijfsTel);
  const plakWie = oud ? { ...(pers?.users?.find((x) => x.id === oud.persoon.id) || { title: '', dept: '', mail: '', mobile: '', phone: '' }), ...Object.fromEntries(Object.entries(oud.persoon).filter(([, v]) => v)) } : null;   // zoals in de oude handtekening
  const alKlaar = d.bestaand && !d.design && !overgenomen && wizard === null;   // staat al in INKY, geen ontwerp in de app
  return (
    <>
      <div className="headrow" style={{ flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
        <Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn>
        <b style={{ fontSize: 17, color: 'var(--navy)' }}>{d.team.name}</b>
        <Chip k={STAND[d.stand][1]}>{STAND[d.stand][0]}</Chip>
        {d.akkoord && <span className="hint" style={{ margin: 0 }}>{d.akkoord.naam} op {dtm(d.akkoord.at)}</span>}
        <span style={{ flex: 1 }} />
        {vuil && <Btn s icon={X} onClick={async () => { if (await ask('Je wijzigingen weggooien en het opgeslagen ontwerp weer openen?', 'Weggooien')) laad(true); }}>Weggooien</Btn>}
        {d.design && (tab !== 'ontwerp' || begin !== 'zelf') && <Btn s icon={Pencil} onClick={bewerk}>Aanpassen</Btn>}
        {!alKlaar && <Btn s icon={FileText} onClick={pdf}>Voorbeeld voor de klant (PDF)</Btn>}
        {!alKlaar && <Btn s v="p" icon={Save} disabled={!vuil && !!d.design} onClick={opslaan}>{overgenomen ? 'Opslaan: zo staat het in INKY' : vuil || !d.design ? 'Opslaan' : 'Opgeslagen'}</Btn>}
      </div>
      {d.akkoord?.gewijzigd && <Msg kind="warn">Het ontwerp is aangepast nadat de klant akkoord gaf. Leg het zo nodig opnieuw voor.</Msg>}
      {d.logoFout && <Msg kind="warn">{d.logoFout}</Msg>}
      {(!d.klant || d.klant.access === false) && <KlantKiezen d={d} id={id} klaar={() => laad()} />}
      <SubNav value={tab} onChange={setTab} style={{ marginBottom: 12 }} items={[['ontwerp', '1. Ontwerp', Palette], ['gegevens', '2. Gegevens van medewerkers', Users, mist || null, mist ? `${mist} medewerkers missen iets` : ''],
        ['inky', '3. Aanzetten', ClipboardList, d.design && open ? open : null]]} />
      {alKlaar && tab !== 'gegevens' && <Card title="Staat al in INKY" icon={Vink}><AlInInky naam={d.team.name} users={pers?.users || []} f={f} letters={d.letters} klaar={(r) => plakKlaar(r, true)} naarGegevens={() => setTab('gegevens')}
        nieuw={() => { setWizard('site'); setTab('ontwerp'); leesSite(f.websiteUrl); }} informeren={d.klant && d.klant.access !== false ? informeren : null} terug={() => zetBestaand(false)} /></Card>}
      {tab === 'ontwerp' && !alKlaar && <div className="btns" role="radiogroup" aria-label="Hoe wil je het ontwerp maken?" style={{ marginBottom: 12 }}>
        {[['plak', 'Bestaande handtekening overnemen'], ['site', 'Voorstel van de website'], ['zelf', d.design ? 'Ontwerp aanpassen' : 'Zelf ontwerpen']].map(([k, l]) => <Kies key={k} on={begin === k} onClick={() => kiesBegin(k)}>{l}</Kies>)}</div>}
      {tab === 'ontwerp' && !alKlaar && begin === 'plak' && <Overnemen users={pers?.users || []} f={f} letters={d.letters} klaar={plakKlaar} />}
      {tab === 'ontwerp' && !alKlaar && begin === 'site' && <Voorstel f={f} setF={setF} setLogo={setLogo} site={site} lees={leesSite} klaarMee={() => setWizard(false)} u={voorbeeldWie} naarGegevens={() => setTab('gegevens')} />}
      {tab === 'ontwerp' && !alKlaar && begin === 'zelf' && vorig && !mooier && <Msg kind="info">Je gebruikt nu het nieuwe ontwerp. <button type="button" className="ht-maak" onClick={() => { setF(vorig.f); setEigen0(vorig.eigen); setVorig(null); }}>De vorige terugzetten</button></Msg>}
      {tab === 'ontwerp' && !alKlaar && begin === 'zelf' && mooier && <MooierMaken f={f} logo={logo?.url ? logo : null} banner={banner} u={plakWie || voorbeeldWie} neem={neemVoorstel} houd={() => setMooier('')} nieuw={mooier === 'nieuw'} site={site}
        oud={oud && <Oud oud={oud} />} meegenomen={oud && <Meegenomen oud={oud} f={f} persoon={plakWie} zetNummer={zetNummer} zetIcoon={zetIcoon} platforms={d.platforms} setF={setF} />} />}
      {tab === 'ontwerp' && !alKlaar && begin === 'zelf' && <Ontwerp d={d} f={f} setF={setF} logo={logo} setLogo={setLogo} banner={banner} setEigen={setEigen} pers={pers} plak={plakWie} tel={bedrijfsTel} naarGegevens={() => setTab('gegevens')} kiezen={mooier ? null : () => { setMooier('kiezen'); document.querySelectorAll('.shell-inhoud').forEach((e) => { e.scrollTop = 0; }); }} />}
      {tab === 'gegevens' && <Gegevens dagenErbij={d.design || vuil ? () => { const na = Math.max(...['naam', 'functie', 'afdeling'].map((v) => f.nieuw.indexOf(v))) + 1; setF({ nieuw: [...f.nieuw.slice(0, na), 'werkdagen', ...f.nieuw.slice(na)] }); toast('Werkdagen staan nu in het ontwerp. Vergeet niet op te slaan.', 'g'); } : null} algemeen={bedrijfsTel} id={id} f={f} nodig={nodig} pers={pers} herlaad={() => laadPers(f.tel)} setTel={(tel) => { setF({ tel }); laadPers(tel); }} naam={d.team.name} />}
      {tab === 'inky' && !alKlaar && (vuil || !d.design ? <Card title="Aanzetten in INKY" icon={ClipboardList}><p style={{ marginTop: 0 }}>Sla het ontwerp eerst op. Daarna staat hier stap voor stap wat je in INKY invult.</p>
        <div className="btns"><Btn s v="p" icon={Save} onClick={opslaan}>Ontwerp opslaan</Btn>{!d.design && !d.bestaand && <Btn s icon={Vink} onClick={() => zetBestaand(true)} title="Je hoeft dan niets te ontwerpen">Deze klant heeft al een handtekening in INKY</Btn>}</div></Card>
        : <InInky d={d} setD={setD} id={id} ingesteld={aangezet} informeren={d.klant && d.klant.access !== false ? informeren : null} voorgelegd={() => zetStand('voorgelegd')} akkoord={akkoord} />)}
    </>);
}

function KlantKiezen({ d, id, klaar }) {
  const [tid, setTid] = useState('');
  if (d.klant) return <Msg kind="warn">De app heeft nog geen toegang tot Microsoft 365 van {d.klant.name}. Ontwerpen kan wel; de gegevens van medewerkers kun je pas zien als de toegang geregeld is.</Msg>;
  return (
    <Msg kind="warn">Welke klant in Microsoft 365 hoort bij {d.team.name}?{' '}
      <select value={tid} onChange={(e) => setTid(e.target.value)} style={{ width: 'auto', maxWidth: 300 }}><option value="">Kies een klant...</option>{d.klanten.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</select>{' '}
      <Btn s v="p" disabled={!tid} onClick={async () => { if (await act('ik.ht.klant', { teamId: id, tid })) klaar(); }}>Koppelen</Btn></Msg>);
}

// ---------------------------------------------------------------- 1. ontwerp
// Voorstellen in de stijl van de website van de klant: thema kiezen, dan een van de ontwerpen
function Voorstel({ f, setF, setLogo, site, lees, klaarMee, u, naarGegevens }) {
  const [url, setUrl] = useState('');
  const [nr, setNr] = useState(0);
  const [thema, setThema] = useState('');
  const [disc, setDisc] = useState(f.disclaimer ? 'eigen' : '');
  useEffect(() => { setNr(site?.beelden?.[0]?.foto ? -1 : 0); }, [site]);
  const klaar = site && !site.bezig && !site.fout;
  const adv = klaar && site.cta ? 'persoonlijk' : klaar && site.letter === 'Century Gothic' ? 'modern' : 'zakelijk';   // voorzet: wat past bij deze website
  const th = thema || adv;
  const logo = (klaar && site.beelden[nr]) || null;
  const maak = (v) => ({ ...volgensThema(f, th, v, logo, site), disclaimer: disc === 'eigen' ? f.disclaimer : discTekst(disc, f) });
  const neem = (v) => { setF(maak(v)); if (logo) setLogo(logo); klaarMee(); toast('Overgenomen. Je kunt alles nog aanpassen; vergeet niet op te slaan.', 'g'); };
  return (
    <Card title="Voorstel in de stijl van de website" icon={Wand2}>
      <form className="ht-site" onSubmit={(e) => { e.preventDefault(); lees(url || f.websiteUrl, true); }}>
        <input type="text" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={f.websiteUrl || 'https://www.voorbeeld.nl'} aria-label="Website van de klant" />
        <Btn s icon={Globe} type="submit" disabled={site?.bezig}>{klaar || site?.fout ? 'Opnieuw uitlezen' : 'Website uitlezen'}</Btn></form>
      {site?.bezig && <Loading text={site.nog ? `Deze website laat maar weinig bezoeken achter elkaar toe. De app gaat over ${site.nog} seconden vanzelf verder. Je kunt intussen gewoon iets anders doen.` : 'Website bekijken: logo, kleuren en gegevens zoeken...'} />}
      {site?.fout && <Msg kind="warn">{site.fout} Vul een ander webadres in, of kies hierboven een andere manier.</Msg>}
      {klaar && <>
        {site.beelden.length > 0 ? <div className="ht-gevonden"><span>{site.beelden[0].foto ? 'Alleen een foto gevonden, geen logo. Toch gebruiken? Klik erop:' : site.beelden.length > 1 ? 'Welk logo?' : 'Gevonden logo:'}</span>{site.beelden.map((l, i) => <button key={i} type="button" className={`ht-logo${i === nr ? ' on' : ''}`} aria-pressed={i === nr} onClick={() => setNr(i === nr && l.foto ? -1 : i)}><img src={l.url} alt={`Logo ${i + 1} van de website`} /></button>)}</div>
          : <Msg kind="info">Op de website staat geen bruikbaar logo. Kies na het overnemen zelf een bestand bij Logo.</Msg>}
        {logo?.opVlak && <p className="hint">Dit logo is wit op de website. Daarom staat het hier op een vlak in de huiskleur, anders zie je het niet in een e-mail.</p>}
        {site.adres && f.adres && !norm(f.adres).replace(/[^a-z0-9]/g, '').includes(norm(site.adres).replace(/[^a-z0-9]/g, '').slice(0, 12)) && <Msg kind="info">Op de website staat een ander adres dan in Microsoft 365: {site.adres}. <button type="button" className="ht-maak" onClick={() => setF({ adres: `${f.bedrijf ? `${f.bedrijf}, ` : ''}${site.adres}` })}>Dit adres gebruiken</button></Msg>}
        <div className="btns" role="radiogroup" aria-label="Thema" style={{ margin: '12px 0 4px' }}>{Object.entries(THEMAS).map(([k, x]) => <Kies key={k} on={th === k} onClick={() => setThema(k)}>{x.l}</Kies>)}</div>
        <p className="hint" style={{ marginTop: 0 }}>{THEMAS[th].u}</p>
        <DisclaimerKeuze w={disc} zet={setDisc} eigen={f.disclaimer} />
        {u.nep.length > 0 && <VoorbeeldUitleg u={u} naarGegevens={naarGegevens} />}
        <div className="ht-voorstel">{THEMAS[th].ontwerpen.map(([l], v) => { const o = maak(v); return <div key={l}><div className="ht-klein"><Voorbeeld f={o} logo={logo} banner={bannerVan(o)} u={u} soort="nieuw" kaal /></div>
          <div className="ht-voet"><b>{l}</b><Btn s v="p" icon={Vink} onClick={() => neem(v)}>Deze gebruiken</Btn></div></div>; })}</div>
        <p className="hint">Het lettertype is {site.letter}: eigen lettertypen van een website werken niet in e-mail, dit lijkt er het meest op.</p>
      </>}
    </Card>);
}

const VoorbeeldUitleg = ({ u, naarGegevens }) => (
  <p className="hint">{u.id ? <>{u.nep.length > 1 ? `${u.nep.slice(0, -1).join(', ')} en ${u.nep[u.nep.length - 1]}` : u.nep[0]} {u.nep.length > 1 ? 'zijn' : 'is'} hier een voorbeeld: bij {u.name} staat dat nog niet in Microsoft 365. <button type="button" className="ht-maak" onClick={naarGegevens}>Aanvullen</button></> : u.name === NEP.name ? 'De medewerker in dit voorbeeld is verzonnen.' : `Stond niet in de handtekening en is hier een voorbeeld: ${u.nep.join(', ')}.`}</p>);

const Kleur = ({ label, value, onChange }) => {
  const [t, setT] = useState(value);
  useEffect(() => setT(value), [value]);
  return (
    <div><label className="f">{label}</label><span className="ht-kleur"><input type="color" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} />
      <input type="text" value={t} maxLength={7} aria-label={`${label}, kleurcode`} onChange={(e) => { setT(e.target.value); if (/^#[0-9a-f]{6}$/i.test(e.target.value)) onChange(e.target.value.toLowerCase()); }} onBlur={() => setT(value)} /></span></div>);
};

function Ontwerp({ d, f, setF, logo, setLogo, banner, setEigen, pers, plak, tel, naarGegevens, kiezen }) {
  const [wie, setWie] = useState('');
  const [soort, setSoort] = useState('nieuw');
  const [donker, setDonker] = useState(false);
  const inp = useRef(null);
  const naam = useMemo(() => Object.fromEntries(d.velden.map((v) => [v.key, v.naam])), [d.velden]);
  const echt = (plak && (!wie || wie === plak.id) ? { ...NEP, ...plak } : null) || pers?.users?.find((x) => x.id === wie) || pers?.users?.find((x) => x.mobile && x.title) || pers?.users?.[0] || NEP;
  const [vol, setVol] = useState(true); const u = vol ? volledig(echt, f, tel) : { ...echt, nep: [] };
  const s = (k) => (v) => setF({ [k]: v });
  const logoKies = async (bron, wit) => {
    try {
      const l = await logoMaken(bron, { vlak: wit ? '#ffffff' : '' });
      if (l.licht) toast('Dit logo is wit en valt weg op een witte e-mail. Kies liever een versie in kleur.', 'w');
      setLogo({ ...l, nieuw: true });
      if (!wit && !d.design && l.kleuren[0]) setF({ naamKleur: leesbaar(l.kleuren[0]), linkKleur: leesbaar(l.kleuren[1] || l.kleuren[0]) });
    } catch (e) { toast(e.message || 'Deze afbeelding kan niet gelezen worden.', 'e'); }
  };
  const wit = () => logoKies(naarBlob(logo.url), true);
  const leeg = { adres: !f.adres, website: !f.websiteUrl, cta: !f.ctaUrl, social: !f.socials.some((x) => x.url) };
  const lijst = (key) => {
    const l = f[key]; const zet = (n) => setF({ [key]: n });
    const ruil = (i, j) => { const n = [...l]; [n[i], n[j]] = [n[j], n[i]]; zet(n); };
    return (<>
      <ul className="ht-velden">{l.map((v, i) => <li key={v + i} className={v === 'wit' ? 'wit' : ''}><span>{naam[v]}{leeg[v] && <small> nog niet ingevuld, blijft weg</small>}</span>
        <button type="button" disabled={!i} onClick={() => ruil(i, i - 1)} aria-label={`${naam[v]} omhoog`}><ArrowUp size={14} /></button>
        <button type="button" disabled={i === l.length - 1} onClick={() => ruil(i, i + 1)} aria-label={`${naam[v]} omlaag`}><ArrowDown size={14} /></button>
        <button type="button" disabled={v === 'naam'} onClick={() => zet(l.filter((_, j) => j !== i))} aria-label={`${naam[v]} weghalen`}><X size={14} /></button></li>)}</ul>
      <div className="ht-erbij">{d.velden.filter((v) => v.key === 'wit' || (!l.includes(v.key) && !(key === 'kolom2' && v.key === 'naam'))).map((v) => <button key={v.key} type="button" onClick={() => { const ander = { nieuw: 'kolom2', kolom2: 'nieuw' }[key]; setF({ [key]: [...l, v.key], ...(ander && v.key !== 'wit' ? { [ander]: f[ander].filter((x) => x !== v.key) } : {}) }); }}><Plus size={12} />{v.naam}</button>)}</div>
    </>);
  };
  return (
    <div className="ht-2">
      <div>
        {kiezen && <Card title="Mooier maken" icon={Sparkles}><div className="ht-mooier"><p>De app maakt een voorstel met dezelfde gegevens, in de kleuren van de klant. Je beslist zelf of je het overneemt.</p><Btn s icon={Sparkles} onClick={kiezen}>Voorstellen bekijken</Btn></div></Card>}
        <Card title="Logo" icon={ImageUp}>
          <input ref={inp} type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" hidden onChange={(e) => { const b = e.target.files[0]; e.target.value = ''; if (b) logoKies(b); }} />
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            {logo?.url && <span className="ht-logo"><img src={logo.url} alt="Logo van de klant" /></span>}
            <Btn s icon={ImageUp} onClick={() => inp.current.click()}>{logo ? 'Ander logo' : 'Logo kiezen'}</Btn>
            {logo?.url && <Btn s onClick={wit} title="Voor een donker logo met doorzichtige achtergrond: anders zie je het niet in donkere modus">Wit vlak achter het logo</Btn>}
            {logo && <Btn s icon={Trash2} onClick={() => setLogo(null)}>Weghalen</Btn>}
          </div>
          {logo?.kleuren?.length > 0 && <div className="ht-uitlogo"><span>Kleuren uit het logo:</span>{logo.kleuren.map((k) => <button key={k} type="button" style={{ background: k }} title={`${k}: gebruiken voor de naam en links`} aria-label={`Kleur ${k} gebruiken`}
            onClick={() => setF({ naamKleur: leesbaar(k), linkKleur: leesbaar(k) })} />)}</div>}
          {logo && <div className="row" style={{ marginTop: 10 }}>
            <div><label className="f">Plek</label><div className="btns"><Kies on={f.logoPlek === 'links'} onClick={() => setF({ logoPlek: 'links' })}>Links</Kies><Kies on={f.logoPlek === 'rechts'} onClick={() => setF({ logoPlek: 'rechts' })}>Rechts</Kies></div></div>
            <div><label className="f">Hoogte: {f.logoHoogte} px</label><input type="range" min="30" max="100" step="5" value={f.logoHoogte} aria-label="Hoogte van het logo" onChange={(e) => setF({ logoHoogte: +e.target.value })} /></div></div>}
          {logo && <><Check checked={f.logoAntwoord} onChange={s('logoAntwoord')}>Logo ook bij antwoorden</Check>{f.logoPlek === 'links' && <Check checked={f.lijn} onChange={s('lijn')}>Lijn tussen logo en tekst</Check>}{f.logoPlek === 'links' && f.lijn && <Check checked={f.lijnDikte === 2} onChange={(v) => setF({ lijnDikte: v ? 2 : 1 })}>Dikke lijn</Check>}</>}
          <label className="f">Foto van de medewerker (rond, uit Microsoft 365)</label>
          <div className="btns">{[['', 'Geen foto'], ['tegenover', 'Tegenover het logo'], ['plaats', 'In plaats van het logo']].map(([k, l]) => <Kies key={k} on={f.foto === k} onClick={() => setF({ foto: k })}>{l}</Kies>)}</div>
          {f.foto && <><label className="f">Hoogte van de foto: {f.fotoHoogte} px</label><input type="range" min="50" max="120" step="5" value={f.fotoHoogte} aria-label="Hoogte van de foto" onChange={(e) => setF({ fotoHoogte: +e.target.value })} /><p className="hint">Wie geen foto heeft in Microsoft 365, krijgt een handtekening zonder foto.</p></>}
        </Card>
        <Banner f={f} setF={setF} logo={logo} banner={banner} setEigen={setEigen} />
        <Card title="Gegevens van het bedrijf">
          <div className="row"><Field label="Bedrijfsnaam" value={f.bedrijf} onChange={s('bedrijf')} /><Field label="Bedrijf en adres" value={f.adres} onChange={s('adres')} placeholder="Bedrijf, Straat 1, 1234 AB Plaats" /></div>
          <div className="row"><Field label="Website: tekst" value={f.websiteTekst} onChange={s('websiteTekst')} placeholder="www.voorbeeld.nl" /><Field label="Website: adres" value={f.websiteUrl} onChange={s('websiteUrl')} placeholder="https://www.voorbeeld.nl" /></div>
          <div className="row"><Field label="Actielink: tekst (mag leeg)" value={f.ctaTekst} onChange={s('ctaTekst')} placeholder="Plan een afspraak" /><Field label="Actielink: adres" value={f.ctaUrl} onChange={s('ctaUrl')} placeholder="https://" /></div>
          <label className="f">Social media</label>
          {d.platforms.map((p) => { const x = f.socials.find((y) => y.p === p); return (
            <div key={p} className="ht-social"><Check checked={!!x} onChange={(v) => setF({ socials: v ? [...f.socials, { p, url: '' }] : f.socials.filter((y) => y.p !== p), ...(v && !f.nieuw.includes('social') ? { nieuw: [...f.nieuw, 'social'] } : {}) })}>{p}</Check>
              {x && <input type="text" value={x.url} placeholder={`Adres van de ${p}-pagina`} aria-label={`Adres ${p}`} onChange={(e) => setF({ socials: f.socials.map((y) => (y.p === p ? { ...y, url: e.target.value } : y)) })} />}</div>); })}
          {f.socials.length > 0 && <div className="btns"><Kies on={f.socialVorm === 'icoon'} onClick={() => setF({ socialVorm: 'icoon' })}>Icoontjes</Kies><Kies on={f.socialVorm === 'naam'} onClick={() => setF({ socialVorm: 'naam' })}>Namen</Kies></div>}
          {f.socials.length > 0 && f.socialVorm === 'icoon' && <Check checked={!!f.socialKleur} onChange={(v) => setF({ socialKleur: v ? f.linkKleur : '' })}>Alle icoontjes in de huiskleur</Check>}
          {f.socialKleur && f.socials.length > 0 && f.socialVorm === 'icoon' && <Kleur label="Kleur van de icoontjes" value={f.socialKleur} onChange={s('socialKleur')} />}
        </Card>
        <Card title="Welke velden, in welke volgorde">
          <Check checked={f.kolom2.length > 0} onChange={(v) => { const naar = ['vast', 'mobiel', 'email', 'website'].filter((x) => f.nieuw.includes(x)); setF(v ? { kolom2: naar.length ? naar : ['email'], nieuw: f.nieuw.filter((x) => !(naar.length ? naar : ['email']).includes(x)), breedte: 600 } : { kolom2: [], nieuw: [...f.nieuw, ...f.kolom2] }); }}>Nieuwe e-mail in twee kolommen</Check>
          <div className="ht-kol"><div><b>{f.kolom2.length ? 'Nieuwe e-mail: linkerkolom' : 'Nieuwe e-mail'}</b>{lijst('nieuw')}</div>{f.kolom2.length > 0 && <div><b>Nieuwe e-mail: rechterkolom</b>{lijst('kolom2')}</div>}<div><b>Antwoorden en doorsturen</b>{lijst('antwoord')}</div></div>
          <p className="hint">Mist iemand een gegeven, bijvoorbeeld een 06-nummer, dan laat INKY die regel bij die persoon weg.</p>
        </Card>
        <Card title="Letters en kleuren">
          <div className="row">
            <div><label className="f">Lettertype</label><select value={f.letter} onChange={(e) => setF({ letter: e.target.value })}>{d.letters.map((l) => <option key={l}>{l}</option>)}</select></div>
            <div><label className="f">Grootte</label><select value={f.grootte} onChange={(e) => setF({ grootte: +e.target.value })}>{[8, 9, 10, 11, 12].map((n) => <option key={n} value={n}>{n} pt</option>)}</select></div>
            <div><label className="f">Grootte van de naam</label><select value={f.naamGrootte} onChange={(e) => setF({ naamGrootte: +e.target.value })}>{[9, 10, 11, 12, 13, 14].map((n) => <option key={n} value={n}>{n} pt</option>)}</select></div></div>
          <div className="row"><Kleur label="Naam" value={f.naamKleur} onChange={s('naamKleur')} /><Kleur label="Tekst" value={f.kleur} onChange={s('kleur')} /><Kleur label="Links" value={f.linkKleur} onChange={s('linkKleur')} />{f.lijn && f.logoPlek === 'links' && logo && <Kleur label="Lijn" value={f.lijnKleur} onChange={s('lijnKleur')} />}</div>
          {[['naam', f.naamKleur], ['tekst', f.kleur], ['links', f.linkKleur]].filter(([, k]) => opWit(k) < 4.5).map(([n, k]) => <p key={n} className="hint" style={{ color: 'var(--or)' }}>De kleur van {n === 'links' ? 'de links' : `de ${n}`} is te licht om goed te lezen. <button type="button" className="ht-maak" onClick={() => setF({ [{ naam: 'naamKleur', tekst: 'kleur', links: 'linkKleur' }[n]]: leesbaar(k) })}>Donkerder maken</button></p>)}
          <label className="f">Opmaak per regel</label>
          <div className="ht-perveld">{[...new Set([...f.nieuw, ...f.kolom2, ...f.antwoord])].filter((v) => !['naam', 'wit', 'social'].includes(v)).map((v) => { const x = f.stijl[v] || {}; const zet = (y) => { const n = { ...x, ...y }; Object.keys(n).forEach((k) => { if (!n[k]) delete n[k]; }); const st = { ...f.stijl }; if (Object.keys(n).length) st[v] = n; else delete st[v]; setF({ stijl: st }); }; const stand = ['email', 'website', 'cta', 'linkedin'].includes(v) ? f.linkKleur : f.kleur; return (
            <div key={v}><span>{naam[v]}</span><input type="color" value={x.kleur || stand} aria-label={`Kleur van ${naam[v]}`} onChange={(e) => zet({ kleur: e.target.value })} />
              <select value={x.pt || ''} aria-label={`Grootte van ${naam[v]}`} onChange={(e) => zet({ pt: +e.target.value || 0 })}><option value="">gewoon</option>{[8, 9, 10, 11, 12, 13, 14].map((n) => <option key={n} value={n}>{n} pt</option>)}</select>
              <Check checked={!!x.vet} onChange={(y) => zet({ vet: y })}>Vet</Check>{f.stijl[v] ? <button type="button" className="ht-maak" onClick={() => { const st = { ...f.stijl }; delete st[v]; setF({ stijl: st }); }}>Terug</button> : <span />}</div>); })}</div>
          <Check checked={!!f.stijl.naam?.letter} onChange={(v) => { const st = { ...f.stijl }; if (v) st.naam = { letter: 'Georgia' }; else delete st.naam; setF({ stijl: st }); }}>Naam in een sierlijke letter (Georgia)</Check>
          <Check checked={f.naamVet} onChange={s('naamVet')}>Naam vetgedrukt</Check><Check checked={f.linkStreep} onChange={s('linkStreep')}>Links onderstrepen</Check>
          <div className="row"><Field label="Letter voor het vaste nummer" value={f.vastLabel} onChange={s('vastLabel')} maxLength={6} /><Field label="Letter voor het 06-nummer" value={f.mobielLabel} onChange={s('mobielLabel')} maxLength={6} /></div>
        </Card>
        <Card title="Tekst onderaan">
          <label className="f">Extra tekst onder de handtekening (mag leeg)</label>
          <textarea rows={Math.min(8, 2 + f.voettekst.split('\n').length)} value={f.voettekst} onChange={(e) => setF({ voettekst: e.target.value })} placeholder="Bijvoorbeeld: Van 24 december tot 2 januari zijn wij gesloten." />
          <p className="hint">Een link maak je zo: [tekst](https://adres).</p>
          {f.voettekst && <Check checked={f.voetAntwoord} onChange={s('voetAntwoord')}>Ook bij antwoorden</Check>}
          <label className="f">Disclaimer onder elke e-mail (mag leeg)</label>
          <select value="" aria-label="Voorbeeldtekst kiezen" onChange={(e) => setF({ disclaimer: discTekst(e.target.value, f) })}><option value="">Voorbeeldtekst kiezen...</option>{[['kort', 'Kort'], ['uitgebreid', 'Uitgebreid'], ['tweetalig', 'Nederlands en Engels'], ['zorg', 'Zorg en persoonsgegevens'], ['milieu', 'Kort, met milieutekst']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <textarea rows={Math.min(8, 3 + f.disclaimer.split('\n').length)} value={f.disclaimer} onChange={(e) => setF({ disclaimer: e.target.value })} />
        </Card>
      </div>
      <div className="ht-vast">
        <Card title="Voorbeeld">
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
            <div className="btns"><Kies on={soort === 'nieuw'} onClick={() => setSoort('nieuw')}>Nieuwe e-mail</Kies><Kies on={soort === 'antwoord'} onClick={() => setSoort('antwoord')}>Antwoord</Kies></div>
            <div className="btns"><Kies on={!donker} onClick={() => setDonker(false)}>Licht</Kies><Kies on={donker} onClick={() => setDonker(true)}>Donker</Kies></div>
          </div>
          {pers?.users?.length > 0 && <select value={u.id} onChange={(e) => setWie(e.target.value)} aria-label="Medewerker in het voorbeeld" style={{ marginBottom: 10 }}>{plak && !plak.id && <option value="">{plak.name || 'Uit de handtekening'}</option>}{pers.users.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>}
          <Voorbeeld f={f} logo={logo?.url ? logo : null} banner={banner} u={u} soort={soort} donker={donker} />
          {!pers && d.klant && <p className="hint">Medewerkers ophalen uit Microsoft 365...</p>}
          {u.nep.length > 0 && <VoorbeeldUitleg u={u} naarGegevens={naarGegevens} />}
          {echt !== NEP && (!echt.mobile || !echt.phone || !echt.title) && <Check checked={vol} onChange={setVol}>Ontbrekende gegevens invullen met een voorbeeld</Check>}
          <p className="hint">Zo ziet het er ongeveer uit. Controleer het aan het eind met Show preview in INKY.</p>
        </Card>
      </div>
    </div>);
}

function Banner({ f, setF, logo, banner, setEigen }) {
  const inp = useRef(null); const b = f.banner;
  const zet = (x) => setF({ banner: { ...b, ...x } });
  const kies = (vorm) => { if (b && b.vorm !== 'eigen') { zet({ vorm }); return; } const [k1, k2 = k1] = huiskleuren(logo, null, f); setF({ banner: { vorm, hoogte: Math.max(64, Math.ceil(f.breedte / 10)), k1, k2, ...bannerInhoud({ ...f, banner: null }, vorm) } }); };
  const bestand = async (e) => {
    const x = e.target.files[0]; e.target.value = ''; if (!x) return;
    try { const y = await eigenBanner(x); setEigen(y); setF({ banner: { vorm: 'eigen', tekst: '', sub: '', k1: '#003f6b', k2: '#1b7ea9', hoogte: Math.min(250, Math.round((f.breedte * y.h) / y.w)), url: b?.url || f.websiteUrl } }); } catch (fo) { toast(fo.message || 'Deze afbeelding kan niet gelezen worden.', 'e'); }
  };
  const laag = Math.ceil(f.breedte / 10); const voor = b && b.vorm !== 'eigen' ? b : { hoogte: 64, ...Object.fromEntries(huiskleuren(logo, null, f).slice(0, 2).map((k, i) => [`k${i + 1}`, k])) };
  return (
    <Card title="Banner onder de handtekening" icon={ImageUp}>
      <input ref={inp} type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" hidden onChange={bestand} />
      <div className="ht-banners" role="radiogroup" aria-label="Soort banner">
        <button type="button" role="radio" aria-checked={!b} className={b ? '' : 'on'} onClick={() => setF({ banner: null })}><em>Geen banner</em></button>
        {Object.entries(BANNERS).map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={b?.vorm === k} className={b?.vorm === k ? 'on' : ''} onClick={() => kies(k)}><img src={tekenBanner({ k2: voor.k1, ...voor, vorm: k, hoogte: 64, tekst: '', sub: k === 'knop' ? 'Knop' : '' }, 300, 'Arial').url} alt="" /><small>{l}</small></button>)}
        <button type="button" role="radio" aria-checked={b?.vorm === 'eigen'} className={b?.vorm === 'eigen' ? 'on' : ''} onClick={() => inp.current.click()}><em>Eigen afbeelding</em></button>
      </div>
      {b && <>
        {b.vorm !== 'eigen' && <div className="row"><Field label="Tekst" value={b.tekst} maxLength={70} onChange={(v) => zet({ tekst: v })} /><Field label={b.vorm === 'knop' ? 'Tekst op de knop' : 'Kleine tekst (mag leeg)'} value={b.sub} maxLength={70} onChange={(v) => zet({ sub: v })} /></div>}
        <Field label="Waar ga je naartoe als je erop klikt? (mag leeg)" value={b.url} onChange={(v) => zet({ url: v })} placeholder="https://www.voorbeeld.nl" />
        <div className="row"><div><label className="f">Hoogte: {b.hoogte} px</label><input type="range" min={laag} max={b.vorm === 'eigen' ? 250 : 120} step="1" value={Math.max(laag, b.hoogte)} aria-label="Hoogte van de banner" onChange={(e) => zet({ hoogte: +e.target.value })} /></div>
          {b.vorm !== 'eigen' && <><Kleur label="Hoofdkleur" value={b.k1} onChange={(v) => zet({ k1: v })} /><Kleur label="Tweede kleur" value={b.k2} onChange={(v) => zet({ k2: v })} /></>}</div>
        <Check checked={f.bannerAntwoord} onChange={(v) => setF({ bannerAntwoord: v })}>Ook bij antwoorden</Check>
        {!banner && b.vorm === 'eigen' && <p className="hint">Kies de afbeelding opnieuw.</p>}
      </>}
    </Card>);
}

// ---------------------------------------------------------------- 2. gegevens van de medewerkers
const telOk = (w) => !w || (/^[+()\d .\-/]{6,40}$/.test(w) && w.replace(/\D/g, '').length >= 6);

const uitExcel = (w) => (/^31\d{9}$/.test(w) ? `+${w}` : /^[1-9]\d{8}$/.test(w) ? `0${w}` : w);   // Excel laat de eerste 0 of de + vaak weg

/** Lijst van de klant (Excel, CSV of geplakt) -> {id: {veld: waarde}}; herkent de kolommen aan de kop en de medewerker aan het e-mailadres. */
function leesLijst(tekst, users) {
  const r = tekst.replace(/^\ufeff/, '').split(/\r?\n/).filter((x) => x.trim()).map((x) => x.split(x.includes('\t') ? '\t' : ';').map((c) => c.trim().replace(/^"|"$/g, '').trim()));
  const soort = (c) => { const n = norm(c); return /^opmerking/.test(n) ? 'note' : /werkdag|aanwezig/.test(n) ? 'days' : /mail/.test(n) ? 'mail' : /functie|title/.test(n) ? 'title' : /afdeling|department/.test(n) ? 'dept' : /^06|mobiel|mobile/.test(n) ? 'mobile' : /vast|telefoon|phone|werk/.test(n) ? 'phone' : ''; };
  const start = r.findIndex((x) => x.some((c) => soort(c) === 'mail' && !c.includes('@')) && x.filter(soort).length > 1);   // boven de tabel staat een titel (ook met 'e-mail' erin) en uitleg
  if (start < 0) throw new Error("Ik zie geen kolom met het e-mailadres. Gebruik de lijst die je met 'Lijst voor de klant' maakt, met de koppen erbij.");
  const kop = r[start].map(soort);
  const uit = {}; const notes = []; let onbekend = 0; let gelijk = 0;
  r.slice(start + 1).forEach((rij) => {
    const u = users.find((x) => norm(x.mail) === norm(rij[kop.indexOf('mail')]));
    if (!u) { onbekend += 1; return; }
    gelijk += 1;
    const note = rij[kop.indexOf('note')];
    if (kop.includes('note') && note) notes.push(`${u.name}: ${note}`);
    if (u.sync) return;
    kop.forEach((k, i) => { const w = k === 'mobile' || k === 'phone' ? uitExcel(rij[i] || '') : rij[i]; if (k && k !== 'mail' && k !== 'note' && w && w !== u[k] && !/^(n\.?\s?v\.?\s?t\.?|geen|-)$/i.test(w)) uit[u.id] = { ...uit[u.id], [k]: w }; });
  });
  if (!gelijk) throw new Error('Geen enkel e-mailadres in deze lijst hoort bij een medewerker van deze klant. Is dit de lijst van de juiste klant?');
  return { uit, onbekend, notes };
}

const leesBestand = (f) => new Promise((ok, mis) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = mis; r.readAsDataURL(f); });

function Inlezen({ close, users }) {
  const inp = useRef(null);
  const [t, setT] = useState('');
  const klaar = (tekst) => { try { close(leesLijst(tekst, users)); } catch (e) { toast(e.message, 'e'); } };
  const kies = async (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    const r = await act('ik.ht.klantlijst.lees', { name: f.name, data: await leesBestand(f) }, { quiet: true });
    if (r) klaar(r.tekst);
  };
  return (<>
    <p>Kies het Excel-bestand dat je van de klant terugkreeg. Je ziet de gegevens eerst in de tabel; er wordt nog niets opgeslagen.</p>
    <Btn v="p" icon={FileUp} onClick={() => inp.current.click()}>Bestand kiezen</Btn><input ref={inp} type="file" accept=".xlsx,.csv,.txt" hidden onChange={kies} />
    <details style={{ marginTop: 16 }}><summary>Of plak de lijst</summary>
      <p className="hint">Selecteer in Excel alles, ook de regel met de koppen. Kopieer het en plak het hier.</p>
      <textarea rows={7} value={t} onChange={(e) => setT(e.target.value)} aria-label="Lijst van de klant" />
      <div style={{ marginTop: 10 }}><Btn v="p" disabled={!t.trim()} onClick={() => klaar(t)}>Overnemen</Btn></div></details></>);
}

function Gegevens({ dagenErbij, algemeen, id, f, nodig, pers, herlaad, setTel, naam }) {
  const [w, setW] = useState({});   // {userId: {veld: waarde}}
  const [q, setQ] = useState('');
  const [alleen, setAlleen] = useState(null);
  const [fouten, setFouten] = useState([]);
  const [notes, setNotes] = useState([]);   // wat de klant bij Opmerking schreef
  const [alg, setAlg] = useState(algemeen);   // het algemene nummer van de website, als dat gevonden is
  const users = pers?.users || [];
  const val = (u, k) => w[u.id]?.[k] ?? u[k];
  const zet = (o) => setW((oud) => { const n = { ...oud }; Object.entries(o).forEach(([uid, x]) => { const u = users.find((y) => y.id === uid); const m = { ...n[uid], ...x }; Object.keys(m).forEach((k) => { if (m[k] === u?.[k]) delete m[k]; }); if (Object.keys(m).length) n[uid] = m; else delete n[uid]; }); return n; });
  const mist = (u) => nodig.filter((k) => !u[k]);
  const [filter, setFilter] = useState(null);   // welke rijen 'missen iets': vast bij het openen, anders verdwijnt een rij terwijl je typt
  useEffect(() => { if (pers) { const m = users.filter((u) => mist(u).length).map((u) => u.id); setFilter(new Set(m)); setAlleen((o) => o ?? m.length > 0); } }, [pers]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!pers) return <Loading text="Medewerkers ophalen uit Microsoft 365..." />;
  if (pers.fout) return <Msg kind="err">{pers.fout}</Msg>;
  const rijen = users.filter((u) => (!alleen || filter?.has(u.id) || w[u.id]) && norm(`${u.name} ${u.mail} ${u.title} ${u.dept}`).includes(norm(q)));
  const netjes = users.filter((u) => !u.sync).flatMap((u) => [['mobile', u.mobileNet, u.mobileSoort, 'mobiel'], ['phone', u.phoneNet]].filter(([k, n, sr, moet]) => n && n !== u[k] && w[u.id]?.[k] === undefined && (!moet || sr === moet)).map(([k, n]) => [u.id, k, n]));
  const omgewisseld = users.filter((u) => !u.sync && !w[u.id] && ((!u.mobile && u.phoneSoort === 'mobiel') || (!u.phone && u.mobileSoort === 'vast')));
  const zonderVast = users.filter((u) => !u.sync && !val(u, 'phone'));
  const fout = users.filter((u) => ['mobile', 'phone'].some((k) => !telOk(w[u.id]?.[k]))).length;
  const n = Object.keys(w).length;
  const sync = users.filter((u) => u.sync).length;
  const opslaan = async () => {
    if (!await ask(`De gegevens van ${n} medewerker${n === 1 ? '' : 's'} van ${naam} wijzigen in Microsoft 365?`, 'Wijzigen')) return;   // het enige op dit scherm dat echt iets bij de klant verandert
    const r = await act('ik.ht.gebruikers.opslaan', { teamId: id, dagenVeld: pers.dagenVeld, items: Object.entries(w).map(([uid, x]) => ({ id: uid, name: users.find((u) => u.id === uid)?.name, ...x })) }, { msg: 'Opslaan in Microsoft 365...' });
    if (!r) return;
    setFouten(r.errors);
    setW((o) => Object.fromEntries(Object.entries(o).filter(([k]) => !r.ok.includes(k))));
    if (r.ok.length) herlaad();   // de melding komt van de server
  };
  const lijst = async () => {
    const r = await act('ik.ht.klantlijst', { teamId: id, velden: nodig, items: rijen.map((u) => ({ name: u.name, mail: u.mail, ...Object.fromEntries(KOL.map(([k]) => [k, val(u, k)])) })) }, { msg: 'Lijst maken...' });
    if (r) toast(`${r.name} staat in Downloads. Stuur hem naar de klant; lees hem daarna hier weer in.`, 'g');
  };
  const inlezen = async () => {
    const r = await openModal((close) => <Inlezen close={close} users={users} />, { title: 'Ingevulde lijst van de klant inlezen' });
    if (!r) return;
    zet(r.uit); setNotes(r.notes);
    const aantal = Object.keys(r.uit).length;
    toast(!aantal ? 'In deze lijst staat niets nieuws.' : `Van ${aantal} medewerker${aantal === 1 ? '' : 's'} ingevuld${r.onbekend ? `, ${r.onbekend} regels zonder bekend e-mailadres overgeslagen` : ''}. Kijk het na en sla het op.`, 'g');
  };
  return (
    <Card title={`Contactgegevens in Microsoft 365 (${users.length} medewerkers)`} icon={Phone} right={<div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
      <Btn s icon={Download} onClick={lijst} disabled={!rijen.length} title="Excel-bestand met de medewerkers hieronder, om door de klant te laten invullen">Lijst voor de klant</Btn>
      <Btn s icon={FileUp} onClick={inlezen}>Ingevulde lijst inlezen</Btn><Btn s icon={RefreshCw} onClick={herlaad}>Vernieuwen</Btn></div>}>
      <p className="hint" style={{ marginTop: 0 }}>De handtekening haalt deze gegevens uit Microsoft 365. Vul aan wat ontbreekt en klik op Opslaan. Dit past het account van de medewerker aan; het is daarna ook zichtbaar in Outlook en Teams. Werkdagen zijn niet verplicht: vul bijvoorbeeld &quot;ma, di en do&quot; in, de app maakt er een nette zin van.</p>
      {sync > 0 && <Msg kind="info">{sync === users.length ? 'Alle medewerkers komen' : `${sync} medewerker${sync === 1 ? ' komt' : 's komen'}`} van de eigen server van de klant (Active Directory). Die gegevens wijzig je daar; na de synchronisatie staan ze ook hier.</Msg>}
      {(netjes.length > 0 || omgewisseld.length > 0) && <Msg kind="info"><span style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        {omgewisseld.length > 0 && <><span>Bij {omgewisseld.length} staat het nummer in het verkeerde vak.</span><Btn s onClick={() => zet(Object.fromEntries(omgewisseld.map((u) => [u.id, !u.mobile ? { mobile: u.phoneNet, phone: '' } : { phone: u.mobileNet, mobile: '' }])))}>Omzetten</Btn></>}
        {netjes.length > 0 && <><span>{netjes.length} nummer{netjes.length === 1 ? ' is' : 's zijn'} anders geschreven.</span><Btn s onClick={() => { const o = {}; netjes.forEach(([uid, k, v]) => { o[uid] = { ...o[uid], [k]: v }; }); zet(o); }}>Overal gelijk schrijven</Btn></>}
        <select value={f.tel} onChange={(e) => setTel(e.target.value)} disabled={n > 0} aria-label="Schrijfwijze" title={n ? 'Sla eerst op' : undefined} style={{ width: 'auto' }}><option value="int">als +31 6 12345678</option><option value="nat">als 06 12345678</option></select></span></Msg>}
      {notes.length > 0 && <Msg kind="warn">Opmerkingen van de klant:<ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{notes.map((x) => <li key={x}>{x}</li>)}</ul></Msg>}
      {!nodig.includes('days') && users.some((u) => val(u, 'days')) && <Msg kind="info">Er zijn werkdagen ingevuld, maar die staan nog niet in de handtekening. {dagenErbij && <Btn s onClick={dagenErbij}>Werkdagen in de handtekening zetten</Btn>}</Msg>}
      {fouten.length > 0 && <Msg kind="err">Niet gelukt:<ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{fouten.map((x) => <li key={x}>{x}</li>)}</ul></Msg>}
      <div className="bulkbalk" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <div style={{ width: 220 }}><SearchBox value={q} onChange={setQ} placeholder="Medewerker zoeken..." /></div>
        <Check checked={!!alleen} onChange={setAlleen}>Alleen wie iets mist ({filter?.size || 0})</Check>
        {zonderVast.length > 0 && <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}><input type="text" value={alg} onChange={(e) => setAlg(e.target.value)} placeholder="Algemeen nummer" aria-label="Algemeen nummer" style={{ width: 150 }} />
          <Btn s disabled={!alg.trim() || !telOk(alg.trim())} onClick={() => zet(Object.fromEntries(zonderVast.map((u) => [u.id, { phone: alg.trim() }])))}>Invullen bij {zonderVast.length} zonder vast nummer</Btn></span>}
        <span style={{ flex: 1 }} />
        {n > 0 && <Btn s icon={X} onClick={() => { setW({}); setFouten([]); }}>Leegmaken</Btn>}
        <Btn s v="p" icon={Save} disabled={!n || fout > 0} title={fout ? 'Er staat nog een ongeldig nummer in' : undefined} onClick={opslaan}>Opslaan in Microsoft 365{n ? ` (${n})` : ''}</Btn>
      </div>
      <div style={{ overflowX: 'auto' }}><table className="adm ht-tabel"><thead><tr><th>Medewerker</th>{KOL.map(([k, l]) => <th key={k}>{l}{nodig.includes(k) ? '' : ' (niet in handtekening)'}</th>)}</tr></thead><tbody>
        {rijen.map((u) => <tr key={u.id}><td><b>{u.name}</b><small>{u.mail}</small>{u.sync && <Chip k="mu" title="Wijzigen op de eigen server van de klant">eigen server</Chip>}</td>
          {KOL.map(([k, l]) => { const v = val(u, k); const slecht = (k === 'mobile' || k === 'phone') && !telOk(v); return <td key={k}><input type="text" value={v} disabled={u.sync} aria-label={`${l} van ${u.name}`} aria-invalid={slecht || undefined}
            className={slecht ? 'slecht' : w[u.id]?.[k] !== undefined ? 'nieuw' : !v && nodig.includes(k) && k !== 'days' ? 'mist' : ''} placeholder={nodig.includes(k) ? (k === 'days' ? 'niet ingevuld' : 'ontbreekt') : ''} onChange={(e) => zet({ [u.id]: { [k]: e.target.value } })} /></td>; })}</tr>)}
      </tbody></table></div>
      {!rijen.length && <Leeg klein titel={q ? 'Niemand gevonden' : 'Alles is compleet'} uitleg={q ? '' : 'Van iedereen staan de gegevens voor de handtekening in Microsoft 365.'} />}
    </Card>);
}

// ---------------------------------------------------------------- 3. overzetten naar INKY
// de e-mail met handleiding aan de medewerkers (Aankondigen.jsx, onderwerp w:handtekening): altijd zichtbaar, ook als de handtekening nog op proef staat
function Uitleggen({ d, informeren }) {
  const [eerder, setEerder] = useState(null);
  const tid = d.klant?.id;
  const lees = () => (tid ? api('ak.lijst', { alle: true }, { quiet: true, nobusy: true }).then((r) => setEerder(r.items.find((x) => x.tid === tid && x.product === 'w:handtekening' && ['verstuurd', 'gepland', 'bezig'].includes(x.status)) || null)).catch(() => {}) : undefined);
  useEffect(() => { lees(); }, [tid, d.stand]); // eslint-disable-line react-hooks/exhaustive-deps
  const open = async () => { await informeren(); lees(); };
  const actief = d.stand === 'ingesteld';
  return (<Card title="Medewerkers laten weten" icon={Mail}>
    <p style={{ marginTop: 0 }}>Een e-mail met handleiding (PDF) voor de medewerkers van {d.team.name}:</p>
    <ul style={{ margin: '0 0 12px', paddingLeft: 20, lineHeight: 1.6 }}>
      <li>wat de nieuwe handtekening doet: hij komt vanzelf onder elke e-mail die je verstuurt;</li>
      <li>hoe je je eigen handtekening uitzet in de nieuwe Outlook, de klassieke Outlook en op je telefoon;</li>
      <li>hoe je controleert of je naam, functie en telefoonnummer kloppen.</li></ul>
    {eerder && <Msg kind="ok">{eerder.status === 'gepland' ? 'Ingepland voor' : 'Verstuurd op'} {new Date((eerder.when || eerder.at) * 1000).toLocaleString('nl-NL', { dateStyle: 'medium', timeStyle: 'short' })} aan {eerder.aantal} medewerker{eerder.aantal === 1 ? '' : 's'}, door {eerder.by}.</Msg>}
    <div className="btns" style={{ alignItems: 'center' }}>
      <Btn v={actief && !eerder ? 'p' : undefined} icon={Mail} disabled={!informeren} onClick={open}>{eerder ? 'Nog een keer bekijken of versturen' : 'E-mail en handleiding bekijken'}</Btn>
      <span className="hint" style={{ margin: 0 }}>{!informeren ? 'Kies eerst de Microsoft 365-klant.' : actief ? 'Je kiest daarna zelf aan wie en wanneer hij weggaat.' : 'Verstuur hem pas als de handtekening voor iedereen aanstaat. Dit venster opent dan ook vanzelf.'}</span>
    </div>
  </Card>);
}

function InInky({ d, setD, id, ingesteld, informeren, voorgelegd, akkoord }) {
  const [klaar, setKlaar] = useState(d.klaar);
  useEffect(() => { setKlaar(d.klaar); }, [d.klaar]);
  const [gekozen, setGekozen] = useState(-1);   // de app vult het zelf in: alles dicht. null = vanzelf de eerste stap die nog open staat
  const is = (i) => klaar[i.key] === i.merk;
  const vink = async (items, aan) => {
    setKlaar((o) => { const n = { ...o }; items.forEach((i) => { if (aan) n[i.key] = i.merk; else delete n[i.key]; }); return n; });
    const r = await act('ik.ht.vink', { teamId: id, keys: items.map((i) => i.key), aan }, { nobusy: true });
    const k = r ? r.klaar : d.klaar;
    setKlaar(k); setD((o) => ({ ...o, klaar: k }));
  };
  const kopieer = async (i) => { try { await navigator.clipboard.writeText(i.waarde); toast(`Gekopieerd: ${i.waarde.slice(0, 60)}`, 'g'); if (!is(i)) vink([i], true); } catch { toast('Kopiëren lukte niet.', 'e'); } };
  const alle = d.stappen.flatMap((s) => s.items); const n = alle.filter(is).length;
  const aan = d.stand === 'ingesteld' && n === alle.length;
  const vanzelf = d.stappen.findIndex((s) => !s.items.every(is));
  const [eerste, setEerste] = useState(vanzelf);   // niet dichtklappen terwijl je de laatste regel van een stap kopieert
  const klaarMelden = async () => { if (n < alle.length && !await ask(`Nog ${alle.length - n} regels staan open. Staat de handtekening toch zo in INKY?`, 'Ja, hij staat zo in INKY')) return; ingesteld(); setGekozen(-1); };
  const logo = async (wat = 'logo') => { const r = await act('ik.ht.logo', { teamId: id, wat }, { msg: 'Afbeelding opslaan...' }); if (r) toast(`${r.name} staat in Downloads.`, 'g'); };
  return (<>
    <Card title={aan ? 'De handtekening staat aan in INKY' : 'Aanzetten in INKY'} icon={aan ? Vink : ClipboardList}>
      <p style={{ marginTop: 0 }}>{aan ? 'Je hoeft niets meer te doen. Pas je het ontwerp later aan, dan staat hier alleen wat je in INKY moet wijzigen.'
        : d.stand === 'ingesteld' ? 'Het ontwerp is aangepast. In INKY staat nog de vorige versie. Met één klik zet de app de wijziging erin.'
          : 'De app vult alles voor je in. Je logt alleen zelf in bij INKY. Eerst op proef: dan krijgt nog niemand de handtekening vanzelf. Klopt hij, dan zet je hem met één klik voor iedereen aan.'}</p>
      <InkyZetten id={id} naam={d.team.name} d={d} setD={setD} gewijzigd={d.stand === 'ingesteld' && !aan} klaar={ingesteld} />
      <div className="btns" style={{ alignItems: 'center' }}>
        {d.console && <Btn s icon={ExternalLink} onClick={() => act('open.url', { url: d.console }, { nobusy: true, quiet: true })}>INKY openen</Btn>}
        {d.logo && <Btn s icon={Download} onClick={() => logo()}>Logo opslaan</Btn>}
        {d.banner && <Btn s icon={Download} onClick={() => logo('banner')}>Banner opslaan</Btn>}
        {!aan && <Btn s icon={Vink} onClick={klaarMelden}>{d.stand === 'ingesteld' ? 'Aangepast in INKY' : 'Hij staat aan in INKY'}</Btn>}
        <span className="hint" style={{ margin: 0 }}>{n} van {alle.length} gedaan</span>
      </div>
      {!aan && (!d.akkoord || d.akkoord.gewijzigd) && <p className="hint" style={{ marginBottom: 0 }}>{d.stand === 'voorgelegd' ? 'Het voorbeeld ligt bij de klant.' : 'Eerst aan de klant laten zien? Dat mag, het hoeft niet.'}{' '}
        {d.stand === 'ontwerp' && <><button type="button" className="ht-maak" onClick={voorgelegd}>Voorbeeld is gestuurd</button> of </>}<button type="button" className="ht-maak" onClick={akkoord}>{d.stand === 'ontwerp' ? 'klant is akkoord' : 'Klant is akkoord'}</button></p>}
    </Card>
    <Uitleggen d={d} informeren={informeren} />
    {!aan && <h3 style={{ margin: '18px 0 0' }}>Wat de app in INKY invult</h3>}
    {!aan && <p className="hint" style={{ margin: '2px 0 0' }}>Liever zelf doen, of wil je iets nakijken? Dit staat per scherm van INKY op volgorde.</p>}
    {d.stappen.map((s, x) => { const af = s.items.every(is); const uit = x === (gekozen ?? eerste); return (
      <section key={`${s.tab}-${s.titel}`} className={`card ht-stap${af ? ' af' : ''}`}>
        <button type="button" className="ht-stapkop" aria-expanded={uit} onClick={() => setGekozen(uit ? -1 : x)}><span className="ht-nr">{af ? <Vink size={14} /> : x + 1}</span><b>{s.titel}</b><Chip k="b">in INKY: {s.tab}</Chip><span style={{ flex: 1 }} /><small>{s.items.filter(is).length} van {s.items.length}</small></button>
        {uit && <div className="ht-stapinhoud">
          {s.uitleg && <p className="hint" style={{ marginTop: 0 }}>{s.uitleg}</p>}
          <div className="ht-stappen">{s.items.map((i) => <div key={i.key} className={is(i) ? 'af' : ''}>
            <Check checked={is(i)} onChange={(v) => vink([i], v)}><b>{i.label}</b><small>{i.nl}{i.tip ? `. ${i.tip}` : ''}</small></Check>
            <span className="ht-waarde">{i.soort === 'aan' || i.soort === 'uit' ? <Chip k={i.soort === 'aan' ? 'g' : 'mu'}>{i.soort === 'aan' ? 'aan' : 'uit'}</Chip> : i.soort === 'doe' ? null : <code>{i.waarde}</code>}</span>
            {i.soort === 'tekst' ? <Btn s icon={Copy} onClick={() => kopieer(i)}>Kopiëren</Btn> : i.soort === 'bestand' ? <Btn s icon={Download} onClick={() => logo(i.key)}>Opslaan</Btn> : <span />}
          </div>)}</div>
          <div className="btns" style={{ marginTop: 12 }}>{af ? <Btn s icon={X} onClick={() => vink(s.items, false)}>Weer openzetten</Btn>
            : <Btn s v="p" icon={Vink} onClick={() => { vink(s.items, true); setEerste(d.stappen.findIndex((y, z) => z !== x && !y.items.every(is))); setGekozen(null); }}>{x < d.stappen.length - 1 ? 'Gedaan, volgende stap' : 'Gedaan'}</Btn>}</div>
        </div>}
      </section>); })}
  </>);
}
