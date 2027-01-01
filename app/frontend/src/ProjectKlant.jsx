// Projecten naar de klant (v2.115, backend h_projectklant):
// - Voortgang: per fase het percentage, de stand (afgerond / bezig / gepland) en wat er nu loopt; per afgeronde fase 'Rapport naar klant'.
// - Klantbericht: e-mail aan de klant vanuit je eigen mailbox (voortgang, fase afgerond met PDF-rapport, planning, vraag, oplevering),
//   met voorbeeld van het rapport; alles komt in de historie van het project en als notitie in Autotask.
// - Informatie per taak vastleggen: bij elke taak van elk project; gaat altijd mee naar de projectdocumentatie in IT Glue.
import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, CircleDot, FileText, History, Mail, NotebookPen, PackageCheck, PlayCircle, Save, Send, Sparkles, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { adressen, beginOntvangers, Ontvangers } from './Ontvangers.jsx';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';

const BEZIG = /in progress|bezig|in behandeling|started|gestart/i;
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');

// Stand van een taak: af / bezig / laat / open (zelfde regels als de PDF)
export const taakStand = (t) => (t.done ? 'af' : BEZIG.test(t.status || '') || t.worked > 0 ? 'bezig' : t.late ? 'laat' : 'open');
export const STAND = { af: ['g', 'Afgerond'], bezig: ['b', 'Bezig'], laat: ['r', 'Te laat'], open: ['', 'Nog te doen'] };

export function voortgang(d) {
  const fasen = [...d.phases];
  const los = d.tasks.filter((t) => !t.phaseId || !d.phases.some((f) => f.id === t.phaseId));
  if (los.length) fasen.push({ id: null, title: 'Zonder fase', end: '' });
  const uit = fasen.map((f) => {
    const tk = f.id === null ? los : d.tasks.filter((t) => t.phaseId === f.id);
    const st = tk.map(taakStand);
    const af = st.filter((s) => s === 'af').length;
    const staat = !tk.length ? 'leeg' : af === tk.length ? 'af' : af || st.includes('bezig') ? 'bezig' : 'open';
    const uren = tk.reduce((s, t) => s + (t.worked || 0), 0);
    const plan = tk.reduce((s, t) => s + (t.estimated || 0), 0);
    return { ...f, total: tk.length, done: af, busy: st.filter((s) => s === 'bezig').length, late: st.filter((s) => s === 'laat').length,
      pct: tk.length ? Math.round((af * 100) / tk.length) : 0, state: staat, uren, plan, taken: tk };
  }).filter((f) => f.total);
  const af = d.tasks.filter((t) => t.done).length;
  const plan = d.tasks.reduce((s, t) => s + (t.estimated || 0), 0);
  const urenAf = d.tasks.filter((t) => t.done).reduce((s, t) => s + (t.estimated || 0), 0);
  return { phases: uit, done: af, total: d.tasks.length, pct: d.tasks.length ? Math.round((af * 100) / d.tasks.length) : 0,
    pctUren: plan ? Math.round((urenAf * 100) / plan) : null, bezig: d.tasks.filter((t) => taakStand(t) === 'bezig'),
    huidig: uit.find((f) => f.state === 'bezig') || uit.find((f) => f.state === 'open') || null, klaar: uit.length > 0 && uit.every((f) => f.state === 'af') };
}

export function FaseBalk({ pct, af }) {
  return <span className={'pk-balk' + (af ? ' af' : '')}><i style={{ width: `${Math.max(pct, pct ? 3 : 0)}%` }} /></span>;
}

