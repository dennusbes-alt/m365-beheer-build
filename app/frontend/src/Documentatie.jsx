// Documentatie (startscherm): de documentatie uit IT Glue per klant zoeken, lezen, bewerken, verwijderen en archiveren (ook in bulk).
// Eigen types van de app volledig; andere types: tekstvelden zonder afbeeldingen; IT Glue Documents: titel en eenvoudige inhoud.
import { Fragment, useEffect, useMemo, useState } from 'react';
import { Archive, BookOpen, BriefcaseBusiness, ClipboardCheck, Clock, Download, ExternalLink, Eye, FileText, FolderOpen, Gauge, Layers, Lightbulb, Link2, Lock, Network, Pencil, Plus, RefreshCw, Save, Ticket, Trash2, X } from 'lucide-react';
import { TicketKiezen } from './ActiefTicket.jsx';
import { act, api } from './api.js';
import { Msg, askType, openModal, toast } from './overlays.jsx';
import { BulkBalk, Hero, Kpi, relatief } from './Rijk.jsx';
import { AutoAlle, Dossier, Verloopt, Vraag } from './DocTools.jsx';
import { metOrganisatie } from './OrgKiezen.jsx';
import { DocFormulier, FORMULIEREN, structHtml, structTekst, telIngevuld } from './DocFormulier.jsx';
import { AllesVink, Avatar, Btn, Chip, Loading, SearchBox, csv, Vernieuw } from './ui.jsx';

const LABEL = { titel: 'Titel', 'vraag-of-probleem': 'Vraag of probleem', oplossing: 'Oplossing', ticket: 'Ticket', trefwoorden: 'Trefwoorden',
  project: 'Project', soort: 'Soort', inhoud: 'Inhoud', bijgewerkt: 'Bijgewerkt', medewerker: 'Medewerker', status: 'Status', afvinklijst: 'Afvinklijst', 'gekoppeld-aan': 'Gekoppeld aan' };
const LANG = new Set(['vraag-of-probleem', 'oplossing', 'inhoud', 'afvinklijst']);
const openUrl = (url) => act('open.url', { url }, { nobusy: true });
const datumNl = (s) => (s ? s.slice(0, 10).split('-').reverse().join('-') : '');

// Soort document -> icoon en kleur
function soortVan(type) {
  if (/project/i.test(type)) return { I: FolderOpen, k: 'p' };
  if (/afvink|checklist/i.test(type)) return { I: ClipboardCheck, k: 'g' };
  if (/werkinstructie|kennis|how|procedure|kb|faq/i.test(type)) return { I: Lightbulb, k: 'o' };
  if (/^document$/i.test(type)) return { I: FileText, k: 'b' };
  if (/netwerk|network|config/i.test(type)) return { I: Network, k: 'c' };
  return { I: BookOpen, k: 'n' };
}

