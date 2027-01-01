// App-registraties en Enterprise-apps (v2.89): overzicht met tegels, filters en bulkacties; per app alles bewerken (backend h_apps.py).
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, AppWindow, Ban, BadgeCheck, Building2, CheckCircle2, Clock, Copy, Download, ExternalLink, Eye, EyeOff, FileKey2, Globe, KeyRound, Link2, Lock, Pencil, Plus, RefreshCw, RotateCcw, Search, ShieldAlert, ShieldCheck, Store, Trash2, UserPlus, Users, UsersRound, X, CheckIcon } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, askType, openModal, toast } from '../overlays.jsx';
import { AllesVink, Btn, Chip, Loading, Picker, SearchBox, Tabs, csv, dt } from '../ui.jsx';

const PUBLIEK = [['AzureADMyOrg', 'Alleen deze organisatie'], ['AzureADMultipleOrgs', 'Elke organisatie (multi-tenant)'], ['AzureADandPersonalMicrosoftAccount', 'Elke organisatie en persoonlijke Microsoft-accounts']];
const kopieer = (t, wat = 'Gekopieerd') => navigator.clipboard.writeText(t).then(() => toast(`${wat}.`, 'g'));
const open = (url) => act('open.url', { url }, { quiet: true });
const oud = (s, dagen) => !s || (Date.now() - new Date(s).getTime()) / 86400000 > dagen;
const verloop = (d) => (d == null ? null : d < 0 ? <Chip k="r">verlopen</Chip> : d <= 30 ? <Chip k="o">verloopt over {d} d</Chip> : <Chip k="g">geldig, {d} d</Chip>);
const KIND = { eigen: ['Eigen app', 'b'], extern: ['Externe app', 'o'], microsoft: ['Microsoft', 'mu'] };

function useApps() {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const weg = useRef(false);
  const timer = useRef(null);
  // partial = eerst de snelle lijst (Enterprise-apps en registraties); de volledige lijst komt op de achtergrond, dan opnieuw vragen
  const laad = async (fresh) => {
    clearTimeout(timer.current);
    setFout('');
    try {
      const r = await api('apps.list', fresh ? { fresh: true } : {}, { quiet: true });
      if (weg.current) return;
      setD(r);
      if (r.partial) timer.current = setTimeout(() => laad(), 2500);
    } catch (e) { if (!weg.current) setFout(e.message); }
  };
  useEffect(() => { weg.current = false; laad(); return () => { weg.current = true; clearTimeout(timer.current); }; }, []);
  return { d, fout, laad };
}
function Tegel({ I, l, n, s, on, klik, kleur }) {
  return <button type="button" className={`qd-tegel mt-tegel${on ? ' on' : ''}`} onClick={klik}><I size={18} /><span className="l">{l}</span><span className="n" style={kleur && n ? { color: `var(--${kleur})` } : undefined}>{n}</span><span className="s">{s}</span></button>;
}
function IdRij({ l, v }) {
  return <div className="ap-id"><span>{l}</span><code>{v}</code><button type="button" title="Kopiëren" onClick={() => kopieer(v, `${l} gekopieerd`)}><Copy size={13} /></button></div>;
}
function Gebruikers({ onKies, alleenGebruikers, placeholder }) {   // kiezen uit gebruikers (en groepen)
  const [l, setL] = useState(null);
  useEffect(() => {
    Promise.all([api('users', {}, { quiet: true }).catch(() => ({ users: [] })), alleenGebruikers ? Promise.resolve({ groups: [] }) : api('groups.list', { fresh: false }, { quiet: true }).catch(() => ({ groups: [] }))])
      .then(([u, g]) => setL([...g.groups.filter((x) => ['M365', 'Beveiliging', 'Dynamisch'].includes(x.type)).map((x) => ({ v: x.id, l: x.name, s: `groep · ${x.type}` })), ...u.users.map((x) => ({ v: x.id, l: x.name, s: x.upn }))]));
  }, [alleenGebruikers]);
  return l ? <Picker items={l} onPick={onKies} placeholder={placeholder || 'Zoek gebruiker of groep...'} height={200} /> : <Loading text="Gebruikers ophalen..." />;
}

