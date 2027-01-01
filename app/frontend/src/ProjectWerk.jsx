// Projectwerk (v2.111): begeleiding binnen een project (backend h_projectwerk).
// - Per taak: knoppen naar het onderdeel van de app waar je de taak afhandelt (de taak wordt dan je actieve taak: acties en tijd komen erop),
//   de lijsten om informatie te verzamelen en de meting.
// - Informatie verzamelen: vragenlijsten en tabellen per project, gedeeld met collega's, met voortgang en wat nog ontbreekt.
// - Metingen: NEN 7510- of NIS2-meting in de tenant van de klant als bewijs (momentopname).
// - Wat er in IT Glue komt (per soort project een vaste set documenten plus de verzamelde informatie).
import { useEffect, useState } from 'react';
import { ArrowUpRight, ClipboardList, FileText, Gauge, ListPlus, Mail, Megaphone, NotebookPen, Plus, Trash2, Wand2, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip } from './ui.jsx';
import { openBedrijf } from './store.jsx';
import { aankondigen, productVoorTaak, producten } from './Aankondigen.jsx';
import { naarM365 } from './koppelingen.js';
import { zetActiefTicket } from './ActiefTicket.jsx';
import { klantBericht, openTaakInfo, useKlantOpties } from './ProjectKlant.jsx';
import { metOrganisatie } from './OrgKiezen.jsx';

const JN = [['ja', 'Ja'], ['deels', 'Deels'], ['nee', 'Nee'], ['nvt', 'N.v.t.']];
const ST = { ok: ['g', 'in orde'], warn: ['o', 'aandacht'], err: ['r', 'actie nodig'], unknown: ['mu', 'onbekend'] };
const METING = { nen: 'NEN 7510-meting', nis2: 'NIS2-meting' };

// Projectwerk ophalen bij een project (taken met hun markeringen gaan mee: de server bepaalt de koppelingen en de lijsten)
export function useWerk(project, tasks) {
  const [w, setW] = useState(null);
  const sl = project ? `${project.id}:${(tasks || []).map((t) => t.id).join(',')}` : '';
  const laad = () => (project ? api('pr.werk', { projectId: project.id, name: project.name, tasks: (tasks || []).map((t) => ({ id: t.id, title: t.title, marks: t.marks })) }, { quiet: true })
    .then(setW).catch(() => setW({ sets: [], tasks: {}, measurements: [], catalog: [], docs: [] })) : null);
  useEffect(() => { laad(); }, [sl]); // eslint-disable-line react-hooks/exhaustive-deps
  return [w, laad];
}

// Naar het onderdeel van de app. ctx = {project: {id, name, company, companyId}, task?, onMin?}
export async function openKoppeling(l, ctx) {
  const { project: p, task: t } = ctx;
  if (l.kind === 'itglue') {
    const x = await metOrganisatie('doc.project', { projectId: p.id }, { msg: 'Projectdocumentatie opbouwen in IT Glue (kan een minuut duren)...' });
    if (x) toast(`Bijgewerkt in IT Glue: ${x.docs.map((d) => d.soort).join(', ')}.`, 'g');
    return;
  }
  if (l.kind === 'bedrijf') { if (p.companyId != null) openBedrijf(p.companyId); return; }
  if (l.kind === 'comm') { if (ctx.onBericht) ctx.onBericht({ kind: 'voortgang' }); return; }
  if (l.kind === 'taakinfo') { if (ctx.onInfo && t) ctx.onInfo(t); return; }
  if (l.kind === 'producten') { if (ctx.onMin) ctx.onMin(); window.dispatchEvent(new CustomEvent('jd-producten', { detail: { projectId: p.id, taskId: t?.id } })); return; }
  if (l.kind === 'labels') { window.dispatchEvent(new CustomEvent('jd-labels', { detail: { projectId: p.id } })); return; }
  if (l.kind === 'afspraak') { if (ctx.onMin) ctx.onMin(); window.dispatchEvent(new CustomEvent('jd-afspraak', { detail: { projectId: p.id, taskId: t?.id } })); return; }
  if (t && !t.done) await zetActiefTicket({ id: t.id, soort: 'taak', number: '', title: t.title, project: p.name, projectId: p.id, company: p.company });
  if (ctx.onMin) ctx.onMin();
  if (l.kind === 'm365') { naarM365({ companyId: p.companyId, company: p.company, view: l.target }); return; }
  if (l.target === 'dmarc' && l.sub) { try { localStorage.setItem('m365.mailbev', l.sub); } catch { /* geen opslag */ } }
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: l.target, sd: l.target === 'servicedesk' ? l.sub : undefined } }));
}

