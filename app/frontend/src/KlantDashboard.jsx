// Klantdashboard (Servicedesk > Klantdashboard, en via het bedrijfsvenster): één organisatie met al haar onderdelen (bijv. een
// scholenkoepel met de scholen als aparte bedrijven). Nieuwe tickets, lopende tickets (binnen de SLA), langlopende tickets
// (buiten de SLA, apart), per onderdeel, en het blokurencontract (ingekocht, gebruikt, beschikbaar). Inrichten: Instellingen.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Building2, Hourglass, LayoutDashboard, Plus, Save, Search, Sparkles, Ticket, Trash2, X } from 'lucide-react';
import { act, api, opWijziging, rust } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, useVulHoogte, Kies, Vernieuw } from './ui.jsx';
import { doorgeven, naast, openBedrijf, openTicket } from './store.jsx';
import { Filterbalk, KpiStrook } from './Rijk.jsx';

const uur = (n) => `${Number(n || 0).toLocaleString('nl-NL', { maximumFractionDigits: 1 })} uur`;
const datum = (d) => (d ? d.split('-').reverse().join('-') : '');

export default function KlantDashboards() {
  const [l, setL] = useState(null);
  const [id, setId] = useState(() => { const x = doorgeven.klantdashboard; delete doorgeven.klantdashboard; try { return x || localStorage.getItem('kd.id') || ''; } catch { return x || ''; } });
  useEffect(() => { api('kd.lijst', {}, { quiet: true }).then(setL).catch((e) => setL({ error: e.message, dashboards: [] })); }, []);
  if (!l) return <Loading text="Klantdashboards ophalen..." />;
  if (l.error) return <Msg kind="warn">{l.error}</Msg>;
  if (!l.dashboards.length) {
    return l.canEdit ? <><Msg kind="info">Er is nog geen klantdashboard. Richt het hier in (kan ook later via Instellingen &gt; Klantdashboards).</Msg>
      <KlantDashboardsInstellen onKlaar={() => api('kd.lijst', {}, { quiet: true }).then(setL)} /></>
      : <Msg kind="info">Er is nog geen klantdashboard ingericht; vraag de directie dit in te richten.</Msg>;
  }
  const actief = l.dashboards.some((d) => d.id === id) ? id : l.dashboards[0].id;
  const kies = (x) => { setId(x); try { localStorage.setItem('kd.id', x); } catch { /* geen opslag */ } };
  return (
    <>
      {l.dashboards.length > 1 && <div className="btns" style={{ marginBottom: 10 }}>{l.dashboards.map((d) => <Kies key={d.id} on={d.id === actief} onClick={() => kies(d.id)}>{d.name}</Kies>)}</div>}
      <KlantDashboard key={actief} id={actief} />
    </>);
}