// ================================================================ App-registraties
export function AppRegistraties() {
  const { d, fout, laad } = useApps();
  const [q, setQ] = useState('');
  const [f, setF] = useState('alle');
  const [vink, setVink] = useState([]);
  if (fout && !d) return <Msg kind="err">{fout}</Msg>;
  if (!d) return <Loading text="App-registraties ophalen..." />;
  const regs = d.registrations;
  const FILT = { alle: () => true, verloopt: (a) => a.nextDays != null && a.nextDays >= 0 && a.nextDays <= 30, verlopen: (a) => a.nextDays != null && a.nextDays < 0,
    multi: (a) => a.audience !== 'AzureADMyOrg', ongebruikt: (a) => d.activity && oud(a.lastSignIn, 90) };
  const z = q.trim().toLowerCase();
  const lijst = regs.filter((a) => FILT[f](a) && (!z || `${a.name} ${a.appId} ${a.notes}`.toLowerCase().includes(z)));
  const tel = (k) => regs.filter(FILT[k]).length;
  const detail = async (a) => { await openModal((close) => <RegDetail id={a.id} close={close} />, { xl: true }); laad(true); };
  const nieuw = async () => { const r = await openModal((close) => <RegNieuw close={close} />, { wide: true }); if (r) { laad(true); detail(r); } };
  const bulk = async (actie) => {
    const gekozen = regs.filter((a) => vink.includes(a.id));
    let extra = {};
    if (actie === 'verwijderen' && !(await askType(`${gekozen.length} app-registratie(s) verwijderen?\n\n${gekozen.map((a) => a.name).join('\n')}\n\nJe kunt ze 30 dagen terugzetten via 'Verwijderde apps'. Apps die deze registratie gebruiken werken direct niet meer.`, 'VERWIJDER'))) return;
    if (actie === 'eigenaar') {
      const u = await openModal((close) => <><h3><UserPlus size={18} /> Eigenaar toevoegen aan {gekozen.length} app(s)</h3><Gebruikers alleenGebruikers onKies={(i) => close(i)} placeholder="Zoek gebruiker..." /><div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn></div></>);
      if (!u) return; extra = { userId: u.v };
    }
    const r = await act('apps.reg.bulk', { ids: vink, action: actie, ...extra }, { msg: 'Bezig...' });
    if (r) { if (r.failed.length) toast(`${r.failed.length} niet gelukt: ${r.failed[0]}`, 'e'); setVink([]); laad(true); }
  };
  const exporteer = () => csv('app-registraties.csv', [['Naam', 'App-ID', 'Wie kan aanmelden', 'Geheimen', 'Certificaten', 'Eerstvolgende verloop (dagen)', 'API-rechten', 'Laatste aanmelding', 'Aangemaakt'],
    ...lijst.map((a) => [a.name, a.appId, a.audienceNl, a.secrets, a.certs, a.nextDays ?? '', a.permissions, a.lastSignIn, a.created])]);
  return (
    <>
      <div className="headrow"><div className="m"><h2 style={{ margin: 0 }}>App-registraties</h2>
        <p className="sub">Apps die zich met Microsoft 365 aanmelden: geheimen en certificaten, rechten, redirect-URI's en eigenaren. Verlopen geheimen zie je direct.</p></div>
        <div className="btns"><Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe registratie</Btn>
          <Btn s icon={RotateCcw} onClick={async () => { await openModal((close) => <Verwijderd close={close} />, { wide: true }); laad(true); }}>Verwijderde apps</Btn>
          <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn><Btn s icon={ExternalLink} onClick={() => open(d.portal)}>Entra</Btn></div></div>
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="qd-tegels mt-tegels">
        <Tegel I={AppWindow} l="Alle registraties" n={regs.length} s="in deze tenant" on={f === 'alle'} klik={() => setF('alle')} />
        <Tegel I={Clock} l="Verloopt binnenkort" n={tel('verloopt')} s="geheim/certificaat < 30 dagen" kleur="or" on={f === 'verloopt'} klik={() => setF(f === 'verloopt' ? 'alle' : 'verloopt')} />
        <Tegel I={AlertTriangle} l="Verlopen" n={tel('verlopen')} s="app werkt mogelijk niet" kleur="rd" on={f === 'verlopen'} klik={() => setF(f === 'verlopen' ? 'alle' : 'verlopen')} />
        <Tegel I={Globe} l="Multi-tenant" n={tel('multi')} s="andere organisaties kunnen aanmelden" on={f === 'multi'} klik={() => setF(f === 'multi' ? 'alle' : 'multi')} />
        {d.activity && <Tegel I={Ban} l="Ongebruikt" n={tel('ongebruikt')} s="90 dagen geen aanmelding" on={f === 'ongebruikt'} klik={() => setF(f === 'ongebruikt' ? 'alle' : 'ongebruikt')} />}
      </div>
      <div className="btns ap-zoekbalk"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, app-ID of notitie..." /></div><Btn s icon={Download} onClick={exporteer}>CSV</Btn></div>
      <div className="btns ap-bulk">
        <AllesVink ids={lijst.map((a) => a.id)} value={vink} onChange={setVink} />
        {vink.length > 0 && <><b>{vink.length} gekozen</b><Btn s icon={UserPlus} onClick={() => bulk('eigenaar')}>Eigenaar toevoegen</Btn><Btn s v="d" icon={Trash2} onClick={() => bulk('verwijderen')}>Verwijderen</Btn>
          <button type="button" className="linkknop" onClick={() => setVink([])}>selectie wissen</button></>}
      </div>
      {!lijst.length ? <Msg kind="info">{regs.length ? 'Geen app-registraties met dit filter.' : 'Nog geen app-registraties.'}</Msg> : (
        <div className="list ap-lijst">{lijst.map((a) => (
          <div key={a.id} className={`li${vink.includes(a.id) ? ' on' : ''}`} onClick={() => detail(a)}>
            <input type="checkbox" checked={vink.includes(a.id)} onClick={(e) => e.stopPropagation()} onChange={() => setVink((v) => (v.includes(a.id) ? v.filter((x) => x !== a.id) : [...v, a.id]))} />
            <AppWindow size={16} />
            <span className="m"><b>{a.name}</b><small>{a.appId} · {a.audienceNl}{a.notes ? ` · ${a.notes}` : ''}</small></span>
            <span className="ap-feiten">
              {(a.secrets + a.certs) > 0 ? <>{verloop(a.nextDays)}<Chip k="mu"><KeyRound size={11} /> {a.secrets} geheim · {a.certs} cert</Chip></> : <Chip k="mu">geen geheimen</Chip>}
              <Chip k="b"><ShieldCheck size={11} /> {a.permissions} rechten</Chip>
              {d.activity && <span className="hint" style={{ margin: 0 }}>{a.lastSignIn ? `aangemeld ${dt(a.lastSignIn)}` : 'nooit aangemeld'}</span>}
            </span>
          </div>))}</div>)}
    </>);
}

function RegNieuw({ close }) {
  const [x, setX] = useState({ name: '', audience: 'AzureADMyOrg', platform: '', redirect: '', sp: true });
  const ok = async () => { const r = await act('apps.reg.create', x, { msg: 'Aanmaken...' }); if (r) close({ id: r.id }); };
  return <>
    <h3><Plus size={18} /> Nieuwe app-registratie</h3>
    <label className="f">Naam<input autoFocus value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} style={{ width: '100%' }} /></label>
    <label className="f">Wie kan zich aanmelden<select value={x.audience} onChange={(e) => setX({ ...x, audience: e.target.value })} style={{ width: '100%' }}>{PUBLIEK.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
    <div className="ap-twee">
      <label className="f">Redirect-URI (optioneel)<select value={x.platform} onChange={(e) => setX({ ...x, platform: e.target.value })}><option value="">Geen</option><option value="web">Web</option><option value="spa">Single-page app</option><option value="public">Mobiel en desktop</option></select></label>
      <label className="f">&nbsp;<input value={x.redirect} disabled={!x.platform} placeholder="https://..." onChange={(e) => setX({ ...x, redirect: e.target.value })} /></label>
    </div>
    <label className="ap-vink"><input type="checkbox" checked={x.sp} onChange={(e) => setX({ ...x, sp: e.target.checked })} /> Ook als Enterprise-app in deze tenant (nodig voor toestemming en toewijzen)</label>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!x.name.trim()} onClick={ok}>Aanmaken</Btn></div>
  </>;
}

function Verwijderd({ close }) {
  const [l, setL] = useState(null);
  const [vink, setVink] = useState([]);
  const laad = () => api('apps.deleted', {}, { quiet: true }).then((r) => setL(r.apps)).catch((e) => setL({ fout: e.message }));
  useEffect(() => { laad(); }, []);
  const doe = async (actie) => {
    if (actie === 'definitief' && !(await askType(`${vink.length} app(s) definitief verwijderen? Dit kan niet ongedaan worden.`, 'VERWIJDER'))) return;
    await act('apps.deleted.action', { ids: vink, action: actie }, { msg: 'Bezig...' }); setVink([]); laad();   // ook na een deelfout: laten zien wat er nog staat
  };
  return <>
    <h3><RotateCcw size={18} /> Verwijderde app-registraties</h3>
    <div className="hint">Verwijderde registraties blijven 30 dagen bewaard en zijn tot dan terug te zetten.</div>
    {!l ? <Loading /> : l.fout ? <Msg kind="err">{l.fout}</Msg> : !l.length ? <Msg kind="info">Geen verwijderde app-registraties.</Msg> : <>
      <div className="btns" style={{ margin: '8px 0' }}><AllesVink ids={l.map((a) => a.id)} value={vink} onChange={setVink} />
        {vink.length > 0 && <><Btn s v="p" icon={RotateCcw} onClick={() => doe('terugzetten')}>Terugzetten</Btn><Btn s v="d" icon={Trash2} onClick={() => doe('definitief')}>Definitief verwijderen</Btn></>}</div>
      <div className="list" style={{ maxHeight: 380 }}>{l.map((a) => <div key={a.id} className={`li${vink.includes(a.id) ? ' on' : ''}`} onClick={() => setVink((v) => (v.includes(a.id) ? v.filter((x) => x !== a.id) : [...v, a.id]))}>
        <input type="checkbox" readOnly checked={vink.includes(a.id)} /><AppWindow size={16} /><span className="m"><b>{a.name}</b><small>{a.appId} · verwijderd {dt(a.deleted)}</small></span></div>)}</div></>}
    <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div>
  </>;
}

