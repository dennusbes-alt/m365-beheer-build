// Bewaking > Netwerk > Orbi: Netgear Orbi-netwerken die alleen in het pand zelf te bereiken zijn. Alles loopt via een Windows-computer van de
// klant (Datto-component 'Justdata Orbi'), daarom duurt een opdracht 30 tot 90 seconden. Het wachtwoord staat alleen op die computer.
import { useEffect, useState } from 'react';
import { Activity, AlertTriangle, Copy, Gauge, Laptop, Link2, Pencil, Plus, Power, RefreshCw, Router, Trash2, Users, Wifi } from 'lucide-react';
import { act, api } from './api.js';
import { ask, askType, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, SearchBox, SubNav, MeerMenu } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { Kolommen, Meter } from './Grafiek.jsx';

const gb = (x, d = 1) => (x == null ? '-' : `${Number(x).toLocaleString('nl-NL', { minimumFractionDigits: d, maximumFractionDigits: d })} GB`);
const klein = (x) => (x == null ? '-' : x < 0.1 ? `${Math.round(x * 1000)} MB` : gb(x));
const kleur = (p) => (p == null ? 'mu' : p >= 90 ? 'r' : p >= 75 ? 'o' : 'g');
const weg = (o) => (o.sats || []).filter((s) => s.state === 'err').length;

export default function Orbi({ wissel }) {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState('');
  const [q, setQ] = useState('');
  const laad = (fresh) => api('ob.lijst', { fresh }, { quiet: !!d }).then(setD).catch((e) => setD((o) => (o?.orbis ? o : { error: e.message })));
  const bezig = !!d?.orbis?.some((o) => o.busy);
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setInterval(() => laad(false), bezig ? 3000 : 60000); return () => clearInterval(t); }, [bezig]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Orbi's ophalen..." /></div>;
  if (d.error) return <div className="klanten breed"><Msg kind="warn">{d.error}</Msg></div>;
  const os = d.orbis;
  const gek = os.find((o) => o.id === kies) || (os.length === 1 ? os[0] : null);
  const lijst = os.filter((o) => !q || `${o.companyName} ${o.name}`.toLowerCase().includes(q.toLowerCase()));
  const toevoegen = () => openModal((close) => <Gegevens close={close} component={d.component} />, { wide: true }).then((r) => { if (r) { setKies(r.id); laad(false); } });
  const uitval = os.reduce((s, o) => s + weg(o), 0);
  return (
    <div className="klanten breed">
      <Hero icon={Wifi} titel="Netgear Orbi" sub="Via een Windows-computer van de klant in hetzelfde netwerk. De Orbi hoeft niet open op internet."
        acties={<>{wissel}{d.directie && <Btn icon={Plus} onClick={toevoegen}>Orbi toevoegen</Btn>}<Btn icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></>}>
        <Kpi icon={Wifi} n={os.length} l="Orbi-netwerken" s="alle klanten" k="b" />
        <Kpi icon={Gauge} n={os.filter((o) => (o.pct || 0) >= 75).length} l="bijna door de data" s="75% of meer van vandaag" k={os.some((o) => (o.pct || 0) >= 75) ? 'o' : 'g'} />
        <Kpi icon={AlertTriangle} n={uitval} l="satellieten zonder verbinding" s="volgens de hoofd-Orbi" k={uitval ? 'r' : 'g'} />
      </Hero>
      {!d.component && <ComponentHulp />}
      {!os.length ? <Uitleg directie={d.directie} /> : os.length === 1 ? <Detail key={gek.id} o={gek} d={d} herlaad={() => laad(false)} /> : (
        <div className="dc-raster">
          <div className="card dc-klanten">
            <SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." />
            <div className="list dc-klantlijst" style={{ marginTop: 8 }}>{lijst.map((o) => (
              <div key={o.id} className={`li dc-org${gek?.id === o.id ? ' on' : ''}`} onClick={() => setKies(o.id)}>
                <span className={`un-stip ${o.error || o.points.some((p) => p.level === 'err') ? 'err' : o.points.length ? 'warn' : 'ok'}`} />
                <span className="m"><b>{o.companyName}</b><div className="hint" style={{ margin: 0 }}>{o.name}{o.model ? ` · ${o.model}` : ''}</div></span>
                {o.busy ? <Chip k="b">bezig</Chip> : o.pct != null && <Chip k={kleur(o.pct)}>{o.pct}% data</Chip>}
              </div>))}</div>
          </div>
          <div className="dc-rechts">{gek ? <Detail key={gek.id} o={gek} d={d} herlaad={() => laad(false)} /> : <Card title="Kies links een klant" icon={Wifi} />}</div>
        </div>)}
    </div>);
}

