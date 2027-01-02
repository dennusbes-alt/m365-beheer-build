// Android-tablets: een set maken of een bestaand profiel volledig bewerken (v2.170, tablet.zet).
// Bij wijzigen stuurt de server alleen wat echt anders is naar Intune; ook profielen die met de hand zijn gemaakt, kunnen hier.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Bluetooth, Camera, Check as Vink, ExternalLink, Flashlight, FolderOpen, FolderPlus, Globe, LayoutGrid, Lock, LogIn, Package, Pencil, Plus, RefreshCw, Save, ShieldCheck, Smartphone, TabletSmartphone, Users, Volume2, Wifi, X } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { Btn, Check, Field, Kies, Loading, Picker, SearchBox, SubNav } from '../ui.jsx';
import { toonKlus } from '../Klus.jsx';
import { BEELDEN, Beeld, Merken, Vergrendeling, slotTekst } from './TabletDelen.jsx';

const n = (x, een, veel) => `${x} ${x === 1 ? een : veel}`;
const NIEUW = { name: '', titel: '', apps: [], tegels: [], eigenVolgorde: false, kolommen: '', rijen: '', wifi: true, ssids: [], zaklamp: true, volume: true, bluetooth: false, camera: 'tegel', bestanden: false, info: true, meldingen: true, vanzelf: true, scherm: 'autoRotate', icoon: 'regular', exit: '' };
const CAMERA = { tegel: 'Camera als eigen app', apps: 'Alleen binnen andere apps', uit: 'Helemaal uit' };
const begin = (t) => t.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
const sleutel = (t) => (t.k === 'a' ? `a${t.pkg}` : t.k === 'w' ? `w${t.link}|${t.name}` : `m${t.id}`);
const Icoon = ({ a, web }) => (a?.icon ? <img className="tbm-ic" src={a.icon} alt="" /> : <span className={`tbm-ic${web ? ' leeg' : ''}`} aria-hidden="true">{web ? <Globe size={18} /> : begin(a?.name || '?')}</span>);

// ---------------------------------------------------------------- losse vensters
function WebVenster({ t, close }) {
  const [naam, setNaam] = useState(t?.name || ''); const [link, setLink] = useState(t?.link || '');
  const adres = /^https?:\/\//i.test(link.trim()) ? link.trim() : link.trim() && `https://${link.trim()}`;
  const goed = naam.trim() && /^https?:\/\/[^\s"<>]+\.[^\s"<>]{2,}$/i.test(adres);
  return (<><h3>{t ? 'Website wijzigen' : 'Website op het startscherm'}</h3>
    <Field label="Naam" value={naam} onChange={setNaam} maxLength={60} placeholder="Zoals de medewerker hem kent" autoFocus />
    <Field label="Adres" value={link} onChange={setLink} placeholder="https://portaal.voorbeeld.nl" />
    <div className="hint">De website krijgt een eigen tegel en opent in de browser. Staat er nog geen browser op de tablet, dan zet de app Microsoft Edge erbij.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Vink} disabled={!goed} onClick={() => close({ k: 'w', name: naam.trim(), link: adres })}>{t ? 'Opslaan' : 'Toevoegen'}</Btn></div></>);
}

function MapVenster({ t, los, naamVan, close }) {
  const [naam, setNaam] = useState(t?.name || ''); const [in_, setIn] = useState(t?.items || []);
  const heeft = new Set(in_.map(sleutel));
  return (<><h3>{t ? 'Map wijzigen' : 'Nieuwe map'}</h3>
    <Field label="Naam van de map" value={naam} onChange={setNaam} maxLength={60} placeholder="Bijvoorbeeld Kantoor" autoFocus />
    <label className="f">Wat zit erin</label>
    <div style={{ maxHeight: 320, overflow: 'auto' }}>{[...(t?.items || []), ...los].map((x) => <Check key={sleutel(x)} checked={heeft.has(sleutel(x))} onChange={(v) => setIn((l) => (v ? [...l, x] : l.filter((y) => sleutel(y) !== sleutel(x))))}>{naamVan(x)}</Check>)}</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn>{t && <Btn onClick={() => close({ weg: true })}>Map opheffen</Btn>}<Btn v="p" icon={Vink} disabled={!naam.trim() || !in_.length} onClick={() => close({ k: 'm', id: t?.id || `map-${Math.random().toString(36).slice(2, 10)}`, name: naam.trim(), items: in_ })}>{t ? 'Opslaan' : 'Maken'}</Btn></div></>);
}

function ToestelVenster({ close }) {
  const [pkg, setPkg] = useState(''); const [naam, setNaam] = useState('');
  const klaar = async () => { const r = await act('tablet.app', { link: pkg, name: naam, system: true }, { msg: 'App nakijken...' }); if (r) close(r); };
  return (<><h3>App die al op de tablet staat</h3>
    <Field label="Naam" value={naam} onChange={setNaam} placeholder="Zoals de medewerker hem kent" autoFocus />
    <Field label="Pakketnaam" value={pkg} onChange={setPkg} placeholder="com.sec.android.app.clockpackage" />
    <div className="hint">Alleen voor een app die de maker van de tablet heeft meegeleverd. De bekende apps van Samsung staan al in de lijst.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Plus} disabled={!pkg.trim() || !naam.trim()} onClick={klaar}>Toevoegen</Btn></div></>);
}

