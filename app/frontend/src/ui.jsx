// Herbruikbare bouwstenen voor de schermen.
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Search, Inbox, RefreshCw, MoreHorizontal } from 'lucide-react';

export const cx = (...a) => a.filter(Boolean).join(' ');

export function SearchBox({ value, onChange, placeholder = 'Zoeken...', autoFocus, onKeyDown }) {
  return (
    <div className="search">
      <Search size={16} />
      <input type="search" value={value} placeholder={placeholder} autoFocus={autoFocus}
        onChange={(e) => onChange(e.target.value)} onKeyDown={onKeyDown} />
    </div>
  );
}

export const norm = (s) => String(s ?? '').toLowerCase();
export const useFilter = (items, q, keys) =>
  useMemo(() => {
    const t = norm(q).trim();
    if (!t) return items;
    return items.filter((i) => keys(i).some((k) => norm(k).includes(t)));
  }, [items, q]); // eslint-disable-line react-hooks/exhaustive-deps

export const Card = ({ title, icon: I, children, className, right }) => (
  <div className={cx('card', className)}>
    {title && <h3 style={right ? { flexWrap: 'wrap' } : undefined}>{I && <I size={18} />}<span style={{ flex: 1, minWidth: right ? 150 : undefined }}>{title}</span>{right}</h3>}
    {children}
  </div>
);

export const Chip = ({ k = '', children, title }) => <span className={'chip ' + k} title={title}>{children}</span>;

export const Btn = ({ v = '', s, w, icon: I, children, ...p }) => (
  <button className={cx('btn', v, s && 's', w && 'w')} {...p}>{I && <I size={s ? 14 : 16} />}{children}</button>
);

// v2.122.3: keuzeknop (één van een paar opties). Opeenvolgende Kies-knoppen vormen samen de navy keuzebalk (zoals SubNav), de gekozen optie is wit.
export const Kies = ({ on, icon: I, children, className, ...p }) => (
  <button type="button" role="radio" aria-checked={!!on} className={cx('kies', on && 'on', className)} {...p}><span>{I && <I size={14} />}{children}</span></button>
);

export function Field({ label, value, onChange, type = 'text', ...p }) {
  return (
    <div>
      <label className="f">{label}</label>
      <input type={type} value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...p} />
    </div>
  );
}

export const Check = ({ checked, onChange, children, disabled, className }) => (
  <label className={cx('chk', className)} style={disabled ? { opacity: .55, cursor: 'not-allowed' } : undefined}>
    <input type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    <span>{children}</span>
  </label>
);

// Ctrl+klik of middenklik op een tabblad = dit onderdeel (en tabblad) in een nieuw venster van de app (api.js, data-naast).
// naast(k) geeft het doel zelf; anders de huidige plek (window.__jdPlek, gezet in App.jsx) plus 'scherm.tabblad' als het scherm
// zijn tabblad via startTab(scherm, ...) leest.
export const naastDoel = (scherm, k) => { const p = (typeof window !== 'undefined' && window.__jdPlek) || ''; if (!p) return undefined; return scherm ? `${p}:${scherm}.${k}` : p; };
const NAAST_TIP = 'Ctrl+klik of middenklik: in een nieuw venster';
export function Tabs({ tabs, value, onChange, naast, scherm }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([k, l, I]) => (
        <button key={k} role="tab" className={value === k ? 'on' : ''} onClick={() => onChange(k)} data-naast={naast ? naast(k) : naastDoel(scherm, k)} title={NAAST_TIP}>{I && <I size={15} />}{l}</button>
      ))}
    </div>
  );
}

// Tabbladen in groepen (startscherm): kleine groepsnaam boven de tabbladen, groepen gescheiden door een lijn
export function GroepTabs({ groepen, value, onChange, naast }) {
  const zicht = groepen.filter(([, t]) => t.length);
  if (zicht.length < 2) return <Tabs tabs={zicht.flatMap(([, t]) => t)} value={value} onChange={onChange} naast={naast} />;
  return (
    <div className="gtabs" role="tablist">
      {zicht.map(([g, tabs]) => (
        <div key={g} className="gtab-groep">
          <div className="gtab-naam">{g}</div>
          <div className="gtab-rij">{tabs.map(([k, l, I]) => (
            <button key={k} role="tab" className={value === k ? 'on' : ''} onClick={() => onChange(k)} data-naast={naast ? naast(k) : undefined} title={NAAST_TIP}>{I && <I size={15} />}{l}</button>))}</div>
        </div>))}
    </div>);
}

