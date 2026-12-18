// Projectkompas (v2.143): per project wat compleet is en wat de volgende stap is, planning met akkoordknop, auditdossier per onderdeel en labelplan.
import { Suspense, lazy, useEffect, useState } from 'react';
import { CalendarCheck, CalendarClock, CheckCircle2, Network, ChevronDown, ChevronRight, CircleDashed, ClipboardCheck, Compass, FileText, Gauge, Megaphone, Plus, Send, ShieldCheck, Tag, Trash2, Wand2 } from 'lucide-react';
import { doorgeven } from './store.jsx';
import { naarM365 } from './koppelingen.js';
import { adressen, beginOntvangers, Ontvangers } from './Ontvangers.jsx';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { meten, openLijst } from './ProjectWerk.jsx';
import { openTaakInfo } from './ProjectKlant.jsx';

const STAAT = { ok: ['g', 'In orde', CheckCircle2], bezig: ['b', 'Bezig', CircleDashed], open: ['o', 'Te doen', CircleDashed], later: ['mu', 'Later', CircleDashed], nvt: ['mu', 'N.v.t.', CircleDashed] };
const VST = { verstuurd: ['b', 'wacht op akkoord'], akkoord: ['g', 'akkoord'], wijziging: ['o', 'wijziging gevraagd'], vervangen: ['mu', 'vervangen'] };
const AST = { compleet: ['g', 'Compleet'], deels: ['b', 'Bezig'], leeg: ['mu', 'Nog te doen'] };
const CST = { ok: ['g', 'in orde'], warn: ['o', 'aandacht'], err: ['r', 'actie nodig'], unknown: ['mu', 'onbekend'] };

// ---------------------------------------------------------------- planning: planbord (v2.154), daarna voorleggen aan de klant
const PlanningBord = lazy(() => import('./PlanningBord.jsx'));
function PlanningHost({ project, opties, close }) {
  const [klant, setKlant] = useState(null);
  if (klant) return <PlanningVenster project={project} opties={opties} close={close} voorstel={klant} terug={() => setKlant(null)} />;
  return <Suspense fallback={<Loading />}><PlanningBord project={project} close={close} voorleggen={setKlant} /></Suspense>;
}

// ---------------------------------------------------------------- planning voorleggen
function PlanningVenster({ project, opties, close, voorstel, terug }) {
  const [d, setD] = useState(null);
  const [fasen, setFasen] = useState([]);
  const [ont, setOnt] = useState(() => beginOntvangers(opties?.contacts));
  const [bericht, setBericht] = useState('');
  const [bezig, setBezig] = useState(false);
  useEffect(() => {
    api('pr.planning', { projectId: project.id }, { quiet: true }).then((x) => {
      setD(x);
      const v = x.versions.find((y) => y.status !== 'vervangen');
      setFasen(x.phases.map((f) => { const n = (voorstel || []).find((y) => y.id === f.id); return { ...f, ...(n ? { start: n.start, end: n.end } : {}), note: (v?.phases || []).find((y) => y.id === f.id)?.note || '' }; }));
      setBericht(`Beste klant,\n\nHierbij de planning van het project ${x.project.name}. Per fase ziet u wanneer we eraan werken. Klopt dit voor u? Met de knop in deze e-mail geeft u in één keer akkoord, of laat u weten wat er anders moet.`);
    }).catch((e) => setD({ error: e.message }));
  }, [project.id]);
  const { to: ontvangers, cc: ccLijst, fout } = adressen(ont);
  const datumFout = fasen.find((f) => !f.start || !f.end || f.end < f.start);
  const zet = (i, k, w) => setFasen(fasen.map((f, j) => (j === i ? { ...f, [k]: w } : f)));
  const stuur = async () => {
    setBezig(true);
    const x = await act('pr.planning.versturen', { projectId: project.id, phases: fasen, to: ontvangers, cc: ccLijst, message: bericht.trim() }, { msg: 'Planning klaarzetten en e-mail versturen...' });
    setBezig(false);
    if (x) { toast(`Planning versie ${x.version.nr} verstuurd. Je ziet hier en in je mail zodra de klant reageert.`, 'g'); close(true); }
  };
  if (!d) return <Loading text="Planning ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CalendarCheck size={18} />Planning voorleggen aan de klant</h3>
    <div className="hint" style={{ marginTop: 0 }}>De klant krijgt de planning als tijdlijn (een gekleurde balk per fase over de weken) in de e-mail, met de knop <b>Planning bekijken en akkoord geven</b>. Akkoord of een gevraagde wijziging komt vanzelf terug in dit project, in Autotask en in je mail. Bij akkoord worden de fasedata in Autotask gezet zoals hier voorgelegd.</div>
    {d.versions.length > 0 && <div className="kp-versies">{d.versions.map((v) => (
      <div key={v.nr}><b>Versie {v.nr}</b><Chip k={VST[v.status]?.[0]}>{VST[v.status]?.[1] || v.status}</Chip><span>{v.at} · {v.by} · aan {(v.to || []).join(', ')}</span>
        {v.answeredAt && <span>{v.name} op {v.answeredAt}{v.reply ? `: "${v.reply}"` : ''}</span>}</div>))}</div>}
    <div className="kp-fasen">
      <div className="kp-fase kop"><span>Fase</span><span>Begin</span><span>Eind</span><span>Toelichting voor de klant (optioneel)</span></div>
      {fasen.map((f, i) => (
        <div key={f.id ?? i} className={'kp-fase' + (f.start && f.end && f.end < f.start ? ' fout' : '')}>
          <b>{f.title}</b>
          <input type="date" aria-label={`Begin ${f.title}`} value={f.start || ''} onChange={(e) => zet(i, 'start', e.target.value)} />
          <input type="date" aria-label={`Eind ${f.title}`} value={f.end || ''} onChange={(e) => zet(i, 'end', e.target.value)} />
          <input value={f.note} maxLength={300} onChange={(e) => zet(i, 'note', e.target.value)} placeholder="Bijv. op locatie, 's avonds, downtime 1 uur" />
        </div>))}
    </div>
    {datumFout && <Msg kind="warn">Vul bij '{datumFout.title}' een begin- en einddatum in (eind niet voor begin).</Msg>}
    <div className="pk-2">
      <div>
        <Ontvangers value={ont} onChange={setOnt} contacts={opties?.contacts} bedrijf={{ id: project.companyId, name: project.company }} />
      </div>
      <div>
        <label className="f">Bericht</label>
        <textarea rows={9} value={bericht} onChange={(e) => setBericht(e.target.value)} />
        <div className="hint" style={{ margin: '2px 0 0' }}>De planning en de knop komen er automatisch onder, met je naam en de gegevens van Justdata.</div>
      </div>
    </div>
    <div className="foot">{terug ? <Btn onClick={terug}>Terug naar het planbord</Btn> : <Btn onClick={() => close()}>Annuleren</Btn>}
      <Btn v="p" icon={Send} disabled={bezig || !fasen.length || !!datumFout || !ontvangers.length || fout.length > 0} onClick={stuur}>{d.versions.length ? `Versie ${d.versions.length + 1} versturen` : 'Versturen voor akkoord'}</Btn></div>
  </>);
}

