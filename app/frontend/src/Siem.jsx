// Bewaking > Kaseya SIEM en SaaS Alerts (v2.97): beveiligingsmeldingen over Microsoft 365-accounts van klanten, SOC-meldingen,
// ruis onderdrukken en Fortify (Secure Score). Beide platforms hebben meldingen en Fortify; alleen Kaseya SIEM heeft een SOC, en
// ook daar onderzoekt de SOC lang niet alles: een melding is 'Zelf afhandelen', tenzij de SOC er een onderzoek (SOC-melding) van maakte.
// Alleen de officiële API's (lezen). Afhandelen gebeurt in de app en op het Autotask-ticket; onderdrukken en Fortify in het portaal
// met een ingevulde stap-voor-stap-instructie en een directe link (daar is geen API voor). De onderdrukkingsregels van de SOC zelf zijn wel te lezen: SiemSoc.jsx.
import { useEffect, useRef, useState } from 'react';
import { BarChart3, BellOff, BookOpen, Building2, CheckCircle2, ChevronDown, ChevronRight, ClipboardCopy, ExternalLink, Eye, Headset, Link2, RefreshCw, RotateCcw,
  Search, ShieldAlert, ShieldCheck, ShieldHalf, Ticket, Trash2, User, Wrench } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Check, Chip, Loading, SearchBox, SubNav, Kies } from './ui.jsx';
import { Avatar, Hero, Kpi, KpiRij } from './Rijk.jsx';
import { naast, openBedrijf, openTicket } from './store.jsx';
import { naarM365 } from './koppelingen.js';
import Analyse from './Analyse.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';
import { SocAgents, SocRegels } from './SiemSoc.jsx';

const KLEUR = { critical: 'r', medium: 'o', low: 'mu' };
const ERNST = { critical: 'Kritiek', medium: 'Middel', low: 'Laag' };
const UITKOMST = [['legitiem', 'Legitiem', 'De gebruiker zelf / verwacht (bijv. op reis, nieuwe telefoon). Er hoeft niets te gebeuren.'],
  ['opgelost', 'Opgelost', 'Er was iets mis en je hebt een maatregel genomen (wachtwoord, sessies, regel weg, toegang ingetrokken).'],
  ['fout', 'Vals alarm', 'De regel sloeg ten onrechte aan.'],
  ['ruis', 'Ruis', 'Bekend en steeds terugkerend; liefst ook onderdrukken zodat hij niet meer terugkomt.']];
const UITKOMST_NL = Object.fromEntries(UITKOMST.map(([k, l]) => [k, l]));
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });
const plus = (dagen) => { const d = new Date(); d.setDate(d.getDate() + dagen); return d.toISOString().slice(0, 10); };

export default function Siem() {
  const [w, setW] = useState('meldingen');
  const [st, setSt] = useState(null);
  const [soc, setSoc] = useState(null);
  const [start, setStart] = useState(null);
  const status = () => api('siem.status', {}, { quiet: true }).then(setSt).catch((e) => setSt({ configured: false, platforms: {}, problem: e.message }));
  useEffect(() => {
    status();
    api('siem.soc', { status: 'open' }, { quiet: true, achter: true }).then(setSoc).catch(() => setSoc(null));
  }, []);
  if (!st) return <div className="klanten breed"><Loading text="Kaseya SIEM en SaaS Alerts..." /></div>;
  if (!st.configured) return <div className="klanten breed"><h2>Kaseya SIEM en SaaS Alerts</h2><NietGekoppeld admin={st.admin} probleem={st.problem} opnieuw={() => { setSt(null); status(); }} /></div>;
  const kop = (
    <SubNav value={w} onChange={setW} items={[['meldingen', 'Meldingen', ShieldAlert], ['analyse', 'Analyse', BarChart3],
      ['soc', 'SOC-meldingen', Headset, soc?.open || 0], ['onderdrukt', 'Onderdrukt (ruis)', BellOff], ['fortify', 'Fortify en Secure Score', ShieldHalf],
      ['uitleg', 'Hoe werkt het?', BookOpen]]} />);
  return w === 'soc' ? <Soc kop={kop} st={st} />
    : w === 'onderdrukt' ? <Onderdrukt kop={kop} />
      : w === 'fortify' ? <Fortify kop={kop} st={st} />
        : w === 'uitleg' ? <div className="klanten breed"><Kop titel="Hoe werkt het?" />{kop}<Uitleg /></div>
          : w === 'analyse' ? <SiemAnalyse kop={kop} naar={(e) => { setStart({ key: e.key, low: e.severity === 'low' }); setW('meldingen'); }} />
            : <Meldingen key={start?.key || 'm'} kop={kop} soc={soc} start={start} naarSoc={() => setW('soc')} />;
}

function Kop({ titel, sub, rechts, children }) {
  return <Hero icon={ShieldHalf} titel={`Kaseya SIEM en SaaS Alerts${titel ? ` · ${titel}` : ''}`} sub={sub} acties={rechts}>{children}</Hero>;
}

function NietGekoppeld({ admin, probleem, opnieuw }) {
  if (probleem) return <><Msg kind="warn">{probleem}</Msg><Btn icon={RefreshCw} onClick={opnieuw}>Opnieuw proberen</Btn></>;
  return <Msg kind="info">Kaseya SIEM en SaaS Alerts zijn nog niet gekoppeld. {admin ? 'Koppel ze onder Instellingen > Kaseya SIEM en SaaS Alerts; daar staat ook precies waar je de sleutels aanmaakt.' : 'De app-beheerder doet dit onder Instellingen > Kaseya SIEM en SaaS Alerts.'}</Msg>;
}

// Wie handelt deze melding af? Zelf, tenzij de SOC er een onderzoek van maakte (alleen Kaseya SIEM heeft een SOC)
function Wie({ e }) {
  return e.soc ? <Chip k="b" title={`SOC-melding: ${e.soc.title}`}><Headset size={11} /> SOC onderzoekt dit</Chip>
    : <Chip k="o" title={e.platform === 'saas' ? 'SaaS Alerts heeft geen SOC: wij handelen dit af' : 'De SOC van Kaseya SIEM heeft hier geen onderzoek van gemaakt: wij handelen dit af'}><User size={11} /> Zelf afhandelen</Chip>;
}

// ---------------------------------------------------------------- meldingen
const ERNST_VOLG = { critical: 0, medium: 1, low: 2 };
const SORTEER = [['slim', 'Slim (wat eerst moet)'], ['nieuw', 'Nieuwste eerst'], ['oud', 'Oudste eerst'], ['ernst', 'Ernst (kritiek eerst)'], ['klant', 'Klant (A-Z)'], ['gebruiker', 'Gebruiker (A-Z)']];