/** Navigatie tussen de onderdelen van een scherm (bijv. Meldingen / Analyse): een donkere balk, duidelijk anders dan de witte
 *  filterknoppen eronder. items: [[sleutel, label, Icon, teller?, uitleg?]]. `los` = in een eigen rij die uitlijnt met de inhoud
 *  (voor schermen waar de balk boven de pagina staat, zoals Facturatie en Sales). */
export function SubNav({ items, value, onChange, los, extra, style }) {
  const balk = (
    <nav className="subnav" role="tablist" style={los ? undefined : style}>
      {items.filter(Boolean).map(([k, l, I, n, t]) => (
        <button key={k} type="button" role="tab" aria-selected={value === k} className={value === k ? 'on' : ''} onClick={() => onChange(k)} title={t || undefined}>
          {I && <I size={15} />}<span>{l}</span>{n ? <em>{n}</em> : null}</button>))}
      {extra && <span className="subnav-extra">{extra}</span>}
    </nav>);
  return los ? <div className="subnav-wrap" style={style}>{balk}</div> : balk;
}

/** v2.157: Vernieuwen zonder dat de lijst verdwijnt: de oude gegevens blijven staan, het icoon draait tot het klaar is. */
export function Vernieuw({ onClick, s: klein, label = 'Vernieuwen', title }) {
  const [bezig, setBezig] = useState(false);
  const klik = async () => {
    if (bezig) return;
    setBezig(true);
    const min = new Promise((r) => setTimeout(r, 600));
    try { await Promise.all([Promise.resolve(onClick && onClick()).catch(() => {}), min]); } finally { setBezig(false); }
  };
  return <Btn s={klein} icon={RefreshCw} onClick={klik} disabled={bezig} v={bezig ? 'draait' : ''} title={title || 'Opnieuw ophalen; je houdt de huidige lijst in beeld'}>{bezig ? 'Bijwerken...' : label}</Btn>;
}

/** v2.158: minder knoppen tegelijk: de belangrijkste acties blijven zichtbaar, de rest staat onder 'Meer'.
 *  items = [{ icon, label, onClick, title, v: 'd' (rood), hidden, disabled }]; s = klein; label = tekst van de knop;
 *  disabled = het hele menu even niet (bijv. niets geselecteerd of een opdracht loopt). */
// v2.161: past het menu rechts uitgelijnd niet binnen het vlak waarin de knop staat (zijpaneel, venster met scroll), dan links uitlijnen.
function naarRechts(el) {
  const r = el.getBoundingClientRect();
  let rand = 0;
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const o = getComputedStyle(p);
    if (/(auto|scroll|hidden|clip)/.test(o.overflowX + o.overflowY)) { rand = p.getBoundingClientRect().left; break; }
  }
  return r.right - rand < 250;
}

// Een uitklapmenu onderin het scherm: het schuivende vak net genoeg meeschuiven, zodat alle keuzes te zien zijn (als ref op het menu zetten)
export const menuInBeeld = (el) => {
  for (let p = el?.parentElement; p && p !== document.body; p = p.parentElement) {
    if (!/(auto|scroll)/.test(getComputedStyle(p).overflowY)) continue;
    const over = el.getBoundingClientRect().bottom + 8 - Math.min(p.getBoundingClientRect().bottom, window.innerHeight);
    if (over > 0) p.scrollTop += over;
    return;
  }
};

