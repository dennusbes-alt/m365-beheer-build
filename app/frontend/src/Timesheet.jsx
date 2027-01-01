// Timesheet: je Autotask-tijd als blokken in een dag- of weekschema. Sleep tickets, projecttaken of algemene tijd uit de
// zijbalk naar het schema, schuif blokken naar een andere tijd (of dag) en maak ze langer/korter aan de onderrand.
// Alles per kwartier. Wijzigingen gaan direct naar Autotask.
import { useEffect, useMemo, useRef, useState } from 'react';
import { BriefcaseBusiness, CalendarDays, ChevronLeft, ChevronRight, Clock, ExternalLink, FolderKanban, GripVertical, Lock, Plus, Search, Ticket, Trash2 } from 'lucide-react';
import { BuitenContract, NiveauKeuze } from './Niveau.jsx';
import { act, api, lees as leesDirect } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Loading, Kies, Tijd, Vernieuw } from './ui.jsx';
import { EIND, EindKeuze } from './Autotask.jsx';
import { WijzigingInvoer, wijzigingOk, wijzigingVelden } from './Wijzigingen.jsx';
import { doorgeven, naast, openTicket } from './store.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';
import { klokGeboekt, klokMinuten } from './Klok.jsx';
import { metToch } from './Afsluiten.jsx';

// vanuit een tijdregel naar het ticket (ticketvenster) of het project
const openBron = (e) => {
  if (e.kind === 'ticket' && e.refId) openTicket(e.refId);
  else if (e.kind === 'taak' && e.projectId) { doorgeven.project = e.projectId; window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: e.projectId } })); }
};

const PX = 72;            // pixels per uur (15 min = 18 px: tijd en ticketnummer blijven leesbaar en klikbaar)
const KW = PX / 4;        // pixels per kwartier
const DAGNAAM = ['zo', 'ma', 'di', 'wo', 'do', 'vr', 'za'];
// v2.158: lichte vlakken met donkere tekst (zoals een agenda); de soort staat ook als klasse op het blok (rand en tekstkleur in ontwerp.css)
const KLEUR = { ticket: '#e4f1f8', taak: '#e7ecf3', algemeen: '#eff1f3' };
const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };
const zet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch { /* geen opslag */ } };