// ---------------------------------------------------------------- detail van een registratie
function RegDetail({ id, close }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('overzicht');
  const [fout, setFout] = useState('');
  const laad = () => api('apps.reg.detail', { id }, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout && !d) return <><Msg kind="err">{fout}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  if (!d) return <Loading text="App ophalen..." />;
  const opslaan = async (velden, msg = 'Opslaan...') => { if (await act('apps.reg.save', { id, label: d.name, ...velden }, { msg })) { toast('Opgeslagen.', 'g'); laad(); } };
  const nietToegestaan = d.permissions.filter((p) => !p.consented).length;
  return <>
    <div className="ap-dkop"><span className="ap-dic"><AppWindow size={22} /></span><div><h3 style={{ margin: 0 }}>{d.name}</h3><small>App-registratie · {PUBLIEK.find((p) => p[0] === d.audience)?.[1] || d.audience}</small></div>
      <Btn s icon={ExternalLink} onClick={() => open(d.portal)}>Entra</Btn></div>
    <Tabs value={tab} onChange={setTab} tabs={[['overzicht', 'Overzicht', AppWindow], ['auth', 'Authenticatie', Link2], ['geheim', `Geheimen en certificaten (${d.secrets.length + d.certs.length})`, KeyRound],
      ['rechten', `API-rechten (${d.permissions.length})${nietToegestaan ? ' !' : ''}`, ShieldCheck], ['rollen', `App-rollen (${d.appRoles.length})`, BadgeCheck], ['eigenaren', `Eigenaren (${d.owners.length})`, Users]]} />
    <div className="ap-tab">
      {tab === 'overzicht' && <RegOverzicht d={d} opslaan={opslaan} />}
      {tab === 'auth' && <RegAuth d={d} opslaan={opslaan} />}
      {tab === 'geheim' && <RegGeheimen d={d} laad={laad} />}
      {tab === 'rechten' && <RegRechten d={d} laad={laad} />}
      {tab === 'rollen' && <RegRollen d={d} laad={laad} />}
      {tab === 'eigenaren' && <Eigenaren d={d} laad={laad} sp={false} />}
    </div>
    <div className="foot">
      <Btn v="d" icon={Trash2} onClick={async () => { if (await askType(`App-registratie '${d.name}' verwijderen? Apps die hem gebruiken werken direct niet meer. 30 dagen terug te zetten.`, 'VERWIJDER') && await act('apps.reg.bulk', { ids: [id], action: 'verwijderen' }, { msg: 'Verwijderen...' })) close(); }}>Verwijderen</Btn>
      <span style={{ flex: 1 }} /><Btn onClick={() => close()}>Sluiten</Btn></div>
  </>;
}

function RegOverzicht({ d, opslaan }) {
  const [x, setX] = useState({ name: d.name, notes: d.notes, audience: d.audience });
  const gewijzigd = x.name !== d.name || x.notes !== d.notes || x.audience !== d.audience;
  return <>
    <div className="ap-ids"><IdRij l="App-ID (client-ID)" v={d.appId} /><IdRij l="Object-ID" v={d.id} /><IdRij l="Tenant-ID" v={d.tenantId} /></div>
    <label className="f">Naam<input value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} style={{ width: '100%' }} /></label>
    <label className="f">Wie kan zich aanmelden<select value={x.audience} onChange={(e) => setX({ ...x, audience: e.target.value })} style={{ width: '100%' }}>{PUBLIEK.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
    <label className="f">Notitie (waarvoor is deze app, wie beheert hem)<textarea rows={3} value={x.notes} onChange={(e) => setX({ ...x, notes: e.target.value })} style={{ width: '100%' }} /></label>
    <div className="hint">Aangemaakt {dt(d.created)}{d.spId ? ' · staat ook als Enterprise-app in deze tenant' : ' · nog geen Enterprise-app in deze tenant'}</div>
    <div className="btns" style={{ marginTop: 10 }}><Btn v="p" disabled={!gewijzigd || !x.name.trim()} onClick={() => opslaan(x)}>Opslaan</Btn></div>
  </>;
}

function UriLijst({ titel, uitleg, waarden, onSave }) {
  const [l, setL] = useState(waarden);
  const [n, setN] = useState('');
  const anders = JSON.stringify(l) !== JSON.stringify(waarden);
  return <div className="ap-blok"><b>{titel}</b><span className="hint" style={{ margin: 0 }}>{uitleg}</span>
    {l.map((u) => <div key={u} className="ap-uri"><code>{u}</code><button type="button" onClick={() => setL(l.filter((y) => y !== u))} title="Weghalen"><X size={13} /></button></div>)}
    <div className="btns"><input value={n} placeholder="https://..." onChange={(e) => setN(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && n.trim()) { setL([...l, n.trim()]); setN(''); } }} style={{ flex: 1 }} />
      <Btn s icon={Plus} disabled={!n.trim()} onClick={() => { setL([...l, n.trim()]); setN(''); }}>Toevoegen</Btn>
      {anders && <Btn s v="p" onClick={() => onSave(l)}>Opslaan</Btn>}</div></div>;
}

function RegAuth({ d, opslaan }) {
  const [x, setX] = useState({ logoutUrl: d.logoutUrl, homepage: d.homepage, idToken: d.idToken, accessToken: d.accessToken, publicFlows: d.publicFlows });
  const [uri, setUri] = useState(d.identifierUris.join('\n'));
  return <>
    <UriLijst titel="Web" uitleg="Server-apps (bijv. een website met aanmelden)." waarden={d.web} onSave={(l) => opslaan({ web: l })} />
    <UriLijst titel="Single-page app" uitleg="Apps die in de browser draaien (React, Angular)." waarden={d.spa} onSave={(l) => opslaan({ spa: l })} />
    <UriLijst titel="Mobiel en desktop" uitleg="Apps op een telefoon of computer, of scripts." waarden={d.public} onSave={(l) => opslaan({ public: l })} />
    <div className="ap-blok"><b>Overig</b>
      <div className="ap-twee"><label className="f">Afmeld-URL (front-channel)<input value={x.logoutUrl} onChange={(e) => setX({ ...x, logoutUrl: e.target.value })} /></label>
        <label className="f">Startpagina<input value={x.homepage} onChange={(e) => setX({ ...x, homepage: e.target.value })} /></label></div>
      <label className="ap-vink"><input type="checkbox" checked={x.idToken} onChange={(e) => setX({ ...x, idToken: e.target.checked })} /> ID-tokens uitgeven (impliciete stroom, oude apps)</label>
      <label className="ap-vink"><input type="checkbox" checked={x.accessToken} onChange={(e) => setX({ ...x, accessToken: e.target.checked })} /> Toegangstokens uitgeven (impliciete stroom, afgeraden)</label>
      <label className="ap-vink"><input type="checkbox" checked={x.publicFlows} onChange={(e) => setX({ ...x, publicFlows: e.target.checked })} /> Openbare clientstromen toestaan (apparaatcode, scripts zonder geheim)</label>
      <div className="btns"><Btn s v="p" onClick={() => opslaan(x)}>Opslaan</Btn></div></div>
    <div className="ap-blok"><b>API beschikbaar maken: Application ID URI</b><span className="hint" style={{ margin: 0 }}>Nodig als andere apps rechten op deze app moeten krijgen. Meestal api://{d.appId}. Eén per regel.</span>
      <textarea rows={2} value={uri} onChange={(e) => setUri(e.target.value)} className="bh-mono" />
      <div className="btns">{!uri.trim() && <Btn s onClick={() => setUri(`api://${d.appId}`)}>Standaard invullen</Btn>}<Btn s v="p" disabled={uri === d.identifierUris.join('\n')} onClick={() => opslaan({ identifierUris: uri.split('\n') })}>Opslaan</Btn></div></div>
  </>;
}