export function MeerMenu({ items, s: klein = true, label = 'Meer', title = 'Meer acties', disabled }) {
  const [open, setOpen] = useState(false);
  const [links, setLinks] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const weg = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); } };
    const dicht = () => setOpen(false);
    document.addEventListener('mousedown', weg);
    document.addEventListener('keydown', esc, true);
    ['jd-ticket', 'jd-taak', 'jd-bedrijf', 'jd-start'].forEach((n) => window.addEventListener(n, dicht));
    return () => { document.removeEventListener('mousedown', weg); document.removeEventListener('keydown', esc, true); ['jd-ticket', 'jd-taak', 'jd-bedrijf', 'jd-start'].forEach((n) => window.removeEventListener(n, dicht)); };
  }, [open]);
  const lijst = (items || []).filter((x) => x && !x.hidden);
  if (!lijst.length) return null;
  return (
    <span className="meer-knop" ref={ref} onClick={(e) => e.stopPropagation()}>
      <Btn s={klein} icon={MoreHorizontal} disabled={disabled} aria-haspopup="menu" aria-expanded={open} title={title}
        onClick={() => { setLinks(!!ref.current && naarRechts(ref.current)); setOpen(!open); }}>{label}</Btn>
      {open && (
        <div ref={menuInBeeld} className={`meer-menu${links ? ' links' : ''}`} role="menu">
          {lijst.map(({ icon: I, label: l, onClick, title: t, v, disabled: uit }) => (
            <button key={l} type="button" role="menuitem" disabled={uit} className={v === 'd' ? 'd' : undefined} title={t}
              onClick={() => { setOpen(false); if (onClick) onClick(); }}>{I && <I size={16} />}<span>{l}</span></button>))}
        </div>)}
    </span>);
}

/** v2.157: lege staat met uitleg en een vervolgstap (in plaats van alleen 'Geen ...').
 *  titel = wat er aan de hand is, uitleg = waarom / wat je kunt doen, children = knoppen. klein = in een lijst of kaart. */
export function Leeg({ icon: I = Inbox, titel, uitleg, children, klein, style }) {
  return (
    <div className={`leeg-staat${klein ? ' klein' : ''}`} style={style}>
      {I && <span className="ls-ic"><I size={klein ? 18 : 22} /></span>}
      <div className="ls-tx"><b>{titel}</b>{uitleg && <p>{uitleg}</p>}{children && <div className="ls-act">{children}</div>}</div>
    </div>);
}

export const Loading = ({ text = 'Laden...' }) => <div className="loading"><span className="spin" />{text}</div>;

// Lange lijsten: maximaal zoveel rijen tekenen (duizenden DOM-elementen maken het scherm traag)
export const MAX_RIJEN = 250;
export const Meer = ({ totaal }) => (totaal > MAX_RIJEN
  ? <div className="meer">Toont {MAX_RIJEN} van {totaal}. Typ in het zoekveld om te verfijnen.</div> : null);

// Vinkje 'Alles selecteren' voor een lijst: ids = wat nu zichtbaar/selecteerbaar is; houdt de rest van de keuze vast.
export function AllesVink({ ids, value, onChange, label = 'Alles selecteren', style }) {
  const ref = useRef(null);
  const aan = ids.filter((i) => value.includes(i)).length;
  useEffect(() => { if (ref.current) ref.current.indeterminate = aan > 0 && aan < ids.length; }, [aan, ids.length]);
  // v2.77.1: bulkbalk altijd in beeld (afspraak): de rij met dit vinkje en de bulkknoppen wordt plakkend zodra er iets gekozen is.
  // Niet als die rij zelf de lijst bevat (bijv. een keuzelijst in een venster) of een tabelkop is (die wordt als geheel plakkend).
  useEffect(() => {
    const p = ref.current?.closest('label')?.parentElement;
    if (!p) return undefined;
    const th = p.closest('th');
    const doel = th ? th.closest('tr') : (p.querySelector('table, ul, .li, .list, .card') ? null : p);
    if (!doel) return undefined;
    doel.classList.toggle(th ? 'bulkrij-th' : 'bulkrij', aan > 0);
    return () => doel.classList.remove('bulkrij', 'bulkrij-th');
  }, [aan]);
  if (ids.length < 2) return null;
  return (
    <label className="allesvink" style={style} title={label ? undefined : `Alles selecteren${aan > 0 ? ` (${aan} van ${ids.length} gekozen)` : ''}`}>
      <input ref={ref} type="checkbox" aria-label={label ? undefined : 'Alles selecteren'} checked={aan === ids.length}
        onChange={(e) => onChange(e.target.checked ? [...new Set([...value, ...ids])] : value.filter((v) => !ids.includes(v)))} />
      {label}{!!label && aan > 0 && <span className="hint" style={{ margin: 0 }}>({aan} van {ids.length})</span>}
    </label>);
}

