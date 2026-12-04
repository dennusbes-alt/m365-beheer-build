// Mijn dag: persoonlijk dashboard (startpagina). Alles wat jij moet opvolgen: tickets, to-do's, service calls, projecttaken,
// licenties en bestellingen. Te laat = rood bovenaan. Klik = naar het ticket (ticketvenster) of het juiste onderdeel.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, BriefcaseBusiness, CalendarClock, CheckCircle2, Clock, Hourglass, LayoutDashboard, KeyRound, ListTodo, Package, RefreshCw, Ticket } from 'lucide-react';
import { act, api, opWijziging, rust } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Chip, Loading, useVulHoogte } from './ui.jsx';
import { doorgeven, naast, openTicket } from './store.jsx';

// naar een onderdeel van het startscherm (App luistert naar 'jd-start')
const naar = (tab, extra = {}) => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab, ...extra } }));

function Tegel({ icon: I, n, label, sub, rood, onClick }) {
  return (
    <button type="button" className={'db-tegel' + (rood ? ' rood' : '')} onClick={onClick}>
      <I size={20} /><b>{n}</b><span>{label}</span>{sub ? <small>{sub}</small> : null}
    </button>);
}

function Blok({ icon: I, titel, n, children, leeg, actie, laadt }) {
  if (laadt) leeg = 'Ophalen...';
  return (
    <div className="card db-blok">
      <div className="db-kop"><I size={17} /><b>{titel}</b>{n != null && <Chip k="mu">{n}</Chip>}<span style={{ marginLeft: 'auto' }}>{actie}</span></div>
      {children && (Array.isArray(children) ? children.length : true) ? <div className="db-body">{children}</div> : <div className="hint" style={{ margin: '4px 0' }}>{leeg || 'Niets, mooi zo.'}</div>}
    </div>);
}

function Regel({ rood, oranje, onClick, titel, sub, rechts, naast: nv }) {
  return (
    <div className={'db-regel' + (rood ? ' rood' : oranje ? ' oranje' : '')} onClick={onClick} role={onClick ? 'button' : undefined} data-naast={nv || undefined}>
      <span className="m"><b>{titel}</b>{sub && <small>{sub}</small>}</span>{rechts}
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
        <Tegel icon={Ticket} n={c.open || 0} label="Lopend (binnen SLA)" sub={c.late ? `${c.late} te laat` : ''} rood={c.late > 0} onClick={() => naarKlant(k.id)} />
        <Tegel icon={Hourglass} n={c.long || 0} label="Langlopend (buiten SLA)" onClick={() => naarKlant(k.id)} />
        {(k.blocks || []).map((b) => <Tegel key={b.id} icon={Clock} n={uren(b.left)} label={`Blokuren beschikbaar (${b.pct ?? 0}% gebruikt)`} sub={`${uren(b.used)} van ${uren(b.bought)}`} rood={b.left < 0} onClick={() => naarKlant(k.id)} />)}
      </div>
      {lijst.slice(0, 8).map((x) => (
        <Regel key={x.id} rood={x.overdue} {...naast('ticket', x.id)} onClick={() => openTicket(x.id)} titel={x.title}
          sub={[x.number, x.company, x.status, x.assigned || 'nog niemand'].filter(Boolean).join(' · ')}
          rechts={x.overdue ? <Chip k="r"><AlertTriangle size={11} /> te laat</Chip> : <Chip k="g">nieuw</Chip>} />))}
    </div>);
}

