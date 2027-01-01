// v2.104.2: gedeelde bouwstenen voor rijkere overzichten in de Justdata-huisstijl (Bedrijven, Microsoft 365 klantkeuze, Documentatie):
// een kopband in navy met kerncijfers, klikbare tegels als filter en een plakkende bulkbalk.
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, ChevronDown, CircleHelp, ListTodo } from 'lucide-react';
import { Btn, cx, menuInBeeld } from './ui.jsx';

export function Hero({ icon: I, titel, sub, acties, children }) {
  return (
    // v2.156: zonder kerncijfers is de kop alleen een titel (eventueel met knoppen): dan compact, zodat de inhoud hoger in beeld staat
    <div className={cx('rk-hero', !children && 'kort')}>
      <div className="rk-hero-kop">
        {I && <span className="rk-hero-ic"><I size={22} /></span>}
        <div className="rk-hero-t"><h2>{titel}</h2>{sub && <div className="rk-hero-sub">{sub}</div>}</div>
        {acties && <div className="rk-hero-act">{acties}</div>}
      </div>
      {children && <div className="rk-kpis">{children}</div>}
    </div>);
}

// k: kleur (b blauw, c cyaan, g groen, o oranje, r rood, p paars, n navy)
// stil: niets te doen (bijv. 0): de tegel treedt terug, zodat het oog naar de tegels met werk gaat (v2.157)
export function Kpi({ icon: I, n, l, s, k = 'b', on, onClick, stil }) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag type={onClick ? 'button' : undefined} className={cx('rk-kpi', `k-${k}`, on && 'on', onClick && 'klik', stil && !on && 'stil')} onClick={onClick}>
      {I && <span className="rk-kpi-ic"><I size={17} /></span>}
      <span className="rk-kpi-tx"><span className="rk-kpi-n">{n}</span><span className="rk-kpi-l">{l}</span>{s && <span className="rk-kpi-s">{s}</span>}</span>
    </Tag>);
}

