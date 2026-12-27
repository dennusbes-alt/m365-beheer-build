// Microsoft 365 > Apparaten > Standaardinrichting Mac: Macs van een klant vanzelf laten inrichten (mstd.*, v2.165). Zelfde opbouw als Standaard.jsx (Windows).
import { useEffect, useRef, useState } from 'react';
import { AppWindow, BadgeCheck, CheckCircle2, CircleAlert, CircleDashed, ClipboardCheck, Cloud, Copy, Download, ExternalLink, FileUp, Fingerprint, Flame, Globe, Laptop, Link2, LockKeyhole, Mail, MonitorCheck, Plus, RefreshCw, Rocket, ShieldCheck, Sparkles, Store, Timer, UserCheck } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { Btn, Check, Field, Kies, Loading, Picker, datum } from '../ui.jsx';
import { Hero, Kpi } from '../Rijk.jsx';
import { toonKlus } from '../Klus.jsx';
import { useInrichtingRapport } from './InrichtingRapport.jsx';

const ICOON = { nieuw: Rocket, portal: Store, sso: Fingerprint, updates: RefreshCw, naleving: BadgeCheck, rmm: MonitorCheck, edr: ShieldCheck, office: AppWindow, edge: Globe, filevault: LockKeyhole, firewall: Flame, slot: Timer, onedrive: Cloud, officebeleid: Mail, edgebeleid: UserCheck };
const STAAT = { ok: ['ok', 'In orde'], deels: ['deels', 'Deels geregeld'], mist: ['mist', 'Nog inrichten'], anders: ['anders', 'Wijkt af'], onbekend: ['anders', 'Niet te lezen'] };
const P_IC = { ok: CheckCircle2, anders: CircleAlert, onbekend: CircleAlert };
const UITLEG = { Basis: 'Macs klaarzetten, laten inloggen en bijhouden', Datto: 'Beheer op afstand en beveiliging', Apps: 'Staan vanzelf op elke Mac', Instellingen: 'Wat de app voor de gebruiker regelt' };
const kopieer = (t, wat) => navigator.clipboard?.writeText(t).then(() => toast(`${wat} gekopieerd.`, 'g')).catch(() => toast('Kopiëren lukte niet.', 'r'));
const meer = (n, een, veel) => `${n} ${n === 1 ? een : veel}`;

const STAPPEN = `Zo komt je Mac in beheer. Het duurt ongeveer 10 minuten en je bestanden blijven gewoon staan.

1. Open Safari en ga naar https://aka.ms/EnrollMyMac. De app Bedrijfsportal wordt gedownload. Open het bestand en installeer de app.
2. Open Bedrijfsportal (in de map Programma's) en log in met je werkaccount.
3. Klik op Begin en volg de stappen. Bij "Beheerprofiel installeren" opent Systeeminstellingen. Dubbelklik daar op het profiel, klik op Installeer en vul het wachtwoord van je Mac in.
4. Ga terug naar Bedrijfsportal en klik op Gereed.
5. Rechtsboven verschijnt na een tijdje de melding "Registratie vereist". Klik daarop en log nog één keer in met je werkaccount.
6. Vraagt de Mac om FileVault aan te zetten? Klik dan op Schakel nu in.

Lukt iets niet? Bel de servicedesk van Justdata.`;

function Punt({ p }) {
  const I = P_IC[p.s] || CircleDashed;
  return <li className={p.s}><I size={15} /><span>{p.text}{p.why && <small>{p.why}</small>}</span></li>;
}

