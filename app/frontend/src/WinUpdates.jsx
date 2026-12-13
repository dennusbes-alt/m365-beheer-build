// Bewaking > Windows-updates: alle Windows-computers van alle klanten in één schema (zoeken, filteren, sorteren), een beveiligingsupdate
// forceren, Windows 10 naar 11 inplannen en de voortgang volgen. Intune of Datto RMM: de server kiest per computer (h_winupdates, h_win11).
// Patchbeheer van Datto RMM is leidend (h_wupatch): kolom 'Beheerd door'; forceren kan daar alleen met een bewuste keuze (spoed) en via Datto.
// Toepassen gaat altijd via één venster dat eerst bij de klanten controleert of het kan; er verandert niets voordat je bevestigt.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Building2, CalendarClock, CheckCircle2, ChevronDown, ChevronRight, Clock, Copy, Download, ListChecks, MonitorUp, RefreshCw, RotateCcw, Search, ShieldAlert,
  ShieldOff, Undo2, Zap } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, csv, Loading, norm, SearchBox, SubNav } from './ui.jsx';
import { BulkBalk, Hero, Kpi } from './Rijk.jsx';
import PatchKlanten from './WinBeheer.jsx';
import KlantFilter, { GEEN, past as pastKlant } from './KlantFilter.jsx';

const STAND = { ok: ['Bijgewerkt', 'g'], plan: ['Komt vanzelf', 'b'], behind: ['Loopt achter', 'r'], reboot: ['Herstart nodig', 'o'], old: ['Windows te oud', 'r'], unknown: ['Onbekend', 'mu'] };
const ELIG = { ja: ['Geschikt', 'g'], nee: ['Niet geschikt', 'r'], onbekend: ['Nog controleren', 'o'] };
const RONDE = { klaar: ['Klaar', 'g'], bezig: ['Bezig', 'b'], gepland: ['Gepland', 'b'], herstart: ['Wacht op herstart', 'o'], weg: ['Lang niet online', 'mu'], fout: ['Niet gelukt', 'r'] };
const ROUTE = { intune: 'Intune', datto: 'Datto RMM' };
const BEHEER = { datto: ['Datto-patchbeheer', 'g'], intune: ['Intune', 'b'], lokaal: ['Ingesteld door Justdata', 'g'], geen: ['Geen patchbeheer', 'r'], onbekend: ['Niet te bepalen', 'mu'], prive: ['Privéapparaat', 'mu'] };
const BVOLG = { geen: 0, onbekend: 1, intune: 2, datto: 3, lokaal: 3, prive: 4 };
const VOLG = { behind: 0, reboot: 1, old: 2, plan: 2.5, unknown: 3, ok: 4, nee: 2, onbekend: 1, ja: 0 };
const gezien = (d) => (d.online || d.days === 0 ? 'vandaag' : d.days == null ? 'onbekend' : d.days === 1 ? 'gisteren' : `${d.days} dagen geleden`);
const kortV = (v) => String(v || '').replace(', version ', ' ');
const dagNl = (s) => (s ? s.split('-').reverse().join('-') : '');
const PER = 250;

// ---------- schema: één tabel met sorteren per kolom; kolommen: {k, l, w (sorteerwaarde), c (cel), r} ----------
function Schema({ kolommen, rijen, sorteer, kies, gekozen, onRij, leeg, sleutel = (x) => x.id }) {
  const [s, setS] = useState(sorteer);
  const [max, setMax] = useState(PER);
  const alles = useRef(null);
  const op = useMemo(() => {
    const k = kolommen.find((x) => x.k === s[0]);
    if (!k) return rijen;
    const v = (x) => { const y = k.w(x); return typeof y === 'string' ? y.toLowerCase() : y ?? Infinity; };
    return [...rijen].sort((a, b) => { const x = v(a); const y = v(b); const n = typeof x === 'string' && typeof y === 'string' ? x.localeCompare(y, 'nl', { numeric: true }) : x < y ? -1 : x > y ? 1 : 0; return n * s[1]; });
  }, [rijen, s]); // eslint-disable-line react-hooks/exhaustive-deps
  const aan = kies ? rijen.filter((x) => gekozen.has(sleutel(x))).length : 0;
  useEffect(() => { if (alles.current) alles.current.indeterminate = aan > 0 && aan < rijen.length; }, [aan, rijen.length]);
  const klik = (k) => setS(([o, r]) => (o === k ? [k, -r] : [k, 1]));
  return (
    <div className="wu-kader">
      <table className={`vastkop${kies ? '' : ' zonder'}`}>
        <thead><tr>
          {kies && <th><input ref={alles} type="checkbox" aria-label="Alle zichtbare computers selecteren" title={`Alle ${rijen.length} gefilterde regels selecteren`} checked={!!rijen.length && aan === rijen.length}
            onChange={(e) => kies(rijen.map(sleutel), e.target.checked)} /></th>}
          {kolommen.map((k) => (
            <th key={k.k} className={k.r ? 'r' : ''} aria-sort={s[0] === k.k ? (s[1] > 0 ? 'ascending' : 'descending') : undefined}>
              <button type="button" onClick={() => klik(k.k)} title={`Sorteren op ${k.l.toLowerCase()}`}>{k.l}{s[0] !== k.k ? <ArrowUpDown size={12} opacity=".4" /> : s[1] > 0 ? <ArrowUp size={13} /> : <ArrowDown size={13} />}</button>
            </th>))}
        </tr></thead>
        <tbody>
          {op.slice(0, max).map((x) => { const id = sleutel(x); const on = kies && gekozen.has(id); return (
            <tr key={id} className={`${on ? 'on' : ''}${kies || onRij ? ' klik' : ''}`} onClick={() => (onRij ? onRij(x) : kies && kies([id], !on))}>
              {kies && <td><input type="checkbox" checked={on} aria-label={`${x.name} selecteren`} onClick={(e) => e.stopPropagation()} onChange={(e) => kies([id], e.target.checked)} /></td>}
              {kolommen.map((k) => <td key={k.k} className={k.r ? 'r' : ''}>{k.c(x)}</td>)}
            </tr>); })}
        </tbody>
      </table>
      {!rijen.length && <div className="wu-leeg">{leeg}</div>}
      {op.length > max && <div className="wu-leeg"><Btn s onClick={() => setMax(max + PER)}>Nog {Math.min(PER, op.length - max)} tonen ({max} van {op.length})</Btn></div>}
    </div>);
}

