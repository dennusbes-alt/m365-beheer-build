// Universal Print (v2.89): printers, delen (wie mag printen), afdruktaken, connectors en instellingen. Backend: h_print.py.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, ExternalLink, Info, MapPin, Pencil, Plus, Printer, RefreshCw, Server, Share2, ShieldCheck, Trash2, Users, UsersRound, X, XCircle } from 'lucide-react';
import { Toestemming } from '../Toestemming.jsx';
import { act, api } from '../api.js';
import Mislukt from '../Mislukt.jsx';
import { Msg, ask, askType, openModal } from '../overlays.jsx';
import { Btn, Chip, Loading, Picker, SearchBox, Tabs, dt, useFilter, MeerMenu } from '../ui.jsx';

const DETAIL = { mediaEmpty: 'papier op', mediaJam: 'papierstoring', tonerLow: 'toner bijna op', tonerEmpty: 'toner op', doorOpen: 'klep open', offline: 'offline',
  inputTrayMissing: 'lade ontbreekt', outputAreaFull: 'uitvoerlade vol', markerSupplyLow: 'inkt/toner bijna op', markerSupplyEmpty: 'inkt/toner op', paused: 'gepauzeerd' };
const kleur = (s) => (s === 'idle' ? 'g' : s === 'processing' ? 'b' : s === 'stopped' ? 'r' : 'mu');

export default function Printen() {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [tab, setTab] = useState('printers');
  // vers = true na een wijziging of Vernieuwen; bij het openen mag het antwoord van de laatste 30 s
  const laad = async (vers = true) => { setFout(''); try { setD(await api('print.overzicht', vers ? { fresh: true } : {}, { quiet: true })); } catch (e) { setFout(e.message); setD((x) => x || null); } };
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout && fout.startsWith('KLANTLOGIN: ')) return <><Kop laad={laad} /><KlantLogin tekst={fout.slice(12)} klaar={() => laad(true)} /><Uitleg /></>;
  if (fout && fout.startsWith('TOESTEMMING: ')) return <><Kop laad={laad} /><Toestemming tekst={fout.slice(13)} klaar={() => laad(true)} /><Uitleg /></>;
  if (fout && !d) return <><Kop laad={laad} /><Msg kind="err">{fout}</Msg><Uitleg /></>;
  if (!d) return <Loading text="Universal Print ophalen..." />;
  const gestopt = d.printers.filter((p) => p.state === 'stopped').length;
  const ongedeeld = d.printers.filter((p) => !p.shares.length).length;
  return (
    <>
      <Kop laad={laad} portal={d.portal} />
      {d.account && <div className="hint">Universal Print via het klantaccount <b>{d.account}</b> (alleen deze sessie). <a className="lnk" onClick={async () => { if (await act('print.klantlogout', {})) laad(true); }}>Afmelden</a></div>}
      {d.license === false && <Msg kind="warn">Er is geen licentie met Universal Print gevonden bij deze klant (zit in Microsoft 365 Business Premium, E3 en E5). Zonder licentie kunnen gebruikers niet printen.</Msg>}
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="qd-tegels mt-tegels">
        <Tegel I={Printer} l="Printers" n={d.printers.length} s="geregistreerd" on={tab === 'printers'} klik={() => setTab('printers')} />
        <Tegel I={AlertTriangle} l="Gestopt" n={gestopt} s="hebben aandacht nodig" rood={gestopt > 0} klik={() => setTab('printers')} />
        <Tegel I={Share2} l="Gedeeld" n={d.shares.length} s={ongedeeld ? `${ongedeeld} printer(s) nog niet gedeeld` : 'alle printers gedeeld'} on={tab === 'shares'} klik={() => setTab('shares')} />
        <Tegel I={Server} l="Connectors" n={d.connectors.length} s="voor printers zonder cloud" on={tab === 'connectors'} klik={() => setTab('connectors')} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[['printers', `Printers (${d.printers.length})`, Printer], ['shares', `Gedeeld (${d.shares.length})`, Share2], ['connectors', `Connectors (${d.connectors.length})`, Server], ['instellingen', 'Instellingen', Info]]} />
      {tab === 'printers' && <Printers d={d} laad={laad} />}
      {tab === 'shares' && <Shares d={d} laad={laad} />}
      {tab === 'connectors' && <Connectors d={d} laad={laad} />}
      {tab === 'instellingen' && <Instellingen d={d} laad={laad} />}
    </>);
}

