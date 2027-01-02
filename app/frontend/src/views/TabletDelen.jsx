// Android-tablets (v2.173): vergrendeling per set, achtergrond uit een bestand of van een webadres, en het merkprofiel voor de rechten. Gebruikt door TabletMaken.jsx.
import { useEffect, useRef, useState } from 'react';
import { ImageUp, X } from 'lucide-react';
import { api } from '../api.js';
import { Msg } from '../overlays.jsx';
import { Btn, Check, Field } from '../ui.jsx';
import { laadBeeld, opMaat } from './Huisstijl.jsx';

// ---------------------------------------------------------------- hoe gaat de tablet open
const SLOT = { open: ['Meteen bruikbaar', 'Zonder pincode of wachtwoord. Handig als de tablet wordt gedeeld.'], pin: ['Pincode', 'De medewerker kiest zelf een code op de tablet.'], wachtwoord: ['Wachtwoord', 'Letters en cijfers. Veiliger, maar langzamer te typen.'], vrij: ['Niet geregeld', 'De tablet bepaalt het zelf, zoals nu.'] };
export const slotTekst = (x) => (x.soort === 'open' ? 'meteen bruikbaar, zonder code' : x.soort === 'vrij' ? 'niet geregeld' : `${SLOT[x.soort][0].toLowerCase()}${x.min ? ` van minstens ${x.min} ${x.soort === 'pin' ? 'cijfers' : 'tekens'}` : ''}`);

export function Vergrendeling({ d, s, was, zet }) {
  const x = s || {};
  const op = (y) => zet({ slot: { ...x, ...y } });
  const kies = (k) => {
    if (k === was?.soort) { zet({ slot: was }); return; }
    zet({ slot: { soort: k, eis: k === 'pin' || k === 'wachtwoord' ? d[k][0].v : '', min: k === 'pin' || k === 'wachtwoord' ? 6 : '', fouten: '', geldig: '', vorige: '', vinger: true, gezicht: true, verberg: false } });
  };
  const met = x.soort === 'pin' || x.soort === 'wachtwoord';
  const eisen = met ? [...d[x.soort], ...(was && d.anders.some((o) => o.v === was.eis) && was.soort === x.soort ? d.anders.filter((o) => o.v === was.eis) : [])] : [];
  const getal = (k, l, u, leeg) => <div><Field label={l} type="number" min={d.getallen[k][0]} max={d.getallen[k][1]} value={x[k] ?? ''} onChange={(v) => op({ [k]: v === '' ? '' : Number(v) })} placeholder={leeg} />{u && <small>{u}</small>}</div>;
  return (<>
    <h3>Hoe gaat de tablet open?</h3>
    <div className="hint">Dit geldt voor alle tablets in deze set. Je kunt het later altijd wijzigen, ook als de tablets al in gebruik zijn.</div>
    <div className="ach-keus" role="radiogroup" aria-label="Hoe gaat de tablet open?">{['open', 'pin', 'wachtwoord', was?.soort === 'vrij' && 'vrij'].filter(Boolean).map((k) => <label key={k} className={x.soort === k ? 'on' : ''}><input type="radio" name="tab-slot" checked={x.soort === k} onChange={() => kies(k)} /><span><b>{SLOT[k][0]}</b><small>{SLOT[k][1]}</small></span></label>)}</div>
    {met && <>
      <div className="tbm-velden" style={{ marginTop: 18 }}>
        <div><label className="f" htmlFor="tab-eis">{x.soort === 'pin' ? 'Welke pincode mag' : 'Wat moet erin zitten'}</label><select id="tab-eis" value={x.eis} onChange={(e) => op({ eis: e.target.value })}>{eisen.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}</select></div>
        {!['required', 'lowSecurityBiometric'].includes(x.eis) && getal('min', x.soort === 'pin' ? 'Minimaal aantal cijfers' : 'Minimaal aantal tekens', `Van ${d.getallen.min[0]} tot ${d.getallen.min[1]}. Zes is een goede keuze.`, '6')}
      </div>
      <div className="tbm-velden vink">
        <div><Check checked={x.vinger} onChange={(v) => op({ vinger: v })}><b>Vingerafdruk mag ook</b></Check><small>Als de tablet een vingerlezer heeft. Naast de {x.soort === 'pin' ? 'pincode' : 'wachtwoordinvoer'}, nooit alleen.</small></div>
        <div><Check checked={x.gezicht} onChange={(v) => op({ gezicht: v })}><b>Gezichtsherkenning mag ook</b></Check><small>Op de meeste tablets minder veilig dan een vingerafdruk.</small></div>
        <div><Check checked={x.verberg} onChange={(v) => op({ verberg: v })}><b>Inhoud van meldingen verbergen</b></Check><small>Op het vergrendelde scherm staat dan alleen dat er een melding is.</small></div>
      </div>
      <h4>Alleen als het nodig is</h4>
      <div className="tbm-velden">
        {getal('geldig', 'Opnieuw kiezen na (dagen)', '', 'Nooit')}
        {getal('vorige', 'Oude codes niet opnieuw gebruiken', 'Hoeveel eerdere codes de tablet onthoudt.', 'Mag altijd')}
        {getal('fouten', 'Tablet wissen na foute pogingen', '', 'Nooit wissen')}
      </div>
      {x.fouten !== '' && x.fouten !== undefined && <Msg kind="warn">Na {x.fouten} keer een verkeerde code wist de tablet zichzelf en moet je hem opnieuw inschrijven. Ook als een kind of collega het per ongeluk doet.</Msg>}
      {was && !['pin', 'wachtwoord'].includes(was.soort) && <Msg kind="info">Tablets die al in gebruik zijn, vragen de medewerker om een {x.soort === 'pin' ? 'pincode' : 'wachtwoord'} te kiezen zodra ze de wijziging ophalen. Spreek dat vooraf even af.</Msg>}
    </>}
    {x.soort === 'open' && ['pin', 'wachtwoord'].includes(was?.soort) && <Msg kind="warn">Een code die al op een tablet staat, haalt Android niet vanzelf weg. Haal die op de tablet zelf weg, of wis de tablet en schrijf hem opnieuw in.</Msg>}
    {x.soort === 'open' && <div className="hint" style={{ marginTop: 12 }}>Iedereen die de tablet oppakt, kan erin. Zet er geen apps op die open blijven staan met gegevens van klanten of cliënten.</div>}
  </>);
}

