// Patchbeheer: gedeelde onderdelen van Bewaking > Patchbeheer (WinUpdates, PatchKlant, PatchDetail): de tabel, de standen, het venster Bijwerken
// (eerst controleren, dan bevestigen), de opdrachten en het eenmalig klaarzetten van de Datto-componenten.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, ChevronRight, Copy, RefreshCw, Undo2, Wrench } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { StatusPill } from './Rijk.jsx';

export const STAND = { ok: ['Bijgewerkt', 'g'], plan: ['Komt vanzelf', 'b'], behind: ['Loopt achter', 'r'], reboot: ['Herstart nodig', 'o'], old: ['Windows te oud', 'r'], unknown: ['Onbekend', 'mu'], held: ['Tegengehouden', 'o'] };
export const ELIG = { ja: ['Geschikt', 'g'], nee: ['Niet geschikt', 'r'], onbekend: ['Nog controleren', 'o'] };
export const RONDE = { klaar: ['Klaar', 'g'], bezig: ['Bezig', 'b'], gepland: ['Gepland', 'b'], herstart: ['Wacht op herstart', 'o'], weg: ['Lang niet online', 'mu'], fout: ['Niet gelukt', 'r'] };
export const ROUTE = { intune: 'Intune', datto: 'Datto RMM' };
export const BEHEER = { datto: ['Datto-patchbeheer', 'g'], intune: ['Intune', 'b'], lokaal: ['Ingesteld door Justdata', 'g'], geen: ['Geen patchbeheer', 'r'], onbekend: ['Niet te bepalen', 'mu'], prive: ['Privéapparaat', 'mu'] };
export const BVOLG = { geen: 0, onbekend: 1, intune: 2, datto: 3, lokaal: 3, prive: 4 };
export const VOLG = { behind: 0, reboot: 1, old: 2, plan: 2.5, held: 2.2, unknown: 3, ok: 4, nee: 2, onbekend: 1, ja: 0 };
export const gezien = (d) => (d.online || d.days === 0 ? 'vandaag' : d.days == null ? 'onbekend' : d.days === 1 ? 'gisteren' : `${d.days} dagen geleden`);
export const kortV = (v) => String(v || '').replace(', version ', ' ');
export const dagNl = (s) => (s ? s.split('-').reverse().join('-') : '');
const PER = 250;

// ---------- schema: één tabel met sorteren per kolom; kolommen: {k, l, w (sorteerwaarde), c (cel), r} ----------
export function Schema({ kolommen, rijen, sorteer, kies, gekozen, onRij, leeg, sleutel = (x) => x.id }) {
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

export const Keuze = ({ value, onChange, alles, opties, label }) => (
  <select value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} title={label}>
    <option value="">{alles}</option>{opties.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
  </select>);

// ---------- toepassen: eerst controleren, dan instellen en bevestigen ----------
export function Toepassen({ soort, ids, d, close }) {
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
  const titel = { update: 'Nu bijwerken', w11: 'Upgrade naar Windows 11 inplannen', w11check: 'Controleren op Windows 11' }[soort];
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
        {v && n > 0 && <button type="button" className="btn p" disabled={bezig || verleden} onClick={doe}>{bezig ? 'Starten...' : soort === 'update' ? `Bijwerken op ${n} computer${n === 1 ? '' : 's'}` : soort === 'w11' ? `Inplannen voor ${n} computer${n === 1 ? '' : 's'}` : `${n} computer${n === 1 ? '' : 's'} controleren`}</button>}
      </div>
    </>);
}

const DELEN = [
  ['patch', 'Justdata Patchbeheer', 'componentPatchMissing', [['Mode', 'controle'], ['When', 'nee'], ['Update', 'nee']], 'Meet wat er ontbreekt, werkt servers bij, plant herstarts en draait updates terug.'],
  ['beheer', 'Windows-updatebeheer', 'componentBeheerMissing', [['Mode', 'aan'], ['Settings', '3;3;2;8;18;ja;nee']], 'Zet patchbeheer aan op computers en servers buiten Intune.'],
  ['update', 'Windows-update forceren', 'componentMissing', [['RebootHours', '24']], 'Installeert de nieuwste beveiligingsupdate met spoed.'],
  ['w11', 'Windows 11-upgrade', 'component11Missing', [['Mode', 'controle'], ['Version', '25H2'], ['StartAt', 'direct']], 'Controleert of Windows 11 kan en voert de upgrade uit.']];

