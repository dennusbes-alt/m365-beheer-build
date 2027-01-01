// Microsoft Secure Score: score, verloop en acties gesorteerd op wat ze opleveren, met de negatieve impact per actie.
// Een deel van de acties kan de app direct toepassen (Exchange-/Entra-instellingen).
// Heeft de klant Kaseya SIEM of SaaS Alerts, dan kan elke actie ook via Fortify (v2.97): de app opent Fortify bij de klant, legt vast
// wie wat deed, en de Secure Score van Microsoft bevestigt het daarna. Klanten zonder die platforms krijgen Fortify niet te zien.
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Camera, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, LayoutTemplate, RefreshCw, RotateCcw, ShieldCheck, ShieldHalf, Wand, XCircle, Zap } from 'lucide-react';
import { act, api } from '../api.js';
import { metKlantlogin } from '../klantlogin.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { FortifyUitleg } from '../Siem.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Tabs, csv, datum, useFilter, MeerMenu } from '../ui.jsx';

const IMPACT = { Low: ['Laag', 'g'], Moderate: ['Gemiddeld', 'o'], High: ['Hoog', 'r'] };
const STATUS = { Ignored: 'Genegeerd', ThirdParty: 'Opgelost via derde partij', Reviewed: 'Beoordeeld', Default: '' };
const Tegel = ({ label, n, kleur, sub }) => (
  <div className="card"><div className="hint" style={{ margin: 0 }}>{label}</div>
    <div style={{ fontSize: 24, fontWeight: 700, color: kleur ? `var(--${kleur})` : 'var(--navy)' }}>{n}</div>
    {sub && <div className="hint" style={{ margin: 0 }}>{sub}</div>}</div>
);

const dagenGeleden = (t) => (t ? (Date.now() - new Date(t.replace(' ', 'T')).getTime()) / 86400000 : 0);

// Stand van een actie via Fortify: vastgelegd in de app, bevestigd zodra Microsoft de actie als voltooid ziet
function FortifyChip({ a, r }) {
  if (!r) return null;
  if (r.how === 'dismiss') return <Chip k="mu" title={`${r.by} · ${r.at}${r.note ? ` · ${r.note}` : ''}`}>In Fortify genegeerd</Chip>;
  if (a.done) return <Chip k="g" title={`${r.by} · ${r.at}`}>Fortify: bevestigd door Microsoft</Chip>;
  if (dagenGeleden(r.at) > 3) return <Chip k="o" title="Langer dan 3 dagen geleden toegepast en Microsoft ziet hem nog niet als voltooid. Kijk in Fortify bij Ongoing en Completed of hij gelukt is.">Fortify: nog niet bevestigd, controleren</Chip>;
  return <Chip k="b" title={`${r.by} · ${r.at}. Microsoft werkt de score binnen 24-48 uur bij.`}>Via Fortify, wacht op Microsoft</Chip>;
}

function FortifyNegeren({ acties, close }) {
  const [note, setNote] = useState('');
  return (
    <>
      <h3><XCircle size={18} style={{ verticalAlign: -3 }} /> In Fortify negeren (Dismiss)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Bewust niet toepassen, bijvoorbeeld omdat de klant een ander product gebruikt of het de werkwijze breekt. Klik in Fortify bij de actie op <b>Dismiss Action</b> met dezelfde reden. In Microsoft blijft de actie open (geen punten); zet hem eventueel in Microsoft Defender op "Risk accepted" of "Third party".</div>
      <ul style={{ margin: '6px 0 0 18px' }}>{acties.map((a) => <li key={a.id}>{a.title} (+{a.gainPct.toFixed(1)}%)</li>)}</ul>
      <label className="f">Reden (verplicht)</label>
      <textarea rows={3} autoFocus value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. Klant gebruikt Inky voor anti-phishing; afgestemd met de klant op 3-12." />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={note.trim().length < 5} onClick={() => close(note.trim())}>Vastleggen en Fortify openen</button></div>
    </>);
}