function KlantDashboard({ id }) {
  const [d, setD] = useState(null);
  const volgende = useRef(null);
  const laad = (fresh) => {
    clearTimeout(volgende.current);
    return api('kd.data', { id, fresh: !!fresh }, { quiet: true, achter: !fresh }).then((r) => {
      setD(r);
      if (r.refreshing) volgende.current = setTimeout(() => laad(false), 2500);   // nieuwe stand komt op de achtergrond
    }).catch((e) => setD((oud) => (oud && !oud.error ? oud : { error: e.message })));
  };
  useEffect(() => { laad(false); const t = setInterval(() => { if (rust(1) === 1) laad(false); }, 120000); return () => { clearInterval(t); clearTimeout(volgende.current); }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const w = () => laad(true); window.addEventListener('jd-ticket-dicht', w); return () => window.removeEventListener('jd-ticket-dicht', w); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => opWijziging(() => laad(false)), []);   // backend markeert het als verouderd: werkt op de achtergrond bij // eslint-disable-line react-hooks/exhaustive-deps
  const [filter, setFilter] = useState('');
  const vul = useVulHoogte();
  if (!d) return <Loading text="Dashboard ophalen uit Autotask..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const c = d.counts;
  const f = (lijst) => (filter ? lijst.filter((t) => t.company === filter) : lijst);
  const rij = (t) => (
    <div key={t.id} className={'db-regel' + (t.overdue ? ' rood' : '')} role="button" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)}>
      <span className="m"><b>{t.title}</b><small>{[t.number, t.company, t.status, t.assigned || 'nog niemand', t.created && `${t.age} d`].filter(Boolean).join(' · ')}</small></span>
      {t.overdue && <Chip k="r"><AlertTriangle size={11} /> te laat</Chip>}{t.waiting && <Chip k="o">wacht</Chip>}
    </div>);
  return (
    <>
      {/* v2.161: geen tweede kop; naam, Vernieuwen en 'alles tonen' in de werkbalk, de tegels als tellerstrook (blokuren met balk) */}
      <Filterbalk className="kd-werkbalk" label="Klantdashboard" rechts={<>
        <span className="kd-stand">{d.refreshing ? 'wordt bijgewerkt...' : `bijgewerkt ${d.at}`}</span>
        <Vernieuw s label="" title="Vernieuwen (opnieuw ophalen uit Autotask)" onClick={() => laad(true)} />
      </>}>
        <b className="kd-werkbalk-t"><LayoutDashboard size={16} /> {d.name}</b>
        <span className="kd-stand">{d.companies.length} locaties</span>
        {filter && <span className="kd-filter">alleen <b>{filter}</b> <button type="button" className="linkknop" onClick={() => setFilter('')}>alles tonen</button></span>}
      </Filterbalk>
      <KpiStrook className="kd-strook" label={`${d.name} in cijfers`} items={[
        { key: 'new', l: 'Nieuwe tickets', n: c.new, k: 'b', stil: !c.new },
        { key: 'open', l: 'Lopend (binnen SLA)', n: c.open, k: c.late ? 'r' : 'g', s: c.late ? `${c.late} te laat${c.lateNew ? ` (waarvan ${c.lateNew} nieuw)` : ''}` : 'niets te laat' },
        { key: 'long', l: 'Langlopend (buiten SLA)', n: c.long, stil: !c.long, title: 'Bijv. reparaties of projecten: tellen niet mee voor de SLA' },
        ...d.blocks.map((b) => ({ key: `blok${b.id}`, l: 'Blokuren beschikbaar', n: uur(b.left), k: b.left < 0 || (b.pct || 0) > 90 ? 'r' : (b.pct || 0) > 75 ? 'o' : 'g',
          s: `${uur(b.used)} van ${uur(b.bought)} gebruikt (${b.pct ?? 0}%) · t/m ${datum(b.to)}`, balk: Math.min(100, b.pct || 0), groep: true, title: `${b.name} · ${datum(b.from)} t/m ${datum(b.to)}` })),
        ...(d.blocks.length ? [] : [{ key: 'geenblok', l: 'Blokuren', n: '-', stil: true, s: 'geen lopend blokurencontract', groep: true, title: 'Geen lopend blokurencontract (Block Hours) gevonden bij deze organisatie.' }]),
      ]} />
      <div className="db-raster vul kd" ref={vul}>
        <Blok titel="Nieuwe tickets" icon={Sparkles} lijst={f(d.new)} rij={rij} leeg="Geen nieuwe tickets." />
        <Blok titel="Lopende tickets (binnen de SLA)" icon={Ticket} lijst={f(d.open)} rij={rij} leeg="Geen lopende tickets." />
        <Blok titel="Langlopend (buiten de SLA)" icon={Hourglass} lijst={f(d.long)} rij={rij} leeg="Geen langlopende tickets."
          uitleg="Bijv. reparaties of projecten: tellen niet mee voor de SLA en staan hier apart, zodat de gewone tickets overzichtelijk blijven." />
        <div className="card db-blok">
          <div className="db-kop"><Building2 size={17} /><b>Per locatie</b><Chip k="mu">{d.companies.length}</Chip></div>
          <div className="db-body">
          {d.perCompany.map((p) => (
            <div key={p.name} className={'db-regel' + (filter === p.name ? ' oranje' : '')} role="button" onClick={() => setFilter(filter === p.name ? '' : p.name)}>
              <span className="m"><b>{p.name || 'Onbekend'}</b><small>{p.open} open{p.late ? ` · ${p.late} te laat` : ''}{p.long ? ` · ${p.long} langlopend` : ''}</small></span>
              {p.late > 0 && <Chip k="r">{p.late}</Chip>}</div>))}
          {!d.perCompany.length && <div className="hint">Geen open tickets.</div>}
          <div className="hint" style={{ marginTop: 6 }}>Klik op een locatie om alleen de tickets daarvan te tonen.</div>
          <details style={{ marginTop: 6 }}><summary className="hint" style={{ cursor: 'pointer', margin: 0 }}>Alle {d.companies.length} locaties</summary>
            {d.companies.map((x) => <div key={x.id} className="db-regel" role="button" {...naast('bedrijf', x.id)} onClick={() => openBedrijf(x.id)}><span className="m"><b>{x.name}</b></span></div>)}</details>
          </div>
        </div>
      </div>
    </>);
}

