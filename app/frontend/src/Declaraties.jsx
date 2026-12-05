// Declaraties (v2.74): iedereen declareert snel (klein knopje bovenin, venster met omschrijving, bedrag, datum en bijlagen); de
// administratie ziet alles in het onderdeel Declaraties en handelt af of wijst af (met reden; de medewerker krijgt een e-mail).
import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, CheckCircle2, Clock, Layers, Download, PackagePlus, Paperclip, Receipt, RefreshCw, RotateCcw, Search, Settings, Ticket, Trash2, X, XCircle } from 'lucide-react';
import { TicketKiezen } from './ActiefTicket.jsx';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Chip, Loading, csv } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';

const STATUS = { open: ['Open', 'o'], afgehandeld: ['Afgehandeld', 'g'], afgewezen: ['Afgewezen', 'r'] };
const eur = (v) => (v == null || v === '' ? '' : `€ ${Number(v).toFixed(2).replace('.', ',')}`);
const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1).replace('.', ',')} MB` : `${Math.max(1, Math.round(n / 1024))} kB`);
const vandaag = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const lees = (f) => new Promise((ok, fout) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = fout; r.readAsDataURL(f); });

// ---------------------------------------------------------------- knopje bovenin + venster
export async function declareren(ticket = null) {
  const r = await openModal((close) => <Declareren close={close} begin={ticket} />, { wide: true });
  return r;
}

// Optioneel: voor welk ticket (klant) je iets kocht. Nooit verplicht; doorbelasten doe je later, bij het afhandelen van het ticket.
function VoorTicket({ ticket, zet }) {
  const [actief, setActief] = useState(null);
  useEffect(() => { api('tl.actief', {}, { quiet: true, nobusy: true }).then((x) => setActief(x?.ticket && x.ticket.soort !== 'taak' ? x.ticket : null)).catch(() => {}); }, []);
  const kies = async () => {
    const x = await openModal((close) => <TicketKiezen close={close} titel="Voor welk ticket heb je dit gekocht?" uitleg="Optioneel. Bij het afhandelen van het ticket zet je het dan met een klik als kosten op het ticket van de klant." />, { wide: true });
    if (x && x.soort === 'taak') { toast('Kies een ticket (geen projecttaak).', 'e'); return; }
    if (x) zet(x);
  };
  return (
    <div className="dc-ticket">
      <span className="dc-ticket-l"><Ticket size={14} /> Voor een klant gekocht? <small>(optioneel)</small></span>
      {ticket ? <span className="chip pu">{ticket.number} · {String(ticket.title || '').slice(0, 40)}{ticket.company ? ` · ${ticket.company}` : ''}
        <button type="button" onClick={() => zet(null)} title="Weghalen" style={{ border: 0, background: 'none', cursor: 'pointer', padding: 0, marginLeft: 4 }}><X size={12} /></button></span>
        : <>{actief && <button type="button" className="linkknop" onClick={() => zet(actief)}>voor {actief.number} (waar je nu aan werkt)</button>}
          <button type="button" className="linkknop" onClick={kies}>{actief ? 'of ander ticket' : 'ticket kiezen'}</button></>}
    </div>);
}

function Declareren({ close, begin = null }) {
  const [ticket, setTicket] = useState(begin);
  const [tekst, setTekst] = useState('');
  const [bedrag, setBedrag] = useState('');
  const [datum, setDatum] = useState(vandaag());
  const [files, setFiles] = useState([]);
  const [bezig, setBezig] = useState(false);
  const [mijn, setMijn] = useState(null);
  const inp = useRef(null);
  const verversMijn = () => api('dc.lijst', {}, { quiet: true }).then((r) => setMijn((r.declarations || []).filter((x) => x.mine).slice(0, 6))).catch(() => setMijn([]));
  useEffect(() => { verversMijn(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const voeg = (lijst) => {   // eerst kopiëren: de FileList van het invoerveld wordt daarna leeggemaakt
    const nieuw = [...(lijst || [])];
    setFiles((f) => [...f, ...nieuw.filter((x) => !f.some((y) => y.name === x.name && y.size === x.size))].slice(0, 10));
  };
  const groot = files.find((f) => f.size > 25 * 1048576);
  const dien = async () => {
    setBezig(true);
    try {
      const bestanden = await Promise.all(files.map(async (f) => ({ name: f.name, type: f.type, data: await lees(f) })));
      const r = await act('dc.nieuw', { text: tekst.trim(), amount: bedrag, date: datum, files: bestanden, ticket }, { msg: files.length ? 'Declaratie en bijlagen versturen...' : 'Declaratie versturen...' });
      if (r) { toast(r.mailError ? `Declaratie opgeslagen. Let op: ${r.mailError}` : 'Declaratie ingediend; de administratie heeft een e-mail gekregen.', r.mailError ? 'e' : 'g'); close(r.declaration || true); }
    } finally { setBezig(false); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Receipt size={18} />Declareren</h3>
      <label className="f">Wat declareer je?</label>
      <textarea rows={3} autoFocus value={tekst} onChange={(e) => setTekst(e.target.value)} style={{ width: '100%' }}
        placeholder="Bijv.: parkeren bij Bakkerij De Korenaar (installatie nieuwe laptops), of: HDMI-kabel gekocht voor klant X" />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Bedrag (optioneel)</label><input inputMode="decimal" value={bedrag} onChange={(e) => setBedrag(e.target.value)} placeholder="bijv. 7,50" style={{ width: 130 }} /></div>
        <div><label className="f">Datum</label><input type="date" value={datum} max={vandaag()} onChange={(e) => setDatum(e.target.value)} /></div>
      </div>
      <VoorTicket ticket={ticket} zet={setTicket} />
      <label className="f">Bijlagen (bon, foto, factuur)</label>
      <div className="dc-drop" onClick={() => inp.current?.click()} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); voeg(e.dataTransfer.files); }}>
        <Paperclip size={15} /> Sleep bestanden hierheen of klik om te kiezen (meerdere mogen)
        <input ref={inp} type="file" multiple hidden onChange={(e) => { voeg(e.target.files); e.target.value = ''; }} />
      </div>
      {files.length > 0 && <div className="dc-files">{files.map((f, i) => (
        <span key={`${f.name}${i}`} className={`dc-file${f.size > 25 * 1048576 ? ' te' : ''}`}><Paperclip size={12} />{f.name} <small>{kb(f.size)}</small>
          <button type="button" onClick={() => setFiles((x) => x.filter((_, j) => j !== i))} title="Weghalen"><X size={12} /></button></span>))}</div>}
      {groot && <Msg kind="warn">{groot.name} is groter dan 25 MB.</Msg>}
      <div className="hint" style={{ marginTop: 6 }}>De administratie krijgt een e-mail met je omschrijving en de bijlagen. Wordt de declaratie afgewezen, dan krijg je een e-mail met de reden.</div>
      {mijn && mijn.length > 0 && <>
        <label className="f" style={{ marginTop: 12 }}>Mijn laatste declaraties</label>
        <div className="dc-mijn">{mijn.map((x) => (
          <div key={x.id}><Chip k={STATUS[x.status]?.[1]}>{STATUS[x.status]?.[0]}</Chip> <span className="hint" style={{ margin: 0 }}>{x.date?.split('-').reverse().join('-')}</span> {x.text.slice(0, 70)}{x.amount != null ? ` · ${eur(x.amount)}` : ''}
            {x.status === 'afgewezen' && x.reason && <div className="hint" style={{ margin: '2px 0 0', color: 'var(--rd)' }}>Reden: {x.reason}</div>}
            <DoorBelast x={x} klaar={verversMijn} /></div>))}</div></>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={bezig || tekst.trim().length < 3 || !!groot} onClick={dien}><Receipt size={14} /> {bezig ? 'Versturen...' : 'Declaratie indienen'}</button></div>
    </>);
}

// ---------------------------------------------------------------- onderdeel Declaraties (administratie)
export default function Declaraties() {
  const [d, setD] = useState(null);
  const [st, setSt] = useState('open');
  const [q, setQ] = useState('');
  const [wie, setWie] = useState('');
  const [sel, setSel] = useState([]);
  const [sort, setSort] = useState(['ts', -1]);
  const laad = (fresh) => api('dc.lijst', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ declarations: [], error: e.message }));
  useEffect(() => { laad(true); const x = setInterval(() => laad(false), 60000); return () => clearInterval(x); }, []);
  const alle = d?.declarations || [];
  const mensen = useMemo(() => [...new Set(alle.map((x) => x.byName))].sort(), [d]); // eslint-disable-line react-hooks/exhaustive-deps
  const ql = q.trim().toLowerCase();
  const lijst = alle.filter((x) => (st === 'alle' || x.status === st) && (!wie || x.byName === wie) && (!ql || `${x.text} ${x.byName} ${x.reason || ''}`.toLowerCase().includes(ql)))
    .sort((a, b) => { const [k, r] = sort; const va = k === 'ts' ? a.date + a.at : a[k] ?? ''; const vb = k === 'ts' ? b.date + b.at : b[k] ?? ''; return (typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb), 'nl')) * r; });
  const th = (k, l) => <th className="sorteer" onClick={() => setSort(([a, r]) => [k, a === k ? -r : 1])}>{l}{sort[0] === k ? (sort[1] > 0 ? ' ▲' : ' ▼') : ''}</th>;
  const klaar = async (ids) => {
    const note = ids.length === 1 ? await openModal((close) => <Reden titel="Declaratie afhandelen" label="Notitie (optioneel)" knop="Afgehandeld" verplicht={false} close={close} />) : '';
    if (note == null) return;
    for (const id of ids) { if (!await act('dc.afhandelen', { id, note }, { msg: 'Afhandelen...' })) break; }
    toast(`${ids.length} declaratie(s) afgehandeld.`, 'g'); setSel([]); laad(true);
  };
  const afwijzen = async (x) => {
    const reden = await openModal((close) => <Reden titel={`Afwijzen: ${x.text.slice(0, 60)}`} label={`Reden (${x.byName} krijgt deze tekst per e-mail)`} knop="Afwijzen" close={close} />);
    if (!reden) return;
    const r = await act('dc.afwijzen', { id: x.id, reason: reden }, { msg: 'Afwijzen...' });
    if (r) { toast(r.mailError ? `Afgewezen. Let op: e-mail niet verstuurd (${r.mailError}).` : `Afgewezen; ${x.byName} heeft een e-mail met de reden gekregen.`, r.mailError ? 'e' : 'g'); laad(true); }
  };
  const open = (x, f) => act('dc.bijlage', { id: x.id, idx: f.idx }, { msg: 'Bijlage openen...' });
  const som = lijst.reduce((n, x) => n + (Number(x.amount) || 0), 0);
  if (!d) return <div className="klanten breed"><Loading text="Declaraties ophalen..." /></div>;
  return (
    <div className="klanten breed">
      <Hero icon={Receipt} titel="Declaraties" sub="Ingediend door de medewerkers. Afhandelen of afwijzen kan hier of met de knoppen in de e-mail."
        acties={<><Btn icon={Download} onClick={() => csv(`declaraties-${vandaag()}.csv`, [['Datum', 'Medewerker', 'Omschrijving', 'Bedrag', 'Status', 'Door', 'Wanneer', 'Reden/notitie'],
          ...lijst.map((x) => [x.date, x.byName, x.text, x.amount ?? '', STATUS[x.status]?.[0], x.doneBy || '', x.doneAt || '', x.reason || x.note || ''])])}>CSV</Btn>
          <Btn icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></>}>
        {[['open', 'Open', Clock, 'o'], ['afgehandeld', 'Afgehandeld', CheckCircle2, 'g'], ['afgewezen', 'Afgewezen', XCircle, 'r'], ['alle', 'Alle declaraties', Layers, 'c']].map(([k, l, I, kl]) => {
          const xs = alle.filter((x) => k === 'alle' || x.status === k);
          const bedrag = xs.reduce((n, x) => n + (Number(x.amount) || 0), 0);
          return <Kpi key={k} icon={I} n={xs.length} l={l} s={bedrag ? eur(bedrag) : 'geen bedrag'} k={k === 'open' && !xs.length ? 'g' : kl} on={st === k} onClick={() => { setSt(k); setSel([]); }} />;
        })}
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.configured && <Msg kind="warn">Er is nog niemand ingesteld die declaraties afhandelt; de e-mails worden dan niet verstuurd. De directie stelt dit hieronder in.</Msg>}
      <AdministratieInstellen />
      <div className="btns" style={{ margin: '10px 0', alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in omschrijving of medewerker..." /></div>
        <select value={wie} onChange={(e) => setWie(e.target.value)} style={{ width: 'auto' }}><option value="">Alle medewerkers</option>{mensen.map((m) => <option key={m}>{m}</option>)}</select>
      </div>
      {sel.length > 0 && <div className="sdq-bulk"><b>{sel.length} gekozen</b><Btn s v="p" icon={CheckCircle2} onClick={() => klaar(sel)}>Afgehandeld</Btn><Btn s icon={X} onClick={() => setSel([])}>Selectie opheffen</Btn></div>}
      <Card title={`${lijst.length} declaratie(s)${som ? ` · ${eur(som)}` : ''}`} icon={Receipt}>
        <table style={{ width: '100%' }}>
          <thead><tr>{st === 'open' && <th style={{ width: 28 }}><AllesVink ids={lijst.map((x) => x.id)} value={sel} onChange={setSel} label="" /></th>}
            {th('ts', 'Datum')}{th('byName', 'Medewerker')}{th('text', 'Omschrijving')}{th('amount', 'Bedrag')}<th>Bijlagen</th>{th('status', 'Status')}<th /></tr></thead>
          <tbody>{lijst.map((x) => (
            <tr key={x.id}>
              {st === 'open' && <td><input type="checkbox" checked={sel.includes(x.id)} onChange={(e) => setSel((s) => (e.target.checked ? [...s, x.id] : s.filter((y) => y !== x.id)))} /></td>}
              <td style={{ whiteSpace: 'nowrap' }}>{x.date?.split('-').reverse().join('-')}<div className="hint" style={{ margin: 0 }}>ingediend {x.at}</div></td>
              <td>{x.byName}</td>
              <td style={{ maxWidth: 420 }}><div style={{ whiteSpace: 'pre-wrap' }}>{x.text}</div>
                {x.status !== 'open' && <div className="hint" style={{ margin: '3px 0 0', color: x.status === 'afgewezen' ? 'var(--rd)' : undefined }}>
                  {x.status === 'afgewezen' ? 'Afgewezen' : 'Afgehandeld'} door {x.doneBy} · {x.doneAt}{x.via === 'e-mail' ? ' (via e-mail)' : ''}{x.reason ? ` · reden: ${x.reason}` : ''}{x.note ? ` · ${x.note}` : ''}</div>}
                {x.mailError && <div className="hint" style={{ margin: '3px 0 0', color: 'var(--or)' }}>E-mail niet verstuurd: {x.mailError}</div>}
                <DoorBelast x={x} klaar={() => laad(true)} /></td>
              <td style={{ whiteSpace: 'nowrap' }}><b>{eur(x.amount)}</b></td>
              <td>{x.files.map((f) => <button key={f.idx} type="button" className="dc-bijl" onClick={() => open(x, f)} title="Openen"><Paperclip size={12} />{f.name}</button>)}</td>
              <td><Chip k={STATUS[x.status]?.[1]}>{STATUS[x.status]?.[0]}</Chip></td>
              <td style={{ whiteSpace: 'nowrap' }}>{x.status === 'open' && <div className="btns" style={{ margin: 0 }}>
                <Btn s v="p" icon={Check} onClick={() => klaar([x.id])}>Afgehandeld</Btn><Btn s icon={XCircle} onClick={() => afwijzen(x)}>Afwijzen</Btn></div>}</td>
            </tr>))}</tbody></table>
        {!lijst.length && <div className="hint" style={{ padding: 10 }}>{st === 'open' ? 'Geen open declaraties.' : 'Niets gevonden.'}</div>}
      </Card>
    </div>);
}

function Reden({ titel, label, knop, close, verplicht = true }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3>{titel}</h3>
      <label className="f">{label}</label>
      <textarea rows={4} autoFocus value={t} onChange={(e) => setT(e.target.value)} style={{ width: '100%' }} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className={`btn ${knop === 'Afwijzen' ? 'd' : 'p'}`} disabled={verplicht && t.trim().length < 3} onClick={() => close(t.trim())}>{knop}</button></div>
    </>);
}

// Directie: wie handelt de declaraties af (e-mailadres), geen namen in de code
function AdministratieInstellen() {
  const [r, setR] = useState(null);
  const [open, setOpen] = useState(false);
  const [v, setV] = useState('');
  const [mag, setMag] = useState(false);
  useEffect(() => {
    api('dc.instellingen', {}, { quiet: true }).then((x) => { setR(x); setV((x.administratie || []).join(', ')); }).catch(() => {});
    api('app.rol', {}, { quiet: true }).then((x) => setMag(!!x.directie)).catch(() => {});
  }, []);
  if (!r || !mag) return null;
  const bewaar = async () => { const x = await act('dc.instellingen', { set: v }, { msg: 'Opslaan...' }); if (x) { setR(x); setOpen(false); toast('Opgeslagen.', 'g'); } };
  return (
    <div className="hint" style={{ margin: '6px 0' }}><Settings size={12} style={{ verticalAlign: -2 }} /> Declaraties gaan naar: <b>{(r.administratie || []).join(', ') || 'nog niemand'}</b>
      {!open && <> · <button type="button" className="linkknop" onClick={() => setOpen(true)}>wijzigen</button></>}
      {open && <div className="btns" style={{ marginTop: 4 }}><input value={v} onChange={(e) => setV(e.target.value)} placeholder="e-mailadres van de administratie (meerdere met een komma)" style={{ flex: 1, minWidth: 320 }} />
        <Btn s v="p" onClick={bewaar}>Opslaan</Btn><Btn s icon={Trash2} onClick={() => setOpen(false)}>Annuleren</Btn></div>}
      <div style={{ marginTop: 2 }}>Deze persoon ziet in de app alleen Facturatie en Declaraties (geen Autotask-account nodig).</div></div>);
}

// ---------------------------------------------------------------- declaratie als kosten op het ticket van de klant (v2.85)
// Nooit verplicht. Bijv. een kabel in de winkel om de hoek gekocht: bij het afhandelen van het ticket zet je hem met een klik op het
// ticket (bestaand product of losse kosten), zodat de klant hem betaalt. Nooit van de voorraad.
export async function opTicket(x, ticket = null) {
  const r = await openModal((close) => <OpTicket x={x} begin={ticket || x.ticket || null} close={close} />, { wide: true });
  return r;
}

function DoorBelast({ x, klaar }) {
  if (x.charged) {
    return <div className="hint" style={{ margin: '3px 0 0', color: 'var(--gr)' }}><PackagePlus size={12} style={{ verticalAlign: -2 }} /> Op ticket <b>{x.charged.number}</b>: {x.charged.qty}x {x.charged.name} ({eur(x.charged.amount)} aan de klant)
      {' '}<button type="button" className="linkknop" onClick={async () => { if (await act('dc.product.weg', { id: x.id }, { msg: 'Terugdraaien...' })) { toast('Teruggedraaid: de kosten staan niet meer op het ticket.', 'g'); klaar(); } }}><RotateCcw size={11} /> terugdraaien</button></div>;
  }
  if (x.status === 'afgewezen') return null;   // wie het mag (indiener, administratie, directie) controleert de backend
  return <div className="hint" style={{ margin: '3px 0 0' }}>{x.ticket ? <>Voor {x.ticket.number}{x.ticket.company ? ` (${x.ticket.company})` : ''} · </> : null}
    <button type="button" className="linkknop" onClick={async () => { if (await opTicket(x)) klaar(); }}><PackagePlus size={11} /> als kosten op {x.ticket ? 'dit' : 'een'} ticket zetten</button></div>;
}

function OpTicket({ x, begin, close }) {
  const [ticket, setTicket] = useState(begin);
  const [d, setD] = useState(null);
  const [soort, setSoort] = useState('los');
  const [pid, setPid] = useState('');
  const [q, setQ] = useState('');
  const [naam, setNaam] = useState(String(x.text || '').split('\n')[0].slice(0, 100));
  const [aantal, setAantal] = useState(1);
  const [incl, setIncl] = useState(true);
  const bedrag = Number(x.amount) || 0;
  const kost = Math.round(((incl ? bedrag / 1.21 : bedrag) / Math.max(1, Number(aantal) || 1)) * 100) / 100;
  const [prijs, setPrijs] = useState('');
  useEffect(() => { if (ticket) api('vr.ticket', { ticketId: ticket.id }, { quiet: true }).then(setD).catch(() => setD({ products: [] })); }, [ticket?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const product = (d?.products || []).find((p) => String(p.id) === pid);
  useEffect(() => { if (product) setPrijs(String(product.price || '').replace('.', ',')); }, [pid]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = async () => {
    const t = await openModal((c2) => <TicketKiezen close={c2} titel="Op welk ticket?" uitleg="Het ticket van de klant voor wie je het kocht." />, { wide: true });
    if (t && t.soort === 'taak') { toast('Kies een ticket (geen projecttaak).', 'e'); return; }
    if (t) setTicket(t);
  };
  const p = Number(String(prijs).replace(',', '.'));
  const ok = ticket && p > 0 && (soort === 'los' ? naam.trim().length > 1 : !!pid);
  const doe = async () => {
    const r = await act('dc.product', { id: x.id, ticketId: ticket.id, ticketNumber: ticket.number, productId: soort === 'product' ? +pid : null, name: naam.trim(), qty: +aantal || 1, cost: kost, price: p },
      { msg: 'Op het ticket zetten in Autotask...' });
    if (r) { toast(`Op ticket ${r.charged.number}: ${r.charged.qty}x ${r.charged.name} (${eur(r.charged.amount)} aan de klant).`, 'g'); close(r); }
  };
  const lijst = (d?.products || []).filter((y) => !q || `${y.brand} ${y.name} ${y.model} ${y.sku}`.toLowerCase().includes(q.toLowerCase())).slice(0, 60);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><PackagePlus size={18} />Gekocht voor de klant: op het ticket zetten</h3>
      <div className="hint" style={{ marginTop: 0 }}>{x.byName ? `${x.byName} · ` : ''}{x.date?.split('-').reverse().join('-')} · {x.text.slice(0, 120)}{bedrag ? ` · ${eur(bedrag)}` : ''}<br />
        De kosten komen factureerbaar op het ticket. De voorraad verandert niet; de declaratie zelf (terugbetalen aan de medewerker) blijft gewoon bij de administratie.</div>
      <label className="f">Ticket</label>
      <div className="btns" style={{ alignItems: 'center', margin: 0 }}>{ticket ? <><Chip k="pu">{ticket.number} · {String(ticket.title || '').slice(0, 50)}{ticket.company ? ` · ${ticket.company}` : ''}</Chip><button type="button" className="linkknop" onClick={kies}>ander ticket</button></>
        : <Btn s v="p" icon={Ticket} onClick={kies}>Ticket kiezen</Btn>}</div>
      {ticket && <>
        <div className="btns" style={{ margin: '10px 0 4px' }}>
          <Btn s v={soort === 'los' ? 'p' : ''} onClick={() => setSoort('los')}>Losse kosten</Btn>
          <Btn s v={soort === 'product' ? 'p' : ''} onClick={() => setSoort('product')}>Bestaand product</Btn>
        </div>
        {soort === 'los' ? <><label className="f">Omschrijving op de factuur</label><input value={naam} onChange={(e) => setNaam(e.target.value)} maxLength={100} style={{ width: '100%' }} placeholder="Bijv. HDMI-kabel 2 m" /></> : <>
          <div className="ts-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product (merk, naam, artikelnummer)..." /></div>
          {!d ? <Loading text="Producten ophalen..." /> : <div className="list" style={{ maxHeight: 220, marginTop: 6 }}>{lijst.map((y) => (
            <label key={y.id} className={`li${String(y.id) === pid ? ' on' : ''}`}><input type="radio" name="prod" checked={String(y.id) === pid} onChange={() => setPid(String(y.id))} />
              <span className="m"><b>{y.brand} {y.name}</b><small>{[y.model, y.sku, y.price ? `verkoop ${eur(y.price)}` : ''].filter(Boolean).join(' · ')}</small></span></label>))}
            {!lijst.length && <div className="li empty">Geen product gevonden; kies Losse kosten.</div>}</div>}</>}
        <div className="row" style={{ gap: 12, flexWrap: 'wrap', marginTop: 8, alignItems: 'flex-end' }}>
          <div><label className="f">Aantal</label><input type="number" min={1} value={aantal} onChange={(e) => setAantal(e.target.value)} style={{ width: 80 }} /></div>
          <div><label className="f">Inkoop per stuk</label><div style={{ padding: '7px 0' }}><b>{eur(kost)}</b> <small className="hint">{bedrag ? <label><input type="checkbox" checked={incl} onChange={(e) => setIncl(e.target.checked)} /> bedrag is incl. 21% btw</label> : 'geen bedrag in de declaratie'}</small></div></div>
          <div><label className="f">Aan de klant per stuk (excl. btw)</label><input inputMode="decimal" value={prijs} onChange={(e) => setPrijs(e.target.value)} placeholder={kost ? String(kost).replace('.', ',') : 'bijv. 19,95'} style={{ width: 130 }} /></div>
        </div>
        {p > 0 && <div className="hint">Op de factuur: {+aantal || 1}x {soort === 'product' ? `${product?.brand || ''} ${product?.name || ''}` : naam} = <b>{eur((+aantal || 1) * p)}</b></div>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={doe}><PackagePlus size={15} /> Op het ticket zetten</button></div>
    </>);
}

// Vanuit het ticketvenster: eigen gekochte spullen (declaraties) op dit ticket, of een nieuwe declaratie voor dit ticket
export async function gekochtVoorTicket(ticket) {
  return openModal((close) => <GekochtVoorTicket ticket={ticket} close={close} />, { wide: true });
}

function GekochtVoorTicket({ ticket, close }) {
  const [d, setD] = useState(null);
  const laad = () => api('dc.lijst', {}, { quiet: true }).then((r) => setD((r.declarations || []).filter((x) => x.mine && !x.charged && x.status !== 'afgewezen'))).catch(() => setD([]));
  useEffect(() => { laad(); }, []);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Receipt size={18} />Zelf gekocht voor {ticket.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Iets gekocht voor deze klant (bijv. een kabel bij de winkel om de hoek)? Zet je declaratie als kosten op dit ticket, zodat de klant het betaalt. Optioneel; de declaratie zelf loopt gewoon via de administratie.</div>
      {!d ? <Loading text="Je declaraties ophalen..." /> : !d.length ? <div className="hint">Je hebt geen declaraties die nog op een ticket kunnen.</div> : (
        <div className="list" style={{ maxHeight: 300 }}>{d.map((x) => (
          <div key={x.id} className="li"><Receipt size={15} /><span className="m"><b>{x.text.split('\n')[0].slice(0, 90)}</b><small>{[x.date?.split('-').reverse().join('-'), eur(x.amount), x.ticket ? `voor ${x.ticket.number}` : ''].filter(Boolean).join(' · ')}</small></span>
            <Btn s v={x.ticket?.id === ticket.id ? 'p' : ''} icon={PackagePlus} onClick={async () => { if (await opTicket(x, ticket)) close(true); }}>Op dit ticket</Btn></div>))}</div>)}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button>
        <button className="btn p" onClick={async () => { const r = await declareren(ticket); if (r) laad(); }}><Receipt size={15} /> Nieuwe declaratie voor dit ticket</button></div>
    </>);
}