function Meldingen({ kop, soc, naarSoc, start }) {
  const [d, setD] = useState(null);
  const [dagen, setDagen] = useState(7);
  const [stand, setStand] = useState(start ? 'alle' : 'open');
  const [wie, setWie] = useState('');
  const [ernst, setErnst] = useState('');
  const [laag, setLaag] = useState(!!start?.low);
  const [sorteer, setSorteer] = useState('slim');
  const [klant, setKlant] = useState('');
  const [bron, setBron] = useState('');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(start?.key || null);
  const tm = useRef(null);
  const laad = (fresh) => {
    clearTimeout(tm.current);
    return api('siem.meldingen', { days: dagen, fresh: !!fresh, low: laag }, { quiet: true, achter: !fresh })
      .then(setD).catch((e) => setD((o) => o || { error: e.message, events: [] }))
      .finally(() => { tm.current = setTimeout(() => { if (!document.hidden) laad(false); }, 120000); });
  };
  useEffect(() => { setD(null); setSel([]); laad(false); return () => clearTimeout(tm.current); }, [dagen, laag]); // eslint-disable-line react-hooks/exhaustive-deps
  const kiesErnst = (k) => { setErnst(k); if (k === 'low') setLaag(true); };
  if (!d) return <div className="klanten breed"><Loading text="Meldingen ophalen uit Kaseya SIEM en SaaS Alerts..." /></div>;
  const c = d.counts || {};
  const alle = d.events || [];
  const klanten = [...new Set(alle.map((e) => e.customer).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'nl'));
  // D12: tegels en lijst gebruiken dezelfde filter. Een tegel is een vaste weergave (stand, wie, ernst) binnen klant, bron en zoeken.
  const basis = (e) => (!klant || e.customer === klant) && (!bron || e.platform === bron)
    && (!q || `${e.desc} ${e.type} ${e.user} ${e.customer} ${e.country} ${e.city} ${e.ip} ${e.explain?.title}`.toLowerCase().includes(q.toLowerCase()));
  const past = (e, s, w, er) => (s === 'open' ? !e.handled && !e.suppressed : s === 'handled' ? e.handled : s === 'suppressed' ? e.suppressed && !e.handled : true)
    && (!w || (w === 'zelf' ? !e.soc : !!e.soc)) && (!er || e.severity === er);
  const telT = (s, w, er) => alle.filter((e) => basis(e) && past(e, s, w, er)).length;
  const zetT = (s, w, er) => { const aan = stand === s && wie === w && ernst === er; setStand(aan ? 'open' : s); setWie(aan ? '' : w); kiesErnst(aan ? '' : er); };
  const isT = (s, w, er) => stand === s && wie === w && ernst === er;
  const lijst = alle.filter((e) => basis(e) && past(e, stand, wie, ernst))
    .sort((a, b) => {
      const nieuw = b.time > a.time ? 1 : b.time < a.time ? -1 : 0;
      if (sorteer === 'nieuw') return nieuw;
      if (sorteer === 'oud') return -nieuw;
      if (sorteer === 'ernst') return (ERNST_VOLG[a.severity] ?? 3) - (ERNST_VOLG[b.severity] ?? 3) || nieuw;
      if (sorteer === 'klant') return String(a.customer || '').localeCompare(String(b.customer || ''), 'nl') || nieuw;
      if (sorteer === 'gebruiker') return String(a.user || '').localeCompare(String(b.user || ''), 'nl') || nieuw;
      return (stand === 'open' ? (!!a.soc - !!b.soc) || ((ERNST_VOLG[a.severity] ?? 3) - (ERNST_VOLG[b.severity] ?? 3)) : 0) || nieuw;
    });
  const gekozen = alle.filter((e) => sel.includes(e.key));
  const afhandelen = async (items, undo = false) => {
    if (undo) { if (await act('siem.afhandelen', { keys: items.map((e) => e.key), undo: true }, { msg: 'Terugzetten...' })) { setSel([]); laad(true); } return; }
    const r = await openModal((close) => <Afhandelen items={items} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('siem.afhandelen', { keys: items.map((e) => e.key), labels: items.map((e) => `${e.timeText} ${e.customer} - ${e.desc}${e.user ? ` (${e.user})` : ''}`), ...r }, { msg: 'Afhandelen...' });
    if (x) {   // D10: oranje als de notitie of het afronden van een ticket niet lukte (de meldingen zelf zijn wel afgehandeld)
      const t = x.tickets || {};
      const mis = [t.noteError && `notitie op het ticket: ${t.noteError}`, ...(t.errors || [])].filter(Boolean);
      toast(`${x.ok} melding(en) afgehandeld${t.ok ? `, ${t.ok} ticket(s) afgerond` : ''}.${mis.length ? ` Niet gelukt: ${mis.join('; ')}` : ''}`, mis.length ? 'o' : 'g'); setSel([]); if (items.some((e) => e.key === open)) setOpen(null); laad(true); }
  };
  const onderdrukken = async (items) => {
    const eenGroep = new Set(items.map((e) => `${e.platform}:${e.customerId}`)).size === 1;
    const r = await openModal((close) => (eenGroep ? <Onderdrukken e={items[0]} keys={items.map((e) => e.key)} close={close} />
      : <BulkOnderdrukken items={items} close={close} />), { wide: true });
    if (r) { setSel([]); laad(true); }
  };
  const tegel = (k, n, l, I, rood, actie) => (
    <button key={k} type="button" className={'db-tegel' + (rood && n ? ' rood' : '') + (actie.on ? ' on' : '')} onClick={actie.fn}><I size={20} /><b>{n || 0}</b><span>{l}</span></button>);
  return (
    <div className="klanten breed">
      <Kop sub={`Beveiligingsmeldingen over de Microsoft 365-accounts van klanten. Bijgewerkt ${d.at || ''} · elke 2 minuten live.`}
        rechts={<div className="btns">
          <select value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }}>{[1, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n === 1 ? 'Laatste 24 uur' : `Laatste ${n} dagen`}</option>)}</select>
          {Object.entries(d.platforms || {}).map(([p, x]) => <Btn key={p} s icon={ExternalLink} onClick={() => openUrl(x.portal)}>{x.name}</Btn>)}
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></div>}>
        {tegel('zelf', telT('open', 'zelf', ''), 'Zelf afhandelen', User, true, { on: isT('open', 'zelf', ''), fn: () => zetT('open', 'zelf', '') })}
        {tegel('critical', telT('open', '', 'critical'), 'Kritiek open', ShieldAlert, true, { on: isT('open', '', 'critical'), fn: () => zetT('open', '', 'critical') })}
        {tegel('medium', telT('open', '', 'medium'), 'Middel open', ShieldAlert, false, { on: isT('open', '', 'medium'), fn: () => zetT('open', '', 'medium') })}
        {tegel('low', laag ? telT('open', '', 'low') : '-', laag ? 'Laag open' : 'Laag (tonen)', ShieldAlert, false, { on: isT('open', '', 'low'), fn: () => zetT('open', '', 'low') })}
        {tegel('soc', telT('open', 'soc', ''), 'SOC onderzoekt', Headset, false, { on: isT('open', 'soc', ''), fn: () => zetT('open', 'soc', '') })}
        {tegel('ruis', telT('suppressed', '', ''), 'Onderdrukt (ruis)', BellOff, false, { on: isT('suppressed', '', ''), fn: () => zetT('suppressed', '', '') })}
        {tegel('klaar', telT('handled', '', ''), 'Afgehandeld', CheckCircle2, false, { on: isT('handled', '', ''), fn: () => zetT('handled', '', '') })}
      </Kop>
      {kop}
      {(d.errors || []).map((f) => <Msg key={f} kind="warn">{f}</Msg>)}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {soc?.open > 0 && <div className="siem-soc-balk" role="button" onClick={naarSoc}><Headset size={18} /><b>{soc.open} open SOC-melding{soc.open === 1 ? '' : 'en'}</b><span>De SOC van Kaseya heeft iets onderzocht en verwacht mogelijk actie van ons. Bekijk ze eerst.</span><ChevronRight size={16} /></div>}
      <div className="headrow rk-filterbalk">
        <div className="btns" style={{ alignItems: 'center' }}>
          <select value={stand} onChange={(e) => setStand(e.target.value)} style={{ width: 'auto' }}>
            <option value="open">Open</option><option value="suppressed">Onderdrukt</option><option value="handled">Afgehandeld</option><option value="alle">Alles</option></select>
          <select value={wie} onChange={(e) => setWie(e.target.value)} style={{ width: 'auto' }}>
            <option value="">Zelf en SOC</option><option value="zelf">Alleen zelf afhandelen</option><option value="soc">Alleen waar de SOC onderzoekt</option></select>
          <select value={ernst} onChange={(e) => kiesErnst(e.target.value)} style={{ width: 'auto' }}>
            <option value="">Alle ernst</option><option value="critical">Kritiek</option><option value="medium">Middel</option><option value="low">Laag</option></select>
          <select value={sorteer} onChange={(e) => setSorteer(e.target.value)} style={{ width: 'auto' }} aria-label="Sorteren">
            {SORTEER.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <Check checked={laag} onChange={(v) => { setLaag(v); if (!v && ernst === 'low') setErnst(''); }}>Ook laag</Check>
          {Object.keys(d.platforms || {}).length > 1 && <select value={bron} onChange={(e) => setBron(e.target.value)} style={{ width: 'auto' }}>
            <option value="">Kaseya SIEM en SaaS Alerts</option>{Object.entries(d.platforms).map(([p, x]) => <option key={p} value={p}>{x.name}</option>)}</select>}
          {klanten.length > 1 && <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', maxWidth: 260 }}>
            <option value="">Alle klanten</option>{klanten.map((k) => <option key={k} value={k}>{k}</option>)}</select>}
        </div>
        <div style={{ width: 320 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek melding, gebruiker, klant, land, IP..." /></div>
      </div>
      <div className="sd-twee">
        <div>
          <div className="sdq-bulk">
            <AllesVink ids={lijst.map((e) => e.key)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
            {sel.length > 0 && <><b>{sel.length} gekozen</b>
              {stand === 'handled' ? <Btn s icon={RotateCcw} onClick={() => afhandelen(gekozen, true)}>Weer openzetten</Btn>
                : <><Btn s v="p" icon={CheckCircle2} onClick={() => afhandelen(gekozen)}>Afhandelen</Btn>
                  <Btn s icon={BellOff} onClick={() => onderdrukken(gekozen)}>Onderdrukken{new Set(gekozen.map((e) => `${e.platform}:${e.customerId}`)).size > 1 ? ` (${new Set(gekozen.map((e) => `${e.platform}:${e.customerId}`)).size} klanten)` : ''}</Btn></>}</>}
          </div>
          <div className="sdq-lijst">
            {lijst.map((e) => (
              <div key={e.key} className={'sdq-rij edr-rij' + (open === e.key ? ' gekozen' : '') + ` edr-${e.severity === 'critical' ? 'critical' : e.severity === 'low' ? 'low' : 'medium'}` + (e.handled || e.suppressed ? ' rustig' : '')} onClick={() => setOpen(e.key)}>
                <input type="checkbox" checked={sel.includes(e.key)} onClick={(x) => x.stopPropagation()} onChange={(x) => setSel((s) => (x.target.checked ? [...s, e.key] : s.filter((k) => k !== e.key)))} />
                <div className="sdq-hoofd">
                  <div className="sdq-titel"><Chip k={KLEUR[e.severity]}>{ERNST[e.severity]}</Chip> {e.explain?.title || e.desc}</div>
                  <div className="sdq-meta">
                    <Wie e={e} />
                    <b>{e.customer || 'onbekende klant'}</b>{e.user && <span>{e.user}</span>}{(e.country || e.city) && <span>{[e.city, e.country].filter(Boolean).join(', ')}</span>}
                    <span>{e.timeText}</span><Chip k="mu">{e.platform === 'ksiem' ? 'Kaseya SIEM' : 'SaaS Alerts'}</Chip>
                    {e.handled && <Chip k="g" title={e.handled.note}>{UITKOMST_NL[e.handled.outcome] || 'afgehandeld'} · {e.handled.by}</Chip>}
                    {e.suppressed && <Chip k="mu" title={e.suppressed.reason}><BellOff size={11} /> onderdrukt{e.suppressed.until ? ` t/m ${e.suppressed.until}` : ''}</Chip>}
                  </div>
                  {e.explain?.title && e.desc !== e.explain.title && <div className="sdq-tekst" style={{ marginTop: 2 }}>{e.desc}</div>}
                </div>
              </div>))}
            {!lijst.length && <div className="hint" style={{ padding: 14 }}>{!alle.length && (d.error || d.errors?.length) ? 'De meldingen konden niet (allemaal) worden opgehaald; zie de melding hierboven. Klik op Vernieuwen om het opnieuw te proberen.'
              : stand === 'open' ? (alle.length ? 'Geen open meldingen in deze selectie.' : 'Geen meldingen in deze periode. Mooi zo.') : 'Geen meldingen in deze selectie.'}</div>}
          </div>
        </div>
        <div>{open ? <Detail key={open} sleutel={open} onKlaar={() => { setOpen(null); laad(true); }} naarSoc={naarSoc}
          afhandelen={(e) => afhandelen([e])} onderdrukken={(e) => onderdrukken([e])} />
          : <div className="hint" style={{ padding: 20 }}><ShieldAlert size={16} /> Kies een melding voor uitleg, wat je moet doen en de acties.</div>}</div>
      </div>
    </div>);
}

function Detail({ sleutel, onKlaar, naarSoc, afhandelen, onderdrukken }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('siem.melding', { key: sleutel }, { quiet: true }).then(setD).catch((x) => setD({ error: x.message })); }, [sleutel]);
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading text="Melding ophalen..." /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const e = d.event;
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b style={{ wordBreak: 'break-all' }}>{w}</b></div> : null);
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0 }}>{e.explain?.title || e.desc}</h3><Chip k={KLEUR[e.severity]}>{ERNST[e.severity]}</Chip></div>
      <div className="hint">{e.timeText} · {e.platform === 'ksiem' ? 'Kaseya SIEM' : 'SaaS Alerts'}{e.type ? ` · ${e.type}` : ''}</div>
      {e.soc ? <div className="siem-wie soc"><Headset size={16} /><div><b>De SOC onderzoekt dit</b><span>Er is een SOC-melding over: "{e.soc.title}" ({e.soc.status === 'open' ? 'open' : 'afgerond'}, {e.soc.time}). Volg de SOC-melding: daar staat wat de SOC vond en wat zij van ons vragen. <button type="button" className="linkknop" onClick={naarSoc}>Naar SOC-meldingen</button></span></div></div>
        : <div className="siem-wie zelf"><User size={16} /><div><b>Zelf afhandelen</b><span>{e.platform === 'saas' ? 'SaaS Alerts heeft geen SOC: niemand anders kijkt hiernaar. Beoordeel de melding en handel hem af.' : 'De SOC van Kaseya SIEM heeft hier geen onderzoek van gemaakt (de SOC kijkt alleen naar een deel van de meldingen). Beoordeel hem zelf en handel hem af.'}</span></div></div>}
      <div className="siem-uitleg">
        <div><label>Wat is dit?</label><p>{e.explain?.what}</p></div>
        <div><label>Wat doe je?</label><p>{e.explain?.todo}</p></div>
      </div>
      <div style={{ marginTop: 8 }}>
        {rij('Omschrijving', e.desc)}{rij('Details', e.extra)}{rij('Klant', e.customer)}{rij('Gebruiker', e.user)}{rij('IP-adres', e.ip)}
        {rij('Locatie', [e.city, e.country].filter(Boolean).join(', '))}{rij('Product', e.product)}
      </div>
      {e.handled && <Msg kind="ok">Afgehandeld door {e.handled.by} op {e.handled.at}: {UITKOMST_NL[e.handled.outcome]}{e.handled.note ? `. ${e.handled.note}` : ''}</Msg>}
      {e.suppressed && <Msg kind="info">Valt onder een onderdrukking{e.suppressed.until ? ` (t/m ${e.suppressed.until})` : ''}: {e.suppressed.reason}</Msg>}
      <div className="btns" style={{ marginTop: 8 }}>
        {e.user && e.tid && <Btn s icon={User} onClick={() => naarM365({ tid: e.tid, company: e.customer, view: 'users', zoek: { soort: 'user', q: e.user } })} title="Wachtwoord resetten, sessies intrekken, MFA bekijken">Gebruiker in Microsoft 365</Btn>}
        {e.companyId != null && <Btn s icon={Building2} {...naast('bedrijf', e.companyId)} onClick={() => openBedrijf(e.companyId)}>Bedrijf</Btn>}
        <Btn s icon={ExternalLink} onClick={() => openUrl(d.portal)}>Openen in het portaal</Btn>
      </div>
      <div className="edr-blok">
        <b><Ticket size={15} style={{ verticalAlign: -2 }} /> Autotask-tickets van deze klant die erbij passen</b>
        {d.tickets.length ? d.tickets.map((t) => (
          <div key={t.id} className="db-regel" role="button" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)}>
            <span className="m"><b>{t.title}</b><small>{[t.number, t.status, t.created].filter(Boolean).join(' · ')}</small></span></div>))
          : <div className="hint" style={{ margin: '4px 0' }}>{e.companyId == null ? 'Deze klant is (nog) niet aan een Autotask-bedrijf gekoppeld (Fortify en Secure Score > Koppelen).' : 'Geen open ticket gevonden dat bij deze melding past.'}</div>}
      </div>
      <div className="btns" style={{ marginTop: 12 }}>
        {e.handled ? <Btn v="p" icon={RotateCcw} onClick={async () => { if (await act('siem.afhandelen', { keys: [e.key], undo: true }, { msg: 'Terugzetten...' })) onKlaar(); }}>Weer openzetten</Btn>
          : <><Btn v="p" icon={CheckCircle2} onClick={() => afhandelen({ ...e, tickets: d.tickets })}>Afhandelen</Btn>
            {!e.suppressed && <Btn icon={BellOff} onClick={() => onderdrukken({ ...e, tickets: d.tickets })} title="Steeds terugkerende melding (bijv. iemand op vakantie): tijdelijk onderdrukken">Onderdrukken (ruis)</Btn>}</>}
      </div>
    </div>);
}