function Deel({ d, inrichten, edrUitleg }) {
  const I = ICOON[d.key] || ClipboardCheck;
  const [k, l] = STAAT[d.state];
  const open = d.points.filter((p) => p.s !== 'ok');
  const goed = d.points.filter((p) => p.s === 'ok');
  return (
    <article className={`stdi-deel ${k}`}>
      <header><span className="stdi-ic"><I size={19} /></span><b>{d.title}</b><em>{l}</em></header>
      <p>{d.what}</p>
      {open.length > 0 && <ul>{open.map((p) => <Punt key={p.text} p={p} />)}</ul>}
      <footer>
        {goed.length > 0 && <details><summary>{goed.length === 1 ? '1 punt in orde' : `${goed.length} punten in orde`}</summary><ul>{goed.map((p) => <Punt key={p.text} p={p} />)}</ul></details>}
        {d.key === 'edr' ? d.state !== 'ok' && <Btn s onClick={edrUitleg}>Zo regel je dit</Btn>
          : d.todo > 0 ? <Btn s onClick={() => inrichten([d.key])}>Inrichten</Btn>
            : d.key === 'nieuw' && d.state === 'ok' && <Btn s onClick={() => inrichten(['nieuw', 'sso'])}>Aanpassen</Btn>}
      </footer>
    </article>);
}

// ---------------------------------------------------------------- koppeling met Apple
function Bestand({ ext, tekst, onLees }) {
  const inp = useRef(null);
  const [naam, setNaam] = useState('');
  const lees = async (f) => { if (!f) return; if (f.size > 200000) { toast('Dit bestand is te groot.', 'r'); return; } setNaam(f.name); onLees(await f.text()); };
  return (<><input ref={inp} type="file" accept={ext} hidden onChange={(e) => { lees(e.target.files[0]); e.target.value = ''; }} />
    <Btn icon={FileUp} onClick={() => inp.current.click()}>{naam || tekst}</Btn></>);
}
const Stap = ({ n, titel, children }) => <section className="mstd-stap"><i>{n}</i><div><b>{titel}</b>{children}</div></section>;
const Site = ({ url, children }) => <Btn s icon={ExternalLink} onClick={() => act('open.url', { url })}>{children}</Btn>;
const Akkoord = ({ v, zet }) => <Check checked={v} onChange={zet}>De klant vindt het goed dat Microsoft en Apple gegevens van de Macs uitwisselen (zoals serienummer en gebruiker)</Check>;

function Certificaat({ d, close }) {
  const c = d.cert; const verleng = !!c.expires;
  const [akkoord, setAkkoord] = useState(false);
  const [pad, setPad] = useState('');
  const [mail, setMail] = useState(c.appleId);
  const [pem, setPem] = useState('');
  const maak = async () => { const r = await act('mstd.cert.csr', { consent: akkoord }, { msg: 'Aanvraag maken...' }); if (r) setPad(r.path); };
  const klaar = async () => { if (await act('mstd.cert.zet', { appleId: mail, pem }, { msg: 'Certificaat instellen...' })) { toast('Het Apple-certificaat staat goed. Het is een jaar geldig.', 'g'); close(true); } };
  return (<>
    <h3>{verleng ? 'Apple-certificaat verlengen' : 'Apple-certificaat instellen'}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Hiermee geeft Apple toestemming om de Macs van deze klant te beheren. Inloggen bij Apple doe je zelf; de rest regelt de app.</div>
    {verleng && <Msg kind="warn">Log bij Apple in met dezelfde account als vorig jaar{c.appleId && <>: <b>{c.appleId}</b></>}. Met een andere account raken alle Macs hun beheer kwijt.</Msg>}
    <Stap n="1" titel="Aanvraag maken">
      {!c.consent && <Akkoord v={akkoord} zet={setAkkoord} />}
      <Btn s icon={Download} disabled={!c.consent && !akkoord} onClick={maak}>Aanvraagbestand maken</Btn>
      {pad && <small>Opgeslagen: {pad}</small>}
    </Stap>
    <Stap n="2" titel="Certificaat ophalen bij Apple">
      <p>{verleng ? 'Kies bij het bestaande certificaat voor Renew.' : 'Gebruik een Apple-account van het bedrijf (bijvoorbeeld beheer@), niet van een medewerker. Kies Create a Certificate.'} Upload het aanvraagbestand en download het certificaat (.pem).</p>
      <Site url="https://identity.apple.com/pushcert/">identity.apple.com openen</Site>
    </Stap>
    <Stap n="3" titel="Certificaat inleveren">
      <Field label="Apple-account waarmee je was ingelogd" value={mail} onChange={setMail} placeholder="beheer@bedrijf.nl" />
      <Bestand ext=".pem,.cer,.crt" tekst="Certificaat kiezen (.pem)" onLees={setPem} />
    </Stap>
    <div className="foot"><Btn onClick={() => close(false)}>Later afmaken</Btn><Btn v="p" icon={CheckCircle2} disabled={!pem || !mail.trim()} onClick={klaar}>Instellen</Btn></div>
  </>);
}