const Keuze = ({ value, onChange, alles, opties, label }) => (
  <select value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} title={label}>
    <option value="">{alles}</option>{opties.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
  </select>);

// ---------- toepassen: eerst controleren, dan instellen en bevestigen ----------
function Toepassen({ soort, ids, d, close }) {
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  const [dagen, setDagen] = useState(1);
  const [versie, setVersie] = useState(d.versions[0]);
  const [wanneer, setWanneer] = useState('datum');
  const [dag, setDag] = useState(() => { const x = new Date(Date.now() + 864e5); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; });
  const [tijd, setTijd] = useState('18:00');
  const [bezig, setBezig] = useState(false);
  const kijk = () => { setV(null); setFout(''); api('wu.vooraf', { devices: ids, kind: soort, release: d.release?.release || '' }, { quiet: true }).then(setV).catch((e) => setFout(e.message)); };
  useEffect(kijk, []); // eslint-disable-line react-hooks/exhaustive-deps
  const [spoed, setSpoed] = useState(false);
  const wel = [...(v?.ok || []), ...(spoed ? v?.policy || [] : [])];
  const n = wel.length;
  const klanten = new Set(wel.map((x) => x.org)).size;
  const via = (k) => wel.filter((x) => x.via === k).length;
  const start = soort === 'w11' && wanneer === 'datum' ? `${dag}T${tijd}` : '';
  const verleden = !!start && !(new Date(start) > new Date());
  const doe = async () => {
    setBezig(true);
    const dev = wel.map((x) => x.id);
    const r = soort === 'update' ? await act('wu.forceer', { devices: dev, release: d.release?.release || '', days: dagen, policy: spoed })
      : soort === 'w11' ? await act('wu.w11.plan', { devices: dev, version: versie, start }) : await act('wu.w11.controle', { devices: dev });
    setBezig(false);
    if (r) close(r);
  };
  const titel = { update: 'Update forceren', w11: 'Upgrade naar Windows 11 inplannen', w11check: 'Controleren op Windows 11' }[soort];
  return (
    <>
      <h3>{titel}</h3>
      {fout ? <Msg kind="err">{fout}</Msg> : !v ? <Loading text={`Vooraf controleren bij de klanten (${ids.length} computers). Er verandert nog niets...`} /> : (
        <>
          <Msg kind={n ? 'ok' : 'warn'}>{n ? <span><b>{n} computer{n === 1 ? '' : 's'} bij {klanten} klant{klanten === 1 ? '' : 'en'}</b> gecontroleerd en klaar om te starten{via('intune') && via('datto') ? ` (${via('intune')} via Intune, ${via('datto')} via Datto RMM)` : via('intune') ? ' via Intune' : ' via Datto RMM'}.</span> : v.policy?.length ? 'De gekozen computers worden al bijgewerkt door Datto-patchbeheer. Je hoeft niets te doen, tenzij het haast heeft.' : 'Geen van de gekozen computers kan nu worden meegenomen.'}</Msg>
          {n > 0 && (
            <div className="wu-lijst">{wel.map((x) => <div key={x.id}><b>{x.name}</b> · {x.org} · {ROUTE[x.via]}{x.note && <small>{x.note}</small>}</div>)}</div>)}
          {v.policy?.length > 0 && (
            <div className="wu-beleid">
              <b>{v.policy.length} computer{v.policy.length === 1 ? ' wordt' : 's worden'} bijgewerkt door Datto-patchbeheer</b>
              <div>Datto installeert de updates op het eigen patchmoment. Alleen bij haast zet je ze hier nu door. Dat gaat via Datto en ook updates die in het beleid zijn uitgesteld of niet goedgekeurd, worden dan geïnstalleerd.</div>
              <details><summary>Welke computers en welk beleid?</summary><div className="wu-lijst">{v.policy.map((x) => <div key={x.id}><b>{x.name}</b> · {x.org}{x.note && <small>{x.note}</small>}</div>)}</div></details>
              <label className="chk"><input type="checkbox" checked={spoed} onChange={(e) => setSpoed(e.target.checked)} /><span>Het heeft haast: ook deze {v.policy.length === 1 ? 'computer' : `${v.policy.length} computers`} nu bijwerken</span></label>
            </div>)}
          {v.not.length > 0 && (
            <details className="wu-over" open={!n && !v.policy?.length}>
              <summary>{v.not.length} computer{v.not.length === 1 ? ' wordt' : 's worden'} overgeslagen (bekijk waarom)</summary>
              <div className="wu-lijst">{v.not.map((x) => <div key={x.id}><b>{x.name}</b> · {x.org}<small>{x.why}</small></div>)}</div>
            </details>)}
          {(v.warn || []).map((x) => <Msg key={x.org} kind="warn"><span><b>{x.org}:</b> {x.text}</span></Msg>)}
          {n > 0 && soort === 'update' && (
            <>
              <label className="f">Update</label>
              <div>{d.release?.name || 'Nieuwste beveiligingsupdates'}{d.release?.kb?.length ? ` (${d.release.kb.join(', ')})` : ''}</div>
              <label className="f">Wanneer moet de computer opnieuw gestart zijn?</label>
              <div className="wu-kies">
                {[[0, 'Meteen'], [1, 'Binnen 1 dag'], [2, 'Binnen 2 dagen']].map(([k, l]) => <label key={k} className="chk"><input type="radio" name="wudagen" checked={dagen === k} onChange={() => setDagen(k)} /><span>{l}</span></label>)}
              </div>
              <div className="hint">{dagen === 0 ? 'Let op: de gebruiker krijgt maar kort de tijd om werk op te slaan (via Datto 15 minuten).' : 'De gebruiker krijgt een melding en kan zelf eerder herstarten. Daarna gebeurt het vanzelf.'}</div>
            </>)}
          {n > 0 && soort === 'w11' && (
            <>
              <label className="f">Naar welke versie?</label>
              <div className="wu-kies"><select value={versie} onChange={(e) => setVersie(e.target.value)}>{d.versions.map((x) => <option key={x} value={x}>{kortV(x)}</option>)}</select></div>
              <label className="f">Wanneer?</label>
              <div className="wu-kies">
                <label className="chk"><input type="radio" name="wuw" checked={wanneer === 'datum'} onChange={() => setWanneer('datum')} /><span>Op datum</span></label>
                <input type="date" value={dag} disabled={wanneer !== 'datum'} onChange={(e) => setDag(e.target.value)} aria-label="Datum" />
                <input type="time" value={tijd} disabled={wanneer !== 'datum'} onChange={(e) => setTijd(e.target.value)} aria-label="Tijd" />
                <label className="chk"><input type="radio" name="wuw" checked={wanneer === 'direct'} onChange={() => setWanneer('direct')} /><span>Zo snel mogelijk</span></label>
              </div>
              {verleden && <div className="hint" style={{ color: 'var(--rd)' }}>Kies een moment in de toekomst.</div>}
              <div className="hint">{via('intune') > 0 && 'Via Intune wordt de upgrade vanaf dit moment aangeboden; de computer installeert hem zodra hij aan staat. '}{via('datto') > 0 && 'Via Datto begint de computer op dit tijdstip, of zodra hij daarna aan staat, en herstart hij uiterlijk 24 uur na het installeren. '}Programma's en bestanden blijven staan.</div>
            </>)}
          {n > 0 && soort === 'w11check' && <div className="hint">De controle kijkt naar processor, geheugen, schijf, TPM en Secure Boot. Er verandert niets op de computer en de gebruiker merkt er niets van.</div>}
        </>)}
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>
        {fout && <button type="button" className="btn p" onClick={kijk}>Opnieuw controleren</button>}
        {v && n > 0 && <button type="button" className="btn p" disabled={bezig || verleden} onClick={doe}>{bezig ? 'Starten...' : soort === 'update' ? `Forceren op ${n} computer${n === 1 ? '' : 's'}` : soort === 'w11' ? `Inplannen voor ${n} computer${n === 1 ? '' : 's'}` : `${n} computer${n === 1 ? '' : 's'} controleren`}</button>}
      </div>
    </>);
}

