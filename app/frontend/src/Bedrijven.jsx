// Klanten (startscherm) en het bedrijfsvenster: alle gegevens per bedrijf, contactpersonen, contracten (met diensten en aantallen),
// open tickets en de Datto RMM-site. Iedereen kan alles inzien en contactpersonen bewerken; het bedrijf zelf en de contracten
// bewerken (en oude contracten opruimen, de Datto-site aanmaken) kan alleen de directie. Openen: openBedrijf(id) of event 'jd-bedrijf'.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Archive, ArrowLeft, LayoutDashboard, Building2, RotateCcw, Tags, Download, CheckCircle2, ExternalLink, FileText, Lock, Minus, Pencil, Plus, RefreshCw, Save, Search, Server, Ticket, Trash2, UserPlus, Users, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, askType, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Chip, Loading, csv } from './ui.jsx';
import { doorgeven, openBedrijf, openTicket } from './store.jsx';
import { dashboardVoor } from './KlantDashboard.jsx';
import { FullService } from './Contracten.jsx';
import { naarDatto, naarM365 } from './koppelingen.js';
import { Pax8Klant } from './Pax8.jsx';
import { kaseyaOpContract } from './Kaseya.jsx';

const openUrl = (url) => url && act('open.url', { url }, { nobusy: true });
export { openBedrijf };   // ook hier zelf gebruikt (import hieronder)
// Bedrijf opruimen (directie): contracten, contactpersonen en het bedrijf op inactief (Autotask kan niet echt verwijderen),
// optioneel ook de site in Datto RMM. Ook gebruikt bij een verloren kans in Sales. Geeft true als het gelukt is.
export async function bedrijfVerwijderen(id, naam, heeftSite = true) {
  const datto = heeftSite ? await openModal((close) => (
    <>
      <h3>{naam} verwijderen</h3>
      <div className="pre">Autotask kan een bedrijf niet echt verwijderen: de app zet de contracten, contactpersonen en het bedrijf op inactief. Dan verdwijnt het uit alle lijsten en zoekresultaten.{'\n\n'}Datto RMM kan sites niet via de API verwijderen: de app zet 'VERWIJDEREN' voor de naam en opent de portal, waar je hem met één klik verwijdert.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn" onClick={() => close('nee')}>Alleen in Autotask</button>
        <button className="btn d" onClick={() => close('ja')}>Ook de Datto RMM-site opruimen</button></div>
    </>)) : 'nee';
  if (!datto) return false;
  if (!await askType(`${naam} opruimen${datto === 'ja' ? ' en de site in Datto RMM verwijderen' : ''}?`, 'VERWIJDER', 'Verwijderen')) return false;
  let r = await act('bd.verwijderen', { id, datto: datto === 'ja' }, { msg: 'Bedrijf opruimen...' });
  if (!r) return false;
  toast(`${naam}: ${r.done.join(', ')}.${r.errors.length ? ` Let op: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g');
  if (r.errors.length && r.siteUrl) act('open.url', { url: r.siteUrl }, { nobusy: true, quiet: true });
  return true;
}

const nlDatum = (d) => (d ? d.split('-').reverse().join('-') : '');

// ---------------------------------------------------------------- startscherm > Klanten
export default function Bedrijven() {
  const [q, setQ] = useState('');
  const [d, setD] = useState(null);
  const [status, setStatus] = useState('actief');
  const [type, setType] = useState('');
  const [sort, setSort] = useState('name');
  const [kies, setKies] = useState([]);
  const tm = useRef(null);
  const laad = (zoek = q.trim(), st = status, ty = type) => api('bd.lijst', { q: zoek, status: st, type: ty }, { quiet: true })
    .then((r) => { setD(r); setKies((k) => k.filter((i) => r.companies.some((x) => x.id === i))); }).catch((e) => setD({ error: e.message, companies: [] }));
  useEffect(() => { laad(''); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const zoek = (v) => { setQ(v); clearTimeout(tm.current); tm.current = setTimeout(() => laad(v.trim()), 300); };
  const lijst = useMemo(() => [...(d?.companies || [])].sort((a, b) => (sort === 'name' ? a.name.localeCompare(b.name, 'nl')
    : sort === 'city' ? (a.city || 'zzz').localeCompare(b.city || 'zzz', 'nl') || a.name.localeCompare(b.name, 'nl')
      : sort === 'last' ? String(b.last).localeCompare(String(a.last)) : String(b.created).localeCompare(String(a.created)))), [d, sort]);
  const gekozen = lijst.filter((b) => kies.includes(b.id));
  const wissel = (id) => setKies((k) => (k.includes(id) ? k.filter((x) => x !== id) : [...k, id]));
  const bulk = async (actie, extra = {}) => {
    const n = gekozen.length;
    const namen = gekozen.slice(0, 8).map((b) => b.name).join(', ') + (n > 8 ? ` en ${n - 8} meer` : '');
    let opts = extra;
    if (actie === 'inactief' && !await ask(`${n} bedrijf/bedrijven op inactief zetten?\n\n${namen}\n\nAlleen het bedrijf: contracten en contactpersonen blijven staan. Weer actief maken kan altijd (filter Inactief).`, 'Inactief maken')) return;
    if (actie === 'actief' && !await ask(`${n} bedrijf/bedrijven weer actief maken?\n\n${namen}`, 'Actief maken')) return;
    if (actie === 'type') {
      const t = await openModal((close) => <TypeKiezen types={d.types} n={n} close={close} />);
      if (t == null) return;
      opts = { typeId: t };
    }
    if (actie === 'opruimen') {
      const k = await openModal((close) => <Opruimen n={n} namen={namen} close={close} />);
      if (!k) return;
      opts = k;
    }
    if (actie === 'site' && !await ask(`Site in Datto RMM aanmaken voor ${n} bedrijf/bedrijven (als die er nog niet is)?\n\n${namen}`, 'Aanmaken')) return;
    const r = await act('bd.bulk', { ids: gekozen.map((b) => b.id), actie, ...opts }, { msg: `${n} bedrijf/bedrijven bijwerken in Autotask...` });
    if (!r) return;
    const fout = r.results.filter((x) => !x.ok);
    toast(`${r.ok} van ${r.results.length} gelukt${fout.length ? `; niet: ${fout.slice(0, 4).map((x) => `${x.name} (${x.error})`).join('; ')}` : ''}.`, fout.length ? 'e' : 'g');
    const warn = r.results.filter((x) => x.warn);
    if (warn.length) toast(warn.map((x) => `${x.name}: ${x.warn}`).join(' · '), 'e');
    setKies(fout.map((x) => x.id));
    laad();
  };
  const nieuw = async () => {
    const { NieuweKlant, nieuweKlantMaken } = await import('./Sales.jsx');
    const k = await openModal((close) => <NieuweKlant naam={q.trim()} close={close} />, { wide: true });
    if (!k) return;
    const x = await nieuweKlantMaken(k, 'Aangemaakt vanuit Bedrijven');
    if (x) { laad(); openBedrijf(x.company.id); }
  };
  const export_ = () => csv(`bedrijven-${new Date().toISOString().slice(0, 10)}.csv`, [['Bedrijf', 'Type', 'Plaats', 'Telefoon', 'Website', 'Actief', 'Laatste activiteit', 'Aangemaakt'],
    ...(gekozen.length ? gekozen : lijst).map((b) => [b.name, b.type, b.city, b.phone, b.web, b.active ? 'ja' : 'nee', b.last, b.created])]);
  const kies_ = (k, v) => { if (k === 'status') { setStatus(v); laad(q.trim(), v, type); } else { setType(v); laad(q.trim(), status, v); } };
  return (
    <div className="klanten breed">
      <div className="headrow"><div className="m"><h2 style={{ margin: 0 }}>Klanten</h2>
        <div className="hint" style={{ margin: 0 }}>Alle bedrijven uit Autotask. Open een bedrijf voor gegevens, contactpersonen, contracten en tickets.{d && !d.canEdit ? ' Je kunt alles inzien; het bedrijf en de contracten bewerkt de directie.' : ' Vink bedrijven aan voor acties in één keer.'}</div></div>
        <div className="btns">{d?.canEdit && <Btn v="p" icon={Plus} onClick={nieuw}>Nieuw bedrijf</Btn>}
          <Btn s icon={Download} onClick={export_}>CSV</Btn><Btn s icon={RefreshCw} onClick={() => laad()}>Vernieuwen</Btn></div></div>
      <div className="btns" style={{ margin: '10px 0', alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => zoek(e.target.value)} placeholder="Zoek op bedrijfsnaam..." autoFocus /></div>
        <select value={status} onChange={(e) => kies_('status', e.target.value)} style={{ width: 'auto' }}><option value="actief">Actief</option><option value="inactief">Inactief</option><option value="alle">Actief en inactief</option></select>
        <select value={type} onChange={(e) => kies_('type', e.target.value)} style={{ width: 'auto' }}><option value="">Alle typen</option>{(d?.types || []).map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} style={{ width: 'auto' }}><option value="name">Sorteer: naam</option><option value="city">Sorteer: plaats</option><option value="last">Sorteer: laatste activiteit</option><option value="created">Sorteer: nieuwste eerst</option></select>
      </div>
      {d?.canEdit && gekozen.length > 0 && (
        <div className="btns bd-bulk" style={{ alignItems: 'center' }}>
          <b>{gekozen.length} gekozen:</b>
          {gekozen.some((b) => b.active) && <Btn s icon={Archive} onClick={() => bulk('inactief')}>Inactief maken</Btn>}
          {gekozen.some((b) => !b.active) && <Btn s icon={RotateCcw} onClick={() => bulk('actief')}>Weer actief</Btn>}
          <Btn s icon={Tags} onClick={() => bulk('type')}>Type wijzigen</Btn>
          <Btn s icon={Server} onClick={() => bulk('site')}>Datto RMM-site aanmaken</Btn>
          <Btn s v="dl" icon={Trash2} onClick={() => bulk('opruimen')}>Opruimen (geen klant meer)</Btn>
          <Btn s icon={X} onClick={() => setKies([])}>Wissen</Btn></div>)}
      {!d ? <Loading text="Bedrijven ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        <div className="hint" style={{ margin: '0 0 6px', display: 'flex', gap: 12, alignItems: 'center' }}>{lijst.length} bedrijven
          {d.canEdit && <AllesVink ids={lijst.map((b) => b.id)} value={kies} onChange={setKies} style={{ margin: 0 }} />}</div>
        <div className="list">{lijst.map((b) => (
          <div key={b.id} className={`li${kies.includes(b.id) ? ' on' : ''}`} onClick={() => openBedrijf(b.id)}>
            {d.canEdit && <input type="checkbox" checked={kies.includes(b.id)} onClick={(e) => e.stopPropagation()} onChange={() => wissel(b.id)} style={{ flex: 'none' }} />}
            <Building2 size={16} />
            <span className="m"><b>{b.name}</b><small>{[b.type, b.city, b.phone, b.last && `laatste activiteit ${nlDatum(b.last)}`].filter(Boolean).join(' · ')}</small></span>
            {!b.active && <Chip k="mu">inactief</Chip>}</div>))}
          {!lijst.length && <div className="li empty">Niets gevonden.</div>}</div></>}
    </div>);
}

function TypeKiezen({ types, n, close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3>Type wijzigen ({n} bedrijf/bedrijven)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Bijvoorbeeld van Prospect naar Customer, of naar Former Customer / Cancellation als het geen klant meer is.</div>
      <select value={t} onChange={(e) => setT(e.target.value)}><option value="">Kies het nieuwe type...</option>{types.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}</select>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={t === ''} onClick={() => close(t)}>Wijzigen</button></div>
    </>);
}

function Opruimen({ n, namen, close }) {
  const [datto, setDatto] = useState(false);
  const [force, setForce] = useState(false);
  const [woord, setWoord] = useState('');
  return (
    <>
      <h3>{n} bedrijf/bedrijven opruimen</h3>
      <div className="pre">{namen}{'\n\n'}Contracten, contactpersonen en het bedrijf gaan op inactief (Autotask kan bedrijven niet echt verwijderen). Bedrijven met open tickets worden overgeslagen, tenzij je dat hieronder aanzet.</div>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={datto} onChange={(e) => setDatto(e.target.checked)} /> Ook de site in Datto RMM opruimen (markeren als VERWIJDEREN)</label>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> Ook als er nog open tickets zijn</label>
      <label className="f">Typ OPRUIMEN om te bevestigen</label><input value={woord} onChange={(e) => setWoord(e.target.value)} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn d" disabled={woord.trim().toUpperCase() !== 'OPRUIMEN'} onClick={() => close({ datto, force })}>Opruimen</button></div>
    </>);
}

// ---------------------------------------------------------------- bedrijfsvenster
export function BedrijfVenster({ id, onClose }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('gegevens');
  const [fout, setFout] = useState('');
  const laad = () => api('bd.detail', { id }, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  const [kds, setKds] = useState([]);
  useEffect(() => { api('kd.lijst', {}, { quiet: true }).then((r) => setKds(r.dashboards || [])).catch(() => {}); }, []);
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const esc = (e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) onClose(); }; window.addEventListener('keydown', esc); return () => window.removeEventListener('keydown', esc); }, [onClose]);
  if (!d) return <div className="tv" style={{ zIndex: 67 }}><div className="tv-kop"><button className="btn" onClick={onClose}><ArrowLeft size={15} /> Terug</button></div><div className="tv-body">{fout ? <Msg kind="warn">{fout}</Msg> : <Loading text="Bedrijf openen..." />}</div></div>;
  const b = d.company;
  const oud = d.contracts.filter((k) => k.old);
  return (
    <div className="tv" style={{ zIndex: 67 }}>
      <div className="tv-kop">
        <button className="btn" onClick={onClose}><ArrowLeft size={15} /> Terug</button>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="tv-nr">{b.type || 'Bedrijf'}{b.city ? ` · ${b.city}` : ''}{!d.canEdit && <> · <Lock size={11} /> alleen inzien (bedrijf en contracten bewerkt de directie)</>}</div>
          <h2 className="tv-titel" style={{ cursor: 'default' }}>{b.companyName}</h2>
          <div style={{ display: 'flex', gap: 5, marginTop: 4, flexWrap: 'wrap' }}>
            {!b.active && <Chip k="mu">inactief</Chip>}<Chip k="mu">{d.contacts.filter((c) => c.active).length} contactpersonen</Chip>
            <Chip k="mu">{d.contracts.filter((k) => k.active).length} actieve contracten</Chip>{oud.length > 0 && <Chip k="o">{oud.length} verlopen contract(en)</Chip>}
            <Chip k="mu">{d.tickets.length} open tickets</Chip>
            {d.site?.uid ? <Chip k="g"><Server size={11} /> Datto RMM: {d.site.name}</Chip> : d.site ? <Chip k="o"><Server size={11} /> niet in Datto RMM</Chip> : null}
          </div>
        </div>
        <div className="btns">
          {(() => { const k = dashboardVoor(kds, b); return k ? <Btn s v="p" icon={LayoutDashboard} onClick={() => { doorgeven.klantdashboard = k.id; window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'klant' } })); onClose(); }}
            title="Overzicht van de hele organisatie: tickets en blokuren">Klantdashboard {k.name}</Btn> : null; })()}
          <Btn s icon={Users} onClick={() => naarM365({ companyId: b.id, company: b.companyName, view: 'users' })} title="De Microsoft 365-omgeving van deze klant openen">Microsoft 365</Btn>
          {d.site?.uid && <Btn s icon={Server} onClick={() => naarDatto(d.site.name)} title="Apparaten van deze klant in Datto RMM">Apparaten (Datto)</Btn>}
          <Btn s icon={RefreshCw} onClick={laad} title="Vernieuwen" /><Btn s icon={X} onClick={onClose} title="Sluiten (Esc)">Sluiten</Btn></div>
      </div>
      <div style={{ padding: '10px 22px 0', background: '#fff', borderBottom: '1px solid var(--bd)' }}>
        <div className="tv-filter" style={{ marginBottom: 10 }}>{[['gegevens', 'Gegevens'], ['contacten', 'Contactpersonen'], ['contracten', 'Contracten'], ['tickets', 'Open tickets']].map(([k, l]) =>
          <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}</div>
      </div>
      <div className="tv-body" style={{ gridTemplateColumns: '1fr' }}>
        {tab === 'gegevens' ? <Gegevens d={d} laad={laad} />
          : tab === 'contacten' ? <Contacten d={d} laad={laad} />
            : tab === 'contracten' ? <Contracten d={d} laad={laad} />
              : <Tickets d={d} />}
      </div>
    </div>);
}

