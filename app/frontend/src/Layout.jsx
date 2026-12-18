// Hoofdindeling van de app (v2.104): verticale zijbalk links (menugroepen als accordion, in te klappen tot iconen met fly-out),
// compacte bovenbalk (zoeken, snelknoppen, meldingen, profielmenu) en de inhoud rechts met kruimelpad.
// Voorkeuren (ingeklapt, geopende groep) staan lokaal in voorkeuren.json (prefs.ui): localStorage is na een herstart leeg.
// Ctrl+klik / middenklik op een menu-item opent het onderdeel in een nieuw venster (data-naast, api.js).
import { Component, useEffect, useRef, useState } from 'react';
import { Activity, AlertTriangle, ArrowLeft, BarChart3, Briefcase, ChevronDown, ChevronRight, History, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Receipt, RefreshCw, Settings2, ShieldCheck, Users, X } from 'lucide-react';
import logo from './assets/logo-wit.png';   // wit/cyaan logo voor de navy zijbalk
import { act, api } from './api.js';

const NAAST_TIP = 'Ctrl+klik of middenklik: in een nieuw venster';
export const GROEP_ICOON = { 'Mijn werk': Briefcase, Werk: Briefcase, Klanten: Users, Bewaking: Activity, Beveiliging: ShieldCheck, Commercieel: BarChart3, Beheer: Settings2, Administratie: Receipt };

// ---------------------------------------------------------------- voorkeuren
let _prefs = null;
const _luisteraars = new Set();
export function zetPrefs(p) {
  _prefs = { ..._prefs, ...p };
  _luisteraars.forEach((f) => f(_prefs));
  try { localStorage.setItem('sb.prefs', JSON.stringify(_prefs)); } catch { /* geen opslag */ }
  act('prefs.ui.set', p, { quiet: true, nobusy: true });
}
export function usePrefs() {
  const [p, setP] = useState(() => {
    if (!_prefs) { try { _prefs = JSON.parse(localStorage.getItem('sb.prefs') || '{}'); } catch { _prefs = {}; } }
    return _prefs;
  });
  useEffect(() => {
    _luisteraars.add(setP);
    if (!_prefs.__geladen) {
      _prefs.__geladen = true;
      api('prefs.ui', {}, { quiet: true }).then((x) => { if (x && x.ui) { _prefs = { ..._prefs, ...x.ui }; _luisteraars.forEach((f) => f(_prefs)); } }).catch(() => {});
    }
    return () => _luisteraars.delete(setP);
  }, []);
  return p;
}

function useBreedte() {
  const [w, setW] = useState(() => window.innerWidth);
  useEffect(() => { const f = () => setW(window.innerWidth); addEventListener('resize', f); return () => removeEventListener('resize', f); }, []);
  return w;
}
export const MOBIEL = 768;
export const TABLET = 1024;

// ---------------------------------------------------------------- zijbalk
export function SidebarItem({ k, label, icon: I, actief, onKies, naast }) {
  return (
    <button type="button" className={`sb-item${actief ? ' on' : ''}`} onClick={() => onKies(k)} data-naast={naast ? naast(k) : undefined} title={NAAST_TIP}
      aria-current={actief ? 'page' : undefined}>
      {I && <I size={17} />}<span>{label}</span>
    </button>);
}

export function SidebarGroup({ naam, items, open, onToggle, actief, onKies, naast }) {
  const I = GROEP_ICOON[naam] || Briefcase;
  const heeft = items.some(([k]) => k === actief);
  return (
    <div className={`sb-groep${open ? ' open' : ''}${heeft ? ' heeft' : ''}`}>
      <button type="button" className="sb-kop" onClick={onToggle} aria-expanded={open}>
        <I size={18} /><span>{naam}</span><ChevronDown size={16} className="sb-chev" />
      </button>
      <div className="sb-lade" {...(open ? {} : { inert: '' })}><div>
        {items.map(([k, l, Ic]) => <SidebarItem key={k} k={k} label={l} icon={Ic} actief={k === actief} onKies={onKies} naast={naast} />)}
      </div></div>
    </div>);
}