export async function meten(ctx, profiel, laad) {
  const { project: p } = ctx;
  const x = await act('pr.meting', { projectId: p.id, profile: profiel, companyId: p.companyId, company: p.company },
    { msg: `${METING[profiel]} uitvoeren in Microsoft 365 van ${p.company} (kan een minuut duren)...` });
  if (!x) return;
  const m = x.measurement;
  toast(`${m.name} vastgelegd: score ${m.score}%, ${m.checks.filter((c) => c.status === 'ok').length} van ${m.checks.length} in orde${x.domains ? `; ${x.domains} domein(en) bijgewerkt` : ''}.`, 'g');
  if (laad) laad();
}

export async function openLijst(ctx, set, laad) {
  const r = await openModal((close) => <LijstVenster set={set} ctx={ctx} close={close} />, { xl: true });
  if (!r) return;
  const x = await act('pr.info.zet', { projectId: ctx.project.id, set: set.key, values: r }, { msg: 'Opslaan...' });
  if (x) { toast(x.changed ? `${set.title}: ${x.changed} veld(en) opgeslagen (${x.progress.done}/${x.progress.total}).` : 'Niets gewijzigd.', 'g'); if (laad) laad(); }
}

const pctVan = (v) => (v.req ? Math.round((v.reqDone * 100) / v.req) : v.total ? Math.round((v.done * 100) / v.total) : 0);

// Knoppen bij een taak (in de takenlijst en in het taakvenster)
export function TaakActies({ w, t, ctx, laad, groot = false }) {
  const x = w?.tasks?.[String(t.id)];
  if (!x) return null;
  const sets = x.info.map((k) => w.sets.find((s) => s.key === k)).filter(Boolean);
  return (
    <div className={'pw-acties' + (groot ? ' groot' : '')}>
      {x.links.filter((l) => l.kind !== 'taakinfo').map((l) => (
        <button key={l.key} type="button" className={'pw-link' + (l.kind === 'comm' || l.kind === 'taakinfo' ? ' pw-eigen' : '')} onClick={() => openKoppeling(l, { ...ctx, task: t })}
          title={(l.kind === 'm365' || l.kind === 'start' ? 'Openen in de app; deze taak wordt je actieve taak (acties en tijd komen erop).' : l.label) + (x.guessed ? ' (voorstel op basis van de titel)' : '')}>
          {l.kind === 'comm' ? <Mail size={12} /> : l.kind === 'taakinfo' ? <NotebookPen size={12} /> : <ArrowUpRight size={12} />} {l.label}</button>))}
      {sets.map((s) => (
        <button key={s.key} type="button" className={'pw-lijst' + (s.progress.reqDone >= s.progress.req && s.progress.done ? ' af' : '')} onClick={() => openLijst(ctx, s, laad)} title={s.intro}>
          <ClipboardList size={12} /> {s.title} <b>{s.progress.done}/{s.progress.total}</b></button>))}
      {ctx.onInfo && (
        <button type="button" className={'pw-info' + (x.notes ? ' gevuld' : '')} onClick={() => ctx.onInfo(t)} title="Informatie bij deze taak vastleggen: gaat altijd mee naar IT Glue (projectdocumentatie)">
          <NotebookPen size={12} /> {x.notes ? `Vastgelegd (${x.notes})` : 'Informatie vastleggen'}</button>)}
      <UitlegKnop t={t} ctx={ctx} />
      {x.stand && <Stand s={x.stand} />}
      {x.meting.map((k) => <button key={k} type="button" className="pw-meet" onClick={() => meten(ctx, k, laad)} title="Meting in Microsoft 365 van de klant vastleggen als bewijs"><Gauge size={12} /> {METING[k]}</button>)}
    </div>);
}

