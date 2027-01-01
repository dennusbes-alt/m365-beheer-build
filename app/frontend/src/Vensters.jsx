// Lichte hosts voor het ticket- en bedrijfsvenster: de vensters zelf (met alle acties) worden pas geladen als je er een opent,
// zodat de app snel start. Openen: openTicket(id) / openBedrijf(id) (events 'jd-ticket' / 'jd-bedrijf').
import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { act } from './api.js';
import { actiefSleutel, klokActie, klokBijSluiten } from './Klok.jsx';
import { ask } from './overlays.jsx';
import { SquareTerminal, AppWindow, BriefcaseBusiness, Building2, Copy, Maximize2, Minus, PanelLeft, PanelRight, Ticket, X } from 'lucide-react';
import { Loading } from './ui.jsx';
import { zetVenster } from './verversen.js';

const TicketVenster = lazy(() => import('./TicketVenster.jsx'));
const TaakVenster = lazy(() => import('./TaakVenster.jsx'));
const ConsoleVenster = lazy(() => import('./ConsoleVenster.jsx'));
const BedrijfVenster = lazy(() => import('./Bedrijven.jsx').then((m) => ({ default: m.BedrijfVenster })));
export const vensterVooraf = () => { import('./TicketVenster.jsx'); import('./Bedrijven.jsx'); };

const Wacht = () => <div className="tv"><div className="tv-body"><Loading text="Openen..." /></div></div>;

// Tickets, projecttaken en klantkaarten als vensters (v2.76): elk venster heeft een eigen vensterbalk met
//  - links / rechts (half scherm, zo zet je twee vensters of een venster en de app naast elkaar),
//  - zwevend (verslepen aan de balk, bijschalen aan de hoek), maximaliseren (dubbelklik op de balk), minimaliseren (Esc),
//  - in een nieuw venster van de app (Ctrl+klik of middenklik doet dat overal) en sluiten.
// Geminimaliseerde vensters staan onderin (klik = terug). Naar een ander onderdeel gaan (Microsoft 365, Datto, EDR, ...) minimaliseert
// alleen gemaximaliseerde vensters: wat naast de app staat blijft staan. Het venster op de voorgrond telt voor de timer.
const MAX_VENSTERS = 8;
const ZICHTBAAR = (v) => v.stand !== 'min';
const icoon = (soort, n = 13) => (soort === 'console' ? <SquareTerminal size={n} /> : soort === 'ticket' ? <Ticket size={n} /> : soort === 'bedrijf' ? <Building2 size={n} /> : <BriefcaseBusiness size={n} />);
const naam = (v) => v.label || (v.soort === 'ticket' ? 'Ticket' : v.soort === 'bedrijf' ? 'Klant' : 'Projecttaak');
const doelVan = (v) => (v.soort === 'taak' ? `taak:${v.projectId}:${v.taskId}` : `${v.soort}:${v.id}${v.tab ? `:${v.tab}` : ''}`);
// Nieuw venster: staat er al een links (of rechts), dan komt dit ernaast; anders gemaximaliseerd
function beginStand(l) {
  const z = l.filter(ZICHTBAAR);
  if (z.some((v) => v.stand === 'links') && !z.some((v) => v.stand === 'rechts')) return 'rechts';
  if (z.some((v) => v.stand === 'rechts') && !z.some((v) => v.stand === 'links')) return 'links';
  return 'max';
}
function beginVrij(n) {   // zwevend: midden in beeld, iets verspringend per venster
  const w = Math.min(1100, Math.round(window.innerWidth * 0.62)); const h = Math.min(900, Math.round(window.innerHeight * 0.8));
  const d = (n % 5) * 28;
  return { x: Math.max(8, Math.round((window.innerWidth - w) / 2) + d), y: Math.max(8, Math.round((window.innerHeight - h) / 2) + d), w, h };
}