const VELDEN = [['companyName', 'Bedrijfsnaam'], ['phone', 'Telefoon'], ['webAddress', 'Website'], ['address1', 'Adres'], ['address2', 'Adres (2)'],
  ['postalCode', 'Postcode'], ['city', 'Plaats'], ['companyNumber', 'Klantnummer'], ['taxID', 'Btw-nummer'], ['fax', 'Fax']];

function Gegevens({ d, laad }) {
  const b = d.company;
  const [v, setV] = useState(() => Object.fromEntries(VELDEN.map(([k]) => [k, b[k] || ''])));
  const [typ, setTyp] = useState(b.typeId ?? '');
  const gewijzigd = VELDEN.some(([k]) => (v[k] || '') !== (b[k] || '')) || String(typ) !== String(b.typeId ?? '');
  const bewaar = async () => { const r = await act('bd.opslaan', { id: b.id, fields: v, typeId: typ }, { msg: 'Opslaan in Autotask...' }); if (r) { toast(r.changed ? 'Bedrijf bijgewerkt.' : 'Niets gewijzigd.', 'g'); laad(); } };
  const actief = async () => { if (await ask(b.active ? `${b.companyName} op inactief zetten?` : `${b.companyName} weer actief maken?`) && await act('bd.opslaan', { id: b.id, active: !b.active }, { msg: 'Opslaan...' })) laad(); };
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(260px, 340px)', gap: 16, alignItems: 'start', minWidth: 0 }}>
      <Card title="Bedrijfsgegevens" icon={Building2} right={!d.canEdit && <Chip k="mu"><Lock size={11} /> alleen inzien</Chip>}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '4px 14px' }}>
          {VELDEN.map(([k, l]) => <div key={k}><label className="f">{l}</label><input value={v[k]} disabled={!d.canEdit} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} /></div>)}
          <div><label className="f">Soort</label><select value={typ} disabled={!d.canEdit} onChange={(e) => setTyp(e.target.value)} style={{ width: '100%' }}>{d.types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></div>
        </div>
        {d.canEdit && <div className="btns" style={{ marginTop: 10 }}><Btn s v="p" icon={Save} disabled={!gewijzigd} onClick={bewaar}>Opslaan</Btn>
          <Btn s onClick={actief}>{b.active ? 'Op inactief zetten' : 'Weer actief maken'}</Btn>
          <Btn s v="d" icon={Trash2} onClick={async () => { if (await bedrijfVerwijderen(b.id, b.companyName, !!d.site?.uid)) laad(); }}>Bedrijf verwijderen</Btn></div>}
      </Card>
      <DattoKaart d={d} laad={laad} />
    </div>);
}

