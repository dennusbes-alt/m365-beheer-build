// Startscherm > Controle (v2.170, adviesrapport 5.2, 5.5 en 5.7): afwijkingen met een eigenaar, kwaliteitscontrole op afgeronde tickets,
// tickets zonder uren, periodieke controles, wie wat mag en het logboek. De regels staan in h_controle.py, h_afwijkingen.py en h_logboek.py.
import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, ClipboardCheck, Clock, Download, History, ListChecks, Plus, RotateCcw, ShieldCheck, Shuffle, UserCheck, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast, vraagTekst } from './overlays.jsx';
import { AllesVink, Btn, Check, Chip, Kies, Leeg, Loading, SearchBox, SubNav, Vernieuw, csv } from './ui.jsx';
import { openTicket, startTab } from './store.jsx';
import { KpiStrook } from './Rijk.jsx';
import { GEEN_TIJD } from './Afsluiten.jsx';
import { nl } from './Grafiek.jsx';
import Mislukt from './Mislukt.jsx';
import { afwijkingMelden } from './AfwijkingMelden.jsx';

const dag = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : '');
const moment = (s) => (s ? `${dag(s)} ${s.slice(11, 16)}`.trim() : '');

// Gegevens van een tabblad: laden, fout, vernieuwen
function useGegevens(naam, body = {}) {
  const [d, setD] = useState(null);
  const sleutel = JSON.stringify(body);
  const laad = (fresh) => api(naam, { ...body, ...(fresh ? { fresh: true } : {}) }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { setD(null); laad(false); }, [sleutel]); // eslint-disable-line react-hooks/exhaustive-deps
  return [d, laad, setD];
}

export default function Controle() {
  const [st, setSt] = useState({});
  const [tab, setTab] = useState(() => startTab('controle', 'afwijkingen'));
  useEffect(() => { api('ctl.stand', {}, { quiet: true }).then(setSt).catch(() => setSt({})); }, []);
  useEffect(() => {
    const fn = (e) => { if (e.detail) setTab(e.detail); };
    window.addEventListener('jd-controle', fn);
    return () => window.removeEventListener('jd-controle', fn);
  }, []);
  const items = [['afwijkingen', 'Afwijkingen', AlertTriangle], ...(st.kwaliteit ? [['kwaliteit', 'Kwaliteitscontrole', ClipboardCheck]] : []),
    ['zonderuren', 'Tickets zonder uren', Clock], ...(st.directie ? [['periodiek', 'Periodieke controles', ListChecks], ['rechten', 'Wie mag wat', UserCheck]] : []),
    ...(st.facturatie ? [['logboek', 'Logboek', History]] : [])];
  const Deel = { afwijkingen: Afwijkingen, kwaliteit: Kwaliteit, zonderuren: ZonderUren, periodiek: Periodiek, rechten: Rechten, logboek: Logboek }[tab] || Afwijkingen;
  return (
    <div className="klanten breed mg">
      <SubNav los value={tab} onChange={setTab} items={items} />
      <Deel key={tab} />
    </div>);
}

function Kop({ titel, uitleg, children }) {
  return (
    <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start', flexWrap: 'wrap', margin: '4px 0 10px' }}>
      <div style={{ flex: '1 1 360px' }}><h2 style={{ margin: 0 }}>{titel}</h2><div className="hint" style={{ margin: '2px 0 0' }}>{uitleg}</div></div>
      <div className="btns" style={{ margin: 0 }}>{children}</div>
    </div>);
}

const Nummer = ({ id, children }) => <button type="button" className="linkknop" style={{ whiteSpace: 'nowrap' }} onClick={() => openTicket(id)}>{children}</button>;

// ================================================================ Afwijkingen
const STAND = { open: ['o', 'Open'], opgelost: ['b', 'Opgelost, nog controleren'], akkoord: ['g', 'Akkoord'] };

function Oplossen({ a, oorzaken, close }) {
  const [oorzaak, setOorzaak] = useState(a.oorzaak || '');
  const [oplossing, setOplossing] = useState('');
  const klaar = async () => { if (await act('afw.opgelost', { id: a.id, oorzaak, oplossing }, { msg: 'Vastleggen...' })) { toast('Opgelost. Een collega controleert het nog.', 'g'); close(true); } };
  return (
    <>
      <h3>Afwijking opgelost</h3>
      <div className="hint" style={{ marginTop: 0 }}>{a.tekst}</div>
      <label className="f" htmlFor="afo-oorz">Wat was de oorzaak?</label>
      <select id="afo-oorz" value={oorzaak} onChange={(e) => setOorzaak(e.target.value)}><option value="">Kies de oorzaak</option>{oorzaken.map((x) => <option key={x}>{x}</option>)}</select>
      <label className="f" htmlFor="afo-opl">Wat heb je gedaan?</label>
      <textarea id="afo-opl" rows={3} value={oplossing} onChange={(e) => setOplossing(e.target.value)} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={!oorzaak || oplossing.trim().length < 5} onClick={klaar}>Opgelost</button></div>
    </>);
}

