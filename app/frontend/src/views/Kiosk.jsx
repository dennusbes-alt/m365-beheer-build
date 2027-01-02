// Microsoft 365 > Apparaten > Kioskcomputers: Windows 11-computers met alleen de gekozen programma's (kiosk.*, v2.167).
// De computer meldt zelf of het werkt; daarom staat hier per computer wat er goed is en wat er nog moet gebeuren.
import { useEffect, useMemo, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowUp, CheckCircle2, CircleAlert, CircleDashed, ClipboardCopy, ClipboardPaste, Download, FolderSync, Image as Plaatje, ImageUp, Import, KeyRound, Laptop, Pencil, Plus, Presentation, RefreshCw, RotateCw, Sparkles, Trash2, X } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, askType, openModal, toast } from '../overlays.jsx';
import { Btn, Check, CheckList, Field, Kies, Leeg, Loading, SearchBox, dt } from '../ui.jsx';
import { Hero, Kpi } from '../Rijk.jsx';
import { toonKlus } from '../Klus.jsx';
import { opMaat } from './Huisstijl.jsx';
import { metKlantlogin } from '../klantlogin.js';

const STAAT = { werkt: ['ok', 'Werkt'], bijna: ['deels', 'Staat klaar, meld aan'], wacht: ['mist', 'Wacht op de computer'], fout: ['anders', 'Actie nodig'] };
const P_IC = { ok: CheckCircle2, fout: CircleAlert, wacht: CircleDashed };
const n = (x, een, veel) => `${x} ${x === 1 ? een : veel}`;
const idVan = (a) => a.key || a.name;
// Leest op de kioskcomputer welke programma's er zijn. Verandert niets; de uitkomst staat daarna op het klembord.
const OPDRACHT = "$s=New-Object -ComObject WScript.Shell; & { Get-ChildItem \"$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\" -Recurse -Filter *.lnk | ForEach-Object { $t=$s.CreateShortcut($_.FullName).TargetPath; if ($t -like '*.exe') { \"$($_.BaseName)|$t|$($_.FullName)\" } }; Get-StartApps | Where-Object { $_.AppID -like '*!*' } | ForEach-Object { \"$($_.Name)|$($_.AppID)\" } } | Set-Clipboard";
const kopieer = (t, wat) => navigator.clipboard?.writeText(t).then(() => toast(`${wat} gekopieerd.`, 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));

// ---------------------------------------------------------------- een programma zelf toevoegen
function Eigen({ close }) {
  const [naam, setNaam] = useState('');
  const [pad, setPad] = useState('');
  const web = /^https?:/i.test(pad.trim());
  const store = !web && /!/.test(pad);
  return (<>
    <h3>Programma of website toevoegen</h3>
    <Field label="Naam" value={naam} onChange={setNaam} placeholder="Zoals de gebruiker het kent" autoFocus />
    <Field label="Programma op de computer, of een website" value={pad} onChange={setPad} placeholder="C:\Program Files\Naam\programma.exe of https://www.voorbeeld.nl" />
    <div className="hint">Het volledige pad naar het .exe-bestand. Weet je het niet? Gebruik dan Lijst van een computer plakken. Bij een app uit de Microsoft Store vul je de AppID in (met een uitroepteken erin). Een website opent in een eigen venster van Edge.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Plus} disabled={!naam.trim() || !pad.trim()} onClick={() => close({ key: '', name: naam.trim(), path: store || web ? '' : pad.trim(), url: web ? pad.trim() : '', aumid: store ? pad.trim() : '', link: '', args: '' })}>Toevoegen</Btn></div>
  </>);
}

function Plakken({ close }) {
  const [t, setT] = useState('');
  const [lijst, setLijst] = useState(null);
  const [sel, setSel] = useState([]);
  const lees = async () => { const r = await act('kiosk.lijst', { text: t }, { msg: 'Lijst lezen...' }); if (r) setLijst(r.apps); };
  if (lijst) return (<>
    <h3>Kies de programma&apos;s</h3>
    <CheckList items={lijst.map((a, i) => ({ v: String(i), l: a.name, s: a.path || a.aumid }))} value={sel} onChange={setSel} height={320} placeholder="Zoek een programma..." />
    <div className="foot"><Btn onClick={() => setLijst(null)}>Terug</Btn><Btn v="p" icon={Plus} disabled={!sel.length} onClick={() => close(sel.map((i) => lijst[i]))}>{sel.length ? `${n(sel.length, 'programma', "programma's")} toevoegen` : 'Toevoegen'}</Btn></div>
  </>);
  return (<>
    <h3>Lijst van een computer plakken</h3>
    <div className="hint" style={{ marginTop: 0 }}>Zo kloppen de paden altijd. Doe dit op een computer waar alle programma&apos;s al op staan.</div>
    <ol className="kio-stappen">
      <li>Kopieer de opdracht. <Btn s icon={ClipboardCopy} onClick={() => kopieer(OPDRACHT, 'Opdracht')}>Opdracht kopiëren</Btn></li>
      <li>Open op die computer PowerShell, plak de opdracht en druk op Enter. Er verandert niets; de lijst staat daarna op het klembord.</li>
      <li>Plak de lijst hieronder.</li>
    </ol>
    <textarea rows={7} aria-label="Lijst met programma's" value={t} onChange={(e) => setT(e.target.value)} placeholder="Plak hier de lijst" />
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!t.trim()} onClick={lees}>Verder</Btn></div>
  </>);
}

