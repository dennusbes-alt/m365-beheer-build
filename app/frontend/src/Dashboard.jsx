// Mijn dag: persoonlijk dashboard (startpagina). Alles wat jij moet opvolgen: tickets, to-do's, service calls, projecttaken,
// licenties en bestellingen. Te laat = rood bovenaan. Klik = naar het ticket (ticketvenster) of het juiste onderdeel.
import { Children, useEffect, useRef, useState } from 'react';
import { AlertTriangle, BriefcaseBusiness, CalendarCheck, CalendarClock, CheckCircle2, Circle, Star, Clock, Hourglass, LayoutDashboard, KeyRound, ListTodo, Package, RefreshCw, Ticket, ClipboardList, TrendingUp, Euro, Headset } from 'lucide-react';
// v2.124.3: niet uit Offertes.jsx importeren (dat trok offertes, contracten, voorraad en pakbonnen (~270 kB) in het startbestand)
function naarOfferte(id) { doorgeven.offerte = id; window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'offertes' } })); }
import { act, api, opWijziging, rust } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Chip, Loading, useVulHoogte, Leeg } from './ui.jsx';
import { doorgeven, naast, openTicket } from './store.jsx';
import { StatusChip } from './TicketStatus.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { usePrefs, zetPrefs } from './Layout.jsx';

// naar een onderdeel van het startscherm (App luistert naar 'jd-start')
const naar = (tab, extra = {}) => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab, ...extra } }));

const DEEL_NAAM = { tickets: 'tickets', todos: "to-do's", calls: 'service calls', tasks: 'projecttaken', licenses: 'licenties', orders: 'bestellingen', klant: 'klantdashboard', offers: 'offerteaanvragen', sales: 'sales', planning: 'planning' };

function Tegel({ icon, n, label, sub, rood, kleur = 'c', onClick }) {
  return <Kpi icon={icon} n={n} l={label} s={sub} k={rood ? 'r' : kleur} onClick={onClick} stil={n === 0 || n === '0'} />;
}

// v2.156: een leeg blok is één rustige regel en schuift naar achteren, zodat de blokken met werk vooraan staan.
// (Children.toArray: een lijst als [[], false] telde eerder als gevuld en gaf een lege kaart zonder tekst.)
function Blok({ icon: I, titel, n, children, leeg, actie, laadt }) {
  const gevuld = Children.toArray(children).length > 0;
  if (laadt) leeg = 'Ophalen...';
  return (
    <div className={'card db-blok' + (gevuld || laadt ? '' : ' leeg')}>
      <div className="db-kop"><I size={17} /><b>{titel}</b>{n != null && <Chip k="mu">{n}</Chip>}
        {!gevuld && !laadt && <span className="db-leeg-t">{leeg || 'Niets, mooi zo.'}</span>}<span style={{ marginLeft: 'auto' }}>{actie}</span></div>
      {gevuld ? <div className="db-body">{children}</div> : laadt ? <div className="hint" style={{ margin: '4px 0' }}>{leeg}</div> : null}
    </div>);
}

function Regel({ rood, oranje, onClick, titel, sub, rechts, naast: nv }) {
  return (
    <div className={'db-regel' + (rood ? ' rood' : oranje ? ' oranje' : '')} onClick={onClick} role={onClick ? 'button' : undefined} data-naast={nv || undefined}>
      <span className="m"><b>{titel}</b>{sub && <small>{sub}</small>}</span>{rechts}
    </div>);
}

