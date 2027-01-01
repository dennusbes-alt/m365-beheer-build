// Tijd goedkeuren (Servicedesk > Tijd goedkeuren): de timesheet-goedkeuring. Per medewerker per week de uren en de stand; weken
// aanvinken (los, per medewerker, per week of 'alles wat klaar is') en in een keer goedkeuren, afkeuren (met reden; mail aan de
// medewerker) of de goedkeuring intrekken. Goedgekeurd = de week ligt vast in de app en Facturatie (Approve & Post) mag die uren
// goedkeuren. Autotask heeft geen API om timesheets goed te keuren: deze goedkeuring vervangt die in Autotask.
// Directie: inrichten wie wie goedkeurt, en herstellen van tijd die te vroeg was goedgekeurd.
import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, ChevronLeft, ChevronRight, Clock, RefreshCw, RotateCcw, Settings, ShieldAlert, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast, vraagTekst } from './overlays.jsx';
import { Btn, Card, Chip, Loading, Vernieuw } from './ui.jsx';
import { Filterbalk, KpiStrook, Uitlegblok, UitlegKnop } from './Rijk.jsx';
import { openTicket } from './store.jsx';

const nr = (w) => +String(w).slice(6);
const uur = (h) => `${Math.floor(h || 0)}:${String(Math.round(((h || 0) % 1) * 60)).padStart(2, '0')}`;
const DAG = ['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo'];
const dmj = (s) => String(s || '').slice(0, 10).split('-').reverse().join('-');
const dm = (d) => `${d.getDate()}-${d.getMonth() + 1}`;
const STAT = {
  goedgekeurd: { k: 'g', t: 'Goedgekeurd', I: CheckCircle2 },
  ingediend: { k: 'o', t: 'Ingediend, wacht op goedkeuring', I: Clock },
  afgekeurd: { k: 'r', t: 'Afgekeurd', I: XCircle },
  concept: { k: '', t: 'Nog niet beoordeeld', I: null },
  vrij: { k: 'mu', t: 'Geen goedkeuring nodig', I: null },
};
const weken = (n) => `${n} ${n === 1 ? 'week' : 'weken'}`;
const itemVan = (p, w) => ({ resourceId: p.id, role: p.role, week: w.week });
const maandagVan = (code) => { const j = +code.slice(0, 4); const k = +code.slice(6); const d = new Date(j, 0, 4); d.setDate(d.getDate() - ((d.getDay() + 6) % 7) + (k - 1) * 7); return d; };

function WeekDetail({ x, onData }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('tg.week', { resourceId: x.resourceId, role: x.role, week: x.week }, { quiet: true }).then((r) => { setD(r); onData?.(r); }).catch((e) => setD({ error: e.message })); }, [x.resourceId, x.role, x.week, x.gen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Tijdregels ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  return (
    <div className="tg-detail">
      <div className="tg-dagen">{d.days.map((h, i) => <span key={i} className={h ? '' : 'leeg'}><small>{DAG[i]}</small><b>{uur(h)}</b></span>)}<span className="tot"><small>totaal</small><b>{uur(d.hours)}</b></span></div>
      {d.changed && <Msg kind="warn">Er zijn tijdregels bijgekomen, gewijzigd of weggehaald sinds het {d.status === 'goedgekeurd' ? 'goedkeuren' : 'indienen'}. Keur de week opnieuw goed als het klopt.</Msg>}
      <div className="list">
        {d.entries.map((e) => (
          <div key={e.id} className="li" style={{ cursor: 'default', alignItems: 'flex-start' }}>
            <span className="tg-tijd">{new Date(e.start).toLocaleDateString('nl-NL', { weekday: 'short', day: 'numeric' })}<br /><b>{new Date(e.start).toTimeString().slice(0, 5)}-{new Date(e.end).toTimeString().slice(0, 5)}</b></span>
            <span className="m"><b>{e.ref ? `${e.ref} · ` : ''}{e.title}</b>{e.company ? <span className="hint" style={{ margin: 0 }}> · {e.company}</span> : null}
              <div className="hint" style={{ margin: '2px 0 0', whiteSpace: 'pre-wrap' }}>{e.notes || <i>geen omschrijving</i>}</div></span>
            <span className={`tg-uren${e.hours >= 10 ? ' tg-lang' : ''}`} title={e.hours >= 10 ? 'Erg lange tijdregel: controleren' : undefined}>{uur(e.hours)}</span>
            {e.kind === 'ticket' && e.refId && <Btn s onClick={() => openTicket(e.refId)}>Ticket</Btn>}
          </div>))}
        {!d.entries.length && <div className="hint">Geen tijd geboekt in deze week: er is niets goed te keuren.</div>}
      </div>
    </div>);
}

