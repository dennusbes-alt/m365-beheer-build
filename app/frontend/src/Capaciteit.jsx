// Capaciteitsplanner (v2.116.9): per medewerker per week beschikbaar tegenover gepland (ticketwerk, projecttaken, service calls).
// Rekenwerk in de backend (h_capaciteit.py); hier: weekraster als heatmap, signalen en direct actie (toewijzen, schatten, opnieuw plannen, afwezigheid).
import { useEffect, useState } from 'react';
import { AlertTriangle, BriefcaseBusiness, CalendarOff, CalendarRange, Gauge, Plane, RefreshCw, Settings, UserCheck, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { Kpi, KpiRij } from './Rijk.jsx';

const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };
const u = (n) => `${Math.round((n || 0) * 10) / 10} u`;
const dag = (s) => { if (!s) return ''; const [y, m, d] = s.slice(0, 10).split('-'); return `${d}-${m}`; };
const naarProject = (id) => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: id } }));

// Kleur van een cel: groen ruim, oranje vol, rood overboekt; grijs = niet beschikbaar
export function niveau(w) {
  if (!w.cap) return w.load ? 'over' : 'weg';
  if (w.pct > 100) return 'over';
  if (w.pct >= 85) return 'vol';
  if (w.pct >= 70) return 'bijna';
  return 'ruim';
}

