// Patchbeheer instellen per klant: werkplekken via Intune of via Datto RMM, servers altijd via Datto RMM op een vast moment (h_wubeheer, h_wulokaal).
// Eerst controleert de app per klant wat er gaat gebeuren; er verandert niets voordat je bevestigt.
import { useEffect, useRef, useState } from 'react';
import { act, api } from './api.js';
import { ask, Msg, openModal } from './overlays.jsx';
import { Loading } from './ui.jsx';
import { nieuweGdap } from './GdapNieuw.jsx';

export const WAT = { instellen: ['Geen patchbeheer', 'r'], lezen: ['Intune niet te lezen', 'o'], server: ['Servers zonder patchbeheer', 'o'], leeg: ['Geen computers bekend', 'o'], wacht: ['Wacht tot online', 'b'], dubbel: ['Dubbel beheerd', 'o'], methode: ['Nog niet via de gekozen weg', 'o'], ok: ['In orde', 'g'], nvt: ['Niet van toepassing', 'mu'] };
export const METHODE = { intune: 'Intune', datto: 'Datto RMM' };
const DAG = ['elke dag', 'zondag', 'maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag'];
const uur = (n) => `${String(n).padStart(2, '0')}:00`;
export const NIVEAU = { snel: ['Snel', 'Voor klanten die altijd direct bij willen zijn.'], normaal: ['Normaal (aanbevolen)', 'Eerst een paar dagen wachten, zodat Microsoft fouten in een update kan herstellen.'], rustig: ['Rustig', 'Voor klanten met gevoelige programma\'s.'] };
export const serverMoment = (s) => (!s || s === 'nee' ? 'niet ingesteld' : `${DAG[s.split('-')[0]]} om ${uur(s.split('-')[1])}`);
export const werktijd = (s) => `${uur(s.from)} tot ${uur(s.to)}`;
export const pc = (n) => `${n} computer${n === 1 ? '' : 's'}`;
export const kl = (n) => `${n} klant${n === 1 ? '' : 'en'}`;
export const taak = (r, k) => r.tasks.find((t) => t.kind === k);
const dagen = (n) => (n === 0 ? 'direct' : `na ${n} dag${n === 1 ? '' : 'en'}`);

