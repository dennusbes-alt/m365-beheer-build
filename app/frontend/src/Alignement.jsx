// Management > Jaarlijks alignement (v2.150, alleen directie; backend h_alignement.py 'mg.al.*').
// Belofte in Extra Veilig / Extra Veilig++: 'Jaarlijks alignement t.b.v. NIS2, ISO, AVG'. Per klant per jaar: technische meting in
// Microsoft 365, organisatorische vragenlijst, bewijs uit onze diensten, verbeterplan en rapporten (totaal en per kader) naar de klant.
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, CheckCircle2, ClipboardList, FileText, Gauge, ListChecks, Plus, RefreshCw, Search, Send, Settings2, ShieldCheck, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { adressen, beginOntvangers, Ontvangers } from './Ontvangers.jsx';

const MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december'];
const STAND = { telaat: ['Te laat', 'r'], gepland: ['Te plannen', 'mu'], bezig: ['Bezig', 'b'], klaar: ['Klaar om te versturen', 'o'], verstuurd: ['Verstuurd', 'g'] };
const KADER = { nis2: 'NIS2', iso: 'ISO 27001', avg: 'AVG' };
const kleur = (p) => (p == null ? 'mu' : p >= 80 ? 'g' : p >= 55 ? 'o' : 'r');
const Pct = ({ p, vorig }) => <span className={`al-pct ${kleur(p)}`}>{p == null ? '-' : `${p}%`}{vorig != null && p != null && <small>{p >= vorig ? '+' : ''}{p - vorig}</small>}</span>;
const datum = (t) => (t ? new Date(t * 1000).toLocaleDateString('nl-NL', { day: 'numeric', month: 'short', year: 'numeric' }) : '');

export default function Alignement({ tabs }) {
  const [jaar, setJaar] = useState(new Date().getFullYear());
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(null);
  const lees = (vers) => api('mg.al.overzicht', { year: jaar, vers: !!vers }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { setD(null); lees(true); }, [jaar]); // eslint-disable-line react-hooks/exhaustive-deps
  const inrichten = async (k) => { if (await openModal((close) => <Inrichten k={k} close={close} />)) lees(true); };
  if (open) return <div className="al">{tabs}<Klant cid={open} jaar={jaar} terug={() => { setOpen(null); lees(true); }} /></div>;
  return (
    <div className="al">{tabs}
      <div className="al-kop"><div><h2><ShieldCheck size={20} /> Jaarlijks alignement</h2>
        <span>NIS2, ISO 27001 en AVG per klant: meting, vragenlijst, verbeterplan en rapport naar de klant. Beloofd in Extra Veilig en Extra Veilig++.</span></div>
        <div className="btns"><select value={jaar} onChange={(e) => setJaar(Number(e.target.value))}>{[0, 1, 2].map((i) => { const j = new Date().getFullYear() - i; return <option key={j} value={j}>{j}</option>; })}</select>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); lees(true); }}>Vernieuwen</Btn><Btn s v="p" icon={Plus} onClick={() => inrichten(null)}>Klant toevoegen</Btn></div></div>
      {!d ? <Loading text="Overzicht ophalen..." /> : d.error ? <Msg kind="err">{d.error}</Msg> : <>
        <div className="al-tegels">{Object.entries(STAND).map(([k, [l, c]]) => <div key={k} className={`al-tegel ${c}`}><b>{d.counts[k] || 0}</b><span>{l}</span></div>)}</div>
        {d.withoutSetup?.length > 0 && <Msg kind="warn"><b>{d.withoutSetup.length} klant(en) met {[...new Set(d.withoutSetup.map((x) => x.package))].join(' / ')} hebben nog geen alignement:</b>{' '}
          {d.withoutSetup.slice(0, 12).map((x) => <button key={x.companyId} type="button" className="al-link" onClick={() => inrichten({ companyId: x.companyId, name: x.name, frameworks: ['nis2', 'iso', 'avg'], month: 12 })}>{x.name}</button>)}</Msg>}
        {!d.customers.length ? <div className="hint">Nog geen klanten. Voeg een klant toe of neem een klant met het pakket op.</div> : (
          <table className="prb-tabel al-lijst"><thead><tr><th>Klant</th><th>Kaders</th><th>Maand</th><th>Stand {d.year}</th>{['nis2', 'iso', 'avg'].map((k) => <th key={k}>{KADER[k]}</th>)}<th>Open punten</th><th /></tr></thead>
            <tbody>{d.customers.map((k) => (
              <tr key={k.companyId} className="al-rij" onClick={() => setOpen(k.companyId)}>
                <td><b>{k.name}</b>{k.package && <div className="hint" style={{ margin: 0 }}>pakket {k.package}</div>}</td>
                <td>{k.frameworks.map((f) => <Chip key={f} k="b">{KADER[f]}</Chip>)}</td>
                <td>{MAANDEN[k.month - 1]}</td>
                <td><Chip k={STAND[k.state][1]}>{STAND[k.state][0]}</Chip>{k.sent && <div className="hint" style={{ margin: 0 }}>{datum(k.sent)}</div>}</td>
                {['nis2', 'iso', 'avg'].map((f) => <td key={f}>{k.frameworks.includes(f) ? <Pct p={k.scores[f]} vorig={k.prev[f]} /> : ''}</td>)}
                <td>{k.open || ''}</td>
                <td><Btn s>Openen</Btn></td>
              </tr>))}</tbody></table>)}
      </>}
    </div>);
}

