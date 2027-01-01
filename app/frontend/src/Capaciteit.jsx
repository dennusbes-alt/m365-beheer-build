// Capaciteit en planning (v2.116.10): per medewerker per dag wat er vrij is (alles meegenomen: ticketwerk, projecttaken,
// service calls, Outlook-agenda, afwezigheid) en 'Wanneer past het?': zoeken waar nieuw werk past en het direct inplannen
// (Outlook-reservering, service call op een ticket, of een projecttaak toewijzen met start/einde). Rekenwerk in h_capaciteit.py.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, BriefcaseBusiness, CalendarClock, CalendarPlus, ChevronDown, ChevronLeft, ChevronRight, Eye, EyeOff, Plane, Search, Settings, Sparkles, UserCheck, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, Vernieuw } from './ui.jsx';
import { Filterbalk, KpiStrook, Uitlegblok, UitlegKnop } from './Rijk.jsx';

const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };
const zet = (k, v) => { try { localStorage.setItem(k, v); } catch { /* geen opslag */ } };
const u = (n) => { const x = Math.round((n || 0) * 4) / 4; return `${String(x).replace('.', ',')} u`; };
const dagLang = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('nl-NL', { weekday: 'long', day: 'numeric', month: 'long' });
const vandaagIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const nl = (iso) => (iso || '').split('-').reverse().join('-');
const naarProject = (id) => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: id } }));

// Cel: vrije uren centraal; kleur naar hoe vol het is
function stand(x) {
  if (x.cap <= 0) return x.load > 0.25 ? 'over' : 'weg';
  if (x.free < -0.25) return 'over';
  if (x.free < x.cap * 0.15) return 'vol';
  if (x.free < x.cap * 0.4) return 'bijna';
  return 'ruim';
}
const vrijTekst = (x) => (x.cap <= 0 && x.load <= 0.25 ? 'afwezig' : x.free < -0.25 ? `${u(-x.free)} te veel` : x.free < 0.25 ? 'vol' : `${u(x.free)} vrij`);