function RegGeheimen({ d, laad }) {
  const nieuw = async () => {
    const k = await openModal((close) => <GeheimNieuw close={close} />);
    if (!k) return;
    const r = await act('apps.reg.secret.add', { id: d.id, label: d.name, ...k }, { msg: 'Geheim maken...' });
    if (r) { await openModal((close) => <GeheimTonen r={r} appId={d.appId} tenant={d.tenantId} close={close} />, { wide: true }); laad(); }
  };
  const weg = async (s) => { if (await ask(`Geheim '${s.name || s.hint}' verwijderen? Apps die dit geheim gebruiken kunnen zich daarna niet meer aanmelden.`, 'Verwijderen', true) && await act('apps.reg.secret.remove', { id: d.id, keyId: s.keyId, name: s.name, label: d.name }, { msg: 'Verwijderen...' })) laad(); };
  const cert = async () => {
    const r = await openModal((close) => <CertNieuw close={close} />, { wide: true });
    if (r && await act('apps.reg.cert.add', { id: d.id, label: d.name, ...r }, { msg: 'Certificaat toevoegen...' })) laad();
  };
  const certWeg = async (s) => { if (await ask(`Certificaat '${s.name}' verwijderen?`, 'Verwijderen', true) && await act('apps.reg.cert.remove', { id: d.id, keyId: s.keyId, label: d.name }, { msg: 'Verwijderen...' })) laad(); };
  return <>
    <div className="ap-blok"><div className="ap-bkop"><b>Clientgeheimen</b><Btn s v="p" icon={Plus} onClick={nieuw}>Nieuw geheim</Btn></div>
      {!d.secrets.length ? <span className="hint" style={{ margin: 0 }}>Geen geheimen.</span> : d.secrets.map((s) => (
        <div key={s.keyId} className="ap-cred"><KeyRound size={15} /><span><b>{s.name || '(geen naam)'}</b><small>begint met {s.hint}... · tot {dt(s.end)}</small></span>{verloop(s.days)}
          <Btn s v="dl" icon={Trash2} onClick={() => weg(s)} /></div>))}</div>
    <div className="ap-blok"><div className="ap-bkop"><b>Certificaten</b><Btn s icon={Plus} onClick={cert}>Certificaat uploaden</Btn></div>
      {!d.certs.length ? <span className="hint" style={{ margin: 0 }}>Geen certificaten. Een certificaat is veiliger dan een geheim.</span> : d.certs.map((s) => (
        <div key={s.keyId} className="ap-cred"><FileKey2 size={15} /><span><b>{s.name || 'Certificaat'}</b><small>vingerafdruk {s.thumb || '-'} · tot {dt(s.end)}</small></span>{verloop(s.days)}
          <Btn s v="dl" icon={Trash2} onClick={() => certWeg(s)} /></div>))}</div>
  </>;
}
function GeheimNieuw({ close }) {
  const [x, setX] = useState({ name: 'Justdata beheer', months: 6 });
  return <><h3><KeyRound size={18} /> Nieuw clientgeheim</h3>
    <label className="f">Omschrijving<input autoFocus value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} style={{ width: '100%' }} /></label>
    <label className="f">Geldig<select value={x.months} onChange={(e) => setX({ ...x, months: +e.target.value })} style={{ width: '100%' }}>{[[3, '3 maanden'], [6, '6 maanden (aanbevolen)'], [12, '12 maanden'], [24, '24 maanden (maximum)']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" onClick={() => close(x)}>Maken</Btn></div></>;
}
function GeheimTonen({ r, appId, tenant, close }) {
  return <><h3><Lock size={18} /> Kopieer het geheim nu</h3>
    <Msg kind="warn">Dit geheim wordt maar één keer getoond. De app bewaart het niet. Kopieer het nu naar de plek waar het nodig is (bijv. IT Glue of de applicatie).</Msg>
    <div className="ap-ids"><IdRij l="Geheim" v={r.secret} /><IdRij l="App-ID" v={appId} /><IdRij l="Tenant-ID" v={tenant} /></div>
    <div className="hint">Geldig tot {dt(r.end)}.</div>
    <div className="foot"><Btn v="p" onClick={() => close()}>Ik heb het gekopieerd</Btn></div></>;
}
function CertNieuw({ close }) {
  const [x, setX] = useState({ name: '', data: '' });
  const lees = (f) => { const rd = new FileReader(); rd.onload = () => { const b = new Uint8Array(rd.result); const t = new TextDecoder().decode(b); setX((o) => ({ name: o.name || f.name.replace(/\.[^.]+$/, ''), data: t.includes('BEGIN CERTIFICATE') ? t : btoa(String.fromCharCode(...b)) })); }; rd.readAsArrayBuffer(f); };
  return <><h3><FileKey2 size={18} /> Certificaat uploaden</h3>
    <div className="hint">Alleen het openbare deel: .cer, .crt of .pem (geen .pfx).</div>
    <input type="file" accept=".cer,.crt,.pem" onChange={(e) => e.target.files[0] && lees(e.target.files[0])} />
    <label className="f">Naam<input value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} style={{ width: '100%' }} /></label>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!x.data} onClick={() => close(x)}>Uploaden</Btn></div></>;
}