// ---------------------------------------------------------------- auditdossier
function AuditVenster({ ctx, doe, close }) {
  const [a, setA] = useState(null);
  const [open, setOpen] = useState(null);
  const laad = () => api('pr.audit', { projectId: ctx.project.id }, { quiet: true }).then((x) => { setA(x); setOpen((o) => o ?? x.parts.find((p) => p.state !== 'compleet')?.key); }).catch((e) => setA({ error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!a) return <Loading text="Dossier opbouwen..." />;
  if (a.error) return <><Msg kind="warn">{a.error}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  const pdf = async () => { const x = await act('pr.audit.pdf', { projectId: ctx.project.id }, { msg: 'Dossier als PDF opbouwen...' }); if (x) toast(`Geopend: ${x.name} (ook in Downloads).`, 'g'); };
  const actie = async (m) => { close(); await doe(m.action); };
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ShieldCheck size={18} />{a.name}: {a.project.name}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Per onderdeel van de norm: wat de klant heeft geantwoord, wat er technisch gemeten is, welke taken het regelen en welk bewijs er is vastgelegd. Alles gaat mee naar IT Glue (projectdocumentatie) en is als PDF te delen met de klant of een auditor.</div>
    <div className="kp-audit-kop"><span className="kp-balk"><i style={{ width: `${a.pct}%` }} /></span><b>{a.complete} van {a.total} onderdelen compleet</b>
      {a.measurement ? <span className="hint" style={{ margin: 0 }}>Meting {a.measurement.at.slice(0, 10)}: {a.measurement.score}%</span> : <span className="hint" style={{ margin: 0 }}>Nog geen meting</span>}</div>
    <div className="kp-audit">{a.parts.map((p) => (
      <div key={p.key} className={`kp-deel ${p.state}`}>
        <button type="button" className="kp-deel-kop" onClick={() => setOpen(open === p.key ? null : p.key)}>
          {open === p.key ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<b>{p.title}</b><small>{p.norm}</small>
          <span className="kp-balk klein"><i style={{ width: `${p.pct}%` }} /></span><Chip k={AST[p.state][0]}>{AST[p.state][1]}</Chip></button>
        {open === p.key && <div className="kp-deel-in">
          {p.missing.length > 0 && <div className="kp-mist"><b>Nog aan te vullen</b>{p.missing.map((m, i) => (
            <div key={i}><span>{m.text}</span>{m.action && <Btn s onClick={() => actie(m)}>{{ set: 'Invullen', meting: 'Meten', taak: 'Taak openen', taakinfo: 'Bewijs vastleggen' }[m.action.kind] || 'Openen'}</Btn>}</div>))}</div>}
          {p.questions.length > 0 && <div className="kp-blok"><b>Antwoorden</b>{p.questions.map((q, i) => <div key={i}><Chip k={CST[q.status]?.[0]}>{CST[q.status]?.[1]}</Chip> {q.title}{q.text && <small> {q.text}</small>}</div>)}</div>}
          {p.checks.length > 0 && <div className="kp-blok"><b>Gemeten in Microsoft 365</b>{p.checks.map((q, i) => <div key={i}><Chip k={CST[q.status]?.[0]}>{CST[q.status]?.[1]}</Chip> {q.title}{q.text && <small> {q.text}</small>}</div>)}</div>}
          {p.tasks.length > 0 && <div className="kp-blok"><b>Taken</b>{p.tasks.map((t) => <div key={t.id}><Chip k={t.done ? 'g' : 'mu'}>{t.done ? 'af' : 'open'}</Chip> {t.title}</div>)}</div>}
          {p.evidence.length > 0 && <div className="kp-blok"><b>Vastgelegd bewijs</b>{p.evidence.map((e, i) => <div key={i}><small>{e.task} · {e.by} · {e.at}</small><div style={{ whiteSpace: 'pre-wrap' }}>{e.text}</div></div>)}</div>}
        </div>}
      </div>))}</div>
    <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn><Btn icon={FileText} onClick={pdf}>PDF bekijken</Btn>
      <Btn v="p" icon={Send} onClick={() => { close(); doe({ kind: 'bericht', start: { kind: 'audit', phaseId: 'audit', bijlagen: ['audit'] } }); }}>Naar de klant sturen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- labelplan
function LabelVenster({ ctx, doe, close }) {
  const [d, setD] = useState(null);
  const [pl, setPl] = useState(null);
  const [bezig, setBezig] = useState(false);
  useEffect(() => { api('pr.labels', { projectId: ctx.project.id, name: ctx.project.name }, { quiet: true }).then((x) => { setD(x); setPl(x.plan || x.proposal); }).catch((e) => setD({ error: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Labelplan ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  const zetL = (i, k, w) => setPl({ ...pl, labels: pl.labels.map((x, j) => (j === i ? { ...x, [k]: w } : x)) });
  const zetS = (k, w) => setPl({ ...pl, settings: { ...pl.settings, [k]: w } });
  const zetI = (k, w) => setPl({ ...pl, impact: { ...pl.impact, [k]: w } });
  const zetR = (k, w) => setPl({ ...pl, rollout: { ...pl.rollout, [k]: w } });
  const namen = pl.labels.map((x) => x.name).filter(Boolean);
  const bewaar = async (status, na) => {
    setBezig(true);
    const x = await act('pr.labels.zet', { projectId: ctx.project.id, plan: { ...pl, status: status || pl.status } }, { msg: 'Labelplan opslaan...' });
    setBezig(false);
    if (!x) return;
    setPl(x.plan); setD({ ...d, plan: x.plan });
    toast('Labelplan opgeslagen. Gaat mee naar IT Glue (projectdocumentatie).', 'g');
    if (na) { close(true); doe(na); }
  };
  const pdf = async (kind) => { const x = await act('pr.labels.pdf', { projectId: ctx.project.id, kind }, { msg: 'PDF opbouwen...' }); if (x) toast(`Geopend: ${x.name}`, 'g'); };
  const open = d.impact.filter((q) => !(pl.impact || {})[q.key]).length;
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Tag size={18} />Gevoeligheidslabels: {ctx.project.company}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Labels hebben impact op het werk van iedereen. Leg vooraf vast welke labels er komen en wat ze doen, beantwoord de impactvragen, laat de klant akkoord geven en stuur de medewerkers daarna een duidelijke instructie. {!d.plan && <b>Dit is een voorstel; pas het aan en sla het op.</b>}</div>
    <div className="kp-stappen">{[['concept', '1. Voorstel'], ['akkoord', '2. Akkoord klant'], ['geinstrueerd', '3. Medewerkers geïnstrueerd']].map(([k, l]) => <span key={k} className={pl.status === k ? 'aan' : ''}>{l}</span>)}</div>
    <label className="f">Labels ({pl.labels.length}; Microsoft raadt er hooguit 5 aan)</label>
    <div className="kp-labels">{pl.labels.map((x, i) => (
      <div key={i} className="kp-label" style={{ borderLeftColor: x.color }}>
        <div className="kp-label-kop"><input type="color" aria-label="Kleur" value={x.color} onChange={(e) => zetL(i, 'color', e.target.value)} /><input value={x.name} maxLength={60} onChange={(e) => zetL(i, 'name', e.target.value)} placeholder="Naam" />
          <button type="button" className="linkknop" style={{ color: 'var(--rd)' }} onClick={() => setPl({ ...pl, labels: pl.labels.filter((_, j) => j !== i) })} title="Label weghalen"><Trash2 size={14} /></button></div>
        <label className="f">Wanneer gebruiken</label><textarea rows={2} value={x.when} onChange={(e) => zetL(i, 'when', e.target.value)} />
        <label className="f">Voorbeelden</label><input value={x.examples} onChange={(e) => zetL(i, 'examples', e.target.value)} />
        <div className="kp-label-2">
          <div><label className="f">Markering op document/mail</label><input value={x.marking} onChange={(e) => zetL(i, 'marking', e.target.value)} placeholder="Bijv. voettekst Vertrouwelijk" /></div>
          <div><label className="f">Delen met externen</label><input value={x.external} onChange={(e) => zetL(i, 'external', e.target.value)} placeholder="toegestaan / alleen lezen na aanmelden / niet" title="'alleen lezen na aanmelden' = versleuteld: collega's bewerken, externen alleen lezen na aanmelden; 'niet' = alleen de eigen organisatie" /></div>
        </div>
        <label className="check"><input type="checkbox" checked={x.encrypt} onChange={(e) => zetL(i, 'encrypt', e.target.checked)} /> Versleutelen (alleen bevoegden kunnen openen)</label>
        <label className="check"><input type="checkbox" checked={x.internalOnly} onChange={(e) => zetL(i, 'internalOnly', e.target.checked)} /> Alleen binnen de organisatie</label>
        <label className="check"><input type="checkbox" checked={x.internalOnly || x.guests === false || (x.guests == null && /^intern$/i.test((x.name || '').trim()))} disabled={x.internalOnly} onChange={(e) => zetL(i, 'guests', !e.target.checked)} /> Teams en SharePoint-sites met dit label: geen gasten</label>
      </div>))}
      {pl.labels.length < 8 && <button type="button" className="kp-label nieuw" onClick={() => setPl({ ...pl, labels: [...pl.labels, { name: '', color: '#00aeef', when: '', examples: '', marking: '', encrypt: false, internalOnly: false, external: '' }] })}><Plus size={16} /> Label toevoegen</button>}
    </div>
    <label className="f">Instellingen</label>
    <div className="kp-inst">
      <label>Standaardlabel documenten<select value={pl.settings.defaultDoc} onChange={(e) => zetS('defaultDoc', e.target.value)}><option value="">geen</option>{namen.map((n) => <option key={n}>{n}</option>)}</select></label>
      <label>Standaardlabel e-mail<select value={pl.settings.defaultMail} onChange={(e) => zetS('defaultMail', e.target.value)}><option value="">geen</option>{namen.map((n) => <option key={n}>{n}</option>)}</select></label>
      <label className="check"><input type="checkbox" checked={pl.settings.mandatory} onChange={(e) => zetS('mandatory', e.target.checked)} /> Labelen verplicht</label>
      <label className="check"><input type="checkbox" checked={pl.settings.justify} onChange={(e) => zetS('justify', e.target.checked)} /> Reden vragen bij een lager label</label>
      <label className="check"><input type="checkbox" checked={pl.settings.containers} onChange={(e) => zetS('containers', e.target.checked)} /> Labels ook voor Teams en sites</label>
      <label className="check"><input type="checkbox" checked={pl.settings.auto} onChange={(e) => zetS('auto', e.target.checked)} /> Automatisch labelen (vraagt E5 of Purview-licentie)</label>
    </div>
    <label className="f">Impact vooraf {open ? <Chip k="o">{open} open</Chip> : <Chip k="g">beantwoord</Chip>}</label>
    <div className="kp-impact">{d.impact.map((q) => (
      <div key={q.key}><b>{q.q}</b><small>{q.tip}</small><input value={(pl.impact || {})[q.key] || ''} onChange={(e) => zetI(q.key, e.target.value)} placeholder="Antwoord van de klant, bijv. ja: huisarts en lab via Zorgmail" /></div>))}</div>
    <label className="f">Uitrol</label>
    <div className="kp-inst">
      <label>Proefgroep<input value={(pl.rollout || {}).pilot || ''} onChange={(e) => zetR('pilot', e.target.value)} placeholder="Bijv. directie en 2 medewerkers" /></label>
      <label>Datum voor iedereen<input type="date" value={(pl.rollout || {}).date || ''} onChange={(e) => zetR('date', e.target.value)} /></label>
      <label>Training<input value={(pl.rollout || {}).training || ''} onChange={(e) => zetR('training', e.target.value)} placeholder="Bijv. 15 minuten in het teamoverleg" /></label>
      <label>Communicatie<input value={(pl.rollout || {}).communicatie || ''} onChange={(e) => zetR('communicatie', e.target.value)} placeholder="Bijv. mail van de directie een week vooraf" /></label>
    </div>
    <div className="foot kp-foot">
      <Btn onClick={() => close()}>Sluiten</Btn>
      <Btn icon={FileText} onClick={() => pdf('klant')} disabled={!d.plan}>Labelplan (PDF)</Btn>
      <Btn icon={FileText} onClick={() => pdf('medewerkers')} disabled={!d.plan}>Instructie medewerkers (PDF)</Btn>
      <Btn disabled={bezig} onClick={() => bewaar()}>Opslaan</Btn>
      {pl.status === 'concept' && <Btn v="p" icon={Send} disabled={bezig} onClick={() => bewaar('concept', { kind: 'bericht', start: { kind: 'labels', phaseId: 'labels-klant', bijlagen: ['labels-klant'] } })}>Opslaan en naar de klant</Btn>}
      {pl.status === 'concept' && d.plan && <Btn disabled={bezig} onClick={() => bewaar('akkoord')}>Klant is akkoord</Btn>}
      <Btn icon={Wand2} disabled={bezig || !d.plan || !['akkoord', 'geinstrueerd'].includes(d.plan.status)}
        title={d.plan && ['akkoord', 'geinstrueerd'].includes(d.plan.status) ? 'Labels en labelbeleid in Microsoft 365 van de klant zetten (Compliance > Gevoeligheidslabels)' : 'Kan pas na akkoord van de klant'}
        onClick={() => { doorgeven.labelsProject = { projectId: ctx.project.id, name: ctx.project.name }; close(); naarM365({ companyId: ctx.project.companyId, company: ctx.project.company, view: 'labels' }); }}>
        {d.plan?.applied?.ok ? 'Opnieuw in Microsoft 365 zetten' : 'In Microsoft 365 zetten'}</Btn>
      {pl.status === 'akkoord' && <Btn v="p" icon={Send} disabled={bezig} onClick={() => bewaar('akkoord', { kind: 'bericht', start: { kind: 'labels-mw', phaseId: 'labels-medewerkers', bijlagen: ['labels-medewerkers'] } })}>Instructie naar de medewerkers</Btn>}
      {d.plan && ['akkoord', 'geinstrueerd'].includes(d.plan.status) && <Btn icon={Megaphone} title="Aankondiging aan alle medewerkers met een complete handleiding (PDF) met deze labels, voorbeelden en schermen van Word en Outlook; ook in te plannen"
        onClick={async () => { const m = await import('./Aankondigen.jsx'); m.aankondigen({ product: 'u:labels', klant: { companyId: ctx.project.companyId, company: ctx.project.company }, velden: { labelplan: { labels: pl.labels, settings: pl.settings, rollout: pl.rollout } } }); }}>Aankondiging met handleiding</Btn>}
    </div>
  </>);
}

// ---------------------------------------------------------------- uitleg aan de klant en medewerkers per onderdeel
function UitlegVenster({ ctx, opties, close }) {
  const [d, setD] = useState(null);
  const [keus, setKeus] = useState([]);
  const [publiek, setPubliek] = useState('medewerkers');
  const [ont, setOnt] = useState(() => beginOntvangers(opties?.contacts));
  const [ond, setOnd] = useState('');
  const [tekst, setTekst] = useState('');
  const [hand, setHand] = useState(false);
  const [open, setOpen] = useState(null);
  const [bezig, setBezig] = useState(false);
  useEffect(() => {
    api('pr.uitleg', { projectId: ctx.project.id }, { quiet: true }).then((x) => {
      setD(x); setKeus(x.items.filter((i) => i.inProject && i.new !== false && !i.sent).map((i) => i.key));
    }).catch((e) => setD({ error: e.message }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const gekozen = (d?.items || []).filter((i) => keus.includes(i.key));
  useEffect(() => {   // onderwerp en tekst volgen de keuze, tot je ze zelf aanpast
    if (hand || !d || d.error) return;
    const titels = gekozen.map((i) => `- ${i.title}`).join('\n');
    if (publiek === 'klant') {
      setOnd(`${d.project.name}: nieuwe maatregelen en wat ze betekenen voor uw medewerkers`);
      setTekst(`Beste klant,\n\nBinnen het project ${d.project.name} richten we de volgende maatregelen in:\n${titels}\n\nIn de bijlage leest u per onderdeel wat het is, waarom het nodig is, wat uw medewerkers ervan merken en wat ze moeten doen. U kunt de bijlage ook doorsturen aan uw medewerkers, of laat het ons weten, dan sturen wij hun een uitleg.\n\nHeeft u vragen? Beantwoord dan gerust deze e-mail.`);
    } else {
      setOnd(gekozen.length === 1 ? `Nieuw: ${gekozen[0].title.toLowerCase()}` : 'Nieuw op je werkplek: wat verandert er en wat moet je doen?');
      setTekst(`Beste collega's,\n\nOm onze informatie goed te beschermen voeren we een aantal maatregelen in:\n${titels}\n\nIn de bijlage lees je per onderdeel wat het is, wat je ervan merkt en wat je moet doen. Het kost weinig tijd en maakt veel verschil.\n\nVragen of lukt iets niet? Neem contact op met de servicedesk.`);
    }
  }, [keus, publiek, d]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Onderdelen ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  const { to, cc, fout } = adressen(ont);
  const pdf = async () => { const x = await act('pr.uitleg.pdf', { projectId: ctx.project.id, keys: keus, audience: publiek }, { msg: 'PDF opbouwen...' }); if (x) toast(`Geopend: ${x.name}`, 'g'); };
  const stuur = async () => {
    setBezig(true);
    const x = await act('pr.bericht', { projectId: ctx.project.id, kind: 'uitleg', to, cc, subject: ond.trim(), message: tekst.trim(), progress: false, report: { phaseId: 'uitleg', keys: keus, audience: publiek } },
      { msg: 'Uitleg opbouwen en e-mail versturen...' });
    setBezig(false);
    if (x) { toast(`Uitleg verstuurd aan ${to.length + cc.length} ontvanger(s). Staat in de projecthistorie en in Autotask.`, 'g'); close(true); }
  };
  const groepen = [['In dit project', d.items.filter((i) => i.inProject)], ['Overige onderdelen', d.items.filter((i) => !i.inProject)]];
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Megaphone size={18} />Uitleg over nieuwe maatregelen: {d.project.company}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Per onderdeel een vaste, duidelijke uitleg in gewone taal: wat het is, waarom, wat je merkt, wat je moet doen en waar je hulp krijgt. Gaat als nette e-mail in Justdata-huisstijl met de uitleg als PDF, vanuit jouw mailbox. Al voorgeselecteerd: wat in dit project zit, nieuw is voor de klant en nog niet is uitgelegd.</div>
    <div className="pk-soorten">{[['medewerkers', 'Voor de medewerkers (je-vorm)'], ['klant', 'Voor de contactpersoon / directie (u-vorm)']].map(([k, l]) => <button key={k} type="button" className={publiek === k ? 'aan' : ''} onClick={() => setPubliek(k)}>{l}</button>)}</div>
    <div className="pk-2">
      <div>
        {groepen.filter(([, l]) => l.length).map(([g, l]) => (<div key={g}>
          <label className="f">{g}</label>
          <div className="kp-uitleg">{l.map((i) => (
            <div key={i.key} className={'kp-ui' + (keus.includes(i.key) ? ' aan' : '')}>
              <label><input type="checkbox" checked={keus.includes(i.key)} onChange={(e) => setKeus(e.target.checked ? [...keus, i.key] : keus.filter((k) => k !== i.key))} />
                <span><b>{i.title}</b>
                  {i.sent ? <Chip k="g">uitgelegd {i.sent.at.slice(0, 10)}</Chip> : i.new === false ? <Chip k="mu">was al in orde</Chip> : i.inProject ? <Chip k="o">nieuw</Chip> : null}
                  {!i.mw && <Chip k="mu">geen impact voor medewerkers</Chip>}</span></label>
              <button type="button" className="linkknop" onClick={() => setOpen(open === i.key ? null : i.key)}>{open === i.key ? 'Minder' : 'Uitleg'}</button>
              {open === i.key && <div className="kp-ui-in"><p>{i.wat}</p><p><b>Wat merk je?</b> {i.merk}</p><b>Wat moet je doen?</b><ul>{i.doe.map((x) => <li key={x}>{x}</li>)}</ul></div>}
            </div>))}</div>
        </div>))}
      </div>
      <div>
        <Ontvangers value={ont} onChange={setOnt} contacts={opties?.contacts} bedrijf={{ id: ctx.project.companyId, name: ctx.project.company }}
          ccHint={publiek === 'medewerkers' ? 'Bijv. de directie of de contactpersoon' : 'Bijv. een collega'} />
        {publiek === 'medewerkers' && <div className="hint" style={{ margin: '4px 0 0' }}>Tip: stuur het aan een verzamelgroep van de klant (bijv. alle medewerkers) of zet de medewerkers in 'Ook aan'.</div>}
        <label className="f">Onderwerp</label>
        <input value={ond} maxLength={200} onChange={(e) => { setHand(true); setOnd(e.target.value); }} />
        <label className="f">Bericht</label>
        <textarea rows={10} value={tekst} onChange={(e) => { setHand(true); setTekst(e.target.value); }} />
        {hand && <button type="button" className="linkknop" onClick={() => setHand(false)}>Tekst opnieuw laten voorstellen</button>}
      </div>
    </div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn icon={FileText} disabled={!keus.length} onClick={pdf}>PDF bekijken</Btn>
      <Btn v="p" icon={Send} disabled={bezig || !keus.length || !to.length || fout.length > 0 || !ond.trim()} onClick={stuur}>Uitleg versturen ({keus.length})</Btn></div>
  </>);
}

// ---------------------------------------------------------------- afspraken (service call op een taak + Outlook + klant uitnodigen)
const PLEK = [['locatie', 'Op locatie bij de klant'], ['online', 'Online (Teams)'], ['afstand', 'Op afstand (zonder de klant)'], ['kantoor', 'Bij Justdata']];
const lokaal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const fmt = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)} ${s.slice(11, 16)}` : '');

function AfspraakVenster({ ctx, d, opties, taakId, bestaand, close }) {
  const [sc, setSc] = useState(null);
  const morgen = new Date(Date.now() + 86400000);
  const [f, setF] = useState(() => (bestaand ? { datum: bestaand.start.slice(0, 10), van: bestaand.start.slice(11, 16), tot: bestaand.end.slice(11, 16) }
    : { taak: taakId ?? (d.tasks.find((t) => !t.done) || {}).id ?? '', who: '', datum: lokaal(morgen), van: '09:00', tot: '11:00', tekst: '', plek: 'locatie', adres: '' }));
  const [uitnodigen, setUitnodigen] = useState(false);
  const [ont, setOnt] = useState(() => beginOntvangers(opties?.contacts));
  const [bezig, setBezig] = useState(false);
  useEffect(() => { if (!bestaand) api('sc.opties', {}, { quiet: true }).then((x) => { setSc(x); setF((y) => ({ ...y, who: y.who || x.me || x.people[0]?.key || '' })); }).catch((e) => setSc({ error: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (k, w) => setF({ ...f, [k]: w });
  const fout = f.tot <= f.van ? 'De eindtijd moet na de begintijd liggen.' : '';
  const taak = d.tasks.find((t) => String(t.id) === String(f.taak));
  const { to, cc, fout: adresFout } = adressen(ont);
  const genodigden = uitnodigen ? [...to, ...cc] : [];
  const opslaan = async () => {
    setBezig(true);
    const x = bestaand
      ? await act('pr.afspraak.wijzig', { id: bestaand.id, start: `${f.datum}T${f.van}`, end: `${f.datum}T${f.tot}` }, { msg: 'Afspraak verplaatsen...' })
      : await act('pr.afspraak.nieuw', { projectId: ctx.project.id, taskId: f.taak, who: f.who, start: `${f.datum}T${f.van}`, end: `${f.datum}T${f.tot}`,
        description: f.tekst.trim(), place: f.plek, address: f.adres.trim(), invite: genodigden, teams: f.plek === 'online' }, { msg: 'Service call aanmaken en in de agenda zetten...' });
    setBezig(false);
    if (!x) return;
    if (x.calendarError) toast(`In Autotask gezet, maar niet in de agenda: ${x.calendarError}`, 'o');
    else toast(bestaand ? 'Afspraak verplaatst (ook in de agenda en bij de genodigden).' : `Ingepland: service call in Autotask en in de agenda${x.invited ? `, ${x.invited} genodigde(n) krijgen een uitnodiging` : ''}.`, 'g');
    close(true);
  };
  if (!bestaand && !sc) return <Loading text="Medewerkers ophalen..." />;
  if (sc?.error) return <><Msg kind="warn">{sc.error}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CalendarClock size={18} />{bestaand ? `Afspraak verplaatsen: ${bestaand.task}` : 'Afspraak inplannen'}</h3>
    {!bestaand && <div className="hint" style={{ marginTop: 0 }}>Wordt een service call op de taak in Autotask (dispatch), een afspraak in de Outlook-agenda van de medewerker en desgewenst een uitnodiging aan de klant (met Teams-link bij online). Is de taak af of is er na de afspraak tijd op geschreven, dan sluit de app de service call vanzelf.</div>}
    {sc && !sc.calendar && <Msg kind="warn">De agendakoppeling is nog niet ingericht (Instellingen &gt; E-mail en Agenda): de afspraak komt alleen in Autotask.</Msg>}
    <div className="pk-2">
      <div>
        {!bestaand && <>
          <label className="f">Taak</label>
          <select value={f.taak} onChange={(e) => zet('taak', +e.target.value)}>{d.tasks.filter((t) => !t.done || String(t.id) === String(f.taak)).map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select>
          <label className="f">Wie van Justdata</label>
          <select value={f.who} onChange={(e) => zet('who', e.target.value)}>{sc.people.map((m) => <option key={m.key} value={m.key}>{m.name}{m.mail ? '' : ' (geen agenda)'}</option>)}</select>
        </>}
        <div className="kp-tijd">
          <label>Datum<input type="date" value={f.datum} onChange={(e) => zet('datum', e.target.value)} /></label>
          <label>Van<input type="time" step={900} value={f.van} onChange={(e) => zet('van', e.target.value)} /></label>
          <label>Tot<input type="time" step={900} value={f.tot} onChange={(e) => zet('tot', e.target.value)} /></label>
        </div>
        {fout && <Msg kind="warn">{fout}</Msg>}
        {!bestaand && <>
          <label className="f">Waar</label>
          <div className="pk-soorten">{PLEK.map(([k, l]) => <button key={k} type="button" className={f.plek === k ? 'aan' : ''} onClick={() => zet('plek', k)}>{l}</button>)}</div>
          {f.plek === 'locatie' && <input value={f.adres} onChange={(e) => zet('adres', e.target.value)} placeholder="Adres of ruimte (optioneel), bijv. hoofdkantoor, 2e verdieping" />}
          <label className="f">Wat gaat er gebeuren</label>
          <textarea rows={5} value={f.tekst} onChange={(e) => zet('tekst', e.target.value)} placeholder={taak ? `Bijv. ${taak.title.toLowerCase()} samen met de contactpersoon; graag beschikbaar: ...` : ''} />
        </>}
        {bestaand?.invite?.length > 0 && <div className="hint">Genodigden ({bestaand.invite.join(', ')}) krijgen de wijziging van Outlook.</div>}
      </div>
      {!bestaand && <div>
        <label className="check"><input type="checkbox" checked={uitnodigen} disabled={f.plek === 'afstand'} onChange={(e) => setUitnodigen(e.target.checked)} /> De klant uitnodigen (Outlook-uitnodiging{f.plek === 'online' ? ' met Teams-link' : ''})</label>
        {uitnodigen && f.plek !== 'afstand' && <Ontvangers value={ont} onChange={setOnt} contacts={opties?.contacts} bedrijf={{ id: ctx.project.companyId, name: ctx.project.company }} ccHint="Bijv. een collega van de klant (optioneel)" />}
        {!uitnodigen && <div className="hint">Zonder uitnodiging staat de afspraak alleen in de agenda van de medewerker en in Autotask.</div>}
      </div>}
    </div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn>
      <Btn v="p" icon={CalendarCheck} disabled={bezig || !!fout || (!bestaand && (!f.taak || !f.who || !f.tekst.trim() || (uitnodigen && (adresFout.length > 0 || !genodigden.length))))} onClick={opslaan}>
        {bestaand ? 'Verplaatsen' : uitnodigen ? 'Inplannen en uitnodigen' : 'Inplannen'}</Btn></div>
  </>);
}

function Afspraken({ ctx, d, opties, versie, na }) {
  const [l, setL] = useState(null);
  const lees = () => api('pr.afspraken', { projectId: ctx.project.id }, { quiet: true }).then((x) => setL(x.calls)).catch(() => setL([]));
  useEffect(() => { lees(); }, [ctx.project.id, versie]); // eslint-disable-line react-hooks/exhaustive-deps
  const nieuw = async () => { if (await openModal((close) => <AfspraakVenster ctx={ctx} d={d} opties={opties} close={close} />, { xl: true })) { lees(); na(); } };
  const verplaats = async (a) => { if (await openModal((close) => <AfspraakVenster ctx={ctx} d={d} opties={opties} bestaand={a} close={close} />)) lees(); };
  const weg = async (a) => {
    if (!await ask(`Afspraak '${a.task}' op ${fmt(a.start)} annuleren?\n\nDe service call gaat uit Autotask en de afspraak uit de agenda${a.invite.length ? `; ${a.invite.length} genodigde(n) krijgen een annulering` : ''}.`, 'Annuleren')) return;
    if (await act('pr.afspraak.weg', { id: a.id }, { msg: 'Afspraak annuleren...' })) lees();
  };
  if (!l) return null;
  const komend = l.filter((a) => !a.done);
  return (
    <div className="kp-afspraken">
      <div className="kp-af-kop"><b><CalendarClock size={15} /> Afspraken</b><span>{komend.length ? `${komend.length} gepland` : 'Nog niets ingepland'}{l.length > komend.length ? ` · ${l.length - komend.length} uitgevoerd` : ''}</span>
        <Btn s icon={Plus} onClick={nieuw}>Inplannen</Btn></div>
      {l.length > 0 && <div className="kp-af-lijst">{l.map((a) => (
        <div key={a.id} className={'kp-af' + (a.done ? ' klaar' : a.past ? ' voorbij' : '')}>
          <span className="kp-af-tijd">{fmt(a.start)}–{a.end.slice(11, 16)}</span>
          <span className="kp-af-wat"><b>{a.task}</b><small>{[a.who, a.place, a.invite.length ? `klant uitgenodigd (${a.invite.length})` : '', a.calendar ? 'in agenda' : 'niet in agenda'].filter(Boolean).join(' · ')}</small></span>
          {a.done ? <Chip k="g">uitgevoerd</Chip> : a.past ? <Chip k="o">voorbij, nog open</Chip> : <Chip k="b">gepland</Chip>}
          {!a.done ? <span className="kp-af-knop"><button type="button" className="linkknop" onClick={() => verplaats(a)}>Verplaatsen</button><button type="button" className="linkknop" style={{ color: 'var(--rd)' }} onClick={() => weg(a)}>Annuleren</button></span> : <span />}
        </div>))}</div>}
    </div>);
}

// ---------------------------------------------------------------- het kompas zelf
export function ProjectKompas({ ctx, d, w, opties, laadOpties, laadWerk, laad }) {
  const [k, setK] = useState(null);
  const [alles, setAlles] = useState(false);
  const [versie, setVersie] = useState(0);
  const pid = ctx.project.id;
  const lees = () => api('pr.kompas', { projectId: pid }, { quiet: true }).then(setK).catch((e) => setK({ error: e.message }));
  useEffect(() => { lees(); }, [pid, d?.tasks?.length, d?.tasks?.filter((t) => t.done).length, w?.missing, w?.measurements?.length, opties?.history?.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const na = () => { lees(); if (laadWerk) laadWerk(); if (laadOpties) laadOpties(); };
  useEffect(() => {   // v2.143: knop 'Afspraak inplannen' bij een taak
    const h = (e) => { if (String(e.detail?.projectId) === String(pid)) doe({ kind: 'afspraak', id: e.detail.taskId }); };
    window.addEventListener('jd-afspraak', h);
    const hl = (e) => { if (String(e.detail?.projectId) === String(pid)) doe({ kind: 'labels' }); };   // v2.145: knop 'Labelplan' bij een taak
    window.addEventListener('jd-labels', hl);
    return () => { window.removeEventListener('jd-afspraak', h); window.removeEventListener('jd-labels', hl); };
  }); // eslint-disable-line react-hooks/exhaustive-deps
  const doe = async (a) => {
    if (!a) return;
    if (a.kind === 'unifi') { window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'unifi' } })); return; }
    if (a.kind === 'planning') { if (await openModal((close) => <PlanningHost project={ctx.project} opties={opties} close={close} />, { xl: true })) na(); return; }
    if (a.kind === 'audit') { await openModal((close) => <AuditVenster ctx={ctx} doe={doe} close={close} />, { xl: true }); na(); return; }
    if (a.kind === 'afspraak') { if (await openModal((close) => <AfspraakVenster ctx={ctx} d={d} opties={opties} taakId={a.id} close={close} />, { xl: true })) { setVersie((x) => x + 1); na(); } return; }
    if (a.kind === 'uitleg') { if (await openModal((close) => <UitlegVenster ctx={ctx} opties={opties} close={close} />, { xl: true })) na(); return; }
    if (a.kind === 'labels') { await openModal((close) => <LabelVenster ctx={ctx} doe={doe} close={close} />, { xl: true }); na(); return; }
    if (a.kind === 'bericht') { await ctx.onBericht(a.start || { kind: 'voortgang' }); na(); return; }
    if (a.kind === 'oplevering') { await ctx.onBericht({ kind: 'opleverdoc' }); na(); return; }
    if (a.kind === 'meting' || a.kind === 'meting.resultaten') { if (a.kind === 'meting.resultaten') { document.querySelector('.pwk')?.scrollIntoView({ behavior: 'smooth' }); return; } await meten(ctx, w?.measure || w?.measurements?.[0]?.profile || 'nen', na); return; }
    if (a.kind === 'set') { const s = (w?.sets || []).find((x) => x.key === a.key); if (s) await openLijst(ctx, s, na); return; }
    if (a.kind === 'taak') { window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: pid, taskId: a.id, label: (d.tasks.find((t) => t.id === a.id) || {}).title } })); return; }
    if (a.kind === 'taakinfo') { const t = d.tasks.find((x) => x.id === a.id); if (t) { await openTaakInfo(pid, t); na(); } return; }
    if (a.kind === 'taak.nieuw') { document.querySelector('.prd-hero-acties')?.scrollIntoView({ behavior: 'smooth' }); toast('Gebruik Fase toevoegen of Taak toevoegen bovenin.', 'b'); return; }
    if (a.kind === 'doc') { const x = await act('doc.project', { projectId: pid }, { msg: 'Projectdocumentatie opbouwen in IT Glue (kan een minuut duren)...' }); if (x) { toast(`Bijgewerkt in IT Glue: ${x.docs.map((y) => y.soort).join(', ')}.`, 'g'); na(); if (laad) laad(); } }
  };
  if (!k) return <div className="kp kp-laden"><Compass size={16} /> Kompas bijwerken...</div>;
  if (k.error) return null;
  const volgende = k.steps.find((s) => s.key === k.next);
  const zicht = alles ? k.steps : k.steps.filter((s) => s.state !== 'later' && s.state !== 'nvt');
  return (
    <div className="kp">
      <div className="kp-kop">
        <div className="kp-titel"><Compass size={18} /><div><b>Projectkompas</b><span>{k.ok} van {k.total} onderdelen compleet{k.audit ? ` · ${k.audit.name}: ${k.audit.complete}/${k.audit.total}` : ''}</span></div></div>
        <div className="kp-ring" style={{ '--p': k.pct }}><span>{k.pct}%</span></div>
        <div className="kp-knoppen">
          <Btn s icon={CalendarCheck} onClick={() => doe({ kind: 'planning' })}>Planning</Btn>
          {k.audit && <Btn s icon={ShieldCheck} onClick={() => doe({ kind: 'audit' })}>Auditdossier</Btn>}
          {k.steps.some((s) => s.key === 'labels') && <Btn s icon={Tag} onClick={() => doe({ kind: 'labels' })}>Labels</Btn>}
          <Btn s icon={Megaphone} onClick={() => doe({ kind: 'uitleg' })}>Uitleg medewerkers</Btn>
          <Btn s icon={CalendarClock} onClick={() => doe({ kind: 'afspraak' })}>Afspraak inplannen</Btn>
          {k.kind === 'unifi' && <>
            <Btn s icon={FileText} onClick={() => doe({ kind: 'bericht', start: { kind: 'netwerk-ontwerp', phaseId: 'netwerk-ontwerp', bijlagen: ['netwerk-ontwerp'] } })} title="Netwerkontwerp (PDF) naar de klant, vóór de installatie">Netwerkontwerp</Btn>
            <Btn s icon={Network} onClick={() => doe({ kind: 'bericht', start: { kind: 'netwerk', phaseId: 'netwerk', bijlagen: ['netwerk'] } })} title="Het netwerk zoals opgeleverd, live uit UniFi (PDF)">Netwerkdocument</Btn></>}
        </div>
      </div>
      {volgende && <div className="kp-volgende"><ClipboardCheck size={18} /><div><small>Volgende stap · {volgende.title}</small><b>{volgende.text}</b></div><Btn v="p" onClick={() => doe(volgende.action)}>{volgende.action.label}</Btn></div>}
      {!volgende && k.pct === 100 && <Msg kind="ok">Alles is compleet: planning, informatie, inrichting, documentatie en communicatie.</Msg>}
      <div className="kp-stappenlijst">{zicht.map((s) => {
        const [kl, l, I] = STAAT[s.state] || STAAT.open;
        return (<div key={s.key} className={`kp-stap ${s.state}${s.key === k.next ? ' volgende' : ''}`}>
          <I size={16} className="kp-ic" />
          <div className="kp-stap-t"><b>{s.title}</b><span>{s.text}</span>{s.detail.length > 0 && <small>{s.detail.join(' · ')}</small>}</div>
          <Chip k={kl}>{l}</Chip>
          {s.action && s.key !== k.next ? <Btn s onClick={() => doe(s.action)}>{s.action.label}</Btn> : <span />}
        </div>);
      })}</div>
      {k.steps.some((s) => s.state === 'later' || s.state === 'nvt') && <button type="button" className="linkknop kp-meer" onClick={() => setAlles(!alles)}>{alles ? 'Alleen wat nu speelt' : 'Ook wat later komt tonen'}</button>}
      <Afspraken ctx={ctx} d={d} opties={opties} versie={versie} na={na} />
      <div className="hint kp-voet"><Gauge size={12} /> Het kompas kijkt naar Autotask, de lijsten, metingen, IT Glue en de berichten aan de klant, en wordt bijgewerkt bij elke wijziging.</div>
    </div>);
}