function Business({ d, t, close }) {
  const verleng = !!t?.expires;
  const [akkoord, setAkkoord] = useState(false);
  const [id, setId] = useState(t?.id || '');
  const [pad, setPad] = useState('');
  const [mail, setMail] = useState(t?.appleId || d.cert.appleId || '');
  const [token, setToken] = useState('');
  const start = async () => { const r = await act('mstd.ade.start', { id, appleId: mail, consent: akkoord }, { msg: 'Sleutel maken...' }); if (r) { setId(r.id); setPad(r.path); } };
  const klaar = async () => { if (await act('mstd.ade.token', { id, appleId: mail, token }, { msg: 'Koppeling afmaken...' })) { toast('Apple Business is gekoppeld. De Macs worden nu opgehaald.', 'g'); close(true); } };
  return (<>
    <h3>{verleng ? 'Koppeling met Apple Business verlengen' : 'Apple Business koppelen'}</h3>
    <div className="hint" style={{ marginTop: 0 }}>Nieuwe Macs melden zich daarna vanzelf bij de klant. De klant heeft een gratis account op business.apple.com nodig (Apple controleert het bedrijf eerst, dat kan een paar dagen duren).</div>
    {!verleng && <Stap n="1" titel="Sleutel maken">
      <Field label="Apple-account voor Apple Business" value={mail} onChange={setMail} placeholder="beheer@bedrijf.nl" />
      {!id && <Akkoord v={akkoord} zet={setAkkoord} />}
      <Btn s icon={Download} disabled={!mail.trim() || (!id && !akkoord)} onClick={start}>Sleutel maken</Btn>
      {pad && <small>Opgeslagen: {pad}</small>}
    </Stap>}
    <Stap n={verleng ? '1' : '2'} titel="Token ophalen bij Apple">
      <p>{verleng ? 'Ga naar Devices > Management Services, kies de dienst voor Intune en daarna Actions > Download Token.'
        : 'Ga naar Devices > Management Services > Connect external device management. Geef de naam Intune, upload de sleutel en download de token (.p7m). Zet daarna de Macs op deze dienst, en kies hem als standaard voor nieuwe Macs.'}</p>
      <Site url="https://business.apple.com/">business.apple.com openen</Site>
    </Stap>
    <Stap n={verleng ? '2' : '3'} titel="Token inleveren">
      {verleng && <Field label="Apple-account waarmee je was ingelogd" value={mail} onChange={setMail} />}
      <Bestand ext=".p7m" tekst="Token kiezen (.p7m)" onLees={setToken} />
    </Stap>
    <div className="foot"><Btn onClick={() => close(!!pad)}>Later afmaken</Btn><Btn v="p" icon={CheckCircle2} disabled={!id || !token || !mail.trim()} onClick={klaar}>{verleng ? 'Verlengen' : 'Koppelen'}</Btn></div>
  </>);
}

