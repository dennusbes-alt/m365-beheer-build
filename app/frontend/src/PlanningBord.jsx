// Planbord (v2.154): automatisch planningsvoorstel als visuele tijdlijn. Balken verschuiven (slepen), langer/korter maken (rechterrand),
// medewerker en uren per taak wijzigen, taken toevoegen en weghalen. Onderaan per medewerker de belasting per week (projecturen tegenover
// vrije tijd). Een medewerker werkt nooit de hele dag aan één project: grens per dag (% van de werkdag en max. uren).
import { useEffect, useMemo, useRef, useState } from 'react';
import { CalendarCheck, Lock, Plus, RefreshCw, Save, Send, Trash2, Undo2, Upload, Wand2, ZoomIn, ZoomOut } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

const KLEUREN = ['#1b7ea9', '#2e9e6b', '#e08a1e', '#7b5cc4', '#d0457a', '#3fa7a0', '#4b6584', '#b8860b'];
const ZOOM = [40, 56, 76, 100];   // px per werkdag (smal ... breed)
const MAAND = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'];
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const vanIso = (s) => { const [y, m, d] = String(s).slice(0, 10).split('-').map(Number); return new Date(y, (m || 1) - 1, d || 1); };
const werkdag = (d) => { const x = new Date(d); while (x.getDay() === 0 || x.getDay() === 6) x.setDate(x.getDate() + 1); return x; };
const maandag = (d) => { const x = new Date(d); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
const kort = (s) => { if (!s) return ''; const d = vanIso(s); return `${d.getDate()} ${MAAND[d.getMonth()]}`; };
const weeknr = (s) => { const d = vanIso(s); d.setDate(d.getDate() + 3 - ((d.getDay() + 6) % 7)); const j = new Date(d.getFullYear(), 0, 4); return 1 + Math.round(((d - j) / 86400000 - 3 + ((j.getDay() + 6) % 7)) / 7); };
const uur = (h) => `${Math.round(h * 4) / 4}`.replace('.', ',');

function werkdagen(van, aantal) {
  const uit = []; const d = werkdag(van);
  while (uit.length < aantal) { if (d.getDay() !== 0 && d.getDay() !== 6) uit.push(iso(d)); d.setDate(d.getDate() + 1); }
  return uit;
}

export default function PlanningBord({ project, close, voorleggen }) {
  const [d, setD] = useState(null);
  const [taken, setTaken] = useState([]);
  const [inst, setInst] = useState({ maxPct: 0.5, maxDag: 4, start: '' });
  const [bezig, setBezig] = useState(false);
  const [gewijzigd, setGewijzigd] = useState(false);
  const [open, setOpen] = useState(null);   // taak-id met het bewerkpaneel
  const sleep = useRef(null);
  const [zoom, setZoom] = useState(1);
  const DAG = ZOOM[zoom];

  const laad = async (body = {}, stil = false) => {
    setBezig(true);
    try {
      const r = await api('pr.planvoorstel', { projectId: project.id, ...body }, { quiet: stil, label: 'Planning voorstellen' });
      setD(r);
      const concept = !body.tasks && !body.fresh && r.draft?.tasks?.length ? r.draft.tasks : null;
      const voorstel = r.plan.tasks.map((t) => ({ ...t, ...((concept || []).find((c) => String(c.id) === String(t.id)) || {}) }));
      const nieuw = (concept || []).filter((c) => String(c.id).startsWith('n') && !c.removed);
      const weg = (concept || []).filter((c) => c.removed && !voorstel.some((t) => String(t.id) === String(c.id) && !t.removed));
      const wegBody = (body.tasks || []).filter((t) => t.removed).map((t) => ({ id: t.id, title: t.title, phaseId: t.phaseId, person: t.assignedId, hours: t.hours, start: t.start, end: t.end, removed: true }));
      setTaken([...voorstel, ...nieuw, ...weg.filter((c) => !voorstel.some((t) => String(t.id) === String(c.id))), ...wegBody.filter((c) => !String(c.id).startsWith('n'))]
        .map((t) => ({ ...t, nieuw: String(t.id).startsWith('n') })));
      setInst({ maxPct: r.plan.settings.maxPct, maxDag: r.plan.settings.maxDag, start: r.plan.settings.start });
      setGewijzigd(!!concept && !body.tasks);
    } catch (e) { setD({ error: e.message }); }
    setBezig(false);
  };
  useEffect(() => { laad({}, true); }, [project.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const mensen = d?.people || [];
  const naam = (id) => mensen.find((m) => String(m.id) === String(id))?.name || (id == null ? 'Nog niemand' : `Medewerker ${id}`);
  const kleurVan = useMemo(() => {
    const ids = [...new Set(taken.map((t) => String(t.person ?? '')))].sort();
    return (id) => (id == null || id === '' ? '#9aa5b1' : KLEUREN[ids.indexOf(String(id)) % KLEUREN.length]);
  }, [taken]);

  // tijdas: werkdagen vanaf de maandag van de vroegste taak tot 10 werkdagen na de laatste
  const zicht = taken.filter((t) => !t.removed);
  const as = useMemo(() => {
    const starts = zicht.map((t) => t.start).filter(Boolean).sort();
    const eindes = zicht.map((t) => t.end).filter(Boolean).sort();
    const begin = maandag(vanIso(starts[0] || inst.start || iso(new Date())));
    const eind = vanIso(eindes[eindes.length - 1] || starts[0] || iso(new Date()));
    const n = Math.max(20, Math.ceil(((eind - begin) / 86400000) * 5 / 7) + 12);
    const dagen = werkdagen(begin, n);
    const idx = new Map(dagen.map((x, i) => [x, i]));
    const pos = (s) => { if (!s) return 0; let x = werkdag(vanIso(s)); const k = iso(x); if (idx.has(k)) return idx.get(k); return x < begin ? 0 : dagen.length - 1; };
    return { dagen, pos };
  }, [zicht.map((t) => t.start + t.end).join(), inst.start]); // eslint-disable-line react-hooks/exhaustive-deps
  const vandaag = as.dagen.indexOf(iso(werkdag(new Date())));

  const zet = (id, w, vast = true) => { setTaken((ts) => ts.map((t) => (String(t.id) === String(id) ? { ...t, ...w, ...(vast ? { fixed: true } : {}) } : t))); setGewijzigd(true); };
  const dagenVan = (t) => Math.max(1, as.pos(t.end) - as.pos(t.start) + 1);

  // slepen: hele balk verschuiven of de rechterrand verplaatsen
  const pakBalk = (e, t, soort) => {
    e.preventDefault(); e.stopPropagation();
    const s0 = as.pos(t.start); const e0 = as.pos(t.end);
    sleep.current = { id: t.id, soort, x: e.clientX, s0, e0, verplaatst: false };
    const beweeg = (ev) => {
      const s = sleep.current; if (!s) return;
      const dx = Math.round((ev.clientX - s.x) / DAG);
      if (dx !== 0) s.verplaatst = true;
      if (soort === 'balk') {
        const ns = Math.max(0, s.s0 + dx); const ne = ns + (s.e0 - s.s0);
        zet(s.id, { start: as.dagen[ns], end: as.dagen[Math.min(ne, as.dagen.length - 1)] });
      } else {
        const ne = Math.max(s.s0, s.e0 + dx);
        zet(s.id, { end: as.dagen[Math.min(ne, as.dagen.length - 1)] });
      }
    };
    const los = () => {
      window.removeEventListener('pointermove', beweeg); window.removeEventListener('pointerup', los);
      if (sleep.current && !sleep.current.verplaatst) setOpen((o) => (String(o) === String(t.id) ? null : t.id));
      sleep.current = null;
    };
    window.addEventListener('pointermove', beweeg); window.addEventListener('pointerup', los);
  };

  // belasting: uren van elke taak gelijk verdeeld over haar werkdagen; per medewerker per week tegenover de vrije tijd
  const belasting = useMemo(() => {
    const perDag = {};
    for (const t of zicht) {
      if (t.done || t.person == null || !t.start || !t.end) continue;
      if (!t.fixed && t.alloc && Object.keys(t.alloc).length) {   // voorstel: precies zoals berekend (dagen met weinig vrije tijd krijgen minder)
        for (const [x, h] of Object.entries(t.alloc)) { const k = `${t.person}|${x}`; perDag[k] = (perDag[k] || 0) + h; }
        continue;
      }
      const a = as.pos(t.start); const b = as.pos(t.end); const n = Math.max(1, b - a + 1);   // zelf geplaatst: gelijk verdeeld
      for (let i = a; i <= b; i += 1) { const k = `${t.person}|${as.dagen[i]}`; perDag[k] = (perDag[k] || 0) + (Number(t.hours) || 0) / n; }
    }
    const weken = []; for (let i = 0; i < as.dagen.length; i += 5) weken.push(as.dagen.slice(i, i + 5));
    const ids = [...new Set(zicht.filter((t) => t.person != null && !t.done).map((t) => String(t.person)))];
    return ids.map((p) => {
      const dagNorm = Number(d?.days?.[p]) || 8;
      const grens = Math.min(dagNorm * inst.maxPct, inst.maxDag);
      return {
        p, rijen: weken.map((w) => {
          const proj = w.reduce((s, x) => s + (perDag[`${p}|${x}`] || 0), 0);
          const vrij = w.reduce((s, x) => s + Math.max(0, d?.free?.[p]?.[x] ?? dagNorm * 0.7), 0);
          const teVeel = w.some((x) => (perDag[`${p}|${x}`] || 0) > grens + 0.05);
          return { proj, vrij, teVeel };
        }),
      };
    });
  }, [zicht, as, d, inst]);
  const teVeel = belasting.filter((b) => b.rijen.some((r) => r.teVeel || r.proj > r.vrij + 0.5));

  const fasen = d?.phases || [];
  const groepen = [...fasen.map((f) => ({ id: f.id, title: f.title })), { id: null, title: 'Zonder fase' }]
    .map((g) => ({ ...g, taken: zicht.filter((t) => (t.phaseId ?? null) === g.id || (g.id === null && !fasen.some((f) => f.id === t.phaseId))) }))
    .filter((g) => g.taken.length || g.id !== null);
  const faseVan = (g) => { const ts = g.taken.filter((t) => t.start && t.end); if (!ts.length) return null; return { start: ts.map((t) => t.start).sort()[0], end: ts.map((t) => t.end).sort().slice(-1)[0] }; };
  const weggehaald = taken.filter((t) => t.removed);
  const eind = zicht.filter((t) => !t.done && t.end).map((t) => t.end).sort().slice(-1)[0];

  const nieuweTaak = (fase) => {
    const f = faseVan(fase);
    const start = f?.start || inst.start || iso(werkdag(new Date()));
    const id = `n${Date.now()}`;
    const dagen = Math.max(1, Math.ceil(2 / inst.maxDag));
    const e = as.dagen[Math.min(as.pos(start) + dagen - 1, as.dagen.length - 1)];
    setTaken((ts) => [...ts, { id, title: 'Nieuwe taak', phaseId: fase.id, person: d?.project?.leadId ?? null, hours: 2, start, end: e, fixed: false, nieuw: true }]);
    setOpen(id); setGewijzigd(true);
  };
  const weg = (t) => { if (String(t.id).startsWith('n')) setTaken((ts) => ts.filter((x) => x.id !== t.id)); else zet(t.id, { removed: true }, false); setOpen(null); setGewijzigd(true); };

  const opnieuw = async (alles) => {
    if (alles && gewijzigd && !await ask('Opnieuw voorstellen zonder je eigen wijzigingen? Alles wat je hebt versleept of aangepast wordt opnieuw berekend (weggehaalde en nieuwe taken blijven).', 'Opnieuw voorstellen')) return;
    const tasks = taken.map((t) => ({ id: t.id, title: t.title, phaseId: t.phaseId, assignedId: t.person, hours: t.hours, removed: !!t.removed,
      fixed: alles ? false : !!t.fixed, start: t.start, end: t.end }));
    await laad({ tasks, maxPct: inst.maxPct, maxDag: inst.maxDag, start: inst.start, fresh: true });
    setGewijzigd(true);
  };
  const planVoorOpslag = () => ({ tasks: taken, maxPct: inst.maxPct, maxDag: inst.maxDag, phases: groepen.filter((g) => g.id !== null).map((g) => ({ id: g.id, ...faseVan(g) })).filter((f) => f.start) });
  const opslaan = async () => { const r = await act('pr.planvoorstel.bewaar', { projectId: project.id, plan: planVoorOpslag() }, { label: 'Planning opslaan' }); if (r) { setGewijzigd(false); toast('Concept-planning opgeslagen.', 'g'); } };
  const naarAutotask = async () => {
    const weggaan = weggehaald.filter((t) => !String(t.id).startsWith('n'));
    if (!await ask(`De planning in Autotask zetten? Begin- en einddatum, medewerker en schatting per taak${taken.some((t) => t.nieuw && !t.removed) ? ', nieuwe taken aanmaken' : ''}${weggaan.length ? ` en ${weggaan.length} taak/taken VERWIJDEREN (${weggaan.map((t) => t.title).join(', ')})` : ''}, en de fasedata bijwerken.`, 'In Autotask zetten', weggaan.length > 0)) return;
    const r = await act('pr.planvoorstel.toepassen', { projectId: project.id, plan: planVoorOpslag() }, { msg: 'Planning in Autotask zetten...' });
    if (!r) return;
    await act('pr.planvoorstel.bewaar', { projectId: project.id, plan: { ...planVoorOpslag(), tasks: [] } }, { quiet: true });
    toast(r.errors.length ? `Deels gelukt: ${r.errors.join('; ')}` : `In Autotask: ${r.tasks} taken bijgewerkt${r.removed ? `, ${r.removed} weggehaald` : ''}, ${r.phases} fasen.`, r.errors.length ? 'e' : 'g');
    laad({}, true);
  };
  const klant = () => voorleggen(groepen.filter((g) => g.id !== null).map((g) => ({ id: g.id, ...faseVan(g) })).filter((f) => f.start));

  if (!d) return <Loading text="Planning voorstellen op basis van de taken en de vrije tijd van de medewerkers..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  const breedte = as.dagen.length * DAG;
  const raster = { backgroundImage: `repeating-linear-gradient(90deg, transparent 0 ${DAG * 5 - 1}px, #d9e2ea ${DAG * 5 - 1}px ${DAG * 5}px), repeating-linear-gradient(90deg, transparent 0 ${DAG - 1}px, #f1f4f7 ${DAG - 1}px ${DAG}px)` };

  const balk = (t) => {
    if (!t.start || !t.end) return null;
    const l = as.pos(t.start) * DAG; const w = dagenVan(t) * DAG - 6;
    const k = t.done ? '#9aa5b1' : kleurVan(t.person);
    const tekst = `${uur(t.hours || 0)} uur · ${naam(t.person).split(' ')[0]}`;
    const past = w >= tekst.length * 7 + (t.fixed ? 34 : 22);   // past de tekst niet in de balk, dan ernaast
    return (<>
      <div className={'pb-balk' + (t.done ? ' klaar' : '')} style={{ left: l + 3, width: Math.max(w, 12), background: k }}
        title={`${t.title}\n${naam(t.person)} · ${uur(t.hours || 0)} uur\n${kort(t.start)} t/m ${kort(t.end)}${t.fixed ? '\nVastgezet (door jou geplaatst)' : ''}`}
        onPointerDown={t.done ? undefined : (e) => pakBalk(e, t, 'balk')}>
        {past && <span>{t.fixed && <Lock size={11} />}{tekst}</span>}
        {!t.done && <i className="pb-rand" onPointerDown={(e) => pakBalk(e, t, 'rand')} title="Sleep om langer of korter te maken" />}
      </div>
      {!past && <span className="pb-naast" style={{ left: l + Math.max(w, 12) + 10 }}>{t.fixed && <Lock size={11} />}{tekst}</span>}
    </>);
  };

  return (<div className="pb">
    <div className="pb-kop">
      <h3><CalendarCheck size={18} />Planning {d.project.name}</h3>
      <div className="pb-sam">
        <span>Klaar op <b>{eind ? kort(eind) + ' ' + eind.slice(0, 4) : '-'}</b></span>
        <span>{zicht.filter((t) => !t.done).length} open taken · {uur(zicht.filter((t) => !t.done).reduce((s, t) => s + (Number(t.hours) || 0), 0))} uur</span>
        {!d.capacity && <span className="pb-let">Capaciteitsplanner niet beschikbaar: gerekend met 70% van een werkdag vrij</span>}
      </div>
    </div>
    <div className="hint" style={{ marginTop: 0 }}>Automatisch voorgesteld op basis van de geschatte uren en de vrije tijd van de medewerkers (tickets, service calls, agenda en andere projecten tellen mee). Niemand werkt de hele dag aan één project: per dag hooguit het deel hieronder. Sleep een balk om te verschuiven, sleep de rechterrand om de duur te wijzigen, klik op een balk om medewerker en uren aan te passen. Wat je zelf plaatst blijft staan (slotje) bij Opnieuw voorstellen.</div>
    <div className="pb-inst">
      <label><span>Per dag max. <b>{Math.round(inst.maxPct * 100)}%</b> van de werkdag</span>
        <input type="range" min="0.2" max="1" step="0.05" value={inst.maxPct} onChange={(e) => setInst({ ...inst, maxPct: Number(e.target.value) })} /></label>
      <label><span>en hooguit <b>{uur(inst.maxDag)} uur</b> per dag</span>
        <input type="range" min="1" max="8" step="0.5" value={inst.maxDag} onChange={(e) => setInst({ ...inst, maxDag: Number(e.target.value) })} /></label>
      <label>Beginnen op<input type="date" value={inst.start || ''} onChange={(e) => setInst({ ...inst, start: e.target.value })} /></label>
      <Btn s icon={Wand2} disabled={bezig} onClick={() => opnieuw(false)} title="Opnieuw berekenen; door jou geplaatste taken blijven staan">Opnieuw voorstellen</Btn>
      <Btn s icon={RefreshCw} disabled={bezig} onClick={() => opnieuw(true)} title="Alles opnieuw berekenen, ook wat je zelf hebt geplaatst">Alles opnieuw</Btn>
      <span className="pb-zoom" role="group" aria-label="Breedte van de dagen">
        <button type="button" disabled={zoom === 0} onClick={() => setZoom((z) => Math.max(0, z - 1))} title="Smaller: meer weken in beeld"><ZoomOut size={15} /></button>
        <button type="button" disabled={zoom === ZOOM.length - 1} onClick={() => setZoom((z) => Math.min(ZOOM.length - 1, z + 1))} title="Breder: beter leesbaar"><ZoomIn size={15} /></button>
      </span>
    </div>
    <div className="pb-legenda">{[...new Set(zicht.filter((t) => !t.done).map((t) => String(t.person ?? '')))].map((p) => {
      const ts = zicht.filter((t) => !t.done && String(t.person ?? '') === p);
      return <span key={p || 'x'}><i style={{ background: kleurVan(p === '' ? null : p) }} /><b>{naam(p === '' ? null : p)}</b>{ts.length} {ts.length === 1 ? 'taak' : 'taken'} · {uur(ts.reduce((x, t) => x + (Number(t.hours) || 0), 0))} uur</span>;
    })}</div>
    {d.plan.warnings.length > 0 && <Msg kind="warn"><b>Let op:</b> {d.plan.warnings.slice(0, 5).join(' ')}{d.plan.warnings.length > 5 ? ` (en ${d.plan.warnings.length - 5} meer)` : ''}</Msg>}
    {teVeel.length > 0 && <Msg kind="warn">Te vol: {teVeel.map((b) => naam(b.p)).join(', ')} heeft in een week meer projectwerk dan vrije tijd of op een dag meer dan de grens. Schuif taken op of geef ze aan een collega (rood in de belasting onderaan).</Msg>}

    <div className="pb-raster">
      <div className="pb-links">
        <div className="pb-hk">Taak</div>
        {groepen.map((g) => (<div key={g.id ?? 'z'}>
          <div className="pb-fase">{g.title}<button type="button" className="pb-plus" onClick={() => nieuweTaak(g)} title="Taak toevoegen aan deze fase"><Plus size={13} />Taak</button></div>
          {g.taken.map((t) => (<div key={t.id} className={'pb-rij' + (String(open) === String(t.id) ? ' open' : '')}>
            <span className="pb-tt" title={t.title} onClick={() => setOpen(String(open) === String(t.id) ? null : t.id)}>
              <i style={{ background: t.done ? '#9aa5b1' : kleurVan(t.person) }} />{t.done ? <s>{t.title}</s> : <span>{t.title}</span>}</span>
            {String(open) === String(t.id) && !t.done && (<div className="pb-bewerk" onPointerDown={(e) => e.stopPropagation()}>
              {t.nieuw && <input value={t.title} onChange={(e) => zet(t.id, { title: e.target.value }, false)} aria-label="Titel" autoFocus />}
              <select value={t.person ?? ''} onChange={(e) => zet(t.id, { person: e.target.value === '' ? null : (Number(e.target.value) || e.target.value) })} aria-label="Medewerker">
                <option value="">Nog niemand</option>{mensen.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
              <label>Uren<input type="number" min="0.25" step="0.25" value={t.hours ?? ''} onChange={(e) => zet(t.id, { hours: Number(e.target.value) })} /></label>
              <label>Van<input type="date" value={t.start || ''} onChange={(e) => zet(t.id, { start: e.target.value, end: t.end && t.end >= e.target.value ? t.end : e.target.value })} /></label>
              <label>Tot<input type="date" value={t.end || ''} min={t.start} onChange={(e) => zet(t.id, { end: e.target.value })} /></label>
              {t.fixed && <button type="button" className="lnk" onClick={() => zet(t.id, { fixed: false }, false)}>Losmaken (mag weer verschoven worden)</button>}
              <button type="button" className="lnk rood" onClick={() => weg(t)}><Trash2 size={12} />Weghalen</button>
            </div>)}
          </div>))}
        </div>))}
      </div>
      <div className="pb-rechts">
        <div style={{ width: breedte, position: 'relative' }}>
          <div className="pb-as">
            <div className="pb-weken">{as.dagen.filter((_, i) => i % 5 === 0).map((x) => <span key={x} style={{ width: DAG * 5 }}>Week {weeknr(x)} · {kort(x)}</span>)}</div>
            <div className="pb-dagen">{as.dagen.map((x, i) => (<span key={x} className={(vanIso(x).getDay() === 1 ? 'ma' : '') + (i === vandaag ? ' nu' : '')} style={{ width: DAG }}>
              {['ma', 'di', 'wo', 'do', 'vr'][vanIso(x).getDay() - 1]}{DAG >= 56 ? ` ${vanIso(x).getDate()}` : ''}</span>))}</div>
          </div>
          {vandaag >= 0 && <i className="pb-nu" style={{ left: vandaag * DAG + DAG / 2 }} />}
          {groepen.map((g) => { const f = faseVan(g); return (<div key={g.id ?? 'z'}>
            <div className="pb-fase pb-faseband">{f && <div className="pb-fasebalk" style={{ left: as.pos(f.start) * DAG, width: (as.pos(f.end) - as.pos(f.start) + 1) * DAG }} />}</div>
            {g.taken.map((t) => <div key={t.id} className={'pb-rij pb-lijn' + (String(open) === String(t.id) ? ' open' : '')} style={raster}>{balk(t)}</div>)}
          </div>); })}
        </div>
      </div>
    </div>

    {belasting.length > 0 && <div className="pb-last">
      <div className="pb-hk">Belasting per week (projecturen / vrije tijd)</div>
      {belasting.map((b) => (<div key={b.p} className="pb-lrij"><span><i style={{ background: kleurVan(b.p) }} />{naam(b.p)}</span>
        <div className="pb-lweken">{b.rijen.map((r, i) => {
          const pct = r.vrij > 0 ? Math.min(100, (r.proj / r.vrij) * 100) : (r.proj > 0 ? 100 : 0);
          const rood = r.teVeel || r.proj > r.vrij + 0.5;
          return (<div key={i} className={'pb-lw' + (rood ? ' rood' : '')} style={{ width: DAG * 5 - 6 }} title={`Week van ${kort(as.dagen[i * 5])}: ${uur(r.proj)} uur project, ${uur(r.vrij)} uur vrij${r.teVeel ? '\nOp een dag boven de grens' : ''}`}>
            <div style={{ width: `${pct}%`, background: rood ? '#d0453a' : kleurVan(b.p) }} />{r.proj > 0 ? <em>{uur(r.proj)}</em> : null}</div>);
        })}</div></div>))}
    </div>}

    {weggehaald.length > 0 && <div className="pb-weg"><b>Weggehaald</b> (verdwijnt pas bij In Autotask zetten): {weggehaald.map((t) => (
      <span key={t.id}>{t.title}<button type="button" className="lnk" onClick={() => zet(t.id, { removed: false }, false)}><Undo2 size={12} />terug</button></span>))}</div>}

    <div className="foot">
      <Btn onClick={() => close()}>Sluiten</Btn>
      <Btn icon={Save} disabled={bezig || !gewijzigd} onClick={opslaan}>Opslaan als concept</Btn>
      <Btn icon={Upload} disabled={bezig} onClick={naarAutotask}>In Autotask zetten</Btn>
      <Btn v="p" icon={Send} disabled={bezig} onClick={klant}>Voorleggen aan de klant</Btn>
    </div>
  </div>);
}