// Timesheet van een medewerker: een week met per dag de uren en alle tijdregels; bladeren per week; direct goedkeuren/afkeuren
const weekPlus = (w, n) => {   // 'JJJJ-Www' + n weken (ISO-week)
  const j = +w.slice(0, 4); const k = +w.slice(6);
  const jan4 = new Date(Date.UTC(j, 0, 4));
  const ma = new Date(jan4); ma.setUTCDate(jan4.getUTCDate() - ((jan4.getUTCDay() + 6) % 7) + (k - 1 + n) * 7);
  const do_ = new Date(ma); do_.setUTCDate(ma.getUTCDate() + 3);   // de donderdag bepaalt het jaar
  const y = do_.getUTCFullYear(); const j4 = new Date(Date.UTC(y, 0, 4));
  const ma1 = new Date(j4); ma1.setUTCDate(j4.getUTCDate() - ((j4.getUTCDay() + 6) % 7));
  return `${y}-W${String(1 + Math.round((ma - ma1) / 604800000)).padStart(2, '0')}`;
};
const WAAROM = 'Waarom trek je het besluit in? De week staat daarna weer open. De reden komt in het logboek.';
function Timesheet({ p, week: w0, close, laad, deze }) {
  const [week, setWeek] = useState(w0);
  const [d, setD] = useState(null);
  const [gen, setGen] = useState(0);
  const [reden, setReden] = useState(null);   // afkeuren in hetzelfde venster (de app toont een venster tegelijk)
  const item = { resourceId: p.id, role: p.role, week };
  const klaar = (msg) => { toast(msg, 'g'); setReden(null); setGen((g) => g + 1); laad(); };
  const goed = async () => { if (await act('tg.goedkeuren', { items: [item] }, { msg: 'Goedkeuren...' })) klaar(`Week ${nr(week)} van ${p.name} goedgekeurd.`); };
  const goedVolgende = async () => { if (await act('tg.goedkeuren', { items: [item] }, { msg: 'Goedkeuren...' })) { toast(`Week ${nr(week)} goedgekeurd.`, 'g'); laad(); setWeek(weekPlus(week, 1)); } };
  const af = async () => { const y = await act('tg.afkeuren', { items: [item], reason: reden.trim() }, { msg: 'Afkeuren...' }); if (y) klaar(y.mailError ? `Afgekeurd; mail niet verstuurd: ${y.mailError}` : `Afgekeurd; ${p.name} krijgt een mail.`); };
  const terug = async () => { const r = await vraagTekst(WAAROM, { min: 5, okText: 'Intrekken', title: `Week ${nr(week)} van ${p.name}` }); if (r && await act('tg.terugzetten', { items: [item], reden: r }, { msg: 'Intrekken...' })) klaar(`Beoordeling van week ${nr(week)} ingetrokken: de week staat weer open.`); };
  const st = d && !d.error ? STAT[d.status] || STAT.concept : null;
  const mag = d && d.canDecide && !d.beforeStart && d.status !== 'vrij';
  return (
    <>
      <div className="tg-ts-kop">
        <h3 style={{ margin: 0 }}>Timesheet {p.name}{p.via ? <span className="hint" style={{ margin: 0, fontWeight: 400 }}> · via {p.via}</span> : null}</h3>
        <span className="tg-ts-nav"><Btn s icon={ChevronLeft} onClick={() => { setD(null); setReden(null); setWeek(weekPlus(week, -1)); }} title="Vorige week" /><b>Week {nr(week)}</b>
          <Btn s icon={ChevronRight} disabled={week >= deze} onClick={() => { setD(null); setReden(null); setWeek(weekPlus(week, 1)); }} title="Volgende week" /></span>
      </div>
      <div className="hint" style={{ marginTop: 4 }}>{p.norm ? `Contracturen: ${p.norm} uur per week · ` : ''}
        {st && <Chip k={st.k}>{st.t}</Chip>}{d?.by ? ` door ${d.by} op ${dmj(d.at)}` : ''}{d?.submittedAt && d.status === 'ingediend' ? ` op ${dmj(d.submittedAt)}` : ''}
        {d?.reason && d.status === 'afgekeurd' ? <div style={{ color: 'var(--rd)' }}>Reden: {d.reason}</div> : null}
        {d?.beforeStart ? ' · voor het schone begin (alleen ter inzage)' : ''}</div>
      <WeekDetail key={week} x={{ resourceId: p.id, role: p.role, week, gen }} onData={setD} />
      {reden !== null && <>
        <label className="f">Wat moet {p.name} aanpassen?</label>
        <textarea rows={3} autoFocus value={reden} onChange={(e) => setReden(e.target.value)} placeholder="Bijv. dinsdag mist een omschrijving bij ticket T2026...; vrijdag 2 uur te veel" />
      </>}
      <div className="foot">
        <button className="btn" onClick={() => close()}>Sluiten</button>
        {mag && reden === null && <>
          {(d.status === 'goedgekeurd' || d.status === 'afgekeurd' || d.status === 'ingediend') && <Btn icon={RotateCcw} onClick={terug} title="Beoordeling weghalen: de week staat weer open">Intrekken</Btn>}
          <Btn icon={XCircle} onClick={() => setReden('')}>Afkeuren</Btn>
          {(d.status !== 'goedgekeurd' || d.changed) && week < deze && <Btn onClick={goedVolgende} title="Goedkeuren en de volgende week van deze medewerker tonen">Goedkeuren en volgende week</Btn>}
          {(d.status !== 'goedgekeurd' || d.changed) && <Btn v="p" icon={CheckCircle2} onClick={goed}>{d.changed && d.status === 'goedgekeurd' ? 'Opnieuw goedkeuren' : 'Goedkeuren'}</Btn>}
        </>}
        {reden !== null && <><button className="btn" onClick={() => setReden(null)}>Annuleren</button>
          <button className="btn p" disabled={reden.trim().length < 3} onClick={af}>Afkeuren en mailen</button></>}
      </div>
    </>);
}

