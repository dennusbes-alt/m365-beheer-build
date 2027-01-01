// Afvinklijst bij een nieuwe medewerker of uit dienst, het aanvraagformulier en het overzicht In en uit dienst (v2.170, adviesrapport 5.8).
import React, { useEffect, useState } from 'react';
import { AlertTriangle, CalendarClock, ClipboardList, ExternalLink, KeyRound, ListChecks, Mail, Phone, RefreshCw, UserMinus, UserPlus } from 'lucide-react';
import { act, api, opWijziging } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Kies, Leeg, Loading, SearchBox } from './ui.jsx';
import { openTicket } from './store.jsx';
import { licentieAanvragen, telefonieAanvragen } from './Licenties.jsx';
import { nieuweGebruiker, uitDienst, useOmgevingen } from './TicketActies.jsx';
import { nieuweTodo } from './Todo.jsx';
import Mislukt from './Mislukt.jsx';
import { MailNaar, useTicketContact } from './Contact.jsx';

const open = (url) => url && act('open.url', { url }, { nobusy: true });
const dag = (d) => (d ? `${d.slice(8, 10)}-${d.slice(5, 7)}-${d.slice(0, 4)}` : '');
const SOORT = { nieuw: 'In dienst', uit: 'Uit dienst' };

// Gaat dit ticket over in of uit dienst? Alleen het onderwerp telt; een handtekening of oude mail zet anders op het verkeerde been.
export const lijktInUit = (t) => {
  const s = (t?.title || '').toLowerCase();
  if (/uit ?dienst|vertrekt|offboard|laatste werkdag|account (verwijderen|blokkeren|opheffen)/.test(s)) return 'uit';
  if (/in ?dienst|nieuwe? (medewerker|collega|gebruiker|werknemer|stagiair)|onboard/.test(s)) return 'nieuw';
  return '';
};

export const afvinklijst = (t, key = '') => openModal((close) => <Afvinklijst t={t} start={key} close={close} />, { wide: true });

// Aanvraag invullen of aanvullen; daarna open je de afvinklijst.
export async function aanvraagInUit(t, { soort = '', lijst = null } = {}) {
  const r = await openModal((close) => <Aanvraag t={t} soort0={lijst?.soort || soort || lijktInUit(t) || 'nieuw'} l={lijst} close={close} />, { wide: true });
  if (r?.vraag) await vraagKlant(t, r.list.key);
  if (r) await afvinklijst(t, r.list.key);
  return !!r;
}

// Wat er in de aanvraag nog ontbreekt aan de klant vragen: het bericht staat klaar, jij leest het na en verstuurt het
async function vraagKlant(t0, key) {
  let t = t0;
  if (t.companyId == null || !('contactId' in t)) {   // vanuit het overzicht is alleen het ticketnummer bekend
    const r = await act('sd.ticket.detail', { id: t.id }, { msg: 'Ticket ophalen...' });
    if (!r) return false;
    t = { ...t, ...r.ticket };
  }
  const v = await act('lijst.vraag', { ticketId: t.id, key }, { msg: 'Bericht klaarzetten...' });
  if (!v) return false;
  if (!v.text) { toast(v.mist.length ? `Aan de klant is niets meer te vragen. Zelf nog in te vullen: ${v.mist.join(', ')}.` : 'De aanvraag is al compleet.', 'g'); return false; }
  return openModal((close) => <VraagKlant t={t} tekst0={v.text} close={close} />, { wide: true });
}