function ComponentHulp() {
  const kopieer = async () => { const r = await act('ob.script', {}); if (r) navigator.clipboard.writeText(r.text).then(() => toast('Script gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e')); };
  return (
    <Msg kind="warn"><b>Eenmalig klaarzetten in Datto RMM.</b> Maak een component: Automation &gt; Components &gt; Create Component &gt; Scripts &gt; PowerShell. Naam precies <b>Justdata Orbi</b>,
      met twee variabelen (String, leeg): <b>Actie</b> en <b>Verzoek</b>. Plak het script en kies daarna Vernieuwen.
      <div className="btns" style={{ marginTop: 8 }}><Btn s icon={Copy} onClick={kopieer}>Script kopiëren</Btn></div></Msg>);
}

function Uitleg({ directie }) {
  return (
    <Card title="Eerste Orbi toevoegen" icon={Wifi}>
      <div className="hint" style={{ marginTop: 0 }}>Dit heb je nodig:</div>
      <ol className="dty-stappen">
        <li>Een Windows-computer met Datto RMM bij de klant, op hetzelfde netwerk en die overdag aanstaat.</li>
        <li>Het lokale adres van de hoofd-Orbi. Dat is de standaardgateway van die computer, vaak 192.168.1.1.</li>
        <li>Het beheerwachtwoord van de Orbi (gebruiker admin).</li>
      </ol>
      <div className="hint">{directie ? 'Kies daarna hierboven Orbi toevoegen.' : 'De directie voegt de Orbi toe.'}</div>
    </Card>);
}

// ---------------------------------------------------------------- een Orbi-netwerk
function Detail({ o, d, herlaad }) {
  const [x, setX] = useState(null);
  const [tab, setTab] = useState('overzicht');
  const [tik, setTik] = useState(0);   // D11: Opnieuw na een fout
  useEffect(() => { let weg_ = false; api('ob.status', { id: o.id }, { quiet: true }).then((r) => { if (!weg_) setX(r); }).catch((e) => { if (!weg_) setX({ fout: e.message }); }); return () => { weg_ = true; }; }, [o.id, !!o.busy, o.readAt, o.today, tik]);
  const doe = async (actie, body, msg) => { const r = await act(actie, { id: o.id, ...body }, { msg }); if (r) herlaad(); return r; };
  const vast = !!o.busy || o.state !== 'gekoppeld';
  const st = x?.stand;
  const herstart = async () => {
    if (await ask(`Orbi van ${o.companyName} herstarten?\n\nDe klant heeft dan ongeveer vijf minuten geen internet en geen wifi. Daarna kijkt de app of de Orbi en de satellieten terug zijn.`, 'Herstarten', true)) doe('ob.herstart', {}, 'Herstart starten...');
  };
  const wijzig = () => openModal((close) => <Gegevens close={close} o={o} component={d.component} />, { wide: true }).then((r) => r && herlaad());
  const verwijder = async () => { if (await askType(`De Orbi van ${o.companyName} uit de app halen? Aan de Orbi zelf verandert niets.`, 'VERWIJDER', 'Uit de app halen')) doe('ob.weg', {}, 'Weghalen...'); };
  return (<>
    <div className="card dty-kop">
      <div className="m"><h3>{o.companyName}</h3><div className="hint" style={{ margin: 0 }}>{[o.name, o.model, o.address, `via ${o.deviceName}`, o.readAt && `uitgelezen ${o.readAt}`].filter(Boolean).join(' · ')}</div></div>
      <div className="dty-knoppen">
        <Btn s icon={RefreshCw} disabled={vast} onClick={() => doe('ob.lezen', {}, 'Uitlezen starten...')}>Uitlezen</Btn>
        {/* v2.159: herstarten, gegevens en weghalen onder Meer (zoals bij DrayTek) */}
        <MeerMenu items={[
          { icon: Power, label: 'Herstarten', disabled: vast, onClick: herstart },
          { icon: Pencil, label: 'Gegevens', hidden: !d.directie, disabled: !!o.busy, onClick: wijzig },
          { icon: Trash2, label: 'Weghalen', v: 'd', hidden: !d.directie, disabled: !!o.busy, title: 'Uit de app halen', onClick: verwijder },
        ]} />
      </div>
    </div>
    {o.busy && <div className="pf-opdrachten"><div className="pf-opdracht"><RefreshCw size={13} className="spin-ic" /><b>{o.busy.tekst}</b><span>{o.busy.seconds} s, duurt {{ herstart: 'ongeveer 6 minuten', meten: 'een paar minuten', koppelen: 'een paar minuten' }[o.busy.soort] || 'meestal 30 tot 90 seconden'}</span></div></div>}
    {o.error && !o.busy && <Msg kind="warn"><b>{o.error.at}:</b> {o.error.tekst}</Msg>}
    {o.points.map((p) => <Msg key={p.text} kind={p.level === 'err' ? 'err' : 'warn'}><div className="dty-balk"><span>{p.text}</span>
      {p.actie === 'meter' && <Btn s v="p" disabled={vast} onClick={() => doe('ob.meter', {}, 'Datameter aanzetten...')}>Datameter aanzetten</Btn>}</div></Msg>)}
    {o.state !== 'gekoppeld' ? (!o.busy && <Msg kind="info">Deze Orbi is nog niet gekoppeld. {d.directie ? 'Kies Gegevens, vul het wachtwoord in en kies Opslaan en koppelen.' : 'De directie kan hem koppelen.'}</Msg>)
      : !x ? <Loading text="Gegevens ophalen..." /> : x.fout ? <Msg kind="warn"><div className="dty-balk"><span>{x.fout}</span><Btn s icon={RefreshCw} onClick={() => { setX(null); setTik((n) => n + 1); }}>Opnieuw</Btn></div></Msg> : !st ? <Msg kind="info">Deze Orbi is gekoppeld, maar nog niet uitgelezen. Kies Uitlezen.</Msg> : <>
        <SubNav value={tab} onChange={setTab} items={[['overzicht', 'Data en Orbi\'s', Activity], ['waaraan', 'Waaraan gaat de data', Laptop], ['apparaten', 'Apparaten', Users, st?.clients?.length]]} />
        {tab === 'overzicht' ? <Overzicht x={x} st={st} /> : tab === 'waaraan' ? <Waaraan x={x} vast={vast} meet={() => doe('ob.meten', {}, 'Meten starten...')} /> : <Apparaten x={x} st={st} vast={vast} doe={doe} />}
      </>}
  </>);
}

