// Microsoft 365 > Compliance > AI buiten Copilot (ai.*, v2.146): zien welke AI er gebruikt wordt, beperken in niveaus, uitzonderingen,
// logboek en een PDF-rapport voor de klant (bewijs). Backend: h_aibeheer.py.
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Bot, CheckCircle2, FileDown, Info, RefreshCw, ShieldCheck, Users, XCircle, CheckIcon } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, CheckList, Chip, Loading, Tabs, dt } from '../ui.jsx';
import { Toestemming } from '../Toestemming.jsx';

const NIV = { err: [XCircle, 'r'], warn: [AlertTriangle, 'o'], info: [Info, 'b'] };
const CONSENT = { all: ['Iedereen mag elke app toegang geven', 'r'], low: ['Alleen geverifieerde apps met weinig rechten', 'o'], none: ['Alleen beheerders', 'g'] };

// zelfde regel als h_aibeheer.geblokkeerd
function geblokt(levels, services, niveau, toe, blok) {
  const n = levels.find((l) => l.key === niveau) || levels[0];
  const uit = new Set(services.filter((s) => n.block.includes(s.kind)).map((s) => s.key));
  blok.forEach((k) => uit.add(k));
  if (!n.noAllow) toe.forEach((k) => uit.delete(k));
  return uit;
}

