// Bewaking > Dark Web ID (v2.98): gelekte gegevens van klanten opvolgen. Dark Web ID maakt per nieuw lek een Autotask-ticket
// (met de vaste opbouw uit Instellingen > Dark Web ID en BullPhish ID); de app leest die tickets en helpt bij het opvolgen:
// risico en stand in Microsoft 365 bekijken, de gebruiker informeren en het ticket afronden met tijd, ook in een keer (Snel afhandelen).
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Building2, CheckCircle2, Copy, Eye, FileUp, KeyRound, Mail, RefreshCw, Search, ShieldAlert, Ticket, User, UserX, Zap } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Check, Chip, Loading, SearchBox } from './ui.jsx';
import { Hero, Kpi } from './Rijk.jsx';
import { naast, openBedrijf, openTicket } from './store.jsx';
import { naarM365 } from './koppelingen.js';
import { exportsInlezen } from './Importeren.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const RISICO = { hoog: ['Hoog', 'r'], middel: ['Middel', 'o'], laag: ['Laag', 'mu'] };
const RIJ = { hoog: 'critical', middel: 'medium', laag: 'low' };
const ERG = /keylog|phish|stealer|malware/i;   // gestolen door malware of phishing: actueel en gevaarlijk
const UITKOMST = [['geinformeerd', 'Gebruiker geinformeerd'], ['gereset', 'Wachtwoord gereset en gebruiker geinformeerd'], ['oud', 'Oud lek, wachtwoord al gewijzigd'],
  ['geen-account', 'Account bestaat niet (meer)'], ['geen-actie', 'Geen actie nodig']];

const uitleg = (e) => (e.kind.toLowerCase().startsWith('domain') ? 'Het domein van de klant komt voor in gelekte gegevens (bijvoorbeeld een lijst met adressen). Meestal informatief; bekijk of er specifieke adressen bij horen.'
  : e.kind.toLowerCase().startsWith('ip') ? 'Een IP-adres van de klant komt voor in gegevens op het dark web (bijvoorbeeld een botnet- of spamlijst). Laat controleren of er een besmet apparaat achter dat adres zit.'
    : e.password ? 'Het e-mailadres staat in een datalek, samen met een wachtwoord dat er (ooit) bij hoorde. Als de gebruiker dat wachtwoord ook voor Microsoft 365 of elders gebruikt, kan een aanvaller daarmee inloggen.'
      : 'Het e-mailadres staat in een datalek (zonder wachtwoord). Aanvallers gebruiken zulke lijsten voor gerichte phishing.');

