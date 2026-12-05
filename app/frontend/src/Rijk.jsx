// v2.104.2: gedeelde bouwstenen voor rijkere overzichten in de Justdata-huisstijl (Bedrijven, Microsoft 365 klantkeuze, Documentatie):
// een kopband in navy met kerncijfers, klikbare tegels als filter en een plakkende bulkbalk.
import { cx } from './ui.jsx';

export function Hero({ icon: I, titel, sub, acties, children }) {
  return (
    <div className="rk-hero">
      <div className="rk-hero-kop">
        {I && <span className="rk-hero-ic"><I size={22} /></span>}
        <div className="rk-hero-t"><h2>{titel}</h2>{sub && <div className="rk-hero-sub">{sub}</div>}</div>
        {acties && <div className="rk-hero-act">{acties}</div>}
      </div>
      {children && <div className="rk-kpis">{children}</div>}
    </div>);
}

// k: kleur (b blauw, c cyaan, g groen, o oranje, r rood, p paars, n navy)
export function Kpi({ icon: I, n, l, s, k = 'b', on, onClick }) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag type={onClick ? 'button' : undefined} className={cx('rk-kpi', `k-${k}`, on && 'on', onClick && 'klik')} onClick={onClick}>
      {I && <span className="rk-kpi-ic"><I size={17} /></span>}
      <span className="rk-kpi-tx"><span className="rk-kpi-n">{n}</span><span className="rk-kpi-l">{l}</span>{s && <span className="rk-kpi-s">{s}</span>}</span>
    </Tag>);
}

export function BulkBalk({ n, wis, children }) {
  if (!n) return null;
  return (
    <div className="rk-bulk">
      <b>{n} geselecteerd</b>
      <div className="rk-bulk-act">{children}</div>
      <button type="button" className="rk-bulk-wis" onClick={wis}>Selectie wissen</button>
    </div>);
}

// Relatieve tijd ('vandaag', '3 dagen geleden', '2 mnd geleden') met een kleur voor de stip
export function relatief(s) {
  if (!s) return { t: 'onbekend', k: 'mu', d: Infinity };
  const d = new Date(s);
  if (isNaN(d)) return { t: s, k: 'mu', d: Infinity };
  const dagen = Math.floor((Date.now() - d.getTime()) / 864e5);
  const t = dagen <= 0 ? 'vandaag' : dagen === 1 ? 'gisteren' : dagen < 14 ? `${dagen} dagen geleden` : dagen < 60 ? `${Math.round(dagen / 7)} weken geleden`
    : dagen < 365 ? `${Math.round(dagen / 30)} mnd geleden` : `${(dagen / 365).toFixed(1).replace('.', ',')} jaar geleden`;
  return { t, k: dagen <= 30 ? 'g' : dagen <= 90 ? 'b' : dagen <= 365 ? 'o' : 'r', d: dagen };
}

// v2.112: oude tegels (label, n, kleur rd/or/gr, sub) als Kpi in de kopband
const KLEUR_KPI = { rd: 'r', or: 'o', gr: 'g', r: 'r', o: 'o', g: 'g', p: 'p', b: 'b' };
export function TegelKpi({ icon, label, n, kleur, sub, on, onClick }) {
  return <Kpi icon={icon} n={n} l={label} s={sub} k={KLEUR_KPI[kleur] || 'c'} on={on} onClick={onClick} />;
}

// v2.112: kerncijfers buiten een kopband (bijv. in een tabblad): dezelfde tegels, licht
export function KpiRij({ children }) {
  return <div className="rk-kpis licht">{children}</div>;
}

// v2.113: tegels die direct onder de kopband van een Microsoft 365-scherm (h2 + p.sub) aansluiten, in dezelfde navy band
export function KopTegels({ children }) {
  return <div className="rk-kpis kop-tegels">{children}</div>;
}