export default function Capaciteit() {
  const [weken, setWeken] = useState(() => Number(lees('cap.weken', '4')) || 4);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  const [alles, setAlles] = useState(false);
  const [zoekVoor, setZoekVoor] = useState(null);   // vooraf ingevuld vanuit een taak
  const [planOpen, setPlanOpen] = useState(false);   // v2.161: planner ingeklapt; Inplannen klapt hem open
  const [uitleg, setUitleg] = useState(false);
  const planRef = useRef(null);
  const laad = async (vers) => {
    setBezig(true);
    try { setD(await api('cap.overzicht', { weeks: weken, fresh: !!vers }, { quiet: true })); setFout(''); } catch (e) { setFout(e.message); }
    setBezig(false);
  };
  useEffect(() => { laad(false); zet('cap.weken', String(weken)); }, [weken]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return fout ? <Msg kind="err">{fout}</Msg> : <Loading text="Planning berekenen (tickets, projecttaken, service calls en agenda's)..." />;
  const mensen = d.people.filter((p) => alles || !p.hidden);
  const verborgen = [...d.people.filter((p) => p.hidden), ...(d.hidden || []).map((x) => ({ id: x.id, name: x.name, hidden: x.reason }))];
  const ververs = () => laad(true);
  const w0 = d.weeks[0] || {};
  const w1 = d.weeks[1] || {};
  const echt = d.people.filter((p) => !p.hidden);
  const twee = (p) => Math.max(0, p.weeks[0].free) + Math.max(0, p.weeks[1]?.free || 0);
  const ruimst = [...echt].sort((a, b) => twee(b) - twee(a))[0];
  const krap = echt.filter((p) => p.weeks.slice(0, 2).some((w) => w.free < -2));
  const inplannen = (voor) => { setZoekVoor({ ...voor, k: Date.now() }); setPlanOpen(true); setTimeout(() => planRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50); };
  return (
    <div className="cap">
      {/* v2.161: geen tweede paginakop; weken, Afwezigheid en Vernieuwen in de werkbalk, de uitleg achter het ?-icoon */}
      <Filterbalk className="cap-werkbalk" label="Capaciteit: weergave" rechts={<>
        <Btn s icon={Plane} onClick={async () => { if (await afwezigheid(d)) ververs(); }}>Afwezigheid</Btn>
        <Vernieuw s label="" title="Vernieuwen (Autotask en agenda's opnieuw ophalen)" onClick={ververs} />
      </>}>
        <b className="cap-werkbalk-t"><CalendarClock size={16} /> Capaciteit en planning</b>
        <select className="wb-keuze" value={weken} onChange={(e) => setWeken(Number(e.target.value))} title="Hoe ver vooruit" aria-label="Hoe ver vooruit">
          {[2, 4, 6, 8].map((n) => <option key={n} value={n}>{n} weken vooruit</option>)}
        </select>
      </Filterbalk>
      {fout && <Msg kind="warn">{fout}</Msg>}
      <KpiStrook className="cap-strook" label="Capaciteit in cijfers" items={[
        { key: 'w0', l: `Team vrij ${w0.label || 'deze week'}`, n: u(w0.free), k: w0.free > 8 ? 'g' : 'o', s: `van ${u(w0.cap)} beschikbaar` },
        { key: 'w1', l: `Team vrij ${w1.label || 'volgende week'}`, n: u(w1.free), k: w1.free > 8 ? 'g' : 'o', s: `van ${u(w1.cap)} beschikbaar` },
        { key: 'ruim', l: 'Meeste ruimte (2 weken)', n: ruimst ? ruimst.name.split(' ')[0] : '-', k: 'b', s: ruimst ? `${u(twee(ruimst))} vrij` : '' },
        { key: 'krap', l: 'Meer werk dan tijd', n: krap.length, k: krap.length ? 'r' : 'g', s: krap.length ? krap.map((p) => p.name.split(' ')[0]).join(', ') : 'niemand, komende 2 weken' },
      ]} rechts={<UitlegKnop open={uitleg} onClick={() => setUitleg(!uitleg)} label="Hoe wordt de capaciteit berekend?" />} />
      {uitleg && <Uitlegblok regels={[
        ['Vrije tijd', 'Per medewerker per dag hoeveel tijd er echt vrij is: contracturen min afwezigheid, min verwacht ticketwerk, projecttaken, service calls en afspraken in de Outlook-agenda.'],
        ['Wanneer past het?', 'Zoek wanneer nieuw werk past en plan het direct in. Bij Projecttaken zonder behandelaar vult Inplannen de zoekvraag al in.'],
        ['Stand', `Stand van ${d.at}; Autotask en agenda's worden 10 minuten hergebruikt (Vernieuwen haalt alles opnieuw op).`],
      ]} />}
      <div ref={planRef}><Planner key={zoekVoor?.k || 'leeg'} d={d} mensen={echt} voor={zoekVoor} weken={weken} open={planOpen} setOpen={setPlanOpen} klaar={() => { setZoekVoor({ k: Date.now() }); ververs(); }} /></div>
      <Raster d={d} mensen={mensen} ververs={ververs} />
      <div className="cap-voet">
        {d.agendaError && <span> {d.agendaError}</span>}
        {d.assumedNorm?.length > 0 && <span> Geen contracturen bekend voor {d.assumedNorm.join(', ')} (gerekend met 40 uur; Instellingen &gt; Contracturen).</span>}
      </div>
      {verborgen.length > 0 && (
        <div className="cap-blok cap-verborgen">
          <div className="cap-verborgen-kop">
            <b><EyeOff size={15} /> {verborgen.length} Autotask-account{verborgen.length === 1 ? '' : 's'} niet in de planning</b>
            <button className="linkknop" onClick={() => setAlles(!alles)}>{alles ? <><EyeOff size={12} /> weer verbergen</> : <><Eye size={12} /> laat ze in het overzicht zien</>}</button>
          </div>
          <p className="sub">De planning toont alleen medewerkers met werk. Accounts zonder open tickets, projecttaken of geboekte tijd, en gedeelde accounts (waar meerdere collega's op inloggen), laat de app weg zodat ze de vrije uren van het team niet opblazen.{d.canManage ? ' Hoort iemand er wel bij, zet hem dan in de planning.' : ''}</p>
          <ul className="cap-lijst">
            {verborgen.map((p) => (
              <li key={p.id}>
                <b>{p.name}</b><small>{p.hidden}</small>
                {d.canManage && <Btn s onClick={async () => { if (await act('cap.instelling.set', { resourceId: p.id, include: true }, { msg: 'Opslaan...' })) { toast(`${p.name} staat nu in de planning.`, 'g'); ververs(); } }}>In de planning zetten</Btn>}
              </li>))}
          </ul>
        </div>)}
      {d.signals.length > 0 && <div className="cap-signalen">{d.signals.map((s, i) => <div key={i} className={`cap-sig ${s.level}`}>{s.text}</div>)}</div>}
      <Toewijzen d={d} inplannen={inplannen} />
      <TeRegelen d={d} ververs={ververs} />
      <p className="cap-voet">Stand van {d.at}; Autotask en agenda's worden 10 minuten hergebruikt (Vernieuwen haalt alles opnieuw op).</p>
    </div>);
}

// ---------------------------------------------------------------- Wanneer past het?
function Planner({ d, mensen, voor, weken, klaar, open = true, setOpen }) {
  const [f, setF] = useState(() => ({
    wat: voor?.title || '', uren: voor?.hours ? String(voor.hours) : '', mode: voor?.mode || 'werk', wie: [],
    van: voor?.from && voor.from > vandaagIso() ? voor.from : '', tot: voor?.until || '' }));
  const [res, setRes] = useState(null);
  const [zoekt, setZoekt] = useState(false);
  const ver = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const getal = Number(String(f.uren).replace(',', '.'));
  const zoek = async () => {
    setZoekt(true);
    try { setRes(await api('cap.zoek', { hours: getal, mode: f.mode, people: f.wie, from: f.van, until: f.tot, weeks: weken }, { quiet: true })); } catch (e) { toast(e.message, 'e'); }
    setZoekt(false);
  };
  useEffect(() => { if (voor?.hours) zoek(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const wissel = (id) => setF((x) => ({ ...x, wie: x.wie.includes(id) ? x.wie.filter((y) => y !== id) : [...x.wie, id] }));
  if (!open) {
    return (
      <button type="button" className="cap-plan-dicht" aria-expanded="false" onClick={() => setOpen?.(true)}>
        <Search size={15} /><b>Wanneer past het?</b><span>Zoek ruimte voor nieuw werk en plan het direct in</span><ChevronRight size={15} /></button>);
  }
  return (
    <section className="cap-plan">
      <h3><button type="button" className="inklap-kop cap-plan-kop" aria-expanded="true" onClick={() => setOpen?.(false)} title="Planner inklappen"><ChevronDown size={15} /><Search size={17} /> Wanneer past het?</button></h3>
      {voor?.taskId && <div className="cap-voor"><BriefcaseBusiness size={14} /> Projecttaak <b>{voor.title}</b> ({voor.project}{voor.company ? `, ${voor.company}` : ''}){voor.until ? `, uiterlijk ${nl(voor.until)}` : ''}</div>}
      <div className="cap-plan-form">
        <label className="breed">Wat moet er gebeuren<input value={f.wat} onChange={ver('wat')} placeholder="Bijv. laptops uitrollen bij klant X" /></label>
        <label>Hoeveel uur<input type="number" min="0.25" step="0.25" value={f.uren} onChange={ver('uren')} placeholder="bijv. 6" onKeyDown={(e) => e.key === 'Enter' && getal > 0 && zoek()} /></label>
        <label>Soort werk
          <select value={f.mode} onChange={ver('mode')}>
            <option value="werk">Verdeeld over dagen (projectwerk)</option>
            <option value="blok">In één keer (afspraak / op locatie)</option>
          </select></label>
        <label>Vanaf<input type="date" value={f.van} min={vandaagIso()} onChange={ver('van')} /></label>
        <label>Uiterlijk klaar<input type="date" value={f.tot} min={f.van || vandaagIso()} onChange={ver('tot')} /></label>
      </div>
      <div className="cap-wie">
        <span>Wie:</span>
        <button type="button" className={`cap-chip${!f.wie.length ? ' on' : ''}`} onClick={() => setF((x) => ({ ...x, wie: [] }))}><Users size={12} /> Iedereen</button>
        {mensen.map((p) => <button key={p.id} type="button" className={`cap-chip${f.wie.includes(p.id) ? ' on' : ''}`} onClick={() => wissel(p.id)}>{p.name}</button>)}
        <span className="cap-zoekknop"><Btn v="p" icon={Search} onClick={zoek} disabled={!(getal > 0) || zoekt}>{zoekt ? 'Zoeken...' : 'Zoek ruimte'}</Btn></span>
      </div>
      {res && <Uitkomst res={res} f={f} voor={voor} d={d} klaar={klaar} />}
    </section>);
}

function Uitkomst({ res, f, voor, d, klaar }) {
  const opties = res.options || [];
  if (!opties.length) return <Msg kind="info">Niemand gevonden. Kies andere mensen of een latere periode.</Msg>;
  const eerste = opties.find((o) => o.fits);
  return (
    <div className="cap-uitkomst">
      {eerste
        ? <div className="cap-advies"><Sparkles size={15} /> Snelst klaar: <b>{eerste.name}</b>, {res.mode === 'blok' ? <>op {dagLang(eerste.slots[0].date)} van {eerste.slots[0].from} tot {eerste.slots[0].to}</> : <>van {dagLang(eerste.start)} t/m {dagLang(eerste.end)}</>}.</div>
        : <Msg kind="warn">Het past bij niemand {f.tot ? 'voor de gekozen einddatum' : `binnen de planning (t/m ${nl(res.lastDay)})`}. Hieronder hoe ver iedereen komt; kies een latere einddatum of meer weken vooruit.</Msg>}
      <div className="cap-opties">
        {opties.slice(0, 8).map((o) => (
          <div key={o.id} className={`cap-optie${o.fits ? '' : ' nee'}`}>
            <div className="cap-optie-kop">
              <b>{o.name}</b>
              {voor?.inProject?.includes(o.id) && <Chip k="b">werkt al aan dit project</Chip>}
              <span className="cap-optie-wanneer">
                {res.mode === 'blok' ? (o.slots?.length ? `eerst ${o.slots[0].label} ${o.slots[0].from}-${o.slots[0].to}` : '')
                  : o.end ? `${o.parts[0].label} t/m ${o.parts[o.parts.length - 1].label}` : `nog ${u(o.short)} tekort`}
              </span>
              {!o.fits && f.tot && o.end && <Chip k="o">na de einddatum</Chip>}
            </div>
            <div className="cap-delen">
              {res.mode === 'blok'
                ? o.slots.map((s) => <Btn key={s.date} s onClick={() => plannen(o, { blocks: [{ date: s.date, from: s.from, to: s.to }], start: s.date, end: s.date }, f, voor, klaar)}>{s.label} {s.from}-{s.to}</Btn>)
                : (o.parts || []).map((p) => <span key={p.date} className="cap-deel" title={p.blocks.map((b) => b.join('-')).join(', ')}><b>{p.label}</b> {u(p.hours)}</span>)}
            </div>
            {res.mode !== 'blok' && o.end && <Btn s v={o === eerste ? 'p' : ''} icon={CalendarPlus} onClick={() => plannen(o, { blocks: o.parts.flatMap((p) => p.blocks.map(([a, b]) => ({ date: p.date, from: a, to: b }))), start: o.start, end: o.end }, f, voor, klaar)}>Inplannen</Btn>}
          </div>))}
      </div>
      <p className="cap-voet">{res.mode === 'blok' ? 'Klik op een moment om het in te plannen.' : 'Per dag staat hoeveel uur er past; de tijden (in de vrije stukken van de agenda) zie je als je de muis erop houdt.'}{d.agendaError ? ' Let op: zonder agenda\'s weet de app niet welke tijden bezet zijn.' : ''}</p>
    </div>);
}

// Inplannen: projecttaak toewijzen (met start/einde), service call op een ticket, of tijd vastzetten in de Outlook-agenda
async function plannen(o, plan, f, voor, klaar) {
  const r = await openModal((close) => <PlanVenster o={o} plan={plan} f={f} voor={voor} close={close} />, { wide: true });
  if (r) klaar();
}

function PlanVenster({ o, plan, f, voor, close }) {
  const blok = plan.blocks.length === 1 && f.mode === 'blok';
  const [soort, setSoort] = useState(voor?.taskId ? 'taak' : blok ? 'call' : 'agenda');
  const [wat, setWat] = useState(f.wat || voor?.title || '');
  const [q, setQ] = useState('');
  const [tickets, setTickets] = useState(null);
  const [ticket, setTicket] = useState(null);
  const [agenda, setAgenda] = useState(true);
  const tm = useRef(null);
  useEffect(() => {
    clearTimeout(tm.current);
    if (soort !== 'call' || q.trim().length < 3) { setTickets(null); return undefined; }
    tm.current = setTimeout(() => api('sd.zoek', { q: q.trim() }, { quiet: true }).then((r) => setTickets(r.tickets || [])).catch((e) => toast(`Tickets zoeken lukte niet: ${e.message}`, 'e')), 350);
    return () => clearTimeout(tm.current);
  }, [q, soort]);
  const uren = plan.blocks.reduce((s, b) => { const [ah, am] = b.from.split(':').map(Number); const [bh, bm] = b.to.split(':').map(Number); return s + (bh + bm / 60) - (ah + am / 60); }, 0);
  const doen = async () => {
    if (soort === 'taak') {
      const ok = await act('pr.taak', { projectId: voor.projectId, id: voor.taskId, assignedId: o.id, start: plan.start, end: plan.end }, { msg: 'Toewijzen en inplannen...' });
      if (!ok) return;
      const ag = agenda && plan.blocks.length ? await act('cap.reserveer', { resourceId: o.id, subject: `${voor.title} (${voor.project})`, blocks: plan.blocks }, { msg: 'In de agenda zetten...' }) : null;
      toast(`${voor.title}: ${o.name}, ${nl(plan.start)} t/m ${nl(plan.end)}.${ag?.error ? ` Agenda: ${ag.error}` : ''}`, ag?.error ? 'w' : 'g');
      close(true);
    } else if (soort === 'call') {
      if (!ticket) { toast('Kies het ticket.', 'e'); return; }
      const b = plan.blocks[0];
      const r = await act('sc.nieuw', { ticketId: ticket.id, who: String(o.id), start: `${b.date}T${b.from}`, end: `${b.date}T${b.to}`, description: wat || ticket.title }, { msg: 'Service call inplannen...' });
      if (!r) return;
      toast(`Service call ingepland voor ${o.name}${r.calendar ? ' (ook in de agenda)' : ''}.${r.calendarError ? ` Agenda: ${r.calendarError}` : ''}`, r.calendarError ? 'w' : 'g');
      close(true);
    } else {
      if (!wat.trim()) { toast('Beschrijf waarvoor de tijd is.', 'e'); return; }
      const r = await act('cap.reserveer', { resourceId: o.id, subject: wat.trim(), blocks: plan.blocks }, { msg: 'In de agenda zetten...' });
      if (!r) return;
      toast(r.error || `${r.blocks} blok(ken) in de agenda van ${o.name} gezet.`, r.error ? 'w' : 'g');
      close(true);
    }
  };
  return (
    <div className="cap-detail">
      <h3><CalendarPlus size={17} /> Inplannen bij {o.name}</h3>
      <div className="cap-blokken">{plan.blocks.map((b, i) => <span key={i} className="cap-deel"><b>{dagLang(b.date)}</b> {b.from}-{b.to}</span>)}</div>
      <p className="sub">Samen {u(uren)}.</p>
      <div className="tv-filter" style={{ margin: '10px 0' }}>
        {voor?.taskId && <button className={soort === 'taak' ? 'on' : ''} onClick={() => setSoort('taak')}>Projecttaak toewijzen</button>}
        {blok && <button className={soort === 'call' ? 'on' : ''} onClick={() => setSoort('call')}>Service call op een ticket</button>}
        <button className={soort === 'agenda' ? 'on' : ''} onClick={() => setSoort('agenda')}>Alleen in de Outlook-agenda</button>
      </div>
      {soort === 'taak' && (
        <>
          <p className="sub">De taak gaat op naam van {o.name}, met start {nl(plan.start)} en einde {nl(plan.end)} in Autotask.</p>
          <label className="cap-vink"><input type="checkbox" checked={agenda} onChange={(e) => setAgenda(e.target.checked)} /> Tijden ook vastzetten in de Outlook-agenda van {o.name}</label>
        </>)}
      {soort === 'call' && (
        <div className="cap-form">
          <label>Ticket (nummer of onderwerp)<input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setTicket(null); }} placeholder="Bijv. T20261204.0012" /></label>
          <label>Wat gaat er gebeuren<input value={wat} onChange={(e) => setWat(e.target.value)} /></label>
          {tickets && !ticket && (
            <div className="list cap-tickets">
              {tickets.slice(0, 8).map((t) => <div key={t.id} className="li" onClick={() => setTicket(t)}><span className="m"><b>{t.number} {t.title}</b><small>{t.company}</small></span></div>)}
              {!tickets.length && <div className="li empty">Geen ticket gevonden.</div>}
            </div>)}
          {ticket && <div className="cap-voor">Ticket <b>{ticket.number}</b> {ticket.title} <button className="linkknop" onClick={() => setTicket(null)}>ander ticket</button></div>}
          <p className="sub">Komt in Autotask als service call (ticket op Gepland) en in de Outlook-agenda van {o.name}.</p>
        </div>)}
      {soort === 'agenda' && (
        <div className="cap-form">
          <label>Waarvoor<input autoFocus value={wat} onChange={(e) => setWat(e.target.value)} placeholder="Onderwerp in de agenda" /></label>
          <p className="sub">De tijden komen als 'bezet' in de agenda van {o.name} en tellen daarna mee in de planning.</p>
        </div>)}
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={CalendarPlus} onClick={doen}>Inplannen</Btn></div>
    </div>);
}

// ---------------------------------------------------------------- overzicht per dag of week
function Raster({ d, mensen, ververs }) {
  const [soort, setSoort] = useState(() => lees('cap.raster', 'dag'));
  const [start, setStart] = useState(0);
  const kies = (s) => { setSoort(s); zet('cap.raster', s); setStart(0); };
  const PER = 10;
  const dagen = d.days.slice(start, start + PER);
  return (
    <div className="cap-raster-wrap">
      <div className="cap-raster-kop">
        <div className="tv-filter"><button className={soort === 'dag' ? 'on' : ''} onClick={() => kies('dag')}>Per dag</button><button className={soort === 'week' ? 'on' : ''} onClick={() => kies('week')}>Per week</button></div>
        {soort === 'dag' && (
          <span className="cap-blader">
            <Btn s icon={ChevronLeft} disabled={!start} onClick={() => setStart(Math.max(0, start - PER))} />
            <span>{dagen[0]?.label} t/m {dagen[dagen.length - 1]?.label}</span>
            <Btn s icon={ChevronRight} disabled={start + PER >= d.days.length} onClick={() => setStart(start + PER)} />
          </span>)}
        <span className="cap-legenda">
          <span><i className="ruim" /> ruim</span><span><i className="bijna" /> beperkt</span><span><i className="vol" /> bijna vol</span><span><i className="over" /> te veel</span>
          <span className="sep" /><span><i className="bt" /> tickets</span><span><i className="bp" /> projecten</span><span><i className="bc" /> service calls</span><span><i className="ba" /> agenda</span>
        </span>
      </div>
      <div className="cap-scroll">
        <table className="cap-raster">
          <thead>
            <tr>
              <th className="cap-naam">Medewerker</th>
              {soort === 'dag'
                ? dagen.map((x, i) => <th key={x.date} className={i && x.label.startsWith('ma') ? 'nwk' : ''}><b>{x.label.split(' ')[0]}</b><small>{x.label.split(' ')[1]}</small></th>)
                : d.weeks.map((w) => <th key={w.monday}><b>{w.label}</b><small>{w.range}</small></th>)}
            </tr>
          </thead>
          <tbody>
            {mensen.map((p) => (
              <tr key={p.id} className={`${p.id === d.me ? 'ik' : ''}${p.hidden ? ' verborgen' : ''}`}>
                <th className="cap-naam">
                  <button type="button" className="cap-persoon" onClick={async () => { if (await instellingen(p, d)) ververs(); }} title={d.canManage ? 'Instellingen voor deze medewerker' : ''}>
                    <b>{p.name}{p.id === d.me ? ' (jij)' : ''}</b>
                    <small>{p.norm} u/wk · tickets ~{String(p.ticketWeek).replace('.', ',')} u/wk{p.ticketFixed != null && p.ticketFixed !== '' ? ' (vast)' : ''} · {p.openTickets} open</small>
                  </button>
                </th>
                {(soort === 'dag' ? p.days.slice(start, start + PER) : p.weeks).map((x, i) => (
                  <td key={i} className={soort === 'dag' && i && x.label.startsWith('ma') ? 'nwk' : ''}>
                    <Cel x={x} onClick={async () => { if (await detail(p, x, soort === 'dag' ? null : d.weeks[i], d)) ververs(); }} />
                  </td>))}
              </tr>))}
          </tbody>
          <tfoot>
            <tr>
              <th className="cap-naam"><b><Users size={14} /> Team vrij</b></th>
              {(soort === 'dag' ? dagen : d.weeks).map((x) => <td key={x.date || x.monday}><div className="cap-team">{u(x.free)}</div></td>)}
            </tr>
          </tfoot>
        </table>
      </div>
    </div>);
}

function Cel({ x, onClick }) {
  const basis = Math.max(x.cap, x.load, 0.01);
  const pct = (n) => `${Math.min(100, (n / basis) * 100)}%`;
  return (
    <button type="button" className={`cap-cel ${stand(x)}`} onClick={onClick}>
      <span className="cap-vrij">{vrijTekst(x)}</span>
      {x.cap > 0 && <span className="cap-balk"><i className="t" style={{ width: pct(x.tickets) }} /><i className="p" style={{ width: pct(x.projects) }} /><i className="c" style={{ width: pct(x.calls) }} /><i className="a" style={{ width: pct(x.agenda) }} /></span>}
      {x.cap > 0 && <small>{u(x.load)} van {u(x.cap)}</small>}
    </button>);
}

// ---------------------------------------------------------------- opbouw van een dag of week
const tijd = (h) => `${String(Math.floor(h)).padStart(2, '0')}:${String(Math.round((h % 1) * 60)).padStart(2, '0')}`;
function plusDagen(iso, n) { const x = new Date(`${iso}T12:00:00`); x.setDate(x.getDate() + n); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; }

function detail(p, x, week, d) {
  const dagen = week ? p.days.filter((y) => y.date >= week.monday && y.date <= plusDagen(week.monday, 4)) : [x];
  return openModal((close) => (
    <div className="cap-detail">
      <h3>{p.name} · {week ? `${week.label} (${week.range})` : dagLang(x.date)}</h3>
      <div className="cap-som">
        <div><b>{u(x.cap)}</b><small>beschikbaar{x.absent ? ` (${u(x.absent)} afwezig)` : ''}</small></div>
        <div><b>{u(x.load)}</b><small>al gepland</small></div>
        <div className={x.free < 0 ? 'r' : 'g'}><b>{x.free < 0 ? `-${u(-x.free)}` : u(x.free)}</b><small>{x.free < 0 ? 'te veel' : 'vrij'}</small></div>
      </div>
      <table className="cap-opbouw">
        <tbody>
          <tr><td><i className="bt" /> Ticketwerk (verwacht)</td><td>{u(x.tickets)}</td><td className="mu">{p.ticketFixed != null && p.ticketFixed !== '' ? `vast ${p.ticketFixed} u per week` : `gebruikelijk ${String(p.ticketWeek).replace('.', ',')} u per week (laatste ${d.historyWeeks} weken)${p.ticketCapped ? ', begrensd op 80% van de contracturen' : ''}`}</td></tr>
          <tr><td><i className="bp" /> Projecttaken</td><td>{u(x.projects)}</td><td className="mu">restant gelijk verdeeld tot de einddatum</td></tr>
          <tr><td><i className="bc" /> Service calls</td><td>{u(x.calls)}</td><td /></tr>
          <tr><td><i className="ba" /> Outlook-agenda</td><td>{u(x.agenda)}</td><td className="mu">afspraken op 'bezet', binnen 08-17</td></tr>
        </tbody>
      </table>
      {dagen.map((y) => {
        const taken = y.tasks || [];
        const items = y.items || [];
        if (!taken.length && !items.length) return week ? null : <p key={y.date} className="sub">Geen afspraken of projecttaken op deze dag.</p>;
        return (
          <div key={y.date} className="cap-dag">
            {week && <h4>{dagLang(y.date)} <span>{vrijTekst(y)}</span></h4>}
            <ul className="cap-lijst">
              {items.map((a, i) => (
                <li key={`i${i}`}>
                  <span className={`cap-soort ${a.kind}`}>{a.kind === 'call' ? 'service call' : a.kind === 'agenda' ? 'agenda' : 'afwezig'}</span>
                  <span>{a.time || (a.from ? `${nl(a.from)} t/m ${nl(a.to)}` : '')}</span>
                  <small>{a.text}</small>
                  {a.kind === 'absent' && (d.canManage || p.id === d.me) && <Btn s onClick={async () => { if (await act('cap.afwezig.weg', { resourceId: p.id, id: a.id }, { msg: 'Weghalen...' })) { toast('Afwezigheid weggehaald', 'g'); close(true); } }}>Weghalen</Btn>}
                </li>))}
              {taken.map((t) => (
                <li key={`t${t.id}`}>
                  <span className="cap-soort taak">project</span>
                  <button type="button" className="linkknop" onClick={() => { close(); naarProject(t.projectId); }}>{t.title}</button>
                  <small>{t.project}{t.company ? ` · ${t.company}` : ''}</small>
                  {t.late && <Chip k="r">te laat</Chip>}
                  <b>{u(t.hours)}</b>
                </li>))}
            </ul>
          </div>);
      })}
      {!week && x.gaps?.length > 0 && <p className="sub">Vrij in de agenda: {x.gaps.map(([a, b]) => `${tijd(a)}-${tijd(b)}`).join(', ')}</p>}
      <div className="foot">
        {(d.canManage || p.id === d.me) && <Btn icon={Plane} onClick={async () => { if (await afwezigheid(d, p.id, x.date || week?.monday)) close(true); }}>Afwezigheid invullen</Btn>}
        <Btn v="p" onClick={() => close()}>Sluiten</Btn>
      </div>
    </div>), { wide: true });
}

// ---------------------------------------------------------------- afwezigheid
function afwezigheid(d, rid, vanaf) {
  const ik = d.people.find((p) => p.id === d.me);
  const keuze = d.canManage ? d.people.filter((p) => !p.hidden) : ik ? [ik] : [];
  if (!keuze.length) { toast('Je staat zelf niet in de planning (geen Autotask-medewerker gevonden).', 'e'); return Promise.resolve(false); }
  return openModal((close) => <AfwezigVenster keuze={keuze} rid={rid || ik?.id || keuze[0].id} vanaf={vanaf} close={close} />);
}

function AfwezigVenster({ keuze, rid, vanaf, close }) {
  const vandaag = vandaagIso();
  const [f, setF] = useState({ resourceId: rid, from: vanaf && vanaf > vandaag ? vanaf : vandaag, to: '', reason: 'Vakantie', hours: '' });
  const ver = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const opslaan = async () => { if (await act('cap.afwezig.set', { ...f, to: f.to || f.from }, { msg: 'Opslaan...' })) { toast('Afwezigheid vastgelegd', 'g'); close(true); } };
  return (
    <div className="cap-detail">
      <h3><Plane size={17} /> Afwezigheid invullen</h3>
      <p className="sub">Vakantie, cursus, ziekte of een vrije middag. Staat het al in Outlook als 'afwezig', dan telt dat vanzelf mee.</p>
      <div className="cap-form">
        <label>Medewerker<select value={f.resourceId} onChange={ver('resourceId')}>{keuze.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label>Reden<select value={f.reason} onChange={ver('reason')}>{['Vakantie', 'Vrij', 'Cursus', 'Ziek', 'Bijzonder verlof', 'Anders'].map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>Van<input type="date" value={f.from} onChange={ver('from')} /></label>
        <label>Tot en met<input type="date" value={f.to} min={f.from} onChange={ver('to')} /></label>
        <label>Uren per dag<input type="number" min="0.5" max="12" step="0.5" value={f.hours} onChange={ver('hours')} placeholder="hele dag" /></label>
      </div>
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" onClick={opslaan} disabled={!f.from}>Opslaan</Btn></div>
    </div>);
}

// ---------------------------------------------------------------- instellingen per medewerker (directie)
function instellingen(p, d) {
  if (!d.canManage) return Promise.resolve(false);
  return openModal((close) => <InstelVenster p={p} d={d} close={close} />);
}

function InstelVenster({ p, d, close }) {
  const [uren, setUren] = useState(p.ticketFixed ?? '');
  const opslaan = async (extra) => { if (await act('cap.instelling.set', { resourceId: p.id, ticketHours: uren === '' ? null : uren, ...extra }, { msg: 'Opslaan...' })) { toast('Opgeslagen', 'g'); close(true); } };
  return (
    <div className="cap-detail">
      <h3><Settings size={17} /> {p.name}</h3>
      <p className="sub">Contracturen: {p.norm} uur per week{p.normKnown ? '' : ' (aangenomen)'}. Ticketuren per week, laatste {d.historyWeeks} weken (nieuwste eerst): {(p.ticketHistory || []).map((x) => String(x).replace('.', ',')).join(' · ') || 'geen'}.</p>
      <div className="cap-form">
        <label>Vast ticketwerk per week (uren)<input type="number" min="0" max="60" step="1" value={uren} onChange={(e) => setUren(e.target.value)} placeholder={`leeg = gebruikelijk (${p.ticketWeek})`} /></label>
      </div>
      <p className="sub">Bijvoorbeeld voor wie vast de L1-queue doet: zet de uren die daarvoor vrij moeten blijven.</p>
      <div className="foot">
        <Btn onClick={() => opslaan({ exclude: true })}>Niet in de planning</Btn>
        <Btn onClick={() => close()}>Annuleren</Btn>
        <Btn v="p" onClick={() => opslaan({})}>Opslaan</Btn>
      </div>
    </div>);
}

// ---------------------------------------------------------------- taken zonder behandelaar
function Toewijzen({ d, inplannen }) {
  if (!d.unassigned.length) return null;
  return (
    <section className="cap-blok">
      <h3><UserCheck size={17} /> Projecttaken zonder behandelaar <Chip>{d.unassigned.length}</Chip></h3>
      <p className="sub">Klik op Inplannen: de app zoekt wie het voor de einddatum kan doen (wie al aan het project werkt staat erbij) en zet het in Autotask en de agenda.</p>
      <div className="cap-taken">
        {d.unassigned.map((t) => (
          <div key={t.id} className="cap-taak">
            <div className="cap-taak-tx">
              <button type="button" className="linkknop" onClick={() => naarProject(t.projectId)}><b>{t.title}</b></button>
              <small><BriefcaseBusiness size={12} /> {t.project}{t.company ? ` · ${t.company}` : ''}{t.endDate ? ` · einde ${nl(t.endDate)}` : ' · geen einddatum'}{t.late ? ' (te laat)' : ''} · {t.remaining != null ? `${u(t.remaining)} werk` : 'geen schatting'}</small>
            </div>
            <Btn s icon={CalendarPlus} disabled={!t.remaining} title={t.remaining ? '' : 'Vul eerst een schatting in (onderaan)'}
              onClick={() => inplannen({ taskId: t.id, projectId: t.projectId, title: t.title, project: t.project, company: t.company, hours: t.remaining, mode: 'werk',
                from: t.start ? String(t.start).slice(0, 10) : '', until: t.late ? '' : t.endDate, inProject: t.inProject })}>Inplannen</Btn>
          </div>))}
      </div>
    </section>);
}

// ---------------------------------------------------------------- schattingen en te late taken
function TeRegelen({ d, ververs }) {
  const [waarde, setWaarde] = useState({});
  const lijst = [...d.noEstimate.map((t) => ({ ...t, soort: 'est' })), ...d.late.filter((t) => t.assignedId).map((t) => ({ ...t, soort: 'laat' }))];
  if (!lijst.length) return null;
  const naam = (id) => d.people.find((p) => p.id === id)?.name || '';
  const opslaan = async (t) => {
    const v = waarde[`${t.soort}${t.id}`];
    if (!v) return;
    if (await act('pr.taak', { projectId: t.projectId, id: t.id, ...(t.soort === 'est' ? { estimated: v } : { end: v }) }, { msg: 'Opslaan...' })) { toast(t.soort === 'est' ? 'Schatting opgeslagen' : 'Nieuwe einddatum opgeslagen', 'g'); ververs(); }
  };
  return (
    <section className="cap-blok">
      <h3><AlertTriangle size={17} /> Even regelen voor een kloppende planning</h3>
      <p className="sub">Zonder schatting telt een taak niet mee; een taak over de einddatum staat nu over de komende dagen verdeeld. Vul het hier direct in.</p>
      <div className="cap-taken">
        {lijst.map((t) => {
          const k = `${t.soort}${t.id}`;
          return (
            <div key={k} className="cap-taak">
              <div className="cap-taak-tx">
                <button type="button" className="linkknop" onClick={() => naarProject(t.projectId)}><b>{t.title}</b></button>
                <small>{t.project}{t.company ? ` · ${t.company}` : ''}{t.assignedId ? ` · ${naam(t.assignedId)}` : ' · geen behandelaar'}</small>
              </div>
              <div className="cap-voorstel">
                {t.soort === 'est'
                  ? <><Chip k="o">geen schatting</Chip><input type="number" min="0.5" step="0.5" placeholder="uren" value={waarde[k] || ''} onChange={(e) => setWaarde((x) => ({ ...x, [k]: e.target.value }))} /></>
                  : <><Chip k="r">einde was {nl(t.endDate)}{t.remaining ? `, nog ${u(t.remaining)}` : ''}</Chip><input type="date" value={waarde[k] || ''} min={vandaagIso()} onChange={(e) => setWaarde((x) => ({ ...x, [k]: e.target.value }))} /></>}
                <Btn s disabled={!waarde[k]} onClick={() => opslaan(t)}>Opslaan</Btn>
              </div>
            </div>);
        })}
      </div>
    </section>);
}
