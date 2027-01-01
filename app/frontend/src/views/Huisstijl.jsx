// Huisstijl van de aanmeldpagina (Microsoft Entra bedrijfshuisstijl): logo's, achtergrond, kleur en teksten.
// Afbeeldingen worden in de app automatisch op het formaat gebracht dat Microsoft vraagt.
import { useEffect, useRef, useState } from 'react';
import { Download, ImageUp, Palette, RotateCcw, Save, Trash2 } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, askType, toast } from '../overlays.jsx';
import { Btn, Card, Check, Field, Loading } from '../ui.jsx';

// Eisen van Microsoft (breedte x hoogte, maximale grootte). v2.104.5: Entra-portaal 245x36 / 240x240; de Graph-documentatie
// noemt voor het vierkante logo 10 kB (portaal 50 kB): de app houdt de strengste grens aan, dan weigert Microsoft nooit.
const BEELDEN = [
  ['bannerLogo', 'Bannerlogo', 'Boven het aanmeldvak', 245, 36, 10, 'contain'],
  ['squareLogo', 'Vierkant logo', 'Bijv. bij Windows-installatie (Autopilot)', 240, 240, 10, 'contain'],
  ['squareLogoDark', 'Vierkant logo (donker)', 'Voor een donkere achtergrond', 240, 240, 10, 'contain', '#1b1b1b'],
  ['backgroundImage', 'Achtergrondafbeelding', 'Achter het aanmeldvak', 1920, 1080, 300, 'cover'],
  ['favicon', 'Favicon', 'Icoontje in het browsertabblad', 32, 32, 5, 'contain'],
];
const ZICHT = [
  ['hideForgotMyPassword', 'Link "Wachtwoord vergeten"'], ['hideKeepMeSignedIn', 'Vraag "Aangemeld blijven?"'],
  ['hideCannotAccessYourAccount', 'Link "Kunt u niet bij uw account?"'], ['hideAccountResetCredentials', 'Selfservice wachtwoord opnieuw instellen'],
  ['hideTermsOfUse', 'Gebruiksvoorwaarden in de voettekst'], ['hidePrivacyAndCookies', 'Privacy en cookies in de voettekst'],
];

// Afbeelding automatisch op het formaat en de bestandsgrootte die Microsoft vraagt (v2.104.5). Volgorde, zodat de afbeelding zo
// goed mogelijk blijft: 1) PNG op het volle formaat (scherp, doorzichtig), 2) logo's: PNG iets kleiner (Microsoft wil 'niet groter
// dan', kleiner mag), 3) JPEG met de hoogste kwaliteit die nog past (zoeken tussen 95% en 35%), 4) JPEG op een kleiner formaat.
// Logo's worden eerst bijgesneden: doorzichtige of witte randen eromheen eraf (Microsoft raadt een logo zonder witruimte aan).
export const laadBeeld = async (bestand) => {
  const bron = await new Promise((ok, fout) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = fout; r.readAsDataURL(bestand); });
  const img = await new Promise((ok, fout) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => fout(new Error('Deze afbeelding kan niet gelezen worden. Gebruik PNG, JPG, SVG of WebP.')); i.src = bron; });
  return { img, w: img.naturalWidth || img.width || 1024, h: img.naturalHeight || img.height || 1024 };   // SVG zonder maat: 1024
};