function DattoKaart({ d, laad }) {
  const s = d.site;
  const maak = async () => {
    if (!await ask(`Site '${d.company.companyName}' aanmaken in Datto RMM?`, 'Aanmaken')) return;
    const r = await act('rmm.site.nieuw', { name: d.company.companyName, notes: 'Aangemaakt vanuit Justdata beheer (bedrijfsvenster)' }, { msg: 'Site aanmaken in Datto RMM...' });
    if (r) { toast(r.exists ? 'Deze site bestond al in Datto RMM.' : 'Site aangemaakt in Datto RMM. Koppel hem in Datto aan het Autotask-bedrijf (PSA-koppeling).', 'g'); laad(); }
  };
  return (
    <Card title="Datto RMM" icon={Server}>
      {s === null ? <div className="hint" style={{ margin: 0 }}>Datto RMM is nog niet gekoppeld (Instellingen &gt; Datto RMM).</div>
        : s?.error ? <Msg kind="warn">{s.error}</Msg>
          : s?.uid ? <><div><b>{s.name}</b>{s.devices != null ? ` · ${s.devices} apparaten` : ''}</div>{s.url && <Btn s icon={ExternalLink} onClick={() => openUrl(s.url)}>Openen in Datto RMM</Btn>}</>
            : <><div className="hint" style={{ marginTop: 0 }}>Dit bedrijf heeft nog geen site in Datto RMM.</div>
              {d.canEdit ? <Btn s v="p" icon={Plus} onClick={maak}>Aanmaken in Datto RMM</Btn> : <div className="hint" style={{ margin: 0 }}>De directie kan de site aanmaken.</div>}</>}
    </Card>);
}

