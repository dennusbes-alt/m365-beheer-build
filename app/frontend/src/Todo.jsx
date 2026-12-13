// To-do's (Autotask ToDos): terugbelverzoeken en losse vragen zonder ticket voor een collega (bijv. directie).
// Aanmaken stuurt de ontvanger een e-mail met een knop 'Afgehandeld' (zonder inloggen) en boekt de tijd intern onder Justdata.
import { useEffect, useRef, useState } from 'react';
import { Clock, Send, CheckCircle2, ListTodo, Phone, Plus, Search, Ticket, SearchX, PartyPopper } from 'lucide-react';
import { act, api, lees, opWijziging, rust } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox, Kies, Vernieuw, Leeg } from './ui.jsx';
import { Filterbalk } from './Rijk.jsx';
import { openTicket } from './store.jsx';

const tijd = (s) => { if (!s) return ''; const d = new Date(s); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('nl-NL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };
const lokaal = (d) => { const x = new Date(d.getTime() - d.getTimezoneOffset() * 60000); return x.toISOString().slice(0, 16); };

// Nieuwe to-do (ook vanuit een ticket: {ticketId, ticketNumber, companyId, companyName})
export async function nieuweTodo(vooraf = {}) {
  const r = await openModal((close) => <NieuweTodo vooraf={vooraf} close={close} />);
  if (!r) return false;
  const x = await act('sd.todo.nieuw', r, { msg: 'To-do aanmaken, e-mail versturen en tijd boeken...' });
  if (!x) return false;
  const geboekt = x.minutes ? ` ${x.minutes} min intern geboekt.` : '';
  toast(x.mail ? `To-do aangemaakt.${geboekt} ${x.mail}` : `To-do aangemaakt en per e-mail doorgegeven.${geboekt}`, x.mail ? 'e' : 'g');
  return true;
}

function NieuweTodo({ vooraf, close }) {
  const [o, setO] = useState(null);
  const [v, setV] = useState({ for: '', kind: 'bellen', caller: '', phone: '', text: '', when: lokaal(new Date()) });
  const [bedrijf, setBedrijf] = useState(vooraf.companyId != null ? { id: vooraf.companyId, name: vooraf.companyName || '' } : null);
  const [zoek, setZoek] = useState('');
  const [gevonden, setGevonden] = useState(null);
  const [contacten, setContacten] = useState(null);
  const [contact, setContact] = useState(null);
  const tZoek = useRef(null);
  useEffect(() => { api('sd.todo.opties', {}, { quiet: true }).then(setO).catch((e) => setO({ error: e.message })); }, []);
  useEffect(() => {
    if (!bedrijf) { setContacten(null); return; }
    api('at.contacten', { companyId: bedrijf.id, companyName: bedrijf.name }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([]));
  }, [bedrijf]);
  const zoeken = (q) => {
    setZoek(q); clearTimeout(tZoek.current);
    if (q.trim().length < 2) { setGevonden(null); return; }
    tZoek.current = setTimeout(() => api('sd.bedrijven', { q }, { quiet: true }).then((r) => setGevonden(r.companies)).catch(() => {}), 300);
  };
  const kiesContact = (id) => {
    const c = (contacten || []).find((x) => String(x.id) === id) || null;
    setContact(c);
    if (c) setV((w) => ({ ...w, caller: w.caller || c.name, phone: w.phone || c.phone }));
  };
  const zet = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const kan = o && !o.error && v.for && (v.text.trim() || v.caller.trim());
  const opslaan = () => close({ ...v, for: Number(v.for), when: new Date(v.when).toISOString(), started: o.started,
    companyId: bedrijf ? bedrijf.id : null, companyName: bedrijf ? bedrijf.name : '', contactId: contact ? contact.id : null,
    ticketId: vooraf.ticketId || null, ticketNumber: vooraf.ticketNumber || '' });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ListTodo size={18} />Nieuwe to-do</h3>
      {vooraf.ticketNumber && <div className="hint" style={{ marginTop: 0 }}><Ticket size={13} /> Bij ticket {vooraf.ticketNumber}</div>}
      {!o ? <Loading text="Collega's ophalen..." /> : o.error ? <Msg kind="warn">{o.error}</Msg> : <>
        <label className="f">Voor wie</label>
        <select value={v.for} onChange={zet('for')} autoFocus>
          <option value="" disabled>Kies een collega</option>
          {o.resources.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
        <label className="f">Soort</label>
        <div className="btns" style={{ margin: 0 }}>
          <Kies on={v.kind === 'bellen'} icon={Phone} onClick={() => setV({ ...v, kind: 'bellen' })}>Terugbelverzoek</Kies>
          <Kies on={v.kind === 'vraag'} icon={ListTodo} onClick={() => setV({ ...v, kind: 'vraag' })}>Vraag / overig</Kies>
        </div>
        <label className="f">Klant (optioneel)</label>
        {bedrijf ? (
          <div className="li on" style={{ cursor: 'default' }}><span className="m"><b>{bedrijf.name}</b></span>
            {!vooraf.companyId && <Btn s onClick={() => { setBedrijf(null); setContact(null); }}>Wijzigen</Btn>}</div>
        ) : (<>
          <div style={{ position: 'relative' }}>
            <Search size={15} style={{ position: 'absolute', left: 10, top: 11, color: 'var(--mu)' }} />
            <input value={zoek} onChange={(e) => zoeken(e.target.value)} placeholder="Zoek klant (leeg = intern, Justdata)" style={{ paddingLeft: 32, width: '100%' }} />
          </div>
          {gevonden && <div className="list" style={{ maxHeight: 160 }}>
            {gevonden.map((b) => <div key={b.id} className="li" onClick={() => { setBedrijf(b); setGevonden(null); setZoek(''); }}><span className="m"><b>{b.name}</b></span></div>)}
            {!gevonden.length && <div className="li empty">Niets gevonden.</div>}
          </div>}
        </>)}
        {bedrijf && <>
          <label className="f">Contactpersoon (optioneel)</label>
          {!contacten ? <Loading text="Contactpersonen ophalen..." /> : (
            <select value={contact ? String(contact.id) : ''} onChange={(e) => kiesContact(e.target.value)}>
              <option value="">Geen / onbekend</option>
              {contacten.map((c) => <option key={c.id} value={String(c.id)}>{c.name}{c.phone ? ` (${c.phone})` : ''}</option>)}
            </select>)}
        </>}
        <div className="btns" style={{ margin: 0, gap: 10 }}>
          <div style={{ flex: 1 }}><label className="f">{v.kind === 'bellen' ? 'Wie terugbellen' : 'Van wie'}</label><input value={v.caller} onChange={zet('caller')} placeholder="Naam" style={{ width: '100%' }} /></div>
          <div style={{ flex: 1 }}><label className="f">Telefoonnummer</label><input value={v.phone} onChange={zet('phone')} placeholder="06..." style={{ width: '100%' }} /></div>
        </div>
        <label className="f">Waar gaat het over</label>
        <textarea value={v.text} onChange={zet('text')} rows={4} placeholder="Bijv. vraag over de offerte, wil graag vandaag nog gebeld worden" style={{ width: '100%' }} />
        <label className="f">Wanneer</label>
        <input type="datetime-local" value={v.when} onChange={zet('when')} />
        <div className="hint">{o.resources.find((r) => String(r.id) === String(v.for))?.name || 'De collega'} krijgt een e-mail met een knop Afgehandeld (zonder inloggen). De tijd vanaf het openen van dit venster wordt intern onder Justdata geboekt.</div>
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" disabled={!kan} onClick={opslaan}>To-do aanmaken</button></div>
    </>);
}

async function afhandelen(t) {
  const note = await openModal((close) => <Afhandelen t={t} close={close} />);
  if (note == null) return false;
  if (!await act('sd.todo.klaar', { id: t.id, note }, { msg: 'To-do afsluiten in Autotask...' })) return false;
  toast('To-do afgehandeld.', 'g');
  return true;
}

function Afhandelen({ t, close }) {
  const [n, setN] = useState('');
  return (
    <>
      <h3>To-do afhandelen</h3>
      <div className="hint" style={{ marginTop: 0, whiteSpace: 'pre-line' }}>{t.text.split('\n\nAangemaakt door')[0]}</div>
      <label className="f">Notitie (optioneel)</label>
      <textarea value={n} onChange={(e) => setN(e.target.value)} rows={3} placeholder="Bijv. teruggebeld, offerte wordt aangepast" style={{ width: '100%' }} autoFocus />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" onClick={() => close(n)}>Afgehandeld</button></div>
    </>);
}

// v2.161: één rij per to-do in een compacte tabel; lang verhaal = klik om alles te lezen
function Rij({ t, tab, klaarVan, uit, onUit, onKlaar, nu }) {
  const [kop, ...rest] = t.text.split('\n\nAangemaakt door')[0].split('\n');
  const c = t.contact || {};
  const bellen = /^terugbellen/i.test(kop || '');
  const tel = c.mobile || c.phone;
  const verlopen = !t.done && t.start && new Date(t.start).getTime() < nu;
  const mijn = tab === 'mij' || (tab === 'klaar' && klaarVan === 'mij');
  const lang = rest.join('\n').trim();
  return (
    <tr className={verlopen ? 'td-verlopen' : undefined}>
      <td className="td-wat">
        <button type="button" className={'td-wat-k' + (uit ? ' uit' : '')} onClick={onUit} aria-expanded={lang ? uit : undefined}
          title={lang ? (uit ? 'Inklappen' : 'Klik om alles te lezen') : undefined} disabled={!lang}>
          <span className="td-ico" aria-hidden="true">{bellen ? <Phone size={14} /> : <ListTodo size={14} />}</span>
          <span className="td-tekst"><b>{kop}</b>{lang && <span className="td-rest">{lang}</span>}</span>
        </button>
      </td>
      <td className="td-klant">
        {t.company ? <b>{t.company}</b> : <span className="td-mu">intern</span>}
        {t.ticketId ? <button type="button" className="linkknop td-ticket" onClick={() => openTicket(t.ticketId)} title="Ticketvenster openen"><Ticket size={12} /> ticket</button> : null}
        {(c.name || tel) && <small>{[c.name, tel].filter(Boolean).join(' · ')}</small>}
      </td>
      <td className="td-wie">{mijn ? <>Van <b>{t.byName || 'onbekend'}</b></> : <>Voor <b>{t.forName}</b></>}</td>
      <td className={'td-datum' + (verlopen ? ' laat' : '')} title={verlopen ? 'Het gevraagde moment is voorbij' : undefined}>
        {verlopen && <Clock size={13} aria-hidden="true" />}{tijd(t.start) || '-'}</td>
      <td className="td-actie">
        {t.done ? <Chip k="g">Afgehandeld {tijd(t.done)}</Chip>
          : mijn ? <Btn s icon={CheckCircle2} onClick={async () => { if (await afhandelen(t)) onKlaar(); }}>Afgehandeld</Btn>
            : <Chip k="o">Open</Chip>}
      </td>
    </tr>);
}

const TODO_TABS = [
  ['mij', 'Open voor mij', 'Open, af te handelen door jou'],
  ['open', 'Door mij gemaakt (open)', 'Wacht op een collega'],
  ['klaar', 'Afgerond', "Afgehandeld in de laatste 14 dagen"]];

export default function Todos() {
  const [d, setD] = useState(null);
  const [toon, setToon] = useState('mij');
  const [klaarVan, setKlaarVan] = useState('door');
  const [q, setQ] = useState('');
  const [sorteer, setSorteer] = useState('oud');
  const [uit, setUit] = useState([]);
  const laad = () => lees('sd.todo.lijst', {}, (x) => setD(x)).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); const t = setInterval(() => { if (rust(1) === 1) laad(); }, 60000); return () => clearInterval(t); }, []);
  useEffect(() => opWijziging(() => laad(true)), []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="To-do's ophalen uit Autotask..." />;
  const nu = Date.now();
  const ql = q.trim().toLowerCase();
  const zoek = (x) => !ql || `${x.text} ${x.company || ''} ${x.byName || ''} ${x.forName || ''} ${x.contact?.name || ''}`.toLowerCase().includes(ql);
  const SORT = { oud: (a, b) => String(a.start || '').localeCompare(String(b.start || '')), nieuw: (a, b) => String(b.start || '').localeCompare(String(a.start || '')),
    klant: (a, b) => String(a.company || '').localeCompare(String(b.company || ''), 'nl') };
  const mine = d.mine || [];
  const mineDone = d.mineDone || [];
  const byMe = d.byMe || [];
  const openByMe = byMe.filter((x) => !x.done);
  const doneByMe = byMe.filter((x) => x.done);
  const tel = { mij: mine.length, open: openByMe.length, klaar: mineDone.length + doneByMe.length };
  const bron = toon === 'mij' ? mine : toon === 'open' ? openByMe : klaarVan === 'mij' ? mineDone : doneByMe;
  const rijen = bron.filter(zoek).sort(SORT[sorteer]);
  const verlopen = mine.filter((x) => x.start && new Date(x.start).getTime() < nu).length;
  const leeg = ql ? <Leeg klein icon={SearchX} titel={`Geen to-do gevonden voor '${q}'`} uitleg="Zoek op tekst, klant, collega of contactpersoon."><Btn s onClick={() => setQ('')}>Zoekterm wissen</Btn></Leeg>
    : toon === 'mij' ? <Leeg klein icon={PartyPopper} titel="Geen open to-do's voor jou" uitleg="Stuurt een collega je een to-do (bijvoorbeeld een terugbelverzoek), dan zie je die hier en krijg je een melding." />
      : toon === 'open' ? <Leeg klein icon={Send} titel={byMe.length ? 'Alles wat je maakte is afgehandeld' : "Je hebt nog geen to-do's voor collega's gemaakt"}
        uitleg="Een terugbelverzoek of losse vraag voor een collega? Maak een to-do: die krijgt een e-mail met een knop Afgehandeld." />
        : <Leeg klein icon={CheckCircle2} titel="Niets afgehandeld in de laatste 14 dagen" uitleg={klaarVan === 'mij' ? "To-do's die jij afhandelt staan hier nog 14 dagen." : "To-do's die je voor collega's maakte en die zij afhandelden, staan hier nog 14 dagen."} />;
  return (
    <>
      <div className="tabs td-tabs" role="tablist" aria-label="To-do's">
        {TODO_TABS.map(([k, l, u]) => (
          <button key={k} type="button" role="tab" aria-selected={toon === k} className={toon === k ? 'on' : ''} onClick={() => setToon(k)} title={u}>
            {l}<em className={k === 'mij' && verlopen ? 'rood' : undefined}>{tel[k]}</em></button>))}
      </div>
      <Filterbalk className="td-werkbalk" label="To-do's zoeken en sorteren" rechts={<>
        <span className="td-teller">{rijen.length === bron.length ? `${bron.length}` : `${rijen.length} van ${bron.length}`} {bron.length === 1 ? 'to-do' : "to-do's"}{toon === 'mij' && verlopen ? <> · <b className="rood">{verlopen} verlopen</b></> : ''}{toon === 'klaar' ? ' · laatste 14 dagen' : ''}</span>
        <Vernieuw s label="" title="Vernieuwen" onClick={() => laad()} />
        <Btn v="p" icon={Plus} onClick={async () => { if (await nieuweTodo()) laad(); }}>Nieuwe to-do</Btn>
      </>}>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek in to-do, klant, collega of contactpersoon..." />
        <select className="wb-keuze" value={sorteer} onChange={(e) => setSorteer(e.target.value)} aria-label="Sorteren">
          <option value="oud">Oudste eerst</option><option value="nieuw">Nieuwste eerst</option><option value="klant">Klant (A-Z)</option></select>
        {toon === 'klaar' && <div className="rk-pills td-van" role="group" aria-label="Afgerond: voor of door mij">
          {[['door', `Door mij gemaakt (${doneByMe.length})`, "To-do's die je voor een collega maakte"], ['mij', `Voor mij (${mineDone.length})`, "To-do's die jij afhandelde"]].map(([k, l, u]) => (
            <button key={k} type="button" className={klaarVan === k ? 'on' : ''} aria-pressed={klaarVan === k} onClick={() => setKlaarVan(k)} title={u}>{l}</button>))}
        </div>}
      </Filterbalk>
      {d.error ? <Msg kind="warn">{d.error}</Msg> : rijen.length ? (
        <div className="td-wrap mg-kaart">
          <table className="td-tabel">
            <thead><tr><th>Wat</th><th>Klant en ticket</th><th>{toon === 'mij' || (toon === 'klaar' && klaarVan === 'mij') ? 'Van' : 'Voor'}</th><th>Wanneer</th><th className="td-actie"><span className="sr-tekst">Afhandelen</span></th></tr></thead>
            <tbody>{rijen.map((t) => <Rij key={t.id} t={t} tab={toon} klaarVan={klaarVan} nu={nu} onKlaar={laad}
              uit={uit.includes(t.id)} onUit={() => setUit((u) => (u.includes(t.id) ? u.filter((x) => x !== t.id) : [...u, t.id]))} />)}</tbody>
          </table>
        </div>) : leeg}
    </>);
}