// Overzicht bovenaan het project: hoe ver staat het, per fase, en wat loopt er nu
export function Voortgang({ d, v, opties, onBericht, onTaak }) {
  const gestuurd = (f) => (opties?.history || []).find((h) => h.kind === 'fase' && String(h.phaseId) === String(f.id));
  return (
    <div className="pk-overzicht">
      <div className="pk-kop">
        <div className="pk-ring" style={{ '--p': v.pct }}><b>{v.pct}%</b><small>gereed</small></div>
        <div className="pk-kop-t">
          <h3>{v.klaar ? 'Alle fasen zijn afgerond' : v.huidig ? <>Nu: {v.huidig.title}</> : 'Nog niet gestart'}</h3>
          <div className="hint" style={{ margin: 0 }}>{v.done} van {v.total} taken afgerond{v.pctUren !== null ? ` · ${v.pctUren}% van de geplande uren is afgerond werk` : ''}
            {' · '}{v.phases.filter((f) => f.state === 'af').length} van {v.phases.length} fasen klaar</div>
          {v.bezig.length > 0 && (
            <div className="pk-nu"><PlayCircle size={14} /> Bezig:{v.bezig.slice(0, 6).map((t) => (
              <button key={t.id} type="button" className="linkknop" onClick={() => onTaak(t)}>{t.title}{t.assigned ? ` (${t.assigned.split(' ')[0]})` : ''}</button>))}
              {v.bezig.length > 6 && <span className="hint" style={{ margin: 0 }}>+{v.bezig.length - 6}</span>}</div>)}
        </div>
        <div className="btns" style={{ margin: 0 }}>
          {v.klaar && (() => {
            const o = (opties?.history || []).find((h) => h.delivery);
            return <>
              {o && <Chip k="g" title={`Verstuurd op ${o.at} door ${o.by} aan ${o.to.join(', ')}`}><CheckCircle2 size={11} /> opgeleverd {o.at.slice(0, 10).split('-').reverse().join('-')}</Chip>}
              <Btn s v="p" icon={PackageCheck} onClick={() => onBericht({ kind: 'opleverdoc' })} title="Alle fasen en taken zijn af: compleet opleveringsdocument (PDF) maken en per e-mail naar de klant sturen">{o ? 'Opleveringsdocument' : 'Opleveringsdocument maken'}</Btn>
            </>;
          })()}
          <Btn s icon={FileText} onClick={() => onBericht({ kind: 'voortgang', phaseId: 'project' })} title="Voortgangsupdate met het rapport van het hele project">Voortgang naar klant</Btn>
        </div>
      </div>
      <div className="pk-fasen">
        {v.phases.map((f, i) => {
          const g = gestuurd(f);
          return (
            <div key={f.id ?? 'los'} className={'pk-fase s-' + f.state}>
              <span className="pk-nr">{f.state === 'af' ? <CheckCircle2 size={17} /> : f.state === 'bezig' ? <CircleDot size={17} /> : i + 1}</span>
              <div className="pk-fase-t">
                <div className="pk-fase-r1"><b>{f.title}</b><span className="pk-pct">{f.pct}%</span></div>
                <FaseBalk pct={f.pct} af={f.state === 'af'} />
                <div className="pk-fase-r2">
                  <span>{f.done}/{f.total} af</span>
                  {f.busy > 0 && <span className="b">{f.busy} bezig</span>}
                  {f.late > 0 && <span className="r">{f.late} te laat</span>}
                  {f.end && f.state !== 'af' && <span>klaar op {datum(f.end)}</span>}
                  {f.plan > 0 && <span>{Math.round(f.uren * 10) / 10}/{Math.round(f.plan * 10) / 10} uur</span>}
                </div>
              </div>
              {f.state === 'af' && f.id !== null && (
                g ? <button type="button" className="pk-gestuurd" onClick={() => onBericht({ kind: 'fase', phaseId: f.id })} title={`Verstuurd op ${g.at} door ${g.by} aan ${g.to.join(', ')}. Klik om opnieuw te sturen.`}>
                  <CheckCircle2 size={13} /> Rapport verstuurd {g.at.slice(0, 10).split('-').reverse().join('-')}</button>
                  : <Btn s icon={Send} onClick={() => onBericht({ kind: 'fase', phaseId: f.id })} title="Fase afgerond: rapport (PDF) van deze fase per e-mail naar de klant">Rapport naar klant</Btn>)}
            </div>);
        })}
      </div>
    </div>);
}

