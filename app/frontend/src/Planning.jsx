// Service calls vanuit een ticket: inplannen voor een collega (Autotask + Outlook-agenda van die collega), verplaatsen, annuleren.
// Afronden gaat vanzelf: wordt het ticket via de app afgerond, of is er na de afspraak tijd op het ticket geschreven, dan ook de service call.
// v2.143: waar (locatie/Teams/op afstand) en de klant uitnodigen (Outlook-uitnodiging, notitie op het ticket).
import { useEffect, useState } from 'react';
import { CalendarCheck2, CalendarClock, CalendarPlus, CalendarX2, Save } from 'lucide-react';
import { act, api } from './api.js';
import MailInrichten from './MailInrichten.jsx';
import { adressen, beginOntvangers, Ontvangers } from './Ontvangers.jsx';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, Tijd } from './ui.jsx';

const pad = (n) => String(n).padStart(2, '0');
const lokaal = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const toon = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)} ${s.slice(11, 16)}` : '');

export function serviceCall(t) {
  return openModal((close) => <ServiceCall t={t} close={close} />, { xl: true });
}

function ServiceCall({ t, close }) {
  const [o, setO] = useState(null);
  const [lijst, setLijst] = useState(null);
  const morgen = new Date(); morgen.setDate(morgen.getDate() + 1); morgen.setHours(9, 0, 0, 0);
  const [v, setV] = useState({ who: '', datum: lokaal(morgen).slice(0, 10), van: '09:00', tot: '10:00', description: '' });
  const [bewerk, setBewerk] = useState(null);   // id van een bestaande service call
  const [gewijzigd, setGewijzigd] = useState(false);
  const [plek, setPlek] = useState('locatie');   // v2.143: waar, en de klant uitnodigen
  const [adres, setAdres] = useState('');
  const [uitnodigen, setUitnodigen] = useState(false);
  const [contacten, setContacten] = useState(null);
  const [ont, setOnt] = useState({ aan: [], cc: [], aanExtra: '', ccExtra: '' });
  const bedrijf = t.companyId ?? t.companyID;
  useEffect(() => {
    if (!uitnodigen || contacten || bedrijf == null) return;
    api('at.contacten', { companyId: bedrijf, companyName: t.company || '' }, { quiet: true }).then((r) => {
      const l = (r.contacts || []).filter((c) => c.email);
      setContacten(l);
      const eigen = l.find((c) => String(c.id) === String(t.contactId ?? t.contactID ?? ''));
      setOnt((o) => ({ ...o, aan: eigen ? [eigen.email] : beginOntvangers(l).aan }));
    }).catch(() => setContacten([]));
  }, [uitnodigen]); // eslint-disable-line react-hooks/exhaustive-deps
  const { to: inTo, cc: inCc, fout: inFout } = adressen(ont);
  const genodigden = uitnodigen && plek !== 'afstand' ? [...inTo, ...inCc] : [];
  const laad = () => api('sc.lijst', { ticketId: t.id }, { quiet: true }).then((r) => setLijst(r.calls)).catch(() => setLijst([]));
  useEffect(() => {
    api('sc.opties', {}, { quiet: true }).then((r) => { setO(r); setV((x) => ({ ...x, who: x.who || r.me || '' })); }).catch((e) => setO({ error: e.message, people: [] }));
    laad();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const duur = (u) => { const [h, m] = v.van.split(':').map(Number); const e = h * 60 + m + u * 60; setV({ ...v, tot: `${pad(Math.floor(e / 60) % 24)}:${pad(e % 60)}` }); };
  const ok = v.who && v.datum && v.van && v.tot && v.tot > v.van && v.description.trim() && (bewerk || !uitnodigen || plek === 'afstand' || (genodigden.length && !inFout.length));
  const opslaan = async () => {
    const body = { start: `${v.datum}T${v.van}`, end: `${v.datum}T${v.tot}`, description: v.description.trim() };
    if (bewerk) {
      const x = await act('sc.wijzig', { id: bewerk, ...body }, { msg: 'Service call verplaatsen...' });
      if (x) { toast(x.calendarError ? `Verplaatst in Autotask; agenda niet bijgewerkt: ${x.calendarError}` : 'Service call verplaatst (ook in de agenda).', x.calendarError ? 'e' : 'g'); setBewerk(null); setGewijzigd(true); laad(); }
      return;
    }
    const waar = { locatie: adres.trim() || 'Op locatie bij de klant', online: 'Online (Teams)', afstand: 'Op afstand', kantoor: 'Bij Justdata' }[plek];
    const x = await act('sc.nieuw', { ticketId: t.id, who: v.who, ...body, invite: genodigden, teams: plek === 'online', address: waar }, { msg: 'Service call inplannen...' });
    if (x) {
      toast(`Service call ingepland${x.calendar ? ' en in de agenda gezet' : ''}${x.invited ? `; ${x.invited} genodigde(n) krijgen een uitnodiging` : ''}${x.planned ? '; ticket staat op Gepland' : ''}.`, 'g');
      if (x.calendarError) toast(`Niet in de agenda: ${x.calendarError}`, 'e');
      setV({ ...v, description: '' }); setGewijzigd(true); laad();
    }
  };
  const annuleer = async (s) => {
    if (!await ask(`Service call van ${toon(s.start)} annuleren? Hij verdwijnt ook uit de agenda${s.invite?.length ? `; ${s.invite.length} genodigde(n) krijgen een annulering` : ''}.`, 'Annuleren')) return;
    if (await act('sc.verwijder', { id: s.id }, { msg: 'Annuleren...' })) { setGewijzigd(true); laad(); }
  };
  const verplaats = (s) => { setBewerk(s.id); setV({ ...v, datum: s.start.slice(0, 10), van: s.start.slice(11, 16), tot: s.end.slice(11, 16), description: s.description }); };
  const gekozen = o?.people.find((p) => p.key === v.who);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CalendarPlus size={18} />Service call voor ticket {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.title}{t.company ? ` · ${t.company}` : ''}. Komt in Autotask en in de Outlook-agenda van de collega. Ligt hij in de toekomst, dan gaat het ticket op Gepland. Wordt het ticket afgerond, dan ook de service call.</div>
      {!o ? <Loading text="Collega's ophalen..." /> : <>
        {o.error && <Msg kind="warn">{o.error}</Msg>}
        {!o.calendar && <Msg kind="warn">De agendakoppeling is nog niet ingericht: de service call komt wel in Autotask, maar nog niet in Outlook (directie: Instellingen &gt; Agenda &gt; Nu inrichten).</Msg>}
        {lijst && lijst.length > 0 && (
          <div className="card" style={{ padding: 10, marginBottom: 10 }}>
            <b>Ingepland</b>
            {lijst.map((s) => (
              <div key={s.id} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '5px 0', borderTop: '1px solid var(--bd)' }}>
                <CalendarClock size={15} />
                <span style={{ flex: 1 }}><b>{toon(s.start)}-{s.end.slice(11, 16)}</b> · {s.who || 'onbekend'} · {s.description}</span>
                {s.invite?.length > 0 && <Chip k="b" title={s.invite.join(', ')}>klant uitgenodigd</Chip>}{s.teams && <Chip>Teams</Chip>}
                {s.done ? <Chip k="g">afgerond</Chip> : <>{s.calendar && <Chip k="g" title="Staat in de Outlook-agenda"><CalendarCheck2 size={11} /> agenda</Chip>}
                  <Btn s onClick={() => verplaats(s)}>Verplaatsen</Btn><Btn s icon={CalendarX2} onClick={() => annuleer(s)} title="Annuleren" /></>}
              </div>))}
          </div>)}
        <b>{bewerk ? 'Service call verplaatsen' : 'Nieuwe service call'}</b>
        {!bewerk && <>
          <label className="f">Wie</label>
          <select value={v.who} onChange={z('who')} style={{ width: 'auto', minWidth: 320 }}>
            <option value="" disabled>Kies de collega</option>
            {o.people.map((p) => <option key={p.key} value={p.key}>{p.name}{p.mail ? '' : ' (geen agenda)'}</option>)}
          </select>
          {gekozen && <div className="hint">Agenda: {gekozen.mail || 'onbekend, stel het in bij Servicedesk > Instellingen > Agenda'}</div>}
        </>}
        <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div><label className="f">Datum</label><input type="date" value={v.datum} onChange={z('datum')} style={{ width: 160 }} /></div>
          <div><label className="f">Van</label><Tijd value={v.van} onChange={z('van')} style={{ width: 110 }} /></div>
          <div><label className="f">Tot</label><Tijd value={v.tot} onChange={z('tot')} style={{ width: 110 }} /></div>
          <div style={{ alignSelf: 'flex-end', paddingBottom: 6 }} className="btns">{[0.5, 1, 2, 4].map((u) => <Btn key={u} s onClick={() => duur(u)}>{u < 1 ? '30 min' : `${u} uur`}</Btn>)}</div>
        </div>
        <label className="f">Wat gaat er gebeuren?</label>
        <textarea rows={3} value={v.description} onChange={z('description')} placeholder="Bijv. Laptop ophalen voor reparatie scherm, of: nieuwe pc installeren op locatie" />
        {!bewerk && <>
          <label className="f">Waar</label>
          <div className="pk-soorten">{[['locatie', 'Op locatie bij de klant'], ['online', 'Online (Teams)'], ['afstand', 'Op afstand (zonder de klant)'], ['kantoor', 'Bij Justdata']].map(([k, l]) =>
            <button key={k} type="button" className={plek === k ? 'aan' : ''} onClick={() => setPlek(k)}>{l}</button>)}</div>
          {plek === 'locatie' && <input value={adres} onChange={(e) => setAdres(e.target.value)} placeholder="Adres of ruimte (optioneel)" />}
          {plek !== 'afstand' && <label className="check" style={{ marginTop: 8 }}><input type="checkbox" checked={uitnodigen} onChange={(e) => setUitnodigen(e.target.checked)} /> De klant uitnodigen (Outlook-uitnodiging{plek === 'online' ? ' met Teams-link' : ''}; komt ook als notitie op het ticket)</label>}
          {uitnodigen && plek !== 'afstand' && (contacten ? <Ontvangers value={ont} onChange={setOnt} contacts={contacten} bedrijf={{ id: bedrijf, name: t.company }} ccHint="Bijv. een collega van de klant (optioneel)" />
            : <Loading text="Contactpersonen ophalen..." />)}
        </>}
        {bewerk && lijst?.find((s) => s.id === bewerk)?.invite?.length > 0 && <div className="hint">De genodigden krijgen de nieuwe tijd van Outlook.</div>}
      </>}
      <div className="foot">
        {bewerk ? <button className="btn" onClick={() => setBewerk(null)}>Terug</button> : <button className="btn" onClick={() => close(gewijzigd)}>Sluiten</button>}
        <button className="btn p" disabled={!o || !ok} onClick={opslaan}><Save size={14} /> {bewerk ? 'Verplaatsen' : genodigden.length ? 'Inplannen en uitnodigen' : 'Inplannen'}</button></div>
    </>);
}

// Servicedesk > Instellingen (app-beheerder): in welke agenda komt wie (gedeelde resource met een rol per collega)
export function AgendaKoppeling() {
  const [d, setD] = useState(null);
  const [mail, setMail] = useState({});
  const laad = () => api('sc.agenda', {}, { quiet: true }).then((r) => { setD(r); setMail(Object.fromEntries(r.people.map((p) => [p.key, p.mail]))); }).catch((e) => setD({ error: e.message, people: [] }));
  useEffect(() => { laad(); }, []);
  if (!d) return null;
  const bewaar = async (p) => { if (await act('sc.agenda.koppel', { key: p.key, mail: mail[p.key] }, { msg: 'Opslaan...' })) { toast('Opgeslagen.', 'g'); laad(); } };
  return (
    <Card title="Agenda (service calls)" icon={CalendarClock}>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <MailInrichten onKlaar={laad} />
      {d.configured && d.until && <div className="hint" style={{ marginTop: 0 }}>Geheim geldig tot {d.until.slice(0, 10).split('-').reverse().join('-')}.</div>}
      <div className="hint">Standaard komt een service call in de agenda van het e-mailadres van de Autotask-resource. Heeft een (gedeelde) resource meerdere rollen, dan staat elke rol apart: vul daar het adres van de collega in.</div>
      <table style={{ width: '100%' }}><thead><tr><th>Medewerker (rol)</th><th>Agenda</th><th /></tr></thead>
        <tbody>{d.people.map((p) => (
          <tr key={p.key}><td>{p.name}{p.mapped && <Chip k="g">ingesteld</Chip>}</td>
            <td><input value={mail[p.key] || ''} onChange={(e) => setMail({ ...mail, [p.key]: e.target.value })} placeholder="naam@bedrijf.nl" style={{ width: 280 }} /></td>
            <td><Btn s onClick={() => bewaar(p)} disabled={(mail[p.key] || '') === (p.mail || '')}>Opslaan</Btn></td></tr>))}</tbody></table>
    </Card>);
}
