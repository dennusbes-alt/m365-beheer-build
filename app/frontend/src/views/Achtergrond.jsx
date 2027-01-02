// Microsoft 365 > Apparaten > Bureaubladachtergrond (ach.*, v2.172): een achtergrond die op elk scherm goed staat, ook op laptops. Backend: h_achtergrond.py.
import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, CircleAlert, CircleDashed, ImageUp, Laptop, MinusCircle, Monitor, RefreshCw, Trash2, Upload } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, CheckList, Loading, MAX_RIJEN, Meer, SearchBox, dt } from '../ui.jsx';
import { laadBeeld, opMaat } from './Huisstijl.jsx';

const SCHERMEN = [['Laptop', '16:10', 16 / 10, Laptop], ['Laptop (Surface)', '3:2', 3 / 2, Laptop], ['Beeldscherm of laptop', '16:9', 16 / 9, Monitor], ['Breedbeeldscherm', '21:9', 21 / 9, Monitor]];
const IC = { ok: CheckCircle2, fout: CircleAlert, wacht: CircleDashed, nvt: MinusCircle };
const n = (x, een, veel) => `${x} ${x === 1 ? een : veel}`;

// Kleur die bij de rand van de afbeelding past: het gemiddelde van de buitenste pixels
async function randKleur(url) {
  const img = new Image(); img.src = url; await img.decode();
  const cv = document.createElement('canvas'); cv.width = 32; cv.height = 20;
  const x = cv.getContext('2d', { willReadFrequently: true }); x.drawImage(img, 0, 0, 32, 20);
  const d = x.getImageData(0, 0, 32, 20).data; const s = [0, 0, 0]; let t = 0;
  for (let r = 0; r < 20; r += 1) for (let k = 0; k < 32; k += 1) if (!r || r === 19 || !k || k === 31) { for (let i = 0; i < 3; i += 1) s[i] += d[(r * 32 + k) * 4 + i]; t += 1; }
  return { kleur: `#${s.map((v) => Math.round(v / t).toString(16).padStart(2, '0')).join('')}`, maat: img.naturalWidth / img.naturalHeight };
}

function Voorbeeld({ b, s }) {
  return <div className="ach-vb">{SCHERMEN.map(([naam, v, m, I]) => {
    const zicht = Math.round(Math.min(m / b.maat, b.maat / m) * 100); const past = zicht >= 99;
    return <figure key={v}><div style={{ aspectRatio: String(m), backgroundImage: `url(${b.url})`, backgroundSize: s.style === 'vul' ? 'cover' : 'contain', backgroundColor: s.color }} role="img" aria-label={`Voorbeeld op ${naam} ${v}`} />
      <figcaption><I size={14} /> <b>{naam}</b> {v}<small>{past ? 'Past precies' : s.style === 'vul' ? `${100 - zicht}% valt buiten beeld (${b.maat > m ? 'links en rechts' : 'boven en onder'})` : `Rand ${b.maat > m ? 'boven en onder' : 'links en rechts'}`}</small></figcaption></figure>;
  })}</div>;
}

