// Filter op klanten (Windows-updates): alle klanten, alleen deze klanten, of alle klanten behalve deze.
import { useState } from 'react';
import { Building2 } from 'lucide-react';
import { openModal } from './overlays.jsx';
import { norm, SearchBox } from './ui.jsx';

export const GEEN = { modus: 'alle', keys: [] };
export const past = (kf, key) => (kf.modus === 'alle' ? true : kf.keys.includes(key) === (kf.modus === 'alleen'));
const kl = (n) => `${n} klant${n === 1 ? '' : 'en'}`;

function Kiezen({ klanten, begin, close }) {
  const [modus, setModus] = useState(begin.modus === 'alle' ? 'behalve' : begin.modus);
  const [keys, setKeys] = useState(new Set(begin.keys));
  const [q, setQ] = useState('');
  const zicht = klanten.filter(([, l]) => norm(l).includes(norm(q).trim()));
  const n = keys.size;
  const over = modus === 'alleen' ? n : klanten.length - n;
  return (
    <>
      <h3>Welke klanten?</h3>
      <div className="wu-kies" role="radiogroup">
        {[['behalve', 'Alle klanten, behalve...'], ['alleen', 'Alleen deze klanten']].map(([k, l]) => <label key={k} className="chk"><input type="radio" name="kfmodus" checked={modus === k} onChange={() => setModus(k)} /><span>{l}</span></label>)}
      </div>
      <div style={{ margin: '10px 0 6px' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." /></div>
      <div className="kf-lijst">
        {zicht.map(([k, l]) => (
          <label key={k} className={`chk${keys.has(k) ? ` on ${modus}` : ''}`}><input type="checkbox" checked={keys.has(k)} onChange={(e) => setKeys((o) => { const x = new Set(o); if (e.target.checked) x.add(k); else x.delete(k); return x; })} /><span>{l}</span></label>))}
        {!zicht.length && <div className="hint">Geen klant gevonden.</div>}
      </div>
      <div className="hint">{!n ? (modus === 'alleen' ? 'Vink aan welke klanten je wilt zien.' : 'Vink aan welke klanten je wilt overslaan.') : modus === 'alleen' ? `Je ziet straks alleen ${kl(n)}.` : `${kl(n)} ${n === 1 ? 'wordt' : 'worden'} overgeslagen. Je ziet straks de andere ${over}.`}</div>
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(GEEN)}>Alle klanten</button>
        <button type="button" className="btn p" disabled={!n || !over} onClick={() => close({ modus, keys: [...keys] })}>Toepassen</button>
      </div>
    </>);
}

export default function KlantFilter({ klanten, value, onChange }) {
  const een = value.keys.length === 1 ? klanten.find(([k]) => k === value.keys[0])?.[1] : '';
  const tekst = value.modus === 'alle' ? 'Alle klanten' : value.modus === 'alleen' ? een || kl(value.keys.length) : `Alle behalve ${een || kl(value.keys.length)}`;
  const open = async () => { const r = await openModal((close) => <Kiezen klanten={klanten} begin={value} close={close} />); if (r) onChange(r); };
  return <button type="button" className={`btn s kf-knop${value.modus === 'alle' ? '' : ' aan'}`} title="Alleen bepaalde klanten, of alle klanten behalve een paar" onClick={open}><Building2 size={15} /><span>{tekst}</span></button>;
}