function EigenVenster({ url, close }) {
  const [bezig, setBezig] = useState(false); const [uit, setUit] = useState(null);
  const ophalen = async () => { setBezig(true); const r = await act('tablet.sync', {}, { nobusy: true }); setBezig(false); if (r) setUit(r); };
  return (<><h3>App die speciaal voor deze klant is gemaakt</h3>
    <div className="hint" style={{ marginTop: 0 }}>Zo&apos;n app staat niet in de gewone Google Play. Google laat hem alleen via het eigen venster van Intune toevoegen, dus dat ene stukje doe je daar. Daarna gaat alles weer hier.</div>
    <ol className="kio-stappen"><li>Open Intune en kies <b>Toevoegen</b> of <b>Maken</b>, met als soort <b>Beheerde Google Play-app</b>.</li><li>Kies links in het venster van Google <b>Persoonlijke apps</b> en upload het bestand (.apk).</li><li>Wacht een paar minuten, klik de app aan, kies <b>Selecteren</b> en daarna <b>Synchroniseren</b>.</li><li>Kom hier terug en klik op Ophalen uit Intune.</li></ol>
    {uit && <Msg kind={uit.nieuw.length ? 'ok' : 'info'}>{uit.nieuw.length ? `Gevonden: ${uit.nieuw.join(', ')}. ${uit.nieuw.length === 1 ? 'Hij staat' : 'Ze staan'} nu in de lijst.` : 'Er is nog niets nieuws. Google doet er soms een kwartier over. Probeer het straks opnieuw.'}</Msg>}
    <div className="foot"><Btn onClick={() => close(uit)}>Sluiten</Btn><Btn icon={ExternalLink} onClick={() => act('open.url', { url }, { nobusy: true })}>Intune openen</Btn><Btn v="p" icon={RefreshCw} disabled={bezig} onClick={ophalen}>{bezig ? 'Ophalen...' : 'Ophalen uit Intune'}</Btn></div></>);
}