function Afkeuren({ items, close }) {
  const [r, setR] = useState('');
  const namen = [...new Set(items.map((x) => x.name))];
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><XCircle size={18} />{weken(items.length)} afkeuren</h3>
      <div className="hint" style={{ marginTop: 0 }}>{items.map((x) => `${x.name} week ${nr(x.week)}`).join(', ')}.</div>
      <div className="hint">{namen.length === 1 ? namen[0] : 'Elke medewerker'} krijgt een mail en een melding met deze reden, past de tijd aan en dient de week opnieuw in.</div>
      <label className="f">Wat moet er anders?</label>
      <textarea rows={4} autoFocus value={r} onChange={(e) => setR(e.target.value)} placeholder="Bijv. dinsdag mist een omschrijving bij ticket T2026...; vrijdag 2 uur te veel" />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={r.trim().length < 3} onClick={() => close(r.trim())}>Afkeuren en mailen</button></div>
    </>);
}

function Inrichten({ close }) {
  const [d, setD] = useState(null);
  const [v, setV] = useState(null);
  const [schoon, setSchoon] = useState(false);
  useEffect(() => { api('tg.instellingen', {}, { quiet: true }).then((r) => { setD(r); setV({ default: r.default ? String(r.default) : '', rules: { ...r.rules }, free: r.free.map(String), hidden: (r.hidden || []).map(String), hours: {} }); }).catch((e) => setD({ error: e.message })); }, []);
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
      <div className="hint" style={{ marginTop: 0 }}>Kies wie standaard de tijd van iedereen goedkeurt, en per medewerker: tonen in het urenoverzicht (vinkje; bijv. een gedeelde servicedesk-account niet), de contracturen per week en een andere goedkeurder of 'geen goedkeuring nodig' (bijv. de directeur).</div>
      <label className="f">Standaard goedkeurder (voor iedereen)</label>
      <select value={v.default} onChange={(e) => setV({ ...v, default: e.target.value })}>
        <option value="">Kies...</option>{d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <label className="f">Per medewerker</label>
      <div className="tg-inricht">
        {d.people.map((p) => {
          const k = keuze(p);
          const eigen = String(p.id) === String(v.default) && !k;
          const verborgen = v.hidden.includes(String(p.id));
          const uren = v.hours[p.id] !== undefined ? v.hours[p.id] : (p.hours ?? '');
          return (
            <div key={p.id} className={`tg-inricht-rij${verborgen ? ' uit' : ''}`}>
              <label className="chk" style={{ margin: 0 }} title="In het urenoverzicht tonen"><input type="checkbox" checked={!verborgen}
                onChange={(e) => setV({ ...v, hidden: e.target.checked ? v.hidden.filter((x) => x !== String(p.id)) : [...v.hidden, String(p.id)] })} /><span>{p.name}</span></label>
              <span className="tg-uren-in" title={p.hasMail ? 'Contracturen per week (leeg = geen norm)' : 'Geen e-mailadres in Autotask: contracturen niet in te stellen'}>
                <input type="number" min={0} max={60} step={1} value={uren} disabled={!p.hasMail} onChange={(e) => setV({ ...v, hours: { ...v.hours, [p.id]: e.target.value } })} placeholder="-" /><small>uur/wk</small></span>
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
        <button className="btn p" disabled={!d.canEdit || !v.default} onClick={async () => { if (await act('tg.instellingen.set', { default: v.default, rules: v.rules, free: v.free, hidden: v.hidden, hours: v.hours, restart: schoon }, { msg: 'Opslaan...' })) { toast(schoon ? 'Opgeslagen; schoon begin vanaf deze week.' : 'Tijdgoedkeuring opgeslagen.', 'g'); close(true); } }}>Opslaan</button></div>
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

// ---------------------------------------------------------------- het overzicht: medewerkers x weken, met bulkacties
const kanKiezen = (p, w) => p.canDecide && !w.beforeStart && w.status !== 'vrij';
// 'klaar om te beoordelen': afgelopen week, nog niet (of na een wijziging opnieuw) goed te keuren, en er is tijd geboekt of hij is ingediend
const teDoen = (p, w) => kanKiezen(p, w) && !w.current && (w.status === 'ingediend' || w.changed || (w.status === 'concept' && w.hours > 0));

function Overzicht({ d, laad, opt, setOpt }) {
  const [vink, setVink] = useState(() => new Set());
  const cellen = useMemo(() => d.people.flatMap((p) => p.weeks.map((w) => ({ p, w, k: `${p.key}@${w.week}` }))), [d]);
  useEffect(() => { setVink((s) => new Set([...s].filter((k) => cellen.some((c) => c.k === k && kanKiezen(c.p, c.w))))); }, [cellen]);
  const gekozen = cellen.filter((c) => vink.has(c.k));
  const tel = {
    wacht: cellen.filter((c) => kanKiezen(c.p, c.w) && c.w.status === 'ingediend'),
    open: cellen.filter((c) => teDoen(c.p, c.w) && c.w.status === 'concept'),
    af: cellen.filter((c) => kanKiezen(c.p, c.w) && c.w.status === 'afgekeurd'),
    gewijzigd: cellen.filter((c) => kanKiezen(c.p, c.w) && c.w.changed),
  };
  const zet = (lijst, aan) => setVink((s) => { const n = new Set(s); lijst.forEach((c) => (aan ? n.add(c.k) : n.delete(c.k))); return n; });
  const kies = (lijst) => setVink(new Set(lijst.map((c) => c.k)));
  const alleAan = (lijst) => lijst.length > 0 && lijst.every((c) => vink.has(c.k));
  const items = (lijst) => lijst.map((c) => itemVan(c.p, c.w));
  const urenVan = (lijst) => lijst.reduce((a, c) => a + (c.w.hours || 0), 0);

  const goed = gekozen.filter((c) => c.w.status !== 'goedgekeurd' || c.w.changed);
  const intrek = gekozen.filter((c) => c.w.status !== 'concept');
  const naGoed = async () => {
    const leeg = goed.filter((c) => !c.w.hours).length;
    const r = await act('tg.goedkeuren', { items: items(goed) }, { msg: `${weken(goed.length)} goedkeuren...` });
    if (r) { toast(`${weken(r.ok)} goedgekeurd (${uur(r.hours)} uur)${leeg ? `, waarvan ${leeg} zonder geboekte tijd` : ''}.`, 'g'); setVink(new Set()); laad(true); }
  };
  const naAf = async () => {
    const reden = await openModal((close) => <Afkeuren items={gekozen.map((c) => ({ name: c.p.name, week: c.w.week }))} close={close} />);
    if (!reden) return;
    const r = await act('tg.afkeuren', { items: items(gekozen), reason: reden }, { msg: 'Afkeuren...' });
    if (r) { toast(r.mailError ? `${weken(r.ok)} afgekeurd; mail niet verstuurd: ${r.mailError}` : `${weken(r.ok)} afgekeurd; de medewerker(s) krijgen een mail.`, r.mailError ? 'e' : 'g'); setVink(new Set()); laad(true); }
  };
  const naTerug = async () => {
    const reden = await vraagTekst(WAAROM, { min: 5, okText: 'Intrekken', title: `${weken(intrek.length)} intrekken` });
    if (!reden) return;
    const r = await act('tg.terugzetten', { items: items(intrek), reden }, { msg: 'Intrekken...' });
    if (r) { toast(`Beoordeling van ${weken(r.ok)} ingetrokken: die weken staan weer open.`, 'g'); setVink(new Set()); laad(true); }
  };
  const open = (p, week) => openModal((close) => <Timesheet p={p} week={week} close={close} laad={() => laad(true)} deze={d.current} />, { wide: true });

  // v2.161: de vier tegels zijn een tellerstrook; klik selecteert die weken (zoals de tegels deden)
  const tegel = (key, lijst, l, k, uitleg) => ({ key, l, n: lijst.length, k, stil: !lijst.length, s: lijst.length ? `${uur(urenVan(lijst))} uur` : uitleg,
    on: lijst.length > 0 && gekozen.length === lijst.length && alleAan(lijst), onClick: lijst.length ? () => (gekozen.length === lijst.length && alleAan(lijst) ? setVink(new Set()) : kies(lijst)) : undefined,
    title: lijst.length ? 'Klik om deze weken te selecteren' : undefined });
  const [uitleg, setUitleg] = useState(false);
  const zetAlle = (all) => setOpt({ ...opt, all });

  return (
    <div className="tg-pagina">
      {d.isApprover && <KpiStrook className="tg-strook" label="Timesheets in cijfers" items={[
        tegel('wacht', tel.wacht, 'Ingediend, wacht op jou', 'o', 'niets ingediend'),
        tegel('open', tel.open, 'Nog niet beoordeeld', 'b', 'alles beoordeeld'),
        tegel('gewijzigd', tel.gewijzigd, 'Gewijzigd na goedkeuren', 'o', 'geen wijzigingen'),
        tegel('af', tel.af, 'Afgekeurd, wacht op aanpassing', 'r', 'geen'),
      ]} rechts={<UitlegKnop open={uitleg} onClick={() => setUitleg(!uitleg)} label="Hoe werkt goedkeuren?" />} />}
      {(uitleg || !d.isApprover) && <Uitlegblok regels={[
        ['Goedkeuren', 'Vink weken aan en keur ze in één keer goed of af. Een goedgekeurde week ligt vast; daarna kan Facturatie de uren goedkeuren en boeken (Approve & Post).'],
        d.since ? ['Vanaf', `Telt vanaf week ${nr(d.since)}.`] : null,
        ['Tellers', 'Klik op een teller om die weken te selecteren; daarna goedkeuren, afkeuren of intrekken in de balk boven de tabel.'],
        d.canSetup ? ['Autotask', "Autotask kan timesheets niet via een koppeling goedkeuren; deze goedkeuring vervangt die in Autotask. Zet daarom in Autotask per medewerker 'Resource is not required to Submit Timesheets' aan (Admin > Resources > medewerker > Security), dan blijven daar geen open timesheets hangen. Approve & Post loopt via Facturatie."] : null,
      ]} />}
      <Filterbalk className="tg-werkbalk tg-opties" label="Timesheets: weergave en beheer" rechts={<>
        <Vernieuw s label="" title="Vernieuwen" onClick={() => laad(true)} />
        {d.canSetup && <Btn s icon={Settings} onClick={async () => { if (await openModal((close) => <Inrichten close={close} />, { wide: true })) laad(true); }}>Inrichten</Btn>}
        {d.canSetup && <Btn s icon={ShieldAlert} title="Te vroeg goedgekeurde tijd herstellen" onClick={() => openModal((close) => <Herstel close={close} />, { wide: true })}>Te vroeg goedgekeurd herstellen</Btn>}
      </>}>
        <b className="tg-werkbalk-t">{d.all ? 'Timesheets van iedereen' : 'Timesheets van jouw medewerkers'}</b>
        {d.isApprover && d.canSetup && <span className="seg"><button type="button" className={!opt.all ? 'on' : ''} aria-pressed={!opt.all} onClick={() => zetAlle(false)}>Mijn medewerkers</button>
          <button type="button" className={opt.all ? 'on' : ''} aria-pressed={!!opt.all} onClick={() => zetAlle(true)}>Iedereen</button></span>}
        {d.isApprover && <span className="seg">{[4, 8, 12].map((n) => <button key={n} type="button" className={opt.weeks === n ? 'on' : ''} aria-pressed={opt.weeks === n} onClick={() => setOpt({ ...opt, weeks: n })}>{n} weken</button>)}</span>}
      </Filterbalk>
      {!d.setup && <Msg kind="info">Nog niet ingericht wie wie goedkeurt.{d.canSetup ? ' Klik op Inrichten.' : ' De directie richt dit in.'}</Msg>}
      {d.setup && !d.isApprover && <Msg kind="info">Jij keurt geen timesheets van collega's goed.</Msg>}
      {d.isApprover && <>
        <div className="tg-kaart">
          <div className={`btns sdq-bulk tg-bulk${gekozen.length ? ' aan' : ''}`}>
            {gekozen.length ? <>
              <b>{weken(gekozen.length)} gekozen · {uur(urenVan(gekozen))} uur</b>
              <Btn s v="p" icon={CheckCircle2} disabled={!goed.length} onClick={naGoed}>Goedkeuren{goed.length !== gekozen.length && goed.length ? ` (${goed.length})` : ''}</Btn>
              <Btn s icon={XCircle} onClick={naAf}>Afkeuren</Btn>
              <Btn s icon={RotateCcw} disabled={!intrek.length} onClick={naTerug} title="Beoordeling weghalen: de week staat weer open voor de medewerker">Intrekken{intrek.length !== gekozen.length && intrek.length ? ` (${intrek.length})` : ''}</Btn>
              <button type="button" className="linkknop" onClick={() => setVink(new Set())}>selectie wissen</button>
            </> : <>
              <span className="hint" style={{ margin: 0 }}>Vink weken aan, of kies snel:</span>
              <Btn s v="p" disabled={!cellen.some((c) => teDoen(c.p, c.w))} onClick={() => kies(cellen.filter((c) => teDoen(c.p, c.w)))}>Alles wat klaar is ({cellen.filter((c) => teDoen(c.p, c.w)).length})</Btn>
              {tel.wacht.length > 0 && <Btn s onClick={() => kies(tel.wacht)}>Alleen ingediend ({tel.wacht.length})</Btn>}
            </>}
          </div>
          <div style={{ overflowX: 'auto' }}><table className="tg-uren-tbl tg-klik tg-matrix">
            <thead><tr><th className="tg-v" /><th>Medewerker</th><th className="r">Contract</th>
              {d.weeks.map((wk) => {
                const kol = cellen.filter((c) => c.w.week === wk && kanKiezen(c.p, c.w));
                const ma = maandagVan(wk); const zo = new Date(ma); zo.setDate(ma.getDate() + 6);
                return <th key={wk} className={`r${wk === d.current ? ' nu' : ''}`}>
                  <label className="tg-kolkop" title={kol.length ? `Week ${nr(wk)} van iedereen selecteren` : undefined}>
                    {kol.length > 0 && <input type="checkbox" checked={alleAan(kol)} onChange={(e) => zet(kol, e.target.checked)} />}
                    <span>Week {nr(wk)}<small>{dm(ma)} t/m {dm(zo)}{wk === d.current ? ' · loopt nog' : ''}</small></span></label></th>;
              })}
              <th className="r">Gemiddeld</th><th className="r">Factureerbaar</th></tr></thead>
            <tbody>{d.people.map((p) => {
              const rij = cellen.filter((c) => c.p === p && kanKiezen(c.p, c.w));
              const telw = p.weeks.filter((w) => !w.current);
              const gem = telw.length ? telw.reduce((a, w) => a + w.hours, 0) / telw.length : 0;
              const tot = p.weeks.reduce((a, w) => a + w.hours, 0); const fb = p.weeks.reduce((a, w) => a + (w.billable || 0), 0);
              return (
                <tr key={p.key}>
                  <td className="tg-v">{rij.length > 0 && <input type="checkbox" title={`Alle weken van ${p.name} selecteren`} checked={alleAan(rij)} onChange={(e) => zet(rij, e.target.checked)} />}</td>
                  <td><button type="button" className="linkknop" onClick={() => open(p, d.weeks.filter((w) => w !== d.current).slice(-1)[0] || d.weeks[d.weeks.length - 1])}><b>{p.name}</b></button>
                    {p.via && <> <Chip k="mu" title="Gedeeld account in Autotask; dit zijn de uren met de rol van deze collega">via {p.via}</Chip></>}
                    {p.free && <> <Chip k="mu">geen goedkeuring nodig</Chip></>}
                    {!p.canDecide && !p.free && <> <Chip k="mu" title="Een ander keurt deze medewerker goed (of het is je eigen timesheet)">alleen inzien</Chip></>}</td>
                  <td className="r">{p.norm ?? '-'}</td>
                  {p.weeks.map((w) => {
                    const k = `${p.key}@${w.week}`; const st = STAT[w.status] || STAT.concept; const I = st.I;
                    const onder = p.norm && !w.current && !w.beforeStart && w.hours < p.norm;
                    const tip = [st.t + (w.by ? ` door ${w.by} op ${dmj(w.at)}` : w.submittedAt ? ` op ${dmj(w.submittedAt)}` : ''),
                      w.reason && w.status === 'afgekeurd' ? `Reden: ${w.reason}` : '', w.changed ? 'Gewijzigd na het beoordelen: opnieuw goedkeuren' : '',
                      `${w.days} dag(en) · factureerbaar ${uur(w.billable)}`, w.long ? `${w.long} tijdregel(s) van 10 uur of meer: controleren` : '',
                      onder ? `Minder dan de contracturen (${p.norm})` : '', w.beforeStart ? 'Voor het begin van de tijdgoedkeuring (alleen ter inzage)' : ''].filter(Boolean).join('\n');
                    return (
                      <td key={w.week} className={`r tg-c s-${st.k || "x"}${vink.has(k) ? ' gekozen' : ''}${w.beforeStart ? ' grijs' : ''}${w.current ? ' nu' : ''}`} title={tip}>
                        <span className="tg-c-in">
                          {kanKiezen(p, w) && <input type="checkbox" checked={vink.has(k)} onChange={(e) => zet([{ k }], e.target.checked)} />}
                          <button type="button" className={`tg-cel${onder ? ' onder' : ''}`} onClick={() => open(p, w.week)}>{uur(w.hours)}{w.long ? <span className="tg-lang"> !</span> : null}</button>
                          <span className="tg-st">{w.changed ? <span className="tg-gew">gewijzigd</span> : I ? <I size={14} /> : null}</span>
                        </span></td>);
                  })}
                  <td className="r">{uur(gem)}</td><td className="r">{tot ? `${Math.round((fb / tot) * 100)}%` : '-'}</td></tr>);
            })}</tbody>
          </table></div>
          {!d.people.length && <div className="hint">Geen medewerkers om te tonen.</div>}
          <div className="tg-legenda">
            <span><CheckCircle2 size={13} className="g" /> goedgekeurd</span><span><Clock size={13} className="o" /> ingediend</span>
            <span><XCircle size={13} className="r" /> afgekeurd</span><span><span className="tg-gew">gewijzigd</span> na beoordelen</span>
            <span className="rood">rood = minder dan de contracturen</span><span>grijs = voor het begin (alleen inzien)</span>
            <span>Klik op uren of een naam voor de tijdregels.</span>{d.hiddenCount ? <span>{d.hiddenCount} medewerker(s) verborgen (Inrichten).</span> : null}
          </div>
        </div>
      </>}
    </div>);
}

export default function TijdGoedkeuring() {
  const [d, setD] = useState(null);
  const [opt, setOpt] = useState(() => { try { return { weeks: 4, all: false, ...JSON.parse(localStorage.getItem('tg.opt') || '{}') }; } catch { return { weeks: 4, all: false }; } });
  const laad = (fresh) => api('tg.lijst', { fresh: !!fresh, weeks: opt.weeks, all: opt.all }, { quiet: true }).then(setD).catch((e) => setD((x) => (x && !x.error ? x : { error: e.message })));
  useEffect(() => { try { localStorage.setItem('tg.opt', JSON.stringify(opt)); } catch { /* geen opslag */ } laad(true); const t = setInterval(() => laad(false), 60000); return () => clearInterval(t); }, [opt]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Timesheets ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  return <Overzicht d={d} laad={laad} opt={opt} setOpt={setOpt} />;
}