function Kop({ laad, portal }) {
  return (
    <div className="headrow"><div className="m"><h2 style={{ margin: 0 }}>Universal Print</h2>
      <p className="sub">Printers in de cloud: zonder printservers en zonder drivers op de computers. Deel een printer en bepaal wie erop mag printen.</p></div>
      <div className="btns"><Btn s icon={RefreshCw} onClick={laad}>Vernieuwen</Btn>
        {portal && <Btn s icon={ExternalLink} onClick={() => act('open.url', { url: portal }, { quiet: true })}>Azure-portal</Btn>}</div></div>);
}

function Tegel({ I, l, n, s, on, rood, klik }) {
  return <button type="button" className={`qd-tegel mt-tegel${on ? ' on' : ''}`} onClick={klik}><I size={18} /><span className="l">{l}</span><span className="n" style={rood ? { color: 'var(--rd)' } : undefined}>{n}</span><span className="s">{s}</span></button>;
}

function Uitleg() {
  return (
    <div className="up-uitleg">
      <b>Zo komt een printer in Universal Print</b>
      <ol>
        <li><b>Printer met Universal Print aan boord</b> (veel nieuwe HP, Canon, Ricoh, Konica, Xerox): in het menu van de printer Universal Print aanzetten en aanmelden met een beheerder van de klant.</li>
        <li><b>Andere printers</b>: installeer de Universal Print-connector op een Windows-pc of server bij de klant die altijd aan staat (download: aka.ms/UPConnector), meld aan en vink de printers aan.</li>
        <li>Daarna verschijnt de printer hier. Deel hem en kies wie mag printen; gebruikers voegen hem toe via Instellingen &gt; Printers &gt; Printer toevoegen.</li>
      </ol>
      <span className="hint">Rechten: GDAP-rol Printer Administrator en een licentie met Universal Print (Business Premium, E3 of E5).</span>
    </div>);
}

// ---------------------------------------------------------------- printers
function Printers({ d, laad }) {
  const [q, setQ] = useState('');
  const lijst = useFilter(d.printers, q, (p) => [p.name, p.model, p.manufacturer, p.location, p.stateNl]);
  const delen = async (p) => { if (await openModal((close) => <ShareEditor d={d} start={{ printerId: p.id, name: p.name, allowAll: false }} close={close} />)) laad(); };
  const bewerk = async (p) => { if (await openModal((close) => <PrinterEditor p={p} close={close} />)) laad(); };
  const weg = async (p) => {
    if (!(await askType(`Printer '${p.name}' uit Universal Print verwijderen? De registratie vervalt; gebruikers kunnen er niet meer op printen. Opnieuw toevoegen kan via de printer of de connector.`, 'VERWIJDER'))) return;
    if (await act('print.printer.delete', { id: p.id, name: p.name }, { msg: 'Verwijderen...' })) laad();
  };
  const taken = (p) => openModal((close) => <Taken p={p} close={close} />, { wide: true });
  return (
    <>
      <div className="btns" style={{ margin: '4px 0 12px' }}><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, model of locatie..." /></div></div>
      {!d.printers.length ? <Uitleg /> : (
        <div className="up-raster">
          {lijst.map((p) => (
            <div key={p.id} className={`up-kaart ${p.state}`}>
              <div className="up-kop"><span className="up-ic"><Printer size={20} /></span>
                <div className="up-naam"><b>{p.name}</b><small>{[p.manufacturer, p.model].filter(Boolean).join(' ')}</small></div>
                <Chip k={kleur(p.state)}>{p.stateNl}</Chip></div>
              {(p.details.length > 0 || p.description) && <div className="up-melding"><AlertTriangle size={14} />{[...new Set([p.description, ...p.details.map((x) => DETAIL[x] || x)].filter(Boolean).map((x) => x.toLowerCase()))].join(' · ')}</div>}
              <div className="up-feit"><MapPin size={13} />{p.location || <span className="hint" style={{ margin: 0 }}>geen locatie ingevuld</span>}</div>
              <div className="up-feit"><Share2 size={13} />{p.shares.length ? p.shares.map((s) => <Chip key={s.id} k="b">{s.name}{s.allowAll ? ' · iedereen' : ''}</Chip>) : <span className="up-niet">nog niet gedeeld: niemand kan erop printen</span>}</div>
              <div className="btns up-knoppen">
                {!p.shares.length ? <Btn s icon={Share2} onClick={() => delen(p)}>Delen</Btn> : <Btn s icon={Plus} onClick={() => delen(p)} title="Nog een share (bijv. voor een andere groep)">Delen</Btn>}
                <Btn s icon={Printer} onClick={() => taken(p)}>Afdruktaken</Btn>
                <MeerMenu items={[
                  { icon: Pencil, label: 'Naam en locatie', onClick: () => bewerk(p) },
                  { icon: Trash2, label: 'Uit Universal Print verwijderen', v: 'd', onClick: () => weg(p) },
                ]} />
              </div>
            </div>))}
        </div>)}
    </>);
}