// ---------------------------------------------------------------- samenstellen
function Programmas({ keuzes, s, zet }) {
  const [q, setQ] = useState('');
  const gekozen = new Set(s.apps.map(idVan));
  const erbij = (l) => { const nieuw = l.filter((a) => !gekozen.has(idVan(a))); zet({ apps: [...s.apps, ...nieuw] }); };
  const eraf = (id) => zet({ apps: s.apps.filter((a) => idVan(a) !== id), taskbar: s.taskbar.filter((x) => x !== id), start: s.start === id ? '' : s.start });
  const schuif = (i, d) => { const l = [...s.apps]; [l[i], l[i + d]] = [l[i + d], l[i]]; zet({ apps: l }); };
  const uitleg = Object.fromEntries(keuzes.apps.map((a) => [a.key, a.note]));
  const web = (a) => a.url || keuzes.apps.some((x) => x.key === a.key && x.web);
  const groepen = [...new Set(keuzes.apps.map((a) => a.group))];
  const past = (a) => a.name.toLowerCase().includes(q.trim().toLowerCase());
  const eigen = async () => { const a = await openModal((close) => <Eigen close={close} />); if (a) erbij([a]); };
  const plak = async () => { const l = await openModal((close) => <Plakken close={close} />, { wide: true }); if (l) erbij(l); };
  return (<div className="kio-twee">
    <div>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek een programma..." />
      {groepen.map((g) => { const l = keuzes.apps.filter((a) => a.group === g && past(a)); return l.length > 0 && (
        <div key={g} className="kio-groep"><b>{g}</b>{l.map((a) => <Check key={a.key} checked={gekozen.has(a.key)} onChange={(v) => (v ? erbij([{ key: a.key, name: a.name, args: '' }]) : eraf(a.key))}>{a.name}</Check>)}</div>); })}
      <div className="btns" style={{ marginTop: 12 }}><Btn s icon={Plus} onClick={eigen}>Eigen programma of website</Btn><Btn s icon={ClipboardPaste} onClick={plak}>Lijst van een computer plakken</Btn></div>
      <div className="hint">Taakbeheer staat er niet bij: Windows zet dat in een kiosk altijd uit.</div>
    </div>
    <div>
      <label className="f">Zo komt het in het startmenu ({s.apps.length})</label>
      {s.apps.length ? <ol className="kio-gekozen">{s.apps.map((a, i) => { const id = idVan(a); return (
        <li key={id}>
          <div className="kio-rij"><b>{a.name}</b>
            <span><button type="button" aria-label={`${a.name} omhoog`} title="Omhoog" disabled={!i} onClick={() => schuif(i, -1)}><ArrowUp size={15} /></button>
              <button type="button" aria-label={`${a.name} omlaag`} title="Omlaag" disabled={i === s.apps.length - 1} onClick={() => schuif(i, 1)}><ArrowDown size={15} /></button>
              <button type="button" aria-label={`${a.name} weghalen`} title="Weghalen" onClick={() => eraf(id)}><X size={15} /></button></span></div>
          <div className="kio-opties"><Check checked={s.taskbar.includes(id)} onChange={(v) => zet({ taskbar: v ? [...s.taskbar, id] : s.taskbar.filter((x) => x !== id) })}>Ook op de taakbalk</Check>
            <Check checked={s.start === id} onChange={(v) => zet({ start: v ? id : '' })}>Start vanzelf na aanmelden</Check></div>
          {s.start === id && !web(a) && <input aria-label="Openen met" value={a.args || ''} onChange={(e) => zet({ apps: s.apps.map((x) => (x === a ? { ...a, args: e.target.value } : x)) })} placeholder={/edge|chrome/.test(a.key) ? 'Website die dan opent, bijvoorbeeld https://www.voorbeeld.nl (mag leeg)' : 'Toevoeging bij het starten (mag leeg)'} />}
          {!a.key && <small>{a.url || a.path || a.paths?.[0] || a.aumid}</small>}{uitleg[a.key] && <small>{uitleg[a.key]}</small>}
        </li>); })}</ol> : <div className="hint">Kies links minimaal één programma.</div>}
    </div>
  </div>);
}