const A_STAAT = { ok: ['ok', 'In orde'], bijna: ['deels', 'Bijna verlopen'], verlopen: ['anders', 'Verlopen'], mist: ['mist', 'Nog instellen'], wacht: ['mist', 'Nog afmaken'], onbekend: ['anders', 'Niet te lezen'] };
function Apple({ d, laad }) {
  const open = async (V, p) => { if (await openModal((close) => <V d={d} close={close} {...p} />, { wide: true })) laad(true); };
  const c = d.cert; const [ck, cl] = A_STAAT[c.state];
  const tot = (x) => (x.state === 'verlopen' ? `Verlopen op ${datum(x.expires)}` : `Geldig tot ${datum(x.expires)}${x.state === 'bijna' ? `, nog ${meer(x.days, 'dag', 'dagen')}` : ''}`);
  const sync = async (t) => { if (await act('mstd.ade.sync', { id: t.id }, { msg: 'Macs ophalen...' })) { toast('Het ophalen is gestart. Over een paar minuten staan nieuwe Macs erbij.', 'g'); laad(true); } };
  return (<section className="stdi-groep"><h3>Koppeling met Apple<small>Eén keer instellen per klant, daarna elk jaar verlengen</small></h3>
    <div className="stdi-raster">
      <article className={`stdi-deel ${ck}`}>
        <header><span className="stdi-ic"><BadgeCheck size={19} /></span><b>1. Apple-certificaat</b><em>{cl}</em></header>
        <p>{c.expires ? <>{tot(c)}{c.appleId && <>, met Apple-account <b>{c.appleId}</b></>}.</> : c.error || 'Zonder dit certificaat kan geen enkele Mac worden beheerd.'}</p>
        <footer>{c.state !== 'onbekend' && <Btn s v={c.state === 'ok' ? '' : 'p'} onClick={() => open(Certificaat)}>{c.expires ? 'Verlengen' : 'Instellen'}</Btn>}</footer>
      </article>
      {(d.ade.length ? d.ade : [null]).map((t) => { const [k, l] = A_STAAT[t ? t.state : d.adeError ? 'onbekend' : 'mist']; const kan = ['ok', 'bijna', 'verlopen'].includes(c.state); return (
        <article key={t?.id || 'geen'} className={`stdi-deel ${k}`}>
          <header><span className="stdi-ic"><Link2 size={19} /></span><b>2. Apple Business</b><em>{l}</em></header>
          <p>{t?.expires ? <>{tot(t)}. {meer(t.devices, 'apparaat', 'apparaten')} in Apple Business{t.synced && <>, opgehaald op {datum(t.synced)}</>}.</> : d.adeError || 'Laat nieuwe Macs zichzelf inrichten zodra ze worden aangezet. Alleen nodig voor nieuwe of gewiste Macs.'}</p>
          <footer>{t?.expires && t.state !== 'verlopen' && <Btn s icon={RefreshCw} onClick={() => sync(t)}>Macs ophalen</Btn>}
            {!d.adeError && <Btn s v={t?.state === 'ok' || !kan ? '' : 'p'} disabled={!kan} title={kan ? '' : 'Stel eerst het Apple-certificaat in'} onClick={() => open(Business, { t })}>{t?.expires ? 'Verlengen' : t ? 'Afmaken' : 'Koppelen'}</Btn>}</footer>
        </article>); })}
    </div>
  </section>);
}