// ---------- wie regelt de updates van deze computer? ----------
function Updates({ titel, rij, leeg }) {
  return (
    <>
      <label className="f">{titel}{rij.length ? ` (${rij.length})` : ''}</label>
      {rij.length ? <div className="wu-lijst">{rij.map((p, i) => <div key={i}>{p.title}<small>{[p.cat.join(', '), p.date && `uitgebracht ${dagNl(p.date)}`].filter(Boolean).join(' · ')}</small></div>)}</div> : <div className="hint">{leeg}</div>}
    </>);
}
function Beheer({ x, close }) {
  const [p, setP] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { let aan = true; api('wu.patch', { id: x.id }, { quiet: true }).then((r) => aan && setP(r)).catch((e) => aan && setFout(e.message)); return () => { aan = false; }; }, [x.id]);
  const b = p?.beheer || x.beheer;
  return (
    <>
      <h3>{x.name}: wie regelt de updates?</h3>
      <div><Chip k={BEHEER[b][1]}>{BEHEER[b][0]}</Chip> {x.org}</div>
      <div style={{ marginTop: 8 }}>{p?.beheerWhy || x.beheerWhy}</div>
      {b === 'geen' && <Msg kind="warn">Dit los je op bij het tabblad Patchbeheer per klant. Tot die tijd kun je de update hier forceren als de kolom Forceren dat aangeeft.</Msg>}
      {fout && <Msg kind="err">{fout}</Msg>}
      {!p && !fout && <Loading text="Gegevens uit Datto ophalen..." />}
      {p?.datto && <>
        {p.error && <Msg kind="warn">Niet alles is te lezen: {p.error}</Msg>}
        <label className="f">Patchbeleid in Datto</label>
        {p.policies.length ? <div className="wu-lijst">{p.policies.map((y, i) => <div key={i}><b>{y.name}</b>{!y.on && ' (uitgeschakeld)'}<small>{[y.audit ? 'controleert alleen, installeert niets' : y.past ? `${y.when}; voorbij, installeert niets meer` : y.when || 'schema staat in Datto', !y.audit && (y.reboot ? 'herstart automatisch' : 'geen gedwongen herstart')].filter(Boolean).join(' · ')}</small></div>)}</div>
          : <div className="hint">{p.error ? 'Niet te lezen.' : 'Geen beleid gevonden.'}</div>}
        <Updates titel="Staan klaar voor het volgende patchmoment" rij={p.pending} leeg={p.error ? 'Niet te lezen.' : 'Geen.'} />
        <Updates titel="Niet goedgekeurd in het beleid" rij={p.denied} leeg={p.error ? 'Niet te lezen.' : 'Geen.'} />
        <div className="hint">Goedkeuren en het schema wijzigen doe je in Datto RMM; dat kan niet vanuit deze app.</div>
      </>}
      <div className="foot"><button type="button" className="btn p" onClick={() => close(null)}>Sluiten</button></div>
    </>);
}

