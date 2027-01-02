// Pc-back-up (UniView Endpoint Backup) uitrollen op computers van een klant (backend h_uniuitrol). Vanuit Back-up, Servicedesk > Apparaten en een ticket.
// De uitrolcode van de klant bepaalt onder welke organisatie een computer komt; die maak je een keer per klant in UniView.
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, CircleDashed, CloudUpload, ExternalLink, KeyRound, Loader2, RefreshCw, Search, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { JobStatus } from './DattoJobs.jsx';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, dt } from './ui.jsx';

// x: {companyId, company} of {siteUid, site}; ticket {id, number}; kies = vooraf gekozen computers (uid)
export const pcBackup = (x = {}) => openModal((close) => <PcBackup {...x} close={close} />, { xl: true });

const ICOON = { ok: [CheckCircle2, '#1b8a55'], let: [AlertTriangle, '#a86400'], fout: [XCircle, '#c0392b'], bezig: [Loader2, '#1b7ea9'], geen: [CircleDashed, '#66788a'], elders: [CheckCircle2, '#66788a'] };
const mag = (d) => d.state !== 'ok' && d.state !== 'elders';

function KlantZoeken({ kies }) {
  const [q, setQ] = useState(''); const [r, setR] = useState(null); const tm = useRef(null);
  const zoek = (v) => {
    setQ(v); clearTimeout(tm.current);
    if (v.trim().length < 2) { setR(null); return; }
    tm.current = setTimeout(() => api('sd.bedrijven', { q: v }, { quiet: true }).then((x) => setR(x.companies || [])).catch((e) => { toast(e.message, 'e'); setR([]); }), 250);
  };
  return (
    <div className="pcb-klant">
      <label className="f" htmlFor="pcb-q">Voor welke klant?</label>
      <div className="ts-zoek"><Search size={14} /><input id="pcb-q" autoFocus value={q} onChange={(e) => zoek(e.target.value)} placeholder="Zoek klant..." /></div>
      {r && <div className="kio-sites">{r.slice(0, 12).map((b) => <button key={b.id} type="button" onClick={() => kies(b)}><b>{b.name}</b></button>)}{!r.length && <p>Geen klant gevonden.</p>}</div>}
    </div>);
}

function Code({ d, klaar, annuleer }) {
  const [org, setOrg] = useState(d.code?.org || d.orgSuggest || ''); const [token, setToken] = useState(''); const [bezig, setBezig] = useState(false);
  const bewaar = async () => {
    setBezig(true);
    const r = await act('bk.uitrol.code', { companyId: d.companyId, company: d.company, org: org.trim(), token: token.trim() }, { msg: 'Code bewaren...' });
    setBezig(false);
    if (r) { toast('Uitrolcode bewaard. Collega\'s kunnen hem nu ook gebruiken.', 'g'); klaar(); }
  };
  return (
    <div className="pcb-code">
      <b><KeyRound size={16} /> Uitrolcode van {d.company}</b>
      <p>Eenmalig per klant. Open UniView, ga naar <b>Endpoint Backup</b> en dan <b>Deployment Tokens</b>, en klik op <b>+ Deployment Tokens</b>. Kies de organisatie van deze klant, de opslaglocatie, de licentie voor pc&apos;s en het back-upbeleid. Kopieer de code en plak hem hier.</p>
      <div><Btn s icon={ExternalLink} onClick={() => act('open.url', { url: d.portal }, { nobusy: true, quiet: true })}>UniView openen</Btn></div>
      <label className="f" htmlFor="pcb-org">Organisatie in UniView</label>
      <input id="pcb-org" className="in" list="pcb-orgs" value={org} onChange={(e) => setOrg(e.target.value)} placeholder="Precies dezelfde organisatie als bij de code" />
      <datalist id="pcb-orgs">{d.orgs.map((o) => <option key={o} value={o} />)}</datalist>
      {org.trim() && !d.orgs.some((o) => o.toLowerCase() === org.trim().toLowerCase()) && <div className="hint">Deze organisatie staat (nog) niet in UniView. Controleer de naam, anders kan de app niet nagaan of de computers goed terechtkomen.</div>}
      <label className="f" htmlFor="pcb-token">Code</label>
      <input id="pcb-token" className="in" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Plak hier de code uit UniView" />
      <div className="btns" style={{ marginTop: 10 }}><Btn v="p" disabled={bezig || !org.trim() || !token.trim()} onClick={bewaar}>Bewaren</Btn>{annuleer && <Btn onClick={annuleer}>Annuleren</Btn>}</div>
    </div>);
}