export default function Documentatie() {
  const [d, setD] = useState(null);
  const [org, setOrg] = useState('');
  const [q, setQ] = useState('');
  const [zoekOrg, setZoekOrg] = useState('');
  const [soort, setSoort] = useState('');
  const [sel, setSel] = useState([]);
  const [tool, setTool] = useState('dossier');
  const [oporde, setOporde] = useState({});
  const [scoreJob, setScoreJob] = useState(null);
  const laad = (o = org, z = q) => api('doc.overzicht', { org: o, q: z }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, orgs: [], docs: [] }));
  useEffect(() => { const t = setTimeout(() => laad(org, q), q ? 300 : 0); return () => clearTimeout(t); }, [org, q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d?.loading) { const t = setTimeout(() => laad(), 4000); return () => clearTimeout(t); } return undefined; }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d && !d.loading) api('doc.oporde', {}, { quiet: true }).then((x) => { setOporde(x.orgs || {}); if (x.job?.bezig) setScoreJob(x.job); }).catch(() => {}); }, [d?.loading, d?.total, tool, org]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSel([]); setSoort(''); }, [org]); // eslint-disable-line react-hooks/exhaustive-deps
  const docs = useMemo(() => (d?.docs || []).filter((x) => !soort || x.type === soort), [d, soort]);
  const typesHier = useMemo(() => { const t = {}; (d?.docs || []).forEach((x) => { t[x.type] = (t[x.type] || 0) + 1; }); return Object.entries(t).sort((a, b) => b[1] - a[1]); }, [d]);
  useEffect(() => { if (soort && d && !typesHier.some(([t]) => t === soort)) setSoort(''); }, [typesHier]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Documentatie ophalen uit IT Glue..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><Msg kind="info">IT Glue is nog niet gekoppeld (app-beheerder: Instellingen &gt; IT Glue).</Msg></div>;
  const lees = (doc, bewerk = false) => openModal((close) => <DocVenster id={doc.id} bewerk={bewerk} close={close} />, { wide: true }).then((x) => { if (x) laad(); });
  const nieuw = async () => {
    const s = await openModal((close) => <SoortKiezen close={close} />);
    if (!s) return;
    const r = await openModal((close) => (s === 'werkinstructie' ? <Bewerken doc={null} org={org} orgs={d.orgs} close={close} />
      : <NieuwDocument org={org} orgs={d.orgs} close={close} />), s === 'werkinstructie' ? { wide: true } : { xl: true });
    if (r) laad();
  };
  const nieuwSoort = async (soortKeuze, label) => {
    const r = await openModal((close) => <NieuwDocument org={org} orgs={d.orgs} soort0={soortKeuze} titel0={`${label} ${org}`} close={close} />, { xl: true });
    if (r) laad();
  };
  // Nieuw document in een map van het klantdossier (v2.116.4): de map staat vast, de soort volgt uit de map
  const nieuwInMap = async (m) => {
    const soort0 = { netwerk: 'Netwerkdocumentatie', project: 'Opleverdocument', m365: 'Configuratie', werkplekken: 'Configuratie', backup: 'Configuratie',
      toegang: 'Configuratie', procedures: 'Handleiding' }[m.key] || 'Overig';
    const vast = m.key && MAPPEN.some(([k]) => k === m.key) ? null : { id: m.id, name: m.name };
    return openModal((close) => <NieuwDocument org={org} orgs={d.orgs} soort0={soort0} map0={vast ? '' : m.key} mapVast={vast} close={close} />, { xl: true });
  };
  const bulk = async (actie, ids = sel, namen = null) => {
    const titels = (namen || (d.docs || []).filter((x) => ids.includes(x.id)).map((x) => x.title)).map((x) => `- ${x}`).slice(0, 12).join('\n');
    const meer = ids.length > 12 ? `\n... en nog ${ids.length - 12}` : '';
    const ok = actie === 'verwijder'
      ? await askType(`${ids.length} document(en) definitief verwijderen uit IT Glue? Dit kan niet ongedaan worden gemaakt.\n\n${titels}${meer}`, 'VERWIJDER', 'Verwijderen')
      : await askType(`${ids.length} document(en) archiveren in IT Glue? Ze verdwijnen uit de lijsten maar blijven in IT Glue bewaard (terug te zetten in IT Glue).\n\n${titels}${meer}`, 'ARCHIVEER', 'Archiveren');
    if (!ok) return;
    const r = await act('doc.bulk', { ids, actie }, { msg: actie === 'verwijder' ? 'Verwijderen uit IT Glue...' : 'Archiveren in IT Glue...' });
    if (!r) return;
    const fout = r.results.filter((x) => !x.ok);
    if (r.ok) toast(`${r.ok} document(en) ${actie === 'verwijder' ? 'verwijderd' : 'gearchiveerd'}.`, 'g');
    if (fout.length) openModal((close) => <><h3>Niet alles is gelukt</h3>
      <div className="list" style={{ maxHeight: 320 }}>{fout.map((x) => <div key={x.id} className="li"><X size={14} color="var(--rd)" /><span className="m"><b>{x.title}</b><div className="hint" style={{ margin: 0 }}>{x.error}</div></span></div>)}</div>
      <div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div></>);
    setSel([]);
    laad();
    return true;
  };
  const exporteer = () => csv(`documentatie${org ? `-${org}` : ''}.csv`, [['Titel', 'Klant', 'Soort', 'Bijgewerkt', 'IT Glue'],
    ...docs.filter((x) => !sel.length || sel.includes(x.id)).map((x) => [x.title, x.org, x.type, datumNl(x.updated), x.url])]);
  const kaal = (t) => String(t || '').toLowerCase().replace(/[^a-z0-9]/g, '');   // 'apk' vindt ook 'A.P.K. de Polder'
  const orgs = d.orgs.filter((o) => !zoekOrg || o.name.toLowerCase().includes(zoekOrg.toLowerCase()) || kaal(o.name).includes(kaal(zoekOrg)));
  const tweeling = (d.orgs.find((o) => o.name === org) || {}).twins || [];
  const groepen = {};
  docs.forEach((x) => { (groepen[x.type] = groepen[x.type] || []).push(x); });
  const recentAantal = (d.docs || []).filter((x) => relatief(x.updated).d <= 30).length;
  const eigen = (d.types || []).filter((t) => /justdata beheer|m365 beheer/i.test(t.name)).reduce((a, t) => a + t.count, 0);
  return (
    <div className="klanten breed">
      <Hero icon={BookOpen} titel="Documentatie" sub={<>Uit IT Glue{d.loading ? ' · wordt geladen...' : ''}. Projectdocumentatie en kennis worden automatisch aangevuld.</>}
        acties={<><Btn v="p" icon={Plus} onClick={nieuw}>Nieuw document</Btn><Vernieuw onClick={() => laad()} /></>}>
        <Kpi icon={FileText} n={d.total ?? 0} l="documenten" k="c" />
        <Kpi icon={BriefcaseBusiness} n={d.orgs.length} l="klanten" k="b" />
        <Kpi icon={Layers} n={(d.types || []).length} l="soorten" k="p" />
        <Kpi icon={Lightbulb} n={eigen} l="van de app" s="werkinstructies, projecten, afvinklijsten" k="o" />
        {!org && !q && <Kpi icon={Clock} n={recentAantal} l="recent bijgewerkt" s="laatste 30 dagen" k="g" />}
      </Hero>
      <div className="dc-raster">
        <div className="card dc-klanten">
          <SearchBox value={zoekOrg} onChange={setZoekOrg} placeholder="Zoek klant..." />
          <OpOrdeAlle orgs={d.orgs.map((o) => o.name)} job={scoreJob} setJob={setScoreJob} klaar={setOporde} />
          <div className="list dc-klantlijst">
            <div className={`li dc-org${!org ? ' on' : ''}`} onClick={() => { setOrg(''); setQ(''); setTool('dossier'); }}>
              <span className="dc-org-ic"><Clock size={16} /></span><span className="m"><b>Recent bijgewerkt</b><div className="hint" style={{ margin: 0 }}>alle klanten</div></span></div>
            {orgs.map((o) => (
              <div key={o.name} className={`li dc-org${org === o.name ? ' on' : ''}`} onClick={() => { setOrg(o.name); setQ(''); setTool('dossier'); }}>
                <Avatar name={o.name} sq size={30} /><span className="m"><b>{o.name}</b><OpOrde s={oporde[o.name]} />{(o.twins || []).length > 0 && <div className="dc-dubbel">staat twee keer in IT Glue</div>}</span>{!d.loading && <span className="dc-tel">{o.count}</span>}</div>))}
          </div>
        </div>
        <div className="dc-rechts">
          <div className="rk-pills dt-tabs">
            {[['dossier', org ? ClipboardCheck : FileText, org ? 'Klantdossier' : 'Alle klanten'], ['verloopt', Clock, 'Verloopt binnenkort'], ['vraag', Lightbulb, 'Vraag de documentatie']]
              .map(([k, I, l]) => <button type="button" key={k} className={tool === k ? 'on' : ''} onClick={() => setTool(k)}><I size={13} />{l}</button>)}
          </div>
          {org && tweeling.length > 0 && (
            <div className="dc-dubbel-balk">
              <b>{org} staat meer dan eens in IT Glue.</b> Er is niets weg: de documenten kunnen bij de andere organisatie staan.
              {tweeling.map((t) => <Btn key={t.name} s onClick={() => { setOrg(t.name); setTool('dossier'); }}>Open {t.name} ({t.count} documenten)</Btn>)}
              <div className="hint" style={{ margin: 0 }}>Voeg de twee in IT Glue samen of zet de lege op inactief, zodat alles bij één organisatie staat.</div>
            </div>)}
          {tool === 'dossier' && org && <Dossier org={org} onLees={(x) => lees(x)} onNieuw={nieuwSoort} onBulk={bulk} Lezer={DocLezer} onNieuwInMap={nieuwInMap} />}
          {tool === 'verloopt' && <Verloopt org={org} />}
          {tool === 'vraag' && <Vraag org={org} onLees={(x) => lees(x)} />}
          {tool === 'dossier' && !org && <>
          {!org && <AutoAlle />}
          <div className="dc-zoek">
            <SearchBox value={q} onChange={setQ} placeholder={org ? `Zoek in de documentatie van ${org}...` : 'Zoek in alle documentatie...'} />
          </div>
          {typesHier.length > 1 && (
            <div className="rk-pills">
              <button type="button" className={!soort ? 'on' : ''} onClick={() => setSoort('')}>Alles <span>{(d.docs || []).length}</span></button>
              {typesHier.map(([t, n]) => { const { I, k } = soortVan(t); return (
                <button type="button" key={t} className={`k-${k}${soort === t ? ' on' : ''}`} onClick={() => setSoort(soort === t ? '' : t)}><I size={13} />{t} <span>{n}</span></button>); })}
            </div>)}
          <div className="dc-kop">
            <b>{org || (q ? 'Zoekresultaten' : 'Recent bijgewerkt')}</b>
            <span className="hint" style={{ margin: 0 }}>{docs.length} document(en)</span>
            <span style={{ flex: 1 }} />
            <AllesVink ids={docs.map((x) => x.id)} value={sel} onChange={setSel} />
            <Btn s icon={Download} onClick={exporteer} disabled={!docs.length}>CSV</Btn>
          </div>
          <BulkBalk n={sel.length} wis={() => setSel([])}>
            <Btn s icon={Archive} onClick={() => bulk('archiveer')}>Archiveren</Btn>
            <Btn s v="d" icon={Trash2} onClick={() => bulk('verwijder')}>Verwijderen</Btn>
            <Btn s icon={Download} onClick={exporteer}>CSV van selectie</Btn>
          </BulkBalk>
          {!docs.length ? <div className="dc-leeg"><BookOpen size={28} /><b>Geen documenten gevonden</b><span>{q ? 'Probeer andere zoekwoorden.' : 'Kies links een klant of zoek in alle documentatie.'}</span></div>
            : Object.entries(groepen).map(([type, lijst]) => { const { I, k } = soortVan(type); return (
              <div key={type} className="dc-groep">
                <div className={`dc-type k-${k}`}><span className="dc-type-ic"><I size={14} /></span>{type}<span className="dc-tel">{lijst.length}</span>
                  <span style={{ flex: 1 }} /><AllesVink ids={lijst.map((x) => x.id)} value={sel} onChange={setSel} label="Deze soort" /></div>
                {lijst.map((x) => { const r = relatief(x.updated); const aan = sel.includes(x.id); return (
                  <div key={x.id} className={`dc-rij k-${k}${aan ? ' gekozen' : ''}`} onClick={() => lees(x)}>
                    <input type="checkbox" checked={aan} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel(e.target.checked ? [...sel, x.id] : sel.filter((i) => i !== x.id))} />
                    <span className="dc-rij-ic"><I size={17} /></span>
                    <div className="dc-rij-m">
                      <div className="dc-rij-t">{x.title}{x.own && <Chip k="g">van de app</Chip>}</div>
                      <div className="dc-rij-s">{x.snippet || <i>geen tekst</i>}</div>
                      <div className="dc-rij-meta">{!org && <span className="dc-orgchip"><Avatar name={x.org} sq size={16} />{x.org}</span>}
                        {x.updated && <span title={datumNl(x.updated)}><i className={`dot ${r.k}`} />{r.t}</span>}</div>
                    </div>
                    <div className="dc-rij-act" onClick={(e) => e.stopPropagation()}>
                      <button type="button" title="Lezen" onClick={() => lees(x)}><Eye size={15} /></button>
                      <button type="button" title="Bewerken" onClick={() => lees(x, true)}><Pencil size={15} /></button>
                      {x.url && <button type="button" title="Openen in IT Glue" onClick={() => openUrl(x.url)}><ExternalLink size={15} /></button>}
                      <button type="button" title="Archiveren" onClick={() => bulk('archiveer', [x.id])}><Archive size={15} /></button>
                      <button type="button" className="weg" title="Verwijderen" onClick={() => bulk('verwijder', [x.id])}><Trash2 size={15} /></button>
                    </div>
                  </div>); })}
              </div>); })}
          </>}
        </div>
      </div>
    </div>);
}

