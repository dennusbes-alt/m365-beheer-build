// Klanten > Wachtwoordmanager (wm.*, v2.148): MyGlue in IT Glue per klant inrichten, monitoren en uitleggen, als stappenplan.
// Automatisch via de IT Glue-API: mappen, groepen en groepsleden. Handmatig in IT Glue (geen API): MyGlue-account, MFA,
// uitnodigen; de app zegt precies wat je invult (kopieerknoppen) en je vinkt het af. Uitleg aan medewerkers via Aankondigen.jsx.
import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, CheckCircle2, Circle, CircleAlert, Copy, KeyRound, ListChecks, Megaphone, MonitorDown, Plus, RefreshCw, Search, Settings2, Trash2, Upload, Users, Wand2, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, CheckList, Chip, Loading } from './ui.jsx';
import { Avatar, Hero, Kpi } from './Rijk.jsx';
import { aankondigen } from './Aankondigen.jsx';
import { intuneUitrollen } from './MyGlueIntune.jsx';

const kopieer = (t) => navigator.clipboard?.writeText(t).then(() => toast('Gekopieerd.', 'g'), () => toast('Kopiëren lukte niet.', 'e'));
const LEVEL = { kritiek: 'r', aandacht: 'o', info: 'b' };
const datum = (s) => (s ? new Date(typeof s === 'number' ? s * 1000 : s).toLocaleDateString('nl-NL', { day: 'numeric', month: 'short', year: 'numeric' }) : '');

export default function Wachtwoordmanager() {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(null);
  const lees = (vers = false) => api('wm.overzicht', { vers }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { lees(); }, []);
  if (open) return <Klant org={open} terug={() => { setOpen(null); lees(); }} />;
  const nieuw = async () => {
    const o = await openModal((close) => <OrgKiezen orgs={d.orgs} close={close} />);
    if (o) setOpen(o);
  };
  const k = d?.klanten || [];
  const actief = k.reduce((a, x) => a + x.active, 0), totaal = k.reduce((a, x) => a + x.users, 0);
  return (
    <div className="wm">
      <Hero icon={KeyRound} titel="Wachtwoordmanager (MyGlue)" sub="Per klant inrichten in IT Glue, uitleg naar de medewerkers en zien of het echt gebruikt wordt."
        acties={<><Btn s icon={RefreshCw} onClick={() => { setD(null); lees(true); }}>Vernieuwen</Btn><Btn v={k.length ? 'p' : undefined} icon={Plus} disabled={!d || d.error} onClick={nieuw}>Klant inrichten</Btn></>}>
        {d && !d.error && <>
          <Kpi icon={ListChecks} n={k.length} l="Klanten" s={`${k.filter((x) => x.progress >= 100).length} helemaal klaar`} />
          <Kpi icon={Users} n={`${actief}/${totaal}`} l="Medewerkers in gebruik" s={totaal ? `${Math.round((100 * actief) / totaal)}% heeft ingelogd` : ''} k={totaal && actief / totaal < 0.6 ? 'o' : 'g'} />
          <Kpi icon={KeyRound} n={k.reduce((a, x) => a + (x.passwords || 0), 0)} l="Gedeelde wachtwoorden" />
          <Kpi icon={CircleAlert} n={k.reduce((a, x) => a + x.signals.filter((s) => s.level !== 'info').length, 0)} l="Aandachtspunten" k="o" />
        </>}
      </Hero>
      {!d && <Loading text="IT Glue nalopen..." />}
      {d?.error && <Msg kind="err">{d.error}</Msg>}
      {d && !d.error && !k.length && <div className="wm-leeg"><KeyRound size={28} /><b>Nog geen klant met de wachtwoordmanager in de app</b>
        <span>Klik op "Klant inrichten": je kiest de medewerkers en afdelingen, de app zet de mappen en groepen in IT Glue en zegt precies wat je nog handmatig doet.</span>
        <Btn v="p" icon={Plus} onClick={nieuw}>Klant inrichten</Btn></div>}
      <div className="wm-kaarten">
        {k.map((x) => (
          <button key={x.orgId} type="button" className="wm-kaart" onClick={() => setOpen({ id: x.orgId, name: x.name })}>
            <div className="wm-kaart-kop"><Avatar t={x.name} /><div><b>{x.name}</b><small>{x.users} medewerkers{x.departments ? ` · ${x.departments} afdelingen` : ''}</small></div>
              <span className={`wm-pct ${x.progress >= 100 ? 'g' : x.progress >= 60 ? 'b' : 'o'}`}>{x.progress}%</span></div>
            <div className="wm-balk"><span style={{ width: `${x.progress}%` }} /></div>
            <div className="wm-cijfers"><span><b>{x.active}</b>/{x.users} ingelogd</span><span><b>{x.passwords ?? '-'}</b> wachtwoorden</span></div>
            {x.error && <small className="wm-fout">{x.error}</small>}
            {x.open.length > 0 && <small className="wm-open">Nog: {x.open.join(', ')}</small>}
            {x.signals.slice(0, 2).map((s, i) => <Chip key={i} k={LEVEL[s.level]}>{s.text}</Chip>)}
          </button>))}
      </div>
    </div>);
}