function Afwijkingen() {
  const [d, laad] = useGegevens('afw.lijst');
  const [f, setF] = useState('bezig');
  const [mijn, setMijn] = useState(false);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(null);
  const kop = (
    <Kop titel="Afwijkingen" uitleg="Alles wat niet klopt, met wie het oppakt. Zolang een afwijking niet akkoord is, vraagt Facturatie om een reden voordat de factuur met dat ticket wordt goedgekeurd.">
      <Btn v="p" icon={Plus} onClick={async () => { if (await afwijkingMelden()) laad(true); }}>Afwijking melden</Btn><Vernieuw onClick={() => laad(true)} /></Kop>);
  if (!d) return <>{kop}<Loading text="Afwijkingen ophalen..." /></>;
  if (d.error) return <>{kop}<Mislukt wat="De afwijkingen" tekst={d.error} opnieuw={() => laad(true)} /></>;
  const n = (s) => d.items.filter((a) => a.status === s).length;
  const lijst = d.items.filter((a) => (f === 'bezig' ? a.status !== 'akkoord' : a.status === f)).filter((a) => !mijn || a.mijn)
    .filter((a) => !q || `${a.klant} ${a.tekst} ${a.eigenaar?.name || ''} ${a.oorzaak}`.toLowerCase().includes(q.toLowerCase()));
  const doe = async (naam, body, msg, ok) => { if (await act(naam, body, { msg })) { if (ok) toast(ok, 'g'); laad(true); } };
  const nietAkkoord = async (a) => { const r = await vraagTekst('Wat klopt er nog niet? De afwijking gaat dan terug naar open.', { min: 5, okText: 'Terugsturen', title: 'Niet akkoord' }); if (r) doe('afw.controle', { id: a.id, akkoord: false, reden: r }, 'Terugsturen...', 'Teruggestuurd.'); };
  return (
    <>
      {kop}
      <KpiStrook label="Afwijkingen in cijfers" items={[
        { key: 'open', l: 'Open', n: n('open'), k: n('open') ? 'o' : undefined, stil: !n('open'), on: f === 'open', onClick: () => setF(f === 'open' ? 'bezig' : 'open'), s: `${d.items.filter((a) => a.status === 'open' && !a.eigenaar).length} zonder eigenaar` },
        { key: 'opgelost', l: 'Nog te controleren', n: n('opgelost'), k: n('opgelost') ? 'b' : undefined, stil: !n('opgelost'), on: f === 'opgelost', onClick: () => setF(f === 'opgelost' ? 'bezig' : 'opgelost'), s: 'door een collega' },
        { key: 'akkoord', l: 'Akkoord', n: n('akkoord'), stil: !n('akkoord'), on: f === 'akkoord', onClick: () => setF(f === 'akkoord' ? 'bezig' : 'akkoord'), s: 'afgerond' }]} />
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', margin: '10px 0', flexWrap: 'wrap' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op klant, tekst of collega" /><Check checked={mijn} onChange={setMijn}>Alleen van mij</Check></div>
      {!lijst.length ? <Leeg icon={CheckCircle2} titel={d.items.length ? 'Niets gevonden met dit filter' : 'Geen afwijkingen'} uitleg={d.items.length ? '' : 'Klopt er iets niet in een ticket, factuur, contract of levering, meld het dan hier.'} /> : (
        <table className="prb-tabel" style={{ width: '100%' }}>
          <thead><tr><th>Wat klopt er niet</th><th>Klant</th><th>Eigenaar</th><th>Oorzaak</th><th>Stand</th><th /></tr></thead>
          <tbody>{lijst.map((a) => (
            <React.Fragment key={a.id}>
              <tr>
                <td><button type="button" className="linkknop" style={{ textAlign: 'left' }} onClick={() => setOpen(open === a.id ? null : a.id)} aria-expanded={open === a.id}>{a.tekst}</button>
                  <div className="hint" style={{ margin: 0 }}>{a.bronNaam} · {moment(a.at)}{a.door ? ` · ${a.door}` : ''}{a.ticketId ? <> · <Nummer id={a.ticketId}>ticket openen</Nummer></> : null}</div></td>
                <td>{a.klant || '-'}</td>
                <td>{a.status === 'akkoord' ? a.eigenaar?.name || '-' : (
                  <select aria-label="Eigenaar" value={a.eigenaar?.key || ''} onChange={(e) => doe('afw.wijzig', { id: a.id, eigenaar: e.target.value }, 'Eigenaar wijzigen...')}>
                    <option value="">Nog niemand</option>{a.eigenaar && !d.mensen.some((m) => m.key === a.eigenaar.key) && <option value={a.eigenaar.key}>{a.eigenaar.name}</option>}
                    {d.mensen.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}</select>)}</td>
                <td>{a.oorzaak || <span className="hint" style={{ margin: 0 }}>nog niet bekend</span>}</td>
                <td><Chip k={STAND[a.status][0]}>{STAND[a.status][1]}</Chip>{a.status === 'open' && a.dagen > 7 && <div className="hint" style={{ margin: 0 }}>{a.dagen} dagen open</div>}</td>
                <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                  {a.status === 'open' && <Btn s v="p" icon={CheckCircle2} onClick={async () => { if (await openModal((close) => <Oplossen a={a} oorzaken={d.oorzaken} close={close} />)) laad(true); }}>Opgelost</Btn>}
                  {a.status === 'opgelost' && <><Btn s v="p" icon={CheckCircle2} title={a.zelf ? 'Je hebt dit zelf opgelost: laat bij voorkeur een collega controleren' : 'Nagekeken en in orde'} onClick={() => doe('afw.controle', { id: a.id, akkoord: true }, 'Vastleggen...', 'Akkoord.')}>Akkoord</Btn> <Btn s icon={RotateCcw} onClick={() => nietAkkoord(a)}>Niet akkoord</Btn></>}</td>
              </tr>
              {open === a.id && <tr><td colSpan={6} style={{ background: 'var(--bg2, #f6f8fa)' }}>
                {a.oplossing && <div><b>Wat is er gedaan:</b> {a.oplossing}</div>}
                {(a.verloop || []).length ? <ul style={{ margin: '4px 0', paddingLeft: 18 }}>{a.verloop.map((x, i) => <li key={i}>{moment(x.at)} · {x.wie}: {x.wat}</li>)}</ul> : <span className="hint" style={{ margin: 0 }}>Nog niets mee gedaan.</span>}</td></tr>}
            </React.Fragment>))}</tbody>
        </table>)}
    </>);
}