export default function Capaciteit() {
  const [weken, setWeken] = useState(() => Number(lees('cap.weken', '6')) || 6);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  const laad = async (vers) => {
    setBezig(true);
    try { setD(await api('cap.overzicht', { weeks: weken, fresh: !!vers }, { quiet: true })); setFout(''); } catch (e) { setFout(e.message); }
    setBezig(false);
  };
  useEffect(() => { laad(false); try { localStorage.setItem('cap.weken', String(weken)); } catch { /* geen opslag */ } }, [weken]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return fout ? <Msg kind="err">{fout}</Msg> : <Loading text="Capaciteit berekenen (projecttaken, ticketwerk en service calls)..." />;
  const w0 = d.weeks[0] || {};
  const over = d.people.filter((p) => p.weeks.some((w) => w.cap && w.pct > 100));
  const onUit = d.unassigned.reduce((s, t) => s + (t.remaining || 0), 0);
  const ververs = () => laad(true);
  return (
    <div className="cap">
      <div className="cap-kop">
        <div>
          <h3><Gauge size={18} /> Capaciteit van het team</h3>
          <p className="sub">Beschikbare uren (contracturen min afwezigheid) tegenover wat er al gepland staat: verwacht ticketwerk (gemiddelde van de laatste {d.historyWeeks} weken), resterende uren van projecttaken, service calls en afspraken in de Outlook-agenda (bezet; 'afwezig' telt als afwezigheid). Klik op een cel voor de opbouw.</p>
        </div>
        <div className="cap-knoppen">
          <select value={weken} onChange={(e) => setWeken(Number(e.target.value))} title="Hoe ver vooruit">
            {[4, 6, 8, 12].map((n) => <option key={n} value={n}>{n} weken</option>)}
          </select>
          <Btn icon={Plane} onClick={async () => { if (await afwezigheid(d)) ververs(); }}>Afwezigheid</Btn>
          <Btn icon={RefreshCw} onClick={ververs} disabled={bezig}>{bezig ? 'Bezig...' : 'Vernieuwen'}</Btn>
        </div>
      </div>
      {fout && <Msg kind="warn">{fout}</Msg>}
      <KpiRij>
        <Kpi icon={Gauge} k={w0.pct > 100 ? 'r' : w0.pct >= 85 ? 'o' : 'g'} n={w0.pct != null ? `${w0.pct}%` : '-'} l={`Bezetting ${w0.label || 'deze week'}`} s={`${u(w0.load)} van ${u(w0.cap)}`} />
        <Kpi icon={CalendarRange} k="b" n={u(Math.max(0, w0.free || 0))} l="Nog vrij deze week" s={d.weeks[1] ? `volgende week ${u(Math.max(0, d.weeks[1].free))}` : ''} />
        <Kpi icon={UserCheck} k={d.unassigned.length ? 'o' : 'g'} n={d.unassigned.length} l="Taken zonder behandelaar" s={onUit ? `${u(onUit)} werk` : ''} />
        <Kpi icon={AlertTriangle} k={over.length ? 'r' : 'g'} n={over.length} l="Overboekt in de planning" s={over.length ? over.map((p) => p.name.split(' ')[0]).join(', ') : 'niemand'} />
      </KpiRij>
      {d.signals.length > 0 && (
        <div className="cap-signalen">
          {d.signals.map((s, i) => <div key={i} className={`cap-sig ${s.level}`}>{s.text}</div>)}
        </div>)}
      <Raster d={d} ververs={ververs} />
      {d.agendaError && <p className="cap-voet">{d.agendaError}</p>}
      {d.assumedNorm?.length > 0 && <p className="cap-voet">Geen contracturen bekend voor {d.assumedNorm.join(', ')}: gerekend met 40 uur. Contracturen stel je in onder Instellingen &gt; Contracturen.</p>}
      <Toewijzen d={d} ververs={ververs} />
      <TeRegelen d={d} ververs={ververs} />
      <p className="cap-voet">Stand Autotask van {d.at} (wordt 10 minuten hergebruikt; Vernieuwen haalt alles opnieuw op).</p>
    </div>);
}

// ---------------------------------------------------------------- weekraster (heatmap)
function Raster({ d, ververs }) {
  return (
    <div className="cap-raster-wrap">
      <table className="cap-raster">
        <thead>
          <tr>
            <th className="cap-naam">Medewerker</th>
            {d.weeks.map((w) => <th key={w.monday}><b>{w.label}</b><small>{w.range}</small></th>)}
          </tr>
        </thead>
        <tbody>
          {d.people.map((p) => (
            <tr key={p.id} className={p.id === d.me ? 'ik' : ''}>
              <th className="cap-naam">
                <button type="button" className="cap-persoon" onClick={async () => { if (await instellingen(p, d)) ververs(); }} title={d.canManage ? 'Instellingen voor deze medewerker' : 'Details'}>
                  <b>{p.name}{p.id === d.me ? ' (jij)' : ''}</b>
                  <small>{p.norm} u/week · {p.openTickets} open tickets · tickets ~{p.ticketFixed != null && p.ticketFixed !== '' ? `${p.ticketFixed} (vast)` : p.ticketAvg} u/wk</small>
                </button>
              </th>
              {p.weeks.map((w, i) => (
                <td key={i}>
                  <button type="button" className={`cap-cel ${niveau(w)}`} onClick={async () => { if (await celDetail(p, w, d.weeks[i], d)) ververs(); }}>
                    {w.cap || w.load ? (
                      <>
                        <span className="cap-pct">{w.cap ? `${w.pct}%` : 'weg'}</span>
                        <span className="cap-balk"><i className="t" style={{ width: `${Math.min(100, (w.tickets / (w.cap || w.load || 1)) * 100)}%` }} /><i className="p" style={{ width: `${Math.min(100, (w.projects / (w.cap || w.load || 1)) * 100)}%` }} /><i className="c" style={{ width: `${Math.min(100, (w.calls / (w.cap || w.load || 1)) * 100)}%` }} /><i className="a" style={{ width: `${Math.min(100, (w.agenda / (w.cap || w.load || 1)) * 100)}%` }} /></span>
                        <small>{w.free >= 0 ? `${u(w.free)} vrij` : `${u(-w.free)} te veel`}</small>
                      </>) : <span className="cap-pct mu">weg</span>}
                    {w.absent > 0 && w.cap > 0 && <CalendarOff size={12} className="cap-afw" />}
                  </button>
                </td>))}
            </tr>))}
        </tbody>
        <tfoot>
          <tr>
            <th className="cap-naam"><b><Users size={14} /> Team</b><small>niet toegewezen werk eronder</small></th>
            {d.weeks.map((w) => (
              <td key={w.monday}>
                <div className={`cap-cel team ${niveau(w)}`}>
                  <span className="cap-pct">{w.pct != null ? `${w.pct}%` : '-'}</span>
                  <small>{u(w.load)} / {u(w.cap)}</small>
                  {w.unassigned > 0 && <small className="cap-open">+{u(w.unassigned)} open</small>}
                </div>
              </td>))}
          </tr>
        </tfoot>
      </table>
      <div className="cap-legenda">
        <span><i className="ruim" /> minder dan 70%</span><span><i className="bijna" /> 70-85%</span><span><i className="vol" /> 85-100%</span><span><i className="over" /> overboekt</span>
        <span className="sep" /><span><i className="bt" /> ticketwerk</span><span><i className="bp" /> projecttaken</span><span><i className="bc" /> service calls</span><span><i className="ba" /> Outlook-agenda</span>
      </div>
    </div>);
}

// ---------------------------------------------------------------- opbouw van een cel
function celDetail(p, w, wk, d) {
  return openModal((close) => (
    <div className="cap-detail">
      <h3>{p.name} · {wk.label} <small>{wk.range}</small></h3>
      <div className="cap-som">
        <div><b>{u(w.cap)}</b><small>beschikbaar{w.absent ? ` (${u(w.absent)} afwezig)` : ''}</small></div>
        <div><b>{u(w.load)}</b><small>gepland</small></div>
        <div className={w.free < 0 ? 'r' : 'g'}><b>{w.free < 0 ? `-${u(-w.free)}` : u(w.free)}</b><small>{w.free < 0 ? 'te veel' : 'vrij'}</small></div>
      </div>
      <h4>Ticketwerk <span>{u(w.tickets)}</span></h4>
      <p className="sub">{p.ticketFixed != null && p.ticketFixed !== '' ? `Vast ingesteld op ${p.ticketFixed} uur per week` : `Gemiddeld ${p.ticketAvg} uur per week geboekt op tickets in de laatste ${d.historyWeeks} weken`}, naar rato van de beschikbare dagen.</p>
      <h4>Projecttaken <span>{u(w.projects)}</span></h4>
      {w.tasks.length ? (
        <ul className="cap-lijst">
          {w.tasks.map((t) => (
            <li key={t.id}>
              <button type="button" className="linkknop" onClick={() => { close(); naarProject(t.projectId); }}>{t.title}</button>
              <small>{t.project}{t.company ? ` · ${t.company}` : ''}</small>
              {t.late && <Chip k="r">te laat</Chip>}
              <b>{u(t.hours)}</b>
            </li>))}
        </ul>) : <p className="sub">Geen projecttaken in deze week.</p>}
      <h4>Service calls <span>{u(w.calls)}</span></h4>
      {w.callList.length ? <ul className="cap-lijst">{w.callList.map((c) => <li key={c.id}><span>{c.when}</span><small>{c.text}</small><b>{u(c.hours)}</b></li>)}</ul> : <p className="sub">Geen service calls.</p>}
      <h4>Outlook-agenda <span>{u(w.agenda)}</span></h4>
      {w.agendaList.length ? (
        <ul className="cap-lijst">
          {w.agendaList.map((a, i) => <li key={i}><span>{a.when}</span><small>{a.text}</small>{a.oof ? <Chip k="o">afwezig</Chip> : null}<b>{a.allDay ? 'hele dag' : u(a.hours)}</b></li>)}
        </ul>) : <p className="sub">{d.agendaError ? 'Agenda niet beschikbaar.' : 'Geen afspraken (bezet of afwezig) binnen werktijd.'}</p>}
      {w.absentList.length > 0 && (
        <>
          <h4>Afwezig</h4>
          <ul className="cap-lijst">
            {w.absentList.map((a) => (
              <li key={a.id}><span>{dag(a.from)}{a.to !== a.from ? ` t/m ${dag(a.to)}` : ''}</span><small>{a.reason}</small>
                {(d.canManage || p.id === d.me) && <Btn s onClick={async () => { if (await act('cap.afwezig.weg', { resourceId: p.id, id: a.id }, { msg: 'Weghalen...' })) { toast('Afwezigheid weggehaald', 'g'); close(true); } }}>Weghalen</Btn>}
              </li>))}
          </ul>
        </>)}
      <div className="foot">
        {(d.canManage || p.id === d.me) && <Btn icon={Plane} onClick={async () => { if (await afwezigheid(d, p.id, wk.monday)) close(true); }}>Afwezigheid invullen</Btn>}
        <Btn v="p" onClick={() => close()}>Sluiten</Btn>
      </div>
    </div>), { wide: true });
}

// ---------------------------------------------------------------- afwezigheid
function afwezigheid(d, rid, vanaf) {
  const ik = d.people.find((p) => p.id === d.me);
  const keuze = d.canManage ? d.people : ik ? [ik] : [];
  if (!keuze.length) { toast('Je staat zelf niet in de planning (geen Autotask-medewerker gevonden).', 'r'); return Promise.resolve(false); }
  return openModal((close) => <AfwezigVenster keuze={keuze} rid={rid || ik?.id || keuze[0].id} vanaf={vanaf} close={close} />);
}

function AfwezigVenster({ keuze, rid, vanaf, close }) {
  const vandaag = new Date().toISOString().slice(0, 10);
  const [f, setF] = useState({ resourceId: rid, from: vanaf && vanaf > vandaag ? vanaf : vandaag, to: '', reason: 'Vakantie', hours: '' });
  const zet = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const opslaan = async () => {
    const r = await act('cap.afwezig.set', { ...f, to: f.to || f.from }, { msg: 'Opslaan...' });
    if (r) { toast('Afwezigheid vastgelegd', 'g'); close(true); }
  };
  return (
    <div className="cap-detail">
      <h3><Plane size={17} /> Afwezigheid invullen</h3>
      <p className="sub">Vakantie, cursus, ziekte of een vrije middag. Telt direct mee in de planning van iedereen.</p>
      <div className="cap-form">
        <label>Medewerker<select value={f.resourceId} onChange={zet('resourceId')}>{keuze.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label>Reden<select value={f.reason} onChange={zet('reason')}>{['Vakantie', 'Vrij', 'Cursus', 'Ziek', 'Bijzonder verlof', 'Anders'].map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>Van<input type="date" value={f.from} onChange={zet('from')} /></label>
        <label>Tot en met<input type="date" value={f.to} min={f.from} onChange={zet('to')} placeholder="zelfde dag" /></label>
        <label>Uren per dag<input type="number" min="0.5" max="12" step="0.5" value={f.hours} onChange={zet('hours')} placeholder="hele dag" /></label>
      </div>
      <div className="foot">
        <Btn onClick={() => close()}>Annuleren</Btn>
        <Btn v="p" onClick={opslaan} disabled={!f.from}>Opslaan</Btn>
      </div>
    </div>);
}

// ---------------------------------------------------------------- instellingen per medewerker (directie)
function instellingen(p, d) {
  if (!d.canManage) return Promise.resolve(false);
  return openModal((close) => <InstelVenster p={p} close={close} />);
}

function InstelVenster({ p, close }) {
  const [uren, setUren] = useState(p.ticketFixed ?? '');
  const opslaan = async (extra) => {
    if (await act('cap.instelling.set', { resourceId: p.id, ticketHours: uren === '' ? null : uren, ...extra }, { msg: 'Opslaan...' })) { toast('Opgeslagen', 'g'); close(true); }
  };
  return (
    <div className="cap-detail">
      <h3><Settings size={17} /> {p.name}</h3>
      <p className="sub">Contracturen: {p.norm} uur per week{p.normKnown ? '' : ' (aangenomen)'}. Ticketwerk de laatste weken: gemiddeld {p.ticketAvg} uur per week.</p>
      <div className="cap-form">
        <label>Vast ticketwerk per week (uren)<input type="number" min="0" max="60" step="1" value={uren} onChange={(e) => setUren(e.target.value)} placeholder={`leeg = gemiddelde (${p.ticketAvg})`} /></label>
      </div>
      <p className="sub">Handig voor wie bijvoorbeeld vast de L1-queue doet: zet dan de uren die daarvoor gereserveerd moeten blijven.</p>
      <div className="foot">
        <Btn onClick={() => opslaan({ exclude: true })}>Niet in de planning tonen</Btn>
        <Btn onClick={() => close()}>Annuleren</Btn>
        <Btn v="p" onClick={() => opslaan({})}>Opslaan</Btn>
      </div>
    </div>);
}

// ---------------------------------------------------------------- taken zonder behandelaar: voorstel en toewijzen
function Toewijzen({ d, ververs }) {
  const [bezig, setBezig] = useState(0);
  if (!d.unassigned.length) return null;
  const wijs = async (t, rid, naam) => {
    setBezig(t.id);
    const ok = await act('pr.taak', { projectId: t.projectId, id: t.id, assignedId: rid }, { msg: 'Toewijzen...' });
    setBezig(0);
    if (ok) { toast(`${t.title} toegewezen aan ${naam}`, 'g'); ververs(); }
  };
  return (
    <section className="cap-blok">
      <h3><UserCheck size={17} /> Taken zonder behandelaar <Chip>{d.unassigned.length}</Chip></h3>
      <p className="sub">Voorstel: wie in de weken van de taak de meeste vrije uren heeft. Wie al aan hetzelfde project werkt, krijgt voorrang.</p>
      <div className="cap-taken">
        {d.unassigned.map((t) => (
          <div key={t.id} className="cap-taak">
            <div className="cap-taak-tx">
              <button type="button" className="linkknop" onClick={() => naarProject(t.projectId)}><b>{t.title}</b></button>
              <small><BriefcaseBusiness size={12} /> {t.project}{t.company ? ` · ${t.company}` : ''} · {dag(t.from)} t/m {dag(t.to)}{t.noEnd ? ' (geen einddatum)' : ''} · {t.remaining != null ? `${u(t.remaining)} te doen` : 'geen schatting'}</small>
            </div>
            <div className="cap-voorstel">
              {(t.suggest || []).map((s, i) => (
                <Btn key={s.id} s v={i === 0 ? 'p' : ''} disabled={bezig === t.id} onClick={() => wijs(t, s.id, s.name)} title={s.inProject ? 'Werkt al aan dit project' : ''}>
                  {s.name} <small>({u(s.free)} vrij{s.inProject ? ', in project' : ''})</small>
                </Btn>))}
              <select value="" disabled={bezig === t.id} onChange={(e) => { const p = d.people.find((x) => String(x.id) === e.target.value); if (p) wijs(t, p.id, p.name); }}>
                <option value="">Iemand anders...</option>
                {d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
          </div>))}
      </div>
    </section>);
}

// ---------------------------------------------------------------- te regelen: schattingen en te late taken
function TeRegelen({ d, ververs }) {
  const [waarde, setWaarde] = useState({});
  const lijst = [...d.noEstimate.map((t) => ({ ...t, soort: 'est' })), ...d.late.filter((t) => t.assignedId).map((t) => ({ ...t, soort: 'laat' }))];
  if (!lijst.length) return null;
  const naam = (id) => d.people.find((p) => p.id === id)?.name || '';
  const opslaan = async (t) => {
    const v = waarde[`${t.soort}${t.id}`];
    if (!v) return;
    const body = t.soort === 'est' ? { estimated: v } : { end: v };
    if (await act('pr.taak', { projectId: t.projectId, id: t.id, ...body }, { msg: 'Opslaan...' })) { toast(t.soort === 'est' ? 'Schatting opgeslagen' : 'Nieuwe einddatum opgeslagen', 'g'); ververs(); }
  };
  return (
    <section className="cap-blok">
      <h3><AlertTriangle size={17} /> Even regelen voor een kloppende planning</h3>
      <p className="sub">Zonder schatting telt een taak niet mee; een taak over de einddatum drukt helemaal op deze week. Vul het hier direct in.</p>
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
                  : <><Chip k="r">over de einddatum{t.remaining ? `, nog ${u(t.remaining)}` : ''}</Chip><input type="date" value={waarde[k] || ''} min={new Date().toISOString().slice(0, 10)} onChange={(e) => setWaarde((x) => ({ ...x, [k]: e.target.value }))} /></>}
                <Btn s v="p" disabled={!waarde[k]} onClick={() => opslaan(t)}>Opslaan</Btn>
              </div>
            </div>);
        })}
      </div>
    </section>);
}