// Ingeklapt: een icoon per groep; aanwijzen of klikken = fly-out met de onderdelen
function CompactGroep({ naam, items, actief, onKies, naast }) {
  const I = GROEP_ICOON[naam] || Briefcase;
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState(0);
  const ref = useRef(null);
  const t = useRef(0);
  const toon = () => { clearTimeout(t.current); if (ref.current) setPos(ref.current.getBoundingClientRect().top); setOpen(true); };
  const verberg = () => { clearTimeout(t.current); t.current = setTimeout(() => setOpen(false), 160); };
  const heeft = items.some(([k]) => k === actief);
  return (
    <div className="sb-cgroep" ref={ref} onMouseEnter={toon} onMouseLeave={verberg}>
      <button type="button" className={`sb-cknop${heeft ? ' on' : ''}`} onClick={() => (open ? setOpen(false) : toon())} aria-label={naam} aria-expanded={open}><I size={19} /></button>
      {open && (
        <div className="sb-fly" style={{ top: Math.min(pos, window.innerHeight - 60 - items.length * 38) }} onMouseEnter={toon} onMouseLeave={verberg}>
          <div className="sb-fly-kop">{naam}</div>
          {items.map(([k, l, Ic]) => <SidebarItem key={k} k={k} label={l} icon={Ic} actief={k === actief} onKies={(x) => { setOpen(false); onKies(x); }} naast={naast} />)}
        </div>)}
    </div>);
}

export function SidebarToggle({ compact, onClick }) {
  return (
    <button type="button" className="sb-toggle" onClick={onClick} title={compact ? 'Menu uitklappen' : 'Menu inklappen'} aria-label={compact ? 'Menu uitklappen' : 'Menu inklappen'}>
      {compact ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
    </button>);
}

// groepen: [[naam, [[key, label, Icon], ...]], ...] (al gefilterd op rechten); actief = key van het open onderdeel
export function Sidebar({ groepen, actief, onKies, onHome, naast, compact, onToggle, mobiel, onSluit, voet }) {
  const p = usePrefs();
  const zicht = groepen.filter(([, t]) => t.length);
  const groepVan = (k) => (zicht.find(([, t]) => t.some(([x]) => x === k)) || [])[0];
  const [open, setOpen] = useState(() => p.groep || groepVan(actief) || (zicht[0] || [])[0]);
  useEffect(() => { const g = groepVan(actief); if (g) setOpen(g); }, [actief]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (open && open !== p.groep) zetPrefs({ groep: open }); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = (k) => { onKies(k); if (mobiel) onSluit(); };
  return (
    <aside className={`sidebar${compact ? ' compact' : ''}${mobiel ? ' mobiel' : ''}`} aria-label="Hoofdmenu">
      <div className="sb-top">
        <button type="button" className="sb-logo" onClick={() => { onHome(); if (mobiel) onSluit(); }} title="Naar het startscherm"><img src={logo} alt="Justdata" /></button>
        {mobiel ? <button type="button" className="sb-toggle" onClick={onSluit} aria-label="Menu sluiten"><X size={18} /></button>
          : !compact && <SidebarToggle compact={compact} onClick={onToggle} />}
      </div>
      {compact && !mobiel && <div className="sb-toggle-rij"><SidebarToggle compact={compact} onClick={onToggle} /></div>}
      <nav className="sb-nav">
        {zicht.map(([g, items]) => (compact
          ? <CompactGroep key={g} naam={g} items={items} actief={actief} onKies={kies} naast={naast} />
          : <SidebarGroup key={g} naam={g} items={items} open={open === g} onToggle={() => setOpen(open === g ? '' : g)} actief={actief} onKies={kies} naast={naast} />))}
      </nav>
      {!compact && voet && <div className="sb-voet">{voet}</div>}
    </aside>);
}

// ---------------------------------------------------------------- bovenbalk
export function UserMenu({ user, versie, onAct, onLogout, onRefresh }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const weg = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    addEventListener('mousedown', weg); addEventListener('keydown', esc);
    return () => { removeEventListener('mousedown', weg); removeEventListener('keydown', esc); };
  }, [open]);
  if (!user) return null;
  const init = String(user.name || user.upn || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
  const doe = (f) => () => { setOpen(false); f(); };
  return (
    <div className="um" ref={ref}>
      <button type="button" className="um-knop" onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open} title={`${user.name || ''} · ${user.upn || ''}`}>
        <span className="um-av">{init}</span><ChevronDown size={14} />
      </button>
      {open && (
        <div className="um-menu" role="menu">
          <div className="um-wie"><b>{user.name}</b><span>{user.upn}</span></div>
          {onAct && <button type="button" role="menuitem" onClick={doe(onAct)}><History size={15} />Activiteit in deze sessie</button>}
          <button type="button" role="menuitem" onClick={doe(onRefresh)}><RefreshCw size={15} />Vernieuwen<kbd>Ctrl R</kbd></button>
          <button type="button" role="menuitem" className="um-uit" onClick={doe(onLogout)}><LogOut size={15} />Afmelden</button>
          <div className="um-voet"><ShieldCheck size={13} />Bij afsluiten word je automatisch afgemeld.{versie ? ` Versie ${versie}` : ''}</div>
        </div>)}
    </div>);
}