function OrgKiezen({ orgs, close }) {
  const [q, setQ] = useState('');
  const l = orgs.filter((o) => o.name.toLowerCase().includes(q.toLowerCase())).slice(0, 200);
  return (<div className="wm-kies"><h3>Welke klant?</h3><span className="hint">De organisaties uit IT Glue. De Microsoft 365-klant met dezelfde naam levert de medewerkers.</span>
    <div className="search"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant..." /></div>
    <div className="list" style={{ maxHeight: 360 }}>{l.map((o) => <button key={o.id} type="button" className="li" onClick={() => close(o)}><Avatar t={o.name} klein /> {o.name}</button>)}
      {!l.length && <div className="li empty">Niets gevonden</div>}</div></div>);
}

const ICOON = { ok: [CheckCircle2, 'g'], open: [Circle, 'mu'], bezig: [Circle, 'b'], let: [CircleAlert, 'o'] };

function Klant({ org, terug }) {
  const [d, setD] = useState(null);
  const [bezig, setBezig] = useState('');
  const [uit, setUit] = useState(null);
  const lees = (vers = false) => api('wm.klant', { orgId: org.id, vers }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { lees(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const keuzes = async () => {
    const r = await openModal((close) => <Keuzes org={org} close={close} />, { wide: true });
    if (r) { setUit(r); setD(r.stand); toast(r.errors.length ? 'Ingericht, met fouten: zie hieronder.' : 'Ingericht in IT Glue.', r.errors.length ? 'e' : 'g'); }
  };
  const opnieuw = async () => {
    setBezig('inrichten');
    const r = await act('wm.inrichten', { orgId: org.id, keuzes: d.keuzes, tid: d.tid }, { msg: 'Mappen en groepen in IT Glue zetten...' });
    setBezig('');
    if (r) { setUit(r); setD(r.stand); }
  };
  const leden = async () => {
    setBezig('leden');
    const r = await act('wm.leden', { orgId: org.id }, { msg: 'Groepen bijwerken...' });
    setBezig('');
    if (r) { setUit(r); setD(r.stand); toast(r.lines.length ? r.lines.join('; ') : 'Er staat nog niemand nieuw in IT Glue.', 'g'); }
  };
  const stap = async (s, klaar, afdeling) => { const r = await act('wm.stap', { orgId: org.id, stap: s, klaar, afdeling }); if (r) setD(r); };
  const uitleg = async () => {
    const r = await aankondigen({ product: 'myglue', klant: { company: d.name, tid: d.tid }, velden: { extensie: d.intune ? 'ja' : 'nee' } });
    if (r) { await act('wm.aangekondigd', { orgId: org.id, n: r.n, planned: r.planned }, { quiet: true }); lees(); }
  };
  const importUitleg = () => aankondigen({ product: 'myglue-import', klant: { company: d.name, tid: d.tid } });
  const intune = async () => { if (await intuneUitrollen({ orgId: org.id, tid: d.tid, naam: d.name })) lees(true); };
  const stoppen = async () => {
    if (!await ask(`${d.name} uit het overzicht halen? In IT Glue verandert er niets (mappen, groepen en wachtwoorden blijven).`, 'Uit overzicht', true)) return;
    if (await act('wm.stoppen', { orgId: org.id })) terug();
  };
  if (!d) return <div className="wm"><Btn s icon={ArrowLeft} onClick={terug}>Terug</Btn><Loading text="IT Glue en Microsoft 365 nalopen..." /></div>;
  if (d.error) return <div className="wm"><Btn s icon={ArrowLeft} onClick={terug}>Terug</Btn><Msg kind="err">{d.error}</Msg></div>;
  const live = d.live || {};
  const ins = d.instructions || {};
  const ingericht = !!d.keuzes;
  return (
    <div className="wm">
      <div className="wm-detail-kop"><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn>
        <Avatar t={d.name} /><div className="wm-titel"><h2>{d.name}</h2><span>Wachtwoordmanager MyGlue · {d.progress}% ingericht</span></div>
        <div className="wm-acties"><Btn s icon={RefreshCw} onClick={() => { setD(null); lees(true); }}>Vernieuwen</Btn>
          {ingericht && <Btn s icon={Megaphone} onClick={uitleg}>Uitleg sturen</Btn>}
          {ingericht && <Btn s icon={Upload} onClick={importUitleg} title="Handleiding: wachtwoorden importeren, voor de hele organisatie, een afdeling of een persoon">Handleiding importeren</Btn>}
          {ingericht && <Btn s icon={Trash2} onClick={stoppen}>Uit overzicht</Btn>}</div></div>
      <div className="wm-balk groot"><span style={{ width: `${d.progress}%` }} /></div>
      {live.error && <Msg kind="err">IT Glue: {live.error}</Msg>}
      {uit && (uit.lines.length > 0 || uit.errors.length > 0) && <Msg kind={uit.errors.length ? 'warn' : 'ok'}>
        {uit.lines.map((l, i) => <div key={i}>{l}</div>)}{uit.errors.map((l, i) => <div key={`e${i}`}><b>Niet gelukt:</b> {l}</div>)}</Msg>}
      {d.signals?.length > 0 && <div className="wm-signalen">{d.signals.map((s, i) => <Chip key={i} k={LEVEL[s.level]}>{s.text}</Chip>)}</div>}

      <div className="wm-twee">
        <section className="wm-stappen"><h3><ListChecks size={16} /> Stappenplan</h3>
          {d.steps.map((s, i) => {
            const [I, k] = ICOON[s.state] || ICOON.open;
            const instr = ins[s.key];
            return (
              <div key={s.key} className={`wm-stap ${s.state}`}>
                <div className="wm-stap-kop"><span className="wm-nr">{i + 1}</span><I size={18} className={`wm-i ${k}`} />
                  <div className="wm-stap-m"><b>{s.title}</b>{s.auto && <Chip k="b">automatisch</Chip>}{s.manual && s.state !== 'ok' && <Chip k="o">in IT Glue</Chip>}<small>{s.text}</small></div></div>
                <div className="wm-stap-doe">
                  {s.key === 'keuzes' && <Btn s v={ingericht ? '' : 'p'} icon={Settings2} onClick={keuzes}>{ingericht ? 'Keuzes wijzigen' : 'Keuzes maken'}</Btn>}
                  {(s.key === 'mappen' || s.key === 'groepen') && ingericht && s.state !== 'ok' && <Btn s icon={Wand2} disabled={!!bezig} onClick={opnieuw}>Nu in IT Glue zetten</Btn>}
                  {s.key === 'leden' && ingericht && <Btn s icon={Users} disabled={!!bezig} onClick={leden}>Groepen bijwerken</Btn>}
                  {s.key === 'intune' && ingericht && <Btn s v={s.state === 'ok' ? '' : 'p'} icon={MonitorDown} onClick={intune}>{s.state === 'ok' ? 'Opnieuw of bijwerken' : 'Via Intune uitrollen'}</Btn>}
                  {s.key === 'aankondiging' && ingericht && s.state === 'ok' && <Btn s icon={Upload} onClick={importUitleg}>Handleiding importeren sturen</Btn>}
                  {s.key === 'aankondiging' && ingericht && <Btn s v={s.state === 'ok' ? '' : 'p'} icon={Megaphone} onClick={uitleg}>{s.state === 'ok' ? 'Opnieuw of herinnering sturen' : 'Uitleg sturen'}</Btn>}
                  {['account', 'mfa', 'toegang'].includes(s.key) && ingericht && (s.state === 'ok'
                    ? <button type="button" className="wm-terug" onClick={() => stap(s.key, false)}>Terugzetten</button>
                    : <Btn s icon={CheckCircle2} onClick={() => stap(s.key, true)}>Gedaan</Btn>)}
                </div>
                {instr && ingericht && s.state !== 'ok' && instr.fields?.length > 0 && <Instructie i={instr} />}
                {s.key === 'uitnodigen' && s.missing?.length > 0 && <>
                  <div className="wm-mails"><div className="wm-mails-kop"><span>{s.missing.length} e-mailadres(sen) om uit te nodigen</span>
                    <Btn s icon={Copy} onClick={() => kopieer(s.missing.join('; '))}>Alle kopiëren</Btn></div>
                    {s.missing.map((m) => <button key={m} type="button" className="wm-mail" onClick={() => kopieer(m)} title="Kopiëren">{m} <Copy size={11} /></button>)}
                    <small>Na het uitnodigen: klik bij stap "{d.steps.find((x) => x.key === 'leden')?.title}" op Groepen bijwerken.</small></div></>}
              </div>);
          })}
        </section>

        <section className="wm-monitor"><h3><Users size={16} /> Medewerkers</h3>
          {!ingericht && <div className="hint">Na het maken van de keuzes zie je hier per medewerker of MyGlue in gebruik is.</div>}
          {(live.users || []).length > 0 && <table className="wm-tabel"><thead><tr><th>Medewerker</th><th>Groep</th><th>Stand</th></tr></thead><tbody>
            {live.users.map((u) => {
              const afd = (d.keuzes.afdelingen || []).filter((a) => a.leden.includes(u.mail)).map((a) => a.naam);
              return (<tr key={u.mail}><td><b>{u.name || u.mail.split('@')[0]}</b><small>{u.mail}</small></td><td>{afd.join(', ') || 'Iedereen'}</td>
                <td>{u.lastLogin ? <Chip k="g">ingelogd {datum(u.lastLogin)}</Chip> : u.inItGlue ? <Chip k="o">uitgenodigd, nog niet ingelogd</Chip> : <Chip k="mu">nog niet uitgenodigd</Chip>}</td></tr>);
            })}</tbody></table>}
          {live.passwords && <><h3 className="wm-h3"><KeyRound size={16} /> Wachtwoorden per map</h3>
            <div className="wm-mappen">{(live.folderNames || []).map((n) => <div key={n} className="wm-map"><b>{live.passwords.perFolder[n] || 0}</b><span>{n}</span>
              {(d.keuzes?.afdelingen || []).some((a) => a.naam === n) && <small>alleen {n}</small>}</div>)}
              {live.passwords.noFolder > 0 && <div className="wm-map o"><b>{live.passwords.noFolder}</b><span>Zonder map</span></div>}</div></>}
        </section>
      </div>
    </div>);
}

function Instructie({ i }) {
  return (<div className="wm-instr"><div className="wm-waar">Waar: <b>{i.where}</b></div>
    <table><tbody>{i.fields.map(([veld, waarde], n) => <tr key={n}><td>{veld}</td><td>{waarde}</td>
      <td>{!/aanvinken|uit laten|zie de lijst|laat leeg|klik|Save/.test(waarde) && <button type="button" className="wm-kopie" onClick={() => kopieer(waarde)} title="Kopiëren"><Copy size={12} /></button>}</td></tr>)}</tbody></table>
    {i.why && <small>{i.why}</small>}</div>);
}

// Keuzes: medewerkers, afdelingen of teams (met eigen afgeschermde map), MFA. Opslaan = direct in IT Glue zetten.
function Keuzes({ org, close }) {
  const [d, setD] = useState(null);
  const [mw, setMw] = useState([]);
  const [afd, setAfd] = useState([]);
  const [mfa, setMfa] = useState(true);
  const [ext, setExt] = useState(false);
  const [bewerk, setBewerk] = useState(null);
  const [bezig, setBezig] = useState(false);
  useEffect(() => {
    api('wm.voorstel', { orgId: org.id }, { quiet: true }).then((r) => {
      setD(r);
      const k = r.keuzes || {};
      setMw(k.iedereen?.length ? k.iedereen : r.medewerkers.map((m) => m.mail.toLowerCase()));
      setAfd(k.afdelingen || []); setMfa(k.mfa ?? true); setExt(!!k.extensie);
    }).catch((e) => setD({ error: e.message }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const items = useMemo(() => (d?.medewerkers || []).map((m) => ({ v: m.mail.toLowerCase(), l: m.name, s: [m.mail, m.department].filter(Boolean).join(' · ') })), [d]);
  const opslaan = async () => {
    setBezig(true);
    const r = await act('wm.inrichten', { orgId: org.id, tid: d.tid, keuzes: { iedereen: mw, afdelingen: afd.filter((a) => a.naam.trim()), mfa, extensie: ext } },
      { msg: 'Keuzes bewaren en mappen en groepen in IT Glue zetten...' });
    setBezig(false);
    if (r) close(r);
  };
  if (!d) return <Loading text="Medewerkers ophalen uit Microsoft 365..." />;
  if (d.error) return <><Msg kind="err">{d.error}</Msg><div className="ak-knoppen"><Btn onClick={() => close(null)}>Sluiten</Btn></div></>;
  if (bewerk !== null) {
    const a = afd[bewerk];
    const zet = (x) => setAfd(afd.map((y, i) => (i === bewerk ? { ...y, ...x } : y)));
    return (<div className="wm-keuze"><h3>Afdeling of team</h3>
      <label className="ak-rij"><span>Naam</span><input autoFocus value={a.naam} onChange={(e) => zet({ naam: e.target.value })} placeholder="Bijv. Administratie, Directie, Team Noord" /></label>
      <span className="hint">Wie hoort erbij? Alleen deze medewerkers zien de map "{a.naam || '...'}".</span>
      <CheckList items={items.filter((x) => mw.includes(x.v))} value={a.leden} onChange={(l) => zet({ leden: l })} height={280} />
      <div className="ak-knoppen"><Btn icon={Trash2} onClick={() => { setAfd(afd.filter((_, i) => i !== bewerk)); setBewerk(null); }}>Verwijderen</Btn>
        <Btn v="p" disabled={!a.naam.trim()} onClick={() => setBewerk(null)}>Klaar</Btn></div></div>);
  }
  return (
    <div className="wm-keuze"><h3>Wachtwoordmanager voor {org.name}</h3>
      <div className="ak-twee">
        <div><div className="ak-sub"><Users size={14} /> 1. Wie krijgt MyGlue?</div>
          <CheckList items={items} value={mw} onChange={setMw} height={300} placeholder="Zoek medewerker..." /></div>
        <div><div className="ak-sub"><KeyRound size={14} /> 2. Mappen</div>
          <div className="wm-mapuitleg"><b>Algemeen</b><span>Voor iedereen hierboven (bijv. wifi, gedeelde accounts, leveranciers).</span></div>
          {afd.map((a, i) => <button key={i} type="button" className="wm-afd" onClick={() => setBewerk(i)}><b>{a.naam || '(naam)'}</b><span>afgeschermd · {a.leden.length} medewerker(s)</span></button>)}
          <div className="wm-afd-knoppen"><Btn s icon={Plus} onClick={() => { setAfd([...afd, { naam: '', leden: [] }]); setBewerk(afd.length); }}>Afdeling of team</Btn>
            {d.voorstel.length > 0 && <Btn s icon={Wand2} onClick={() => setAfd(d.voorstel.map((v) => ({ naam: v.naam, leden: v.leden.filter((m) => mw.includes(m)) })))}>
              Voorstel uit Microsoft 365 ({d.voorstel.length})</Btn>}</div>
          <span className="hint">Geen afdelingen = één gedeelde kluis. Elke medewerker heeft daarnaast altijd een persoonlijk deel dat alleen die persoon zelf ziet.</span>
          <div className="ak-sub"><Settings2 size={14} /> 3. Beveiliging</div>
          <label className="ak-cc"><input type="checkbox" checked={mfa} onChange={(e) => setMfa(e.target.checked)} /> MFA verplicht (aanbevolen)</label>
          <label className="ak-cc"><input type="checkbox" checked={ext} onChange={(e) => setExt(e.target.checked)} /> De browserextensie wordt automatisch geïnstalleerd (staat zo in de uitleg)</label>
        </div>
      </div>
      <div className="ak-knoppen"><Btn icon={X} onClick={() => close(null)}>Annuleren</Btn>
        <Btn v="p" icon={Wand2} disabled={!mw.length || bezig} onClick={opslaan}>Opslaan en in IT Glue zetten</Btn></div>
    </div>);
}