// ---------------------------------------------------------------- apps en startscherm
function Apps({ d, s, setS, zet, klaarzetten, stand, bron, setBron, vb }) {
  const [q, setQ] = useState(''); const [winkel, setWinkel] = useState(null);   // null = niet gezocht
  const [sleep, setSleep] = useState(null); const [doel, setDoel] = useState(null);
  const vraag = useRef(0);
  useEffect(() => {
    const t = q.trim(); const nr = ++vraag.current;
    if (t.length < 3) { setWinkel(null); return undefined; }
    setWinkel({ bezig: true });
    const k = setTimeout(() => api('tablet.zoek', { q: t }, { quiet: true }).then((r) => nr === vraag.current && setWinkel(r)).catch((e) => nr === vraag.current && setWinkel({ fout: e.message })), 500);
    return () => clearTimeout(k);
  }, [q]);
  const gekozen = new Set(s.apps.map((a) => a.pkg));
  const perPkg = Object.fromEntries(s.apps.map((a) => [a.pkg, a]));
  const naamVan = (t) => (t.k === 'a' ? perPkg[t.pkg]?.name || t.pkg : t.name);
  const erbij = (a, nieuw) => {
    if (gekozen.has(a.pkg)) return;
    setS((v) => ({ ...v, apps: [...v.apps, { pkg: a.pkg, name: a.name, system: !!a.system, icon: a.icon }], tegels: [...v.tegels, { k: 'a', pkg: a.pkg }], ...(d.camera.includes(a.pkg) ? { camera: 'tegel' } : {}), ...(d.bestanden.includes(a.pkg) ? { bestanden: true } : {}) }));
    if (nieuw) klaarzetten(a);
  };
  const eraf = (p) => setS((v) => ({ ...v, apps: v.apps.filter((a) => a.pkg !== p), tegels: v.tegels.map((t) => (t.items ? { ...t, items: t.items.filter((i) => i.pkg !== p) } : t)).filter((t) => t.pkg !== p && (!t.items || t.items.length)),
    ...(d.camera.includes(p) ? { camera: 'apps' } : {}), ...(d.bestanden.includes(p) ? { bestanden: false } : {}) }));
  const wegTegel = (t) => (t.k === 'a' ? eraf(t.pkg) : setS((v) => ({ ...v, tegels: v.tegels.flatMap((x) => (sleutel(x) === sleutel(t) ? x.items || [] : [x.items ? { ...x, items: x.items.filter((i) => sleutel(i) !== sleutel(t)) } : x])).filter((x) => !x.items || x.items.length) })));
  const verplaats = (van, naar) => setS((v) => { const l = [...v.tegels]; const [x] = l.splice(van, 1); l.splice(naar, 0, x); return { ...v, tegels: l }; });
  const website = async (t) => {
    const r = await openModal((close) => <WebVenster t={t} close={close} />); if (!r) return;
    const ruil = (x) => (t && sleutel(x) === sleutel(t) ? r : x.items ? { ...x, items: x.items.map(ruil) } : x);
    const edge = !s.apps.some((a) => d.browsers.includes(a.pkg)) && { pkg: d.browsers[0], name: 'Microsoft Edge' };   // zonder browser opent een website niet
    setS((v) => ({ ...v, eigenVolgorde: true, tegels: t ? v.tegels.map(ruil) : [...v.tegels, r, ...(edge ? [{ k: 'a', pkg: edge.pkg }] : [])], ...(edge ? { apps: [...v.apps, { ...edge, system: false }] } : {}) }));
    if (edge && !bron.some((a) => a.pkg === edge.pkg)) klaarzetten(edge);
  };
  const map = async (t) => {
    const los = s.tegels.filter((x) => x.k !== 'm');
    const r = await openModal((close) => <MapVenster t={t} los={los} naamVan={naamVan} close={close} />); if (!r) return;
    if (r.weg) { wegTegel(t); return; }
    const erin = new Set(r.items.map(sleutel));
    setS((v) => {
      const eruit = (t?.items || []).filter((i) => !erin.has(sleutel(i)));
      const rest = v.tegels.filter((x) => !erin.has(sleutel(x)));
      return { ...v, eigenVolgorde: true, tegels: t ? [...rest.map((x) => (x.id === t.id && x.k === 'm' ? r : x)), ...eruit] : [...rest, r] };
    });
  };
  const toestel = async () => { const a = await openModal((close) => <ToestelVenster close={close} />); if (a) erbij(a); };
  const eigen = async () => { const r = await openModal((close) => <EigenVenster url={d.intuneUrl} close={close} />); if (r) setBron(r.apps); };

  const t = q.trim().toLowerCase();
  const past = (a) => `${a.name} ${a.pkg}`.toLowerCase().includes(t);
  const inIntune = new Set(bron.map((a) => a.pkg));
  const bekend = d.bekend.filter((a) => !inIntune.has(a.pkg));
  const groepen = [['Staat al in Intune bij deze klant', bron, false], ['Microsoft', bekend.filter((a) => a.groep === 'Microsoft'), true], ['Veelgebruikt', bekend.filter((a) => a.groep === 'Veelgebruikt'), true], ['Staat al op een Samsung-tablet', bekend.filter((a) => a.groep === 'Samsung'), false]];
  const perTreffer = Object.fromEntries((winkel?.apps || []).map((a) => [a.pkg, a]));   // icoon en maker uit Google Play ook bij bekende apps
  const regel = (b, nieuw) => { const a = { ...perTreffer[b.pkg], ...b }; return (<div key={a.pkg} className="tbm-app"><Icoon a={a} /><div><b>{a.name}</b><small>{a.soort === 'Website' || a.soort === 'Eigen app' ? a.soort : a.maker || a.pkg}</small></div>
    {gekozen.has(a.pkg) ? <Btn s icon={Vink} onClick={() => eraf(a.pkg)} title="Klik om weg te halen">Gekozen</Btn> : <Btn s icon={Plus} aria-label={`${a.name} toevoegen`} onClick={() => erbij(a, nieuw)}>Toevoegen</Btn>}</div>); };
  const gezien = new Set([...inIntune, ...bekend.filter(past).map((a) => a.pkg)]);
  const treffers = (winkel?.apps || []).filter((a) => !gezien.has(a.pkg));

  const vast = s.eigenVolgorde; const bijzonder = s.tegels.some((x) => x.k !== 'a');
  const tegels = vast ? s.tegels : [...s.tegels].sort((a, b) => naamVan(a).localeCompare(naamVan(b), 'nl'));
  const kol = Number(s.kolommen) || (s.scherm === 'portrait' ? 5 : 6);
  const regelTegel = (x, i, diep) => {
    const st = x.k === 'a' ? stand[x.pkg] : null;
    return (<div key={sleutel(x)} className={`tbm-app${diep ? ' tbm-map' : ''}${sleep === i && !diep ? ' sleep' : ''}${doel === i && !diep && sleep !== i ? ' doel' : ''}`} draggable={vast && !diep}
      onDragStart={diep ? undefined : () => setSleep(i)} onDragOver={diep || sleep === null ? undefined : (e) => { e.preventDefault(); setDoel(i); }} onDrop={diep ? undefined : (e) => { e.preventDefault(); if (sleep !== null && sleep !== i) verplaats(sleep, i); setSleep(null); setDoel(null); }} onDragEnd={() => { setSleep(null); setDoel(null); }}>
      {x.k === 'm' ? <span className="tbm-ic leeg"><FolderOpen size={18} /></span> : <Icoon a={perPkg[x.pkg]} web={x.k === 'w'} />}
      <div><b>{naamVan(x)}</b><small>{x.k === 'm' ? n(x.items.length, 'onderdeel', 'onderdelen') : x.k === 'w' ? x.link : x.pkg}</small>
        {st?.bezig && <small>Wordt klaargezet in Intune...</small>}{st?.ok && <small className="goed">Staat klaar in Intune</small>}{st?.fout && <small className="fout">{st.fout} <button type="button" className="lnk" onClick={() => klaarzetten(perPkg[x.pkg])}>Opnieuw proberen</button></small>}</div>
      <span className="tbm-knop">{vast && !diep && <><button type="button" aria-label={`${naamVan(x)} omhoog`} title="Omhoog" disabled={!i} onClick={() => verplaats(i, i - 1)}><ArrowUp size={15} /></button><button type="button" aria-label={`${naamVan(x)} omlaag`} title="Omlaag" disabled={i === tegels.length - 1} onClick={() => verplaats(i, i + 1)}><ArrowDown size={15} /></button></>}
        {x.k !== 'a' && <button type="button" aria-label={`${naamVan(x)} wijzigen`} title="Wijzigen" onClick={() => (x.k === 'm' ? map(x) : website(x))}><Pencil size={15} /></button>}
        <button type="button" aria-label={`${naamVan(x)} weghalen`} title={x.k === 'm' ? 'Map opheffen, de inhoud blijft' : 'Weghalen'} onClick={() => wegTegel(x)}><X size={15} /></button></span></div>);
  };
  return (<div className="tbm-apps">
    <div>
      <label className="f" style={{ marginTop: 0 }}>App toevoegen</label>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek in Google Play op naam, of plak een link..." />
      <div className="btns" style={{ marginTop: 8 }}><Btn s icon={Globe} onClick={() => website()}>Website</Btn><Btn s icon={Package} onClick={eigen}>Eigen app van de klant</Btn><Btn s icon={Smartphone} onClick={toestel}>Staat al op de tablet</Btn></div>
      <div className="tbm-bron">
        {groepen.map(([g, l, nieuw]) => { const r = l.filter(past); return r.length > 0 && [<b key={g}>{g}</b>, ...r.map((a) => regel(a, nieuw))]; })}
        {winkel && <b>Google Play</b>}
        {winkel?.bezig && <Loading text="Zoeken in Google Play..." />}
        {winkel?.fout && <Msg kind="warn">{winkel.fout}</Msg>}
        {treffers.map((a) => regel(a, true))}
        {winkel?.apps && !treffers.length && <div className="hint">{winkel.apps.length ? 'Alles wat Google Play vindt, staat hierboven al.' : 'Niets gevonden in Google Play. Probeer een andere naam of plak de link van de app.'}</div>}
      </div>
    </div>
    <div>
      <label className="f" style={{ marginTop: 0 }}>Dit ziet de medewerker ({tegels.length})</label>
      {tegels.length > 0 && <div className={`tbm-toestel${s.scherm === 'portrait' ? ' staand' : ''}`} style={{ gridTemplateColumns: `repeat(${kol}, minmax(0, 1fr))`, ...(vb ? { background: `center / cover url("${vb}")` } : {}) }} aria-hidden="true">{tegels.map((x) => <div key={sleutel(x)}>{x.k === 'm' ? <span className="map">{x.items.slice(0, 4).map((i) => <i key={sleutel(i)} />)}</span> : <Icoon a={perPkg[x.pkg]} web={x.k === 'w'} />}<small>{naamVan(x)}</small></div>)}</div>}
      <div className="btns"><Kies on={!vast} disabled={bijzonder} title={bijzonder ? 'Met een website of map is een eigen volgorde nodig' : undefined} onClick={() => zet({ eigenVolgorde: false })}>Op alfabet</Kies><Kies on={vast} onClick={() => setS((v) => ({ ...v, eigenVolgorde: true, tegels: v.eigenVolgorde ? v.tegels : tegels }))}>Eigen volgorde</Kies><Btn s icon={FolderPlus} disabled={!s.tegels.some((x) => x.k !== 'm')} onClick={() => map()}>Map maken</Btn></div>
      {vast && <div className="tab-velden" style={{ marginTop: 8 }}><Field label="Kolommen" type="number" min={1} max={12} value={s.kolommen ?? ''} onChange={(v) => zet({ kolommen: v })} placeholder="Vanzelf" /><Field label="Rijen" type="number" min={1} max={12} value={s.rijen ?? ''} onChange={(v) => zet({ rijen: v })} placeholder="Vanzelf" /></div>}
      {vast && Number(s.kolommen) * Number(s.rijen) > 0 && Number(s.kolommen) * Number(s.rijen) < tegels.length && <Msg kind="warn">Er passen {Number(s.kolommen) * Number(s.rijen)} tegels op één scherm en het zijn er {tegels.length}. Kies meer rijen of maak een map.</Msg>}
      {vast && <div className="hint">Sleep een regel, of gebruik de pijltjes.</div>}
      {tegels.map((x, i) => [regelTegel(x, i, false), ...(x.items || []).map((y) => regelTegel(y, -1, true))])}
      {!tegels.length && <div className="hint">Kies links minimaal één app.</div>}
    </div>
  </div>);
}