// Lijst met vinkjes en zoekveld. items: [{v, l, s}]
export function CheckList({ items, value, onChange, height = 240, placeholder = 'Zoeken...' }) {
  const [q, setQ] = useState('');
  const shown = useFilter(items, q, (i) => [i.l, i.s]);
  const sel = new Set(value);
  const toggle = (v, on) => { const n = new Set(sel); on ? n.add(v) : n.delete(v); onChange([...n]); };
  return (
    <div>
      <SearchBox value={q} onChange={setQ} placeholder={placeholder} />
      <AllesVink ids={shown.slice(0, MAX_RIJEN).map((i) => i.v)} value={value} onChange={onChange} label={q ? 'Alle gevonden selecteren' : 'Alles selecteren'} />
      <div className="list" style={{ maxHeight: height }}>
        {shown.slice(0, MAX_RIJEN).map((i) => (
          <label key={i.v} className="li">
            <input type="checkbox" checked={sel.has(i.v)} onChange={(e) => toggle(i.v, e.target.checked)} />
            <span className="m"><b>{i.l}</b>{i.s && <small>{i.s}</small>}</span>
          </label>
        ))}
        {!shown.length && <div className="li empty">Niets gevonden</div>}
        <Meer totaal={shown.length} />
      </div>
      <div className="count">{value.length ? `${value.length} geselecteerd` : `${items.length} beschikbaar`}</div>
    </div>
  );
}

// Zoekbare keuzelijst (voor groep of gebruiker kiezen)
export function Picker({ items, onPick, placeholder = 'Zoek...', height = 220, render }) {
  const [q, setQ] = useState('');
  const shown = useFilter(items, q, (i) => [i.l, i.s]);
  return (
    <div>
      <SearchBox value={q} onChange={setQ} placeholder={placeholder} />
      <div className="list" style={{ maxHeight: height }}>
        {shown.slice(0, 300).map((i) => (
          <div key={i.v} className="li" onClick={() => onPick(i)}>
            {render ? render(i) : <span className="m"><b>{i.l}</b>{i.s && <small>{i.s}</small>}</span>}
          </div>
        ))}
        {!shown.length && <div className="li empty">Niets gevonden</div>}
      </div>
    </div>
  );
}

const KLEUREN = ['#1b7ea9', '#003f6b', '#0a86b8', '#2c7a5b', '#7b4fa3', '#a8563a', '#3b5998', '#00838f', '#5d6b7a', '#9c6b00'];
export function kleur(s) {
  let h = 0;
  for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return KLEUREN[h % KLEUREN.length];
}
export const initialen = (n) => String(n || '?').replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
export const Avatar = ({ name, sq, size = 42 }) => (
  <span className={cx('avatar', sq && 'sq')} style={{ background: kleur(name), width: size, height: size, fontSize: size * 0.36 }}>{initialen(name)}</span>
);

export const dt = (s) => {
  if (!s || /^0001/.test(s)) return '-';
  const d = new Date(s);
  return isNaN(d) ? s : d.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
};
export const datum = (s) => {
  if (!s) return '-';
  const d = new Date(s);
  return isNaN(d) ? s : d.toLocaleDateString('nl-NL', { day: 'numeric', month: 'short', year: 'numeric' });
};