export default function DarkWeb() {
  const [d, setD] = useState(null);
  const [dagen, setDagen] = useState(365);
  const [stand, setStand] = useState('open');
  const [risico, setRisico] = useState('');
  const [klant, setKlant] = useState('');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(null);
  const [st, setSt] = useState(null);
  const tm = useRef(null);
  const laad = (fresh) => {
    clearTimeout(tm.current);
    return api('dw.lijst', { days: dagen, fresh: !!fresh }, { quiet: true, achter: !fresh }).then(setD).catch((e) => setD({ error: e.message, leaks: [], customers: [], counts: {} }))
      .finally(() => { tm.current = setTimeout(() => { if (!document.hidden) laad(false); }, 300000); });
  };
  useEffect(() => { api('dw.status', {}, { quiet: true }).then(setSt).catch((e) => setSt({ problem: e.message })); }, []);
  useEffect(() => { setD(null); setSel([]); laad(false); return () => clearTimeout(tm.current); }, [dagen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Dark Web ID-lekken ophalen uit Autotask..." /></div>;
  const c = d.counts || {};
  const alle = d.leaks || [];
  const STAND = { open: (e) => e.open, nietgemaild: (e) => e.open && e.email && !e.handled?.mails?.length, klaar: (e) => !e.open, alle: () => true };
  const inStand = alle.filter(STAND[stand]);
  const lijst = inStand.filter((e) => (!risico || e.risk === risico) && (!klant || String(e.companyId) === klant)
    && (!q || `${e.value} ${e.company} ${e.origin} ${e.breach} ${e.source} ${e.number}`.toLowerCase().includes(q.toLowerCase())));
  const inlezen = async () => { if (await exportsInlezen()) { setD(null); laad(true); } };
  const gekozen = alle.filter((e) => sel.includes(e.ticketId) && e.open);   // al afgeronde lekken niet nog eens afhandelen
  const verder = () => { setSel([]); laad(true); };
  const snel = async (e) => {
    const r = await openModal((close) => <SnelAfhandelen e={e} close={close} />, { wide: true });
    if (r) { if (open === e.ticketId) setOpen(null); verder(); }
  };
  const bulk = async () => {
    const r = await openModal((close) => <Afhandelen items={gekozen} close={close} />, { wide: true });
    if (r) { setOpen(null); verder(); }
  };
  const n = (f) => alle.filter(f).length;
  return (
    <div className="klanten breed">
      <Hero icon={KeyRound} titel="Dark Web ID" sub={`Gelekte e-mailadressen en wachtwoorden van klanten, uit de tickets die Dark Web ID in Autotask maakt en uit ingelezen exports. Bijgewerkt ${d.at || ''}.`}
        acties={<>
          <select value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }} aria-label="Periode">{[30, 90, 180, 365, 730, 3650].map((x) => <option key={x} value={x}>{x === 3650 ? 'Alles' : x < 365 ? `Laatste ${x} dagen` : x === 365 ? 'Laatste jaar' : `Laatste ${x / 365} jaar`}</option>)}</select>
          {d.canImport && <Btn icon={FileUp} onClick={inlezen} title="Compromise List-exports van Dark Web ID inlezen (historie)">Exports inlezen</Btn>}
          <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></>}>
        <Kpi icon={KeyRound} n={c.high || 0} l="Wachtwoord gelekt (open)" k={c.high ? 'r' : 'g'} on={risico === 'hoog'} onClick={() => { setStand('open'); setRisico(risico === 'hoog' ? '' : 'hoog'); }} />
        <Kpi icon={Mail} n={c.notInformed || 0} l="Nog niet geinformeerd" k={c.notInformed ? 'o' : 'g'} on={stand === 'nietgemaild'} onClick={() => setStand(stand === 'nietgemaild' ? 'open' : 'nietgemaild')} />
        <Kpi icon={ShieldAlert} n={c.open || 0} l="Open lekken" k="b" on={stand === 'open' && !risico} onClick={() => { setStand('open'); setRisico(''); }} />
        <Kpi icon={User} n={c.people || 0} l="Personen" k="c" />
        <Kpi icon={Building2} n={c.customers || 0} l="Klanten" k="c" />
        <Kpi icon={CheckCircle2} n={c.done || 0} l="Afgerond" k="g" on={stand === 'klaar'} onClick={() => setStand(stand === 'klaar' ? 'open' : 'klaar')} />
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.error && !alle.length && <Msg kind="info">Geen lekken gevonden in deze periode. {st?.admin ? 'Is de Autotask-koppeling in Dark Web ID al ingesteld? Zie Instellingen > Dark Web ID en BullPhish ID.' : 'De app-beheerder stelt de koppeling in onder Instellingen > Dark Web ID en BullPhish ID.'}
        {d.canImport && <> Historie van voor de koppeling? <button type="button" className="linkknop" onClick={inlezen}>Lees de Compromise List-exports in</button>.</>}</Msg>}
      <div className="cd-balk px-klbalk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek e-mail, klant, bron, ticket..." /></div>
        <div className="rk-pills" style={{ margin: 0 }}>{[['open', 'Open'], ['nietgemaild', 'Nog niet geinformeerd'], ['klaar', 'Afgerond'], ['alle', 'Alles']].map(([k, l]) => <button type="button" key={k} className={stand === k ? 'on' : ''} onClick={() => setStand(k)}>{l}<span>{n(STAND[k])}</span></button>)}</div>
        <div className="rk-pills" style={{ margin: 0 }}>{[['', 'Elk risico'], ['hoog', 'Hoog'], ['middel', 'Middel'], ['laag', 'Laag']].map(([k, l]) => <button type="button" key={k} className={risico === k ? 'on' : ''} title={k === 'hoog' ? 'Wachtwoord gelekt' : k === 'laag' ? 'Domein of IP-adres' : undefined} onClick={() => setRisico(k)}>{l}{k && <span>{inStand.filter((e) => e.risk === k).length}</span>}</button>)}</div>
        {d.customers.length > 1 && <label className="px-sort"><Building2 size={14} /><select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ maxWidth: 260 }} aria-label="Klant">
          <option value="">Alle klanten</option>{d.customers.map((k) => <option key={k.companyId} value={String(k.companyId)}>{k.company} ({k.open} open{k.high ? `, ${k.high} hoog` : ''})</option>)}</select></label>}
      </div>
      <div className="sd-twee">
        <div>
          <div className="sdq-bulk">
            <AllesVink ids={lijst.map((e) => e.ticketId)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
            {sel.length > 0 && <><b>{sel.length} gekozen</b>{gekozen.length < sel.length && <span className="hint" style={{ margin: 0 }}>{sel.length - gekozen.length} al afgerond (wordt overgeslagen)</span>}
              <Btn s v="p" icon={CheckCircle2} disabled={!gekozen.length} onClick={bulk}>Afhandelen</Btn></>}
          </div>
          <div className="cd-lijst">
            {!lijst.length && alle.length > 0 && <div className="rk-leeg"><ShieldAlert size={34} /><b>Geen lekken in deze selectie</b><span>Kies een ander filter of wis het zoeken.</span></div>}
            {lijst.map((e) => (
              <div key={e.ticketId} className={`cd-kaart dw-kaart ${e.risk === 'hoog' ? 's-mislukt' : e.risk === 'middel' ? 's-tekenen' : ''}${e.open ? '' : ' s-getekend rustig'}${open === e.ticketId ? ' open' : ''}`}>
                <div className="cd-rij" onClick={() => setOpen(e.ticketId)}>
                  <input type="checkbox" checked={sel.includes(e.ticketId)} onClick={(x) => x.stopPropagation()} onChange={(x) => setSel((s) => (x.target.checked ? [...s, e.ticketId] : s.filter((k) => k !== e.ticketId)))} />
                  <span className={`dw-icoon r-${e.risk}`}>{e.password ? <KeyRound size={18} /> : <Mail size={18} />}</span>
                  <span className="cd-naam"><b style={{ wordBreak: 'break-all' }}>{e.value}</b>
                    <small>{e.company || 'onbekend bedrijf'}{(e.origin || e.breach || e.source) ? ` · ${e.origin || e.breach || e.source}` : ''}{e.foundText ? ` · gevonden ${e.foundText}` : ''}{!e.imported ? ` · ${e.number} · ${e.status}` : ''}</small></span>
                  <span className="dw-chips">
                    <Chip k={RISICO[e.risk][1]}>{RISICO[e.risk][0]}</Chip>
                    {e.password && <Chip k="r"><KeyRound size={11} /> wachtwoord</Chip>}{ERG.test(e.compromise || '') && <Chip k="r"><AlertTriangle size={11} /> {e.breach || e.compromise}</Chip>}{e.old && <Chip k="mu">oud lek</Chip>}
                    {e.imported && <Chip k="b" title="Uit een ingelezen Compromise List (geen Autotask-ticket)"><FileUp size={11} /> uit export</Chip>}
                    {e.handled?.mails?.length ? <Chip k="g" title={e.handled.mails.map((m) => `${m.at} door ${m.by}`).join('\n')}><Mail size={11} /> geinformeerd</Chip> : e.open && e.email && <Chip k="o">nog niet geinformeerd</Chip>}
                  </span>
                  {e.open && <span onClick={(x) => x.stopPropagation()}><Btn s icon={Zap} onClick={() => snel(e)} title="Gebruiker informeren en ticket afronden">Snel afhandelen</Btn></span>}
                </div>
              </div>))}
          </div>
        </div>
        <div>{open ? <Detail key={open} id={open} snel={snel} kies={setOpen} onKlaar={() => { setOpen(null); verder(); }} />
          : <div className="card" style={{ padding: 16 }}>
            <b>Zo werkt het</b>
            <ol className="siem-stappen">
              <li>Dark Web ID vindt een gelekt e-mailadres (en soms een wachtwoord) van een klant en maakt een Autotask-ticket.</li>
              <li>Kies het lek: de app toont het risico en controleert in Microsoft 365 of het account bestaat en of het wachtwoord na het lek is gewijzigd.</li>
              <li>Wachtwoord gelekt en niet gewijzigd? Reset het wachtwoord en trek de sessies in (Gebruiker in Microsoft 365).</li>
              <li><b>Snel afhandelen</b>: de gebruiker krijgt een nette uitleg per e-mail (namens jou; antwoorden komen in het ticket), en het ticket wordt afgerond met tijd op jouw naam.</li>
            </ol></div>}</div>
      </div>
    </div>);
}

