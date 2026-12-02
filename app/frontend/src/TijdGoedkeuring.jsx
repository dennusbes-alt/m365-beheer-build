// Tijd goedkeuren (Servicedesk > Tijd goedkeuren): de goedkeurder ziet de ingediende weken van zijn mensen, bekijkt de tijdregels
// en keurt goed of af (met reden; de medewerker krijgt een mail). Pas na goedkeuring gaat de tijd verder: Approve & Post in Autotask
// en Goedkeuren in Facturatie. Directie: inrichten wie wie goedkeurt, en herstellen van tijd die te vroeg was goedgekeurd.
import { useEffect, useState } from 'react';
import { CalendarCheck, CheckCircle2, ChevronDown, ChevronRight, RefreshCw, Settings, ShieldAlert, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading } from './ui.jsx';
import { openTicket } from './store.jsx';

const nr = (w) => +String(w).slice(6);
const uur = (h) => `${Math.floor(h || 0)}:${String(Math.round(((h || 0) % 1) * 60)).padStart(2, '0')}`;
const DAG = ['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo'];
const dmj = (s) => String(s || '').slice(0, 10).split('-').reverse().join('-');

function WeekDetail({ x }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('tg.week', { resourceId: x.resourceId, week: x.week }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, [x.resourceId, x.week]);
  if (!d) return <Loading text="Tijdregels ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  return (
    <div className="tg-detail">
      <div className="tg-dagen">{d.days.map((h, i) => <span key={i} className={h ? '' : 'leeg'}><small>{DAG[i]}</small><b>{uur(h)}</b></span>)}<span className="tot"><small>totaal</small><b>{uur(d.hours)}</b></span></div>
      {d.changed && <Msg kind="warn">Er zijn tijdregels bijgekomen of weggehaald sinds het indienen.</Msg>}
      <div className="list">
        {d.entries.map((e) => (
          <div key={e.id} className="li" style={{ cursor: 'default', alignItems: 'flex-start' }}>
            <span className="tg-tijd">{new Date(e.start).toLocaleDateString('nl-NL', { weekday: 'short', day: 'numeric' })}<br /><b>{new Date(e.start).toTimeString().slice(0, 5)}-{new Date(e.end).toTimeString().slice(0, 5)}</b></span>
            <span className="m"><b>{e.ref ? `${e.ref} · ` : ''}{e.title}</b>{e.company ? <span className="hint" style={{ margin: 0 }}> · {e.company}</span> : null}
              <div className="hint" style={{ margin: '2px 0 0', whiteSpace: 'pre-wrap' }}>{e.notes || <i>geen omschrijving</i>}</div></span>
            <span className="tg-uren">{uur(e.hours)}</span>
            {e.kind === 'ticket' && e.refId && <Btn s onClick={() => openTicket(e.refId)}>Ticket</Btn>}
          </div>))}
        {!d.entries.length && <div className="hint">Geen tijd geboekt in deze week.</div>}
      </div>
    </div>);
}

function Afkeuren({ x, close }) {
  const [r, setR] = useState('');
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><XCircle size={18} />Week {nr(x.week)} van {x.name} afkeuren</h3>
      <div className="hint" style={{ marginTop: 0 }}>{x.name} krijgt een mail en een melding, past de tijd aan en dient de week opnieuw in.</div>
      <label className="f">Wat moet er anders?</label>
      <textarea rows={4} autoFocus value={r} onChange={(e) => setR(e.target.value)} placeholder="Bijv. dinsdag mist een omschrijving bij ticket T2026...; vrijdag 2 uur te veel" />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={r.trim().length < 3} onClick={() => close(r.trim())}>Afkeuren</button></div>
    </>);
}