// Wat er met de klant is gecommuniceerd vanuit dit project
export function Communicatie({ opties, onBericht }) {
  const [alles, setAlles] = useState(false);
  if (!opties) return null;
  const h = opties.history || [];
  const lijst = alles ? h : h.slice(0, 4);
  return (
    <div className="mg-kaart pk-comm">
      <h3><span><History size={17} />Communicatie met de klant</span>
        <Btn s icon={Mail} onClick={() => onBericht({ kind: 'voortgang' })}>Klant informeren</Btn></h3>
      {!h.length && <div className="hint">Nog niets naar de klant gestuurd vanuit dit project. Stuur bij de start de planning, tussendoor een voortgangsupdate en per afgeronde fase het rapport.</div>}
      {lijst.map((x, i) => (
        <div key={i} className="pk-comm-r">
          <span className="pk-comm-i"><Mail size={14} /></span>
          <div className="pk-comm-t">
            <div><b>{x.subject}</b> <Chip>{opties.kinds?.[x.kind] || x.kind}</Chip>{x.report && <Chip k="b"><FileText size={11} /> {x.delivery ? "opleveringsdocument" : "rapport"}</Chip>}</div>
            <div className="hint" style={{ margin: 0 }}>{datum(x.at)} {x.at.slice(11, 16)} · {x.by} → {x.to.join(', ')}{x.cc?.length ? ` · cc ${x.cc.join(', ')}` : ''}{x.pct != null ? ` · project ${x.pct}% gereed` : ''}</div>
            <div className="pk-comm-b">{x.message}</div>
          </div>
        </div>))}
      {h.length > 4 && <button type="button" className="linkknop" onClick={() => setAlles(!alles)}>{alles ? 'Minder tonen' : `Alle ${h.length} berichten tonen`}</button>}
    </div>);
}

const SOORT = [
  ['voortgang', 'Voortgangsupdate'], ['fase', 'Fase afgerond (met rapport)'], ['planning', 'Planning en afspraken'],
  ['vraag', 'Vraag aan de klant'], ['oplevering', 'Oplevering'], ['vrij', 'Eigen bericht'],
];

