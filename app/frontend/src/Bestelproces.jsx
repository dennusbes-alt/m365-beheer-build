// Bestelproces (v2.116.20): één onderdeel in Voorraad van aanvraag tot uitgeleverd. Bestellijst, pakbonnen/facturen, verzendmails en
// track & trace horen bij dezelfde bestelling; elke bestelling hoort bij een ticket, een project(taak), een offerte of de voorraad.
import { useEffect, useRef, useState } from 'react';
import { ClipboardList, FileText, FolderKanban, Link2, Mail, Package, PackageCheck, RefreshCw, Search, ShoppingCart, Ticket, Trash2, Truck, Undo2, Upload, Warehouse } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip } from './ui.jsx';
import { ControleVenster, Levering, PakbonKaart, meldLevering } from './Pakbonnen.jsx';

const naam = (p) => `${p.brand ? `${p.brand} ` : ''}${p.name}`;
const dt = (s) => (s ? String(s).slice(0, 16).replace('T', ' ').split(' ').map((x, i) => (i ? x : x.split('-').reverse().join('-'))).join(' ') : '');
const DOCSOORT = { pakbon: 'Pakbon', factuur: 'Factuur', orderbevestiging: 'Orderbevestiging', orderoverzicht: 'Orderoverzicht', zending: 'Verzendmail', anders: 'Document' };

/** Fasen van het bestelproces, met kleur. */
export const FASEN = [
  ['aangevraagd', 'Aangevraagd', 'nog bestellen'],
  ['besteld', 'Besteld', 'wacht op leverancier'],
  ['bevestigd', 'Bevestigd', 'leverancier bevestigde'],
  ['onderweg', 'Onderweg', 'verzonden / track & trace'],
  ['bezorgd', 'Bezorgd', 'controleer en meld binnen'],
  ['binnen', 'Binnen', 'op voorraad / uitgeleverd'],
];
export function fase(o) {
  if (['geannuleerd', 'retour', 'beschadigd'].includes(o.status)) return 'gestopt';
  if (o.status === 'binnen') return 'binnen';
  if (o.status === 'open') return 'aangevraagd';
  if (o.stage === 'bezorgd' || o.delivery?.status === 'bezorgd') return 'bezorgd';
  if (['verzonden', 'afhaalpunt'].includes(o.stage) || o.delivery?.code || ['onderweg', 'vandaag', 'aangemeld', 'afhaalpunt', 'vertraagd'].includes(o.delivery?.status)) return 'onderweg';
  if (o.stage === 'bevestigd') return 'bevestigd';
  return 'besteld';
}
export function bestemming(o) {
  const off = o.quoteNumber ? ` · offerte ${o.quoteNumber}${o.price != null ? ` (${'€'} ${Number(o.price).toFixed(2).replace('.', ',')} p/st)` : ''}` : '';   // v2.118: bij welke offerte en tegen welke prijs
  if (o.ticketId) return ['ticket', `Ticket ${o.ticketNumber || o.ticketId}`, (o.ticketTitle || '') + off];
  if (o.projectId) return ['project', `Project ${o.projectName || o.projectId}`, (o.taskTitle ? `taak ${o.taskTitle}` : '') + off];
  if (o.quoteNumber) return ['offerte', `Offerte ${o.quoteNumber}`, ''];
  return ['los', 'Voorraad', ''];
}
const BEST_ICON = { ticket: Ticket, project: FolderKanban, offerte: ClipboardList, los: Warehouse };

/** Kleine stappenbalk: waar staat deze bestelling in het proces. */
function Stappen({ f }) {
  const i = FASEN.findIndex(([k]) => k === f);
  return (<span className="bp-stappen" title={FASEN[i]?.[1]}>{FASEN.map(([k, l], j) => <i key={k} className={`${j < i ? 'af' : ''} ${j === i ? `nu bp-${k}` : ''}`} title={l} />)}</span>);
}