function VraagKlant({ t, tekst0, close }) {
  const [naar, setNaar] = useTicketContact(t);
  const [v, setV] = useState(tekst0);
  const [bezig, setBezig] = useState(false);
  const stuur = async () => {
    setBezig(true);
    const r = await act('sd.contact.mail', { id: t.id, ticketNumber: t.number, message: v.trim() }, { msg: 'E-mail versturen...' });
    setBezig(false);
    if (r) { toast('Verstuurd. Het antwoord komt vanzelf in dit ticket; vul de gegevens daarna aan in de aanvraag.', 'g'); close(true); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Mail size={18} />Gegevens opvragen bij de klant</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {(t.company || '').replace(/\.$/, '')}. Dit ontbreekt nog in de aanvraag. Pas de tekst gerust aan.</div>
      <MailNaar t={t} contact={naar} onChange={setNaar} />
      <textarea rows={12} aria-label="Bericht aan de klant" value={v} onChange={(e) => setV(e.target.value)} style={{ width: '100%' }} />
      <div className="foot"><button className="btn" onClick={() => close(false)}>Later</button>
        <button className="btn p" disabled={bezig || v.trim().length < 5 || !naar?.email} onClick={stuur}>{bezig ? 'Bezig...' : 'Versturen'}</button></div>
    </>);
}

function Aanvraag({ t, soort0, l, close }) {
  const [o, setO] = useState(null);
  const [soort, setSoort] = useState(soort0);
  const [v, setV] = useState({ medewerker: l?.medewerker || '', email: l?.email || '', datum: l?.datum || '', tijd: l?.tijd || '', wie: l?.wie?.key || '', velden: { aanvrager: t.contact?.name || '', ...(l?.aanvraag || {}) } });
  const [bezig, setBezig] = useState(false);
  const laad = () => { setO(null); api('lijst.velden', { companyId: t.companyId, company: t.company || '' }, { quiet: true }).then((r) => { setO(r); setV((x) => ({ ...x, wie: x.wie || r.me })); }).catch((e) => setO({ error: e.message })); };
  useEffect(laad, []);
  if (!o) return <Loading text="Formulier klaarzetten..." />;
  if (o.error) return <><Mislukt wat="Het formulier" tekst={o.error} opnieuw={laad} /><div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div></>;
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const zv = (k, w) => setV((x) => ({ ...x, velden: { ...x.velden, [k]: w } }));
  const nodig = [[v.medewerker.trim().length > 1, 'naam'], [!!v.datum, 'datum'], [soort !== 'uit' || v.email.includes('@'), 'e-mailadres'], [!!v.wie, 'verantwoordelijke']].filter(([ok]) => !ok).map(([, n]) => n);
  const leeg = o.velden[soort].filter((f) => !(v.velden[f.k] || '').trim());
  const ht = soort === 'nieuw' ? o.ht : null;
  const klaar = async (vraag) => {
    setBezig(true);
    const r = await act('lijst.aanvraag', { ticketId: t.id, key: l?.key || '', soort, company: t.company || '', ...v }, { msg: 'Aanvraag vastleggen op het ticket...' });
    setBezig(false);
    if (!r) return;
    toast(r.mist.length ? `Vastgelegd. Nog in te vullen: ${r.mist.join(', ')}.` : 'Aanvraag compleet en vastgelegd.', r.mist.length ? '' : 'g');
    close({ list: r.list, vraag: vraag && r.mist.length > 0 });
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ClipboardList size={18} />Aanvraag in of uit dienst</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {(t.company || '').replace(/\.$/, '')}. Is iets niet van toepassing, vul dan n.v.t. in, zodat een collega ziet dat er aan gedacht is.</div>
      {!l && <div className="btns" style={{ margin: '6px 0' }}>{Object.entries(SOORT).map(([k, n]) => <Kies key={k} on={soort === k} onClick={() => setSoort(k)}>{n}</Kies>)}</div>}
      {ht && <Msg kind="info"><b>{ht.team} heeft een beheerde e-mailhandtekening.</b> Vraag daarom meteen de gegevens die daarin staan{ht.zeker ? '' : ' (de app kent het ontwerp niet, dus dit zijn de gebruikelijke)'}. Ze komen vanzelf mee als je straks het account maakt.</Msg>}
      {soort === 'nieuw' && o.htMelding && <Msg kind="warn">{o.htMelding}</Msg>}
      <div className="velden iu-form" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))' }}>
        <div><label className="f" htmlFor="iu-naam">Naam medewerker</label><input id="iu-naam" value={v.medewerker} onChange={z('medewerker')} autoFocus /></div>
        <div><label className="f" htmlFor="iu-mail">{soort === 'uit' ? 'E-mailadres (account)' : 'E-mailadres (als dat al bekend is)'}</label><input id="iu-mail" value={v.email} onChange={z('email')} /></div>
        <div><label className="f" htmlFor="iu-datum">{soort === 'uit' ? 'Uit dienst per' : 'In dienst per'}</label>
          <div style={{ display: 'flex', gap: 6 }}><input id="iu-datum" type="date" value={v.datum} onChange={z('datum')} />
            {soort === 'uit' && <input type="time" aria-label="Tijdstip blokkeren" title="Vanaf welk moment mag de medewerker niet meer inloggen" value={v.tijd} onChange={z('tijd')} style={{ width: 120 }} />}</div></div>
        <div><label className="f" htmlFor="iu-wie">Verantwoordelijk</label><select id="iu-wie" value={v.wie} onChange={z('wie')}><option value="">Kies een collega</option>{o.people.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}</select></div>
        {o.velden[soort].map((f) => (
          <div key={f.k}><label className="f" htmlFor={`iu-${f.k}`}>{f.label}</label>
            <div style={{ display: 'flex', gap: 6 }}><input id={`iu-${f.k}`} value={v.velden[f.k] || ''} placeholder={f.vb} onChange={(e) => zv(f.k, e.target.value)} />
              {f.k !== 'aanvrager' && <Btn s onClick={() => zv(f.k, 'n.v.t.')} title={`${f.label}: niet van toepassing`}>N.v.t.</Btn>}</div></div>))}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={bezig || nodig.length > 0} onClick={() => klaar(false)}>{bezig ? 'Bezig...' : 'Vastleggen'}</button>
        {leeg.length > 0 && <button className="btn" disabled={bezig || nodig.length > 0} onClick={() => klaar(true)}><Mail size={14} /> Vastleggen en de rest opvragen bij de klant</button>}
        <span className="hint" style={{ margin: '0 8px 0 0' }}>{nodig.length ? `Nog nodig: ${nodig.join(', ')}.` : leeg.length ? `Nog leeg: ${leeg.map((f) => f.label.toLowerCase()).join(', ')}. Je kunt dit later aanvullen.` : ''}</span></div>
    </>);
}

