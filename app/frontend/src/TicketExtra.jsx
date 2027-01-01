// Ticketvenster en bedrijfsvenster: waarschuwing uit Autotask bij de klant, het apparaat op het ticket (kiezen en losmaken) en de
// geschiedenis van een ticket (wie wijzigde wanneer wat). Backend: h_ticketextra.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, History, Laptop, Megaphone, Pencil, RefreshCw, Save, X } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { naarDatto } from './koppelingen.js';
import { Btn, Card, Chip, Leeg, Loading, norm, SearchBox } from './ui.jsx';

/** Waarschuwing van de klant en het gekoppelde apparaat bij een ticket; null zolang het laadt. */
export function useTicketExtra(t, gen = 0) {
  const [x, setX] = useState(null);
  const sleutel = `${t.companyId}|${t.ciId || ''}`;
  const nu = useRef('');
  nu.current = sleutel;
  useEffect(() => {
    if (t.companyId == null) { setX({ alerts: [], device: null, error: '' }); return; }
    setX((o) => (o?.sleutel === sleutel ? o : null));
    const zet = (r) => { if (nu.current === sleutel) setX({ ...r, sleutel }); };
    api('sd.ticket.extra', { companyId: t.companyId, ciId: t.ciId || null }, { quiet: true }).then(zet).catch((e) => zet({ alerts: [], device: null, error: e.message }));
  }, [sleutel, gen]); // eslint-disable-line react-hooks/exhaustive-deps
  return x;
}