// v2.148: taak over phishing, training, wachtwoordmanager of een andere verandering: uitleg aan de medewerkers van de klant sturen
function UitlegKnop({ t, ctx }) {
  const [p, setP] = useState(null);
  useEffect(() => { let weg = false; producten().then((l) => { if (!weg) setP(productVoorTaak(l, t.title) || null); }); return () => { weg = true; }; }, [t.title]);
  if (!p || ctx?.project?.companyId == null || ctx.project.companyId === '') return null;
  return <button type="button" className="pw-link pw-eigen" onClick={() => aankondigen({ product: p.key, klant: { companyId: ctx.project.companyId, company: ctx.project.company }, extra: { projectId: ctx.project.id, taskId: t.id } })}
    title={`Uitleg over "${p.title}" naar de medewerkers van de klant sturen (nu of ingepland)`}><Megaphone size={12} /> Uitleg aan medewerkers</button>;
}

// v2.143: hoe staat het bij de klant voor wat deze taak inricht (laatste meting + bijbehorende vragen)
function Stand({ s }) {
  const [open, setOpen] = useState(false);
  if (s.pending) return <span className="pw-stand mu" title={s.text}><Gauge size={12} /> Nog niet gemeten</span>;
  const k = { ok: 'g', warn: 'o', err: 'r' }[s.state];
  return (<span className="pw-stand-w">
    <button type="button" className={`pw-stand ${k}`} onClick={() => setOpen(!open)} title="Stand bij de klant (laatste meting en ingevulde lijsten)"><Gauge size={12} /> Bij de klant: {s.ok}/{s.total} in orde</button>
    {open && <span className="pw-stand-lijst">{s.items.map((x, i) => <span key={i}><Chip k={ST[x.status]?.[0]}>{ST[x.status]?.[1]}</Chip> {x.title}{x.text ? <small> {x.text}</small> : null}</span>)}
      {s.at && <small>Meting van {s.at}</small>}</span>}
  </span>);
}