function Afhandelen({ items, close, soc = false }) {
  const tickets = items[0]?.tickets || [];
  const [uitkomst, setUitkomst] = useState(soc ? 'soc' : 'legitiem');
  const [note, setNote] = useState('');
  const [ticket, setTicket] = useState(tickets[0]?.id || '');
  const [sluit, setSluit] = useState([]);
  const [min, setMin] = useState(15);
  const keuzes = soc ? [['soc', 'Afgehandeld zoals de SOC vroeg', 'De SOC-melding is gelezen en de gevraagde acties zijn gedaan (of er was geen actie nodig).'], ...UITKOMST.filter(([k]) => k !== 'ruis')] : UITKOMST;
  const moetTekst = ['opgelost', 'fout', 'soc'].includes(uitkomst) || sluit.length > 0;
  return (
    <>
      <h3><CheckCircle2 size={18} style={{ verticalAlign: -3 }} /> {items.length === 1 ? (soc ? 'SOC-melding afhandelen' : 'Melding afhandelen') : `${items.length} meldingen afhandelen`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Het portaal kent geen 'afgehandeld' via de API: de app legt vast wie het beoordeelde, wat de uitkomst is en wat er gedaan is, en zet dat op het ticket. Rond het Autotask-ticket af als de melding er een heeft.</div>
      <label className="f">Uitkomst</label>
      <div className="siem-keuze">{keuzes.map(([k, l, uitleg]) => (
        <button key={k} type="button" className={uitkomst === k ? 'on' : ''} onClick={() => setUitkomst(k)}><b>{l}</b><span>{uitleg}</span></button>))}</div>
      <label className="f">Wat heb je gecontroleerd of gedaan?{moetTekst ? ' (verplicht)' : ''}</label>
      <><textarea rows={3} autoFocus value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. Gebruiker gebeld: zit op vakantie in Spanje t/m 21-12. Of: wachtwoord gereset, sessies ingetrokken, doorstuurregel verwijderd." /><Schrijfhulp tekst={note} soort={'notitie'} titel={''} onVervang={setNote} /></>
      {tickets.length > 0 && <>
        <label className="f">Notitie op ticket</label>
        <select value={ticket} onChange={(e) => setTicket(e.target.value)}><option value="">Geen notitie</option>{tickets.map((t) => <option key={t.id} value={t.id}>{t.number} {t.title}</option>)}</select>
        <label className="f">Tickets ook afronden (Complete, oplossing = de tekst hierboven, tijd op jouw naam)</label>
        {tickets.map((t) => <Check key={t.id} checked={sluit.includes(t.id)} onChange={(v) => setSluit((s) => (v ? [...s, t.id] : s.filter((x) => x !== t.id)))}>{`${t.number} ${t.title}${t.status ? ` (${t.status})` : ''}`}</Check>)}
        {sluit.length > 0 && <div className="btns" style={{ alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Tijd per ticket</span>
          <select value={min} onChange={(e) => setMin(+e.target.value)} style={{ width: 'auto' }}>{[15, 30, 45, 60, 90, 120].map((m) => <option key={m} value={m}>{m} min</option>)}</select></div>}
      </>}
      {uitkomst === 'ruis' && <Msg kind="info">Komt hij steeds terug? Gebruik daarna ook <b>Onderdrukken</b>, anders blijft hij terugkomen.</Msg>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={moetTekst && note.trim().length < 5} onClick={() => close({ outcome: uitkomst, note: note.trim(), ticketId: ticket || null, closeTickets: sluit, minutes: min, kind: soc ? 'soc' : 'ev' })}>Afhandelen</button></div>
    </>);
}

// ---------------------------------------------------------------- onderdrukken (ruis)
function Onderdrukken({ e, keys, close }) {
  const [v, setV] = useState({ scope: e.user ? 'user' : 'org', type: e.type || '', useCountry: !!e.country, useCity: false, useIp: false, from: plus(0), until: plus(14), reason: '', ticket: '' });
  const [klaar, setKlaar] = useState(null);
  const tickets = e.tickets || [];
  const zet = (k, w) => setV((o) => ({ ...o, [k]: w }));
  const opslaan = async () => {
    const t = tickets.find((x) => String(x.id) === String(v.ticket));
    const r = await act('siem.onderdruk', { platform: e.platform, customerId: e.customerId, customer: e.customer, user: v.scope === 'user' ? e.user : '', type: v.type, desc: e.desc,
      country: v.useCountry ? e.country : '', city: v.useCity ? e.city : '', ip: v.useIp ? e.ip : '', from: v.from, until: v.until, reason: v.reason,
      ticketId: t?.id || null, ticketNumber: t?.number || '', keys }, { msg: 'Onderdrukking vastleggen...' });
    if (r) { setKlaar(r); if (r.noteError) toast(`Vastgelegd, maar de notitie op het ticket is niet gelukt: ${r.noteError}`, 'o'); }
  };
  if (klaar) return <><h3><BellOff size={18} style={{ verticalAlign: -3 }} /> Nu nog in het portaal</h3><Stappen r={klaar.rule} steps={klaar.steps} portal={klaar.portal} />
    <div className="foot"><button className="btn" onClick={() => close(true)}>Later</button>
      <button className="btn p" onClick={async () => { if (await act('siem.onderdruk.wijzig', { id: klaar.rule.id, portalDone: true }, { msg: 'Vastleggen...' })) { toast('Onderdrukking staat ook in het portaal.', 'g'); close(true); } }}>In portaal gedaan</button></div></>;
  return (
    <>
      <h3><BellOff size={18} style={{ verticalAlign: -3 }} /> Onderdrukken (ruis)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor meldingen die steeds terugkomen en terecht zijn, zoals iemand op vakantie in het buitenland. Onderdrukte meldingen maken in het portaal geen melding, geen PSA-ticket en geen e-mail meer, en tellen niet mee voor de 'buiten goedgekeurde locatie'-regels. Gebruik altijd een einddatum: daarna komen meldingen weer gewoon binnen.</div>
      <div className="mk-rij"><span>Melding</span><b>{e.explain?.title || e.desc}</b></div>
      <div className="mk-rij"><span>Klant</span><b>{e.customer}</b></div>
      <label className="f">Voor wie</label>
      <div className="btns">
        {e.user && <Kies on={v.scope === 'user'} onClick={() => zet('scope', 'user')}>Alleen {e.user}</Kies>}
        <Kies on={v.scope === 'org'} onClick={() => zet('scope', 'org')}>Iedereen bij {e.customer || 'deze klant'}</Kies>
      </div>
      <label className="f">Alleen als (hoe nauwer, hoe veiliger)</label>
      {e.country && <Check checked={v.useCountry} onChange={(x) => zet('useCountry', x)}>Land is {e.country}</Check>}
      {e.city && <Check checked={v.useCity} onChange={(x) => zet('useCity', x)}>Stad is {e.city}</Check>}
      {e.ip && <Check checked={v.useIp} onChange={(x) => zet('useIp', x)}>IP-adres is {e.ip}</Check>}
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Van</label><input type="date" value={v.from} onChange={(x) => zet('from', x.target.value)} /></div>
        <div><label className="f">Tot en met</label><input type="date" value={v.until} onChange={(x) => zet('until', x.target.value)} /></div>
        <div className="btns" style={{ alignSelf: 'flex-end' }}>{[7, 14, 21, 30].map((n) => <Btn key={n} s onClick={() => zet('until', plus(n))}>{n} dagen</Btn>)}</div>
      </div>
      {!v.until && <Msg kind="warn">Zonder einddatum blijft de onderdrukking altijd gelden. Gebruik dat alleen voor iets dat echt nooit een risico is.</Msg>}
      <label className="f">Reden (verplicht; komt in het portaal, de app en op het ticket)</label>
      <input value={v.reason} style={{ width: '100%' }} onChange={(x) => zet('reason', x.target.value)} placeholder="Bijv. Op vakantie in Spanje t/m 21-12, bevestigd door de gebruiker" />
      {tickets.length > 0 && <><label className="f">Ticket</label>
        <select value={v.ticket} onChange={(x) => zet('ticket', x.target.value)}><option value="">Geen ticket</option>{tickets.map((t) => <option key={t.id} value={t.id}>{t.number} {t.title}</option>)}</select></>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={v.reason.trim().length < 5} onClick={opslaan}>Vastleggen en stappen tonen</button></div>
    </>);
}

// Meerdere meldingen tegelijk onderdrukken, ook over klanten heen: per klant (en per gebruiker / soort melding als je dat kiest)
// één onderdrukking met dezelfde reden en periode. De stappen voor het portaal komen per onderdrukking in het register.
function BulkOnderdrukken({ items, close }) {
  const [v, setV] = useState({ perUser: true, perType: true, from: plus(0), until: plus(14), reason: '' });
  const [bezig, setBezig] = useState(false);
  const [klaar, setKlaar] = useState(null);
  const zet = (k, w) => setV((o) => ({ ...o, [k]: w }));
  const groepen = Object.values(items.reduce((g, e) => {
    const k = [e.platform, e.customerId, v.perUser ? e.user || '' : '', v.perType ? e.type || '' : ''].join('|');
    (g[k] = g[k] || { e, keys: [], n: 0 }).keys.push(e.key);
    g[k].n += 1;
    return g;
  }, {}));
  const opslaan = async () => {
    setBezig(true);
    const uit = [];
    for (const g of groepen) {
      const e = g.e;
      // eslint-disable-next-line no-await-in-loop
      const x = await api('siem.onderdruk', { platform: e.platform, customerId: e.customerId, customer: e.customer, user: v.perUser ? e.user : '', type: v.perType ? e.type : '',
        desc: v.perType ? e.desc : '', from: v.from, until: v.until, reason: v.reason, keys: g.keys }, { msg: `Onderdrukken (${uit.length + 1}/${groepen.length})...`, quiet: true })
        .then((r) => ({ r })).catch((f) => ({ fout: f.message || String(f) }));
      uit.push({ g, ...x });
    }
    setBezig(false);
    setKlaar(uit);
  };
  if (klaar) {
    const ok = klaar.filter((x) => x.r);
    return (
      <>
        <h3><BellOff size={18} style={{ verticalAlign: -3 }} /> {ok.length} onderdrukking{ok.length === 1 ? '' : 'en'} vastgelegd</h3>
        <div className="hint" style={{ marginTop: 0 }}>De app toont deze meldingen nu als onderdrukt{v.until ? ` tot en met ${v.until}` : ''}. Het platform heeft geen API voor onderdrukkingsregels: zet ze ook in het portaal. De stappen per onderdrukking staan in het register onder <b>Onderdrukt (ruis)</b>.</div>
        {ok.length < klaar.length && <Msg kind="warn">{klaar.length - ok.length} onderdrukking{klaar.length - ok.length === 1 ? ' is' : 'en zijn'} niet vastgelegd; die meldingen staan nog open. De reden staat erbij.</Msg>}
        <div className="imp-lijst">{klaar.map(({ g, r, fout }) => (
          <div key={g.keys[0]} className="imp-rij"><div className="imp-kop">
            <Chip k={r ? 'g' : 'r'}>{r ? 'vastgelegd' : 'mislukt'}</Chip><b>{g.e.customer || 'onbekende klant'}</b>
            <span className="hint" style={{ margin: 0 }}>{[v.perUser && g.e.user, v.perType && (g.e.explain?.title || g.e.desc)].filter(Boolean).join(' · ') || 'hele organisatie'} · {g.n} melding{g.n === 1 ? '' : 'en'}</span>
            {r?.portal && <Btn s icon={ExternalLink} style={{ marginLeft: 'auto' }} onClick={() => openUrl(r.portal)}>Portaal</Btn>}</div>
            {fout && <div className="hint" style={{ margin: '4px 0 0', color: 'var(--rd)' }}>{fout}</div>}</div>))}</div>
        <div className="foot"><button className="btn p" onClick={() => close(true)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3><BellOff size={18} style={{ verticalAlign: -3 }} /> {items.length} meldingen onderdrukken</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor terechte meldingen die steeds terugkomen. De app maakt per klant een onderdrukking met dezelfde reden en periode{v.perUser ? ', per gebruiker' : ''}{v.perType ? ', per soort melding' : ''}: <b>{groepen.length} onderdrukking{groepen.length === 1 ? '' : 'en'}</b>.</div>
      <label className="f">Hoe nauw (hoe nauwer, hoe veiliger)</label>
      <Check checked={v.perUser} onChange={(x) => zet('perUser', x)}>Alleen de gebruikers van deze meldingen (anders iedereen bij die klant)</Check>
      <Check checked={v.perType} onChange={(x) => zet('perType', x)}>Alleen dit soort melding (anders alle meldingen)</Check>
      <div className="siem-bulkgroepen">{groepen.slice(0, 12).map((g) => (
        <div key={g.keys[0]}><b>{g.e.customer || 'onbekende klant'}</b><span>{[v.perUser && g.e.user, v.perType && (g.e.explain?.title || g.e.desc)].filter(Boolean).join(' · ') || 'hele organisatie'}</span><Chip k="mu">{g.n}</Chip></div>))}
        {groepen.length > 12 && <div className="hint">en nog {groepen.length - 12}...</div>}</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Van</label><input type="date" value={v.from} onChange={(x) => zet('from', x.target.value)} /></div>
        <div><label className="f">Tot en met</label><input type="date" value={v.until} onChange={(x) => zet('until', x.target.value)} /></div>
        <div className="btns" style={{ alignSelf: 'flex-end' }}>{[7, 14, 21, 30].map((n) => <Btn key={n} s onClick={() => zet('until', plus(n))}>{n} dagen</Btn>)}</div>
      </div>
      {!v.until && <Msg kind="warn">Zonder einddatum blijven deze onderdrukkingen altijd gelden.</Msg>}
      <label className="f">Reden (verplicht; komt in het portaal, de app en het register)</label>
      <input value={v.reason} style={{ width: '100%' }} onChange={(x) => zet('reason', x.target.value)} placeholder="Bijv. Bekende melding van de nieuwe scanner, bevestigd met de klant" />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={bezig || v.reason.trim().length < 5} onClick={opslaan}>{bezig ? 'Bezig...' : `${groepen.length} onderdrukking${groepen.length === 1 ? '' : 'en'} vastleggen`}</button></div>
    </>);
}

// ---------------------------------------------------------------- analyse
function SiemAnalyse({ kop, naar }) {
  const [d, setD] = useState(null);
  const [dagen, setDagen] = useState(14);
  useEffect(() => {
    setD(null);
    api('siem.meldingen', { days: dagen, low: true }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, events: [] }));
  }, [dagen]);
  const platNaam = (p) => (d?.platforms?.[p]?.name) || (p === 'ksiem' ? 'Kaseya SIEM' : 'SaaS Alerts');
  const velden = [
    { k: 'klant', l: 'Klant', get: (e) => e.customer, uniek: 'klanten', inTabel: true },
    { k: 'gebruiker', l: 'Gebruiker', get: (e) => e.user, uniek: 'gebruikers', inTabel: true },
    { k: 'soort', l: 'Soort melding', get: (e) => e.explain?.title || e.desc },
    { k: 'land', l: 'Land', get: (e) => e.country, inTabel: true },
    { k: 'ip', l: 'IP-adres', get: (e) => e.ip },
    { k: 'bron', l: 'Platform', get: (e) => platNaam(e.platform) },
    { k: 'stand', l: 'Stand', get: (e) => (e.handled ? 'Afgehandeld' : e.suppressed ? 'Onderdrukt' : e.soc ? 'SOC onderzoekt' : 'Open') },
  ];
  return (
    <div className="klanten breed">
      <Kop titel="Analyse" sub="Alle meldingen (ook laag) in de gekozen periode. Klik in een lijst om te filteren; klik een melding om hem te openen."
        rechts={<select value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }}>{[1, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n === 1 ? 'Laatste 24 uur' : `Laatste ${n} dagen`}</option>)}</select>} />
      {kop}
      {!d ? <Loading text="Meldingen ophalen..." /> : <>
        {(d.errors || []).map((f) => <Msg key={f} kind="warn">{f}</Msg>)}
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <Analyse items={d.events || []} velden={velden} ernsten={[['critical', 'Kritiek', 'rd', 'r'], ['medium', 'Middel', 'or', 'o'], ['low', 'Laag', 'mu2', 'mu']]}
          titel={dagen === 1 ? 'laatste 24 uur' : `laatste ${dagen} dagen`} naamVan={(e) => e.explain?.title || e.desc} onOpen={naar} csvNaam={`siem-analyse-${dagen}d.csv`} />
      </>}
    </div>);
}

function Stappen({ r, steps, portal }) {
  return (
    <>
      <div className="hint" style={{ marginTop: 0 }}>Vastgelegd in de app: de lijst toont deze meldingen nu als onderdrukt{r.until ? ` tot en met ${r.until}` : ''}. Het platform heeft geen API voor onderdrukkingsregels, dus maak hem ook in het portaal aan:</div>
      <ol className="siem-stappen">{steps.map((s) => <li key={s}>{s}</li>)}</ol>
      <div className="btns">
        <Btn s v="p" icon={ExternalLink} onClick={() => openUrl(portal)}>Portaal openen</Btn>
        <Btn s icon={ClipboardCopy} onClick={() => navigator.clipboard.writeText(steps.map((s, i) => `${i + 1}. ${s}`).join('\n')).then(() => toast('Stappen gekopieerd.', 'g'))}>Stappen kopiëren</Btn>
      </div>
    </>);
}

function Onderdrukt({ kop }) {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(null);
  const [f, setF] = useState('alle');
  const [q, setQ] = useState('');
  const laad = () => api('siem.onderdruk.lijst', { fresh: true }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, rules: [] }));
  useEffect(() => { laad(); }, []);
  if (!d) return <div className="klanten breed"><Loading /></div>;
  const FN = { alle: () => true, actief: (r) => r.active && !r.expired, portaal: (r) => !r.portalDone && !r.expired, gepland: (r) => !r.active && !r.expired, verlopen: (r) => r.expired };
  const tel = (k) => d.rules.filter(FN[k]).length;
  const zk = q.trim().toLowerCase();
  const lijst = d.rules.filter(FN[f]).filter((r) => !zk || `${r.customer} ${r.user} ${r.desc} ${r.type} ${r.reason} ${r.by}`.toLowerCase().includes(zk));
  const wijzig = async (r, x, msg) => { if (await act('siem.onderdruk.wijzig', { id: r.id, ...x }, { msg })) laad(); };
  return (
    <div className="klanten breed">
      <Kop titel="Onderdrukt (ruis)" sub="Register van alle onderdrukkingen: wie, waarom, tot wanneer en of hij ook in het portaal staat." />
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <KpiRij>
        <Kpi icon={BellOff} n={tel('alle')} l="Onderdrukkingen" s="in het register" k="b" on={f === 'alle'} onClick={() => setF('alle')} />
        <Kpi icon={CheckCircle2} n={tel('actief')} l="Actief" s="meldingen worden onderdrukt" k="g" on={f === 'actief'} onClick={() => setF(f === 'actief' ? 'alle' : 'actief')} />
        <Kpi icon={ExternalLink} n={tel('portaal')} l="Nog in het portaal zetten" s="anders komen meldingen en tickets nog binnen" k={tel('portaal') ? 'o' : 'g'} on={f === 'portaal'} onClick={() => setF(f === 'portaal' ? 'alle' : 'portaal')} />
        <Kpi icon={RotateCcw} n={tel('gepland')} l="Gepland" s="begint later" k="p" on={f === 'gepland'} onClick={() => setF(f === 'gepland' ? 'alle' : 'gepland')} />
        <Kpi icon={BellOff} n={tel('verlopen')} l="Verlopen" s="geldt niet meer" k="n" on={f === 'verlopen'} onClick={() => setF(f === 'verlopen' ? 'alle' : 'verlopen')} />
      </KpiRij>
      <div className="cd-balk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant, gebruiker, melding, reden..." /></div>
        <span className="hint" style={{ margin: 0, flex: 1 }}>Onderdrukken doe je vanuit een melding (knop Onderdrukken). Klik een regel open voor de stappen in het portaal en om de einddatum te wijzigen.</span>
      </div>
      <div className="cd-lijst">
        {!lijst.length && <div className="rk-leeg"><BellOff size={34} /><b>{d.rules.length ? 'Geen onderdrukkingen in deze selectie' : 'Nog geen onderdrukkingen'}</b>
          <span>{d.rules.length ? 'Kies een andere tegel of wis het zoeken.' : 'Komt een terechte melding steeds terug? Onderdruk hem vanuit de melding.'}</span></div>}
        {lijst.map((r) => {
          const st = r.expired ? 'x' : !r.portalDone ? 'warn' : r.active ? 'ok' : 'b';
          return (
            <div key={r.id} className={`cd-kaart bk-kaart b-${st}${open === r.id ? ' open' : ''}${r.expired ? ' sm-verlopen' : ''}`}>
              <div className="cd-rij" onClick={() => setOpen(open === r.id ? null : r.id)}>
                <Avatar t={r.customer} />
                <span className="cd-naam"><b>{r.desc || r.type || 'alle meldingen'}</b>
                  <small>{r.customer} · {r.user || 'hele organisatie'} · {r.platform === 'ksiem' ? 'Kaseya SIEM' : 'SaaS Alerts'}{[r.country, r.city, r.ip].filter(Boolean).length ? ` · alleen ${[r.country, r.city, r.ip].filter(Boolean).join(', ')}` : ''}</small></span>
                <span className="sm-reden"><small>Reden</small>{r.reason || '-'}<em>{r.by} · {r.at}{r.ticketNumber ? ` · ${r.ticketNumber}` : ''}</em></span>
                <span className="bk-controle"><b>{r.from} t/m {r.until || 'onbepaald'}</b><small>{r.expired ? 'verlopen' : r.active ? 'actief' : 'gepland'}</small></span>
                <span className="bk-acties" onClick={(e) => e.stopPropagation()}>
                  {r.portalDone ? <span className="bk-gedaan"><CheckCircle2 size={15} />in portaal</span>
                    : <Btn s onClick={() => wijzig(r, { portalDone: true }, 'Vastleggen...')} title="In het portaal gezet (Events > Suppression Rules)">In portaal gedaan</Btn>}
                  <Btn s icon={Trash2} title="Uit het register halen" onClick={async () => { if (await ask(`Onderdrukking voor ${r.user || r.customer} uit het register halen?\n\nHaal hem ook weg in het portaal (Events > Suppression Rules > prullenbak), anders blijven de meldingen daar onderdrukt.`, 'Weghalen', true)) wijzig(r, { remove: true }, 'Weghalen...'); }} />
                </span>
                {open === r.id ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
              </div>
              {open === r.id && <div className="cd-detail"><Stappen r={r} steps={r.steps} portal={r.steps[0]?.replace(/^Open (\S+) .*/, '$1')} />
                <div className="row" style={{ gap: 8, alignItems: 'flex-end', marginTop: 8 }}>
                  <div><label className="f">Einddatum wijzigen</label><input type="date" defaultValue={r.until} id={`tot-${r.id}`} /></div>
                  <Btn s onClick={() => wijzig(r, { until: document.getElementById(`tot-${r.id}`).value }, 'Einddatum wijzigen...')}>Opslaan</Btn>
                  <span className="hint" style={{ margin: 0 }}>Wijzig hem ook in het portaal (Suppression Rules &gt; potlood).</span></div></div>}
            </div>);
        })}
      </div>
      <div style={{ marginTop: 16 }}><SocRegels /></div>
    </div>);
}

// ---------------------------------------------------------------- SOC-meldingen (alleen Kaseya SIEM)
function Soc({ kop, st }) {
  const [d, setD] = useState(null);
  const [status, setStatus] = useState('open');
  const [open, setOpen] = useState(null);
  const laad = (fresh) => api('siem.soc', { status, fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, incidents: [] }));
  useEffect(() => { setD(null); laad(false); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  const heeftSoc = Object.values(st.platforms || {}).some((p) => p.soc);
  return (
    <div className="klanten breed">
      <Kop titel="SOC-meldingen" sub="Wat de SOC (Security Operations Center) van Kaseya SIEM heeft onderzocht, met hun bevindingen en wat ze van ons vragen."
        rechts={<div className="btns"><Kies on={status === 'open'} onClick={() => setStatus('open')}>Open</Kies><Kies on={status === 'resolved'} onClick={() => setStatus('resolved')}>Afgerond (30 dagen)</Kies>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></div>} />
      {kop}
      <Msg kind="info">De SOC kijkt alleen naar een deel van de meldingen van Kaseya SIEM (de regels die de SOC bewaakt). Al het andere, en alles van SaaS Alerts (geen SOC), handelen we zelf af onder Meldingen. Bij een SOC-melding: lees wat de SOC vond, doe wat ze vragen (bijv. wachtwoord resetten) en handel hem hier af; het ticket dat de SOC in Autotask aanmaakte rond je af.</Msg>
      {!heeftSoc ? <Msg kind="warn">De SOC is nog niet gekoppeld. De app-beheerder vult de RocketCyber API-sleutel in onder Instellingen &gt; Kaseya SIEM en SaaS Alerts.</Msg>
        : !d ? <Loading text="SOC-meldingen ophalen..." /> : <>
          {(d.errors || []).map((f) => <Msg key={f} kind="warn">{f}</Msg>)}
          {d.error && <Msg kind="warn">{d.error}</Msg>}
          <div className="sd-twee">
            <div className="sdq-lijst">
              {d.incidents.map((i) => (
                <div key={i.key} className={'sdq-rij edr-rij edr-critical' + (open === i.key ? ' gekozen' : '')} onClick={() => setOpen(i.key)}>
                  <div className="sdq-hoofd">
                    <div className="sdq-titel"><Chip k={i.status === 'open' ? 'r' : 'g'}>{i.status === 'open' ? 'open' : 'afgerond'}</Chip> {i.title}</div>
                    <div className="sdq-meta"><b>{i.customer || 'onbekende klant'}</b><span>{i.timeText}</span>{i.events ? <span>{i.events} gebeurtenissen</span> : null}
                      {i.handled ? <Chip k="g">afgehandeld door {i.handled.by}</Chip> : i.status === 'open' && <Chip k="o">actie van ons nodig?</Chip>}</div>
                  </div>
                </div>))}
              {!d.incidents.length && <div className="hint" style={{ padding: 14 }}>{status === 'open' ? 'Geen open SOC-meldingen.' : 'Geen afgeronde SOC-meldingen in de laatste 30 dagen.'}</div>}
            </div>
            <div>{open ? <SocDetail key={open} sleutel={open} onKlaar={() => { setOpen(null); laad(true); }} /> : <div className="hint" style={{ padding: 20 }}><Headset size={16} /> Kies een SOC-melding.</div>}</div>
          </div></>}
      {heeftSoc && <div style={{ marginTop: 16 }}><SocAgents /></div>}
    </div>);
}

function SocDetail({ sleutel, onKlaar }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('siem.soc.detail', { key: sleutel }, { quiet: true }).then(setD).catch((x) => setD({ error: x.message })); }, [sleutel]);
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const i = d.incident;
  const afhandelen = async () => {
    const r = await openModal((close) => <Afhandelen items={[{ ...i, tickets: d.tickets }]} soc close={close} />, { wide: true });
    if (!r) return;
    const x = await act('siem.afhandelen', { keys: [i.key], labels: [`${i.timeText} ${i.customer} - SOC: ${i.title}`], ...r, kind: 'soc' }, { msg: 'Afhandelen...' });
    if (x) {   // oranje als de notitie of het afronden van het ticket niet lukte (de SOC-melding zelf is wel afgehandeld)
      const t = x.tickets || {};
      const mis = [t.noteError && `notitie op het ticket: ${t.noteError}`, ...(t.errors || [])].filter(Boolean);
      toast(`SOC-melding afgehandeld${t.ok ? `, ${t.ok} ticket(s) afgerond` : ''}.${mis.length ? ` Niet gelukt: ${mis.join('; ')}` : ''}`, mis.length ? 'o' : 'g');
      onKlaar();
    }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0 }}>{i.title}</h3><Chip k={i.status === 'open' ? 'r' : 'g'}>{i.status === 'open' ? 'open' : 'afgerond'}</Chip></div>
      <div className="hint">{i.customer} · {i.timeText}{i.resolvedText ? ` · afgerond ${i.resolvedText}` : ''}</div>
      {i.description && <><label className="f">Wat de SOC vond</label><div className="sdq-tekst" style={{ whiteSpace: 'pre-wrap' }}>{i.description}</div></>}
      {i.remediation && <><label className="f">Wat de SOC van ons vraagt</label><div className="sdq-tekst siem-actie" style={{ whiteSpace: 'pre-wrap' }}>{i.remediation}</div></>}
      {i.handled && <Msg kind="ok">Afgehandeld door {i.handled.by} op {i.handled.at}{i.handled.note ? `: ${i.handled.note}` : ''}</Msg>}
      <div className="edr-blok">
        <b><Ticket size={15} style={{ verticalAlign: -2 }} /> Autotask-tickets van deze klant die erbij passen</b>
        {d.tickets.length ? d.tickets.map((t) => (
          <div key={t.id} className="db-regel" role="button" onClick={() => openTicket(t.id)}><span className="m"><b>{t.title}</b><small>{[t.number, t.status, t.created].filter(Boolean).join(' · ')}</small></span></div>))
          : <div className="hint" style={{ margin: '4px 0' }}>Geen passend open ticket gevonden.</div>}
      </div>
      <div className="btns" style={{ marginTop: 12 }}>
        {i.handled ? <Btn icon={RotateCcw} onClick={async () => { if (await act('siem.afhandelen', { keys: [i.key], undo: true, kind: 'soc' }, { msg: 'Terugzetten...' })) onKlaar(); }}>Weer openzetten</Btn>
          : <Btn v="p" icon={CheckCircle2} onClick={afhandelen}>Afhandelen</Btn>}
        <Btn icon={ExternalLink} onClick={() => openUrl(d.portal)}>Openen in Kaseya SIEM</Btn>
      </div>
    </div>);
}

