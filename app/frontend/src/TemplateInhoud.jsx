// v2.142.1: bij het kiezen van een projecttemplate meteen zien welke fasen en taken erin zitten en wat elke taak inhoudt
// (omschrijving, uren, wie, waar in de app). Fasen of taken die bij dit project niet aan de orde zijn vink je uit; eigen fasen
// en taken voeg je toe (ook zonder template). Uitkomst = `plan` voor pr.nieuw / pr.vankans:
// {skipPhases: [sleutel], skipTasks: [sleutel], addTasks: {fasesleutel: [{title, hours, description}]}, addPhases: [{title, tasks: [...]}]}
// Sleutels komen van de server (titel van fase en taak). CSS-voorvoegsel `ti-`.
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Clock, ExternalLink, FolderPlus, ListPlus, Plus, Trash2, User } from 'lucide-react';
import { api } from './api.js';
import { Btn, Chip, Loading } from './ui.jsx';

export const LEEG_PLAN = { skipPhases: [], skipTasks: [], addTasks: {}, addPhases: [] };
const uur = (h) => (h ? `${String(Math.round(h * 100) / 100).replace('.', ',')} uur` : '');

export function planLeeg(p) {
  return !p || (!p.skipPhases.length && !p.skipTasks.length && !p.addPhases.length && !Object.values(p.addTasks).some((l) => l.length));
}

function NieuweTaak({ onAdd, label = 'Taak toevoegen' }) {
  const [open, setOpen] = useState(false);
  const [v, setV] = useState({ title: '', hours: '', description: '' });
  if (!open) return <button type="button" className="ti-plus" onClick={() => setOpen(true)}><Plus size={14} />{label}</button>;
  const ok = v.title.trim().length >= 2;
  const voeg = () => { if (!ok) return; onAdd({ title: v.title.trim(), hours: v.hours === '' ? null : +String(v.hours).replace(',', '.'), description: v.description.trim() }); setV({ title: '', hours: '', description: '' }); setOpen(false); };
  return (
    <div className="ti-nieuw">
      <div className="ti-nieuw-rij">
        <input autoFocus value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder="Wat moet er gebeuren? Bijv. Printer installeren" onKeyDown={(e) => e.key === 'Enter' && voeg()} />
        <input value={v.hours} onChange={(e) => setV({ ...v, hours: e.target.value })} placeholder="uren" inputMode="decimal" style={{ width: 70 }} />
      </div>
      <textarea rows={2} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} placeholder="Wat houdt het in voor de medewerker? (optioneel)" />
      <div className="btns" style={{ margin: 0 }}><Btn s v="p" icon={Plus} disabled={!ok} onClick={voeg}>Toevoegen</Btn><button type="button" className="linkknop" onClick={() => setOpen(false)}>annuleren</button></div>
    </div>);
}

function Taak({ t, aan, onToggle, nieuw, onWeg }) {
  const [open, setOpen] = useState(false);
  const lang = (t.description || '').length > 140;
  return (
    <div className={`ti-taak${aan ? '' : ' uit'}`}>
      {nieuw ? <span className="ti-vink nieuw"><Plus size={13} /></span> : <input type="checkbox" checked={aan} onChange={onToggle} aria-label={`Taak ${t.title} toepassen`} />}
      <div className="ti-taak-in">
        <div className="ti-taak-kop">
          <b>{t.title}</b>
          {nieuw && <Chip k="b">nieuw</Chip>}
          {!aan && <Chip k="mu">niet bij dit project</Chip>}
          <span className="ti-meta">
            {t.hours ? <span title="Geschatte tijd"><Clock size={12} />{uur(t.hours)}</span> : null}
            {t.who ? <span title="Vaste uitvoerder in het template"><User size={12} />{t.who}</span> : null}
          </span>
          {nieuw && <button type="button" className="ti-weg" onClick={onWeg} title="Weghalen"><Trash2 size={13} /></button>}
        </div>
        {t.description ? <div className={`ti-oms${lang && !open ? ' kort' : ''}`}>{t.description}</div> : <div className="ti-oms leeg">Geen omschrijving in het template.</div>}
        {lang && <button type="button" className="linkknop ti-meer" onClick={() => setOpen(!open)}>{open ? 'minder' : 'hele omschrijving'}</button>}
        {(t.app || []).length > 0 && <div className="ti-app"><ExternalLink size={12} /> In de app: {t.app.join(', ')}</div>}
        {(t.collect || t.measure) && <div className="ti-app">{t.collect ? 'Met een lijst om gegevens te verzamelen' : ''}{t.collect && t.measure ? ' · ' : ''}{t.measure ? 'Met een meting' : ''}</div>}
      </div>
    </div>);
}