// ---------------------------------------------------------------- contactpersonen (iedereen mag bewerken)
const CVELDEN = [['firstName', 'Voornaam'], ['lastName', 'Achternaam'], ['title', 'Functie'], ['emailAddress', 'E-mail'], ['mobilePhone', 'Mobiel'], ['phone', 'Telefoon'],
  ['extension', 'Toestel'], ['alternatePhone', 'Ander nummer'], ['emailAddress2', 'Tweede e-mail'], ['roomNumber', 'Kamer']];

function Contacten({ d, laad }) {
  const [alle, setAlle] = useState(false);
  const bewerk = async (c) => {
    const r = await openModal((close) => <ContactBewerken c={c} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('bd.contact.opslaan', { companyId: d.company.id, id: c?.id, fields: r.fields, active: r.active }, { msg: 'Opslaan in Autotask...' });
    if (x) { toast(c ? 'Contactpersoon bijgewerkt.' : 'Contactpersoon aangemaakt.', 'g'); laad(); }
  };
  const zicht = d.contacts.filter((c) => alle || c.active);
  return (
    <Card title={`Contactpersonen (${d.contacts.filter((c) => c.active).length} actief)`} icon={Users}
      right={<div className="btns" style={{ margin: 0 }}><label className="chk"><input type="checkbox" checked={alle} onChange={(e) => setAlle(e.target.checked)} /><span>Ook inactieve</span></label>
        <Btn s v="p" icon={UserPlus} onClick={() => bewerk(null)}>Nieuwe contactpersoon</Btn></div>}>
      <table style={{ width: '100%' }}><thead><tr><th>Naam</th><th>Functie</th><th>E-mail</th><th>Mobiel</th><th>Telefoon</th><th /></tr></thead>
        <tbody>{zicht.map((c) => (
          <tr key={c.id} style={{ opacity: c.active ? 1 : 0.55, cursor: 'pointer' }} onClick={() => bewerk(c)}>
            <td><b>{c.name}</b>{c.primary && <Chip k="g">primair</Chip>}{!c.active && <Chip k="mu">inactief</Chip>}</td><td>{c.title}</td><td>{c.emailAddress}</td><td>{c.mobilePhone}</td>
            <td>{c.phone}{c.extension ? ` (${c.extension})` : ''}</td><td style={{ whiteSpace: 'nowrap' }}>
              {c.emailAddress && <Btn s icon={Users} onClick={(e) => { e.stopPropagation(); naarM365({ companyId: d.company.id, company: d.company.companyName, view: 'users', zoek: { soort: 'user', q: c.emailAddress } }); }} title="Microsoft 365-account van deze persoon" />}
              <Btn s icon={Pencil} onClick={(e) => { e.stopPropagation(); bewerk(c); }} title="Bewerken" /></td></tr>))}</tbody></table>
      {!zicht.length && <div className="hint">Geen contactpersonen.</div>}
    </Card>);
}

function ContactBewerken({ c, close }) {
  const [v, setV] = useState(() => Object.fromEntries(CVELDEN.map(([k]) => [k, c?.[k] || ''])));
  const [actief, setActief] = useState(c ? c.active : true);
  return (
    <>
      <h3>{c ? c.name : 'Nieuwe contactpersoon'}</h3>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '2px 12px' }}>
        {CVELDEN.map(([k, l]) => <div key={k}><label className="f">{l}</label><input value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} autoFocus={k === 'firstName'} /></div>)}
      </div>
      {c && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={actief} onChange={(e) => setActief(e.target.checked)} /><span>Actief (uit dienst = uitvinken)</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!v.firstName.trim() || !v.lastName.trim()} onClick={() => close({ fields: v, active: actief })}>Opslaan</button></div>
    </>);
}

