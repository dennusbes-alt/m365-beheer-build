// Windows-updates > Patchbeheer per klant: wie regelt de updates, wat ontbreekt er en wat moet er gebeuren. Instellen via Intune kan hier
// (h_wubeheer, één of meer klanten tegelijk, altijd eerst een controle) en voor computers buiten Intune via Datto RMM (h_wulokaal). Datto op 'alleen controleren' is bij klanten met Intune normaal: Intune moet het dan doen.
import { useEffect, useMemo, useRef, useState } from 'react';
import { CheckCircle2, Download, KeyRound, ListChecks, Settings2, Undo2, Wrench, XCircle, Zap } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal } from './overlays.jsx';
import { Btn, Chip, csv, Loading, norm, SearchBox } from './ui.jsx';
import { BulkBalk } from './Rijk.jsx';
import { nieuweGdap } from './GdapNieuw.jsx';
import KlantFilter, { past as pastKlant } from './KlantFilter.jsx';

const WAT = { instellen: ['Geen patchbeheer', 'r'], lezen: ['Intune niet te lezen', 'o'], server: ['Servers zonder patchbeheer', 'o'], leeg: ['Geen computers bekend', 'o'], wacht: ['Wacht tot online', 'b'], dubbel: ['Dubbel beheerd', 'o'], ok: ['In orde', 'g'], nvt: ['Niet van toepassing', 'mu'] };
const DAG = ['elke dag', 'zondag', 'maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag'];
const uur = (n) => `${String(n).padStart(2, '0')}:00`;
const DOOR = [['datto', 'Datto', 'g'], ['intune', 'Intune', 'b'], ['lokaal', 'Justdata', 'g'], ['wacht', 'staat klaar', 'mu'], ['geen', 'niemand', 'r'], ['onbekend', 'niet te bepalen', 'mu'], ['prive', 'privé', 'mu']];
const NIVEAU = { snel: ['Snel', 'Voor klanten die altijd direct bij willen zijn.'], normaal: ['Normaal (aanbevolen)', 'Eerst een paar dagen wachten, zodat Microsoft fouten in een update kan herstellen.'], rustig: ['Rustig', 'Voor klanten met gevoelige programma\'s.'] };
const pc = (n) => `${n} computer${n === 1 ? '' : 's'}`;
const kl = (n) => `${n} klant${n === 1 ? '' : 'en'}`;
const taak = (r, k) => r.tasks.find((t) => t.kind === k);
const dagen = (n) => (n === 0 ? 'direct' : `na ${n} dag${n === 1 ? '' : 'en'}`);