// ---------------------------------------------------------------- de overige instellingen van Microsoft
function Velden({ groep, s, zet, zonder = {} }) {
  const w = s.velden; const op = (v, x) => zet({ velden: { ...w, [v]: x } });
  const vink = (f) => ['mag', 'aan', 'lader'].includes(f.s);
  const zicht = groep.velden.filter((f) => !zonder[f.v] && (!f.als || w[f.als[0]] === f.als[1]));
  return [zicht.filter(vink), zicht.filter((f) => !vink(f))].map((l, i) => l.length > 0 && (<div key={i} className={`tbm-velden${i ? '' : ' vink'}`}>{l.map((f) => (<div key={f.v}>
    {vink(f) ? <Check checked={!!w[f.v]} onChange={(x) => op(f.v, x)}><b>{f.l}</b></Check>
      : f.s === 'keuze' ? <><label className="f" htmlFor={f.v}>{f.l}</label><select id={f.v} value={w[f.v]} onChange={(e) => op(f.v, e.target.value)}>{f.o.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}</select></>
        : <Field label={f.l} type={f.s === 'getal' ? 'number' : f.s === 'tijd' ? 'time' : 'text'} value={w[f.v]} onChange={(x) => op(f.v, x)} {...(f.s === 'getal' ? { min: f.van, max: f.tot, placeholder: 'Niet ingesteld' } : f.s === 'adres' ? { placeholder: 'https://...' } : {})} />}
    {f.u && <small>{f.u}</small>}</div>))}</div>));
}

function VoorWie({ set, doelen, setDoelen }) {
  const [groepen, setGroepen] = useState(null);
  useEffect(() => { api('groups.list', { fresh: false }, { quiet: true }).then((r) => setGroepen(r.groups.filter((g) => ['M365', 'Beveiliging', 'Dynamisch'].includes(g.type)))).catch(() => setGroepen([])); }, []);
  const voeg = (x) => setDoelen((l) => [...l.filter((y) => !(y.kind === x.kind && y.groupId === x.groupId)), x]);
  const [uitsluiten, setUitsluiten] = useState(false);
  return (<>
    <div className="hint">{set.eigen ? 'Tablets die met de QR-code van deze set worden ingeschreven, komen vanzelf in de eerste groep.' : 'Hier staat voor welke groepen het profiel geldt. De apps gaan vanzelf mee naar een groep die je toevoegt.'}</div>
    {doelen.map((a, i) => <div key={`${a.kind}${a.groupId}`} className="tbm-wie"><span>{a.kind === 'exclude' ? 'Behalve ' : ''}<b>{a.name}</b></span><Btn s icon={X} onClick={() => setDoelen((l) => l.filter((_, j) => j !== i))}>Weghalen</Btn></div>)}
    {!doelen.some((a) => a.kind !== 'exclude') && <Msg kind="warn">Kies minimaal één groep tablets. Zonder groep doet het profiel niets.</Msg>}
    <h4>Groep toevoegen</h4>
    <div className="btns" style={{ marginBottom: 8 }}><Kies on={!uitsluiten} onClick={() => setUitsluiten(false)}>Geldt voor</Kies><Kies on={uitsluiten} onClick={() => setUitsluiten(true)}>Geldt niet voor</Kies></div>
    {!groepen ? <Loading text="Groepen ophalen..." /> : <Picker items={groepen.map((g) => ({ v: g.id, l: g.name, s: g.type }))} placeholder="Zoek een groep..." height={220} onPick={(g) => voeg({ kind: uitsluiten ? 'exclude' : 'group', groupId: g.v, name: g.l })} />}
  </>);
}