function DattoKlaarzetten({ d, opnieuw }) {
  const [bezig, setBezig] = useState(false);
  const mis = [['update', 'Windows-update forceren', d.componentMissing, [['RebootHours', '24']]], ['w11', 'Windows 11-upgrade', d.component11Missing, [['Mode', 'controle'], ['Version', '25H2'], ['StartAt', 'direct']]],
    ['beheer', 'Windows-updatebeheer', d.componentBeheerMissing, [['Mode', 'aan'], ['Settings', '3;3;2;8;18;ja;nee']]]].filter((x) => x[2]);
  const tonen = d.may && d.datto && mis.length > 0;
  const kijk = async (stil) => {
    setBezig(true);
    try {
      const r = await api('wu.componenten', {}, { quiet: true });
      if (!r.update && !r.w11 && !r.beheer) toast('Alle componenten staan klaar in Datto RMM.', 'g'); else if (!stil) toast('Nog niet compleet: zie de melding.', 'e');
      await opnieuw();
    } catch (e) { if (!stil) toast(e.message, 'e'); }
    setBezig(false);
  };
  useEffect(() => {   // terug uit Datto: meteen opnieuw kijken
    if (!tonen) return undefined;
    let laatst = Date.now();
    const f = () => { if (Date.now() - laatst > 15000) { laatst = Date.now(); kijk(true); } };
    window.addEventListener('focus', f);
    return () => window.removeEventListener('focus', f);
  }, [tonen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!tonen) return null;
  const kopieer = async (which) => { const r = await act('wu.script', { which }); if (r) navigator.clipboard.writeText(r.text).then(() => toast('Script gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e')); };
  return (
    <Msg kind="warn">
      <div>
        <b>Eenmalig klaarzetten in Datto RMM</b> (Automation &gt; Components &gt; Create Component &gt; Scripts &gt; PowerShell). Zonder dit werkt alleen Intune, en kun je klanten zonder Intune niet instellen.
        {mis.map(([k, naam, wat, va]) => (
          <div key={k} style={{ marginTop: 8 }}>
            <b>{naam}</b>: {wat} Plak het script, zet de timeout op 10800 seconden en voeg onder Variables deze {va.length === 1 ? 'variabele' : 'variabelen'} toe:
            <table className="wub-vars"><thead><tr><th>Name</th><th>Type</th><th>Default value</th></tr></thead><tbody>{va.map(([n, w]) => <tr key={n}><td><code>{n}</code></td><td>String</td><td><code>{w}</code></td></tr>)}</tbody></table>
            <small>Neem de namen precies zo over en laat Default value niet leeg. De app stuurt later zelf de juiste waarden mee.</small>{' '}
            <Btn s icon={Copy} onClick={() => kopieer(k)}>Script kopiëren</Btn>
          </div>))}
        <div style={{ marginTop: 10 }}><Btn s icon={RefreshCw} disabled={bezig} onClick={() => kijk(false)}>{bezig ? 'Kijken in Datto...' : 'Al aangemaakt? Opnieuw controleren'}</Btn></div>
      </div>
    </Msg>);
}

// ---------- voortgang ----------
function Ronde({ r, open, wissel, may, klaar }) {
  const [st, setSt] = useState('');
  const tot = r.devices.length;
  const titel = r.kind === 'update' ? `Update geforceerd${r.release ? ` (${dagNl(r.release)})` : ''}` : r.kind === 'w11' ? `Upgrade naar ${kortV(r.version)}` : 'Controle op Windows 11';
  const stop = async () => {
    if (!await ask(r.kind === 'update'
      ? `Het versnelde beleid wordt weggehaald bij de klanten van deze ronde.\n\nComputers die al bijgewerkt zijn, blijven dat. Computers die nog niet begonnen zijn, volgen weer de gewone update-instellingen. Datto-jobs die al lopen, gaan door.`
      : `De geplande upgrade wordt weggehaald bij de klanten van deze ronde.\n\nComputers die al bezig of klaar zijn, gaan gewoon door.`, 'Stoppen', true, 'Ronde stoppen')) return;
    const x = await act('wu.opruimen', { id: r.id });
    if (x?.errors?.length) await openModal((close) => (<><h3>Niet overal gelukt</h3><div className="wu-lijst">{x.errors.map((e) => <div key={e}>{e}</div>)}</div><div className="foot"><button type="button" className="btn p" onClick={() => close(true)}>Sluiten</button></div></>));
    if (x) klaar();
  };
  const rijen = r.devices.filter((x) => !st || x.state === st);
  return (
    <div className="wu-ronde">
      <div className="wu-ronde-kop" onClick={wissel}>
        {open ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
        <div className="m"><b>{titel}</b><small>{r.at} door {r.by || 'onbekend'}{r.kind === 'update' ? ` · herstart ${r.days ? `binnen ${r.days} dag${r.days > 1 ? 'en' : ''}` : 'meteen'}` : r.kind === 'w11' ? ` · ${r.start ? `gepland op ${dagNl(r.start.slice(0, 10))} ${r.start.slice(11)}` : 'zo snel mogelijk'}` : ''}{r.cleaned ? ` · gestopt op ${r.cleaned}` : ''}</small></div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{Object.entries(RONDE).map(([k, [l, c]]) => (r.n[k] ? <Chip key={k} k={c}>{r.n[k]} {l.toLowerCase()}</Chip> : null))}</div>
        <b>{r.n.klaar} van {tot}</b>
        {may && r.kind !== 'w11check' && !r.cleaned && r.n.klaar < tot && <Btn s icon={Undo2} onClick={(e) => { e.stopPropagation(); stop(); }}>Stoppen</Btn>}
      </div>
      {(r.notes || []).map((n) => <div key={n} className="hint" style={{ margin: '0 14px 8px' }}>{n}</div>)}
      {open && (
        <>
          <div className="wu-filters" style={{ margin: '0 16px 10px' }}>
            <Keuze label="Filter op stand" value={st} onChange={setSt} alles="Alle standen" opties={Object.entries(RONDE).filter(([k]) => r.n[k]).map(([k, [l]]) => [k, `${l} (${r.n[k]})`])} />
          </div>
          <Schema rijen={rijen} sorteer={['state', 1]} leeg="Geen computers met deze stand." kolommen={[
            { k: 'name', l: 'Computer', w: (x) => x.name, c: (x) => <b>{x.name}</b> }, { k: 'org', l: 'Klant', w: (x) => x.org, c: (x) => x.org },
            { k: 'via', l: 'Via', w: (x) => x.via, c: (x) => ROUTE[x.via] },
            { k: 'state', l: 'Stand', w: (x) => Object.keys(RONDE).indexOf(x.state) * -1, c: (x) => <Chip k={RONDE[x.state][1]}>{RONDE[x.state][0]}</Chip> },
            { k: 'text', l: 'Uitleg', w: (x) => x.text, c: (x) => x.text }, { k: 'build', l: 'Versie nu', w: (x) => x.build, c: (x) => x.build || '-' }]} />
        </>)}
    </div>);
}

// ---------- scherm ----------
export default function WinUpdates({ klanten }) {
  const [d, setD] = useState(null);
  const [st, setSt] = useState(null);
  const [tab, setTab] = useState('pc');
  const [f, setF] = useState({ q: '', kf: GEEN, status: '', via: '', soort: 'pc', elig: '', weg: '', beheer: '' });
  const [sel, setSel] = useState(new Set());
  const [open, setOpen] = useState('');
  const timer = useRef(null);
  const leeft = useRef(true);
  const release = useRef('');
  const laad = async () => {
    try { const x = await api('wu.overzicht', { release: release.current }, { quiet: true }); if (leeft.current) { setD(x); setSt(x); } return x; } catch (e) { if (leeft.current) setD((o) => o || { error: e.message }); return null; }
  };
  const volg = async () => {   // zolang de app bezig is met ophalen of klaarzetten
    clearTimeout(timer.current);
    try {
      const x = await api('wu.stand', {}, { quiet: true });
      if (!leeft.current) return;
      setSt(x);
      if (x.busy || x.force.bezig) timer.current = setTimeout(volg, 1500);
      else { await laad(); if (leeft.current && (x.policy?.busy || x.measure?.busy)) timer.current = setTimeout(volg, 15000); }   // het patchbeleid komt na het overzicht binnen
    } catch { timer.current = setTimeout(volg, 4000); }
  };
  const ophalen = async () => {
    const x = await act('wu.start', { customers: (klanten || []).map((k) => ({ id: k.id, name: k.name, access: k.access !== false })) }, { nobusy: true });
    if (x) { setSt(x); timer.current = setTimeout(volg, 1200); }
  };
  useEffect(() => {
    leeft.current = true;
    laad().then((x) => { if (!x || !leeft.current) return; if (x.busy || x.force.bezig || x.policy?.busy || x.measure?.busy) volg(); else if (!x.ready) ophalen(); });
    return () => { leeft.current = false; clearTimeout(timer.current); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const loopt = (d?.rounds || []).some((r) => (r.lopend ?? r.n.bezig) && !r.cleaned);   // D6: alleen zolang er Datto-jobs lopen
  useEffect(() => {
    if (tab !== 'voortgang' || !loopt) return undefined;
    const bij = () => api('wu.voortgang', {}, { quiet: true }).then(() => leeft.current && laad()).catch(() => {});   // daarna ook het schema: uitkomst van de controle en nieuwe versies
    bij();
    const t = setInterval(bij, 30000);
    return () => clearInterval(t);
  }, [tab, loopt]);

  const alle = useMemo(() => (d?.orgs || []).flatMap((o) => o.devices.map((x) => ({ ...x, org: o.name, orgKey: o.key }))), [d]);
  const w11 = tab === 'w11';
  const zet = (x) => setF((o) => ({ ...o, ...x }));
  const rijen = useMemo(() => {
    const t = norm(f.q).trim();
    return alle.filter((x) => (!t || [x.name, x.user, x.org, x.release, x.build, x.model].some((y) => norm(y).includes(t))) && pastKlant(f.kf, x.orgKey) && (!f.weg || (f.weg === 'ja' ? x.away : !x.away)) && (!f.beheer || (f.beheer === 'dubbel' ? x.dubbel : x.beheer === f.beheer))
      && (w11 ? x.w10 && (!f.elig || x.elig === f.elig) && (!f.via || (f.via === 'geen' ? !x.via11 : x.via11 === f.via))
        : (!f.soort || (f.soort === 'server') === x.server) && (!f.status || x.status === f.status) && (!f.via || (f.via === 'geen' ? !x.via && x.status !== 'ok' : x.via === f.via))));
  }, [alle, f, w11]);
  const kies = (ids, aan) => setSel((o) => { const n = new Set(o); ids.forEach((i) => (aan ? n.add(i) : n.delete(i))); return n; });
  const klantKeuze = (kf) => { zet({ kf }); const weg = new Set(alle.filter((x) => !pastKlant(kf, x.orgKey)).map((x) => x.id)); setSel((o) => new Set([...o].filter((i) => !weg.has(i)))); };   // overgeslagen klanten ook uit de selectie
  const wissel = (t) => { setTab(t); setSel(new Set()); setF((o) => ({ ...o, via: '', status: '', elig: '' })); };

  if (!d) return <div className="klanten breed"><Loading text="Windows-updates laden..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="err">{d.error}</Msg><Btn icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Opnieuw proberen</Btn></div>;
  const bezig = st?.busy;
  const n = d.n;
  const mis = (d.customers || []).filter((x) => !['ok', 'nvt'].includes(x.state));
  const aantalK = (...s) => mis.filter((x) => s.includes(x.state)).length;
  const hier = aantalK('instellen');
  const actie = aantalK('instellen', 'server', 'dubbel');
  const verdeling = [[hier, 'patchbeheer nog niet (overal) ingesteld', 'r'], [aantalK('server'), 'alleen de servers nog instellen', 'o'], [aantalK('dubbel'), 'dubbel beheerd (Datto en Intune)', 'o'], [aantalK('wacht'), 'ingesteld, wacht op computers die uit staan', 'b'],
    [aantalK('lezen'), 'Intune niet te lezen, dus niet te beoordelen', 'mu'], [aantalK('leeg'), 'geen computers bekend', 'mu']].filter((x) => x[0]);
  const gekozen = alle.filter((x) => sel.has(x.id));
  const past = async (soort, lijst) => {
    const ids = lijst || gekozen.map((x) => x.id);
    const r = await openModal((close) => <Toepassen soort={soort} ids={ids} d={d} close={close} />, { wide: true });
    if (!r) return;
    setSel(new Set());
    setOpen(r.id);
    setTab('voortgang');
    await laad();
    volg();
  };
  const filter = (t, x) => { if (tab !== t) wissel(t); setF({ q: '', kf: GEEN, status: '', via: '', soort: 'pc', elig: '', weg: '', beheer: '', ...x }); };
  const pcs = alle.filter((x) => !x.server);
  const tel = (s) => pcs.filter((x) => x.status === s).length;
  const exporteer = () => csv(w11 ? 'windows-10-naar-11.csv' : 'windows-updates.csv', [['Computer', 'Klant', 'Gebruiker', 'Windows', 'Build', 'Laatst gezien', 'Beheerd door', 'Uitleg beheer', ...(w11 ? ['Geschikt', 'Uitleg'] : ['Stand', 'Uitleg', 'Kan via', 'Waarom niet'])],
    ...rijen.map((x) => [x.name, x.org, x.user, x.release, x.build, gezien(x), BEHEER[x.beheer][0], x.beheerWhy, ...(w11 ? [ELIG[x.elig]?.[0] || '', x.why11 || x.eligWhy] : [STAND[x.status][0], x.reason, ROUTE[x.via] || '', x.why])])]);
  const kolPc = [
    { k: 'name', l: 'Computer', w: (x) => x.name, c: (x) => <><b>{x.name}</b>{x.server && <> <Chip k="mu">server</Chip></>}{x.user && <small>{x.user}</small>}</> },
    { k: 'org', l: 'Klant', w: (x) => x.org, c: (x) => x.org },
    { k: 'release', l: 'Windows', w: (x) => `${x.release} ${x.build}`, c: (x) => <>{x.release}{x.build && <small>{x.build}</small>}</> },
    { k: 'days', l: 'Laatst gezien', w: (x) => (x.online ? -1 : x.days), c: (x) => <span style={x.away ? { color: 'var(--or)' } : undefined}>{gezien(x)}</span> },
    { k: 'beheer', l: 'Beheerd door', w: (x) => BVOLG[x.beheer] - (x.dubbel ? 0.5 : 0), c: (x) => <><button type="button" className="wu-info" title="Beleid en openstaande updates bekijken" onClick={(e) => { e.stopPropagation(); openModal((close) => <Beheer x={x} close={close} />, { wide: true }); }}><Chip k={BEHEER[x.beheer][1]}>{BEHEER[x.beheer][0]}</Chip></button>{x.dubbel && <> <Chip k="o">dubbel</Chip></>}{x.beheer !== 'prive' && <small>{x.beheerWhy}</small>}</> }];
  const kolUpd = [...kolPc,
    { k: 'status', l: 'Stand', w: (x) => VOLG[x.status], c: (x) => <><Chip k={STAND[x.status][1]}>{STAND[x.status][0]}</Chip><small>{x.reason}</small></> },
    { k: 'via', l: 'Forceren', w: (x) => x.via || (x.status === 'ok' ? 'zz' : 'z'), c: (x) => (x.status !== 'ok' && x.via && x.beheer === 'datto' ? <>Niet nodig<small>Datto regelt dit; bij haast kan het nu.</small></> : x.via ? <>{`Kan via ${ROUTE[x.via]}`}</> : x.status === 'ok' ? <small>Niet nodig</small> : <small>{x.why}</small>) }];
  const kolW11 = [...kolPc,
    { k: 'elig', l: 'Windows 11', w: (x) => VOLG[x.elig], c: (x) => <><Chip k={ELIG[x.elig][1]}>{ELIG[x.elig][0]}</Chip>{x.eligWhy && <small>{x.eligWhy}</small>}</> },
    { k: 'via11', l: 'Inplannen', w: (x) => x.via11 || 'z', c: (x) => (x.via11 ? `Kan via ${ROUTE[x.via11]}` : <small>{x.why11}{x.check11 && x.elig === 'onbekend' ? ' Selecteer hem en kies Controleren.' : ''}</small>) }];
  const orgs = d.orgs.map((o) => [o.key, o.name]).sort((a, b) => a[1].localeCompare(b[1], 'nl'));
  const aantalUpd = gekozen.filter((x) => x.via && x.status !== 'ok').length;
  const aantal11 = gekozen.filter((x) => x.via11).length;
  const aantalCheck = gekozen.filter((x) => x.check11).length;
  return (
    <div className="klanten breed">
      <Hero icon={MonitorUp} titel="Windows-updates" sub={bezig ? `Stand ophalen bij alle klanten: ${st.done} van ${st.total}${st.now ? ` (${st.now})` : ''}` : d.at ? `Alle klanten, Intune en Datto RMM samen. Stand van ${d.at}.` : 'Alle klanten, Intune en Datto RMM samen.'}
        acties={<>
          {d.releases.length > 0 && <select value={d.release?.release || ''} aria-label="Vergelijken met update" title="Waarmee vergelijken en welke update forceren?" onChange={(e) => { release.current = e.target.value; setSel(new Set()); laad(); }}>
            {d.releases.map((r, i) => <option key={r.release} value={r.release}>{i === 0 ? 'Nieuwste: ' : ''}{dagNl(r.release)}{r.kb.length ? ` (${r.kb.join(', ')})` : ''}</option>)}</select>}
          <Btn icon={RefreshCw} disabled={bezig} onClick={ophalen}>{bezig ? 'Bezig...' : 'Vernieuwen'}</Btn></>}>
        <Kpi icon={CheckCircle2} n={tel('ok')} l="bijgewerkt" s={`van ${pcs.length} computers`} k="g" on={tab === 'pc' && f.status === 'ok'} onClick={() => filter('pc', { status: 'ok' })} />
        <Kpi icon={CalendarClock} n={tel('plan')} l="komt vanzelf" s="patchbeheer staat aan" k="b" on={tab === 'pc' && f.status === 'plan'} onClick={() => filter('pc', { status: 'plan' })} />
        <Kpi icon={ShieldAlert} n={tel('behind')} l="loopt achter" s="hier moet iets gebeuren" k="r" on={tab === 'pc' && f.status === 'behind'} onClick={() => filter('pc', { status: 'behind' })} />
        <Kpi icon={RotateCcw} n={tel('reboot')} l="herstart nodig" s="update staat klaar" k="o" on={tab === 'pc' && f.status === 'reboot'} onClick={() => filter('pc', { status: 'reboot' })} />
        <Kpi icon={MonitorUp} n={n.w10} l="Windows 10" s={`${n.w11} geschikt voor 11`} k="p" on={w11} onClick={() => filter('w11', {})} />
        <Kpi icon={Clock} n={pcs.filter((x) => x.away).length} l="lang niet online" s="langer dan 14 dagen" k="n" on={tab === 'pc' && f.weg === 'ja'} onClick={() => filter('pc', { weg: 'ja' })} />
        <Kpi icon={ShieldOff} n={pcs.filter((x) => x.beheer === 'geen').length} l="geen patchbeheer" s="deze computers" k="o" on={tab === 'pc' && f.beheer === 'geen'} onClick={() => filter('pc', { beheer: 'geen' })} />
      </Hero>
      <SubNav value={tab} onChange={wissel} items={[['pc', 'Computers', MonitorUp, alle.length || undefined], ['klant', 'Patchbeheer per klant', Building2, actie || undefined], ['w11', 'Windows 10 naar 11', CalendarClock, n.w10 || undefined], ['voortgang', 'Voortgang', ListChecks, d.rounds.filter((r) => !r.cleaned && r.n.bezig + r.n.gepland + r.n.herstart > 0).length || undefined]]} />
      {st?.force?.bezig && <Msg kind="info"><span><b>Bezig met klaarzetten:</b> {st.force.klaar} van {st.force.totaal} {st.force.wat || 'computers'}{st.force.tekst ? ` (${st.force.tekst})` : ''}.</span></Msg>}
      {st?.force?.fout && <Msg kind="err">{st.force.fout}</Msg>}
      <DattoKlaarzetten d={d} opnieuw={laad} />
      {d.dattoError && <Msg kind="warn">Datto RMM: {d.dattoError}</Msg>}
      {d.policy?.error && <Msg kind="warn">{d.policy.error} Geef de API-gebruiker in Datto RMM het recht Policies: View.</Msg>}
      {d.policy?.busy && !bezig && <div className="hint" style={{ marginTop: 8 }}>Patchbeleid uit Datto lezen: {st?.policy?.done ?? d.policy.done} van {d.policy.total} computers. Je kunt gewoon verder werken.</div>}
      {tab !== 'klant' && d.ready && mis.length > 0 && <Msg kind={hier ? 'warn' : 'info'}><div className="wub-regel"><span>{hier ? <>Bij <b>{hier} van {d.customers.length} klanten</b> moet je patchbeheer nog instellen.</> : <b>Bij elke klant waar het kan, is patchbeheer ingesteld.</b>}
        <span className="wub-verdeling"><Chip k="g">{d.customers.filter((x) => x.state === 'ok').length} in orde</Chip>{verdeling.map(([x, l, k]) => <Chip key={l} k={k}>{x} {l}</Chip>)}</span>
        {d.policy?.busy && <small>Het patchbeleid uit Datto wordt nog gelezen; deze aantallen kunnen nog iets veranderen.</small>}</span><Btn s v="p" onClick={() => wissel('klant')}>Per klant oplossen</Btn></div></Msg>}
      {tab !== 'w11' && d.ready && tel('plan') > 0 && d.release && <div className="hint" style={{ marginTop: 8 }}>De app vergelijkt met de update van {dagNl(d.release.release)}. Kort nadat Microsoft een update uitbrengt is bijna niemand bijgewerkt: patchbeheer wacht eerst een paar dagen en installeert hem daarna vanzelf. Die computers staan onder 'Komt vanzelf'. Alleen 'Loopt achter' vraagt om actie.</div>}
      {d.ready && !d.catalog && <Msg kind="warn">De updatelijst van Microsoft is niet op te halen. De app vergelijkt nu met de nieuwste versie die bij een van de klanten draait; forceren via Intune kan dan niet.</Msg>}

      {(tab === 'pc' || w11) && (
        <>
          {w11 && <Msg kind="info">Windows 10 krijgt geen gewone updates meer. Geschikte computers plan je hier in voor Windows 11. {d.auto ? 'De app zoekt zelf uit welke computers het aankunnen; je hoeft daar niets voor te doen.' : 'Staat er "Nog controleren", laat de app dan eerst nagaan of de computer het aankan.'}</Msg>}
          {w11 && d.auto && (st?.measure?.busy ? <div className="hint" style={{ marginTop: 8 }}>{st.measure.text || 'Bezig met beoordelen'}. Je kunt gewoon verder werken.</div> : null)}
          {w11 && d.measureErrors?.length > 0 && <Msg kind="warn"><details><summary>Bij {d.measureErrors.length} klant{d.measureErrors.length === 1 ? '' : 'en'} kon de app het meten niet aanzetten in Intune. Over een week probeert de app het opnieuw.</summary>{d.measureErrors.map((e) => <div key={e.name}><b>{e.name}</b>: {e.text}</div>)}</details></Msg>}
          {w11 && d.may && <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={d.auto} onChange={async (e) => { const r = await act('wu.auto', { on: e.target.checked }); if (r) { await laad(); volg(); } }} /><span>Automatisch controleren (via Datto alleen lezen; bij klanten zonder Datto zet de app het meten in Intune aan)</span></label>}
          <div className="wu-filters">
            <SearchBox value={f.q} onChange={(q) => zet({ q })} placeholder="Zoek computer, gebruiker of klant..." />
            <KlantFilter klanten={orgs} value={f.kf} onChange={klantKeuze} />
            {!w11 && <Keuze label="Soort" value={f.soort} onChange={(soort) => zet({ soort })} alles="Computers en servers" opties={[['pc', 'Alleen computers'], ['server', 'Alleen servers']]} />}
            {w11 ? <Keuze label="Geschikt" value={f.elig} onChange={(elig) => zet({ elig })} alles="Geschikt en niet" opties={Object.entries(ELIG).map(([k, [l]]) => [k, l])} />
              : <Keuze label="Stand" value={f.status} onChange={(status) => zet({ status })} alles="Alle standen" opties={Object.entries(STAND).map(([k, [l]]) => [k, l])} />}
            <Keuze label="Beheerd door" value={f.beheer} onChange={(beheer) => zet({ beheer })} alles="Elk beheer" opties={[...Object.entries(BEHEER).map(([k, [l]]) => [k, l]), ['dubbel', 'Datto en Intune dubbel']]} />
            <Keuze label="Kan via" value={f.via} onChange={(via) => zet({ via })} alles="Elke route" opties={[['intune', 'Kan via Intune'], ['datto', 'Kan via Datto RMM'], ['geen', 'Kan niet automatisch']]} />
            <Keuze label="Laatst gezien" value={f.weg} onChange={(weg) => zet({ weg })} alles="Online en niet" opties={[['nee', 'Recent online'], ['ja', 'Lang niet online']]} />
            <span className="wu-rest">{rijen.length} van {w11 ? n.w10 : alle.length}</span>
            <Btn s icon={Download} disabled={!rijen.length} onClick={exporteer}>CSV</Btn>
          </div>
          <BulkBalk n={sel.size} wis={() => setSel(new Set())}>
            {!d.may ? <span>Alleen de directie kan updates forceren of inplannen.</span> : w11 ? <>
              <Btn s v="p" icon={CalendarClock} disabled={!aantal11 || st?.force?.bezig} onClick={() => past('w11')}>Upgrade inplannen ({aantal11})</Btn>
              <Btn s icon={Search} disabled={!aantalCheck || st?.force?.bezig} onClick={() => past('w11check')}>Controleren ({aantalCheck})</Btn></>
              : <Btn s v="p" icon={Zap} disabled={!aantalUpd || st?.force?.bezig} onClick={() => past('update')}>Update forceren ({aantalUpd})</Btn>}
          </BulkBalk>
          {!d.ready && bezig ? <Loading text={`Stand ophalen bij alle klanten: ${st.done} van ${st.total}...`} />
            : <Schema key={tab} rijen={rijen} kolommen={w11 ? kolW11 : kolUpd} sorteer={[w11 ? 'elig' : 'status', 1]} kies={kies} gekozen={sel} leeg={alle.length ? 'Geen computers met deze filters.' : 'Geen Windows-computers gevonden.'} />}
        </>)}

      {tab === 'klant' && (d.ready ? <PatchKlanten d={d} st={st} Tabel={Schema} herlaad={laad} volg={volg} kf={f.kf} klantKeuze={klantKeuze} naarComputers={(x) => filter('pc', { kf: { modus: 'alleen', keys: [x.key] }, soort: '' })} forceer={(ids) => past('update', ids)} />
        : <Loading text={`Stand ophalen bij alle klanten: ${st?.done ?? 0} van ${st?.total ?? 0}...`} />)}

      {tab === 'voortgang' && (
        <div style={{ marginTop: 12 }}>
          {d.rounds.length ? <div className="hint" style={{ marginBottom: 10 }}>Datto-opdrachten worden hier elke halve minuut bijgewerkt. Of een computer echt bij is, ziet de app na Vernieuwen; Intune meldt de nieuwe versie meestal binnen een dag.</div>
            : <div className="wu-kader"><div className="wu-leeg">Nog niets geforceerd of ingepland. Selecteer computers in het schema om te beginnen.</div></div>}
          {d.rounds.map((r) => <Ronde key={r.id} r={r} may={d.may} open={open === r.id} wissel={() => setOpen(open === r.id ? '' : r.id)} klaar={laad} />)}
        </div>)}
    </div>);
}
