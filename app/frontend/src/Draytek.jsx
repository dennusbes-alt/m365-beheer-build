// Bewaking > Netwerk > DrayTek: routers van klanten, rechtstreeks via hun publieke IP-adres (alleen op kantoor of via de VPN van Justdata).
// Links alle routers, rechts een router: overzicht, apparaten (IP aan MAC binden), poorten, taken en back-ups. Firmware is altijd .all.
import { useEffect, useState } from 'react';
import { AlertTriangle, CalendarClock, CheckCircle2, Download, ExternalLink, FileText, FolderOpen, Globe, Link2, Pencil, Plus, Power, RefreshCw, Router, ShieldCheck, Trash2, Unlink, Upload, Users } from 'lucide-react';
import { act, api } from './api.js';
import { openTicket } from './store.jsx';
import { ask, askType, Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Check, Chip, Loading, SearchBox, SubNav, Tijd, MeerMenu } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';

const duur = (s) => { if (s == null) return '-'; const d = Math.floor(s / 86400); const u = Math.floor((s % 86400) / 3600); return d ? `${d} d ${u} u` : `${u} u ${Math.floor((s % 3600) / 60)} m`; };
const mac = (m) => String(m || '').replace(/[^0-9a-f]/gi, '').toUpperCase();
const SOORT = { firmware: 'Firmware-update', herstart: 'Herstart' };
const achter = (r) => ['achter', 'ver'].includes(r.fw.state);
const vanavond = () => { const d = new Date(); if (d.getHours() >= 21) d.setDate(d.getDate() + 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const openUrl = (url) => act('open.url', { url }, { nobusy: true });

function FwChip({ r }) {
  const s = r.fw.state;
  if (!r.sum.version) return <Chip k="mu">niet gelezen</Chip>;
  return s === 'ok' ? <Chip k="g">firmware actueel</Chip> : s === 'ver' ? <Chip k="r">loopt ver achter</Chip> : s === 'achter' ? <Chip k="o">update beschikbaar</Chip> : <Chip k="o">versie niet te vergelijken</Chip>;
}

export default function Draytek({ wissel }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('');
  const [kies, setKies] = useState('');
  const laad = (fresh) => api('dt.lijst', { fresh }, { quiet: !!d }).then(setD).catch((e) => setD((o) => (o?.routers ? o : { error: e.message })));
  const bezig = !!d?.routers?.some((r) => r.busy || r.task?.state === 'bezig');
  useEffect(() => { laad(false); }, []);
  useEffect(() => { const t = setInterval(() => laad(false), bezig ? 3000 : 60000); return () => clearInterval(t); }, [bezig]);
  if (!d) return <div className="klanten breed"><Loading text="Routers ophalen..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="warn">{d.error}</Msg></div>;
  const rs = d.routers;
  const groep = { achter, fout: (r) => !!r.error || !!r.taskFailed, taak: (r) => !!r.task, oud: (r) => r.vervang?.nodig || !!r.offerte };
  const lijst = rs.filter((r) => (!q || `${r.companyName} ${r.name} ${r.host} ${r.sum.model}`.toLowerCase().includes(q.toLowerCase())) && (!filter || groep[filter](r)));
  const gek = rs.find((r) => r.id === kies);
  const n = (k) => rs.filter(groep[k]).length;
  const zet = (f) => setFilter(filter === f ? '' : f);
  const toevoegen = () => openModal((close) => <Gegevens close={close} />, { wide: true }).then((r) => { if (r) { setKies(r.id); laad(false); } });
  const bij = rs.filter((r) => achter(r) && !r.task);
  return (
    <div className="klanten breed">
      <Hero icon={Router} titel="DrayTek-routers" sub="Rechtstreeks via het publieke IP-adres van de klant. Werkt op kantoor of via de VPN van Justdata."
        acties={<>{wissel}{d.directie && <Btn icon={Plus} onClick={toevoegen}>Router toevoegen</Btn>}<Btn icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></>}>
        <Kpi icon={Router} n={rs.length} l="routers" s="alle klanten" k="b" on={!filter} onClick={() => setFilter('')} />
        <Kpi icon={Upload} n={n('achter')} l="firmware loopt achter" s="vergeleken met draytek.nl" k={n('achter') ? 'o' : 'g'} on={filter === 'achter'} onClick={() => zet('achter')} />
        <Kpi icon={FileText} n={n('oud')} l="aan vervanging toe" s="offerte via sales" k={n('oud') ? 'o' : 'g'} on={filter === 'oud'} onClick={() => zet('oud')} />
        <Kpi icon={CalendarClock} n={n('taak')} l="gepland of bezig" s="firmware en herstarts" k="c" on={filter === 'taak'} onClick={() => zet('taak')} />
        <Kpi icon={AlertTriangle} n={n('fout')} l="fout of mislukt" s="niet uit te lezen of taak mislukt" k={n('fout') ? 'r' : 'g'} on={filter === 'fout'} onClick={() => zet('fout')} />
      </Hero>
      {!d.fwList && <Msg kind="info">De firmwarelijst van draytek.nl is nu niet op te halen. Of routers achterlopen is daardoor even niet te zien.</Msg>}
      {bij.length > 0 && <Msg kind="warn"><div className="dty-balk"><span><b>{bij.length} router{bij.length > 1 ? 's' : ''}</b> met verouderde firmware en nog geen update gepland.</span>
        <Btn s v="p" icon={CalendarClock} onClick={() => firmware(bij.map((r) => r.id), true).then((x) => x && laad(false))}>Updates plannen</Btn></div></Msg>}
      <div className="dc-raster">
        <div className="card dc-klanten">
          <SearchBox value={q} onChange={setQ} placeholder="Zoek klant, router of adres..." />
          <div className="list dc-klantlijst" style={{ marginTop: 8 }}>
            {lijst.map((r) => (
              <div key={r.id} className={`li dc-org${kies === r.id ? ' on' : ''}`} onClick={() => setKies(r.id)}>
                <span className={`un-stip ${r.error || r.taskFailed ? 'err' : r.points.some((p) => p.level !== 'info') ? 'warn' : 'ok'}`} />
                <span className="m"><b>{r.companyName}</b><div className="hint" style={{ margin: 0 }}>{r.name} · {r.sum.model || r.host}{r.sum.version ? ` · ${r.sum.version}` : ''}</div></span>
                {r.busy ? <Chip k="b">bezig</Chip> : r.task ? <Chip k="b">gepland</Chip> : r.error ? <Chip k="r">fout</Chip> : r.taskFailed ? <Chip k="r">mislukt</Chip> : achter(r) ? <Chip k={r.fw.state === 'ver' ? 'r' : 'o'}>update</Chip> : r.vervang?.nodig ? <Chip k="r">vervangen</Chip> : null}
              </div>))}
            {!lijst.length && <div className="hint">{rs.length ? 'Geen routers gevonden.' : 'Nog geen DrayTek toegevoegd.'}</div>}
          </div>
        </div>
        <div className="dc-rechts">
          {gek ? <Detail key={gek.id} r={gek} d={d} herlaad={() => laad(false)} weg={() => { setKies(''); laad(false); }} /> : <Uitleg leeg={!rs.length} directie={d.directie} />}
        </div>
      </div>
    </div>);
}

function Uitleg({ leeg, directie }) {
  return (
    <Card title={leeg ? 'Eerste router toevoegen' : 'DrayTek-routers'} icon={Router}>
      {leeg ? (<>
        <div className="hint" style={{ marginTop: 0 }}>Zet op de router eenmalig SSH aan:</div>
        <ol className="dty-stappen">
          <li>Open de beheerpagina en ga naar <b>System Maintenance &gt; Management</b>.</li>
          <li>Zet bij beheer vanaf internet <b>HTTPS</b> en <b>SSH</b> aan en laat <b>Telnet</b> en <b>HTTP</b> uit.</li>
          <li>Controleer dat in de lijst met toegestane adressen (Access List) alleen het internetadres van Justdata staat.</li>
          <li>{directie ? 'Kies hierboven Router toevoegen.' : 'Vraag de directie om de router toe te voegen.'}</li>
        </ol></>)
        : <div className="hint" style={{ marginTop: 0 }}>Kies links een router. De app leest elke router twee keer per dag uit, vergelijkt de firmware met de lijst van DrayTek en meldt het in de bel als er iets achterloopt.</div>}
    </Card>);
}

// ---------------------------------------------------------------- een router
function Detail({ r, d, herlaad, weg }) {
  const [st, setSt] = useState(null);
  const [tab, setTab] = useState('overzicht');
  const haal = (vers) => api('dt.status', { id: r.id, vers }, { quiet: true }).then((x) => { setSt(x.stand); if (vers || x.router.busy) herlaad(); }).catch((e) => toast(e.message, 'e'));
  useEffect(() => { haal(false); }, []);
  useEffect(() => { if (!r.busy) api('dt.status', { id: r.id }, { quiet: true }).then((x) => setSt(x.stand)).catch(() => {}); }, [!!r.busy]);
  const s = r.sum;
  const vast = !!r.busy || r.task?.state === 'bezig';
  const herstart = async () => {
    const w = await openModal((close) => <Moment close={close} titel={`${r.companyName} - ${r.name} herstarten`} tekst="De klant heeft dan ongeveer twee tot vijf minuten geen internet. De app kijkt daarna of de router weer terug is." />);
    if (w && await act('dt.taak', { ids: [r.id], soort: 'herstart', at: w.at }, { msg: 'Even geduld...' })) { toast(w.at ? 'Herstart gepland.' : 'Router wordt herstart.', 'g'); herlaad(); }
  };
  const backup = async () => { if (await act('dt.backup', { id: r.id }, { msg: 'Back-up maken...' })) toast('Back-up gemaakt.', 'g'); herlaad(); };
  const vertrouw = () => openModal((close) => <Vertrouw r={r} close={close} />).then((x) => x && herlaad());
  const wijzig = () => openModal((close) => <Gegevens close={close} r={r} />, { wide: true }).then((x) => { if (x) haal(true); });
  const verwijder = async () => { if (await askType(`${r.companyName} - ${r.name} uit de app halen? Op de router zelf verandert niets. Back-ups blijven in SharePoint staan.`, 'VERWIJDER', 'Uit de app halen') && await act('dt.weg', { id: r.id })) weg(); };
  const taken = d.tasks.filter((t) => t.router === r.id);
  return (<>
    <div className="card dty-kop">
      <div className="m"><h3>{r.companyName}</h3><div className="hint" style={{ margin: 0 }}>{r.name} · {s.model || 'model nog onbekend'} · {r.host}</div></div>
      <div className="dty-knoppen">
        <Btn s icon={RefreshCw} disabled={vast} onClick={() => haal(true)}>Uitlezen</Btn>
        <Btn s icon={Download} disabled={vast} onClick={backup}>Back-up</Btn>
        <Btn s icon={ExternalLink} onClick={() => act('dt.web', { id: r.id }, { nobusy: true })}>Beheerpagina</Btn>
        {/* v2.159: herstarten, gegevens en weghalen onder Meer */}
        <MeerMenu items={[
          { icon: Power, label: 'Herstarten', disabled: vast, onClick: herstart },
          { icon: Pencil, label: 'Gegevens', hidden: !d.directie, disabled: vast, onClick: wijzig },
          { icon: Trash2, label: 'Weghalen', v: 'd', hidden: !d.directie, disabled: vast, title: 'Uit de app halen', onClick: verwijder },
        ]} />
      </div>
    </div>
    {r.busy && <div className="pf-opdrachten"><div className="pf-opdracht"><RefreshCw size={13} className="spin-ic" /><b>{r.busy.tekst}</b></div></div>}
    {r.error && !r.busy && <Msg kind="warn"><div className="dty-balk"><span>{r.error}</span>{/opnieuw vertrouwen/i.test(r.error) && d.directie && <Btn s icon={ShieldCheck} onClick={vertrouw}>Opnieuw vertrouwen</Btn>}</div></Msg>}
    {r.taskFailed && !vast && <Msg kind="err"><div className="dty-balk"><span><b>{SOORT[r.taskFailed.soort] || 'Taak'}</b> van {r.taskFailed.when} is niet gelukt{r.taskFailed.text ? `: ${r.taskFailed.text}` : '.'}</span>
      {r.taskFailed.soort === 'firmware' && achter(r) && r.fw.app && <Btn s v="p" icon={Upload} onClick={() => firmware([r.id], false).then((x) => x && herlaad())}>Opnieuw</Btn>}
      {r.taskFailed.soort === 'herstart' && <Btn s v="p" icon={Power} onClick={herstart}>Opnieuw</Btn>}
      <Btn s onClick={async () => { if (await act('dt.taak.weg', { id: r.taskFailed.id, gezien: true })) herlaad(); }} title="Melding weg; de taak blijft bij Uitgevoerd staan">Gezien</Btn></div></Msg>}
    {r.task?.state === 'gepland' && <Msg kind="info"><div className="dty-balk"><span><b>{SOORT[r.task.soort]}</b> gepland op {r.task.when}{r.task.by ? ` door ${r.task.by}` : ''}. Laat dan op een pc op kantoor of met VPN de app open en ingelogd staan.{r.task.text && <><br />{r.task.text}</>}</span>
      <Btn s onClick={async () => { if (await act('dt.taak.weg', { id: r.task.id })) herlaad(); }}>Annuleren</Btn></div></Msg>}
    <SubNav value={tab} onChange={setTab} items={[['overzicht', 'Overzicht', Globe], ['apparaten', 'Apparaten', Users, st?.clients?.length], ['poorten', 'Poorten', Link2, st?.ports?.length], ['taken', 'Uitgevoerd', CalendarClock, taken.length], ['backups', 'Back-ups', FolderOpen]]} />
    {tab === 'overzicht' ? <Overzicht r={r} st={st} herlaad={herlaad} vast={vast} />
      : tab === 'taken' ? <Taken taken={taken} herlaad={herlaad} /> : tab === 'backups' ? <Backups r={r} directie={d.directie} backup={backup} vast={vast} />
        : !st ? (r.busy ? <Loading text="Router uitlezen..." /> : <Msg kind="info">Deze router is nog niet uitgelezen. Kies Uitlezen.</Msg>)
          : tab === 'apparaten' ? <Apparaten r={r} st={st} zet={(bind) => setSt({ ...st, bind })} vast={vast} /> : <Poorten st={st} />}
  </>);
}

// Laatste firmware staat erop, maar die is te oud of lek: dan vraagt de app zelf een offerte aan bij sales. Met de hand kan altijd.
function Vervangen({ r, herlaad, vast }) {
  const v = r.vervang || {};
  const o = r.offerte;
  const vraag = async () => {
    if (!await ask(`Offerte aanvragen voor een nieuwe router bij ${r.companyName}?\n\nDe app maakt een ticket en een offerteaanvraag met model, firmware en aansluitingen, en mailt sales.`, 'Offerte aanvragen')) return;
    const x = await act('dt.offerte', { id: r.id }, { msg: 'Offerteaanvraag maken...' });
    if (x) { toast(x.mailError ? `Aanvraag ${x.nr} staat klaar, maar de mail aan sales lukte niet: ${x.mailError}` : `Aanvraag ${x.nr} staat bij sales.`, x.mailError ? 'o' : 'g'); herlaad(); }
  };
  if (!r.sum.model) return null;
  return (
    <Card title="Vervanging" icon={FileText} right={o ? <Chip k="b">offerte aangevraagd</Chip> : v.nodig ? <Chip k="r">aan vervanging toe</Chip> : <Chip k="mu">{v.status === 'Available' ? 'wordt nog geleverd' : 'niet nodig'}</Chip>}>
      {v.nodig && <ul className="dty-redenen">{v.redenen.map((x) => <li key={x}>{x}</li>)}</ul>}
      <div className="dty-feiten">
        <span><small>Beveiligingsupdates gegarandeerd tot</small><b>{v.eol ? v.eol.split('-').reverse().join('-') : v.status === 'End of Life' ? 'gestopt' : 'geen einddatum bekend'}</b></span>
        {v.nieuw && <span><small>Opvolger volgens DrayTek</small><b>{v.nieuw}</b></span>}
        {o && <span><small>Offerteaanvraag</small><b>{o.nr}</b><small>{o.at}</small></span>}
      </div>
      {o ? <div className="dty-balk"><span className="hint" style={{ margin: 0 }}>{o.mailFout ? `De mail aan sales is nog niet verstuurd (${o.mailFout}). De app probeert het opnieuw.` : 'Sales heeft een mail gekregen met alle gegevens.'}</span>
        {o.ticketId && <Btn s onClick={() => openTicket(o.ticketId)}>Ticket {o.ticketNumber}</Btn>}</div>
        : !achter(r) && <div className="dty-balk"><span className="hint" style={{ margin: 0 }}>{v.nodig ? 'De app vraagt de offerte vanzelf aan, meestal binnen een uur. Nu meteen kan ook.' : 'De app vraagt vanzelf een offerte aan zodra er geen nieuwere firmware meer is en de laatste te oud of onveilig is.'}</span>
          <Btn s v={v.nodig ? 'p' : undefined} icon={FileText} disabled={vast} onClick={vraag}>Offerte aanvragen</Btn></div>}
    </Card>);
}

function Overzicht({ r, st, herlaad, vast }) {
  const s = r.sum;
  return (<>
    <Card title="Firmware" icon={Upload} right={<FwChip r={r} />}>
      <div className="dty-feiten">
        <span><small>Nu</small><b>{s.version || '-'}</b></span>
        <span><small>Nieuwste</small><b>{r.fw.latest || '-'}</b>{r.fw.date && <small>{r.fw.date}</small>}</span>
        <span><small>Laatst via de app</small><b>{r.fwAt || 'nog niet'}</b>{r.fwVan && <small>van {r.fwVan}</small>}</span>
      </div>
      {achter(r) && (r.fw.app ? (
        <div className="dty-balk">
          <Btn v="p" icon={Upload} disabled={vast} onClick={() => firmware([r.id], false).then((x) => x && herlaad())}>Nu bijwerken</Btn>
          <Btn icon={CalendarClock} disabled={vast} onClick={() => firmware([r.id], true).then((x) => x && herlaad())}>Plannen voor de avond</Btn>
          {r.fw.notes && <Btn icon={ExternalLink} onClick={() => openUrl(r.fw.notes)}>Wat is er nieuw</Btn>}
        </div>) : <div className="hint">DrayTek levert voor dit model geen .all-bestand. De app signaleert hier alleen; bijwerken doe je op de beheerpagina.</div>)}
      {r.fw.app && <div className="hint">De app gebruikt alleen een .all-bestand, dat de instellingen laat staan. Een .rst-bestand kan de app niet versturen. Vooraf maakt hij altijd een back-up.</div>}
    </Card>
    <Vervangen r={r} herlaad={herlaad} vast={vast} />
    <Card title="Toestand" icon={Router} right={s.at ? <span className="hint" style={{ margin: 0 }}>uitgelezen {s.at}</span> : null}>
      <div className="dty-feiten">
        <span><small>Aan sinds</small><b>{duur(s.uptime)}</b></span>
        <span><small>Apparaten op het netwerk</small><b>{s.clients ?? '-'}</b></span>
        <span><small>IP aan MAC gebonden</small><b>{s.bound ?? '-'}</b>{s.strict && <small>strikt</small>}</span>
        {st?.sessions?.now != null && <span><small>Sessies</small><b>{st.sessions.now}</b>{st.sessions.max && <small>van {st.sessions.max}</small>}</span>}
        <span><small>Laatste back-up</small><b>{r.backupAt || 'nog geen'}</b></span>
      </div>
      {(s.wans || []).filter((w) => w.enabled).map((w) => (
        <div key={w.n} className="dty-rij"><span className={`un-stip ${w.up ? 'ok' : 'err'}`} /><b>WAN{w.n}</b><span>{w.ip || 'geen adres'}</span><span className="hint" style={{ margin: 0 }}>{[w.line, w.mode, w.up ? `verbonden ${w.uptime}` : 'geen verbinding'].filter(Boolean).join(' · ')}</span></div>))}
      {(st?.lans || []).filter((l) => l.on).map((l) => (
        <div key={l.name} className="dty-rij"><span className="un-stip" style={{ background: '#0ea5e9' }} /><b>{l.name}</b><span>{l.ip} / {l.mask}</span><span className="hint" style={{ margin: 0 }}>{l.dhcp ? `DHCP vanaf ${l.start}` : 'geen DHCP'}</span></div>))}
      {st?.access?.length > 0 && <div className="dty-rij"><ShieldCheck size={14} /><b>Beheer toegestaan vanaf</b><span>{st.access.map((a) => (a.mask === '255.255.255.255' ? a.ip : `${a.ip} / ${a.mask}`)).join(', ')}</span></div>}
    </Card>
    {r.points.length > 0 && <Card title="Aandachtspunten" icon={AlertTriangle}>{r.points.map((p) => (
      <div key={p.text} className="dty-rij"><span className={`un-stip ${p.level === 'err' ? 'err' : 'warn'}`} style={p.level === 'info' ? { background: '#8a97a6' } : undefined} /><span>{p.text}</span></div>))}</Card>}
  </>);
}

// ---------------------------------------------------------------- apparaten en IP aan MAC binden
function Apparaten({ r, st, zet, vast }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const bind = st.bind;
  const bij = (x) => (bind?.items || []).find((b) => b.ip === x.ip);
  const los = (bind?.items || []).filter((b) => !st.clients.some((x) => x.ip === b.ip)).map((b) => ({ ip: b.ip, mac: b.mac, host: b.comment }));
  const alle = [...st.clients, ...los].filter((x) => !q || `${x.ip} ${x.mac} ${x.host} ${bij(x)?.comment || ''}`.toLowerCase().includes(q.toLowerCase()));
  const vrij = alle.filter((x) => !bij(x)).map((x) => x.ip);
  const gekozen = sel.filter((ip) => vrij.includes(ip));
  const doe = async (naam, body, tekst) => { const x = await act(naam, { id: r.id, ...body }, { msg: 'Router instellen...' }); if (x?.bind) { zet(x.bind); setSel([]); toast(tekst, 'g'); } return x; };
  const binden = (items, vrijIn) => openModal((close) => <Binden items={items} vrij={vrijIn} close={close} />, { wide: true }).then((i) => i && doe('dt.bind', { items: i }, 'Vastgelegd en nagelezen op de router.'));
  const uitLijst = (ips) => binden(alle.filter((x) => ips.includes(x.ip)).map((x) => ({ ip: x.ip, mac: x.mac, comment: x.host })));
  const weg = async (x) => { if (await ask(`${x.ip} niet meer vastleggen voor ${bij(x).mac}? Het apparaat kan daarna een ander IP-adres krijgen.`, 'Losmaken')) doe('dt.bind.weg', { ips: [x.ip] }, 'Koppeling weggehaald.'); };
  const stand = async (v) => {
    if (v === 'strikt' && !(await ask('Strikt betekent: alleen apparaten in deze lijst krijgen netwerk. Een nieuwe laptop of telefoon werkt dan pas als je hem toevoegt.', 'Strikt aanzetten', true))) return;
    const x = await doe('dt.bind.stand', { stand: v }, 'Ingesteld.');
    if (x?.los && await ask(`Deze apparaten zijn nu op het netwerk maar niet gebonden, en verliezen direct hun verbinding:\n\n${x.los.join('\n')}`, 'Toch strikt aanzetten', true)) doe('dt.bind.stand', { stand: v, akkoord: true }, 'Ingesteld.');
  };
  const nu = !bind?.on ? 'uit' : bind.strict ? 'strikt' : 'aan';
  return (
    <Card title="Apparaten op het netwerk" icon={Users} right={bind && (
      <span className="dty-balk"><small>IP aan MAC binden:</small><select value={nu} disabled={vast} onChange={(e) => stand(e.target.value)}><option value="uit">uit</option><option value="aan">aan</option><option value="strikt">strikt (alleen deze lijst)</option></select></span>)}>
      {!bind && <Msg kind="info">Deze router laat via SSH niet zien welke adressen gebonden zijn. Doe dat op de beheerpagina: LAN &gt; Bind IP to MAC.</Msg>}
      {bind && nu === 'uit' && bind.items.length > 0 && <Msg kind="warn">Er staan koppelingen in de lijst, maar binden staat uit. Ze doen dus nu niets.</Msg>}
      <div className="dty-balk" style={{ marginBottom: 8 }}><span><SearchBox value={q} onChange={setQ} placeholder="Zoek IP, MAC of naam..." /></span>
        {bind && <Btn s v="p" icon={Link2} disabled={vast || !gekozen.length} onClick={() => uitLijst(gekozen)}>Binden{gekozen.length ? ` (${gekozen.length})` : ''}</Btn>}
        {bind && <Btn s icon={Plus} disabled={vast} onClick={() => binden([{ ip: '', mac: '', comment: '' }], true)}>Zelf invoeren</Btn>}</div>
      <div className="dty-tabel"><table><thead><tr>{bind && <th><AllesVink ids={vrij} value={gekozen} onChange={setSel} label="" /></th>}<th>IP-adres</th><th>Naam</th><th>MAC-adres</th><th>Status</th><th /></tr></thead>
        <tbody>{alle.map((x) => { const b = bij(x); const anders = b && mac(b.mac) !== mac(x.mac); return (
          <tr key={x.ip}>{bind && <td>{!b && <Check checked={gekozen.includes(x.ip)} onChange={(v) => setSel(v ? [...gekozen, x.ip] : gekozen.filter((i) => i !== x.ip))} />}</td>}
            <td><b>{x.ip}</b></td><td>{x.host || b?.comment || '-'}</td><td><code>{x.mac}</code></td>
            <td>{anders ? <Chip k="r" title={`Vastgelegd voor ${b.mac}`}>ander apparaat op dit adres</Chip> : b ? <Chip k="g">gebonden</Chip> : x.dhcp ? <Chip k="mu">DHCP</Chip> : <Chip k="mu">vast of onbekend</Chip>}</td>
            <td style={{ textAlign: 'right' }}>{b ? <Btn s icon={Unlink} disabled={vast} onClick={() => weg(x)}>Losmaken</Btn> : bind && <Btn s icon={Link2} disabled={vast} onClick={() => uitLijst([x.ip])}>Binden</Btn>}</td></tr>); })}</tbody></table>
        {!alle.length && <div className="hint">Geen apparaten gevonden.</div>}</div>
    </Card>);
}

function Binden({ items, vrij, close }) {
  const [v, setV] = useState(items);
  const z = (i, k) => (e) => setV(v.map((x, n) => (n === i ? { ...x, [k]: e.target.value } : x)));
  return (<>
    <h3>IP aan MAC binden</h3>
    <div className="hint">Het apparaat krijgt altijd dit IP-adres, en een ander apparaat kan het niet gebruiken. De wijziging werkt direct.</div>
    <div className="dty-tabel"><table><thead><tr><th>IP-adres</th><th>MAC-adres</th><th>Naam (letters en cijfers)</th></tr></thead><tbody>{v.map((x, i) => (
      <tr key={i}><td><input value={x.ip} onChange={z(i, 'ip')} placeholder="192.168.1.20" /></td><td><input value={x.mac} onChange={z(i, 'mac')} disabled={!vrij} placeholder="00:11:22:33:44:55" /></td><td><input value={x.comment} maxLength={15} onChange={z(i, 'comment')} /></td></tr>))}</tbody></table></div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={Link2} disabled={v.some((x) => !x.ip.trim() || mac(x.mac).length !== 12)} onClick={() => close(v)}>Binden</Btn></div>
  </>);
}

function Poorten({ st }) {
  return (
    <Card title="Doorgezette poorten (port redirection)" icon={Link2}>
      {!st.ports ? <div className="hint">Deze router laat dit via SSH niet zien. Bekijk het op de beheerpagina: NAT &gt; Port Redirection.</div> : !st.ports.length ? <div className="hint">Er zijn geen poorten doorgezet.</div> : (
        <div className="dty-tabel"><table><thead><tr><th>Naam</th><th>Protocol</th><th>Van buiten</th><th>Naar</th></tr></thead><tbody>{st.ports.map((p) => (
          <tr key={p.n}><td>{p.name || `Regel ${p.n}`}</td><td>{p.proto}</td><td>{p.port}</td><td><b>{p.ip}</b>:{p.to} {p.to === '3389' && <Chip k="r" title="Extern bureaublad rechtstreeks aan internet is onveilig">extern bureaublad</Chip>}</td></tr>))}</tbody></table></div>)}
    </Card>);
}

function Taken({ taken, herlaad }) {
  return (
    <Card title="Firmware en herstarts via de app" icon={CalendarClock}>
      {!taken.length && <div className="hint">Nog niets gedaan of gepland.</div>}
      {taken.map((t) => (
        <div key={t.id} className="dty-rij"><Chip k={t.state === 'klaar' ? 'g' : t.state === 'fout' ? 'r' : 'b'}>{{ klaar: 'gelukt', fout: 'niet gelukt', bezig: 'bezig', gepland: 'gepland' }[t.state]}</Chip>
          <span className="m"><b>{SOORT[t.soort]}</b> · {t.endAt || t.when}{t.by ? ` · ${t.by}` : ''}{t.text && <div className="hint" style={{ margin: 0 }}>{t.text}</div>}</span>
          {t.state !== 'bezig' && <Btn s icon={Trash2} onClick={async () => { if (await act('dt.taak.weg', { id: t.id })) herlaad(); }}>{t.state === 'gepland' ? 'Annuleren' : 'Uit de lijst'}</Btn>}</div>))}
    </Card>);
}

function Backups({ r, directie, backup, vast }) {
  const [b, setB] = useState(null);
  useEffect(() => { api('dt.backups', { id: r.id }, { quiet: true }).then(setB).catch((e) => setB({ error: e.message })); }, [r.backupAt]);
  return (
    <Card title="Back-ups van de instellingen" icon={FolderOpen} right={<Btn s icon={Download} disabled={vast} onClick={backup}>Nu maken</Btn>}>
      <div className="hint" style={{ marginTop: 0 }}>Versleuteld in SharePoint. Is het een keer gelukt, dan maakt de app er elke week een. Terugzetten doe je op de beheerpagina: System Maintenance &gt; Configuration Backup.</div>
      {!b ? <Loading /> : b.error ? <Msg kind="warn">{b.error}</Msg> : !b.items.length ? <div className="hint">Nog geen back-up.</div> : b.items.map((x) => (
        <div key={x.name} className="dty-rij"><span className="m"><b>{x.name}</b></span><span className="hint" style={{ margin: 0 }}>{Math.max(1, Math.round((x.size || 0) / 1024))} kB</span>
          {directie && <Btn s icon={Download} onClick={async () => { const z = await act('dt.backup.download', { id: r.id, name: x.name }); if (z) toast(`${z.name} staat in Downloads.`, 'g'); }}>Downloaden</Btn>}</div>))}
    </Card>);
}

// ---------------------------------------------------------------- firmware en plannen
const firmware = (ids, plan) => openModal((close) => <Firmware ids={ids} plan={plan} close={close} />, { wide: true });

function Firmware({ ids, plan, close }) {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState([]);
  const [dag, setDag] = useState(vanavond());
  const [tijd, setTijd] = useState('21:00');
  const [ok, setOk] = useState(false);
  const k = plan ? 'plan' : 'nu';
  useEffect(() => { api('dt.firmware.vooraf', { ids }, { quiet: true }).then((x) => { setD(x); setSel(x.items.filter((i) => !i[k]).map((i) => i.id)); }).catch((e) => setD({ error: e.message })); }, []);
  const items = d?.items || [];
  const kan = items.filter((i) => !i[k]);
  const ver = kan.some((i) => i.ver);
  const start = async () => {
    if (await act('dt.taak', { ids: sel, soort: 'firmware', at: plan ? `${dag} ${tijd}` : '', ver: ok }, { msg: 'Even geduld...' })) { toast(plan ? 'Ingepland.' : 'Firmware-update gestart. Je kunt het hier volgen.', 'g'); close(true); }
  };
  return (<>
    <h3>{plan ? 'Firmware-updates plannen' : 'Firmware nu bijwerken'}</h3>
    {!d ? <Loading text="Juiste bestanden zoeken bij draytek.nl..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : (<>
      <div className="dty-tabel"><table><thead><tr>{plan && <th><AllesVink ids={kan.map((i) => i.id)} value={sel} onChange={setSel} label="" /></th>}<th>Router</th><th>Nu</th><th>Wordt</th><th>Bestand</th></tr></thead><tbody>{items.map((i) => (
        <tr key={i.id}>{plan && <td>{!i[k] && <Check checked={sel.includes(i.id)} onChange={(v) => setSel(v ? [...sel, i.id] : sel.filter((x) => x !== i.id))} />}</td>}
          <td><b>{i.name}</b><div className="hint" style={{ margin: 0 }}>{i.model}</div></td><td>{i.van || '-'}</td>
          {i[k] ? <td colSpan={2}><span className="dty-waarom"><AlertTriangle size={13} /> {i[k]}</span></td> : <><td><b>{i.naar}</b></td><td><code>{i.file}</code></td></>}</tr>))}</tbody></table></div>
      {plan && <div className="dty-velden"><label>Datum <input type="date" value={dag} onChange={(e) => setDag(e.target.value)} /></label><label>Tijd <Tijd value={tijd} onChange={(e) => setTijd(e.target.value)} /></label></div>}
      <div className="hint">{plan ? 'De routers gaan een voor een. Er moet dan op een pc op kantoor (of met VPN) een ingelogde app open staan; anders schuift het vanzelf een dag op en zie je dat hier.' : 'Blijf erbij: de klant heeft ongeveer vijf tot tien minuten geen internet.'} Eerst maakt de app een back-up. Lukt die niet, dan wordt er niets geïnstalleerd.</div>
      {!plan && ver && <><Check checked={ok} onChange={setOk}>Deze router loopt meer dan een versie achter. Ik heb de versienotities gelezen en kan zo nodig bij de router.</Check><Btn s icon={ExternalLink} onClick={() => openUrl(kan[0].notes)}>Versienotities openen</Btn></>}
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={plan ? CalendarClock : Upload} disabled={!sel.length || (!plan && ver && !ok)} onClick={start}>{plan ? `Plannen (${sel.length})` : 'Nu bijwerken'}</Btn></div>
    </>)}
  </>);
}

function Moment({ close, titel, tekst }) {
  const [plan, setPlan] = useState(false);
  const [dag, setDag] = useState(vanavond());
  const [tijd, setTijd] = useState('21:00');
  return (<>
    <h3>{titel}</h3><div className="hint">{tekst}</div>
    <Check checked={plan} onChange={setPlan}>Plannen voor later</Check>
    {plan && <div className="dty-velden"><label>Datum <input type="date" value={dag} onChange={(e) => setDag(e.target.value)} /></label><label>Tijd <Tijd value={tijd} onChange={(e) => setTijd(e.target.value)} /></label></div>}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={plan ? CalendarClock : Power} onClick={() => close({ at: plan ? `${dag} ${tijd}` : '' })}>{plan ? 'Plannen' : 'Nu herstarten'}</Btn></div>
  </>);
}

// ---------------------------------------------------------------- toevoegen, wijzigen, opnieuw vertrouwen
function Gegevens({ close, r }) {
  const [v, setV] = useState(r ? { name: r.name, host: r.host, ssh: r.ssh, web: r.web, user: r.user, password: '', companyId: r.companyId, companyName: r.companyName } : { companyId: null, companyName: '', name: 'Router', host: '', ssh: '22', web: '443', user: 'admin', password: '' });
  const [q, setQ] = useState('');
  const [bedrijven, setBedrijven] = useState([]);
  useEffect(() => {
    if (v.companyId != null || q.trim().length < 2) { setBedrijven([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((x) => setBedrijven(x.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q, v.companyId]);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const opslaan = async () => {
    const x = await act(r ? 'dt.wijzig' : 'dt.toevoegen', r ? { ...v, id: r.id } : v, { msg: 'Verbinden met de router...' });
    if (!x) return;
    if (r) toast('Opgeslagen.', 'g');
    else toast(x.web ? `${x.model} toegevoegd.` : `${x.model} toegevoegd. De beheerpagina (https) is niet bereikbaar, dus back-up en firmware kunnen nog niet.`, x.web ? 'g' : 'o');
    close(x);
  };
  return (<>
    <h3>{r ? 'Gegevens van de router' : 'DrayTek-router toevoegen'}</h3>
    <div className="pf-stappen">
      {!r && <div><b>1. Klant</b>{v.companyId != null ? <div className="pf-gekozen">{v.companyName} <button type="button" className="un-link" onClick={() => setV({ ...v, companyId: null })}>wijzigen</button></div> : (<>
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek het bedrijf in Autotask..." />
        <div className="list" style={{ maxHeight: 180, overflow: 'auto' }}>{bedrijven.map((b) => <div key={b.id} className="li" onClick={() => setV({ ...v, companyId: b.id, companyName: b.name })}><span className="m"><b>{b.name}</b></span></div>)}</div></>)}</div>}
      <div><b>{r ? r.companyName : '2. De router'}</b>
        <div className="pf-velden">
          <span><label className="f">Naam</label><input value={v.name} onChange={z('name')} placeholder="bijv. Hoofdkantoor" /></span>
          <span><label className="f">Publiek IP-adres</label><input value={v.host} onChange={z('host')} /></span>
          <span><label className="f">SSH-poort</label><input value={v.ssh} onChange={z('ssh')} inputMode="numeric" /></span>
          <span><label className="f">HTTPS-poort van de beheerpagina</label><input value={v.web} onChange={z('web')} inputMode="numeric" /></span>
          <span><label className="f">Gebruikersnaam</label><input value={v.user} onChange={z('user')} autoComplete="off" /></span>
          <span><label className="f">Wachtwoord</label><input type="password" value={v.password} onChange={z('password')} autoComplete="new-password" placeholder={r ? 'leeg = niet wijzigen' : ''} /></span>
        </div>
        <div className="hint">SSH moet aan staan op de router (System Maintenance &gt; Management). Het wachtwoord wordt versleuteld bewaard en is in de app nergens meer te zien.</div>
      </div>
    </div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={CheckCircle2} disabled={v.companyId == null || !v.host.trim() || !v.user.trim() || (!r && !v.password)} onClick={opslaan}>{r ? 'Opslaan' : 'Verbinden en toevoegen'}</Btn></div>
  </>);
}

function Vertrouw({ r, close }) {
  const [pw, setPw] = useState('');
  const doe = async () => { if (await act('dt.vertrouw', { id: r.id, password: pw }, { msg: 'Verbinden met de router...' })) { toast('Router opnieuw vertrouwd.', 'g'); close(true); } };
  return (<>
    <h3>Router opnieuw vertrouwen</h3>
    <div className="hint">Doe dit alleen als je weet waarom de sleutel anders is: de router is vervangen, teruggezet of net bijgewerkt. Weet je dat niet, controleer dan eerst of {r.host} nog van {r.companyName} is.</div>
    <label className="f">Wachtwoord van de router</label><input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" autoFocus />
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={ShieldCheck} disabled={!pw} onClick={doe}>Opnieuw vertrouwen</Btn></div>
  </>);
}