const dagStart = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
const plusDagen = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const maandag = (d) => { const x = dagStart(d); const w = (x.getDay() + 6) % 7; return plusDagen(x, -w); };
const zelfdeDag = (a, b) => dagStart(a).getTime() === dagStart(b).getTime();
const hhmm = (d) => `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
const uren = (h) => `${Math.floor(h)}:${String(Math.round((h % 1) * 60)).padStart(2, '0')}`;
const naarKwartier = (min) => Math.round(min / 15) * 15;
const datumNl = (d) => d.toLocaleDateString('nl-NL', { weekday: 'long', day: 'numeric', month: 'long' });

export default function Timesheet() {
  const [modus, setModusS] = useState(() => lees('ts.modus', 'dag'));
  const setModus = (m) => { setModusS(m); zet('ts.modus', m); };
  const [datum, setDatum] = useState(() => dagStart(new Date()));
  const [entries, setEntries] = useState(null);
  const [bezig, setBezig] = useState(false);   // v2.157.1: andere week/vernieuwen: het schema blijft staan (gedimd)
  const [fout, setFout] = useState('');
  const [bronnen, setBronnen] = useState(null);
  const [norm, setNorm] = useState(null);   // contracturen per week (null = onbekend: geen 'nog te boeken')
  // Week: altijd ma-zo ophalen; het weekend alleen tonen als je een weekenddag kiest of er weekendtijd staat
  const week = useMemo(() => (modus === 'week' ? [0, 1, 2, 3, 4, 5, 6].map((i) => plusDagen(maandag(datum), i)) : [dagStart(datum)]), [modus, datum]);
  const dagen = useMemo(() => {
    if (modus !== 'week') return week;
    const weekend = [0, 6].includes(datum.getDay()) || (entries || []).some((e) => [0, 6].includes(new Date(e.start).getDay()));
    return weekend ? week : week.slice(0, 5);
  }, [week, modus, datum, entries]);

  const laad = async () => {
    const van = week[0];
    const tot = plusDagen(week[week.length - 1], 1);
    setBezig(true);
    try {
      const r = await api('ts.periode', { from: van.toISOString(), to: tot.toISOString() }, { quiet: true });
      setEntries(r.entries); setNorm(r.norm ?? null); setFout('');
    } catch (e) { setFout(e.message); setEntries((o) => o || []); } finally { setBezig(false); }
  };
  useEffect(() => { laad(); }, [week]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { leesDirect('ts.bronnen', {}, (x) => setBronnen(x)).catch((e) => setBronnen({ tickets: [], tasks: [], codes: [], error: e.message })); }, []);

  // Hele dag in het schema (00-24); bij openen scrollt het naar de werkdag (07:00) of, vandaag, naar een uur voor nu
  const vanUur = 0, totUur = 24;
  const scroll = useRef(null);
  useEffect(() => {
    if (!entries || !scroll.current) return;
    const vroegst = Math.min(7, ...entries.map((e) => new Date(e.start).getHours()));
    const nu = new Date().getHours();
    const doel = dagen.some((d) => zelfdeDag(d, new Date())) && nu > 9 ? Math.min(vroegst, nu - 2) : vroegst;
    scroll.current.scrollTop = Math.max(0, doel) * PX;
  }, [entries === null, modus, datum]); // eslint-disable-line react-hooks/exhaustive-deps

  const totaal = (d) => (entries || []).filter((e) => zelfdeDag(new Date(e.start), d)).reduce((s, e) => s + e.hours, 0);
  const verschuif = (n) => setDatum((d) => plusDagen(d, modus === 'week' ? 7 * n : n));

  // ---------------------------------------------------------------- acties
  const nieuw = async (bron, start, minuten = 30) => {
    const r = await openModal((close) => <Blok bron={bron} start={start} minuten={minuten} close={close} />);
    if (!r) return;
    const x = await metToch('ts.nieuw', { kind: bron.kind, refId: bron.id, start: r.start.toISOString(), end: r.end.toISOString(), notes: r.notes, outside: r.outside || false, niveau: r.niveau || null, close: r.close || '', changes: r.changes || [], klok: !!r.klok }, { msg: r.close ? 'Tijd boeken en ticket afronden...' : 'Tijd boeken in Autotask...' });
    laad();   // altijd herladen, ook na een fout: wat al geboekt is staat dan in het schema (audit B5)
    if (x) {
      if (r.klok || x.closed) klokGeboekt(bron.kind, bron.id);   // timer zat in dit blok of het ticket is afgerond: timer weg (audit B3)
      const tekst = `Geboekt: ${hhmm(r.start)}-${hhmm(r.end)} ${bron.title}${x.closed === 'invoice' ? ' · ticket afgerond (licentie-/telefoniewijziging)' : x.closed ? ' · ticket afgerond' : ''}`;
      toast(x.warning ? `${tekst}. ${x.warning}` : tekst, x.warning ? 'w' : 'g');
      if (x.closed) api('ts.bronnen', { fresh: true }, { quiet: true }).then(setBronnen).catch(() => {});
    }
  };
  const wijzig = async (e, start, end) => {
    const oud = entries;
    setEntries((l) => l.map((x) => (x.id === e.id ? { ...x, start: start.toISOString(), end: end.toISOString(), hours: (end - start) / 3600000 } : x)));
    const x = await act('ts.wijzig', { id: e.id, start: start.toISOString(), end: end.toISOString() }, { quiet: true, nobusy: true });
    if (!x) { setEntries(oud); toast('Verschuiven niet gelukt; het blok staat weer op de oude plek.', 'e'); }
  };
  // Vergeten ticket achteraf: aanmaken, tijd boeken op de gekozen dag en eventueel meteen afronden
  const snelTicket = async (start) => {
    const dag = dagen.find((d) => zelfdeDag(d, new Date())) || dagen[0];
    let s = start;
    if (!s) {
      s = new Date(dag);
      if (zelfdeDag(dag, new Date())) { const n = new Date(); s.setHours(n.getHours(), naarKwartier(n.getMinutes()) - 30); } else s.setHours(9, 0);
    }
    // Het venster maakt het ticket zelf aan en blijft open bij een fout (anders was alles wat je invulde weg)
    const x = await openModal((close) => <SnelTicket start={s} close={close} />, { wide: true });
    laad();   // altijd herladen (audit B5): ook als het venster na een gedeeltelijke fout is gesloten
    api('ts.bronnen', { fresh: true }, { quiet: true }).then(setBronnen).catch(() => {});
    if (x?.alleenTicket) toast(`Ticket ${x.ticket.number} is aangemaakt; er is nog geen tijd op geboekt.`, 'w');
    else if (x?.warning) toast(x.warning, 'w');
    else if (x) toast(`Ticket ${x.ticket.number} aangemaakt en geboekt${x.closed === 'invoice' ? ', afgerond als licentie-/telefoniewijziging' : x.closed ? ' en afgerond' : ''}.`, 'g');
  };
  const bewerk = async (e) => {
    const r = await openModal((close) => <Blok bestaand={e} close={close} />);
    if (!r) return;
    if (r.verwijder) {
      if (!await ask(`Tijdregel ${hhmm(new Date(e.start))}-${hhmm(new Date(e.end))} (${e.title}) verwijderen uit Autotask?`, 'Verwijderen')) return;
      if (await act('ts.verwijder', { id: e.id }, { msg: 'Verwijderen...' })) { toast('Verwijderd.', 'g'); laad(); }
      return;
    }
    if (await act('ts.wijzig', { id: e.id, start: r.start.toISOString(), end: r.end.toISOString(), notes: r.notes }, { msg: 'Opslaan in Autotask...' })) { toast('Opgeslagen.', 'g'); laad(); }
  };

  return (
    <div className="klanten breed ts">
      <div className="headrow" style={{ marginBottom: 10, flexWrap: 'wrap', gap: 10 }}>
        <div className="m"><h2 style={{ margin: 0 }}>Timesheet</h2>
          <div className="hint" style={{ margin: 0 }}>Sleep tickets, projecttaken of algemene tijd naar je dag. Schuif blokken, of trek de onderrand om de duur te wijzigen. Alles per kwartier, direct in Autotask.</div></div>
        <div className="btns" style={{ alignItems: 'center' }}>
          <Btn s icon={ChevronLeft} onClick={() => verschuif(-1)} title={modus === 'week' ? 'Vorige week' : 'Vorige dag'} />
          <Btn s onClick={() => setDatum(dagStart(new Date()))}>Vandaag</Btn>
          <Btn s icon={ChevronRight} onClick={() => verschuif(1)} title={modus === 'week' ? 'Volgende week' : 'Volgende dag'} />
          <input type="date" value={`${datum.getFullYear()}-${String(datum.getMonth() + 1).padStart(2, '0')}-${String(datum.getDate()).padStart(2, '0')}`}
            onChange={(e) => e.target.value && setDatum(dagStart(new Date(e.target.value + 'T00:00')))} style={{ width: 'auto' }} />
          <div className="ts-schakel">
            <button type="button" className={modus === 'dag' ? 'on' : ''} onClick={() => setModus('dag')}>Dag</button>
            <button type="button" className={modus === 'week' ? 'on' : ''} onClick={() => setModus('week')}>Week</button>
          </div>
          <Vernieuw s onClick={laad} />
          <Btn s icon={Plus} onClick={() => snelTicket()} title="Ticket vergeten aan te maken? Maak het hier achteraf, met tijd en eventueel meteen afgerond">Snel ticket</Btn>
        </div>
      </div>
      {fout && <Msg kind="warn">{fout}</Msg>}
      <WeekBalk datum={datum} onWissel={(d) => { setModus('week'); setDatum(d); }} onGewijzigd={() => laad()} />

      {modus === 'week' && entries && norm > 0 && (() => {
        const ma = [0, 1, 2, 3, 4].reduce((s, i) => s + totaal(week[i]), 0);
        const we = totaal(week[5]) + totaal(week[6]);
        return <div className="hint" style={{ margin: '0 0 8px' }}>Deze week <b>{uren(ma)}</b> van {uren(norm)} uur{ma < norm ? <> · nog <b>{uren(norm - ma)}</b></> : ' · vol'}{we > 0 ? ` · weekend ${uren(we)} (after hours, extra)` : ''}</div>;
      })()}
      <div className="ts-raam">
        <Zijbalk bronnen={bronnen} onKlik={(b) => { const n = new Date(); const s = dagStart(dagen[0]); s.setHours(n.getHours(), naarKwartier(n.getMinutes())); nieuw(b, s); }} />
        <div className={'ts-schema' + (bezig && entries ? ' bijwerken' : '')}>
          <div className="ts-koppen" style={{ gridTemplateColumns: `52px repeat(${dagen.length}, 1fr)` }}>
            <div />
            {dagen.map((d) => {
              const t = totaal(d);
              const weekend = [0, 6].includes(d.getDay());   // weekend is after hours en nooit verplicht
              const doel = !weekend && norm >= 40 ? norm / 5 : 0;   // deeltijd: werkdagen verschillen, dus alleen een weektotaal
              return (
                <div key={d.toISOString()} className={'ts-kop' + (zelfdeDag(d, new Date()) ? ' vandaag' : '')}>
                  <b>{modus === 'week' ? `${DAGNAAM[d.getDay()]} ${d.getDate()}-${d.getMonth() + 1}` : datumNl(d)}</b>
                  <span className={!doel || t >= doel ? 'vol' : ''}>{uren(t)} uur{weekend && t > 0 ? ' · after hours' : doel && t < doel ? ` · nog ${uren(doel - t)}` : ''}</span>
                </div>);
            })}
          </div>
          {!entries ? <Loading text="Je tijd ophalen uit Autotask..." /> : (
            <div className="ts-scroll" ref={scroll}>
              <Raster dagen={dagen} vanUur={vanUur} totUur={totUur} entries={entries} onDrop={nieuw} onWijzig={wijzig} onBewerk={bewerk} />
            </div>)}
        </div>
      </div>
    </div>);
}

// ---------------------------------------------------------------- tijdgoedkeuring per week
// ISO-week 'JJJJ-Www' (zoals de backend): donderdag van de week bepaalt het jaar
export const isoWeek = (d) => {
  const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dag = x.getUTCDay() || 7;
  x.setUTCDate(x.getUTCDate() + 4 - dag);
  const j = x.getUTCFullYear();
  const w = Math.ceil(((x - Date.UTC(j, 0, 1)) / 86400000 + 1) / 7);
  return `${j}-W${String(w).padStart(2, '0')}`;
};
const weekMaandag = (code) => { const j = +code.slice(0, 4), w = +code.slice(6); const d = new Date(j, 0, 4); return plusDagen(maandag(d), (w - 1) * 7); };

function WeekBalk({ datum, onWissel, onGewijzigd }) {
  const week = isoWeek(datum);
  const [s, setS] = useState(null);
  const [fout, setFout] = useState('');
  const laad = (fresh) => api('tg.mijn', { week, fresh: !!fresh }, { quiet: true }).then((r) => { setS(r); setFout(''); }).catch((e) => { setS(null); setFout(e.message || 'onbekende fout'); });
  useEffect(() => { laad(false); }, [week]); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout) return <div className="tg-balk"><div className="m"><b>Weekstatus niet opgehaald</b><small>{fout}</small></div><Btn s onClick={() => laad(true)}>Opnieuw</Btn></div>;
  if (!s || !s.setup || !s.needsApproval) return null;
  const nr = +week.slice(6);
  if (s.mode === 'autotask') {   // indienen gebeurt in Autotask zelf; de app herinnert en opent Autotask
    return (
      <div className="tg-balk">
        <div className="m"><b>Week {nr}: {String(s.hours ?? 0).replace('.', ',')} uur geboekt</b>
          <small>Klaar met je week? Dien je timesheet in <b>in Autotask</b> (Timesheets &gt; mijn timesheet van deze week &gt; Submit). {s.approver || 'De goedkeurder'} keurt hem daar goed; daarna kan de tijd geboekt worden (Approve &amp; Post).</small></div>
        {s.autotaskUrl && <Btn s v="p" onClick={() => act('open.url', { url: s.autotaskUrl }, { nobusy: true, quiet: true })}>Autotask openen</Btn>}
      </div>);
  }
  const indienen = async () => {
    if (!await ask(`Week ${nr} indienen bij ${s.approver || 'de goedkeurder'}? Daarna kun je de tijd van die week niet meer wijzigen (tot je hem intrekt).`, 'Indienen')) return;
    const r = await act('tg.indienen', { week }, { msg: 'Week indienen...' });
    if (r) { toast(`Week ${nr} ingediend (${String(r.hours).replace('.', ',')} uur).`, 'g'); laad(true); onGewijzigd(); }
  };
  const intrekken = async () => { if (await act('tg.intrekken', { week }, { msg: 'Intrekken...' })) { toast(`Week ${nr} ingetrokken: je kunt weer wijzigen.`, 'g'); laad(true); onGewijzigd(); } };
  const kleur = { concept: '', ingediend: 'o', goedgekeurd: 'g', afgekeurd: 'r' }[s.status] || '';
  const toekomst = week > isoWeek(new Date());
  return (
    <div className={`tg-balk ${kleur}`}>
      <div className="m"><b>Week {nr}: {s.label}</b>
        <small>{s.status === 'goedgekeurd' ? `Goedgekeurd door ${s.approvedBy} op ${String(s.approvedAt || '').slice(0, 10).split('-').reverse().join('-')}`
          : s.status === 'ingediend' ? `Ingediend op ${String(s.submittedAt || '').slice(0, 10).split('-').reverse().join('-')}; ${s.approver || 'de goedkeurder'} keurt hem goed.`
            : s.status === 'afgekeurd' ? `Reden: ${s.reason}`
              : `Klaar met deze week? Dien hem in bij ${s.approver || 'de goedkeurder'}. Pas na goedkeuring wordt de tijd geboekt (Approve & Post).`}</small>
        {s.openWeeks?.length > 0 && <small className="tg-open">Nog niet ingediend: {s.openWeeks.map((w) => (
          <button key={w.week} type="button" className="linkknop" onClick={() => onWissel(weekMaandag(w.week))}>week {+w.week.slice(6)}{w.status === 'afgekeurd' ? ' (afgekeurd)' : ''}</button>))}</small>}
      </div>
      {(s.status === 'concept' || s.status === 'afgekeurd') && !toekomst && <Btn s v="p" onClick={indienen}>Week {nr} indienen</Btn>}
      {s.status === 'ingediend' && <Btn s onClick={intrekken}>Intrekken</Btn>}
    </div>);
}

// ---------------------------------------------------------------- raster met blokken
function Raster({ dagen, vanUur, totUur, entries, onDrop, onWijzig, onBewerk }) {
  const ref = useRef(null);
  const [sleep, setSleep] = useState(null);   // {id, dag, startMin, duur} tijdens slepen/rekken
  const [doel, setDoel] = useState(null);     // markering bij slepen uit de zijbalk
  const hoogte = (totUur - vanUur) * PX;
  const kolomVan = (clientX) => {
    const r = ref.current.getBoundingClientRect();
    const w = (r.width - 52) / dagen.length;
    return Math.max(0, Math.min(dagen.length - 1, Math.floor((clientX - r.left - 52) / w)));
  };
  const minVan = (clientY) => {
    const r = ref.current.getBoundingClientRect();
    return Math.max(0, Math.min((totUur - vanUur) * 60 - 15, naarKwartier(((clientY - r.top) / PX) * 60)));
  };
  const tijd = (dagIdx, min) => { const d = new Date(dagen[dagIdx]); d.setHours(vanUur, 0, 0, 0); return new Date(d.getTime() + min * 60000); };

  // Blok verschuiven of rekken met de muis
  const begin = (ev, e, wat) => {
    if (e.locked) { toast(e.lockReason || 'Deze tijdregel is al goedgekeurd of gefactureerd en kan niet meer worden verschoven.', 'e'); return; }
    ev.preventDefault();
    ev.stopPropagation();
    const s = new Date(e.start), t = new Date(e.end);
    const dagIdx = dagen.findIndex((d) => zelfdeDag(d, s));
    const startMin = (s.getHours() - vanUur) * 60 + s.getMinutes();
    const duur = Math.max(15, (t - s) / 60000);
    const y0 = ev.clientY, x0 = ev.clientX;
    let laatste = { id: e.id, dag: dagIdx, startMin, duur };
    let bewogen = false;
    const beweeg = (m) => {
      const dy = naarKwartier(((m.clientY - y0) / PX) * 60);
      if (Math.abs(m.clientY - y0) > 4 || Math.abs(m.clientX - x0) > 4) bewogen = true;
      laatste = wat === 'rek'
        ? { ...laatste, duur: Math.max(15, duur + dy) }
        : { ...laatste, dag: dagen.length > 1 ? kolomVan(m.clientX) : dagIdx, startMin: Math.max(0, Math.min((totUur - vanUur) * 60 - duur, startMin + dy)) };
      setSleep(laatste);
    };
    const los = () => {
      window.removeEventListener('pointermove', beweeg);
      window.removeEventListener('pointerup', los);
      setSleep(null);
      if (!bewogen) { if (wat !== 'rek') onBewerk(e); return; }
      if (laatste.dag === dagIdx && laatste.startMin === startMin && laatste.duur === duur) return;
      const ns = tijd(laatste.dag, laatste.startMin);
      onWijzig(e, ns, new Date(ns.getTime() + laatste.duur * 60000));
    };
    window.addEventListener('pointermove', beweeg);
    window.addEventListener('pointerup', los);
  };

  return (
    <div className="ts-raster" ref={ref} style={{ gridTemplateColumns: `52px repeat(${dagen.length}, 1fr)`, height: hoogte }}>
      <div className="ts-uren">
        {Array.from({ length: totUur - vanUur }, (_, i) => <div key={i} style={{ height: PX }}>{String(vanUur + i).padStart(2, '0')}:00</div>)}
      </div>
      {dagen.map((d, i) => (
        <div key={d.toISOString()} className={'ts-kolom' + (zelfdeDag(d, new Date()) ? ' vandaag' : '')}
          onDragOver={(ev) => { ev.preventDefault(); setDoel({ dag: i, min: minVan(ev.clientY) }); }}
          onDragLeave={() => setDoel(null)}
          onDrop={(ev) => {
            ev.preventDefault();
            setDoel(null);
            let bron = null;
            try { bron = JSON.parse(ev.dataTransfer.getData('application/json')); } catch { /* geen bron */ }
            if (bron) onDrop(bron, tijd(i, minVan(ev.clientY)));
          }}>
          {Array.from({ length: (totUur - vanUur) * 4 }, (_, k) => <div key={k} className={'ts-kwartier' + (k % 4 === 3 ? ' uur' : '')} style={{ height: KW }} />)}
          {zelfdeDag(d, new Date()) && <NuLijn vanUur={vanUur} totUur={totUur} />}
          {doel && doel.dag === i && <div className="ts-doel" style={{ top: (doel.min / 60) * PX, height: KW * 2 }}>{hhmm(tijd(i, doel.min))}</div>}
          {entries.filter((e) => {
            const pos = sleep && sleep.id === e.id ? sleep.dag : dagen.findIndex((x) => zelfdeDag(x, new Date(e.start)));
            return pos === i;
          }).map((e) => {
            const s = new Date(e.start), t = new Date(e.end);
            const p = sleep && sleep.id === e.id ? sleep : { startMin: (s.getHours() - vanUur) * 60 + s.getMinutes(), duur: Math.max(15, (t - s) / 60000) };
            const top = (p.startMin / 60) * PX, h = Math.max(KW, (p.duur / 60) * PX - 2);
            const vs = tijd(i, p.startMin), ve = new Date(vs.getTime() + p.duur * 60000);
            return (
              <div key={e.id} className={'ts-blok ' + (e.kind || '') + (sleep && sleep.id === e.id ? ' sleept' : '') + (e.locked ? ' slot' : '')}
                style={{ top, height: h, background: KLEUR[e.kind] }} onPointerDown={(ev) => begin(ev, e, 'schuif')}
                title={`${hhmm(vs)}-${hhmm(ve)} · ${e.title}${e.company ? ' · ' + e.company : ''}${e.notes ? '\n' + e.notes : ''}\n\nKlik: tijd aanpassen · klik op het nummer: ${e.kind === 'taak' ? 'project' : 'ticket'} openen · slepen: verschuiven`}>
                <div className="ts-blok-t">{e.locked && <Lock size={11} />}<b>{hhmm(vs)}-{hhmm(ve)}</b> {e.ref && ((e.kind === 'ticket' && e.refId) || (e.kind === 'taak' && e.projectId)
                  ? <button type="button" className="ts-ref" onPointerDown={(ev) => ev.stopPropagation()} onClick={(ev) => { ev.stopPropagation(); openBron(e); }} title={e.kind === 'ticket' ? 'Ticket openen' : 'Project openen'}>{e.ref}</button>
                  : <span>{e.ref}</span>)}</div>
                {h > 26 && <div className="ts-blok-n">{e.title}{e.company ? ` · ${e.company}` : ''}</div>}
                {h > 44 && e.notes && <div className="ts-blok-o">{e.notes}</div>}
                {!e.locked && <div className="ts-rek" onPointerDown={(ev) => begin(ev, e, 'rek')} title="Sleep om langer of korter te maken" />}
              </div>);
          })}
        </div>))}
    </div>);
}

function NuLijn({ vanUur, totUur }) {
  const [, tik] = useState(0);
  useEffect(() => { const t = setInterval(() => tik((x) => x + 1), 60000); return () => clearInterval(t); }, []);
  const n = new Date();
  const min = (n.getHours() - vanUur) * 60 + n.getMinutes();
  if (min < 0 || min > (totUur - vanUur) * 60) return null;
  return <div className="ts-nu" style={{ top: (min / 60) * PX }} />;
}

// ---------------------------------------------------------------- zijbalk met wat je kunt slepen
function Zijbalk({ bronnen, onKlik }) {
  const [q, setQ] = useState('');
  const [tab, setTab] = useState('tickets');
  const [proj, setProj] = useState(null);        // gekozen project met zijn taken
  const [gevonden, setGevonden] = useState([]);
  useEffect(() => {
    if (tab !== 'project' || q.trim().length < 2) { setGevonden([]); return undefined; }
    const t = setTimeout(() => api('ts.projecten', { q: q.trim() }, { quiet: true }).then((r) => setGevonden(r.projects)).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q, tab]);
  if (!bronnen) return <div className="ts-zij"><Loading text="Tickets en taken ophalen..." /></div>;
  const filter = (l) => l.filter((x) => !q || `${x.ref} ${x.title} ${x.company}`.toLowerCase().includes(q.toLowerCase()));
  const kiesProject = async (p) => {
    try {
      const r = await api('ts.projecten', { projectId: p.id, projectName: p.name, company: p.company }, { quiet: true });
      setProj({ ...p, tasks: r.tasks });
    } catch (e) { toast(e.message, 'e'); }
  };
  const lijst = tab === 'tickets' ? filter(bronnen.tickets) : tab === 'taken' ? filter(bronnen.tasks) : tab === 'algemeen' ? filter(bronnen.codes) : proj ? proj.tasks : [];
  return (
    <div className="ts-zij">
      <div className="ts-tabs">
        {[['tickets', 'Tickets', Ticket], ['taken', 'Mijn taken', FolderKanban], ['project', 'Project', BriefcaseBusiness], ['algemeen', 'Algemeen', Clock]].map(([k, l, I]) => (
          <button key={k} type="button" className={tab === k ? 'on' : ''} onClick={() => { setTab(k); setProj(null); setQ(''); }}><I size={13} />{l}</button>))}
      </div>
      <div className="ts-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder={tab === 'project' ? 'Zoek project...' : 'Filter...'} /></div>
      {bronnen.error && <div className="hint" style={{ color: 'var(--rd)' }}>{bronnen.error}</div>}
      {tab === 'project' && !proj && (
        <div className="ts-items">
          {gevonden.map((p) => <button key={p.id} type="button" className="ts-proj" onClick={() => kiesProject(p)}><b>{p.name}</b><small>{p.number} · {p.company}</small></button>)}
          {q.trim().length < 2 && <div className="hint">Typ minstens 2 letters van de projectnaam; kies het project en sleep een taak naar het schema.</div>}
        </div>)}
      {tab === 'project' && proj && <button type="button" className="linkknop" onClick={() => setProj(null)}><ChevronLeft size={13} /> {proj.name}</button>}
      {(tab !== 'project' || proj) && (
        <div className="ts-items">
          {lijst.map((x) => (
            <div key={`${x.kind}${x.id}`} className={'ts-item ' + x.kind} draggable
              onDragStart={(ev) => { ev.dataTransfer.setData('application/json', JSON.stringify(x)); ev.dataTransfer.effectAllowed = 'copy'; }}
              title="Sleep naar het schema (of klik om nu te boeken)">
              <GripVertical size={14} className="grip" />
              <div className="ts-item-t"><b>{x.title}</b><small>{[x.ref, x.company].filter(Boolean).join(' · ')}{x.kind === 'ticket' && x.mine === false ? ' · recent gewerkt' : ''}</small></div>
              <button type="button" className="ts-plus" onClick={() => onKlik(x)} title="Nu boeken (begint op dit moment)"><Plus size={14} /></button>
            </div>))}
          {!lijst.length && <div className="hint">{tab === 'algemeen' ? "Geen interne codes gevonden in Autotask (werksoort 'Regular (Internal) Time'). Vraag de app-beheerder die in Autotask aan te maken." : 'Niets gevonden. Zoek op ticketnummer, onderwerp of klant.'}</div>}
        </div>)}
    </div>);
}

// ---------------------------------------------------------------- venster: nieuw blok of bestaand blok aanpassen
function Blok({ bron, start, minuten, bestaand, close }) {
  const s0 = bestaand ? new Date(bestaand.start) : start;
  const e0 = bestaand ? new Date(bestaand.end) : new Date(start.getTime() + minuten * 60000);
  const [van, setVan] = useState(hhmm(s0));
  const [tot, setTot] = useState(hhmm(e0));
  const [tekst, setTekst] = useState(bestaand ? bestaand.notes : '');
  const [buiten, setBuiten] = useState(false);
  const [niveau, setNiveau] = useState('');
  const [sluit, setSluit] = useState('');   // '' = ticket open laten, 'complete' of 'invoice' (afgerond met licentie-/telefoniewijziging)
  const [wijz, setWijz] = useState(null);   // bij 'invoice': welke licentie/telefonie erbij of eraf ging
  const soort = bestaand ? bestaand.kind : bron.kind;
  const titel = bestaand ? bestaand.title : bron.title;
  // loopt er een timer op dit ticket of deze taak? Dan zit die tijd meestal in dit blok: timer op nul, anders boek je dubbel (audit B3)
  const timerMin = !bestaand && (soort === 'ticket' || soort === 'taak') ? klokMinuten(soort, bron.id) : null;
  const [timerMee, setTimerMee] = useState(true);
  const zetTijd = (basis, t) => { const [h, m] = t.split(':').map(Number); const d = new Date(basis); d.setHours(h, m, 0, 0); return d; };
  const vs = zetTijd(s0, van), ve = zetTijd(s0, tot);
  const duur = (ve - vs) / 60000;
  const ok = duur > 0 && (soort === 'algemeen' || tekst.trim().length >= 3) && (sluit !== 'invoice' || wijzigingOk(wijz));
  const snel = (m) => setTot(hhmm(new Date(vs.getTime() + m * 60000)));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CalendarDays size={18} />{bestaand ? 'Tijd aanpassen' : 'Tijd boeken'}</h3>
      <div className="hint" style={{ marginTop: 0 }}><b>{titel}</b>{(bestaand || bron).company ? ` · ${(bestaand || bron).company}` : ''} · {datumNl(s0)}</div>
      {bestaand && bestaand.locked && <Msg kind="info">{bestaand.lockReason || 'Deze tijdregel is al goedgekeurd of gefactureerd; Autotask staat wijzigen niet meer toe.'}</Msg>}
      <div className="btns" style={{ alignItems: 'center', marginTop: 8 }}>
        <label className="f" style={{ margin: 0 }}>Van</label><Tijd value={van} onChange={(e) => setVan(e.target.value)} style={{ width: 120 }} />
        <label className="f" style={{ margin: 0 }}>tot</label><Tijd value={tot} onChange={(e) => setTot(e.target.value)} style={{ width: 120 }} />
        <span className="hint" style={{ margin: 0 }}>{duur > 0 ? `${Math.floor(duur / 60)}:${String(duur % 60).padStart(2, '0')} uur` : 'eindtijd na begintijd'}</span>
      </div>
      <div className="btns" style={{ marginTop: 6 }}>{[15, 30, 45, 60, 90, 120].map((m) => <Kies key={m} on={duur === m} onClick={() => snel(m)}>{m < 60 ? `${m} min` : `${m / 60} uur`}</Kies>)}</div>
      <label className="f">Wat heb je gedaan?{soort === 'algemeen' ? ' (optioneel)' : ''}</label>
      <textarea rows={4} autoFocus value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder={soort === 'algemeen' ? 'Bijv. teamoverleg' : 'Bijv. Outlook-profiel opnieuw aangemaakt, werkt weer'} />
      {!bestaand && soort !== 'algemeen' && <div style={{ marginTop: 8, display: 'flex', gap: 14, flexWrap: 'wrap' }}>{soort === 'ticket' && <NiveauKeuze value={niveau} onChange={setNiveau} />}<BuitenContract value={buiten} onChange={setBuiten} taak={soort === 'taak'} /></div>}
      {!bestaand && soort === 'ticket' && <>
        <label className="f">Ticket</label>
        <div className="btns" style={{ margin: 0 }}>
          <button type="button" className={'btn s' + (!sluit ? ' p' : '')} onClick={() => setSluit('')} title="Er moet nog meer gebeuren">Open laten</button>
          {EIND.map(([k, l, d]) => <button key={k} type="button" className={'btn s' + (sluit === k ? ' p' : '')} onClick={() => setSluit(k)} title={d}>{l}</button>)}
        </div>
        {sluit && <div className="hint" style={{ margin: '4px 0 0' }}>{(EIND.find(([k]) => k === sluit) || [])[2]} Wat je hierboven schrijft, komt ook als oplossing in het ticket.</div>}
        {sluit === 'invoice' && <WijzigingInvoer t={{ id: bron.id, companyId: bron.companyId, company: bron.company }} value={wijz} onChange={setWijz} />}
      </>}
      {timerMin && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={timerMee || !!sluit} disabled={!!sluit} onChange={(e) => setTimerMee(e.target.checked)} />
        <span>De timer van {soort === 'taak' ? 'deze taak' : 'dit ticket'} ({timerMin} min) zit in deze tijd: timer op nul zetten{sluit ? ' (bij afronden altijd)' : ''}</span></label>}
      <div className="foot">
        {bestaand && !bestaand.locked && <button className="btn" style={{ marginRight: 'auto', color: 'var(--rd)' }} onClick={() => close({ verwijder: true })}><Trash2 size={15} /> Verwijderen</button>}
        {bestaand && bestaand.kind === 'ticket' && bestaand.refId && <button className="btn" {...naast('ticket', bestaand.refId)} onClick={() => { close(null); openTicket(bestaand.refId); }}><Ticket size={15} /> Ticket openen</button>}
        {bestaand && bestaand.kind === 'taak' && bestaand.projectId && <button className="btn" onClick={() => { close(null); openBron(bestaand); }}><FolderKanban size={15} /> Project openen</button>}
        {bestaand && bestaand.url && <button className="btn" onClick={() => act('open.url', { url: bestaand.url }, { nobusy: true, quiet: true })} title="Openen in Autotask"><ExternalLink size={15} /> Autotask</button>}
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok || (bestaand && bestaand.locked)} onClick={() => close({ start: vs, end: ve, notes: tekst.trim(), outside: buiten, niveau, close: sluit, changes: sluit === 'invoice' ? wijzigingVelden(wijz) : [], klok: !!timerMin && (timerMee || !!sluit) })}>{bestaand ? 'Opslaan' : sluit ? 'Boeken en afronden' : 'Boeken'}</button>
      </div>
    </>);
}

// ---------------------------------------------------------------- snel ticket (vergeten aan te maken)
function SnelTicket({ start, close }) {
  const [opties, setOpties] = useState(null);
  const [zoek, setZoek] = useState('');
  const [gevonden, setGevonden] = useState([]);
  const [klant, setKlant] = useState(null);
  const [contacten, setContacten] = useState([]);
  const [v, setV] = useState({ contactId: '', title: '', notes: '', datum: `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, '0')}-${String(start.getDate()).padStart(2, '0')}`,
    van: hhmm(start), tot: hhmm(new Date(start.getTime() + 30 * 60000)), done: true, end: 'complete', resolution: '', wijz: null });
  useEffect(() => { api('sd.opties', {}, { quiet: true }).then(setOpties).catch(() => setOpties({ companies: [] })); }, []);
  useEffect(() => {
    if (zoek.trim().length < 2) { setGevonden([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => setGevonden(r.companies)).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [zoek]);
  useEffect(() => { if (klant) api('at.contacten', { companyId: klant.id }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([])); }, [klant]);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const tijd = (t) => { const [h, m] = t.split(':').map(Number); const d = new Date(`${v.datum}T00:00`); d.setHours(h, m, 0, 0); return d; };
  const s = tijd(v.van), e = tijd(v.tot);
  const duur = (e - s) / 60000;
  const lijst = zoek.trim().length >= 2 ? gevonden : (opties?.companies || []);
  const wijzigingNodig = v.done && v.end === 'invoice';
  const [bezig, setBezig] = useState(false);
  const [gemaakt, setGemaakt] = useState(null);   // ticket bestaat al, de tijd nog niet: opnieuw proberen boekt alleen de tijd (audit B5)
  const aanmaken = async () => {
    const r = { companyId: klant.id, contactId: v.contactId ? +v.contactId : null, title: v.title.trim(), notes: v.notes.trim(),
      start: s.toISOString(), end: e.toISOString(), done: v.done, endStatus: v.end, resolution: v.resolution.trim(), changes: wijzigingNodig ? wijzigingVelden(v.wijz) : [] };
    setBezig(true);
    if (gemaakt) {
      const y = await metToch('ts.nieuw', { kind: 'ticket', refId: gemaakt.id, start: r.start, end: r.end, notes: r.notes, close: r.done ? r.endStatus : '', resolution: r.resolution, changes: r.changes },
        { msg: `Tijd boeken op ticket ${gemaakt.number}...` });
      setBezig(false);
      if (y) close({ ticket: gemaakt, closed: y.closed, warning: y.warning });
      return;
    }
    const x = await act('ts.ticket', r, { msg: r.done ? 'Ticket aanmaken, tijd boeken en afronden...' : 'Ticket aanmaken en tijd boeken...' });
    setBezig(false);
    if (!x) return;
    if (x.timeError) {   // ticket staat er, de tijd niet: venster wordt 'tijd boeken op ticket X'
      setGemaakt(x.ticket);
      toast(`Ticket ${x.ticket.number} is aangemaakt, maar de tijd boeken lukte niet: ${x.timeError}`, 'e');
      return;
    }
    close(x);
  };
  const ok = klant && v.title.trim().length >= 3 && v.notes.trim().length >= 3 && duur > 0 && (!wijzigingNodig || wijzigingOk(v.wijz));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Ticket size={18} />Snel ticket (achteraf)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Vergeten een ticket aan te maken? Het ticket komt op jouw naam, de tijd staat direct in je timesheet.</div>
      {gemaakt && <Msg kind="info">Ticket {gemaakt.number} is al aangemaakt. Pas zo nodig de tijd aan en klik op &apos;Tijd boeken op {gemaakt.number}&apos;: er komt geen tweede ticket.</Msg>}
      <label className="f">Klant</label>
      {klant ? <div className="btns" style={{ alignItems: 'center' }}><b>{klant.name}</b>{!gemaakt && <button className="linkknop" onClick={() => { setKlant(null); setContacten([]); setV({ ...v, contactId: '' }); }}>andere klant</button>}</div> : (
        <>
          <div className="ts-zoek"><Search size={14} /><input autoFocus value={zoek} onChange={(ev) => setZoek(ev.target.value)} placeholder="Zoek klant (of kies een gekoppelde klant hieronder)..." /></div>
          <div style={{ display: 'grid', gap: 4, marginTop: 6, maxHeight: 180, overflow: 'auto' }}>
            {lijst.slice(0, 40).map((b) => <button key={b.id} type="button" className="ts-proj" onClick={() => setKlant(b)}><b>{b.name}</b></button>)}
            {!opties && <Loading text="Klanten ophalen..." />}
          </div>
        </>)}
      {klant && <>
        <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 220px', minWidth: 200 }}><label className="f">Contactpersoon</label>
            <select value={v.contactId} onChange={z('contactId')} style={{ width: '100%' }}><option value="">Geen</option>{contacten.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
          <div style={{ flex: 'none' }}><label className="f">Datum</label><input type="date" value={v.datum} onChange={z('datum')} style={{ width: 160 }} /></div>
          <div style={{ flex: 'none' }}><label className="f">Van</label><Tijd value={v.van} onChange={z('van')} style={{ width: 110 }} /></div>
          <div style={{ flex: 'none' }}><label className="f">Tot</label><Tijd value={v.tot} onChange={z('tot')} style={{ width: 110 }} /></div>
          <div style={{ alignSelf: 'flex-end', paddingBottom: 8 }}><span className="hint" style={{ margin: 0 }}>{duur > 0 ? `${Math.floor(duur / 60)}:${String(duur % 60).padStart(2, '0')} uur` : 'eindtijd na begintijd'}</span></div>
        </div>
        <label className="f">Onderwerp</label>
        <input value={v.title} onChange={z('title')} placeholder="Bijv. Outlook start niet op bij receptie" style={{ width: '100%' }} />
        <label className="f">Wat heb je gedaan?</label>
        <textarea rows={3} value={v.notes} onChange={z('notes')} placeholder="Komt in de tijdregel" />
        <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={v.done} onChange={z('done')} /><span><b>Is het al afgerond?</b></span></label>
        {v.done && <>
          <div style={{ marginTop: 6 }}><EindKeuze value={v.end} onChange={(x) => setV({ ...v, end: x })} /></div>
          {wijzigingNodig && <WijzigingInvoer t={{ companyId: klant.id, company: klant.name }} value={v.wijz} onChange={(w) => setV((o) => ({ ...o, wijz: w }))} />}
          <label className="f">Wat is er gebeurd / opgelost?</label>
          <><textarea rows={3} value={v.resolution} onChange={z('resolution')} placeholder="Leeg = zelfde als hierboven" /><Schrijfhulp tekst={v.resolution} soort={'oplossing'} titel={''} onVervang={(w) => setV({ ...v, resolution: w })} /></>
        </>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(gemaakt ? { ticket: gemaakt, alleenTicket: true } : null)}>{gemaakt ? 'Sluiten zonder tijd' : 'Annuleren'}</button>
        <button className="btn p" disabled={!ok || bezig} onClick={aanmaken}>
          {gemaakt ? `Tijd boeken op ${gemaakt.number}` : v.done ? 'Aanmaken, boeken en afronden' : 'Aanmaken en boeken'}</button></div>
    </>);
}