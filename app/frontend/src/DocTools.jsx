// IT Glue-tools in Documentatie (v2.112; backend h_docitglue):
// Klantdossier (dekking, verouderd, dubbel, vergelijking met Datto RMM en Autotask), automatische documenten uit de app,
// Verloopt binnenkort (IT Glue expirations, direct een ticket) en Vraag de documentatie (AI met bronnen).
import { useEffect, useState } from 'react';
import { AlertTriangle, Archive, Pencil, ChevronDown, ChevronLeft, ChevronRight, FilePlus2, Folder, FolderOpen, FolderPlus, FolderTree, CalendarClock, CheckCircle2, Copy, ExternalLink, FileText, Gauge, MessageSquareText, RefreshCw, Search, Sparkles, Ticket, Trash2, Wand2, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, askType, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading } from './ui.jsx';
import { openTicket } from './store.jsx';

const open = (url) => url && act('open.url', { url }, { nobusy: true, quiet: true });
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');
const kleur = (s) => (s >= 80 ? 'g' : s >= 55 ? 'o' : 'r');

// ---------------------------------------------------------------- Documenten per map (v2.116.4): alles direct in de app
// Links de mappen (de 9 vaste mappen van elke klant, overige mappen, zonder map en overige documentatie), in het midden de documenten
// van de gekozen map, rechts het document zelf, netjes opgemaakt. Zoeken gaat door alle mappen heen.
function MapRij({ m, diepte = 0, kies, gekozen, beheer }) {
  const [open, setOpen] = useState(diepte === 0 && m.children?.some((x) => x.id === gekozen));
  const kinderen = m.children || [];
  const vink = beheer && m.id && !m.key;   // vaste mappen van de app (1 t/m 9) en 'Zonder map' niet
  return (
    <>
      <button type="button" className={`dv-map${gekozen === (m.id || m.key) ? ' on' : ''}${m.present === false ? ' leeg' : ''}${vink && beheer.sel.includes(m.id) ? ' gekozen' : ''}`} style={{ paddingLeft: 10 + diepte * 16 }} onClick={() => { kies(m); if (kinderen.length) setOpen(true); }}>
        {beheer && (vink ? <input type="checkbox" checked={beheer.sel.includes(m.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => beheer.setSel(e.target.checked ? [...beheer.sel, m.id] : beheer.sel.filter((i) => i !== m.id))} title="Kiezen om te hernoemen of te verwijderen" />
          : <span className="dv-vink-leeg" title={m.key ? 'Vaste map van de app: niet te hernoemen of te verwijderen' : ''} />)}
        {kinderen.length > 0 ? <span className="dv-pijl" onClick={(e) => { e.stopPropagation(); setOpen(!open); }}>{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</span> : <span className="dv-pijl" />}
        {gekozen === (m.id || m.key) ? <FolderOpen size={16} /> : <Folder size={16} />}
        <span className="dv-map-n">{m.name}</span>
        <span className="dv-tel">{m.present === false ? 'nog niet aangemaakt' : m.count}</span>
      </button>
      {open && kinderen.map((k) => <MapRij key={k.id} m={k} diepte={diepte + 1} kies={kies} gekozen={gekozen} beheer={beheer} />)}
    </>);
}

function Verkenner({ org, Lezer, vers, onNieuwInMap, onBulk }) {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState([]);
  const [map, setMap] = useState(null);
  const [doc, setDoc] = useState(null);
  const [q, setQ] = useState('');
  const [beheer, setBeheer] = useState(false);
  const [mapSel, setMapSel] = useState([]);
  const laad = (fresh = false) => api('doc.klant', { org, fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { setD(null); setMap(null); setDoc(null); setQ(''); setSel([]); setMapSel([]); setBeheer(false); laad(); }, [org]);
  useEffect(() => { setSel([]); }, [map]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (vers) laad(true); }, [vers]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d?.assetsLoading) { const t = setTimeout(() => laad(), 5000); return () => clearTimeout(t); } return undefined; }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="dv"><Loading text={`Mappen en documenten van ${org} ophalen...`} /></div>;
  if (d.error && !d.folders) return <Msg kind="warn">{d.error}</Msg>;
  const plat = (m) => [...m.docs.map((x) => ({ ...x, map: m.name })), ...(m.children || []).flatMap(plat)];
  const extra = [
    ...(d.loose.length ? [{ key: 'los', id: null, name: 'Zonder map', docs: d.loose, children: [], count: d.loose.length }] : []),
    ...(d.assets.length ? [{ key: 'assets', id: null, name: 'Overige documentatie', docs: d.assets, children: [], count: d.assets.length }] : []),
  ];
  const alleMappen = [...d.folders, ...extra];
  const alleDocs = alleMappen.flatMap(plat);
  const huidig = map && alleMappen.flatMap(function v(m) { return [m, ...(m.children || []).flatMap(v)]; }).find((m) => (m.id || m.key) === map);
  const ql = q.trim().toLowerCase();
  const lijst = ql ? alleDocs.filter((x) => `${x.title} ${x.snippet} ${x.type}`.toLowerCase().includes(ql))
    : huidig ? [...huidig.docs.map((x) => ({ ...x, map: huidig.name })), ...(huidig.children || []).flatMap(plat)] : [];
  const ontbreekt = d.folders.filter((f) => f.key && !f.present).length;
  const weg = async (actie, ids) => { if (await onBulk(actie, ids, alleDocs.filter((x) => ids.includes(x.id)).map((x) => x.title))) { setSel([]); if (ids.includes(doc)) setDoc(null); laad(true); } };
  const alleMapKnopen = d.folders.flatMap(function v(m) { return [m, ...(m.children || []).flatMap(v)]; });
  const uitkomst = (r, wat) => { if (!r) return; const n = (r.made || r.done || []).length; if (n) toast(`${n} map${n === 1 ? '' : 'pen'} ${wat}.`, 'g'); if (r.errors?.length) toast(r.errors.join(' · '), 'r'); };
  const nieuweMap = async () => {
    const ouder = huidig && huidig.id ? huidig : null;
    const namen = await openModal((close) => <NieuweMap ouder={ouder} close={close} />);
    if (!namen?.length) return;
    const r = await act('doc.map.nieuw', { org, names: namen, parent: ouder?.id || null }, { msg: 'Map aanmaken in IT Glue...' });
    uitkomst(r, 'aangemaakt'); if (r) laad(true);
  };
  const hernoem = async () => {
    const mappen = alleMapKnopen.filter((m) => mapSel.includes(m.id));
    const items = await openModal((close) => <Hernoemen mappen={mappen} close={close} />, { wide: true });
    if (!items?.length) return;
    const r = await act('doc.map.hernoem', { org, items }, { msg: 'Hernoemen in IT Glue...' });
    uitkomst(r, 'hernoemd'); if (r) { setMapSel([]); laad(true); }
  };
  const mapWeg = async () => {
    const namen = alleMapKnopen.filter((m) => mapSel.includes(m.id)).map((m) => m.name);
    let r = await act('doc.map.weg', { org, ids: mapSel }, { msg: 'Controleren...' });
    if (r?.needForce) {
      if (!await askType(`In ${namen.length === 1 ? `de map '${namen[0]}'` : `deze ${namen.length} mappen`} (met submappen, ${r.folders} in totaal) staan ${r.documents} document${r.documents === 1 ? '' : 'en'}. Die worden in IT Glue mee verwijderd. Typ VERWIJDER om door te gaan.`, 'VERWIJDER', 'Verwijderen')) return;
      r = await act('doc.map.weg', { org, ids: mapSel, force: true }, { msg: 'Mappen verwijderen in IT Glue...' });
    } else if (r && !(r.done || []).length && !(r.errors || []).length) return;
    uitkomst(r, 'verwijderd'); if (r) { setMapSel([]); if (mapSel.includes(map)) setMap(null); laad(true); }
  };
  const mapWegVraag = async () => {
    const namen = alleMapKnopen.filter((m) => mapSel.includes(m.id)).map((m) => m.name);
    if (await askType(`${namen.length === 1 ? `Map '${namen[0]}'` : `${namen.length} mappen (${namen.slice(0, 5).join(', ')}${namen.length > 5 ? ', ...' : ''})`} met hun submappen verwijderen uit IT Glue? Dit kan niet ongedaan worden gemaakt. Typ VERWIJDER.`, 'VERWIJDER', 'Verwijderen')) await mapWeg();
  };
  const aanmaken = async () => {
    const r = await act('doc.structuur', { org, apply: true }, { msg: 'Mappen aanmaken in IT Glue...' });
    if (r) { toast(r.done?.length ? `Mappen bij ${org}: ${r.done.join('; ')}.` : 'De mappenstructuur was al compleet.', 'g'); laad(true); }
  };
  return (
    <div className="dv">
      <div className="dv-kop">
        <FolderTree size={16} /><b>Documentatie</b><span className="hint" style={{ margin: 0 }}>{alleDocs.length} document{alleDocs.length === 1 ? '' : 'en'} · stand {d.at}{d.assetsLoading ? ' · overige documentatie wordt nog geladen' : ''}</span>
        <span style={{ flex: 1 }} />
        <div className="dv-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in de documentatie van deze klant..." /></div>
        {onNieuwInMap && <Btn s v="p" icon={FilePlus2} disabled={!huidig || huidig.key === 'assets' || huidig.key === 'los' || huidig.present === false}
          title={!huidig ? 'Kies eerst links de map waar het document in komt' : huidig.present === false ? 'Deze map bestaat nog niet in IT Glue: maak de mappen eerst aan' : `Nieuw document in ${huidig.name}`}
          onClick={async () => { const r = await onNieuwInMap(huidig); if (r) laad(true); }}>Nieuw document{huidig && huidig.id ? ` in ${huidig.name.replace(/^\d+\.\s*/, '')}` : ''}</Btn>}
        {d.supported && <Btn s icon={FolderTree} v={beheer ? 'p' : undefined} onClick={() => { setBeheer(!beheer); setMapSel([]); }} title="Mappen toevoegen, hernoemen of verwijderen (ook meerdere tegelijk)">{beheer ? 'Klaar met mappen' : 'Mappen beheren'}</Btn>}
        {d.supported && ontbreekt > 0 && <Btn s icon={FolderPlus} onClick={aanmaken} title="De vaste mappen die nog ontbreken aanmaken in IT Glue">{ontbreekt} map{ontbreekt === 1 ? '' : 'pen'} aanmaken</Btn>}
      </div>
      {!d.supported && d.error && <div className="hint" style={{ margin: '0 0 6px' }}>{d.error}</div>}
      <div className={`dv-raster${doc ? ' met-doc' : ''}`}>
        <div className="dv-mappen">
          {beheer && <div className="dv-mapbeheer">
            <Btn s v="p" icon={FolderPlus} onClick={nieuweMap} title={huidig?.id ? `Nieuwe map in ${huidig.name}` : 'Nieuwe map bovenaan (kies eerst een map om er een submap in te maken)'}>{huidig?.id ? 'Submap' : 'Nieuwe map'}</Btn>
            <Btn s icon={Pencil} disabled={!mapSel.length} onClick={hernoem}>Hernoemen{mapSel.length ? ` (${mapSel.length})` : ''}</Btn>
            <Btn s v="d" icon={Trash2} disabled={!mapSel.length} onClick={mapWegVraag}>Verwijderen{mapSel.length ? ` (${mapSel.length})` : ''}</Btn>
            {(() => { const ids = alleMapKnopen.filter((m) => m.id && !m.key).map((m) => m.id); return ids.length > 0 && <AllesVink ids={ids} value={mapSel} onChange={setMapSel} label="Alle mappen" />; })()}
            <span className="hint" style={{ margin: 0 }}>De vaste mappen 1 t/m 9 blijven altijd staan.</span>
          </div>}
          {d.folders.map((m) => <MapRij key={m.id || m.key} m={m} kies={(x) => { setMap(x.id || x.key); setDoc(null); setQ(''); }} gekozen={ql ? null : map} beheer={beheer ? { sel: mapSel, setSel: setMapSel } : null} />)}
          {extra.length > 0 && <div className="dv-scheid" />}
          {extra.map((m) => <MapRij key={m.key} m={m} kies={(x) => { setMap(x.key); setDoc(null); setQ(''); }} gekozen={ql ? null : map} />)}
        </div>
        {!doc && <div className="dv-docs">
          {!ql && !huidig ? <div className="dv-leeg"><FolderOpen size={26} /><b>Kies een map</b><span>De documenten verschijnen hier; klik een document om het te lezen.</span></div>
            : !lijst.length ? <div className="dv-leeg"><FileText size={26} /><b>{ql ? 'Niets gevonden' : 'Deze map is leeg'}</b><span>{ql ? 'Probeer andere woorden.' : 'Wat de app vastlegt komt hier vanzelf terecht.'}</span></div>
              : <><div className="dv-sub">{ql ? `${lijst.length} treffer${lijst.length === 1 ? '' : 's'} in alle mappen` : `${lijst.length} document${lijst.length === 1 ? '' : 'en'}`}
                  {onBulk && <span className="dv-sub-r"><AllesVink ids={lijst.map((x) => x.id)} value={sel} onChange={setSel} /></span>}</div>
                {onBulk && sel.length > 0 && <div className="dv-bulk"><b>{sel.length} gekozen</b>
                  <Btn s icon={Archive} onClick={() => weg('archiveer', sel)}>Archiveren</Btn>
                  <Btn s v="d" icon={Trash2} onClick={() => weg('verwijder', sel)}>Verwijderen</Btn>
                  <button type="button" className="linkknop" onClick={() => setSel([])}>Selectie opheffen</button></div>}
                {lijst.map((x) => (
                  <div key={x.id} role="button" tabIndex={0} className={`dv-doc${doc === x.id ? ' on' : ''}${sel.includes(x.id) ? ' gekozen' : ''}`} onClick={() => setDoc(x.id)} onKeyDown={(e) => { if (e.key === 'Enter') setDoc(x.id); }}>
                    {onBulk && <input type="checkbox" checked={sel.includes(x.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel(e.target.checked ? [...sel, x.id] : sel.filter((i) => i !== x.id))} />}
                    <FileText size={16} />
                    <span className="dv-doc-m"><b>{x.title}{x.own && <Chip k="g">van de app</Chip>}</b>
                      <span className="dv-doc-s">{(ql || x.map !== huidig?.name) && x.map ? `${x.map} · ` : ''}{x.type && x.type !== 'Document' ? `${x.type} · ` : ''}{x.updated ? `bijgewerkt ${datum(x.updated)}` : ''}</span>
                      {x.snippet && <span className="dv-doc-t">{x.snippet}</span>}</span>
                    {onBulk && <span className="dv-doc-act" onClick={(e) => e.stopPropagation()}>
                      <button type="button" title="Archiveren (blijft bewaard in IT Glue)" onClick={() => weg('archiveer', [x.id])}><Archive size={15} /></button>
                      <button type="button" className="rood" title="Verwijderen" onClick={() => weg('verwijder', [x.id])}><Trash2 size={15} /></button></span>}
                  </div>))}</>}
        </div>}
        {doc && <div className="dv-lezer">
          <button type="button" className="linkknop dv-terug" onClick={() => setDoc(null)}><ChevronLeft size={14} /> Terug naar {ql ? 'de zoekresultaten' : huidig ? huidig.name : 'de lijst'}</button>
          <Lezer id={doc} klaar={(gewijzigd) => { setDoc(null); if (gewijzigd) laad(true); }} /></div>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- Klantdossier
function NieuweMap({ ouder, close }) {
  const [t, setT] = useState('');
  const namen = t.split('\n').map((x) => x.trim()).filter(Boolean);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FolderPlus size={18} />{ouder ? `Submap in ${ouder.name}` : 'Nieuwe map'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Eén naam per regel; meerdere regels = meerdere mappen tegelijk. {ouder ? '' : 'Kies eerst links een map als de nieuwe map daarin moet komen.'}</div>
      <textarea autoFocus rows={4} value={t} onChange={(e) => setT(e.target.value)} placeholder={'bijv. Leveranciers\nContracten'} style={{ width: '100%' }} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!namen.length} onClick={() => close(namen)}>{namen.length > 1 ? `${namen.length} mappen aanmaken` : 'Aanmaken'}</button></div>
    </>);
}

function Hernoemen({ mappen, close }) {
  const [namen, setNamen] = useState(() => Object.fromEntries(mappen.map((m) => [m.id, m.name])));
  const [zoek, setZoek] = useState('');
  const [door, setDoor] = useState('');
  const vervang = () => { if (zoek) setNamen((o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v.split(zoek).join(door)]))); };
  const gewijzigd = mappen.filter((m) => (namen[m.id] || '').trim() && namen[m.id].trim() !== m.name);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} />{mappen.length === 1 ? 'Map hernoemen' : `${mappen.length} mappen hernoemen`}</h3>
      {mappen.length > 1 && <div className="row" style={{ gap: 8, alignItems: 'flex-end', flexWrap: 'wrap', marginBottom: 8 }}>
        <div><label className="f">Zoeken naar</label><input value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="bijv. (e.g." /></div>
        <div><label className="f">Vervangen door</label><input value={door} onChange={(e) => setDoor(e.target.value)} placeholder="leeg = weghalen" /></div>
        <Btn s onClick={vervang} disabled={!zoek}>In alle namen vervangen</Btn></div>}
      <div className="dv-hernoem">{mappen.map((m) => (
        <div key={m.id} className="row" style={{ gap: 8, alignItems: 'center' }}>
          <span className="hint" style={{ margin: 0, width: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={m.name}>{m.name}</span>
          <input value={namen[m.id] || ''} onChange={(e) => setNamen({ ...namen, [m.id]: e.target.value })} style={{ flex: 1 }} autoFocus={mappen.length === 1} /></div>))}</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!gewijzigd.length} onClick={() => close(gewijzigd.map((m) => ({ id: m.id, name: namen[m.id].trim() })))}>{gewijzigd.length > 1 ? `${gewijzigd.length} mappen hernoemen` : 'Hernoemen'}</button></div>
    </>);
}

export function Dossier({ org, onLees, onNieuw, onBulk, Lezer, onNieuwInMap }) {
  const [vers, setVers] = useState(0);
  const [d, setD] = useState(null);
  const [selC, setSelC] = useState([]);
  const [selO, setSelO] = useState([]);
  const laad = (fresh = false) => api('doc.dossier', { org, fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { setD(null); setSelC([]); setSelO([]); laad(); }, [org]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || d.error) return (
    <div className="dt">
      <div className="dt-kop"><div className="dt-score"><b>…</b><span>score</span></div>
        <div style={{ flex: 1, minWidth: 220 }}><b>Klantdossier {org}</b><div className="hint" style={{ margin: 0 }}>{d?.error || 'Score en vergelijking met Datto RMM en Autotask worden berekend...'}</div></div></div>
      <Verkenner org={org} Lezer={Lezer} onNieuwInMap={onNieuwInMap} onBulk={onBulk} />
    </div>);
  const auto = async (kinds) => {
    const r = await act('doc.auto', { org, kinds }, { msg: 'Documenten opbouwen uit de app en vastleggen in IT Glue...' });
    if (!r) return;
    if (r.done.length) toast(`Bijgewerkt in IT Glue: ${r.done.map((x) => x.title.split(' - ')[0]).join(', ')}.`, 'g');
    r.errors.forEach((x) => toast(`${x.title}: ${x.error}`, 'e'));
    laad(true);
    setVers((x) => x + 1);
  };
  const archiveerConfig = async () => {
    const namen = d.orphans.filter((x) => selC.includes(x.id)).map((x) => `- ${x.name}`).join('\n');
    if (!await askType(`${selC.length} configuratie(s) archiveren in IT Glue? Ze staan niet (meer) in Datto RMM. Terug te zetten in IT Glue.\n\n${namen}`, 'ARCHIVEER', 'Archiveren')) return;
    const r = await act('doc.config.archiveer', { ids: selC }, { msg: 'Archiveren in IT Glue...' });
    if (r) { toast(`${r.ok} configuratie(s) gearchiveerd.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); setSelC([]); laad(true); }
  };
  const archiveerOud = async () => { if (await onBulk('archiveer', selO)) { setSelO([]); laad(true); } };
  const autoKinds = d.basis.filter((x) => x.auto).map((x) => x.auto);
  const t = d.counts;
  return (
    <div className="dt">
      <div className="dt-kop">
        <div className={`dt-score k-${kleur(d.score)}`}><b>{d.score}</b><span>score</span></div>
        <div style={{ flex: 1, minWidth: 220 }}>
          <b>Klantdossier {d.org}</b>
          <div className="hint" style={{ margin: 0 }}>Dekking van de basisdocumentatie, actualiteit en de vergelijking met Datto RMM en Autotask{d.company ? ` (bedrijf ${d.company.name})` : ' (geen Autotask-bedrijf met deze naam)'}. Stand {d.at}.</div>
        </div>
        <div className="btns" style={{ margin: 0 }}>
          <Btn s v="p" icon={Wand2} onClick={() => auto(autoKinds)} title="Alle mappen volledig uitschrijven uit de app: Microsoft 365, werkplekken en servers, back-up, contactpersonen, netwerk, beheeraccounts, afspraken en servicedesk">Automatische documenten {d.autoDocs.length ? 'bijwerken' : 'maken'}</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); setVers((x) => x + 1); }}>Vernieuwen</Btn></div>
      </div>
      <Verkenner org={org} Lezer={Lezer} vers={vers} onNieuwInMap={onNieuwInMap} onBulk={onBulk} />
      <div className="dt-tellers">
        {[['Configuraties', t.configurations], ['Documenten', t.documents], ['Flexible assets', t.flexibleAssets], ['Contactpersonen', t.contacts], ['Locaties', t.locations], ['Domeinen', t.domains], ['Wachtwoorden', t.passwords]]
          .map(([l, n]) => <div key={l} className="dt-teller"><b>{n ?? '?'}</b><span>{l}</span></div>)}
      </div>

      <h4 className="dt-h"><CheckCircle2 size={15} /> Basisdocumentatie</h4>
      <div className="dt-basis">{d.basis.map((x) => (
        <div key={x.key} className={`dt-b${x.present ? ' ok' : ''}`}>
          {x.present ? <CheckCircle2 size={16} color="var(--gr)" /> : <XCircle size={16} color="var(--rd)" />}
          <div className="dt-b-m"><b>{x.label}</b>
            <span className="hint" style={{ margin: 0 }}>{x.autoDoc ? 'automatisch document aanwezig' : x.docs.length ? x.docs.map((y) => y.title).join(', ') : x.present ? 'gevonden in IT Glue' : 'ontbreekt'}</span></div>
          {x.docs[0] && <button type="button" className="linkknop" onClick={() => onLees(x.docs[0])}>Lezen</button>}
          {x.auto ? <Btn s v={x.present ? '' : 'p'} icon={Wand2} onClick={() => auto([x.auto])}>{x.autoDoc ? 'Bijwerken' : 'Uit de app'}</Btn>
            : !x.present && <Btn s icon={FileText} onClick={() => onNieuw(x.template, x.label)}>Maken</Btn>}
        </div>))}</div>


      <h4 className="dt-h"><AlertTriangle size={15} /> Vergelijking met de app</h4>
      <div className="dt-twee">
        <div className="dt-blok">
          <b>In Datto RMM, niet in IT Glue ({d.rmm.missing.length} van {d.rmm.count})</b>
          {d.rmm.error && <div className="hint">Datto RMM: {d.rmm.error}</div>}
          {d.rmm.missing.length ? <div className="dt-lijst">{d.rmm.missing.map((x) => <div key={x.name}><b>{x.name}</b> <span className="hint" style={{ margin: 0 }}>{x.os} {x.lastSeen && `· ${x.lastSeen}`}</span></div>)}</div>
            : <div className="hint">{d.rmm.count ? 'Alle apparaten staan in IT Glue.' : 'Geen Datto RMM-apparaten gevonden voor deze klant.'}</div>}
          {d.rmm.missing.length > 0 && <div className="hint">Tip: 'Werkplekken en servers' uit de app legt ze allemaal vast in één document.</div>}
        </div>
        <div className="dt-blok">
          <b>In IT Glue, niet (meer) in Datto RMM ({d.orphans.length})</b>
          {d.orphans.length ? <>
            <div className="btns" style={{ margin: '4px 0' }}><AllesVink ids={d.orphans.map((x) => x.id)} value={selC} onChange={setSelC} />
              {selC.length > 0 && <Btn s icon={Archive} onClick={archiveerConfig}>{selC.length} archiveren</Btn>}</div>
            <div className="dt-lijst">{d.orphans.map((x) => (
              <label key={x.id}><input type="checkbox" checked={selC.includes(x.id)} onChange={(e) => setSelC(e.target.checked ? [...selC, x.id] : selC.filter((i) => i !== x.id))} />
                <b>{x.name}</b> <span className="hint" style={{ margin: 0 }}>{x.type} · {x.status} · bijgewerkt {datum(x.updated)}</span>
                {x.url && <button type="button" className="linkknop" onClick={(e) => { e.preventDefault(); open(x.url); }}><ExternalLink size={12} /></button>}</label>))}</div></>
            : <div className="hint">Geen oude werkplekken of servers in IT Glue.</div>}
        </div>
        <div className="dt-blok">
          <b>Contactpersonen in Autotask, niet in IT Glue ({d.contacts.missing.length} van {d.contacts.autotask})</b>
          {d.contacts.error && <div className="hint">Autotask: {d.contacts.error}</div>}
          {d.contacts.missing.length ? <div className="dt-lijst">{d.contacts.missing.map((x) => <div key={x.id}><b>{x.name}</b> <span className="hint" style={{ margin: 0 }}>{x.title} {x.email}</span></div>)}</div>
            : <div className="hint">Alles staat in IT Glue.</div>}
          {d.contacts.missing.length > 0 && <div className="hint">Tip: 'Contactpersonen' uit de app legt de actieve contactpersonen vast.</div>}
        </div>
      </div>

      <h4 className="dt-h"><Archive size={15} /> Opruimen</h4>
      <div className="dt-twee">
        <div className="dt-blok">
          <b>Langer dan een jaar niet bijgewerkt ({d.stale.length})</b>
          {d.stale.length ? <>
            <div className="btns" style={{ margin: '4px 0' }}><AllesVink ids={d.stale.map((x) => x.id)} value={selO} onChange={setSelO} />
              {selO.length > 0 && <Btn s icon={Archive} onClick={archiveerOud}>{selO.length} archiveren</Btn>}</div>
            <div className="dt-lijst">{d.stale.map((x) => (
              <label key={x.id}><input type="checkbox" checked={selO.includes(x.id)} onChange={(e) => setSelO(e.target.checked ? [...selO, x.id] : selO.filter((i) => i !== x.id))} />
                <button type="button" className="linkknop" onClick={(e) => { e.preventDefault(); onLees(x); }}>{x.title}</button> <span className="hint" style={{ margin: 0 }}>{datum(x.updated)}</span></label>))}</div>
            <div className="hint">Nog juist? Open het en sla het op: dan telt het weer als actueel.</div></>
            : <div className="hint">Alles is het afgelopen jaar bijgewerkt.</div>}
        </div>
        <div className="dt-blok">
          <b>Dubbele titels ({d.duplicates.length})</b>
          {d.duplicates.length ? <div className="dt-lijst">{d.duplicates.map((g) => (
            <div key={g[0].id} className="dt-dubbel">{g.map((x, i) => (
              <div key={x.id}><Chip k={i ? 'o' : 'g'}>{i ? 'ouder' : 'nieuwste'}</Chip> <button type="button" className="linkknop" onClick={() => onLees(x)}>{x.title}</button>
                <span className="hint" style={{ margin: 0 }}> {x.type} · {datum(x.updated)}</span></div>))}</div>))}</div>
            : <div className="hint">Geen dubbele documenten.</div>}
        </div>
        {d.assetTypes.length > 0 && <div className="dt-blok"><b>Flexible assets per type</b>
          <div className="dt-lijst">{d.assetTypes.map((x) => <div key={x.name}>{x.name} <b>{x.count}</b></div>)}</div></div>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- Verloopt binnenkort
export function Verloopt({ org }) {
  const [d, setD] = useState(null);
  const [dagen, setDagen] = useState(90);
  const laad = (fresh = false) => api('doc.verloopt', { org, days: dagen, fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, items: [] }));
  useEffect(() => { setD(null); laad(); }, [org, dagen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Verloopdatums ophalen uit IT Glue..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const ticket = async (x) => {
    const r = await act('sd.ticket', { companyId: x.company.id, title: `${x.kind || 'Verloopt'}: ${x.name} verloopt op ${datum(x.date)}`.slice(0, 250),
      description: `In IT Glue verloopt ${x.name} (${x.kind}) op ${datum(x.date)}${x.left < 0 ? ' (al verlopen)' : ` (nog ${x.left} dagen)`}. Verlengen of vervangen en de nieuwe datum vastleggen in IT Glue.${x.url ? `\n${x.url}` : ''}` },
    { msg: 'Ticket aanmaken...' });
    if (r?.ticket) { toast(`Ticket ${r.ticket.number || ''} aangemaakt.`, 'g'); openTicket(r.ticket.id); }
  };
  return (
    <div className="dt">
      <div className="dt-kop">
        <CalendarClock size={22} />
        <div style={{ flex: 1, minWidth: 220 }}><b>Verloopt binnenkort{org ? ` bij ${org}` : ' (alle klanten)'}</b>
          <div className="hint" style={{ margin: 0 }}>Domeinen, SSL-certificaten, garanties en datumvelden uit IT Glue. {d.expired} verlopen, {d.soon} binnen 30 dagen. Stand {d.at}.</div></div>
        <select value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }}>{[30, 60, 90, 180, 365].map((n) => <option key={n} value={n}>Komende {n} dagen</option>)}</select>
        <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
      </div>
      {!d.items.length ? <div className="dc-leeg"><CalendarClock size={28} /><b>Niets dat binnenkort verloopt</b></div>
        : <div className="dt-verloop">{d.items.map((x) => (
          <div key={x.id} className={`dt-v ${x.left < 0 ? 'r' : x.left <= 30 ? 'o' : ''}`}>
            <Chip k={x.left < 0 ? 'r' : x.left <= 30 ? 'o' : 'mu'}>{x.left < 0 ? `${-x.left} d verlopen` : x.left === 0 ? 'vandaag' : `nog ${x.left} d`}</Chip>
            <div className="dt-b-m"><b>{x.name}</b><span className="hint" style={{ margin: 0 }}>{x.kind} · {datum(x.date)}{!org && ` · ${x.org}`}</span></div>
            {x.url && <Btn s icon={ExternalLink} onClick={() => open(x.url)} title="Openen in IT Glue" />}
            {x.company ? <Btn s icon={Ticket} onClick={() => ticket(x)}>Ticket</Btn> : <span className="hint" style={{ margin: 0 }} title="Geen Autotask-bedrijf met dezelfde naam">geen bedrijf</span>}
          </div>))}</div>}
    </div>);
}

// ---------------------------------------------------------------- Vraag de documentatie
export function Vraag({ org, onLees }) {
  const [q, setQ] = useState('');
  const [r, setR] = useState(null);
  const [bezig, setBezig] = useState(false);
  useEffect(() => { setR(null); }, [org]);
  const vraag = async () => {
    if (q.trim().length < 4) return;
    setBezig(true);
    const x = await act('doc.vraag', { org, q }, { nobusy: true });
    setBezig(false);
    if (x) setR(x);
  };
  const Bron = ({ x }) => (
    <div className="dt-bron" onClick={() => onLees(x)}><span className="dt-nr">{x.n}</span>
      <div className="dt-b-m"><b>{x.title}</b><span className="hint" style={{ margin: 0 }}>{x.org || 'intern'} · {x.type} · {datum(x.updated)}</span><span className="dt-snip">{x.snippet}</span></div>
      {x.url && <button type="button" className="linkknop" onClick={(e) => { e.stopPropagation(); open(x.url); }}><ExternalLink size={13} /></button>}</div>);
  return (
    <div className="dt">
      <div className="dt-kop"><MessageSquareText size={22} />
        <div style={{ flex: 1 }}><b>Vraag de documentatie{org ? ` van ${org}` : ''}</b>
          <div className="hint" style={{ margin: 0 }}>Het antwoord komt alleen uit de documenten in IT Glue{org ? ' van deze klant en de interne kennis' : ''}, met de bronnen erbij. Wachtwoorden gaan nooit mee.</div></div></div>
      <div className="dt-vraag">
        <textarea rows={2} value={q} onChange={(e) => setQ(e.target.value)} placeholder={org ? 'Bijv. Welk IP-adres heeft de firewall? Hoe is de back-up van de server ingericht?' : 'Bijv. Hoe stel ik client portal requests in?'}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); vraag(); } }} />
        <Btn v="p" icon={bezig ? RefreshCw : Search} onClick={vraag} disabled={bezig || q.trim().length < 4}>{bezig ? 'Zoeken...' : 'Vragen'}</Btn>
      </div>
      {r && (r.answer ? (
        <div className={`dt-antwoord${r.found ? '' : ' niet'}`}>
          <div className="dt-antwoord-kop"><Sparkles size={15} /> {r.found ? 'Antwoord uit de documentatie' : 'Niet gevonden in de documentatie'}
            <span style={{ flex: 1 }} /><button type="button" className="linkknop" onClick={() => { navigator.clipboard?.writeText(r.answer); toast('Gekopieerd.', 'g'); }}><Copy size={13} /> Kopiëren</button></div>
          <div className="dt-antwoord-t">{r.answer}</div>
        </div>) : <Msg kind="info">{r.sources.length ? (r.ai ? '' : 'De AI is niet beschikbaar: dit zijn de best passende documenten.') : 'Geen passende documenten gevonden. Probeer andere woorden.'}</Msg>)}
      {r?.sources?.length > 0 && <><h4 className="dt-h"><FileText size={15} /> Bronnen</h4>{r.sources.map((x) => <Bron key={x.id} x={x} />)}</>}
      {r?.other?.length > 0 && <><h4 className="dt-h" style={{ color: 'var(--mu)' }}>Ook bekeken</h4>{r.other.map((x) => <Bron key={x.id} x={x} />)}</>}
    </div>);
}

// ---------------------------------------------------------------- Alle automatische documenten (zonder klant)
export function AutoAlle() {
  const [s, setS] = useState(null);
  const laad = () => api('doc.auto.status', {}, { quiet: true }).then(setS).catch(() => setS(null));
  useEffect(() => { laad(); }, []);
  useEffect(() => { if (s?.bezig) { const t = setTimeout(laad, 3000); return () => clearTimeout(t); } return undefined; }, [s]);
  if (!s || !s.orgs) return null;
  return (
    <div className="dt-auto"><Gauge size={15} /> Automatische documenten uit de app bij {s.orgs} klant(en) · elke dag automatisch bij alle klanten{s.bezig ? ` · nu bezig: klant ${s.klaar} van ${s.totaal}...` : s.eind ? ` · bijgewerkt om ${s.eind}${s.gemaakt != null ? ` (${s.gemaakt} documenten${s.overgeslagen ? `, ${s.overgeslagen} overgeslagen zonder gegevens` : ''})` : ''}${s.fouten.length ? `, ${s.fouten.length} niet gelukt` : ''}` : ''}
      {!s.bezig && <Btn s icon={Wand2} title="Bij elke klant in IT Glue per map het volledige document opbouwen uit de app (Microsoft 365, werkplekken, back-up, contactpersonen, netwerk, beheeraccounts, afspraken, servicedesk) (op de achtergrond)" onClick={async () => { const r = await act('doc.auto.alle', { alle: true }, { msg: 'Starten...' }); if (r) setS({ ...s, ...r }); }}>Nu bij alle klanten bijwerken</Btn>}
      {s.fouten?.length > 0 && !s.bezig && <span className="hint" style={{ margin: 0 }} title={s.fouten.join('\n')}>(fouten: wijs aan)</span>}
    </div>);
}