export function csv(naam, rows) {
  const b = new Blob(['﻿' + rows.map((r) => r.map((c) => '"' + String(c ?? '').replace(/"/g, '""') + '"').join(';')).join('\r\n')], { type: 'text/csv' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(b);
  a.download = naam;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

export function genPw() {
  const sets = ['abcdefghijkmnopqrstuvwxyz', 'ABCDEFGHJKLMNPQRSTUVWXYZ', '23456789', '!@#$%&*?'];
  const all = sets.join('');
  const r = (n) => { const a = new Uint32Array(1); crypto.getRandomValues(a); return a[0] % n; };
  const p = sets.map((s) => s[r(s.length)]);
  while (p.length < 16) p.push(all[r(all.length)]);
  for (let i = p.length - 1; i > 0; i--) { const j = r(i + 1); [p[i], p[j]] = [p[j], p[i]]; }
  return p.join('');
}

export const normAlias = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, '').replace(/[^a-z0-9-]/g, '');

// Dashboard past in één scherm: zet --db-max op het raster = de hoogte die er per rij kaarten overblijft tot onderaan het venster.
// De lijsten scrollen dan binnen hun kaart en de pagina zelf hoeft niet te scrollen.
export function useVulHoogte() {
  const [el, ref] = useState(null);   // callback-ref: het raster verschijnt pas na het laden
  useEffect(() => {
    if (!el) return undefined;
    let raf = 0;
    const meet = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (!el.isConnected) return;
        const box = el.getBoundingClientRect();
        const kols = Math.max(1, getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length);
        const rijen = Math.max(1, Math.ceil(el.children.length / kols));
        // scrollende ouder (inhoud onder de bovenbalk): alles wat onder het raster staat (bijv. padding) gaat er ook af
        let bak = el.parentElement;
        while (bak && bak !== document.body && !/(auto|scroll)/.test(getComputedStyle(bak).overflowY)) bak = bak.parentElement;
        const bb = bak && bak !== document.body ? bak.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
        let onder = Math.max(0, ...[...el.children].map((k) => parseFloat(getComputedStyle(k).marginBottom) || 0)) + (parseFloat(getComputedStyle(el).marginBottom) || 0);   // marges + padding/rand onderaan van alle ouders tot en met de scrollende bak
        for (let x = el.parentElement; x && x !== document.body; x = x.parentElement) {
          const cs = getComputedStyle(x);
          onder += (parseFloat(cs.paddingBottom) || 0) + (parseFloat(cs.borderBottomWidth) || 0);
          if (x === bak) break;
        }
        const rest = Math.min(window.innerHeight, bb.bottom) - box.top - onder - 4 - 14 * (rijen - 1);
        el.style.setProperty('--db-max', `${Math.max(220, Math.floor(rest / rijen))}px`);
      });
    };
    meet();
    const ro = new ResizeObserver(meet);
    ro.observe(el);
    if (el.parentElement) ro.observe(el.parentElement);
    const mo = new MutationObserver(meet);
    mo.observe(el, { childList: true });
    window.addEventListener('resize', meet);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); mo.disconnect(); window.removeEventListener('resize', meet); };
  }, [el]);
  return ref;
}

// Tijd altijd 24 uur (uu:mm). Het systeemveld <input type="time"> volgt de taal van de computer en toont op Engelse Macs 12:00 PM.
// Typen mag vrij (930, 9.30, 9:30, 13); bij verlaten wordt het uu:mm. onChange krijgt alleen geldige tijden.
const _uuMm = (s) => {
  const t = String(s || '').trim().replace(/[.,h ]/g, ':');
  let m = t.match(/^(\d{1,2}):(\d{1,2})$/) || t.match(/^(\d{1,2})$/);
  if (!m && /^\d{3,4}$/.test(t)) m = [t, t.slice(0, -2), t.slice(-2)];
  if (!m) return null;
  const u = +m[1], mi = +(m[2] || 0);
  if (u > 23 || mi > 59) return null;
  return `${String(u).padStart(2, '0')}:${String(mi).padStart(2, '0')}`;
};
const KWARTIEREN = Array.from({ length: 96 }, (_, i) => `${String(Math.floor(i / 4)).padStart(2, '0')}:${String((i % 4) * 15).padStart(2, '0')}`);
export function Tijd({ value, onChange, style, kwartier = true, ...p }) {
  const [tekst, setTekst] = useState(value || '');
  const lijst = `tijden-${useId().replace(/:/g, '')}`;
  useEffect(() => { setTekst(value || ''); }, [value]);
  return (<>
    <input type="text" inputMode="numeric" placeholder="uu:mm" maxLength={5} value={tekst} list={kwartier ? lijst : undefined} style={{ width: 90, ...style }} {...p}
      onChange={(e) => { setTekst(e.target.value); const v = _uuMm(e.target.value); if (v && /^\d{1,2}[:.]\d{2}$/.test(e.target.value.trim())) onChange?.({ target: { value: v } }); }}
      onBlur={(e) => { const v = _uuMm(tekst); if (v) { setTekst(v); if (v !== value) onChange?.({ target: { value: v } }); } else setTekst(value || ''); p.onBlur?.(e); }} />
    {kwartier && <datalist id={lijst}>{KWARTIEREN.map((k) => <option key={k} value={k} />)}</datalist>}
  </>);
}