function Blok({ titel, icon: I, lijst, rij, leeg, uitleg }) {
  return (
    <div className="card db-blok">
      <div className="db-kop"><I size={17} /><b>{titel}</b><Chip k="mu">{lijst.length}</Chip></div>
      {uitleg && <div className="hint" style={{ margin: '0 0 6px' }}>{uitleg}</div>}
      {lijst.length ? <div className="db-body">{lijst.map(rij)}</div> : <div className="hint">{leeg}</div>}
    </div>);
}

// ---------------------------------------------------------------- Instellingen > Klantdashboards (directie)
export function KlantDashboardsInstellen({ onKlaar }) {
  const [l, setL] = useState(null);
  const [bewerk, setBewerk] = useState(null);
  const laad = () => api('kd.lijst', {}, { quiet: true }).then(setL).catch((e) => setL({ error: e.message, all: [] }));
  useEffect(() => { laad(); }, []);
  if (!l) return <Loading />;
  const weg = async (x) => { if (await ask(`Klantdashboard '${x.name}' verwijderen?`, 'Verwijderen', true) && await act('kd.opslaan', { id: x.id, remove: true }, { msg: 'Verwijderen...' })) laad(); };
  return (
    <Card title="Klantdashboards" icon={LayoutDashboard} right={!bewerk && <Btn s v="p" icon={Plus} onClick={() => setBewerk({ name: '', parentId: null, parentName: '', prefix: '', extra: [], viewers: [], pinned: [] })}>Dashboard toevoegen</Btn>}>
      <div className="hint" style={{ marginTop: 0 }}>Eén overzicht voor een organisatie met meerdere Autotask-bedrijven (bijv. een scholenkoepel met de scholen). Te zien onder Servicedesk &gt; Klantdashboard en in het bedrijfsvenster. De directie ziet alle dashboards; voeg andere collega's toe als kijker.</div>
      {l.error && <Msg kind="warn">{l.error}</Msg>}
      {bewerk ? <Bewerken v={bewerk} close={(ok) => { setBewerk(null); if (ok) { laad(); if (onKlaar) onKlaar(); } }} /> : (l.all || []).map((x) => (
        <div key={x.id} className="card" style={{ padding: 10, marginTop: 8, display: 'flex', gap: 10, alignItems: 'center' }}>
          <span style={{ flex: 1 }}><b>{x.name}</b><div className="hint" style={{ margin: 0 }}>{[x.parentName && `hoofdbedrijf ${x.parentName} (en onderliggende)`, x.prefix && `bedrijven die beginnen met '${x.prefix}'`, x.extra?.length && `${x.extra.length} losse bedrijven`, x.viewers?.length && `kijkers: ${x.viewers.join(', ')}`, x.pinned?.length && `op Mijn dag bij: ${x.pinned.join(', ')}`].filter(Boolean).join(' · ')}</div></span>
          <Btn s onClick={() => setBewerk({ ...x })}>Wijzigen</Btn><Btn s icon={Trash2} onClick={() => weg(x)} /></div>))}
    </Card>);
}

