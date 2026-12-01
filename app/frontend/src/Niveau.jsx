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

// Binnen of buiten het contract (v2.80). Normaal = onder het contract van het ticket. Buiten het contract = wordt gefactureerd tegen het
// tarief Level 1 / Level 2. After hours / emergency = eigen werktype in Autotask (valt buiten elk contract) en het after hours-tarief
// (EUR 127,50, aanpasbaar in de inrichting). Waarde: false | true (buiten) | 'after'.
export function BuitenContract({ value, onChange, compact = false, taak = false }) {
  const n = useNiveau();
  const w = value === 'after' ? 'after' : value ? 'buiten' : '';
  const K = ({ k, v, l, t }) => <button type="button" className={(w === k ? 'on' : '') + (k ? ' let' : '')} onClick={() => onChange(v)} title={t}>{l}</button>;
  return (
    <span className={`niv werk${compact ? ' k' : ''}`} style={compact ? undefined : { marginTop: 8, display: 'inline-flex' }}>
      {!compact && <span className="hint" style={{ margin: 0 }}>Soort werk</span>}
      <K k="" v={false} l="Normaal" t="Valt onder het contract van het ticket (bij uurtje factuurtje: gewoon gefactureerd)" />
      {!taak && <K k="buiten" v l="Buiten contract" t="Werk dat niet onder de contractafspraken valt: wordt gefactureerd, ook bij Full Service (tarief Level 1 / Level 2)" />}
      <K k="after" v="after" l={`After hours / emergency${eur(n?.rateAfter || 127.5)}`} t="Buiten kantoortijd of spoed: valt altijd buiten het contract en wordt gefactureerd tegen het after hours-tarief" />
    </span>);
}