function RegRechten({ d, laad }) {
  const per = useMemo(() => { const m = {}; d.permissions.forEach((p) => { (m[p.resource] = m[p.resource] || []).push(p); }); return m; }, [d]);
  const toestemming = async () => {
    const r = await act('apps.consent.grant', { appId: d.appId }, { msg: 'Toestemming geven...' });
    if (!r) return;
    laad();
    if (r.failed.length) await openModal((close) => <ToestemmingLink r={r} close={close} />, { wide: true }); else toast(`Toestemming gegeven voor ${r.granted.length} recht(en).`, 'g');
  };
  const weg = async (p) => { if (await ask(`Recht ${p.value} (${p.resource}) weghalen bij deze app?`, 'Weghalen', true) && await act('apps.reg.perm', { id: d.id, label: d.name, resourceAppId: p.resourceAppId, remove: [p.id] }, { msg: 'Opslaan...' })) laad(); };
  const erbij = async () => { const r = await openModal((close) => <RechtKiezen close={close} />, { xl: true }); if (r && await act('apps.reg.perm', { id: d.id, label: d.name, ...r }, { msg: 'Rechten toevoegen...' })) laad(); };
  const open_ = d.permissions.filter((p) => !p.consented).length;
  return <>
    <div className="btns" style={{ marginBottom: 8 }}><Btn s v="p" icon={Plus} onClick={erbij}>Recht toevoegen</Btn>
      <Btn s icon={CheckCircle2} disabled={!d.permissions.length} onClick={toestemming}>Beheerderstoestemming geven</Btn>
      <Btn s icon={Link2} onClick={() => kopieer(d.consentUrl, 'Toestemmingslink gekopieerd')} title="Voor een globale beheerder van de klant">Toestemmingslink kopiëren</Btn></div>
    {open_ > 0 && <Msg kind="warn">{open_} recht(en) zonder toestemming: de app kan die nog niet gebruiken. Klik op Beheerderstoestemming geven.</Msg>}
    {!d.permissions.length && <Msg kind="info">Deze app vraagt nog geen rechten.</Msg>}
    {Object.entries(per).map(([res, l]) => (
      <div key={res} className="ap-blok"><b>{res}</b>
        {l.map((p) => <div key={p.id} className="ap-recht"><span className="ap-rn"><code>{p.value}</code>{p.risk && <Chip k="r"><ShieldAlert size={11} /> veel rechten</Chip>}<small>{p.name}</small></span>
          <Chip k={p.type === 'Toepassing' ? 'pu' : 'b'}>{p.type}</Chip>{p.consented ? <Chip k="g"><CheckCircle2 size={11} /> toegestaan</Chip> : <Chip k="o">geen toestemming</Chip>}
          <Btn s v="dl" icon={Trash2} onClick={() => weg(p)} /></div>)}</div>))}
  </>;
}
function ToestemmingLink({ r, close }) {
  return <><h3><ShieldAlert size={18} /> Niet alles is toegestaan</h3>
    {r.granted.length > 0 && <Msg kind="info">Gelukt: {r.granted.join(', ')}</Msg>}
    <Msg kind="warn">Niet gelukt:<ul>{r.failed.map((x) => <li key={x}>{x}</li>)}</ul></Msg>
    <p>Toepassingsrechten van Microsoft Graph mag alleen een <b>globale beheerder</b> van de klant toestaan. Stuur deze link naar de klant, of open hem zelf en log in met een globale beheerder:</p>
    <div className="ap-ids"><IdRij l="Toestemmingslink" v={r.consentUrl} /></div>
    <div className="foot"><Btn icon={ExternalLink} onClick={() => open(r.consentUrl)}>Openen in browser</Btn><Btn v="p" onClick={() => close()}>Sluiten</Btn></div></>;
}
function RechtKiezen({ close }) {
  const [apis, setApis] = useState(null);
  const [q, setQ] = useState('');
  const [api_, setApi] = useState(null);
  const [soort, setSoort] = useState('Scope');
  const [zoek, setZoek] = useState('');
  const [vink, setVink] = useState([]);
  const haal = (x) => { setApis(null); api('apps.apis', { q: x }, { quiet: true }).then((r) => setApis(r.apis)).catch(() => setApis([])); };
  useEffect(() => { haal(''); }, []);
  const lijst = api_ ? (soort === 'Scope' ? api_.scopes : api_.roles).filter((p) => !zoek || `${p.value} ${p.name} ${p.desc}`.toLowerCase().includes(zoek.toLowerCase())) : [];
  return <>
    <h3><ShieldCheck size={18} /> Recht toevoegen</h3>
    {!api_ ? <>
      <div className="btns"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Andere API zoeken (bijv. naam van een eigen app)..." onKeyDown={(e) => e.key === 'Enter' && haal(q)} /></div><Btn s icon={Search} onClick={() => haal(q)}>Zoeken</Btn></div>
      {!apis ? <Loading /> : <div className="ap-apis">{apis.map((a) => <button key={a.appId} type="button" onClick={() => setApi(a)}><Globe size={18} /><b>{a.name}</b><small>{a.scopes.length} gedelegeerd · {a.roles.length} toepassing</small></button>)}
        {!apis.length && <span className="hint">Geen API gevonden.</span>}</div>}
    </> : <>
      <div className="btns"><button type="button" className="linkknop" onClick={() => { setApi(null); setVink([]); }}>&larr; andere API</button><b>{api_.name}</b></div>
      <div className="up-wie">
        <button type="button" className={soort === 'Scope' ? 'on' : ''} onClick={() => { setSoort('Scope'); setVink([]); }}><Users size={16} /><b>Gedelegeerd</b><small>De app handelt namens de aangemelde gebruiker</small></button>
        <button type="button" className={soort === 'Role' ? 'on' : ''} onClick={() => { setSoort('Role'); setVink([]); }}><AppWindow size={16} /><b>Toepassing</b><small>De app werkt zelfstandig (achtergrond, zonder gebruiker)</small></button>
      </div>
      <SearchBox value={zoek} onChange={setZoek} placeholder="Zoek recht, bijv. Mail.Send of User.Read..." />
      <div className="list" style={{ maxHeight: 340 }}>{lijst.slice(0, 400).map((p) => (
        <label key={p.id} className={`li${vink.includes(p.id) ? ' on' : ''}`}><input type="checkbox" checked={vink.includes(p.id)} onChange={() => setVink((v) => (v.includes(p.id) ? v.filter((x) => x !== p.id) : [...v, p.id]))} />
          <span className="m"><b>{p.value}</b><small>{p.name}{p.admin ? ' · beheerderstoestemming nodig' : ''}</small></span></label>))}</div>
    </>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!vink.length} onClick={() => close({ resourceAppId: api_.appId, add: vink.map((i) => ({ id: i, type: soort })) })}>{vink.length || ''} toevoegen</Btn></div>
  </>;
}

function RegRollen({ d, laad }) {
  const bewerk = async (r) => {
    const x = await openModal((close) => <RolEditor r={r} close={close} />);
    if (x && await act('apps.reg.role', { id: d.id, label: d.name, role: x }, { msg: 'Opslaan...' })) laad();
  };
  const weg = async (r) => { if (await ask(`App-rol '${r.name}' verwijderen? Toewijzingen met deze rol vervallen.`, 'Verwijderen', true) && await act('apps.reg.role', { id: d.id, label: d.name, remove: r.id }, { msg: 'Verwijderen...' })) laad(); };
  return <>
    <div className="hint" style={{ marginTop: 0 }}>Rollen die de app zelf kent (bijv. Lezer, Beheerder). Je wijst ze toe aan gebruikers of groepen bij de Enterprise-app.</div>
    <div className="btns" style={{ margin: '8px 0' }}><Btn s v="p" icon={Plus} onClick={() => bewerk(null)}>Nieuwe rol</Btn></div>
    {d.appRoles.map((r) => <div key={r.id} className="ap-cred"><BadgeCheck size={15} /><span><b>{r.name}</b><small><code>{r.value}</code> · {r.members.map((m) => (m === 'User' ? 'gebruikers/groepen' : 'apps')).join(' en ')} · {r.desc}</small></span>
      <Btn s icon={Pencil} onClick={() => bewerk(r)} /><Btn s v="dl" icon={Trash2} onClick={() => weg(r)} /></div>)}
  </>;
}
function RolEditor({ r, close }) {
  const [x, setX] = useState(r ? { id: r.id, name: r.name, value: r.value, desc: r.desc, members: r.members } : { name: '', value: '', desc: '', members: ['User'] });
  const zet = (m) => setX({ ...x, members: x.members.includes(m) ? x.members.filter((y) => y !== m) : [...x.members, m] });
  return <><h3><BadgeCheck size={18} /> {r ? 'Rol bewerken' : 'Nieuwe app-rol'}</h3>
    <label className="f">Naam<input value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} style={{ width: '100%' }} /></label>
    <label className="f">Waarde (in het token, zonder spaties)<input value={x.value} onChange={(e) => setX({ ...x, value: e.target.value.replace(/\s/g, '') })} style={{ width: '100%' }} /></label>
    <label className="f">Omschrijving<input value={x.desc} onChange={(e) => setX({ ...x, desc: e.target.value })} style={{ width: '100%' }} /></label>
    <label className="ap-vink"><input type="checkbox" checked={x.members.includes('User')} onChange={() => zet('User')} /> Toe te wijzen aan gebruikers en groepen</label>
    <label className="ap-vink"><input type="checkbox" checked={x.members.includes('Application')} onChange={() => zet('Application')} /> Toe te wijzen aan apps (toepassingsrecht)</label>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!x.name.trim() || !x.value || !x.members.length} onClick={() => close(x)}>Opslaan</Btn></div></>;
}

