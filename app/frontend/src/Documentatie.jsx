// Documentatie (startscherm): de documentatie uit IT Glue per klant zoeken en lezen. Werkinstructies, projectdocumentatie en
// afvinklijsten die de app zelf maakt zijn hier te bewerken, aan te maken en te verwijderen; overige documenten openen in IT Glue.
import { useEffect, useState } from 'react';
import { BookOpen, Building2, ExternalLink, FileText, FolderOpen, Pencil, Plus, RefreshCw, Save, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox } from './ui.jsx';

const LABEL = { titel: 'Titel', 'vraag-of-probleem': 'Vraag of probleem', oplossing: 'Oplossing', ticket: 'Ticket', trefwoorden: 'Trefwoorden',
  project: 'Project', soort: 'Soort', inhoud: 'Inhoud', bijgewerkt: 'Bijgewerkt', medewerker: 'Medewerker', status: 'Status', afvinklijst: 'Afvinklijst' };
const LANG = new Set(['vraag-of-probleem', 'oplossing', 'inhoud', 'afvinklijst']);
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });

export default function Documentatie() {
  const [d, setD] = useState(null);
  const [org, setOrg] = useState('');
  const [q, setQ] = useState('');
  const [zoekOrg, setZoekOrg] = useState('');
  const laad = (o = org, z = q) => api('doc.overzicht', { org: o, q: z }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, orgs: [], docs: [] }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setTimeout(() => laad(org, q), q ? 300 : 0); return () => clearTimeout(t); }, [org, q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d?.loading) { const t = setTimeout(() => laad(), 4000); return () => clearTimeout(t); } return undefined; }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Documentatie ophalen uit IT Glue..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><Msg kind="info">IT Glue is nog niet gekoppeld (app-beheerder: Servicedesk &gt; Instellingen).</Msg></div>;
  const lees = (doc) => openModal((close) => <DocVenster id={doc.id} close={close} />, { wide: true }).then((x) => { if (x) laad(); });
  const nieuw = async () => {
    const r = await openModal((close) => <Bewerken doc={null} org={org} orgs={d.orgs} close={close} />, { wide: true });
    if (r) laad();
  };
  const orgs = d.orgs.filter((o) => !zoekOrg || o.name.toLowerCase().includes(zoekOrg.toLowerCase()));
  const groepen = {};
  d.docs.forEach((x) => { (groepen[x.type] = groepen[x.type] || []).push(x); });
  return (
    <div className="klanten breed">
      <div className="headrow" style={{ marginBottom: 8 }}>
        <div className="m"><h2 style={{ margin: 0 }}>Documentatie</h2>
          <div className="hint" style={{ margin: 0 }}>Uit IT Glue · {d.total} document(en){d.loading ? ' · wordt geladen...' : ''}. Projectdocumentatie en kennis worden automatisch aangevuld.</div></div>
        <div className="btns"><Btn v="p" icon={Plus} onClick={nieuw}>Nieuwe werkinstructie</Btn><Btn icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Vernieuwen</Btn></div>
      </div>
      <div className="dc-raster">
        <div className="card" style={{ padding: 10 }}>
          <SearchBox value={zoekOrg} onChange={setZoekOrg} placeholder="Zoek klant..." />
          <div className="list" style={{ maxHeight: 'calc(100vh - 290px)', marginTop: 6 }}>
            {orgs.map((o) => (
              <div key={o.name} className={`li${org === o.name ? ' on' : ''}`} onClick={() => { setOrg(o.name); setQ(''); }}>
                <Building2 size={14} /><span className="m"><b>{o.name}</b></span><Chip k="mu">{o.count}</Chip></div>))}
          </div>
        </div>
        <div>
          <SearchBox value={q} onChange={setQ} placeholder={org ? `Zoek in de documentatie van ${org}...` : 'Zoek in alle documentatie...'} />
          {!org && !q ? <div className="hint" style={{ padding: 16 }}><BookOpen size={16} /> Kies links een klant of zoek in alle documentatie.</div>
            : !d.docs.length ? <div className="hint" style={{ padding: 16 }}>Geen documenten gevonden.</div>
              : Object.entries(groepen).map(([type, lijst]) => (
                <div key={type} style={{ marginTop: 12 }}>
                  <div className="dc-type">{/project/i.test(type) ? <FolderOpen size={15} /> : <FileText size={15} />}{type} <Chip k="mu">{lijst.length}</Chip></div>
                  {lijst.map((x) => (
                    <div key={x.id} className="sdq-rij" style={{ alignItems: 'center', cursor: 'pointer' }} onClick={() => lees(x)}>
                      <div className="sdq-hoofd"><div className="sdq-titel">{x.title} {x.own && <Chip k="g">beheerd door de app</Chip>}</div>
                        <div className="sdq-meta">{!org && <span>{x.org}</span>}{x.updated && <span>bijgewerkt {x.updated.split('-').reverse().join('-')}</span>}<span>{x.snippet}</span></div></div>
                      {x.url && <Btn s icon={ExternalLink} onClick={(e) => { e.stopPropagation(); openUrl(x.url); }} title="Openen in IT Glue" />}
                    </div>))}
                </div>))}
        </div>
      </div>
    </div>);
}