// ---------------------------------------------------------------- wat er verandert, in gewone taal
const VAST = { wifi: 'Zelf een wifi-netwerk kiezen', zaklamp: 'Zaklamp', volume: 'Volume', bluetooth: 'Bluetooth', bestanden: 'Mijn bestanden', meldingen: 'Meldingen en statusbalk', info: 'Serienummer en modelnaam in het menu', vanzelf: 'Apps krijgen vanzelf rechten' };
function verschillen(oud, s, d, x) {
  const uit = []; const ja = (v) => (v ? 'aan' : 'uit');
  const was = new Set(oud.apps.map((a) => a.pkg)); const nu = new Set(s.apps.map((a) => a.pkg));
  const er = s.apps.filter((a) => !was.has(a.pkg)).map((a) => a.name); const af = oud.apps.filter((a) => !nu.has(a.pkg)).map((a) => a.name);
  if (er.length) uit.push(`Erbij: ${er.join(', ')}`);
  if (af.length) uit.push(`Weg: ${af.join(', ')}`);
  if (x.titel !== oud.titel) uit.push(`Nieuwe naam: ${x.titel}`);
  if (oud.eigenVolgorde !== s.eigenVolgorde) uit.push(s.eigenVolgorde ? 'Eigen volgorde op het startscherm' : 'Apps op alfabet');
  else if (s.eigenVolgorde && JSON.stringify(oud.tegels) !== JSON.stringify(s.tegels)) uit.push('Indeling van het startscherm');
  if (s.eigenVolgorde && JSON.stringify(oud.tegels.filter((t) => t.k !== 'a')) !== JSON.stringify(s.tegels.filter((t) => t.k !== 'a'))) uit.push('Websites en mappen');
  if (s.eigenVolgorde && (String(oud.kolommen || '') !== String(s.kolommen || '') || String(oud.rijen || '') !== String(s.rijen || ''))) uit.push('Kolommen en rijen');
  for (const [k, l] of Object.entries(VAST)) if (!!oud[k] !== !!s[k]) uit.push(`${l}: ${ja(s[k])}`);
  if (oud.camera !== s.camera) uit.push(`Camera: ${CAMERA[s.camera].toLowerCase()}`);
  if (oud.scherm !== s.scherm) uit.push(`Scherm: ${d.schermen.find((y) => y.v === s.scherm)?.l}`);
  if (oud.icoon !== s.icoon) uit.push(`Grootte van de apps: ${d.iconen.find((y) => y.v === s.icoon)?.l}`);
  if (s.exit) uit.push('Nieuwe beheercode');
  if (JSON.stringify(oud.slot) !== JSON.stringify(s.slot)) uit.push(oud.slot?.soort === s.slot.soort ? `Eisen aan de ${s.slot.soort === 'pin' ? 'pincode' : 'wachtwoorden'} (${slotTekst(s.slot)})` : `Openen: ${slotTekst(s.slot)}`);
  if (x.merken) uit.push(x.merken.length ? `Rechten vanzelf voor ${x.merken.join(' en ')}` : 'Merkprofiel voor de rechten weg');
  for (const v of Object.keys(x.beelden)) uit.push(`${BEELDEN[v]}: ${x.beelden[v].naam}`);
  if ((oud.ssids || []).join('\n') !== x.ssids) uit.push(x.ssids ? 'Alleen bepaalde wifi-netwerken' : 'Elk wifi-netwerk mag');
  if (x.net) uit.push(`Vast wifi-netwerk: ${x.net}`);
  if (x.netWeg) uit.push('Vast wifi-netwerk weg');
  for (const f of d.instellingen.flatMap((g) => g.velden)) {
    const [a, b] = [oud.velden[f.v], s.velden[f.v]];
    if (String(a) !== String(b) && !x.beelden[f.v]) uit.push(`${f.l}: ${f.s === 'mag' ? (b ? 'mag' : 'mag niet') : typeof b === 'boolean' ? ja(b) : f.s === 'keuze' ? f.o.find((o) => o.v === b)?.l : b === '' ? 'niet ingesteld' : b}`);
  }
  if (x.wie) uit.push('Voor welke tablets het geldt');
  return uit;
}