function Bewerken({ v: start, close }) {
  const [v, setV] = useState(start);
  const [q, setQ] = useState('');
  const [lijst, setLijst] = useState([]);
  const [doel, setDoel] = useState('parent');   // waar het gezochte bedrijf heen gaat: hoofdbedrijf of los
  const [mail, setMail] = useState('');
  const [pin, setPin] = useState('');
  const tm = useRef(null);
  const zoek = (x) => { setQ(x); clearTimeout(tm.current); if (x.trim().length < 2) { setLijst([]); return; } tm.current = setTimeout(() => api('sd.bedrijven', { q: x }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => {}), 300); };
  const kies = (b) => { if (doel === 'parent') setV({ ...v, parentId: b.id, parentName: b.name, name: v.name || b.name }); else setV({ ...v, extra: [...(v.extra || []).filter((x) => x.id !== b.id), { id: b.id, name: b.name }] }); setQ(''); setLijst([]); };
  const bewaar = async () => { if (await act('kd.opslaan', v, { msg: 'Opslaan...' })) { toast('Klantdashboard opgeslagen.', 'g'); close(true); } };
  return (
    <div className="card" style={{ padding: 12, marginTop: 8, background: 'var(--bg)' }}>
      <label className="f">Naam</label><input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Naam van de organisatie" style={{ width: 320 }} />
      <label className="f">Hoofdbedrijf {v.parentName && <> : <b>{v.parentName}</b> <button className="linkknop" onClick={() => setV({ ...v, parentId: null, parentName: '' })}>weg</button></>}</label>
      <div className="hint" style={{ margin: 0 }}>Onderliggende bedrijven (parent in Autotask) komen er vanzelf bij.</div>
      <label className="f">Bedrijven die beginnen met (optioneel)</label><input value={v.prefix} onChange={(e) => setV({ ...v, prefix: e.target.value })} placeholder="bijv. CBS " style={{ width: 200 }} />
      <label className="f">Bedrijf zoeken</label>
      <div className="btns" style={{ margin: 0 }}>
        <Kies on={doel === 'parent'} onClick={() => setDoel('parent')}>als hoofdbedrijf</Kies><Kies on={doel === 'los'} onClick={() => setDoel('los')}>als los onderdeel</Kies>
        <div className="ts-zoek" style={{ flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => zoek(e.target.value)} placeholder="Zoek in Autotask..." /></div></div>
      {lijst.length > 0 && <div className="list" style={{ maxHeight: 180, marginTop: 4 }}>{lijst.map((b) => <div key={b.id} className="li" onClick={() => kies(b)}><span className="m"><b>{b.name}</b></span></div>)}</div>}
      {(v.extra || []).length > 0 && <div style={{ marginTop: 6 }}>{v.extra.map((x) => <Chip key={x.id}>{x.name} <button className="linkknop" onClick={() => setV({ ...v, extra: v.extra.filter((y) => y.id !== x.id) })}><X size={11} /></button></Chip>)}</div>}
      <label className="f">Kijkers buiten de directie (e-mailadres)</label>
      <div className="btns" style={{ margin: 0 }}><input value={mail} onChange={(e) => setMail(e.target.value)} placeholder="collega@justdata.nl" style={{ width: 260 }} />
        <Btn s disabled={!mail.includes('@')} onClick={() => { setV({ ...v, viewers: [...new Set([...(v.viewers || []), mail.trim().toLowerCase()])] }); setMail(''); }}>Toevoegen</Btn></div>
      {(v.viewers || []).map((m) => <Chip key={m}>{m} <button className="linkknop" onClick={() => setV({ ...v, viewers: v.viewers.filter((x) => x !== m) })}><X size={11} /></button></Chip>)}
      <label className="f">Op Mijn dag tonen bij (e-mailadres)</label>
      <div className="hint" style={{ margin: 0 }}>Dit dashboard staat dan als blok op de startpagina Mijn dag van deze collega('s); anderen zien het daar niet.</div>
      <div className="btns" style={{ margin: 0 }}><input value={pin} onChange={(e) => setPin(e.target.value)} placeholder="collega@justdata.nl" style={{ width: 260 }} />
        <Btn s disabled={!pin.includes('@')} onClick={() => { setV({ ...v, pinned: [...new Set([...(v.pinned || []), pin.trim().toLowerCase()])] }); setPin(''); }}>Toevoegen</Btn></div>
      {(v.pinned || []).map((m) => <Chip key={m}>{m} <button className="linkknop" onClick={() => setV({ ...v, pinned: v.pinned.filter((x) => x !== m) })}><X size={11} /></button></Chip>)}
      <div className="btns" style={{ marginTop: 10 }}><Btn s v="p" icon={Save} onClick={bewaar}>Opslaan</Btn><Btn s onClick={() => close(false)}>Annuleren</Btn></div>
    </div>);
}

// Bedrijfsvenster: hoort dit bedrijf bij een klantdashboard? (hoofdbedrijf, onderliggend, voorvoegsel of los onderdeel)
export function dashboardVoor(lijst, b) {
  return (lijst || []).find((d) => d.parentId === b.id || (d.parentId != null && d.parentId === b.parentId) || (d.prefix && String(b.companyName || '').startsWith(d.prefix))
    || (d.extra || []).some((x) => x.id === b.id));
}