// v2.161: één rij kerncijfers van ca. 44 px in plaats van grote tegels. items: [{key, l, n, s, k, on, onClick, title, stil, balk, groep, menu}]
// k: kleur van de stip voor het label (o amber, r rood, g groen, b blauw, pu paars); stil: niets te doen, het getal wordt grijs.
// Met onClick een snelfilter (aria-pressed toont de stand); een tweede klik zet het filter uit (regelt de aanroeper in onClick).
// Zonder onClick een gewone teller. balk: 0-100, een dun balkje onder het getal. groep: begint een nieuwe groep (dikkere scheiding).
// menu: [{label, sub, onClick, title}] = een klein uitklapmenu met een pijltje naast de teller (bijv. de eerste tickets in die bak).
// rechts: iets aan het eind van de strook (bijv. een ?-knop).
export function KpiStrook({ items, label = 'Kerncijfers', className, rechts }) {
  const lijst = (items || []).filter(Boolean);
  if (!lijst.length) return null;
  const inhoud = (x) => <>
    <span className="ks-l">{x.l}</span>
    <b className="ks-n">{x.n}</b>
    {x.s && <small className="ks-s">{x.s}</small>}
    {x.balk != null && <span className="ks-balk" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, x.balk))}%` }} /></span>}
  </>;
  const klassen = (x, extra) => cx('ks-it', extra, x.k && `k-${x.k}`, x.on && 'on', x.onClick && 'klik', x.stil && !x.on && 'stil', x.groep && 'groep');
  const tip = (x) => [x.title, x.s].filter(Boolean).join('. ') || undefined;
  return (
    <div className={cx('kpi-strook', className, lijst.some((x) => x.menu?.length) && 'met-menu')} role="group" aria-label={label}>
      {lijst.map((x) => {
        if (x.menu?.length) {
          return (
            <div key={x.key || x.l} className={klassen(x, 'ks-cel')}>
              {x.onClick ? <button type="button" className="ks-hoofd" onClick={x.onClick} title={tip(x)} aria-pressed={!!x.on}>{inhoud(x)}</button>
                : <div className="ks-hoofd" title={tip(x)}>{inhoud(x)}</div>}
              <KsMenu items={x.menu} label={`${x.l}: eerste items tonen`} />
            </div>);
        }
        const Tag = x.onClick ? 'button' : 'div';
        return (
          <Tag key={x.key || x.l} type={x.onClick ? 'button' : undefined} onClick={x.onClick} title={tip(x)}
            aria-pressed={x.onClick ? !!x.on : undefined} className={klassen(x)}>{inhoud(x)}</Tag>);
      })}
      {rechts && <div className="ks-rechts">{rechts}</div>}
    </div>);
}

// Klein uitklapmenu bij een teller in de KpiStrook (pijltje): de eerste items, klik = openen.
function KsMenu({ items, label }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const weg = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); } };
    document.addEventListener('mousedown', weg);
    document.addEventListener('keydown', esc, true);
    return () => { document.removeEventListener('mousedown', weg); document.removeEventListener('keydown', esc, true); };
  }, [open]);
  return (
    <span className="ks-menu" ref={ref}>
      <button type="button" className="ks-pijl" aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen(!open)}><ChevronDown size={14} /></button>
      {open && (
        <div ref={menuInBeeld} className="meer-menu ks-menu-lijst" role="menu">
          {items.map((m, i) => (
            <button key={i} type="button" role="menuitem" title={m.title} onClick={() => { setOpen(false); m.onClick?.(); }}>
              <span><b>{m.label}</b>{m.sub && <small>{m.sub}</small>}</span></button>))}
        </div>)}
    </span>);
}

// v2.161: zacht gekleurd statuslabel, optioneel met icoon en een klik (bijv. track & trace volgen). Vervangt de stappenstreepjes.
// k: o amber, b blauw, gb grijsblauw, lg lichtgroen, g groen, r rood, mu grijs
export function StatusPill({ k = 'gb', icon: I, children, onClick, title }) {
  const inhoud = <>{I && <I size={13} aria-hidden="true" />}<span>{children}</span></>;
  if (onClick) return <button type="button" className={cx('spill', `k-${k}`, 'klik')} title={title} onClick={(e) => { e.stopPropagation(); onClick(e); }}>{inhoud}</button>;
  return <span className={cx('spill', `k-${k}`)} title={title}>{inhoud}</span>;
}

// v2.161: ?-knop (in een tellerstrook of werkbalk) die een uitlegblok open- en dichtklapt; vervangt lange uitlegteksten boven lijsten.
export function UitlegKnop({ open, onClick, label = 'Hoe werkt dit?' }) {
  return <button type="button" className={cx('ks-knop', open && 'on')} onClick={onClick} aria-expanded={!!open} aria-label={label} title={label}><CircleHelp size={16} /></button>;
}
// regels: [[kop, tekst], ...]; zelfde opmaak als de uitleg bij Servicedesk L1/L2
export function Uitlegblok({ regels, className }) {
  const lijst = (regels || []).filter(Boolean);
  if (!lijst.length) return null;
  return <div className={cx('qd-uitlegblok', 'uitleg-los', className)}>{lijst.map(([kop, tekst]) => <div key={kop}><b>{kop}</b><span>{tekst}</span></div>)}</div>;
}

// v2.161: één filterbalk boven een lijst (zoeken, keuzelijsten, schakelaars); rechts eventueel knoppen of een uitleg.
export function Filterbalk({ children, rechts, className, label = 'Filters' }) {
  return (
    <div className={cx('fbalk', className)} role="group" aria-label={label}>
      {children}
      {rechts && <div className="fb-rechts">{rechts}</div>}
    </div>);
}

// Keuzelijst in de werkbalk; een gekozen waarde (niet leeg) is zichtbaar actief
export function WbKeuze({ value, onChange, opties, leeg, label, title }) {
  return (
    <select className={cx('wb-keuze', value && 'on')} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} title={title || label}>
      <option value="">{leeg}</option>
      {opties.map((o) => (Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o} value={o}>{o}</option>))}
    </select>);
}

// Aan/uit-filter in de werkbalk (knop met aria-pressed)
export function WbSchakel({ on, onChange, children, title, icon: I }) {
  return <button type="button" className={cx('wb-schakel', on && 'on')} aria-pressed={!!on} onClick={() => onChange(!on)} title={title}>{I && <I size={14} aria-hidden="true" />}{children}</button>;
}

// v2.122.1: logo met initialen en een vaste kleur per naam (klanten, leveranciers)
const AV_KLEUR = ['#1b7ea9', '#00aeef', '#1b8a55', '#7c4dbd', '#c2410c', '#0f766e', '#b45309', '#be185d', '#003f6b', '#4f46e5'];
export const kleurVan = (t) => AV_KLEUR[[...String(t || '?')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7) % AV_KLEUR.length];
export const initialen = (t) => String(t || '?').replace(/\b(b\.?v\.?|bv|holding|de|het|van)\b/gi, '').trim().split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
export function Avatar({ t, kleur, klein }) { return <span className={`px-logo${klein ? ' klein' : ''}`} style={{ background: kleur || kleurVan(t) }}>{initialen(t)}</span>; }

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

// v2.116.17: 'Wat speelt er' (korte zinnen in gewone taal) en 'Wat moet er gebeuren' (acties met prioriteit, uitleg en knoppen).
// items: [{key, level: 'err'|'warn'|'info', titel, waar, tekst, actie, knoppen: [{l, icon, onClick, v}]}]
export function Samenvatting({ icon: I, titel = 'Wat speelt er', regels, k = 'b' }) {
  const r = (regels || []).filter(Boolean);
  if (!r.length) return null;
  return (
    <div className={cx('wsp', `k-${k}`)}>
      {I && <span className="wsp-ic"><I size={18} /></span>}
      <div><b className="wsp-t">{titel}</b>{r.map((x, i) => <p key={i}>{x}</p>)}</div>
    </div>);
}

const NIVEAU = { err: 'Actie nodig', warn: 'Aandacht', info: 'Ter info' };
export function TeDoen({ titel = 'Wat moet er gebeuren', items, leeg = 'Niets te doen: alles is in orde.', max = 8, rechts }) {
  const [alles, setAlles] = useState(false);
  const [toon, setToon] = useState('');
  const n = (l) => items.filter((x) => x.level === l).length;
  const lijst = items.filter((x) => !toon || x.level === toon);
  const zicht = alles ? lijst : lijst.slice(0, max);
  return (
    <div className="tdn">
      <div className="tdn-kop">
        <span className={cx('tdn-ic', n('err') ? 'k-r' : n('warn') ? 'k-o' : 'k-g')}>{n('err') || n('warn') ? <ListTodo size={18} /> : <CheckCircle2 size={18} />}</span>
        <h3>{titel}</h3>
        <div className="tdn-filter">
          {['err', 'warn', 'info'].filter((l) => n(l)).map((l) => (
            <button key={l} type="button" className={cx('tdn-pil', `l-${l}`, toon === l && 'on')} onClick={() => setToon(toon === l ? '' : l)}>{n(l)} {NIVEAU[l].toLowerCase()}</button>))}
        </div>
        {rechts}
      </div>
      {!items.length && <div className="tdn-leeg"><CheckCircle2 size={16} /> {leeg}</div>}
      {zicht.map((x) => (
        <div key={x.key} className={cx('tdn-rij', `l-${x.level}`)}>
          <span className="tdn-stip" title={NIVEAU[x.level]} />
          <div className="tdn-m">
            <div className="tdn-t"><b>{x.titel}</b>{x.waar && <span className="tdn-waar">{x.waar}</span>}</div>
            {x.tekst && <div className="tdn-tekst">{x.tekst}</div>}
            {x.actie && <div className="tdn-actie"><b>Te doen:</b> {x.actie}</div>}
          </div>
          {x.knoppen?.length > 0 && <div className="tdn-knop">{x.knoppen.filter(Boolean).map((b) => <Btn key={b.l} s v={b.v === 'd' ? 'd' : ''} icon={b.icon} onClick={b.onClick} title={b.title}>{b.l}</Btn>)}</div>}
        </div>))}
      {lijst.length > max && <button type="button" className="linkknop tdn-meer" onClick={() => setAlles(!alles)}>{alles ? 'Minder tonen' : `Alle ${lijst.length} tonen`}</button>}
    </div>);
}