export function Topbar({ mobiel, onMenu, zoek, midden, rechts, user, versie, onAct, onLogout, onRefresh }) {
  return (
    <header className="tbar">
      {mobiel && <button type="button" className="tbar-ham" onClick={onMenu} aria-label="Menu openen"><Menu size={20} /></button>}
      {zoek}
      {midden}
      <div className="spacer" />
      <div className="tbar-rechts">{rechts}</div>
      <UserMenu user={user} versie={versie} onAct={onAct} onLogout={onLogout} onRefresh={onRefresh} />
    </header>);
}

// kruimelpad: [{label, onClick?}]
// Terug naar het vorige scherm (v2.124): de app onthoudt welke schermen je opende (window.__jdTerug, gezet in App.jsx).
// Ook met Alt+pijl links en de terugknop van de muis.
export function TerugKnop() {
  const [kan, setKan] = useState(() => !!(typeof window !== 'undefined' && window.__jdKanTerug));
  useEffect(() => {
    const f = (e) => setKan(!!e.detail);
    window.addEventListener('jd-kan-terug', f);
    return () => window.removeEventListener('jd-kan-terug', f);
  }, []);
  return (
    <button type="button" className="bc-terug" disabled={!kan} onClick={() => window.__jdTerug && window.__jdTerug()}
      title={kan ? 'Terug naar het vorige scherm (Alt+pijl links)' : 'Nog geen vorig scherm'}><ArrowLeft size={14} />Terug</button>);
}

export function Breadcrumbs({ pad }) {
  if (!pad || !pad.length) return null;
  return (
    <nav className="bc" aria-label="Kruimelpad">
      <TerugKnop />
      {pad.map((x, i) => (
        <span key={i} className="bc-stap">
          {i > 0 && <ChevronRight size={13} className="bc-sep" />}
          {x.onClick && i < pad.length - 1 ? <button type="button" onClick={x.onClick}>{x.label}</button> : <span className={i === pad.length - 1 ? 'bc-nu' : ''}>{x.label}</span>}
        </span>))}
    </nav>);
}

// Mobiel: zijbalk als uitschuifmenu met een donkere achtergrond
export function MobileNavigation({ open, onSluit, children }) {
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === 'Escape') onSluit(); };
    addEventListener('keydown', esc);
    return () => removeEventListener('keydown', esc);
  }, [open, onSluit]);
  return (
    <div className={`mnav${open ? ' open' : ''}`} aria-hidden={!open}>
      <div className="mnav-bg" onClick={onSluit} />
      <div className="mnav-lade">{children}</div>
    </div>);
}