// Op orde? (v2.116.1): hoeveel van de basisonderdelen (Microsoft 365, werkplekken, back-up, contacten, netwerk, toegang, afspraken) er zijn
function OpOrde({ s }) {
  if (!s) return <div className="dc-oporde">score nog niet berekend</div>;
  const k = s.score >= 80 ? 'g' : s.score >= 55 ? 'o' : 'r';
  const tip = s.missing.length ? `Ontbreekt: ${s.missing.join(', ')}` : 'Alle basisonderdelen aanwezig';
  return <div className={`dc-oporde k-${k}`} title={`${s.have} van ${s.total} basisonderdelen. ${tip}${s.stale ? `\n${s.stale} document(en) ouder dan een jaar` : ''}\nBerekend: ${s.at}`}>
    <span className="dc-score-bar"><span style={{ width: `${s.score}%` }} /></span>{s.score}% op orde</div>;
}

// Alle klanten doorrekenen (klantdossier per klant, op de achtergrond)
function OpOrdeAlle({ orgs, job, setJob, klaar }) {
  useEffect(() => {
    if (!job?.bezig) return undefined;
    const t = setTimeout(() => api('doc.oporde', {}, { quiet: true }).then((x) => { setJob(x.job); klaar(x.orgs || {}); }).catch(() => {}), 2500);
    return () => clearTimeout(t);
  }, [job]); // eslint-disable-line react-hooks/exhaustive-deps
  const start = async () => { const r = await act('doc.oporde.alle', { orgs }, { msg: 'Klantdossiers doorrekenen...' }); if (r) setJob(r); };
  return <button type="button" className="dc-alle" disabled={job?.bezig} onClick={start}
    title="Het klantdossier (score) van elke klant opnieuw berekenen uit IT Glue, Datto RMM en Autotask">
    <Gauge size={14} />{job?.bezig ? `Bezig: ${job.klaar} van ${job.totaal}...` : 'Score van alle klanten bijwerken'}</button>;
}