// ---------- instellen: eerst controleren, dan kiezen en bevestigen ----------
function Instellen({ keys, nu, close }) {
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  const [f, setF] = useState({ level: nu?.level || 'normaal', from: nu?.from ?? 8, to: nu?.to ?? 18, drivers: nu?.drivers ?? true, server: nu?.server || 'nee' });
  const [bezig, setBezig] = useState(false);
  const loop = useRef('');
  const [st, setSt] = useState(null);
  const kijk = () => { setV(null); setFout(''); setSt(null); const id = `${Date.now()}-${Math.random()}`; loop.current = id; api('wu.beheer.vooraf', { keys, id }, { quiet: true }).then((r) => {
    if (loop.current !== id) return;
    const k = r.customers.filter((x) => x.ok);
    if (!nu && k.length && k.every((x) => x.servers.length && !x.new.length && !x.local.length)) setF((o) => ({ ...o, server: '1-3' }));   // alleen servers over
    setV(r);
  }).catch((e) => { if (loop.current === id) setFout(e.message); }); };
  useEffect(() => { kijk(); return () => { loop.current = ''; }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (v || fout || keys.length < 4) return undefined;
    const t = setInterval(() => api('wu.beheer.vooraf.stand', { id: loop.current }, { quiet: true }).then((x) => x.total && setSt(x)).catch(() => {}), 1000);
    return () => clearInterval(t);
  }, [v, fout]); // eslint-disable-line react-hooks/exhaustive-deps
  const wel = (v?.customers || []).filter((x) => x.ok);
  const niet = (v?.customers || []).filter((x) => !x.ok);
  const som = (k) => wel.reduce((s, x) => s + x[k].length, 0);
  const srv = som('servers');
  const nog = wel.reduce((s, x) => s + (x.unread || 0), 0);
  const viaDatto = som('local') + (f.server === 'nee' ? 0 : srv);
  const n = som('new') + viaDatto;
  const [dag, sUur] = f.server === 'nee' ? ['1', '3'] : f.server.split('-');
  const tijd = f.from < f.to && f.to - f.from <= 18;
  const doe = async () => { setBezig(true); const r = await act('wu.beheer.zet', { ...f, keys: wel.map((x) => x.key) }); setBezig(false); if (r) close(r); };
  const uren = (naam, sl) => <select value={f[sl]} aria-label={naam} onChange={(e) => setF({ ...f, [sl]: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{String(i).padStart(2, '0')}:00</option>)}</select>;
  return (
    <>
      <h3>Patchbeheer instellen</h3>
      {fout ? <Msg kind="err">{fout}</Msg> : !v ? <Loading text={`Vooraf controleren${st ? `: ${st.done} van ${kl(st.total)} klaar` : ` bij ${kl(keys.length)}`}. Er verandert nog niets...`} /> : (
        <>
          {wel.length > 0 && <Msg kind="ok"><span><b>{kl(wel.length)} gecontroleerd en klaar om in te stellen.</b> {!n ? (nog ? '' : 'Nu komen er geen computers bij. De instellingen worden aangepast.') : <>{pc(n)} {n === 1 ? 'krijgt' : 'krijgen'} voortaan automatisch updates{som('new') > 0 && viaDatto > 0 ? ` (${som('new')} via Intune, ${viaDatto} via Datto RMM)` : viaDatto > 0 ? ' via Datto RMM' : ' via Intune'}.</>} Computers die er later bij komen gaan vanzelf mee.</span></Msg>}
          {nog > 0 && <Msg kind="info"><span>Van <b>{pc(nog)}</b> leest de app het patchbeleid uit Datto pas tijdens het instellen, steeds voordat er bij die klant iets verandert. Werkt Datto een computer al bij, dan blijft dat zo; anders gaat hij mee. Dat lezen loopt op de achtergrond en kan bij veel klanten een tijd duren.</span></Msg>}
          {viaDatto > 0 && v.componentMissing && <Msg kind="warn">Voor computers buiten Intune is eerst het component Windows-updatebeheer in Datto RMM nodig. {v.componentMissing} Sluit dit venster en volg de gele melding bovenaan het scherm; dat hoeft maar één keer.</Msg>}
          {wel.map((x) => (
            <details key={x.key} className="wub-klant" open={wel.length === 1}>
              <summary><b>{x.name}</b> {pc(x.new.length + x.local.length)}{x.servers.length ? `, ${x.servers.length} server${x.servers.length === 1 ? '' : 's'}` : ''}{x.skip.length ? `, ${x.skip.length} uitgezonderd` : ''}{x.exists ? ' (was al ingesteld, wordt aangepast)' : ''}</summary>
              {x.new.length > 0 && <div><b>Krijgt updates via Intune:</b> {x.new.join(', ')}</div>}
              {x.local.length > 0 && <div><b>Krijgt updates via Windows zelf, ingesteld met Datto RMM:</b> {x.local.join(', ')}</div>}
              {x.servers.length > 0 && <div><b>Servers:</b> {x.servers.join(', ')}</div>}
              {x.skip.length > 0 && <div className="wu-lijst">{x.skip.map((s) => <div key={s.name}>{s.name}<small>Blijft zoals het is: {s.why}</small></div>)}</div>}
              {x.notes.map((t) => <div key={t} className="hint">{t}</div>)}
            </details>))}
          {niet.length > 0 && <details className="wu-over" open={!wel.length}><summary>{kl(niet.length)} overgeslagen (bekijk waarom)</summary><div className="wu-lijst">{niet.map((x) => <div key={x.key}><b>{x.name || 'Onbekende klant'}</b><small>{x.why}</small></div>)}</div></details>}
          {wel.length > 0 && (
            <>
              <label className="f">Hoe snel moeten beveiligingsupdates komen?</label>
              <div className="wub-kies" role="radiogroup">
                {Object.entries(NIVEAU).map(([k, [l, uit]]) => { const x = v.levels[k]; return (
                  <label key={k} className={f.level === k ? 'on' : ''}>
                    <input type="radio" name="wublevel" checked={f.level === k} onChange={() => setF({ ...f, level: k })} />
                    <b>{l}</b><span>Komt {dagen(x.defer)} en staat er dan uiterlijk {x.deadline} dagen later op. Daarna heeft de gebruiker nog {x.grace} dag{x.grace === 1 ? '' : 'en'} om te herstarten.</span><small>{uit}</small>
                  </label>); })}
              </div>
              <label className="f">Werktijd (dan wordt er niet vanzelf herstart)</label>
              <div className="wu-kies">{uren('Werktijd vanaf', 'from')} tot {uren('Werktijd tot', 'to')}</div>
              {!tijd && <div className="hint" style={{ color: 'var(--rd)' }}>Het begin moet voor het einde liggen, met hooguit 18 uur ertussen.</div>}
              <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={f.drivers} onChange={(e) => setF({ ...f, drivers: e.target.checked })} /><span>Ook stuurprogramma's bijwerken</span></label>
              {srv > 0 && (
                <>
                  <label className="f">Servers ({srv})</label>
                  <label className="chk"><input type="checkbox" checked={f.server !== 'nee'} onChange={(e) => setF({ ...f, server: e.target.checked ? '1-3' : 'nee' })} /><span>Ook servers bijwerken, op een vast moment</span></label>
                  {f.server !== 'nee' && <>
                    <div className="wu-kies"><select value={dag} aria-label="Dag voor servers" onChange={(e) => setF({ ...f, server: `${e.target.value}-${sUur}` })}>{DAG.map((x, i) => <option key={x} value={i}>{x}</option>)}</select> om <select value={sUur} aria-label="Uur voor servers" onChange={(e) => setF({ ...f, server: `${dag}-${e.target.value}` })}>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{uur(i)}</option>)}</select></div>
                    <div className="hint" style={{ color: 'var(--rd)' }}>De server herstart dan vanzelf, 15 minuten na het installeren. Controleer dat er op dat moment geen back-up loopt.</div></>}
                </>)}
              <div className="hint">Computers die Datto RMM bijwerkt blijven bij Datto. Staat Datto op alleen controleren, dan doet Intune het, of Windows zelf als de computer niet in Intune zit. Nieuwe Windows-versies komen pas na {v.feature} dagen en Windows 10 gaat niet vanzelf naar 11. Je kunt dit later per klant aanpassen of stoppen.</div>
            </>)}
        </>)}
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>
        {fout && <button type="button" className="btn p" onClick={kijk}>Opnieuw controleren</button>}
        {wel.length > 0 && <button type="button" className="btn p" disabled={bezig || !tijd} onClick={doe}>{bezig ? 'Starten...' : `Instellen bij ${kl(wel.length)}`}</button>}
      </div>
    </>);
}

