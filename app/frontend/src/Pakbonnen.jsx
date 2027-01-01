// Pakbonnen, facturen en verzendberichten (Voorraad): automatisch ingelezen uit het pakbonnenpostvak of zelf geüpload.
// Wat niet zeker is, staat onder 'Te controleren': nalopen, corrigeren en verwerken (alles komt als 'besteld' op de bestellijst).
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, Copy, ExternalLink, Eye, EyeOff, FileText, Inbox, PackageCheck, Plus, RefreshCw, Scissors, Truck, Undo2, Upload, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';

const SOORT = { pakbon: 'Pakbon', factuur: 'Factuur', orderbevestiging: 'Orderbevestiging', orderoverzicht: 'Orderoverzicht', zending: 'Verzendbericht', anders: 'Overig' };
const STATUS = { aangemeld: 'aangemeld', onderweg: 'onderweg', vandaag: 'vandaag bezorgd', bezorgd: 'bezorgd', afhaalpunt: 'ligt bij afhaalpunt', vertraagd: 'vertraagd', onbekend: '' };
const dag = (s) => {
  if (!s) return '';
  const d = new Date(`${String(s).slice(0, 10)}T12:00:00`);
  if (Number.isNaN(d.getTime())) return s;
  const nu = new Date(); nu.setHours(12, 0, 0, 0);
  const n = Math.round((d - nu) / 86400000);
  if (n === 0) return 'vandaag';
  if (n === 1) return 'morgen';
  if (n === -1) return 'gisteren';
  return d.toLocaleDateString('nl-NL', { weekday: 'short', day: 'numeric', month: 'short' });
};
const tijd = (s) => (s ? String(s).slice(0, 16).replace('T', ' ').split(' ').map((x, i) => (i ? x : x.split('-').reverse().join('-'))).join(' ') : '');
const leesBestand = (f) => new Promise((ok, fout) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = fout; r.readAsDataURL(f); });
const openUrl = (url) => url && act('open.url', { url }, { nobusy: true, quiet: true });