export function rand(img, w, h) {   // kader van de inhoud zonder lege rand (doorzichtig, of wit bij een afbeelding zonder doorzichtigheid)
  const sc = Math.min(1, 800 / Math.max(w, h));
  const cw = Math.max(1, Math.round(w * sc)); const ch = Math.max(1, Math.round(h * sc));
  const cv = document.createElement('canvas'); cv.width = cw; cv.height = ch;
  const x = cv.getContext('2d'); x.drawImage(img, 0, 0, cw, ch);
  let d;
  try { d = x.getImageData(0, 0, cw, ch).data; } catch { return { x: 0, y: 0, w, h }; }
  let doorzichtig = false;
  for (let i = 3; i < d.length; i += 4) if (d[i] < 250) { doorzichtig = true; break; }
  const leeg = doorzichtig ? (i) => d[i + 3] < 12 : (i) => d[i] > 245 && d[i + 1] > 245 && d[i + 2] > 245;
  let x0 = cw, y0 = ch, x1 = -1, y1 = -1;
  for (let y = 0; y < ch; y += 1) for (let xx = 0; xx < cw; xx += 1) if (!leeg((y * cw + xx) * 4)) { if (xx < x0) x0 = xx; if (xx > x1) x1 = xx; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  if (x1 < 0) return { x: 0, y: 0, w, h };
  const m = Math.round(Math.max(x1 - x0, y1 - y0) * 0.02) + 1;   // klein beetje lucht
  const a = Math.max(0, x0 - m), b2 = Math.max(0, y0 - m);
  return { x: a / sc, y: b2 / sc, w: (Math.min(cw, x1 + m + 1) - a) / sc, h: (Math.min(ch, y1 + m + 1) - b2) / sc };
}

export function teken(bron, b, h, modus, achter) {
  const cv = document.createElement('canvas'); cv.width = Math.max(1, Math.round(b)); cv.height = Math.max(1, Math.round(h));
  const x = cv.getContext('2d');
  if (achter) { x.fillStyle = achter; x.fillRect(0, 0, cv.width, cv.height); }
  const { img, k } = bron;
  const s = modus === 'cover' ? Math.max(cv.width / k.w, cv.height / k.h) : Math.min(cv.width / k.w, cv.height / k.h);
  const w = k.w * s; const hh = k.h * s;
  x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high';
  // grote verkleining in stappen (scherper dan in een keer)
  let src = img, sx = k.x, sy = k.y, sw = k.w, sh = k.h;
  while (sw / 2 > w && sh / 2 > hh) {
    const t = document.createElement('canvas'); t.width = Math.round(sw / 2); t.height = Math.round(sh / 2);
    const tx = t.getContext('2d'); tx.imageSmoothingQuality = 'high'; tx.drawImage(src, sx, sy, sw, sh, 0, 0, t.width, t.height);
    src = t; sx = 0; sy = 0; sw = t.width; sh = t.height;
  }
  x.drawImage(src, sx, sy, sw, sh, (cv.width - w) / 2, (cv.height - hh) / 2, w, hh);
  return cv;
}

const blob = (cv, type, q) => new Promise((ok) => cv.toBlob((x) => ok(x), type, q));
const naarUrl = (x) => new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(x); });

export async function opMaat(bestand, b, h, maxKb, modus, achterDonker) {
  const { img, w, h: ih } = await laadBeeld(bestand);
  const k = modus === 'contain' ? rand(img, w, ih) : { x: 0, y: 0, w, h: ih };
  const bron = { img, k };
  const grens = maxKb * 1024 * 0.97;
  const klaar = async (x, type, cv, q) => ({ url: await naarUrl(x), kb: Math.round(x.size / 1024 * 10) / 10, type, w: cv.width, h: cv.height, q });
  // 1 en 2: PNG (doorzichtig blijft doorzichtig)
  for (const f of (modus === 'contain' ? [1, 0.9, 0.8, 0.7] : [])) {   // foto's (achtergrond): PNG past toch nooit, meteen JPEG
    const cv = teken(bron, b * f, h * f, modus);
    const x = await blob(cv, 'image/png');
    if (x && x.size <= grens) return klaar(x, 'PNG', cv);
  }
  // 3 en 4: JPEG met de hoogste kwaliteit die past; logo's krijgen een effen achtergrond (wit, of donker voor het donkere logo)
  for (const f of [1, 0.85, 0.7, 0.55, 0.4]) {
    const cv = teken(bron, b * f, h * f, modus, modus === 'contain' ? (achterDonker || '#ffffff') : null);
    let lo = 0.4, hi = 0.92, best = null, bq = 0;
    const top = await blob(cv, 'image/jpeg', hi);
    if (top && top.size <= grens) return klaar(top, 'JPEG', cv, hi);
    for (let i = 0; i < 5; i += 1) {
      const q = (lo + hi) / 2;
      const x = await blob(cv, 'image/jpeg', q);
      if (x && x.size <= grens) { best = x; bq = q; lo = q; } else hi = q;
    }
    if (best) return klaar(best, 'JPEG', cv, Math.round(bq * 100) / 100);
  }
  throw new Error(`Het lukte niet om deze afbeelding onder ${maxKb} kB te krijgen. Kies een eenvoudigere afbeelding (minder details of kleuren).`);
}