function Frame({ v, voor, z, onFocus, onStand, onGeo, onMin, onClose, children }) {
  const g = v.g || beginVrij(0);
  const sleep = (e, soort) => {   // verslepen (balk) of bijschalen (hoek) in de zwevende stand
    if (e.button !== 0) return;
    if (soort === 'move' && e.target.closest('button')) return;
    if (v.stand !== 'vrij') { if (soort === 'move') return; }
    e.preventDefault();
    const sx = e.clientX; const sy = e.clientY; const b = { ...g };
    const mv = (m) => {
      const dx = m.clientX - sx; const dy = m.clientY - sy;
      if (soort === 'move') onGeo({ ...b, x: Math.min(window.innerWidth - 120, Math.max(-b.w + 160, b.x + dx)), y: Math.min(window.innerHeight - 40, Math.max(0, b.y + dy)) });
      else onGeo({ ...b, w: Math.max(420, b.w + dx), h: Math.max(320, b.h + dy) });
    };
    const op = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', op); document.body.classList.remove('vf-sleept'); };
    document.body.classList.add('vf-sleept');
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', op);
  };
  const stijl = v.stand === 'vrij' ? { left: g.x, top: g.y, width: g.w, height: g.h, zIndex: z } : { zIndex: z };
  const K = ({ s, I, t }) => <button type="button" className={v.stand === s ? 'on' : ''} onClick={() => onStand(s)} title={t}><I size={14} /></button>;
  return (
    <div data-soort={v.soort} className={`vframe ${v.stand}${voor ? ' voor' : ''}`} style={stijl} onPointerDownCapture={onFocus}>
      <div className="vf-balk" onPointerDown={(e) => sleep(e, 'move')} onDoubleClick={(e) => { if (!e.target.closest('button')) onStand(v.stand === 'max' ? (v.vorige && v.vorige !== 'max' && v.vorige !== 'min' ? v.vorige : 'vrij') : 'max'); }}
        title={v.stand === 'vrij' ? 'Verslepen om te verplaatsen; dubbelklik = maximaliseren' : 'Dubbelklik = maximaliseren / terugzetten'}>
        <span className="vf-titel">{icoon(v.soort)}<span>{naam(v)}</span></span>
        <span className="vf-knoppen">
          <K s="links" I={PanelLeft} t="Links in beeld (half scherm): zet er een ander venster of de app naast" />
          <K s="rechts" I={PanelRight} t="Rechts in beeld (half scherm)" />
          <K s="vrij" I={Copy} t="Zwevend venster: verslepen aan deze balk, bijschalen aan de hoek rechtsonder" />
          <K s="max" I={Maximize2} t="Maximaliseren (dubbelklik op de balk)" />
          <button type="button" onClick={onMin} title="Minimaliseren (Esc): onderin terug te vinden"><Minus size={14} /></button>
          {v.soort !== 'console' && <button type="button" onClick={() => window.__jdNieuwVenster && window.__jdNieuwVenster(doelVan(v))} title="In een nieuw venster van de app (ook: Ctrl+klik of middenklik); zelfde login"><AppWindow size={14} /></button>}
          <button type="button" className="vf-x" onClick={onClose} title="Sluiten"><X size={15} /></button>
        </span>
      </div>
      <div className="vf-in">{children}</div>
      {v.stand === 'vrij' && <span className="vf-hoek" onPointerDown={(e) => sleep(e, 'size')} title="Bijschalen" />}
    </div>);
}