// Paneel bovenaan het project: lijsten, metingen en wat er naar IT Glue gaat
export function WerkPaneel({ w, ctx, laad, tasks = [], phases = [] }) {
  const [open, setOpen] = useState(false);
  if (!w) return null;
  const m = w.measurements[0];
  const vorige = w.measurements.find((x, i) => i > 0 && x.profile === m?.profile);
  const toevoegen = async (k) => { if (k && await act('pr.info.lijst', { projectId: ctx.project.id, set: k }, { nobusy: true })) laad(); };
  const nvt = async (s) => {
    const n = s.progress.done;
    if (!await ask(`'${s.title}' is niet van toepassing bij deze klant?

De lijst verdwijnt uit dit project, telt niet meer als open punt en gaat niet naar IT Glue.${n ? ` De ${n} ingevulde antwoord(en) blijven bewaard.` : ''} Terugzetten kan via '+ Lijst toevoegen'.`, 'Niet van toepassing')) return;
    if (await act('pr.info.weg', { projectId: ctx.project.id, set: s.key }, { msg: 'Bijwerken...' })) { toast(`${s.title}: niet van toepassing.`, 'g'); laad(); }
  };
  // grote knop: de tijd hoort bij de eerste open taak waar dat onderdeel bij staat
  const rang = Object.fromEntries(phases.map((f, i) => [f.id, i]));
  const startTaak = w.start && tasks.filter((t) => !t.done && (w.tasks[t.id]?.links || []).some((l) => l.key === w.start.key)).sort((a, b) => (rang[a.phaseId] ?? 99) - (rang[b.phaseId] ?? 99))[0];
  const catalogus = [...(w.notApplicable || []).map((c) => ({ ...c, title: `${c.title} (was niet van toepassing)` })), ...w.catalog];
  if (!w.sets.length && !w.measure && !w.measurements.length) {
    return (
      <div className="pw-leeg"><ClipboardList size={14} /> Informatie verzamelen in dit project?
        <select value="" onChange={(e) => toevoegen(e.target.value)} style={{ width: 'auto' }}><option value="">Lijst toevoegen...</option>{w.catalog.map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</select></div>);
  }
  return (
    <div className="pwk">
      <div className="pw-kop">
        <div><b>{w.kindName ? `Begeleiding: ${w.kindName}` : 'Informatie verzamelen'}</b>
          <div className="hint" style={{ margin: 0 }}>Vul de lijsten in tijdens het project; ze komen letterlijk en verwerkt in de documentatie in IT Glue.{w.missing ? ` Nog ${w.missing} verplicht(e) punt(en) open.` : ' Alle verplichte punten zijn ingevuld.'}</div></div>
        <select value="" onChange={(e) => toevoegen(e.target.value)} style={{ width: 'auto' }} title="Extra lijst aan dit project toevoegen"><option value="">+ Lijst toevoegen...</option>{catalogus.map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</select>
      </div>
      {w.start && (
        <div className="pw-meting">
          <Wand2 size={18} />
          <div className="pw-meting-t"><b>{w.start.label}</b><span className="hint" style={{ margin: 0 }}>Per onderdeel zien wat al goed staat bij deze klant, en inrichten wat ontbreekt.{startTaak && <> Je tijd komt op de taak <b>{startTaak.title}</b>; wissel van taak met de knop bij die taak.</>}</span></div>
          <div className="btns" style={{ margin: 0 }}><Btn s v="p" icon={ArrowUpRight} onClick={() => openKoppeling(w.start, { ...ctx, task: startTaak })}>Openen bij deze klant</Btn></div>
        </div>)}
      {(w.measure || m) && (
        <div className="pw-meting">
          <Gauge size={18} />
          {m ? <div className="pw-meting-t"><b>{m.name}: {m.score}%</b>{vorige && <Chip k={m.score >= vorige.score ? 'g' : 'r'}>{m.score >= vorige.score ? '+' : ''}{m.score - vorige.score} t.o.v. {vorige.at.slice(0, 10)}</Chip>}
            <span className="hint" style={{ margin: 0 }}>{m.at} · {m.by || 'onbekend'} · {m.tenant} · {m.checks.filter((c) => c.status === 'ok').length} van {m.checks.length} in orde</span></div>
            : <div className="pw-meting-t"><b>Nog geen meting</b><span className="hint" style={{ margin: 0 }}>Leg aan het begin een nulmeting vast en aan het eind een eindmeting: dat is het bewijs van de verbetering.</span></div>}
          <div className="btns" style={{ margin: 0 }}>
            {m && <Btn s onClick={() => setOpen(!open)}>{open ? 'Verbergen' : 'Resultaten'}</Btn>}
            <Btn s icon={Gauge} onClick={() => meten(ctx, w.measure || m.profile, laad)}>{m ? 'Opnieuw meten' : `${METING[w.measure]} uitvoeren`}</Btn></div>
        </div>)}
      {open && m && (
        <div className="pw-checks">{m.checks.map((c) => (
          <div key={c.key} className="pw-check"><Chip k={ST[c.status]?.[0]}>{ST[c.status]?.[1] || c.status}</Chip><b>{c.title}</b>{c.ref && <span className="hint" style={{ margin: 0 }}>{c.ref}</span>}<span className="pw-check-t">{c.text}</span></div>))}
          {m.errors.length > 0 && <div className="hint">Niet te meten: {m.errors.join(', ')}.</div>}</div>)}
      <div className="pw-raster">{w.sets.map((s) => {
        const v = s.progress;
        const klaar = v.reqDone >= v.req && v.done > 0;
        return (
          <div key={s.key} className="pw-kaart-w">
            <button type="button" className={'pw-kaart' + (klaar ? ' af' : '')} onClick={() => openLijst(ctx, s, laad)}>
              <span className="pw-kaart-t"><ClipboardList size={14} /> {s.title}</span>
              <span className="pw-balk"><i style={{ width: `${pctVan(v)}%` }} /></span>
              <span className="hint" style={{ margin: 0 }}>{v.done}/{v.total} ingevuld{v.missing.length ? ` · nog: ${v.missing.slice(0, 2).join(', ')}${v.missing.length > 2 ? ` (+${v.missing.length - 2})` : ''}` : ''}</span>
            </button>
            <button type="button" className="pw-nvt" onClick={() => nvt(s)} title="Niet van toepassing bij deze klant: lijst weghalen"><X size={13} /></button>
          </div>);
      })}</div>
      {w.docs?.length > 0 && <div className="pw-docs"><FileText size={14} /> In IT Glue: {w.docs.map((d) => <Chip key={d} k="mu">{d}</Chip>)}</div>}
    </div>);
}

// Eén lijst invullen. Tabellen: regels toevoegen/verwijderen; plakken uit Excel vult meerdere cellen.
function LijstVenster({ set, ctx, close }) {
  const [a, setA] = useState(() => JSON.parse(JSON.stringify(set.answers || {})));
  const [bron, setBron] = useState({});
  const [zoekt, setZoekt] = useState(false);
  const zet = (k, v) => { setA((o) => ({ ...o, [k]: v })); setBron((b) => { const n = { ...b }; delete n[k]; return n; }); };
  const voorstel = async () => {   // v2.143: lege velden invullen met wat de app al weet (meting, Autotask, Datto RMM)
    setZoekt(true);
    try {
      const r = await api('pr.info.voorstel', { projectId: ctx.project.id, set: set.key, companyId: ctx.project.companyId, company: ctx.project.company }, { quiet: true });
      const n = Object.keys(r.values).length;
      setA((o) => ({ ...o, ...r.values }));
      setBron((b) => ({ ...b, ...r.sources }));
      toast(n ? `${n} veld(en) ingevuld als voorstel. Controleer ze voor je opslaat.` : 'De app weet nog niets wat hier past. Voer eerst een meting uit.', n ? 'g' : undefined);
    } catch (e) { toast(e.message, 'r'); } finally { setZoekt(false); }
  };
  const gewijzigd = () => Object.fromEntries(Object.entries(a).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify((set.answers || {})[k])));
  return (
    <>
      <h3><ClipboardList size={18} style={{ verticalAlign: -3 }} /> {set.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{set.intro} Verplichte velden hebben een *. Geen wachtwoorden invullen.</div>
      {ctx && <div className="pw-voorstel"><Wand2 size={15} /> <span>Lege velden invullen met wat de app al weet uit de meting, Autotask en Datto RMM.</span><Btn s disabled={zoekt} onClick={voorstel}>{zoekt ? 'Zoeken...' : 'Vul in wat de app al weet'}</Btn></div>}
      <div className="pw-velden">{set.fields.map((f) => (
        <div key={f.k} className={'pw-veld' + (f.t === 'tabel' || f.t === 'lang' ? ' breed' : '')}>
          <label className="f">{f.l}{f.req ? ' *' : ''}{set.who?.[f.k]?.[0] && <span className="hint" style={{ margin: '0 0 0 6px', fontWeight: 400 }}>{set.who[f.k][0]}, {set.who[f.k][1]}</span>}</label>
          {f.h && <div className="hint" style={{ margin: '0 0 4px' }}>{f.h}</div>}
          {bron[f.k] && <div className="pw-bron">Voorstel uit {bron[f.k]}</div>}
          <Veld f={f} v={a[f.k]} zet={(v) => zet(f.k, v)} />
        </div>))}</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close(gewijzigd())}>Opslaan</button></div>
    </>);
}

function Veld({ f, v, zet }) {
  if (f.t === 'lang') return <textarea rows={4} value={v || ''} onChange={(e) => zet(e.target.value)} style={{ width: '100%' }} />;
  if (f.t === 'datum') return <input type="date" value={v || ''} onChange={(e) => zet(e.target.value)} style={{ width: 170 }} />;
  if (f.t === 'keuze') return <select value={v || ''} onChange={(e) => zet(e.target.value)} style={{ width: 'auto', minWidth: 240 }}><option value="">Kies...</option>{(f.opts || []).map((o) => <option key={o} value={o}>{o}</option>)}</select>;
  if (f.t === 'jn') {
    const w = v || {};
    return (
      <div className="pw-jn">
        {JN.map(([k, l]) => <button key={k} type="button" className={'pw-jn-k ' + k + (w.s === k ? ' on' : '')} onClick={() => zet({ ...w, s: w.s === k ? '' : k })}>{l}</button>)}
        <input value={w.t || ''} onChange={(e) => zet({ ...w, t: e.target.value })} placeholder="Toelichting of waar het bewijs staat" />
      </div>);
  }
  if (f.t === 'tabel') return <Tabel cols={f.cols || []} rijen={Array.isArray(v) ? v : []} zet={zet} />;
  return <input value={v || ''} onChange={(e) => zet(e.target.value)} style={{ width: f.t === 'getal' ? 220 : '100%' }} inputMode={f.t === 'getal' ? 'numeric' : undefined} />;
}

function Tabel({ cols, rijen, zet }) {
  const lijst = rijen.length ? rijen : [{}];
  const cel = (i, c, val) => zet(lijst.map((r, j) => (j === i ? { ...r, [c]: val } : r)));
  const plak = (i, ci, e) => {   // plakken uit Excel: tabs = kolommen, regels = rijen
    const tekst = e.clipboardData.getData('text');
    if (!/[\t\n]/.test(tekst.trim())) return;
    e.preventDefault();
    const regels = tekst.replace(/\r/g, '').split('\n').filter((r) => r.trim());
    const nieuw = [...lijst];
    regels.forEach((r, ri) => {
      const rij = { ...(nieuw[i + ri] || {}) };
      r.split('\t').forEach((w, wi) => { if (cols[ci + wi]) rij[cols[ci + wi]] = w.trim(); });
      nieuw[i + ri] = rij;
    });
    zet(nieuw);
  };
  return (
    <div className="pw-tabel-wrap">
      <table className="pw-tabel">
        <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}<th /></tr></thead>
        <tbody>{lijst.map((r, i) => (
          <tr key={i}>{cols.map((c, ci) => <td key={c}><input value={r[c] || ''} onChange={(e) => cel(i, c, e.target.value)} onPaste={(e) => plak(i, ci, e)} /></td>)}
            <td><button type="button" className="linkknop" onClick={() => zet(lijst.filter((_, j) => j !== i))} title="Regel verwijderen"><Trash2 size={13} /></button></td></tr>))}</tbody>
      </table>
      <div className="btns" style={{ margin: '4px 0 0' }}><Btn s icon={Plus} onClick={() => zet([...lijst, {}])}>Regel</Btn><span className="hint" style={{ margin: 0 }}>Tip: plak een tabel uit Excel in een cel.</span></div>
    </div>);
}

// Blok in het taakvenster: afhandelen in de app
export function TaakWerkBlok({ project, tasks, t, onMin, d }) {
  const [w, laad] = useWerk(project, tasks);
  const [opties, laadOpties] = useKlantOpties(project);
  if (!w) return null;
  const x = w.tasks?.[String(t.id)];
  if (!x) return null;
  const ctx = { project, onMin, onBericht: d ? (st) => klantBericht(d, opties, st, laadOpties) : undefined, onInfo: async (taak) => { await openTaakInfo(project.id, taak); laad(); } };
  return (
    <div className="card pw-taakblok">
      <h3 style={{ margin: '0 0 6px' }}><ListPlus size={16} style={{ verticalAlign: -3 }} /> Afhandelen in de app</h3>
      <div className="hint" style={{ marginTop: 0 }}>Openen in de app maakt deze taak je actieve taak: wat je daar doet komt met tijd op deze taak{onMin ? '; dit venster wordt geminimaliseerd (onderin terug te vinden)' : ''}.</div>
      <TaakActies w={w} t={t} ctx={ctx} laad={laad} groot />
      {x.guessed && <Msg kind="info">Voorstel op basis van de titel van de taak.</Msg>}
    </div>);
}

export const Sluit = X;   // (gereserveerd)