export default function Huisstijl() {
  const [d, setD] = useState(null);
  const [f, setF] = useState(null);
  const [fout, setFout] = useState('');
  const [info, setInfo] = useState({});   // per afbeelding: wat de app ervan gemaakt heeft (hooks altijd vóór de vroege returns)
  const ophalen = async () => {
    try {
      const x = await api('brand.get', {}, { quiet: true });
      setD(x); setF(x); setFout('');
    } catch (e) { setFout(e.message || String(e)); }
  };
  useEffect(() => { ophalen(); }, []);
  if (fout) return <><h2>Huisstijl aanmeldpagina</h2><Msg kind="warn">{fout}</Msg></>;
  if (!d || !f) return <Loading text="Huisstijl ophalen..." />;
  const z = (k) => (v) => setF((o) => ({ ...o, [k]: v }));
  const gewijzigd = JSON.stringify({ ...f, images: 0 }) !== JSON.stringify({ ...d, images: 0 });
  const opslaan = async () => {
    const body = { visibility: f.visibility, layout: f.layout, header: f.header, footer: f.footer };
    ['backgroundColor', 'signInPageText', 'usernameHintText', 'customPrivacyAndCookiesText', 'customPrivacyAndCookiesUrl', 'customTermsOfUseText',
      'customTermsOfUseUrl', 'customCannotAccessYourAccountUrl', 'customForgotMyPasswordText'].forEach((k) => { body[k] = f[k] || ''; });
    if (await act('brand.save', body, { msg: 'Huisstijl opslaan...' })) setD(f);
  };
  const beeld = async (soort, bestand) => {
    const s = BEELDEN.find((x) => x[0] === soort);
    try {
      let r = await opMaat(bestand, s[3], s[4], s[5], s[6], s[7]);
      setF((o) => ({ ...o, images: { ...o.images, [soort]: r.url } }));   // direct zichtbaar in het voorbeeld
      setInfo((o) => ({ ...o, [soort]: r }));
      try {
        await api('brand.image', { kind: soort, data: r.url }, { msg: `${s[1]} plaatsen...`, quiet: true });
      } catch (e) {   // weigert Microsoft toch op grootte: een keer opnieuw met de helft van de grens
        if (!/size|groot|large|kb|bytes|limit/i.test(e.techniek || e.message || '')) throw e;
        r = await opMaat(bestand, s[3], s[4], s[5] / 2, s[6], s[7]);
        setF((o) => ({ ...o, images: { ...o.images, [soort]: r.url } })); setInfo((o) => ({ ...o, [soort]: r }));
        await api('brand.image', { kind: soort, data: r.url }, { msg: `${s[1]} plaatsen...`, quiet: true });
      }
      setD((o) => ({ ...o, images: { ...o.images, [soort]: r.url } }));
      toast(`${s[1]} geplaatst: ${r.w} x ${r.h} px, ${r.kb} kB (${r.type}${r.q ? `, kwaliteit ${Math.round(r.q * 100)}%` : ''}).`, 'g');
    } catch (e) { toast(e.message || 'Deze afbeelding kan niet gelezen worden.', 'e'); }
  };
  const beeldWeg = async (soort) => {
    setF((o) => ({ ...o, images: { ...o.images, [soort]: '' } }));
    await act('brand.image', { kind: soort, remove: true }, { msg: 'Verwijderen...' });
  };
  const reset = async () => {
    if (!await askType(`De volledige huisstijl van de aanmeldpagina van ${d.org} verwijderen? Gebruikers zien daarna weer de standaardpagina van Microsoft.`, 'VERWIJDEREN', 'Verwijderen')) return;
    if (await act('brand.reset', {}, { msg: 'Huisstijl verwijderen...' })) ophalen();
  };
  return (
    <>
      <h2>Huisstijl aanmeldpagina</h2>
      <p className="sub">Wat medewerkers van {d.org} zien bij het aanmelden bij Microsoft 365 (en bij het inrichten van een Windows-laptop). Wijzigingen zijn binnen enkele minuten zichtbaar. De beheerportals veranderen niet.</p>
      <div className="cols2" style={{ gridTemplateColumns: 'minmax(0, 1.15fr) minmax(0, 1fr)' }}>
        <div>
          <Card title="Afbeeldingen" icon={ImageUp}>
            <div className="hint" style={{ marginTop: 0 }}>Kies of sleep een willekeurige afbeelding (PNG, JPG, SVG of WebP, elk formaat en elke grootte). De app snijdt lege randen weg, maakt hem op het formaat en de bestandsgrootte (kB) die Microsoft vraagt, met zo veel mogelijk kwaliteit, en plaatst hem direct. Met de downloadknop bewaar je het resultaat.</div>
            <div className="hs-beelden">{BEELDEN.map(([k, naam, uitleg, b, h, kb]) => (
                <Beeld key={k} k={k} naam={naam} uitleg={`${uitleg} · ${b} x ${h} px, max. ${kb} kB`} url={f.images[k]} info={info[k]} onKies={(file) => beeld(k, file)} onWeg={() => beeldWeg(k)} />
              ))}</div>
          </Card>
          <Card title="Kleur, tekst en opmaak" icon={Palette}>
            <div className="row">
              <div><label className="f">Achtergrondkleur</label>
                <div className="row" style={{ gap: 8 }}><input type="color" value={f.backgroundColor || '#f2f2f2'} onChange={(e) => z('backgroundColor')(e.target.value.toUpperCase())} style={{ width: 52, padding: 2 }} />
                  <input type="text" value={f.backgroundColor} onChange={(e) => z('backgroundColor')(e.target.value)} placeholder="#1B7EA9" style={{ width: 110 }} /></div></div>
              <div><label className="f">Indeling</label><select value={f.layout} onChange={(e) => z('layout')(e.target.value)}>
                <option value="default">Aanmeldvak in het midden</option><option value="verticalSplit">Gesplitst (afbeelding links)</option></select></div>
            </div>
            <Field label="Hint in het gebruikersnaamveld (max. 64)" value={f.usernameHintText} onChange={z('usernameHintText')} placeholder="naam@bedrijf.nl" maxLength={64} />
            <label className="f">Tekst onder het aanmeldvak (max. 1024)</label>
            <textarea rows={3} value={f.signInPageText} onChange={(e) => z('signInPageText')(e.target.value)} maxLength={1024} placeholder="Bijv. Hulp nodig? Bel Justdata: 0xx-xxxxxxx" />
            <label className="f">Tonen op de aanmeldpagina</label>
            {ZICHT.map(([k, l]) => <Check key={k} checked={!f.visibility[k]} onChange={(v) => setF((o) => ({ ...o, visibility: { ...o.visibility, [k]: !v } }))}>{l}</Check>)}
            <div className="row">
              <Field label="Privacyverklaring (URL)" value={f.customPrivacyAndCookiesUrl} onChange={z('customPrivacyAndCookiesUrl')} placeholder="https://..." />
              <Field label="Gebruiksvoorwaarden (URL)" value={f.customTermsOfUseUrl} onChange={z('customTermsOfUseUrl')} placeholder="https://..." />
            </div>
            <div className="btns" style={{ marginTop: 14 }}>
              <Btn v="p" icon={Save} disabled={!gewijzigd} onClick={opslaan}>Opslaan</Btn>
              {gewijzigd && <Btn onClick={() => setF({ ...d, images: f.images })}>Wijzigingen ongedaan maken</Btn>}
              <span style={{ flex: 1 }} />
              {d.exists && <Btn v="dl" icon={RotateCcw} onClick={reset}>Huisstijl verwijderen</Btn>}
            </div>
          </Card>
        </div>
        <div className="sticky"><Card title="Voorbeeld"><Voorbeeld f={f} /></Card></div>
      </div>
    </>
  );
}