const eurK = (n) => new Intl.NumberFormat('nl-NL', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(n || 0);
const naarKans = (id) => { doorgeven.kans = id; naar('sales'); };
const kansRegel = (o, extra) => <Regel key={o.id} {...extra} onClick={() => naarKans(o.id)} titel={o.title}
  sub={[o.company, o.stageLabel, o.close && `sluit ${o.close.split('-').reverse().join('-')}`, `${o.probability}%`, o.owner].filter(Boolean).join(' · ')}
  rechts={<b style={{ whiteSpace: 'nowrap' }}>{eurK(o.amount)}</b>} />;

// Sales en directie: kansen en offertes eerst (tickets, to-do's en service calls blijven eronder zichtbaar)
function SalesBlokken({ d }) {
  const s = d.sales || {};
  const t = s.totals || {};
  if (!s.totals) return (d.pending || []).includes('sales') ? <Loading text="Kansen ophalen..." /> : null;
  return (
    <div className="db-raster">
      <Blok icon={TrendingUp} titel="Kansen: actie nodig" n={(s.late || []).length + (s.soon || []).length} leeg="Geen kansen die nu aandacht vragen." actie={<button className="linkknop" onClick={() => naar('sales')}>naar Sales</button>}>
        {(s.late || []).length > 0 && <div className="db-sub">Sluitdatum voorbij</div>}
        {(s.late || []).map((o) => kansRegel(o, { rood: true }))}
        {(s.soon || []).length > 0 && <div className="db-sub">Sluit binnen 14 dagen</div>}
        {(s.soon || []).map((o) => kansRegel(o, { oranje: true }))}
      </Blok>
      <Blok icon={Euro} titel={`Pipeline ${eurK(t.pipeline)}`} n={t.open} leeg="Geen open kansen." actie={<span className="hint" style={{ margin: 0 }}>gewogen {eurK(t.weighted)}</span>}>
        {(s.open || []).map((o) => kansRegel(o, {}))}
      </Blok>
      {(s.noProject || []).length > 0 && <Blok icon={BriefcaseBusiness} titel="Definitief, nog geen project" n={s.noProject.length}>
        {s.noProject.map((o) => kansRegel(o, { oranje: true }))}
      </Blok>}
    </div>);
}

const uren = (h) => `${Math.round((h || 0) * 10) / 10} uur`;
const naarKlant = (id) => { doorgeven.klantdashboard = id; try { localStorage.setItem('kd.id', id); } catch { /* geen opslag */ } naar('servicedesk', { sd: 'klant' }); };

// Klantdashboard op Mijn dag (alleen bij wie in 'Op Mijn dag tonen bij' staat)
function KlantBlok({ k }) {
  if (k.error) return <Msg kind="warn">Klantdashboard {k.name}: {k.error}</Msg>;
  const c = k.counts || {};
  const lijst = [...(k.late || []), ...(k.new || []).filter((x) => !(k.late || []).some((y) => y.id === x.id))];
  return (
    <div className="card db-blok" style={{ marginBottom: 14 }}>
      <div className="db-kop"><LayoutDashboard size={17} /><b>{k.name}</b>
        <span style={{ marginLeft: 'auto' }}><button className="linkknop" onClick={() => naarKlant(k.id)}>hele dashboard openen</button></span></div>
      <div className="db-tegels" style={{ marginBottom: 6 }}>
        <Tegel icon={Ticket} n={c.new || 0} label="Nieuwe tickets" onClick={() => naarKlant(k.id)} />
        <Tegel icon={Ticket} n={c.open || 0} label="Lopend (binnen SLA)" sub={c.late ? `${c.late} te laat${c.lateNew ? ` (waarvan ${c.lateNew} nieuw)` : ''}` : ''} rood={c.late > 0} onClick={() => naarKlant(k.id)} />
        <Tegel icon={Hourglass} n={c.long || 0} label="Langlopend (buiten SLA)" onClick={() => naarKlant(k.id)} />
        {(k.blocks || []).map((b) => <Tegel key={b.id} icon={Clock} n={uren(b.left)} label={`Blokuren beschikbaar (${b.pct ?? 0}% gebruikt)`} sub={`${uren(b.used)} van ${uren(b.bought)}`} rood={b.left < 0} onClick={() => naarKlant(k.id)} />)}
      </div>
      {lijst.slice(0, 8).map((x) => (
        <Regel key={x.id} rood={x.overdue} {...naast('ticket', x.id)} onClick={() => openTicket(x.id)} titel={x.title}
          sub={[x.number, x.company, x.status, x.assigned || 'nog niemand'].filter(Boolean).join(' · ')}
          rechts={x.overdue ? <Chip k="r"><AlertTriangle size={11} /> te laat</Chip> : <Chip k="g">nieuw</Chip>} />))}
    </div>);
}

// ---------------------------------------------------------------- Plan je dag (v2.116.8)
// Tijdlijn van vandaag (geboekte tijd + service calls + nu) en een voorgestelde volgorde van je werk die in je resterende tijd
// past. Vastzetten (ster) en 'gedaan' worden per dag lokaal onthouden; de schatting per item is een vuistregel.
const DAG_START = 8 * 60;
const vandaagSleutel = () => new Date().toISOString().slice(0, 10);
const leesLijst = (k) => { try { return JSON.parse(localStorage.getItem(`${k}.${vandaagSleutel()}`) || '[]'); } catch { return []; } };
const zetLijst = (k, v) => { try { localStorage.setItem(`${k}.${vandaagSleutel()}`, JSON.stringify(v)); } catch { /* geen opslag */ } };
const hm = (s) => { const m = /^(\d{1,2}):(\d{2})/.exec(String(s || '')); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };
const minVanDag = (iso) => { const x = new Date(iso); return Number.isNaN(x.getTime()) ? null : x.getHours() * 60 + x.getMinutes(); };
const duur = (m) => (m >= 60 ? `${Math.floor(m / 60)} u${m % 60 ? ` ${m % 60} min` : ''}` : `${Math.max(0, Math.round(m))} min`);
const klok = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(Math.round(m % 60)).padStart(2, '0')}`;
const schat = (t) => (/crit|kritiek|urgent|high|hoog/i.test(t.priority || '') ? 60 : /low|laag/i.test(t.priority || '') ? 30 : 45);

function planItems(d, nu) {
  const uit = [];
  const t0 = nu.getTime();
  (d.todos || []).forEach((x) => uit.push({ key: `todo:${x.id}`, rang: x.late ? 1 : 6, rood: x.late, soort: 'To-do', reden: x.late ? 'verlopen' : x.when ? `om ${x.when}` : 'to-do',
    min: 15, titel: x.text.split('\n')[0], sub: [x.byName && `van ${x.byName}`, x.company, x.contact?.mobile || x.contact?.phone].filter(Boolean).join(' · '),
    open: () => (x.ticketId ? openTicket(x.ticketId) : naar('servicedesk', { sd: 'todo' })) }));
  const lic = d.licenses || {};
  (lic.createUser || []).forEach((x) => uit.push({ key: `lu:${x.id}`, rang: 2, soort: 'Licentie', reden: 'besteld: gebruiker aanmaken', min: 20,
    titel: `${x.newUser?.given || ''} ${x.newUser?.sur || ''} aanmaken`.trim(), sub: x.company, open: () => x.ticketId && openTicket(x.ticketId) }));
  (lic.toPick || []).forEach((x) => uit.push({ key: `lp:${x.id}`, rang: 2, soort: 'Licentie', reden: 'oppakken', min: 15, titel: `${x.qty > 0 ? '+' : ''}${x.qty} ${x.product}`,
    sub: [x.company, `door ${x.by}`].filter(Boolean).join(' · '), open: () => { doorgeven.licentie = x.id; naar('servicedesk', { sd: 'licenties' }); } }));
  (lic.mine || []).forEach((x) => uit.push({ key: `lm:${x.id}`, rang: 4, soort: 'Licentie', reden: 'bestelling afronden', min: 10, titel: `${x.qty > 0 ? '+' : ''}${x.qty} ${x.product}`,
    sub: x.company, open: () => { doorgeven.licentie = x.id; naar('servicedesk', { sd: 'licenties' }); } }));
  (d.tickets || []).forEach((x) => {
    if (x.waiting || x.longRunning) return;
    const due = Date.parse(x.dueAt || '');
    const stil = (t0 - Date.parse(x.lastActivity || x.createdAt || '')) / 864e5;
    const [rang, reden, min] = x.overdue ? [1, 'te laat', schat(x)]
      : !Number.isNaN(due) && due - t0 < 864e5 ? [3, `deadline ${new Date(due).toLocaleTimeString('nl-NL', { hour: '2-digit', minute: '2-digit' })}`, schat(x)]
        : x.isNew ? [5, 'nieuw: oppakken', 20]
          : stil > 5 ? [7, `${Math.floor(stil)} d stil: klant bijpraten`, 15]
            : [8, 'mee bezig', schat(x)];
    uit.push({ key: `t:${x.id}`, rang, rood: x.overdue, oranje: rang === 3, soort: 'Ticket', reden, min, prio: x.priority, titel: x.title,
      sub: [x.number, x.company, x.contact].filter(Boolean).join(' · '), open: () => openTicket(x.id), naastId: x.id, leeftijd: x.age || 0 });
  });
  (d.tasks || []).forEach((x) => uit.push({ key: `p:${x.id}`, rang: x.late ? 3 : x.soon ? 4 : 9, rood: x.late, oranje: x.soon, soort: 'Projecttaak',
    reden: x.late ? 'projecttaak te laat' : x.soon ? `einde ${x.end}` : x.end ? `einde ${x.end}` : 'projecttaak', min: 60, titel: x.title,
    sub: [x.project, x.company].filter(Boolean).join(' · '), open: () => window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: x.projectId, taskId: x.id, label: x.title } })) }));
  const ord = d.orders || {};
  (ord.toOrder || []).forEach((o) => uit.push({ key: `o:${o.id}`, rang: 4, soort: 'Bestelling', reden: 'bestellen', min: 10, titel: `${o.qty}x ${`${o.brand || ''} ${o.name}`.trim()}`,
    sub: [o.company, o.ticketNumber].filter(Boolean).join(' · '), open: () => naar('voorraad') }));
  (ord.orderedByMe || []).forEach((o) => uit.push({ key: `b:${o.id}`, rang: 9, soort: 'Bestelling', reden: 'al binnen? melden', min: 5, titel: `${o.qty}x ${`${o.brand || ''} ${o.name}`.trim()}`,
    sub: [o.supplier, o.company].filter(Boolean).join(' · '), open: () => naar('voorraad') }));
  const p = (x) => (/crit|kritiek|urgent/i.test(x.prio || '') ? 0 : /high|hoog/i.test(x.prio || '') ? 1 : /low|laag/i.test(x.prio || '') ? 3 : 2);
  return uit.sort((a, b) => a.rang - b.rang || p(a) - p(b) || (b.leeftijd || 0) - (a.leeftijd || 0));
}

function DagPlanning({ d }) {
  const [vast, setVast0] = useState(() => leesLijst('dag.vast'));
  const [klaar, setKlaar0] = useState(() => leesLijst('dag.klaar'));
  const [eind, setEind0] = useState(() => { try { return localStorage.getItem('dag.eind') || '17:00'; } catch { return '17:00'; } });
  const [alles, setAlles] = useState(false);
  const [, tik] = useState(0);
  useEffect(() => { const t = setInterval(() => tik((x) => x + 1), 60000); return () => clearInterval(t); }, []);
  const setVast = (v) => { setVast0(v); zetLijst('dag.vast', v); };
  const setKlaar = (v) => { setKlaar0(v); zetLijst('dag.klaar', v); };
  const setEind = (v) => { setEind0(v); try { localStorage.setItem('dag.eind', v); } catch { /* geen opslag */ } };
  const nu = new Date();
  const nuMin = nu.getHours() * 60 + nu.getMinutes();
  const eindMin = hm(eind) || 17 * 60;
  const weekend = [0, 6].includes(nu.getDay());
  const calls = (d.calls || []).filter((x) => x.today).map((x) => ({ ...x, a: hm(x.from), b: hm(x.to) })).filter((x) => x.a != null);
  const geboekt = ((d.today || {}).entries || []).map((x) => ({ ...x, a: minVanDag(x.start), b: minVanDag(x.end) })).filter((x) => x.a != null);
  const urenGeboekt = (d.today || {}).hours || 0;
  const norm = (d.today || {}).norm;
  // weekend of na werktijd: je plant je volgende werkdag (hele dag beschikbaar, afspraken van vandaag tellen niet)
  const volgende = weekend || nuMin >= eindMin;
  const dagNaam = nu.getDay() === 6 || (nu.getDay() === 5 && nuMin >= eindMin) || nu.getDay() === 0 ? 'maandag' : 'morgen';
  const vanaf = volgende ? DAG_START : Math.max(nuMin, DAG_START);
  const afspraakRest = volgende ? 0 : calls.reduce((s, x) => s + Math.max(0, Math.min(x.b ?? x.a, eindMin) - Math.max(x.a, vanaf)), 0);
  // v2.121.9: nooit meer dan je contracturen per dag (40 uur = 8 uur; 08:00-17:00 is 9 uur incl. pauze). Vandaag: min wat al geboekt is.
  const dagMin = (norm > 0 ? norm / 5 : 8) * 60;
  const vrij = Math.max(0, Math.min(eindMin - vanaf - afspraakRest, dagMin - (volgende ? 0 : urenGeboekt * 60 + afspraakRest)));
  const dagWoord = volgende ? dagNaam : 'vandaag';
  // volgorde: vastgezet (in die volgorde) eerst, dan het voorstel; gedaan onderaan
  const items0 = planItems(d, nu);
  const opKey = Object.fromEntries(items0.map((x) => [x.key, x]));
  const items = [...vast.map((k) => opKey[k]).filter(Boolean), ...items0.filter((x) => !vast.includes(x.key))];
  const open = items.filter((x) => !klaar.includes(x.key));
  const gedaan = items.filter((x) => klaar.includes(x.key));
  let som = 0;
  let grens = -1;
  open.forEach((x, i) => { som += x.min; if (grens < 0 && som > vrij) grens = i; });
  const pastVandaag = grens < 0 ? open.length : grens;
  const minPast = open.slice(0, pastVandaag).reduce((s, x) => s + x.min, 0);
  const toon = alles ? open : open.slice(0, Math.max(8, Math.min(pastVandaag + 2, 14)));
  const geparkeerd = (d.tickets || []).filter((x) => x.waiting || x.longRunning).length;
  // tijdlijn: van 08:00 tot het einde van je werkdag (of later als er later iets staat)
  const lijnVan = Math.min(DAG_START, ...geboekt.map((x) => x.a), ...calls.map((x) => x.a));
  const lijnTot = Math.max(eindMin, ...geboekt.map((x) => x.b || x.a), ...calls.map((x) => x.b || x.a));
  const pos = (m) => `${((Math.min(Math.max(m, lijnVan), lijnTot) - lijnVan) * 100) / (lijnTot - lijnVan)}%`;
  const breed = (a, b) => `${(Math.max(8, (Math.min(b ?? a + 15, lijnTot) - Math.max(a, lijnVan))) * 100) / (lijnTot - lijnVan)}%`;
  const uren = [];
  for (let h = Math.ceil(lijnVan / 60); h * 60 <= lijnTot; h += 1) uren.push(h);
  const zetVast = (k) => setVast(vast.includes(k) ? vast.filter((x) => x !== k) : [...vast, k]);
  const zetKlaar = (k) => setKlaar(klaar.includes(k) ? klaar.filter((x) => x !== k) : [...klaar, k]);
  const Item = ({ x, i, later }) => (
    <div className={`dp-item${x.rood ? ' rood' : x.oranje ? ' oranje' : ''}${later ? ' later' : ''}${klaar.includes(x.key) ? ' klaar' : ''}`}>
      <button type="button" className="dp-vink" onClick={() => zetKlaar(x.key)} title={klaar.includes(x.key) ? 'Toch nog niet gedaan' : 'Gedaan (alleen voor je planning van vandaag)'}>
        {klaar.includes(x.key) ? <CheckCircle2 size={18} /> : <Circle size={18} />}</button>
      {i != null && <span className="dp-nr">{i + 1}</span>}
      <div className="dp-m" role="button" tabIndex={0} onClick={x.open} onKeyDown={(e) => e.key === 'Enter' && x.open()} {...(x.naastId ? naast('ticket', x.naastId) : {})}>
        <b>{x.titel}</b><small><span className="dp-soort">{x.soort}</span> {x.sub}</small></div>
      <span className={`dp-reden${x.rood ? ' r' : x.oranje ? ' o' : ''}`}>{x.reden}</span>
      <span className="dp-min" title="Geschatte tijd (vuistregel)">~{duur(x.min)}</span>
      <button type="button" className={`dp-ster${vast.includes(x.key) ? ' on' : ''}`} onClick={() => zetVast(x.key)} title={vast.includes(x.key) ? 'Niet meer vastzetten' : 'Vastzetten: bovenaan je planning'}><Star size={15} /></button>
    </div>);
  return (
    <div className="card dp">
      <div className="db-kop"><CalendarCheck size={17} /><b>Plan je dag</b>
        <span className="hint" style={{ margin: '0 0 0 6px' }}>{volgende ? `${weekend ? 'Weekend' : 'Je werkdag zit erop'}: zo ziet ${dagNaam} eruit (${duur(vrij)} werktijd).` : `Nog ongeveer ${duur(vrij)} vrij vandaag.`}</span>
        <span className="dp-eind">Werkdag tot <select value={eind} onChange={(e) => setEind(e.target.value)}>{['15:00', '15:30', '16:00', '16:30', '17:00', '17:30', '18:00', '18:30', '19:00'].map((u) => <option key={u}>{u}</option>)}</select></span>
      </div>
      <div className="dp-cijfers">
        <div><b>{urenGeboekt.toLocaleString('nl-NL', { maximumFractionDigits: 1 })} u</b><small>geboekt vandaag{norm === 40 ? ' van 8' : ''}</small></div>
        <div><b>{calls.length}</b><small>{calls.length === 1 ? 'afspraak' : 'afspraken'} (service calls)</small></div>
        <div><b>{duur(vrij)}</b><small>{volgende ? `werktijd ${dagNaam}` : `nog vrij tot ${eind}`}</small></div>
        <div><b>{pastVandaag} van {open.length}</b><small>punten passen {dagWoord} ({duur(minPast)})</small></div>
        {geparkeerd > 0 && <div className="mu"><b>{geparkeerd}</b><small>geparkeerd (wacht/langlopend), geen actie</small></div>}
      </div>
      <div className="dp-lijn" title="Je dag: blauw = geboekt, oranje = service call, rode lijn = nu">
        {uren.map((h) => <span key={h} className="dp-uur" style={{ left: pos(h * 60) }}>{String(h).padStart(2, '0')}</span>)}
        <span className="dp-eindlijn" style={{ left: pos(eindMin) }} />
        {geboekt.map((x) => <span key={`e${x.id}`} className="dp-blok geboekt" style={{ left: pos(x.a), width: breed(x.a, x.b) }} title={`${klok(x.a)}-${x.b != null ? klok(x.b) : ''} ${x.ref || ''} ${x.title || ''}`}>{x.ref || x.title}</span>)}
        {calls.map((x) => (
          <button key={`c${x.id}`} type="button" className="dp-blok call" style={{ left: pos(x.a), width: breed(x.a, x.b) }} onClick={() => x.ticketId && openTicket(x.ticketId)}
            title={`Service call ${x.from}-${x.to} ${x.company || ''} ${x.title || x.text || ''}`}>{x.from} {x.company}</button>))}
        {nuMin >= lijnVan && nuMin <= lijnTot && <span className="dp-nu" style={{ left: pos(nuMin) }} />}
      </div>
      {calls.length > 0 && <div className="dp-calls">{calls.map((x) => (
        <button key={x.id} type="button" className={'dp-call' + (x.past ? ' voorbij' : '')} onClick={() => x.ticketId && openTicket(x.ticketId)}>
          <CalendarClock size={13} /> <b>{x.from}-{x.to}</b> {x.company} {x.title ? `· ${x.title}` : ''}{x.past ? ' · voorbij, nog open' : ''}</button>))}</div>}
      <div className="dp-kop2">Zo pak je het aan <span className="hint" style={{ margin: 0 }}>· eerst wat te laat is, dan deadlines van vandaag, nieuwe tickets en opvolgen. Zet met de ster vast wat jij eerst wilt doen.</span></div>
      {!open.length && <div className="hint">Niets open voor je planning. Mooi zo.</div>}
      {toon.map((x, i) => (
        <div key={x.key}>
          {i === grens && <div className="dp-grens">Past niet meer in {dagWoord} ({duur(open.slice(grens).reduce((s, y) => s + y.min, 0))} werk): {volgende ? 'later deze week' : 'voor morgen'} of als er tijd over is</div>}
          <Item x={x} i={i} later={grens >= 0 && i >= grens} />
        </div>))}
      {open.length > toon.length && <button type="button" className="linkknop" style={{ marginTop: 6 }} onClick={() => setAlles(true)}>Alle {open.length} punten tonen</button>}
      {alles && open.length > 8 && <button type="button" className="linkknop" style={{ marginTop: 6 }} onClick={() => setAlles(false)}>Minder tonen</button>}
      {gedaan.length > 0 && <div className="dp-gedaan"><div className="db-sub">Gedaan vandaag ({gedaan.length})</div>{gedaan.map((x) => <Item key={x.key} x={x} />)}</div>}
    </div>);
}

export default function Dashboard() {
  const prefs = usePrefs();
  const [d, setD] = useState(null);
  const volgende = useRef(null);
  const vul = useVulHoogte();
  const laad = (fresh) => {
    clearTimeout(volgende.current);
    return api('dash.mijn', { fresh: !!fresh }, { quiet: true, achter: !fresh && !!d }).then((r) => {
      setD((oud) => (oud && !oud.error && r.pending?.length ? { ...oud, ...r } : r));
      if (r.refreshing) volgende.current = setTimeout(() => laad(false), 600);   // onderdelen komen nog binnen
    }).catch((e) => setD((oud) => (oud && !oud.error ? oud : { error: e.message })));
  };
  useEffect(() => { laad(false); const t = setInterval(() => { if (rust(1) === 1) laad(false); }, 90000); return () => { clearInterval(t); clearTimeout(volgende.current); }; }, []);
  useEffect(() => { const w = () => laad(true); window.addEventListener('jd-ticket-dicht', w); return () => window.removeEventListener('jd-ticket-dicht', w); }, []);
  useEffect(() => opWijziging((x) => laad(!!x.laat)), []);   // backend markeert het als verouderd: werkt op de achtergrond bij // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Jouw dag ophalen..." /></div>;
  if (d.error) return <div className="klanten breed"><Leeg icon={AlertTriangle} titel="Mijn dag kon niet worden opgehaald" uitleg={d.error}>
    <Btn s v="p" icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw proberen</Btn></Leeg></div>;
  if (d.configured === false) return <div className="klanten breed"><Msg kind={d.problem ? 'warn' : 'info'}>{d.problem || 'Autotask is nog niet gekoppeld; daarna staat hier alles wat jij moet opvolgen.'}</Msg></div>;
  const c = d.counts || {};
  const t = [...(d.tickets || [])].sort((a, b) => (b.overdue - a.overdue) || (!!a.waiting - !!b.waiting) || ((b.age || 0) - (a.age || 0)));
  const lic = d.licenses || {};
  const ord = d.orders || {};
  const todoKlaar = async (x) => { if (await act('sd.todo.klaar', { id: x.id }, { msg: 'Afhandelen...' })) { toast('To-do afgehandeld.', 'g'); laad(true); } };
  const vandaag = (d.calls || []).filter((x) => x.today);
  const later = (d.calls || []).filter((x) => !x.today);
  const uur = new Date().getHours();
  const focus = prefs['dash.focus'] || d.focusDefault || 'servicedesk';
  const sales = focus === 'sales';
  const st = d.sales?.totals || {};
  const wissel = <div className="rk-pills db-focus" style={{ margin: 0 }} title="Indeling van Mijn dag (wordt onthouden)">
    <button type="button" className={!sales ? 'on' : ''} onClick={() => zetPrefs({ 'dash.focus': 'servicedesk' })}><Headset size={14} />Servicedesk</button>
    <button type="button" className={sales ? 'on' : ''} onClick={() => zetPrefs({ 'dash.focus': 'sales' })}><TrendingUp size={14} />Sales en directie</button></div>;
  return (
    <div className="klanten breed">
      <Hero icon={LayoutDashboard} titel={`${uur < 12 ? 'Goedemorgen' : uur < 18 ? 'Goedemiddag' : 'Goedenavond'}${d.me ? `, ${d.me.split(' ')[0]}` : ''}`}
        sub={`Alles wat jij moet opvolgen · ${new Date().toLocaleDateString('nl-NL', { weekday: 'long', day: 'numeric', month: 'long' })} · bijgewerkt ${d.at}`}
        acties={<>{wissel}<Btn icon={RefreshCw} onClick={() => laad(true)}>{d.refreshing ? 'Bijwerken...' : 'Vernieuwen'}</Btn></>}>
        {sales && <Tegel icon={TrendingUp} n={st.open ?? '…'} label="Open kansen" sub={st.pipeline != null ? `${eurK(st.pipeline)} pipeline` : ''} kleur="g" onClick={() => naar('sales')} />}
        {sales && <Tegel icon={ClipboardList} n={(d.offers?.todo || []).length} label="Offertes: jouw actie" sub={(d.offers?.mine || []).length ? `${d.offers.mine.length} van jou lopend` : ''} rood={(d.offers?.todo || []).length > 0} onClick={() => naar('servicedesk', { sd: 'offertes' })} />}
        <Tegel icon={Ticket} n={c.tickets || 0} label="Mijn tickets" sub={c.late ? `${c.late} te laat` : c.waiting ? `${c.waiting} wacht` : ''} rood={c.late > 0} onClick={() => naar('servicedesk', { sd: 'mijn' })} />
        <Tegel icon={ListTodo} n={c.todos || 0} label="To-do's" sub={c.todosLate ? `${c.todosLate} verlopen` : ''} rood={c.todosLate > 0} onClick={() => naar('servicedesk', { sd: 'todo' })} />
        <Tegel icon={CalendarClock} n={c.callsToday || 0} label="Service calls vandaag" sub={later.length ? `${later.length} later deze week` : ''} onClick={() => (vandaag[0]?.ticketId ? openTicket(vandaag[0].ticketId) : null)} />
        <Tegel icon={BriefcaseBusiness} n={c.tasks || 0} label="Projecttaken" sub={c.tasksLate ? `${c.tasksLate} te laat` : ''} rood={c.tasksLate > 0} onClick={() => naar('projecten')} />
        <Tegel icon={KeyRound} n={(lic.toPick || []).length + (lic.mine || []).length + (lic.createUser || []).length} label="Licenties" sub={(lic.toPick || []).length ? `${lic.toPick.length} op te pakken` : ''} rood={(lic.toPick || []).length > 0} onClick={() => naar('servicedesk', { sd: 'licenties' })} />
        <Tegel icon={Package} n={(ord.toOrder || []).length + (ord.orderedByMe || []).length} label="Bestellingen" sub={(ord.toOrder || []).length ? `${ord.toOrder.length} te bestellen` : (ord.orderedByMe || []).length ? `${ord.orderedByMe.length} nog binnen melden` : ''} rood={(ord.toOrder || []).length > 0} onClick={() => naar('voorraad')} />
      </Hero>
      {/* v2.157: welke onderdelen misten in gewone taal; de technische reden staat in de tooltip */}
      {Object.keys(d.errors || {}).length > 0 && <div title={Object.entries(d.errors).map(([k, v]) => `${k}: ${v}`).join('\n')}><Msg kind="warn">
        <b>Een deel van Mijn dag kon niet worden opgehaald</b> ({Object.keys(d.errors).map((k) => DEEL_NAAM[k] || k).join(', ')}). De rest is wel actueel;
        Mijn dag probeert het vanzelf opnieuw bij de volgende verversing (elke 90 seconden).</Msg></div>}

      {sales && <SalesBlokken d={d} />}
      {sales && <div className="dp-alles">Ook voor jou: tickets, to-do's en planning</div>}
      <DagPlanning d={d} />
      {(d.klant || []).map((k) => <KlantBlok key={k.id} k={k} />)}
      <div className="dp-alles">Alles op een rij</div>
      <div className="db-raster vul" ref={vul}>
        <Blok icon={Ticket} titel="Mijn tickets" n={t.length} laadt={(d.pending || []).includes('tickets')} actie={<button className="linkknop" onClick={() => naar('servicedesk', { sd: 'mijn' })}>alle</button>}>
          {t.slice(0, 12).map((x) => (
            <Regel key={x.id} rood={x.overdue} {...naast('ticket', x.id)} onClick={() => openTicket(x.id)} titel={x.title}
              sub={[x.number, x.company, x.due && `deadline ${x.due}`].filter(Boolean).join(' · ')}
              rechts={<>{x.overdue && <Chip k="r"><AlertTriangle size={11} /> te laat</Chip>}<StatusChip t={x} klein /></>} />))}
          {t.length > 12 && <div className="hint">+ {t.length - 12} meer</div>}
        </Blok>

        <Blok icon={ListTodo} titel="To-do's voor mij" laadt={(d.pending || []).includes('todos')} n={(d.todos || []).length} leeg="Geen open to-do's.">
          {(d.todos || []).map((x) => (
            <Regel key={x.id} rood={x.late} onClick={x.ticketId ? () => openTicket(x.ticketId) : undefined} titel={x.text.split('\n')[0]}
              sub={[x.byName && `van ${x.byName}`, x.company, x.contact?.name, x.contact?.mobile || x.contact?.phone, x.when].filter(Boolean).join(' · ')}
              rechts={<Btn s icon={CheckCircle2} onClick={(e) => { e.stopPropagation(); todoKlaar(x); }}>Afgehandeld</Btn>} />))}
        </Blok>

        <Blok icon={CalendarClock} titel="Mijn service calls" laadt={(d.pending || []).includes('calls')} n={(d.calls || []).length} leeg="Geen service calls deze week.">
          {vandaag.length > 0 && <div className="db-sub">Vandaag</div>}
          {vandaag.map((x) => <Regel key={x.id} rood={x.past} onClick={x.ticketId ? () => openTicket(x.ticketId) : undefined} titel={`${x.from}-${x.to} ${x.company || ''}`.trim()}
            sub={[x.number, x.title || x.text].filter(Boolean).join(' · ')} rechts={x.past ? <Chip k="r">voorbij, nog open</Chip> : null} />)}
          {later.length > 0 && <div className="db-sub">Later deze week</div>}
          {later.map((x) => <Regel key={x.id} onClick={x.ticketId ? () => openTicket(x.ticketId) : undefined} titel={`${x.day} ${x.from}-${x.to} ${x.company || ''}`.trim()}
            sub={[x.number, x.title || x.text].filter(Boolean).join(' · ')} />)}
        </Blok>

        <Blok icon={BriefcaseBusiness} titel="Mijn projecttaken" laadt={(d.pending || []).includes('tasks')} n={(d.tasks || []).length} leeg="Geen open projecttaken.">
          {(d.tasks || []).slice(0, 12).map((x) => (
            <Regel key={x.id} rood={x.late} oranje={x.soon} naast={`taak:${x.projectId}:${x.id}`} onClick={() => window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: x.projectId, taskId: x.id, label: x.title } }))} titel={x.title}
              sub={[x.project, x.company, x.status, x.end && `einde ${x.end}`].filter(Boolean).join(' · ')}
              rechts={x.late ? <Chip k="r"><AlertTriangle size={11} /> te laat</Chip> : x.soon ? <Chip k="o">binnenkort</Chip> : null} />))}
        </Blok>

        {((lic.toPick || []).length + (lic.mine || []).length + (lic.requested || []).length + (lic.createUser || []).length) > 0 && (
          <Blok icon={KeyRound} titel="Licenties">
            {(lic.createUser || []).map((x) => <Regel key={`u${x.id}`} oranje onClick={() => x.ticketId && openTicket(x.ticketId)} titel={`Besteld: maak ${x.newUser?.given || ''} ${x.newUser?.sur || ''} nu aan`}
              sub={[x.company, x.ticketNumber].filter(Boolean).join(' · ')} />)}
            {(lic.toPick || []).map((x) => <Regel key={`p${x.id}`} rood onClick={() => { doorgeven.licentie = x.id; naar('servicedesk', { sd: 'licenties' }); }}
              titel={`Oppakken: ${x.qty > 0 ? '+' : ''}${x.qty} ${x.product}`} sub={[x.company, `door ${x.by}`, x.at].filter(Boolean).join(' · ')} />)}
            {(lic.mine || []).map((x) => <Regel key={`m${x.id}`} oranje onClick={() => { doorgeven.licentie = x.id; naar('servicedesk', { sd: 'licenties' }); }}
              titel={`Jij bestelt: ${x.qty > 0 ? '+' : ''}${x.qty} ${x.product}`} sub={[x.company, `opgepakt ${x.pickedAt || ''}`, 'nog afronden'].filter(Boolean).join(' · ')} />)}
            {(lic.requested || []).map((x) => <Regel key={`r${x.id}`} onClick={() => x.ticketId && openTicket(x.ticketId)} titel={`Aangevraagd: ${x.qty > 0 ? '+' : ''}${x.qty} ${x.product}`}
              sub={[x.company, x.status === 'opgepakt' ? `${x.pickedBy} is ermee bezig` : 'wacht op de directie'].filter(Boolean).join(' · ')} />)}
          </Blok>)}

        {((d.offers?.todo || []).length + (d.offers?.mine || []).length) > 0 && (
          <Blok icon={ClipboardList} titel="Offerteaanvragen" actie={<button className="linkknop" onClick={() => naar('servicedesk', { sd: 'offertes' })}>alle</button>}>
            {(d.offers.todo || []).map((o) => <Regel key={`t${o.id}`} rood={o.next?.who === 'directie'} oranje={o.next?.who !== 'directie'} onClick={() => naarOfferte(o.id)}
              titel={o.next?.text || o.statusLabel} sub={[o.nr, o.title, o.company, `door ${o.by}`].filter(Boolean).join(' · ')} />)}
            {(d.offers.mine || []).map((o) => <Regel key={`m${o.id}`} oranje={o.myAction} onClick={() => naarOfferte(o.id)}
              titel={`${o.nr} ${o.title}`} sub={[o.company, o.statusLabel, o.myAction ? `jij: ${o.next?.text || ''}` : ''].filter(Boolean).join(' · ')} />)}
          </Blok>)}

        {((ord.toOrder || []).length + (ord.orderedByMe || []).length + (ord.mine || []).length) > 0 && (
          <Blok icon={Package} titel="Bestellingen" actie={<button className="linkknop" onClick={() => naar('voorraad')}>naar Voorraad</button>}>
            {(ord.toOrder || []).map((o) => <Regel key={`t${o.id}`} rood onClick={() => naar('voorraad')} titel={`Bestellen: ${o.qty}x ${`${o.brand || ''} ${o.name}`.trim()}`}
              sub={[o.company, o.ticketNumber, `aangevraagd door ${o.by}`].filter(Boolean).join(' · ')} />)}
            {(ord.orderedByMe || []).map((o) => <Regel key={`b${o.id}`} oranje onClick={() => naar('voorraad')} titel={`Binnen melden: ${o.qty}x ${`${o.brand || ''} ${o.name}`.trim()}`}
              sub={[o.supplier, o.company, o.ticketNumber, `besteld ${String(o.orderedAt || '').slice(0, 10)}`].filter(Boolean).join(' · ')} />)}
            {(ord.mine || []).map((o) => <Regel key={`m${o.id}`} onClick={() => (o.ticketId ? openTicket(o.ticketId) : naar('voorraad'))} titel={`${o.status === 'besteld' ? 'Onderweg' : 'Aangevraagd'}: ${o.qty}x ${`${o.brand || ''} ${o.name}`.trim()}`}
              sub={[o.company, o.ticketNumber].filter(Boolean).join(' · ')} />)}
          </Blok>)}
      </div>
    </div>);
}
