// Projecten: actieve projecten met voortgang; per project de fasen en taken. Taken oppakken, toewijzen, status wijzigen,
// tijd boeken (Autotask-tijdregel op de taak), taken toevoegen, notities en de projectstatus. Sneller dan door Autotask klikken.
import TemplateInhoud, { LEEG_PLAN, planLeeg } from './TemplateInhoud.jsx';
import { useEffect, useState } from 'react';
import { AlertTriangle, CalendarClock, Gauge, Mail, Archive, ArrowLeft, BriefcaseBusiness, CheckCircle2, Clock, ExternalLink, FolderPlus, Hand, LayoutTemplate, Layers, ListChecks, Plus, RefreshCw, Search, StickyNote, Trash2, UserCheck } from 'lucide-react';
import { act, api, lees } from './api.js';
import { Wanneer } from './TicketInvoer.jsx';
import { BuitenContract } from './Niveau.jsx';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox, Kies, MeerMenu, Vernieuw } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import { doorgeven } from './store.jsx';
import { ProjectDocumentatie } from './Documentatie.jsx';
import { TaakActies, useWerk, WerkPaneel } from './ProjectWerk.jsx';
import { ProjectKompas } from './ProjectKompas.jsx';
import { Communicatie, FaseBalk, klantBericht, openTaakInfo, STAND, taakStand, useKlantOpties, useVoortgang, Voortgang } from './ProjectKlant.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { ProjectProducten, TaakActiesKnop } from './ProjectActies.jsx';
import { AfnameKaart } from './Offertes.jsx';

const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '-');
const pct = (a, b) => (b ? Math.round((a * 100) / b) : 0);

export default function Projecten() {
  const [open, setOpen] = useState(() => { const z = doorgeven.project; delete doorgeven.project; return z || null; });
  const [tpl, setTpl] = useState(false);
  if (tpl && !open) return <Templates terug={() => setTpl(false)} onOpen={setOpen} />;
  return open ? <Project id={open} template={tpl} terug={() => setOpen(null)} /> : <Lijst onOpen={setOpen} onTemplates={() => setTpl(true)} />;
}

// Projecttemplates: de drie onboardingtemplates per pakket en eigen templates. Openen = fasen en taken aanpassen; gebruiken = project maken.
function Templates({ terug, onOpen }) {
  const [d, setD] = useState(null);
  const laad = () => api('pr.template.lijst', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, templates: [], standard: [] }));
  useEffect(() => { laad(); }, []);
  if (!d) return <div className="klanten breed"><Loading text="Templates ophalen uit Autotask..." /></div>;
  const std = (d.standard || []).map((s) => ({ ...s, t: d.templates.find((x) => x.name.trim().toLowerCase() === s.name.toLowerCase()) }));
  const eigen = d.templates.filter((x) => !std.some((s) => s.t === x));
  const ontbreekt = std.filter((s) => !s.t || s.t.std);
  const klaarzetten = async (keys) => {
    const r = await act('pr.template.standaard', keys ? { keys } : {}, { msg: 'Standaardtemplates aanmaken in Autotask (fasen en taken)...' });
    if (r) { toast(r.errors.length ? `${r.created} aangemaakt; niet alles gelukt: ${r.errors.join('; ')}` : `${r.created} standaardtemplate(s) staan klaar.`, r.errors.length ? 'e' : 'g'); laad(); }
  };
  const nieuw = async (van = '', naam = '') => {
    const r = await openModal((close) => <TemplateVenster templates={d.templates} van={van} naam={naam} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('pr.template.nieuw', r, { msg: 'Template aanmaken in Autotask...' });
    if (x) { toast(`Template ${r.name} aangemaakt met ${x.phases} fase(n) en ${x.tasks} taak/taken.`, 'g'); laad(); onOpen(x.id); }
  };
  const gebruik = async (t) => { const r = await nieuwProject(t.id); if (r) { terug(); onOpen(r); } };
  const weg = async (t) => { if (await afsluiten([t.id], 'inactive')) laad(); };
  const verwijzingen = async () => {
    const r = await act('pr.template.verwijzingen', {}, { msg: 'Templates in Autotask bijwerken...' });
    if (r) toast(r.errors.length ? `${r.updated} taak/taken bijgewerkt; niet gelukt: ${r.errors.join('; ')}` : r.updated ? `${r.updated} taak/taken hebben nu een verwijzing naar de app.` : 'Alle templatetaken hadden al een verwijzing.', r.errors.length ? 'e' : 'g');
  };
  return (
    <div className="klanten breed">
      <Btn s icon={ArrowLeft} onClick={terug}>Alle projecten</Btn>
      <div style={{ height: 10 }} />
      <Hero icon={LayoutTemplate} titel="Projecttemplates" sub="Vaste fasen en taken voor projecten, opgeslagen als templateproject in Autotask. Een project maken van een template kopieert alles met de juiste datums."
        acties={d.canEdit && <><Btn v="p" icon={Plus} onClick={() => nieuw()}>Nieuw template</Btn>
          {ontbreekt.length > 0 && <Btn icon={FolderPlus} onClick={() => klaarzetten()}>Standaardtemplates klaarzetten ({ontbreekt.length})</Btn>}
          <Btn icon={RefreshCw} onClick={verwijzingen} title="Elke onboardingtaak in de templates in Autotask de regel 'In de app: ...' geven (alleen aanvullen)">Verwijzingen naar de app bijwerken</Btn></>} />
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <Msg kind="info">Elke taak in de onboardingtemplates (Basis, Extra Veilig, Extra Veilig++) verwijst naar het onderdeel van de app waar je hem afhandelt, en bij elke taak van elk project kun je informatie vastleggen die altijd naar IT Glue gaat.</Msg>
      {[['inrichting', 'Inrichting', 'Met een knop naar de Standaardinrichting bij de klant, lijsten voor de keuzes en de test, en een rapport in klanttaal.'],
        ['compliance', 'Compliance (NIS2, NEN 7510)', 'Begeleide projecten: per taak een knop naar het onderdeel van de app, lijsten om informatie te verzamelen, een meting in Microsoft 365 als bewijs en complete documentatie in IT Glue.'],
        ['onboarding', 'Onboarding per pakket', '']].map(([g, kop, uitleg]) => <div key={g}>
      <h3 style={{ margin: '14px 0 0' }}>{kop}</h3>{uitleg && <div className="hint" style={{ margin: 0 }}>{uitleg}</div>}
      <div className="tp-raster">{std.filter((s) => (s.group || 'onboarding') === g).map((s) => (
        <div key={s.key} className="tp-kaart"><b>{s.name}</b>
          <div className="hint" style={{ margin: 0 }}>{s.about}</div>
          <div className="sdq-meta"><span>{s.phases} fasen</span><span>{s.tasks} taken</span><span>{nl(s.hours, 1)} uur</span>{s.t && !s.t.std ? <Chip k="g">in Autotask</Chip> : <Chip k="o">nog niet aangemaakt</Chip>}</div>
          <div className="btns">{s.t && !s.t.std ? <><Btn s onClick={() => gebruik(s.t)}>Project maken</Btn><Btn s onClick={() => onOpen(s.t.id)}>Openen en aanpassen</Btn></>
            : d.canEdit && <Btn s onClick={() => klaarzetten([s.key])}>Klaarzetten in Autotask</Btn>}</div>
        </div>))}</div></div>)}
      <h3 style={{ margin: 0 }}>Eigen templates ({eigen.length})</h3>
      <div className="tp-raster">{eigen.map((t) => (
        <div key={t.id} className="tp-kaart"><b>{t.name}</b><div className="hint" style={{ margin: 0 }}>{t.description}</div>
          <div className="btns"><Btn s onClick={() => gebruik(t)}>Project maken</Btn><Btn s onClick={() => onOpen(t.id)}>Openen en aanpassen</Btn>
            {d.canEdit && <Btn s onClick={() => nieuw(String(t.id), `${t.name} (kopie)`)}>Kopie</Btn>}{d.canEdit && <Btn s icon={Archive} onClick={() => weg(t)} title="Op inactief: verdwijnt uit de lijst">Weghalen</Btn>}</div>
        </div>))}
        {!eigen.length && <div className="hint">Nog geen eigen templates.{d.canEdit ? ' Maak er een met Nieuw template bovenin; daarna kun je er met één klik een project van maken.' : ''}</div>}</div>
    </div>);
}

