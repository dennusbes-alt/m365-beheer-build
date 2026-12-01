// v2.77: elke tijdregel krijgt de rol van het niveau (dus het juiste tarief), ook als tweede behandelaar op een ticket van een collega.
// Level 1 boekt altijd tegen Level 1 (vast label); Level 2 standaard tegen Level 2 en kan per tijdregel Level 1 kiezen.
// Level 2-medewerkers kunnen twee petten op hebben: werk tegen het Level 1-tarief (bijv. een wachtwoord resetten als niemand anders
// beschikbaar is) of tegen het Level 2-tarief. Alleen zichtbaar voor medewerkers met de rol Level 2 in Autotask (at.niveau).
import { useEffect, useState } from 'react';
import { api } from './api.js';

let _n = null; let _p = null;
export function useNiveau() {
  const [n, setN] = useState(_n);
  useEffect(() => {
    if (_n) return;
    _p = _p || api('at.niveau', {}, { quiet: true }).then((r) => { _n = r; return r; }).catch(() => { _n = { l2: false }; return _n; });
    _p.then(setN);
  }, []);
  return n;
}

const eur = (v) => (v ? ` · € ${Number(v) % 1 ? Number(v).toFixed(2).replace('.', ',') : Number(v).toFixed(0)}/u` : '');   // € 75/u, € 127,50/u

// value: 'l1' | 'l2' | '' (= gewone rol, voor Level 2 = Level 2)
export function NiveauKeuze({ value, onChange, compact = false, uitleg = true }) {
  const n = useNiveau();
  if (!n) return null;
  if (n.canL2 && !n.l2) {   // Level 1 die ook als Level 2 mag boeken: standaard Level 1
    const w = value || 'l1';
    return (
      <span className={`niv${compact ? ' k' : ''}`} title="Je boekt standaard tegen het Level 1-tarief; voor Level 2-werk kies je Level 2.">
        {!compact && <span className="hint" style={{ margin: 0 }}>Boeken als</span>}
        <button type="button" className={w === 'l1' ? 'on' : ''} onClick={() => onChange('l1')}>Level 1{eur(n.rateL1)}</button>
        <button type="button" className={w === 'l2' ? 'on' : ''} onClick={() => onChange('l2')}>Level 2{eur(n.rateL2)}</button>
      </span>);
  }
  if (!n.l2) return <span className={`niv${compact ? ' k' : ''}`} title="Level 1-medewerkers boeken altijd tegen het Level 1-tarief."><span className="hint" style={{ margin: 0 }}>{compact ? '' : 'Boeken als '}Level 1{eur(n.rateL1)}</span></span>;
  const v = value || 'l2';
  return (
    <span className={`niv${compact ? ' k' : ''}`} title="Level 2 kan ook Level 1-werk doen (bijv. een wachtwoord resetten als niemand anders beschikbaar is): dan boek je tegen het Level 1-tarief.">
      {!compact && <span className="hint" style={{ margin: 0 }}>Boeken als</span>}
      <button type="button" className={v === 'l1' ? 'on' : ''} onClick={() => onChange('l1')} disabled={!n.canL1}>Level 1{eur(n.rateL1)}</button>
      <button type="button" className={v === 'l2' ? 'on' : ''} onClick={() => onChange('l2')}>Level 2{eur(n.rateL2)}</button>
      {uitleg && !n.canL1 && <span className="hint" style={{ margin: 0, color: 'var(--or)' }}>(rol {n.l1} ontbreekt bij jou in Autotask)</span>}
    </span>);
}

// Buiten het contract (v2.79.4): bij een Full Service-klant valt tijd onder het contract (niet gefactureerd). Valt dit werk buiten de
// contractafspraken, vink dit aan: de tijdregel krijgt in Autotask GEEN contract en wordt gefactureerd tegen het tarief van de rol
// (Level 1 EUR 75 / Level 2 EUR 127,50); het ticket blijft op zijn contract.
export function BuitenContract({ value, onChange, compact = false }) {
  return (
    <label className={`chk buitencontract${value ? ' aan' : ''}`} style={{ margin: compact ? 0 : '8px 0 0' }}
      title="Alleen voor werk dat buiten de contractafspraken valt: bij Full Service-klanten wordt deze tijd dan wel gefactureerd (tarief Level 1 / Level 2). Bij klanten zonder Full Service verandert er niets.">
      <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
      <span>{compact ? 'buiten contract (factureren)' : 'Buiten het contract: dit werk valt niet onder de afspraken en wordt gefactureerd (ook bij Full Service)'}</span>
    </label>);
}