// ================================================================ Kwaliteitscontrole
function Kwaliteit() {
  const [d, laad] = useGegevens('kwc.lijst');
  const [aantal, setAantal] = useState(5);
  const [dagen, setDagen] = useState(14);
  const kop = <Kop titel="Kwaliteitscontrole" uitleg="Een steekproef van afgeronde tickets, verdeeld over de behandelaars. Klopt er iets niet, dan gaat het terug naar de behandelaar als afwijking en kan het ticket weer open."><Vernieuw onClick={() => laad(true)} /></Kop>;
  if (!d) return <>{kop}<Loading text="Kwaliteitscontrole ophalen..." /></>;
  if (d.error) return <>{kop}<Mislukt wat="De kwaliteitscontrole" tekst={d.error} opnieuw={() => laad(true)} /></>;
  const open = d.items.filter((i) => !i.uitkomst);
  const klaar = d.items.filter((i) => i.uitkomst);
  const s = d.stand;
  const naam = (k) => (d.punten.find((p) => p.key === k) || {}).tekst || k;
  const maak = async () => { const r = await act('kwc.steekproef', { aantal, dagen }, { msg: 'Steekproef maken...' }); if (r) { toast(`${r.aantal} ticket(s) klaargezet.`, 'g'); laad(true); } };
  return (
    <>
      {kop}
      <KpiStrook label="Kwaliteit in cijfers" items={[
        { key: 'open', l: 'Te beoordelen', n: open.length, k: open.length ? 'o' : undefined, stil: !open.length },
        { key: 'klaar', l: 'Gecontroleerd', n: s.gecontroleerd, s: 'laatste 90 dagen', stil: !s.gecontroleerd },
        { key: 'goed', l: 'In orde', n: s.gecontroleerd ? `${Math.round((s.goed / s.gecontroleerd) * 100)}%` : '-', s: `${s.goed} van ${s.gecontroleerd}`, stil: !s.gecontroleerd }]} />
      {s.fout.length > 0 && <div className="hint">Gaat het vaakst mis: {s.fout.slice(0, 3).map((x) => `${naam(x.key).toLowerCase()} (${x.n}x)`).join(', ')}.</div>}
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', margin: '10px 0' }}>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>Aantal tickets <input type="number" min={1} max={25} value={aantal} onChange={(e) => setAantal(e.target.value)} style={{ width: 70 }} /></label>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>afgerond in de laatste <select value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }}>{[7, 14, 30, 60].map((x) => <option key={x} value={x}>{x} dagen</option>)}</select></label>
        <Btn v={open.length ? '' : 'p'} icon={Shuffle} disabled={!(+aantal >= 1 && +aantal <= 25)} title={+aantal >= 1 && +aantal <= 25 ? '' : 'Kies 1 tot 25 tickets'} onClick={maak}>Steekproef maken</Btn></div>
      {!open.length ? <Leeg icon={ClipboardCheck} titel="Niets te beoordelen" uitleg="Maak een steekproef, dan kiest de app willekeurige afgeronde tickets die nog niet zijn gecontroleerd." klein /> : (
        <table className="prb-tabel" style={{ width: '100%' }}>
          <thead><tr><th>Ticket</th><th>Klant</th><th>Behandelaar</th><th>Afgerond</th><th style={{ textAlign: 'right' }}>Uren</th><th /></tr></thead>
          <tbody>{open.map((i) => (
            <tr key={i.ticketId}><td><Nummer id={i.ticketId}>{i.number}</Nummer> {i.title}</td><td>{i.company}</td><td>{i.behandelaar || '-'}</td><td>{dag(i.afgerond)}</td><td style={{ textAlign: 'right' }}>{nl(i.uren, 2)}</td>
              <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}><Btn s v="p" icon={ClipboardCheck} onClick={async () => { if (await openModal((close) => <Beoordelen i={i} punten={d.punten} close={close} />, { wide: true })) laad(true); }}>Beoordelen</Btn>{' '}
                <Btn s icon={X} title="Uit de steekproef halen" aria-label="Uit de steekproef halen" onClick={async () => { if (await act('kwc.weg', { ticketId: i.ticketId }, { msg: 'Weghalen...' })) laad(true); }} /></td></tr>))}</tbody>
        </table>)}
      {klaar.length > 0 && <>
        <h3 style={{ marginTop: 18 }}>Beoordeeld</h3>
        <table className="prb-tabel" style={{ width: '100%' }}>
          <thead><tr><th>Ticket</th><th>Klant</th><th>Behandelaar</th><th>Uitkomst</th><th>Gecontroleerd door</th></tr></thead>
          <tbody>{klaar.slice(0, 100).map((i) => (
            <tr key={`${i.ticketId}${i.op}`}><td><Nummer id={i.ticketId}>{i.number}</Nummer> {i.title}</td><td>{i.company}</td><td>{i.behandelaar || '-'}</td>
              <td>{i.uitkomst === 'goed' ? <Chip k="g">In orde</Chip> : <><Chip k="o">Niet in orde{i.heropend ? ', heropend' : ''}</Chip><div className="hint" style={{ margin: 0 }}>{i.tekst}</div></>}</td><td>{i.wie} · {moment(i.op)}</td></tr>))}</tbody>
        </table></>}
    </>);
}