function Eigenaren({ d, laad, sp }) {
  const [kies, setKies] = useState(false);
  const zet = async (u, add) => { if (await act('apps.reg.owner', { id: d.id, sp, userId: u.v || u.id, add, who: u.l || u.name, label: d.name }, { msg: 'Opslaan...' })) { setKies(false); laad(); } };
  return <>
    <div className="hint" style={{ marginTop: 0 }}>Eigenaren kunnen deze app zelf beheren. Handig om vast te leggen wie verantwoordelijk is.</div>
    {d.owners.map((o) => <div key={o.id} className="ap-cred"><Users size={15} /><span><b>{o.name}</b><small>{o.upn}</small></span><Btn s v="dl" icon={Trash2} onClick={() => zet(o, false)} /></div>)}
    {!d.owners.length && <Msg kind="info">Geen eigenaren.</Msg>}
    {kies ? <Gebruikers alleenGebruikers onKies={(u) => zet(u, true)} placeholder="Zoek gebruiker..." /> : <Btn s v="p" icon={UserPlus} onClick={() => setKies(true)}>Eigenaar toevoegen</Btn>}
  </>;
}

// ================================================================ Enterprise-apps
export function EnterpriseApps() {
  const { d, fout, laad } = useApps();
  const [q, setQ] = useState('');
  const [f, setF] = useState('standaard');
  const [vink, setVink] = useState([]);
  if (fout && !d) return <Msg kind="err">{fout}</Msg>;
  if (!d) return <Loading text="Enterprise-apps ophalen..." />;
  const ent = d.enterprise;
  const FILT = { standaard: (a) => a.kind !== 'microsoft', alle: () => true, eigen: (a) => a.kind === 'eigen', extern: (a) => a.kind === 'extern', microsoft: (a) => a.kind === 'microsoft',
    risico: (a) => a.risk.length > 0, uit: (a) => !a.enabled, ongebruikt: (a) => a.kind !== 'microsoft' && oud(a.lastSignIn, 90) };
  const z = q.trim().toLowerCase();
  const lijst = ent.filter((a) => FILT[f](a) && (!z || `${a.name} ${a.appId} ${a.publisher}`.toLowerCase().includes(z)));
  const tel = (k) => ent.filter(FILT[k]).length;
  const detail = async (a) => { await openModal((close) => <SpDetail id={a.id} close={close} />, { xl: true }); laad(true); };
  const bulk = async (actie) => {
    const gekozen = ent.filter((a) => vink.includes(a.id));
    const wat = { aan: 'aanmelden aanzetten', uit: 'aanmelden uitzetten (niemand kan de app nog gebruiken)', verbergen: 'verbergen voor gebruikers (Mijn apps)', tonen: 'zichtbaar maken', toewijzing: 'toewijzing verplicht maken', vrij: 'toewijzing niet meer verplicht', verwijderen: 'VERWIJDEREN (alle toestemmingen en toewijzingen vervallen)' }[actie];
    const tekst = `${gekozen.length} Enterprise-app(s): ${wat}?\n\n${gekozen.slice(0, 25).map((a) => a.name).join('\n')}${gekozen.length > 25 ? '\n...' : ''}`;
    if (actie === 'verwijderen' ? !(await askType(tekst, 'VERWIJDER')) : !(await ask(tekst, 'Doorgaan', actie === 'uit'))) return;
    const r = await act('apps.sp.bulk', { ids: vink, action: actie }, { msg: 'Bezig...' });
    if (r) { if (r.failed.length) toast(`${r.failed.length} niet gelukt: ${r.failed[0]}`, 'e'); else toast(`${r.ok} app(s) bijgewerkt.`, 'g'); setVink([]); laad(true); }
  };
  const exporteer = () => csv('enterprise-apps.csv', [['Naam', 'App-ID', 'Soort', 'Uitgever', 'Aanmelden aan', 'Toewijzing vereist', 'Zichtbaar', 'Gedelegeerde rechten', 'Toepassingsrechten', 'Risicovolle rechten', 'Laatste aanmelding'],
    ...lijst.map((a) => [a.name, a.appId, KIND[a.kind][0], a.publisher, a.enabled ? 'ja' : 'nee', a.assignmentRequired ? 'ja' : 'nee', a.visible ? 'ja' : 'nee', a.delegated.join(' '), a.application.join('; '), a.risk.join(' '), a.lastSignIn])]);
  const toevoegen = async () => { const r = await openModal((close) => <Galerie close={close} />, { xl: true }); if (r) { laad(true); if (r.spId) detail({ id: r.spId }); } };
  return (
    <>
      <div className="headrow"><div className="m"><h2 style={{ margin: 0 }}>Enterprise-apps</h2>
        <p className="sub">Alle apps die in deze tenant mogen aanmelden: wie toegang heeft, welke rechten ze kregen en of ze nog gebruikt worden. Risicovolle rechten springen eruit.</p></div>
        <div className="btns"><Btn s v="p" icon={Plus} onClick={toevoegen}>App toevoegen</Btn><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn><Btn s icon={ExternalLink} onClick={() => open(d.portal)}>Entra</Btn></div></div>
      {fout && <Msg kind="err">{fout}</Msg>}
      {d.partial && <p className="hint">De Microsoft-apps worden nog op de achtergrond opgehaald; de lijst vult zich vanzelf aan.</p>}
      <div className="qd-tegels mt-tegels">
        <Tegel I={AppWindow} l="Apps (zonder Microsoft)" n={tel('standaard')} s={`${tel('alle')} inclusief Microsoft`} on={f === 'standaard'} klik={() => setF('standaard')} />
        <Tegel I={Building2} l="Eigen apps" n={tel('eigen')} s="in deze tenant geregistreerd" on={f === 'eigen'} klik={() => setF(f === 'eigen' ? 'standaard' : 'eigen')} />
        <Tegel I={Globe} l="Externe apps" n={tel('extern')} s="van andere leveranciers" on={f === 'extern'} klik={() => setF(f === 'extern' ? 'standaard' : 'extern')} />
        <Tegel I={ShieldAlert} l="Risicovolle rechten" n={tel('risico')} s="bijv. alle mail lezen of directory schrijven" kleur="rd" on={f === 'risico'} klik={() => setF(f === 'risico' ? 'standaard' : 'risico')} />
        <Tegel I={Ban} l="Uitgeschakeld" n={tel('uit')} s="niemand kan aanmelden" on={f === 'uit'} klik={() => setF(f === 'uit' ? 'standaard' : 'uit')} />
        {d.activity && <Tegel I={Clock} l="Ongebruikt" n={tel('ongebruikt')} s="90 dagen geen aanmelding" kleur="or" on={f === 'ongebruikt'} klik={() => setF(f === 'ongebruikt' ? 'standaard' : 'ongebruikt')} />}
      </div>
      <div className="btns ap-zoekbalk"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, uitgever of app-ID..." /></div>
        <select value={f} onChange={(e) => setF(e.target.value)}><option value="standaard">Zonder Microsoft-apps</option><option value="alle">Alle, ook Microsoft</option><option value="microsoft">Alleen Microsoft</option></select>
        <Btn s icon={Download} onClick={exporteer}>CSV</Btn></div>
      <div className="btns ap-bulk">
        <AllesVink ids={lijst.map((a) => a.id)} value={vink} onChange={setVink} />
        {vink.length > 0 && <><b>{vink.length} gekozen</b>
          <Btn s icon={Ban} onClick={() => bulk('uit')}>Aanmelden uit</Btn><Btn s icon={CheckCircle2} onClick={() => bulk('aan')}>Aanmelden aan</Btn>
          <Btn s icon={EyeOff} onClick={() => bulk('verbergen')}>Verbergen</Btn><Btn s icon={Eye} onClick={() => bulk('tonen')}>Tonen</Btn>
          <Btn s icon={Lock} onClick={() => bulk('toewijzing')}>Toewijzing verplicht</Btn><Btn s onClick={() => bulk('vrij')}>Toewijzing vrij</Btn>
          <Btn s v="d" icon={Trash2} onClick={() => bulk('verwijderen')}>Verwijderen</Btn>
          <button type="button" className="linkknop" onClick={() => setVink([])}>selectie wissen</button></>}
      </div>
      {!lijst.length ? <Msg kind="info">Geen apps met dit filter.</Msg> : (
        <div className="list ap-lijst">{lijst.slice(0, 1500).map((a) => (
          <div key={a.id} className={`li${vink.includes(a.id) ? ' on' : ''}${a.enabled ? '' : ' grey'}`} onClick={() => detail(a)}>
            <input type="checkbox" checked={vink.includes(a.id)} onClick={(e) => e.stopPropagation()} onChange={() => setVink((v) => (v.includes(a.id) ? v.filter((x) => x !== a.id) : [...v, a.id]))} />
            {a.logo ? <img className="ap-logo" src={a.logo} alt="" /> : <AppWindow size={16} />}
            <span className="m"><b>{a.name}</b><small>{a.publisher ? <>{a.publisher}{a.verified ? <span title="Geverifieerde uitgever"> <CheckIcon size={13} style={{ verticalAlign: -2, color: 'var(--gr)' }} /></span> : ''} · </> : ''}{a.appId}</small></span>
            <span className="ap-feiten">
              <Chip k={KIND[a.kind][1]}>{KIND[a.kind][0]}</Chip>
              {!a.enabled && <Chip k="r">uitgeschakeld</Chip>}{a.assignmentRequired && <Chip k="mu"><Lock size={11} /> toewijzing</Chip>}{!a.visible && <Chip k="mu"><EyeOff size={11} /> verborgen</Chip>}
              {a.risk.length > 0 && <Chip k="r" title={a.risk.join(', ')}><ShieldAlert size={11} /> {a.risk.length} risicovol</Chip>}
              {(a.delegated.length + a.application.length) > 0 && <Chip k="b" title={[...a.delegated, ...a.application].join(', ')}><ShieldCheck size={11} /> {a.delegated.length + a.application.length} rechten</Chip>}
              {a.sso && <Chip k="pu">SSO: {a.sso}</Chip>}
              {d.activity && a.kind !== 'microsoft' && <span className="hint" style={{ margin: 0 }}>{a.lastSignIn ? `aangemeld ${dt(a.lastSignIn)}` : 'nooit aangemeld'}</span>}
            </span>
          </div>))}</div>)}
    </>);
}