function DocVenster({ id, close }) {
  const [d, setD] = useState(null);
  const [bewerk, setBewerk] = useState(false);
  useEffect(() => { api('doc.lees', { id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, [id]);
  if (!d) return <Loading text="Document ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  if (bewerk) return <Bewerken doc={d} close={close} />;
  const weg = async () => {
    if (!await ask(`"${d.title}" verwijderen uit IT Glue? Dit kan niet ongedaan worden gemaakt.`, 'Verwijderen')) return;
    if (await act('doc.verwijder', { id: d.id }, { msg: 'Verwijderen...' })) { toast('Verwijderd uit IT Glue.', 'g'); close(true); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />{d.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{d.org} · {d.type}{d.updated ? ` · bijgewerkt ${d.updated.split('-').reverse().join('-')}` : ''}</div>
      {d.fields ? Object.entries(d.fields).filter(([k]) => k !== 'titel').map(([k, v]) => v && (
        <div key={k} style={{ marginTop: 8 }}><div className="hint" style={{ margin: 0 }}>{LABEL[k] || k}</div>
          <div style={{ whiteSpace: 'pre-wrap', fontSize: 13.5 }}>{v}</div></div>))
        : <div style={{ whiteSpace: 'pre-wrap', fontSize: 13.5, maxHeight: 460, overflow: 'auto', background: 'var(--bg)', padding: 10, borderRadius: 8, marginTop: 8 }}>{d.text || 'Geen tekst (bekijk het document in IT Glue).'}</div>}
      {!d.own && <div className="hint">Dit document is niet door de app gemaakt; bewerk het in IT Glue.</div>}
      <div className="foot">
        {d.own && <button className="btn" onClick={weg}><Trash2 size={14} /> Verwijderen</button>}
        {d.url && <button className="btn" onClick={() => openUrl(d.url)}><ExternalLink size={14} /> Openen in IT Glue</button>}
        {d.own && <button className="btn" onClick={() => setBewerk(true)}><Pencil size={14} /> Bewerken</button>}
        <button className="btn p" onClick={() => close()}>Sluiten</button>
      </div>
    </>);
}

function Bewerken({ doc, org, orgs, close }) {
  const nieuw = !doc;
  const [v, setV] = useState(doc ? { ...doc.fields } : { titel: '', 'vraag-of-probleem': '', oplossing: '', trefwoorden: '' });
  const [klant, setKlant] = useState(org || '');
  const velden = Object.keys(v).filter((k) => !['bijgewerkt', 'status', 'soort', 'project', 'medewerker'].includes(k) || nieuw);
  const bewaar = async () => {
    const x = await act('doc.opslaan', { id: doc?.id, org: klant, fields: v }, { msg: nieuw ? 'Nalezen en opslaan in IT Glue...' : 'Opslaan in IT Glue...' });
    if (x) { toast(nieuw ? 'Werkinstructie nagelezen en opgeslagen in IT Glue.' : 'Opgeslagen in IT Glue.', 'g'); close(true); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} />{nieuw ? 'Nieuwe werkinstructie' : `Bewerken: ${doc.title}`}</h3>
      {nieuw && <>
        <label className="f">Klant (IT Glue-organisatie)</label>
        <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', minWidth: 300 }}>
          <option value="" disabled>Kies de klant</option>{(orgs || []).map((o) => <option key={o.name} value={o.name}>{o.name}</option>)}</select></>}
      {velden.map((k) => (
        <div key={k}><label className="f">{LABEL[k] || k}</label>
          {LANG.has(k) ? <textarea rows={k === 'inhoud' ? 14 : 6} value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
            : <input value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} />}</div>))}
      <div className="hint">Werkinstructies worden voor het opslaan nagelezen op inhoud, duidelijkheid en spelling; alleen een echte oplossing gaat naar IT Glue.</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!String(v.titel || '').trim() || (nieuw && !klant)} onClick={bewaar}><Save size={14} /> Opslaan</button></div>
    </>);
}

// Projecten: stand van de projectdocumentatie en 'nu bijwerken'
export function ProjectDocumentatie({ projectId }) {
  const [s, setS] = useState(null);
  const laad = () => api('doc.project.stand', { projectId }, { quiet: true }).then(setS).catch(() => setS({}));
  useEffect(() => { laad(); }, [projectId]); // eslint-disable-line react-hooks/exhaustive-deps
  const nu = async () => {
    const x = await act('doc.project', { projectId }, { msg: 'Projectdocumentatie opbouwen in IT Glue (kan een minuut duren)...' });
    if (x) { toast(`Projectdocumentatie bijgewerkt in IT Glue: ${x.docs.map((d) => d.soort).join(', ')}.`, 'g'); laad(); }
  };
  if (!s) return null;
  return (
    <div className="pr-doc">
      <FolderOpen size={15} />
      <span>Projectdocumentatie in IT Glue: {s.at ? <>bijgewerkt {s.at.replace('T', ' ').slice(5)} ({s.by}) · {s.docs.join(', ')}</> : 'nog niet opgebouwd'}
        {s.planned && <> · <b>wordt binnen 5 minuten bijgewerkt</b></>}</span>
      <Btn s icon={RefreshCw} onClick={nu}>Nu bijwerken</Btn>
    </div>);
}
