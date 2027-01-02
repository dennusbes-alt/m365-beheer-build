// Klanttevredenheid (Beheer, alleen directie, v2.173): per klant zien of het rapport is verstuurd, gesprekken met cijfers, verbeterplannen
// met nulmeting en meting na afloop, en de blokuren. Backend: h_tevredenheid.py (mg.kt.*), versturen: RapportSturen.jsx.
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArrowLeft, CalendarPlus, CheckCircle2, ClipboardList, Download, FileText, Gauge, HeartHandshake, Hourglass, Mail, MessageSquare, Pencil, Plus, Send, Star, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Leeg, Loading, MeerMenu, SearchBox, SubNav, Vernieuw, csv } from './ui.jsx';
import { Filterbalk, Hero, Kpi, StatusPill, UitlegKnop, Uitlegblok, WbKeuze } from './Rijk.jsx';
import { nl } from './Grafiek.jsx';
import { AanKlant, dagNl, rapportSturen } from './RapportSturen.jsx';
import { BlokBalk, BlokurenNieuw } from './Blokuren.jsx';

const STAND = { ok: ['g', 'Verstuurd'], deels: ['o', 'Deels verstuurd'], niet: ['r', 'Niet verstuurd'], gepland: ['b', 'Gaat vanzelf'], oud: ['gb', 'Niet bijgehouden'], geen: ['gb', 'Geen rapport afgesproken'] };
const HOE = { auto: 'automatisch', los: 'zelf verstuurd', zelf: 'zelf gegeven' };
const moment = (s) => (s ? `${dagNl(s)}${s.length > 10 ? ` ${s.slice(11, 16)}` : ''}` : '');
const cijfer = (n) => nl(n, n % 1 ? 1 : 0);

export default function Klanttevredenheid() {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(null);
  const laad = (fresh) => api('mg.kt.overzicht', { fresh }, { quiet: true }).then(setD).catch((e) => setD((o) => (o?.rows ? (toast(e.message, 'e'), o) : { error: e.message, rows: [] })));
  useEffect(() => { laad(); }, []);
  if (open) return <Klant klant={open} terug={() => { setOpen(null); laad(); }} />;
  if (!d) return <Loading text="Klanten ophalen..." />;
  if (d.error) return <><Hero icon={HeartHandshake} titel="Klanttevredenheid" /><Msg kind="warn">{d.error}</Msg><Btn onClick={() => { setD(null); laad(true); }}>Opnieuw proberen</Btn></>;
  return <Overzicht d={d} open={setOpen} laad={laad} />;
}

// ================================================================ alle klanten
const UITLEG = [
  ['Rapport', 'De app kijkt per klant naar de laatst afgelopen periode. Rood: er is nog niets verstuurd. Oranje: een deel is verstuurd. Blauw: de app verstuurt het vanzelf.'],
  ['Wat geldt voor wie', 'Een klant zonder back-up krijgt geen back-uprapport. De app ziet dat zelf. Klopt het niet, zet het dan om bij de klant.'],
  ['Gesprek', 'Voer minstens één keer per jaar een gesprek, het liefst in januari. Vraag om cijfers, zodat je elk jaar kunt vergelijken.'],
  ['Verbeterplan', 'Kan er iets beter? Maak een plan. De app meet meteen hoe het er nu voor staat en meet later opnieuw, zodat je de klant laat zien wat er is verbeterd.']];

