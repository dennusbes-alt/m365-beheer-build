// v2.162 Beveiliging > Baselines (vervangt Inforcer): per klant een of meer baselines (pakketten Basis / Extra Veilig / Extra Veilig++,
// normenkaders NIS2 / NEN 7510 / IBP, eigen baselines), score en afwijkingen van alle klanten in één overzicht, per klant of in bulk
// herstellen (altijd met een klik en eerst een voorbeeld; nooit automatisch, nooit tickets) of een afwijking bewust accepteren.
// Elke nacht back-up en controle (historie, terugzetten), SharePoint over alle klanten en klantrapporten (PDF).
// Uitrollen laat altijd eerst per klant zien wat er verandert (live gemeten). Voorwaardelijke toegang komt eerst als 'Alleen rapporteren';
// na een week toont 'Aanmeldingen controleren' wie geblokkeerd zou worden, daarna aanzetten met één klik. Backend: h_baselines.py.
import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ArrowRight, CheckCircle2, FileText, Layers, Play, RefreshCw, Rocket, ShieldAlert, ShieldCheck, Undo2, Users, Wrench } from 'lucide-react';
import { api } from './api.js';
import { startTab } from './store.jsx';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { toonKlus } from './Klus.jsx';
import { Btn, Check, Chip, cx, Leeg, Loading, norm, SearchBox, SubNav } from './ui.jsx';
import { BulkBalk, Hero, KpiStrook, relatief } from './Rijk.jsx';
import { OrgChip, Score, SOORT, StatusChip, useKlusStand, Voorbeeld, VOLG } from './baselinesDeel.jsx';
import { Catalogus } from './BaselinesBeheer.jsx';
import { Overzetten } from './BaselinesOverzetten.jsx';
import { Backups, Historie, NachtBalk, rapportenAlle, rapportPdf, SharePoint } from './BaselinesBewaking.jsx';

export default function Baselines({ klanten }) {
  const [tab, setTab] = useState(() => startTab('baselines', 'overzicht'));
  const [cat, setCat] = useState(null);
  const [ov, setOv] = useState(null);
  const [uitrol, setUitrol] = useState(null);   // {baseline, tids} voorinvulling voor de wizard
  const [herstel, setHerstel] = useState(null); // {tids} afwijkingen herstellen in bulk
  const lijst = (klanten || []).map((k) => ({ id: k.id, name: k.name, domain: k.domain, access: k.access !== false }));
  const laad = () => api('bl.overzicht', { customers: lijst }, { quiet: true }).then(setOv).catch((e) => setOv({ fout: String(e.message || e) }));
  const laadCat = () => api('bl.catalogus', {}, { quiet: true }).then(setCat).catch((e) => setCat((o) => o || { fout: String(e.message || e) }));
  const herlaad = () => { laadCat(); laad(); };
  useEffect(() => { laadCat(); }, []);
  useEffect(() => { laad(); }, [lijst.length]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const f = () => laad(); window.addEventListener('jd-klus-klaar', f); return () => window.removeEventListener('jd-klus-klaar', f); }, []);
  const naarUitrollen = (v) => { setUitrol({ ...v, t: Date.now() }); setTab('uitrollen'); };
  const naarHerstel = (tids) => { setHerstel({ tids, t: Date.now() }); setTab('herstel'); };
  if (cat?.fout) return <div className="bl"><Msg kind="err">{cat.fout}</Msg><Btn icon={RefreshCw} onClick={() => { setCat(null); herlaad(); }}>Opnieuw</Btn></div>;
  return (
    <div className="bl">
      <Hero icon={ShieldCheck} titel="Baselines" sub="Vaste inrichting per klant: meten, vergelijken, herstellen en uitrollen. Wat de licentie van een klant niet kan, telt niet mee." />
      <SubNav value={tab === 'herstel' ? 'overzicht' : tab} onChange={setTab} items={[['overzicht', 'Overzicht klanten'], ['baselines', 'Baselines'], ['uitrollen', 'Uitrollen'], ['overzetten', 'Overzetten'], ['sharepoint', 'SharePoint']]} />
      {!cat ? <Loading /> : tab === 'overzicht' ? <Overzicht cat={cat} ov={ov} laad={laad} naarUitrollen={naarUitrollen} naarHerstel={naarHerstel} />
        : tab === 'baselines' ? <Catalogus cat={cat} ov={ov} naarUitrollen={naarUitrollen} herlaad={herlaad} />
          : tab === 'sharepoint' ? <SharePoint ov={ov} />
            : tab === 'overzetten' ? <Overzetten ov={ov} />
            : tab === 'herstel' ? <HerstelBulk key={herstel?.t || 0} cat={cat} ov={ov} tids={herstel?.tids || []} klaar={() => { laad(); setTab('overzicht'); }} />
              : <Wizard key={uitrol?.t || 0} cat={cat} ov={ov} start={uitrol} klaar={() => { laad(); setTab('overzicht'); }} />}
    </div>);
}