export function TicketVensterHost() {
  const [lijst, setLijst] = useState([]);   // [{key, soort, id, taskId, projectId, vers, k, label, tab, stand, vorige, g}]
  const [actief, setActief] = useState(null);   // venster op de voorgrond (telt voor de timer)
  const [volgorde, setVolgorde] = useState([]);   // keys, laatst gebruikt achteraan (bovenop)
  const [opnieuw, setOpnieuw] = useState(0);
  const lijstRef = useRef(lijst); lijstRef.current = lijst;
  const actiefRef = useRef(actief); actiefRef.current = actief;
  const naarVoren = (key) => setVolgorde((o) => [...o.filter((x) => x !== key), key]);
  // bovenste zichtbare venster (na minimaliseren / sluiten wordt dat het venster op de voorgrond)
  const bovenste = (l, zonder) => { const z = new Set(l.filter((v) => ZICHTBAAR(v) && v.key !== zonder).map((v) => v.key)); const o = volgordeRef.current.filter((k) => z.has(k)); return o.length ? o[o.length - 1] : null; };
  const volgordeRef = useRef(volgorde); volgordeRef.current = volgorde;
  useEffect(() => {
    const open = (soort) => (e) => {
      const x = e.detail || {};
      if (window.__jdNaast && !x.vers && soort !== 'console') {   // Ctrl-klik (of middenklik) op een ticket, taak of klant: in een nieuw venster van de app
        window.__jdNaast = false;
        const doel = soort === 'taak' ? `taak:${x.projectId}:${x.taskId}` : `${soort}:${x.id}${x.tab ? `:${x.tab}` : ''}`;
        if (window.__jdNieuwVenster) { window.__jdNieuwVenster(doel); return; }
      }
      const key = soort === 'console' ? `c${x.uid}` : soort === 'ticket' ? `t${x.id}` : soort === 'bedrijf' ? `b${x.id}` : `k${x.taskId}`;
      if ((x.id == null || x.id === '') && !x.taskId && !x.uid) return;
      setLijst((l) => {
        const bestaand = l.find((v) => v.key === key);
        if (bestaand) {
          return l.map((v) => (v.key === key ? { ...v, vers: x.vers, tab: x.tab || v.tab, k: x.vers || (x.tab && x.tab !== v.tab) ? Date.now() : v.k,
            stand: v.stand === 'min' ? (v.vorige && v.vorige !== 'min' ? v.vorige : beginStand(l.filter((y) => y.key !== key))) : v.stand } : v));
        }
        const stand = soort === 'console' && !['best', 'svc', 'reg', 'evt'].includes(x.shell) && beginStand(l) === 'max' ? 'vrij' : beginStand(l);
        const nieuw = { key, soort, ...(soort === 'console' ? { uid: x.uid, cname: x.name, shell: x.shell, ticket: x.ticket } : {}), id: x.id, taskId: x.taskId, projectId: x.projectId, vers: x.vers, k: Date.now(), label: x.label || (soort === 'console' ? `Console ${x.name}` : ''), tab: x.tab, stand, vorige: stand, g: beginVrij(l.length) };
        const r = [...l, nieuw];
        while (r.length > MAX_VENSTERS) { const i = r.findIndex((y) => y.soort !== 'console'); r.splice(i < 0 ? 0 : i, 1); }
        return r;
      });
      naarVoren(key);
      setActief(key);
      setOpnieuw((n) => n + 1);   // ook hetzelfde venster opnieuw geopend: timer weer laten lopen (bijv. na weggooien)
    };
    const opTicket = open('ticket');
    const opTaak = open('taak');
    const opBedrijf = open('bedrijf');
    const opConsole = open('console');
    window.addEventListener('jd-console', opConsole);
    const min = () => { const a = actiefRef.current; if (a) minimaliseer(a); };
    // actie vanuit een venster naar een ander onderdeel (Microsoft 365, Datto, EDR, ...): gemaximaliseerde vensters gaan onderin,
    // vensters die naast de app staan blijven staan; je werkt nog aan het ticket, de timer loopt door
    const weg = () => {
      const l = lijstRef.current;
      if (!l.some((v) => v.stand === 'max')) return;
      const a = l.find((v) => v.key === actiefRef.current);
      setLijst((x) => x.map((v) => (v.stand === 'max' ? { ...v, stand: 'min', vorige: 'max' } : v)));
      if (a && a.stand === 'max') { doorlopen.current = true; setActief(bovenste(l.map((v) => (v.stand === 'max' ? { ...v, stand: 'min' } : v)))); }
    };
    window.addEventListener('jd-ticket', opTicket);
    window.addEventListener('jd-taak', opTaak);
    window.addEventListener('jd-bedrijf', opBedrijf);
    ['jd-m365-nieuw', 'jd-m365-open', 'jd-start'].forEach((n) => window.addEventListener(n, weg));
    window.addEventListener('jd-venster-min', min);
    return () => { window.removeEventListener('jd-console', opConsole); window.removeEventListener('jd-ticket', opTicket); window.removeEventListener('jd-taak', opTaak); window.removeEventListener('jd-bedrijf', opBedrijf);
      ['jd-m365-nieuw', 'jd-m365-open', 'jd-start'].forEach((n) => window.removeEventListener(n, weg)); window.removeEventListener('jd-venster-min', min); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // voor verversen (Ctrl+R / F5): dit venster na het herladen weer openen
    const a = lijst.find((v) => v.key === actief && v.stand !== 'min' && v.soort !== 'console');
    zetVenster(a ? { soort: a.soort, id: a.id, taskId: a.taskId, projectId: a.projectId } : null);
  }, [lijst, actief]);
  useEffect(() => {
    if (!actief) return undefined;
    const esc =(e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) minimaliseer(actief); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [actief]); // eslint-disable-line react-hooks/exhaustive-deps
  const minimaliseer = (key) => {
    const l = lijstRef.current;
    setLijst((x) => x.map((v) => (v.key === key && v.stand !== 'min' ? { ...v, stand: 'min', vorige: v.stand } : v)));
    if (actiefRef.current === key) { setActief(bovenste(l, key)); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); }
    else { const v = l.find((x) => x.key === key); const k = klokVan(v); if (k) { klokActie(k[0], k[1], 'pauze'); if (loopt.current && loopt.current.key === key) loopt.current = null; } }
  };
  const zetStand = (key, stand) => {
    setLijst((l) => l.map((v) => {
      if (v.key === key) return { ...v, stand, vorige: v.stand, g: stand === 'vrij' && !v.g ? beginVrij(0) : v.g };
      // links/rechts: een ander venster op dezelfde helft schuift naar de andere helft (twee naast elkaar)
      if ((stand === 'links' || stand === 'rechts') && v.stand === stand) return { ...v, stand: stand === 'links' ? 'rechts' : 'links' };
      return v;
    }));
    naarVoren(key); setActief(key);
  };
  const zetGeo = (key, g) => setLijst((l) => l.map((v) => (v.key === key ? { ...v, g } : v)));
  const focus = (key) => { if (actiefRef.current !== key) setActief(key); if (volgordeRef.current[volgordeRef.current.length - 1] !== key) naarVoren(key); };
  // Timer: het ticket of de taak op de voorgrond telt mee (indicatief, exact per seconde); geminimaliseerd of een ander venster = pauze
  const vorig = useRef(null);
  const doorlopen = useRef(false);   // venster weg door een actie vanuit het ticket: timer niet pauzeren
  const loopt = useRef(null);        // dat venster (timer loopt door tot je een ander ticket/taak opent of hem zelf pauzeert)
  const klokVan = (v) => (v && (v.soort === 'ticket' || v.soort === 'taak') ? [v.soort, v.soort === 'ticket' ? v.id : v.taskId] : null);
  useEffect(() => {
    const nu = lijst.find((v) => v.key === actief) || null;
    const oud = vorig.current;
    const pauze = (v) => { const k = klokVan(v); if (k) klokActie(k[0], k[1], 'pauze'); };
    if (oud && (!nu || oud.key !== nu.key) && lijst.some((v) => v.key === oud.key)) {
      const oudZicht = lijst.some((v) => v.key === oud.key && ZICHTBAAR(v));
      if (doorlopen.current && klokVan(oud)) loopt.current = oud;   // je werkt elders verder aan dit ticket
      else if (klokVan(nu) || !oudZicht) pauze(oud);   // ander ticket/taak op de voorgrond, of het venster is weg
      else if (klokVan(oud)) loopt.current = oud;   // klantkaart ernaast aangeklikt: het ticket ernaast loopt door
    }
    doorlopen.current = false;
    if (nu && loopt.current && loopt.current.key !== nu.key && klokVan(nu)) { pauze(loopt.current); loopt.current = null; }   // ander ticket/taak: de vorige op pauze
    if (nu && loopt.current && loopt.current.key === nu.key) loopt.current = null;
    if (nu) { const k = klokVan(nu); if (k) klokActie(k[0], k[1], 'start', { ...(nu.label ? { label: nu.label } : {}), ...(nu.soort === 'taak' ? { projectId: nu.projectId } : {}) }); }
    vorig.current = nu;
  }, [actief, opnieuw]); // eslint-disable-line react-hooks/exhaustive-deps
  const sluit = async (key) => {
    const v = lijstRef.current.find((x) => x.key === key);
    const k = klokVan(v);
    if (v && v.soort === 'console' && !await ask(`Console op ${v.cname} sluiten? De sessie op de computer stopt meteen, ook een opdracht die nog loopt.`, 'Console sluiten', true)) return;
    if (k) {
      const keus = await klokBijSluiten(k[0], k[1], v.label);
      if (keus === null) { focus(key); return; }   // terug naar het ticket
      if (keus === 'boek') {   // venster open laten en het boekvenster openen
        focus(key);
        setTimeout(() => window.dispatchEvent(new CustomEvent('jd-klok-boek', { detail: { key: k[0] === 'taak' ? `taak:${k[1]}` : String(k[1]) } })), 300);
        return;
      }
    }
    if (vorig.current && vorig.current.key === key) vorig.current = null;
    if (loopt.current && loopt.current.key === key) loopt.current = null;
    // venster dicht = je werkt er niet meer aan: ook een koppeling ('hieraan werk ik') gaat eraf; een bewaarde timer blijft bovenin op pauze
    if (k && actiefSleutel() === (k[0] === 'taak' ? `taak:${k[1]}` : String(k[1]))) act('tl.actief.set', { ticket: null }, { quiet: true, nobusy: true }).then(() => window.dispatchEvent(new CustomEvent('jd-actief', { detail: null })));
    const l = lijstRef.current;
    setLijst((x) => x.filter((y) => y.key !== key));
    setVolgorde((o) => o.filter((y) => y !== key));
    if (actiefRef.current === key) { setActief(bovenste(l, key)); window.dispatchEvent(new CustomEvent('jd-ticket-dicht')); }
  };
  const groot = (v) => window.dispatchEvent(v.soort === 'console' ? new CustomEvent('jd-console', { detail: { uid: v.uid, name: v.cname } }) : new CustomEvent(v.soort === 'ticket' ? 'jd-ticket' : v.soort === 'bedrijf' ? 'jd-bedrijf' : 'jd-taak', { detail: { id: v.id, taskId: v.taskId, projectId: v.projectId } }));
  const label = (key, info) => {
    const tekst = `${info.number ? `${info.number} · ` : ''}${info.title || ''}`;
    const v = lijstRef.current.find((x) => x.key === key);
    if (v && v.label !== tekst) { const k = klokVan(v); if (k) klokActie(k[0], k[1], 'stand', { label: tekst }); }
    setLijst((l) => l.map((x) => (x.key === key && x.label !== tekst ? { ...x, label: tekst } : x)));
  };
  const klein = lijst.filter((v) => v.stand === 'min');
  const zIndex = (key) => 66 + Math.max(0, volgorde.indexOf(key));
  return (
    <>
      {lijst.map((v) => (
        <Frame key={v.key} v={v} voor={v.key === actief} z={zIndex(v.key)} onFocus={() => focus(v.key)} onStand={(s) => zetStand(v.key, s)} onGeo={(g) => zetGeo(v.key, g)}
          onMin={() => minimaliseer(v.key)} onClose={() => sluit(v.key)}>
          <Suspense fallback={<Wacht />}>
            {v.soort === 'console' ? <ConsoleVenster key={v.k} uid={v.uid} name={v.cname} shell={v.shell} ticket={v.ticket} onClose={() => sluit(v.key)} onMin={() => minimaliseer(v.key)} onInfo={(i) => label(v.key, i)} />
              : v.soort === 'ticket'
              ? <TicketVenster key={v.k} id={v.id} vers={v.vers} onClose={() => sluit(v.key)} onMin={() => minimaliseer(v.key)} onInfo={(i) => label(v.key, i)} />
              : v.soort === 'bedrijf'
                ? <BedrijfVenster key={v.k} id={v.id} tab={v.tab} onClose={() => sluit(v.key)} onMin={() => minimaliseer(v.key)} onInfo={(i) => label(v.key, i)} />
                : <TaakVenster key={v.k} projectId={v.projectId} taskId={v.taskId} onClose={() => sluit(v.key)} onMin={() => minimaliseer(v.key)} onInfo={(i) => label(v.key, i)} />}
          </Suspense>
        </Frame>))}
      {klein.length > 0 && (
        <div className="vensterdock" role="toolbar" aria-label="Geminimaliseerde vensters">
          {klein.map((v) => (
            <span key={v.key} className={`vd-item ${v.soort}`}>
              <button type="button" data-naast={v.soort === 'console' ? undefined : doelVan(v)} onClick={() => groot(v)} title="Terugzetten (Ctrl+klik of middenklik: in een nieuw venster)">{icoon(v.soort)} {naam(v)}</button>
              <button type="button" className="vd-x" onClick={() => sluit(v.key)} title="Sluiten">×</button>
            </span>))}
        </div>)}
    </>);
}

export const openTaak = (projectId, taskId, label = '') => { if (taskId) window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId, taskId, label } })); };

export function BedrijfVensterHost() { return null; }   // v2.72: bedrijf is een venster in TicketVensterHost (minimaliseren onderin)

export function BedrijfVensterHostOud() {
  const [open, setOpen] = useState(null);
  useEffect(() => {
    const op = (e) => setOpen({ id: e.detail.id, tab: e.detail.tab, k: Date.now() });
    const dicht = () => setOpen(null);
    window.addEventListener('jd-bedrijf', op);
    window.addEventListener('jd-ticket', dicht);   // een ticket openen vanuit het bedrijf: bedrijfsvenster dicht
    window.addEventListener('jd-m365-open', dicht);
    window.addEventListener('jd-start', dicht);   // naar een ander onderdeel (bijv. Apparaten (Datto)): venster dicht, anders zie je niets gebeuren
    return () => { window.removeEventListener('jd-bedrijf', op); window.removeEventListener('jd-ticket', dicht); window.removeEventListener('jd-m365-open', dicht); window.removeEventListener('jd-start', dicht); };
  }, []);
  if (!open) return null;
  return <Suspense fallback={<Wacht />}><BedrijfVenster key={open.k} id={open.id} tab={open.tab} onClose={() => setOpen(null)} /></Suspense>;
}