function Overzicht({ d, open, laad }) {
  const [q, setQ] = useState('');
  const [f, setF] = useState('');
  const [alle, setAlle] = useState(false);
  const [uitleg, setUitleg] = useState(false);
  const k = d.kpi;
  const past = { niet: (r) => ['niet', 'gepland'].includes(r.status), deels: (r) => r.status === 'deels', gesprek: (r) => !r.talk.thisYear, plan: (r) => r.plans > 0, blok: (r) => r.blok };
  const rijen = useMemo(() => d.rows.filter((r) => (alle || q ? true : !r.other) && (!f || past[f](r)) && (!q || r.name.toLowerCase().includes(q.toLowerCase()))), [d, q, f, alle]); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (x) => setF(f === x ? '' : x);
  const label = Object.fromEntries(d.parts.map((p) => [p.key, p.label]));
  const stuur = async (r) => { if (await rapportSturen({ companyId: r.id, company: r.name, period: r.periods[0]?.key, parts: r.status === 'deels' ? r.periods[0].missing : undefined })) laad(); };
  return (
    <div className="klanten breed ktv">
      <Hero icon={HeartHandshake} titel="Klanttevredenheid" sub="Wat doen we voor de klant, en weet de klant dat ook?" acties={<><UitlegKnop open={uitleg} onClick={() => setUitleg(!uitleg)} /><Vernieuw onClick={() => laad(true)} /></>}>
        <Kpi icon={Send} n={`${k.sent}/${k.due}`} l="Rapport verstuurd" s="laatste periode" k={k.sent === k.due ? 'g' : 'b'} />
        <Kpi icon={AlertTriangle} n={k.missing} l="Nog niet verstuurd" s={k.partial ? `en ${k.partial} deels` : ''} k="r" stil={!k.missing} on={f === 'niet'} onClick={() => zet('niet')} />
        <Kpi icon={MessageSquare} n={`${k.talked}/${k.customers}`} l={`Gesproken in ${k.year}`} s={k.planned ? `${k.planned} gepland` : ''} k="c" on={f === 'gesprek'} onClick={() => zet('gesprek')} />
        <Kpi icon={Star} n={k.grade == null ? '-' : nl(k.grade, 1)} l="Gemiddeld cijfer" s={k.grades ? `van ${k.grades} ${k.grades === 1 ? 'klant' : 'klanten'}` : 'nog geen cijfers'} k="g" stil={k.grade == null} />
        <Kpi icon={ClipboardList} n={k.plans} l="Lopende verbeterplannen" k="o" stil={!k.plans} on={f === 'plan'} onClick={() => zet('plan')} />
      </Hero>
      {uitleg && <Uitlegblok regels={UITLEG} />}
      {d.unknown.length > 0 && <Msg>De app kan nu niet zien voor welke klanten {d.unknown.join(', ')} geldt. Die onderdelen tellen voorlopig mee. Kijk het later nog eens na met Vernieuwen.</Msg>}
      <Filterbalk rechts={<Btn s icon={Download} onClick={() => csv('klanttevredenheid', [['Klant', 'Rapport', 'Periode', 'Mist', 'Laatst verstuurd', 'Laatste gesprek', 'Volgend gesprek', 'Cijfer', 'Verbeterplannen'],
        ...rijen.map((r) => [r.name, STAND[r.status][1], r.periods[0]?.label || '', (r.periods[0]?.missing || []).map((x) => label[x]).join(', '), dagNl(r.lastSent), dagNl(r.talk.last), dagNl(r.talk.next), r.talk.grade ?? '', r.plans])])}>CSV</Btn>}>
        <SearchBox value={q} onChange={setQ} placeholder="Klant zoeken..." />
        <WbKeuze value={f} onChange={setF} leeg="Alle klanten" label="Filter" opties={[['niet', 'Rapport nog niet verstuurd'], ['deels', 'Rapport deels verstuurd'], ['gesprek', `Nog niet gesproken in ${k.year}`], ['plan', 'Met een verbeterplan'], ['blok', 'Met blokuren']]} />
        <Check checked={alle} onChange={setAlle}>Ook klanten zonder vast contract</Check>
      </Filterbalk>
      {!rijen.length ? <Leeg icon={HeartHandshake} titel="Geen klanten gevonden" uitleg={f || q ? 'Pas het filter of de zoekterm aan.' : ''} /> : (
        <div className="tbl"><table className="vastkop kt-tabel">
          <thead><tr><th>Klant</th><th>Rapport</th><th>Laatste vier</th><th>Gesprek</th><th>Cijfer</th><th>Verbeterplan</th><th /></tr></thead>
          <tbody>{rijen.map((r) => (
            <tr key={r.id} onClick={() => open({ id: r.id, name: r.name })} style={{ cursor: 'pointer' }}>
              <td><button type="button" className="linkknop" onClick={(e) => { e.stopPropagation(); open({ id: r.id, name: r.name }); }}><b>{r.name}</b></button>{r.blok && <> <Chip k="b">blokuren</Chip></>}</td>
              <td><StatusPill k={STAND[r.status][0]}>{STAND[r.status][1]}</StatusPill>
                <small>{r.periods[0] ? r.periods[0].label : r.why}{r.status === 'deels' && `, mist: ${r.periods[0].missing.map((x) => label[x]).join(', ')}`}{r.auto.some((a) => a.error) && <em className="rood"> automatisch versturen mislukt</em>}</small></td>
              <td><span className="kt-stippen">{[...r.periods].reverse().map((p) => <i key={p.key} className={`s-${p.state}`} title={`${p.label}: ${STAND[p.state][1].toLowerCase()}`} />)}</span></td>
              <td>{r.talk.overdue ? <span className="rood">Was gepland op {dagNl(r.talk.next)}</span> : r.talk.next ? <>Gepland {moment(r.talk.next)}</> : r.talk.last ? dagNl(r.talk.last) : <span className="mu">Nog geen</span>}</td>
              <td>{r.talk.grade ? <b className={r.talk.grade >= 8 ? 'groen' : r.talk.grade < 6 ? 'rood' : ''}>{cijfer(r.talk.grade)}</b> : <span className="mu">-</span>}</td>
              <td>{r.plans ? <Chip k={r.late || r.measure ? 'o' : 'b'}>{r.measure ? 'tijd om te meten' : r.late ? `${r.late} te laat` : 'loopt'}</Chip> : <span className="mu">-</span>}</td>
              <td onClick={(e) => e.stopPropagation()}>{r.periods.length > 0 && r.status !== 'ok' && r.status !== 'oud' && <Btn s icon={Send} onClick={() => stuur(r)}>Versturen</Btn>}</td>
            </tr>))}</tbody>
        </table></div>)}
    </div>);
}