function Detail({ id, snel, kies, onKlaar }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('dw.detail', { id, m365: true }, { quiet: true }).then(setD).catch((x) => setD({ error: x.message })); }, [id]);
  if (!d) return <div className="card" style={{ padding: 14 }}><Loading text="Lek ophalen en Microsoft 365 controleren..." /></div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const e = d.leak;
  const m = d.m365 || {};
  const rij = (l, w) => (w ? <div className="mk-rij"><span>{l}</span><b style={{ wordBreak: 'break-all' }}>{w}</b></div> : null);
  const advies = !e.email ? null : !m.checked ? null : !m.exists ? 'Het account bestaat niet (meer) in Microsoft 365: een oud adres, alias of gedeelde mailbox. Meestal geen actie nodig; rond het ticket af met "Account bestaat niet (meer)".'
    : m.pwAfterLeak ? `Het wachtwoord is na het lek gewijzigd (${m.pwChangedText}). Informeer de gebruiker zodat hij het oude wachtwoord ook elders wijzigt.`
      : e.password ? 'Het wachtwoord is sinds het lek niet gewijzigd. Advies: reset het Microsoft 365-wachtwoord, trek de sessies in en informeer de gebruiker.'
        : 'Geen wachtwoord in het lek. Informeer de gebruiker en wijs op phishing.';
  return (
    <div className={`card dw-detail risico-${e.risk}`} style={{ padding: 14 }}>
      <div className="headrow"><h3 style={{ margin: 0, wordBreak: 'break-all' }}>{e.value}</h3><Chip k={RISICO[e.risk][1]}>Risico {RISICO[e.risk][0].toLowerCase()}</Chip></div>
      <div className="hint">{e.company || 'geen Autotask-bedrijf'} · {e.kind} · {e.imported ? 'uit een ingelezen export (geen ticket)' : `ticket ${e.number} (${e.status})`}{e.assigned ? ` · ${e.assigned}` : ''}</div>
      {ERG.test(e.compromise || '') && <div className="dw-waarschuwing"><AlertTriangle size={16} /><div><b>{e.breach || e.compromise}</b><span>Deze gegevens zijn rechtstreeks van een apparaat of via een nepsite gestolen, dus meestal actueel. Behandel het als een overgenomen account: wachtwoord resetten, sessies intrekken en MFA controleren.</span></div></div>}
      <div className="siem-uitleg" style={{ marginTop: 8 }}>
        <div><label>Wat is dit?</label><p>{uitleg(e)}</p></div>
      </div>
      <div style={{ marginTop: 8 }}>
        {rij('Wachtwoord', e.password ? `${e.password}${e.criteria ? ` (${e.criteria})` : ''}` : 'niet in het lek')}
        {rij('Gelekt bij / herkomst', e.origin || e.breach)}{rij('Soort bron', e.source)}{rij('Gevonden op', e.foundText)}{rij('In Dark Web ID sinds', e.addedText)}
        {rij('Andere gegevens (PII)', e.pii)}
      </div>
      {!e.structured && <Msg kind="info">Dit ticket heeft (nog) niet de vaste opbouw; de app las wat hij kon. Zie Instellingen &gt; Dark Web ID en BullPhish ID voor de instelling in Dark Web ID.
        <details><summary className="hint">Omschrijving van het ticket</summary><pre style={{ whiteSpace: 'pre-wrap', fontSize: 12 }}>{e.raw}</pre></details></Msg>}
      {e.email && <div className="edr-blok">
        <b><User size={15} style={{ verticalAlign: -2 }} /> Microsoft 365</b>
        {!m.checked ? <div className="hint" style={{ margin: '4px 0' }}>{m.reason}</div>
          : !m.exists ? <div style={{ margin: '4px 0' }}><Chip k="mu"><UserX size={11} /> geen account met dit adres</Chip></div>
            : <div style={{ margin: '4px 0' }}>
              {rij('Account', `${m.name} (${m.upn})`)}{rij('Status', m.enabled ? 'actief' : 'uitgeschakeld')}
              {rij('Wachtwoord laatst gewijzigd', m.pwChangedText || 'onbekend')}
              <div style={{ marginTop: 4 }}>{m.pwAfterLeak ? <Chip k="g">wachtwoord na het lek gewijzigd</Chip> : e.password ? <Chip k="r">wachtwoord niet gewijzigd sinds het lek</Chip> : null}</div>
            </div>}
        {advies && <div className="siem-wie zelf" style={{ marginBottom: 0 }}><AlertTriangle size={16} /><div><b>Advies</b><span>{advies}</span></div></div>}
      </div>}
      {d.same.length > 0 && <div className="edr-blok"><b>Ook gevonden voor dit adres ({d.same.length})</b>
        {d.same.map((x) => <div key={x.ticketId} className="db-regel" role="button" onClick={() => (x.imported ? kies(x.ticketId) : openTicket(x.ticketId))}><span className="m"><b>{x.origin || x.breach || x.source || 'onbekende bron'}</b><small>{[x.foundText, x.imported ? 'uit export' : x.number, x.status].filter(Boolean).join(' · ')}</small></span></div>)}</div>}
      {e.handled && <Msg kind="ok">{e.handled.outcome ? `${UITKOMST.find(([k]) => k === e.handled.outcome)?.[1]} (${e.handled.by}, ${e.handled.at})` : ''}
        {e.handled.mails?.map((x) => <div key={x.at}>E-mail aan {x.to.join(', ')} door {x.by} op {x.at}</div>)}</Msg>}
      <div className="btns" style={{ marginTop: 12 }}>
        {e.open && <Btn v="p" icon={Zap} onClick={() => snel({ ...e, m365: m })} title="Gebruiker mailen, notitie en ticket afronden met tijd, in een keer">Snel afhandelen</Btn>}
        {e.email && m.exists && e.tid && <Btn icon={User} onClick={() => naarM365({ tid: e.tid, company: e.tenant || e.company, view: 'users', zoek: { soort: 'user', q: e.email } })} title="Wachtwoord resetten, sessies intrekken, MFA bekijken">Gebruiker in Microsoft 365</Btn>}
        {!e.imported && <Btn s icon={Ticket} {...naast('ticket', e.ticketId)} onClick={() => openTicket(e.ticketId)}>Ticket</Btn>}
        {e.companyId != null && <Btn s icon={Building2} {...naast('bedrijf', e.companyId)} onClick={() => openBedrijf(e.companyId)}>Bedrijf</Btn>}
        {e.open && <Btn s icon={CheckCircle2} onClick={async () => { if (await openModal((close) => <Afhandelen items={[e]} close={close} />, { wide: true })) onKlaar(); }}>Alleen afhandelen</Btn>}
      </div>
    </div>);
}