function Beoordelen({ i, punten, close }) {
  const [f, setF] = useState(null);
  const [p, setP] = useState({});
  const [tekst, setTekst] = useState('');
  const [heropenen, setHeropenen] = useState(true);
  useEffect(() => { api('kwc.feiten', { ticketId: i.ticketId }, { quiet: true }).then(setF).catch((e) => setF({ error: e.message })); }, [i.ticketId]);
  if (!f) return <Loading text="Ticket nakijken..." />;
  const nee = Object.values(p).includes('nee');
  const mist = punten.some((x) => !p[x.key]) ? 'Geef bij elk punt een antwoord.' : nee && tekst.trim().length < 5 ? 'Schrijf wat er niet klopt.' : '';
  const hint = { uren: f.error ? '' : f.uren ? `${nl(f.uren, 2)} uur geboekt` : 'er staat geen tijd op', vastgelegd: f.error ? '' : f.oplossing ? 'oplossing ingevuld' : 'geen oplossing ingevuld', contract: f.error ? '' : f.contract ? 'contract gekozen' : 'geen contract op het ticket',
    acties: f.error ? '' : (f.open || []).length ? `nog open: ${f.open.slice(0, 3).join('; ')}` : 'niets open gevonden' };
  const klaar = async () => {
    const r = await act('kwc.beoordeel', { ticketId: i.ticketId, punten: p, tekst, heropenen: nee && heropenen }, { msg: 'Beoordeling vastleggen...' });
    if (r) { toast(r.uitkomst === 'goed' ? 'In orde, vastgelegd.' : 'Terug naar de behandelaar.', 'g'); close(true); }
  };
  return (
    <>
      <h3>Ticket {i.number} beoordelen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{i.title} · {i.company} · {i.behandelaar} · afgerond {dag(i.afgerond)} · <button type="button" className="linkknop" onClick={() => openTicket(i.ticketId)}>ticket openen</button></div>
      {f.error ? <Msg kind="warn">De gegevens van het ticket konden niet worden opgehaald: {f.error}. Open het ticket om zelf te kijken.</Msg> : f.oplossing && <div style={{ border: '1px solid var(--line, #dde3e9)', borderRadius: 6, padding: '8px 10px', margin: '8px 0', maxHeight: 150, overflow: 'auto', whiteSpace: 'pre-wrap' }}><b>Oplossing</b>{'\n'}{f.oplossing}</div>}
      {punten.map((x) => (
        <div key={x.key} role="group" aria-label={x.tekst} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '6px 0', borderBottom: '1px solid var(--line, #e6ebf0)' }}>
          <span style={{ flex: 1 }}>{x.tekst}{hint[x.key] && <span className="hint" style={{ margin: 0, display: 'block' }}>{hint[x.key]}</span>}</span>
          <span style={{ display: 'flex' }}>{[['ja', 'Ja'], ['nee', 'Nee'], ...(x.nvt ? [['nvt', 'N.v.t.']] : [])].map(([k, l]) => <Kies key={k} on={p[x.key] === k} onClick={() => setP({ ...p, [x.key]: k })}>{l}</Kies>)}</span></div>))}
      <label className="f" htmlFor="kwc-tekst">{nee ? 'Wat klopt er niet en wat moet er gebeuren?' : 'Opmerking (hoeft niet)'}</label>
      <textarea id="kwc-tekst" rows={2} value={tekst} onChange={(e) => setTekst(e.target.value)} />
      {nee && <Check checked={heropenen} onChange={setHeropenen}>Ticket weer openen (In Progress)</Check>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={!!mist} onClick={klaar}>{nee ? 'Terug naar de behandelaar' : 'In orde'}</button>
        {mist && <span className="hint" style={{ margin: '0 8px 0 0' }}>{mist}</span>}</div>
    </>);
}