// ---------- één klant ----------
function Klant({ r, may, close }) {
  return (
    <>
      <h3>{r.name}</h3>
      <div className="wub-door">{DOOR.map(([k, l, c]) => (r.by[k] ? <Chip key={k} k={c}>{r.by[k]} {l}</Chip> : null))}{r.noIntune && <Chip k="mu">{r.noIntune}</Chip>}</div>
      {r.audit > 0 && <div className="hint">Bij {pc(r.audit)} staat Datto op alleen controleren. {r.noIntune ? (r.set ? 'De app regelt de updates daarom op de computers zelf.' : 'Deze klant heeft geen Intune, dus stel hier patchbeheer in.') : 'Dat is goed zolang Intune de updates regelt.'}</div>}
      {r.set && <Msg kind="ok"><span>Patchbeheer ingesteld op {r.set.at} door {r.set.by || 'onbekend'}: {NIVEAU[r.set.level]?.[0].replace(' (aanbevolen)', '').toLowerCase()}, werktijd {uur(r.set.from)} tot {uur(r.set.to)}{r.set.server && r.set.server !== 'nee' ? `, servers ${DAG[r.set.server.split('-')[0]]} om ${uur(r.set.server.split('-')[1])}` : ''}.</span></Msg>}
      {r.nvt && <Msg kind="info"><span>Wij beheren hier geen updates: {r.nvt.reason} ({r.nvt.by || 'onbekend'}, {r.nvt.at}).</span></Msg>}
      {!r.tasks.length && !r.nvt && <Msg kind="ok">Van elke computer is geregeld wie de updates doet.</Msg>}
      {r.silent?.length > 0 && <div className="hint">{pc(r.silent.length)} {r.silent.length === 1 ? 'is' : 'zijn'} al meer dan twee weken niet online geweest ({r.silent.join(', ')}). Patchbeheer staat klaar en komt erop zodra ze weer aan gaan. Niet meer in gebruik? Haal ze dan uit Datto RMM.</div>}
      {r.tasks.map((t) => (
        <div key={t.kind} className={`wub-taak ${t.kind}`}>
          <div><b>{WAT[t.kind][0]}</b><div>{t.text}</div>{t.errors.length > 0 && <div className="wu-lijst">{t.errors.map((x) => <div key={x}>{x}</div>)}</div>}{t.names.length > 0 && <details><summary>Welke computers?</summary>{t.names.join(', ')}</details>}</div>
          {['instellen', 'server'].includes(t.kind) && may && <Btn s v="p" icon={Settings2} onClick={() => close('instellen')}>Instellen</Btn>}
          {t.kind === 'lezen' && (['toegang', 'rol'].includes(t.why) ? may && <Btn s icon={KeyRound} onClick={() => close('gdap')}>Nieuwe GDAP-relatie</Btn> : t.why === 'fout' && <Btn s icon={Wrench} onClick={() => close('lezen')}>Toegang herstellen</Btn>)}
        </div>))}
      {r.policies.length > 0 && <div className="hint">Datto-beleid dat hier niets installeert: {r.policies.map((p) => `${p.name} (${p.why}, ${pc(p.n)})`).join(', ')}. Zet je dat in Datto aan, dan neemt Datto het vanzelf over.</div>}
      <div className="foot">
        {r.set && may && <button type="button" className="btn" onClick={() => close('uit')}><Undo2 size={16} />Stoppen</button>}
        {r.set && may && !taak(r, 'instellen') && !taak(r, 'server') && <button type="button" className="btn" onClick={() => close('instellen')}><Settings2 size={16} />Aanpassen</button>}
        {may && (r.nvt ? <button type="button" className="btn" onClick={() => close('welvt')}>Toch beheren</button> : r.state !== 'ok' && !r.set && <button type="button" className="btn" onClick={() => close('nvt')}>Niet van toepassing</button>)}
        {r.total > 0 && <button type="button" className="btn" onClick={() => close('pcs')}>Computers bekijken</button>}
        {r.force.length > 0 && may && <button type="button" className="btn" onClick={() => close('forceer')}><Zap size={16} />Nu bijwerken ({r.force.length})</button>}
        <button type="button" className="btn p" onClick={() => close(null)}>Sluiten</button>
      </div>
    </>);
}