function Rij({ x, vink, onVink, laad, magBesluiten }) {
  const [open, setOpen] = useState(false);
  const afkeuren = async () => {
    const r = await openModal((close) => <Afkeuren x={x} close={close} />);
    if (!r) return;
    const y = await act('tg.afkeuren', { resourceId: x.resourceId, week: x.week, reason: r }, { msg: 'Afkeuren...' });
    if (y) { toast(y.mailError ? `Afgekeurd; mail niet verstuurd: ${y.mailError}` : 'Afgekeurd; de medewerker krijgt een mail.', y.mailError ? 'e' : 'g'); laad(); }
  };
  const goed = async () => { if (await act('tg.goedkeuren', { items: [{ resourceId: x.resourceId, week: x.week }] }, { msg: 'Goedkeuren...' })) { toast(`Week ${nr(x.week)} van ${x.name} goedgekeurd.`, 'g'); laad(); } };
  return (
    <div className="tg-rij">
      <div className="tg-rij-kop">
        {magBesluiten && onVink && <input type="checkbox" checked={vink} onChange={onVink} />}
        <button type="button" className="linkknop" onClick={() => setOpen(!open)}>{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button>
        <span className="m" onClick={() => setOpen(!open)} style={{ cursor: 'pointer' }}><b>{x.name}</b> · week {nr(x.week)}
          <div className="hint" style={{ margin: 0 }}>{x.status === 'ingediend' ? `Ingediend ${dmj(x.submittedAt)}` : x.status === 'goedgekeurd' ? `Goedgekeurd door ${x.approvedBy} op ${dmj(x.approvedAt)}`
            : x.status === 'afgekeurd' ? `Afgekeurd: ${x.reason || ''}` : 'Nog niet ingediend'}</div></span>
        {x.hours != null && <b className="tg-uren">{uur(x.hours)}</b>}
        {magBesluiten && x.status !== 'goedgekeurd' && <Btn s v="p" icon={CheckCircle2} onClick={goed}>Goedkeuren</Btn>}
        {magBesluiten && <Btn s icon={XCircle} onClick={afkeuren}>Afkeuren</Btn>}
      </div>
      {open && <WeekDetail x={x} />}
    </div>);
}

function Inrichten({ close }) {
  const [d, setD] = useState(null);
  const [v, setV] = useState(null);
  const [schoon, setSchoon] = useState(false);
  useEffect(() => { api('tg.instellingen', {}, { quiet: true }).then((r) => { setD(r); setV({ default: r.default ? String(r.default) : '', rules: { ...r.rules }, free: r.free.map(String) }); }).catch((e) => setD({ error: e.message })); }, []);
  if (!d) return <Loading text="Medewerkers ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const naam = (id) => (d.people.find((p) => String(p.id) === String(id)) || {}).name || id;
  const keuze = (p) => (v.free.includes(String(p.id)) ? 'vrij' : v.rules[String(p.id)] ? String(v.rules[String(p.id)]) : '');
  const zet = (p, w) => {
    const id = String(p.id);
    const rules = { ...v.rules }; delete rules[id];
    let free = v.free.filter((x) => x !== id);
    if (w === 'vrij') free = [...free, id];
    else if (w) rules[id] = +w;
    setV({ ...v, rules, free });
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Settings size={18} />Tijdgoedkeuring inrichten</h3>
      <div className="hint" style={{ marginTop: 0 }}>Kies wie standaard de tijd van iedereen goedkeurt, en per medewerker een uitzondering: een andere goedkeurder, of 'geen goedkeuring nodig' (bijv. de directeur).</div>
      <label className="f">Standaard goedkeurder (voor iedereen)</label>
      <select value={v.default} onChange={(e) => setV({ ...v, default: e.target.value })}>
        <option value="">Kies...</option>{d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <label className="f">Per medewerker</label>
      <div className="tg-inricht">
        {d.people.map((p) => {
          const k = keuze(p);
          const eigen = String(p.id) === String(v.default) && !k;
          return (
            <div key={p.id} className="tg-inricht-rij"><span>{p.name}</span>
              <select value={k} onChange={(e) => zet(p, e.target.value)}>
                <option value="">{v.default ? `Standaard (${naam(v.default)})` : 'Standaard'}</option>
                <option value="vrij">Geen goedkeuring nodig</option>
                {d.people.filter((q) => q.id !== p.id).map((q) => <option key={q.id} value={q.id}>Goedgekeurd door {q.name}</option>)}
              </select>
              {eigen && <small style={{ color: 'var(--rd)' }}>Dit is de standaard-goedkeurder zelf: kies wie zijn tijd goedkeurt.</small>}
            </div>);
        })}
      </div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <label className="chk" style={{ marginRight: 'auto' }}><input type="checkbox" checked={schoon} onChange={(e) => setSchoon(e.target.checked)} /><span>Schoon beginnen vanaf deze week (oudere weken tellen nergens meer mee)</span></label>
        <button className="btn p" disabled={!d.canEdit || !v.default} onClick={async () => { if (await act('tg.instellingen.set', { default: v.default, rules: v.rules, free: v.free, restart: schoon }, { msg: 'Opslaan...' })) { toast(schoon ? 'Opgeslagen; schoon begin vanaf deze week.' : 'Tijdgoedkeuring opgeslagen.', 'g'); close(true); } }}>Opslaan</button></div>
    </>);
}

function Herstel({ close }) {
  const [d, setD] = useState(null);
  const [zeker, setZeker] = useState(false);   // bevestigen in hetzelfde venster (de app toont een venster tegelijk)
  useEffect(() => { api('tg.herstel', { days: 120 }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []);
  const doe = async () => {
    const r = await act('tg.herstel', { days: 120, apply: true }, { msg: 'Terugzetten in Autotask...' });
    if (r) { toast(`${r.ok} tijdregel(s) teruggezet${r.errors?.length ? `, ${r.errors.length} niet gelukt` : ''}.`, r.errors?.length ? 'e' : 'g'); setD(r); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ShieldAlert size={18} />Te vroeg goedgekeurde tijd herstellen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Tijdregels van de laatste 120 dagen die al op 'goedgekeurd' staan terwijl de week nog niet door de goedkeurder is goedgekeurd. Daardoor gaf Autotask 'may not be edited if already Approved &amp; Posted'.</div>
      {!d ? <Loading text="Autotask doorzoeken..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        <Card title={`Terug te zetten door de app (${d.reset.length})`} icon={RefreshCw}>
          <div className="hint" style={{ marginTop: 0 }}>Goedgekeurd voor facturatie, maar nog niet geboekt: de app kan dit terugzetten.</div>
          {d.reset.slice(0, 200).map((x) => <div key={x.id} className="sm-regel"><span>{dmj(x.date)} · {x.name} · {x.notes}</span><b>{uur(x.hours)}</b></div>)}
          {d.applied && <Msg kind={d.errors?.length ? 'warn' : 'info'}>{d.ok} teruggezet{d.errors?.length ? `; niet gelukt: ${d.errors.slice(0, 3).join('; ')}` : ''}.</Msg>}
        </Card>
        <div style={{ height: 10 }} />
        <Card title={`Al geboekt in Autotask (${d.posted.length})`} icon={ShieldAlert}>
          <div className="hint" style={{ marginTop: 0 }}>Deze staan in Autotask als Approved &amp; Posted. Dat kan alleen Autotask terugdraaien: Contracts &gt; Approve and Post &gt; Posted Items &gt; Unpost. Doe dit alleen als er echt iets moet worden aangepast.</div>
          {d.posted.slice(0, 200).map((x) => <div key={x.id} className="sm-regel"><span>{dmj(x.date)} · {x.name} · {x.notes}</span><b>{uur(x.hours)}</b></div>)}
        </Card>
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button>
        {d && !d.error && !d.applied && d.reset.length > 0 && !zeker && <button className="btn p" onClick={() => setZeker(true)}>{d.reset.length} terugzetten</button>}
        {d && !d.error && !d.applied && zeker && <><span className="hint" style={{ margin: '0 8px 0 0' }}>Zeker weten? Medewerkers kunnen deze regels daarna weer aanpassen.</span>
          <button className="btn" onClick={() => setZeker(false)}>Nee</button><button className="btn p" onClick={doe}>Ja, terugzetten</button></>}</div>
    </>);
}

// Autotask is leidend: medewerkers dienen hun timesheet in Autotask in, de goedkeurder keurt daar goed. Hier: wie keurt wie goed,
// de geboekte uren per week (zodat je ziet of een week compleet is) en de stappen in Autotask.
function AutotaskOverzicht({ d, laad }) {
  const open = () => d.autotaskUrl && act('open.url', { url: d.autotaskUrl }, { nobusy: true, quiet: true });
  return (
    <>
      <div className="mt-hero" style={{ marginTop: 0 }}>
        <div className="mt-hero-tekst"><h2>Tijd goedkeuren in Autotask</h2>
          <div className="mt-hero-sub">Medewerkers dienen hun timesheet in Autotask in; jij keurt hem daar goed. Pas daarna wordt de tijd geboekt (Approve &amp; Post).{d.since ? ` Schoon begin vanaf week ${+d.since.slice(6)}.` : ''}</div></div>
        <div className="mt-hero-acties">
          {d.autotaskUrl && <Btn s v="p" onClick={open}>Goedkeuren in Autotask</Btn>}
          <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
          {d.canSetup && <Btn s icon={Settings} onClick={async () => { if (await openModal((close) => <Inrichten close={close} />, { wide: true })) laad(true); }}>Inrichten</Btn>}
          {d.canSetup && <Btn s icon={ShieldAlert} onClick={() => openModal((close) => <Herstel close={close} />, { wide: true })}>Te vroeg goedgekeurd herstellen</Btn>}
        </div>
      </div>
      {!d.setup && <Msg kind="info">Nog niet ingericht wie wie goedkeurt.{d.canSetup ? ' Klik op Inrichten.' : ' De directie richt dit in.'}</Msg>}
      <div className="tg-stappen">
        <div><b>1. Medewerker</b><span>Boekt zijn tijd (app of Autotask) en dient aan het eind van de week zijn timesheet in: Autotask &gt; Timesheets &gt; de week &gt; Submit.</span></div>
        <div><b>2. Goedkeurder</b><span>Autotask &gt; My &gt; Waiting My Approval &gt; Timesheets: Approve, of Reject met reden (de medewerker krijgt een mail).</span></div>
        <div><b>3. Boeken</b><span>Pas na goedkeuring: Approve &amp; Post in Autotask en Goedkeuren in Facturatie. Ingediende of geboekte tijd is in Autotask niet meer te wijzigen.</span></div>
      </div>
      {d.isApprover && <Card title="Geboekte uren per week" icon={CalendarCheck}>
        <div className="hint" style={{ marginTop: 0 }}>Zo zie je voor het goedkeuren of een week compleet is. Rood = minder dan de contracturen (deze week telt nog niet).</div>
        <div style={{ overflowX: 'auto' }}><table className="tg-uren-tbl">
          <thead><tr><th>Medewerker</th><th className="r">Contracturen</th>{d.weeks.map((w) => <th key={w} className="r">Week {+w.slice(6)}</th>)}</tr></thead>
          <tbody>{d.people.map((p) => <tr key={p.id}><td><b>{p.name}</b></td><td className="r">{p.norm ?? '-'}</td>
            {p.weeks.map((w) => <td key={w.week} className={`r${p.norm && !w.current && w.hours < p.norm ? ' rood' : ''}`}>{uur(w.hours)}</td>)}</tr>)}</tbody>
        </table></div>
      </Card>}
      {d.setup && !d.isApprover && <Msg kind="info">Jij keurt geen timesheets van collega's goed.</Msg>}
      {d.canSetup && <Card title="Eenmalig in Autotask instellen" icon={Settings}>
        <ul className="tg-instel">
          <li>Per medewerker de timesheet-goedkeurder: Admin &gt; Resources &gt; medewerker &gt; tabblad Approvers (Timesheet Approvers). Zet hier dezelfde verdeling als bij Inrichten.</li>
          <li>Wie geen timesheet hoeft in te dienen (de directeur): Resources &gt; medewerker &gt; Security &gt; 'Resource is not required to Submit Timesheets'.</li>
          <li>De goedkeurders hebben de permissie 'Timesheet approvers' nodig (security level).</li>
        </ul>
      </Card>}
    </>);
}

export default function TijdGoedkeuring() {
  const [d, setD] = useState(null);
  const [vink, setVink] = useState(new Set());
  const laad = (fresh) => api('tg.lijst', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(true); const t = setInterval(() => laad(false), 60000); return () => clearInterval(t); }, []);
  if (!d) return <Loading text="Timesheets ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  if (d.mode === 'autotask') return <AutotaskOverzicht d={d} laad={laad} />;
  const sleutel = (x) => `${x.resourceId}@${x.week}`;
  const alles = async () => {
    const items = d.waiting.filter((x) => vink.has(sleutel(x))).map((x) => ({ resourceId: x.resourceId, week: x.week }));
    if (!items.length) return;
    if (await act('tg.goedkeuren', { items }, { msg: 'Goedkeuren...' })) { toast(`${items.length} week/weken goedgekeurd.`, 'g'); setVink(new Set()); laad(true); }
  };
  return (
    <>
      <div className="headrow" style={{ marginBottom: 8 }}>
        <div className="hint" style={{ margin: 0 }}>Keur de ingediende weken goed. Pas daarna wordt de tijd geboekt (Approve &amp; Post in Autotask) en kan Facturatie hem goedkeuren. Afkeuren = de medewerker past aan en dient opnieuw in.</div>
        <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        {d.canSetup && <Btn s icon={Settings} onClick={async () => { if (await openModal((close) => <Inrichten close={close} />, { wide: true })) laad(true); }}>Inrichten</Btn>}
        {d.canSetup && <Btn s icon={ShieldAlert} onClick={() => openModal((close) => <Herstel close={close} />, { wide: true })}>Te vroeg goedgekeurd herstellen</Btn>}
      </div>
      {!d.setup && <Msg kind="info">De tijdgoedkeuring is nog niet ingericht.{d.canSetup ? ' Klik op Inrichten en kies wie wie goedkeurt.' : ' De directie richt dit in.'}</Msg>}
      {d.setup && !d.isApprover && <Msg kind="info">Jij keurt geen tijd van collega's goed.</Msg>}
      {d.isApprover && <>
        <Card title={`Wacht op jouw goedkeuring (${d.waiting.length})`} icon={CalendarCheck}>
          {vink.size > 0 && <div className="btns sdq-bulk" style={{ alignItems: 'center' }}><b>{vink.size} gekozen</b><Btn s v="p" icon={CheckCircle2} onClick={alles}>Goedkeuren</Btn>
            <button className="linkknop" onClick={() => setVink(new Set())}>selectie wissen</button></div>}
          {d.waiting.length ? d.waiting.map((x) => <Rij key={sleutel(x)} x={x} magBesluiten vink={vink.has(sleutel(x))} laad={() => laad(true)}
            onVink={() => setVink((s) => { const n = new Set(s); if (n.has(sleutel(x))) n.delete(sleutel(x)); else n.add(sleutel(x)); return n; })} />)
            : <div className="hint" style={{ margin: 0 }}>Niets te doen: er wachten geen weken op je.</div>}
        </Card>
        {d.late.length > 0 && <><div style={{ height: 14 }} /><Card title={`Nog niet ingediend (${d.late.length})`} icon={ShieldAlert}>
          <div className="hint" style={{ marginTop: 0 }}>Weken van de afgelopen maand die nog niet zijn ingediend of zijn afgekeurd. Je kunt ze ook zonder indienen goedkeuren als de tijd klopt.</div>
          {d.late.map((x) => <Rij key={sleutel(x)} x={{ ...x, hours: null }} magBesluiten laad={() => laad(true)} />)}
        </Card></>}
        {d.done.length > 0 && <><div style={{ height: 14 }} /><Card title="Onlangs goedgekeurd" icon={CheckCircle2}>
          {d.done.map((x) => <Rij key={sleutel(x)} x={x} magBesluiten laad={() => laad(true)} />)}
        </Card></>}
        <div className="hint" style={{ marginTop: 10 }}>Jij keurt goed: {d.people.map((p) => p.name).join(', ') || '-'}. <Chip k="mu">Autotask heeft geen API voor timesheets: de goedkeuring staat in de app</Chip></div>
      </>}
    </>);
}