function Afvinklijst({ t, start, close }) {
  // M7: meerdere medewerkers op een ticket = een afvinklijst per medewerker
  const [d, setD] = useState(null);
  const [welke, setWelke] = useState(null);
  const [nvt, setNvt] = useState(null);   // stap (nummer) of 'rest' waarvoor de reden wordt ingevuld
  const [reden, setReden] = useState('');
  const omg = useOmgevingen();
  const laad = () => { setD(null); api('lijst.ticket', { ticketId: t.id }, { quiet: true })
    .then((r) => setD(r.lists?.length ? { lists: r.lists } : r.list ? { lists: [r.list] } : { leeg: true })).catch((e) => setD({ error: e.message })); };
  useEffect(laad, []); // eslint-disable-line react-hooks/exhaustive-deps
  const l = d?.lists ? d.lists.find((x) => x.key === (welke ?? start)) || d.lists[0] : null;
  const stuur = async (i, extra, hoe) => {
    const key = l.key;
    const was = l.items;
    const zet = (items) => setD((x) => ({ ...x, lists: x.lists.map((y) => (y.key === key ? { ...y, items } : y)) }));
    zet(was.map((z, j) => (j === i || (extra.rest && !z.done && z.key !== 'telefonie') ? { ...z, ...hoe } : z)));
    const r = await act('lijst.vink', { ticketId: t.id, index: i, key, ...extra }, { nobusy: true });
    if (!r) { zet(was); return; }   // niet gelukt: terug zoals het was
    setD((x) => ({ ...x, lists: r.lists?.length ? r.lists : x.lists.map((y) => (y.key === key ? r.list : y)) }));
    if (r.errors?.length) toast(`In de app bijgewerkt, maar niet overal: ${r.errors.join('; ')}`, 'e');
  };
  const vink = (i, done) => stuur(i, { done }, { done, nvt: undefined });
  const zetNvt = async () => {
    const wat = nvt; const waarom = reden.trim();
    setNvt(null); setReden('');
    await stuur(wat === 'rest' ? 0 : wat, { nvt: waarom, ...(wat === 'rest' ? { rest: true } : {}) }, { done: true, nvt: waarom });
  };
  const naar = (fn) => { close(); setTimeout(fn, 0); };
  const klaar = l?.items ? l.items.filter((x) => x.done).length : 0;
  const [given, ...sur] = (l?.medewerker || '').split(' ');
  const accountOpen = l && !l.items.find((x) => x.key === (l.soort === 'nieuw' ? 'account' : 'blokkeren'))?.done;
  const redenVak = (
    <div className="lv-reden" style={{ display: 'flex', gap: 6, margin: '2px 0 8px 26px' }}>
      <input autoFocus aria-label="Reden niet van toepassing" value={reden} placeholder="Waarom niet van toepassing?" onChange={(e) => setReden(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && reden.trim().length > 2) zetNvt(); if (e.key === 'Escape') { e.stopPropagation(); setNvt(null); } }} />
      <Btn s v="p" disabled={reden.trim().length < 3} onClick={zetNvt}>Vastleggen</Btn><Btn s onClick={() => setNvt(null)}>Annuleren</Btn>
    </div>);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ListChecks size={18} />Afvinklijst{l?.medewerker ? `: ${l.soort === 'nieuw' ? 'nieuwe medewerker' : 'uit dienst'} ${l.medewerker}` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {(t.company || '').replace(/\.$/, '')}. Afvinken werkt ook de checklist in Autotask, de ticketbeschrijving en IT Glue bij. Het ticket kan dicht als elke stap is afgevinkt of op n.v.t. staat.</div>
      {!d ? <Loading text="Afvinklijst ophalen..." /> : d.error ? <Mislukt wat="De afvinklijst" tekst={d.error} opnieuw={laad} /> : d.leeg ? (
        <Leeg icon={ListChecks} titel="Nog geen afvinklijst" uitleg="Vul de aanvraag in, dan staat de lijst klaar op dit ticket." />) : <>
        {d.lists.length > 1 && (
          <div className="btns" style={{ margin: '4px 0 8px' }}>
            {d.lists.map((x, n) => (
              <Kies key={x.key || n} on={x === l} onClick={() => { setWelke(x.key); setNvt(null); }}>
                {SOORT[x.soort]}: {x.medewerker} ({x.items.filter((y) => y.done).length}/{x.items.length})</Kies>))}
          </div>)}
        <div className="lv-aanvraag" style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', margin: '6px 0' }}>
          {l.datum ? <Chip k="b">{SOORT[l.soort]} {dag(l.datum)}{l.tijd ? ` ${l.tijd}` : ''}</Chip> : <Chip k="o">Datum onbekend</Chip>}
          {l.wie?.name ? <span>Verantwoordelijk: <b>{l.wie.name}</b></span> : <Chip k="o">Nog geen verantwoordelijke</Chip>}
          <button type="button" className="linkknop" onClick={() => naar(() => aanvraagInUit(t, { lijst: l }))}>{l.aanvraag ? 'Aanvraag bekijken of aanvullen' : 'Aanvraag invullen'}</button>
          {l.aanvraag && !l.items.find((x) => x.key === 'aanvraag')?.done && <button type="button" className="linkknop" onClick={() => naar(() => vraagKlant(t, l.key))}>Ontbrekende gegevens opvragen bij de klant</button>}
        </div>
        <div className="pr-balk" style={{ margin: '6px 0 10px' }}><i style={{ width: `${Math.round((klaar / l.items.length) * 100)}%` }} /></div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '0 0 6px' }}>
          <span className="hint" style={{ margin: 0 }}>{klaar} van {l.items.length} klaar</span>
          {l.items.filter((x) => !x.done && x.key !== 'telefonie').length > 1 && <Btn s onClick={() => { setNvt('rest'); setReden(''); }}>Rest n.v.t.</Btn>}</div>
        {nvt === 'rest' && redenVak}
        {l.items.map((x, i) => (
          <React.Fragment key={x.key || i}>
            <div className="lv-rij" style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
              <label className="lv-item" style={{ flex: 1 }}><input type="checkbox" checked={x.done} onChange={(e) => vink(i, e.target.checked)} />
                <span className={x.done ? 'af' : ''}>{x.tekst}{x.nvt && <span className="hint" style={{ margin: 0 }}> (n.v.t.: {x.nvt})</span>}</span></label>
              {x.door?.wie && <span className="hint" style={{ margin: '4px 0 0', whiteSpace: 'nowrap' }}>{x.door.wie}, {dag(x.door.op).slice(0, 5)}</span>}
              {!x.done && nvt !== i && <Btn s onClick={() => { setNvt(i); setReden(''); }} title="Deze stap is niet van toepassing">N.v.t.</Btn>}
            </div>
            {nvt === i && redenVak}
          </React.Fragment>))}
        {l.igUrl && <div style={{ marginTop: 8 }}><button className="linkknop" onClick={() => open(l.igUrl)}><ExternalLink size={12} /> Afvinklijst in IT Glue</button></div>}
        <div className="btns" style={{ marginTop: 10 }}>
          {accountOpen && (l.soort === 'nieuw'
            ? <Btn s icon={UserPlus} onClick={() => naar(() => nieuweGebruiker(t, omg, { vooraf: { given, sur: sur.join(' '), title: l.ht ? '' : (l.aanvraag?.functie || '').slice(0, 60) } }))}>Gebruiker aanmaken</Btn>
            : <Btn s icon={UserMinus} onClick={() => naar(() => uitDienst(t, omg, { vooraf: { given, sur: sur.join(' '), email: l.email } }))}>Uit dienst uitvoeren</Btn>)}
          <Btn s icon={KeyRound} onClick={() => licentieAanvragen(t, l.soort === 'nieuw' ? 1 : -1)}>{l.soort === 'nieuw' ? 'Licentie aanvragen (Pax8)' : 'Licentie opzeggen (Pax8)'}</Btn>
          <Btn s icon={Phone} onClick={() => telefonieAanvragen(t, l.soort === 'nieuw' ? 1 : -1)}>{l.soort === 'nieuw' ? 'Telefonie aanvragen (IPOne)' : 'Telefonie opzeggen (IPOne)'}</Btn>
          <Btn s icon={CalendarClock} onClick={() => naar(() => nieuweTodo({ ticketId: t.id, ticketNumber: t.number, companyId: t.companyId, companyName: t.company, kind: 'vraag', text: `${l.medewerker}: ` }))}
            title="Iets dat pas later kan, bijvoorbeeld een abonnement dat aan het einde van de termijn stopt: met een collega en een datum">Vervolgactie op datum</Btn>
        </div>
      </>}
      <div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button>
        {d && !d.error && <Btn icon={ClipboardList} onClick={() => naar(() => aanvraagInUit(t))}>{d.leeg ? 'Aanvraag invullen' : 'Nog een medewerker'}</Btn>}</div>
    </>);
}