function Galerie({ close }) {
  const [q, setQ] = useState('');
  const [l, setL] = useState([]);
  const [bezig, setBezig] = useState(false);
  const [appid, setAppid] = useState('');
  useEffect(() => { if (q.trim().length < 2) { setL([]); return undefined; } const t = setTimeout(() => { setBezig(true); api('apps.gallery', { q }, { quiet: true }).then((r) => setL(r.apps)).catch(() => setL([])).finally(() => setBezig(false)); }, 350); return () => clearTimeout(t); }, [q]);
  const voeg = async (a) => { const r = await act('apps.gallery.add', { templateId: a.id, name: a.name }, { msg: `${a.name} toevoegen...` }); if (r) close(r); };
  const viaId = async () => { const r = await act('apps.sp.add', { appId: appid.trim() }, { msg: 'Toevoegen...' }); if (r) close(r); };
  return <>
    <h3><Store size={18} /> App toevoegen</h3>
    <SearchBox value={q} onChange={setQ} placeholder="Zoek in de Microsoft Entra-galerie, bijv. Zoom, Salesforce, Adobe..." autoFocus />
    {bezig && <Loading text="Zoeken..." />}
    <div className="ap-galerie">{l.map((a) => <button key={a.id} type="button" onClick={() => voeg(a)}>{a.logo ? <img src={a.logo} alt="" /> : <AppWindow size={26} />}<b>{a.name}</b><small>{a.publisher}{a.sso.length ? ` · SSO: ${a.sso.join(', ')}` : ''}</small></button>)}</div>
    {q.trim().length >= 2 && !bezig && !l.length && <div className="hint">Niets gevonden in de galerie.</div>}
    <div className="ap-blok"><b>Of via de app-ID</b><span className="hint" style={{ margin: 0 }}>Voor een app van een leverancier die zijn app-ID (client-ID) heeft gegeven.</span>
      <div className="btns"><input value={appid} onChange={(e) => setAppid(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" className="bh-mono" style={{ flex: 1 }} /><Btn s v="p" disabled={!/^[0-9a-f-]{36}$/i.test(appid.trim())} onClick={viaId}>Toevoegen</Btn></div></div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn></div>
  </>;
}

function SpDetail({ id, close }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('eigenschappen');
  const [fout, setFout] = useState('');
  const laad = () => api('apps.sp.detail', { id }, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout && !d) return <><Msg kind="err">{fout}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  if (!d) return <Loading text="App ophalen..." />;
  const risico = [...d.delegated, ...d.application].filter((x) => x.risk).length;
  return <>
    <div className="ap-dkop">{d.logo ? <img className="ap-dlogo" src={d.logo} alt="" /> : <span className="ap-dic"><AppWindow size={22} /></span>}
      <div><h3 style={{ margin: 0 }}>{d.name}</h3><small>Enterprise-app{d.publisher ? ` · ${d.publisher}` : ''}{d.sso ? ` · SSO: ${d.sso}` : ''}</small></div>
      <Btn s icon={ExternalLink} onClick={() => open(d.portal)}>Entra</Btn></div>
    <Tabs value={tab} onChange={setTab} tabs={[['eigenschappen', 'Eigenschappen', AppWindow], ['toegang', `Gebruikers en groepen (${d.assignments.length})`, UsersRound],
      ['rechten', `Rechten (${d.delegated.length + d.application.length})${risico ? ' !' : ''}`, ShieldCheck], ['eigenaren', `Eigenaren (${d.owners.length})`, Users]]} />
    <div className="ap-tab">
      {tab === 'eigenschappen' && <SpEigenschappen d={d} laad={laad} />}
      {tab === 'toegang' && <SpToegang d={d} laad={laad} />}
      {tab === 'rechten' && <SpRechten d={d} laad={laad} />}
      {tab === 'eigenaren' && <Eigenaren d={d} laad={laad} sp />}
    </div>
    <div className="foot">
      <Btn v="d" icon={Trash2} onClick={async () => { if (await askType(`Enterprise-app '${d.name}' verwijderen? Alle toestemmingen en toewijzingen vervallen; gebruikers kunnen de app niet meer gebruiken.`, 'VERWIJDER') && await act('apps.sp.bulk', { ids: [id], action: 'verwijderen' }, { msg: 'Verwijderen...' })) close(); }}>Verwijderen</Btn>
      <span style={{ flex: 1 }} /><Btn onClick={() => close()}>Sluiten</Btn></div>
  </>;
}

function Schakel({ aan, onChange, titel, uitleg }) {
  return <div className="ap-schakel"><div><b>{titel}</b><span className="hint" style={{ margin: 0 }}>{uitleg}</span></div>
    <div className="ca-stand"><button type="button" className={`enabled${aan ? ' on' : ''}`} onClick={() => !aan && onChange(true)}>Ja</button><button type="button" className={`disabled${!aan ? ' on' : ''}`} onClick={() => aan && onChange(false)}>Nee</button></div></div>;
}
function SpEigenschappen({ d, laad }) {
  const [notes, setNotes] = useState(d.notes);
  const zet = async (velden) => { if (await act('apps.sp.save', { id: d.id, label: d.name, ...velden }, { msg: 'Opslaan...' })) laad(); };
  return <>
    <div className="ap-ids"><IdRij l="App-ID" v={d.appId} /><IdRij l="Object-ID" v={d.id} /></div>
    <Schakel aan={d.enabled} onChange={(v) => zet({ enabled: v })} titel="Aanmelden toegestaan" uitleg="Uit = niemand kan zich met deze app aanmelden (de app blijft bestaan)." />
    <Schakel aan={d.assignmentRequired} onChange={(v) => zet({ assignmentRequired: v })} titel="Toewijzing vereist" uitleg="Ja = alleen gebruikers en groepen onder 'Gebruikers en groepen' mogen de app gebruiken." />
    <Schakel aan={d.visible} onChange={(v) => zet({ visible: v })} titel="Zichtbaar voor gebruikers" uitleg="Ja = de app staat in Mijn apps en het Microsoft 365-startmenu van toegewezen gebruikers." />
    <label className="f">Notitie<textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} style={{ width: '100%' }} /></label>
    {notes !== d.notes && <Btn s v="p" onClick={() => zet({ notes })}>Notitie opslaan</Btn>}
    <div className="hint">{d.sso ? `Eenmalige aanmelding: ${d.sso}. ` : ''}SAML-instellingen (certificaat, claims) wijzig je in Entra (knop rechtsboven).{d.homepage ? ` Startpagina: ${d.homepage}` : ''}</div>
  </>;
}
function SpToegang({ d, laad }) {
  const [kies, setKies] = useState(false);
  const [rol, setRol] = useState('00000000-0000-0000-0000-000000000000');
  const [vink, setVink] = useState([]);
  const geef = async (i) => { if (await act('apps.sp.assign', { id: d.id, label: d.name, principals: [i.v], roleId: rol }, { msg: 'Toewijzen...' })) laad(); };
  const weg = async () => { if (await ask(`${vink.length} toewijzing(en) verwijderen?`, 'Verwijderen', true)) { await act('apps.sp.unassign', { id: d.id, label: d.name, ids: vink }, { msg: 'Verwijderen...' }); setVink([]); laad(); } };
  const rollen = d.appRoles.filter((r) => r.id !== '00000000-0000-0000-0000-000000000000');
  return <>
    {!d.assignmentRequired && <Msg kind="info">Toewijzing is niet vereist: iedereen in de organisatie mag deze app gebruiken. Toewijzen bepaalt dan alleen wie hem in Mijn apps ziet.</Msg>}
    <div className="btns" style={{ margin: '6px 0' }}><AllesVink ids={d.assignments.map((a) => a.id)} value={vink} onChange={setVink} />{vink.length > 0 && <Btn s v="d" icon={Trash2} onClick={weg}>Verwijderen</Btn>}
      <span style={{ flex: 1 }} /><Btn s v="p" icon={UserPlus} onClick={() => setKies(!kies)}>Toewijzen</Btn></div>
    {kies && <div className="ap-blok">{rollen.length > 0 && <label className="f">Met rol<select value={rol} onChange={(e) => setRol(e.target.value)}><option value="00000000-0000-0000-0000-000000000000">Standaardtoegang</option>{rollen.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>}
      <Gebruikers onKies={geef} /></div>}
    {!d.assignments.length ? <Msg kind="info">Nog niemand toegewezen.</Msg> : (
      <div className="list" style={{ maxHeight: 360 }}>{d.assignments.map((a) => <div key={a.id} className={`li${vink.includes(a.id) ? ' on' : ''}`} onClick={() => setVink((v) => (v.includes(a.id) ? v.filter((x) => x !== a.id) : [...v, a.id]))}>
        <input type="checkbox" readOnly checked={vink.includes(a.id)} />{a.type === 'Groep' ? <UsersRound size={15} /> : <Users size={15} />}<span className="m"><b>{a.name}</b><small>{a.type} · {a.role} · sinds {dt(a.created)}</small></span></div>)}</div>)}
  </>;
}
function SpRechten({ d, laad }) {
  const intrekD = async (p) => { if (await ask(`Toestemming voor ${p.scope} (${p.resource}, ${p.who}) intrekken?`, 'Intrekken', true) && await act('apps.consent.revoke', { spId: d.id, grantId: p.grantId, scope: p.scope, label: d.name, what: p.scope }, { msg: 'Intrekken...' })) laad(); };
  const intrekA = async (p) => { if (await ask(`Toepassingsrecht ${p.value} (${p.resource}) intrekken? De app verliest dit recht direct.`, 'Intrekken', true) && await act('apps.consent.revoke', { spId: d.id, assignmentId: p.id, label: d.name, what: p.value }, { msg: 'Intrekken...' })) laad(); };
  const alles = async () => {
    if (!(await askType(`Alle ${d.delegated.length + d.application.length} toestemmingen van '${d.name}' intrekken? De app kan daarna niets meer tot iemand opnieuw toestemming geeft.`, 'INTREKKEN'))) return;
    for (const g of [...new Set(d.delegated.map((p) => p.grantId))]) await act('apps.consent.revoke', { spId: d.id, grantId: g, label: d.name, what: 'gedelegeerde rechten' }, { msg: 'Intrekken...' }); // eslint-disable-line no-await-in-loop
    for (const p of d.application) await act('apps.consent.revoke', { spId: d.id, assignmentId: p.id, label: d.name, what: p.value }, { msg: 'Intrekken...' }); // eslint-disable-line no-await-in-loop
    laad();
  };
  return <>
    <div className="btns" style={{ marginBottom: 8 }}>
      {d.own && <Btn s icon={CheckCircle2} onClick={async () => { const r = await act('apps.consent.grant', { appId: d.appId }, { msg: 'Toestemming geven...' }); if (r) { laad(); if (r.failed.length) openModal((close) => <ToestemmingLink r={r} close={close} />, { wide: true }); } }}>Beheerderstoestemming geven</Btn>}
      <Btn s icon={Link2} onClick={() => kopieer(d.consentUrl, 'Toestemmingslink gekopieerd')}>Toestemmingslink kopiëren</Btn>
      {(d.delegated.length + d.application.length) > 0 && <Btn s v="d" icon={Ban} onClick={alles}>Alles intrekken</Btn>}</div>
    <div className="ap-blok"><b>Toepassingsrechten</b><span className="hint" style={{ margin: 0 }}>De app werkt zelfstandig, zonder gebruiker. Hier zit het grootste risico.</span>
      {!d.application.length ? <span className="hint" style={{ margin: 0 }}>Geen.</span> : d.application.map((p) => <div key={p.id} className="ap-recht"><span className="ap-rn"><code>{p.value}</code>{p.risk && <Chip k="r"><ShieldAlert size={11} /> veel rechten</Chip>}<small>{p.resource} · {p.name}</small></span>
        <Btn s v="dl" icon={X} onClick={() => intrekA(p)}>Intrekken</Btn></div>)}</div>
    <div className="ap-blok"><b>Gedelegeerde rechten</b><span className="hint" style={{ margin: 0 }}>De app handelt namens de aangemelde gebruiker.</span>
      {!d.delegated.length ? <span className="hint" style={{ margin: 0 }}>Geen.</span> : d.delegated.map((p) => <div key={`${p.grantId}${p.scope}`} className="ap-recht"><span className="ap-rn"><code>{p.scope}</code>{p.risk && <Chip k="r"><ShieldAlert size={11} /> veel rechten</Chip>}<small>{p.resource} · {p.name} · {p.who}</small></span>
        <Btn s v="dl" icon={X} onClick={() => intrekD(p)}>Intrekken</Btn></div>)}</div>
  </>;
}