function voorstel(kind, d, v, fase) {
  const p = d.project;
  const volgende = v.phases.find((f) => f.state !== 'af' && (!fase || f.id !== fase.id));
  const bezig = v.bezig.slice(0, 5).map((t) => `- ${t.title}`).join('\n');
  switch (kind) {
    case 'fase':
      return [`${p.name}: fase '${fase?.title || ''}' afgerond`,
        `Beste klant,\n\nGoed nieuws: de fase '${fase?.title || ''}' van het project ${p.name} is afgerond. In de bijlage vindt u het rapport met alle taken van deze fase en de stand van het hele project (${v.pct}% gereed).`
        + (volgende ? `\n\nDe volgende stap is '${volgende.title}'${volgende.end ? `, gepland klaar op ${datum(volgende.end)}` : ''}. Wij houden u op de hoogte.` : '\n\nDaarmee zijn alle fasen afgerond. Wij nemen contact met u op voor de oplevering.')
        + '\n\nHeeft u vragen of opmerkingen? Beantwoord dan gerust deze e-mail.'];
    case 'planning':
      return [`${p.name}: planning`,
        `Beste klant,\n\nHierbij de planning van het project ${p.name}. Het project loopt van ${datum(p.start)} tot en met ${datum(p.end)} en bestaat uit ${v.phases.length} fasen:\n\n`
        + v.phases.map((f) => `- ${f.title}${f.end ? ` (klaar op ${datum(f.end)})` : ''}`).join('\n')
        + '\n\nGraag stemmen we de volgende afspraak met u af. Welke momenten komen u goed uit?'];
    case 'vraag':
      return [`${p.name}: vraag`, `Beste klant,\n\nVoor het project ${p.name} hebben we de volgende informatie van u nodig:\n\n- \n\nKunt u ons dit laten weten? Dan kunnen we verder met ${volgende ? `'${volgende.title}'` : 'het project'}.`];
    case 'oplevering':
      return [`Oplevering project ${p.name}`,
        `Beste klant,\n\nHet project ${p.name} is afgerond: alle ${v.phases.length} fasen en ${v.total} taken zijn uitgevoerd. In de bijlage vindt u het opleveringsdocument met een samenvatting, wat er is opgeleverd, de technische inrichting, wat er verandert voor uw medewerkers en hoe het beheer en de ondersteuning verder lopen.`
        + '\n\nWilt u het document doorlezen en de oplevering bevestigen? Dat kan door het acceptatieformulier aan het einde ondertekend terug te sturen, of door deze e-mail te beantwoorden. Graag plannen we ook een oplevergesprek om alles met u door te nemen.'
        + '\n\nVanaf nu helpt onze servicedesk u verder met vragen en storingen.'];
    case 'vrij':
      return [`${p.name}`, 'Beste klant,\n\n'];
    case 'audit':
      return [`${p.name}: stand van zaken per onderdeel`,
        `Beste klant,\n\nIn de bijlage vindt u het dossier van het project ${p.name}: per onderdeel van de norm wat er is ingericht, hoe het is vastgelegd en wat er nog aangevuld wordt. U kunt dit dossier ook gebruiken bij een audit.\n\nHeeft u vragen? Beantwoord dan gerust deze e-mail.`];
    case 'labels':
      return [`${p.name}: voorstel gevoeligheidslabels`,
        `Beste klant,\n\nIn de bijlage vindt u het voorstel voor de gevoeligheidslabels: welke labels er komen, wat ze doen, wat uw medewerkers ervan merken en hoe de invoering verloopt.\n\nWilt u het doorlezen en laten weten of u akkoord bent? Daarna richten wij de labels in en ontvangen uw medewerkers een duidelijke instructie.`];
    case 'netwerk-ontwerp':
      return [`${p.name}: netwerkontwerp`,
        `Beste klant,\n\nIn de bijlage vindt u het ontwerp van uw nieuwe netwerk: welke apparatuur er komt, hoe het netwerk is ingedeeld en beveiligd, en hoe de overstap verloopt.\n\nWilt u het doorlezen en laten weten of u akkoord bent? Dan plannen wij de installatie in en informeren wij uw medewerkers vooraf over het moment van overstappen.`];
    case 'netwerk':
      return [`${p.name}: uw netwerk zoals opgeleverd`,
        `Beste klant,\n\nIn de bijlage vindt u het overzicht van uw netwerk zoals het is opgeleverd: de internetverbinding, de apparatuur, de netwerken en de wifi. Wachtwoorden staan bewust niet in dit document.\n\nHet netwerk staat vanaf nu in ons beheer. Merkt u een storing of wilt u iets wijzigen, neem dan contact op met onze servicedesk.`];
    case 'labels-mw':
      return [`Nieuw: gevoeligheidslabels voor documenten en e-mail`,
        `Beste collega's,\n\nVanaf nu geven we documenten en e-mails een label dat aangeeft hoe gevoelig de inhoud is. In de bijlage staat welk label je wanneer kiest en hoe je dat doet in Outlook, Word, Excel en Teams.\n\nTwijfel je? Kies dan het zwaardere label of neem contact op met de servicedesk.`];
    default:
      return [`${p.name}: voortgang`,
        `Beste klant,\n\nHierbij een update over het project ${p.name}. Het project is nu voor ${v.pct}% gereed (${v.done} van ${v.total} taken afgerond).`
        + (v.huidig ? `\n\nWe werken op dit moment aan '${v.huidig.title}'${bezig ? ':\n' + bezig : '.'}` : '')
        + (volgende && volgende !== v.huidig ? `\n\nDaarna volgt '${volgende.title}'${volgende.end ? `, gepland klaar op ${datum(volgende.end)}` : ''}.` : '')
        + '\n\nIn de bijlage vindt u het actuele voortgangsrapport. Heeft u vragen? Beantwoord dan gerust deze e-mail.'];
  }
}