function Overzicht({ x, st }) {
  const dagen = x.days.slice(Math.max(0, x.days.findIndex((y) => y.gb != null)));   // dagen van voor het koppelen weglaten (die zijn niet 0)
  const over = x.today == null ? null : Math.max(0, x.limitGb - x.today);
  return (<>
    <Card title="Dataverbruik" icon={Gauge} right={x.pct != null && <Chip k={kleur(x.pct)}>{x.pct >= 100 ? 'bundel op' : `nog ${gb(over)} over vandaag`}</Chip>}>
      {x.today == null ? <div className="hint" style={{ marginTop: 0 }}>Vandaag is nog niet gemeten.</div> : (
        <div className="ob-data">
          <Meter pct={Math.min(100, x.pct)} label={`${gb(x.today)} van ${gb(x.limitGb, 0)}`} kleur={x.pct >= 90 ? 'rd' : x.pct >= 75 ? 'or' : 'gr'} maat={180} />
          <div><Kolommen labels={dagen.map((y) => `${Number(y.day.slice(8))}-${Number(y.day.slice(5, 7))}`)} reeksen={[{ naam: 'Verbruik', kleur: 'hd', waarden: dagen.map((y) => y.gb || 0) }]} hoogte={190} dec={0} eenheid="" />
            <div className="hint" style={{ margin: 0 }}>GB per dag, hooguit de laatste 14 dagen. De app waarschuwt bij 75, 90 en 100% van {gb(x.limitGb, 0)} in de bel en per mail.</div></div>
        </div>)}
      {st?.meter?.today && <div className="dty-feiten" style={{ marginTop: 10 }}>
        <span><small>Vandaag binnen</small><b>{gb(st.meter.today.down / 1000)}</b></span><span><small>Vandaag naar buiten</small><b>{gb(st.meter.today.up / 1000)}</b></span>
        {st.meter.month && <span><small>Deze maand</small><b>{gb((st.meter.month.down + st.meter.month.up) / 1000, 0)}</b></span>}</div>}
    </Card>
    <Card title="Orbi's" icon={Wifi}>
      <div className="ob-net">
        <div className="ob-kast"><b><Router size={16} /> {st.main.name}</b><span className="ob-sta">hoofd-Orbi, bereikbaar</span>
          <small>{[st.main.model, st.main.version].filter(Boolean).join(' · ')}</small><small>{st.main.clients} apparaten{st.main.uptime ? ` · al ${st.main.uptime.replace('days', 'dagen').replace('day', 'dag').replace(/ (\d\d):(\d\d):\d\d$/, ' en $1:$2 uur')} aan` : ''}</small>
          {st.main.cpu != null && <small>processor {st.main.cpu}%{st.main.mem != null ? ` · geheugen ${st.main.mem}%` : ''}</small>}</div>
        {st.satellites.map((s) => (
          <div key={s.mac} className={`ob-kast ${s.state}`}><b><Wifi size={16} /> {s.name}</b><span className="ob-sta">{s.text}</span>
            <small>{[s.model, s.version].filter(Boolean).join(' · ')}</small><small>{s.state === 'err' ? (s.since ? `sinds ${s.since}` : '') : `${s.clients} apparaten${s.signal != null ? ` · signaal ${s.signal}%` : ''}${s.via ? ` · via ${s.via}` : ''}`}</small><small>{s.ip}</small></div>))}
      </div>
      {!st.satellites.length && <div className="hint">{st.missing.includes('satellieten') ? 'Deze Orbi geeft de stand van de satellieten niet door.' : 'Er zijn geen satellieten gevonden.'}</div>}
    </Card>
  </>);
}