function Inrichten({ k, close }) {
  const [b, setB] = useState(k ? { id: k.companyId, name: k.name } : null);
  const [kaders, setKaders] = useState(k?.frameworks || ['nis2', 'iso', 'avg']);
  const [maand, setMaand] = useState(k?.month || 12);
  const [zoek, setZoek] = useState('');
  const [gevonden, setGevonden] = useState([]);
  const tm = useRef(null);
  const zoeken = (q) => {
    setZoek(q);
    clearTimeout(tm.current);
    if (q.trim().length < 2) { setGevonden([]); return; }
    tm.current = setTimeout(() => api('mg.kwartalen', { q }, { quiet: true }).then((x) => setGevonden(x.companies || [])).catch(() => {}), 350);
  };
  const opslaan = async () => {
    if (await act('mg.al.inrichten', { companyId: b.id, name: b.name, frameworks: kaders, month: maand })) { toast(kaders.length ? 'Opgeslagen.' : 'Uit het overzicht gehaald.', 'g'); close(true); }
  };
  return (<>
    <h3>{k?.companyId ? `Alignement: ${k.name}` : 'Klant toevoegen'}</h3>
    {!b ? <><div style={{ position: 'relative' }}><Search size={15} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--mu)' }} />
      <input autoFocus value={zoek} onChange={(e) => zoeken(e.target.value)} placeholder="Zoek de klant (Autotask)" style={{ paddingLeft: 32, width: '100%' }} /></div>
      <div className="al-zoek">{gevonden.map((x) => <button key={x.id} type="button" onClick={() => setB(x)}>{x.name}</button>)}</div></>
      : <p><b>{b.name}</b>{!k?.companyId && <> <button type="button" className="al-link" onClick={() => setB(null)}>andere klant</button></>}</p>}
    <label className="f">Kaders</label>
    <div className="btns">{Object.entries(KADER).map(([v, l]) => <label key={v} className="chk"><input type="checkbox" checked={kaders.includes(v)} onChange={(e) => setKaders(e.target.checked ? [...kaders, v] : kaders.filter((x) => x !== v))} /> {l}</label>)}</div>
    <label className="f">In welke maand (deadline)</label>
    <select value={maand} onChange={(e) => setMaand(Number(e.target.value))}>{MAANDEN.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select>
    <div className="hint">Tip: kies de maand waarin het contract ooit is ingegaan, zodat de rondes over het jaar verdeeld zijn. Geen kaders aangevinkt = uit het overzicht.</div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!b} onClick={opslaan}>Opslaan</Btn></div>
  </>);
}