// ================================================================ één klant
function Klant({ klant, terug }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('rapport');
  const o = { companyId: klant.id, company: klant.name };
  const laad = (fresh) => api('mg.kt.klant', { ...o, fresh }, { quiet: true }).then(setD).catch((e) => setD((x) => (x?.row ? (toast(e.message, 'e'), x) : { error: e.message })));
  useEffect(() => { laad(true); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const kop = <Btn icon={ArrowLeft} onClick={terug}>Alle klanten</Btn>;
  if (!d) return <div className="klanten breed ktv"><Hero icon={HeartHandshake} titel={klant.name} acties={kop} /><Loading text="Gegevens van de klant ophalen..." /></div>;
  if (d.error) return <div className="klanten breed ktv"><Hero icon={HeartHandshake} titel={klant.name} acties={kop} /><Msg kind="warn">{d.error}</Msg></div>;
  const r = d.row;
  const p = { d, o, laad: () => laad(true) };
  return (
    <div className="klanten breed ktv">
      <Hero icon={HeartHandshake} titel={klant.name} sub="Rapporten, gesprekken en verbeterplannen" acties={kop}>
        <Kpi icon={Send} n={STAND[r.status][1]} l="Laatste rapport" s={r.periods[0]?.label || ''} k={{ g: 'g', o: 'o', r: 'r', b: 'b' }[STAND[r.status][0]] || 'n'} onClick={() => setTab('rapport')} />
        <Kpi icon={MessageSquare} n={r.talk.next ? dagNl(r.talk.next) : r.talk.last ? dagNl(r.talk.last) : 'Nog geen'} l={r.talk.next ? 'Gesprek gepland' : 'Laatste gesprek'} k="c" onClick={() => setTab('gesprek')} />
        <Kpi icon={Star} n={r.talk.grade ? cijfer(r.talk.grade) : '-'} l="Rapportcijfer" k="g" stil={!r.talk.grade} />
        <Kpi icon={ClipboardList} n={r.plans} l="Lopende verbeterplannen" k="o" stil={!r.plans} onClick={() => setTab('plan')} />
      </Hero>
      <SubNav items={[['rapport', 'Rapporten', Send], ['gesprek', 'Gesprekken', MessageSquare, d.talks.length || undefined], ['plan', 'Verbeterplannen', ClipboardList, d.plans.length || undefined], ['blok', 'Blokuren', Hourglass]]} value={tab} onChange={setTab} />
      {tab === 'rapport' ? <Rapporten {...p} /> : tab === 'gesprek' ? <Gesprekken {...p} /> : tab === 'plan' ? <Plannen {...p} /> : <Blok {...p} />}
    </div>);
}

function Rapporten({ d, o, laad }) {
  const r = d.row;
  const label = Object.fromEntries(d.parts.map((p) => [p.key, p.label]));
  const [why, setWhy] = useState(r.why);
  const zet = async (x) => { if (await act('mg.kt.instellen', { ...o, ...x })) laad(); };
  const stuur = async (x = {}) => { if (await rapportSturen({ ...o, ...x })) laad(); };
  const weg = async (s) => { if (await ask('Deze regel weghalen uit de lijst?', 'Weghalen', true) && await act('mg.kt.verzonden.weg', { companyId: o.companyId, id: s.id })) laad(); };
  return (
    <>
      <Card title="Is het rapport verstuurd?" icon={Send} right={<Btn s v="p" icon={Send} onClick={() => stuur({ period: r.periods[0]?.key })}>Rapport versturen</Btn>}>
        <div className="kt-rij"><label>Hoe vaak krijgt deze klant een rapport?</label>
          <select value={r.freqAuto ? '' : r.freq} onChange={(e) => zet({ freq: e.target.value, why })}>
            <option value="">Vanzelf ({d.freqs[r.freqAuto ? r.freq : 'K'].toLowerCase()})</option>
            {Object.entries(d.freqs).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          {r.freq === 'geen' && !r.freqAuto && <input value={why} onChange={(e) => setWhy(e.target.value)} onBlur={() => why !== r.why && zet({ freq: 'geen', why })} placeholder="Waarom niet? (voor je collega's)" />}
        </div>
        {r.periods.length > 0 && <div className="kt-periodes">{r.periods.map((p) => (
          <div key={p.key} className={`kt-periode s-${p.state}`}>
            <b>{p.label}</b><StatusPill k={STAND[p.state][0]}>{STAND[p.state][1]}</StatusPill>
            <small>{p.state === 'deels' ? `Mist nog: ${p.missing.map((x) => label[x]).join(', ')}` : p.at ? `Op ${dagNl(p.at)}` : p.state === 'oud' ? 'Van voor deze lijst' : 'Nog niets verstuurd'}</small>
            {['niet', 'deels'].includes(p.state) && <Btn s icon={Send} onClick={() => stuur({ period: p.key, parts: p.state === 'deels' ? p.missing : undefined })}>Versturen</Btn>}
          </div>))}</div>}
        {d.auto.length > 0 ? d.auto.map((a) => <div key={a.id} className="hint">{a.active === false ? 'Automatisch versturen staat op pauze.' : `Gaat vanzelf: ${d.freqs[a.kind].toLowerCase()} naar ${a.to.join(', ')}. Volgende keer: ${a.next}.`}{a.lastError && <span className="rood"> Laatste keer mislukt: {a.lastError}</span>}</div>)
          : r.freq !== 'geen' && <div className="hint">Dit rapport gaat nog niet vanzelf. Stel dat in bij Management {'>'} Klantrapportages {'>'} Automatisch versturen.</div>}
      </Card>
      <Card title="Wat geldt voor deze klant?" icon={CheckCircle2}>
        <p className="hint">Alleen wat aan staat, kan naar de klant. De app ziet zelf wat de klant afneemt; klopt het niet, zet het dan om.</p>
        <div className="kt-delen">{d.parts.map((p) => (
          <div key={p.key} className={p.on ? 'aan' : ''}>
            <Check checked={p.on} onChange={(x) => zet({ parts: { [p.key]: x ? (p.auto === false ? 'ja' : '') : (p.auto === false ? '' : 'nee') } })}><b>{p.label}</b></Check>
            <small>{p.choice ? 'Door jullie gekozen' : p.auto === null ? 'Nu niet te bepalen, telt mee' : p.auto ? 'Klant heeft dit' : 'Niet gevonden bij deze klant'}</small>
          </div>))}</div>
        {d.org.kids.length > 0 && <Check checked={d.org.on} onChange={(x) => zet({ kids: x })}>Onderliggende organisaties meetellen in het rapport ({d.org.kids.map((k) => k.name).join(', ')})</Check>}
      </Card>
      <Card title="Verstuurd naar de klant" icon={Mail}>
        {!d.sent.length ? <Leeg klein icon={Mail} titel="Nog niets verstuurd" /> : (
          <div className="tbl"><table><thead><tr><th>Wanneer</th><th>Periode</th><th>Onderdelen</th><th>Aan</th><th>Hoe</th><th /></tr></thead>
            <tbody>{d.sent.map((s, i) => (
              <tr key={s.id || i}><td>{moment(s.at)}</td><td>{s.label}</td><td>{s.parts.map((x) => label[x] || x).join(', ')}</td><td>{s.to.length ? s.to.join(', ') : s.title}</td><td>{HOE[s.how]}<small>{s.by}</small></td>
                <td>{s.how === 'zelf' && <Btn s icon={Trash2} onClick={() => weg(s)} title="Weghalen" />}</td></tr>))}</tbody></table></div>)}
      </Card>
    </>);
}

// ---------------------------------------------------------------- pdf en mailen
const pdf = (o, kind, id) => act('mg.kt.pdf', { ...o, kind, id }, { msg: 'PDF maken...' });
const mailen = (o, kind, id, titel, start = {}) => openModal((close) => <Mailen o={o} kind={kind} id={id} titel={titel} start={start} close={close} />, { wide: true });
function Mailen({ o, kind, id, titel, start, close }) {
  const [v, setV] = useState({ to: '', cc: '', contactId: null, contactName: '', message: '', ...start });
  const stuur = async (test) => {
    const r = await act('mg.kt.mail', { ...o, kind, id, ...v, test }, { msg: 'Versturen...' });
    if (r) { toast(`${test ? 'Proef verstuurd' : 'Verstuurd'} naar ${r.to.join(', ')}.`); if (!test) close(true); }
  };
  return (
    <div className="modal-body">
      <h3>{titel} naar {o.company} sturen</h3>
      <AanKlant {...o} v={v} setV={setV} />
      <label className="f">Kopie aan</label><input value={v.cc} onChange={(e) => setV({ ...v, cc: e.target.value })} style={{ width: '100%' }} placeholder="Mag leeg blijven" />
      <label className="f">Persoonlijke tekst</label><textarea rows={4} value={v.message} onChange={(e) => setV({ ...v, message: e.target.value })} style={{ width: '100%' }} placeholder="Leeg: een korte standaardtekst" />
      <div className="hint">De PDF gaat als bijlage mee, vanuit jouw eigen postvak.</div>
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn icon={Mail} onClick={() => stuur(true)}>Proef naar mij</Btn><Btn v="p" icon={Send} disabled={!v.to.trim()} onClick={() => stuur(false)}>Versturen</Btn></div>
    </div>);
}
const Gemaild = ({ x }) => (x.mailed?.length ? <small className="mu">{x.mailed[0].what} gestuurd op {dagNl(x.mailed[0].at)}</small> : null);

// ================================================================ gesprekken
const nu16 = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 16);   // nu, in Nederlandse tijd
const morgen10 = () => { const n = new Date(Date.now() + 7 * 864e5); return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}-${String(n.getDate()).padStart(2, '0')}T10:00`; };
function Gesprekken({ d, o, laad }) {
  const [bw, setBw] = useState(null);
  const weg = async (g) => {
    const af = g.status === 'gepland' && g.eventId;
    if (!await ask(af ? 'De afspraak afzeggen bij de klant en het gesprek weghalen?' : 'Dit gesprek en de aantekeningen weghalen?', af ? 'Afzeggen' : 'Weghalen', true)) return;
    if (await act('mg.kt.gesprek.weg', { companyId: o.companyId, id: g.id, cancel: !!af })) laad();
  };
  if (bw) return <GesprekForm d={d} o={o} start={bw} klaar={(ok) => { setBw(null); if (ok) laad(); }} />;
  return (
    <Card title="Gesprekken" icon={MessageSquare} right={<div className="btns" style={{ margin: 0 }}>
      <Btn s icon={Pencil} onClick={() => setBw({ status: 'gehouden', date: nu16() })}>Gesprek vastleggen</Btn>
      <Btn s v="p" icon={CalendarPlus} onClick={() => setBw({ status: 'gepland', date: morgen10() })}>Gesprek plannen</Btn></div>}>
      {!d.talks.length ? <Leeg icon={MessageSquare} titel="Nog geen gesprek" uitleg="Plan een gesprek, via Teams of bij de klant. Na afloop leg je de cijfers en afspraken vast." /> : d.talks.map((g) => (
        <div key={g.id} className="kt-item">
          <div className="kt-item-kop"><b>{d.talkKinds[g.soort]}</b><span>{moment(g.date)} · {d.talkForms[g.form]}{g.with && ` · ${g.with}`}</span>
            {g.status === 'gepland' ? <Chip k={g.date < nu16() ? 'o' : 'b'}>{g.date < nu16() ? 'nog vastleggen' : g.invitedAt ? 'uitgenodigd' : 'gepland'}</Chip> : g.grade && <Chip k={g.grade >= 8 ? 'g' : g.grade < 6 ? 'r' : 'b'}>cijfer {cijfer(g.grade)}</Chip>}
            <Gemaild x={g} />
            <div className="btns" style={{ margin: '0 0 0 auto' }}>
              {g.status === 'gepland' ? <Btn s v="p" icon={Pencil} onClick={() => setBw({ ...g, status: 'gehouden', date: g.date > nu16() ? nu16() : g.date })}>Vastleggen</Btn> : <>
                <Btn s icon={FileText} onClick={() => pdf(o, 'gesprek', g.id)}>Verslag</Btn>
                <Btn s icon={Mail} onClick={() => mailen(o, 'gesprek', g.id, 'Gespreksverslag', { to: (g.to || []).join(', '), contactName: g.with }).then((x) => x && laad())}>Mailen</Btn></>}
              <MeerMenu items={[{ icon: Pencil, label: 'Bewerken', onClick: () => setBw(g) }, { icon: Trash2, label: g.status === 'gepland' && g.eventId ? 'Afzeggen' : 'Weghalen', onClick: () => weg(g) }]} />
            </div></div>
          {g.status === 'gehouden' && d.open.some((x) => g[x.key]) && <dl>{d.open.filter((x) => g[x.key]).map((x) => <div key={x.key}><dt>{x.label}</dt><dd>{g[x.key]}</dd></div>)}</dl>}
        </div>))}
    </Card>);
}

const Knoppen = ({ van, tot, value, onChange, label }) => (
  <div className="ktv-knoppen" role="radiogroup" aria-label={label}>{Array.from({ length: tot - van + 1 }, (_, i) => van + i).map((n) => (
    <button key={n} type="button" role="radio" aria-checked={Number(value) === n} className={value !== '' && value != null && Number(value) === n ? 'aan' : ''} onClick={() => onChange(Number(value) === n && value !== '' && value != null ? null : n)}>{n}</button>))}</div>);

function GesprekForm({ d, o, start, klaar }) {
  const [v, setV] = useState({ soort: 'jaar', form: 'teams', minutes: 60, with: '', place: '', answers: {}, grade: null, nps: null, good: '', better: '', wishes: '', agreements: '', ...start, to: (start.to || []).join(', '), contactId: null, contactName: '' });
  const [uitnodigen, setUitnodigen] = useState(!start.id);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const gehouden = v.status === 'gehouden';
  const opslaan = async () => {
    const mail = !gehouden && uitnodigen;
    if (mail && !await ask(`De klant krijgt een uitnodiging op ${v.to}. Versturen?`, 'Uitnodigen')) return;
    const r = await act('mg.kt.gesprek', { ...o, talk: v, invite: mail }, { msg: mail ? 'Afspraak maken en uitnodigen...' : 'Opslaan...' });
    if (r) { toast(mail ? 'Gesprek gepland. De uitnodiging is verstuurd.' : 'Gesprek opgeslagen.'); klaar(true); }
  };
  return (
    <Card title={gehouden ? 'Gesprek vastleggen' : 'Gesprek plannen'} icon={MessageSquare}>
      <div className="rp-grid">
        <div><label className="f">Soort gesprek</label><select value={v.soort} onChange={z('soort')} style={{ width: '100%' }}>{Object.entries(d.talkKinds).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div><label className="f">Hoe</label><select value={v.form} onChange={z('form')} style={{ width: '100%' }}>{Object.entries(d.talkForms).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div><label className="f">Datum en tijd</label><input type="datetime-local" value={v.date} onChange={z('date')} style={{ width: '100%' }} /></div>
        {!gehouden && <div><label className="f">Duur</label><select value={v.minutes} onChange={z('minutes')} style={{ width: '100%' }}>{[30, 45, 60, 90, 120].map((m) => <option key={m} value={m}>{m} minuten</option>)}</select></div>}
        {v.form === 'bezoek' && <div><label className="f">Waar</label><input value={v.place} onChange={z('place')} placeholder="Adres" style={{ width: '100%' }} /></div>}
      </div>
      <AanKlant {...o} v={v} setV={(x) => setV({ ...x, with: x.contactName && x.contactName !== v.contactName ? x.contactName : x.with })} />
      {gehouden && <div><label className="f">Gesproken met</label><input value={v.with} onChange={z('with')} style={{ width: '100%' }} /></div>}
      {!gehouden ? <Check checked={uitnodigen} onChange={setUitnodigen}>{v.eventId ? 'Afspraak in de agenda bijwerken en de klant laten weten' : `Zet in mijn agenda en nodig de klant uit${v.form === 'teams' ? ' met een Teams-link' : ''}`}</Check> : <>
        <h4>Cijfers <small>1 is slecht, 5 is heel goed. Overslaan mag.</small></h4>
        <div className="kt-vragen">{d.questions.map((q) => (
          <div key={q.key}><span><b>{q.label}</b><small>{q.hint}</small></span><Knoppen van={1} tot={5} label={q.label} value={v.answers[q.key]} onChange={(n) => setV({ ...v, answers: { ...v.answers, [q.key]: n } })} /></div>))}
          <div className="groot"><span><b>Rapportcijfer voor Justdata</b></span><Knoppen van={1} tot={10} label="Rapportcijfer" value={v.grade} onChange={(n) => setV({ ...v, grade: n })} /></div>
          <div className="groot"><span><b>Zou u ons aanbevelen?</b><small>0 is zeker niet, 10 is zeker wel</small></span><Knoppen van={0} tot={10} label="Aanbevelen" value={v.nps} onChange={(n) => setV({ ...v, nps: n })} /></div></div>
        <div className="rp-grid">{d.open.map((x) => <div key={x.key}><label className="f">{x.label}</label><textarea rows={4} value={v[x.key]} onChange={z(x.key)} style={{ width: '100%' }} placeholder="Elk punt op een nieuwe regel" /></div>)}</div>
        <div className="hint">Cijfers, aantekeningen en afspraken komen in het gespreksverslag dat je aan de klant kunt geven.</div></>}
      <div className="btns" style={{ marginTop: 12 }}><Btn v="p" disabled={!v.date || (!gehouden && uitnodigen && !v.to.trim())} onClick={opslaan}>{!gehouden && uitnodigen ? 'Plannen en uitnodigen' : 'Opslaan'}</Btn><Btn onClick={() => klaar(false)}>Annuleren</Btn></div>
    </Card>);
}

// ================================================================ verbeterplannen
const PST = { open: ['o', 'Nog te doen'], bezig: ['b', 'Mee bezig'], klaar: ['g', 'Klaar'] };
function Plannen({ d, o, laad }) {
  const [bw, setBw] = useState(null);
  const meten = async (p, kind) => {
    if (p[kind] && !await ask(kind === 'nul' ? 'Er is al een nulmeting. Opnieuw meten en de oude vervangen?' : 'Opnieuw meten en de vorige meting vervangen?', 'Opnieuw meten')) return;
    const r = await act('mg.kt.meten', { ...o, planId: p.id, kind }, { msg: 'Cijfers van de klant ophalen...' });
    if (r) { toast(r.missing.length ? `Gemeten. Niet opgehaald: ${r.missing.join(', ')}.` : 'Gemeten.', r.missing.length ? 'e' : 'g'); laad(); }
  };
  const klaar = async (r) => {
    setBw(null);
    if (!r) return;
    if (r.new) { const m = await act('mg.kt.meten', { ...o, planId: r.id, kind: 'nul' }, { msg: 'Nulmeting doen...' }); if (m) toast('Plan opgeslagen en nulmeting gedaan.'); }
    laad();
  };
  const weg = async (p) => { if (await ask(`Verbeterplan '${p.name}' met de metingen weghalen?`, 'Weghalen', true) && await act('mg.kt.plan.weg', { companyId: o.companyId, id: p.id })) laad(); };
  if (bw) return <PlanForm d={d} o={o} start={bw} klaar={klaar} />;
  const beter = d.talks.find((t) => t.status === 'gehouden' && t.better);
  const nieuw = () => setBw({ name: '', reason: '', status: 'loopt', points: (beter?.better || '').split('\n').map((t) => t.replace(/^[-•\s]+/, '').trim()).filter(Boolean).map((text) => ({ text, status: 'open' })) });
  return (
    <Card title="Verbeterplannen" icon={ClipboardList} right={<Btn s v="p" icon={Plus} onClick={nieuw}>Nieuw verbeterplan</Btn>}>
      {!d.plans.length ? <Leeg icon={ClipboardList} titel="Nog geen verbeterplan" uitleg={beter ? 'De punten uit het laatste gesprek staan al voor je klaar.' : 'Maak er een als er iets beter moet. De app meet het begin en het resultaat.'} /> : d.plans.map((p) => {
        const af = p.points.filter((x) => x.status === 'klaar').length;
        return (
          <div key={p.id} className="kt-item">
            <div className="kt-item-kop"><b>{p.name}</b><span>{af} van {p.points.length} punten klaar</span>{p.status === 'klaar' ? <Chip k="g">afgerond</Chip> : <Chip k="b">loopt</Chip>}<Gemaild x={p} />
              <div className="btns" style={{ margin: '0 0 0 auto' }}>
                <Btn s icon={Pencil} onClick={() => setBw(p)}>Bijwerken</Btn>
                {p.na ? <Btn s v="p" icon={FileText} onClick={() => pdf(o, 'verbetering', p.id)}>Verbeterrapport</Btn> : <Btn s icon={FileText} onClick={() => pdf(o, 'plan', p.id)}>Plan als PDF</Btn>}
                <MeerMenu items={[
                  { icon: Mail, label: p.na ? 'Verbeterrapport mailen' : 'Plan mailen', onClick: () => mailen(o, p.na ? 'verbetering' : 'plan', p.id, p.na ? 'Verbeterrapport' : 'Verbeterplan').then((x) => x && laad()) },
                  p.na && { icon: FileText, label: 'Plan als PDF', onClick: () => pdf(o, 'plan', p.id) },
                  { icon: Gauge, label: 'Nulmeting opnieuw', onClick: () => meten(p, 'nul') },
                  p.nul && { icon: Gauge, label: p.na ? 'Resultaat opnieuw meten' : 'Resultaat nu meten', onClick: () => meten(p, 'na') },
                  { icon: Trash2, label: 'Weghalen', onClick: () => weg(p) }].filter(Boolean)} />
              </div></div>
            <ul className="kt-punten">{p.points.map((x) => <li key={x.id}><Chip k={PST[x.status][0]}>{PST[x.status][1]}</Chip><span>{x.text}{x.result && <small>{x.result}</small>}</span><small>{[x.owner, x.due && dagNl(x.due)].filter(Boolean).join(' · ')}</small></li>)}</ul>
            {p.nul ? <Meting d={d} p={p} /> : <Msg kind="warn">De nulmeting is nog niet gedaan. <button type="button" className="linkknop" onClick={() => meten(p, 'nul')}>Nu meten</button></Msg>}
          </div>);
      })}
    </Card>);
}

function Meting({ d, p }) {
  const w = (x, u) => (x == null ? '-' : `${cijfer(x)}${u}`);
  const rijen = d.metrics.filter((m) => p.nul.kpi[m.key] != null || p.na?.kpi[m.key] != null);
  return (
    <div className="kt-meting">
      <table><thead><tr><th>Meting</th><th>Bij de start</th><th>Na afloop</th></tr></thead>
        <tbody>{rijen.map((m) => {
          const a = p.nul.kpi[m.key], b = p.na?.kpi[m.key];
          const k = m.up == null || a == null || b == null || a === b ? '' : (b > a) === m.up ? 'groen' : 'rood';
          return <tr key={m.key}><td>{m.label}</td><td>{w(a, m.unit)}</td><td className={k}>{p.na ? <b>{w(b, m.unit)}</b> : ''}{k && <span> {k === 'groen' ? 'beter' : 'nog niet beter'}</span>}</td></tr>;
        })}</tbody></table>
      <small className="mu">Start: {p.nul.period}. {p.na ? `Na afloop: ${p.na.period}.` : `De app meet vanzelf opnieuw op ${dagNl(p.measure)}.`}</small>
    </div>);
}

function PlanForm({ d, o, start, klaar }) {
  const leeg = { text: '', goal: '', owner: '', due: '', status: 'open', result: '' };
  const [v, setV] = useState({ measure: '', ...start, points: start.points.length ? start.points.map((p) => ({ ...leeg, ...p })) : [leeg] });
  const punt = (i, x) => setV({ ...v, points: v.points.map((p, j) => (j === i ? { ...p, ...x } : p)) });
  const opslaan = async () => { const r = await act('mg.kt.plan', { ...o, plan: v }, { msg: 'Opslaan...' }); if (r) { if (!r.new) toast('Plan bijgewerkt.'); klaar(r); } };
  return (
    <Card title={v.id ? 'Verbeterplan bijwerken' : 'Nieuw verbeterplan'} icon={ClipboardList}>
      <div className="rp-grid">
        <div><label className="f">Naam van het plan</label><input autoFocus={!v.id} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Bijv. Sneller antwoord op vragen" style={{ width: '100%' }} /></div>
        <div><label className="f">Resultaat meten op</label><input type="date" value={v.measure} onChange={(e) => setV({ ...v, measure: e.target.value })} style={{ width: '100%' }} /><div className="hint" style={{ margin: 0 }}>Leeg: over drie maanden</div></div>
      </div>
      <label className="f">Waarom dit plan?</label><textarea rows={2} value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} style={{ width: '100%' }} />
      {v.points.map((p, i) => (
        <div key={p.id || i} className="kt-punt">
          <div className="kt-punt-kop"><b>Punt {i + 1}</b><select value={p.status} onChange={(e) => punt(i, { status: e.target.value })} aria-label={`Stand van punt ${i + 1}`}>{Object.entries(PST).map(([k, [, l]]) => <option key={k} value={k}>{l}</option>)}</select>
            {v.points.length > 1 && <Btn s icon={Trash2} onClick={() => setV({ ...v, points: v.points.filter((_, j) => j !== i) })} title="Punt weghalen" />}</div>
          <div className="rp-grid">
            <div><label className="f">Wat gaat er beter?</label><input value={p.text} onChange={(e) => punt(i, { text: e.target.value })} style={{ width: '100%' }} /></div>
            <div><label className="f">Wanneer is het goed?</label><input value={p.goal} onChange={(e) => punt(i, { goal: e.target.value })} placeholder="Bijv. elke vraag binnen een uur een reactie" style={{ width: '100%' }} /></div>
            <div><label className="f">Wie doet het?</label><input value={p.owner} onChange={(e) => punt(i, { owner: e.target.value })} style={{ width: '100%' }} /></div>
            <div><label className="f">Klaar op</label><input type="date" value={p.due} onChange={(e) => punt(i, { due: e.target.value })} style={{ width: '100%' }} /></div>
          </div>
          {p.status !== 'open' && <><label className="f">Resultaat tot nu toe</label><input value={p.result} onChange={(e) => punt(i, { result: e.target.value })} style={{ width: '100%' }} /></>}
        </div>))}
      <Btn s icon={Plus} onClick={() => setV({ ...v, points: [...v.points, leeg] })}>Nog een punt</Btn>
      {v.id && <Check checked={v.status === 'klaar'} onChange={(x) => setV({ ...v, status: x ? 'klaar' : 'loopt' })}>Dit plan is afgerond</Check>}
      {!v.id && <div className="hint">Na het opslaan doet de app meteen de nulmeting: de cijfers van de afgelopen drie maanden van deze klant.</div>}
      <div className="btns" style={{ marginTop: 12 }}><Btn v="p" disabled={!v.name.trim() || !v.points.some((p) => p.text.trim())} onClick={opslaan}>Opslaan</Btn><Btn onClick={() => klaar(null)}>Annuleren</Btn></div>
    </Card>);
}

// ================================================================ blokuren
function Blok({ d, o, laad }) {
  const [b, setB] = useState(null);
  const [nieuw, setNieuw] = useState('');
  const haal = () => api('mg.kt.blokuren', { companyId: o.companyId }, { quiet: true }).then(setB).catch((e) => setB({ error: e.message, items: [] }));
  useEffect(() => { haal(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!b) return <Loading text="Blokuren ophalen..." />;
  return (
    <Card title="Blokuren" icon={Hourglass} right={!nieuw && <div className="btns" style={{ margin: 0 }}>
      {b.items.length > 0 && <Btn s icon={Send} onClick={() => rapportSturen({ ...o, parts: ['tickets', 'projecten', 'blokuren'], title: 'Blokurenrapportage' }).then((x) => x && laad())}>Blokurenrapport sturen</Btn>}
      {b.items.length > 0 && <Btn s icon={Plus} onClick={() => setNieuw('bij')}>Uren bijkopen</Btn>}
      <Btn s v={b.items.length ? '' : 'p'} icon={Plus} onClick={() => setNieuw('nieuw')}>Nieuw contract</Btn></div>}>
      {b.error && <Msg kind="warn">{b.error}</Msg>}
      {nieuw ? <BlokurenNieuw {...o} start={nieuw} close={(ok) => { setNieuw(''); if (ok) { setB(null); haal(); laad(); } }} />
        : b.items.length ? b.items.map((k) => <BlokBalk key={k.id} k={k} warn={b.warn} />) : !b.error && <Leeg icon={Hourglass} titel="Geen lopend blokurencontract" uitleg="Maak er een met Nieuw contract." />}
    </Card>);
}