function Klaarzetten({ begin, close }) {
  const [mis, setMis] = useState(begin);
  const [bezig, setBezig] = useState(false);
  const kijk = async (stil) => {
    setBezig(true);
    try {
      const r = await api('wu.componenten', {}, { quiet: true });
      setMis(r);
      if (!DELEN.some(([k]) => r[k])) { toast('Alle onderdelen staan klaar in Datto RMM.', 'g'); close(true); } else if (!stil) toast('Nog niet compleet: hieronder staat wat er mist.', 'e');
    } catch (e) { if (!stil) toast(e.message, 'e'); }
    setBezig(false);
  };
  useEffect(() => {   // terug uit Datto: meteen opnieuw kijken
    let laatst = Date.now();
    const f = () => { if (Date.now() - laatst > 15000) { laatst = Date.now(); kijk(true); } };
    window.addEventListener('focus', f);
    return () => window.removeEventListener('focus', f);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const kopieer = async (which) => { const r = await act('wu.script', { which }); if (r) navigator.clipboard.writeText(r.text).then(() => toast('Script gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e')); };
  return (
    <>
      <h3>Eenmalig klaarzetten in Datto RMM</h3>
      <div>Ga in Datto RMM naar Automation &gt; Components &gt; Create Component &gt; Scripts en kies PowerShell. Plak het script, zet de timeout op 10800 seconden en maak onder Variables de variabelen aan. Neem de namen precies zo over en laat Default value niet leeg.</div>
      {DELEN.map(([k, naam, , va, doet]) => (
        <div key={k} className={`ptc-comp${mis[k] ? '' : ' klaar'}`}>
          <div className="ptc-comp-k"><div><b>{naam}</b><small>{doet}</small></div>{mis[k] ? <Btn s icon={Copy} onClick={() => kopieer(k)}>Script kopiëren</Btn> : <StatusPill k="g">Staat klaar</StatusPill>}</div>
          {mis[k] && <><div className="hint">{mis[k]}</div>
            <table className="wub-vars"><thead><tr><th>Name</th><th>Type</th><th>Default value</th></tr></thead><tbody>{va.map(([n, w]) => <tr key={n}><td><code>{n}</code></td><td>String</td><td><code>{w}</code></td></tr>)}</tbody></table></>}
        </div>))}
      <div className="foot"><button type="button" className="btn" onClick={() => close(true)}>Sluiten</button><button type="button" className="btn p" disabled={bezig} onClick={() => kijk(false)}><RefreshCw size={15} />{bezig ? 'Kijken in Datto...' : 'Opnieuw controleren'}</button></div>
    </>);
}

/** Melding zolang er in Datto RMM nog een onderdeel (component) ontbreekt; de uitleg staat in een venster. */
export function DattoKlaarzetten({ d, opnieuw }) {
  const mis = DELEN.filter((x) => d[x[2]]);
  if (!d.may || !d.datto || !mis.length) return null;
  const open = async () => { await openModal((close) => <Klaarzetten begin={Object.fromEntries(DELEN.map((x) => [x[0], d[x[2]]]))} close={close} />, { wide: true }); opnieuw(); };
  return <Msg kind="warn"><div className="wub-regel"><span><b>Nog {mis.length} van {DELEN.length} onderdelen eenmalig klaarzetten in Datto RMM:</b> {mis.map((x) => x[1]).join(', ')}. Tot die tijd werkt een deel van de knoppen niet.</span><Btn s v="p" icon={Wrench} onClick={open}>Klaarzetten</Btn></div></Msg>;
}

// ---------- voortgang ----------
export function Ronde({ r, open, wissel, may, klaar }) {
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
        {may && (r.kind === 'w11' || (r.kind !== 'w11check' && r.devices.some((x) => x.via === 'intune'))) && !r.cleaned && r.n.klaar < tot && <Btn s icon={Undo2} onClick={(e) => { e.stopPropagation(); stop(); }}>Stoppen</Btn>}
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