// ---------------------------------------------------------------- Fortify en Secure Score
function Fortify({ kop, st }) {
  const [d, setD] = useState(null);
  const [tenants, setTenants] = useState([]);
  const laad = (fresh) => Promise.all([api('siem.fortify.overzicht', {}, { quiet: true }), fresh ? api('siem.klanten', { fresh: true, withTenants: true }, { quiet: true }) : api('siem.klanten', { withTenants: true }, { quiet: true })])
    .then(([o, k]) => { setD(o); setTenants(k.tenants || []); }).catch((e) => setD({ error: e.message, customers: [] }));
  const [ff, setFf] = useState('alle');
  const [fq, setFq] = useState('');
  useEffect(() => { laad(false); }, []);
  if (!d) return <div className="klanten breed"><Loading text="Klanten met Fortify ophalen..." /></div>;
  const FFN = { alle: () => true, gekoppeld: (x) => !!x.tid, los: (x) => !x.tid, gebruikt: (x) => (x.applied || 0) + (x.dismissed || 0) > 0 };
  const ftel = (k) => d.customers.filter(FFN[k]).length;
  const flijst = d.customers.filter(FFN[ff]).filter((x) => !fq.trim() || `${x.name} ${x.tenant || ''}`.toLowerCase().includes(fq.trim().toLowerCase()));
  const koppel = async (x) => {
    const r = await openModal((close) => <Koppelen x={x} tenants={tenants} close={close} />, { wide: true });
    if (r && await act('siem.koppel', { platform: x.platform, customerId: x.id, name: x.name, ...r }, { msg: 'Koppelen...' })) laad(true);
  };
  return (
    <div className="klanten breed">
      <Kop titel="Fortify en Secure Score" sub="Fortify zet de Microsoft Secure Score-aanbevelingen automatisch door in de Microsoft 365-omgeving van klanten met Kaseya SIEM of SaaS Alerts."
        rechts={<div className="btns">{Object.entries(d.portals || {}).map(([p, u]) => <Btn key={p} s icon={ExternalLink} onClick={() => openUrl(u)}>Fortify ({p === 'ksiem' ? 'Kaseya SIEM' : 'SaaS Alerts'})</Btn>)}
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></div>} />
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {(d.errors || []).map((f) => <Msg key={f} kind="warn">{f}</Msg>)}
      <KpiRij>
        <Kpi icon={Building2} n={d.customers.length} l="Klanten" s="in Kaseya SIEM en SaaS Alerts" k="b" on={ff === 'alle'} onClick={() => setFf('alle')} />
        <Kpi icon={Link2} n={ftel('gekoppeld')} l="Gekoppeld aan Microsoft 365" s="Secure Score met Fortify-acties" k="g" on={ff === 'gekoppeld'} onClick={() => setFf(ff === 'gekoppeld' ? 'alle' : 'gekoppeld')} />
        <Kpi icon={Link2} n={ftel('los')} l="Niet gekoppeld" s="koppel aan de Microsoft 365-klant" k={ftel('los') ? 'o' : 'g'} on={ff === 'los'} onClick={() => setFf(ff === 'los' ? 'alle' : 'los')} />
        <Kpi icon={ShieldCheck} n={d.customers.reduce((a, x) => a + (x.applied || 0), 0)} l="Toegepast via Fortify" s={`${ftel('gebruikt')} klant(en) · ${d.customers.reduce((a, x) => a + (x.dismissed || 0), 0)} genegeerd`} k="c" on={ff === 'gebruikt'} onClick={() => setFf(ff === 'gebruikt' ? 'alle' : 'gebruikt')} />
      </KpiRij>
      <FortifyUitleg kort />
      <div className="cd-balk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={fq} onChange={(e) => setFq(e.target.value)} placeholder="Zoek klant..." /></div>
        <span className="hint" style={{ margin: '0 0 0 auto' }}>{flijst.length} klant(en)</span>
      </div>
      <div className="cd-lijst">
        {!flijst.length && <div className="rk-leeg"><ShieldCheck size={34} /><b>Geen klanten in deze selectie</b><span>{d.customers.length ? 'Kies een andere tegel of wis het zoeken.' : d.error || d.errors?.length ? 'De klanten konden niet worden opgehaald; zie de melding hierboven. Klik op Vernieuwen om het opnieuw te proberen.' : 'Geen klanten gevonden in de gekoppelde platforms.'}</span></div>}
        {flijst.map((x) => (
          <div key={`${x.platform}:${x.id}`} className={`cd-kaart bk-kaart b-${x.tid ? 'ok' : 'warn'}`}>
            <div className="cd-rij">
              <Avatar t={x.name} />
              <span className="cd-naam"><b>{x.name}</b><small>{x.platformName}{x.companyId != null ? ' · ' : ''}{x.companyId != null && <button type="button" className="linkknop" onClick={() => openBedrijf(x.companyId)}>bedrijf in Autotask</button>}</small></span>
              <span className="bk-controle">{x.tid ? <><b>{x.tenant || 'gekoppeld'}</b><small>Microsoft 365{x.manual ? ' · handmatig gekoppeld' : ''}</small></> : <><b className="bk-uitkomst k-o">Niet gekoppeld</b><small>Microsoft 365-klant onbekend</small></>}</span>
              <span className="sm-fortify">{x.applied || x.dismissed ? <><b>{x.applied || 0}</b><small>toegepast{x.dismissed ? ` · ${x.dismissed} genegeerd` : ''}{x.last ? ` · ${x.last}` : ''}</small></> : <small>nog niets via Fortify</small>}</span>
              <span className="bk-acties">
                {x.tid && <Btn s icon={ShieldCheck} onClick={() => naarM365({ tid: x.tid, company: x.tenant || x.name, view: 'securescore' })} title="Secure Score van deze klant met de Fortify-acties">Secure Score</Btn>}
                <Btn s icon={ExternalLink} onClick={() => openUrl(x.actionsUrl)}>Fortify</Btn>
                {(st.directie || st.admin) && <Btn s icon={Link2} onClick={() => koppel(x)}>{x.tid ? 'Koppeling' : 'Koppelen'}</Btn>}
              </span>
            </div>
          </div>))}
      </div>
    </div>);
}