// E-mail aan de klant vanuit het project (een venster; voorbeeld van het rapport opent de PDF, geen tweede venster)
export function KlantBericht({ d, v, opties, start, close }) {
  const p = d.project;
  const [kind, setKind] = useState(start.kind || 'voortgang');
  const [fase, setFase] = useState(start.phaseId ?? (start.kind === 'oplevering' && v.klaar ? 'oplevering' : start.kind === 'fase' ? (v.phases.filter((f) => f.state === 'af').slice(-1)[0]?.id ?? 'project') : 'project'));
  const fObj = v.phases.find((f) => String(f.id) === String(fase));
  const [ont, setOnt] = useState(() => beginOntvangers(opties.contacts));
  const [rap, setRap] = useState(!['vraag', 'planning', 'vrij'].includes(start.kind || 'voortgang'));
  const extraBijlage = { audit: 'Auditdossier per onderdeel (PDF)', 'labels-klant': 'Labelplan voor de klant (PDF)', 'labels-medewerkers': 'Instructie gevoeligheidslabels voor medewerkers (PDF)',
    'netwerk-ontwerp': 'Netwerkontwerp (PDF)', netwerk: 'Netwerkdocument, live uit UniFi (PDF)' };
  const [oms, setOms] = useState(false);
  const [info, setInfo] = useState(false);
  const [toon, setToon] = useState(true);
  const [[ond, tekst], setBericht] = useState(() => voorstel(start.kind || 'voortgang', d, v, fObj));
  const [bezig, setBezig] = useState(false);
  const kiesSoort = (k) => {
    setKind(k);
    const f = k === 'fase' ? (fObj && fObj.state === 'af' ? fObj : v.phases.filter((x) => x.state === 'af').slice(-1)[0]) : null;
    if (k === 'fase') setFase(f?.id ?? 'project');
    if (k === 'voortgang') setFase('project');
    if (k === 'oplevering') setFase(v.klaar ? 'oplevering' : 'project');
    setRap(!['vraag', 'planning', 'vrij'].includes(k));
    setBericht(voorstel(k, d, v, f || fObj));
  };
  const { to: ontvangers, cc: ccLijst, fout } = adressen(ont);
  const rapport = rap ? { phaseId: fase, intro: '', descriptions: oms, info } : null;
  const voorbeeld = async () => {
    const x = fase === 'oplevering' ? await act('pr.oplevering.pdf', { projectId: p.id }, { msg: 'Opleveringsdocument opbouwen...' })
      : fase === 'audit' ? await act('pr.audit.pdf', { projectId: p.id }, { msg: 'Auditdossier opbouwen...' })
      : String(fase).startsWith('netwerk') ? await act('pr.netwerk.pdf', { projectId: p.id, kind: fase }, { msg: 'Netwerkdocument opbouwen...' })
      : String(fase).startsWith('labels-') ? await act('pr.labels.pdf', { projectId: p.id, kind: fase === 'labels-medewerkers' ? 'medewerkers' : 'klant' }, { msg: 'PDF opbouwen...' })
      : await act('pr.rapport', { projectId: p.id, ...rapport }, { msg: 'Rapport opbouwen...' });
    if (x) toast(`Geopend: ${x.name} (ook in Downloads).`, 'g');
  };
  const stuur = async () => {
    setBezig(true);
    const x = await act('pr.bericht', { projectId: p.id, kind, to: ontvangers, cc: ccLijst, subject: ond.trim(), message: tekst.trim(), progress: toon, report: rapport },
      { msg: rapport ? 'Rapport maken en e-mail versturen...' : 'E-mail versturen...' });
    setBezig(false);
    if (x) close(x.sent);
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Mail size={18} />Klant informeren: {p.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Verstuurd vanuit jouw mailbox <b>{opties.me?.mail}</b> (komt in je Verzonden items; antwoorden komen bij jou). Het bericht komt ook in de historie van het project en als notitie in Autotask.</div>
      <div className="pk-soorten">{SOORT.map(([k, l]) => <button key={k} type="button" className={kind === k ? 'aan' : ''} onClick={() => kiesSoort(k)}>{l}</button>)}</div>
      <div className="pk-2">
        <div>
          <Ontvangers value={ont} onChange={setOnt} contacts={opties.contacts} bedrijf={{ id: p.companyId, name: p.company }} />
          <label className="f">Bijlage</label>
          <label className="check"><input type="checkbox" checked={rap} onChange={(e) => setRap(e.target.checked)} /> Rapport als PDF meesturen</label>
          {rap && <>
            <select value={String(fase)} onChange={(e) => setFase(/^\d+$/.test(e.target.value) ? +e.target.value : e.target.value)}>
              {v.klaar && <option value="oplevering">Opleveringsdocument (alle fasen en taken af)</option>}
              {Object.entries(extraBijlage).filter(([k]) => (start.bijlagen || []).includes(k) || fase === k).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              <option value="project">Voortgangsrapport van het hele project</option>
              {v.phases.filter((f) => f.id !== null).map((f) => <option key={f.id} value={f.id}>Faserapport: {f.title} ({f.pct}%{f.state === 'af' ? ', afgerond' : ''})</option>)}
            </select>
            {(fase === 'audit' || String(fase).startsWith('labels-') || String(fase).startsWith('netwerk')) ? null : fase === 'oplevering' ? <div className="hint" style={{ margin: '4px 0 0' }}>De teksten van het opleveringsdocument pas je aan via de knop Opleveringsdocument bij de voortgang. Na versturen komt het ook in IT Glue (8. Projectdocumentatie).</div> : <>
            <label className="check"><input type="checkbox" checked={oms} onChange={(e) => setOms(e.target.checked)} /> Omschrijving van de taken tonen</label>
            <label className="check"><input type="checkbox" checked={info} onChange={(e) => setInfo(e.target.checked)} /> Vastgelegde informatie bij de taken tonen</label></>}
            {info && fase !== 'oplevering' && <div className="hint" style={{ margin: '2px 0 0' }}>Controleer dat er geen interne gegevens (wachtwoorden, IP-adressen) in staan: bekijk eerst het voorbeeld.</div>}
            <Btn s icon={FileText} onClick={voorbeeld} style={{ marginTop: 6 }}>Voorbeeld van {fase === 'oplevering' ? 'het opleveringsdocument' : 'het rapport'}</Btn>
          </>}
          <label className="check" style={{ marginTop: 8 }}><input type="checkbox" checked={toon} onChange={(e) => setToon(e.target.checked)} /> Voortgang per fase in de e-mail tonen</label>
        </div>
        <div>
          <label className="f">Onderwerp</label>
          <input value={ond} onChange={(e) => setBericht([e.target.value, tekst])} />
          <label className="f">Bericht</label>
          <textarea rows={16} value={tekst} onChange={(e) => setBericht([ond, e.target.value])} />
          <div className="hint" style={{ margin: '2px 0 0' }}>Je naam en de gegevens van Justdata komen er automatisch onder.</div>
        </div>
      </div>
      <div className="foot">
        <button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={bezig || !ontvangers.length || fout.length > 0 || ond.trim().length < 3 || tekst.trim().length < 10} onClick={stuur}>
          <Send size={14} /> Versturen{rap ? ' met rapport' : ''}</button>
      </div>
    </>);
}

// Informatie bij een taak (elke taak van elk project): komt altijd in IT Glue (projectdocumentatie)
export function TaakInfo({ projectId, t, close }) {
  const [items, setItems] = useState(null);
  const [tekst, setTekst] = useState('');
  useEffect(() => { api('pr.klant.opties', { projectId }, { quiet: true }).then((x) => setItems(x.taskInfo?.[String(t.id)] || [])).catch(() => setItems([])); }, [projectId, t.id]);
  const bewaar = async () => {
    const x = await act('pr.taakinfo', { projectId, taskId: t.id, text: tekst.trim() }, { msg: 'Vastleggen...' });
    if (x) { setItems(x.items); setTekst(''); toast('Vastgelegd. Gaat binnen enkele minuten mee naar IT Glue (projectdocumentatie).', 'g'); }
  };
  const weg = async (i) => { const x = await act('pr.taakinfo.weg', { projectId, taskId: t.id, index: i, text: items[i]?.text }, { msg: 'Verwijderen...' }); if (x) setItems(x.items); };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><NotebookPen size={18} />Informatie vastleggen</h3>
      <div className="hint" style={{ marginTop: 0 }}><b>{t.title}</b>. Wat je hier vastlegt (keuzes, instellingen, aantallen, afspraken met de klant) komt altijd in de projectdocumentatie van de klant in IT Glue, in het document 'Verzamelde informatie en metingen'. Wachtwoorden horen in IT Glue Passwords, niet hier.</div>
      {!items ? <Loading text="Ophalen..." /> : (
        <div className="pk-info">
          {items.map((x, i) => (
            <div key={i} className="pk-info-r"><div><div style={{ whiteSpace: 'pre-wrap' }}>{x.text}</div><small className="hint" style={{ margin: 0 }}>{x.by} · {x.at}</small></div>
              <button type="button" className="linkknop" style={{ color: 'var(--rd)' }} onClick={() => weg(i)} title="Verwijderen"><Trash2 size={13} /></button></div>))}
          {!items.length && <div className="hint">Nog niets vastgelegd bij deze taak.</div>}
        </div>)}
      <label className="f">Nieuw</label>
      <textarea rows={5} autoFocus value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Bijv. Firewall: UniFi UDM Pro, firmware 4.1, VLAN 10 kantoor / 20 gasten; VPN via WireGuard voor 3 gebruikers." />
      <div className="foot">
        <button className="btn" onClick={() => close(items?.length || 0)}>Sluiten</button>
        <button className="btn p" disabled={tekst.trim().length < 3} onClick={bewaar}>Vastleggen</button>
      </div>
    </>);
}

export const openTaakInfo = (projectId, t) => openModal((close) => <TaakInfo projectId={projectId} t={t} close={close} />, { wide: true });

// Opties (contactpersonen, historie) van een project ophalen
export function useKlantOpties(project) {
  const [o, setO] = useState(null);
  const laad = () => (project ? api('pr.klant.opties', { projectId: project.id, companyId: project.companyId }, { quiet: true }).then(setO).catch(() => setO({ contacts: [], history: [], taskInfo: {}, me: {} })) : null);
  useEffect(() => { laad(); }, [project?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  return [o, laad];
}

// Opleveringsdocument (v2.116): teksten per hoofdstuk nakijken en aanpassen, voorbeeld, daarna versturen via het klantbericht
function Oplevering({ d, v, close }) {
  const p = d.project;
  const [o, setO] = useState(null);
  const [t, setT] = useState({});
  const [gewijzigd, setGewijzigd] = useState(false);
  const laad = async (fresh) => {
    if (fresh && gewijzigd && !await ask('Opnieuw opstellen vervangt je aanpassingen. Doorgaan?', 'Opnieuw opstellen')) return;
    setO(null);
    try { const r = await api('pr.oplevering.concept', { projectId: p.id, fresh: !!fresh }); setO(r); setT(r.texts); setGewijzigd(false); } catch (e) { setO({ error: e.message }); }
  };
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const bewaar = async () => { const r = await act('pr.oplevering.opslaan', { projectId: p.id, texts: t }, { msg: 'Opslaan...' }); if (r) setGewijzigd(false); return r; };
  const voorbeeld = async () => { if (gewijzigd && !await bewaar()) return; const x = await act('pr.oplevering.pdf', { projectId: p.id }, { msg: 'Opleveringsdocument opbouwen...' }); if (x) toast(`Geopend: ${x.name} (ook in Downloads).`, 'g'); };
  if (!o) return <><h3><PackageCheck size={18} style={{ verticalAlign: -3 }} /> Opleveringsdocument</h3><Loading text="Opleveringsdocument opstellen uit alle projectgegevens (fasen, taken, notities, vastgelegde informatie)..." /></>;
  if (o.error) return <><h3>Opleveringsdocument</h3><Msg kind="warn">{o.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><PackageCheck size={18} />Opleveringsdocument: {p.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>
        {o.ai ? 'Opgesteld door de AI uit alle projectgegevens' : 'Opgesteld uit de projectgegevens (de AI is niet beschikbaar)'}{o.saved ? ` · laatst opgeslagen ${o.saved}` : ''}.
        {' '}Lees alles na en pas aan waar nodig: dit gaat zo naar de klant. Voorblad, projectgegevens, uitvoering per fase (uit Autotask), servicedeskgegevens, documentatie en het acceptatieformulier vult de app zelf aan.</div>
      {!o.complete && <Msg kind="warn">Nog niet alle taken zijn afgerond ({o.open.length} open: {o.open.slice(0, 4).join(', ')}{o.open.length > 4 ? ' ...' : ''}). Rond die eerst af, of noem ze bij 'Afspraken na de oplevering'.</Msg>}
      {o.delivered && <Msg kind="ok">Al opgeleverd op {o.delivered.at} door {o.delivered.by} aan {o.delivered.to.join(', ')}.</Msg>}
      <div className="pk-opl">{o.chapters.map((h, i) => (
        <div key={h.key} className="pk-opl-h">
          <label className="f">{i + 1}. {h.title}</label>
          <textarea rows={h.key === 'technisch' || h.key === 'opgeleverd' ? 9 : 6} value={t[h.key] || ''} onChange={(e) => { setT({ ...t, [h.key]: e.target.value }); setGewijzigd(true); }}
            placeholder={h.key === 'gebruikers' ? 'Leeg laten als het project de medewerkers niet raakt (dan valt het hoofdstuk weg).' : ''} />
        </div>))}</div>
      <div className="hint" style={{ margin: '2px 0 0' }}>Opmaak: lege regel = nieuwe alinea, <b>- </b> opsomming, <b># </b> tussenkop. Een leeg hoofdstuk valt weg.</div>
      <div className="foot">
        <button className="btn" onClick={() => close()}>Sluiten</button>
        <Btn icon={Sparkles} onClick={() => laad(true)} title="Opnieuw opstellen uit de actuele projectgegevens">Opnieuw opstellen</Btn>
        <Btn icon={Save} disabled={!gewijzigd} onClick={bewaar}>Opslaan</Btn>
        <Btn icon={FileText} onClick={voorbeeld}>Voorbeeld (PDF)</Btn>
        <Btn v="p" icon={Send} onClick={async () => { if (gewijzigd && !await bewaar()) return; close('versturen'); }}>Versturen naar de klant</Btn>
      </div>
    </>);
}

export async function klantBericht(d, opties, start, laadOpties) {
  const v = voortgang(d);
  if (start.kind === 'opleverdoc') {
    const x = await openModal((close) => <Oplevering d={d} v={v} close={close} />, { xl: true });
    if (x !== 'versturen') return;
    start = { kind: 'oplevering', phaseId: 'oplevering' };
  }
  if (!opties) { toast('Even geduld: contactpersonen worden opgehaald.', 'o'); return; }
  const x = await openModal((close) => <KlantBericht d={d} v={v} opties={opties} start={start} close={close} />, { xl: true });
  if (x) { toast(`Verstuurd aan ${x.to.join(', ')}${x.delivery ? ' met het opleveringsdocument; het komt ook in IT Glue (8. Projectdocumentatie)' : x.report ? ' met het rapport' : ''}.`, 'g'); if (laadOpties) laadOpties(); }
}

export const useVoortgang = (d) => useMemo(() => (d && !d.error ? voortgang(d) : null), [d]);