// ================================================================ Tickets zonder uren
function ZonderUren() {
  const [dagen, setDagen] = useState(30);
  const [d, laad] = useGegevens('ctl.zonderuren', { dagen });
  const [sel, setSel] = useState([]);
  const [q, setQ] = useState('');
  const [mon, setMon] = useState(false);
  const [reden, setReden] = useState('');
  const kop = (
    <Kop titel="Tickets zonder uren" uitleg="Afgeronde tickets waar geen tijd op staat en waarbij niemand heeft aangegeven dat dat klopt. Boek de tijd alsnog in het ticket, leg het terug of kies waarom er geen tijd bij hoort.">
      <select aria-label="Periode" value={dagen} onChange={(e) => { setDagen(+e.target.value); setSel([]); }} style={{ width: 'auto' }}>{[7, 14, 30, 60, 90].map((x) => <option key={x} value={x}>Laatste {x} dagen</option>)}</select><Vernieuw onClick={() => laad(true)} /></Kop>);
  if (!d) return <>{kop}<Loading text="Afgeronde tickets en uren ophalen uit Autotask..." /></>;
  if (d.error) return <>{kop}<Mislukt wat="De tickets" tekst={d.error} opnieuw={() => laad(true)} /></>;
  const nMon = d.items.filter((t) => t.monitoring).length;
  const lijst = d.items.filter((t) => mon || !t.monitoring).filter((t) => !q || `${t.number} ${t.title} ${t.company} ${t.behandelaar}`.toLowerCase().includes(q.toLowerCase()));
  const gekozen = sel.filter((i) => lijst.some((t) => t.id === i));
  const ok = async () => { if (await act('ctl.zonderuren.ok', { ids: gekozen, reden }, { msg: 'Vastleggen...' })) { toast(`${gekozen.length} ticket(s) nagekeken.`, 'g'); setSel([]); setReden(''); laad(false); } };
  const meld = async () => { if (await act('ctl.zonderuren.melden', { ids: gekozen }, { msg: 'Terugleggen...' })) { toast('De behandelaar krijgt een melding in de app.', 'g'); setSel([]); laad(false); } };
  return (
    <>
      {kop}
      <div className="hint">{d.alles ? `${d.afgerond} tickets afgerond in deze periode, ${d.metReden} zonder tijd maar met een reden.` : 'Je ziet hier alleen de tickets op jouw naam.'}</div>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', margin: '10px 0', flexWrap: 'wrap' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op ticket, klant of collega" />
        {nMon > 0 && <Check checked={mon} onChange={setMon}>Ook monitoring-meldingen ({nMon})</Check>}</div>
      {gekozen.length > 0 && (
        <div className="sdq-bulk"><b>{gekozen.length} gekozen</b>
          <select aria-label="Waarom geen tijd" value={reden} onChange={(e) => setReden(e.target.value)} style={{ width: 'auto' }}>{GEEN_TIJD.filter(([k]) => k !== 'geboekt').map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <Btn s v="p" icon={CheckCircle2} disabled={!reden} title={reden ? '' : 'Kies eerst waarom er geen tijd bij hoort'} onClick={ok}>Klopt zo</Btn>
          <Btn s icon={RotateCcw} onClick={meld} title="De behandelaar krijgt een afwijking op zijn naam">Terug naar de behandelaar</Btn><Btn s icon={X} onClick={() => setSel([])}>Selectie opheffen</Btn></div>)}
      {!lijst.length ? <Leeg icon={CheckCircle2} titel={d.items.length ? 'Niets gevonden met dit filter' : 'Alle afgeronde tickets hebben tijd of een reden'} /> : (
        <table className="prb-tabel" style={{ width: '100%' }}>
          <thead><tr><th style={{ width: 26 }}><AllesVink ids={lijst.map((t) => t.id)} value={gekozen} onChange={setSel} label="" style={{ margin: 0 }} /></th><th>Ticket</th><th>Klant</th><th>Behandelaar</th><th>Afgerond</th><th /></tr></thead>
          <tbody>{lijst.map((t) => (
            <tr key={t.id}><td><input type="checkbox" aria-label={`${t.number} kiezen`} checked={sel.includes(t.id)} onChange={(e) => setSel((s) => (e.target.checked ? [...s, t.id] : s.filter((x) => x !== t.id)))} /></td>
              <td><Nummer id={t.id}>{t.number}</Nummer> {t.title}</td><td>{t.company}</td><td>{t.behandelaar || '-'}</td><td>{dag(t.at)}</td>
              <td style={{ textAlign: 'right' }}>{t.gemeld ? <Chip k="b">teruggelegd</Chip> : !t.oplossing ? <Chip k="mu">geen oplossing ingevuld</Chip> : null}</td></tr>))}</tbody>
        </table>)}
    </>);
}

// ================================================================ Periodieke controles
function Periodiek() {
  const [d, laad] = useGegevens('ctl.periodiek');
  const [hist, setHist] = useState(null);
  const kop = <Kop titel="Periodieke controles" uitleg="Wat regelmatig nagekeken moet worden om de processen en koppelingen goed te houden. Afvinken komt in het logboek."><Vernieuw onClick={() => laad(true)} /></Kop>;
  if (!d) return <>{kop}<Loading text="Ophalen..." /></>;
  if (d.error) return <>{kop}<Mislukt wat="De controles" tekst={d.error} opnieuw={() => laad(true)} /></>;
  const naar = (n) => (n.tab === 'controle' ? window.dispatchEvent(new CustomEvent('jd-controle', { detail: n.sub })) : window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: n.tab, deel: n.deel } })));
  const gedaan = async (x) => { const o = await openModal((close) => <Gedaan x={x} close={close} />); if (o === null || o === undefined) return; if (await act('ctl.vink', { key: x.key, opmerking: o }, { msg: 'Vastleggen...' })) { toast('Vastgelegd.', 'g'); laad(true); } };
  return (
    <>
      {kop}
      <table className="prb-tabel" style={{ width: '100%' }}>
        <thead><tr><th>Controle</th><th>Hoe vaak</th><th>Laatst gedaan</th><th /></tr></thead>
        <tbody>{d.items.map((x) => (
          <React.Fragment key={x.key}><tr>
            <td><b>{x.titel}</b><div className="hint" style={{ margin: 0 }}>{x.uitleg} <button type="button" className="linkknop" onClick={() => naar(x.naar)}>Openen</button></div></td>
            <td>{x.ritme}</td>
            <td>{x.nodig ? <Chip k="o">{x.at ? 'Weer nodig' : 'Nog niet gedaan'}</Chip> : <Chip k="g">Op tijd</Chip>}
              {x.at && <div className="hint" style={{ margin: 0 }}>{moment(x.at)} · {x.wie}{x.historie.length > 1 ? <> · <button type="button" className="linkknop" onClick={() => setHist(hist === x.key ? null : x.key)}>eerder</button></> : null}{x.opmerking ? <div>{x.opmerking}</div> : null}</div>}</td>
            <td style={{ textAlign: 'right' }}>{d.mag && <Btn s v={x.nodig ? 'p' : ''} icon={CheckCircle2} onClick={() => gedaan(x)}>Gedaan</Btn>}</td></tr>
          {hist === x.key && <tr><td colSpan={4}><ul style={{ margin: 0, paddingLeft: 18 }}>{x.historie.map((h, i) => <li key={i}>{moment(h.at)} · {h.wie}{h.opmerking ? `: ${h.opmerking}` : ''}</li>)}</ul></td></tr>}</React.Fragment>))}</tbody>
      </table>
    </>);
}