function TemplateVenster({ templates, van: van0, naam: naam0, close }) {
  const [v, setV] = useState({ name: naam0, description: '', van: van0 });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <>
      <h3>Nieuw projecttemplate</h3>
      <label className="f">Naam</label><input autoFocus value={v.name} onChange={z('name')} style={{ width: '100%' }} placeholder="Bijv. Migratie Exchange naar Microsoft 365" />
      <label className="f">Beginnen met</label>
      <select value={v.van} onChange={z('van')} style={{ width: 'auto', minWidth: 320 }}><option value="">Leeg template (daarna zelf fasen en taken toevoegen)</option>
        {templates.map((t) => <option key={t.id} value={t.id}>Kopie van: {t.name}</option>)}</select>
      <label className="f">Omschrijving (optioneel)</label><textarea rows={3} value={v.description} onChange={z('description')} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={v.name.trim().length < 3} onClick={() => close({ ...v, name: v.name.trim() })}>Template aanmaken</button></div>
    </>);
}

function Lijst({ onOpen, onTemplates }) {
  const [d, setD] = useState(null);
  const [toon, setToon] = useState(() => { try { return localStorage.getItem('pr.toon') || 'mijn'; } catch { return 'mijn'; } });
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [klant, setKlant] = useState('');
  const [leider, setLeider] = useState('');
  const [sorteer, setSorteer] = useState(() => { try { return localStorage.getItem('pr.sorteer') || 'eind'; } catch { return 'eind'; } });
  const zetSorteer = (k) => { setSorteer(k); try { localStorage.setItem('pr.sorteer', k); } catch { /* geen opslag */ } };
  const laad = (fresh) => lees('pr.overzicht', { fresh: !!fresh }, (x) => setD(x)).catch((e) => setD({ error: e.message, projects: [], mine: [] }));
  useEffect(() => { laad(false); }, []);
  const kies = (k) => { setToon(k); try { localStorage.setItem('pr.toon', k); } catch { /* geen opslag */ } };
  if (!d) return <div className="klanten breed"><Loading text="Projecten ophalen uit Autotask..." /></div>;
  const nu = Date.now();
  const dagenTot = (p) => (p.end ? (new Date(String(p.end).slice(0, 10)).getTime() - nu) / 864e5 : Infinity);
  const SOORT = {
    mijn: (p) => d.mine.includes(p.id), alle: () => true, laat: (p) => p.late,
    geen: (p) => !p.leadId, binnenkort: (p) => !p.late && dagenTot(p) <= 14, bijna: (p) => p.tasks > 0 && pct(p.done, p.tasks) >= 80, start: (p) => !p.done,
  };
  const SORTEER = {
    eind: (a, b) => String(a.end || '9').localeCompare(String(b.end || '9')),
    voortgang: (a, b) => pct(a.done, a.tasks) - pct(b.done, b.tasks),
    voortgangHoog: (a, b) => pct(b.done, b.tasks) - pct(a.done, a.tasks),
    naam: (a, b) => a.name.localeCompare(b.name, 'nl'),
    klant: (a, b) => String(a.company || '').localeCompare(String(b.company || ''), 'nl') || a.name.localeCompare(b.name, 'nl'),
    uren: (a, b) => (b.estimated || 0) - (a.estimated || 0),
    nieuw: (a, b) => String(b.start || '').localeCompare(String(a.start || '')),
  };
  const klanten = [...new Set(d.projects.map((p) => p.company).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'nl'));
  const leiders = [...new Set(d.projects.map((p) => p.lead).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'nl'));
  const lijst = d.projects.filter(SOORT[toon] || SOORT.alle)
    .filter((p) => (!klant || p.company === klant) && (!leider || p.lead === leider))
    .filter((p) => !q || `${p.name} ${p.number} ${p.company} ${p.lead}`.toLowerCase().includes(q.toLowerCase()))
    .sort(SORTEER[sorteer] || SORTEER.eind);
  const tel = (k) => d.projects.filter(SOORT[k]).length;
  const filtersAan = (klant ? 1 : 0) + (leider ? 1 : 0) + (q ? 1 : 0);
  return (
    <div className="klanten breed">
      <Hero icon={BriefcaseBusiness} titel="Projecten" sub={`Actieve projecten en projecttaken: oppakken, toewijzen, status wijzigen en tijd boeken. Stand ${d.at}.`}
        acties={<><Btn v="p" icon={Plus} onClick={async () => { const r = await nieuwProject(); if (r) onOpen(r); }}>Nieuw project</Btn>
          <Btn icon={LayoutTemplate} onClick={onTemplates}>Templates</Btn>
          <Vernieuw onClick={() => laad(true)} /></>}>
        <Kpi icon={UserCheck} n={tel('mijn')} l="Mijn projecten" s="projectleider of taken op mij" k="c" on={toon === 'mijn'} onClick={() => kies('mijn')} />
        <Kpi icon={BriefcaseBusiness} n={d.projects.length} l="Alle actieve" s={`${klanten.length} klant(en)`} k="b" on={toon === 'alle'} onClick={() => kies('alle')} />
        {tel('geen') > 0 && <Kpi icon={AlertTriangle} n={tel('geen')} l="Zonder projectleider" s="niemand ziet dit als eigen project: wijs iemand toe" k="r" on={toon === 'geen'} onClick={() => kies(toon === 'geen' ? 'alle' : 'geen')} />}
        <Kpi icon={AlertTriangle} n={tel('laat')} l="Over de einddatum" s={tel('laat') ? 'bijsturen of einddatum aanpassen' : 'alles op schema'} k={tel('laat') ? 'r' : 'g'} on={toon === 'laat'} onClick={() => kies(toon === 'laat' ? 'alle' : 'laat')} />
        <Kpi icon={CalendarClock} n={tel('binnenkort')} l="Eindigt binnen 14 dagen" s="afronding plannen" k="o" on={toon === 'binnenkort'} onClick={() => kies(toon === 'binnenkort' ? 'alle' : 'binnenkort')} />
        <Kpi icon={Gauge} n={tel('bijna')} l="Bijna klaar" s="80% of meer van de taken af" k="g" on={toon === 'bijna'} onClick={() => kies(toon === 'bijna' ? 'alle' : 'bijna')} />
        <Kpi icon={Clock} n={tel('start')} l="Nog niet begonnen" s="nog geen taak afgerond" k="p" on={toon === 'start'} onClick={() => kies(toon === 'start' ? 'alle' : 'start')} />
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <div className="mt-balk" style={{ marginBottom: 10 }}>
        <div className="mt-balk-t"><b>{lijst.length}</b> project(en) in deze selectie</div>
        <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', maxWidth: 220 }}><option value="">Alle klanten</option>{klanten.map((k) => <option key={k}>{k}</option>)}</select>
        <select value={leider} onChange={(e) => setLeider(e.target.value)} style={{ width: 'auto', maxWidth: 200 }}><option value="">Alle projectleiders</option>{leiders.map((k) => <option key={k}>{k}</option>)}</select>
        <select value={sorteer} onChange={(e) => zetSorteer(e.target.value)} style={{ width: 'auto' }} aria-label="Sorteren">
          {[['eind', 'Einddatum (eerst)'], ['voortgang', 'Voortgang (laagste eerst)'], ['voortgangHoog', 'Voortgang (hoogste eerst)'], ['nieuw', 'Nieuwste start'], ['naam', 'Naam (A-Z)'], ['klant', 'Klant (A-Z)'], ['uren', 'Meeste uren gepland']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <div className="mt-zoek"><SearchBox value={q} onChange={setQ} placeholder="Zoek project, klant, projectleider..." /></div>
        {filtersAan > 0 && <button type="button" className="linkknop" onClick={() => { setKlant(''); setLeider(''); setQ(''); }}>Filters wissen ({filtersAan})</button>}
      </div>
      {lijst.length > 0 && <div className="bulkbalk" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 8 }}>
        <AllesVink ids={lijst.map((p) => p.id)} value={sel} onChange={setSel} />
        {sel.length > 0 && <><b>{sel.length} geselecteerd</b>
          <Btn s icon={CheckCircle2} onClick={async () => { if (await afsluiten(sel, 'complete')) { setSel([]); laad(true); } }}>Afronden</Btn>
          <Btn s icon={Archive} onClick={async () => { if (await afsluiten(sel, 'inactive')) { setSel([]); laad(true); } }}>Ten onrechte: weghalen</Btn></>}
      </div>}
      <div className="pr-raster">
        {lijst.map((p) => (
          <div key={p.id} className={'pr-kaart' + (p.late ? ' laat' : '')} onClick={() => onOpen(p.id)}>
            <div className="pr-kop"><input type="checkbox" checked={sel.includes(p.id)} onClick={(e) => e.stopPropagation()}
              onChange={() => setSel((x) => (x.includes(p.id) ? x.filter((i) => i !== p.id) : [...x, p.id]))} title="Selecteren" /><BriefcaseBusiness size={16} /><b>{p.name}</b></div>
            <div className="hint" style={{ margin: 0 }}>{p.number} · {p.company}{!p.leadId && <span style={{ marginLeft: 6 }}><Chip k="o">geen projectleider</Chip></span>}</div>
            <div className="pr-balk"><i style={{ width: `${pct(p.done, p.tasks)}%` }} /></div>
            <div className="sdq-meta">
              <span>{p.done}/{p.tasks} taken af ({pct(p.done, p.tasks)}%)</span>
              {p.estimated > 0 && <span><Clock size={12} /> {nl(p.estimated, 1)} uur gepland</span>}
              <span>tot {datum(p.end)}</span>
              {p.late && <Chip k="r">over de einddatum</Chip>}
            </div>
            <div className="sdq-meta">{p.status && <Chip>{p.status}</Chip>}{p.lead && <span><UserCheck size={12} /> {p.lead}</span>}</div>
          </div>))}
      </div>
      {!lijst.length && <div className="hint" style={{ padding: 10 }}>{toon === 'mijn' ? 'Je hebt geen open taken in actieve projecten. Kijk bij Alle actieve.' : 'Geen projecten in deze selectie.'}</div>}
    </div>);
}

