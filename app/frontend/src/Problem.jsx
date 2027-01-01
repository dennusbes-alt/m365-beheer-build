// Tickets samenvoegen en problems (v2.85). Samenwerken met Autotask: de backend (h_problem.py) doet wat Autotask zelf doet bij
// 'Merge' en 'Mark as Incident & Associate with a New Problem'. Overal dezelfde vensters: ticketvenster, Mijn tickets, dashboards.
import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, GitMerge, Link2, Puzzle, Unlink } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox, Kies } from './ui.jsx';
import { naast, openTicket } from './store.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const kan = (t) => t && t.kind !== 'problem';   // een problem krijgt incidenten; wijzigingen en service requests mogen wel (v2.129.4)
const SOORT = { incident: 'Incident', service: 'Service request', change: 'Wijziging' };

const plat = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();   // 'kubra' vindt ook 'Kübra'
const contact = (x) => (typeof x?.contact === 'string' ? x.contact : x?.contact?.name || '');   // lijst = naam, ticketvenster = object
const zoekt = (x, q) => plat(q).replace(/(\S)\s*[(<][^()<>]*@[^()<>]*[)>]/g, '$1').split(/\s+/).every((w) => plat(`${x.number} ${x.title} ${x.contact || ''} ${x.contactEmail || ''} ${x.assigned || ''}`).includes(w));