// Document lezen in het klantdossier (naast de lijst, niet als venster)
function DocLezer({ id, klaar }) {
  return <div className="dv-lezer-in"><DocVenster key={id} id={id} close={(x) => klaar(!!x)} /></div>;
}

function DocVenster({ id, close, bewerk: startBewerk }) {
  const [d, setD] = useState(null);
  const [bewerk, setBewerk] = useState(false);
  useEffect(() => { api('doc.lees', { id }, { quiet: true }).then((x) => { setD(x); if (startBewerk && x.fields) setBewerk(true); }).catch((e) => setD({ error: e.message })); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Document ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  if (bewerk) return <Bewerken doc={d} close={(x) => (x ? close(true) : setBewerk(false))} />;
  const actie = async (soort) => {
    const ok = soort === 'verwijder' ? await askType(`"${d.title}" verwijderen uit IT Glue? Dit kan niet ongedaan worden gemaakt.`, 'VERWIJDER', 'Verwijderen')
      : await askType(`"${d.title}" archiveren in IT Glue? Het verdwijnt uit de lijsten maar blijft in IT Glue bewaard.`, 'ARCHIVEER', 'Archiveren');
    if (!ok) return;
    const r = await act('doc.bulk', { ids: [d.id], actie: soort }, { msg: soort === 'verwijder' ? 'Verwijderen...' : 'Archiveren...' });
    if (!r) return;
    if (r.ok) { toast(soort === 'verwijder' ? 'Verwijderd uit IT Glue.' : 'Gearchiveerd in IT Glue.', 'g'); close(true); } else toast(`Niet gelukt: ${r.results[0]?.error || 'onbekende fout'}`, 'e');
  };
  const { I, k } = soortVan(d.type);
  return (
    <>
      <div className={`dc-vkop k-${k}`}><span className="dc-rij-ic"><I size={20} /></span>
        <div><h3 style={{ margin: 0 }}>{d.title}</h3><div className="hint" style={{ margin: 0 }}>{d.org} · {d.type}{d.updated ? ` · bijgewerkt ${datumNl(d.updated)}` : ''}</div></div></div>
      {d.meta?.length > 0 && <div className="dc-meta">{d.meta.map((m) => <Fragment key={m.label}><span>{m.label}</span><b>{m.value}</b></Fragment>)}</div>}
      <div className="dc-doc">
        {(d.sections || []).map((s, i) => (
          <section key={i}>{s.label && <h4 className="dc-label">{s.label}</h4>}<div dangerouslySetInnerHTML={{ __html: s.html }} /></section>))}
        {!(d.sections || []).length && !d.meta?.length && <p className="hint">Geen tekst gevonden; bekijk het document in IT Glue.</p>}
      </div>
      <div className="foot">
        <button className="btn" onClick={() => actie('verwijder')}><Trash2 size={14} /> Verwijderen</button>
        <button className="btn" onClick={() => actie('archiveer')}><Archive size={14} /> Archiveren</button>
        {d.url && <button className="btn" onClick={() => openUrl(d.url)}><ExternalLink size={14} /> Openen in IT Glue</button>}
        {d.fields && <button className="btn" onClick={() => setBewerk(true)}><Pencil size={14} /> Bewerken</button>}
        <button className="btn p" onClick={() => close()}>Sluiten</button>
      </div>
    </>);
}

function Bewerken({ doc, org, orgs, close }) {
  const nieuw = !doc;
  const [v, setV] = useState(doc ? { ...doc.fields } : { titel: '', 'vraag-of-probleem': '', oplossing: '', trefwoorden: '' });
  const [klant, setKlant] = useState(org || '');
  const lang = new Set([...LANG, ...(doc?.long || [])]);
  const label = (k) => doc?.labels?.[k] || LABEL[k] || k;
  const velden = Object.keys(v).filter((k) => nieuw || !doc.own || !['bijgewerkt', 'status', 'soort', 'project', 'medewerker'].includes(k));
  const werkinstructie = nieuw || /werkinstructie/i.test(doc?.type || '');
  const bewaar = async () => {
    const x = await act('doc.opslaan', { id: doc?.id, org: klant, fields: v }, { msg: werkinstructie ? 'Nalezen en opslaan in IT Glue...' : 'Opslaan in IT Glue...' });
    if (x) { toast(nieuw ? 'Werkinstructie nagelezen en opgeslagen in IT Glue.' : 'Opgeslagen in IT Glue.', 'g'); close(true); }
  };
  const titelVeld = Object.prototype.hasOwnProperty.call(v, 'titel') ? 'titel' : null;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} />{nieuw ? 'Nieuwe werkinstructie' : `Bewerken: ${doc.title}`}</h3>
      {!nieuw && <div className="hint" style={{ marginTop: 0 }}>{doc.org} · {doc.type}</div>}
      {nieuw && <>
        <label className="f">Klant (IT Glue-organisatie)</label>
        <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', minWidth: 300 }}>
          <option value="" disabled>Kies de klant</option>{(orgs || []).map((o) => <option key={o.name} value={o.name}>{o.name}</option>)}</select></>}
      {velden.map((k) => (
        <div key={k}><label className="f">{label(k)}</label>
          {lang.has(k) ? <textarea rows={k === 'inhoud' ? 14 : 6} value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
            : <input value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} />}</div>))}
      {doc?.docEdit && !doc.docEdit.content && <Msg kind="info">De inhoud van dit document pas je aan in IT Glue (er staan afbeeldingen of tabellen in, of het bestaat uit meer blokken). Hier wijzig je de titel.</Msg>}
      {doc?.locked?.length > 0 && <div className="hint"><Lock size={12} /> Niet hier te bewerken (gekoppelde items of afbeeldingen): {doc.locked.join(', ')}. Die blijven zoals ze zijn.</div>}
      <div className="hint">Opmaak: <b># </b>kop, <b>- </b>opsomming, <b>1. </b>genummerde stap.{werkinstructie ? ' Werkinstructies worden voor het opslaan nagelezen op inhoud, duidelijkheid en spelling.' : ''}</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={(titelVeld && !String(v.titel || '').trim()) || (nieuw && !klant)} onClick={bewaar}><Save size={14} /> Opslaan</button></div>
    </>);
}