function Nvt({ r, close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3>{r.name}: geen updates beheren?</h3>
      <div>Deze klant telt dan niet meer mee als openstaand. Je kunt dit altijd terugdraaien.</div>
      <label className="f" htmlFor="wub-reden">Waarom beheren wij hier geen updates?</label>
      <input id="wub-reden" type="text" value={t} maxLength={200} autoFocus onChange={(e) => setT(e.target.value)} placeholder="Bijvoorbeeld: neemt alleen Microsoft 365 af" />
      <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="button" className="btn p" disabled={t.trim().length < 5} onClick={() => close(t.trim())}>Vastleggen</button></div>
    </>);
}

export default function PatchKlanten({ d, st, Tabel, kf, klantKeuze, naarComputers, forceer, herlaad, volg }) {
  const [wat, setWat] = useState('');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(new Set());
  const [dicht, setDicht] = useState('');
  const rows = d.customers || [];
  const vast = st?.force?.bezig || st?.busy;
  const heeft = (r, w) => (['ok', 'nvt'].includes(w) ? r.state === w : r.tasks.some((t) => t.kind === w));
  const rijen = useMemo(() => rows.filter((r) => (!wat || heeft(r, wat)) && pastKlant(kf, r.key) && norm(r.name).includes(norm(q).trim())), [rows, wat, q, kf]);
  const andere = (x) => { klantKeuze(x); setSel((o) => new Set([...o].filter((k) => pastKlant(x, k)))); };
  const goed = rows.filter((r) => r.state === 'ok').length;
  const tel = rows.filter((r) => r.state !== 'nvt').length;
  const wacht = rows.filter((r) => r.state === 'wacht');
  const gekozen = rows.filter((r) => sel.has(r.key));
  const instelbaar = gekozen.filter((r) => taak(r, 'instellen') || taak(r, 'server') || r.set);
  const instellen = async (lijst) => {
    const r = await openModal((close) => <Instellen keys={lijst.map((x) => x.key)} nu={lijst.length === 1 ? lijst[0].set : null} close={close} />, { wide: true });
    if (r) { setSel(new Set()); setDicht(''); volg(); }
  };
  const doe = async (r, actie) => {
    if (actie === 'instellen') await instellen([r]);
    else if (actie === 'pcs') naarComputers(r);
    else if (actie === 'forceer') forceer(r.force);
    else if (actie === 'welvt') { if (await act('wu.beheer.nvt', { key: r.key, reason: '' })) await herlaad(); } else if (actie === 'nvt') {
      const reason = await openModal((close) => <Nvt r={r} close={close} />);
      if (reason && await act('wu.beheer.nvt', { key: r.key, reason })) await herlaad();
    } else if (actie === 'gdap') await nieuweGdap({ name: r.name, tenantId: r.tid });
    else if (actie === 'lezen') {
      const x = await act('wu.beheer.lezen', { tid: r.tid }, { msg: `Toegang herstellen bij ${r.name}...` });
      if (x && !x.ok) await openModal((close) => <><h3>Nog niet gelukt</h3><Msg kind="warn">{x.text}</Msg><div className="foot"><button type="button" className="btn p" onClick={() => close(null)}>Sluiten</button></div></>);
      if (x) await herlaad();
    } else if (actie === 'uit') {
      if (await ask(`Patchbeheer stoppen bij ${r.name}?\n\nWat de app heeft ingesteld in Intune en op de computers zelf wordt weggehaald. Daarna regelt niemand de updates van deze computers meer, tot je het opnieuw instelt. Updates die er al op staan blijven staan.`, 'Stoppen', true, 'Patchbeheer stoppen')
        && await act('wu.beheer.uit', { key: r.key })) await herlaad();
    }
  };
  const open = async (r) => { const a = await openModal((close) => <Klant r={r} may={d.may} close={close} />, { wide: true }); if (a) await doe(r, a); };
  const knop = (r) => {
    const t = r.tasks[0];
    const p = { s: true, onClick: (e) => { e.stopPropagation(); const a = ['instellen', 'server'].includes(t.kind) ? 'instellen' : ['toegang', 'rol'].includes(t.why) ? 'gdap' : t.why === 'fout' ? 'lezen' : ''; if (a) doe(r, a); else open(r); } };
    if (['instellen', 'server'].includes(t.kind)) return d.may && <Btn {...p} v="p" icon={Settings2} disabled={vast}>Instellen</Btn>;
    if (t.kind === 'lezen' && ['toegang', 'rol'].includes(t.why)) return d.may && <Btn {...p} icon={KeyRound}>GDAP-relatie</Btn>;
    if (t.kind === 'lezen' && t.why === 'fout') return <Btn {...p} icon={Wrench} disabled={vast}>Herstellen</Btn>;
    return <Btn {...p} icon={ListChecks}>Bekijken</Btn>;
  };
  const uitslag = st?.force?.uitslag || [];
  const id = uitslag.map((x) => x.name + x.text).join();
  const vakken = [['', 'Alle klanten', 'mu'], ...Object.entries(WAT).map(([k, [l, c]]) => [k, l, c])];
  return (
    <>
      {tel > 0 && <div className={`wub-doel${goed === tel ? ' klaar' : ''}`}><div><b>{goed} van {tel} klanten volledig geregeld</b><span>{goed === tel ? 'Bij elke klant worden alle computers bijgewerkt.' : `${wacht.length ? `${kl(wacht.length)} ${wacht.length === 1 ? 'is' : 'zijn'} ook ingesteld en ${wacht.length === 1 ? 'wacht' : 'wachten'} alleen nog op ${pc(wacht.reduce((s, r) => s + taak(r, 'wacht').n, 0))} die nu uit ${wacht.reduce((s, r) => s + taak(r, 'wacht').n, 0) === 1 ? 'staat' : 'staan'}; dat gaat vanzelf. ` : ''}${tel - goed - wacht.length ? `Bij ${kl(tel - goed - wacht.length)} moet nog iets gebeuren. Klik op een klant om te zien wat.` : ''}`}</span></div><div className="wu-balk"><i style={{ width: `${(goed * 100) / tel}%`, background: '#1b8a55' }} /><i style={{ width: `${(wacht.length * 100) / tel}%`, background: '#1b7ea9' }} /></div></div>}
      <div className="wub-vakken" role="group" aria-label="Filter op wat er moet gebeuren">
        {vakken.map(([k, l, c]) => { const x = k ? rows.filter((r) => heeft(r, k)) : rows; const m = ['instellen', 'wacht', 'dubbel'].includes(k) ? x.reduce((s, r) => s + taak(r, k).n, 0) : 0;
          return (k && !['instellen', 'ok'].includes(k) && !x.length ? null : <button key={k} type="button" className={`${c}${wat === k ? ' on' : ''}`} aria-pressed={wat === k} onClick={() => setWat(k)}><b>{x.length}</b><span>{l}</span><small>{m ? pc(m) : k === 'ok' ? 'niets te doen' : ' '}</small></button>); })}
      </div>
      {uitslag.length > 0 && dicht !== id && !st.force.bezig && (
        <div className="wub-uitslag">
          {uitslag.map((x) => <div key={x.name}>{x.ok ? <CheckCircle2 size={17} color="#1b8a55" /> : <XCircle size={17} color="#c0392b" />}<span><b>{x.name}</b>: {x.text}</span></div>)}
          <Btn s onClick={() => setDicht(id)}>Gelezen</Btn>
        </div>)}
      {d.policy?.busy && <div className="hint">Het patchbeleid uit Datto wordt nog gelezen ({st?.policy?.done ?? d.policy.done} van {d.policy.total}); aantallen kunnen nog veranderen.</div>}
      <div className="wu-filters"><SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." /><KlantFilter klanten={rows.map((r) => [r.key, r.name]).sort((a, b) => a[1].localeCompare(b[1], 'nl'))} value={kf} onChange={andere} /><span className="wu-rest">{rijen.length} van {rows.length} klanten</span>
        <Btn s icon={Download} disabled={!rijen.length} onClick={() => csv('patchbeheer-per-klant.csv', [['Klant', 'Computers', 'Servers', 'Bijgewerkt', 'Komt vanzelf', 'Via Datto', 'Via Intune', 'Ingesteld door Justdata', 'Staat klaar', 'Niemand', 'Niet te bepalen', 'Datto alleen controleren', 'Loopt achter', 'Windows 10', 'Wat te doen'],
          ...rijen.map((r) => [r.name, r.pcs, r.servers, r.ok, r.plan, r.by.datto, r.by.intune, r.by.lokaal, r.by.wacht, r.by.geen, r.by.onbekend, r.audit, r.behind, r.w10, r.tasks.map((t) => t.text).join(' ') || 'In orde'])])}>CSV</Btn></div>
      <BulkBalk n={sel.size} wis={() => setSel(new Set())}>
        {d.may ? <Btn s v="p" icon={Settings2} disabled={!instelbaar.length || vast} onClick={() => instellen(instelbaar)}>Patchbeheer instellen ({instelbaar.length})</Btn> : <span>Alleen de directie kan patchbeheer instellen.</span>}
      </BulkBalk>
      <Tabel key={wat} rijen={rijen} sleutel={(r) => r.key} sorteer={['taak', 1]} leeg="Geen klanten met dit filter." onRij={open} gekozen={sel}
        kies={(ids, aan) => setSel((o) => { const x = new Set(o); ids.forEach((i) => (aan ? x.add(i) : x.delete(i))); return x; })}
        kolommen={[
          { k: 'name', l: 'Klant', w: (r) => r.name, c: (r) => <><b>{r.name}</b>{r.noIntune && <small>{r.noIntune}</small>}</> },
          { k: 'taak', l: 'Wat moet er gebeuren', w: (r) => Object.keys(WAT).indexOf(r.state) * 10000 - (r.tasks[0]?.n || 0), c: (r) => (r.tasks.length ? <div className="wub-doe"><div>{r.tasks.map((t) => <div key={t.kind}><Chip k={WAT[t.kind][1]}>{WAT[t.kind][0]}</Chip><small>{t.text}</small></div>)}</div>{knop(r)}</div> : r.nvt ? <><Chip k="mu">Niet van toepassing</Chip><small>{r.nvt.reason}</small></> : <Chip k="g">{r.set ? 'In orde, hier ingesteld' : 'In orde'}</Chip>) },
          { k: 'door', l: 'Wie regelt de updates', w: (r) => -r.by.geen, c: (r) => <><span className="wub-door">{DOOR.map(([k, l, c]) => (r.by[k] ? <Chip key={k} k={c}>{r.by[k]} {l}</Chip> : null))}</span>{r.audit > 0 && <small>{r.audit} in Datto op alleen controleren</small>}</> },
          { k: 'total', l: 'Computers', r: true, w: (r) => r.pcs, c: (r) => <>{r.pcs}{r.servers > 0 && <small>+ {r.servers} server{r.servers === 1 ? '' : 's'}</small>}</> },
          { k: 'pct', l: 'Bijgewerkt', w: (r) => (r.pcs ? r.ok / r.pcs : 2), c: (r) => (r.pcs ? <><div className="wu-balk"><i style={{ width: `${(r.ok * 100) / r.pcs}%`, background: '#1b8a55' }} /><i style={{ width: `${(r.plan * 100) / r.pcs}%`, background: '#1b7ea9' }} /><i style={{ width: `${((r.behind + r.old) * 100) / r.pcs}%`, background: '#c0392b' }} /></div><small>{r.ok} van {r.pcs}{r.plan > 0 && `, ${r.plan} komt vanzelf`}</small></> : '-') },
          { k: 'behind', l: 'Loopt achter', r: true, w: (r) => -r.behind, c: (r) => r.behind || '-' },
          { k: 'w10', l: 'Windows 10', r: true, w: (r) => -r.w10, c: (r) => r.w10 || '-' }]} />
    </>);
}