const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast('Track & trace-code gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));

/** Levering bij een bestelling: vervoerder, leverdatum/tijdvak, status en wat belangrijk is (geen overkill), en de track & trace-code
 *  met de vervoerder erbij (klik = volgen bij de vervoerder als de mail een link had, anders kopiëren). */
export function Levering({ d, kort }) {
  if (!d) return null;
  const k = d.status === 'bezorgd' ? 'g' : d.status === 'vertraagd' || d.status === 'afhaalpunt' ? 'o' : 'b';
  const tekst = [d.carrier, d.status === 'bezorgd' ? ['bezorgd', d.date && dag(d.date), d.window].filter(Boolean).join(' ')
    : d.pickup ? 'af te halen bij de leverancier'
    : d.date ? `${dag(d.date)}${d.window ? ` ${d.window}` : ''}` : STATUS[d.status] || 'onderweg',
    d.status && !['bezorgd', 'onderweg', 'onbekend', 'aangemeld'].includes(d.status) && d.date ? STATUS[d.status] : ''].filter(Boolean).join(' · ');
  return (<>
    <Chip k={k} title={d.important || undefined}>
      <Truck size={11} style={{ verticalAlign: -1, marginRight: 3 }} />{tekst}</Chip>
    {d.code && <span className="vr-tt" title={`Track & trace${d.carrier ? ` van ${d.carrier}` : ''}`}>
      <span className="vr-tt-v">{d.carrier || 'Vervoerder onbekend'}</span>
      {d.url ? <button type="button" className="vr-tt-c" onClick={() => openUrl(d.url)} title="Volgen bij de vervoerder">{d.code}</button> : <span className="vr-tt-c">{d.code}</span>}
      <button type="button" className="vr-tt-k" onClick={() => kopieer(d.code)} title="Code kopiëren" aria-label="Code kopiëren"><Copy size={11} /></button></span>}
    {d.url && !d.code && <button type="button" className="linkknop" onClick={() => openUrl(d.url)} title="Track & trace">volgen</button>}
    {d.important && !kort && <span className="hint" style={{ margin: 0, color: 'var(--or)' }}><AlertTriangle size={11} style={{ verticalAlign: -1 }} /> {d.important}</span>}
  </>);
}

/** Leverstand van een bestelling (los van besteld/binnen): bevestigd door de leverancier, verzonden, bij afhaalpunt, bezorgd. */
export const STAND = {
  besteld: ['besteld', 'g'], bevestigd: ['bevestigd door leverancier', 'g'], verzonden: ['verzonden', 'b'],
  afhaalpunt: ['ligt bij afhaalpunt', 'o'], bezorgd: ['bezorgd: meld Binnen', 'g'],
};

/** v2.160: hoe zeker de app is en waarop dat steunt. Hoog = zelf verwerkt, midden = voorstel (een klik), laag = nalopen. */
const ANKER = { order: 'ordernummer', levering: 'leveringsnummer', po: 'inkoopordernummer', tt: 'track & trace', ticket: 'ticketnummer', po1: 'enige open inkooporder' };
export function Zeker({ c, tekst }) {
  if (!c?.level) return null;
  const [label, k] = { hoog: ['zeker', 'g'], midden: ['voorstel', 'b'], laag: ['twijfel', 'o'] }[c.level] || ['', 'mu'];
  const a = (c.anchor || []).map((x) => ANKER[x] || x).join(', ');
  return <Chip k={k} title={c.why || undefined}>{tekst || label}{a ? ` · ${a}` : ''}</Chip>;
}

/** v2.118.1: een hele levering (pakbon/verzendmail met meerdere producten) in één keer binnen melden. Alles staat aangevinkt;
 *  wat er niet in de doos zat vink je uit of geef je een lager aantal (de rest blijft dan op de bestellijst staan). */
export function LeveringBinnen({ orders, titel, close }) {
  const [rij, setRij] = useState(() => Object.fromEntries(orders.map((o) => [o.id, { on: !!o.productId, qty: o.qty }])));
  const [hervat, setHervat] = useState(true);
  const zet = (id, k, v) => setRij((r) => ({ ...r, [id]: { ...r[id], [k]: v } }));
  const gekozen = orders.filter((o) => rij[o.id]?.on && o.productId);
  const zonder = orders.filter((o) => !o.productId);
  const tickets = gekozen.some((o) => o.ticketNumber);
  return (
    <div style={{ minWidth: 620 }}>
      <h3 style={{ marginTop: 0 }}>Levering binnen melden{titel ? `: ${titel}` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Loop de doos na en vink af wat er echt in zit. Minder gekregen? Pas het aantal aan: de rest blijft op de bestellijst staan. Alles gaat op voorraad en direct op het ticket of project waarvoor het besteld is.</div>
      {orders.map((o) => {
        const r = rij[o.id] || {};
        const doel = o.ticketNumber ? `ticket ${o.ticketNumber}` : o.projectName ? `project ${o.projectName}` : 'voorraad';
        return (
          <div key={o.id} className="sdq-rij" style={{ alignItems: 'center', gap: 10, opacity: o.productId ? 1 : 0.7 }}>
            <input type="checkbox" disabled={!o.productId} checked={!!r.on} onChange={(e) => zet(o.id, 'on', e.target.checked)} />
            <div style={{ flex: 1 }}><b>{[o.brand, o.name].filter(Boolean).join(' ')}</b> <span className="hint">besteld {o.qty} · gaat naar {doel}</span>
              {!o.productId && <div className="hint" style={{ margin: 0, color: 'var(--or)' }}>Nieuw product: meld deze los binnen met de knop Binnen bij de bestelling (product en prijzen kiezen).</div>}</div>
            {o.productId && <label className="hint" style={{ margin: 0 }}>aantal binnen <input type="number" min={1} max={o.qty} value={r.qty} disabled={!r.on} style={{ width: 64 }}
              onChange={(e) => zet(o.id, 'qty', e.target.value)} /></label>}
          </div>);
      })}
      {tickets && <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={hervat} onChange={(e) => setHervat(e.target.checked)} /><span>Tickets die op dit product wachtten <b>hervatten</b></span></label>}
      {zonder.length > 0 && <Msg kind="warn">{zonder.length} bestelling(en) met een nieuw product meld je los binnen; die blijven tot dan op de bestellijst staan.</Msg>}
      <div className="btns" style={{ marginTop: 12 }}>
        <Btn v="p" icon={PackageCheck} disabled={!gekozen.length} onClick={() => close({ resume: tickets && hervat, items: gekozen.map((o) => ({ id: o.id, qty: Math.min(o.qty, Math.max(1, parseInt(rij[o.id].qty, 10) || 1)) })) })}>
          {gekozen.length} bestelling(en) binnen melden</Btn>
        <Btn onClick={() => close(null)}>Annuleren</Btn>
      </div>
    </div>);
}

/** Venster openen, binnen melden en de uitkomst tonen. Geeft true als er iets binnen is gemeld. */
export async function meldLevering(orders, titel) {
  const open = orders.filter((o) => o.status === 'besteld');
  if (!open.length) { toast('Alles uit deze levering is al binnen gemeld.', 'g'); return false; }
  const r = await openModal((close) => <LeveringBinnen orders={open} titel={titel} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('vr.binnen.alles', r, { msg: `${r.items.length} bestelling(en) binnen melden...` });
  if (!x) return false;
  const nietOp = x.ok.filter((o) => o.chargeError);   // audit C2: op voorraad, maar niet op het ticket/project
  x.ok.filter((o) => o.linkError).forEach((o) => toast(`Let op: ${o.linkError}.`, 'w'));
  toast(`${x.ok.length} bestelling(en) binnen gemeld.${nietOp.length ? ` Let op: ${nietOp.map((o) => o.chargeError).join('; ')}; staat bij 'Jij bent aan zet' om alsnog te doen.` : ''}${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length || nietOp.length ? 'w' : 'g');
  return x.ok.length > 0;
}

/** Kaart bovenaan Voorraad: te controleren documenten, recent ingelezen, uploaden en postvak nu nalopen. */
export const PakbonKaart = forwardRef(function PakbonKaart({ onChange, ingebed, onTel }, ref) {
  const [d, setD] = useState(null);
  const [alles, setAlles] = useState(false);
  const bestand = useRef(null);
  const nuRef = useRef(null);
  // v2.121.10: knoppen bovenaan de bestellijst gebruiken dezelfde acties (postvak nalopen, pakbon/factuur inlezen)
  useImperativeHandle(ref, () => ({ nalopen: () => nuRef.current?.(), inlezen: () => bestand.current?.click() }), []);
  const laad = (fresh) => api('vr.pb.lijst', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, docs: [] }));
  useEffect(() => { laad(false); const t = setInterval(() => laad(false), 60000); return () => clearInterval(t); }, []);
  const aantalControle = (d?.docs || []).filter((x) => x.status === 'controle').length;
  useEffect(() => { onTel?.(aantalControle); }, [aantalControle]);
  if (!d) return null;
  const controle = d.docs.filter((x) => x.status === 'controle');
  // v2.121.9: actief = er komt nog iets binnen (open bestellingen) of het kon niet worden uitgelezen; per zending/pakbon alleen het
  // nieuwste bericht (statusupdates van dezelfde zending niet nog eens). De rest (afgehandeld, genegeerd, dubbel, verborgen) zit ingeklapt.
  const gezien = new Set();
  const actief = d.docs.filter((x) => {
    if (x.status === 'controle' || x.hidden || (x.statusUpdate && !x.statusOnly)) return false;   // automatisch via mail blijft zichtbaar
    if (!(x.status === 'fout' || (x.status === 'verwerkt' && x.openOrders > 0))) return false;
    const k = `${x.kind}|${[...(x.orderIds || [])].sort().join(',') || x.id}`;
    if (gezien.has(k)) return false;
    gezien.add(k);
    return true;
  });
  const rest = d.docs.filter((x) => x.status !== 'controle' && !actief.includes(x));
  const verberg = async (ids, undo) => { if (await act('vr.pb.verberg', { ids, undo: !!undo }, { nobusy: true })) laad(true); };
  const klaar = () => { laad(true); onChange?.(); };

  const nalopen = async (x) => {
    const r = await openModal((close) => <ControleVenster id={x.id} kan={d.canProcess} close={close} />, { xl: true });
    if (r) klaar();
  };
  const upload = async (e) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    if (f.size > 10 * 1024 * 1024) { toast('Het bestand is groter dan 10 MB.', 'e'); return; }
    const data = await leesBestand(f);
    const x = await act('vr.pb.upload', { name: f.name, data }, { msg: `${f.name} uitlezen (dit duurt even)...` });
    if (!x) return;
    klaar();
    const c = x.docs.filter((y) => y.status === 'controle');
    toast(c.length ? `${c.length} document(en) te controleren.` : x.docs.some((y) => y.status === 'verwerkt') ? 'Ingelezen en verwerkt: staat als besteld op de bestellijst.' : 'Geen pakbon, factuur of verzendbericht gevonden in dit bestand.', c.length ? 'w' : 'g');
    if (c.length === 1) nalopen(c[0]);
  };
  const nu = async () => {
    const x = await act('vr.pb.nu', {}, { msg: 'Pakbonnenpostvak nalopen...' });
    if (x) { toast(x.count ? `${x.count} nieuw bericht(en) ingelezen.` : 'Geen nieuwe berichten.', 'g'); klaar(); }
  };
  nuRef.current = nu;
  const ongedaan = async (x) => {
    if (!await ask(`Verwerking van ${SOORT[x.kind] || 'dit document'} ${x.number || ''} ongedaan maken?\n\nNieuwe bestellingen gaan van de bestellijst, gekoppelde bestellingen worden weer zoals ze waren. Een inkooporder in Autotask blijft staan.`, 'Ongedaan maken')) return;
    if (await act('vr.pb.ongedaan', { id: x.id }, { msg: 'Terugdraaien...' })) klaar();
  };
  const terug = async (x) => { if (await act('vr.pb.negeer', { id: x.id, undo: true }, { msg: 'Bijwerken...' })) klaar(); };
  const bevestig = async (x) => {   // v2.160: voorstel (zekerheid midden, geen twijfel) in een klik verwerken
    const y = await act('vr.pb.bevestig', { id: x.id }, { msg: 'Voorstel verwerken...' });
    if (!y) return;
    if (y.doc?.poError || y.doc?.errors?.length) toast(`Let op: ${[y.doc.poError, ...(y.doc.errors || [])].filter(Boolean).join('; ')}`, 'w');
    klaar();
  };
  const opnieuw = async (x) => {
    const y = await act('vr.pb.opnieuw', { id: x.id }, { msg: 'Mail opnieuw uitlezen (dit duurt even)...' });
    if (y) { toast(y.ok ? 'Opnieuw uitgelezen.' : 'Lukte weer niet; de reden staat in de lijst.', y.ok ? 'g' : 'w'); klaar(); }
  };
  const binnen = async (x) => {   // v2.118.1: alles uit deze pakbon/verzendmail in één keer binnen melden
    const y = await api('vr.pb.doc', { id: x.id }).catch((e) => { toast(e.message, 'e'); return null; });
    if (!y) return;
    const ids = new Set((y.doc.orderIds || []).filter((i) => !(y.doc.backorder || []).includes(i)));
    if (await meldLevering(y.orders.filter((o) => ids.has(o.id)), `${SOORT[x.kind] || ''} ${x.number || ''}`.trim())) klaar();
  };
  const regel = (x, knop) => (
    <div key={x.id} className="sdq-rij" style={{ alignItems: 'center' }}>
      <div className="sdq-hoofd" style={{ cursor: knop ? 'pointer' : 'default' }} onClick={knop ? () => nalopen(x) : undefined}>
        <div className="sdq-titel" style={{ flexWrap: 'wrap' }}>{x.kind === 'zending' ? <Truck size={14} /> : <FileText size={14} />} <b>{SOORT[x.kind] || x.kind}{x.number ? ` ${x.number}` : ''}</b>
          {(x.supplierMatch || x.supplier) && <span> van {x.supplierMatch || x.supplier}</span>}
          {x.status === 'controle' && (x.confidence?.level
            ? <Zeker c={x.confidence} tekst={x.confidence.level === 'midden' ? 'voorstel klaar'
              : x.confidence.level === 'laag' ? (x.kind === 'zending' && !x.lineCount ? 'bestelling kiezen' : x.unsure ? `${x.unsure} van ${x.lineCount} regel(s) nalopen` : 'nalopen') : undefined} />
            : <Chip k="o">{x.kind === 'zending' && !x.lineCount ? 'bestelling kiezen' : x.unsure ? `${x.unsure} van ${x.lineCount} regel(s) nalopen` : 'nalopen'}</Chip>)}
          {x.busy && <Chip k="mu">wordt verwerkt door {x.busy.by}</Chip>}
          {x.status === 'verwerkt' && <Chip k="g">{x.confirmed ? 'voorstel bevestigd' : 'verwerkt'}{x.processedBy ? ` door ${x.processedBy}` : ''}</Chip>}
          {x.status === 'genegeerd' && <Chip k="mu">genegeerd</Chip>}
          {x.status === 'dubbel' && <Chip k="mu" title="Hetzelfde document of dezelfde zending als een eerder bericht: niets dubbel gedaan">{x.statusUpdate ? 'statusupdate' : 'al ontvangen'}</Chip>}
          {x.status === 'verwerkt' && x.statusUpdate && <Chip k="b" title={x.confidence?.why || undefined}>{x.statusOnly ? 'automatisch via mail' : 'statusupdate'}</Chip>}
          {x.status === 'fout' && <Chip k="r" title={x.error}>niet uitgelezen</Chip>}
          {x.poError && <Chip k="o" title={x.poError}>geen inkooporder</Chip>}
          {x.delivery && <Levering d={x.delivery} kort />}</div>
        <div className="sdq-meta">
          <span>{x.source === 'upload' ? `zelf ingelezen door ${x.fromName || 'onbekend'}` : `mail van ${x.fromName || x.from || 'onbekend'}`} · {tijd(x.received)}</span>
          {x.subject && x.source !== 'upload' && <span>{x.subject}</span>}
          {x.orderRef && <span>order {x.orderRef}</span>}
          {x.lineCount > 0 && <span>{x.lineCount} regel(s)</span>}
          {x.status === 'controle' && x.confidence?.why && <span>{x.confidence.why}</span>}
          {x.note && <span style={{ color: 'var(--or)' }}>{x.note}</span>}
          {x.delivery?.important && <span style={{ color: 'var(--or)' }}>{x.delivery.important}</span>}
          {x.error && <span style={{ color: 'var(--or)' }}>{x.status === 'fout' ? `Niet uitgelezen: ${x.error}` : x.error}</span>}
        </div>
      </div>
      <div className="btns" style={{ margin: 0 }}>
        {knop && x.confirmable && d.canProcess && !x.busy && <Btn s icon={Check} onClick={() => bevestig(x)} title={x.confidence?.why || 'Het voorstel van de app verwerken'}>Voorstel bevestigen</Btn>}
        {knop && <Btn s icon={CheckCircle2} onClick={() => nalopen(x)}>Nalopen</Btn>}
        {x.canRetry && d.canProcess && <Btn s icon={RefreshCw} onClick={() => opnieuw(x)} title="De mail opnieuw uit het postvak halen en uitlezen">Opnieuw proberen</Btn>}
        {x.openOrders > 0 && <Btn s icon={PackageCheck} onClick={() => binnen(x)}
          title="Alles uit deze levering in één keer binnen melden (afvinken wat er in de doos zit)">Binnen melden ({x.openOrders})</Btn>}
        {x.status === 'verwerkt' && <Btn s icon={FileText} onClick={() => nalopen(x)} title="Bekijken" />}
        {x.status === 'verwerkt' && d.canProcess && <Btn s icon={Undo2} onClick={() => ongedaan(x)} title="Verwerking ongedaan maken" />}
        {x.status === 'genegeerd' && x.kind !== 'anders' && <Btn s icon={Undo2} onClick={() => terug(x)} title="Toch controleren" />}
        {x.status !== 'controle' && (x.hidden
          ? <Btn s icon={Eye} onClick={() => verberg([x.id], true)} title="Weer tonen bij de actieve berichten" />
          : actief.includes(x) && <Btn s icon={EyeOff} onClick={() => verberg([x.id])} title="Verbergen: afgehandeld of niet van toepassing (de bestelling blijft gewoon staan)" />)}
      </div>
    </div>);

  return (
    <div className={ingebed ? `bp-inbox ${controle.length ? 'let' : ''}` : 'mg-kaart vr-pakbon'}>
      <div className="headrow" style={{ marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
        <b style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Inbox size={16} /> {ingebed ? 'Binnengekomen pakbonnen, facturen en verzendmails' : 'Pakbonnen, facturen en verzending'} {controle.length > 0 && <Chip k="o">{controle.length} te controleren</Chip>}</b>
        <div className="btns" style={{ margin: 0 }}>
          <input ref={bestand} type="file" accept=".pdf,.jpg,.jpeg,.png" style={{ display: 'none' }} onChange={upload} />
          <Btn s icon={Upload} onClick={() => bestand.current?.click()} title="PDF of foto van een pakbon of factuur inlezen">Pakbon/factuur inlezen</Btn>
          {d.box && <Btn s icon={RefreshCw} onClick={nu} title={`Postvak ${d.box} nu nalopen${d.lastCheck ? ` (laatst ${d.lastCheck})` : ''}`}>Postvak nalopen</Btn>}
        </div>
      </div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.box && <div className="hint" style={{ margin: '0 0 6px' }}>Stel bij Servicedesk &gt; Instellingen &gt; E-mail het postvak voor pakbonnen en facturen in; dan leest de app alles wat leveranciers daarheen sturen (of wat je doorstuurt) vanzelf uit.</div>}
      {d.box && !d.mailReady && <div className="hint" style={{ margin: '0 0 6px', color: 'var(--or)' }}>E-mail is nog niet ingericht (Instellingen &gt; E-mail en Agenda): het postvak kan nog niet gelezen worden.</div>}
      {controle.length > 0
        ? <><div className="hint" style={{ margin: '0 0 6px' }}>De app verwerkt alleen zelf wat zeker is: een ordernummer, inkoopordernummer, track & trace of ticketnummer én het product kloppen. Klopt een voorstel, klik dan Voorstel bevestigen; bij twijfel loop je het na en pas je aan waar nodig.</div>{controle.map((x) => regel(x, true))}</>
        : <div className="hint" style={{ margin: 0 }}>Niets te controleren. {d.box ? `Wat in ${d.box} binnenkomt, wordt automatisch uitgelezen; wat zeker is, staat direct als besteld op de bestellijst.` : ''}</div>}
      {actief.length > 0 && <div style={{ marginTop: 10 }}>
        <div className="bp-inbox-kop"><b>Loopt nog</b> <span className="hint" style={{ margin: 0 }}>{actief.length} · leveringen die nog binnen moeten komen. Klaar of niet van toepassing? Verberg het met het oogje.</span>
          {actief.length > 1 && <button type="button" className="linkknop" onClick={() => verberg(actief.map((x) => x.id))}>alles verbergen</button>}</div>
        {actief.map((x) => regel(x, false))}
      </div>}
      {rest.length > 0 && <div style={{ marginTop: 8 }}>
        <button type="button" className="linkknop" onClick={() => setAlles(!alles)}>{alles ? 'Afgehandeld en verborgen inklappen' : `Afgehandeld en verborgen (${rest.length})`}</button>
        {alles && rest.slice(0, 25).map((x) => regel(x, false))}
      </div>}
    </div>);
});

export function ControleVenster({ id, kan, close }) {
  const [d, setD] = useState(null);
  const [regels, setRegels] = useState([]);
  const [lev, setLev] = useState('');
  const [nieuweLev, setNieuweLev] = useState({ name: '', phone: '' });
  const [orders, setOrders] = useState([]);
  useEffect(() => {
    api('vr.pb.doc', { id }, { quiet: true }).then((x) => {
      setD(x);
      setRegels(x.doc.lines.map((l) => ({ ...l, productId: l.productId || '', orderId: l.orderId || '', price: l.price ?? '', cost: l.cost ?? '' })));
      setLev(x.doc.supplierId ? String(x.doc.supplierId) : x.doc.supplier ? 'nieuw' : '');
      setNieuweLev({ name: x.doc.supplier || '', phone: '' });
      setOrders(x.doc.orderIds || []);
    }).catch((e) => setD({ error: e.message }));
  }, [id]);
  if (!d) return <div style={{ minWidth: 500 }}><Loading text="Document ophalen en vergelijken met de bestellijst..." /></div>;
  if (d.error) return <div><Msg kind="err">{d.error}</Msg><div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn></div></div>;
  const doc = d.doc;
  const alleen = doc.status !== 'controle' || !kan;
  const zet = (i, k, v) => setRegels((rs) => rs.map((r) => (r.i === i ? { ...r, [k]: v } : r)));
  const pdf = doc.attachmentId ? <Btn s icon={ExternalLink} onClick={() => act('vr.pb.pdf', { id: doc.id }, { msg: 'Bijlage openen...' })}>{doc.file || 'Bijlage'} openen</Btn> : null;
  const negeer = async () => {
    if (!await ask('Dit document negeren? Er gebeurt niets mee (later terug te halen via Recent ingelezen).', 'Negeren')) return;
    if (await act('vr.pb.negeer', { id: doc.id }, { msg: 'Bijwerken...' })) close(true);
  };
  const kop = (
    <div className="headrow" style={{ marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
      <div><h3 style={{ margin: 0 }}>{SOORT[doc.kind] || doc.kind}{doc.number ? ` ${doc.number}` : ''}</h3>
        <div className="hint" style={{ margin: 0 }}>{[doc.supplier && `van ${doc.supplier}`, doc.orderRef && `order ${doc.orderRef}`, doc.date && `datum ${doc.date.split('-').reverse().join('-')}`,
          doc.source === 'upload' ? `ingelezen door ${doc.fromName}` : `mail van ${doc.fromName || doc.from}`].filter(Boolean).join(' · ')}</div></div>
      <div className="btns" style={{ margin: 0 }}>{pdf}</div>
    </div>);
  const zeker = doc.confidence?.level && (doc.status === 'controle' || doc.confidence.level === 'hoog' || doc.statusOnly) && (
    <div className="hint" style={{ margin: '0 0 8px', display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
      <Zeker c={doc.confidence} /> <span>{doc.confidence.why}</span></div>);

  const zending = doc.kind === 'zending';
  const geenProduct = zending || doc.kind === 'orderoverzicht';   // product en prijzen bij Binnen
  const regelErbij = () => setRegels((rs) => [...rs, { i: Math.max(-1, ...rs.map((r) => r.i), ...doc.lines.map((l) => l.i)) + 1, brand: '', name: '', model: '', sku: '', qty: 1, cost: '', price: '', action: 'nieuw', productId: '', orderId: '', reasons: [] }]);
  const levKaart = zending && (
    <div className="card" style={{ padding: 10, marginBottom: 10 }}>
      <Levering d={doc.delivery} />
      {doc.delivery?.code && <div className="hint" style={{ margin: '4px 0 0' }}>Track & trace: {doc.delivery.code}</div>}
      {doc.note && <div className="hint" style={{ margin: '4px 0 0' }}>{doc.note}</div>}
    </div>);
  if (zending && !regels.length) {
    const kies = d.orders.filter((o) => o.status === 'besteld' || orders.includes(o.id));
    const bewaar = async () => {
      if (await act('vr.pb.verwerk', { id: doc.id, orderIds: orders }, { msg: 'Levering bij de bestelling(en) zetten...' })) close(true);
    };
    return (
      <div style={{ minWidth: 560 }}>
        {kop}
        {zeker}
        {levKaart}
        <b>Bij welke bestelling(en) hoort deze zending?</b>
        {!kies.length && <div className="hint">Er staat niets op besteld. Zit er iets in dat nog niet op de bestellijst staat? Voeg het hieronder toe; het komt dan als besteld op de lijst.</div>}
        {kies.map((o) => (
          <label key={o.id} className="sdq-rij" style={{ alignItems: 'center', cursor: alleen ? 'default' : 'pointer' }}>
            <input type="checkbox" disabled={alleen} checked={orders.includes(o.id)} onChange={(e) => setOrders(e.target.checked ? [...orders, o.id] : orders.filter((x) => x !== o.id))} />
            <span><b>{o.qty}x {[o.brand, o.name].filter(Boolean).join(' ')}</b> <span className="hint">{[o.supplier && `bij ${o.supplier}`, o.supplierRef && `order ${o.supplierRef}`, o.ticketNumber && `ticket ${o.ticketNumber}`].filter(Boolean).join(' · ')}</span>
              {o.delivery && <> <Levering d={o.delivery} /></>}</span>
          </label>))}
        <div className="foot">
          {!alleen && <Btn v="p" icon={CheckCircle2} disabled={!orders.length} onClick={bewaar}>Bij {orders.length || ''} bestelling(en) zetten</Btn>}
          {!alleen && <Btn icon={Plus} onClick={regelErbij} title="Wat in de zending zit en nog niet op de bestellijst staat">Product toevoegen (nieuwe bestelling)</Btn>}
          {!alleen && <Btn icon={X} onClick={negeer}>Negeren</Btn>}
          <Btn onClick={() => close(null)}>Sluiten</Btn>
        </div>
      </div>);
  }

  const verwerk = async () => {
    const fout = regels.find((r) => !['overslaan', 'nalevering'].includes(r.action) && (!(Number(r.qty) > 0) || (r.action === 'order' && !r.orderId) || (r.action === 'nieuw' && !r.productId && !String(r.name || '').trim())));
    if (fout) { toast(`Regel ${fout.i + 1}: vul aantal en product in, of kies Overslaan.`, 'e'); return; }
    if (!geenProduct && !lev && !await ask('Er is geen leverancier gekozen: dan komt er geen inkooporder in Autotask. Toch verwerken?', 'Verwerken')) return;
    const body = {
      id: doc.id,
      lines: regels.map((r) => ({ i: r.i, action: r.action, orderId: r.action === 'order' ? r.orderId : null, productId: r.action === 'nieuw' && r.productId ? Number(r.productId) : r.action === 'order' ? (r.productId ? Number(r.productId) : null) : null,
        brand: r.brand, name: r.name, model: r.model, sku: r.sku, qty: Number(r.qty) || 0, cost: r.cost === '' ? null : Number(r.cost), price: r.price === '' ? null : Number(r.price) })),
      ...(zending ? { orderIds: orders } : {}),
      ...(zending ? {} : lev === 'nieuw' ? { newSupplier: nieuweLev } : lev ? { supplierId: Number(lev), supplierName: d.suppliers.find((x) => String(x.id) === lev)?.name } : {}),
    };
    const x = await act('vr.pb.verwerk', body, { msg: 'Op de bestellijst zetten en inkooporder in Autotask aanmaken...' });
    if (x) {
      const y = x.doc;
      if (y.poError || y.errors?.length) toast(`Let op: ${[y.poError, ...(y.errors || [])].filter(Boolean).join('; ')}`, 'w');   // de gewone melding komt al uit het activiteitenlog
      close(true);
    }
  };
  const restApart = (r, o) => setRegels((rs) => {
    const i = Math.max(-1, ...rs.map((x) => x.i), ...doc.lines.map((l) => l.i)) + 1;
    const rest = Number(r.qty) - Number(o.qty);
    return [...rs.map((x) => (x.i === r.i ? { ...x, qty: o.qty } : x)),
      { ...r, i, qty: rest, action: 'nieuw', orderId: '', splitOf: r.splitOf ?? r.i, extra: true, reasons: [`rest van regel ${r.i + 1}: kies een andere bestelling, Nieuwe bestelling of Overslaan`] }];
  });
  const orderNaam = (o) => `${o.qty}x ${[o.brand, o.name].filter(Boolean).join(' ')} (${o.status === 'open' ? 'nog bestellen' : o.status === 'binnen' ? 'al binnen' : 'besteld'}${o.ticketNumber ? `, ticket ${o.ticketNumber}` : ''})`;
  const PH = { brand: 'Merk', name: 'Product', model: 'Type', sku: 'Artikelnr.', qty: 'Aantal', cost: 'Inkoop', price: 'Verkoop' };
  const inp = (r, k, w, type = 'text') => <input type={type} value={r[k] ?? ''} placeholder={PH[k]} title={PH[k]} disabled={alleen} style={{ width: w }} onChange={(e) => zet(r.i, k, e.target.value)} />;

  return (
    <div style={{ minWidth: 820 }}>
      {kop}
      {zeker}
      {levKaart}
      {zending && <div className="hint" style={{ margin: '0 0 8px' }}>Verzendmail zonder pakbon of factuur. Wat nieuw is, komt als besteld op de bestellijst (zonder product); bij Binnen kies of maak je het product en vul je de prijzen in.</div>}
      {doc.note && !zending && <Msg kind="warn">{doc.note}</Msg>}
      {doc.countReason && doc.status === 'controle' && <Msg kind="warn"><b>Mogelijk niet compleet.</b> {doc.countReason}</Msg>}
      {doc.notInDoc?.length > 0 && <Msg kind="info">Nog niet in deze levering van dezelfde order (blijft op de bestellijst staan): {doc.notInDoc.join(', ')}.</Msg>}
      {doc.status === 'verwerkt' && <Msg kind="info">Verwerkt {tijd(doc.processedAt)} door {doc.processedBy}.{doc.poError ? ` Geen inkooporder: ${doc.poError}` : ''}</Msg>}
      {!zending && <div className="card" style={{ padding: 10, marginBottom: 10 }}>
        <b>Leverancier</b>{doc.supplierReason && doc.status === 'controle' && <span className="hint" style={{ color: 'var(--or)' }}> · {doc.supplierReason}</span>}
        <div style={{ display: 'flex', gap: 8, marginTop: 4, flexWrap: 'wrap' }}>
          <select value={lev} disabled={alleen} onChange={(e) => setLev(e.target.value)} style={{ maxWidth: 320 }}>
            <option value="">Geen (geen inkooporder)</option>
            {d.suppliers.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            <option value="nieuw">+ Nieuwe leverancier aanmaken</option>
          </select>
          {lev === 'nieuw' && <><input placeholder="Naam leverancier" value={nieuweLev.name} disabled={alleen} onChange={(e) => setNieuweLev({ ...nieuweLev, name: e.target.value })} style={{ width: 220 }} />
            <input placeholder="Telefoon (optioneel)" value={nieuweLev.phone} disabled={alleen} onChange={(e) => setNieuweLev({ ...nieuweLev, phone: e.target.value })} style={{ width: 160 }} /></>}
        </div>
      </div>}
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%' }}>
          <thead><tr><th>Aantal</th><th>Merk / product / type / artikelnr.</th><th style={{ textAlign: 'right' }}>Inkoop</th><th>Wat doen we ermee?</th></tr></thead>
          <tbody>{regels.map((r) => {
            const nieuwProduct = r.action === 'nieuw' && !r.productId;
            return (
              <tr key={r.i} style={r.reasons?.length && doc.status === 'controle' ? { background: '#fff8ec' } : undefined}>
                <td style={{ verticalAlign: 'top' }}>{inp(r, 'qty', 56, 'number')}</td>
                <td style={{ verticalAlign: 'top' }}>
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>{inp(r, 'brand', 90)}{inp(r, 'name', 220)}{inp(r, 'model', 100)}{inp(r, 'sku', 100)}</div>
                  {r.reasons?.length > 0 && doc.status === 'controle' && <div className="hint" style={{ margin: '3px 0 0', color: 'var(--or)' }}><AlertTriangle size={11} style={{ verticalAlign: -1 }} /> {r.reasons.join(' · ')}</div>}
                  {!r.reasons?.length && r.conf && doc.status === 'controle' && <div style={{ marginTop: 3 }}><Zeker c={{ level: r.conf, anchor: r.anchor }}
                    tekst={r.conf === 'midden' ? (r.action !== 'order' ? 'voorstel: nieuwe bestelling' : r.anchor?.length ? 'voorstel' : 'voorstel: op product, zonder nummer') : undefined} /></div>}
                  {r.splitOf != null && <div className="hint" style={{ margin: '3px 0 0' }}>Deel van regel {r.splitOf + 1} op het document{r.extra ? ' (meer dan besteld)' : ''}: verdeeld over de bestellingen.</div>}
                </td>
                <td style={{ verticalAlign: 'top', textAlign: 'right' }}>{inp(r, 'cost', 80, 'number')}</td>
                <td style={{ verticalAlign: 'top' }}>
                  <select value={r.action === 'order' ? `o:${r.orderId}` : r.action} disabled={alleen} style={{ maxWidth: 380 }}
                    onChange={(e) => { const v = e.target.value; if (v.startsWith('o:')) { zet(r.i, 'action', 'order'); zet(r.i, 'orderId', v.slice(2)); } else zet(r.i, 'action', v); }}>
                    {d.orders.map((o) => <option key={o.id} value={`o:${o.id}`}>Bij bestelling: {orderNaam(o)}</option>)}
                    <option value="nieuw">Nieuwe bestelling (besteld, onderweg)</option>
                    {(r.notInShipment || r.action === 'nalevering') && <option value="nalevering">Nog te leveren (zit niet in deze levering)</option>}
                    <option value="overslaan">{r.notInShipment ? 'Overslaan (staat al op de bestellijst)' : 'Overslaan'}</option>
                  </select>
                  {(() => {   // v2.118.1: meer stuks dan de gekozen bestelling: de rest als eigen regel (nooit stil kwijt)
                    const o = r.action === 'order' && d.orders.find((x) => x.id === r.orderId);
                    if (!o || !(Number(r.qty) > Number(o.qty))) return null;
                    return <div className="hint" style={{ margin: '3px 0 0', color: 'var(--or)' }}>{r.qty} stuks, de bestelling is {o.qty}.{!alleen && <> <button type="button" className="linkknop" onClick={() => restApart(r, o)}><Scissors size={11} /> Rest apart ({Number(r.qty) - Number(o.qty)})</button></>}</div>;
                  })()}
                  {(r.left > 0 || r.ordered > 0 || r.expected) && <div className="hint" style={{ margin: '3px 0 0' }}>
                    {[r.ordered > 0 && `besteld ${r.ordered}`, r.notInShipment ? 'niet in deze levering' : r.qty > 0 && `nu ${r.qty}`, r.left > 0 && `nog te leveren ${r.left}`, r.expected && `verwacht ${dag(r.expected)}`].filter(Boolean).join(' · ')}
                    {r.left > 0 && !r.notInShipment && doc.kind === 'pakbon' ? ' (de rest komt als eigen regel op de bestellijst)' : ''}</div>}
                  {r.action === 'nieuw' && <div style={{ marginTop: 4 }}>
                    <select value={r.productId ? String(r.productId) : ''} disabled={alleen} style={{ maxWidth: 380 }} onChange={(e) => zet(r.i, 'productId', e.target.value)}>
                      <option value="">{geenProduct ? 'Nog geen product (kiezen bij Binnen)' : 'Nieuw product aanmaken in Autotask'}</option>
                      {d.products.map((p) => <option key={p.id} value={p.id}>{p.name}{p.sku ? ` (${p.sku})` : ''}</option>)}
                    </select>
                    {nieuwProduct && !geenProduct && <div style={{ marginTop: 4 }} className="hint">Verkoopprijs {inp(r, 'price', 80, 'number')}</div>}
                  </div>}
                </td>
              </tr>);
          })}</tbody>
        </table>
      </div>
      {!alleen && <button type="button" className="linkknop" style={{ marginTop: 6 }} onClick={regelErbij}>+ Regel toevoegen</button>}
      <div className="foot">
        {!alleen && <Btn v="p" icon={CheckCircle2} onClick={verwerk}>Verwerken: op de bestellijst als besteld</Btn>}
        {doc.status === 'verwerkt' && ['pakbon', 'zending', 'factuur'].includes(doc.kind) && (() => {
          const ids = new Set((doc.orderIds || []).filter((i) => !(doc.backorder || []).includes(i)));
          const open = d.orders.filter((o) => ids.has(o.id) && o.status === 'besteld');
          return open.length > 0 && <Btn v="p" icon={PackageCheck} onClick={async () => { if (await meldLevering(open, `${SOORT[doc.kind]} ${doc.number || ''}`.trim())) close(true); }}>Levering binnen melden ({open.length})</Btn>;
        })()}
        {!alleen && <Btn icon={X} onClick={negeer}>Negeren</Btn>}
        {doc.status === 'controle' && !kan && <span className="hint">Verwerken doen sales en de directie.</span>}
        <Btn onClick={() => close(null)}>Sluiten</Btn>
      </div>
    </div>);
}