function Waaraan({ x, vast, meet }) {
  const u = x.usage;
  return (
    <Card title="Waaraan gaat de data" icon={Laptop} right={<Btn s icon={RefreshCw} disabled={vast} onClick={meet}>Nu meten</Btn>}>
      <div className="hint" style={{ marginTop: 0 }}>De Orbi telt alleen het totaal. Daarom meet de app op elke Windows-computer van de klant hoeveel elk programma vandaag gebruikte. Telefoons, tv's en andere apparaten zijn niet los te meten en staan samen onder Overige apparaten.</div>
      {!u ? <Msg kind="info">Vandaag is er nog niet gemeten. De app meet overdag elke drie uur vanzelf, of kies Nu meten.</Msg> : (<>
        <div className="dty-feiten" style={{ marginTop: 10 }}>
          <span><small>Gemeten om</small><b>{u.at}</b></span><span><small>Totaal volgens de Orbi</small><b>{gb(u.total)}</b></span>
          <span><small>Windows-computers samen</small><b>{gb(u.sum)}</b></span><span><small>Overige apparaten</small><b>{u.rest == null ? '-' : gb(u.rest)}</b></span></div>
        {u.total != null && u.sum > u.total && <div className="hint">De computers tellen ook verkeer binnen het eigen netwerk mee, zoals bestanden van een server. Daarom komen ze samen hoger uit dan de Orbi.</div>}
        {u.apps.length > 0 && <><h4 className="kopje">Meeste data per programma</h4><div className="ob-app" style={{ paddingLeft: 2 }}>{u.apps.map((a) => [<span key={a.name}>{a.name}</span>, <b key={`${a.name}b`}>{klein(a.gb)}</b>])}</div></>}
        <h4 className="kopje">Per computer</h4>
        {u.computers.map((c) => (
          <details key={c.name} className="ob-pc"><summary><Laptop size={15} /><span><b>{c.name}</b>{c.user ? <span className="hint" style={{ margin: 0 }}> {c.user.split('\\').pop()}</span> : null}</span>{c.error ? <span className="hint" style={{ margin: 0 }}>{c.error}</span> : null}<b>{c.gb == null ? '-' : klein(c.gb)}</b></summary>
            {c.apps.length > 0 && <div className="ob-app">{c.apps.map((a) => [<span key={a.name}>{a.name}</span>, <b key={`${a.name}b`}>{klein(a.gb)}</b>])}</div>}</details>))}
      </>)}
    </Card>);
}