function Beeld({ k, naam, uitleg, url, info, onKies, onWeg }) {
  const inp = useRef(null);
  const [over, setOver] = useState(false);
  return (
    <div className="hs-beeld" onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} style={over ? { background: '#eaf6fc' } : undefined}
      onDrop={(e) => { e.preventDefault(); setOver(false); const x = e.dataTransfer.files?.[0]; if (x) onKies(x); }}>
      <div style={{ flex: '0 0 110px' }}>
        <div style={{ width: 110, height: 52, border: '1px dashed var(--bd)', borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'center',
          background: 'repeating-conic-gradient(#eee 0 25%, #fff 0 50%) 0 0 / 12px 12px', overflow: 'hidden' }}>
          {url ? <img src={url} alt="" style={{ maxWidth: '100%', maxHeight: '100%' }} /> : <span className="hint" style={{ margin: 0 }}>geen</span>}
        </div>
      </div>
      <div style={{ flex: '1 1 180px', minWidth: 0 }}><b>{naam}</b><div className="hint" style={{ margin: 0 }}>{uitleg}</div>
        {info && <div className="hint" style={{ margin: 0, color: 'var(--gr, #1e7d47)' }}>Gemaakt: {info.w} x {info.h} px, {info.kb} kB ({info.type}{info.q ? ` ${Math.round(info.q * 100)}%` : ''})</div>}</div>
      <div style={{ whiteSpace: 'nowrap', marginLeft: 'auto' }}>
        <input ref={inp} type="file" accept="image/*" hidden onChange={(e) => { const x = e.target.files[0]; e.target.value = ''; if (x) onKies(x); }} />
        <Btn s icon={ImageUp} onClick={() => inp.current.click()}>Kiezen</Btn>{' '}
        {url && url.startsWith('data:') && <a className="btn s" href={url} download={`${k}.${url.startsWith('data:image/jpeg') ? 'jpg' : 'png'}`} title="Geschaalde afbeelding als bestand bewaren"><Download size={14} /></a>}{' '}
        {url && <Btn s v="dl" icon={Trash2} onClick={onWeg} title="Verwijderen" />}
      </div>
    </div>
  );
}