export default function Achtergrond() {
  const [d, setD] = useState(null);
  const [b, setB] = useState(null);        // {url, naam, maat, kb}
  const [s, setS] = useState({ style: 'vul', color: '#000000', all: true, groups: [] });
  const [bezig, setBezig] = useState('');
  const [q, setQ] = useState('');
  const laad = (fresh) => api('ach.stand', { fresh }, { quiet: true }).then(setD).catch((e) => setD((o) => (o && !o.error ? o : { error: e.message })));
  useEffect(() => { laad(); }, []);
  const nu = d?.now;
  useEffect(() => {   // wat er nu staat, als begin
    if (!nu) return undefined; let weg = false;
    setS({ style: nu.style, color: nu.color, all: nu.all, groups: nu.groups });
    api('ach.beeld', {}, { quiet: true }).then(async (r) => { const k = await randKleur(r.image); if (!weg) setB((o) => o || { url: r.image, naam: nu.name, maat: k.maat, oud: true }); }).catch(() => {});
    return () => { weg = true; };
  }, [nu?.af]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = async (f) => {
    if (!f) return; setBezig('Afbeelding klaarmaken...');
    try {
      const { w, h } = await laadBeeld(f); const k = Math.min(1, 3840 / w, 2400 / h);
      const x = await opMaat(f, Math.round(w * k), Math.round(h * k), 790, 'cover'); const r = await randKleur(x.url);
      setB({ url: x.url, naam: f.name.replace(/\.[^.]+$/, ''), maat: w / h, w, h }); setS((o) => ({ ...o, color: r.kleur }));
    } catch (e) { toast(e.message, 'e'); }
    setBezig('');
  };
  const rol = async () => {
    setBezig('Klaarzetten in Intune...');
    const r = await act('ach.zet', { image: b.url, name: b.naam, ...s }, { msg: 'Klaarzetten in Intune...' }); setBezig('');
    if (r) { toast('De achtergrond staat klaar in Intune.', 'g'); setB((o) => ({ ...o, oud: true })); laad(true); }
  };
  const weg = async () => { if (await ask('De achtergrond niet meer instellen?\n\nWat er nu op de schermen staat, blijft staan tot iemand zelf iets anders kiest.', 'Weghalen', true, 'Achtergrond weghalen') && await act('ach.weg', {}, { msg: 'Weghalen...' })) { setB(null); laad(true); } };
  const oudUit = async (x) => { if (await ask(`De achtergrond uit '${x.name}' niet meer uitdelen?\n\nDe app haalt de toewijzing van dit profiel weg. Het profiel zelf blijft in Intune staan, dus je kunt het terugzetten.`, 'Toewijzing weghalen', false, 'Oude achtergrond') && await act('ach.oud.uit', { id: x.id }, { msg: 'Weghalen...' })) laad(true); };
  const rijen = useMemo(() => (d?.devices || []).filter((x) => `${x.name} ${x.user} ${x.text}`.toLowerCase().includes(q.trim().toLowerCase())), [d, q]);
  const gelijk = nu && b?.oud && nu.style === s.style && nu.color === s.color && nu.all === s.all && [...nu.groups].sort().join() === [...s.groups].sort().join();
  if (!d) return <Loading />;
  const tel = (k) => (d.devices || []).filter((x) => x.state === k).length;
  return (<div className="ach">
    <div className="headrow"><h2>Bureaubladachtergrond</h2><Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></div>
    {d.error && <Msg kind="err">{d.error}</Msg>}
    {(d.other || []).length > 0 && <Msg kind="warn"><b>Er komt al een achtergrond via een ander Intune-profiel</b><br />Die gaat voor en heeft geen keuze voor hoe hij op het scherm past. Haal hem weg als je hieronder een nieuwe uitrolt.
      <ul className="ach-oud">{d.other.map((x) => <li key={x.id}><span>{x.name}{x.only ? '' : <small>Hierin staan ook andere instellingen. Haal alleen de achtergrond eruit in het Intune-beheercentrum.</small>}</span>{x.only && <Btn s onClick={() => oudUit(x)}>Toewijzing weghalen</Btn>}</li>)}</ul></Msg>}
    {!d.error && <div className="card ach-maak">
      <div className="ach-kop"><label className="btn" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); kies(e.dataTransfer.files[0]); }}><ImageUp size={16} /> {b ? 'Andere afbeelding kiezen' : 'Afbeelding kiezen'}<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => { kies(e.target.files[0]); e.target.value = ''; }} /></label>
        {b ? <span className="hint" style={{ margin: 0 }}>{b.naam}{b.w ? ` (${b.w} x ${b.h})` : ''}</span> : <span className="hint" style={{ margin: 0 }}>{bezig || 'JPG, PNG of WebP, liefst minstens 2560 pixels breed. Je ziet daarna hoe hij op elk soort scherm uitvalt.'}</span>}</div>
      {b && b.w && b.w < 1920 && <Msg kind="warn">Deze afbeelding is klein en kan er op een groot scherm onscherp uitzien.</Msg>}
      {b && <>
        <div className="ach-keus" role="radiogroup" aria-label="Hoe de afbeelding op het scherm komt">
          {[['vul', 'Scherm vullen', 'Geen randen. Wat buiten de verhouding van het scherm valt, zie je niet. Goed voor foto\'s.'], ['pas', 'Hele afbeelding tonen', 'Niets valt weg; waar nodig komt er een rand in een bijpassende kleur. Goed bij een logo of tekst.']].map(([k, t, u]) =>
            <label key={k} className={s.style === k ? 'on' : ''}><input type="radio" name="ach-stijl" checked={s.style === k} onChange={() => setS({ ...s, style: k })} /><span><b>{t}</b><small>{u}</small></span></label>)}
          {s.style === 'pas' && <label className="ach-kleur">Kleur van de rand<input type="color" value={s.color} onChange={(e) => setS({ ...s, color: e.target.value })} /></label>}
        </div>
        <Voorbeeld b={b} s={s} />
        <div className="ach-wie"><b>Voor wie</b>
          <label><input type="radio" name="ach-wie" checked={s.all} onChange={() => setS({ ...s, all: true })} /> Alle Windows-computers ({d.count})</label>
          <label><input type="radio" name="ach-wie" checked={!s.all} onChange={() => setS({ ...s, all: false })} /> Alleen gekozen groepen</label>
          {!s.all && <CheckList items={(d.groups || []).map((g) => ({ v: g.id, l: g.name }))} value={s.groups} onChange={(v) => setS({ ...s, groups: v })} height={200} placeholder="Zoek een groep" />}</div>
        <div className="btns"><Btn v="p" icon={Upload} disabled={!!bezig || gelijk || (!s.all && !s.groups.length)} onClick={rol}>{nu ? 'Wijziging uitrollen' : 'Uitrollen'}</Btn>
          {nu && <Btn icon={Trash2} disabled={!!bezig} onClick={weg}>Weghalen</Btn>}{bezig && <span className="hint" style={{ margin: 0 }}>{bezig}</span>}</div>
        <p className="hint">Computers halen hem op via Intune, meestal binnen een paar uur. Wie is aangemeld, ziet hem daarna meteen; anders bij de volgende aanmelding. Kiest iemand zelf een andere achtergrond, dan komt deze bij de volgende aanmelding terug.</p>
      </>}
    </div>}
    {nu && <div className="card"><div className="headrow"><h3 style={{ margin: 0 }}>{n(tel('ok'), 'computer', 'computers')} ingesteld{tel('wacht') ? `, ${tel('wacht')} onderweg` : ''}{tel('fout') ? `, ${tel('fout')} niet gelukt` : ''}</h3>
      <div className="btns"><SearchBox value={q} onChange={setQ} placeholder="Zoek een computer" /><Btn icon={RefreshCw} disabled={!tel('wacht')} onClick={async () => { const r = await act('ach.sync', { devices: d.devices.filter((x) => x.state === 'wacht').map((x) => x.id) }, { msg: 'Synchroniseren...' }); if (r) toast(`Gevraagd aan ${n(r.n, 'computer', 'computers')}.`, 'g'); }}>Nu ophalen</Btn></div></div>
      <div className="ach-lijst">{rijen.slice(0, MAX_RIJEN).map((x) => { const I = IC[x.state]; return <div key={x.id} className={x.state}><I size={16} /><span><b>{x.name}</b><small>{x.user}</small></span><span>{x.text}</span><small>{x.seen ? `gezien ${dt(x.seen)}` : ''}</small></div>; })}
        {!rijen.length && <p className="hint">Nog geen computers.</p>}<Meer totaal={rijen.length} /></div></div>}
  </div>);
}