function Gedaan({ x, close }) {
  const [o, setO] = useState('');
  return (
    <>
      <h3>{x.titel}</h3>
      <label className="f" htmlFor="ctl-opm">Wat viel op? (hoeft niet)</label>
      <textarea id="ctl-opm" rows={3} autoFocus value={o} onChange={(e) => setO(e.target.value)} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" onClick={() => close(o)}>Gedaan</button></div>
    </>);
}

// ================================================================ Wie mag wat
const RECHTEN = [['directie', 'Directie', 'Management, Instellingen, Autotask-sleutels en contracten wijzigen'], ['facturatie', 'Facturatie', 'Facturen goedkeuren en als verwerkt afvinken'], ['tijd', 'Uren goedkeuren', 'Weken van medewerkers goedkeuren'],
  ['sales', 'Sales', 'Kansen, offertes en nieuwe contracten'], ['pax8', 'Bestellen in Pax8', 'Licenties bestellen, wijzigen en opzeggen'], ['changes', 'Changes', 'Change requests goedkeuren'], ['kwaliteit', 'Kwaliteitscontrole', 'Afgeronde tickets beoordelen'],
  ['administratie', 'Administratie', 'Alleen Facturatie, Voorraad, Declaraties en Controle'], ['l1', 'Level 1', 'Servicedesk'], ['l2', 'Level 2', 'Escalaties']];