// ---------------------------------------------------------------- inrichten
function Keuzes({ delen, d, close }) {
  const [sel, setSel] = useState(delen);
  const [proef, setProef] = useState(false);
  const [groep, setGroep] = useState(null);
  const [groepen, setGroepen] = useState(null);
  const [admin, setAdmin] = useState(!!d.admin);
  const [tel, setTel] = useState(d.phone || '');
  const [site, setSite] = useState(d.datto.length === 1 ? d.datto[0].uid : '');
  const [ade, setAde] = useState(false);
  const [keus, setKeus] = useState({});   // alleen wat de collega zelf heeft omgezet
  useEffect(() => { if (proef && !groepen) api('groups.list', { fresh: false }, { quiet: true }).then((r) => setGroepen(r.groups.filter((g) => ['M365', 'Beveiliging', 'Dynamisch'].includes(g.type)))).catch(() => setGroepen([])); }, [proef, groepen]);
  const gekozen = d.parts.filter((p) => sel.includes(p.key));
  const titel = Object.fromEntries(d.parts.map((p) => [p.key, p.title]));
  const wijktAf = (x) => gekozen.some((p) => p.points.some((q) => q.s === 'anders' && q.pid === x.id));
  const oud = d.existing.filter((x) => x.covers.some((k) => sel.includes(k)) && wijktAf(x)).map((x) => {
    const rest = x.covers.filter((k) => !sel.includes(k)).map((k) => titel[k]);
    return { ...x, rest, uit: keus[x.id] ?? (!rest.length && !x.extra) };
  });
  const rechten = sel.includes('nieuw') || sel.includes('sso');
  const fout = (sel.includes('nieuw') && tel.replace(/\D/g, '').length < 8) || (sel.includes('rmm') && !site);
  return (<>
    <h3>Macs inrichten</h3>
    <div className="hint" style={{ marginTop: 0 }}>De app zet elk gekozen onderdeel klaar in Intune. Macs halen het daarna vanzelf op, meestal binnen een paar uur.</div>
    {delen.length > 1 && <><label className="f">Wat inrichten</label><div className="stdi-keus">{d.parts.filter((p) => delen.includes(p.key)).map((p) => <Check key={p.key} checked={sel.includes(p.key)} onChange={(v) => setSel(v ? [...sel, p.key] : sel.filter((x) => x !== p.key))}>{p.title}</Check>)}</div></>}
    {gekozen.some((p) => p.key !== 'nieuw') && <>
      <label className="f">Voor wie</label>
      <div className="btns"><Kies on={!proef} onClick={() => setProef(false)}>Alle Macs</Kies><Kies on={proef} onClick={() => setProef(true)}>Eerst een proefgroep</Kies></div>
      {proef && (groep ? <div className="hint">Alleen voor <b>{groep.l}</b>. <button type="button" className="linkknop" onClick={() => setGroep(null)}>Andere groep</button>. Bevalt het, voer dit dan nog een keer uit voor alle Macs. Nieuwe Macs geldt altijd voor iedereen.</div>
        : groepen ? <><div className="hint">Kies een groep met medewerkers (niet met apparaten), anders werkt Inloggen met Microsoft niet.</div><Picker items={groepen.map((g) => ({ v: g.id, l: g.name, s: g.type }))} placeholder="Zoek een groep..." height={150} onPick={setGroep} /></> : <Loading text="Groepen ophalen..." />)}
    </>}
    {rechten && <>
      <label className="f">De medewerker is op een nieuwe Mac</label>
      <div className="btns"><Kies on={!admin} onClick={() => setAdmin(false)}>Gewone gebruiker</Kies><Kies on={admin} onClick={() => setAdmin(true)}>Beheerder</Kies></div>
      <div className="hint">{admin ? 'De medewerker kan zelf alles installeren en wijzigen.' : 'Voor installaties is Justdata nodig. Er komt een verborgen beheerdersaccount op de Mac, met per Mac een eigen wachtwoord. Dat staat in Intune bij het apparaat, onder Passwords and keys.'} Op Macs die al in gebruik zijn verandert er niets aan de rechten.</div>
    </>}
    {sel.includes('nieuw') && <Field label="Telefoonnummer van de servicedesk" value={tel} onChange={setTel} placeholder="Staat op de Mac als er bij het instellen iets misgaat" />}
    {sel.includes('nieuw') && d.adeOther && <Check checked={ade} onChange={setAde}>Vervang het profiel &apos;{d.adeOther}&apos; dat nieuwe Macs nu krijgen</Check>}
    {sel.includes('rmm') && (d.datto.length > 1 ? <>
      <label className="f">Bij welke site in Datto RMM horen de Macs?</label>
      <div className="btns">{d.datto.map((s) => <Kies key={s.uid} on={site === s.uid} onClick={() => setSite(s.uid)}>{s.name}</Kies>)}</div>
      {!site && <div className="hint">Deze klant heeft meer dan één site. Kies er een.</div>}
    </> : d.datto.length === 1 && <div className="hint">Datto RMM: zakelijke Macs komen bij <b>{d.datto[0].name}</b>. Waar Datto al op staat, verandert niets.</div>)}
    {oud.length > 0 && !proef && <>
      <label className="f">Wat er nu al staat en afwijkt ({oud.length})</label>
      <div className="stdi-oud">{oud.map((x) => (
        <div key={x.id} className={x.uit ? '' : 'houd'}>
          <div><b>{x.name}</b><small>Regelt voor {x.who}: {x.covers.map((k) => titel[k]).join(', ')}</small>
            {(x.rest.length > 0 || x.extra > 0) && <small className={x.uit ? 'let' : ''}>{x.uit ? 'Dit stopt dan ook: ' : 'Regelt ook: '}{[...x.rest, ...(x.extra ? [meer(x.extra, 'andere instelling', 'andere instellingen')] : [])].join(' en ')}</small>}
            {!x.uit && <small>Blijft aan. De app slaat over wat hierin al is geregeld, dus dat blijft afwijken.</small>}</div>
          <select aria-label={`Wat doen met ${x.name}`} value={x.uit ? 'uit' : 'houd'} onChange={(e) => setKeus({ ...keus, [x.id]: e.target.value === 'uit' })}><option value="uit">Vervangen</option><option value="houd">Laten staan</option></select>
        </div>))}</div>
      <div className="hint">Vervangen: eerst staat het nieuwe klaar, dan gaat het oude uit. Het oude profiel blijft in Intune staan en kan daar weer worden toegewezen.</div>
    </>}
    {proef && d.existing.length > 0 && <div className="hint">Bij een proefgroep blijft alles aan wat er al is.</div>}
    {gekozen.length > 0 && <details className="stdi-merkt" open={delen.length === 1}><summary>Wat merkt de medewerker hiervan?</summary><ul>{gekozen.map((p) => <li key={p.key}><b>{p.title}</b>{p.notice}</li>)}</ul></details>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Sparkles} disabled={!sel.length || fout || (proef && !groep)}
      onClick={() => close({ parts: sel, target: proef ? { groupId: groep.v, name: groep.l } : null, admin, phone: tel, site, adeReplace: ade, off: proef ? [] : oud.filter((x) => x.uit).map((x) => x.id) })}>{sel.length === 1 ? 'Inrichten' : `${sel.length} onderdelen inrichten`}</Btn></div>
  </>);
}