function Apparaten({ x, st, vast, doe }) {
  const [q, setQ] = useState('');
  const res = st.reserved?.items || [];
  const bij = (m) => res.find((r) => r.mac === m);
  const rijen = [...st.clients.map((k) => ({ ...k, on: true })), ...res.filter((r) => !st.clients.some((k) => k.mac === r.mac)).map((r) => ({ ...r, via: '', ap: '', on: false }))]
    .filter((k) => !q || `${k.name} ${k.ip} ${k.mac} ${k.ap} ${k.model || ''}`.toLowerCase().includes(q.toLowerCase()));
  const zet = async (k) => { const r = await openModal((close) => <Vast k={k} huidig={bij(k.mac)} st={st} close={close} />); if (r) doe('ob.vast', { mac: k.mac, name: r.name, ip: r.ip }, 'Vast IP-adres instellen...'); };
  const haalWeg = async (k) => { if (await ask(`Vast IP-adres ${bij(k.mac).ip} van ${k.name || k.mac} weghalen? Het apparaat krijgt daarna weer een wisselend adres.`, 'Weghalen', true)) doe('ob.vast', { mac: k.mac, name: k.name, remove: true }, 'Vast IP-adres weghalen...'); };
  return (
    <Card title="Verbonden apparaten" icon={Users} right={st.reserved && <Chip k="b">{res.length} vast IP</Chip>}>
      {!st.reserved && <Msg kind="info">De lijst met vaste IP-adressen is bij deze Orbi niet te lezen. Instellen gaat dan via de beheerpagina, met Meekijken op {x.deviceName}.</Msg>}
      <SearchBox value={q} onChange={setQ} placeholder="Zoek naam, IP-adres of Orbi..." />
      <div className="dty-tabel" style={{ marginTop: 8 }}><table>
        <thead><tr><th>Apparaat</th><th>IP-adres</th><th>Verbonden met</th><th>Signaal</th><th>MAC-adres</th><th /></tr></thead>
        <tbody>{rijen.map((k) => { const r = bij(k.mac); return (
          <tr key={k.mac}><td><b>{k.name || 'Onbekend apparaat'}</b>{k.model ? <div className="hint" style={{ margin: 0 }}>{k.model}</div> : null}</td>
            <td>{k.ip}{r && <> <Chip k="b">{r.ip === k.ip ? 'vast' : `wordt ${r.ip}`}</Chip></>}</td><td>{k.on ? `${k.ap}${k.via ? ` (${k.via})` : ''}` : 'nu niet verbonden'}</td>
            <td>{k.on && k.via !== 'kabel' && k.signal != null ? `${k.signal}%` : '-'}</td><td style={{ whiteSpace: 'nowrap' }}>{k.mac}</td>
            <td style={{ whiteSpace: 'nowrap' }}>{st.reserved && <span className="btns" style={{ margin: 0 }}><Btn s icon={Link2} disabled={vast} onClick={() => zet(k)}>{r ? 'Wijzigen' : 'Vast IP'}</Btn>{r && <Btn s disabled={vast} onClick={() => haalWeg(k)}>Weghalen</Btn>}</span>}</td></tr>); })}</tbody>
      </table></div>
      {!rijen.length && <div className="hint">Geen apparaten gevonden.</div>}
    </Card>);
}

function Vast({ k, huidig, st, close }) {
  const [ip, setIp] = useState(huidig?.ip || k.ip || '');
  const [name, setName] = useState(huidig?.name || k.name || '');
  return (<>
    <h3>Vast IP-adres voor {k.name || k.mac}</h3>
    <label className="f" htmlFor="ob-ip">IP-adres</label><input id="ob-ip" type="text" value={ip} onChange={(e) => setIp(e.target.value)} autoFocus />
    <label className="f" htmlFor="ob-naam">Naam in de Orbi</label><input id="ob-naam" type="text" maxLength={32} value={name} onChange={(e) => setName(e.target.value)} />
    <div className="hint">De Orbi deelt adressen uit van {st.reserved.from || '?'} tot {st.reserved.to || '?'}. Een ander adres gaat pas in als het apparaat opnieuw verbinding maakt. De app controleert daarna in de Orbi of het goed staat.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!/^\d+\.\d+\.\d+\.\d+$/.test(ip.trim())} onClick={() => close({ ip: ip.trim(), name: name.trim() })}>Instellen</Btn></div>
  </>);
}