function Rechten() {
  const [d, laad] = useGegevens('ctl.rechten');
  const kop = (
    <Kop titel="Wie mag wat" uitleg="Wat de app per medewerker toestaat. Loop dit elk kwartaal na, en ook als iemand een andere functie krijgt of weggaat.">
      {d?.mensen && <Btn icon={Download} onClick={() => csv('wie-mag-wat.csv', [['Naam', 'E-mail', ...RECHTEN.map(([, l]) => l), 'Let op'], ...d.mensen.map((m) => [m.naam, m.mail, ...RECHTEN.map(([k]) => (m[k] ? 'ja' : '')), m.let.join(' ')])])}>CSV</Btn>}<Vernieuw onClick={() => laad(true)} /></Kop>);
  if (!d) return <>{kop}<Loading text="Medewerkers en rechten ophalen..." /></>;
  if (d.error) return <>{kop}<Mislukt wat="De rechten" tekst={d.error} opnieuw={() => laad(true)} /></>;
  return (
    <>
      {kop}
      {!d.tijdIngericht && <Msg kind="warn">Er is nog niemand gekozen die de uren goedkeurt. Zolang dat zo is, gaan alle uren zonder controle door naar Facturatie. Kies de goedkeurder in Servicedesk &gt; Tijd goedkeuren.</Msg>}
      {d.onbekend > 0 && <Msg kind="warn">{d.onbekend} toegangsrecht(en) horen bij een adres dat niet (meer) bij een actieve medewerker in Autotask hoort. Laat nakijken of iemand uit dienst is.</Msg>}
      <div style={{ overflowX: 'auto' }}><table className="prb-tabel" style={{ width: '100%' }}>
        <thead><tr><th>Medewerker</th>{RECHTEN.map(([k, l, u]) => <th key={k} title={u} style={{ textAlign: 'center' }}>{l}</th>)}<th>Let op</th></tr></thead>
        <tbody>{d.mensen.map((m) => (
          <tr key={m.mail}><td><b>{m.naam}</b><div className="hint" style={{ margin: 0 }}>{m.mail}</div></td>
            {RECHTEN.map(([k, l]) => <td key={k} style={{ textAlign: 'center' }}>{m[k] ? <CheckCircle2 size={16} color="#2e8b57" aria-label={`${l}: ja`} /> : <span className="hint" aria-label={`${l}: nee`} style={{ margin: 0 }}>-</span>}</td>)}
            <td>{m.let.map((x) => <div key={x} className="hint" style={{ margin: 0 }}>{x}</div>)}</td></tr>))}</tbody>
      </table></div>
      <div className="hint">Directie, Sales en Bestellen in Pax8 staan vast in de app en wijzigen met een nieuwe versie. De rest wijzig je zelf: goedkeurders in Servicedesk &gt; Tijd goedkeuren, Level 1, Level 2 en Changes in Instellingen &gt; Servicedesk, de administratie bij Declaraties.</div>
    </>);
}