function Koppelen({ x, tenants, close }) {
  const [tid, setTid] = useState(x.tid || '');
  const [q, setQ] = useState('');
  const lijst = tenants.filter((t) => !q || `${t.name} ${t.domain}`.toLowerCase().includes(q.toLowerCase())).slice(0, 200);
  return (
    <>
      <h3><Link2 size={18} style={{ verticalAlign: -3 }} /> {x.name} koppelen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Welke Microsoft 365-klant is dit? Daarmee toont Secure Score bij die klant de Fortify-acties, en worden meldingen aan de juiste klant en het Autotask-bedrijf gekoppeld (via de bestaande klantkoppeling). Meestal vindt de app dit zelf op naam of domein.</div>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek Microsoft 365-klant..." />
      <div className="sdq-lijst" style={{ maxHeight: 320, marginTop: 8 }}>
        {lijst.map((t) => <div key={t.tid} className={'db-regel' + (tid === t.tid ? ' gekozen' : '')} role="button" onClick={() => setTid(t.tid)}><span className="m"><b>{t.name}</b><small>{t.domain}</small></span>{tid === t.tid && <CheckCircle2 size={16} />}</div>)}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        {x.manual && <button className="btn" onClick={() => close({})}>Koppeling weghalen</button>}
        <button className="btn p" disabled={!tid} onClick={() => close({ tid, tname: (tenants.find((t) => t.tid === tid) || {}).name || '' })}>Koppelen</button></div>
    </>);
}