// ---------------------------------------------------------------- bestaande Macs
function Toevoegen({ d, close }) {
  const [t, setT] = useState('');
  const nrs = [...new Set(t.toUpperCase().split(/[\s,;]+/).filter(Boolean))];
  const meld = async () => {
    const r = await act('mstd.serie', { serials: nrs }, { msg: 'Aanmelden...' });
    if (r) { toast(r.failed.length ? `${meer(r.done, 'Mac', 'Macs')} aangemeld. Niet gelukt: ${r.failed.join(', ')}.` : `${meer(r.done, 'Mac', 'Macs')} aangemeld.`, r.failed.length ? 'r' : 'g'); if (!r.failed.length) setT(''); }
  };
  return (<>
    <h3>Een Mac toevoegen die al in gebruik is</h3>
    <div className="hint" style={{ marginTop: 0 }}>De Mac hoeft niet te worden gewist. De medewerker doet dit zelf en moet daarvoor beheerder van de Mac zijn.</div>
    {!['ok', 'bijna'].includes(d.cert.state) && <Msg kind="warn">Stel eerst het Apple-certificaat in, anders mislukt het toevoegen.</Msg>}
    <Stap n="1" titel="Serienummers aanmelden">
      <p>Dan telt de Mac meteen als zakelijk en komt Datto RMM er vanzelf op.{d.personalBlocked ? ' Bij deze klant is dit verplicht, want Macs van medewerkers zelf zijn geblokkeerd.' : ''} Het nummer staat op de Mac bij Apple-menu &gt; Over deze Mac.</p>
      <textarea rows={3} aria-label="Serienummers" value={t} onChange={(e) => setT(e.target.value)} placeholder="Eén serienummer per regel" />
      <Btn s icon={Plus} disabled={!nrs.length} onClick={meld}>{nrs.length > 1 ? `${nrs.length} Macs aanmelden` : 'Mac aanmelden'}</Btn>
    </Stap>
    <Stap n="2" titel="Uitleg naar de medewerker sturen">
      <pre className="mstd-uitleg">{STAPPEN}</pre>
      <Btn s icon={Copy} onClick={() => kopieer(STAPPEN, 'Uitleg')}>Uitleg kopiëren</Btn>
    </Stap>
    <div className="foot"><Btn v="p" onClick={() => close(null)}>Klaar</Btn></div>
  </>);
}