export default function TemplateInhoud({ templateId, plan, onPlan }) {
  const [d, setD] = useState(null);
  const [dicht, setDicht] = useState({});
  const [nieuweFase, setNieuweFase] = useState('');
  const p = plan || LEEG_PLAN;
  useEffect(() => {
    setD(null);
    onPlan({ ...LEEG_PLAN, addPhases: p.addPhases });   // eigen fasen blijven bij een ander template
    if (!templateId) { setD({ phases: [], tasks: 0, hours: 0, leeg: true }); return undefined; }
    let weg = false;
    api('pr.template.inhoud', { templateId }, { quiet: true }).then((r) => { if (!weg) { setD(r); setDicht(Object.fromEntries((r.phases || []).map((f, i) => [f.key, i > 0]))); } })
      .catch((e) => { if (!weg) setD({ error: e.message, phases: [] }); });
    return () => { weg = true; };
  }, [templateId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="ti"><Loading text="Fasen en taken van het template ophalen..." /></div>;
  if (d.error) return <div className="ti"><div className="hint">De inhoud van het template kon niet worden opgehaald: {d.error}. Het project krijgt wel alle fasen en taken.</div></div>;

  const zet = (k, w) => onPlan({ ...p, [k]: w });
  const wissel = (k, lijst, sleutel) => zet(k, lijst.includes(sleutel) ? lijst.filter((x) => x !== sleutel) : [...lijst, sleutel]);
  const faseUit = (f) => p.skipPhases.includes(f.key) || (f.parentKey && p.skipPhases.includes(f.parentKey));
  const telAan = (f) => (faseUit(f) ? 0 : f.tasks.filter((t) => !p.skipTasks.includes(t.key)).length) + (p.addTasks[f.key] || []).length;
  const fasen = d.phases || [];
  const aanTaken = fasen.reduce((n, f) => n + telAan(f), 0) + p.addPhases.reduce((n, f) => n + f.tasks.length, 0);
  const aanUren = fasen.reduce((n, f) => n + (faseUit(f) ? 0 : f.tasks.filter((t) => !p.skipTasks.includes(t.key)).reduce((m, t) => m + (t.hours || 0), 0))
    + (p.addTasks[f.key] || []).reduce((m, t) => m + (t.hours || 0), 0), 0) + p.addPhases.reduce((n, f) => n + f.tasks.reduce((m, t) => m + (t.hours || 0), 0), 0);
  const uitgezet = p.skipPhases.length + p.skipTasks.length;

  return (
    <div className="ti">
      {!d.leeg && <div className="ti-kop">
        <div><b>Wat zit er in dit template?</b><small>Lees per taak wat het inhoudt. Is een fase of taak bij dit project niet aan de orde, vink hem dan uit. Mist er iets, voeg het toe.</small></div>
        <span className="ti-som">{aanTaken} taken · {fasen.filter((f) => !faseUit(f) && !f.loose).length + p.addPhases.length} fasen{aanUren ? ` · ${uur(aanUren)}` : ''}</span>
      </div>}
      {d.leeg && <div className="ti-kop"><div><b>Fasen en taken</b><small>Zonder template begint het project leeg. Voeg hier alvast fasen en taken toe; later kan dat ook altijd in het project.</small></div></div>}
      {uitgezet > 0 && <div className="ti-uitgezet">{uitgezet} onderdeel/onderdelen uitgevinkt: die komen niet in dit project. <button type="button" className="linkknop" onClick={() => onPlan({ ...p, skipPhases: [], skipTasks: [] })}>alles weer aan</button></div>}
      {fasen.map((f) => {
        const uit = faseUit(f);
        const isDicht = dicht[f.key];
        const extra = p.addTasks[f.key] || [];
        return (
          <section key={f.key || 'los'} className={`ti-fase${uit ? ' uit' : ''}`}>
            <div className="ti-fase-kop">
              {!f.loose && <input type="checkbox" checked={!uit} disabled={!!(f.parentKey && p.skipPhases.includes(f.parentKey))} onChange={() => wissel('skipPhases', p.skipPhases, f.key)} aria-label={`Fase ${f.title} toepassen`} />}
              <button type="button" className="ti-fase-titel" onClick={() => setDicht({ ...dicht, [f.key]: !isDicht })}>
                {isDicht ? <ChevronRight size={16} /> : <ChevronDown size={16} />}<b>{f.loose ? 'Taken zonder fase' : f.title}</b>
                <small>{telAan(f)} van {f.tasks.length + extra.length} taken{f.days ? ` · ${f.days}` : ''}</small>
              </button>
              {uit && <Chip k="mu">niet bij dit project</Chip>}
            </div>
            {!isDicht && <div className="ti-fase-in">
              {f.description && <div className="ti-oms">{f.description}</div>}
              {f.tasks.map((t) => <Taak key={t.key} t={t} aan={!uit && !p.skipTasks.includes(t.key)} onToggle={() => !uit && wissel('skipTasks', p.skipTasks, t.key)} />)}
              {extra.map((t, i) => <Taak key={`n${i}`} t={t} aan nieuw onWeg={() => zet('addTasks', { ...p.addTasks, [f.key]: extra.filter((_, j) => j !== i) })} />)}
              {!uit && <NieuweTaak onAdd={(t) => zet('addTasks', { ...p.addTasks, [f.key]: [...extra, t] })} label={`Taak toevoegen aan ${f.loose ? 'het project' : 'deze fase'}`} />}
            </div>}
          </section>);
      })}
      {p.addPhases.map((f, i) => (
        <section key={`nf${i}`} className="ti-fase nieuw">
          <div className="ti-fase-kop"><span className="ti-vink nieuw"><FolderPlus size={13} /></span><span className="ti-fase-titel"><b>{f.title}</b><small>{f.tasks.length} taken</small></span><Chip k="b">nieuwe fase</Chip>
            <button type="button" className="ti-weg" onClick={() => zet('addPhases', p.addPhases.filter((_, j) => j !== i))} title="Fase weghalen"><Trash2 size={13} /></button></div>
          <div className="ti-fase-in">
            {f.tasks.map((t, j) => <Taak key={j} t={t} aan nieuw onWeg={() => zet('addPhases', p.addPhases.map((x, k) => (k === i ? { ...x, tasks: x.tasks.filter((_, m) => m !== j) } : x)))} />)}
            <NieuweTaak onAdd={(t) => zet('addPhases', p.addPhases.map((x, k) => (k === i ? { ...x, tasks: [...x.tasks, t] } : x)))} label="Taak toevoegen aan deze fase" />
          </div>
        </section>))}
      <div className="ti-nieuwefase">
        <ListPlus size={15} />
        <input value={nieuweFase} onChange={(e) => setNieuweFase(e.target.value)} placeholder="Nieuwe fase, bijv. Nazorg"
          onKeyDown={(e) => { if (e.key === 'Enter' && nieuweFase.trim().length >= 2) { zet('addPhases', [...p.addPhases, { title: nieuweFase.trim(), tasks: [] }]); setNieuweFase(''); } }} />
        <Btn s icon={FolderPlus} disabled={nieuweFase.trim().length < 2} onClick={() => { zet('addPhases', [...p.addPhases, { title: nieuweFase.trim(), tasks: [] }]); setNieuweFase(''); }}>Fase toevoegen</Btn>
      </div>
    </div>);
}