export function FortifyUitleg({ kort = false }) {
  const [open, setOpen] = useState(!kort);
  return (
    <div className="card siem-fortify-uitleg">
      <button type="button" className="linkknop" onClick={() => setOpen(!open)} style={{ fontWeight: 700 }}>{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Wat is Fortify en hoe gebruik je het?</button>
      {open && <div className="siem-uitleg" style={{ marginTop: 8 }}>
        <div><label>Wat het doet</label><p>Fortify (in Kaseya SIEM én in SaaS Alerts, menu Fortify) leest de Microsoft Secure Score van een klant en zet elke aanbeveling om in een actie die het platform zelf in Microsoft 365 kan doorvoeren: MFA-beleid, anti-phishing, anti-spam en anti-malware (de "SaaS Alerts Fortify ... Policy Collection"), auditing, oude authenticatie blokkeren en meer. Per actie zie je de klant, de score-winst (Score Impact), de impact voor gebruikers (User Impact), de koppeling met normen (Frameworks, bijv. CIS) en de geschiedenis.</p></div>
        <div><label>De drie vinkjes per actie</label><p>1. <b>Recommended action not applied</b>: nog niet gedaan. 2. <b>All account settings compliant</b>: Fortify heeft de instelling doorgevoerd en die klopt nu. 3. <b>Microsoft secure score updated</b>: Microsoft heeft de score bijgewerkt (duurt 24-48 uur). Pas na stap 3 zie je de winst ook hier in de app bij Secure Score.</p></div>
        <div><label>Knoppen in Fortify</label><p><b>Apply Action</b> voert de actie door (bij meerdere klanten tegelijk via de lijst). <b>Dismiss Action</b> = bewust niet doen (bijv. de klant gebruikt een ander product); geef de reden. <b>Templates</b>: een vaste set acties in één keer op een klant toepassen (zo handel je de hele Secure Score af). <b>Snapshots</b>: een momentopname van de huidige Microsoft 365-instellingen; maak die altijd vóór grote wijzigingen, dan kun je terug. <b>Ongoing</b> = wordt doorgevoerd, <b>Completed</b> = klaar.</p></div>
        <div><label>Impact en voorzichtigheid</label><p>Fortify wijzigt echte instellingen bij de klant. Lees bij elke actie de User Impact: MFA afdwingen of oude authenticatie blokkeren kan gebruikers met oude apps of zonder Authenticator buitensluiten. Doe het daarom per klant, bij voorkeur na een Snapshot en met de klant geïnformeerd, en controleer de dag erna de Secure Score.</p></div>
        <div><label>Zo werkt het in de app</label><p>Bij een klant met Kaseya SIEM of SaaS Alerts toont Microsoft 365 beheer &gt; Secure Score per aanbeveling 'Via Fortify toepassen' en 'In Fortify negeren', en bovenaan 'Hele Secure Score via Fortify'. De app opent Fortify bij de juiste klant en legt vast wie wat deed; de echte Secure Score van Microsoft bevestigt daarna of het gelukt is. Klanten zonder Kaseya SIEM of SaaS Alerts krijgen Fortify niet: daar blijven de directe acties van de app. Fortify heeft geen API, dus Apply en Dismiss klik je in Fortify zelf.</p></div>
      </div>}
    </div>);
}

// ---------------------------------------------------------------- uitleg
function Uitleg() {
  return (
    <div className="card siem-uitleg" style={{ padding: 16 }}>
      <div><label>Twee platforms</label><p><b>Kaseya SIEM</b> en <b>SaaS Alerts</b> zijn hetzelfde platform (zelfde menu's). Beide bewaken de Microsoft 365-accounts van klanten (aanmeldingen, locaties, delen, apps, regels) en hebben Fortify voor de Secure Score. Alleen Kaseya SIEM heeft daarnaast een <b>SOC</b> (managed Security Operations Center van Kaseya).</p></div>
      <div><label>Wie handelt af?</label><p>Standaard handelen <b>wij</b> elke melding af ("Zelf afhandelen"). Ook bij Kaseya SIEM kijkt de SOC alleen naar een deel van de meldingen. Alleen als de SOC er een onderzoek van maakte, staat er "SOC onderzoekt dit" met de SOC-melding erbij. Open SOC-meldingen staan apart en bovenaan: daarin staat wat de SOC vond en wat ze van ons vragen.</p></div>
      <div><label>Afhandelen</label><p>Kies de melding, lees "Wat is dit?" en "Wat doe je?", controleer (meestal met de gebruiker) en klik Afhandelen met de uitkomst: legitiem, opgelost, vals alarm of ruis. De app legt vast wie het deed en wanneer, zet het op het ticket en rondt desgewenst het Autotask-ticket af. Het portaal zelf kent geen 'afgehandeld' via de API.</p></div>
      <div><label>Ruis onderdrukken</label><p>Komt een terechte melding steeds terug (iemand op vakantie in Spanje: steeds "buiten goedgekeurde locatie"), gebruik dan Onderdrukken: alleen die gebruiker, alleen dat land, met einddatum en reden. De app legt het vast en geeft de stappen voor het portaal (Events &gt; Suppress); daar is geen API voor. Onder "Onderdrukt (ruis)" staat alles bij elkaar, met wat nog in het portaal moet.</p></div>
      <div><label>Fortify</label><p>Zie "Fortify en Secure Score": per klant de koppeling met Microsoft 365, en via Secure Score bij de klant de acties via Fortify.</p></div>
    </div>);
}

// ---------------------------------------------------------------- koppeling (Instellingen)
export function SiemKoppeling() {
  const [s, setS] = useState(null);
  const [v, setV] = useState({});
  const laad = () => api('siem.status', {}, { quiet: true }).then(setS).catch((e) => setS({ platforms: {}, problem: e.message }));
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  const veld = (p, k) => (v[p] || {})[k] ?? '';
  const zet = (p, k, w) => setV((o) => ({ ...o, [p]: { ...(o[p] || {}), [k]: w } }));
  const bewaar = async (p) => {
    const r = await act('siem.keys.set', { platform: p, ...(v[p] || {}) }, { msg: 'Koppeling controleren...' });
    if (r) { toast(`Gekoppeld: ${r.customers} klanten${r.soc ? ', SOC gekoppeld' : ''}.`, 'g'); setV((o) => ({ ...o, [p]: {} })); laad(); }
  };
  const weg = async (p) => { if (await ask(`${s.platforms[p].name} ontkoppelen? Niemand ziet dan nog meldingen of Fortify van dit platform in de app.`, 'Ontkoppelen', true) && await act('siem.keys.delete', { platform: p }, { msg: 'Ontkoppelen...' })) laad(); };
  const kaart = (p, titel, stappen, soc) => {
    const x = s.platforms[p] || {};
    return (
      <div className="card" style={{ padding: 18, marginBottom: 12 }}>
        <h3 style={{ marginTop: 0 }}><ShieldAlert size={18} /> {titel} {x.configured ? <Chip k="g">gekoppeld</Chip> : <Chip k="mu">niet gekoppeld</Chip>}{x.configured && soc && (x.soc ? <Chip k="b">SOC gekoppeld</Chip> : <Chip k="o">SOC niet gekoppeld</Chip>)}</h3>
        <div className="siem-waar"><b><Wrench size={14} /> Waar maak je de sleutel{soc ? 's' : ''} aan?</b><ol>{stappen.map((t) => <li key={t}>{t}</li>)}</ol></div>
        {!s.admin ? <Msg kind="info">Alleen de app-beheerder kan dit koppelen.</Msg> : <>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div><label className="f">API-sleutel (Api Key){x.configured ? ' - leeg laten = huidige houden' : ''}</label><input type="password" autoComplete="off" value={veld(p, 'apiKey')} onChange={(e) => zet(p, 'apiKey', e.target.value)} style={{ width: 280 }} /></div>
            <div><label className="f">Adres van het portaal</label><input value={veld(p, 'portal')} placeholder={x.portal} onChange={(e) => zet(p, 'portal', e.target.value)} style={{ width: 280 }} /></div>
          </div>
          {soc && <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end', marginTop: 8 }}>
            <div><label className="f">RocketCyber API-sleutel (voor de SOC){x.soc ? ' - leeg = huidige houden' : ''}</label><input type="password" autoComplete="off" value={veld(p, 'rcKey')} onChange={(e) => zet(p, 'rcKey', e.target.value)} style={{ width: 280 }} /></div>
            <div><label className="f">Regio</label><select value={veld(p, 'rcRegion') || x.rcRegion || 'eu'} onChange={(e) => zet(p, 'rcRegion', e.target.value)} style={{ width: 'auto' }}><option value="eu">EU (Europa)</option><option value="us">US</option></select></div>
            <div><label className="f">RC Account ID (optioneel)</label><input value={veld(p, 'rcAccount')} onChange={(e) => zet(p, 'rcAccount', e.target.value)} style={{ width: 160 }} /></div>
          </div>}
          <details style={{ marginTop: 8 }}><summary className="hint">Geavanceerd: ander API-adres</summary>
            <div><label className="f">API-adres (alleen invullen als Kaseya een ander adres opgeeft)</label><input value={veld(p, 'base')} placeholder="standaard adres van de SaaS Alerts-API" onChange={(e) => zet(p, 'base', e.target.value)} style={{ width: 460 }} /></div></details>
          <div className="btns" style={{ marginTop: 10 }}>
            <Btn v="p" icon={CheckCircle2} disabled={!x.configured && veld(p, 'apiKey').length < 16} onClick={() => bewaar(p)}>{x.configured ? 'Opslaan en testen' : 'Koppelen'}</Btn>
            {x.configured && <Btn s onClick={() => weg(p)}>Ontkoppelen</Btn>}
          </div></>}
      </div>);
  };
  return (
    <>
      <div className="hint" style={{ marginTop: 0 }}>Meldingen, SOC-meldingen, onderdrukkingen en Fortify onder Bewaking &gt; Kaseya SIEM, voor iedereen bij Justdata. De sleutels worden getest en daarna gedeeld bewaard (verborgen lijst); ze worden nooit getoond. Plak ze nooit in een chat of e-mail.</div>
      {s.problem && <Msg kind="warn">{s.problem}</Msg>}
      {kaart('ksiem', 'Kaseya SIEM', [
        'Log in op manage.kaseyasiem.com met een beheerdersaccount.',
        'Ga naar Settings (tandwiel of Dashboard > Settings) > tabblad API.',
        'Vink "Agree to the API Policy" aan (eenmalig).',
        'Klik "Show Api Key" en kopieer de sleutel naar "API-sleutel" hieronder. Hij wordt maar even getoond: kopieer hem meteen.',
        'Voor de SOC-meldingen: klik "Show RocketCyber Api Key" en kopieer die naar "RocketCyber API-sleutel". Optioneel: "Show RC Account ID" naar "RC Account ID".',
        'Regio: EU (jullie webhook staat op web-receiver.eu.rocketcyber.com).',
      ], true)}
      {kaart('saas', 'SaaS Alerts', [
        'Log in op het SaaS Alerts-portaal (manage.saasalerts.com) met een beheerdersaccount.',
        'Ga naar Settings > tabblad API.',
        'Vink "Agree to the API Policy" aan en klik "Show Api Key" (of "GET APIKEY").',
        'Kopieer de sleutel meteen naar "API-sleutel" hieronder. SaaS Alerts heeft geen SOC: daar is geen tweede sleutel nodig.',
      ], false)}
    </>);
}
