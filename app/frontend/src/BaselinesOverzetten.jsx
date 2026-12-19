// v2.163 Baselines > Overzetten (de Inforcer-functie 'Deploy'): policies en apps van een bestaande klant aanvinken en bij andere klanten zetten.
// Backend: h_overzetten.py (bl.oz.lijst / bl.oz.bekijk / bl.oz.voorbeeld / bl.oz.start), soorten in h_beleidsoorten.py.
import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ArrowRight, Copy, Eye } from 'lucide-react';
import { api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, cx, Leeg, Loading, norm, SearchBox } from './ui.jsx';
import { JsonBlok, klusKlaar, useKlusStand } from './baselinesDeel.jsx';

const STAPPEN = ['Bronklant', 'Wat overzetten', 'Doelklanten', 'Opties', 'Voorbeeld'];
const STATUS = { nieuw: ['nieuw', 'g'], bijwerken: ['wordt bijgewerkt', 'o'], kopie: ['als kopie', 'b'], gelijk: ['al gelijk', 'mu'], overslaan: ['overgeslagen', 'mu'],
  'kan niet': ['kan niet', 'r'], fout: ['fout', 'r'] };
const sleutel = (p) => `${p.kind}|${p.id}`;

function UitlegBlok({ titel, regels, accent, warn }) {
  if (!regels?.length) return null;
  return (
    <section className={cx('bl-uit-blok', accent && 'accent', warn && 'warn')}>
      <h4>{titel}</h4>
      <ul>{regels.map((r, i) => <li key={i} className={/^\s/.test(r) ? 'in' : ''}>{r.trim()}</li>)}</ul>
    </section>);
}

function Bekijken({ tid, p, close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { api('bl.oz.bekijk', { tid, kind: p.kind, id: p.id }, { quiet: true }).then(setD).catch((e) => setFout(String(e.message || e))); }, [tid, p]);
  return (
    <>
      <h3>{d?.title || p.name}</h3>
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading /> : (
        <>
          {d.explain?.kort && <p className="bl-uit-kort">{d.explain.kort}</p>}
          {d.skip && <Msg kind="warn">{d.skip}</Msg>}
          <div className="bl-uit">
            <UitlegBlok titel="Wat doet het?" regels={d.explain?.wat} />
            <UitlegBlok titel="Voor wie geldt het?" regels={d.explain?.voor} />
            <UitlegBlok titel="Wat merken medewerkers?" regels={d.explain?.merk} />
            <UitlegBlok titel="Wat gebeurt er bij overzetten?" regels={d.explain?.over} accent />
            {d.warn?.length > 0 && <UitlegBlok titel="Let op" regels={d.warn} warn />}
          </div>
          {d.explain?.code && (
            <details className="bl-uit-tech"><summary>Script bekijken</summary><pre className="bl-uit-code">{d.explain.code}</pre></details>)}
          <details className="bl-uit-tech">
            <summary>Technische inhoud (voor de specialist)</summary>
            <p className="mu">Groepen, filters, apps en locaties staan op naam (grp:, flt:, loc:), zonder ids, adressen of domeinen van de bronklant;
              '@eigen' wordt bij de doelklant zijn eigen domeinen.</p>
            <JsonBlok data={d.content} />
          </details>
        </>)}
      <div className="foot"><Btn v="p" onClick={() => close()}>Sluiten</Btn></div>
    </>);
}