// Projecten: stand van de projectdocumentatie en 'nu bijwerken'
export function ProjectDocumentatie({ projectId }) {
  const [s, setS] = useState(null);
  const laad = () => api('doc.project.stand', { projectId }, { quiet: true }).then(setS).catch(() => setS({}));
  useEffect(() => { laad(); }, [projectId]); // eslint-disable-line react-hooks/exhaustive-deps
  const nu = async () => {
    const x = await metOrganisatie('doc.project', { projectId }, { msg: 'Projectdocumentatie opbouwen in IT Glue (kan een minuut duren)...' });
    if (x) toast(`Projectdocumentatie bijgewerkt in IT Glue: ${x.docs.map((d) => d.soort).join(', ')}.`, 'g');
    laad();
  };
  if (!s) return null;
  return (
    <div className="pr-doc">
      <FolderOpen size={15} />
      <span>Projectdocumentatie in IT Glue: {s.at ? <>bijgewerkt {s.at.replace('T', ' ').slice(5)} ({s.by}) · {s.docs.join(', ')}</> : 'nog niet opgebouwd'}
        {s.planned && <> · <b>wordt binnen 5 minuten bijgewerkt</b></>}
        {s.error && !s.planned && <> · <b style={{ color: 'var(--rd)' }}>Bijwerken mislukt{s.errorAt ? ` (${s.errorAt.replace('T', ' ').slice(5)})` : ''}: {s.error}</b></>}</span>
      <Btn s icon={RefreshCw} onClick={nu}>Nu bijwerken</Btn>
    </div>);
}

