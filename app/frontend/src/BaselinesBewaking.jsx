// Baselines fase 3 en 4: nachtelijke controle, historie en back-ups per klant (met terugzetten) en SharePoint over alle klanten.
// Backend: h_baselinebewaking.py en h_baselinerapport.py. Er worden nooit tickets gemaakt en niets wordt vanzelf hersteld.
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArchiveRestore, CheckCircle2, Clock, Download, FileText, History, RefreshCw, Share2, ShieldAlert, Undo2, UserCog, Wrench } from 'lucide-react';
import { api } from './api.js';
import { ask, Msg, toast } from './overlays.jsx';
import { toonKlus } from './Klus.jsx';
import { Btn, Chip, cx, Leeg, Loading, norm, SearchBox, SubNav } from './ui.jsx';
import { BulkBalk, KpiStrook, relatief } from './Rijk.jsx';
import { Bevestig, JsonBlok, klusKlaar } from './baselinesDeel.jsx';

const DAG = (s) => { try { return new Date(s).toLocaleDateString('nl-NL', { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' }); } catch { return s; } };
const TIJD = (s) => { try { return new Date(s).toLocaleString('nl-NL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); } catch { return s; } };

// ------------------------------------------------------------------------------------------ balk boven het overzicht
export function NachtBalk({ laad }) {
  const [d, setD] = useState(null);
  const lees = () => api('bl.nacht.status', {}, { quiet: true }).then(setD).catch(() => {});
  useEffect(() => { lees(); const t = setInterval(lees, 60000); return () => clearInterval(t); }, []);
  const nu = async () => {
    if (!await ask('Nu bij alle klanten met een baseline een back-up maken en controleren wat er sinds de vorige keer is veranderd? Dit verandert niets bij de klanten.', 'Starten')) return;
    const k = await api('bl.nacht.nu', {});
    await toonKlus(k, { kolommen: [['n', 'Uitkomst']], csv: 'baselines-controle' });
    lees(); laad();
  };
  if (!d) return null;
  return (
    <div className="bl-nacht">
      <Clock size={16} />
      {d.running ? <span>De controle van vannacht loopt nog ({d.by || 'een collega'}).</span>
        : d.checked ? <span>Laatste controle en back-up: <b>{relatief(d.checked).t}</b> ({d.customers} klant{d.customers === 1 ? '' : 'en'}{d.withNew ? `, ${d.withNew} met nieuwe afwijkingen` : ''}{d.errors ? `, ${d.errors} niet gelukt` : ''}).</span>
          : <span>Nog geen nachtelijke controle gedaan. Elke nacht vanaf {String(d.hourFrom).padStart(2, '0')}:00 doet de eerste app die openstaat een back-up en controle van alle klanten met een baseline.</span>}
      <span className="sp" />
      <Btn s icon={RefreshCw} onClick={nu}>Nu back-up en controle</Btn>
    </div>);
}

// ------------------------------------------------------------------------------------------ historie per klant
const SOORT_EV = {
  ga: ['Nieuwe Global Admin', 'r', ShieldAlert], afwijking: ['Nieuwe afwijking', 'r', AlertTriangle], hersteld: ['Weer in orde', 'g', CheckCircle2],
  wijziging: ['Wijziging', 'b', History], herstel: ['Hersteld met de app', 'g', Wrench], teruggezet: ['Teruggezet uit back-up', 'g', ArchiveRestore],
  handmatig: ['Organisatorisch', 'b', UserCog],
};

export function Historie({ tid }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [filter, setFilter] = useState('');
  useEffect(() => { api('bl.historie', { tid }, { quiet: true }).then(setD).catch((e) => setFout(String(e.message || e))); }, [tid]);
  if (fout) return <Msg kind="err">{fout}</Msg>;
  if (!d) return <Loading text="Historie lezen..." />;
  const ev = d.events.filter((x) => !filter || (filter === 'ernstig' ? x.serious : x.kind === filter));
  if (!d.events.length) return <Leeg klein icon={History} titel="Nog geen historie" uitleg="Na de eerste nachtelijke controle (of Nu back-up en controle) staat hier wat er bij deze klant verandert: nieuwe afwijkingen, wijzigingen in policies en wie ze deed, herstellen en terugzetten." />;
  return (
    <div className="bl-hist">
      <div className="bl-balk">
        <SubNav value={filter} onChange={setFilter} items={[['', 'Alles'], ['ernstig', 'Ernstig'], ['afwijking', 'Afwijkingen'], ['wijziging', 'Wijzigingen'], ['herstel', 'Hersteld']]} />
      </div>
      {!ev.length && <div className="wu-leeg">Niets met dit filter.</div>}
      <ol className="bl-tijdlijn">
        {ev.map((x) => {
          const [l, k, I] = SOORT_EV[x.kind] || ['Gebeurtenis', 'mu', History];
          return (
            <li key={x.id} className={cx(x.serious && 'ernstig')}>
              <span className={cx('bl-stip', k)}><I size={13} /></span>
              <div>
                <div className="bl-r1"><b>{x.text}</b><Chip k={x.serious ? 'r' : k}>{l}</Chip><span className="sp" /><small className="mu" title={TIJD(x.at)}>{relatief(x.at).t}{x.who ? ` · ${x.who}` : ''}</small></div>
                {x.details?.length > 0 && (
                  <details open={x.details.length <= 4}><summary className="mu">{x.details.length} detail{x.details.length === 1 ? '' : 's'}</summary>
                    <ul>{x.details.map((t, i) => <li key={i}>{t}</li>)}</ul></details>)}
              </div>
            </li>);
        })}
      </ol>
    </div>);
}

// ------------------------------------------------------------------------------------------ back-ups per klant
export function Backups({ tid, naam }) {
  const [datums, setDatums] = useState(null);
  const [datum, setDatum] = useState('');
  const [b, setB] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [obj, setObj] = useState(null);   // {kind, id}
  useEffect(() => {
    api('bl.backups', { tid }, { quiet: true }).then((r) => { setDatums(r.dates); setDatum(r.dates[0] || ''); }).catch((e) => setFout(String(e.message || e)));
  }, [tid]);
  useEffect(() => {
    if (!datum) return;
    setB(null); setObj(null);
    api('bl.backup', { tid, date: datum }, { quiet: true }).then(setB).catch((e) => setFout(String(e.message || e)));
  }, [tid, datum]);
  if (fout) return <Msg kind="err">{fout}</Msg>;
  if (!datums) return <Loading text="Back-ups zoeken..." />;
  if (!datums.length) return <Leeg klein icon={ArchiveRestore} titel="Nog geen back-up" uitleg="Elke nacht maakt de app van klanten met een baseline een back-up van voorwaardelijke toegang, locaties, Intune-beleid en de belangrijkste tenantinstellingen (30 dagen, daarna één per maand voor een jaar)." />;
  if (obj) return <BackupObject tid={tid} datum={datum} obj={obj} terug={() => setObj(null)} />;
  const exporteer = async () => { const r = await api('bl.backup.export', { tid, date: datum }); toast(`Opgeslagen: ${r.path}`, 'ok'); };
  const zicht = (b?.policies || []).filter((x) => !q || norm(`${x.name} ${x.kindText}`).includes(norm(q)));
  const per = [...new Set(zicht.map((x) => x.kindText))];
  return (
    <div className="bl-back">
      <div className="bl-balk">
        <select value={datum} onChange={(e) => setDatum(e.target.value)} aria-label="Back-up kiezen">
          {datums.map((x) => <option key={x} value={x}>{DAG(x)}</option>)}
        </select>
        <SearchBox value={q} onChange={setQ} placeholder="Policy zoeken..." />
        <span className="sp" />
        <Btn s icon={Download} onClick={exporteer} disabled={!b}>Exporteren (JSON)</Btn>
      </div>
      {!b ? <Loading text="Back-up lezen..." /> : (
        <>
          <p className="mu">Back-up van {naam} gemaakt {TIJD(b.at)}{b.product ? ` (${b.product})` : ''}. Klik op een policy om hem te vergelijken met nu en eventueel terug te zetten.</p>
          <div className="bl-instel">{b.settings.map((s) => <Chip key={s.key} k={s.present ? 'g' : 'mu'}>{s.title}</Chip>)}</div>
          {per.map((p) => (
            <section key={p} className="bl-regels"><h4>{p}</h4>
              {zicht.filter((x) => x.kindText === p).map((x, i) => x.error ? <Msg key={i} kind="warn">Niet gelezen: {x.error}</Msg> : (
                <button key={x.id} type="button" className="bl-regel klik" onClick={() => setObj({ kind: x.kind, id: x.id })}>
                  <div className="bl-r1"><b>{x.name}</b>{x.state && <Chip k={x.state === 'enabled' ? 'g' : x.state === 'disabled' ? 'mu' : 'o'}>{x.state === 'enabled' ? 'Aan' : x.state === 'disabled' ? 'Uit' : 'Alleen rapporteren'}</Chip>}
                    <span className="sp" />{x.modified && <small className="mu">gewijzigd {relatief(x.modified).t}</small>}</div>
                </button>))}
            </section>))}
          {!zicht.length && <div className="wu-leeg">Geen policies in deze back-up{q ? ' met deze zoekterm' : ''}.</div>}
        </>)}
    </div>);
}

function BackupObject({ tid, datum, obj, terug }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [toon, setToon] = useState('verschil');
  const lees = () => { setD(null); api('bl.backup.object', { tid, date: datum, ...obj }, { quiet: true }).then(setD).catch((e) => setFout(String(e.message || e))); };
  useEffect(lees, [tid, datum, obj.kind, obj.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [vraag, setVraag] = useState(false);
  const [bezig, setBezig] = useState(false);
  const zetTerug = async () => {
    setBezig(true);
    try {
      const r = await api('bl.herstel', { tid, date: datum, ...obj });
      toast(`Teruggezet: ${r.text}`, 'ok');
      setVraag(false); lees();
    } catch (e) { toast(String(e.message || e), 'e'); } finally { setBezig(false); }
  };
  return (
    <div className="bl-back">
      <div className="bl-balk"><Btn s icon={Undo2} onClick={terug}>Terug naar de back-up</Btn><span className="sp" />
        {d && !vraag && <Btn s v="p" icon={ArchiveRestore} disabled={d.same} onClick={() => setVraag(true)}>{d.exists ? 'Terugzetten' : 'Opnieuw aanmaken'}</Btn>}</div>
      {d && vraag && (
        <Bevestig ok={zetTerug} nee={() => setVraag(false)} okTekst={bezig ? 'Bezig...' : 'Ja, terugzetten'} bezig={bezig}>
          <b>{d.name}</b> terugzetten zoals in de back-up van {DAG(datum)}? {d.exists ? 'De huidige versie wordt overschreven.' : 'Hij bestaat niet meer en wordt opnieuw aangemaakt.'}{' '}
          Groepen en locaties gaan terug op id; bestaan die niet meer, dan meldt Microsoft dat.
          {d.backup?.state === 'enabled' && obj.kind === 'ca' && <><br /><b>Let op:</b> dit beleid voor voorwaardelijke toegang stond in de back-up aan en komt meteen weer aan.</>}
        </Bevestig>)}
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading text="Vergelijken met de huidige stand..." /> : (
        <>
          <h4 style={{ margin: '4px 0' }}>{d.kindText}: {d.name}</h4>
          {!d.exists ? <Msg kind="warn">Bestaat nu niet meer bij de klant (verwijderd of hernoemd).</Msg>
            : d.same ? <Msg kind="info">Gelijk aan de huidige stand: er is niets terug te zetten.</Msg>
              : <Msg kind="info">Verschilt van nu op: {d.diff.join(', ')}</Msg>}
          <SubNav value={toon} onChange={setToon} items={[['verschil', 'Naast elkaar'], ['backup', 'Back-up'], ['nu', 'Nu']]} />
          {toon === 'verschil' ? (
            <div className="bl-naast"><div><h5>Back-up {DAG(datum)}</h5><JsonBlok data={d.backup} max="40vh" /></div>
              <div><h5>Nu</h5>{d.current ? <JsonBlok data={d.current} max="40vh" /> : <p className="mu">Bestaat niet meer.</p>}</div></div>)
            : <JsonBlok data={toon === 'backup' ? d.backup : d.current} />}
        </>)}
    </div>);
}

// ------------------------------------------------------------------------------------------ SharePoint over alle klanten
export function SharePoint({ ov }) {
  const [tids, setTids] = useState(null);
  const [res, setRes] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('');
  const [gekozen, setGekozen] = useState(new Set());
  const klanten = (ov?.customers || []).filter((k) => k.access !== false);
  const met = klanten.filter((k) => k.baselines.length);
  const lees = async (ids) => {
    const k = await api('bl.sp.overzicht', { tids: ids });
    const r = await klusKlaar(k, { kolommen: [['n', 'Sites']] });
    setRes((r?.resultaten || []).filter((x) => x.ok)); setGekozen(new Set());
  };
  const opties = res?.find((x) => x.options?.length)?.options || [];
  const sites = useMemo(() => (res || []).flatMap((r) => r.sites.map((s) => ({ ...s, tid: r.tid, klant: r.naam || r.name || '', tenantSharing: r.tenantSharing }))), [res]);
  if (!res) {
    return (
      <div className="bl-keuzes">
        <p>Bekijk de sites van meerdere klanten tegelijk: wie deelt met iedereen (anonieme links), sites zonder eigenaar en sites die bijna vol zijn. Daarna kun je de deelinstelling van gekozen sites in één keer aanpassen.</p>
        <Msg kind="info">De SharePoint-beheer-API werkt via GDAP (rol SharePoint Administrator). Inhoud van sites (bestanden, mapmachtigingen) laat Microsoft niet toe via GDAP; daarvoor blijft het beheeraccount van de klant nodig.</Msg>
        <div className="bl-balk">
          <Btn v="p" icon={Share2} disabled={!met.length} onClick={() => lees(met.map((k) => k.id))}>Klanten met een baseline ({met.length})</Btn>
          <Btn icon={Share2} onClick={() => setTids(new Set())}>Klanten kiezen</Btn>
        </div>
        {tids && (
          <>
            <div className="wu-kader" style={{ maxHeight: '46vh' }}>
              <table className="vastkop"><tbody>{klanten.map((k) => (
                <tr key={k.id} className={cx('klik', tids.has(k.id) && 'on')} onClick={() => setTids((o) => { const x = new Set(o); x.has(k.id) ? x.delete(k.id) : x.add(k.id); return x; })}>
                  <td style={{ width: 30 }}><input type="checkbox" readOnly checked={tids.has(k.id)} aria-label={k.name} /></td><td><b>{k.name}</b></td><td className="mu">{k.domain}</td></tr>))}</tbody></table>
            </div>
            <div className="bl-balk"><span className="sp" /><Btn v="p" disabled={!tids.size} onClick={() => lees([...tids])}>Sites lezen bij {tids.size} klant(en)</Btn></div>
          </>)}
      </div>);
  }
  const zicht = sites.filter((s) => (!q || norm(`${s.title} ${s.url} ${s.klant} ${s.owner}`).includes(norm(q)))
    && (filter === 'iedereen' ? s.sharing === 2 : filter === 'eigenaar' ? !s.owner && !s.system : filter === 'vol' ? s.maxMb && s.usedMb >= 0.9 * s.maxMb : true));
  const sleutel = (s) => `${s.tid}|${s.url}`;
  const zet = async (waarde) => {
    const items = sites.filter((s) => gekozen.has(sleutel(s))).map((s) => ({ tid: s.tid, url: s.url }));
    const label = opties.find((o) => o.value === waarde)?.label || waarde;
    if (!await ask(`Delen voor ${items.length} site(s) instellen op '${label}'? Een site kan niet ruimer delen dan de instelling van de hele tenant.`, 'Instellen')) return;
    const k = await api('bl.sp.delen', { items, value: waarde });
    await toonKlus(k, { kolommen: [['n', 'Aangepast']] });
    lees([...new Set(res.map((r) => r.tid))]);
  };
  const kies = (lijst, aan) => setGekozen((o) => { const n = new Set(o); lijst.forEach((s) => (aan ? n.add(sleutel(s)) : n.delete(sleutel(s)))); return n; });
  const tel = (f) => sites.filter(f).length;
  return (
    <>
      <KpiStrook items={[
        { key: 'k', l: 'Klanten', n: res.length },
        { key: 's', l: 'Sites', n: sites.length, onClick: () => setFilter(''), on: !filter },
        { key: 'i', l: 'Delen met iedereen', n: tel((s) => s.sharing === 2), k: 'r', stil: !tel((s) => s.sharing === 2), onClick: () => setFilter('iedereen'), on: filter === 'iedereen' },
        { key: 'e', l: 'Zonder eigenaar', n: tel((s) => !s.owner && !s.system), k: 'o', stil: !tel((s) => !s.owner && !s.system), onClick: () => setFilter('eigenaar'), on: filter === 'eigenaar' },
        { key: 'v', l: 'Bijna vol', n: tel((s) => s.maxMb && s.usedMb >= 0.9 * s.maxMb), k: 'o', onClick: () => setFilter('vol'), on: filter === 'vol' },
      ]} />
      <div className="bl-balk"><SearchBox value={q} onChange={setQ} placeholder="Site, klant of eigenaar..." /><span className="sp" />
        <Btn s icon={RefreshCw} onClick={() => lees([...new Set(res.map((r) => r.tid))])}>Opnieuw lezen</Btn><Btn s onClick={() => setRes(null)}>Andere klanten</Btn></div>
      {gekozen.size > 0 && (
        <BulkBalk n={gekozen.size} wis={() => setGekozen(new Set())}>
          <span>Delen:</span>{opties.map((o) => <Btn key={o.value} s v={o.value === 0 ? 'p' : ''} onClick={() => zet(o.value)}>{o.label}</Btn>)}
        </BulkBalk>)}
      <div className="wu-kader">
        <table className="vastkop">
          <thead><tr><th><input type="checkbox" aria-label="Alle zichtbare sites" checked={!!zicht.length && zicht.every((s) => gekozen.has(sleutel(s)))} onChange={(e) => kies(zicht, e.target.checked)} /></th>
            <th>Site</th><th>Klant</th><th>Delen</th><th>Eigenaar</th><th className="r">Gebruikt</th><th>Laatst gewijzigd</th></tr></thead>
          <tbody>{zicht.slice(0, 500).map((s) => (
            <tr key={sleutel(s)} className={cx('klik', gekozen.has(sleutel(s)) && 'on')} onClick={() => kies([s], !gekozen.has(sleutel(s)))}>
              <td><input type="checkbox" readOnly checked={gekozen.has(sleutel(s))} aria-label={s.title} /></td>
              <td><b>{s.title}</b><small className="bl-sub">{s.url.replace(/^https:\/\//, '')}</small></td>
              <td>{s.klant}</td>
              <td>{s.sharing === 2 ? <Chip k="r">{s.sharingText}</Chip> : <Chip k={s.sharing === 0 ? 'g' : 'mu'}>{s.sharingText}</Chip>}</td>
              <td title={(s.owners || []).join(', ') || undefined}>{s.owner || (s.system ? <Chip>systeem</Chip> : <Chip k="o">{s.groupId ? 'groep zonder eigenaar' : 'geen'}</Chip>)}</td>
              <td className="r">{(s.usedMb / 1024).toFixed(1)} GB{s.maxMb && s.usedMb >= 0.9 * s.maxMb ? <> <Chip k="o">bijna vol</Chip></> : ''}</td>
              <td>{s.modified ? relatief(s.modified).t : ''}</td></tr>))}</tbody>
        </table>
        {zicht.length > 500 && <div className="wu-leeg">Eerste 500 van {zicht.length}; zoek om te verfijnen.</div>}
        {!zicht.length && <div className="wu-leeg">Geen sites met dit filter.</div>}
      </div>
    </>);
}

// ------------------------------------------------------------------------------------------ rapporten
export async function rapportPdf(tid) {
  const r = await api('bl.rapport.pdf', { tid, days: 90 });
  toast(`Rapport opgeslagen en geopend: ${r.path}`, 'ok');
}

export async function rapportenAlle(tids) {
  const k = await api('bl.rapport.alle', { tids, days: 90 });
  await toonKlus(k, { kolommen: [['n', 'Bestand']], csv: 'baselinerapporten' });
  if (k?.folder) toast(`Rapporten staan in ${k.folder}`, 'ok');
}

export const RapportKnop = ({ tid }) => <Btn icon={FileText} onClick={() => rapportPdf(tid)} title="Klantrapport als PDF: score per baseline, aandachtspunten, alle onderdelen met normverwijzing, organisatorische maatregelen en wijzigingen van de afgelopen 90 dagen">Rapport (PDF)</Btn>;