export default function Dashboard() {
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
  useEffect(() => opWijziging(() => laad(false)), []);   // backend markeert het als verouderd: werkt op de achtergrond bij // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Jouw dag ophalen..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="warn">{d.error}</Msg></div>;
  if (d.configured === false) return <div className="klanten breed"><Msg kind={d.problem ? 'warn' : 'info'}>{d.problem || 'Autotask is nog niet gekoppeld; daarna staat hier alles wat jij moet opvolgen.'}</Msg></div>;
  const c = d.counts || {};
  const t = [...(d.tickets || [])].sort((a, b) => (b.overdue - a.overdue) || (!!a.waiting - !!b.waiting) || ((b.age || 0) - (a.age || 0)));
  const lic = d.licenses || {};
  const ord = d.orders || {};
  const todoKlaar = async (x) => { if (await act('sd.todo.klaar', { id: x.id }, { msg: 'Afhandelen...' })) { toast('To-do afgehandeld.', 'g'); laad(true); } };
  const vandaag = (d.calls || []).filter((x) => x.today);
  const later = (d.calls || []).filter((x) => !x.today);
  const uur = new Date().getHours();
  return (
    <div className="klanten breed">
      <div className="headrow"><div><h2 style={{ margin: 0 }}>{uur < 12 ? 'Goedemorgen' : uur < 18 ? 'Goedemiddag' : 'Goedenavond'}{d.me ? `, ${d.me.split(' ')[0]}` : ''}</h2>
        <div className="hint" style={{ margin: 0 }}>Alles wat jij moet opvolgen · bijgewerkt {d.at}</div></div>
        <Btn s icon={RefreshCw} onClick={() => laad(true)}>{d.refreshing ? 'Bijwerken...' : 'Vernieuwen'}</Btn></div>
      {Object.keys(d.errors || {}).length > 0 && <Msg kind="warn">Niet alles kon worden opgehaald: {Object.entries(d.errors).map(([k, v]) => `${k} (${v})`).join('; ')}</Msg>}
      <div className="db-tegels">
        <Tegel icon={Ticket} n={c.tickets || 0} label="Mijn tickets" sub={c.late ? `${c.late} te laat` : c.waiting ? `${c.waiting} wacht` : ''} rood={c.late > 0} onClick={() => naar('servicedesk', { sd: 'mijn' })} />
        <Tegel icon={ListTodo} n={c.todos || 0} label="To-do's" sub={c.todosLate ? `${c.todosLate} verlopen` : ''} rood={c.todosLate > 0} onClick={() => naar('servicedesk', { sd: 'todo' })} />
        <Tegel icon={CalendarClock} n={c.callsToday || 0} label="Service calls vandaag" sub={later.length ? `${later.length} later deze week` : ''} onClick={() => (vandaag[0]?.ticketId ? openTicket(vandaag[0].ticketId) : null)} />
        <Tegel icon={BriefcaseBusiness} n={c.tasks || 0} label="Projecttaken" sub={c.tasksLate ? `${c.tasksLate} te laat` : ''} rood={c.tasksLate > 0} onClick={() => naar('projecten')} />
        <Tegel icon={KeyRound} n={(lic.toPick || []).length + (lic.mine || []).length + (lic.createUser || []).length} label="Licenties" sub={(lic.toPick || []).length ? `${lic.toPick.length} op te pakken` : ''} rood={(lic.toPick || []).length > 0} onClick={() => naar('servicedesk', { sd: 'licenties' })} />
        <Tegel icon={Package} n={(ord.toOrder || []).length + (ord.orderedByMe || []).length} label="Bestellingen" sub={(ord.toOrder || []).length ? `${ord.toOrder.length} te bestellen` : (ord.orderedByMe || []).length ? `${ord.orderedByMe.length} nog binnen melden` : ''} rood={(ord.toOrder || []).length > 0} onClick={() => naar('voorraad')} />
      </div>

      {(d.klant || []).map((k) => <KlantBlok key={k.id} k={k} />)}
      <div className="db-raster vul" ref={vul}>
        <Blok icon={Ticket} titel="Mijn tickets" n={t.length} laadt={(d.pending || []).includes('tickets')} actie={<button className="linkknop" onClick={() => naar('servicedesk', { sd: 'mijn' })}>alle</button>}>
          {t.slice(0, 12).map((x) => (
            <Regel key={x.id} rood={x.overdue} {...naast('ticket', x.id)} onClick={() => openTicket(x.id)} titel={x.title}
              sub={[x.number, x.company, x.status, x.due && `deadline ${x.due}`].filter(Boolean).join(' · ')}
              rechts={<>{x.overdue && <Chip k="r"><AlertTriangle size={11} /> te laat</Chip>}{x.waiting && <Chip k="o"><Hourglass size={11} /> wacht</Chip>}{x.isNew && <Chip k="g">nieuw</Chip>}</>} />))}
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