function Instellen({ klanten, close }) {
  const keys = klanten.map((x) => x.key);
  const nu = klanten.length === 1 ? klanten[0].set : null;
  const intuneKan = klanten.some((x) => x.intune && !x.noIntune);
  const [methode, setMethode] = useState((nu?.method) || (intuneKan ? 'intune' : 'datto'));
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  const [f, setF] = useState({ level: nu?.level || 'normaal', from: nu?.from ?? 8, to: nu?.to ?? 18, drivers: nu?.drivers ?? true, server: nu?.server || (klanten.some((x) => x.servers) ? '1-3' : 'nee') });
  const [bezig, setBezig] = useState(false);
  const loop = useRef('');
  const [st, setSt] = useState(null);
  const kijk = () => { setV(null); setFout(''); setSt(null); const id = `${Date.now()}-${Math.random()}`; loop.current = id;
    api('wu.beheer.vooraf', { keys, id, method: methode }, { quiet: true }).then((r) => { if (loop.current === id) setV(r); }).catch((e) => { if (loop.current === id) setFout(e.message); }); };
  useEffect(() => { kijk(); return () => { loop.current = ''; }; }, [methode]); // eslint-disable-line react-hooks/exhaustive-deps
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
  const doe = async () => { setBezig(true); const r = await act('wu.beheer.zet', { ...f, method: methode, keys: wel.map((x) => x.key) }); setBezig(false); if (r) close(r); };
  const uren = (naam, sl) => <select value={f[sl]} aria-label={naam} onChange={(e) => setF({ ...f, [sl]: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{uur(i)}</option>)}</select>;
  return (
    <>
      <h3>Patchbeheer instellen{klanten.length === 1 ? ` bij ${klanten[0].name}` : ` bij ${kl(klanten.length)}`}</h3>
      <label className="f">Waarmee krijgen de werkplekken updates?</label>
      <div className="wub-kies" role="radiogroup">
        {[['intune', 'Microsoft Intune', 'De updates lopen via een update-ring. Werkplekken die niet in Intune staan, gaan via Datto RMM.', !intuneKan && 'Kan niet: geen computers in Intune.'],
          ['datto', 'Datto RMM', 'Elke werkplek in Datto RMM krijgt de instellingen via Datto. Alleen wie daar niet in staat, blijft bij Intune.', '']].map(([k, l, uit, mag]) => (
            <label key={k} className={methode === k ? 'on' : ''} style={mag ? { opacity: 0.6 } : undefined}><input type="radio" name="ptcmethode" disabled={!!mag || bezig} checked={methode === k} onChange={() => setMethode(k)} /><b>{l}</b><span>{uit}</span>{mag && <small>{mag}</small>}</label>))}
      </div>
      <div className="hint">Servers gaan altijd via Datto RMM.</div>
      {fout ? <Msg kind="err">{fout}</Msg> : !v ? <Loading text={`Vooraf controleren${st ? `: ${st.done} van ${kl(st.total)} klaar` : ` bij ${kl(keys.length)}`}. Er verandert nog niets...`} /> : (
        <>
          {wel.length > 0 && <Msg kind="ok"><span><b>{kl(wel.length)} gecontroleerd en klaar om in te stellen.</b> {!n ? (nog ? '' : 'Nu komen er geen computers bij. De instellingen worden aangepast.') : <>{pc(n)} {n === 1 ? 'krijgt' : 'krijgen'} voortaan automatisch updates{som('new') > 0 && viaDatto > 0 ? ` (${som('new')} via Intune, ${viaDatto} via Datto RMM)` : viaDatto > 0 ? ' via Datto RMM' : ' via Intune'}.</>} Computers die er later bij komen gaan vanzelf mee.</span></Msg>}
          {nog > 0 && <Msg kind="info"><span>Van <b>{pc(nog)}</b> leest de app het patchbeleid uit Datto pas tijdens het instellen, steeds voordat er bij die klant iets verandert. Werkt Datto een computer al bij, dan blijft dat zo; anders gaat hij mee. Bij veel klanten kan dat even duren.</span></Msg>}
          {viaDatto > 0 && v.componentMissing && <Msg kind="warn">Hiervoor is eerst het component Windows-updatebeheer in Datto RMM nodig. {v.componentMissing} Sluit dit venster en kies Klaarzetten bovenaan het scherm; dat hoeft maar één keer.</Msg>}
          {wel.map((x) => (
            <details key={x.key} className="wub-klant" open={wel.length === 1}>
              <summary><b>{x.name}</b> {pc(x.new.length + x.local.length)}{x.servers.length ? `, ${x.servers.length} server${x.servers.length === 1 ? '' : 's'}` : ''}{x.skip.length ? `, ${x.skip.length} uitgezonderd` : ''}{x.exists ? ' (was al ingesteld, wordt aangepast)' : ''}</summary>
              {x.new.length > 0 && <div><b>Via Intune:</b> {x.new.join(', ')}</div>}
              {x.local.length > 0 && <div><b>Via Datto RMM:</b> {x.local.join(', ')}</div>}
              {x.servers.length > 0 && <div><b>Servers, via Datto RMM:</b> {x.servers.join(', ')}</div>}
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
              <div className="ptc-twee">
                <div><label className="f">Werktijd (dan wordt er niet vanzelf herstart)</label>
                  <div className="wu-kies">{uren('Werktijd vanaf', 'from')} tot {uren('Werktijd tot', 'to')}</div>
                  {!tijd && <div className="hint" style={{ color: 'var(--rd)' }}>Het begin moet voor het einde liggen, met hooguit 18 uur ertussen.</div>}
                  <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={f.drivers} onChange={(e) => setF({ ...f, drivers: e.target.checked })} /><span>Ook stuurprogramma's bijwerken</span></label></div>
                {srv > 0 && <div><label className="f">Servers ({srv})</label>
                  <label className="chk"><input type="checkbox" checked={f.server !== 'nee'} onChange={(e) => setF({ ...f, server: e.target.checked ? '1-3' : 'nee' })} /><span>Bijwerken op een vast moment</span></label>
                  {f.server !== 'nee' && <>
                    <div className="wu-kies"><select value={dag} aria-label="Dag voor servers" onChange={(e) => setF({ ...f, server: `${e.target.value}-${sUur}` })}>{DAG.map((x, i) => <option key={x} value={i}>{x}</option>)}</select> om <select value={sUur} aria-label="Uur voor servers" onChange={(e) => setF({ ...f, server: `${dag}-${e.target.value}` })}>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{uur(i)}</option>)}</select></div>
                    <div className="hint" style={{ color: 'var(--rd)' }}>De server herstart dan vanzelf, 15 minuten na het installeren. Controleer dat er op dat moment geen back-up loopt.</div></>}</div>}
              </div>
              <div className="hint">Computers en servers die al een werkend patchbeleid in Datto RMM hebben, blijven daarbij. Nieuwe Windows-versies komen pas na {v.feature} dagen en Windows 10 gaat niet vanzelf naar 11.</div>
            </>)}
        </>)}
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>
        {fout && <button type="button" className="btn p" onClick={kijk}>Opnieuw controleren</button>}
        {wel.length > 0 && <button type="button" className="btn p" disabled={bezig || !tijd} onClick={doe}>{bezig ? 'Starten...' : `Instellen bij ${kl(wel.length)}`}</button>}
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

export async function instellen(klanten, volg) {
  const r = await openModal((close) => <Instellen klanten={klanten} close={close} />, { wide: true });
  if (r) volg();
  return r;
}

/** Wat je per klant kunt doen: instellen, stoppen, niet van toepassing, toegang herstellen. */
export async function klantActie(r, actie, { herlaad, volg }) {
  if (actie === 'instellen') await instellen([r], volg);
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
}
export const taakActie = (t) => (['instellen', 'server'].includes(t.kind) ? 'instellen' : t.kind === 'lezen' ? (['toegang', 'rol'].includes(t.why) ? 'gdap' : t.why === 'fout' ? 'lezen' : '') : '');