// ------------------------------------------------------------------------------------------ overzicht
function Overzicht({ cat, ov, laad, naarUitrollen, naarHerstel }) {
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('');
  const [bl, setBl] = useState('');
  const [gekozen, setGekozen] = useState(new Set());
  if (!ov) return <Loading text="Overzicht laden..." />;
  if (ov.fout) return <Msg kind="err">{ov.fout}<div className="btns" style={{ marginTop: 8 }}><Btn s icon={RefreshCw} onClick={() => laad()}>Opnieuw</Btn></div></Msg>;
  const klanten = ov.customers || [];
  const met = klanten.filter((k) => k.baselines.length);
  const scores = met.flatMap((k) => k.baselines.map((b) => b.score)).filter((s) => s != null);
  const gem = scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : null;
  const afw = met.filter((k) => k.deviations.length).length;
  const rapp = met.filter((k) => k.report.length).length;
  const zonder = klanten.filter((k) => !k.baselines.length).length;
  const nooit = met.filter((k) => !k.measured).length;
  const ernstig = met.filter((k) => k.serious.length).length;
  const drift = met.filter((k) => k.drift.length || k.changes).length;
  const zicht = klanten.filter((k) => (!q || norm(k.name + ' ' + k.domain).includes(norm(q)))
    && (!bl || k.baselines.some((b) => b.id === bl))
    && (filter === 'afw' ? k.deviations.length : filter === 'ernstig' ? k.serious.length : filter === 'drift' ? k.drift.length || k.changes : filter === 'rapport' ? k.report.length : filter === 'zonder' ? !k.baselines.length : filter === 'nooit' ? k.baselines.length && !k.measured : filter === 'met' ? k.baselines.length : true));
  const zet = (f) => setFilter((o) => (o === f ? '' : f));
  const kies = (ids, aan) => setGekozen((o) => { const n = new Set(o); ids.forEach((i) => (aan ? n.add(i) : n.delete(i))); return n; });
  const ids = [...gekozen];
  const meten = async (tids) => { const k = await api('bl.meten', { tids }); await toonKlus(k, { kolommen: [['deviations', 'Afwijkingen'], ['product', 'Licentie']] }); laad(); };
  return (
    <>
      <KpiStrook items={[
        { key: 'met', l: 'Klanten', n: met.length, title: 'Klanten met een baseline', onClick: () => zet('met'), on: filter === 'met' },
        { key: 'gem', l: 'Score', n: gem == null ? '-' : `${gem}%`, balk: gem ?? undefined, k: gem == null ? undefined : gem >= 90 ? 'g' : gem >= 70 ? 'o' : 'r' },
        { key: 'afw', l: 'Afwijkingen', n: afw, k: 'r', stil: !afw, onClick: () => zet('afw'), on: filter === 'afw' },
        { key: 'ern', l: 'Ernstig', n: ernstig, k: 'r', stil: !ernstig, onClick: () => zet('ernstig'), on: filter === 'ernstig', title: 'Bijvoorbeeld MFA, voorwaardelijke toegang, Security Defaults of een nieuwe Global Admin' },
        { key: 'drift', l: 'Gewijzigd', n: drift, k: 'o', stil: !drift, onClick: () => zet('drift'), on: filter === 'drift', title: 'Nieuwe afwijkingen of wijzigingen in policies sinds de vorige back-up' },
        { key: 'rap', l: 'CA rapporteert', n: rapp, k: 'o', stil: !rapp, onClick: () => zet('rapport'), on: filter === 'rapport', title: 'Voorwaardelijke toegang staat nog op alleen rapporteren: aanmeldingen controleren en aanzetten' },
        nooit > 0 && { key: 'nooit', l: 'Niet gemeten', n: nooit, onClick: () => zet('nooit'), on: filter === 'nooit' },
        { key: 'zonder', l: 'Zonder baseline', n: zonder, stil: !zonder, onClick: () => zet('zonder'), on: filter === 'zonder', groep: true },
      ]} />
      <div className="bl-balk">
        <SearchBox value={q} onChange={setQ} placeholder="Klant zoeken..." />
        <select value={bl} onChange={(e) => setBl(e.target.value)} aria-label="Filter op baseline">
          <option value="">Alle baselines</option>
          {['pakket', 'norm', 'eigen'].map((s) => { const l = cat.baselines.filter((b) => b.kind === s); return l.length ? <optgroup key={s} label={SOORT[s]}>{l.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</optgroup> : null; })}
        </select>
        <span className="sp" />
        <Btn icon={FileText} onClick={() => rapportenAlle([])} disabled={!met.length} title="Klantrapport (PDF) voor elke klant met een baseline, in één map in Downloads">Alle rapporten</Btn>
        <Btn icon={RefreshCw} onClick={() => meten([])} disabled={!met.length} title="Alle klanten met een baseline opnieuw meten">Alles meten</Btn>
        <Btn v="p" icon={Wrench} onClick={() => naarHerstel(met.filter((k) => k.deviations.length).map((k) => k.id))} disabled={!afw} title="Voor alle klanten met afwijkingen eerst bekijken wat er verandert, daarna herstellen">Afwijkingen herstellen</Btn>
      </div>
      <NachtBalk laad={laad} />
      {gekozen.size > 0 && (
        <BulkBalk n={gekozen.size} wis={() => setGekozen(new Set())}>
          <Btn s icon={Layers} onClick={() => toewijzen(cat, ids, laad).then(() => setGekozen(new Set()))}>Baselines toewijzen</Btn>
          <Btn s icon={RefreshCw} onClick={() => meten(ids)}>Meten</Btn>
          <Btn s icon={FileText} onClick={() => rapportenAlle(ids)}>Rapporten</Btn>
          <Btn s icon={Rocket} onClick={() => naarUitrollen({ tids: ids })}>Uitrollen</Btn>
          <Btn s v="p" icon={Wrench} onClick={() => naarHerstel(ids)}>Afwijkingen herstellen</Btn>
        </BulkBalk>)}
      {!klanten.length ? <Leeg titel="Nog geen klanten" uitleg="Het klantenoverzicht wordt nog geladen." /> : (
        <div className="wu-kader">
          <table className="vastkop">
            <thead><tr>
              <th><input type="checkbox" aria-label="Alle zichtbare klanten selecteren" checked={!!zicht.length && zicht.every((k) => gekozen.has(k.id))} onChange={(e) => kies(zicht.map((k) => k.id), e.target.checked)} /></th>
              <th>Klant</th><th>Licentie</th><th>Baselines en score</th><th className="r">Open afwijkingen</th><th>Sinds vannacht</th><th>Gemeten</th>
            </tr></thead>
            <tbody>
              {zicht.map((k) => (
                <tr key={k.id} className={cx('klik', gekozen.has(k.id) && 'on')} onClick={() => klantDetail(k.id, k.name, cat, laad)}>
                  <td><input type="checkbox" checked={gekozen.has(k.id)} aria-label={`${k.name} selecteren`} onClick={(e) => e.stopPropagation()} onChange={(e) => kies([k.id], e.target.checked)} /></td>
                  <td><b>{k.name}</b>{k.domain && <small className="bl-sub">{k.domain}</small>}</td>
                  <td>{k.product || <span className="mu">-</span>}</td>
                  <td>{k.baselines.length ? <div className="bl-scores">{k.baselines.map((b) => <span key={b.id} className="bl-sc"><small>{b.name}</small><Score s={b.score} klein />{b.org && <OrgChip org={b.org} />}</span>)}</div>
                    : <Btn s onClick={(e) => { e.stopPropagation(); toewijzen(cat, [k.id], laad); }}>Toewijzen</Btn>}</td>
                  <td className="r">{k.deviations.length ? <Chip k="r">{k.deviations.length}</Chip> : k.measured ? <Chip k="g">0</Chip> : ''}
                    {k.serious.length > 0 && <Chip k="r" title="Ernstige afwijkingen"><ShieldAlert size={11} style={{ verticalAlign: -1 }} /> {k.serious.length} ernstig</Chip>}
                    {k.report.length > 0 && <Chip k="o" title="Voorwaardelijke toegang staat nog op alleen rapporteren">{k.report.length} rapport</Chip>}</td>
                  <td>{k.drift.length > 0 && <Chip k="r" title="Nieuwe afwijkingen sinds de vorige controle">{k.drift.length} nieuw</Chip>}
                    {k.changes > 0 && <Chip k="o" title="Wijzigingen in policies of instellingen sinds de vorige back-up">{k.changes} gewijzigd</Chip>}
                    {!k.drift.length && !k.changes && k.backup ? <span className="mu">geen</span> : ''}</td>
                  <td>{k.measured ? relatief(k.measured).t : <span className="mu">nooit</span>}</td>
                </tr>))}
            </tbody>
          </table>
          {!zicht.length && <div className="wu-leeg">Geen klanten met dit filter.</div>}
        </div>)}
    </>);
}

function toewijzen(cat, tids, laad) {
  return openModal((close) => <Toewijzen cat={cat} n={tids.length} close={close} />).then(async (r) => {
    if (!r) return;
    await api('bl.toewijzen', { tids, baselines: r.ids, mode: r.mode });
    toast(r.mode === 'remove' ? 'Baselines weggehaald.' : 'Baselines toegewezen. Meet de klanten om de score te zien.', 'ok');
    laad();
  });
}

function Toewijzen({ cat, n, close }) {
  const [ids, setIds] = useState(new Set());
  const [mode, setMode] = useState('add');
  const z = (id) => setIds((o) => { const x = new Set(o); x.has(id) ? x.delete(id) : x.add(id); return x; });
  return (
    <>
      <h3>Baselines toewijzen aan {n} klant{n === 1 ? '' : 'en'}</h3>
      <p className="mu">Toewijzen verandert niets bij de klant: het bepaalt alleen waartegen de app meet. Uitrollen doe je daarna apart.</p>
      {cat.baselines.map((b) => (
        <Check key={b.id} checked={ids.has(b.id)} onChange={() => z(b.id)}><b>{b.name}</b> <small className="mu">{Object.keys(b.rules).length} onderdelen</small></Check>))}
      <div className="bl-modus">
        {[['add', 'Toevoegen aan wat er al is'], ['set', 'Vervangen (alleen deze)'], ['remove', 'Weghalen']].map(([k, l]) => (
          <label key={k}><input type="radio" name="blmodus" checked={mode === k} onChange={() => setMode(k)} /> {l}</label>))}
      </div>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!ids.size && mode !== 'set'} onClick={() => close({ ids: [...ids], mode })}>Opslaan</Btn></div>
    </>);
}