// ---------------------------------------------------------------- toevoegen of wijzigen (directie)
function Gegevens({ close, o, component }) {
  const [v, setV] = useState(o ? { id: o.id, companyId: o.companyId, companyName: o.companyName, name: o.name, address: o.address, deviceUid: o.deviceUid, deviceName: o.deviceName, limitGb: o.limitGb, password: '' }
    : { companyId: null, companyName: '', name: 'Orbi', address: '192.168.1.1', deviceUid: '', deviceName: '', limitGb: 20, password: '' });
  const [q, setQ] = useState('');
  const [bedrijven, setBedrijven] = useState([]);
  const [pcs, setPcs] = useState(null);
  useEffect(() => {
    if (v.companyId != null || q.trim().length < 2) { setBedrijven([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setBedrijven(r.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q, v.companyId]);
  useEffect(() => {
    if (v.companyId == null) return;
    setPcs(null);
    api('rmm.siteapparaten', { companyId: v.companyId, companyName: v.companyName }, { quiet: true }).then((r) => setPcs((r.devices || []).filter((x) => /windows/i.test(x.os || '')))).catch(() => setPcs([]));
  }, [v.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const moetWw = !o || o.state !== 'gekoppeld' || o.address !== v.address.trim() || o.deviceUid !== v.deviceUid;
  const opslaan = async () => { const r = await act('ob.opslaan', { ...v, address: v.address.trim() }, { msg: 'Opslaan...' }); if (r) { toast(v.password ? 'Opgeslagen. De app legt nu de verbinding; dat duurt een paar minuten.' : 'Opgeslagen.', 'g'); close(r); } };
  return (<>
    <h3>{o ? 'Gegevens van de Orbi' : 'Orbi toevoegen'}</h3>
    {!component && <ComponentHulp />}
    <div className="ob-form">
      <div className="heel"><label className="f" htmlFor="ob-klant">Klant</label>{v.companyId != null ? <div className="pf-gekozen">{v.companyName} {!o && <button type="button" className="un-link" onClick={() => setV({ ...v, companyId: null, deviceUid: '' })}>wijzigen</button>}</div> : <>
        <input id="ob-klant" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek het bedrijf in Autotask..." />
        <div className="list" style={{ maxHeight: 180, overflow: 'auto' }}>{bedrijven.map((b) => <div key={b.id} className="li" onClick={() => setV({ ...v, companyId: b.id, companyName: b.name })}><span className="m"><b>{b.name}</b></span></div>)}</div></>}</div>
      <div className="heel"><label className="f" htmlFor="ob-pc">Windows-computer bij de klant</label>
        {v.companyId == null ? <div className="hint" style={{ margin: 0 }}>Kies eerst de klant.</div> : !pcs ? <Loading /> : !pcs.length ? <Msg kind="warn">Deze klant heeft geen Windows-computers in Datto RMM.</Msg> : (
          <select id="ob-pc" value={v.deviceUid} onChange={(e) => { const s = pcs.find((p) => p.uid === e.target.value); setV({ ...v, deviceUid: s?.uid || '', deviceName: s?.name || '' }); }}>
            <option value="">Kies een computer...</option>{pcs.map((p) => <option key={p.uid} value={p.uid}>{p.name}{p.online ? '' : ' (nu uit)'}{p.user ? ` · ${p.user.split('\\').pop()}` : ''}{p.ip ? ` · ${p.ip}` : ''}</option>)}</select>)}
        <div className="hint">Kies een vaste computer die overdag aanstaat, geen laptop die mee naar huis gaat.</div></div>
      <div><label className="f" htmlFor="ob-adres">Lokaal adres van de Orbi</label><input id="ob-adres" type="text" value={v.address} onChange={z('address')} /></div>
      <div><label className="f" htmlFor="ob-grens">Databundel per dag (GB)</label><input id="ob-grens" type="text" inputMode="decimal" value={v.limitGb} onChange={z('limitGb')} /></div>
      <div><label className="f" htmlFor="ob-nm">Naam</label><input id="ob-nm" type="text" value={v.name} onChange={z('name')} /></div>
      <div><label className="f" htmlFor="ob-ww">Beheerwachtwoord van de Orbi</label><input id="ob-ww" type="password" autoComplete="new-password" value={v.password} onChange={z('password')} placeholder={moetWw ? '' : 'leeg laten = niet wijzigen'} /></div>
    </div>
    <div className="hint">Het wachtwoord gaat versleuteld naar {v.deviceName || 'de gekozen computer'} en wordt alleen daar bewaard, beveiligd door Windows. Het staat niet in Datto en niet in de app.</div>
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={v.companyId == null || !v.deviceUid || !v.address.trim() || (moetWw && !v.password) || !component} onClick={opslaan}>{v.password ? 'Opslaan en koppelen' : 'Opslaan'}</Btn></div>
  </>);
}