export function Overzetten({ ov }) {
  const [stap, setStap] = useState(0);
  const [bron, setBron] = useState('');
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [kies, setKies] = useState(new Set());
  const [qBron, setQBron] = useState('');
  const [q, setQ] = useState('');
  const [qDoel, setQDoel] = useState('');
  const [tids, setTids] = useState(new Set());
  const [conflict, setConflict] = useState('overslaan');
  const [assign, setAssign] = useState(true);
  const [groups, setGroups] = useState(true);
  const [geenNood, setGeenNood] = useState(false);
  const [klus, setKlus] = useState(null);
  const [bezig, setBezig] = useState(false);
  const stand = useKlusStand(klus);
  const alle = (ov?.customers || []).filter((k) => k.access !== false);

  useEffect(() => {
    if (!bron) return;
    setD(null); setFout(''); setKies(new Set());
    api('bl.oz.lijst', { tid: bron }, { quiet: true }).then(setD).catch((e) => setFout(String(e.message || e)));
  }, [bron]);

  // groep (Entra ID, Intune ...) -> soort -> policies; zoeken op naam, soort en uitleg
  const groepen = useMemo(() => {
    if (!d) return [];
    const m = {};
    d.items.forEach((p) => {
      if (q && !norm(`${p.name} ${p.kindText} ${p.info || ''} ${p.error || ''}`).includes(norm(q))) return;
      const g = p.group || 'Overig';
      ((m[g] = m[g] || {})[p.kindText] = m[g][p.kindText] || []).push(p);
    });
    const volg = [...(d.groups || []), 'Overig'];
    return Object.entries(m).sort((a, b) => volg.indexOf(a[0]) - volg.indexOf(b[0]))
      .map(([g, s]) => [g, Object.entries(s).sort((a, b) => a[0].localeCompare(b[0], 'nl'))]);
  }, [d, q]);
  const zetAan = (ps, aan) => setKies((o) => { const x = new Set(o); ps.filter((p) => p.id && !p.skip).forEach((p) => (aan ? x.add(sleutel(p)) : x.delete(sleutel(p)))); return x; });
  const gekozen = (d?.items || []).filter((p) => kies.has(sleutel(p)));
  const metCa = gekozen.some((p) => p.kind === 'ca');
  const doelen = alle.filter((k) => k.id !== bron && (!qDoel || norm(`${k.name} ${k.domain}`).includes(norm(qDoel))));
  const bronNaam = d?.name || alle.find((k) => k.id === bron)?.name || '';

  const body = () => ({ source: bron, items: gekozen.map((p) => ({ kind: p.kind, id: p.id })), tids: [...tids], conflict, assign, groups, noBreakglass: geenNood });
  const volgende = async () => {
    if (stap === 3) {
      try { setKlus((await api('bl.oz.voorbeeld', body())).id); } catch (e) { toast(String(e.message || e), 'e'); return; }
    }
    setStap(stap + 1);
  };
  const uitvoeren = async () => {
    const res = (stand?.resultaten || []).filter((r) => r.ok);
    const n = res.reduce((a, r) => a + r.rows.filter((x) => ['nieuw', 'bijwerken', 'kopie'].includes(x.status)).length, 0);
    const caNu = res.some((r) => r.rows.some((x) => x.kind === 'ca' && ['nieuw', 'bijwerken', 'kopie'].includes(x.status)));
    if (!await ask(`${n} policy/policies van ${bronNaam} zetten bij ${res.length} klant(en)?${caNu ? ' Nieuwe voorwaardelijke toegang komt op alleen rapporteren.' : ''}`, 'Overzetten')) return;
    setBezig(true);
    try {
      const k = await api('bl.oz.start', body());
      const r = await klusKlaar(k, { kolommen: [['n', 'Overgezet'], ['problemsText', 'Mislukt']], csv: 'baselines-overzetten' });
      const ok = (r?.resultaten || []).filter((x) => x.ok).length;
      toast(`${ok} van ${tids.size} klant(en) klaar. Zie Historie per klant voor wat er is gezet.`, ok ? 'ok' : 'e');
      setKlus(null); setStap(4);
      setKlus((await api('bl.oz.voorbeeld', body())).id);   // opnieuw kijken: wat nu gelijk is
    } catch (e) { toast(String(e.message || e), 'e'); }
    setBezig(false);
  };
  const kan = [bron && d, gekozen.length, tids.size, true, true][stap];
  const teDoen = (stand?.resultaten || []).some((r) => r.ok && r.rows.some((x) => ['nieuw', 'bijwerken', 'kopie'].includes(x.status)));

  return (
    <div className="bl-wiz">
      <ol className="bl-stappen">{STAPPEN.map((s, i) => <li key={s} className={cx(i === stap && 'nu', i < stap && 'klaar')}>{i + 1}. {s}</li>)}</ol>

      {stap === 0 && (
        <>
          <p>Kies de klant waarvan je policies of apps wilt overnemen. De app leest alles wat er staat: voorwaardelijke toegang, Intune (instellingen, apps, app-beveiliging,
            scripts, updates, inschrijving, Autopilot), Defender en Exchange (Safe Links, anti-phishing, anti-spam, transportregels) en Purview (labels, DLP, retentie).
            Bij de bronklant verandert niets.</p>
          <div className="bl-balk"><SearchBox value={qBron} onChange={setQBron} placeholder="Bronklant zoeken..." />{bron && <Chip k="b">{bronNaam}</Chip>}</div>
          <div className="wu-kader" style={{ maxHeight: '52vh' }}>
            <table className="vastkop"><thead><tr><th>Klant</th><th>Licentie</th></tr></thead>
              <tbody>{alle.filter((k) => !qBron || norm(`${k.name} ${k.domain}`).includes(norm(qBron))).map((k) => (
                <tr key={k.id} className={cx('klik', bron === k.id && 'on')} onClick={() => { setBron(k.id); setTids((o) => { const x = new Set(o); x.delete(k.id); return x; }); setStap(1); }}>
                  <td><b>{k.name}</b><small className="bl-sub">{k.domain}</small></td><td>{k.product || '-'}</td></tr>))}</tbody></table>
          </div>
        </>)}

      {stap === 1 && (fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading text={`Alles van ${bronNaam} lezen (dit duurt even)...`} /> : (
        <>
          <div className="bl-balk"><b>{d.name}</b>{d.product && <Chip k="mu">{d.product}</Chip>}<SearchBox value={q} onChange={setQ} placeholder="Zoeken op naam of soort..." />
            <span className="sp" /><Chip k={gekozen.length ? 'b' : 'mu'}>{gekozen.length} gekozen</Chip>{gekozen.length > 0 && <Btn s onClick={() => setKies(new Set())}>Niets</Btn>}</div>
          {d.unavailable?.length > 0 && <p className="mu" style={{ margin: '0 0 8px' }}>Niet gelezen bij deze klant (niet in de licentie): {d.unavailable.map((x) => x.title).join(', ')}.</p>}
          {!groepen.length && <Leeg klein icon={Copy} titel={q ? 'Niets gevonden' : 'Geen policies gevonden bij deze klant'} />}
          {groepen.map(([g, soorten]) => {
            const ps = soorten.flatMap(([, l]) => l).filter((p) => p.id && !p.skip);
            const n = ps.filter((p) => kies.has(sleutel(p))).length;
            return (
              <details key={g} className="bl-ozgroep" open>
                <summary><b>{g}</b> <small className="mu">({n} van {ps.length})</small>
                  {ps.length > 0 && <Btn s onClick={(e) => { e.preventDefault(); zetAan(ps, n < ps.length); }}>{n < ps.length ? 'Alles' : 'Niets'}</Btn>}</summary>
                {soorten.map(([s, l]) => (
                  <div key={s} className="bl-polgroep"><h5>{s}</h5>
                    {l.map((p, i) => p.error ? <Msg key={`f${i}`} kind="warn">{s}: niet gelezen ({p.error})</Msg> : (
                      <div key={sleutel(p)} className={cx('bl-regel', (!kies.has(sleutel(p)) || p.skip) && 'uit')}>
                        <div className="bl-r1">
                          <Check checked={kies.has(sleutel(p))} disabled={p.skip} onChange={(v) => zetAan([p], v)}><b>{p.name}</b></Check>
                          {p.info && <Chip k={p.info === 'aan' ? 'g' : p.info === 'uit' ? 'mu' : 'b'}>{p.info}</Chip>}
                          {p.skip && <Chip k="r">kan niet</Chip>}
                          <span className="sp" /><Btn s icon={Eye} title="Bekijk wat er wordt overgezet" onClick={() => openModal((close) => <Bekijken tid={bron} p={p} close={close} />, { wide: true })}>Bekijken</Btn>
                        </div>
                        {p.note && <div className="bl-r3 mu">{p.note}</div>}
                      </div>))}
                  </div>))}
              </details>);
          })}
        </>))}

      {stap === 2 && (
        <>
          <p className="mu">Kies een of meer klanten die de {gekozen.length} gekozen onderde(e)l(en) van <b>{bronNaam}</b> krijgen.</p>
          <div className="bl-balk"><SearchBox value={qDoel} onChange={setQDoel} placeholder="Klant zoeken..." /><span className="sp" />
            <Chip k={tids.size ? 'b' : 'mu'}>{tids.size} gekozen</Chip><Btn s onClick={() => setTids(new Set())}>Niets</Btn></div>
          <div className="wu-kader" style={{ maxHeight: '52vh' }}>
            <table className="vastkop"><thead><tr><th><input type="checkbox" aria-label="Alle zichtbare klanten" checked={!!doelen.length && doelen.every((k) => tids.has(k.id))}
              onChange={(e) => setTids((o) => { const x = new Set(o); doelen.forEach((k) => (e.target.checked ? x.add(k.id) : x.delete(k.id))); return x; })} /></th><th>Klant</th><th>Licentie</th></tr></thead>
              <tbody>{doelen.map((k) => (
                <tr key={k.id} className={cx('klik', tids.has(k.id) && 'on')} onClick={() => setTids((o) => { const x = new Set(o); x.has(k.id) ? x.delete(k.id) : x.add(k.id); return x; })}>
                  <td><input type="checkbox" readOnly checked={tids.has(k.id)} aria-label={k.name} /></td><td><b>{k.name}</b><small className="bl-sub">{k.domain}</small></td><td>{k.product || '-'}</td></tr>))}</tbody></table>
          </div>
        </>)}

      {stap === 3 && (
        <div className="bl-keuzes">
          <h4>Bestaat er bij de doelklant al iets met dezelfde naam?</h4>
          {(d?.conflicts || []).map((c) => (
            <label key={c.value} className="chk"><input type="radio" name="oz-conflict" checked={conflict === c.value} onChange={() => setConflict(c.value)} />
              <span><b>{c.label}</b> <span className="mu">{{ overslaan: '(veilig: alleen wat nog niet bestaat)', bijwerken: '(de inhoud van de bronklant gaat voor)', kopie: "(naast de bestaande, als 'Naam (kopie)')" }[c.value]}</span></span></label>))}
          <p className="mu" style={{ margin: '2px 0 10px' }}>Standaardinstellingen (zoals het standaard anti-spambeleid of de standaard apparaatlimiet) en authenticatiemethoden bestaan altijd en worden altijd bijgewerkt.</p>
          <Check checked={assign} onChange={setAssign}>Toewijzingen meenemen (zelfde groepen op naam, alle gebruikers/apparaten, toewijzingsfilters)</Check>
          <Check checked={groups} disabled={!assign} onChange={setGroups}>Ontbrekende groepen aanmaken (als lege beveiligingsgroep; vul daarna de leden aan). Uit = die toewijzing overslaan.</Check>
          {metCa && <Msg kind="info"><b>Voorwaardelijke toegang</b> komt bij nieuwe policies altijd eerst op <b>alleen rapporteren</b>; het noodaccount en de beheerders van Justdata (GDAP) worden uitgesloten.</Msg>}
          {metCa && <Check checked={geenNood} onChange={setGeenNood}>Ook bij klanten <b>zonder noodaccount</b> voorwaardelijke toegang aanmaken (afgeraden)</Check>}
          <p className="mu">In de volgende stap kijkt de app live bij elke doelklant wat er gebeurt. Er verandert pas iets als je daarna op Overzetten klikt.</p>
        </div>)}

      {stap === 4 && (!stand ? <Loading text="Doelklanten controleren..." /> : (
        <div className="bl-voorbeeld">
          {stand.bezig && <div className="klus-kop"><span>{stand.klaar} van {stand.totaal} klanten gecontroleerd</span><b>{stand.pct}%</b></div>}
          {stand.bezig && <div className="bar" style={{ margin: '6px 0 12px' }}><i style={{ width: `${stand.pct}%` }} /></div>}
          {[...(stand.resultaten || [])].sort((a, b) => String(a.naam).localeCompare(String(b.naam), 'nl')).map((r) => !r.ok ? (
            <div key={r.naam} className="bl-vb fout"><b>{r.naam}</b><Msg kind="err">{r.fout}</Msg></div>
          ) : (
            <details key={r.tid} className="bl-vb" open={(stand.resultaten || []).length <= 3}>
              <summary><b>{r.naam}</b> {Object.entries(r.rows.reduce((m, x) => ({ ...m, [x.status]: (m[x.status] || 0) + 1 }), {})).map(([s, n]) => (
                <Chip key={s} k={(STATUS[s] || ['', 'mu'])[1]}>{n} {(STATUS[s] || [s])[0]}</Chip>))}</summary>
              <table className="bl-ozrij"><tbody>{r.rows.map((x) => (
                <tr key={`${x.kind}|${x.id}`}><td><Chip k={(STATUS[x.status] || ['', 'mu'])[1]}>{(STATUS[x.status] || [x.status])[0]}</Chip></td>
                  <td><b>{x.title}</b>{x.short && <small className="bl-sub bl-kort">{x.short}</small>}<small className="bl-sub">{x.text}</small>
                    {x.impact && ['nieuw', 'bijwerken', 'kopie'].includes(x.status) && <small className="bl-sub bl-merk">Merkbaar: {x.impact}</small>}</td></tr>))}</tbody></table>
            </details>))}
        </div>))}

      <div className="bl-wiz-voet">
        {stap > 0 && <Btn icon={ArrowLeft} disabled={bezig} onClick={() => { setStap(stap - 1); setKlus(null); }}>Terug</Btn>}
        <span className="sp" />
        {stap < 4 ? <Btn v="p" disabled={!kan} onClick={volgende}>{stap === 3 ? 'Bekijk wat er gebeurt' : 'Volgende'} <ArrowRight size={15} /></Btn>
          : <Btn v="p" icon={Copy} disabled={bezig || !stand || stand.bezig || !teDoen} onClick={uitvoeren}>Overzetten</Btn>}
      </div>
    </div>);
}