// ------------------------------------------------------------------------------------------ klantdetail
// Er is één venster tegelijk: na herstellen, accepteren of aanmeldingen controleren gaat het klantvenster daarom opnieuw open.
function klantDetail(tid, naam, cat, laad, deel = 'regels') {
  const opnieuw = (nu = deel) => { laad(); klantDetail(tid, naam, cat, laad, nu); };
  return openModal((close) => <KlantDetail tid={tid} naam={naam} cat={cat} close={close} opnieuw={opnieuw} deel={deel} />, { wide: true }).then(() => laad());
}

function KlantDetail({ tid, naam, cat, close, opnieuw, deel: deelStart }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [toon, setToon] = useState('open');
  const [deel, setDeel] = useState(deelStart || 'regels');
  const [logt, setLogt] = useState(false);
  const lees = () => { setD(null); setFout(''); api('bl.klant', { tid }, { quiet: true }).then(setD).catch((e) => setFout(String(e.message || e))); };
  useEffect(lees, [tid]); // eslint-disable-line react-hooks/exhaustive-deps
  const herstel = async (regels) => {
    const r = regels.map((k) => d.rules.find((x) => x.key === k)).filter(Boolean);
    const ca = r.some((x) => x.ca);
    const ok = await ask(<div className="bl-bev">
      <p>Dit verandert bij <b>{d.name}</b>:</p>
      <ul>{r.map((x) => <li key={x.key}><b>{x.title}</b>: {x.what}<br /><small className="mu">Medewerkers merken: {x.notice}</small>{x.product === 'Intune' && <><br /><small className="mu">Nu: {x.text}</small></>}</li>)}</ul>
      {ca && <Msg kind="info">Voorwaardelijke toegang komt eerst op <b>alleen rapporteren</b>. Dat kijkt alleen mee en blokkeert nog niemand. {d.breakglass?.length ? `Het noodaccount (${d.breakglass.map((x) => x.upn).join(', ')}) en de beheerders van Justdata (GDAP) blijven erbuiten.` : 'De beheerders van Justdata (GDAP) blijven erbuiten. Er is nog geen noodaccount; dat kies je pas bij het aanzetten.'} Aanzetten doe je daarna bij <b>Aanmeldingen controleren</b>.</Msg>}
    </div>, regels.length > 1 ? `${regels.length} onderdelen herstellen` : 'Herstellen', false, 'Herstellen');
    if (!ok) { opnieuw(); return; }
    const k = await api('bl.uitrollen', { tids: [tid], rules: regels });
    await toonKlus(k, { kolommen: [['n', 'In orde']] });
    opnieuw();
  };
  // instellingen waar Microsoft het Justdata-account voor weigert (GDAP-rol ontbreekt): inloggen met een beheerder van de klant en opnieuw toepassen
  const klantLogin = async (keys) => {
    setLogt(true);
    try {
      const r = await api('bl.klantlogin', { tid }, { msg: 'Inloggen met een Global Administrator van de klant (browser)...' });
      toast(`Ingelogd met ${r.account}. Alleen in deze sessie.`, 'ok');
      await herstel(keys);
    } catch { /* de melding staat al op het scherm */ } finally { setLogt(false); }
  };
  const accepteer = async (x) => {
    const reden = await openModal((c) => <Reden regel={x} close={c} />);
    if (!reden) { opnieuw(); return; }
    await api('bl.accepteer', { tid, key: x.key, reason: reden });
    toast('Geaccepteerd: telt nu als in orde.', 'ok');
    opnieuw();
  };
  const terug = async (x) => { await api('bl.accepteer', { tid, key: x.key, remove: true }); lees(); };
  const delen = [['regels', 'Onderdelen'], ...(d?.manual?.length ? [['org', 'Organisatorisch']] : []), ['historie', 'Historie'], ['backups', 'Back-ups']];
  const kop = (
    <div className="bl-balk" style={{ marginTop: 0 }}>
      <SubNav value={deel} onChange={setDeel} items={delen} /><span className="sp" />
      <Btn s icon={FileText} disabled={!d?.assigned?.length} title={d?.assigned?.length ? 'Klantrapport als PDF (score, aandachtspunten, alle onderdelen met normverwijzing, organisatorische maatregelen, wijzigingen 90 dagen)' : 'Wijs eerst een baseline toe'}
        onClick={() => rapportPdf(tid).catch((e) => toast(String(e.message || e), 'e'))}>Rapport (PDF)</Btn>
    </div>);
  if (deel === 'historie' || deel === 'backups') {
    return (
      <div className="bl-detail">
        <h3>{d?.name || naam}</h3>{kop}
        <div className="bl-deel">{deel === 'historie' ? <Historie tid={tid} /> : <Backups tid={tid} naam={d?.name || naam} />}</div>
        <div className="foot"><Btn v="p" onClick={() => close()}>Sluiten</Btn></div>
      </div>);
  }
  if (fout) return <><h3>{naam}</h3>{kop}<Msg kind="err">{fout}</Msg><div className="foot"><Btn onClick={lees}>Opnieuw</Btn><Btn v="p" onClick={() => close()}>Sluiten</Btn></div></>;
  if (!d) return <><h3>{naam}</h3>{kop}<Loading text="Live meten bij de klant (dit duurt even)..." /></>;
  if (deel === 'org') {
    return (
      <div className="bl-detail">
        <h3>{d.name}</h3>{kop}
        <div className="bl-deel"><Organisatorisch tid={tid} manual={d.manual} /></div>
        <div className="foot"><Btn v="p" onClick={() => close()}>Sluiten</Btn></div>
      </div>);
  }
  const regels = [...d.rules].sort((a, b) => (VOLG[a.status] - VOLG[b.status]) || (b.weight - a.weight));
  const open = regels.filter((x) => x.status === 'afwijking');
  const login = open.filter((x) => x.login || x.applied?.login);   // alleen met een beheerder van de klant
  const herstelbaar = open.filter((x) => x.canFix && !login.includes(x));
  const rapport = regels.filter((x) => x.status === 'rapport');
  const zicht = toon === 'open' ? regels.filter((x) => ['afwijking', 'onbekend'].includes(x.status)) : toon === 'rapport' ? rapport : toon === 'nvt' ? regels.filter((x) => x.status === 'nvt') : regels;
  const per = cat.products.map((p) => [p, zicht.filter((x) => x.product === p)]).filter(([, l]) => l.length);
  return (
    <div className="bl-detail">
      <h3>{d.name}</h3>{kop}
      <div className="bl-kop">
        {d.baselines.map((b) => <span key={b.id} className="bl-sc groot"><small>{b.name}</small><Score s={b.score} />{b.org && <OrgChip org={b.org} />}</span>)}
        <span className="bl-lic"><b>{d.product || 'Licentie onbekend'}</b>
          {[['p1', 'Entra ID P1'], ['intune', 'Intune'], ['mdo', 'Defender for Office']].map(([k, l]) => <Chip key={k} k={d.license[k] ? 'g' : 'mu'}>{l}</Chip>)}</span>
      </div>
      {!d.assigned.length && <Msg kind="info">Deze klant heeft nog geen baseline; hieronder staan alle regels. Wijs een baseline toe in het overzicht.</Msg>}
      {d.premiumAdds?.length > 0 && <Msg kind="info"><b>Met Business Premium</b> komt hier bij: {d.premiumAdds.slice(0, 8).join(', ')}{d.premiumAdds.length > 8 ? ` en nog ${d.premiumAdds.length - 8}` : ''}.</Msg>}
      {rapport.length > 0 && <Msg kind="info"><b>{rapport.length === 1 ? 'Een onderdeel is' : `${rapport.length} onderdelen zijn`} toegepast en {rapport.length === 1 ? 'kijkt' : 'kijken'} nu alleen mee</b> (voorwaardelijke toegang). Dat telt half mee in de score; na het aanzetten telt het helemaal.</Msg>}
      {login.length > 0 && <Msg kind="info"><b>{login.length === 1 ? 'Een onderdeel mag' : `${login.length} onderdelen mogen`} van Microsoft alleen door een beheerder van de klant worden gewijzigd:</b> {login.map((x) => x.title).join(', ')}.
        Log één keer in met een Global Administrator van de klant, dan zet de app {login.length === 1 ? 'het' : 'ze allemaal'} goed. Dat account blijft alleen deze sessie in het geheugen.
        <div className="btns" style={{ marginTop: 8 }}><Btn v="p" icon={ShieldCheck} disabled={logt} onClick={() => klantLogin(login.map((x) => x.key))}>{logt ? 'Log in in de browser...' : login.length === 1 ? 'Inloggen en herstellen' : `Inloggen en ${login.length} herstellen`}</Btn></div></Msg>}
      {Object.keys(d.errors || {}).length > 0 && <Msg kind="warn">Niet alles kon worden gelezen: {Object.entries(d.errors).map(([k, v]) => `${k}: ${v}`).join('; ').slice(0, 300)}</Msg>}
      <div className="bl-balk">
        <SubNav value={toon} onChange={setToon} items={[['open', `Te doen (${open.length})`], ...(rapport.length ? [['rapport', `Alleen rapporteren (${rapport.length})`]] : []), ['alles', 'Alles'], ['nvt', 'Niet in licentie']]} />
        <span className="sp" />
        {rapport.length > 0 && <Btn icon={Users} onClick={() => rapportCheck(tid, d.name).then(opnieuw)}>Aanmeldingen controleren</Btn>}
        {herstelbaar.length > 0 && <Btn v="p" icon={Play} onClick={() => herstel(herstelbaar.map((x) => x.key))}>Alle {herstelbaar.length} herstellen</Btn>}
      </div>
      <div className="bl-regels">
        {!per.length && <Leeg klein icon={CheckCircle2} titel="Niets te doen" uitleg="Alles van de baseline is in orde (of bewust geaccepteerd)." />}
        {per.map(([p, l]) => (
          <section key={p}><h4>{p}</h4>
            {l.map((x) => (
              <div key={x.key} className={cx('bl-regel', x.status)}>
                <div className="bl-r1"><StatusChip s={x.status} /><b>{x.title}</b>{x.serious && x.status === 'afwijking' && <Chip k="r">ernstig</Chip>}
                  {Object.entries(x.refs || {}).map(([b, r]) => <Chip key={b} k="b" title={d.baselines.find((y) => y.id === b)?.name}>{r}</Chip>)}<span className="sp" />
                  {x.status === 'afwijking' && x.canFix && (login.includes(x)
                    ? <Btn s v="p" disabled={logt} onClick={() => klantLogin([x.key])}>Inloggen en herstellen</Btn>
                    : <Btn s v="p" onClick={() => herstel([x.key])}>Herstellen</Btn>)}
                  {(x.status === 'afwijking' || x.status === 'rapport') && <Btn s onClick={() => accepteer(x)}>Accepteren</Btn>}
                  {x.status === 'geaccepteerd' && <Btn s icon={Undo2} onClick={() => terug(x)}>Weer als afwijking</Btn>}
                </div>
                <div className="bl-r2">{x.text}</div>
                {x.applied && <div className="bl-r3"><Chip k={x.applied.error ? 'r' : 'o'}>{x.applied.error ? 'herstellen mislukt' : 'toegepast, nog niet bevestigd'}</Chip> {relatief(x.applied.at).t}: {x.applied.text}</div>}
                {x.warn?.length > 0 && x.status === 'afwijking' && <div className="bl-r3"><Chip k="o">let op</Chip> {x.warn.join(' ')}</div>}
                {x.status === 'afwijking' && (x.canFix ? <div className="bl-r3">Wat de app doet: {x.what} <span className="mu">Medewerkers merken: {x.notice}</span></div>
                  : <div className="bl-r3">Handmatig: {x.manual}</div>)}
                {x.accepted && <div className="bl-r3">Geaccepteerd door {x.accepted.by} ({relatief(x.accepted.at).t}): {x.accepted.reason}</div>}
              </div>))}
          </section>))}
      </div>
      <div className="foot"><Btn icon={RefreshCw} onClick={lees}>Opnieuw meten</Btn><Btn v="p" onClick={() => close()}>Sluiten</Btn></div>
    </div>);
}