function Verloop({ punten }) {
  if (punten.length < 2) return null;
  const w = 260, h = 54, min = Math.min(...punten.map((p) => p.pct)) - 2, max = Math.max(...punten.map((p) => p.pct)) + 2;
  const xy = punten.map((p, i) => [i / (punten.length - 1) * w, h - (p.pct - min) / (max - min || 1) * h]);
  return (
    <svg width="100%" viewBox={`0 0 ${w} ${h + 4}`} preserveAspectRatio="none" style={{ display: 'block', height: 58 }} aria-label="Verloop Secure Score">
      <polyline points={xy.map((p) => p.join(',')).join(' ')} fill="none" stroke="var(--hd)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
      <circle cx={xy[xy.length - 1][0]} cy={xy[xy.length - 1][1]} r="3" fill="var(--cy)" />
    </svg>
  );
}

export default function SecureScore() {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [filter, setFilter] = useState('open');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState({});
  const [kies, setKies] = useState([]);
  const [fk, setFk] = useState(null);   // Fortify (Kaseya SIEM / SaaS Alerts) bij deze klant
  const laad = async (fresh) => {
    setFout('');
    try { setD(await api('ss.list', { fresh }, { quiet: true })); } catch (e) { setFout(e.message || String(e)); }
  };
  const laadFk = () => api('siem.fortify.klant', {}, { quiet: true, achter: true }).then(setFk).catch(() => setFk(null));
  useEffect(() => { laad(false); laadFk(); }, []);
  const reg = fk?.register || {};
  const fort = !!fk?.available;

  const lijst = useMemo(() => {
    if (!d) return [];
    return d.actions.filter((a) => (filter === 'open' ? !a.done && a.state === 'Default' : filter === 'fix' ? !a.done && a.fix && a.fix.possible
      : filter === 'done' ? a.done : filter === 'ignored' ? !a.done && a.state !== 'Default' : filter === 'fortify' ? !!reg[a.id] : true));
  }, [d, filter, reg]);
  const shown = useFilter(lijst, q, (a) => [a.title, a.category, a.service, a.id]);

  if (fout && !d) return <><h2>Secure Score</h2><Msg kind="warn">{fout}</Msg></>;
  if (!d) return <><h2>Secure Score</h2><Loading text="Secure Score ophalen..." /></>;

  const openActies = d.actions.filter((a) => !a.done);
  const winstFix = openActies.filter((a) => a.fix && a.fix.possible && a.fix.applied !== true).reduce((s, a) => s + a.gainPct, 0);
  const vgl = d.compare.find((c) => c.type === 'TotalSeats') || d.compare[0];

  const toepassen = async (acties) => {
    const tekst = acties.map((a) => `• ${a.title} (+${a.gainPct.toFixed(1)}%)\n  Wat verandert: ${a.fix.what}\n  Negatieve impact: ${a.fix.impact}`).join('\n\n');
    if (!await ask(`${acties.length === 1 ? 'Deze aanpassing' : `Deze ${acties.length} aanpassingen`} direct doorvoeren bij de klant?\n\n${tekst}\n\nMicrosoft werkt de Secure Score binnen 24-48 uur bij.`,
      'Toepassen', true, 'Secure Score verhogen')) return;
    for (const a of acties) await metKlantlogin('ss.apply', { id: a.id }, { msg: `${a.title} toepassen...` });
    setKies([]);
    laad(true);
  };
  const portaal = (url) => act('open.url', { url }, { nobusy: true });
  const fortLog = async (acties, how, note = '', undo = false) => {
    const r = await act('siem.fortify.log', { items: acties.map((a) => ({ id: a.id, title: a.title, gainPct: a.gainPct })), how, note, undo }, { msg: 'Vastleggen...' });
    if (r) { setFk((o) => ({ ...o, register: r.register })); setKies([]); }
    return r;
  };
  const viaFortify = async (acties) => {
    const tekst = acties.map((a) => `• ${a.title} (+${a.gainPct.toFixed(1)}%)\n  Impact voor gebruikers: ${IMPACT[a.userImpact]?.[0] || a.userImpact || 'onbekend'}. ${a.fix ? a.fix.impact : a.impactNl || ''}`).join('\n\n');
    if (!await portaal(fk.actionsUrl)) return;
    if (!await ask(`Fortify is geopend bij ${fk.customer} (${fk.platformName}).\n\nZoek in Fortify > Actions ${acties.length === 1 ? 'deze actie' : 'deze acties'}, lees de User Impact en klik Apply Action:\n\n${tekst}\n\nGedaan? Dan legt de app vast dat ${acties.length === 1 ? 'hij' : 'ze'} via Fortify ${acties.length === 1 ? 'is' : 'zijn'} toegepast. Microsoft bevestigt het binnen 24-48 uur.`,
      'Toegepast in Fortify', false, 'Via Fortify toepassen')) return;
    if (await fortLog(acties, 'apply')) toast('Vastgelegd. De Secure Score bevestigt het binnen 24-48 uur.', 'g');
  };
  const negeren = async (acties) => {
    const note = await openModal((close) => <FortifyNegeren acties={acties} close={close} />, { wide: true });
    if (note && await portaal(fk.actionsUrl)) await fortLog(acties, 'dismiss', note);   // opent Fortify niet, dan ook niets vastleggen
  };
  const heleScore = async () => {
    const open_ = d.actions.filter((a) => !a.done && a.state === 'Default' && !reg[a.id]);
    const zwaar = open_.filter((a) => a.userImpact === 'High' || a.userImpact === 'Moderate');
    if (!await ask(`De hele Secure Score via Fortify afhandelen bij ${fk.customer}: ${open_.length} open acties, samen +${open_.reduce((s, a) => s + a.gainPct, 0).toFixed(1)}%.\n\n`
      + `Zo doe je het veilig:\n1. Maak eerst een Snapshot (Fortify > Snapshots), dan kun je terug.\n2. Informeer de klant: ${zwaar.length} acties hebben gemiddelde of hoge impact voor gebruikers (o.a. ${zwaar.slice(0, 3).map((a) => a.title).join('; ') || '-'}).\n`
      + `3. Fortify > Templates: pas de vaste Justdata-template toe op deze klant, of kies in Actions alles voor deze klant en klik Apply Action.\n4. Acties die je bewust niet doet: Dismiss met reden (en hier 'In Fortify negeren').\n5. Controleer over 1-2 dagen deze Secure Score.\n\nNa het klikken opent Fortify bij Templates en legt de app de open acties vast als 'via Fortify-template'.`,
      'Templates openen en vastleggen', false, 'Hele Secure Score via Fortify')) return;
    if (!await portaal(fk.templatesUrl)) return;
    if (open_.length && await fortLog(open_, 'template')) toast('Vastgelegd. Wat Microsoft na 1-2 dagen nog niet als voltooid ziet, krijgt een oranje label.', 'g');
  };
  const export_ = () => csv('secure-score-acties.csv', [['Actie', 'Categorie', 'Punten', 'Max', 'Winst %', 'Impact gebruikers', 'Werk', 'Direct toe te passen', 'Negatieve impact'],
    ...d.actions.map((a) => [a.title, a.category, a.score, a.max, a.gainPct, IMPACT[a.userImpact]?.[0] || a.userImpact, a.cost, a.fix ? 'Ja' : 'Nee',
      a.fix ? a.fix.impact : (a.impactNl + (a.remediationImpact ? ' ' + a.remediationImpact : ''))])]);

  return (
    <>
      <h2>Secure Score</h2>
      <p className="sub">De beveiligingsscore van Microsoft voor deze klant. Acties staan gesorteerd op wat ze opleveren (hoogste percentage bovenaan). Bij elke actie staat wat er verandert en wat de negatieve impact voor gebruikers is.</p>
      <div className="tegels" style={{ marginTop: 0 }}>
        <Tegel label="Secure Score" n={`${d.pct}%`} kleur={d.pct >= 70 ? 'gr' : d.pct >= 45 ? 'or' : 'rd'} sub={`${d.current} van ${d.max} punten · ${datum(d.date)}`} />
        <Tegel label="Te winnen met open acties" n={`+${openActies.reduce((s, a) => s + a.gainPct, 0).toFixed(1)}%`} sub={`${openActies.length} acties`} />
        <Tegel label="Direct toe te passen door de app" n={`+${winstFix.toFixed(1)}%`} kleur="hd" sub={`${openActies.filter((a) => a.fix && a.fix.possible && a.fix.applied !== true).length} acties`} />
        <div className="card"><div className="hint" style={{ margin: 0 }}>Verloop (30 dagen){vgl ? ` · vergelijkbare organisaties ${vgl.pct}%` : ''}</div><Verloop punten={d.history} /></div>
      </div>
      {!d.exo && <Msg kind="warn">Exchange Online is niet verbonden: acties voor e-mail kunnen niet direct worden toegepast.</Msg>}
      {fort && <div className="card siem-fortify-balk">
        <div className="headrow" style={{ flexWrap: 'wrap', gap: 8 }}>
          <div className="m"><b><ShieldHalf size={16} style={{ verticalAlign: -3 }} /> Fortify beschikbaar ({fk.platformName}: {fk.customer})</b>
            <div className="hint" style={{ margin: 0 }}>Deze klant heeft {fk.platformName}. Daarmee voer je Secure Score-acties door via Fortify: per actie hieronder, of de hele score in één keer met een template. De app legt vast wie wat deed; de Secure Score van Microsoft bevestigt het binnen 24-48 uur.</div></div>
          <div className="btns">
            <Btn s v="p" icon={LayoutTemplate} onClick={heleScore}>Hele Secure Score via Fortify</Btn>
            <Btn s icon={ExternalLink} onClick={() => portaal(fk.actionsUrl)}>Fortify-acties</Btn>
            <MeerMenu items={[
              { icon: Camera, label: 'Eerst snapshot', title: 'Momentopname van de huidige instellingen: maak die vóór grote wijzigingen', onClick: () => portaal(fk.snapshotsUrl) },
              { icon: ExternalLink, label: 'Ongoing', title: 'Lopende acties in Fortify', onClick: () => portaal(fk.ongoingUrl) },
              { icon: ExternalLink, label: 'Completed', title: 'Afgeronde acties in Fortify', onClick: () => portaal(fk.completedUrl) },
            ]} />
          </div>
        </div>
        <FortifyUitleg kort />
      </div>}
      {fk && !fort && fk.problem && <Msg kind="warn">Fortify voor deze klant kon niet worden bepaald: {fk.problem}</Msg>}
      {fk && !fort && !fk.problem && fk.configured && fk.canLink && <Msg kind="info">Heeft deze klant Kaseya SIEM of SaaS Alerts? Dan kan de Secure Score ook via Fortify. De app vond deze klant niet in die platforms; koppel hem onder Bewaking &gt; Kaseya SIEM &gt; Fortify en Secure Score &gt; Koppelen.</Msg>}

      <Card title="Acties" icon={ShieldCheck} right={<div className="btns">
        <Btn s onClick={export_}>CSV</Btn>
        <Btn s icon={ExternalLink} onClick={() => portaal(d.portal)}>Microsoft Defender</Btn>
        <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>}>
        {kies.length > 0 && (() => {
          const gekozen = d.actions.filter((a) => kies.includes(a.id));
          const direct = gekozen.filter((a) => a.fix && a.fix.possible && a.fix.applied !== true);
          return <div className="sdq-bulk"><b>{kies.length} gekozen</b>
            {direct.length > 0 && <Btn s v="p" icon={Zap} onClick={() => toepassen(direct)}>{direct.length} direct toepassen</Btn>}
            {fort && <><Btn s v={direct.length ? '' : 'p'} icon={ShieldHalf} onClick={() => viaFortify(gekozen)}>Via Fortify toepassen</Btn>
              <Btn s icon={XCircle} onClick={() => negeren(gekozen)}>In Fortify negeren</Btn></>}
            <Btn s onClick={() => setKies([])}>Selectie opheffen</Btn></div>;
        })()}
        <Tabs value={filter} onChange={setFilter} tabs={[['open', `Open (${d.actions.filter((a) => !a.done && a.state === 'Default').length})`, AlertTriangle],
          ['fix', `Direct toe te passen (${openActies.filter((a) => a.fix && a.fix.possible).length})`, Wand],
          ['done', `Voltooid (${d.actions.filter((a) => a.done).length})`, CheckCircle2],
          ['ignored', `Genegeerd/derde partij (${openActies.filter((a) => a.state !== 'Default').length})`],
          ...(fort || Object.keys(reg).length ? [['fortify', `Via Fortify (${d.actions.filter((a) => reg[a.id]).length})`, ShieldHalf]] : []), ['alle', 'Alle']]} />
        <SearchBox value={q} onChange={setQ} placeholder="Zoek actie..." />
        <table className="vastkop" style={{ marginTop: 10 }}>
          <thead><tr><th style={{ width: 28 }} /><th>Actie</th><th className="r">Winst</th><th>Impact gebruikers</th><th>Werk</th><th>Toepassen</th></tr></thead>
          <tbody>{shown.map((a) => {
            const isOpen = open[a.id];
            const kan = a.fix && a.fix.possible && !a.done;
            const kiesbaar = (kan && a.fix.applied !== true) || (fort && !a.done && !reg[a.id]);
            return [
              <tr key={a.id} className="tegelklik" onClick={() => setOpen((o) => ({ ...o, [a.id]: !o[a.id] }))}>
                <td onClick={(e) => e.stopPropagation()}>{kiesbaar
                  ? <input type="checkbox" checked={kies.includes(a.id)} onChange={(e) => setKies((k) => (e.target.checked ? [...k, a.id] : k.filter((x) => x !== a.id)))} />
                  : (isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />)}</td>
                <td><b>{a.title}</b><br /><small className="hint">{a.category}{a.service ? ` · ${a.service}` : ''}{STATUS[a.state] ? ` · ${STATUS[a.state]}` : ''}</small></td>
                <td className="r" style={{ whiteSpace: 'nowrap' }}>{a.done ? <Chip k="g">Voltooid</Chip> : <><b>+{a.gainPct.toFixed(2)}%</b><br /><small className="hint">{a.score} / {a.max} pt</small></>}</td>
                <td>{IMPACT[a.userImpact] ? <Chip k={IMPACT[a.userImpact][1]}>{IMPACT[a.userImpact][0]}</Chip> : '-'}</td>
                <td><small>{a.cost || '-'}</small></td>
                <td>{reg[a.id] ? <FortifyChip a={a} r={reg[a.id]} /> : a.done ? '' : a.fix ? (a.fix.applied ? <Chip k="g" title="De instelling staat al goed; Microsoft werkt de score binnen 24-48 uur bij.">Al aangepast</Chip>
                  : a.fix.possible ? <Chip k="o">Direct mogelijk</Chip> : <Chip k="mu">Exchange nodig</Chip>) : <Chip k="mu">Handmatig</Chip>}</td>
              </tr>,
              isOpen && (
                <tr key={a.id + '-d'}><td /><td colSpan={5} style={{ background: 'var(--bg, #f6f8fa)' }}>
                  <div className="kv" style={{ gridTemplateColumns: '1fr', gap: 10, padding: '6px 0' }}>
                    {a.fix && <div><label>Wat de app aanpast</label><div style={{ fontWeight: 400 }}>{a.fix.what}</div></div>}
                    <div><label style={{ color: 'var(--rd)' }}>Negatieve impact</label><div style={{ fontWeight: 400, whiteSpace: 'pre-line' }}>
                      {a.fix ? a.fix.impact : a.impactNl || 'Onbekend.'}
                      {!a.fix && a.remediationImpact && <><br /><small className="hint">Microsoft: {a.remediationImpact}</small></>}</div></div>
                    {a.remediation && <div><label>Uitleg van Microsoft (Engels)</label><div style={{ fontWeight: 400, whiteSpace: 'pre-line', maxHeight: 220, overflow: 'auto' }}><small>{a.remediation}</small></div></div>}
                  </div>
                  <div className="btns" style={{ marginBottom: 6 }}>
                    {kan && a.fix.applied !== true && <Btn s icon={Zap} onClick={() => toepassen([a])}>Direct toepassen</Btn>}
                    {fort && !a.done && !reg[a.id] && <><Btn s v={kan ? '' : 'p'} icon={ShieldHalf} onClick={() => viaFortify([a])}>Via Fortify toepassen</Btn>
                      <Btn s icon={XCircle} onClick={() => negeren([a])}>In Fortify negeren</Btn></>}
                    {reg[a.id] && <><span className="hint" style={{ margin: 0 }}>{reg[a.id].how === 'dismiss' ? 'Genegeerd' : 'Via Fortify'} door {reg[a.id].by} op {reg[a.id].at}{reg[a.id].note ? ` · ${reg[a.id].note}` : ''}</span>
                      <Btn s icon={RotateCcw} onClick={() => fortLog([a], reg[a.id].how, '', true)}>Terugzetten</Btn></>}
                    {a.actionUrl && <Btn s icon={ExternalLink} onClick={() => portaal(a.actionUrl)}>Openen in beheercentrum</Btn>}
                  </div>
                </td></tr>
              ),
            ];
          })}</tbody>
        </table>
        {!shown.length && <div className="hint">Geen acties in deze selectie.</div>}
      </Card>
    </>
  );
}