// ---------------------------------------------------------------- achtergrond en schermbeveiliging
export const BEELDEN = { kioskModeWallpaperUrl: 'Achtergrond', kioskModeScreenSaverImageUrl: 'Afbeelding van de schermbeveiliging' };
const KB = 290;   // Microsoft neemt hooguit 300 kB aan

async function klaarmaken(bestand) {
  if (!/^image\//.test(bestand.type)) throw new Error('Kies een afbeelding (JPG of PNG).');
  const { w, h } = await laadBeeld(bestand);
  const pas = (b, hh) => { const f = Math.min(1, b / w, hh / h); return [Math.round(w * f), Math.round(h * f)]; };
  const maten = w >= h ? [[1920, 1080], [1280, 720]] : [[1200, 1920], [1080, 1080]];   // de tweede alleen als Microsoft de eerste te groot vindt
  const uit = [];
  for (const [b, hh] of maten) uit.push((await opMaat(bestand, ...pas(b, hh), KB, 'cover')).url);
  return { images: uit, vb: uit[0], naam: bestand.name, klein: Math.max(w, h) < 1000 };
}

export function Beeld({ v, url, nieuw, setNieuw, setUrl }) {
  const [vb, setVb] = useState(null); const [fout, setFout] = useState(''); const [link, setLink] = useState(false); const [sleep, setSleep] = useState(false);
  const vraag = useRef(0);
  useEffect(() => {
    const nr = ++vraag.current; setVb(null); setFout('');
    if (nieuw || !/^https:\/\/\S+\.\S{2,}/.test(url || '')) return undefined;
    const k = setTimeout(() => api('tablet.beeld', { url }, { quiet: true }).then((r) => nr === vraag.current && setVb(r.image)).catch((e) => nr === vraag.current && setFout(e.message)), 600);
    return () => clearTimeout(k);
  }, [url, nieuw]);
  const neem = async (f) => { if (!f) return; setFout(''); try { setNieuw(await klaarmaken(f)); setLink(false); } catch (e) { setFout(e.message); } };
  const beeld = nieuw?.vb || vb;
  const id = `bld-${v}`;
  return (<div className="tbm-beeld">
    <div className="tbm-vb" aria-hidden="true">{beeld ? <img src={beeld} alt="" /> : <span>{url ? 'Voorbeeld ophalen...' : 'Geen afbeelding'}</span>}</div>
    <div><b>{BEELDEN[v]}</b>
      <label className={`tbm-drop${sleep ? ' op' : ''}`} onDragOver={(e) => { e.preventDefault(); setSleep(true); }} onDragLeave={() => setSleep(false)} onDrop={(e) => { e.preventDefault(); setSleep(false); neem(e.dataTransfer.files[0]); }}>
        <ImageUp size={18} aria-hidden="true" /><span>{nieuw ? nieuw.naam : beeld ? 'Andere afbeelding kiezen' : 'Kies een afbeelding of sleep hem hierheen'}</span><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => { neem(e.target.files[0]); e.target.value = ''; }} /></label>
      {nieuw?.klein && <div className="hint">Deze afbeelding is klein en kan op een tablet onscherp zijn.</div>}
      {fout && <Msg kind="warn">{fout}</Msg>}
      <div className="btns"><button type="button" className="tbm-lnk" aria-expanded={link} onClick={() => setLink(!link)}>{link ? 'Webadres verbergen' : 'Liever een webadres gebruiken'}</button>{(url || nieuw) && <Btn s icon={X} onClick={() => { setNieuw(null); setUrl(''); }}>Weghalen</Btn>}</div>
      {link && <Field id={id} label="Webadres van de afbeelding" value={nieuw ? '' : url} onChange={(x) => { setNieuw(null); setUrl(x.trim()); }} placeholder="https://www.voorbeeld.nl/achtergrond.jpg" />}
    </div></div>);
}