const KEUS = { uit: 'Uitzetten', niet: 'Niet voor deze computers', houd: 'Laten staan' };
function Samenstellen({ begin, others, terug, klaar }) {
  const [keuzes, setKeuzes] = useState(null);
  const [users, setUsers] = useState(null);
  const [fout, setFout] = useState('');
  const [s, setS] = useState({ name: '', apps: [], users: [], start: '', taskbar: [], files: 'downloads', edgeDefault: true, ...begin.spec });
  const [comp, setComp] = useState(begin.computers || []);
  const [upns, setUpns] = useState((begin.upns || (begin.spec?.users || []).map((u) => u.upn)).map((x) => x.toLowerCase()));
  const [oud, setOud] = useState(Object.fromEntries(others.map((o) => [o.id, o.kind === 'kiosk' ? 'uit' : 'niet'])));
  const zet = (x) => setS((v) => ({ ...v, ...x }));
  useEffect(() => { Promise.all([api('kiosk.keuzes', {}, { quiet: true }), api('users', {}, { quiet: true })]).then(([k, u]) => { setKeuzes(k); setUsers(u.users.filter((x) => !x.guest)); }).catch((e) => setFout(e.message)); }, []);
  const mist = useMemo(() => (users ? upns.filter((u) => !users.some((x) => x.upn.toLowerCase() === u)) : []), [users, upns]);
  if (fout) return <><Btn icon={ArrowLeft} onClick={terug}>Terug</Btn><Msg kind="warn">{fout}</Msg></>;
  if (!keuzes || !users) return <Loading text="Programma's, computers en accounts ophalen..." />;
  const accounts = users.filter((u) => upns.includes(u.upn.toLowerCase())).map((u) => ({ id: u.id, upn: u.upn, name: u.name }));
  const ids = s.apps.map(idVan);
  const spec = { ...s, users: accounts, edgeDefault: s.edgeDefault && ids.includes('edge') };
  const nog = [!s.name.trim() && 'een naam', !comp.length && 'een computer', !accounts.length && 'een account', !s.apps.length && 'een programma'].filter(Boolean);
  const te = keuzes.computers.filter((c) => comp.includes(c.id) && c.old);
  const zetten = async () => {
    const v = await act('kiosk.voorbeeld', { spec }, { msg: 'Nakijken...' });
    if (!v) return;
    const regels = [`De kiosk '${s.name.trim()}' op ${n(comp.length, 'computer', 'computers')} zetten?`, `Wie zich aanmeldt met ${accounts.map((a) => a.upn).join(' of ')} ziet daar alleen nog de ${n(s.apps.length, 'gekozen programma', "gekozen programma's")}. Andere accounts houden hun gewone bureaublad. Windows kan op deze computers wel een paar instellingen voor iedereen strenger zetten.`,
      ...v.warnings.map((w) => `Let op: ${w}`)];
    if (!await ask(regels.join('\n\n'), 'Uitrollen')) return;
    const k = await act('kiosk.zet', { spec, computers: comp, old: oud }, { msg: 'Uitrollen starten...' });
    if (!k) return;
    await toonKlus(k, { kolommen: [['tekst', 'Uitkomst']] });
    klaar();
  };
  const proef = async () => { const r = await act('kiosk.proef', { spec }, { msg: 'Proefscript maken...' }); if (r) openModal((close) => <Proef r={r} close={close} />); };
  const xml = async () => { const r = await act('kiosk.voorbeeld', { spec }, { msg: 'Maken...' }); if (r) kopieer(r.xml, 'XML'); };
  return (<div className="kio-maak">
    <div className="btns"><Btn icon={ArrowLeft} onClick={terug}>Terug</Btn></div>
    <h2>{begin.edit ? `Kiosk '${s.name}' aanpassen` : 'Nieuwe kiosk'}</h2>
    {begin.notes?.length > 0 && <Msg kind="info"><b>Overgenomen, met deze aanpassingen:</b><ul className="kio-let">{begin.notes.map((x) => <li key={x}>{x}</li>)}</ul></Msg>}
    <section className="kio-deel"><h3>1. Naam en computers</h3>
      {begin.edit ? null : <Field label="Naam" value={s.name} onChange={(v) => zet({ name: v })} placeholder="Bijvoorbeeld Digiborden" maxLength={40} />}
      <label className="f">Welke computers</label>
      <CheckList items={keuzes.computers.map((c) => ({ v: c.id, l: c.name, s: c.old ? 'Windows is te oud voor deze kiosk' : c.user }))} value={comp} onChange={setComp} height={200} placeholder="Zoek een computer..." />
      {te.length > 0 && <Msg kind="warn">{te.map((c) => c.name).join(', ')}: werk {te.length === 1 ? 'deze' : 'deze computers'} eerst bij naar Windows 11 24H2 of nieuwer. Tot die tijd werkt de kiosk daar niet.</Msg>}
    </section>
    <section className="kio-deel"><h3>2. Accounts</h3>
      <div className="hint" style={{ marginTop: 0 }}>Alleen deze accounts krijgen de kiosk. Het moeten gewone gebruikers zijn: voor een beheerder van de computer start Windows geen kiosk.</div>
      <CheckList items={users.map((u) => ({ v: u.upn.toLowerCase(), l: u.name, s: u.upn }))} value={upns.filter((u) => !mist.includes(u))} onChange={setUpns} height={200} placeholder="Zoek een account..." />
      {mist.length > 0 && <Msg kind="warn">Niet gevonden bij deze klant: {mist.join(', ')}.</Msg>}
    </section>
    <section className="kio-deel"><h3>3. Programma&apos;s</h3><Programmas keuzes={keuzes} s={s} zet={zet} /></section>
    <section className="kio-deel"><h3>4. Mappen en browser</h3>
      <label className="f">Wat mag de gebruiker zien bij Verkenner, Openen en Opslaan</label>
      <div className="btns">{keuzes.files.map((f) => <Kies key={f.v} on={s.files === f.v} onClick={() => zet({ files: f.v })}>{f.l}</Kies>)}</div>
      {ids.includes('onedrive') && s.files !== 'alles' && <div className="hint">Je hebt OneDrive gekozen. Kies Alle mappen, anders zijn die bestanden niet te zien.</div>}
      {ids.includes('edge') && <div style={{ marginTop: 10 }}><Check checked={s.edgeDefault} onChange={(v) => zet({ edgeDefault: v })}>Edge vastzetten als standaardbrowser (geldt voor iedereen op deze computers)</Check></div>}
    </section>
    {others.length > 0 && <section className="kio-deel"><h3>5. Oude profielen die in de weg zitten</h3>
      <div className="hint" style={{ marginTop: 0 }}>Een computer kan maar één kioskprofiel hebben. Staan er twee op, dan werkt er geen. Een profiel uitzetten haalt alleen de toewijzing weg; het blijft in Intune staan.</div>
      <div className="stdi-oud">{others.map((o) => (<div key={o.id} className={oud[o.id] === 'houd' ? 'houd' : ''}>
        <div><b>{o.name}</b><small>{o.kind === 'kiosk' ? 'Kioskprofiel' : 'Regelt het startmenu of de taakbalk'}, voor {o.who}</small></div>
        <select aria-label={`Wat doen met ${o.name}`} value={oud[o.id]} onChange={(e) => setOud({ ...oud, [o.id]: e.target.value })}>{Object.entries(KEUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>))}</div>
      {Object.values(oud).includes('niet') && <div className="hint">Niet voor deze computers werkt alleen als dat profiel aan computers is toegewezen, niet aan gebruikers.</div>}
    </section>}
    <div className="kio-voet">
      <span>{nog.length ? `Kies nog ${nog.join(', ')}.` : `${n(comp.length, 'computer', 'computers')}, ${n(accounts.length, 'account', 'accounts')}, ${n(s.apps.length, 'programma', "programma's")}`}</span>
      <div className="btns"><Btn icon={ClipboardCopy} disabled={nog.some((x) => x !== 'een computer')} onClick={xml}>XML kopiëren</Btn><Btn icon={Download} disabled={nog.some((x) => x !== 'een computer')} onClick={proef}>Eerst proberen op één computer</Btn>
        <Btn v="p" icon={Sparkles} disabled={nog.length > 0} onClick={zetten}>{begin.edit ? 'Bijwerken' : 'Uitrollen'}</Btn></div>
    </div>
  </div>);
}

function Proef({ r, close }) {
  return (<>
    <h3>Proberen op één computer</h3>
    <div className="hint" style={{ marginTop: 0 }}>Zo zie je binnen een paar minuten of de kiosk werkt, zonder op Intune te wachten.</div>
    <ol className="kio-stappen">
      <li>Start dit script op één kioskcomputer via Datto RMM (het moet als systeem draaien):<br /><b>{r.path}</b></li>
      <li>Lees de uitvoer. Daar staat of Windows de kiosk accepteert, en zo niet: de echte foutmelding.</li>
      <li>Meld op die computer af en meld aan met het kioskaccount.</li>
      <li>Werkt het? Klik dan hier op Uitrollen. Weer weghalen kan met:<br /><b>{r.undo}</b></li>
    </ol>
    <Msg kind="info">Heeft de computer nog een oud kioskprofiel uit Intune, zet dat dan eerst uit. Anders zet Intune het oude er weer overheen.</Msg>
    <div className="foot"><Btn v="p" onClick={() => close(null)}>Klaar</Btn></div>
  </>);
}

// ---------------------------------------------------------------- vanzelf aanmelden
function Aanmelden({ k, close }) {
  const [wie, setWie] = useState(Object.fromEntries(k.devices.map((d) => [d.id, d.auto || ''])));
  const [ww, setWw] = useState({});
  const [bezig, setBezig] = useState(false);
  const anders = k.devices.filter((d) => wie[d.id] !== (d.auto || ''));
  const nodig = new Set(anders.map((d) => wie[d.id]).filter(Boolean));
  const accounts = k.spec.users.filter((u) => Object.values(wie).includes(u.id));
  const klaar = (anders.length > 0 || Object.values(ww).some(Boolean)) && [...nodig].every((u) => ww[u]);
  const zonder = k.devices.filter((d) => !d.key && !d.auto);
  const zet = async () => {
    setBezig(true);
    const r = await act('kiosk.aanmelden', { id: k.id, computers: wie, passwords: Object.fromEntries(accounts.filter((u) => ww[u.id]).map((u) => [u.id, ww[u.id]])) }, { msg: 'Instellen...' });
    setBezig(false);
    if (r) close(true);
  };
  return (<>
    <h3>Vanzelf aanmelden</h3>
    <div className="hint" style={{ marginTop: 0 }}>De computer start op en meldt zelf aan met het gekozen account. Niemand hoeft een wachtwoord of pincode in te vullen.</div>
    <div className="kio-aan">{k.devices.map((d) => (<label key={d.id}><b>{d.name}</b>
      <select value={wie[d.id]} disabled={!d.key && !d.auto} onChange={(e) => setWie({ ...wie, [d.id]: e.target.value })}>
        <option value="">Niet vanzelf aanmelden</option>{k.spec.users.map((u) => <option key={u.id} value={u.id}>{u.upn}</option>)}</select></label>))}</div>
    {zonder.length > 0 && <Msg kind="info">{zonder.map((d) => d.name).join(', ')}: nog niet klaar hiervoor. Klik in het vorige scherm op Opnieuw controleren, start opnieuw op en wacht tot de computer zich heeft gemeld.</Msg>}
    {accounts.map((u) => <Field key={u.id} label={`Wachtwoord van ${u.upn}`} type="password" autoComplete="new-password" value={ww[u.id]} onChange={(v) => setWw({ ...ww, [u.id]: v })} placeholder={nodig.has(u.id) ? '' : 'Leeg laten als het wachtwoord gelijk is gebleven'} />)}
    {accounts.length > 0 && <Msg kind="info"><b>Goed om te weten</b><ul className="kio-let">
      <li>Het wachtwoord gaat versleuteld naar de computer. In Intune is het niet te lezen. De app bewaart het niet.</li>
      <li>Meld op elke computer eerst één keer zelf aan met het account.</li>
      <li>Het account mag bij het aanmelden geen MFA hoeven te doen. Dat werkt niet met een kiosk.</li>
      <li>Wie bij de computer kan, kan ook bij dit account. Geef het dus alleen de rechten die nodig zijn.</li>
      <li>Verandert het wachtwoord, vul het hier dan opnieuw in.</li>
      <li>Zelf aanmelden als beheerder: meld het account af en houd meteen Shift ingedrukt.</li></ul></Msg>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={KeyRound} disabled={!klaar || bezig} onClick={zet}>Instellen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- achtergrond
function Achtergrond({ k, close }) {
  const [b, setB] = useState(null);
  const [bezig, setBezig] = useState('');
  const kies = async (e) => {
    const f = e.target.files?.[0]; e.target.value = '';
    if (!f) return;
    setBezig('Afbeelding klaarmaken...');
    try { setB({ ...await opMaat(f, 3840, 2160, 540, 'cover'), naam: f.name.replace(/\.[^.]+$/, '') }); } catch (x) { toast(x.message, 'e'); }
    setBezig('');
  };
  const stuur = async (body) => { setBezig('Uitrollen...'); const r = await act('kiosk.achtergrond', { id: k.id, ...body }, { msg: 'Uitrollen...' }); setBezig(''); if (r) close(true); };
  const nu = k.spec.beeld?.af;
  return (<>
    <h3>Achtergrond</h3>
    <div className="hint" style={{ marginTop: 0 }}>Deze afbeelding komt op het bureaublad van {n(k.devices.length, 'computer', 'computers')}. Hij geldt daar voor iedereen die zich aanmeldt. De app maakt hem zelf passend voor grote schermen (4K).</div>
    {b ? <img className="kio-beeld" src={b.url} alt="Voorbeeld van de achtergrond" /> : <div className="kio-beeld leeg">{bezig || (nu ? `Nu ingesteld: ${k.spec.beeld.name || 'eigen afbeelding'}` : 'Nog geen eigen achtergrond')}</div>}
    <div className="btns"><label className="btn"><ImageUp size={16} /> {b ? 'Andere afbeelding kiezen' : 'Afbeelding kiezen'}<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={kies} /></label>
      {nu && !b && <Btn icon={Trash2} disabled={!!bezig} onClick={() => stuur({ off: true })}>Achtergrond weghalen</Btn>}</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Sparkles} disabled={!b || !!bezig} onClick={() => stuur({ image: b.url, name: b.naam })}>Uitrollen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- SharePoint-mappen in Verkenner
function Mappen({ k, close }) {
  const [sites, setSites] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [site, setSite] = useState(null);
  const [lib, setLib] = useState(null);       // bibliotheken van de gekozen site
  const [houd, setHoud] = useState(k.spec.mappen || []);
  const [erbij, setErbij] = useState([]);
  const [bezig, setBezig] = useState(false);
  useEffect(() => { api('kiosk.sites', {}, { quiet: true }).then((r) => setSites(r.sites)).catch((e) => setFout(e.message)); }, []);
  const open = async (s) => { setSite(s); setLib(null); const r = await metKlantlogin('kiosk.bibliotheken', { id: k.id, url: s.url }); if (r) setLib(r); else setSite(null); };
  const er = new Set([...houd.map((m) => m.f), ...erbij.map((m) => m.folder)]);
  const gewijzigd = erbij.length > 0 || houd.length !== (k.spec.mappen || []).length;
  const zet = async () => {
    setBezig(true);
    const r = await metKlantlogin('kiosk.mappen', { id: k.id, keep: houd.map((m) => m.f), add: erbij.map((m) => ({ url: m.url, listId: m.listId })) }, { msg: 'Instellen...' });
    setBezig(false);
    if (r) close(true);
  };
  const gevonden = (sites || []).filter((s) => `${s.title} ${s.url}`.toLowerCase().includes(q.trim().toLowerCase()));
  return (<>
    <h3>SharePoint-mappen in Verkenner</h3>
    <div className="hint" style={{ marginTop: 0 }}>De gekozen mappen staan na het aanmelden vanzelf in Verkenner. Niemand hoeft op Synchroniseren te klikken. Het kioskaccount moet wel bij de site mogen.</div>
    <div className="kio-mappen">{houd.map((m) => <div key={m.f}><FolderSync size={17} /><b>{m.n}</b><Btn s icon={X} onClick={() => setHoud(houd.filter((x) => x !== m))}>Weghalen</Btn></div>)}
      {erbij.map((m) => <div key={m.folder} className="nieuw"><FolderSync size={17} /><b>{m.name}</b><em>nieuw</em><Btn s icon={X} onClick={() => setErbij(erbij.filter((x) => x !== m))}>Weghalen</Btn></div>)}
      {!houd.length && !erbij.length && <p>Nog geen map gekozen.</p>}</div>
    {fout ? <Msg kind="warn">{fout}</Msg> : site ? (<>
      <label className="f">{site.title} <Btn s icon={ArrowLeft} onClick={() => { setSite(null); setLib(null); }}>Andere site</Btn></label>
      {!lib ? <Loading text="Mappen van deze site ophalen..." /> : <>
        {lib.noAccess.length > 0 && <Msg kind="warn">{lib.noAccess.join(', ')} {lib.noAccess.length === 1 ? 'is' : 'zijn'} geen lid van deze site. Maak {lib.noAccess.length === 1 ? 'dit account' : 'deze accounts'} eerst lid bij Groepen, anders komt de map er niet.</Msg>}
        <div className="kio-sites">{lib.libs.map((l) => <button type="button" key={l.listId} disabled={er.has(l.folder)} onClick={() => setErbij([...erbij, { ...l, url: site.url }])}><b>{l.name}</b><small>{er.has(l.folder) ? 'Gekozen' : `${l.count.toLocaleString('nl-NL')} bestanden en mappen${l.count > lib.many ? '. Dat is veel: openen kan traag zijn' : ''}`}</small></button>)}</div></>}
    </>) : (<>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek een site..." />
      {!sites ? <Loading text="Sites ophalen..." /> : <div className="kio-sites">{gevonden.slice(0, 60).map((s) => <button type="button" key={s.url} onClick={() => open(s)}><b>{s.title}</b><small>{s.url.replace(/^https:\/\//, '')}</small></button>)}{!gevonden.length && <p>Geen site gevonden.</p>}</div>}
    </>)}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Sparkles} disabled={!gewijzigd || bezig} onClick={zet}>Uitrollen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- stand per kiosk
function Computer({ d }) {
  const [k, l] = STAAT[d.state];
  const open = d.steps.filter((x) => x.s !== 'ok');
  const goed = d.steps.filter((x) => x.s === 'ok');
  const Punt = ({ x }) => { const I = P_IC[x.s]; return <li className={x.s === 'ok' ? 'ok' : x.s === 'fout' ? 'anders' : ''}><I size={15} /><span>{x.text}{x.why && <small>{x.why}</small>}</span></li>; };
  return (<article className={`stdi-deel ${k}`}>
    <header><span className="stdi-ic"><Laptop size={19} /></span><b>{d.name}</b><em>{l}</em></header>
    {open.length > 0 && <ul>{open.map((x) => <Punt key={x.text} x={x} />)}</ul>}
    <footer>{goed.length > 0 && <details><summary>{goed.length === 1 ? '1 punt in orde' : `${goed.length} punten in orde`}</summary><ul>{goed.map((x) => <Punt key={x.text} x={x} />)}</ul></details>}
      <small className="kio-tijd">{d.reported ? `Gemeld ${dt(d.reported)}${d.fresh ? '' : ', nieuwe controle loopt'}` : ''}</small></footer>
  </article>);
}

function Kaart({ k, laad, aanpassen }) {
  const werkt = k.devices.filter((d) => d.state === 'werkt').length;
  const controle = async () => { if (await act('kiosk.controle', { id: k.id }, { msg: 'Controle vragen...' })) laad(true); };
  const herstart = async () => {
    if (!await ask(`Alle ${n(k.devices.length, 'computer', 'computers')} van '${k.name}' nu opnieuw opstarten?\n\n${k.devices.map((d) => d.name).join(', ')}\n\nWat iemand daar nu open heeft staan en niet heeft opgeslagen, gaat verloren.`, 'Opnieuw opstarten')) return;
    const r = await act('kiosk.herstart', { id: k.id, computers: k.devices.map((d) => d.id) }, { msg: 'Opnieuw opstarten...' });
    if (r?.failed.length) toast(`Niet gelukt: ${r.failed.join(', ')}.`, 'e');
  };
  const aanmelden = async () => { if (await openModal((close) => <Aanmelden k={k} close={close} />, { wide: true })) laad(true); };
  const achtergrond = async () => { if (await openModal((close) => <Achtergrond k={k} close={close} />, { wide: true })) laad(true); };
  const mappen = async () => { if (await openModal((close) => <Mappen k={k} close={close} />, { wide: true })) laad(true); };
  const weg = async () => {
    if (!await askType(`De kiosk '${k.name}' verwijderen? De computers worden na een herstart weer gewone computers. De groep met computers blijft in Entra staan.`, 'VERWIJDER')) return;
    if (await act('kiosk.weg', { id: k.id }, { msg: 'Verwijderen...' })) laad(true);
  };
  return (<section className="stdi-groep">
    <h3>{k.name}<small>{werkt === k.devices.length && werkt ? 'Werkt op alle computers' : `Werkt op ${werkt} van ${n(k.devices.length, 'computer', 'computers')}`}. {n(k.spec.apps.length, 'programma', "programma's")}, {k.spec.users.map((u) => u.upn).join(', ')}</small></h3>
    <div className="btns kio-knoppen"><Btn icon={RefreshCw} onClick={controle}>Opnieuw controleren</Btn><Btn icon={RotateCw} disabled={!k.devices.length} onClick={herstart}>Opnieuw opstarten</Btn>
      <Btn icon={KeyRound} disabled={!k.devices.length} onClick={aanmelden}>Vanzelf aanmelden</Btn><Btn icon={Plaatje} disabled={!k.devices.length} onClick={achtergrond}>Achtergrond</Btn><Btn icon={FolderSync} disabled={!k.devices.length} onClick={mappen}>SharePoint-mappen</Btn><Btn icon={Pencil} onClick={() => aanpassen({ edit: true, spec: k.spec, computers: k.devices.map((d) => d.id) })}>Aanpassen</Btn><Btn icon={Trash2} onClick={weg}>Verwijderen</Btn></div>
    {k.outdated && !k.broken && <Msg kind="info">De app kan deze kiosk nu beter opzetten: Edge en OneDrive melden vanzelf aan met het kioskaccount{k.spec.apps.some((a) => a.url) ? ', en Whiteboard en andere websites krijgen hun eigen logo op de taakbalk' : ''}. Je keuzes blijven gelijk. Start de computers daarna opnieuw op.
      <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" icon={Sparkles} onClick={controle}>Bijwerken</Btn></div></Msg>}
    {k.broken && <Msg kind="warn">{k.broken}</Msg>}{k.unread && <Msg kind="warn">{k.unread}</Msg>}
    {k.devices.length ? <div className="stdi-raster">{k.devices.map((d) => <Computer key={d.id} d={d} />)}</div> : <div className="hint">Er staan geen computers in deze kiosk. Klik op Aanpassen om ze te kiezen.</div>}
  </section>);
}

export default function Kiosk() {
  const [d, setD] = useState(null);
  const [maak, setMaak] = useState(null);
  const laad = (fresh, others) => api('kiosk.stand', { fresh, others }, { quiet: true }).then(setD).catch((e) => setD((oud) => (oud && !oud.error ? oud : { error: e.message })));
  useEffect(() => { laad(false); }, []);
  const wacht = !maak && !!d?.kiosks?.some((k) => k.devices.some((x) => x.state !== 'werkt'));
  useEffect(() => {
    if (!wacht) return undefined;
    const t = setInterval(() => { if (!document.hidden) laad(true); }, 120000);
    return () => clearInterval(t);
  }, [wacht]);
  if (!d) return <Loading text="Kioskcomputers van deze klant ophalen..." />;
  const ververs = <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true, true); }}>Vernieuwen</Btn>;
  const kop = (sub, acties, rest) => <Hero icon={Presentation} titel="Kioskcomputers" sub={sub} acties={acties}>{rest}</Hero>;
  const SUB = "Computers waarop een paar accounts alleen de gekozen programma's zien, zoals digiborden.";
  if (d.error) return <>{kop(SUB, ververs)}<Msg kind="warn">{d.error}</Msg></>;
  if (!d.intune) return <>{kop(SUB, ververs)}<Msg kind="info">Deze klant heeft geen licentie met Intune. Dat zit in Microsoft 365 Business Premium.</Msg></>;
  if (maak) return <Samenstellen begin={maak} others={d.others} terug={() => setMaak(null)} klaar={() => { setMaak(null); setD(null); laad(true, true); }} />;
  const over = async (o) => { const r = await act('kiosk.overnemen', { id: o.id }, { msg: 'Overnemen...' }); if (r) setMaak({ spec: { name: r.name, apps: r.apps, start: r.start, files: r.files }, upns: r.upns, computers: r.computers, notes: r.notes }); };
  const alle = d.kiosks.flatMap((k) => k.devices);
  const tel = (s) => alle.filter((x) => x.state === s).length;
  const oude = d.others.filter((o) => o.importable);
  return (<>
    {kop(SUB, <><Btn v="p" icon={Plus} onClick={() => setMaak({})}>Nieuwe kiosk</Btn>{ververs}</>, alle.length > 0 && <>
      <Kpi icon={CheckCircle2} n={`${tel('werkt')} van ${alle.length}`} l="computers werken" k={tel('werkt') === alle.length ? 'g' : 'o'} />
      <Kpi icon={CircleDashed} n={tel('wacht') + tel('bijna')} l="nog niet klaar" k="b" />
      <Kpi icon={CircleAlert} n={tel('fout')} l="actie nodig" k={tel('fout') ? 'r' : 'g'} />
    </>)}
    {oude.map((o) => (<Msg key={o.id} kind="warn"><b>&apos;{o.name}&apos; is een kioskprofiel van Intune voor Windows 10.</b> Met meer dan één programma werkt dat niet goed op Windows 11: het startmenu wordt niet overgenomen. Neem de programma&apos;s, accounts en computers over, dan maakt de app er een kiosk voor Windows 11 van.
      <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" icon={Import} onClick={() => over(o)}>Overnemen</Btn></div></Msg>))}
    {d.kiosks.map((k) => <Kaart key={k.id} k={k} laad={laad} aanpassen={setMaak} />)}
    {!d.kiosks.length && !oude.length && <Leeg icon={Presentation} titel="Nog geen kioskcomputers" uitleg="Kies de computers, de accounts en de programma's. De app regelt het startmenu en de taakbalk, en laat per computer zien of het werkt." />}
  </>);
}