export function KlantWaarschuwing({ x }) {
  if (!x?.alerts?.length) return null;
  return x.alerts.map((a) => (
    <Msg key={a.id} kind="warn"><b><Megaphone size={14} style={{ verticalAlign: -2 }} /> Let op bij deze klant</b>{a.type ? <span className="hint" style={{ margin: 0 }}> · {a.type}</span> : null}
      <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', marginTop: 3 }}>{a.text}</div></Msg>));
}

// ---------------------------------------------------------------- apparaat op het ticket
function ApparaatKiezen({ t, close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const laad = () => { setFout(''); api('sd.ticket.apparaten', { id: t.id }, { quiet: true }).then(setD).catch((e) => setFout(e.message)); };
  useEffect(laad, []); // eslint-disable-line react-hooks/exhaustive-deps
  const zoek = norm(q).trim();
  const lijst = (d?.items || []).filter((a) => !zoek || norm(`${a.name} ${a.product} ${a.serial} ${a.contact} ${a.user}`).includes(zoek));
  const zicht = lijst.slice(0, 200);
  return (
    <>
      <h3>Apparaat koppelen aan {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Apparaten van {t.company} uit Autotask. Die van de contactpersoon staan bovenaan.</div>
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading text="Apparaten ophalen uit Autotask..." />
        : !d.items.length ? <Leeg klein icon={Laptop} titel="Geen apparaten gevonden" uitleg="Bij deze klant staan geen actieve apparaten in Autotask. Ze komen daar vanuit Datto RMM als de koppeling aan staat." /> : <>
          <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, serienummer of gebruiker..." autoFocus />
          <div className="list" style={{ maxHeight: 360, marginTop: 8 }}>
            {zicht.map((a) => (
              <div key={a.id} className="li" role="button" tabIndex={0} onClick={() => close(a)} onKeyDown={(e) => { if (e.key === 'Enter') close(a); }}>
                <span className="m"><b>{a.name}</b><small>{[a.product, a.serial && `serienummer ${a.serial}`, a.contact, a.user && `laatst gebruikt door ${a.user}`].filter(Boolean).join(' · ') || 'geen verdere gegevens'}</small></span>
                {a.id === d.current ? <Chip k="b">gekoppeld</Chip> : a.own && <Chip k="g">van de contactpersoon</Chip>}</div>))}
            {!lijst.length && <div className="li empty">Niets gevonden.</div>}
          </div>
          {lijst.length > zicht.length && <div className="hint">De eerste {zicht.length} van {lijst.length}. Typ om te zoeken.</div>}
          {d.more && <div className="hint">Deze klant heeft meer apparaten dan de app ophaalt. Staat het er niet bij, koppel het dan in Autotask.</div>}</>}
      <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>{fout && <button type="button" className="btn p" onClick={laad}>Opnieuw proberen</button>}</div>
    </>);
}

export function ApparaatVeld({ t, x, opnieuw, lezen = false }) {
  const a = x?.device;
  const zet = async (ciId, msg) => {
    const r = await act('sd.ticket.koppelapparaat', { id: t.id, ciId }, { msg });
    if (!r) return;
    toast(!r.changed ? 'Er was niets te wijzigen.' : ciId ? `${r.name} gekoppeld aan ${t.number}.` : 'Apparaat losgemaakt van dit ticket.', 'g');
    opnieuw();
  };
  const kies = async () => { const k = await openModal((close) => <ApparaatKiezen t={t} close={close} />); if (k && k.id !== t.ciId) await zet(k.id, 'Apparaat koppelen...'); };
  const los = async () => { if (await ask(`${a?.name || 'Het apparaat'} losmaken van ${t.number}? Het apparaat zelf blijft bestaan.`, 'Losmaken')) await zet(null, 'Apparaat losmaken...'); };
  if (lezen && !t.ciId) return null;
  return (
    <div className="tv-veld"><label>Apparaat</label>
      {!t.ciId ? <Btn s icon={Laptop} onClick={kies}>Apparaat koppelen</Btn> : (
        <>
          <div className="btns" style={{ margin: 0 }}>
            {lezen || !a ? <span style={{ flex: 1 }}>{a?.name || (x ? `Apparaat ${t.ciId}` : 'Ophalen...')}</span>
              : <button type="button" className="tv-open" style={{ flex: 1 }} onClick={() => naarDatto(a.name)} title="Dit apparaat zoeken in Datto RMM">{a.name}</button>}
            {!lezen && <><Btn s onClick={kies}>Wijzigen</Btn><Btn s icon={X} onClick={los} title="Apparaat losmaken van dit ticket" aria-label="Losmaken" /></>}
          </div>
          {a && <div className="hint" style={{ margin: '2px 0 0' }}>{[a.product, a.serial && `serienummer ${a.serial}`, a.contact, !a.active && 'niet meer actief in Autotask'].filter(Boolean).join(' · ')}</div>}
          {x?.error && <div className="hint" style={{ margin: '2px 0 0' }}>{x.error}</div>}
        </>)}
    </div>);
}

// ---------------------------------------------------------------- geschiedenis (pas laden bij openen)
const KLEUR = { status: 'b', wie: 'g', queue: 'o' };
export function Geschiedenis({ t, gen = 0 }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [alles, setAlles] = useState(false);
  const laad = () => { setFout(''); api('sd.ticket.historie', { id: t.id }, { quiet: true }).then(setD).catch((e) => setFout(e.message)); };
  useEffect(() => { if (open) laad(); }, [open, gen, t.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const items = d?.items || [];
  const zicht = alles ? items : items.slice(0, 15);
  return (
    <Card title="Geschiedenis" icon={History} right={<button type="button" className="linkknop" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <>Inklappen <ChevronDown size={13} /></> : <>Tonen <ChevronRight size={13} /></>}</button>}>
      {!open ? <div className="hint" style={{ margin: 0 }}>Wie wijzigde wanneer de behandelaar, status of wachtrij?</div>
        : fout ? <Msg kind="err">{fout} <button type="button" className="linkknop" onClick={laad}>Opnieuw proberen</button></Msg>
          : !d ? <Loading text="Geschiedenis ophalen uit Autotask..." />
            : !items.length ? <div className="hint" style={{ margin: 0 }}>Autotask heeft geen wijzigingen van dit ticket.</div> : <>
              <div className="wu-lijst" style={{ maxHeight: 420 }}>{zicht.map((x) => (
                <div key={x.id}><Chip k={KLEUR[x.kind] || 'mu'}>{x.what}</Chip> {x.detail}<small>{x.at} · {x.by}</small></div>))}</div>
              {items.length > zicht.length && <button type="button" className="linkknop" style={{ marginTop: 6 }} onClick={() => setAlles(true)}>Alle {items.length} tonen</button>}
              {d.more && <div className="hint">Er zijn meer wijzigingen dan de app ophaalt. De rest staat in Autotask.</div>}</>}
    </Card>);
}

// ---------------------------------------------------------------- bedrijfsvenster: waarschuwing tonen en wijzigen
export function WaarschuwingKaart({ companyId }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [e, setE] = useState(null);   // {typeId, text, was}
  const laad = () => { setFout(''); return api('bd.waarschuwing', { companyId }, { quiet: true }).then(setD).catch((x) => setFout(x.message)); };
  useEffect(() => { setD(null); setE(null); laad(); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const bewaar = async (v) => {
    const r = await act('bd.waarschuwing.opslaan', { companyId, typeId: v.typeId, text: v.text.trim(), was: v.was }, { msg: 'Waarschuwing opslaan in Autotask...' });
    if (!r) { laad(); return; }   // de tekst blijft staan om opnieuw te proberen
    toast(!r.changed ? 'Er was niets te wijzigen.' : v.text.trim() ? 'Waarschuwing opgeslagen.' : 'Waarschuwing weggehaald.', 'g'); setE(null); laad();
  };
  const begin = (typeId) => { const a = d.alerts.find((y) => y.typeId === typeId); setE({ typeId, text: a?.text || '', was: a?.text || '' }); };
  const weg = async (a) => { if (await ask(`Waarschuwing "${a.type}" weghalen bij deze klant?\n\n${a.text}`, 'Weghalen', true)) await bewaar({ typeId: a.typeId, text: '', was: a.text }); };
  return (
    <Card title="Waarschuwing in Autotask" icon={Megaphone} right={d?.canEdit && !e && d.types.length > 0 && <Btn s icon={Pencil} onClick={() => begin((d.alerts[0] || d.types.find((y) => /ticket/i.test(y.label)) || d.types[0])[d.alerts[0] ? 'typeId' : 'id'])}>{d.alerts.length ? 'Bewerken' : 'Toevoegen'}</Btn>}>
      {fout && <Msg kind="warn">{fout} <button type="button" className="linkknop" onClick={laad}><RefreshCw size={12} /> Opnieuw proberen</button></Msg>}
      {!d ? !fout && <Loading /> : e ? <>
        <label className="f" style={{ marginTop: 0 }}>Waar moet hij verschijnen?</label>
        <select value={e.typeId} disabled={e.text !== e.was} title={e.text !== e.was ? 'Sla eerst op of annuleer' : undefined} onChange={(x) => begin(+x.target.value)} style={{ width: '100%' }}>{d.types.map((y) => <option key={y.id} value={y.id}>{y.label}</option>)}</select>
        <label className="f">Tekst</label>
        <textarea rows={4} maxLength={8000} value={e.text} autoFocus onChange={(x) => setE({ ...e, text: x.target.value })} style={{ width: '100%' }} />
        <div className="hint">Iedereen ziet dit bij een ticket van deze klant. Zet er geen wachtwoorden in.</div>
        <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" icon={Save} disabled={e.text.trim() === e.was.trim() || (!e.text.trim() && !e.was)} onClick={() => bewaar(e)}>{e.was && !e.text.trim() ? 'Weghalen' : 'Opslaan'}</Btn><Btn s onClick={() => setE(null)}>Annuleren</Btn></div>
      </> : !d.alerts.length ? <div className="hint" style={{ margin: 0 }}>Geen waarschuwing bij deze klant.</div>
        : d.alerts.map((a) => (
          <div key={a.id} style={{ marginBottom: 8 }}><b><AlertTriangle size={13} style={{ verticalAlign: -2 }} /> {a.type}</b>{d.canEdit && <> <button type="button" className="linkknop" onClick={() => weg(a)}>weghalen</button></>}
            <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{a.text}</div></div>))}
    </Card>);
}