// Nieuw document: eerst kiezen wat het is (werkinstructie of documentatie bij een klant)
function SoortKiezen({ close }) {
  const Kaart = ({ k, icon: I, titel, tekst, voorbeeld }) => (
    <div className="card tegelklik dc-keuze" onClick={() => close(k)}>
      <I size={22} /><div><b>{titel}</b><div className="hint" style={{ margin: '2px 0 0' }}>{tekst}</div><div className="hint" style={{ margin: '4px 0 0' }}><i>Bijvoorbeeld: {voorbeeld}</i></div></div>
    </div>);
  return (
    <>
      <h3>Wat wil je vastleggen?</h3>
      <div style={{ display: 'grid', gap: 10 }}>
        <Kaart k="document" icon={Network} titel="Documentatie bij een klant" tekst="Hoe het bij deze klant is ingericht: netwerk, een oplevering, configuratie of een handleiding. Snel in te vullen met een sjabloon; optioneel te koppelen aan een ticket of project."
          voorbeeld="netwerkdocumentatie na een oplevering, opleverdocument van een project, configuratie van de firewall" />
        <Kaart k="werkinstructie" icon={Lightbulb} titel="Werkinstructie (kennis)" tekst="Hoe je een probleem oplost of iets instelt, zodat een collega het de volgende keer zelf kan. Wordt eerst nagelezen en komt terug als oplossing bij vergelijkbare tickets."
          voorbeeld="Outlook start niet op: profiel herstellen" />
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

const SJABLOON = {
  Netwerkdocumentatie: `# Internetverbinding
- Provider en abonnement:
- Vast IP-adres:
# Router / firewall
- Merk en model:
- Beheeradres (intern):
- Firmwareversie:
# Netwerk
- LAN (IP-reeks, gateway, DHCP):
- VLAN's:
- Gastennetwerk:
# Wifi
- Netwerknamen (SSID):
- Access points (merk, aantal, locatie):
# Switches
- Merk/model en locatie:
# Servers, NAS en printers
-
# Bijzonderheden
- `,
  Opleverdocument: `# Wat is opgeleverd
-
# Wat is er ingericht
-
# Getest en akkoord
- Getest door / met:
- Akkoord van de klant:
# Openstaande punten
-
# Afspraken voor beheer
- `,
  Configuratie: `# Systeem
- Naam en functie:
- Locatie / adres:
# Instellingen
-
# Wijzigingen
- Datum en wat:`,
  Handleiding: `# Doel
Waarvoor is deze handleiding?
# Stappen
1.
2.
3.
# Als het niet lukt
- `,
  Procedure: '# Doel\n- \n# Proceseigenaar\n- \n# Wie doet wat\n- \n# Stappen\n1. \n2. \n3. \n# Vastleggen en controleren\n- \n# Als het anders loopt\n- \n# Versie en akkoord\n- ',
  Overig: '',
};

// Eenvoudige opmaak (# kop, - opsomming, 1. genummerd) als voorbeeld zoals het in IT Glue komt
function voorbeeldHtml(t) {
  const esc = (x) => x.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  let uit = ''; let lijst = null;
  (t || '').split('\n').forEach((r) => {
    const kop = r.match(/^(#{1,3})\s+(.*)/); const li = r.match(/^\s*(?:[-*]|(\d+)[.)])\s+(.*)/);
    if (lijst && !li) { uit += `</${lijst}>`; lijst = null; }
    if (kop) uit += `<h${kop[1].length + 1}>${esc(kop[2])}</h${kop[1].length + 1}>`;
    else if (li) { const s = li[1] ? 'ol' : 'ul'; if (lijst !== s) { if (lijst) uit += `</${lijst}>`; uit += `<${s}>`; lijst = s; } uit += `<li>${esc(li[2])}</li>`; }
    else if (r.trim()) uit += `<p>${esc(r)}</p>`;
  });
  return uit + (lijst ? `</${lijst}>` : '');
}

// Vaste mappen in IT Glue (v2.116, zelfde als h_itgluemap.MAPPEN)
const MAPPEN = [['m365', '1. Microsoft 365-omgeving'], ['werkplekken', '2. Werkplekken en servers'], ['backup', '3. Back-up en herstel'],
  ['contacten', '4. Contactpersonen en escalatie'], ['netwerk', '5. Netwerk'], ['toegang', '6. Beheeraccounts en toegang'], ['procedures', '7. Afspraken en procedures'],
  ['project', '8. Projectdocumentatie'], ['servicedesk', '9. Servicedesk']];
const SOORT_MAP = { Netwerkdocumentatie: 'netwerk', Opleverdocument: 'project', Configuratie: 'm365', Handleiding: 'procedures', Procedure: 'procedures', Overig: 'procedures' };
const mapVoor = (soort, titel = '') => {
  const t = titel.toLowerCase();
  if (/beheer.?account|toegang/.test(t)) return 'toegang';
  if (/afspra|procedure/.test(t)) return 'procedures';
  if (/netwerk/.test(t)) return 'netwerk';
  if (/werkplek|server/.test(t)) return 'werkplekken';
  if (/back-?up/.test(t)) return 'backup';
  if (/contactperso|escalat/.test(t)) return 'contacten';
  return SOORT_MAP[soort] || 'procedures';
};

function NieuwDocument({ org, orgs, close, soort0 = 'Netwerkdocumentatie', titel0 = '', map0 = '', mapVast = null }) {
  const [map, setMap] = useState(() => map0 || mapVoor(soort0, titel0));
  const [klant, setKlant] = useState(org || '');
  const [soort, setSoort] = useState(soort0);
  const [titel, setTitel] = useState(titel0 || (soort0 !== 'Overig' ? `${soort0}${org ? ` ${org}` : ''}` : ''));
  const [inhoud, setInhoud] = useState(SJABLOON[soort0] ?? '');
  const [koppel, setKoppel] = useState(null);
  const [kiezen, setKiezen] = useState(false);
  const [voorbeeld, setVoorbeeld] = useState(false);
  const [w, setW] = useState({});
  const [vrij, setVrij] = useState(!FORMULIEREN[soort0]);
  const formulier = !vrij && !!FORMULIEREN[soort];
  const stand = telIngevuld(soort, w);
  const html = formulier ? structHtml(soort, w) : '';
  useEffect(() => { api('tl.actief', {}, { quiet: true }).then((r) => { if (r.ticket) setKoppel(r.ticket); }).catch(() => {}); }, []);
  const kiesSoort = (s) => {
    const leeg = !inhoud.trim() || Object.values(SJABLOON).includes(inhoud);
    setSoort(s);
    setVrij(!FORMULIEREN[s]);
    const eigen = !!titel.trim() && !/^(Netwerkdocumentatie|Opleverdocument|Configuratie|Handleiding|Procedure)/.test(titel);   // zelf getypte titel telt mee voor de map
    if (!map0 && !mapVast) setMap(mapVoor(s, eigen ? titel : ''));
    if (leeg) setInhoud(SJABLOON[s]);
    if (!eigen) setTitel(s === 'Overig' ? '' : `${s}${klant ? ` ${klant}` : ''}`);
  };
  const opslaan = async () => {
    const r = await metOrganisatie('doc.nieuw', { org: klant, kind: soort, title: titel, content: formulier ? structTekst(soort, w) : inhoud, html: formulier ? html : undefined, link: koppel, folder: map, folderId: mapVast?.id, folderName: mapVast?.name }, { msg: 'Opslaan in IT Glue...' });
    if (r) {
      toast(`Opgeslagen in IT Glue bij ${r.org}${r.folder ? ` (map ${r.folder})` : ''}${r.note && !r.note.startsWith('niet') ? `; notitie op ${r.note}` : ''}.`, 'g');
      if (r.note?.startsWith('niet')) toast(`Notitie op het ticket/de taak ${r.note}.`, 'e');
      close(true);
    }
  };
  if (kiezen) return <TicketKiezen titel="Koppelen aan ticket of projecttaak" uitleg="Optioneel. Op het gekozen ticket of de projecttaak komt een notitie met een link naar dit document in IT Glue." close={(x) => { if (x) setKoppel(x); setKiezen(false); }} />;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Network size={18} />Documentatie vastleggen</h3>
      <div className="row">
        <div><label className="f">Klant (IT Glue-organisatie)</label>
          <select value={klant} onChange={(e) => setKlant(e.target.value)}><option value="" disabled>Kies de klant</option>{(orgs || []).map((o) => <option key={o.name} value={o.name}>{o.name}</option>)}</select></div>
        <div><label className="f">Soort</label>
          <select value={soort} onChange={(e) => kiesSoort(e.target.value)}>{Object.keys(SJABLOON).map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
        <div><label className="f">Map in IT Glue</label>
          {mapVast ? <input value={mapVast.name} disabled />
            : <select value={map} onChange={(e) => setMap(e.target.value)}>{MAPPEN.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>}</div>
      </div>
      <label className="f">Titel</label>
      <input value={titel} onChange={(e) => setTitel(e.target.value)} placeholder="bijv. Netwerkdocumentatie hoofdkantoor" style={{ width: '100%' }} />
      {formulier ? (
        <div className="df-raster">
          <div>
            <div className="df-voortgang"><span className="df-balk"><span style={{ width: `${stand.totaal ? (100 * stand.n) / stand.totaal : 0}%` }} /></span>
              <b>{stand.n} van {stand.totaal}</b> punten ingevuld. Vul in wat je weet; lege punten komen niet in het document.
              <button type="button" className="linkknop" onClick={() => { setInhoud(structTekst(soort, w) || SJABLOON[soort] || ''); setVrij(true); }}>Liever vrij schrijven</button></div>
            <DocFormulier soort={soort} w={w} setW={setW} klant={klant} />
            <div className="hint" style={{ marginTop: 6 }}><Lock size={12} /> Wachtwoorden niet hier, maar in IT Glue bij Passwords.</div>
          </div>
          <div className="df-voorbeeld">
            <div className="df-vb-label">Zo komt het in IT Glue</div>
            <div className="df-vb-doc">
              <div className="df-vb-kop"><b>{titel || 'Titel van het document'}</b><span>{soort}{klant ? ` · ${klant}` : ''} · {mapVast?.name || MAPPEN.find(([k]) => k === map)?.[1] || ''} · {new Date().toLocaleDateString('nl-NL')}</span></div>
              {html ? <div className="dc-doc df-vb-inhoud" dangerouslySetInnerHTML={{ __html: html }} /> : <p className="hint" style={{ padding: 12 }}>Begin links met invullen; hier zie je direct het resultaat.</p>}
            </div>
          </div>
        </div>
      ) : <>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }}>
          <label className="f">Inhoud</label>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {FORMULIEREN[soort] && <button type="button" className="linkknop" onClick={() => setVrij(false)}>Terug naar invulformulier</button>}
            <div className="tv-filter" style={{ marginBottom: 4 }}><button className={!voorbeeld ? 'on' : ''} onClick={() => setVoorbeeld(false)}>Schrijven</button><button className={voorbeeld ? 'on' : ''} onClick={() => setVoorbeeld(true)}>Voorbeeld</button></div>
          </div>
        </div>
        {voorbeeld ? <div className="dc-doc" style={{ minHeight: 260, maxHeight: 420, overflow: 'auto' }} dangerouslySetInnerHTML={{ __html: voorbeeldHtml(inhoud) || '<p class="hint">Nog leeg.</p>' }} />
          : <textarea rows={16} value={inhoud} onChange={(e) => setInhoud(e.target.value)} style={{ fontFamily: 'inherit' }} />}
        <div className="hint" style={{ marginTop: 2 }}>Opmaak: <b># </b>kop, <b>- </b>opsomming, <b>1. </b>genummerde stap. Niet ingevulde punten uit het sjabloon worden bij het opslaan weggelaten. Wachtwoorden niet hier, maar in IT Glue bij Passwords.</div>
      </>}
      <label className="f">Koppelen aan ticket of project (optioneel)</label>
      {koppel ? (
        <div className="btns" style={{ margin: 0, alignItems: 'center' }}>
          <Chip k="b">{koppel.soort === 'taak' ? <BriefcaseBusiness size={12} /> : <Ticket size={12} />} {koppel.soort === 'taak' ? `${koppel.title}${koppel.project ? ` · ${koppel.project}` : ''}` : `${koppel.number} ${koppel.title || ''}`}</Chip>
          <Btn s icon={X} onClick={() => setKoppel(null)}>Niet koppelen</Btn><Btn s onClick={() => setKiezen(true)}>Ander ticket of taak</Btn>
          <span className="hint" style={{ margin: 0 }}>Er komt een notitie met de link op dit ticket/deze taak.</span></div>
      ) : <div className="btns" style={{ margin: 0, alignItems: 'center' }}><Btn s icon={Link2} onClick={() => setKiezen(true)}>Ticket of projecttaak kiezen</Btn><span className="hint" style={{ margin: 0 }}>Mag je overslaan.</span></div>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!klant || !titel.trim() || (formulier ? !html : !inhoud.trim())} onClick={opslaan}><Save size={14} /> Opslaan in IT Glue</button></div>
    </>);
}