// Benadering van de aanmeldpagina van Microsoft, zodat je het effect direct ziet
function Voorbeeld({ f }) {
  const split = f.layout === 'verticalSplit';
  const achter = { background: f.images.backgroundImage ? `url(${f.images.backgroundImage}) center/cover` : (f.backgroundColor || '#f2f2f2') };
  const vak = (
    <div style={{ background: '#fff', width: 250, padding: '22px 22px 18px', boxShadow: '0 2px 6px rgba(0,0,0,.2)', fontFamily: 'Segoe UI, sans-serif', color: '#1b1b1b' }}>
      {f.images.bannerLogo ? <img src={f.images.bannerLogo} alt="" style={{ maxHeight: 28, maxWidth: 160 }} /> : <div style={{ fontSize: 13, fontWeight: 600, color: '#737373' }}>Microsoft</div>}
      <div style={{ fontSize: 19, fontWeight: 600, margin: '12px 0 10px' }}>Aanmelden</div>
      <div style={{ borderBottom: '1px solid #666', fontSize: 12, color: '#666', padding: '4px 0' }}>{f.usernameHintText || 'E-mailadres, telefoonnummer of Skype'}</div>
      {!f.visibility.hideCannotAccessYourAccount && <div style={{ fontSize: 11, color: '#0067b8', marginTop: 10 }}>Kunt u niet bij uw account?</div>}
      <div style={{ textAlign: 'right', marginTop: 14 }}><span style={{ background: '#0067b8', color: '#fff', fontSize: 12, padding: '5px 18px' }}>Volgende</span></div>
      {f.signInPageText && <div style={{ fontSize: 11, color: '#444', marginTop: 14, whiteSpace: 'pre-line', borderTop: '1px solid #eee', paddingTop: 8 }}>{f.signInPageText}</div>}
    </div>
  );
  return (
    <div style={{ borderRadius: 6, overflow: 'hidden', border: '1px solid var(--bd)' }}>
      <div style={{ height: 360, display: 'flex', ...(split ? { background: '#fff' } : achter) }}>
        {split && <div style={{ flex: 1, ...achter }} />}
        <div style={{ flex: split ? 'none' : 1, width: split ? 290 : undefined, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{vak}</div>
      </div>
      {f.footer !== false && (
        <div style={{ background: 'rgba(0,0,0,.6)', color: '#fff', fontSize: 10, padding: '4px 10px', textAlign: 'right' }}>
          {!f.visibility.hideTermsOfUse && 'Gebruiksvoorwaarden'}{!f.visibility.hideTermsOfUse && !f.visibility.hidePrivacyAndCookies && '   '}{!f.visibility.hidePrivacyAndCookies && 'Privacy en cookies'}
        </div>
      )}
    </div>
  );
}