// ---------------------------------------------------------------- samenvoegen
// Vanuit één ticket: kies de andere tickets (zelfde klant) en welk ticket blijft. Vanuit een selectie (tickets): alleen kiezen welk blijft.
export async function samenvoegen(t, gekozen = null) {
  if (gekozen) {
    const fout = gekozen.find((x) => !kan(x));
    if (fout) { toast(`${fout.number} is een problem. Koppel het andere ticket daar als incident aan.`, 'e'); return false; }
    if (new Set(gekozen.map((x) => String(x.companyId))).size > 1) { toast('Alleen tickets van dezelfde klant kunnen worden samengevoegd.', 'e'); return false; }
  }
  const r = await openModal((close) => <Samenvoegen t={t} gekozen={gekozen} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('sd.merge', { targetId: r.doel, ids: r.ids }, { msg: 'Tickets samenvoegen in Autotask...' });
  if (!x) return false;
  const kept = x.merged.reduce((n, m) => n + (m.timesKept || 0), 0);
  const open = x.merged.filter((m) => m.stillOpen).map((m) => m.number);
  toast(`${x.merged.length} ticket(s) samengevoegd in ${x.target.number}${kept ? `; ${kept} tijdregel(s) bleven op het oude ticket (gefactureerd)` : ''}${open.length ? `. Autotask liet ${open.join(', ')} niet afsluiten: rond dat ticket zelf af` : ''}.`, open.length ? '' : 'g');
  return x;
}

function Samenvoegen({ t, gekozen, close }) {
  const [d, setD] = useState(gekozen ? { tickets: gekozen } : null);
  const [sel, setSel] = useState(() => new Set(gekozen ? gekozen.map((x) => x.id) : []));
  const [keus, setDoel] = useState(() => (gekozen ? [...gekozen].sort((a, b) => (b.age || 0) - (a.age || 0))[0]?.id : t.id));
  const [q, setQ] = useState('');
  useEffect(() => {
    if (gekozen) api('sd.merge.kandidaten', { ids: gekozen.map((x) => x.id) }, { quiet: true }).then((x) => setD({ tickets: gekozen, fixed: x.fixed })).catch(() => {});
    else api('sd.merge.kandidaten', { id: t.id }, { quiet: true }).then(setD).catch((e) => setD({ tickets: [], fout: e.message }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Open tickets van deze klant ophalen..." />;
  const lijst = (d.tickets || []).filter(kan).filter((x) => zoekt(x, q))
    .sort((a, b) => (b.contact && b.contact === contact(t) ? 1 : 0) - (a.contact && a.contact === contact(t) ? 1 : 0));   // zelfde contactpersoon eerst
  const vast = (x) => d.fixed?.[x.id];
  const betrokken = gekozen ? gekozen : [t, ...(d.tickets || []).filter((x) => sel.has(x.id))];
  const prijs = betrokken.filter(vast);
  const doel = prijs.length === 1 ? prijs[0].id : betrokken.some((x) => x.id === keus) ? keus : betrokken[0]?.id;   // vaste prijs blijft altijd bestaan
  const ids = betrokken.map((x) => x.id).filter((i) => i !== doel);
  const info = (x) => [SOORT[x.kind], vast(x) && 'vaste prijs', contact(x), x.status, x.assigned, x.created].filter(Boolean).join(' · ');
  const blijft = betrokken.find((x) => x.id === doel);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><GitMerge size={18} />Tickets samenvoegen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor meldingen die ten onrechte dubbel zijn binnengekomen. Zoals in Autotask: notities, omschrijving, tijd, bijlagen en de contactpersoon gaan naar het ticket dat blijft; de andere tickets krijgen de status Complete met een verwijzing.</div>
      {d.fout && <Msg kind="warn">{d.fout}</Msg>}
      {!gekozen && <>
        <label className="f">Welke tickets van {t.company || 'deze klant'} zijn hetzelfde als {t.number}?</label>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek op contactpersoon, nummer of onderwerp" />
        <div className="list" style={{ maxHeight: 260, marginTop: 6 }}>
          {lijst.map((x) => (
            <label key={x.id} className={`li${sel.has(x.id) ? ' on' : ''}`}>
              <input type="checkbox" checked={sel.has(x.id)} onChange={() => setSel((s) => { const n = new Set(s); if (n.has(x.id)) n.delete(x.id); else n.add(x.id); return n; })} />
              <span className="m"><b>{x.title}</b><small>{x.number} · {info(x)}</small></span>
            </label>))}
          {!lijst.length && <div className="li empty">{q ? `Geen open ticket van deze klant gevonden met '${q}'.` : 'Geen andere open tickets van deze klant.'} Afgeronde tickets en tickets die klaarstaan voor facturatie staan hier niet bij.</div>}
        </div>
      </>}
      {betrokken.length > 1 && <>
        <label className="f">Welk ticket blijft?</label>
        <div className="list" style={{ maxHeight: 220 }}>
          {betrokken.map((x) => (
            <label key={x.id} className={`li${doel === x.id ? ' on' : ''}`}>
              <input type="radio" name="blijft" checked={doel === x.id} disabled={prijs.length > 0} onChange={() => setDoel(x.id)} />
              <span className="m"><b>{x.number} · {x.title}</b><small>{x.id === t?.id && !gekozen ? 'dit ticket · ' : ''}{info(x)}</small></span>
            </label>))}
        </div>
        {prijs.length > 1 ? <Msg kind="warn">{prijs.map((x) => x.number).join(' en ')} hebben elk een eigen vaste prijs en kunnen niet worden samengevoegd.</Msg>
          : prijs.length === 1 && <Msg kind="info"><b>{prijs[0].number}</b> heeft een vaste prijs en blijft daarom altijd bestaan. Tijd die al op het andere ticket is geboekt, houdt zijn eigen contract en valt niet vanzelf onder de vaste prijs.</Msg>}
        <Msg kind="info"><b>{ids.length}</b> ticket(s) gaan op in <b>{blijft?.number}</b> en krijgen de status Complete. Gefactureerde tijd blijft op het oude ticket staan (dat staat in de notitie). Dit is in Autotask niet terug te draaien.</Msg>
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ids.length || !doel || prijs.length > 1} onClick={() => close({ doel, ids })}><GitMerge size={15} /> {ids.length ? `${ids.length} samenvoegen in ${blijft?.number}` : 'Samenvoegen'}</button></div>
    </>);
}

// ---------------------------------------------------------------- problem maken of koppelen
// tickets: één of meer incidenten. Kies: nieuw problem (titel) of koppelen aan een bestaand open problem.
export async function problemMaken(tickets, metKandidaten = true) {
  const fout = tickets.find((x) => x.kind === 'problem' || x.kind === 'change');
  if (fout) { toast(`${fout.number} is zelf een ${fout.kind === 'problem' ? 'problem' : 'change request'} en kan geen incident worden.`, 'e'); return false; }
  const r = await openModal((close) => <ProblemKiezen tickets={tickets} metKandidaten={metKandidaten && tickets.length === 1} close={close} />, { wide: true });
  if (!r) return false;
  const doe = (move) => api(r.problemId ? 'sd.problem.koppel' : 'sd.problem.nieuw', { ...r, move }, { msg: r.problemId ? 'Koppelen aan het problem...' : 'Problem aanmaken in Autotask...', quiet: true });
  let x;
  try { x = await doe(false); } catch (e) {
    if (!/al bij een/.test(e.message || '')) { toast(e.message, 'e'); return false; }
    if (!await ask(`${e.message}\n\nVerplaatsen naar ${r.problemId ? 'het gekozen' : 'het nieuwe'} problem?`, 'Verplaatsen')) return false;
    try { x = await doe(true); } catch (e2) { toast(e2.message, 'e'); return false; }
  }
  toast(r.problemId ? `${x.linked.length} incident(en) gekoppeld aan problem ${x.problem.number}.` : `Problem ${x.problem.number} aangemaakt met ${x.linked.length} incident(en).`, 'g');
  return x;
}

function ProblemKiezen({ tickets, metKandidaten, close }) {
  const t = tickets[0];
  const [d, setD] = useState(null);
  const [wijze, setWijze] = useState('nieuw');
  const [pid, setPid] = useState('');
  const [titel, setTitel] = useState(tickets.length === 1 ? t.title : '');
  const [extra, setExtra] = useState(() => new Set());
  useEffect(() => {
    (metKandidaten ? api('sd.merge.kandidaten', { id: t.id }, { quiet: true }) : api('sd.problem.lijst', {}, { quiet: true }))
      .then((x) => { setD(x); if ((x.problems || []).length) setPid(String(x.problems[0].id)); }).catch((e) => setD({ tickets: [], problems: [], fout: e.message }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Open problems ophalen..." />;
  const kandidaten = (d.tickets || []).filter((x) => x.kind !== 'problem' && x.kind !== 'change');
  const ids = [...tickets.map((x) => x.id), ...extra];
  const ok = wijze === 'nieuw' ? titel.trim().length > 2 : !!pid;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Puzzle size={18} />Problem: dezelfde oorzaak achter meerdere incidenten</h3>
      <div className="hint" style={{ marginTop: 0 }}>Komt een storing terug, of hebben meerdere meldingen dezelfde oorzaak? Maak er een problem van. De incidenten blijven bestaan (en hun tijd wordt op elk incident gefactureerd); het problem gaat naar de tweede lijn, die de oorzaak oplost en daarna alle incidenten tegelijk kan afronden.</div>
      {d.fout && <Msg kind="warn">{d.fout}</Msg>}
      <div className="btns" style={{ margin: '6px 0' }}>
        <Kies on={wijze === 'nieuw'} onClick={() => setWijze('nieuw')}>Nieuw problem</Kies>
        <Kies on={wijze === 'bestaand'} disabled={!(d.problems || []).length} onClick={() => setWijze('bestaand')}>Aan bestaand problem koppelen ({(d.problems || []).length})</Kies>
      </div>
      {wijze === 'nieuw' ? <>
        <label className="f">Titel van het problem</label>
        <input value={titel} onChange={(e) => setTitel(e.target.value)} placeholder="Bijv. Printers op kantoor Lelystad vallen steeds uit" style={{ width: '100%' }} autoFocus />
      </> : <>
        <label className="f">Open problems</label>
        <div className="list" style={{ maxHeight: 220 }}>
          {(d.problems || []).map((p) => (
            <label key={p.id} className={`li${String(p.id) === pid ? ' on' : ''}`}>
              <input type="radio" name="problem" checked={String(p.id) === pid} onChange={() => setPid(String(p.id))} />
              <span className="m"><b>{p.number} · {p.title}</b><small>{[p.company, `${p.incidentsOpen} open incident(en)`, p.assigned].filter(Boolean).join(' · ')}</small></span>
            </label>))}
        </div>
      </>}
      {metKandidaten && kandidaten.length > 0 && <>
        <label className="f">Nog meer meldingen van {t.company} met dezelfde oorzaak? (optioneel)</label>
        <div className="list" style={{ maxHeight: 200 }}>
          {kandidaten.map((x) => (
            <label key={x.id} className={`li${extra.has(x.id) ? ' on' : ''}`}>
              <input type="checkbox" checked={extra.has(x.id)} onChange={() => setExtra((s) => { const n = new Set(s); if (n.has(x.id)) n.delete(x.id); else n.add(x.id); return n; })} />
              <span className="m"><b>{x.title}</b><small>{[x.number, x.status, x.problemId ? 'hoort al bij een problem' : ''].filter(Boolean).join(' · ')}</small></span>
            </label>))}
        </div>
      </>}
      <div className="hint">Als incident: {ids.length} ticket(s){tickets.length > 1 ? ` (${tickets.map((x) => x.number).join(', ')})` : ` (${t.number}${extra.size ? ` + ${extra.size}` : ''})`}. Een service request wordt daarbij een incident, zoals in Autotask.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close(wijze === 'nieuw' ? { ids, title: titel.trim() } : { problemId: +pid, ids })}><Puzzle size={15} /> {wijze === 'nieuw' ? 'Problem maken' : 'Koppelen'}</button></div>
    </>);
}

// ---------------------------------------------------------------- in het ticketvenster
export function ProblemChip({ t }) {
  if (t.kind === 'problem') return <Chip k="pu" title="Problem: oorzaak achter meerdere incidenten"><Puzzle size={11} /> problem{t.incidents ? ` · ${t.incidents.open} open incident(en)` : ''}</Chip>;
  if (t.problem?.id) return <button type="button" className="chip pu" style={{ cursor: 'pointer', border: 0 }} {...naast('ticket', t.problem.id)} onClick={() => openTicket(t.problem.id)} title="Dit incident hoort bij een problem: openen">
    <Puzzle size={11} /> problem {t.problem.number}</button>;
  return null;
}

// Kaart bij een problem (incidenten, koppelen, afronden) of een balk bij een incident dat bij een problem hoort.
export function ProblemKaart({ t, klaar }) {
  const [inc, setInc] = useState(null);
  const laad = () => api('sd.problem.incidenten', { id: t.id }, { quiet: true }).then((x) => setInc(x.incidents)).catch(() => setInc([]));
  useEffect(() => { if (t.kind === 'problem') laad(); }, [t.id, t.kind]); // eslint-disable-line react-hooks/exhaustive-deps
  if (t.problem?.id) {
    return (
      <div className="card pb-balk"><Puzzle size={18} /><span>Dit incident hoort bij problem <button type="button" className="tv-open" {...naast('ticket', t.problem.id)} onClick={() => openTicket(t.problem.id)}><b>{t.problem.number}</b> {t.problem.title}</button>. De oorzaak wordt daar opgelost; wordt het problem afgerond, dan kan dit incident mee.</span>
        <Btn s icon={Unlink} onClick={async () => { if (await ask(`${t.number} loskoppelen van problem ${t.problem.number}?`, 'Loskoppelen') && await act('sd.problem.los', { ids: [t.id] }, { msg: 'Loskoppelen...' })) { toast('Losgekoppeld van het problem.', 'g'); klaar(); } }}>Loskoppelen</Btn></div>);
  }
  if (t.kind !== 'problem') return null;
  const open = (inc || []).filter((x) => !x.done);
  const koppelen = async () => {
    const r = await openModal((close) => <IncidentKiezen t={t} close={close} />, { wide: true });
    if (r?.length && await act('sd.problem.koppel', { problemId: t.id, ids: r, move: true }, { msg: 'Incidenten koppelen...' })) { toast('Incidenten bijgewerkt.', 'g'); laad(); klaar(); }
  };
  const afronden = async () => {
    const r = await openModal((close) => <ProblemAfronden t={t} open={open.length} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('sd.problem.afronden', { id: t.id, ...r }, { msg: 'Problem afronden in Autotask...' });
    if (x) { toast(`${x.done === false ? `Problem ${t.number} is nog niet afgerond` : `Problem ${t.number} afgerond`}${x.closed.length ? ` met ${x.closed.length} incident(en)` : ''}.`, 'g'); klaar(); }
  };
  return (
    <div className="card pb-kaart">
      <h3><Puzzle size={17} /><span style={{ flex: 1 }}>Incidenten van dit problem {inc && <Chip k="pu">{open.length} open · {inc.length} totaal</Chip>}</span>
        <Btn s icon={Link2} onClick={koppelen}>Incidenten koppelen</Btn>
        <Btn s v="p" icon={CheckCircle2} onClick={afronden}>Problem afronden</Btn></h3>
      {!inc ? <Loading text="Incidenten ophalen..." /> : !inc.length ? <div className="hint">Nog geen incidenten gekoppeld. Koppel de meldingen met dezelfde oorzaak.</div> : (
        <div className="list" style={{ maxHeight: 260 }}>
          {inc.map((x) => (
            <div key={x.id} className={`li${x.done ? ' grey' : ''}`}>
              {x.done ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
              <button type="button" className="m tv-open" style={{ textAlign: 'left' }} {...naast('ticket', x.id)} onClick={() => openTicket(x.id)}><b>{x.number} · {x.title}</b><small>{[x.company, x.status, x.created].filter(Boolean).join(' · ')}</small></button>
              {!x.done && <Btn s icon={Unlink} title="Loskoppelen" onClick={async () => { if (await act('sd.problem.los', { ids: [x.id] }, { msg: 'Loskoppelen...' })) { laad(); klaar(); } }} />}
            </div>))}
        </div>)}
    </div>);
}

function IncidentKiezen({ t, close }) {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState(() => new Set());
  const [q, setQ] = useState('');
  useEffect(() => { api('sd.merge.kandidaten', { id: t.id }, { quiet: true }).then(setD).catch((e) => setD({ tickets: [], fout: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Open tickets ophalen..." />;
  const lijst = (d.tickets || []).filter((x) => x.kind !== 'problem' && x.kind !== 'change' && String(x.problemId || '') !== String(t.id))
    .filter((x) => zoekt(x, q));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Link2 size={18} />Incidenten koppelen aan {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Open tickets van {t.company}. Een ticket dat al bij een ander problem hoort, wordt verplaatst (een incident hoort bij hooguit één problem).</div>
      {d.fout && <Msg kind="warn">{d.fout}</Msg>}
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op contactpersoon, nummer of onderwerp" />
      <div className="list" style={{ maxHeight: 320, marginTop: 6 }}>
        {lijst.map((x) => (
          <label key={x.id} className={`li${sel.has(x.id) ? ' on' : ''}`}>
            <input type="checkbox" checked={sel.has(x.id)} onChange={() => setSel((s) => { const n = new Set(s); if (n.has(x.id)) n.delete(x.id); else n.add(x.id); return n; })} />
            <span className="m"><b>{x.title}</b><small>{[x.number, x.status, x.problemId ? 'hoort bij een ander problem' : ''].filter(Boolean).join(' · ')}</small></span>
          </label>))}
        {!lijst.length && <div className="li empty">Geen andere open tickets van deze klant.</div>}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!sel.size} onClick={() => close([...sel])}>{sel.size} koppelen</button></div>
    </>);
}

function ProblemAfronden({ t, open, close }) {
  const [tekst, setTekst] = useState('');
  const [mee, setMee] = useState(true);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Problem {t.number} afronden</h3>
      <label className="f">Oorzaak en oplossing</label>
      <><textarea rows={5} autoFocus value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Bijv. Printerdriver na Windows-update vervangen door versie 3.2; getest op alle werkplekken." /><Schrijfhulp tekst={tekst} soort={'oplossing'} titel={''} onVervang={setTekst} /></>
      {open > 0 && <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 10 }}><input type="checkbox" checked={mee} onChange={(e) => setMee(e.target.checked)} />
        Ook de {open} open incident(en) afronden met deze oplossing (zoals Autotask vraagt)</label>}
      <div className="hint">Tijd boek je zoals altijd op de tickets zelf: tijd op een problem wordt niet over de incidenten verdeeld.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={tekst.trim().length < 5} onClick={() => close({ resolution: tekst.trim(), incidents: mee && open > 0 })}>Afronden</button></div>
    </>);
}