export default function AiBeheer() {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('gebruik');
  const laad = () => api('ai.stand', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="AI-gebruik ophalen (apps, aanmeldingen, computers)..." />;
  if (d.error) return <><Kop laad={laad} /><Msg kind="err">{d.error}</Msg></>;
  const pdf = async () => { await act('ai.pdf', { names: true }, { msg: 'Rapport maken...' }); };
  const niveau = d.levels.find((l) => l.key === d.level);
  const gezien = d.services.filter((s) => s.seen).length;
  const risk = d.apps.filter((a) => a.risky.length && a.enabled).length;
  return (
    <div className="aib">
      <Kop laad={laad} pdf={pdf} />
      <div className="prb-tegels">
        <div className="prb-tegel b"><b><ShieldCheck size={16} /> {niveau?.label}</b><span>ingesteld niveau{d.choice?.at ? ` · ${d.choice.at}` : ''}</span></div>
        <div className={`prb-tegel ${gezien ? 'o' : 'g'}`}><b>{gezien}</b><span>AI-diensten aangetroffen</span></div>
        <div className={`prb-tegel ${risk ? 'r' : 'g'}`}><b>{risk}</b><span>apps met toegang tot gegevens</span></div>
        <div className="prb-tegel"><b>{d.services.filter((s) => s.blocked).length}</b><span>diensten geblokkeerd</span></div>
      </div>
      {Object.keys(d.errors).length > 0 && <Msg kind="warn">Niet alles kon worden gelezen: {Object.entries(d.errors).map(([k, v]) => `${k}: ${v}`).join(' · ')}</Msg>}
      <Tabs value={tab} onChange={setTab} tabs={[['gebruik', 'Wat er gebruikt wordt', Bot], ['beleid', 'Beleid instellen', ShieldCheck], ['uitz', 'Uitzonderingen', Users], ['log', 'Logboek', Info]]} />
      {tab === 'gebruik' && <Gebruik d={d} />}
      {tab === 'beleid' && <Beleid d={d} klaar={() => { laad(); setTab('gebruik'); }} />}
      {tab === 'uitz' && <Uitzonderingen d={d} laad={laad} />}
      {tab === 'log' && <Logboek d={d} />}
    </div>);
}

function Kop({ laad, pdf }) {
  return (<div className="prb-kop"><Bot size={22} /><div><h2>AI buiten Copilot</h2>
    <span>Zien welke AI-diensten medewerkers gebruiken, beperken in niveaus en een rapport voor de klant als bewijs.</span></div>
    {pdf && <Btn s icon={FileDown} onClick={pdf}>Rapport voor de klant (PDF)</Btn>}
    <Btn s icon={RefreshCw} onClick={laad}>Vernieuwen</Btn></div>);
}

function Gebruik({ d }) {
  return (<>
    <div className="prb-problemen">{d.findings.map((f, i) => { const [I, k] = NIV[f.level]; return <div key={i} className={`prb-probleem ${k}`}><I size={18} /><div><b>{f.title}</b><p>{f.text}</p></div></div>; })}</div>
    <h3>AI-diensten</h3>
    <table className="prb-tabel"><thead><tr><th>Dienst</th><th>Soort</th><th>Gebruikers (aanmeldingen 30 d.)</th><th>Computers</th><th>Beleid</th></tr></thead><tbody>
      {d.services.map((s) => <tr key={s.key} className={s.seen ? '' : 'aib-stil'}><td><b>{s.name}</b></td><td>{s.kindLabel}</td>
        <td title={s.users.join('\n')}>{s.users.length || (s.apps ? 'app gekoppeld' : '-')}</td><td>{s.devices || '-'}</td>
        <td>{s.blocked ? <Chip k="r">geblokkeerd</Chip> : s.allowed ? <Chip k="g">toegestaan</Chip> : <Chip k="mu">open</Chip>}</td></tr>)}
    </tbody></table>
    <h3>AI-apps gekoppeld aan Microsoft 365</h3>
    {d.apps.length ? <table className="prb-tabel"><thead><tr><th>App</th><th>Uitgever</th><th>Mag lezen</th><th>Aanmeldingen 30 d.</th><th>Status</th></tr></thead><tbody>
      {d.apps.map((a) => <tr key={a.id}><td><b>{a.name}</b>{a.everyone && <> <Chip k="o">voor iedereen</Chip></>}</td><td>{a.publisher}{a.verified ? <span title="Geverifieerde uitgever"> <CheckIcon size={13} style={{ verticalAlign: -2, color: 'var(--gr)' }} /></span> : ''}</td>
        <td>{a.risky.length ? <Chip k="r">{a.risky.join(', ')}</Chip> : (a.scopes.join(', ') || 'alleen aanmelden')}</td>
        <td title={(a.signins.users || []).join('\n')}>{a.signins.count} ({a.signins.users.length} gebr.){a.signins.last ? ` · laatst ${dt(a.signins.last)}` : ''}</td>
        <td>{a.enabled ? <Chip k="o">aan</Chip> : <Chip k="g">uitgeschakeld</Chip>}</td></tr>)}
    </tbody></table> : <div className="hint">Geen AI-apps gekoppeld aan Microsoft 365.</div>}
    <h3>AI-programma's op computers (Intune)</h3>
    {d.programs.length ? <table className="prb-tabel"><thead><tr><th>Programma</th><th>Versie</th><th>Computers</th></tr></thead><tbody>
      {d.programs.map((p) => <tr key={p.id}><td><b>{p.name}</b></td><td>{p.version}</td><td>{(p.deviceNames || []).join(', ') || p.devices}</td></tr>)}
    </tbody></table> : <div className="hint">Geen AI-programma's gevonden op de computers.</div>}
    <div className="hint">Toestemming voor apps: <Chip k={(CONSENT[d.consent] || ['', 'mu'])[1]}>{(CONSENT[d.consent] || ['onbekend'])[0]}</Chip>
      {' · '}Browserbeleid: {d.policy ? 'actief in Intune' : 'niet ingesteld'}{' · '}Defender: {d.indicators ? `${d.indicators} domein(en) geblokkeerd` : 'niet ingesteld'}
      {' · '}Copilot-licenties: {d.license.copilot || 0}{d.license.businessPremium === false ? ' · geen Business Premium gevonden' : ''}</div>
  </>);
}

function Beleid({ d, klaar }) {
  const c = d.choice || {};
  const [niveau, setNiveau] = useState(c.level || 'veilig');
  const [toe, setToe] = useState(c.allowed || []);
  const [blok, setBlok] = useState(c.blocked || []);
  const [defender, setDefender] = useState(!!c.defender);
  const [uitApps, setUitApps] = useState(() => d.apps.filter((a) => a.enabled && a.risky.length).map((a) => a.id));
  const [aanApps, setAanApps] = useState([]);
  const [noot, setNoot] = useState('');
  const n = d.levels.find((l) => l.key === niveau);
  const uit = useMemo(() => geblokt(d.levels, d.services, niveau, toe, blok), [niveau, toe, blok]); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (s, w) => { setToe(toe.filter((k) => k !== s.key).concat(w === 'toe' ? [s.key] : [])); setBlok(blok.filter((k) => k !== s.key).concat(w === 'blok' ? [s.key] : [])); };
  const pas = async () => {
    const regels = [`Niveau: ${n.label}`, `${uit.size} dienst(en) geblokkeerd in Edge en Chrome${defender ? ' en via Defender' : ''}`];
    if (n.consent) regels.push(n.consent === 'none' ? 'Medewerkers kunnen apps geen toegang meer geven' : 'Medewerkers alleen nog geverifieerde apps met weinig rechten');
    if (n.apps && uitApps.length) regels.push(`${uitApps.length} AI-app(s) uitschakelen: ${d.apps.filter((a) => uitApps.includes(a.id)).map((a) => a.name).join(', ')}`);
    if (aanApps.length) regels.push(`${aanApps.length} app(s) weer inschakelen`);
    if (!await ask(`Dit beleid toepassen bij deze klant?\n\n${regels.map((r) => `- ${r}`).join('\n')}\n\nAlles is terug te draaien door een ander niveau te kiezen.`, 'Toepassen')) return;
    const r = await act('ai.toepassen', { level: niveau, allowed: toe, blocked: blok, defender, apps: n.apps ? uitApps : [], enable: aanApps, appNames: Object.fromEntries(d.apps.map((a) => [a.id, a.name])), note: noot }, { msg: 'AI-beleid toepassen...' });
    if (!r) return;
    if (r.errors.length) toast(`Toegepast, maar niet alles gelukt: ${r.errors.join('; ')}`, 'e'); else toast(`Toegepast: ${r.steps.length} stap(pen). Intune zet het browserbeleid bij de volgende synchronisatie op de computers.`, 'g');
    klaar();
  };
  return (<div className="aib-beleid">
    <h3>1. Kies het niveau</h3>
    <div className="aib-niveaus">{d.levels.map((l) => <button key={l.key} type="button" className={niveau === l.key ? 'aan' : ''} onClick={() => setNiveau(l.key)}>
      <b>{l.label}</b><span>{l.text}</span>{c.level === l.key && <Chip k="b">huidig</Chip>}</button>)}</div>

    <h3>2. Per dienst (optioneel)</h3>
    <div className="hint" style={{ marginTop: 0 }}>Bijvoorbeeld: de klant heeft ChatGPT Enterprise, dan ChatGPT toestaan. {n.noAllow ? 'Bij Alleen Copilot kan niets worden toegestaan; gebruik de uitzonderingsgroep.' : ''}</div>
    <table className="prb-tabel"><thead><tr><th>Dienst</th><th>Soort</th><th>Aangetroffen</th><th>Keuze</th><th>Uitkomst</th></tr></thead><tbody>
      {d.services.map((s) => { const w = toe.includes(s.key) ? 'toe' : blok.includes(s.key) ? 'blok' : 'std'; return <tr key={s.key}>
        <td><b>{s.name}</b><div className="hint" style={{ margin: 0 }}>{s.domains.join(', ')}</div></td><td>{s.kindLabel}</td><td>{s.seen ? 'ja' : '-'}</td>
        <td><select value={w} onChange={(e) => zet(s, e.target.value)}><option value="std">volgens niveau</option>{!n.noAllow && <option value="toe">toestaan</option>}<option value="blok">altijd blokkeren</option></select></td>
        <td>{uit.has(s.key) ? <Chip k="r">geblokkeerd</Chip> : <Chip k="g">open</Chip>}</td></tr>; })}
    </tbody></table>

    {n.apps && d.apps.length > 0 && <><h3>3. AI-apps in Microsoft 365</h3>
      <div className="hint" style={{ marginTop: 0 }}>Uitgeschakelde apps kunnen niet meer bij mail, bestanden of agenda. Omkeerbaar.</div>
      <div className="prb-keuze">{d.apps.map((a) => <label key={a.id} className="chk">
        {a.enabled ? <input type="checkbox" checked={uitApps.includes(a.id)} onChange={(e) => setUitApps(e.target.checked ? [...uitApps, a.id] : uitApps.filter((x) => x !== a.id))} />
          : <input type="checkbox" checked={aanApps.includes(a.id)} onChange={(e) => setAanApps(e.target.checked ? [...aanApps, a.id] : aanApps.filter((x) => x !== a.id))} />}
        <span>{a.enabled ? 'Uitschakelen: ' : 'Weer inschakelen: '}<b>{a.name}</b> <small>{a.risky.length ? `mag ${a.risky.join(', ')}` : 'alleen aanmelden'}</small></span></label>)}</div></>}

    <h3>{n.apps && d.apps.length ? '4' : '3'}. Extra</h3>
    <label className="chk"><input type="checkbox" checked={defender} onChange={(e) => setDefender(e.target.checked)} />
      <span>Ook buiten de browser blokkeren met Microsoft Defender (Firefox, desktop-apps zoals ChatGPT). <small>Werkt alleen als netwerkbeveiliging in Defender aan staat (blokkeermodus); geldt voor alle computers, zonder uitzonderingen per persoon.</small></span></label>
    {defender && d.mdeApp === false && <Toestemming tekst="De app-registratie van Justdata heeft het recht voor de Defender-API (Ti.ReadWrite) nog niet. Een Global Administrator van Justdata zet het er eenmalig op; daarna krijgen klantkoppelingen het vanzelf." klaar={() => toast('Defender-recht ingesteld')} />}
    <label className="f">Reden of verzoek van de klant (komt in het rapport)</label>
    <input value={noot} onChange={(e) => setNoot(e.target.value)} placeholder="Bijv. op verzoek van de directie: alleen Copilot, ChatGPT Enterprise toegestaan" />
    <div className="btns" style={{ marginTop: 12 }}><Btn v="p" icon={ShieldCheck} onClick={pas}>Toepassen</Btn></div>
  </div>);
}

function Uitzonderingen({ d, laad }) {
  const [items, setItems] = useState(null);
  const [nu, setNu] = useState((d.group?.members || []).map((m) => m.id));
  useEffect(() => { api('prt.kandidaten', { kind: 'users' }, { quiet: true }).then((r) => setItems(r.items)).catch(() => setItems([])); }, []);
  const oud = (d.group?.members || []).map((m) => m.id);
  const bewaar = async () => {
    const add = nu.filter((x) => !oud.includes(x)); const remove = oud.filter((x) => !nu.includes(x));
    if (!add.length && !remove.length) return;
    if (await act('ai.uitzondering', { add, remove }, { msg: 'Uitzonderingen bijwerken...' })) { toast(`${add.length} erbij, ${remove.length} eraf.`, 'g'); laad(); }
  };
  return (<div>
    <div className="hint" style={{ marginTop: 0 }}>Medewerkers in de groep 'AI - Uitzondering' vallen buiten het browserbeleid en mogen de geblokkeerde AI-diensten wel gebruiken. (De Defender-blokkade geldt voor iedereen.)</div>
    {items ? <CheckList items={items.map((x) => ({ v: x.id, l: x.name, s: x.sub }))} value={nu} onChange={setNu} height={320} /> : <Loading />}
    <div className="btns" style={{ marginTop: 10 }}><Btn v="p" onClick={bewaar}>Opslaan</Btn></div>
  </div>);
}

function Logboek({ d }) {
  const h = [...(d.choice?.history || [])].reverse();
  if (!h.length) return <div className="hint">Nog geen wijzigingen.</div>;
  return (<div className="prb-problemen">{h.map((x, i) => <div key={i} className={`prb-probleem ${x.errors?.length ? 'o' : 'b'}`}>
    {x.errors?.length ? <AlertTriangle size={18} /> : <CheckCircle2 size={18} />}
    <div><b>{x.at} · {(d.levels.find((l) => l.key === x.level) || {}).label || x.level}{x.by ? ` · ${x.by}` : ''}</b>
      <ol>{(x.steps || []).map((s, j) => <li key={j}>{s}</li>)}{(x.errors || []).map((s, j) => <li key={`e${j}`} style={{ color: '#be2828' }}>Niet gelukt: {s}</li>)}</ol>
      {x.note && <p><i>{x.note}</i></p>}</div></div>)}</div>);
}