// ---------------------------------------------------------------- merk en rechten
export function Merken({ d, set, merken, zet }) {
  const [model, setModel] = useState('');
  const t = model.trim().toLowerCase();
  const past = t.length > 2 ? d.find((m) => new RegExp(m.hint).test(t)) : null;
  const staat = Object.fromEntries((set?.merken || []).map((m) => [m.key, m]));
  const modellen = [...new Set((set?.tablets || []).map((x) => x.model).filter(Boolean))];
  const wissel = (k, aan) => zet(aan ? [...merken.filter((x) => x !== k), k] : merken.filter((x) => x !== k));
  return (<>
    <h3>Merk en rechten</h3>
    <div className="hint">Managed Home Screen heeft rechten nodig, bijvoorbeeld om over andere apps heen te tonen. Kies het merk van de tablets, dan zet de app het juiste profiel klaar en hoeft de medewerker die rechten meestal niet zelf te geven.</div>
    {modellen.length > 0 && <div className="hint">Nu in deze set: {modellen.join(', ')}.</div>}
    <div className="tab-velden"><Field label="Merk of model opzoeken" value={model} onChange={setModel} placeholder="Bijvoorbeeld SM-X210 of Lenovo Tab M11" /></div>
    {past && <div className="btns" style={{ margin: '8px 0' }}><span>Dit is een tablet van <b>{past.l}</b>.</span>{merken.includes(past.v) ? <span>Al gekozen.</span> : <Btn s v="p" onClick={() => { wissel(past.v, true); setModel(''); }}>{past.l} kiezen</Btn>}</div>}
    {t.length > 2 && !past && <Msg kind="info">Dit merk heeft geen eigen profiel dat de app kent. De tablets werken gewoon; de medewerker geeft de rechten bij de eerste keer zelf. Dat staat uitgelegd in de instructie.</Msg>}
    <div className="tbm-velden vink" style={{ marginTop: 12 }}>{d.map((m) => <div key={m.v}><Check checked={merken.includes(m.v)} onChange={(v) => wissel(m.v, v)}><b>{m.l}</b></Check>
      <small>{m.niveau === 'hand' ? 'Dit merk vraagt een eigen profiel dat je in Intune maakt. De app waarschuwt je ervoor.' : `Via ${m.app}.`}{m.niveau === 'onbevestigd' ? ' Kijk op de eerste tablet of de rechten goed staan: dit merk beschrijft het niet precies.' : ''}{staat[m.v]?.geregeld ? ` Staat klaar in Intune: ${staat[m.v].profiel}.` : ''}</small></div>)}</div>
  </>);
}
