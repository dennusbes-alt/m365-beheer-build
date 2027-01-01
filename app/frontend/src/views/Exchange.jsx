import { useEffect, useState } from 'react';
import { startTab } from '../store.jsx';
import { ArrowDownToLine, ArrowUpFromLine, Cable, Download, Eye, Plus, RefreshCw, Route, Search, ShieldAlert, Trash2, Unlock, Workflow } from 'lucide-react';
import { act } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { useApp } from '../store.jsx';
import { Btn, Card, Check, Chip, Field, Loading, Tabs, csv, dt } from '../ui.jsx';

export default function Exchange() {
  const { info } = useApp();
  const [tab, setTab] = useState(() => startTab('exchange', 'trace'));
  if (info.exo === false) return <><h2>Exchange</h2><Msg kind="err">Exchange Online is niet verbonden bij deze klant.</Msg></>;
  return (
    <>
      <h2>Exchange</h2>
      <p className="sub">Berichten traceren, e-mailstroomregels en connectors beheren.</p>
      <Tabs value={tab} onChange={setTab} scherm="exchange" tabs={[['trace', 'Message trace', Route], ['quarantaine', 'Quarantaine', ShieldAlert], ['regels', 'Regels', Workflow], ['connectors', 'Connectors', Cable]]} />
      {tab === 'trace' ? <Trace /> : tab === 'quarantaine' ? <Quarantaine /> : tab === 'regels' ? <Regels /> : <Connectors />}
    </>
  );
}

// ---------------- Message trace ----------------
const STATUS = { Delivered: ['Afgeleverd', 'g'], Failed: ['Mislukt', 'r'], FilteredAsSpam: ['Spam', 'o'], Quarantined: ['Quarantaine', 'o'],
  Pending: ['In behandeling', 'mu'], Expanded: ['Uitgebreid (groep)', 'mu'], GettingStatus: ['Status ophalen', 'mu'], Resolved: ['Omgeleid', 'mu'] };
const statusChip = (s) => { const x = STATUS[s] || [s, 'mu']; return <Chip k={x[1]}>{x[0]}</Chip>; };
const vandaag = (d = 0) => new Date(Date.now() - d * 86400000).toISOString().slice(0, 10);

