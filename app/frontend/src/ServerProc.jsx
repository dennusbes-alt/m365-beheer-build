// Stappen van de vaste procedure bij klanten met een server (backend h_svproc.py), gebruikt door TelProc.jsx:
// - ServerStap: serveraccount aanmaken of uitschakelen (opent het bestaande venster; de app volgt de server tot het klaar is)
// - ThuisStap: thuiswerken ja/nee (opent 'Thuiswerken regelen': VPN-gebruiker, .ovpn, .rdp en handleiding)
// - VpnWegStap: bij uit dienst de VPN-gebruiker verwijderen, als die er is
// - GegevensStap: alle inloggegevens van het ticket in een mail; de medewerker typt alleen nog een tekstje
import { useEffect, useState } from 'react';
import { Check as Vink, Eye, EyeOff, Laptop, Loader2, Mail, RefreshCw, Send, Server, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { GebruikerKiezen } from './Contact.jsx';
import { Msg, ask, toast } from './overlays.jsx';
import { doorgeven } from './store.jsx';
import { Btn, Loading } from './ui.jsx';

// Na een ander venster verder waar je was: de kaart in het ticket opent de procedure weer
const terug = (run) => { doorgeven.procedure = { ticketId: run.ticketId, runId: run.id }; window.dispatchEvent(new CustomEvent('jd-procedure')); };
const delen = (naam) => { const [given, ...rest] = String(naam || '').split(' '); return { given, sur: rest.join(' ') }; };
const omgeving = async (omg) => omg || await api('omg.lijst', {}, { quiet: true }).catch(() => null);
const Uitleg = ({ s }) => <ul>{s.uitleg.map((x) => <li key={x}>{x}</li>)}</ul>;

// 'Het is al geregeld of niet nodig': altijd met een korte toelichting, die komt op het ticket
function Anders({ vraag, label, voorbeeld, knop = 'Vastleggen', min = 8, doe, kinderen }) {
  const [x, setX] = useState(null);
  if (x === null) return <button type="button" className="linkknop" onClick={() => setX('')}>{vraag}</button>;
  return (
    <div className="telp-stop"><label className="f" htmlFor="sv-anders">{label}</label>
      <input type="text" id="sv-anders" value={x} onChange={(e) => setX(e.target.value)} autoFocus placeholder={voorbeeld} />{kinderen}
      <div className="btns"><Btn s onClick={() => setX(null)}>Annuleren</Btn><Btn s v="p" disabled={x.trim().length < min} onClick={() => doe(x.trim())}>{knop}</Btn></div></div>);
}

const duur = (n) => (n < 60 ? `${n} seconden` : `${Math.floor(n / 60)} min${n % 60 ? ` ${n % 60} s` : ''}`);

export function ServerStap({ s, run, t, omg, doe, kijk, dc, close }) {
  const uit = run.soort === 'uit';
  const v = run.server || {};
  const [sam, setSam] = useState('');
  const [kan, setKan] = useState(null);   // null = nog niet bekend
  useEffect(() => { omgeving(omg).then((o) => setKan(!!o && (o.server || []).includes(String(t.companyId)))); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const naar = async () => {
    const om = await omgeving(omg);
    const a = await import('./TicketActies.jsx');
    const vooraf = { ...delen(run.naam), email: run.email };
    close(true);
    await (uit ? a.uitDienst : a.nieuweGebruiker)(t, om, { runId: run.id, alleenServer: true, vooraf });
    terug(run);
  };
  const zelf = (
      <Anders vraag={uit ? 'Er is geen serveraccount, of het is al uitgeschakeld' : 'Het serveraccount is al gemaakt, of niet nodig'} label="Wat is de situatie? Dit komt op het ticket."
        voorbeeld={uit ? 'Bijv. medewerker werkte alleen in Microsoft 365' : 'Bijv. zelf aangemaakt op de server'} doe={(hoe) => doe('tel.proc.server', { sam, hoe }, 'Vastleggen...')}
        kinderen={!uit && <><label className="f" htmlFor="sv-sam">Gebruikersnaam op de server (als er een account is)</label><input type="text" id="sv-sam" value={sam} onChange={(e) => setSam(e.target.value)} /></>} />);
  if (v.bezig) return (
    <div className="telp-stap"><Msg kind="info"><Loader2 size={15} className="draai" /> <b>De server {uit ? 'schakelt' : 'maakt'} het account {v.sam} {uit ? 'uit' : 'aan'}.</b> Bezig: {duur(v.sec || 0)}. Meestal duurt het een halve tot twee minuten.
      {run.nu !== 'server' ? ' Je hoeft niet te wachten: ga hieronder verder met de volgende stap.' : ' De stap gaat vanzelf af; je kunt dit venster sluiten.'}</Msg>
      {dc?.online === false ? <Msg kind="warn"><b>{dc.name || v.dc || 'De server'} is volgens Datto RMM nu offline</b>{dc.seen ? ` (laatst gezien ${dc.seen})` : ''}. De opdracht wordt uitgevoerd zodra de server weer online is.</Msg>
        : v.sec > 180 && <Msg kind="warn"><b>Dit duurt langer dan normaal.</b> De opdracht is verstuurd, maar Datto RMM heeft nog geen uitslag{dc?.online ? ` van ${dc.name}, die wel online is` : ''}. Heb je haast? {uit ? 'Schakel het account dan zelf uit' : 'Kijk dan zelf of het account er staat'} op de server en leg dat hieronder vast.</Msg>}
      <div className="btns telp-knop"><button type="button" className="linkknop" onClick={kijk}>Nu kijken of het klaar is</button></div>
      {(dc?.online === false || v.sec > 180) && zelf}</div>);
  return (
    <div className="telp-stap">
      <Uitleg s={s} />
      {v.fout && <Msg kind="warn"><b>Het is op de server niet gelukt.</b> {v.fout}{/bestaat niet in het domein/i.test(v.fout) && (uit ? ' Klik op Opnieuw proberen en kies het account uit de lijst. Heeft de medewerker geen serveraccount, leg dat dan hieronder vast; daarna ga je verder met de volgende stap.' : ' Klik op Opnieuw proberen en kies de collega uit de lijst.')}</Msg>}
      {kan === false && <Msg kind="warn">De app weet nog niet op welke server dit moet. De directie stelt dat in bij Instellingen &gt; Datto RMM &gt; Klantomgevingen. Heb je het zelf op de server gedaan, leg dat dan hieronder vast.</Msg>}
      <div className="btns telp-knop"><Btn v="p" icon={Server} disabled={!kan} onClick={naar}>{v.fout ? 'Opnieuw proberen' : uit ? 'Serveraccount uitschakelen' : 'Serveraccount aanmaken'}</Btn></div>
      {zelf}
    </div>);
}

export function ThuisStap({ s, run, t, doe, close }) {
  const ja = async () => {
    const m = await import('./VpnMail.jsx');
    close(true);
    await m.vpnMailen({ ticket: t, procedure: { runId: run.id, naam: run.naam, sam: run.server?.sam || '' } });
    terug(run);
  };
  return (
    <div className="telp-stap">
      <Uitleg s={s} />
      <div className="telp-start">
        <button type="button" onClick={ja}><Laptop size={20} /><span><b>Ja, thuiswerken regelen</b><small>VPN-gebruiker, verbinding met de server en handleiding</small></span></button>
        <button type="button" onClick={() => doe('tel.proc.thuis', {}, 'Vastleggen...')}><Vink size={20} /><span><b>Nee, niet nodig</b><small>Verder met de inloggegevens</small></span></button>
      </div>
      <Anders vraag="De medewerker heeft al een VPN" label="Hoe is het geregeld? Dit komt op het ticket." voorbeeld="Bijv. VPN stond al op de laptop" doe={(reden) => doe('tel.proc.thuis', { reden }, 'Vastleggen...')} />
    </div>);
}

export function VpnWegStap({ s, run, doe, opnieuw }) {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState(null);   // null = voorstel van de app
  const [alle, setAlle] = useState(false);
  const [job, setJob] = useState(null);
  const laad = (vers = false) => api('tel.proc.vpn', { id: run.id, ticketId: run.ticketId, vers }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(true); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const bezig = d?.firewalls?.some((f) => f.busy);
  useEffect(() => { if (!bezig) return undefined; const x = setTimeout(() => laad(), 4000); return () => clearTimeout(x); }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (job?.state !== 'wacht') return undefined;
    const x = setTimeout(() => api('pf.job', { job: job.id }, { quiet: true }).then((r) => {
      const mis = r.result?.failed || [];
      if (r.state === 'klaar' && !mis.length) { setTimeout(opnieuw, 1500); setJob({ ...job, state: 'klaar' }); } else if (r.state !== 'wacht') setJob({ ...job, state: 'fout', error: r.error || mis.join('; ') || 'De opdracht is niet meer bekend.' });
      else setJob({ ...job, n: (job.n || 0) + 1 });
    }).catch(() => setJob({ ...job, n: (job.n || 0) + 1 })), 2000);
    return () => clearTimeout(x);
  }, [job]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Firewall van de klant bekijken..." />;
  const rijen = (d.firewalls || []).flatMap((f) => f.users.map((u) => ({ ...u, fw: f.id, key: `${f.id}|${u.name}`, waar: f.name })));
  const treffers = rijen.filter((u) => u.match);
  const gekozen = sel || (treffers.length === 1 ? treffers[0].key : '');
  const u = rijen.find((x) => x.key === gekozen);
  const toon = alle ? rijen : treffers;
  const bekend = d.firewalls?.length > 0 && d.firewalls.every((f) => f.known);
  const weg = async () => {
    if (!await ask(`VPN-gebruiker ${u.name}${u.descr ? ` (${u.descr})` : ''} verwijderen van ${u.waar}?\n\nHet certificaat gaat ook weg. De medewerker kan daarna niet meer thuis inloggen. Dit is niet terug te draaien.`, 'Verwijderen', true)) return;
    const r = await act('tel.proc.vpn.weg', { id: run.id, ticketId: run.ticketId, fw: u.fw, namen: [u.name] }, { msg: 'Versturen naar de firewall...' });
    if (r) setJob({ id: r.job, state: 'wacht', naam: u.name });
  };
  const geen = (reden = '') => doe('tel.proc.vpn.geen', { reden }, 'Vastleggen...');
  if (job && job.state !== 'fout') return <div className="telp-stap"><Msg kind="info"><Loader2 size={15} className="draai" /> <b>VPN-gebruiker {job.naam} wordt verwijderd.</b> Dat duurt meestal 1 tot 2 minuten. De stap gaat vanzelf af.</Msg></div>;
  return (
    <div className="telp-stap">
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {job?.error && <Msg kind="warn"><b>Verwijderen is niet gelukt.</b> {job.error}</Msg>}
      {d.firewalls?.map((f) => f.error && <Msg key={f.id} kind="warn">{f.name} kon niet worden uitgelezen: {f.error}</Msg>)}
      {d.firewalls && !d.firewalls.length && <Msg kind="warn">Voor deze klant is geen firewall gekoppeld in de app. Kijk zelf op de firewall of er een VPN-gebruiker is, en leg het hieronder vast.</Msg>}
      {bezig ? <Msg kind="info"><Loader2 size={15} className="draai" /> De app leest de firewall uit (30 tot 90 seconden).</Msg>
        : bekend && (treffers.length ? <p className="telp-intro"><b>Deze VPN-gebruiker hoort waarschijnlijk bij {run.naam}.</b> Controleer de naam en verwijder hem.</p>
          : <Msg kind="ok">Op de firewall staat geen VPN-gebruiker met de naam van {run.naam}.</Msg>)}
      {!bezig && toon.length > 0 && <div className="sv-lijst">{toon.map((x) => (
        <label key={x.key} className={x.key === gekozen ? 'on' : ''}><input type="radio" name="sv-vpn" checked={x.key === gekozen} onChange={() => setSel(x.key)} /><span><b>{x.name}</b><small>{[x.descr, x.waar, x.disabled && 'uitgeschakeld'].filter(Boolean).join(' · ')}</small></span></label>))}</div>}
      {!bezig && <div className="btns telp-knop">
        {u && <Btn v="p" icon={Trash2} onClick={weg}>{u.name} verwijderen</Btn>}
        {bekend && !treffers.length && !u && <Btn v="p" icon={Vink} onClick={() => geen()}>Klopt, er is geen VPN</Btn>}
        <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw bekijken</Btn>
        {rijen.length > toon.length && <button type="button" className="linkknop" onClick={() => setAlle(true)}>Alle VPN-gebruikers tonen ({rijen.length})</button>}</div>}
      {!bezig && (treffers.length > 0 || !bekend) && <Anders vraag="Er hoeft geen VPN-gebruiker weg" label="Hoe heb je dat gecontroleerd? Dit komt op het ticket." voorbeeld="Bijv. naamgenoot die nog wel in dienst is" doe={geen} />}
    </div>);
}

export function GegevensStap({ s, run, t, doe }) {
  const [d, setD] = useState(null);
  const [contactId, setContactId] = useState(t.contactId || null);
  const [tekst, setTekst] = useState('');
  const [toon, setToon] = useState(false);
  const [bezig, setBezig] = useState(false);
  const laad = () => api('tel.proc.gegevens', { id: run.id, ticketId: run.ticketId }, { quiet: true }).then((r) => setD(r.blokken.map((x) => ({ ...x, mee: true })))).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Inloggegevens van dit ticket ophalen..." />;
  const zet = (i, w) => setD(d.map((x, j) => (j === i ? { ...x, ...w } : x)));
  const mee = d.error ? [] : d.filter((x) => x.mee);
  const mist = !contactId ? 'Kies naar wie de mail gaat.' : !mee.length ? 'Kies minstens een onderdeel.' : mee.some((x) => !x.gebruiker.trim() || !x.wachtwoord.trim()) ? 'Vul de lege velden in, of haal het vinkje weg.' : '';
  const stuur = async () => {
    setBezig(true);
    try {
      const r = await doe('tel.proc.gegevens.mail', { contactId, tekst: tekst.trim(), blokken: mee.map(({ soort, gebruiker, wachtwoord, wijzigen }) => ({ soort, gebruiker, wachtwoord, wijzigen })) }, 'E-mail versturen...');
      if (r?.run) toast('Inloggegevens gemaild.', 'g');
    } finally { setBezig(false); }
  };
  return (
    <div className="telp-stap">
      <Uitleg s={s} />
      {d.error ? <Msg kind="warn">{d.error} <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Opnieuw</Btn></Msg> : <div className="sv-blokken">
        {d.map((x, i) => (
          <div key={x.soort} className={x.mee ? '' : 'uit'}>
            <label className="sv-kop"><input type="checkbox" checked={x.mee} onChange={(e) => zet(i, { mee: e.target.checked })} /><b>{x.titel}</b></label>
            <span><label className="f" htmlFor={`sv-g-${x.soort}`}>Gebruikersnaam</label><input type="text" id={`sv-g-${x.soort}`} value={x.gebruiker} disabled={!x.mee} onChange={(e) => zet(i, { gebruiker: e.target.value })} /></span>
            <span><label className="f" htmlFor={`sv-w-${x.soort}`}>Wachtwoord</label><input type={toon ? 'text' : 'password'} id={`sv-w-${x.soort}`} value={x.wachtwoord} disabled={!x.mee} autoComplete="off" onChange={(e) => zet(i, { wachtwoord: e.target.value })} placeholder="Niet gevonden op het ticket" /></span>
          </div>))}
        <button type="button" className="linkknop" onClick={() => setToon(!toon)}>{toon ? <EyeOff size={14} /> : <Eye size={14} />} Wachtwoorden {toon ? 'verbergen' : 'tonen'}</button>
      </div>}
      <GebruikerKiezen companyId={t.companyId} company={t.company} value={contactId} onChange={setContactId} label="Naar welke contactpersoon" leeg="Kies een contactpersoon" mailNodig />
      <label className="f" htmlFor="sv-tekst">Jouw tekst bovenaan de mail (optioneel)</label>
      <textarea id="sv-tekst" rows={3} value={tekst} onChange={(e) => setTekst(e.target.value)} style={{ width: '100%' }} placeholder={`Bijv. de laptop van ${run.naam} wordt donderdag gebracht.`} />
      <div className="hint">De aanhef, de gegevens en de uitleg staan er al in.{run.thuis?.user ? ' Het VPN-bestand en de handleiding zijn al apart gemaild; zo staat nooit alles in een bericht.' : ''}</div>
      <div className="btns telp-knop"><Btn v="p" icon={Send} disabled={!!mist || bezig} onClick={stuur}>Gegevens mailen</Btn>{mist && <span className="hint" style={{ margin: 0 }}><Mail size={13} /> {mist}</span>}</div>
      <Anders vraag="Al op een andere manier doorgegeven" label="Hoe en aan wie?" voorbeeld="Bijv. telefonisch aan de contactpersoon" min={5} knop="Gedaan" doe={(anders) => doe('tel.proc.gegevens.mail', { anders }, 'Vastleggen...')} />
    </div>);
}