// ---------------------------------------------------------------- foutgrens
// Een fout in één scherm mag nooit de hele app (zijbalk, bovenbalk) wit maken. `sleutel` = scherm: wisselen zet hem terug.
// v2.161.14: een schermbestand dat niet geladen kon worden (laadfout) blijft in de browser mislukt; alleen de pagina herladen helpt.
const LAADFOUT = /dynamically imported module|importing a module script failed|unable to preload css/i;
export const isLaadfout = (f) => LAADFOUT.test(String(f && f.message || f || ''));
export function herladen() {
  try { sessionStorage.setItem('jd.herladen', String(Date.now())); } catch { /* niets */ }
  window.location.reload();
}
const netHerladen = () => { try { return Date.now() - Number(sessionStorage.getItem('jd.herladen') || 0) < 120000; } catch { return true; } };
export class Foutgrens extends Component {
  constructor(p) { super(p); this.state = { fout: null, sleutel: p.sleutel }; }
  static getDerivedStateFromError(fout) { return { fout }; }
  static getDerivedStateFromProps(p, s) { return p.sleutel !== s.sleutel ? { fout: null, sleutel: p.sleutel } : null; }
  componentDidCatch(fout, info) {
    try { act('prefs.fout', { tekst: `Schermfout (${this.props.sleutel || '?'}): ${String(fout && fout.message || fout)} ${String(info && info.componentStack || '').slice(0, 600)}` }, { quiet: true, nobusy: true }); } catch { /* niets */ }
    if (isLaadfout(fout) && !netHerladen()) setTimeout(herladen, 800);   // eenmaal vanzelf herladen
  }
  render() {
    if (!this.state.fout) return this.props.children;
    const laad = isLaadfout(this.state.fout);
    return (
      <div className="foutgrens" role="alert">
        <AlertTriangle size={22} />
        <div><b>{laad ? 'Dit scherm kon niet worden geladen' : 'Dit scherm kon niet worden getoond'}</b>
          <span>{laad ? (netHerladen() ? 'De app is net herladen en het lukt nog niet. Klik op Opnieuw laden; helpt dat niet, sluit de app dan en start hem opnieuw. Er is niets verloren gegaan.'
            : 'De app laadt de pagina opnieuw; je bent daarna nog aangemeld en er is niets verloren gegaan.')
            : String(this.state.fout && this.state.fout.message || this.state.fout)}</span>
          <button type="button" className="btn" onClick={() => (laad ? herladen() : this.setState({ fout: null }))}>{laad ? 'Opnieuw laden' : 'Opnieuw proberen'}</button></div>
      </div>);
  }
}

// ---------------------------------------------------------------- geheel
// sidebarProps: alles voor <Sidebar> behalve compact/mobiel; topbarProps: alles voor <Topbar> behalve mobiel/onMenu
export function AppLayout({ sidebarProps, topbarProps, strips, children, binnenKlant }) {
  const p = usePrefs();
  const w = useBreedte();
  const mobiel = w < MOBIEL;
  // v2.156: bij een geopende klant heeft het klantmenu (Gebruikers, Licenties, ...) de ruimte nodig: dan is het hoofdmenu
  // standaard ingeklapt (eigen voorkeur compactKlant, apart van het startscherm), zodat er geen twee brede menu's naast elkaar staan.
  const sleutel = binnenKlant ? 'compactKlant' : 'compact';
  const keuze = p[sleutel];
  const compact = !mobiel && (keuze === true || (keuze == null && (binnenKlant || w < TABLET)));   // tablet: standaard compact, tenzij zelf uitgeklapt
  const [menu, setMenu] = useState(false);
  useEffect(() => { if (!mobiel) setMenu(false); }, [mobiel]);
  const sb = (m) => <Sidebar {...sidebarProps} compact={m ? false : compact} mobiel={m} onSluit={() => setMenu(false)} onToggle={() => zetPrefs({ [sleutel]: !compact })} />;
  return (
    <div className={`applayout${compact ? ' sb-compact' : ''}${mobiel ? ' is-mobiel' : ''}`}>
      {!mobiel && sb(false)}
      {mobiel && <MobileNavigation open={menu} onSluit={() => setMenu(false)}>{sb(true)}</MobileNavigation>}
      <div className="shell">
        <Topbar {...topbarProps} mobiel={mobiel} onMenu={() => setMenu(true)} />
        {strips}
        {children}
      </div>
    </div>);
}