function PrinterEditor({ p, close }) {
  const [naam, setNaam] = useState(p.name);
  const [l, setL] = useState({ building: '', floor: '', roomName: '', city: '', ...p.locationRaw });
  const veld = (k, t) => <label className="f">{t}<input value={l[k] || ''} onChange={(e) => setL({ ...l, [k]: e.target.value })} /></label>;
  const ok = async () => { if (await act('print.printer.save', { id: p.id, name: naam, location: l }, { msg: 'Opslaan...' })) close(true); };
  return <>
    <h3><Pencil size={18} /> {p.name}</h3>
    <label className="f">Naam (zo zien beheerders hem)<input value={naam} onChange={(e) => setNaam(e.target.value)} style={{ width: '100%' }} /></label>
    <div className="up-velden">{veld('building', 'Gebouw')}{veld('floor', 'Verdieping')}{veld('roomName', 'Ruimte')}{veld('city', 'Plaats')}</div>
    <div className="hint">Met de locatie vinden gebruikers de juiste printer bij het toevoegen.</div>
    <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" onClick={ok} disabled={!naam.trim()}>Opslaan</Btn></div>
  </>;
}

function Taken({ p, close }) {
  const [l, setL] = useState(null);
  const laad = () => api('print.jobs', { printerId: p.id }, { quiet: true }).then((r) => setL(r.jobs)).catch((e) => setL({ fout: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const stop = async (j) => { if (await ask(`Afdruktaak '${j.name || j.id}' van ${j.by || 'onbekend'} annuleren?`, 'Annuleren', true) && await act('print.job.cancel', { printerId: p.id, jobId: j.id, printer: p.name })) laad(); };
  return <>
    <h3><Printer size={18} /> Afdruktaken: {p.name}</h3>
    {!l ? <Loading text="Afdruktaken ophalen..." /> : l.fout ? <Msg kind="err">{l.fout}</Msg> : !l.length ? <Msg kind="info">Geen afdruktaken in de wachtrij of geschiedenis.</Msg> : (
      <table><thead><tr><th>Document</th><th>Door</th><th>Tijd</th><th>Status</th><th /></tr></thead>
        <tbody>{l.map((j) => <tr key={j.id}><td>{j.name || <span className="hint">(geen naam)</span>}</td><td>{j.by}</td><td>{dt(j.created)}</td>
          <td><Chip k={j.state === 'completed' ? 'g' : ['stopped', 'aborted'].includes(j.state) ? 'r' : j.state === 'canceled' ? 'mu' : 'b'}>{j.stateNl}</Chip>{j.description && <div className="hint">{j.description}</div>}</td>
          <td className="r">{['pending', 'processing', 'paused', 'stopped'].includes(j.state) && <Btn s v="dl" icon={XCircle} onClick={() => stop(j)}>Annuleren</Btn>}</td></tr>)}</tbody></table>)}
    <div className="foot"><Btn icon={RefreshCw} onClick={laad}>Vernieuwen</Btn><Btn onClick={() => close()}>Sluiten</Btn></div>
  </>;
}

// ---------------------------------------------------------------- gedeelde printers
function Shares({ d, laad }) {
  const nieuw = async () => { if (await openModal((close) => <ShareEditor d={d} start={{ printerId: '', name: '', allowAll: false }} close={close} />)) laad(); };
  const bewerk = async (s) => { if (await openModal((close) => <ShareEditor d={d} start={s} close={close} />, { wide: true })) laad(); };
  const weg = async (s) => {
    if (!(await ask(`Share '${s.name}' verwijderen? Gebruikers zien de printer dan niet meer (de printer zelf blijft geregistreerd).`, 'Verwijderen', true))) return;
    if (await act('print.share.delete', { id: s.id, name: s.name }, { msg: 'Verwijderen...' })) laad();
  };
  return (
    <>
      <div className="btns" style={{ margin: '4px 0 12px', justifyContent: 'flex-end' }}><Btn v="p" icon={Plus} disabled={!d.printers.length} onClick={nieuw}>Printer delen</Btn></div>
      {!d.shares.length ? <Msg kind="info">Nog geen gedeelde printers. Deel een printer, dan kunnen gebruikers hem toevoegen.</Msg> : (
        <div className="list">{d.shares.map((s) => (
          <div key={s.id} className="li" onClick={() => bewerk(s)}>
            <Share2 size={16} /><span className="m"><b>{s.name}</b><small>printer: {s.printer || s.printerId}</small></span>
            {s.allowAll ? <Chip k="g"><Users size={11} /> iedereen</Chip> : <Chip k="o"><UsersRound size={11} /> gekozen gebruikers/groepen</Chip>}
            <Btn s icon={Pencil} onClick={(e) => { e.stopPropagation(); bewerk(s); }}>Wie mag printen</Btn>
            <Btn s v="dl" icon={Trash2} onClick={(e) => { e.stopPropagation(); weg(s); }} />
          </div>))}</div>)}
    </>);
}

function ShareEditor({ d, start, close }) {
  const [x, setX] = useState({ ...start });
  const [toegang, setToegang] = useState(null);
  const [kies, setKies] = useState(null);   // {users, groups}
  const bestaand = !!start.id;
  const herlaad = () => api('print.share.access', { id: start.id }, { quiet: true }).then(setToegang).catch((e) => setToegang({ fout: e.message }));
  useEffect(() => {
    if (bestaand) herlaad();
    Promise.all([api('users', {}, { quiet: true }).catch(() => ({ users: [] })), api('groups.list', { fresh: false }, { quiet: true }).catch(() => ({ groups: [] }))])
      .then(([u, g]) => setKies({ users: u.users.map((y) => ({ v: `u:${y.id}`, l: y.name, s: y.upn })), groups: g.groups.filter((y) => ['M365', 'Beveiliging', 'Dynamisch'].includes(y.type)).map((y) => ({ v: `g:${y.id}`, l: y.name, s: `groep · ${y.type}` })) }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const toevoegen = async (i) => {
    const [soort, id] = i.v.split(':');
    if (await act('print.share.access.add', { id: start.id, name: x.name, users: soort === 'u' ? [id] : [], groups: soort === 'g' ? [id] : [] }, { msg: 'Toegang geven...' })) herlaad();
  };
  const intrekken = async (soort, y) => { if (await act('print.share.access.remove', { id: start.id, name: x.name, who: y.name, [soort === 'u' ? 'userId' : 'groupId']: y.id }, { msg: 'Intrekken...' })) herlaad(); };
  const ok = async () => { if (await act('print.share.save', { id: start.id, printerId: x.printerId, name: x.name, allowAll: x.allowAll }, { msg: 'Opslaan...' })) close(true); };
  return <>
    <h3><Share2 size={18} /> {bestaand ? `Share: ${start.name}` : 'Printer delen'}</h3>
    {!bestaand && <label className="f">Printer<select value={x.printerId} onChange={(e) => { const p = d.printers.find((y) => y.id === e.target.value); setX({ ...x, printerId: e.target.value, name: x.name || p?.name || '' }); }} style={{ width: '100%' }}>
      <option value="">Kies een printer...</option>{d.printers.map((p) => <option key={p.id} value={p.id}>{p.name}{p.location ? ` (${p.location})` : ''}</option>)}</select></label>}
    <label className="f">Naam voor gebruikers (zo vinden ze de printer)<input value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} style={{ width: '100%' }} /></label>
    <div className="up-wie">
      <button type="button" className={x.allowAll ? 'on' : ''} onClick={() => setX({ ...x, allowAll: true })}><Users size={16} /><b>Iedereen in de organisatie</b><small>Alle gebruikers met een licentie mogen printen</small></button>
      <button type="button" className={!x.allowAll ? 'on' : ''} onClick={() => setX({ ...x, allowAll: false })}><UsersRound size={16} /><b>Alleen gekozen gebruikers en groepen</b><small>Bijvoorbeeld alleen het magazijn</small></button>
    </div>
    {!x.allowAll && (bestaand ? (
      <div className="up-toegang">
        <b>Mag printen</b>
        {!toegang ? <Loading text="Ophalen..." /> : toegang.fout ? <Mislukt wat="Wie mag printen" tekst={toegang.fout} opnieuw={() => { setToegang(null); herlaad(); }} /> : !toegang.users.length && !toegang.groups.length ? <div className="hint">Nog niemand. Voeg hieronder gebruikers of groepen toe.</div> : (
          <div className="up-chips">{toegang.groups.map((g) => <span key={g.id} className="up-chip"><UsersRound size={12} />{g.name}<button type="button" title="Intrekken" onClick={() => intrekken('g', g)}><X size={12} /></button></span>)}
            {toegang.users.map((u) => <span key={u.id} className="up-chip"><Users size={12} />{u.name}<button type="button" title="Intrekken" onClick={() => intrekken('u', u)}><X size={12} /></button></span>)}</div>)}
        {kies ? <Picker items={[...kies.groups, ...kies.users]} onPick={toevoegen} placeholder="Zoek gebruiker of groep om toe te voegen..." height={170} /> : <Loading text="Gebruikers en groepen ophalen..." />}
      </div>) : <div className="hint">Na het opslaan open je de share opnieuw om gebruikers en groepen toe te voegen.</div>)}
    <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" onClick={ok} disabled={!x.name.trim() || !x.printerId}>{bestaand ? 'Opslaan' : 'Delen'}</Btn></div>
  </>;
}

// ---------------------------------------------------------------- connectors en instellingen
function Connectors({ d, laad }) {
  const weg = async (c) => { if (await askType(`Connector '${c.name}' verwijderen? De printers die via deze connector lopen werken dan niet meer.`, 'VERWIJDER') && await act('print.connector.delete', { id: c.id, name: c.name }, { msg: 'Verwijderen...' })) laad(); };
  return !d.connectors.length ? <Msg kind="info">Geen connectors. Een connector is alleen nodig voor printers zonder Universal Print aan boord (download: aka.ms/UPConnector).</Msg> : (
    <div className="list">{d.connectors.map((c) => (
      <div key={c.id} className="li"><Server size={16} /><span className="m"><b>{c.name}</b><small>{[c.host, c.os, c.version && `versie ${c.version}`, c.registered && `sinds ${dt(c.registered)}`].filter(Boolean).join(' · ')}</small></span>
        <Btn s v="dl" icon={Trash2} onClick={() => weg(c)} /></div>))}</div>);
}

function Instellingen({ d, laad }) {
  const zet = async (aan) => { if (await act('print.settings.save', { conversion: aan }, { msg: 'Opslaan...' })) laad(); };
  return <>
    {d.settings ? (
      <div className="up-inst">
        <div><b>Documentconversie</b><span className="hint" style={{ margin: 0 }}>Zet documenten om voor printers die geen PDF of XPS begrijpen. Aanzetten als gebruikers vanaf Mac, iPhone of oudere apps printen.</span></div>
        <div className="ca-stand"><button type="button" className={`enabled${d.settings.conversion ? ' on' : ''}`} onClick={() => !d.settings.conversion && zet(true)}>Aan</button>
          <button type="button" className={`disabled${!d.settings.conversion ? ' on' : ''}`} onClick={() => d.settings.conversion && zet(false)}>Uit</button></div>
      </div>) : <Msg kind="info">De instellingen zijn niet op te halen.</Msg>}
    <Uitleg />
    {d.license && <div className="hint"><CheckCircle2 size={13} style={{ verticalAlign: -2, color: 'var(--gr)' }} /> Licentie met Universal Print gevonden.</div>}
  </>;
}

// v2.146.2: Universal Print werkt niet via GDAP (licentie op het account van de beheerder vereist): inloggen met een beheeraccount van de klant.
export function KlantLogin({ tekst, klaar }) {
  const [bezig, setBezig] = useState(false);
  const log = async () => {
    setBezig(true);
    const r = await act('print.klantlogin', {}, { msg: 'Inloggen met een beheeraccount van de klant (browser)...' });
    setBezig(false);
    if (r) klaar();
  };
  return <div className="ap-blok">
    <Msg kind="warn">{tekst}</Msg>
    <div className="btns"><Btn v="p" icon={ShieldCheck} disabled={bezig} onClick={log}>{bezig ? 'Log in in de browser...' : 'Inloggen met beheeraccount van de klant'}</Btn></div>
  </div>;
}