// Alles in een keer: e-mail aan de gebruiker (bewerkbaar), uitkomst, notitie en ticket afronden met tijd
function SnelAfhandelen({ e, close }) {
  const m = e.m365 || {};
  const [mailen, setMailen] = useState(!!e.email && m.exists !== false);
  const [reset, setReset] = useState(false);
  const [mail, setMail] = useState(null);
  const [mailFout, setMailFout] = useState('');
  const [poging, setPoging] = useState(0);
  const [uitkomst, setUitkomst] = useState(m.checked && !m.exists ? 'geen-account' : m.pwAfterLeak ? 'oud' : 'geinformeerd');
  const [note, setNote] = useState('');
  const [sluit, setSluit] = useState(!e.imported);
  const [min, setMin] = useState(10);
  const [bezig, setBezig] = useState(false);
  const [gemaild, setGemaild] = useState(false);   // D10: de mail is al verstuurd (bij opnieuw proberen niet nog eens)
  useEffect(() => {
    if (!e.email) return;
    setMailFout('');
    api('dw.mailvoorbeeld', { id: e.ticketId, reset, firstName: m.firstName }, { quiet: true }).then((r) => setMail((o) => ({ ...r, to: o?.to || r.to })))
      .catch((x) => setMailFout(x.message || 'De voorbeeldtekst kon niet worden opgehaald.'));
  }, [reset, poging]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (reset) setUitkomst('gereset'); }, [reset]);
  const zet = (k, w) => setMail((o) => ({ ...o, [k]: w }));
  const uitvoeren = async () => {
    setBezig(true);
    try {
      if (mailen && !gemaild) {
        const i = await act('dw.informeren', { ids: [e.ticketId], to: mail.to, subject: mail.subject, greeting: mail.greeting, text: mail.text }, { msg: 'Gebruiker mailen...' });
        if (!i) return;
        setGemaild(true);
        if (i.noteErrors?.length) toast(`De e-mail is verstuurd, maar niet alles is vastgelegd: ${i.noteErrors.join('; ')}`, 'o');
      }
      const r = await act('dw.afhandelen', { ids: [e.ticketId], outcome: uitkomst, note, close: sluit && !e.imported, minutes: min }, { msg: sluit ? 'Ticket afronden...' : 'Vastleggen...' });
      if (r) {
        const mis = (r.failed || []).map((x) => x.error || `ticket ${x.number || x.id}`);
        toast(`Afgehandeld${mailen ? ', gebruiker gemaild' : ''}${r.closed ? ', ticket afgerond' : ''}.${mis.length ? ` Ticket niet afgerond: ${mis.join('; ')}. Rond het ticket zelf af.` : ''}${r.noteErrors?.length ? ` Niet gelukt: ${r.noteErrors.join('; ')}` : ''}`, mis.length || r.noteErrors?.length ? 'o' : 'g');
        close(true);
      }
    } finally { setBezig(false); }
  };
  return (
    <>
      <h3><Zap size={18} style={{ verticalAlign: -3 }} /> Snel afhandelen: {e.value}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{e.company}{e.imported ? ' · uit een ingelezen export (de afhandeling wordt in de app vastgelegd)' : ` · ticket ${e.number}`}. Controleer de stappen en klik Uitvoeren.</div>
      {e.password && m.exists && !m.pwAfterLeak && <Msg kind="warn">Het wachtwoord is sinds het lek niet gewijzigd. Reset het eerst via <b>Gebruiker in Microsoft 365</b> (en trek de sessies in), en vink hieronder "wachtwoord gereset" aan.</Msg>}
      <div className="edr-blok">
        <Check checked={mailen} disabled={!e.email || gemaild} onChange={setMailen}><b>1. Gebruiker informeren per e-mail</b> (namens jou; antwoorden komen in het ticket){gemaild ? ' · is verstuurd' : ''}</Check>
        {mailen && mailFout && <Msg kind="warn">De e-mailtekst kon niet worden opgehaald: {mailFout} <button type="button" className="linkknop" onClick={() => setPoging((p) => p + 1)}>Opnieuw proberen</button></Msg>}
        {mailen && (!mail ? !mailFout && <Loading /> : <>
          <Check checked={reset} onChange={setReset}>Ik heb het Microsoft 365-wachtwoord gereset (zet een zin daarover in de e-mail)</Check>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 220 }}><label className="f">Aan</label><input value={mail.to} onChange={(x) => zet('to', x.target.value)} style={{ width: '100%' }} /></div>
            <div style={{ flex: 1, minWidth: 220 }}><label className="f">Aanhef</label><input value={mail.greeting} onChange={(x) => zet('greeting', x.target.value)} style={{ width: '100%' }} /></div>
          </div>
          <label className="f">Onderwerp</label><input value={mail.subject} onChange={(x) => zet('subject', x.target.value)} style={{ width: '100%' }} />
          <label className="f">Tekst</label><><textarea rows={9} value={mail.text} onChange={(x) => zet('text', x.target.value)} style={{ width: '100%' }} /><Schrijfhulp tekst={mail.text} soort={'klant'} titel={''} onVervang={(w) => zet('text', w)} /></>
        </>)}
      </div>
      <div className="edr-blok">
        <b>2. Uitkomst</b>
        <select value={uitkomst} onChange={(x) => setUitkomst(x.target.value)} style={{ width: '100%', marginTop: 4 }}>{UITKOMST.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <label className="f">Notitie (optioneel, komt op het ticket)</label>
        <input value={note} onChange={(x) => setNote(x.target.value)} placeholder="Bijv. sessies ingetrokken, MFA gecontroleerd" style={{ width: '100%' }} />
      </div>
      {!e.imported && <div className="edr-blok">
        <Check checked={sluit} onChange={setSluit}><b>3. Ticket afronden (Complete)</b> met tijd op jouw naam</Check>
        {sluit && <div className="btns" style={{ alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Tijd</span>
          <select value={min} onChange={(x) => setMin(+x.target.value)} style={{ width: 'auto' }}>{[5, 10, 15, 20, 30, 45, 60].map((n) => <option key={n} value={n}>{n} min</option>)}</select></div>}
      </div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={bezig || (mailen && !mail)} onClick={uitvoeren}>{bezig ? 'Bezig...' : 'Uitvoeren'}</button></div>
    </>);
}

function Afhandelen({ items, close }) {
  const [uitkomst, setUitkomst] = useState('geen-actie');
  const [note, setNote] = useState('');
  const metTicket = items.some((e) => !e.imported);
  const [sluit, setSluit] = useState(metTicket);
  const [min, setMin] = useState(5);
  return (
    <>
      <h3><CheckCircle2 size={18} style={{ verticalAlign: -3 }} /> {items.length === 1 ? `${items[0].value} afhandelen` : `${items.length} lekken afhandelen`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Zonder e-mail aan de gebruiker (gebruik daarvoor Snel afhandelen). Handig voor oude lekken, domein/IP-meldingen of adressen die niet meer bestaan.</div>
      <label className="f">Uitkomst</label>
      <select value={uitkomst} onChange={(x) => setUitkomst(x.target.value)} style={{ width: '100%' }}>{UITKOMST.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      <label className="f">Notitie</label>
      <><textarea rows={3} value={note} onChange={(x) => setNote(x.target.value)} placeholder="Wat heb je gecontroleerd?" style={{ width: '100%' }} /><Schrijfhulp tekst={note} soort={'notitie'} titel={''} onVervang={setNote} /></>
      {metTicket && <Check checked={sluit} onChange={setSluit}>Tickets afronden (Complete) met tijd op jouw naam{items.some((e) => e.imported) ? ' (lekken uit een export hebben geen ticket)' : ''}</Check>}
      {sluit && metTicket && <div className="btns" style={{ alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Tijd per ticket</span>
        <select value={min} onChange={(x) => setMin(+x.target.value)} style={{ width: 'auto' }}>{[0, 5, 10, 15, 30].map((n) => <option key={n} value={n}>{n ? `${n} min` : 'geen tijd'}</option>)}</select></div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={async () => { const r = await act('dw.afhandelen', { ids: items.map((e) => e.ticketId), outcome: uitkomst, note, close: sluit, minutes: min }, { msg: 'Afhandelen...' }); if (r) { const mis = (r.failed || []).map((x) => x.error || `ticket ${x.number || x.id}`); toast(`${r.ok} afgehandeld${r.closed ? `, ${r.closed} ticket(s) afgerond` : ''}.${mis.length ? ` Niet afgerond: ${mis.join('; ')}` : ''}${r.noteErrors?.length ? ` Niet gelukt: ${r.noteErrors.join('; ')}` : ''}`, mis.length || r.noteErrors?.length ? 'o' : 'g'); close(true); } }}>Afhandelen</button></div>
    </>);
}

// ---------------------------------------------------------------- Instellingen: koppeling in Dark Web ID
export function DarkWebKoppeling() {
  const [s, setS] = useState(null);
  const [prefix, setPrefix] = useState('');
  const [test, setTest] = useState(null);
  useEffect(() => { api('dw.status', {}, { quiet: true }).then((r) => { setS(r); setPrefix(r.prefix); }).catch((e) => setS({ problem: e.message })); }, []);
  if (!s) return <Loading />;
  const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast('Gekopieerd.', 'g'));
  return (
    <div className="card" style={{ padding: 18, marginBottom: 12 }}>
      <h3 style={{ marginTop: 0 }}><Eye size={18} /> Dark Web ID</h3>
      <div className="hint" style={{ marginTop: 0 }}>De app leest de lekken uit de tickets die Dark Web ID zelf in Autotask maakt (de officiele API werkt alleen vanaf vaste, bij Kaseya aangemelde IP-adressen). Stel daarvoor eenmalig de Autotask-koppeling in Dark Web ID zo in:</div>
      {!s.autotask && <Msg kind="warn">{s.problem || 'Autotask is nog niet gekoppeld in deze app.'}</Msg>}
      <ol className="siem-stappen">
        <li>Autotask: Admin &gt; Resources (Users) &gt; New API User, Security Level "API User", Integration Vendor "ID Agent - Identity Management". Genereer Key en Secret.</li>
        <li>Dark Web ID: Integrations &gt; PSA &gt; New integration &gt; Autotask. Vul Key (Username) en Secret (Password) in.</li>
        <li>Bij de veldkoppeling: <b>Ticket Title</b> en <b>Ticket Description</b> precies zoals hieronder (de tokens tussen [ ] vult Dark Web ID zelf in). Kies queue, status en prioriteit zoals jullie servicedesk werkt.</li>
        <li>Zet de koppeling aan, en per organisatie: Organizations &gt; Edit &gt; Associated Integrations. Bedrijven worden op naam aan Autotask gekoppeld.</li>
        <li>"Save And Submit A Test Compromise" en daarna hieronder <b>Testen</b>.</li>
      </ol>
      <label className="f">Ticket Title</label>
      <div className="row" style={{ gap: 6 }}><input readOnly value={s.titleTemplate} style={{ flex: 1 }} /><Btn s icon={Copy} onClick={() => kopieer(s.titleTemplate)}>Kopieren</Btn></div>
      <label className="f">Ticket Description</label>
      <div className="row" style={{ gap: 6, alignItems: 'flex-start' }}><textarea readOnly rows={11} value={s.descriptionTemplate} style={{ flex: 1, fontFamily: 'monospace', fontSize: 12 }} /><Btn s icon={Copy} onClick={() => kopieer(s.descriptionTemplate)}>Kopieren</Btn></div>
      {s.admin && <div className="row" style={{ gap: 8, alignItems: 'flex-end', marginTop: 8, flexWrap: 'wrap' }}>
        <div><label className="f">Tickets herkennen aan (begin van de titel)</label><input value={prefix} onChange={(x) => setPrefix(x.target.value)} style={{ width: 220 }} /></div>
        <Btn s onClick={async () => { const r = await act('dw.instellingen.set', { prefix }, { msg: 'Opslaan...' }); if (r) setS((o) => ({ ...o, ...r })); }}>Opslaan</Btn>
      </div>}
      <div className="btns" style={{ marginTop: 10 }}>
        <Btn v="p" icon={Search} onClick={async () => setTest(await act('dw.test', {}, { msg: 'Autotask doorzoeken...' }))}>Testen</Btn>
      </div>
      {test && <Msg kind={test.found ? 'ok' : 'warn'}>{test.found ? `${test.found} Dark Web ID-ticket(s) in de laatste 90 dagen bij ${test.companies} klant(en); ${test.structured} met de vaste opbouw. Laatste: ${test.last}.` : 'Nog geen Dark Web ID-tickets gevonden in de laatste 90 dagen. Stuur een testlek vanuit Dark Web ID.'}</Msg>}
    </div>);
}