export default function TabletMaken({ d, set, terug, klaar }) {
  const start = useMemo(() => {
    const k = { ...NIEUW, velden: { ...d.standaard, appsAutoUpdatePolicy: 'wiFiOnly' }, ...set?.spec };
    if (!set) { const c = { pkg: d.camera[0], name: 'Camera', system: true }; k.apps = [c]; k.tegels = [{ k: 'a', pkg: c.pkg }]; }
    return { ...k, kolommen: k.kolommen || '', rijen: k.rijen || '', ssids: k.ssids || [], titel: set ? (set.eigen ? set.spec.name : set.name) : '' };
  }, []);   // alleen bij openen
  const [s, setS] = useState(start);
  const [titel, setTitel] = useState(start.titel);
  const [net, setNet] = useState({ ssid: '', wachtwoord: '', hidden: false }); const [netWeg, setNetWeg] = useState(false);
  const [ssids, setSsids] = useState(start.ssids.join('\n'));
  const [inschrijf, setInschrijf] = useState(''); const [dagen, setDagen] = useState('365');
  const beginDoelen = set?.toewijzing || []; const [doelen, setDoelen] = useState(beginDoelen);
  const [deel, setDeel] = useState(set ? 'apps' : 'naam');
  const [stand, setStand] = useState({}); const [bron, setBron] = useState(d.apps);
  const [beelden, setBeelden] = useState({});   // gekozen afbeeldingen, pas bij opslaan geplaatst
  const merkenWas = start.merken || []; const [merken, setMerken] = useState(merkenWas);
  const merkAnders = [...merkenWas].sort().join() !== [...merken].sort().join();
  const zet = (x) => setS((v) => ({ ...v, ...x }));
  const klaarzetten = async (a) => {   // meteen in Intune zetten: dan weet je direct of de app er bij deze klant op kan
    setStand((v) => ({ ...v, [a.pkg]: { bezig: true } }));
    try { await api('tablet.app.erbij', a, { quiet: true }); setStand((v) => ({ ...v, [a.pkg]: { ok: true } })); } catch (e) { setStand((v) => ({ ...v, [a.pkg]: { fout: e.message } })); }
  };
  const erbij = (pkg, name) => setS((v) => (v.apps.some((a) => a.pkg === pkg) ? v : { ...v, apps: [...v.apps, { pkg, name, system: true }], tegels: [...v.tegels, { k: 'a', pkg }] }));
  const eruit = (l) => setS((v) => ({ ...v, apps: v.apps.filter((a) => !l.includes(a.pkg)), tegels: v.tegels.map((t) => (t.items ? { ...t, items: t.items.filter((i) => !l.includes(i.pkg)) } : t)).filter((t) => !l.includes(t.pkg) && (!t.items || t.items.length)) }));
  const camera = (v) => { zet({ camera: v, ...(v === 'uit' ? { zaklamp: false } : {}) }); if (v !== 'tegel') eruit(d.camera); else if (!s.apps.some((a) => d.camera.includes(a.pkg))) erbij(d.camera[0], 'Camera'); };
  const bestanden = (v) => { zet({ bestanden: v }); if (!v) eruit(d.bestanden); else if (!s.apps.some((a) => d.bestanden.includes(a.pkg))) erbij(d.bestanden[0], 'Mijn bestanden'); };
  const wieAnders = JSON.stringify(beginDoelen.map((a) => `${a.kind}${a.groupId}`).sort()) !== JSON.stringify(doelen.map((a) => `${a.kind}${a.groupId}`).sort());
  const schoon = ssids.split('\n').map((x) => x.trim()).filter(Boolean).join('\n');
  const anders = set ? verschillen(start, s, d, { titel: titel.trim(), ssids: schoon, net: net.ssid.trim(), netWeg, wie: wieAnders, beelden, merken: merkAnders ? merken.map((k) => d.merken.find((m) => m.v === k)?.l) : null }) : [];
  const mislukt = s.apps.filter((a) => stand[a.pkg]?.fout);
  const nog = [!(set ? titel : s.name).trim() && 'een naam', !s.apps.length && 'een app', !s.slot && 'hoe de tablet open gaat', set && !doelen.some((a) => a.kind !== 'exclude') && 'een groep tablets'].filter(Boolean);
  const DELEN = [!set && ['naam', 'Naam', Pencil], ['apps', 'Apps en startscherm', LayoutGrid, s.tegels.length], ['mag', 'Wat de medewerker kan', Wifi], ['slot', 'Vergrendeling', Lock], ['scherm', 'Uiterlijk', TabletSmartphone], ['merk', 'Merk en rechten', Smartphone], ['veilig', 'Beveiliging', ShieldCheck], ['update', 'Bijwerken', RefreshCw], ['aanmelden', 'Aanmelden', LogIn], set && ['wie', 'Naam en tablets', Users]].filter(Boolean);
  const volgende = DELEN[DELEN.findIndex(([k]) => k === deel) + 1];
  const groep = (k) => d.instellingen.find((g) => g.key === k);
  const weg = async () => { if ((!anders.length && set) || (!set && !s.name.trim() && s.apps.length < 2) || await ask('Teruggaan zonder op te slaan? Je wijzigingen gaan verloren.', 'Teruggaan')) terug(); };
  const uitrollen = async () => {
    if (mislukt.length && !await ask(`${mislukt.map((a) => a.name).join(', ')} ${mislukt.length === 1 ? 'kon' : 'konden'} nog niet in Intune worden gezet. De app probeert het tijdens het opslaan opnieuw. Lukt het dan weer niet, dan verandert er niets op de tablets.\n\nDoorgaan?`, 'Doorgaan')) return;
    const geen = [!s.wifi && 'zelf een wifi-netwerk kiezen', !s.zaklamp && 'de zaklamp aanzetten', !s.volume && 'het volume wijzigen'].filter(Boolean);
    const let_ = geen.length ? `Let op: medewerkers kunnen op deze tablets niet ${geen.join(', niet ')}.` : '';
    const goed = set ? await openModal((close) => (<><h3>{`'${titel.trim()}' bijwerken`}</h3><div>Dit verandert op {n(set.tablets.length, 'tablet', 'tablets')}:</div><ul className="tbm-wijz">{anders.map((x) => <li key={x}>{x}</li>)}</ul>
      <div className="hint">De rest van het profiel blijft precies zoals het is. Tablets nemen het over zodra ze verbinding hebben, meestal binnen een paar uur; opnieuw opstarten gaat sneller.</div>{let_ && <Msg kind="warn">{let_}</Msg>}
      <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" icon={Save} onClick={() => close(true)}>Bijwerken</Btn></div></>))
      : await ask([`De set '${s.name.trim()}' maken? De app maakt een inschrijfprofiel met QR-code, een groep en het kioskprofiel, en zet de apps klaar. Bestaande tablets veranderen hierdoor niet.`, let_].filter(Boolean).join('\n\n'), 'Maken');
    if (!goed) return;
    const velden = { ...s.velden };
    for (const [v, x] of Object.entries(beelden)) {   // eerst de afbeelding op een adres dat de tablet kan openen
      const r = await act('tablet.beeld.zet', { images: x.images }, { msg: 'Afbeelding klaarzetten bij de klant...' });
      if (!r) return;
      velden[v] = r.url;
    }
    if (Object.keys(beelden).length) { zet({ velden }); setBeelden({}); }
    const spec = { ...s, velden, merken: !set || merkAnders ? merken : null, apps: s.apps.map(({ icon, ...a }) => a), titel: set && titel.trim() !== start.titel ? titel.trim() : '', ssids: schoon.split('\n'), netwerk: net.ssid.trim() ? net : null, netwerkWeg: netWeg };
    const k = await act('tablet.zet', { id: set?.id || '', inschrijf, dagen: Number(dagen), spec, ...(wieAnders ? { doelen: doelen.map(({ kind, groupId }) => ({ kind, groupId })) } : {}) }, { msg: 'Starten...' });
    if (!k) return;
    const r = await toonKlus(k, { kolommen: [['tekst', 'Uitkomst']] });
    if (!r || !r.fout) klaar(); else toast('Er ging iets mis. Je keuzes staan hier nog; pas ze aan en probeer het opnieuw.', 'e');
  };
  const Recht = (k, I, l, tekst, op) => <div className="tab-recht"><I size={19} /><div><Check checked={!!s[k]} disabled={k === 'zaklamp' && s.camera === 'uit'} onChange={op || ((v) => zet({ [k]: v }))}><b>{l}</b></Check><small>{tekst}</small></div></div>;
  return (<div className="kio-maak tbm">
    <div className="tbm-kop"><Btn icon={ArrowLeft} onClick={weg}>Terug</Btn><h2>{set ? `'${start.titel}' aanpassen` : 'Nieuwe set tablets'}</h2></div>
    <SubNav items={DELEN} value={deel} onChange={setDeel} />
    {deel === 'naam' && <section className="kio-deel tbm-deel"><h3>Naam</h3>
      <Field label="Naam" value={s.name} onChange={(v) => zet({ name: v })} placeholder="Bijvoorbeeld Zorgtablets" maxLength={40} />
      <div className="tab-velden">
        <div><label className="f" htmlFor="tab-ins">Inschrijven met</label><select id="tab-ins" value={inschrijf} onChange={(e) => setInschrijf(e.target.value)}><option value="">Nieuwe QR-code voor deze set</option>{d.profielen.filter((p) => p.vrij).map((p) => <option key={p.id} value={p.id}>{p.name} ({n(p.devices, 'tablet', 'tablets')})</option>)}</select></div>
        {!inschrijf && <div><label className="f" htmlFor="tab-dag">QR-code geldig</label><select id="tab-dag" value={dagen} onChange={(e) => setDagen(e.target.value)}><option value="30">30 dagen</option><option value="90">90 dagen</option><option value="365">1 jaar</option><option value="1825">5 jaar</option></select></div>}
      </div>
      {inschrijf && <Msg kind="warn">Alle tablets die al met dit profiel zijn ingeschreven, krijgen deze set.</Msg>}</section>}
    {deel === 'apps' && <section className="kio-deel tbm-deel"><Apps {...{ d, s, setS, zet, klaarzetten, stand, bron, setBron }} vb={beelden.kioskModeWallpaperUrl?.vb} /></section>}
    {deel === 'mag' && <section className="kio-deel tbm-deel"><h3>Wat de medewerker kan</h3>
      <div className="tab-rechten">
        {Recht('wifi', Wifi, 'Zelf een wifi-netwerk kiezen', 'Nodig zodra de tablet ergens anders wordt gebruikt.')}
        {Recht('zaklamp', Flashlight, 'Zaklamp', 'Aan en uit in het menu van het startscherm.')}
        {Recht('volume', Volume2, 'Volume', 'Geluid harder en zachter.')}
        {Recht('bluetooth', Bluetooth, 'Bluetooth', 'Zelf een koptelefoon, scanner of toetsenbord koppelen.')}
        {Recht('bestanden', FolderOpen, 'Mijn bestanden', 'Bestanden op de tablet openen. De app komt op het startscherm.', bestanden)}
        <div className="tab-recht"><Camera size={19} /><div><label className="f" htmlFor="tab-cam" style={{ marginTop: 0 }}>Camera</label><select id="tab-cam" value={s.camera} onChange={(e) => camera(e.target.value)}>{Object.entries(CAMERA).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <small>{s.camera === 'uit' ? 'De zaklamp werkt dan ook niet: die gebruikt de flitser van de camera.' : 'Scannen en foto\'s in andere apps blijft werken.'}</small></div></div>
      </div>
      <div style={{ marginTop: 12 }}><Check checked={s.meldingen} onChange={(v) => zet({ meldingen: v })}>Meldingen en statusbalk tonen (op Android 10 nodig om met wifi te verbinden)</Check>
        <Check checked={s.info} onChange={(v) => zet({ info: v })}>Serienummer en modelnaam te zien in het menu</Check>
        <Check checked={s.vanzelf} onChange={(v) => zet({ vanzelf: v })}>Apps krijgen vanzelf de rechten die ze nodig hebben</Check></div>
      <div className="hint">Vanaf Android 12 vraagt de tablet zelf nog om de camera, de microfoon en de locatie. De medewerker kiest dan Toestaan. Camera en Mijn bestanden zijn de apps van Samsung; zoek bij een ander merk bij Apps naar Files van Google.</div>
      {s.wifi && <><h4>Alleen bepaalde wifi-netwerken toestaan</h4>
        <label className="f" htmlFor="tab-ssid">Namen van de netwerken, één per regel</label><textarea id="tab-ssid" rows={3} value={ssids} onChange={(e) => setSsids(e.target.value)} placeholder="Leeg = elk netwerk mag" />
        <div className="hint">Schrijf de naam precies zoals hij is, met hoofdletters. Thuis of bij een klant verbinden kan dan niet meer.</div></>}
      <h4>Vast wifi-netwerk</h4>
      {set?.netwerken.length > 0 && <div className="tbm-wie"><span>Nu ingesteld: <b>{set.netwerken.join(', ')}</b></span>{set.eigen && <Check checked={netWeg} disabled={!!net.ssid.trim()} onChange={setNetWeg}>Weghalen</Check>}</div>}
      <div className="tab-velden"><Field label={set?.netwerken.length ? 'Vervangen door' : 'Naam van het netwerk'} value={net.ssid} onChange={(v) => { setNet({ ...net, ssid: v }); setNetWeg(false); }} placeholder="Leeg = geen wijziging" maxLength={32} />
        <Field label="Wachtwoord" type="password" autoComplete="new-password" value={net.wachtwoord} onChange={(v) => setNet({ ...net, wachtwoord: v })} /></div>
      {net.ssid && <Check checked={net.hidden} onChange={(v) => setNet({ ...net, hidden: v })}>Dit is een verborgen netwerk</Check>}
      <div className="hint">De tablet verbindt hier vanzelf mee. Andere netwerken kiezen blijft gewoon mogelijk.</div></section>}
    {deel === 'slot' && <section className="kio-deel tbm-deel"><Vergrendeling d={d.slot} s={s.slot} was={set ? start.slot : null} zet={zet} />{groep('slot') && <><h4>Scherm</h4><Velden groep={groep('slot')} s={s} zet={zet} /></>}</section>}
    {deel === 'merk' && <section className="kio-deel tbm-deel"><Merken d={d.merken} set={set} merken={merken} zet={setMerken} /></section>}
    {deel === 'scherm' && <section className="kio-deel tbm-deel"><h3>Uiterlijk en gedrag</h3>
      <div className="tab-velden">
        <div><label className="f" htmlFor="tab-sch">Scherm</label><select id="tab-sch" value={s.scherm} onChange={(e) => zet({ scherm: e.target.value })}>{d.schermen.map((x) => <option key={x.v} value={x.v}>{x.l}</option>)}</select></div>
        <div><label className="f" htmlFor="tab-ico">Grootte van de apps</label><select id="tab-ico" value={s.icoon} onChange={(e) => zet({ icoon: e.target.value })}>{d.iconen.map((x) => <option key={x.v} value={x.v}>{x.l}</option>)}</select></div>
        <Field label="Beheercode om de kiosk te verlaten" value={s.exit} onChange={(v) => zet({ exit: v.replace(/\D/g, '').slice(0, 6) })} inputMode="numeric" placeholder={s.exitSet ? 'Ingesteld, leeg laten = zo houden' : '4 tot 6 cijfers, mag leeg'} />
      </div>
      <div className="hint">Op grote tablets met Android 16 of nieuwer bepaalt de tablet zelf of het scherm meedraait.</div>
      <h4>Afbeeldingen</h4>
      <div className="tbm-beelden">{Object.keys(BEELDEN).filter((v) => v === 'kioskModeWallpaperUrl' || s.velden.kioskModeScreenSaverConfigurationEnabled !== false).map((v) => <Beeld key={v} v={v} scherm={s.scherm} url={s.velden[v] || ''} nieuw={beelden[v]} setNieuw={(x) => setBeelden((l) => { const { [v]: _, ...rest } = l; return x ? { ...rest, [v]: x } : rest; })} setUrl={(x) => setS((l) => ({ ...l, velden: { ...l.velden, [v]: x } }))} />)}</div>
      <div className="hint">De app zet de afbeelding op een adres van Microsoft dat bij deze klant hoort; de tablet haalt hem daar op. Iedereen met dat adres kan hem zien, dus gebruik geen vertrouwelijke afbeelding.</div>
      <h4>Gedrag</h4><Velden groep={groep('scherm')} s={s} zet={zet} zonder={BEELDEN} /></section>}
    {deel === 'veilig' && <section className="kio-deel tbm-deel"><h3>{groep('veilig').titel}</h3><div className="hint">Aangevinkt betekent: dit mag op de tablet.</div><Velden groep={groep('veilig')} s={s} zet={zet} /></section>}
    {deel === 'update' && <section className="kio-deel tbm-deel"><h3>Bijwerken</h3><Velden groep={groep('update')} s={s} zet={zet} /></section>}
    {deel === 'aanmelden' && <section className="kio-deel tbm-deel"><h3>Aanmelden op de tablet</h3><Velden groep={groep('aanmelden')} s={s} zet={zet} /></section>}
    {deel === 'wie' && <section className="kio-deel tbm-deel"><h3>Naam en tablets</h3><Field label="Naam" value={titel} onChange={setTitel} maxLength={120} /><h4>Voor welke tablets</h4><VoorWie set={set} doelen={doelen} setDoelen={setDoelen} /></section>}
    <div className="kio-voet" style={{ maxWidth: 'none' }}><span>{nog.length ? `Kies nog ${nog.join(' en ')}.` : set ? (anders.length ? n(anders.length, 'wijziging', 'wijzigingen') : 'Nog niets gewijzigd') : n(s.tegels.length, 'tegel', 'tegels')}</span>
      <div className="btns">{!set && volgende && <Btn icon={ArrowRight} onClick={() => setDeel(volgende[0])}>{`Verder naar ${volgende[1].toLowerCase()}`}</Btn>}<Btn v="p" icon={Save} disabled={nog.length > 0 || (!!set && !anders.length)} onClick={uitrollen}>{set ? 'Opslaan' : 'Maken'}</Btn></div></div>
  </div>);
}
