// Patchbeheer: hoe staat het ervoor en hoe ging het de laatste tijd. Lijn = percentage bijgewerkt per dag (werkplekken en servers, één as),
// Verdeling = balk met alle standen. Waarden zijn altijd ook als tekst te lezen.
import { useId, useRef, useState } from 'react';
import { dagNl, STAND } from './PatchDelen.jsx';

const KLEUR = { ok: '#1b8a55', plan: '#1b7ea9', reboot: '#d98a00', held: '#8a6d3b', behind: '#c0392b', old: '#8e2a20', unknown: '#9aa7b4' };
export const pct = (a, b) => (b ? Math.round((a * 100) / b) : null);

export function Verdeling({ tel, klein, onKies }) {
  const delen = Object.keys(KLEUR).filter((k) => tel[k]);
  const som = delen.reduce((s, k) => s + tel[k], 0);
  if (!som) return <span className="ptc-mu">geen</span>;
  return (
    <div className={`ptc-verd${klein ? ' klein' : ''}`}>
      <div className="ptc-verd-b" role="img" aria-label={delen.map((k) => `${tel[k]} ${STAND[k][0].toLowerCase()}`).join(', ')}>{delen.map((k) => <i key={k} style={{ flexGrow: tel[k], background: KLEUR[k] }} title={`${tel[k]} ${STAND[k][0].toLowerCase()}`} />)}</div>
      {!klein && <div className="ptc-verd-l">{delen.map((k) => { const Tag = onKies ? 'button' : 'span'; return <Tag key={k} type={onKies ? 'button' : undefined} onClick={onKies && (() => onKies(k))}><i style={{ background: KLEUR[k] }} />{STAND[k][0]} <b>{tel[k]}</b></Tag>; })}</div>}
    </div>);
}

// dagen: [[dag, pcs bij, pcs, servers bij, servers], ...]
export function Lijn({ dagen }) {
  const [i, setI] = useState(null);
  const ref = useRef(null);
  const id = useId();
  const reeksen = [['Werkplekken', '#1b7ea9', (d) => pct(d[1], d[2]), (d) => `${d[1]} van ${d[2]}`], ['Servers', '#c2570c', (d) => pct(d[3], d[4]), (d) => `${d[3]} van ${d[4]}`]].filter((r) => dagen.some((d) => r[2](d) != null));
  if (dagen.length < 2 || !reeksen.length) return <div className="ptc-leeg">Hier komt het verloop per dag. De app legt elke dag de stand vast; vanaf morgen zie je de eerste lijn.</div>;
  const B = 600; const H = 170; const L = 38; const R = 10; const T = 10; const O = 24;
  const t0 = new Date(dagen[0][0]).getTime(); const t1 = new Date(dagen[dagen.length - 1][0]).getTime();
  const x = (d) => L + ((new Date(d[0]).getTime() - t0) / (t1 - t0)) * (B - L - R);
  const y = (p) => T + (1 - p / 100) * (H - T - O);
  const pad = (r) => dagen.map((d) => [d, r[2](d)]).filter(([, p]) => p != null).map(([d, p], n) => `${n ? 'L' : 'M'}${x(d).toFixed(1)} ${y(p).toFixed(1)}`).join('');
  const beweeg = (e) => {
    const b = ref.current.getBoundingClientRect();
    const px = ((e.clientX - b.left) / b.width) * B;
    let best = 0;
    dagen.forEach((d, n) => { if (Math.abs(x(d) - px) < Math.abs(x(dagen[best]) - px)) best = n; });
    setI(best);
  };
  const s = i != null ? dagen[i] : null;
  const laatst = dagen[dagen.length - 1];
  const toets = (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); setI((o) => Math.max(0, Math.min(dagen.length - 1, (o ?? dagen.length - 1) + d))); } };
  return (
    <div className="ptc-lijn">
      <div className="ptc-lijn-l">{reeksen.map((r) => <span key={r[0]}><i style={{ background: r[1] }} />{r[0]} <b>{r[2](s || laatst) ?? '-'}%</b><small>{r[3](s || laatst)}</small></span>)}<em>{dagNl((s || laatst)[0])}</em></div>
      <svg ref={ref} viewBox={`0 0 ${B} ${H}`} role="img" aria-labelledby={id} tabIndex={0} onMouseMove={beweeg} onMouseLeave={() => setI(null)} onKeyDown={toets} onBlur={() => setI(null)}>
        <title id={id}>{`Percentage bijgewerkt van ${dagNl(dagen[0][0])} tot ${dagNl(laatst[0])}: ${reeksen.map((r) => `${r[0].toLowerCase()} nu ${r[2](laatst)}%`).join(', ')}`}</title>
        {[0, 50, 100].map((p) => <g key={p}><line x1={L} x2={B - R} y1={y(p)} y2={y(p)} stroke="#e2e8f0" /><text x={L - 6} y={y(p) + 4} textAnchor="end">{p}%</text></g>)}
        <text x={L} y={H - 6}>{dagNl(dagen[0][0]).slice(0, 5)}</text><text x={B - R} y={H - 6} textAnchor="end">{dagNl(laatst[0]).slice(0, 5)}</text>
        {s && <line x1={x(s)} x2={x(s)} y1={T} y2={H - O} stroke="#8a97a5" strokeDasharray="3 3" />}
        {reeksen.map((r) => <path key={r[0]} d={pad(r)} fill="none" stroke={r[1]} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />)}
        {reeksen.map((r) => { const d = s || laatst; const p = r[2](d); return p == null ? null : <circle key={r[0]} cx={x(d)} cy={y(p)} r="4.5" fill={r[1]} stroke="#fff" strokeWidth="2" />; })}
      </svg>
    </div>);
}

// Klein lijntje in de klantentabel: laatste 14 dagen, percentages
export function Mini({ rij }) {
  if (!rij || rij.length < 2) return null;
  const B = 84; const H = 24;
  const p = rij.map((v, i) => [3 + (i * (B - 6)) / (rij.length - 1), 3 + (1 - v / 100) * (H - 6)]);
  const e = p[p.length - 1];
  return <svg className="ptc-mini" viewBox={`0 0 ${B} ${H}`} role="img" aria-label={`van ${rij[0]}% naar ${rij[rij.length - 1]}%`}><title>{`Laatste ${rij.length} dagen: van ${rij[0]}% naar ${rij[rij.length - 1]}%`}</title><polyline points={p.map((q) => q.map((v) => v.toFixed(1)).join(',')).join(' ')} fill="none" stroke="#1b7ea9" strokeWidth="2" strokeLinejoin="round" /><circle cx={e[0]} cy={e[1]} r="2.6" fill="#1b7ea9" /></svg>;
}