function Macs({ d, laad }) {
  const prive = d.macs.filter((m) => !m.company);
  const zakelijk = async (l) => {
    if (!await ask(`${l.length === 1 ? `'${l[0].name}' als zakelijke Mac` : `${l.length} Macs als zakelijk`} aanmerken?\n\nDaarna komt Datto RMM er vanzelf op en is de herstelsleutel van de schijf in Intune te zien. Doe dit alleen bij Macs van het bedrijf.`, 'Zakelijk maken')) return;
    const r = await act('mstd.zakelijk', { ids: l.map((m) => m.id) }, { msg: 'Aanpassen...' });
    if (r) { toast(r.failed.length ? `Niet gelukt: ${r.failed.join(', ')}.` : 'Aangepast.', r.failed.length ? 'r' : 'g'); laad(true); }
  };
  return (<section className="stdi-groep"><h3>Macs van deze klant<small>{d.macs.length ? `${d.macs.length} in Intune${d.datto.length ? `, ${d.inRmm} in Datto RMM` : ''}` : 'Nog geen Macs in Intune'}</small></h3>
    <div className="btns"><Btn icon={Plus} onClick={() => openModal((close) => <Toevoegen d={d} close={close} />, { wide: true })}>Bestaande Mac toevoegen</Btn>
      {prive.length > 1 && <Btn onClick={() => zakelijk(prive)}>Alle {prive.length} privé-Macs zakelijk maken</Btn>}</div>
    {d.macs.length > 0 && <div className="mstd-macs">{d.macs.map((m) => (
      <div key={m.id}><span><b>{m.name}</b><small>{m.user || 'geen gebruiker'} · {m.serial}</small></span>
        <span className={m.old ? 'let' : ''}>macOS {m.os}{m.old && <small>te oud, minimaal {d.minMacos}</small>}</span>
        <span className={m.encrypted ? '' : 'let'}>{m.encrypted ? 'Versleuteld' : 'Niet versleuteld'}</span>
        <span className={m.compliant === 'noncompliant' ? 'let' : ''}>{{ compliant: 'Veilig', noncompliant: 'Voldoet niet', inGracePeriod: 'Voldoet nog niet' }[m.compliant] || 'Nog niet gecontroleerd'}</span>
        {m.company ? <span>Zakelijk</span> : <Btn s onClick={() => zakelijk([m])}>Zakelijk maken</Btn>}</div>))}</div>}
  </section>);
}

function EdrUitleg({ close }) {
  return (<>
    <h3>Datto EDR op Macs</h3>
    <div className="hint" style={{ marginTop: 0 }}>Datto zet EDR zelf op de Mac via het beleid in Datto RMM. Apple laat de laatste stap alleen door iemand achter de Mac doen.</div>
    <Stap n="1" titel="Datto RMM moet op de Mac staan"><p>Dat regelt het onderdeel Datto RMM hierboven. EDR werkt vanaf macOS 13.</p></Stap>
    <Stap n="2" titel="Beleid in Datto RMM aanzetten"><p>Zet bij het beleid voor Datto EDR van deze klant ook Macs aan. Staat er nog een ander antivirusprogramma op, haal dat er dan eerst af.</p></Stap>
    <Stap n="3" titel="Volledige schijftoegang aanzetten"><p>Op elke Mac één keer: Systeeminstellingen &gt; Privacy en beveiliging &gt; Volledige schijftoegang, en daar de onderdelen van Datto aanzetten. Dit kan ook terwijl je meekijkt.</p></Stap>
    <div className="foot"><Btn v="p" onClick={() => close(null)}>Sluiten</Btn></div>
  </>);
}