function Reden({ regel, close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3>Afwijking accepteren</h3>
      <p><b>{regel.title}</b> telt daarna als in orde bij deze klant. Leg vast waarom, zodat een collega het later begrijpt.</p>
      <textarea rows={3} value={t} onChange={(e) => setT(e.target.value)} placeholder="Bijv. de scanner van de klant mailt via SMTP AUTH; vervangen staat gepland." autoFocus />
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={t.trim().length < 5} onClick={() => close(t.trim())}>Accepteren</Btn></div>
    </>);
}

function rapportCheck(tid, naam) {
  return openModal((close) => <RapportCheck tid={tid} naam={naam} close={close} />, { wide: true });
}

function RapportCheck({ tid, naam, close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [aan, setAan] = useState(new Set());
  const [nood, setNood] = useState('');   // '' = nog niet gekozen, 'geen' = bewust zonder, anders het id van een beheeraccount
  const vers = (p) => Date.now() - new Date(p.since).getTime() < 86400000;   // net aangemaakt: er is nog niets te beoordelen
  useEffect(() => {
    api('bl.rapportcheck', { tid }, { quiet: true }).then((r) => { setD(r); setAan(new Set((r.policies || []).filter((p) => !p.affected && !vers(p)).map((p) => p.id))); })
      .catch((e) => setFout(String(e.message || e)));
  }, [tid]);
  const zetAan = async () => {
    const n = d.policies.filter((p) => aan.has(p.id));
    const getroffen = d.users.filter((u) => aan.has(u.policyId)).length;
    if (!await ask(`${n.length} beleidsregel(s) aanzetten bij ${naam}?${getroffen ? ` ${getroffen} keer zou iemand geblokkeerd of extra gevraagd worden (zie de lijst).` : ' Niemand zou de afgelopen 7 dagen geblokkeerd zijn.'} Staat Security Defaults aan, dan gaat dat uit: MFA loopt daarna via voorwaardelijke toegang.`, 'Aanzetten')) return;
    const r = await api('bl.aanzetten', { tid, ids: [...aan], exclude: nood && nood !== 'geen' ? [nood] : [], noBreakglass: nood === 'geen' });
    toast(`${r.enabled} beleidsregel(s) staan nu aan.`, 'ok');
    close(true);
  };
  if (fout) return <><h3>Aanmeldingen controleren</h3><Msg kind="err">{fout}</Msg><div className="foot"><Btn v="p" onClick={() => close()}>Sluiten</Btn></div></>;
  if (!d) return <><h3>Aanmeldingen controleren</h3><Loading text="Aanmeldingen van de afgelopen 7 dagen lezen..." /></>;
  const geenNood = d.policies.length > 0 && !d.breakglass?.length;
  return (
    <>
      <h3>Voorwaardelijke toegang: wie zou geblokkeerd worden?</h3>
      <p className="mu">{naam}: {d.signIns ?? 0} aanmeldingen van de afgelopen {d.days} dagen bekeken.</p>
      {!d.policies.length ? <Msg kind="info">Er is geen Justdata-beleid dat nog alleen rapporteert.</Msg> : (
        <>
          {d.policies.map((p) => (
            <Check key={p.id} checked={aan.has(p.id)} onChange={() => setAan((o) => { const x = new Set(o); x.has(p.id) ? x.delete(p.id) : x.add(p.id); return x; })}>
              <b>{p.name}</b> <small className="mu">rapporteert sinds {relatief(p.since).t}</small>{' '}
              {p.affected ? <Chip k="o">{p.affected} gebruiker(s) geraakt</Chip> : vers(p) ? <Chip k="mu">net aangemaakt, nog te kort om te beoordelen</Chip> : <Chip k="g">niemand geraakt</Chip>}
            </Check>))}
          {d.users.length > 0 && (
            <div className="wu-kader" style={{ maxHeight: '38vh', marginTop: 10 }}>
              <table className="vastkop"><thead><tr><th>Gebruiker</th><th>Beleid</th><th className="r">Keer</th><th>Apps / programma</th><th>Laatst</th></tr></thead>
                <tbody>{d.users.map((u) => (
                  <tr key={u.upn + u.policyId}><td><b>{u.name || u.upn}</b><small className="bl-sub">{u.upn}</small></td><td>{u.policy}</td><td className="r">{u.count}</td>
                    <td><small>{[...u.apps, ...u.clients].join(', ')}</small></td><td>{relatief(u.last).t}</td></tr>))}</tbody></table>
            </div>)}
          {geenNood && (
            <Msg kind="warn"><b>Er is geen noodaccount gevonden</b> (naam met "nood" of "breakglass"). Kies welk account altijd moet kunnen blijven aanmelden; dat blijft buiten dit beleid. De beheerders van Justdata (GDAP) blijven er altijd buiten.
              <div style={{ marginTop: 8 }}><select value={nood} onChange={(e) => setNood(e.target.value)} aria-label="Noodaccount">
                <option value="">Kies een beheeraccount...</option>
                {(d.admins || []).map((x) => <option key={x.id} value={x.id}>{x.name} ({x.upn})</option>)}
                <option value="geen">Zonder noodaccount aanzetten (afgeraden)</option>
              </select></div></Msg>)}
          <Msg kind="info">Tip: wacht minstens een week na het aanmaken. Staat iemand in de lijst met een oud mailprogramma of zonder MFA, los dat eerst op of accepteer het bewust.</Msg>
        </>)}
      <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn>{d.policies.length > 0 && <Btn v="p" disabled={!aan.size || (geenNood && !nood)} onClick={zetAan}>Gekozen beleid aanzetten</Btn>}</div>
    </>);
}

// ------------------------------------------------------------------------------------------ uitrollen in stappen
const STAPPEN = ['Baseline', 'Onderdelen', 'Klanten', 'Keuzes', 'Bevestigen'];

function Wizard({ cat, ov, start, klaar }) {
  const [stap, setStap] = useState(start?.baseline ? 1 : 0);
  const [bid, setBid] = useState(start?.baseline || '');
  const [regels, setRegels] = useState(new Set());
  const [tids, setTids] = useState(new Set(start?.tids || []));
  const [q, setQ] = useState('');
  const [ookToewijzen, setOokToewijzen] = useState(true);
  const [klus, setKlus] = useState(null);
  const b = cat.baselines.find((x) => x.id === bid);
  const regel = useMemo(() => Object.fromEntries(cat.rules.map((r) => [r.key, r])), [cat]);
  useEffect(() => {
    if (!b) return;
    setRegels(new Set(Object.keys(b.rules).filter((k) => regel[k]?.canFix)));
    if (!start?.tids?.length) setTids(new Set((ov?.customers || []).filter((k) => k.baselines.some((x) => x.id === b.id)).map((k) => k.id)));
  }, [bid]); // eslint-disable-line react-hooks/exhaustive-deps
  const stand = useKlusStand(klus);
  const klanten = (ov?.customers || []).filter((k) => !q || norm(k.name + ' ' + k.domain).includes(norm(q)));
  const kan = [bid, regels.size, tids.size, true, true][stap];
  const volgende = async () => {
    if (stap === 3) {
      const k = await api('bl.voorbeeld', { tids: [...tids], rules: [...regels] });
      setKlus(k.id);
    }
    setStap(stap + 1);
  };
  const uitvoeren = async () => {
    const res = (stand?.resultaten || []).filter((r) => r.ok);
    const n = res.reduce((a, r) => a + r.plan.change.length + r.plan.unknown.length, 0);
    if (!await ask(`${n} wijziging(en) bij ${res.length} klant(en) doorvoeren? Voorwaardelijke toegang komt op alleen rapporteren.`, 'Uitrollen')) return;
    if (ookToewijzen) await api('bl.toewijzen', { tids: [...tids], baselines: [bid], mode: 'add' }).catch(() => {});
    const k = await api('bl.uitrollen', { tids: res.map((r) => r.tid), rules: [...regels] });
    await toonKlus(k, { kolommen: [['n', 'In orde']], csv: 'baselines-uitrollen' });
    klaar();
  };
  return (
    <div className="bl-wiz">
      <ol className="bl-stappen">{STAPPEN.map((s, i) => <li key={s} className={cx(i === stap && 'nu', i < stap && 'klaar')}>{i + 1}. {s}</li>)}</ol>
      {stap === 0 && ['pakket', 'norm', 'eigen'].map((s) => { const l = cat.baselines.filter((x) => x.kind === s); return l.length ? (
        <section key={s} className="bl-soort"><h3>{SOORT[s]}</h3>
          <div className="bl-kaarten">
            {l.map((x) => (
              <button key={x.id} type="button" className={cx('bl-kaart', 'kies', bid === x.id && 'on')} onClick={() => setBid(x.id)}>
                <div className="bl-kaart-kop"><Layers size={18} /><h4>{x.name}</h4><Chip k="b">{Object.keys(x.rules).length} onderdelen</Chip></div><p>{x.desc}</p>
              </button>))}
          </div>
        </section>) : null; })}
      {stap === 1 && b && (
        <div className="bl-regels">
          <p className="mu">Alles wat de app kan inrichten staat aan. Onderdelen die niet in de licentie van een klant zitten, slaat de app bij die klant vanzelf over.</p>
          {cat.products.map((p) => { const l = Object.keys(b.rules).filter((k) => regel[k]?.product === p); return l.length ? (
            <section key={p}><h4>{p} <small className="mu">({l.filter((k) => regels.has(k)).length} van {l.length})</small></h4>
              {l.map((k) => { const r = regel[k]; return (
                <div key={k} className={cx('bl-regel', !r.canFix && 'uit')}>
                  <Check checked={regels.has(k)} disabled={!r.canFix} onChange={() => setRegels((o) => { const x = new Set(o); x.has(k) ? x.delete(k) : x.add(k); return x; })}>
                    <b>{r.title}</b> {r.licText.map((t) => <Chip key={t} k="mu">{t.split(' (')[0]}</Chip>)}{!r.canFix && <Chip k="o">handmatig</Chip>}
                  </Check>
                  <div className="bl-r3 mu">{r.canFix ? `Medewerkers merken: ${r.notice}` : r.manual}</div>
                </div>); })}
            </section>) : null; })}
        </div>)}
      {stap === 2 && (
        <>
          <div className="bl-balk"><SearchBox value={q} onChange={setQ} placeholder="Klant zoeken..." /><span className="sp" />
            <Btn s onClick={() => setTids(new Set((ov?.customers || []).filter((k) => k.baselines.some((x) => x.id === bid)).map((k) => k.id)))}>Klanten met {b?.name}</Btn>
            <Btn s onClick={() => setTids(new Set())}>Niets</Btn></div>
          <div className="wu-kader" style={{ maxHeight: '52vh' }}>
            <table className="vastkop"><thead><tr><th><input type="checkbox" aria-label="Alle zichtbare klanten" checked={!!klanten.length && klanten.every((k) => tids.has(k.id))}
              onChange={(e) => setTids((o) => { const x = new Set(o); klanten.forEach((k) => (e.target.checked ? x.add(k.id) : x.delete(k.id))); return x; })} /></th><th>Klant</th><th>Licentie</th><th>Baselines</th></tr></thead>
              <tbody>{klanten.map((k) => (
                <tr key={k.id} className={cx('klik', tids.has(k.id) && 'on')} onClick={() => setTids((o) => { const x = new Set(o); x.has(k.id) ? x.delete(k.id) : x.add(k.id); return x; })}>
                  <td><input type="checkbox" readOnly checked={tids.has(k.id)} aria-label={k.name} /></td><td><b>{k.name}</b></td><td>{k.product || '-'}</td>
                  <td>{k.baselines.map((x) => <Chip key={x.id} k="b">{x.name}</Chip>)}</td></tr>))}</tbody></table>
          </div>
        </>)}
      {stap === 3 && (
        <div className="bl-keuzes">
          <Msg kind="info"><b>Voorwaardelijke toegang</b> komt altijd eerst op <b>alleen rapporteren</b>: dat blokkeert nog niemand. Het noodaccount (naam met nood of breakglass) en de beheerders van Justdata (GDAP) worden per klant vanzelf uitgesloten. Na een week controleer je per klant de aanmeldingen en zet je het aan.</Msg>
          <Check checked={ookToewijzen} onChange={() => setOokToewijzen(!ookToewijzen)}>{b?.name} ook toewijzen aan deze klanten (dan meet de app er voortaan tegen)</Check>
          <p className="mu">In de volgende stap kijkt de app live bij elke klant wat er zou veranderen. Er verandert pas iets als je daarna op Uitrollen klikt.</p>
        </div>)}
      {stap === 4 && <Voorbeeld stand={stand} regel={regel} />}
      <div className="bl-wiz-voet">
        {stap > 0 && <Btn icon={ArrowLeft} onClick={() => { setStap(stap - 1); setKlus(null); }}>Terug</Btn>}
        <span className="sp" />
        {stap < 4 ? <Btn v="p" disabled={!kan} onClick={volgende}>{stap === 3 ? 'Bekijk wat er verandert' : 'Volgende'} <ArrowRight size={15} /></Btn>
          : <Btn v="p" icon={Rocket} disabled={!stand || stand.bezig || !(stand.resultaten || []).some((r) => r.ok && (r.plan.change.length || r.plan.unknown.length))} onClick={uitvoeren}>Uitrollen</Btn>}
      </div>
    </div>);
}

// ------------------------------------------------------------------------------------------ organisatorische maatregelen per klant
function Organisatorisch({ tid, manual: start }) {
  const [manual, setManual] = useState(start);
  const [open, setOpen] = useState('');
  const [noot, setNoot] = useState('');
  const [bezig, setBezig] = useState('');
  const zet = async (bid, p, done, note) => {
    setBezig(p.key);
    try {
      const r = await api('bl.handmatig', { tid, baseline: bid, key: p.key, done, note });
      setManual((o) => o.map((m) => (m.baseline !== bid ? m : { ...m, items: m.items.map((x) => (x.key !== p.key ? x : { ...x, ...r.item })) })));
      setOpen('');
    } catch (e) { toast(String(e.message || e), 'e'); } finally { setBezig(''); }
  };
  return (
    <div className="bl-regels">
      <p className="mu">Deze maatregelen kan de app niet meten: beleid, afspraken en procedures. Vink af wat bij deze klant geregeld is en noteer waar het staat; het komt in het klantrapport.</p>
      {manual.map((m) => (
        <section key={m.baseline}><h4>{m.baselineName} <small className="mu">({m.items.filter((p) => p.done).length} van {m.items.length} geregeld)</small></h4>
          {[...new Set(m.items.map((p) => p.category))].map((c) => (
            <div key={c} className="bl-polgroep"><h5>{c}</h5>
              {m.items.filter((p) => p.category === c).map((p) => (
                <div key={p.key} className={cx('bl-regel', p.done && 'klaar')}>
                  <div className="bl-r1">
                    <Check checked={!!p.done} onChange={() => zet(m.baseline, p, !p.done, p.note || '')}><b>{p.title}</b></Check>
                    {p.ref && <Chip k="b">{p.ref}</Chip>}<span className="sp" />
                    {bezig === p.key ? <small className="mu">opslaan...</small> : <Btn s onClick={() => { setOpen(`${m.baseline}|${p.key}`); setNoot(p.note || ''); }}>{p.note ? 'Notitie wijzigen' : 'Notitie'}</Btn>}
                  </div>
                  {p.done && <div className="bl-r3 mu">Afgevinkt door {p.by || 'onbekend'}{p.at ? ` (${relatief(p.at).t})` : ''}</div>}
                  {p.note && open !== `${m.baseline}|${p.key}` && <div className="bl-r3">{p.note}</div>}
                  {open === `${m.baseline}|${p.key}` && (
                    <div className="bl-r3">
                      <textarea rows={2} value={noot} onChange={(e) => setNoot(e.target.value)} placeholder="Bijv. informatiebeveiligingsbeleid vastgesteld 12-03, staat in SharePoint > Beleid" autoFocus />
                      <div className="bl-balk" style={{ margin: '6px 0 0' }}><span className="sp" /><Btn s onClick={() => setOpen('')}>Annuleren</Btn>
                        <Btn s v="p" onClick={() => zet(m.baseline, p, !!p.done || noot.trim().length > 0, noot.trim())}>Opslaan{!p.done && noot.trim() ? ' en afvinken' : ''}</Btn></div>
                    </div>)}
                </div>))}
            </div>))}
        </section>))}
    </div>);
}

// ------------------------------------------------------------------------------------------ afwijkingen herstellen in bulk
// Per klant alle afwijkingen van de toegewezen baselines (zonder wat bewust is geaccepteerd). Eerst live bekijken wat er verandert,
// daarna pas met een klik herstellen. Nooit automatisch.
function HerstelBulk({ cat, ov, tids, klaar }) {
  const [klus, setKlus] = useState(null);
  const [fout, setFout] = useState('');
  const [uit, setUit] = useState(new Set());
  const regel = useMemo(() => Object.fromEntries(cat.rules.map((r) => [r.key, r])), [cat]);
  useEffect(() => {
    if (!tids.length) { setFout('Geen klanten met afwijkingen gekozen.'); return; }
    api('bl.voorbeeld', { tids, assigned: true }).then((k) => setKlus(k.id)).catch((e) => setFout(String(e.message || e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const stand = useKlusStand(klus);
  const res = (stand?.resultaten || []).filter((r) => r.ok && !uit.has(r.tid));
  const n = res.reduce((a, r) => a + r.plan.change.length + r.plan.unknown.length, 0);
  const namen = Object.fromEntries((ov?.customers || []).map((k) => [k.id, k.name]));
  const uitvoeren = async () => {
    if (!await ask(`${n} wijziging(en) bij ${res.length} klant(en) doorvoeren? Voorwaardelijke toegang komt op alleen rapporteren. Bewust geaccepteerde afwijkingen blijven zoals ze zijn.`, 'Herstellen')) return;
    const k = await api('bl.uitrollen', { tids: res.map((r) => r.tid), assigned: true });
    await toonKlus(k, { kolommen: [['n', 'In orde']], csv: 'baselines-herstellen' });
    klaar();
  };
  return (
    <div className="bl-wiz">
      <div className="bl-balk"><Btn icon={ArrowLeft} onClick={klaar}>Terug naar het overzicht</Btn>
        <h3 style={{ margin: 0 }}>Afwijkingen herstellen bij {tids.length} klant{tids.length === 1 ? '' : 'en'}</h3></div>
      <Msg kind="info">De app kijkt nu live bij elke klant wat er volgens de toegewezen baselines anders moet. Er verandert pas iets als je op Herstellen klikt. Klanten die je niet wilt meenemen, vink je uit.</Msg>
      {fout ? <Msg kind="err">{fout}</Msg> : (
        <>
          {stand && !stand.bezig && (stand.resultaten || []).length > 1 && (
            <div className="bl-instel">{(stand.resultaten || []).filter((r) => r.ok).map((r) => (
              <Check key={r.tid} checked={!uit.has(r.tid)} onChange={() => setUit((o) => { const x = new Set(o); x.has(r.tid) ? x.delete(r.tid) : x.add(r.tid); return x; })}>
                {r.name || namen[r.tid]} <small className="mu">({r.plan.change.length})</small></Check>))}</div>)}
          <Voorbeeld stand={stand} regel={regel} />
        </>)}
      <div className="bl-wiz-voet"><Btn onClick={klaar}>Annuleren</Btn><span className="sp" />
        <Btn v="p" icon={Wrench} disabled={!stand || stand.bezig || !n} onClick={uitvoeren}>Herstellen ({n} wijziging{n === 1 ? '' : 'en'})</Btn></div>
    </div>);
}