const MOMENT = { laat: ['r', 'datum voorbij'], vandaag: ['o', 'vandaag'], bijna: ['o', 'binnen 3 dagen'], gepland: ['b', 'gepland'], klaar: ['g', 'klaar'], '': ['mu', 'geen datum'] };

// Bovenaan het ticket: gaat het over in of uit dienst en is er nog geen aanvraag, dan meteen het formulier aanbieden
export function InUitHint({ t, klaar }) {
  const s = t.checklist || t.kind === 'problem' ? '' : lijktInUit(t);
  if (!s) return null;
  return (
    <Msg kind="info"><b>{s === 'nieuw' ? 'Dit lijkt een aanvraag voor een nieuwe medewerker.' : 'Dit lijkt een aanvraag voor uit dienst.'}</b> Leg de gegevens vast, dan staat de afvinklijst klaar en bewaakt de app de datum.
      <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" icon={ClipboardList} onClick={() => aanvraagInUit(t, { soort: s }).then((ok) => ok && klaar())}>Aanvraag invullen</Btn></div></Msg>);
}

// Servicedesk > In en uit dienst: alle lopende aanvragen van alle klanten
export default function InUit() {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [toon, setToon] = useState('lopend');
  const [q, setQ] = useState('');
  const laad = (fresh) => { setFout(''); api('lijst.overzicht', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setFout(e.message)); };
  useEffect(() => { laad(false); return opWijziging(() => laad(true)); }, []);
  if (fout) return <Mislukt wat="Aanvragen in en uit dienst" tekst={fout} opnieuw={() => laad(true)} />;
  if (!d) return <Loading text="Aanvragen in en uit dienst ophalen..." />;
  const soorten = { lopend: (r) => r.moment !== 'klaar', mijn: (r) => r.mijn && r.moment !== 'klaar', laat: (r) => ['laat', 'vandaag'].includes(r.moment), klaar: (r) => r.moment === 'klaar' };
  const namen = { lopend: 'Lopend', mijn: 'Van mij', laat: 'Vandaag of te laat', klaar: 'Klaar (14 dagen)' };
  const rijen = d.rows.filter(soorten[toon]).filter((r) => `${r.medewerker} ${r.company} ${r.number} ${r.wie}`.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <div>
      <div className="btns" style={{ alignItems: 'center', margin: '0 0 10px' }}>
        {Object.keys(soorten).map((k) => <Kies key={k} on={toon === k} onClick={() => setToon(k)}>{namen[k]} ({d.rows.filter(soorten[k]).length})</Kies>)}
        <SearchBox value={q} onChange={setQ} placeholder="Zoek op medewerker of klant" />
        <Btn icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn>
      </div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!rijen.length ? <Leeg icon={ListChecks} titel={d.rows.length ? 'Geen aanvragen in deze selectie' : 'Er lopen geen aanvragen'} uitleg={d.rows.length ? '' : 'Open een ticket en kies Aanvraag in of uit dienst om er een te starten.'} /> : (
        <div style={{ overflowX: 'auto' }}><table className="prb-tabel">
          <thead><tr><th>Medewerker</th><th>Klant</th><th>Datum</th><th>Verantwoordelijk</th><th>Voortgang</th><th>Nog te doen</th><th>Ticket</th></tr></thead>
          <tbody>{rijen.map((r) => (
            <tr key={r.key} style={{ cursor: 'pointer' }} onClick={() => afvinklijst({ id: r.ticketId, number: r.number, companyId: r.companyId, company: r.company }, r.key).then(() => laad(true))}>
              <td><b>{r.medewerker}</b><div className="hint" style={{ margin: 0 }}>{SOORT[r.soort]}</div></td>
              <td>{r.company}</td>
              <td style={{ whiteSpace: 'nowrap' }}>{dag(r.datum)} {r.tijd} <Chip k={MOMENT[r.moment][0]}>{MOMENT[r.moment][1]}</Chip></td>
              <td>{r.wie || <Chip k="o">niemand</Chip>}</td>
              <td style={{ whiteSpace: 'nowrap' }}>{r.gedaan} van {r.totaal}{r.nvt ? <span className="hint" style={{ margin: 0 }}> ({r.nvt} n.v.t.)</span> : null}</td>
              <td>{r.dicht && <div style={{ color: 'var(--or)' }}><AlertTriangle size={13} /> Ticket is al dicht in Autotask, maar de lijst is niet klaar</div>}
                {r.wachtOp && <div>Wacht op: {r.wachtOp}</div>}
                {r.open.slice(0, 2).map((x) => <div key={x} className="hint" style={{ margin: 0 }}>{x}</div>)}{r.open.length > 2 && <div className="hint" style={{ margin: 0 }}>en nog {r.open.length - 2}</div>}</td>
              <td style={{ whiteSpace: 'nowrap' }}><button type="button" className="linkknop" onClick={(e) => { e.stopPropagation(); openTicket(r.ticketId); }}>{r.number || 'Openen'}</button></td>
            </tr>))}</tbody></table></div>)}
    </div>);
}