function PcBackup({ companyId, company, siteUid, site, ticket, kies = [], close }) {
  const [wie, setWie] = useState(companyId != null || siteUid ? { companyId, company, siteUid, site } : null);
  const [d, setD] = useState(null); const [fout, setFout] = useState(''); const [bezig, setBezig] = useState(false);
  const [vink, setVink] = useState([]); const [q, setQ] = useState(''); const [alles, setAlles] = useState(false); const [wijzig, setWijzig] = useState(false); const [jobs, setJobs] = useState(null);
  const eerste = useRef(true);
  const laad = async (fresh = false) => {
    setBezig(true); setFout('');
    try {
      const r = await api('bk.uitrol', { ...wie, fresh }, { quiet: true });
      setD(r); setWijzig(false);
      if (eerste.current) { eerste.current = false; const mijn = r.devices.filter((x) => kies.includes(x.uid)); setVink(mijn.filter(mag).map((x) => x.uid)); if (mijn.some((x) => !mag(x))) setAlles(true); } else setVink((v) => v.filter((u) => r.devices.some((x) => x.uid === u && mag(x))));
    } catch (e) { setFout(e.message); }
    setBezig(false);
  };
  useEffect(() => { if (wie) laad(); }, [wie]); // eslint-disable-line react-hooks/exhaustive-deps
  const lijst = useMemo(() => (d?.devices || []).filter((x) => (alles || q || mag(x)) && (!q || `${x.name} ${x.user}`.toLowerCase().includes(q.trim().toLowerCase()))), [d, q, alles]);
  const kan = lijst.filter(mag).map((x) => x.uid);
  const start = async () => {
    const n = d.devices.filter((x) => vink.includes(x.uid));
    if (!await ask(`De pc-back-up wordt geïnstalleerd op ${n.length === 1 ? n[0].name : `${n.length} computers`} van ${d.company}:\n\n${n.slice(0, 15).map((x) => `• ${x.name}${x.user ? ` (${x.user.split('\\').pop()})` : ''}`).join('\n')}${n.length > 15 ? `\n• en nog ${n.length - 15}` : ''}\n\nZe komen in UniView onder "${d.code.org}". Elke computer gebruikt een licentie.`, 'Installeren', false, 'Pc-back-up installeren')) return;
    const r = await act('bk.uitrol.start', { companyId: d.companyId, company: d.company, devices: vink, ticketId: ticket?.id, ticketNumber: ticket?.number }, { msg: 'Installatie starten...' });
    if (!r) { laad(true); return; }
    if (r.errors?.length) toast(`Niet gestart: ${r.errors.slice(0, 4).join('; ')}`, 'e');
    if (r.jobs.length) setJobs(r.jobs);
  };
  const gevuld = d?.devices || []; const tel = (f) => gevuld.filter(f).length;
  return (
    <div className="pcb">
      <h3><CloudUpload size={19} style={{ verticalAlign: -3 }} /> Pc-back-up uitrollen{d ? `: ${d.company}` : ''}</h3>
      {!wie && <KlantZoeken kies={(b) => setWie({ companyId: b.id, company: b.name })} />}
      {wie && !d && !fout && <Loading text="Computers en back-ups vergelijken..." />}
      {fout && <Msg kind="warn">{fout}</Msg>}
      {jobs && <><Msg kind="info">De installatie loopt. Een computer die uit staat, volgt zodra hij aan gaat. Herstart de computer daarna een keer; vanaf dan worden alleen wijzigingen opgeslagen en is de back-up snel klaar.</Msg>
        <JobStatus jobs={jobs} /><div className="foot"><Btn onClick={() => { setJobs(null); laad(true); }}>Terug naar de lijst</Btn><Btn v="p" onClick={() => close(true)}>Sluiten</Btn></div></>}
      {d && !jobs && <>
        {!d.component && <Msg kind="warn"><b>Eenmalig in Datto RMM:</b> voeg het component &quot;{d.componentName}&quot; toe via Automation &gt; ComStore (zoek op Endpoint Backup). Klik daarna hier op Vernieuwen.</Msg>}
        {d.wrong && <Msg kind="err"><b>Verkeerde organisatie:</b> {d.wrong.name} staat in UniView onder &quot;{d.wrong.org}&quot;, maar hoort onder &quot;{d.code?.org || d.company}&quot;. Vul de goede code in; tot die tijd rolt de app bij deze klant niets uit. Haal de computer in UniView daar weg en installeer hem daarna opnieuw.</Msg>}
        {!d.code || wijzig ? <Code d={d} klaar={() => laad(true)} annuleer={d.code ? () => setWijzig(false) : null} />
          : <div className="pcb-org"><CheckCircle2 size={18} /><span>Computers komen in UniView onder <b>{d.code.org}</b><small>Code ingevuld{d.code.by ? ` door ${d.code.by}` : ''} op {dt(d.code.at)}</small></span><Btn s onClick={() => setWijzig(true)}>Andere code</Btn></div>}
        <div className="pcb-balk">
          <Chip k={tel((x) => x.state === 'geen') ? 'o' : 'g'}>{tel((x) => x.state === 'geen')} zonder back-up</Chip><Chip k="g">{tel((x) => x.state === 'ok')} in orde</Chip>
          <div className="ts-zoek"><Search size={14} /><input aria-label="Computer zoeken" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Computer of medewerker zoeken" /></div>
          <label className="bk-alles"><input type="checkbox" checked={alles} onChange={(e) => setAlles(e.target.checked)} />Ook wat al beveiligd is</label>
          <Btn s icon={RefreshCw} disabled={bezig} onClick={() => laad(true)}>{bezig ? 'Bezig...' : 'Vernieuwen'}</Btn>
        </div>
        {d.noBackupList && <div className="hint">Het back-upoverzicht is nog niet opgehaald. Computers met een back-up via Datto herkent de app daarna pas; open zo nodig eerst Back-up.</div>}
        {kan.length > 0 && <AllesVink ids={kan} value={vink} onChange={setVink} />}
        <div className="pcb-lijst">
          {lijst.map((x) => { const [I, kl] = ICOON[x.state]; return (
            <label key={x.uid} className={`pcb-rij${vink.includes(x.uid) ? ' gek' : ''}${mag(x) ? '' : ' uit'}`}>
              <input type="checkbox" disabled={!mag(x)} checked={vink.includes(x.uid)} onChange={(e) => setVink((v) => (e.target.checked ? [...v, x.uid] : v.filter((u) => u !== x.uid)))} />
              <span className="pcb-naam"><b>{x.name}</b>{x.isNew && <Chip k="b">nieuw</Chip>}<small>{[x.user?.split('\\').pop(), x.os, x.online ? 'online' : `laatst gezien ${x.lastSeen || 'onbekend'}`].filter(Boolean).join(' · ')}</small></span>
              <span className="pcb-stand"><I size={16} color={kl} className={x.state === 'bezig' ? 'draai' : undefined} />{x.text}</span>
            </label>); })}
          {!lijst.length && <p className="hint">{gevuld.length ? q ? 'Geen computer gevonden.' : 'Alle computers van deze klant hebben al een back-up.' : 'Van deze klant staan geen Windows-computers in Datto RMM. Installeer daar eerst de agent.'}</p>}
        </div>
        {(d.skipped.server > 0 || d.skipped.anders > 0) && <div className="hint">Niet in deze lijst: {[d.skipped.server && `${d.skipped.server} server(s), die hebben een andere licentie nodig`, d.skipped.anders && `${d.skipped.anders} apparaat/apparaten zonder Windows`].filter(Boolean).join('; ')}.</div>}
        <div className="foot"><Btn onClick={() => close(false)}>Sluiten</Btn><Btn v="p" icon={CloudUpload} disabled={!vink.length || !d.code || !d.component || !!d.wrong || wijzig} title={!d.code ? 'Vul eerst de uitrolcode in' : !d.component ? 'Voeg eerst het component toe in Datto RMM' : undefined} onClick={start}>Installeren op {vink.length || 0} computer(s)</Btn></div>
      </>}
      {fout && <div className="foot"><Btn onClick={() => close(false)}>Sluiten</Btn><Btn v="p" icon={RefreshCw} onClick={() => laad(true)}>Opnieuw proberen</Btn></div>}
    </div>);
}