function Project({ id, terug, template = false }) {
  const [d, setD] = useState(null);
  const [toon, setToon] = useState('open');
  const [me, setMe] = useState(null);
  const laad = () => lees('pr.project', { id }, (x) => setD(x)).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); api('pr.overzicht', {}, { quiet: true }).then((x) => setMe(x.me)).catch(() => {}); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [w, laadWerk] = useWerk(d && !d.error && !template ? d.project : null, d?.tasks);
  const [opties, laadOpties] = useKlantOpties(d && !d.error && !template ? d.project : null);
  const v = useVoortgang(d);
  if (!d) return <div className="klanten breed"><Loading text="Project ophalen..." /></div>;
  if (d.error) return <div className="klanten breed"><Btn s icon={ArrowLeft} onClick={terug}>Terug</Btn><Msg kind="warn">{d.error}</Msg></div>;
  const p = d.project;
  const klaar = d.tasks.filter((t) => t.done).length;
  const statusKlaar = (d.taskStatuses.find((s) => s.value === 5) || {}).value ?? 5;
  const bezig = (d.taskStatuses.find((s) => /in progress|bezig|in behandeling/i.test(s.label)) || {}).value;
  const wijzig = async (t, body, wat) => { if (await act('pr.taak', { projectId: p.id, id: t.id, ...body }, { msg: `${wat}...` })) { toast(`${wat}: ${t.title}`, 'g'); laad(); } else laad(); };
  const tijd = async (t) => { if (await boekTaakTijd(p.id, t, statusKlaar)) laad(); };
  const nieuweTaak = async (fase) => {
    const r = await openModal((close) => <TaakVenster fase={fase} fasen={d.phases} people={d.people} close={close} />, { wide: true });
    if (r && await act('pr.taak.nieuw', { projectId: p.id, ...r }, { msg: 'Taak toevoegen...' })) { toast('Taak toegevoegd.', 'g'); laad(); }
  };
  const notitie = async () => {
    const r = await openModal((close) => <NotitieVenster close={close} />);
    if (r && await act('pr.notitie', { projectId: p.id, ...r }, { msg: 'Notitie toevoegen...' })) { toast('Notitie toegevoegd.', 'g'); laad(); }
  };
  const nieuweFase = async () => {
    const r = await openModal((close) => <FaseVenster close={close} />);
    if (r && await act('pr.fase.nieuw', { projectId: p.id, ...r }, { msg: 'Fase toevoegen...' })) { toast(`Fase ${r.title} toegevoegd.`, 'g'); setToon('alle'); laad(); }
  };
  const taakWeg = async (t) => {
    if (!await ask(`Taak '${t.title}' verwijderen?\n\nIs er al tijd op geboekt, dan laat Autotask verwijderen niet toe: dan wordt de taak afgerond en verborgen.`, 'Verwijderen', true)) return;
    const x = await act('pr.taak.weg', { projectId: p.id, id: t.id }, { msg: 'Taak verwijderen...' });
    if (x) { toast(x.hidden ? 'Taak afgerond en verborgen (er stond tijd op).' : 'Taak verwijderd.', 'g'); laad(); }
  };
  const faseWeg = async (f) => {
    const n = d.tasks.filter((t) => t.phaseId === f.id).length;
    if (!await ask(`Fase '${f.title}' verwijderen${n ? ` met de ${n} taak/taken erin` : ''}?\n\nTaken met geboekte tijd worden afgerond en verborgen.`, 'Verwijderen', true)) return;
    const x = await act('pr.fase.weg', { projectId: p.id, id: f.id }, { msg: 'Fase verwijderen...' });
    if (x) { toast(`Fase verwijderd${x.tasks ? ` met ${x.tasks} taak/taken` : ''}.`, 'g'); laad(); }
  };
  const projectWijzig = async (body) => { if (await act('pr.status', { id: p.id, ...body }, { msg: 'Project bijwerken...' })) { toast('Project bijgewerkt.', 'g'); laad(); } };
  const groepen = [...d.phases.map((f) => [f, d.tasks.filter((t) => t.phaseId === f.id)]), [null, d.tasks.filter((t) => !t.phaseId || !d.phases.some((f) => f.id === t.phaseId))]]
    .map(([f, l]) => [f, l.filter((t) => (toon === 'open' ? !t.done : toon === 'mijn' ? t.assignedId === me && !t.done : true))]).filter(([f, l]) => l.length || (f && toon === 'alle'));
  const uren = d.tasks.reduce((s, t) => s + t.worked, 0), gepland = d.tasks.reduce((s, t) => s + t.estimated, 0);
  const laat = d.tasks.filter((t) => t.late && !t.done).length;
  const ctx = { project: { id: p.id, name: p.name, company: p.company, companyId: p.companyId },
    onBericht: (start) => klantBericht(d, opties, start, laadOpties), onInfo: async (t) => { await openTaakInfo(p.id, t); laadWerk(); } };
  const openTaak = (t) => window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: p.id, taskId: t.id, label: t.title } }));
  const pctFase = (f) => v?.phases.find((x) => x.id === (f ? f.id : null));

  return (
    <div className="klanten breed prd">
      <Btn s icon={ArrowLeft} onClick={terug}>{template ? 'Alle templates' : 'Alle projecten'}</Btn>
      {template && <Msg kind="info">Dit is een <b>template</b>: fasen en taken die je hier toevoegt of verwijdert, zitten in elk volgend project dat je van dit template maakt. Tijd boeken kan hier niet.</Msg>}
      <div className="mt-hero prd-hero">
        <div className="mt-hero-tekst prd-hero-tekst">
          <div className="prd-hero-label"><BriefcaseBusiness size={14} /> {template ? 'Template' : 'Project'} {p.number}</div>
          <h2>{p.name}</h2>
          <div className="mt-hero-sub"><b>{p.company}</b> · {datum(p.start)} t/m {datum(p.end)}</div>
          <div className="prd-voortgang"><div className="prd-balk"><i style={{ width: `${pct(klaar, d.tasks.length)}%` }} /></div><span>{pct(klaar, d.tasks.length)}% af</span></div>
        </div>
        <div className="mt-hero-acties prd-hero-acties">
          <select value={p.statusId ?? ''} onChange={(e) => projectWijzig({ status: +e.target.value })} title="Projectstatus" style={{ width: 'auto' }}>
            {d.projectStatuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <select value={p.leadId || ''} onChange={(e) => e.target.value && projectWijzig({ leadId: +e.target.value })} title="Projectleider" style={{ width: 'auto' }}>
            <option value="">Geen projectleider: kies wie het uitvoert...</option>{d.people.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          {!template && <Btn s icon={Mail} onClick={() => ctx.onBericht({ kind: 'voortgang' })} title="E-mail aan de klant vanuit je eigen mailbox, met het voortgangs- of faserapport als PDF">Klant informeren</Btn>}
          <Btn s icon={StickyNote} onClick={notitie}>Notitie</Btn>
          <Btn s icon={Plus} onClick={() => nieuweTaak(null)} title="Nieuwe taak in dit project">Taak toevoegen</Btn>
          <Btn s icon={CheckCircle2} onClick={async () => { if (await afsluiten([p.id], 'complete')) terug(); }} title="Project afronden">Afronden</Btn>
          {/* v2.158: zelden nodig, dus onder Meer (de kop past zo op een laptop op een regel) */}
          <MeerMenu items={[
            { icon: FolderPlus, label: 'Fase toevoegen', title: 'Nieuwe fase in dit project', onClick: nieuweFase },
            { icon: Archive, label: 'Ten onrechte (op inactief)', title: 'Staat er ten onrechte: op inactief, weg uit het overzicht', onClick: async () => { if (await afsluiten([p.id], 'inactive')) terug(); } },
            { icon: ExternalLink, label: 'Openen in Autotask', hidden: !p.url, onClick: () => act('open.url', { url: p.url }, { nobusy: true, quiet: true }) },
          ]} />
        </div>
      </div>
      <div className="qd-tegels mt-tegels prd-tegels">
        <div className="qd-tegel prd-tegel"><ListChecks size={18} /><span className="l">Taken af</span><span className="n">{klaar}/{d.tasks.length}</span><span className="s">{d.tasks.length - klaar} nog open</span></div>
        <div className="qd-tegel prd-tegel"><Clock size={18} /><span className="l">Uren geboekt</span><span className="n">{nl(uren, 1)}</span><span className="s">van {nl(gepland, 1)} uur gepland</span></div>
        <div className="qd-tegel prd-tegel"><Layers size={18} /><span className="l">Fasen</span><span className="n">{d.phases.length}</span><span className="s">eind {datum(p.end)}</span></div>
        <div className={'qd-tegel prd-tegel' + (laat ? ' rood' : '')}><AlertTriangle size={18} /><span className="l">Te laat</span><span className="n">{laat}</span><span className="s">{laat ? 'taken over de einddatum' : 'alles op schema'}</span></div>
      </div>
      {!template && <ProjectKompas ctx={ctx} d={d} w={w} opties={opties} laadOpties={laadOpties} laadWerk={laadWerk} laad={laad} />}
      {!template && v && v.total > 0 && <Voortgang d={d} v={v} opties={opties} onBericht={ctx.onBericht} onTaak={openTaak} />}
      {!template && <WerkPaneel w={w} ctx={ctx} laad={laadWerk} tasks={d.tasks} phases={d.phases} />}
      {!template && <ProjectDocumentatie projectId={p.id} />}
      {!template && <ProjectProducten project={ctx.project} taken={d.tasks} />}
      {!template && <AfnameKaart project={ctx.project} />}
      {p.description && <div className="pr-omschrijving prd-omschrijving">{p.description}</div>}
      <div className="btns prd-filter" style={{ margin: '10px 0' }}>
        {[['open', 'Open taken'], ['mijn', 'Mijn taken'], ['alle', 'Alle taken']].map(([k, l]) => <Kies key={k} on={toon === k} onClick={() => setToon(k)}>{l}</Kies>)}
      </div>
      {groepen.map(([f, l]) => (
        <div key={f ? f.id : 'los'} className="pr-fase prd-fase">
          <div className="pr-fase-kop prd-fase-kop"><span className="prd-fase-icoon"><Layers size={14} /></span><b>{f ? f.title : 'Zonder fase'}</b>{pctFase(f) && <span className="pk-kop-pct"><FaseBalk pct={pctFase(f).pct} af={pctFase(f).state === 'af'} /><b>{pctFase(f).pct}%</b><span className="hint" style={{ margin: 0 }}>{pctFase(f).done}/{pctFase(f).total} af</span></span>}{f && f.end && <span className="hint" style={{ margin: 0 }}>klaar op {datum(f.end)}</span>}
            <button type="button" className="linkknop" onClick={() => nieuweTaak(f)}><Plus size={13} /> taak toevoegen</button>
            {f && <button type="button" className="linkknop" style={{ color: 'var(--rd)' }} onClick={() => faseWeg(f)} title="Fase verwijderen (met haar taken)"><Trash2 size={13} /> fase verwijderen</button>}</div>
          {l.map((t) => (
            <div key={t.id} className={'sdq-rij pk-taak s-' + taakStand(t) + (t.late ? ' laat' : '') + (t.done ? ' grijs' : '')}>
              <input type="checkbox" checked={t.done} title={t.done ? 'Afgerond' : 'Afronden'} onChange={(e) => wijzig(t, { status: e.target.checked ? statusKlaar : (bezig || 1) }, e.target.checked ? 'Afgerond' : 'Heropend')} />
              <div className="sdq-hoofd">
                <div className="sdq-titel"><button type="button" className="tv-open" data-naast={`taak:${p.id}:${t.id}`} onClick={() => openTaak(t)} title="Klik = openen · middenklik of Ctrl+klik = in een nieuw venster">{t.title}</button></div>
                <div className="sdq-meta">
                  <Chip k={STAND[taakStand(t)][0]} title={t.status ? `Status in Autotask: ${t.status}` : undefined}>{STAND[taakStand(t)][1]}</Chip>{t.done && t.completed && <span>afgerond {datum(t.completed)}</span>}
                  {t.assigned ? <span><UserCheck size={12} /> {t.assigned}</span> : <Chip k="o">niemand</Chip>}
                  <span><Clock size={12} /> {nl(t.worked, 1)}{t.estimated ? ` / ${nl(t.estimated, 1)}` : ''} uur</span>
                  {t.end && <span>tot {datum(t.end)}</span>}{t.late && <Chip k="r">te laat</Chip>}
                </div>
                {t.description && <div className="sdq-tekst">{t.description.slice(0, 300)}</div>}
                {!template && <TaakActies w={w} t={t} ctx={ctx} laad={laadWerk} />}
              </div>
              <div className="btns sdq-acties">
                {me && t.assignedId !== me && !t.done && <Btn s icon={Hand} onClick={() => wijzig(t, { assignedId: me, status: bezig }, 'Opgepakt')}>Oppakken</Btn>}
                <select value={t.statusId ?? ''} onChange={(e) => wijzig(t, { status: +e.target.value }, 'Status gewijzigd')} style={{ width: 130 }} title="Status">
                  {d.taskStatuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                </select>
                <select value={t.assignedId || ''} onChange={(e) => wijzig(t, { assignedId: e.target.value ? +e.target.value : null }, 'Toegewezen')} style={{ width: 140 }} title="Toewijzen">
                  <option value="">Niemand</option>{d.people.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
                {!template && <Btn s icon={Clock} onClick={() => tijd(t)}>Tijd</Btn>}
                {!template && !t.done && <TaakActiesKnop project={ctx.project} t={t} taken={d.tasks} />}
                <Btn s icon={Trash2} onClick={() => taakWeg(t)} title="Taak verwijderen">Verwijderen</Btn>
              </div>
            </div>))}
        </div>))}
      {!template && <Communicatie opties={opties} onBericht={ctx.onBericht} />}
      {d.notes.length > 0 && (
        <div className="mg-kaart prd-notities" style={{ marginTop: 14 }}>
          <h3><span><StickyNote size={17} />Notities</span></h3>
          {d.notes.map((n) => <div key={n.id} style={{ borderTop: '1px solid var(--bd)', padding: '8px 0' }}><b>{n.title}</b> <span className="hint">{n.at}</span><div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{n.text}</div></div>)}
        </div>)}
    </div>);
}

// Tijd boeken op een projecttaak (Projecten en het taakvenster): tot nu, of op een andere datum/tijd
export async function boekTaakTijd(projectId, t, statusKlaar, minuten = null, vanTimer = false) {
  const r = await openModal((close) => <TijdTaak t={t} close={close} minuten={minuten} />);
  if (!r) return false;
  let start; let eind;
  if (r.begin) { start = new Date(r.begin); eind = new Date(start.getTime() + r.minutes * 60000); } else {
    eind = new Date();
    eind.setMinutes(Math.ceil(eind.getMinutes() / 15) * 15, 0, 0);
    start = new Date(eind.getTime() - r.minutes * 60000);
  }
  const timer = vanTimer || !r.begin;   // vanuit de timer altijd terugzetten, ook bij een andere datum (audit B4)
  if (!await act('ts.nieuw', { kind: 'taak', refId: t.id, start: start.toISOString(), end: eind.toISOString(), notes: r.text, klok: timer, outside: r.outside || false }, { msg: 'Tijd boeken...' })) return false;
  if (timer) { const { klokGeboekt } = await import('./Klok.jsx'); klokGeboekt('taak', t.id); }
  const af = r.klaar ? await act('pr.taak', { projectId, id: t.id, status: statusKlaar }, { nobusy: true }) : null;
  if (r.klaar && !af) {   // audit B8: niet 'afgerond' melden als afronden mislukte
    toast(`${r.minutes} min geboekt op ${t.title}. Afronden van de taak lukte niet; rond de taak opnieuw af.`, 'w');
    return true;
  }
  toast(`${r.minutes} min geboekt op ${t.title}${r.begin ? ` (${start.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })})` : ''}${r.klaar ? ' en afgerond' : ''}.`, 'g');
  return true;
}

export function TijdTaak({ t, close, minuten = null }) {
  const [min, setMin] = useState(minuten || 30);
  const [wanneer, setWanneer] = useState({});
  const [tekst, setTekst] = useState('');
  const [af, setAf] = useState(false);
  const [buiten, setBuiten] = useState(false);
  return (
    <>
      <h3>Tijd boeken · {t.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{minuten ? `Tijd uit de timer: ${minuten} min (afgerond op het kwartier). ` : ''}Standaard tot nu (afgerond op het kwartier); kies een andere datum en begintijd als je achteraf boekt.</div>
      <div className="btns" style={{ alignItems: 'center' }}>{[15, 30, 45, 60, 90, 120, 240].map((m) => <Kies key={m} on={min === m} onClick={() => setMin(m)}>{m < 60 ? `${m} min` : `${m / 60} uur`}</Kies>)}
        <input type="number" min={15} step={15} value={min} onChange={(e) => setMin(+e.target.value)} style={{ width: 90 }} /> min</div>
      <label className="f">Wanneer</label>
      <div className="btns" style={{ alignItems: 'center' }}><Wanneer x={{ ...wanneer, min }} zet={(k, v) => setWanneer((o) => ({ ...o, [k]: v }))} /></div>
      <label className="f">Wat heb je gedaan?</label>
      <textarea rows={4} autoFocus value={tekst} onChange={(e) => setTekst(e.target.value)} />
      <BuitenContract value={buiten} onChange={setBuiten} taak />
      <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={af} onChange={(e) => setAf(e.target.checked)} /><span>Taak daarna afronden</span></label>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={min < 1 || tekst.trim().length < 3} onClick={() => close({ minutes: min, text: tekst.trim(), klaar: af, outside: buiten, begin: wanneer.eerder && wanneer.begin ? wanneer.begin : null })}><CheckCircle2 size={15} /> Boeken</button></div>
    </>);
}

// Afronden of 'ten onrechte' (inactief: Autotask kan projecten niet verwijderen via de API)
async function afsluiten(ids, mode) {
  const n = ids.length;
  const tekst = mode === 'inactive'
    ? `${n} project(en) weghalen omdat ze er ten onrechte staan?\n\nAutotask kan projecten niet verwijderen; ze gaan op inactief en verdwijnen uit het overzicht.`
    : `${n} project(en) afronden?`;
  if (!await ask(tekst, mode === 'inactive' ? 'Weghalen' : 'Afronden', mode === 'inactive')) return false;
  const x = await act('pr.afsluiten', { ids, mode }, { msg: 'Projecten bijwerken...' });
  if (!x) return false;
  toast(`${x.ok} project(en) ${mode === 'inactive' ? 'weggehaald (inactief)' : 'afgerond'}.${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g');
  return x.ok > 0;
}

async function nieuwProject(templateId = '') {
  const r = await openModal((close) => <ProjectVenster close={close} templateId={templateId} />, { wide: true });
  if (!r) return null;
  const x = await act('pr.nieuw', r, { msg: 'Project aanmaken in Autotask...' });
  if (!x) return null;
  toast(`Project ${r.name} aangemaakt${x.tasks ? ` met ${x.phases} fase(n) en ${x.tasks} taak/taken` : ''}.${x.errors?.length ? ` Niet alles gekopieerd: ${x.errors.join('; ')}` : ''}`, 'g');
  return x.id;
}

function ProjectVenster({ close, templateId = '' }) {
  const vandaag = new Date().toISOString().slice(0, 10);
  const over = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
  const [v, setV] = useState({ name: '', kind: 'client', start: vandaag, end: over, leadId: '', description: '', templateId: templateId ? String(templateId) : '' });
  const [bedrijf, setBedrijf] = useState(null);
  const [q, setQ] = useState('');
  const [lijst, setLijst] = useState([]);
  const [opties, setOpties] = useState({ templates: [], people: [] });
  const [plan, setPlan] = useState(LEEG_PLAN);
  useEffect(() => { api('pr.templates', {}, { quiet: true }).then(setOpties).catch(() => {}); }, []);
  useEffect(() => {
    if (bedrijf || q.trim().length < 2) { setLijst([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [q, bedrijf]);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const intern = v.kind === 'internal';
  const klant = intern ? { id: 0, name: 'Justdata (intern)' } : bedrijf;
  return (
    <>
      <h3><BriefcaseBusiness size={18} style={{ verticalAlign: -3 }} /> Nieuw project</h3>
      <div className="btns" style={{ margin: 0 }}>
        <Kies on={!intern} onClick={() => setV({ ...v, kind: 'client' })}>Klantproject</Kies>
        <Kies on={intern} onClick={() => setV({ ...v, kind: 'internal' })}>Intern project</Kies></div>
      {!intern && <><label className="f">Klant</label>
        {bedrijf ? <div className="btns" style={{ margin: 0 }}><b>{bedrijf.name}</b><button className="linkknop" onClick={() => setBedrijf(null)}>andere klant</button></div> : <>
          <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek de klant in Autotask..." /></div>
          {lijst.length > 0 && <div className="list" style={{ maxHeight: 180, marginTop: 4 }}>{lijst.map((b) => <div key={b.id} className="li" onClick={() => { setBedrijf(b); setQ(''); }}><span className="m"><b>{b.name}</b></span></div>)}</div>}</>}</>}
      <label className="f">Naam van het project</label><input value={v.name} onChange={z('name')} style={{ width: '100%' }} placeholder="Bijv. Migratie fileserver naar SharePoint" />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Start</label><input type="date" value={v.start} onChange={z('start')} style={{ width: 160 }} /></div>
        <div><label className="f">Einde</label><input type="date" value={v.end} onChange={z('end')} style={{ width: 160 }} /></div>
        <div><label className="f">Projectleider</label><select value={v.leadId} onChange={z('leadId')} style={{ width: 180 }}>
          <option value="">Ik</option>{(opties.people || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
        {(opties.templates || []).length > 0 && <div style={{ flex: '1 1 260px', minWidth: 0 }}><label className="f">Fasen en taken uit template (optioneel)</label><select value={v.templateId} onChange={z('templateId')} style={{ width: '100%' }}>
          <option value="">Leeg project</option>{opties.templates.map((t) => <option key={t.id} value={t.id}>{t.name}{t.std ? ' (wordt aangemaakt)' : ''}</option>)}</select></div>}
      </div>
      <label className="f">Omschrijving (optioneel)</label><textarea rows={3} value={v.description} onChange={z('description')} />
      <TemplateInhoud templateId={v.templateId} plan={plan} onPlan={setPlan} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!klant || v.name.trim().length < 3 || !v.start}
          onClick={() => close({ ...v, name: v.name.trim(), companyId: klant.id, companyName: klant.name, leadId: v.leadId || null, templateId: v.templateId || null, plan: planLeeg(plan) ? null : plan })}>Project aanmaken</button></div>
    </>);
}

function FaseVenster({ close }) {
  const [v, setV] = useState({ title: '', start: '', end: '', description: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <>
      <h3>Nieuwe fase</h3>
      <label className="f">Naam</label><input autoFocus value={v.title} onChange={z('title')} style={{ width: '100%' }} placeholder="Bijv. Fase 1: Inventarisatie" />
      <div className="row" style={{ gap: 12 }}>
        <div><label className="f">Start (optioneel)</label><input type="date" value={v.start} onChange={z('start')} style={{ width: 160 }} /></div>
        <div><label className="f">Klaar op (optioneel)</label><input type="date" value={v.end} onChange={z('end')} style={{ width: 160 }} /></div></div>
      <label className="f">Omschrijving (optioneel)</label><textarea rows={2} value={v.description} onChange={z('description')} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={v.title.trim().length < 2} onClick={() => close({ ...v, title: v.title.trim() })}>Toevoegen</button></div>
    </>);
}

function TaakVenster({ fase, fasen, people, close }) {
  const [v, setV] = useState({ title: '', description: '', estimated: '', assignedId: '', end: '', phaseId: fase ? fase.id : '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <>
      <h3>Nieuwe projecttaak</h3>
      <label className="f">Titel</label><input autoFocus value={v.title} onChange={z('title')} style={{ width: '100%' }} />
      <label className="f">Omschrijving</label><textarea rows={3} value={v.description} onChange={z('description')} />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Fase</label><select value={v.phaseId} onChange={z('phaseId')} style={{ width: 'auto', minWidth: 180 }}><option value="">Geen fase</option>{fasen.map((f) => <option key={f.id} value={f.id}>{f.title}</option>)}</select></div>
        <div><label className="f">Toewijzen aan</label><select value={v.assignedId} onChange={z('assignedId')} style={{ width: 'auto', minWidth: 180 }}><option value="">Niemand</option>{people.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
        <div><label className="f">Geschatte uren</label><input type="number" min={0} step={0.25} value={v.estimated} onChange={z('estimated')} style={{ width: 110 }} /></div>
        <div><label className="f">Klaar op</label><input type="date" value={v.end} onChange={z('end')} style={{ width: 170 }} /></div>
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={v.title.trim().length < 3} onClick={() => close({ ...v, title: v.title.trim(), phaseId: v.phaseId || null, assignedId: v.assignedId || null, estimated: v.estimated || null, end: v.end || null })}>Toevoegen</button></div>
    </>);
}

function NotitieVenster({ close }) {
  const [t, setT] = useState('Notitie');
  const [x, setX] = useState('');
  return (
    <>
      <h3>Projectnotitie</h3>
      <label className="f">Titel</label><input value={t} onChange={(e) => setT(e.target.value)} />
      <label className="f">Notitie</label><textarea rows={6} autoFocus value={x} onChange={(e) => setX(e.target.value)} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!x.trim()} onClick={() => close({ title: t.trim() || 'Notitie', text: x.trim() })}>Toevoegen</button></div>
    </>);
}
