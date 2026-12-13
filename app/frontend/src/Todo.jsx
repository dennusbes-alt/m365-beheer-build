// To-do's (Autotask ToDos): terugbelverzoeken en losse vragen zonder ticket voor een collega (bijv. directie).
// Aanmaken stuurt de ontvanger een e-mail met een knop 'Afgehandeld' (zonder inloggen) en boekt de tijd intern onder Justdata.
import { useEffect, useRef, useState } from 'react';
import { Clock, Send, CheckCircle2, ListTodo, Phone, Plus, Search, Ticket, SearchX, PartyPopper } from 'lucide-react';
import { act, api, lees, opWijziging, rust } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Kies, Vernieuw, Leeg } from './ui.jsx';
import { Kpi, KpiRij } from './Rijk.jsx';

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

function Kaart({ t, mijn, onKlaar }) {
  const [kop, ...rest] = t.text.split('\n\nAangemaakt door')[0].split('\n');
  const c = t.contact || {};
  return (
    <div className="li" style={{ cursor: 'default', alignItems: 'flex-start' }}>
      <span className="m">
        <b>{kop}</b>
        {rest.length > 0 && <div style={{ whiteSpace: 'pre-line', marginTop: 2 }}>{rest.join('\n')}</div>}
        <div className="hint" style={{ margin: '4px 0 0' }}>
          {mijn ? `Van ${t.byName || 'onbekend'}` : `Voor ${t.forName}`} · {tijd(t.start)}{t.company ? ` · ${t.company}` : ''}
          {c.name ? ` · ${c.name}` : ''}{c.mobile || c.phone ? ` · ${c.mobile || c.phone}` : ''}
        </div>
      </span>
      <span className="btns" style={{ margin: 0 }}>
        {t.done ? <Chip k="g">Afgehandeld {tijd(t.done)}</Chip>
          : mijn ? <Btn s icon={CheckCircle2} onClick={async () => { if (await afhandelen(t)) onKlaar(); }}>Afgehandeld</Btn>
            : <Chip k="o">Open</Chip>}
      </span>
    </div>);
}

export default function Todos() {
  const [d, setD] = useState(null);
  const [toon, setToon] = useState('alle');
  const [q, setQ] = useState('');
  const [sorteer, setSorteer] = useState('oud');
  const laad = () => lees('sd.todo.lijst', {}, (x) => setD(x)).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); const t = setInterval(() => { if (rust(1) === 1) laad(); }, 60000); return () => clearInterval(t); }, []);
  useEffect(() => opWijziging(() => laad(true)), []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="To-do's ophalen uit Autotask..." />;
  const ql = q.trim().toLowerCase();
  const zoek = (x) => !ql || `${x.text} ${x.company || ''} ${x.byName || ''} ${x.forName || ''} ${x.contact?.name || ''}`.toLowerCase().includes(ql);
  const SORT = { oud: (a, b) => String(a.start || '').localeCompare(String(b.start || '')), nieuw: (a, b) => String(b.start || '').localeCompare(String(a.start || '')),
    klant: (a, b) => String(a.company || '').localeCompare(String(b.company || ''), 'nl') };
  const mine = (d.mine || []).filter(zoek).sort(SORT[sorteer]);
  const byMe = (d.byMe || []).filter(zoek).filter((x) => (toon === 'open' ? !x.done : toon === 'klaar' ? !!x.done : true))
    .sort((a, b) => (!!a.done - !!b.done) || SORT[sorteer](a, b));
  const openByMe = (d.byMe || []).filter((x) => !x.done).length;
  return (
    <>
      {!d.error && <KpiRij>
        <Kpi icon={ListTodo} n={(d.mine || []).length} l="Voor mij" s="open, af te handelen" k={(d.mine || []).length ? 'o' : 'g'} on={toon === 'mij'} onClick={() => setToon(toon === 'mij' ? 'alle' : 'mij')} />
        <Kpi icon={Send} n={openByMe} l="Door mij gemaakt, open" s="wacht op een collega" k="c" on={toon === 'open'} onClick={() => setToon(toon === 'open' ? 'alle' : 'open')} />
        <Kpi icon={CheckCircle2} n={(d.byMe || []).length - openByMe} l="Afgehandeld" s="door collega's, laatste 14 dagen" k="g" on={toon === 'klaar'} onClick={() => setToon(toon === 'klaar' ? 'alle' : 'klaar')} />
      </KpiRij>}
      <div className="mt-balk" style={{ marginBottom: 10 }}>
        <Btn v="p" icon={Plus} onClick={async () => { if (await nieuweTodo()) laad(); }}>Nieuwe to-do</Btn>
        <Vernieuw onClick={() => laad()} />
        <div className="mt-balk-t" />
        <select value={sorteer} onChange={(e) => setSorteer(e.target.value)} style={{ width: 'auto' }} aria-label="Sorteren">
          <option value="oud">Oudste eerst</option><option value="nieuw">Nieuwste eerst</option><option value="klant">Klant (A-Z)</option></select>
        <div className="mt-zoek"><SearchBox value={q} onChange={setQ} placeholder="Zoek in to-do, klant, collega of contactpersoon..." /></div>
      </div>
      {d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        {toon !== 'open' && toon !== 'klaar' && <Card title={`Voor mij (${mine.length})`} icon={ListTodo}>
          {mine.length ? <div className="list">{mine.map((t) => <Kaart key={t.id} t={t} mijn onKlaar={laad} />)}</div>
            : ql ? <Leeg klein icon={SearchX} titel={`Geen to-do gevonden voor '${q}'`} uitleg="Zoek op tekst, klant, collega of contactpersoon."><Btn s onClick={() => setQ('')}>Zoekterm wissen</Btn></Leeg>
              : <Leeg klein icon={PartyPopper} titel="Geen open to-do's voor jou" uitleg="Stuurt een collega je een to-do (bijvoorbeeld een terugbelverzoek), dan zie je die hier en krijg je een melding." />}
        </Card>}
        {toon === 'alle' && <div style={{ height: 14 }} />}
        {toon !== 'mij' && <Card title={`Door mij gemaakt: ${openByMe} open, ${(d.byMe || []).length - openByMe} afgehandeld (laatste 14 dagen)`} icon={Phone}>
          {byMe.length ? <div className="list">{byMe.map((t) => <Kaart key={t.id} t={t} onKlaar={laad} />)}</div>
            : <div className="hint" style={{ margin: 0 }}>{ql || toon !== 'alle' ? 'Niets in deze selectie.' : 'Je hebt nog geen to-do\'s voor collega\'s gemaakt.'}</div>}
        </Card>}
      </>}
    </>);
}