export function Bestelproces({ d, laad, acties }) {
  const [filter, setFilter] = useState('');
  const [doel, setDoel] = useState('');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [alleRecent, setAlleRecent] = useState(false);
  const [teControleren, setTeControleren] = useState(0);
  const postvak = useRef(null);
  const inbox = useRef(null);
  const docs = d.docs || {};
  const maandTerug = new Date(Date.now() - 30 * 86400000).toISOString();
  const alle = d.orders.filter((o) => o.status !== 'binnen' || (o.receivedAt || '') >= maandTerug.slice(0, 16));
  const tel = Object.fromEntries(FASEN.map(([k]) => [k, alle.filter((o) => fase(o) === k).length]));
  const past = (o) => (!doel || bestemming(o)[0] === doel) && (!q || `${o.brand} ${o.name} ${o.ticketNumber} ${o.ticketTitle} ${o.projectName} ${o.taskTitle} ${o.quoteNumber} ${o.company} ${o.supplier} ${o.supplierRef} ${o.kenmerk} ${o.delivery?.code || ''}`.toLowerCase().includes(q.toLowerCase()));
  const lijst = alle.filter((o) => (filter ? fase(o) === filter : fase(o) !== 'binnen')).filter(past)
    .sort((a, b) => FASEN.findIndex(([k]) => k === fase(b)) - FASEN.findIndex(([k]) => k === fase(a)) || String(a.at).localeCompare(String(b.at)));
  const recent = alle.filter((o) => fase(o) === 'binnen').filter(past).sort((a, b) => String(b.receivedAt || '').localeCompare(String(a.receivedAt || '')));
  const openDoc = async (id) => { const r = await openModal((close) => <ControleVenster id={id} kan={d.canEdit} close={close} />, { xl: true }); if (r) laad(true); };
  const koppel = async (o) => {
    const r = await openModal((close) => <KoppelVenster o={o} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('vr.koppel', { id: o.id, ...r }, { msg: 'Koppelen...' });
    if (x) { toast(x.warning || 'Gekoppeld.', x.warning ? 'w' : 'g'); laad(true); }
  };
  // v2.118.1: bestellingen die met dezelfde pakbon/verzendmail komen = één levering, in één keer binnen te melden
  const levering = (o) => {
    const id = (o.docs || []).find((x) => ['pakbon', 'zending'].includes(docs[x]?.kind));
    if (!id || o.status !== 'besteld' || o.partOf && !o.shipRef && !o.delivery) return null;
    const mee = d.orders.filter((x) => x.status === 'besteld' && (x.docs || []).includes(id) && !(x.partOf && !x.shipRef && !x.delivery));
    return mee.length > 1 ? { id, mee } : null;
  };
  const rij = (o) => {
        const f = fase(o);
        const lv = levering(o);
        const [bk, bl, bs] = bestemming(o);
        const BI = BEST_ICON[bk];
        return (
          <div key={o.id} className={`bp-rij bp-${f}`}>
            {d.canEdit && o.status === 'open' ? <input type="checkbox" checked={sel.includes(o.id)} onChange={(e) => setSel((s) => (e.target.checked ? [...s, o.id] : s.filter((x) => x !== o.id)))} /> : <span style={{ width: 13 }} />}
            <div className="bp-hoofd">
              <div className="bp-r1">
                <b className="bp-naam">{o.qty}x {naam(o)}</b>
                <span className={`bp-label bp-${f}`}>{FASEN.find(([k]) => k === f)?.[1]}</span>
                <Stappen f={f} />
                {!o.productId && <Chip k="mu" title="Bestaat nog niet in de productlijst; bij binnenkomst kun je de prijzen invullen (of later door sales/administratie)">nieuw product</Chip>}
                {o.partOf && o.status !== 'binnen' && <Chip k="o" title="Deellevering: dit deel moet nog komen">nog te leveren</Chip>}
              </div>
              <div className="bp-r2">
                <button type="button" className={`bp-doel bp-doel-${bk}`} onClick={() => o.status !== 'binnen' && koppel(o)} title={o.status !== 'binnen' ? 'Koppelen aan ticket, project(taak), offerte of voorraad' : bl}>
                  <BI size={12} /> {bl}{bs ? ` · ${bs}` : ''}{o.company ? ` · ${o.company}` : ''}{o.status !== 'binnen' && <Link2 size={11} style={{ marginLeft: 4, opacity: .6 }} />}</button>
                {o.poNumber && <Chip k="b" title="Inkooporder in Autotask">inkooporder {o.poNumber}</Chip>}
                {o.status === 'besteld' && !o.poNumber && o.poError && <Chip k="o" title={o.poError}>geen inkooporder</Chip>}
                {(o.docs || []).map((id) => docs[id] && (
                  <button type="button" key={id} className={`bp-doc bp-doc-${docs[id].kind}`} onClick={() => openDoc(id)} title={`${DOCSOORT[docs[id].kind] || 'Document'}${docs[id].supplier ? ` van ${docs[id].supplier}` : ''} · ${dt(docs[id].received)}`}>
                    {docs[id].kind === 'zending' ? <Truck size={11} /> : <FileText size={11} />} {DOCSOORT[docs[id].kind] || 'Document'}{docs[id].number ? ` ${docs[id].number}` : ''}</button>))}
                {o.status !== 'open' && <Levering d={o.delivery} kort />}
                {o.status === 'besteld' && o.expected && !(o.delivery && o.delivery.date) && <Chip k="mu" title="Verwachte leverdatum volgens de leverancier">verwacht {dt(o.expected)}</Chip>}
                {o.kenmerk && <Chip k="mu" title="Kenmerk van Justdata op de bestelling">kenmerk {o.kenmerk}</Chip>}
              </div>
              <div className="sdq-meta">
                <span>gevraagd door {o.by || 'onbekend'} op {dt(o.at)}</span>
                {o.orderedBy && <span>besteld door {o.orderedBy}{o.supplier ? ` bij ${o.supplier}` : ''}{o.supplierRef ? ` (order ${o.supplierRef})` : ''}</span>}
                {o.receivedAt && <span>binnen {dt(o.receivedAt)}{o.receivedBy ? ` (${o.receivedBy})` : ''}{o.charged ? (o.projectId ? ' · op het project gezet' : o.ticketId ? ' · op het ticket gezet' : '') : ''}</span>}
                {o.note && <span>{o.note}</span>}
                {o.delivery?.important && o.status !== 'binnen' && <span style={{ color: 'var(--or)' }}>{o.delivery.important}</span>}
              </div>
            </div>
            {o.status !== 'binnen' && <div className="btns" style={{ margin: 0 }}>
              {d.canEdit && o.status === 'open' && <Btn s icon={Truck} onClick={() => acties.besteld([o.id])}>Besteld</Btn>}
              {d.canEdit && o.status === 'besteld' && <Btn s icon={Undo2} onClick={() => acties.besteld([o.id], true)} title="Terug naar te bestellen" />}
              {o.status === 'open' && <Btn s icon={Mail} onClick={async () => { if (await act('vr.bestelmail', { id: o.id }, { msg: 'E-mail aan sales versturen...' })) toast('Sales is per e-mail ingelicht.', 'g'); }} title="Sales (opnieuw) per e-mail inlichten" />}
              <Btn s icon={Link2} onClick={() => koppel(o)} title="Koppelen aan ticket, project(taak), offerte of voorraad" />
              {lv && <Btn s v={f === 'bezorgd' ? 'p' : undefined} icon={PackageCheck} onClick={async () => { if (await meldLevering(lv.mee, `${DOCSOORT[docs[lv.id].kind]} ${docs[lv.id].number || ''}`.trim())) laad(true); }}
                title={`Zelfde levering: ${lv.mee.map((x) => `${x.qty}x ${naam(x)}`).join(', ')}. Alles in één keer binnen melden.`}>Hele levering ({lv.mee.length})</Btn>}
              <Btn s v={f === 'bezorgd' && !lv ? 'p' : undefined} icon={PackageCheck} onClick={() => acties.ontvangen(o)} title={f === 'bezorgd' ? 'Bezorgd volgens de vervoerder: controleer en meld binnen' : 'Binnengekomen: op voorraad en op het ticket/project'}>{lv ? 'Alleen deze' : 'Binnen'}</Btn>
              {o.status === 'open' && (o.ticketId || o.projectId) && <Btn s icon={Package} onClick={() => acties.ontvangen(o, true)}
                title="Ligt al op voorraad: niets bestellen, direct op het ticket/project (de voorraad wordt bijgewerkt)">Uit voorraad</Btn>}
              <Btn s icon={Trash2} onClick={() => acties.weg(o)} title="Van de bestellijst halen" />
            </div>}
          </div>);
  };
  const doelen = [['', 'Alles'], ['ticket', 'Tickets'], ['project', 'Projecten'], ['offerte', 'Offertes'], ['los', 'Voorraad']];

  return (
    <div className="mg-kaart bp vr-bestel">
      <div className="headrow" style={{ marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <b className="bp-titel"><ShoppingCart size={17} /> Bestelproces</b>
        <span className="hint" style={{ margin: 0, flex: '1 1 320px' }}>Van aanvraag tot uitgeleverd: pakbonnen, facturen, verzendmails en track &amp; trace komen vanzelf bij de bestelling, die hoort bij een ticket, project(taak), offerte of de voorraad.</span>
        <div className="btns" style={{ margin: 0 }}>
          <Btn s icon={RefreshCw} onClick={() => inbox.current?.nalopen()} title="Nieuwe pakbonnen, facturen en verzendmails nu uit het postvak halen">Postvak nalopen</Btn>
          <Btn s icon={Upload} onClick={() => inbox.current?.inlezen()} title="PDF of foto van een pakbon of factuur inlezen">Pakbon/factuur inlezen</Btn>
        </div>
      </div>
      <div className="bp-fasen">{FASEN.map(([k, l, s]) => (
        <button type="button" key={k} className={`bp-fase bp-${k} ${filter === k ? 'on' : ''} ${tel[k] ? '' : 'leeg'}`} onClick={() => setFilter(filter === k ? '' : k)}>
          <b>{tel[k]}</b><span>{l}</span><em>{k === 'binnen' ? 'laatste 30 dagen' : s}</em></button>))}</div>

      {teControleren > 0 && <button type="button" className="bp-controle" onClick={() => postvak.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>
        <FileText size={15} /> {teControleren} pakbon(nen)/verzendbericht(en) uit het postvak te controleren <span>naar het postvak ↓</span></button>}

      <div className="bp-kop"><ShoppingCart size={16} /> Bestellijst <span>{alle.filter((o) => fase(o) !== 'binnen').length} open</span></div>
      <div className="bp-filterbalk">
        <div className="rk-pills" style={{ margin: 0 }}>{doelen.map(([k, l]) => <button type="button" key={k} className={doel === k ? 'on' : ''} onClick={() => setDoel(k)}>{l}</button>)}</div>
        <label className="bp-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product, ticket, project, offerte, leverancier of track & trace..." /></label>
        {filter && <button type="button" className="linkknop" onClick={() => setFilter('')}>alle open bestellingen</button>}
        {d.canEdit && <AllesVink ids={lijst.filter((o) => o.status === 'open').map((o) => o.id)} value={sel} onChange={setSel} label="Te bestellen selecteren" />}
      </div>
      {d.canEdit && sel.length > 0 && <div className="sdq-bulk"><b>{sel.length} gekozen</b><Btn s v="p" icon={Truck} onClick={async () => { await acties.besteld(sel); setSel([]); }}>Besteld</Btn></div>}

      {!lijst.length && <div className="hint" style={{ margin: '6px 0' }}>{filter || doel || q ? 'Geen bestellingen in deze selectie.' : 'Niets onderweg of te bestellen op dit moment. Collega\'s zetten hier wat er besteld moet worden (bij een ticket of project via Voorraad / bestellen, of met Iets laten bestellen); hardware uit een definitieve offerte komt er vanzelf op.'}</div>}
      {FASEN.filter(([k]) => k !== 'binnen').reverse().map(([k, l, sub]) => {   // per stap een kop, zodat direct duidelijk is wat onderweg is
        const groep = lijst.filter((o) => fase(o) === k);
        return groep.length > 0 && (<div key={k} className="bp-groep">
          <div className={`bp-groepkop bp-${k}`}><b>{l}</b><span>{groep.length}</span><em>{sub}</em></div>
          {groep.map(rij)}
        </div>);
      })}
      {!filter && recent.length > 0 && <>
        <div className="bp-sub"><PackageCheck size={15} /> Recent binnengekomen <span className="hint" style={{ margin: 0 }}>laatste 30 dagen · {recent.length}</span></div>
        {(alleRecent ? recent : recent.slice(0, 5)).map(rij)}
        {recent.length > 5 && <button type="button" className="linkknop" onClick={() => setAlleRecent(!alleRecent)}>{alleRecent ? 'Minder tonen' : `Alle ${recent.length} tonen`}</button>}
      </>}

      <div ref={postvak} className="bp-postvak">
        <PakbonKaart ref={inbox} ingebed onChange={() => laad(true)} onTel={setTeControleren} />
      </div>
    </div>);
}

/** Bestemming van een bestelling kiezen: ticket, project (en taak), offerte of los op voorraad. */
export function KoppelVenster({ o, close }) {
  const [soort, setSoort] = useState(o.ticketId ? 'ticket' : o.projectId ? 'project' : o.quoteNumber ? 'offerte' : 'ticket');
  const [q, setQ] = useState('');
  const [tickets, setTickets] = useState([]);
  const [ticket, setTicket] = useState(null);
  const [projecten, setProjecten] = useState(null);
  const [pid, setPid] = useState(o.projectId ? String(o.projectId) : '');
  const [taken, setTaken] = useState([]);
  const [taak, setTaak] = useState(o.taskId ? String(o.taskId) : '');
  const [offerte, setOfferte] = useState({ quoteNumber: o.quoteNumber || '', company: o.company || '' });
  useEffect(() => {
    if (soort !== 'ticket' || q.trim().length < 3) { setTickets([]); return undefined; }
    const t = setTimeout(() => api('sd.zoek', { q }, { quiet: true }).then((r) => setTickets(r.tickets || [])).catch((e) => toast(`Tickets zoeken lukte niet: ${e.message}`, 'e')), 350);
    return () => clearTimeout(t);
  }, [q, soort]);
  useEffect(() => { if (soort === 'project' && !projecten) api('pr.overzicht', {}, { quiet: true }).then((r) => setProjecten(r.projects || [])).catch((e) => { setProjecten([]); toast(`Projecten ophalen lukte niet: ${e.message}`, 'e'); }); }, [soort]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setTaken([]); if (pid) api('pr.project', { id: Number(pid) }, { quiet: true }).then((r) => setTaken((r.tasks || []).filter((t) => !t.done))).catch(() => setTaken([])); }, [pid]);
  const klaar = soort === 'ticket' ? !!ticket : soort === 'project' ? !!pid : soort === 'offerte' ? !!offerte.quoteNumber.trim() : true;
  const opslaan = () => close(soort === 'ticket' ? { kind: 'ticket', ticketId: ticket.id }
    : soort === 'project' ? { kind: 'project', projectId: Number(pid), taskId: taak ? Number(taak) : null }
      : soort === 'offerte' ? { kind: 'offerte', ...offerte } : { kind: 'los' });
  return (<div style={{ minWidth: 520 }}>
    <h3 style={{ marginTop: 0 }}>Waar hoort {o.qty}x {naam(o)} bij?</h3>
    <div className="hint" style={{ marginTop: 0 }}>Bij binnenkomst komt het product vanzelf op het ticket of project (taak in de omschrijving), zodat het gefactureerd wordt. Pakbon, verzendmail en track &amp; trace blijven bij deze bestelling.</div>
    <div className="rk-pills" style={{ margin: '8px 0 12px' }}>{[['ticket', 'Ticket', Ticket], ['project', 'Project of projecttaak', FolderKanban], ['offerte', 'Offerte', ClipboardList], ['los', 'Voorraad (los)', Package]].map(([k, l, I]) =>
      <button type="button" key={k} className={soort === k ? 'on' : ''} onClick={() => setSoort(k)}><I size={13} style={{ verticalAlign: -2, marginRight: 4 }} />{l}</button>)}</div>
    {soort === 'ticket' && <>
      <label className="f">Ticket zoeken (nummer, onderwerp of contactpersoon)</label>
      <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setTicket(null); }} placeholder="bijv. T20261201.0012 of 'laptop'" />
      <div className="list" style={{ maxHeight: 240, overflow: 'auto', marginTop: 6 }}>{tickets.map((t) => (
        <button type="button" key={t.id} className={`li ${ticket?.id === t.id ? 'on' : ''}`} style={{ width: '100%', textAlign: 'left' }} onClick={() => setTicket(t)}>
          <Ticket size={14} /><span className="m"><b>{t.number}</b> {t.title}<div className="hint" style={{ margin: 0 }}>{[t.company, t.status].filter(Boolean).join(' · ')}</div></span></button>))}</div>
      {ticket && <Msg kind="info">Gekozen: {ticket.number} {ticket.title}</Msg>}
    </>}
    {soort === 'project' && <>
      <label className="f">Project</label>
      <select value={pid} onChange={(e) => { setPid(e.target.value); setTaak(''); }}>
        <option value="">{projecten ? 'Kies een project...' : 'Projecten ophalen...'}</option>
        {(projecten || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.company ? ` (${p.company})` : ''}</option>)}</select>
      {pid && <><label className="f">Projecttaak (optioneel, bijv. de oplevering)</label>
        <select value={taak} onChange={(e) => setTaak(e.target.value)}><option value="">Het project zelf</option>
          {taken.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select></>}
    </>}
    {soort === 'offerte' && <>
      <label className="f">Offertenummer</label><input value={offerte.quoteNumber} onChange={(e) => setOfferte({ ...offerte, quoteNumber: e.target.value })} />
      <label className="f">Klant</label><input value={offerte.company} onChange={(e) => setOfferte({ ...offerte, company: e.target.value })} />
      <div className="hint">Na akkoord op de offerte koppel je de bestelling aan het project of ticket waarop het geleverd wordt.</div>
    </>}
    {soort === 'los' && <div className="hint">Gaat bij binnenkomst gewoon op voorraad.</div>}
    <div className="btns" style={{ marginTop: 14 }}><Btn v="p" icon={Link2} disabled={!klaar} onClick={opslaan}>Koppelen</Btn><Btn onClick={() => close(null)}>Annuleren</Btn></div>
  </div>);
}