// ================================================================ Logboek
function Logboek() {
  const [dagen, setDagen] = useState(90);
  const [d, laad] = useGegevens('ctl.logboek', { dagen });
  const [soort, setSoort] = useState('');
  const [q, setQ] = useState('');
  const kop = (rijen) => (
    <Kop titel="Logboek" uitleg="Wie keurde wat goed of af, draaide iets terug of wijzigde een tarief, contract of recht. Regels kunnen in de app niet worden gewijzigd of verwijderd.">
      <select aria-label="Periode" value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }}>{[30, 90, 365, 730].map((x) => <option key={x} value={x}>{x < 365 ? `Laatste ${x} dagen` : x === 365 ? 'Laatste jaar' : 'Laatste 2 jaar'}</option>)}</select>
      {rijen && <Btn icon={Download} onClick={() => csv('logboek.csv', [['Wanneer', 'Soort', 'Actie', 'Wie', 'Wat', 'Reden'], ...rijen.map((r) => [r.at, d.soorten[r.soort] || r.soort, r.actie, r.wie, r.tekst, r.reden])])}>CSV</Btn>}<Vernieuw onClick={() => laad(true)} /></Kop>);
  if (!d) return <>{kop()}<Loading text="Logboek ophalen..." /></>;
  if (d.error) return <>{kop()}<Mislukt wat="Het logboek" tekst={d.error} opnieuw={() => laad(true)} /></>;
  const lijst = d.items.filter((r) => !soort || r.soort === soort).filter((r) => !q || `${r.actie} ${r.wie} ${r.tekst} ${r.reden}`.toLowerCase().includes(q.toLowerCase()));
  const perWie = soort === 'zonderticket' ? Object.entries(lijst.reduce((t, r) => ({ ...t, [r.wie || 'Onbekend']: (t[r.wie || 'Onbekend'] || 0) + 1 }), {})).sort((a, b) => b[1] - a[1]) : [];
  return (
    <>
      {kop(lijst)}
      {d.wacht > 0 && <Msg kind="warn">{d.wacht} regel(s) konden nog niet in SharePoint worden bewaard. De app probeert het vanzelf opnieuw.</Msg>}
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', margin: '10px 0', flexWrap: 'wrap' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, klant of actie" />
        <span style={{ display: 'flex' }}><Kies on={!soort} onClick={() => setSoort('')}>Alles</Kies>{Object.entries(d.soorten).map(([k, l]) => <Kies key={k} on={soort === k} onClick={() => setSoort(k)}>{l}</Kies>)}</span></div>
      {perWie.length > 0 && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', margin: '0 0 10px' }}>{perWie.map(([w, n]) => <Kies key={w} on={q === w} onClick={() => setQ(q === w ? '' : w)}>{w}: {n}x</Kies>)}</div>}
      {!lijst.length ? <Leeg icon={ShieldCheck} titel={d.items.length ? 'Niets gevonden met dit filter' : 'Nog niets vastgelegd'} uitleg={d.items.length ? '' : 'Zodra iemand uren of facturen goedkeurt, of een contract of recht wijzigt, staat het hier.'} /> : (
        <table className="prb-tabel" style={{ width: '100%' }}>
          <thead><tr><th>Wanneer</th><th>Wie</th><th>Actie</th><th>Wat</th></tr></thead>
          <tbody>{lijst.slice(0, 500).map((r, i) => (
            <tr key={r.id || i}><td style={{ whiteSpace: 'nowrap' }}>{moment(r.at)}</td><td>{r.wie}</td><td>{r.actie}<div className="hint" style={{ margin: 0 }}>{d.soorten[r.soort]}</div></td><td>{r.tekst}{r.reden && !r.tekst.includes(r.reden.slice(0, 40)) && <div className="hint" style={{ margin: 0 }}>Reden: {r.reden}</div>}</td></tr>))}</tbody>
        </table>)}
      {lijst.length > 500 && <div className="hint">De eerste 500 regels. Zoek of kies een kortere periode; de CSV bevat alles.</div>}
    </>);
}