// ---------------------------------------------------------------- contracten (directie bewerkt, de rest ziet)
function Contracten({ d, laad }) {
  const [sel, setSel] = useState([]);
  const [alle, setAlle] = useState(false);
  const [nieuw, setNieuw] = useState(null);   // 'full' | 'tm'
  const zicht = d.contracts.filter((k) => alle || k.active);
  const opruimen = async (ids) => {
    if (!ids.length || !await ask(`${ids.length} contract(en) op inactief zetten? (Autotask kan contracten niet verwijderen; inactief = opgeruimd en niet meer te kiezen.)`, 'Opruimen', true)) return;
    const r = await act('bd.contracten.opruimen', { ids }, { msg: 'Contracten opruimen...' });
    if (r) { toast(r.failed ? `${r.ok} opgeruimd, ${r.failed} niet: ${r.results.filter((x) => !x.ok).map((x) => x.error).join('; ')}` : `${r.ok} contract(en) opgeruimd.`, r.failed ? 'e' : 'g'); setSel([]); laad(); }
  };
  const oud = d.contracts.filter((k) => k.old).map((k) => k.id);
  return (
    <Card title="Contracten" icon={FileText} right={<div className="btns" style={{ margin: 0 }}>
      <label className="chk"><input type="checkbox" checked={alle} onChange={(e) => setAlle(e.target.checked)} /><span>Ook inactieve</span></label>
      {d.canEdit && oud.length > 0 && <Btn s v="p" icon={Trash2} onClick={() => opruimen(oud)}>{oud.length} verlopen opruimen</Btn>}
      {d.canEdit && sel.length > 0 && <Btn s icon={Trash2} onClick={() => opruimen(sel)}>Geselecteerde opruimen ({sel.length})</Btn>}
      {d.canEdit && !nieuw && <Btn s v="p" icon={Plus} onClick={() => setNieuw('full')}>Nieuw contract</Btn>}
      {d.canEdit && <Btn s onClick={async () => { if (await kaseyaOpContract(d.contracts.filter((k) => k.active && !k.old && !/fixed|vaste|block|blok/i.test(k.type || '')).map((k) => ({ id: k.id, name: k.name, default: k.default, type: k.type })), { id: d.company.id, name: d.company.companyName })) laad(); }} title="Losse Kaseya-diensten (Datto RMM, Datto EDR, Inky, alleen back-up) op een contract">Kaseya-diensten</Btn>}</div>}>
      <Pax8Klant companyId={d.company.id} companyName={d.company.companyName} />
      {nieuw && <div style={{ marginBottom: 12 }}>
        <FullService key={nieuw} o={{ companyId: d.company.id, company: d.company.companyName }} pakket={nieuw === 'full'} close={(ok) => { setNieuw(null); if (ok) laad(); }} />
      </div>}
      {d.canEdit && zicht.length > 1 && <AllesVink ids={zicht.map((k) => k.id)} value={sel} onChange={setSel} />}
      <div className="list">{zicht.map((k) => (
        <div key={k.id} className="li" onClick={() => openModal((close) => <ContractVenster id={k.id} close={close} />, { wide: true }).then(laad)} style={{ opacity: k.active ? 1 : 0.55 }}>
          {d.canEdit && <input type="checkbox" checked={sel.includes(k.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel(e.target.checked ? [...sel, k.id] : sel.filter((x) => x !== k.id))} />}
          <FileText size={16} />
          <span className="m"><b>{k.name}</b><small>{[k.type, k.start && `${nlDatum(k.start)} t/m ${nlDatum(k.end) || 'doorlopend'}`, k.number].filter(Boolean).join(' · ')}</small></span>
          {k.default && <Chip k="g">standaard</Chip>}{k.old && <Chip k="o">verlopen</Chip>}<Chip k={k.active ? '' : 'mu'}>{k.status}</Chip></div>))}
        {!zicht.length && <div className="li empty">Geen contracten.</div>}</div>
    </Card>);
}

function ContractVenster({ id, close }) {
  const [d, setD] = useState(null);
  const [v, setV] = useState(null);
  const laad = () => api('bd.contract', { id }, { quiet: true }).then((r) => { setD(r); setV({ ...r.contract }); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Contract openen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const k = d.contract;
  const ro = !d.canEdit;
  const z = (veld) => (e) => setV({ ...v, [veld]: e.target.value });
  const bewaar = async () => {
    const r = await act('bd.contract.opslaan', { id, fields: { contractName: v.contractName, description: v.description, startDate: v.startDate, endDate: v.endDate, contractNumber: v.contractNumber,
      purchaseOrderNumber: v.purchaseOrderNumber, setupFee: v.setupFee, estimatedRevenue: v.estimatedRevenue, estimatedHours: v.estimatedHours }, status: v.statusId, default: v.default }, { msg: 'Contract opslaan...' });
    if (r) { toast(r.changed ? 'Contract bijgewerkt.' : 'Niets gewijzigd.', 'g'); laad(); }
  };
  const aantal = async (s, delta) => {
    if (!await ask(`${delta > 0 ? '+' : ''}${delta} ${s.name} op dit contract (vanaf vandaag)?`)) return;
    const r = await act('bd.contract.aantal', { contractId: id, kind: s.kind, itemId: s.itemId, delta }, { msg: 'Aantal aanpassen...' });
    if (r) { toast(`Aantal aangepast (${r.result}).`, 'g'); laad(); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />{k.contractName}{ro && <Chip k="mu"><Lock size={11} /> alleen inzien</Chip>}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{k.type} · {k.status}{k.default ? ' · standaardcontract (nieuwe tickets komen hierop)' : ''}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '2px 12px' }}>
        <div style={{ gridColumn: '1 / -1' }}><label className="f">Naam</label><input value={v.contractName} disabled={ro} onChange={z('contractName')} style={{ width: '100%' }} /></div>
        <div><label className="f">Begin</label><input type="date" value={v.startDate} disabled={ro} onChange={z('startDate')} /></div>
        <div><label className="f">Einde</label><input type="date" value={v.endDate} disabled={ro} onChange={z('endDate')} /></div>
        <div><label className="f">Status</label><select value={v.statusId ?? ''} disabled={ro} onChange={z('statusId')}>{d.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>
        <div><label className="f">Contractnummer</label><input value={v.contractNumber} disabled={ro} onChange={z('contractNumber')} /></div>
        <div><label className="f">Inkoopordernummer</label><input value={v.purchaseOrderNumber} disabled={ro} onChange={z('purchaseOrderNumber')} /></div>
        <div><label className="f">Setupkosten (EUR)</label><input type="number" value={v.setupFee ?? ''} disabled={ro} onChange={z('setupFee')} /></div>
        <div><label className="f">Verwachte omzet (EUR)</label><input type="number" value={v.estimatedRevenue ?? ''} disabled={ro} onChange={z('estimatedRevenue')} /></div>
        <div><label className="f">Verwachte uren</label><input type="number" value={v.estimatedHours ?? ''} disabled={ro} onChange={z('estimatedHours')} /></div>
        <div style={{ gridColumn: '1 / -1' }}><label className="f">Omschrijving</label><textarea rows={3} value={v.description} disabled={ro} onChange={z('description')} style={{ width: '100%' }} /></div>
      </div>
      {!ro && <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={!!v.default} onChange={(e) => setV({ ...v, default: e.target.checked })} /><span>Standaardcontract voor tickets</span></label>}
      <label className="f" style={{ marginTop: 12 }}>Diensten en pakketten</label>
      {!d.services.length ? <div className="hint">Geen diensten op dit contract.</div> : (
        <table style={{ width: '100%' }}><thead><tr><th>Dienst / pakket</th><th>Prijs per eenheid</th><th>Aantal nu</th>{!ro && <th />}</tr></thead>
          <tbody>{d.services.map((s) => (
            <tr key={`${s.kind}${s.id}`}><td><b>{s.name}</b>{s.kind === 'bundle' && <Chip k="mu">pakket</Chip>}{s.text && <div className="hint" style={{ margin: 0 }}>{s.text}</div>}</td>
              <td>{s.price != null ? `€ ${Number(s.price).toFixed(2)}` : ''}</td><td>{s.units ?? '?'}</td>
              {!ro && <td><div className="btns" style={{ margin: 0 }}><Btn s icon={Plus} onClick={() => aantal(s, 1)} title="+1" /><Btn s icon={Minus} onClick={() => aantal(s, -1)} title="-1" /></div></td>}</tr>))}</tbody></table>)}
      <div className="foot"><button className="btn" onClick={() => close(true)}>Sluiten</button>{!ro && <button className="btn p" onClick={bewaar}><Save size={14} /> Opslaan</button>}</div>
    </>);
}

function Tickets({ d }) {
  return (
    <Card title={`Open tickets (${d.tickets.length})`} icon={Ticket}>
      <div className="list">{d.tickets.map((t) => (
        <div key={t.id} className="li" onClick={() => openTicket(t.id)}><Ticket size={15} />
          <span className="m"><b>{t.title}</b><small>{[t.number, t.status, t.assigned || 'nog niemand', t.created].filter(Boolean).join(' · ')}</small></span>
          {t.overdue && <Chip k="r">over de deadline</Chip>}</div>))}
        {!d.tickets.length && <div className="li empty">Geen open tickets.</div>}</div>
    </Card>);
}
