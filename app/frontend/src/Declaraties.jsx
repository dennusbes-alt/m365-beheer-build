// Declaraties (v2.74): iedereen declareert snel (klein knopje bovenin, venster met omschrijving, bedrag, datum en bijlagen); de
// administratie ziet alles in het onderdeel Declaraties en handelt af of wijst af (met reden; de medewerker krijgt een e-mail).
import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, CheckCircle2, Download, Paperclip, Receipt, RefreshCw, Search, Settings, Trash2, X, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Chip, Loading, csv } from './ui.jsx';

const STATUS = { open: ['Open', 'o'], afgehandeld: ['Afgehandeld', 'g'], afgewezen: ['Afgewezen', 'r'] };
const eur = (v) => (v == null || v === '' ? '' : `€ ${Number(v).toFixed(2).replace('.', ',')}`);
const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1).replace('.', ',')} MB` : `${Math.max(1, Math.round(n / 1024))} kB`);
const vandaag = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const lees = (f) => new Promise((ok, fout) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = fout; r.readAsDataURL(f); });

// ---------------------------------------------------------------- knopje bovenin + venster
export async function declareren() {
  const r = await openModal((close) => <Declareren close={close} />, { wide: true });
  return r;
}

function Declareren({ close }) {
  const [tekst, setTekst] = useState('');
  const [bedrag, setBedrag] = useState('');
  const [datum, setDatum] = useState(vandaag());
  const [files, setFiles] = useState([]);
  const [bezig, setBezig] = useState(false);
  const [mijn, setMijn] = useState(null);
  const inp = useRef(null);
  useEffect(() => { api('dc.lijst', {}, { quiet: true }).then((r) => setMijn((r.declarations || []).filter((x) => x.mine).slice(0, 6))).catch(() => setMijn([])); }, []);
  const voeg = (lijst) => {   // eerst kopiëren: de FileList van het invoerveld wordt daarna leeggemaakt
    const nieuw = [...(lijst || [])];
    setFiles((f) => [...f, ...nieuw.filter((x) => !f.some((y) => y.name === x.name && y.size === x.size))].slice(0, 10));
  };
  const groot = files.find((f) => f.size > 25 * 1048576);
  const dien = async () => {
    setBezig(true);
    try {
      const bestanden = await Promise.all(files.map(async (f) => ({ name: f.name, type: f.type, data: await lees(f) })));
      const r = await act('dc.nieuw', { text: tekst.trim(), amount: bedrag, date: datum, files: bestanden }, { msg: files.length ? 'Declaratie en bijlagen versturen...' : 'Declaratie versturen...' });
      if (r) { toast(r.mailError ? `Declaratie opgeslagen. Let op: ${r.mailError}` : 'Declaratie ingediend; de administratie heeft een e-mail gekregen.', r.mailError ? 'e' : 'g'); close(true); }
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
            {x.status === 'afgewezen' && x.reason && <div className="hint" style={{ margin: '2px 0 0', color: 'var(--rd)' }}>Reden: {x.reason}</div>}</div>))}</div></>}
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
      <div className="headrow"><div className="m"><h2 style={{ margin: 0 }}>Declaraties</h2>
        <div className="hint" style={{ margin: 0 }}>Ingediend door de medewerkers. Afhandelen of afwijzen kan hier of met de knoppen in de e-mail.</div></div>
        <div className="btns"><Btn s icon={Download} onClick={() => csv(`declaraties-${vandaag()}.csv`, [['Datum', 'Medewerker', 'Omschrijving', 'Bedrag', 'Status', 'Door', 'Wanneer', 'Reden/notitie'],
          ...lijst.map((x) => [x.date, x.byName, x.text, x.amount ?? '', STATUS[x.status]?.[0], x.doneBy || '', x.doneAt || '', x.reason || x.note || ''])])}>CSV</Btn>
          <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div></div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.configured && <Msg kind="warn">Er is nog niemand ingesteld die declaraties afhandelt; de e-mails worden dan niet verstuurd. De directie stelt dit hieronder in.</Msg>}
      <AdministratieInstellen />
      <div className="btns" style={{ margin: '10px 0', alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="tv-filter" style={{ margin: 0 }}>{[['open', `Open (${alle.filter((x) => x.status === 'open').length})`], ['afgehandeld', 'Afgehandeld'], ['afgewezen', 'Afgewezen'], ['alle', 'Alle']].map(([k, l]) =>
          <button key={k} className={st === k ? 'on' : ''} onClick={() => { setSt(k); setSel([]); }}>{l}</button>)}</div>
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in omschrijving of medewerker..." /></div>
        <select value={wie} onChange={(e) => setWie(e.target.value)} style={{ width: 'auto' }}><option value="">Alle medewerkers</option>{mensen.map((m) => <option key={m}>{m}</option>)}</select>
      </div>
      {sel.length > 0 && <div className="sdq-bulk"><b>{sel.length} gekozen</b><Btn s v="p" icon={CheckCircle2} onClick={() => klaar(sel)}>Afgehandeld</Btn><Btn s icon={X} onClick={() => setSel([])}>Wissen</Btn></div>}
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
                {x.mailError && <div className="hint" style={{ margin: '3px 0 0', color: 'var(--or)' }}>E-mail niet verstuurd: {x.mailError}</div>}</td>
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