function Klant({ cid, jaar: beginJaar, terug }) {
  const [jaar, setJaar] = useState(beginJaar);
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('');
  const [bezig, setBezig] = useState('');
  const lees = () => api('mg.al.klant', { companyId: cid, year: jaar }, { quiet: true }).then((x) => { setD(x); setTab((t) => t || x.frameworks[0] || 'plan'); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { setD(null); lees(); }, [jaar]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn><Loading text="Ophalen..." /></>;
  if (d.error) return <><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn><Msg kind="err">{d.error}</Msg></>;
  const meten = async () => {
    setBezig('meten');
    const r = await act('mg.al.meten', { companyId: cid, year: jaar }, { msg: 'Meten in Microsoft 365 en bewijs verzamelen...' });
    setBezig('');
    if (r) { setD(r); r.errors?.length ? toast(r.errors.join('; '), 'o') : toast('Meting vastgelegd.', 'g'); }
  };
  const pdf = (part) => act('mg.al.pdf', { companyId: cid, year: jaar, part }, { msg: 'Rapport maken...' }).then((r) => r && toast(`Opgeslagen in Downloads: ${r.name}`, 'g'));
  const status = async (s) => { const r = await act('mg.al.status', { companyId: cid, year: jaar, status: s }); if (r) setD(r); };
  const versturen = async () => { if (await openModal((close) => <Versturen d={d} cid={cid} close={close} />, { wide: true })) lees(); };
  const instellen = async () => { if (await openModal((close) => <Inrichten k={{ companyId: cid, name: d.name, frameworks: d.frameworks, month: d.month }} close={close} />)) lees(); };
  const st = d.status === 'verstuurd' ? 'verstuurd' : d.status;
  const nOpen = d.actions.filter((a) => a.status === 'open').length;
  return (<>
    <div className="al-detailkop"><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn>
      <div className="al-titel"><h2>{d.name}</h2><span>Jaarlijks alignement {jaar} · deadline {MAANDEN[d.month - 1]} · <Chip k={STAND[st]?.[1] || 'mu'}>{STAND[st]?.[0] || st}</Chip>
        {d.sent && <> · verstuurd op {datum(d.sent.at)} door {d.sent.by}</>}</span></div>
      <div className="btns"><select value={jaar} onChange={(e) => setJaar(Number(e.target.value))}>{[...new Set([beginJaar, beginJaar - 1, ...d.years.map(Number)])].sort((a, b) => b - a).map((j) => <option key={j} value={j}>{j}</option>)}</select>
        <Btn s icon={Settings2} onClick={instellen}>Kaders en maand</Btn>
        <Btn s v={d.frameworks.some((k) => d.perFramework[k].measurement) ? '' : 'p'} icon={Gauge} disabled={!!bezig} onClick={meten}>{bezig ? 'Bezig met meten...' : 'Meting uitvoeren'}</Btn>
        <Btn s icon={FileText} onClick={() => pdf('totaal')}>PDF</Btn>
        {d.status !== 'klaar' && d.status !== 'verstuurd' && <Btn s icon={CheckCircle2} onClick={() => status('klaar')}>Klaar</Btn>}
        <Btn s v={d.frameworks.some((k) => d.perFramework[k].measurement) ? 'p' : ''} icon={Send} onClick={versturen}>Naar de klant sturen</Btn></div></div>
    <div className="al-kaders">{d.frameworks.map((k) => { const f = d.perFramework[k]; return (
      <button key={k} type="button" className={`al-kaart ${tab === k ? 'aan' : ''}`} onClick={() => setTab(k)}>
        <b>{f.name}</b><Pct p={f.scores.total} vorig={f.prev?.total} />
        <small>techniek {f.scores.tech ?? '-'}% · organisatie {f.scores.org ?? '-'}%</small></button>); })}
      <button type="button" className={`al-kaart ${tab === 'plan' ? 'aan' : ''}`} onClick={() => setTab('plan')}><b>Verbeterplan</b><span className={`al-pct ${nOpen ? 'o' : 'g'}`}>{nOpen}</span><small>open punten</small></button>
      <button type="button" className={`al-kaart ${tab === 'bewijs' ? 'aan' : ''}`} onClick={() => setTab('bewijs')}><b>Bewijs</b><span className="al-pct b"><ClipboardList size={20} /></span><small>uit onze diensten</small></button>
    </div>
    <div className="al-samen">{d.summary.map((z, i) => <div key={i}>{z}</div>)}</div>
    {d.frameworks.includes(tab) && <Kader d={d} k={tab} cid={cid} jaar={jaar} setD={setD} pdf={pdf} />}
    {tab === 'plan' && <Plan d={d} cid={cid} jaar={jaar} setD={setD} />}
    {tab === 'bewijs' && <Bewijs d={d} />}
  </>);
}

function Kader({ d, k, cid, jaar, setD, pdf }) {
  const f = d.perFramework[k];
  const [antw, setAntw] = useState({});
  useEffect(() => { setAntw(Object.fromEntries(f.questions.map((q) => [q.key, { a: q.answer, note: q.note }]))); }, [k, d]); // eslint-disable-line react-hooks/exhaustive-deps
  const gewijzigd = f.questions.some((q) => (antw[q.key]?.a ?? '') !== q.answer || (antw[q.key]?.note ?? '') !== q.note);
  const opslaan = async () => { const r = await act('mg.al.antwoord', { companyId: cid, year: jaar, framework: k, answers: antw }, { msg: 'Opslaan...' }); if (r) { setD(r); toast('Vragenlijst opgeslagen; het verbeterplan is bijgewerkt.', 'g'); } };
  const m = f.measurement;
  return (<div className="al-blok">
    <div className="al-blokkop"><h3>{f.long}</h3><Btn s icon={FileText} onClick={() => pdf(k)}>Rapport {f.name}</Btn></div>
    <p className="hint">{f.intro}</p>
    <h4><Gauge size={15} /> Technische meting in Microsoft 365 {m && <small>· {m.at} · {m.score}%</small>}</h4>
    {!m ? <div className="hint">Nog geen meting dit jaar. Klik op 'Meting uitvoeren'.</div> : (
      <table className="prb-tabel"><tbody>{m.checks.map((c) => <tr key={c.key}><td><Chip k={{ ok: 'g', warn: 'o', err: 'r' }[c.status] || 'mu'}>{{ ok: 'in orde', warn: 'aandacht', err: 'niet in orde', unknown: 'onbekend' }[c.status]}</Chip></td>
        <td><b>{c.title}</b><div className="hint" style={{ margin: 0 }}>{c.text}</div></td><td><small>{c.category}</small></td><td><small>{c.ref}</small></td></tr>)}</tbody></table>)}
    <h4><ListChecks size={15} /> Organisatorische maatregelen (samen met de klant)</h4>
    <table className="prb-tabel al-vragen"><tbody>{f.questions.map((q) => (
      <tr key={q.key}><td style={{ width: '40%' }}><b>{q.topic}</b><div>{q.question}</div><small className="hint">{q.ref}</small></td>
        <td style={{ whiteSpace: 'nowrap' }}>{[['ja', 'Ja', 'g'], ['deels', 'Deels', 'o'], ['nee', 'Nee', 'r'], ['nvt', 'N.v.t.', 'mu']].map(([v, l, c]) => (
          <button key={v} type="button" className={`al-antw ${c} ${antw[q.key]?.a === v ? 'aan' : ''}`} onClick={() => setAntw({ ...antw, [q.key]: { ...antw[q.key], a: antw[q.key]?.a === v ? '' : v } })}>{l}</button>))}</td>
        <td><input value={antw[q.key]?.note || ''} onChange={(e) => setAntw({ ...antw, [q.key]: { ...antw[q.key], note: e.target.value } })} placeholder="Toelichting of bewijs (optioneel)" style={{ width: '100%' }} />
          {q.by && <small className="hint">{q.by}, {datum(q.at)}</small>}</td></tr>))}</tbody></table>
    <div className="btns" style={{ position: 'sticky', bottom: 0, background: 'var(--bg, #fff)', padding: '8px 0' }}><Btn v="p" disabled={!gewijzigd} onClick={opslaan}>Vragenlijst opslaan</Btn>{gewijzigd && <small className="hint">Niet opgeslagen wijzigingen</small>}</div>
  </div>);
}

function Plan({ d, cid, jaar, setD }) {
  const [nieuw, setNieuw] = useState('');
  const zet = async (a, w) => { const r = await act('mg.al.actie', { companyId: cid, year: jaar, action: { key: a.key, id: a.id, ...w } }, { quiet: true }); if (r) setD(r); };
  const weg = async (a) => { const r = await act('mg.al.actie', { companyId: cid, year: jaar, action: { key: a.key, id: a.id }, delete: true }); if (r) setD(r); };
  const toevoegen = async () => { const r = await act('mg.al.actie', { companyId: cid, year: jaar, action: { text: nieuw, framework: d.frameworks.length === 1 ? d.frameworks[0] : '' } }); if (r) { setD(r); setNieuw(''); } };
  const volg = { open: 0, klaar: 1, opgelost: 2 };
  const lijst = [...d.actions].sort((a, b) => (volg[a.status] ?? 0) - (volg[b.status] ?? 0) || ({ hoog: 0, midden: 1, laag: 2 }[a.prio] ?? 1) - ({ hoog: 0, midden: 1, laag: 2 }[b.prio] ?? 1));
  return (<div className="al-blok">
    <div className="al-blokkop"><h3>Verbeterplan</h3></div>
    <p className="hint">Komt vanzelf uit de meting (niet in orde of aandacht) en de vragenlijst (nee of deels). Wat je hier aanpast, blijft staan als je opnieuw meet. Wat bij een nieuwe meting in orde is, wordt 'opgelost'.</p>
    <div className="btns"><input value={nieuw} onChange={(e) => setNieuw(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && nieuw.trim() && toevoegen()} placeholder="Eigen verbeterpunt toevoegen" style={{ flex: 1 }} /><Btn s icon={Plus} disabled={!nieuw.trim()} onClick={toevoegen}>Toevoegen</Btn></div>
    {!lijst.length ? <div className="hint">Geen verbeterpunten. Voer de meting uit en vul de vragenlijst in.</div> : (
      <table className="prb-tabel"><thead><tr><th>Verbeterpunt</th><th>Kader</th><th>Prioriteit</th><th>Wie</th><th>Wanneer</th><th>Stand</th><th /></tr></thead><tbody>
        {lijst.map((a) => <tr key={a.key || a.id} className={a.status !== 'open' ? 'al-klaar' : ''}>
          <td>{a.text}<div className="hint" style={{ margin: 0 }}>{a.source === 'meting' ? 'uit de meting' : a.source === 'vragenlijst' ? 'uit de vragenlijst' : 'eigen punt'}{a.ref ? ` · ${a.ref}` : ''}</div></td>
          <td><small>{(a.frameworks?.length ? a.frameworks : [a.framework]).filter(Boolean).map((x) => KADER[x]).join(', ')}</small></td>
          <td><select value={a.prio || 'midden'} onChange={(e) => zet(a, { prio: e.target.value })}><option value="hoog">hoog</option><option value="midden">midden</option><option value="laag">laag</option></select></td>
          <td><select value={a.owner || 'justdata'} onChange={(e) => zet(a, { owner: e.target.value })}><option value="justdata">Justdata</option><option value="klant">Klant</option><option value="samen">Samen</option></select></td>
          <td><input type="date" value={a.due || ''} onChange={(e) => zet(a, { due: e.target.value })} /></td>
          <td><select value={a.status || 'open'} onChange={(e) => zet(a, { status: e.target.value })}><option value="open">open</option><option value="klaar">afgerond</option><option value="opgelost">opgelost</option></select></td>
          <td>{a.source === 'eigen' && <Btn s icon={Trash2} onClick={() => weg(a)} title="Verwijderen" />}</td>
        </tr>)}</tbody></table>)}
  </div>);
}

function Bewijs({ d }) {
  const b = Object.values(d.evidence || {});
  return (<div className="al-blok"><div className="al-blokkop"><h3>Wat onze diensten aantonen</h3></div>
    <p className="hint">Wordt bij 'Meting uitvoeren' opgehaald uit back-up, beveiliging (antivirus, EDR, updates, SOC) en awareness-training. Staat in het rapport als bewijs voor opdrachtgevers en auditors.</p>
    {!b.length ? <div className="hint">Nog niet opgehaald. Klik op 'Meting uitvoeren'.</div> : b.map((x) => <div key={x.title} className="al-bewijs"><h4>{x.title}</h4>
      {x.summary.length ? <ul>{x.summary.map((z, i) => <li key={i}>{z}</li>)}</ul> : <div className="hint">{x.none}</div>}</div>)}
  </div>);
}

function Versturen({ d, cid, close }) {
  const [delen, setDelen] = useState(['totaal']);
  const [contacten, setContacten] = useState(null);
  const [ont, setOnt] = useState({ aan: [], cc: [], aanExtra: '', ccExtra: '' });
  const [tekst, setTekst] = useState('');
  const [bezig, setBezig] = useState(false);
  useEffect(() => {
    api('at.contacten', { companyId: cid, companyName: d.name }, { quiet: true }).then((r) => { const l = (r.contacts || []).filter((c) => c.email); setContacten(l); setOnt(beginOntvangers(l)); }).catch(() => setContacten([]));
  }, [cid]); // eslint-disable-line react-hooks/exhaustive-deps
  const stuur = async (test) => {
    const a = adressen(ont);
    if (a.fout.length) { toast(`Geen geldig adres: ${a.fout.join(', ')}`, 'e'); return; }
    setBezig(true);
    const r = await act('mg.al.versturen', { companyId: cid, year: d.year, parts: delen, to: test ? [] : a.to, cc: a.cc, message: tekst, test }, { msg: test ? 'Proef naar jezelf...' : 'Versturen...' });
    setBezig(false);
    if (r) { toast(test ? 'Proef verstuurd naar jezelf.' : `Verstuurd: ${r.files.join(', ')}`, 'g'); if (!test) close(true); }
  };
  return (<>
    <h3><Send size={17} /> Alignement {d.year} naar {d.name}</h3>
    <label className="f">Welke rapporten (als PDF-bijlage)</label>
    <div className="btns">{[['totaal', 'Totaalrapport (alle kaders)'], ...d.frameworks.map((k) => [k, `Rapport ${KADER[k]}`])].map(([v, l]) => (
      <label key={v} className="chk"><input type="checkbox" checked={delen.includes(v)} onChange={(e) => setDelen(e.target.checked ? [...delen, v] : delen.filter((x) => x !== v))} /> {l}</label>))}</div>
    <label className="f">Aan</label>
    {!contacten ? <Loading text="Contactpersonen ophalen..." /> : <Ontvangers value={ont} onChange={setOnt} contacts={contacten} bedrijf={{ id: cid, name: d.name }} ccHint="Bijv. de accountmanager (optioneel)" />}
    <label className="f">Bericht (optioneel)</label>
    <textarea rows={4} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Leeg = standaardtekst: wat het rapport is, de scores per kader en het aantal open verbeterpunten." />
    {d.actions.filter((a) => a.status === 'open' && !a.due).length > 0 && <Msg kind="warn">{d.actions.filter((a) => a.status === 'open' && !a.due).length} open verbeterpunt(en) zonder datum: in het rapport staat dan 'in overleg'.</Msg>}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn disabled={bezig || !delen.length} onClick={() => stuur(true)}>Proef naar mijzelf</Btn>
      <Btn v="p" icon={Send} disabled={bezig || !delen.length || !adressen(ont).to.length} onClick={() => stuur(false)}>Versturen</Btn></div>
  </>);
}