function Trace() {
  const [f, setF] = useState({ sender: '', recipient: '', subject: '', status: '', messageId: '', fromIp: '', start: vandaag(2), end: vandaag(0) });
  const [filter, setFilter] = useState('');
  const [meer, setMeer] = useState(false);
  const [r, setR] = useState(null);
  const [bezig, setBezig] = useState(false);
  const z = (k) => (v) => setF({ ...f, [k]: v });
  const [meta, setMeta] = useState(null);
  const zoek = async () => {
    if (f.end < f.start) return toast('De einddatum moet na de begindatum liggen.', 'e');
    setBezig(true);
    const x = await act('trace.search', f);
    setBezig(false);
    if (x) { setR(x.messages); setMeta(x); }
  };
  const exporteer = () => csv(`message-trace-${f.start}-tot-${f.end}.csv`, [
    ['Ontvangen', 'Afzender', 'Ontvanger', 'Onderwerp', 'Status', 'Grootte (bytes)', 'Van IP', 'Naar IP', 'Message-ID', 'Trace-ID'],
    ...r.map((m) => [m.received, m.sender, m.recipient, m.subject, m.status, m.size, m.fromIp, m.toIp, m.messageId, m.traceId])]);
  useEffect(() => { zoek(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const detail = (m) => openModal((close) => <TraceDetail m={m} close={close} />, { wide: true });
  return (
    <>
      <Card>
        <div className="row">
          <Field label="Afzender (adres of domein)" value={f.sender} onChange={z('sender')} placeholder="naam@domein.nl of domein.nl (meerdere: komma)" />
          <Field label="Ontvanger (adres of domein)" value={f.recipient} onChange={z('recipient')} placeholder="naam@domein.nl of domein.nl" />
          <Field label="Onderwerp bevat" value={f.subject} onChange={z('subject')} />
        </div>
        <div className="row">
          <div><label className="f">Van</label><input type="date" value={f.start} min={vandaag(90)} max={vandaag(0)} onChange={(e) => z('start')(e.target.value)} /></div>
          <div><label className="f">Tot en met</label><input type="date" value={f.end} min={vandaag(90)} max={vandaag(0)} onChange={(e) => z('end')(e.target.value)} /></div>
          <div><label className="f">Status</label><select value={f.status} onChange={(e) => z('status')(e.target.value)}>
            <option value="">Alle</option>{Object.entries(STATUS).slice(0, 6).map(([k, v]) => <option key={k} value={k}>{v[0]}</option>)}</select></div>
          <div className="n"><Btn v="p" icon={Search} onClick={zoek} disabled={bezig}>Zoeken</Btn></div>
        </div>
        {meer && <div className="row">
          <Field label="Message-ID" value={f.messageId} onChange={z('messageId')} placeholder="<...@...>" />
          <Field label="Van IP-adres" value={f.fromIp} onChange={z('fromIp')} placeholder="bijv. 203.0.113.10" />
        </div>}
        <div className="hint">Afzender of ontvanger mag een heel domein zijn (bijv. <b>switchnetwork.nl</b>) of een deel van een adres met * (bijv. <b>*factuur*</b>). Status 'Alle' toont ook geblokkeerde, in quarantaine en als spam gemarkeerde berichten. Je kunt tot 90 dagen terugzoeken; een langere periode dan 10 dagen wordt automatisch in delen opgevraagd.
          {' '}<a href="#" onClick={(e) => { e.preventDefault(); setMeer(!meer); }}>{meer ? 'Minder zoekopties' : 'Meer zoekopties (Message-ID, IP-adres)'}</a></div>
      </Card>
      {bezig ? <Loading text="Berichten zoeken..." /> : r && (
        <Card title={`${r.length} bericht(en)`} icon={Route}
          right={<Btn s icon={Download} onClick={exporteer}>Exporteren (CSV)</Btn>}>
          <div className="ts-zoek" style={{ marginBottom: 8 }}><Search size={14} /><input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter in de resultaten (afzender, ontvanger, onderwerp, status, IP)..." /></div>
          {r.length > 0 && <div className="btns" style={{ margin: '0 0 8px' }}>{Object.entries(r.reduce((a, m) => { a[m.status] = (a[m.status] || 0) + 1; return a; }, {})).map(([s, n]) => (
            <button key={s} type="button" className="btn s" onClick={() => setFilter(filter === s ? '' : s)} title="Filter op deze status">{statusChip(s)} {n}</button>))}</div>}
          {meta && meta.truncated && <Msg kind="warn">Er zijn meer dan {r.length} berichten gevonden; verfijn de zoekopdracht om alles te zien.</Msg>}
          <table>
            <thead><tr><th>Ontvangen</th><th>Afzender</th><th>Ontvanger</th><th>Onderwerp</th><th>Status</th></tr></thead>
            <tbody>{r.filter((m) => !filter.trim() || filter.toLowerCase().split(/\s+/).every((w) => `${m.sender} ${m.recipient} ${m.subject} ${m.status} ${m.fromIp}`.toLowerCase().includes(w))).slice(0, 500).map((m, i) => (
              <tr key={i} className="click" onClick={() => detail(m)}>
                <td style={{ whiteSpace: 'nowrap' }}>{dt(m.received)}</td><td>{m.sender}</td><td>{m.recipient}</td><td>{m.subject}</td><td>{statusChip(m.status)}</td>
              </tr>))}
              {!r.length && <tr><td colSpan={5} className="hint">Geen berichten gevonden.</td></tr>}
            </tbody>
          </table>
          {r.length > 500 && <div className="hint">Toont 500 van {r.length}. De CSV-export bevat alle {r.length} berichten.</div>}
        </Card>
      )}
    </>
  );
}

function TraceDetail({ m, close }) {
  const [d, setD] = useState(null);
  useEffect(() => { act('trace.detail', { traceId: m.traceId, recipient: m.recipient }).then((x) => setD(x || { events: [] })); }, [m]);
  return (
    <>
      <h3>{m.subject || '(geen onderwerp)'}</h3>
      <div className="kv" style={{ marginBottom: 12 }}>
        <div><label>Afzender</label><div>{m.sender}</div></div><div><label>Ontvanger</label><div>{m.recipient}</div></div>
        <div><label>Ontvangen</label><div>{dt(m.received)}</div></div><div><label>Status</label><div>{statusChip(m.status)}</div></div>
        <div><label>Grootte</label><div>{Math.round((m.size || 0) / 1024)} kB</div></div><div><label>Van IP</label><div>{m.fromIp || '-'}</div></div>
      </div>
      <div className="hint" style={{ wordBreak: 'break-all' }}>Message-ID: {m.messageId}</div>
      {/quarant/i.test(m.status || '') && <QInTrace m={m} />}
      {!d ? <Loading /> : (
        <table style={{ marginTop: 10 }}>
          <thead><tr><th>Tijd</th><th>Gebeurtenis</th><th>Details</th></tr></thead>
          <tbody>{d.events.map((e, i) => <tr key={i}><td style={{ whiteSpace: 'nowrap' }}>{dt(e.date)}</td><td><b>{e.event}</b>{e.action && <div className="hint" style={{ margin: 0 }}>{e.action}</div>}</td><td>{e.detail}</td></tr>)}
            {!d.events.length && <tr><td colSpan={3} className="hint">Geen details beschikbaar.</td></tr>}</tbody>
        </table>
      )}
      <div className="foot"><Btn v="p" onClick={() => close()}>Sluiten</Btn></div>
    </>
  );
}

// ---------------- Quarantaine (v2.126.8) ----------------
const Q_STATUS = { NotReleased: ['Niet vrijgegeven', 'o'], Released: ['Vrijgegeven', 'g'], Approved: ['Vrijgegeven', 'g'], Requested: ['Vrijgave aangevraagd', 'b'], Denied: ['Geweigerd', 'r'],
  PreparingToRelease: ['Wordt vrijgegeven', 'b'], Error: ['Fout', 'r'] };
const qChip = (s) => { const x = Q_STATUS[s] || [s || '-', 'mu']; return <Chip k={x[1]}>{x[0]}</Chip>; };

// Vrijgeven / bekijken / verwijderen: gedeeld door het quarantaine-overzicht en het message-trace-detail
async function qVrijgeven(ms, klaar) {
  const r = await openModal((close) => <QVrijgeven ms={ms} close={close} />);
  if (!r) return;
  const x = await act('quar.release', { ids: ms.map((m) => m.id), users: r.users, allowSender: r.allowSender, report: r.report, senders: [...new Set(ms.map((m) => m.sender))] }, { msg: 'Vrijgeven uit quarantaine...' });
  if (x) {
    toast(x.failed ? `${x.ok} vrijgegeven, ${x.failed} niet: ${(x.errors || []).join('; ')}` : `${x.ok} bericht(en) vrijgegeven; ze staan zo in het postvak.${x.allowed?.length ? ` Toegestaan: ${x.allowed.join(', ')}.` : ''}${x.errors?.length ? ` ${x.errors.join('; ')}` : ''}`, x.failed || x.errors?.length ? 'e' : 'g');
    klaar && setTimeout(klaar, 4000);   // Exchange zet de status pas na een paar seconden op Vrijgegeven
  }
}
async function qVerwijderen(ms, klaar) {
  if (!await ask(`${ms.length} bericht(en) definitief uit quarantaine verwijderen? Dit kan niet ongedaan worden gemaakt.`, 'Verwijderen', true)) return;
  const x = await act('quar.delete', { ids: ms.map((m) => m.id) }, { msg: 'Verwijderen...' });
  if (x) { toast(x.failed ? `${x.ok} verwijderd, ${x.failed} niet: ${(x.errors || []).join('; ')}` : `${x.ok} bericht(en) verwijderd.`, x.failed ? 'e' : 'g'); klaar && klaar(); }
}
const qBekijken = (m) => openModal((close) => <QVoorbeeld m={m} close={close} />, { wide: true });

function QVrijgeven({ ms, close }) {
  const ontv = [...new Set(ms.flatMap((m) => m.recipients || []))];
  const [alle, setAlle] = useState(true);
  const [wie, setWie] = useState(ontv);
  const [allow, setAllow] = useState(false);
  const [report, setReport] = useState(false);
  const afz = [...new Set(ms.map((m) => m.sender))];
  return (
    <>
      <h3>{ms.length === 1 ? 'Bericht vrijgeven' : `${ms.length} berichten vrijgeven`}</h3>
      {ms.length === 1 && <div className="hint" style={{ marginTop: 0 }}><b>{ms[0].subject || '(geen onderwerp)'}</b><br />van {ms[0].sender} · {ms[0].typeNl}</div>}
      {ms.some((m) => /Malware|Phish/i.test(m.type || '')) && <Msg kind="warn">Dit bericht is als {ms.find((m) => /Malware|Phish/i.test(m.type || '')).typeNl.toLowerCase()} herkend. Geef het alleen vrij als je zeker weet dat het veilig is.</Msg>}
      <label className="chk"><input type="radio" checked={alle} onChange={() => setAlle(true)} /><span>Naar alle ontvangers{ontv.length ? ` (${ontv.join(', ')})` : ''}</span></label>
      {ontv.length > 1 && <label className="chk"><input type="radio" checked={!alle} onChange={() => setAlle(false)} /><span>Alleen naar:</span></label>}
      {!alle && <div style={{ marginLeft: 24 }}>{ontv.map((o) => <label key={o} className="chk"><input type="checkbox" checked={wie.includes(o)} onChange={(e) => setWie(e.target.checked ? [...wie, o] : wie.filter((x) => x !== o))} /><span>{o}</span></label>)}</div>}
      <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={allow} onChange={(e) => setAllow(e.target.checked)} /><span>Afzender voortaan toestaan ({afz.join(', ')})</span></label>
      <label className="chk"><input type="checkbox" checked={report} onChange={(e) => setReport(e.target.checked)} /><span>Bij Microsoft melden als vals alarm</span></label>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn>
        <Btn v="p" icon={Unlock} disabled={!alle && !wie.length} onClick={() => close({ users: alle ? null : wie, allowSender: allow, report })}>Vrijgeven</Btn></div>
    </>);
}

function QVoorbeeld({ m, close }) {
  const [d, setD] = useState(null);
  useEffect(() => { act('quar.preview', { id: m.id }, { quiet: true }).then((x) => setD(x || { error: 'Voorbeeld niet beschikbaar.' })); }, [m]);
  return (
    <>
      <h3>{m.subject || '(geen onderwerp)'}</h3>
      <div className="kv" style={{ marginBottom: 10 }}>
        <div><label>Afzender</label><div>{m.sender}</div></div><div><label>Ontvanger(s)</label><div>{(m.recipients || []).join(', ')}</div></div>
        <div><label>Ontvangen</label><div>{dt(m.received)}</div></div><div><label>Reden</label><div>{m.typeNl}{m.policy ? ` (${m.policy})` : ''}</div></div>
        <div><label>Status</label><div>{qChip(m.status)}</div></div><div><label>Verloopt</label><div>{m.expires ? dt(m.expires) : '-'}</div></div>
      </div>
      {!d ? <Loading text="Voorbeeld ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        {d.attachments?.length > 0 && <div className="hint">Bijlagen: {d.attachments.join(', ')}</div>}
        {d.html ? <iframe title="voorbeeld" sandbox="" srcDoc={d.body} style={{ width: '100%', height: 420, border: '1px solid var(--bd)', borderRadius: 6, background: '#fff' }} />
          : <pre style={{ whiteSpace: 'pre-wrap', maxHeight: 420, overflow: 'auto' }}>{d.body}</pre>}
      </>}
      <div className="foot"><Btn icon={Trash2} onClick={() => qVerwijderen([m], () => close())}>Verwijderen</Btn>
        {m.status !== 'Released' && <Btn v="p" icon={Unlock} onClick={() => qVrijgeven([m], () => close())}>Vrijgeven</Btn>}
        <Btn onClick={() => close()}>Sluiten</Btn></div>
    </>);
}

// In het message-trace-detail: het bericht in quarantaine opzoeken (op Message-ID) en direct vrijgeven
function QInTrace({ m }) {
  const [q, setQ] = useState(null);
  const laad = () => act('quar.list', { messageId: m.messageId }, { quiet: true }).then((x) => setQ(x ? x.messages : [])).catch(() => setQ([]));
  useEffect(() => { laad(); }, [m.messageId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (q === null) return <Loading text="Quarantaine controleren..." />;
  if (!q.length) return <Msg kind="info">Dit bericht staat niet (meer) in quarantaine, of is al verlopen. Zoek eventueel in het tabblad Quarantaine.</Msg>;
  return (
    <div className="card" style={{ padding: 10, margin: '8px 0' }}>
      <b>In quarantaine</b> · {q[0].typeNl}{q[0].policy ? ` (${q[0].policy})` : ''} · {qChip(q[0].status)}
      <div className="btns" style={{ marginTop: 6 }}>
        {q[0].status !== 'Released' && <Btn s v="p" icon={Unlock} onClick={() => qVrijgeven(q, laad)}>Vrijgeven</Btn>}
        <Btn s icon={Eye} onClick={() => qBekijken(q[0])}>Bekijken</Btn>
        <Btn s icon={Trash2} onClick={() => qVerwijderen(q, laad)}>Verwijderen</Btn></div>
    </div>);
}

function Quarantaine() {
  const [f, setF] = useState({ sender: '', recipient: '', subject: '', type: '', status: 'NotReleased', messageId: '', start: vandaag(7), end: vandaag(0) });
  const [r, setR] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [sel, setSel] = useState([]);
  const [filter, setFilter] = useState('');
  const z = (k) => (v) => setF({ ...f, [k]: v });
  const zoek = async () => {
    setBezig(true); setSel([]);
    const x = await act('quar.list', f);
    setBezig(false);
    if (x) setR(x.messages);
  };
  useEffect(() => { zoek(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const zicht = (r || []).filter((m) => !filter.trim() || filter.toLowerCase().split(/\s+/).every((w) => `${m.sender} ${m.recipients.join(' ')} ${m.subject} ${m.typeNl} ${m.policy}`.toLowerCase().includes(w)));
  const gekozen = zicht.filter((m) => sel.includes(m.id));
  return (
    <>
      <Card>
        <div className="row">
          <Field label="Afzender (adres of domein)" value={f.sender} onChange={z('sender')} placeholder="naam@domein.nl of domein.nl" />
          <Field label="Ontvanger (adres of domein)" value={f.recipient} onChange={z('recipient')} placeholder="naam@domein.nl of domein.nl" />
          <Field label="Onderwerp bevat" value={f.subject} onChange={z('subject')} />
        </div>
        <div className="row">
          <div><label className="f">Van</label><input type="date" value={f.start} min={vandaag(30)} max={vandaag(0)} onChange={(e) => z('start')(e.target.value)} /></div>
          <div><label className="f">Tot en met</label><input type="date" value={f.end} min={vandaag(30)} max={vandaag(0)} onChange={(e) => z('end')(e.target.value)} /></div>
          <div><label className="f">Reden</label><select value={f.type} onChange={(e) => z('type')(e.target.value)}><option value="">Alle</option>
            {Object.entries({ Spam: 'Spam', Bulk: 'Bulk', Phish: 'Phishing', HighConfPhish: 'Phishing (hoge zekerheid)', Malware: 'Malware', TransportRule: 'Transportregel' }).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><label className="f">Status</label><select value={f.status} onChange={(e) => z('status')(e.target.value)}><option value="">Alle</option>
            {Object.entries(Q_STATUS).slice(0, 4).map(([k, v]) => <option key={k} value={k}>{v[0]}</option>)}</select></div>
          <div className="n"><Btn v="p" icon={Search} onClick={zoek} disabled={bezig}>Zoeken</Btn></div>
        </div>
        <div className="hint">Berichten blijven standaard 15 tot 30 dagen in quarantaine. Afzender of ontvanger mag een heel domein zijn (bijv. <b>switchnetwork.nl</b>) of een deel met *.</div>
      </Card>
      {bezig ? <Loading text="Quarantaine doorzoeken..." /> : r && (
        <Card title={`${r.length} bericht(en) in quarantaine`} icon={ShieldAlert}
          right={<div className="btns" style={{ margin: 0 }}>
            {gekozen.length > 0 && <><Btn s v="p" icon={Unlock} onClick={() => qVrijgeven(gekozen, zoek)}>{gekozen.length} vrijgeven</Btn>
              <Btn s icon={Trash2} onClick={() => qVerwijderen(gekozen, zoek)}>{gekozen.length} verwijderen</Btn></>}
            <Btn s icon={RefreshCw} onClick={zoek}>Vernieuwen</Btn></div>}>
          <div className="ts-zoek" style={{ marginBottom: 8 }}><Search size={14} /><input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter in de resultaten (afzender, ontvanger, onderwerp, reden)..." /></div>
          <table>
            <thead><tr><th><input type="checkbox" checked={zicht.length > 0 && gekozen.length === zicht.length} onChange={(e) => setSel(e.target.checked ? zicht.map((m) => m.id) : [])} /></th>
              <th>Ontvangen</th><th>Afzender</th><th>Ontvanger</th><th>Onderwerp</th><th>Reden</th><th>Status</th><th /></tr></thead>
            <tbody>{zicht.slice(0, 500).map((m) => (
              <tr key={m.id} className="click" onClick={() => qBekijken(m)}>
                <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.includes(m.id)} onChange={(e) => setSel(e.target.checked ? [...sel, m.id] : sel.filter((x) => x !== m.id))} /></td>
                <td style={{ whiteSpace: 'nowrap' }}>{dt(m.received)}</td><td>{m.sender}</td><td>{m.recipients.join(', ')}</td><td>{m.subject}</td>
                <td><Chip k={/Malware|Phish/i.test(m.type) ? 'r' : 'o'}>{m.typeNl}</Chip></td><td>{qChip(m.status)}</td>
                <td style={{ whiteSpace: 'nowrap' }} onClick={(e) => e.stopPropagation()}>
                  {m.status !== 'Released' && <Btn s icon={Unlock} title="Vrijgeven" onClick={() => qVrijgeven([m], zoek)} />}
                  <Btn s icon={Eye} title="Bekijken" onClick={() => qBekijken(m)} /></td>
              </tr>))}
              {!zicht.length && <tr><td colSpan={8} className="hint">Geen berichten in quarantaine gevonden.</td></tr>}</tbody>
          </table>
          {zicht.length > 500 && <div className="hint">Toont 500 van {zicht.length}; verfijn de zoekopdracht.</div>}
        </Card>)}
    </>);
}

// ---------------- Regels ----------------
function Regels() {
  const [d, setD] = useState(null);
  const laad = async () => { const x = await act('rules.list', {}); setD(x ? x.rules : []); };
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Regels ophalen..." />;
  const nieuw = async () => {
    const r = await openModal((close) => <NieuweRegel close={close} />, { wide: true });
    if (r && await act('rules.create', r, { msg: 'Regel aanmaken...' })) laad();
  };
  return (
    <Card title={`E-mailstroomregels (${d.length})`} icon={Workflow}
      right={<div className="btns"><Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe regel</Btn><Btn s icon={RefreshCw} onClick={laad}>Vernieuwen</Btn></div>}>
      <table>
        <thead><tr><th>Prio</th><th>Naam en beschrijving</th><th>Status</th><th /></tr></thead>
        <tbody>{d.map((r) => (
          <tr key={r.id}>
            <td style={{ width: 70 }}><input type="number" min={0} defaultValue={r.priority} style={{ width: 60 }}
              onBlur={(e) => { const el = e.target; if (el.value !== '' && el.value !== String(r.priority)) act('rules.set', { id: r.id, priority: el.value }).then((x) => { if (x) laad(); else el.value = r.priority; }); }} /></td>
            <td className="sk"><b>{r.name}</b><small className="pre">{r.desc}</small></td>
            <td>{r.state === 'Enabled' ? <Chip k="g">Aan</Chip> : <Chip k="mu">Uit</Chip>}{r.mode && r.mode !== 'Enforce' && <> <Chip k="o">{r.mode === 'Audit' ? 'Test' : r.mode}</Chip></>}</td>
            <td className="r"><div className="btns" style={{ justifyContent: 'flex-end' }}>
              <Btn s onClick={async () => { if (await act('rules.set', { id: r.id, enabled: r.state !== 'Enabled' })) laad(); }}>{r.state === 'Enabled' ? 'Uitzetten' : 'Aanzetten'}</Btn>
              <Btn s v="dl" icon={Trash2} onClick={async () => { if (await ask(`Regel '${r.name}' verwijderen?`, 'Verwijderen', true) && await act('rules.delete', { id: r.id })) laad(); }} />
            </div></td>
          </tr>))}
          {!d.length && <tr><td colSpan={4} className="hint">Geen regels.</td></tr>}
        </tbody>
      </table>
    </Card>
  );
}

function NieuweRegel({ close }) {
  const [f, setF] = useState({ name: '', enabled: true, mode: 'Enforce', fromScope: '', sentToScope: '', from: '', sentTo: '', senderDomain: '', recipientDomain: '',
    subjectContains: '', subjectOrBodyContains: '', attachmentExt: '', redirectTo: '', bccTo: '', addTo: '', prependSubject: '', setScl: '', reject: '',
    disclaimer: '', disclaimerLocation: 'Append', delete: false, stop: false, priority: '', comments: '' });
  const z = (k) => (v) => setF({ ...f, [k]: v });
  return (
    <>
      <h3>Nieuwe e-mailstroomregel</h3>
      <Field label="Naam *" value={f.name} onChange={z('name')} autoFocus />
      <h4 style={{ margin: '14px 0 0', color: 'var(--navy)' }}>Wanneer (alle ingevulde voorwaarden moeten kloppen)</h4>
      <div className="row">
        <div><label className="f">Afzender is</label><select value={f.fromScope} onChange={(e) => z('fromScope')(e.target.value)}><option value="">Iedereen</option><option value="InOrganization">Binnen de organisatie</option><option value="NotInOrganization">Buiten de organisatie</option></select></div>
        <div><label className="f">Ontvanger is</label><select value={f.sentToScope} onChange={(e) => z('sentToScope')(e.target.value)}><option value="">Iedereen</option><option value="InOrganization">Binnen de organisatie</option><option value="NotInOrganization">Buiten de organisatie</option></select></div>
      </div>
      <div className="row"><Field label="Van (adressen)" value={f.from} onChange={z('from')} placeholder="komma-gescheiden" /><Field label="Aan (adressen)" value={f.sentTo} onChange={z('sentTo')} /></div>
      <div className="row"><Field label="Afzenderdomein" value={f.senderDomain} onChange={z('senderDomain')} /><Field label="Ontvangerdomein" value={f.recipientDomain} onChange={z('recipientDomain')} /></div>
      <div className="row"><Field label="Onderwerp bevat" value={f.subjectContains} onChange={z('subjectContains')} /><Field label="Onderwerp of tekst bevat" value={f.subjectOrBodyContains} onChange={z('subjectOrBodyContains')} /></div>
      <Field label="Bijlage-extensie" value={f.attachmentExt} onChange={z('attachmentExt')} placeholder="bijv. exe, js" />
      <h4 style={{ margin: '14px 0 0', color: 'var(--navy)' }}>Doe dan</h4>
      <div className="row"><Field label="Omleiden naar" value={f.redirectTo} onChange={z('redirectTo')} /><Field label="Bcc naar" value={f.bccTo} onChange={z('bccTo')} /><Field label="Ontvanger toevoegen" value={f.addTo} onChange={z('addTo')} /></div>
      <div className="row"><Field label="Tekst voor onderwerp" value={f.prependSubject} onChange={z('prependSubject')} placeholder="[EXTERN] " />
        <div><label className="f">Spamscore (SCL)</label><select value={f.setScl} onChange={(e) => z('setScl')(e.target.value)}><option value="">Niet wijzigen</option><option value="-1">-1 (spamfilter overslaan)</option>{[0, 1, 5, 6, 9].map((n) => <option key={n}>{n}</option>)}</select></div></div>
      <Field label="Weigeren met tekst" value={f.reject} onChange={z('reject')} />
      <label className="f">Disclaimer / handtekening (HTML mag)</label>
      <textarea rows={3} value={f.disclaimer} onChange={(e) => z('disclaimer')(e.target.value)} />
      {f.disclaimer && <select value={f.disclaimerLocation} onChange={(e) => z('disclaimerLocation')(e.target.value)} style={{ marginTop: 6 }}><option value="Append">Onderaan</option><option value="Prepend">Bovenaan</option></select>}
      <Check checked={f.delete} onChange={z('delete')}>Bericht verwijderen zonder melding</Check>
      <Check checked={f.stop} onChange={z('stop')}>Daarna geen andere regels meer verwerken</Check>
      <div className="row">
        <div><label className="f">Modus</label><select value={f.mode} onChange={(e) => z('mode')(e.target.value)}><option value="Enforce">Afdwingen</option><option value="Audit">Testen (zonder actie)</option><option value="AuditAndNotify">Testen met beleidstips</option></select></div>
        <Field label="Prioriteit (leeg = laatst)" value={f.priority} onChange={z('priority')} type="number" />
      </div>
      <Check checked={f.enabled} onChange={z('enabled')}>Regel direct inschakelen</Check>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!f.name.trim()} onClick={() => close(f)}>Aanmaken</Btn></div>
    </>
  );
}

// ---------------- Connectors ----------------
function Connectors() {
  const [d, setD] = useState(null);
  const laad = async () => { const x = await act('connectors.list', {}); setD(x ? x.connectors : []); };
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Connectors ophalen..." />;
  const nieuw = async (richting) => {
    const r = await openModal((close) => <NieuweConnector close={close} richting={richting} />, { wide: true });
    if (r && await act('connectors.create', r, { msg: 'Connector aanmaken...' })) laad();
  };
  return (
    <Card title={`Connectors (${d.length})`} icon={Cable}
      right={<div className="btns"><Btn s icon={ArrowDownToLine} onClick={() => nieuw('Inkomend')}>Inkomend</Btn><Btn s icon={ArrowUpFromLine} onClick={() => nieuw('Uitgaand')}>Uitgaand</Btn><Btn s icon={RefreshCw} onClick={laad} /></div>}>
      <table>
        <thead><tr><th>Naam</th><th>Richting</th><th>Domeinen / IP</th><th>Status</th><th /></tr></thead>
        <tbody>{d.map((x) => (
          <tr key={x.id}>
            <td className="sk"><b>{x.name}</b><small>{x.comment}</small></td>
            <td>{x.dir} <Chip k="mu">{x.type === 'OnPremises' ? 'Eigen server' : 'Partner'}</Chip></td>
            <td style={{ fontSize: 12.5 }}>{x.domains}{x.ips && <div className="hint" style={{ margin: 0 }}>IP: {x.ips}</div>}{x.smarthosts && <div className="hint" style={{ margin: 0 }}>Smarthost: {x.smarthosts}</div>}</td>
            <td>{x.enabled ? <Chip k="g">Aan</Chip> : <Chip k="mu">Uit</Chip>}</td>
            <td className="r"><div className="btns" style={{ justifyContent: 'flex-end' }}>
              <Btn s onClick={async () => { if (await act('connectors.set', { id: x.id, dir: x.dir, enabled: !x.enabled })) laad(); }}>{x.enabled ? 'Uitzetten' : 'Aanzetten'}</Btn>
              <Btn s v="dl" icon={Trash2} onClick={async () => { if (await ask(`Connector '${x.name}' verwijderen?`, 'Verwijderen', true) && await act('connectors.delete', { id: x.id, dir: x.dir })) laad(); }} />
            </div></td>
          </tr>))}
          {!d.length && <tr><td colSpan={5} className="hint">Geen connectors.</td></tr>}
        </tbody>
      </table>
    </Card>
  );
}

function NieuweConnector({ close, richting }) {
  const [f, setF] = useState({ dir: richting, name: '', type: 'Partner', domains: '', ips: '', restrictIps: false, requireTls: true, smarthosts: '', tls: '', comment: '', enabled: true });
  const z = (k) => (v) => setF({ ...f, [k]: v });
  const uit = f.dir === 'Uitgaand';
  return (
    <>
      <h3>Nieuwe {uit ? 'uitgaande' : 'inkomende'} connector</h3>
      <Field label="Naam *" value={f.name} onChange={z('name')} autoFocus />
      <label className="f">{uit ? 'Naar' : 'Van'}</label>
      <select value={f.type} onChange={(e) => z('type')(e.target.value)}><option value="Partner">Partnerorganisatie (bijv. scandienst, mailfilter)</option><option value="OnPremises">Eigen mailserver</option></select>
      <Field label={uit ? 'Ontvangerdomeinen (leeg = alle, * mag)' : 'Afzenderdomeinen (* = alle)'} value={f.domains} onChange={z('domains')} placeholder="domein.nl, *.voorbeeld.nl" />
      {uit ? (
        <>
          <Field label="Smarthosts (leeg = via MX-record)" value={f.smarthosts} onChange={z('smarthosts')} placeholder="mail.provider.nl" />
          <label className="f">TLS</label>
          <select value={f.tls} onChange={(e) => z('tls')(e.target.value)}><option value="">Standaard (opportunistisch)</option><option value="EncryptionOnly">Altijd versleutelen</option><option value="CertificateValidation">Versleutelen + certificaat controleren</option><option value="DomainValidation">Versleutelen + domein controleren</option></select>
        </>
      ) : (
        <>
          <Field label="Afzender-IP-adressen" value={f.ips} onChange={z('ips')} placeholder="1.2.3.4, 5.6.7.0/24" />
          <Check checked={f.restrictIps} onChange={z('restrictIps')}>Mail van deze domeinen alleen accepteren vanaf deze IP-adressen</Check>
          <Check checked={f.requireTls} onChange={z('requireTls')}>TLS verplicht</Check>
        </>
      )}
      <Field label="Opmerking" value={f.comment} onChange={z('comment')} />
      <Check checked={f.enabled} onChange={z('enabled')}>Direct inschakelen</Check>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!f.name.trim()} onClick={() => close(f)}>Aanmaken</Btn></div>
    </>
  );
}