export default function MacStandaard() {
  const [d, setD] = useState(null);
  const rap = useInrichtingRapport('mac');
  const laad = (fresh) => api('mstd.stand', { fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => {
    laad(false);
    const klaar = (e) => { if (/Standaardinrichting Mac/.test(e.detail.titel || '')) laad(true); };
    window.addEventListener('jd-klus-klaar', klaar);
    return () => window.removeEventListener('jd-klus-klaar', klaar);
  }, []);
  if (!d) return <Loading text="Kijken wat er al goed staat voor de Macs van deze klant..." />;
  const ververs = <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw controleren</Btn>;
  const kop = (sub, acties, rest) => <Hero icon={Laptop} titel="Standaardinrichting Mac" sub={sub} acties={acties}>{rest}</Hero>;
  if (d.error) return <>{kop('Macs in één keer goed.', ververs)}<Msg kind="warn">{d.error}</Msg></>;
  if (!d.license.intune) return <>{kop('Macs in één keer goed.', ververs)}<Msg kind="info">Deze klant heeft geen licentie met Intune. Dat zit in Microsoft 365 Business Premium. Zodra die licentie er is, kan de app de Macs hier inrichten.</Msg></>;
  const todo = d.parts.filter((p) => p.todo > 0).map((p) => p.key);
  const goed = d.parts.filter((p) => p.state === 'ok').length;
  const veilig = d.macs.filter((m) => m.encrypted).length;
  const inrichten = async (delen) => {
    const b = await openModal((close) => <Keuzes delen={delen} d={d} close={close} />, { wide: true });
    if (!b) return;
    const k = await act('mstd.zet', b, { msg: 'Inrichten starten...' });
    if (!k) return;
    await toonKlus(k, { kolommen: [['tekst', 'Klaar']] });
    laad(true);
  };
  return (<>
    {kop(todo.length ? 'Zo richt Justdata elke Mac in. Wat nog ontbreekt, regelt de app in één keer.' : 'Alles wat de app kan inrichten, staat goed.',
      <>{todo.length > 0 && <Btn v="p" icon={Sparkles} onClick={() => inrichten(todo)}>{goed ? 'Ontbrekende onderdelen inrichten' : 'Alles inrichten'}</Btn>}{rap.knoppen}{ververs}</>, <>
        <Kpi icon={CheckCircle2} n={`${goed} van ${d.parts.length}`} l="onderdelen in orde" s={todo.length ? `${todo.length} in te richten` : 'niets meer te doen'} k={goed === d.parts.length ? 'g' : 'o'} />
        <Kpi icon={Laptop} n={d.devices} l={d.devices === 1 ? 'Mac in Intune' : 'Macs in Intune'} k="c" />
        <Kpi icon={LockKeyhole} n={d.devices ? `${veilig} van ${d.devices}` : '-'} l="schijven versleuteld" k={veilig === d.devices ? 'g' : 'o'} />
        {d.datto.length > 0 && <Kpi icon={MonitorCheck} n={d.inRmm} l="Macs in Datto RMM" k={d.inRmm < d.devices ? 'o' : 'b'} />}
      </>)}
    {rap.regel}
    <Apple d={d} laad={laad} />
    {d.unread.length > 0 && <Msg kind="info">Deze Mac-profielen kon de app niet beoordelen, kijk zelf of ze iets hiervan regelen: {d.unread.join(', ')}.</Msg>}
    {Object.entries(UITLEG).filter(([g]) => d.parts.some((p) => p.group === g)).map(([g, u]) => (
      <section key={g} className="stdi-groep"><h3>{g}<small>{u}</small></h3>
        <div className="stdi-raster">{d.parts.filter((p) => p.group === g).map((p) => <Deel key={p.key} d={p} inrichten={inrichten} edrUitleg={() => openModal((close) => <EdrUitleg close={close} />, { wide: true })} />)}</div>
      </section>))}
    {!d.parts.some((p) => p.group === 'Datto') && <div className="hint">Deze klant heeft geen site in Datto RMM, dus Datto RMM en Datto EDR staan er niet bij.</div>}
    <Macs d={d} laad={laad} />
  </>);
}
