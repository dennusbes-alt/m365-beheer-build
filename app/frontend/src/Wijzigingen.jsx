// Licentie-, telefonie-, pakket- en abonnementswijzigingen. Bij Justdata betekent Ready to Invoice: afgerond, met een wijziging die nog
// in Exact moet. Daarom:
// - WijzigingInvoer: wie een ticket afrondt als 'Afgerond + licentie/telefonie gewijzigd' vult in wat er bij of af ging (of het ticket
//   heeft al een aanvraag). v2.105: licentie (met gekozen dienst), telefonie, abonnement en pakket gaan DIRECT op het standaard
//   servicedeskcontract; alleen een vrij ingevulde licentie wordt een aanvraag voor de directie.
// - Maandwijzigingen (Facturatie en Servicedesk > Licenties): alles wat op contracten wijzigde, af te vinken als verwerkt in Exact;
//   daarna gaat het ticket van Ready to Invoice naar Complete.
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, ClipboardCheck, ExternalLink, KeyRound, Minus, Package, Phone, Plus, Smartphone, RotateCcw, Search, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Chip, Loading, Kies, Vernieuw } from './ui.jsx';
import { openTicket } from './store.jsx';
import { LicentieKeuze, TelefonieKeuze, licKlaar, licVelden } from './Licenties.jsx';
import { AbonnementKeuze } from './Abonnementen.jsx';

const SOORT_KLEUR = { licentie: 'b', telefonie: 'g', pakket: 'o', abonnement: '', contract: 'g' };
const dmj = (s) => { const d = String(s || ''); return d.length >= 10 ? `${d.slice(8, 10)}-${d.slice(5, 7)}-${d.slice(0, 4)}${d.slice(10, 16)}` : d; };
const MAAND = (m) => { const [j, mm] = String(m).split('-'); return new Date(+j, +mm - 1, 1).toLocaleDateString('nl-NL', { month: 'long', year: 'numeric' }); };
const nieuweRij = () => ({ soort: 'licentie', lic: { product: '' }, tel: { key: '', product: '' }, abo: {}, pak: {}, qty: 1, forWho: '' });
const rijKlaar = (r) => (r.soort === 'telefonie' ? !!r.tel.key : r.soort === 'abonnement' ? !!r.abo?.key : r.soort === 'pakket' ? !!r.pak?.itemId : licKlaar(r.lic))
  && !!(parseInt(r.qty, 10) || 0);

// ---------------------------------------------------------------- invoer bij afronden
export const wijzigingOk = (v) => !!v && (v.rows || []).every(rijKlaar) && ((v.rows || []).length > 0 || (v.existing || 0) > 0);
export const wijzigingVelden = (v) => (v?.rows || []).map((r) => ({
  soort: r.soort, qty: parseInt(r.qty, 10) || 0, forWho: (r.forWho || '').trim(),
  ...(r.soort === 'telefonie' ? { iponeKey: r.tel.key, product: r.tel.product } : r.soort === 'abonnement' ? { aboKey: r.abo.key, product: r.abo.product }
    : r.soort === 'pakket' ? { itemId: r.pak.itemId, product: r.pak.product } : licVelden(r.lic)) }));

export function WijzigingInvoer({ t, value, onChange }) {
  const [bestaand, setBestaand] = useState(null);
  const v = value || { rows: [], existing: 0 };
  const vRef = useRef(v);
  vRef.current = v;
  useEffect(() => {
    if (!t?.id) { setBestaand([]); if (!v.rows.length) onChange({ rows: [nieuweRij()], existing: 0 }); return; }
    api('lic.ticket', { ticketId: t.id }, { quiet: true }).then((r) => {
      setBestaand(r.requests || []);
      onChange({ rows: (r.requests || []).length ? vRef.current.rows : (vRef.current.rows.length ? vRef.current.rows : [nieuweRij()]), existing: (r.requests || []).length });
    }).catch(() => { setBestaand([]); onChange({ rows: vRef.current.rows.length ? vRef.current.rows : [nieuweRij()], existing: 0 }); });
  }, [t?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (i, w) => onChange({ ...v, rows: v.rows.map((r, n) => (n === i ? { ...r, ...w } : r)) });
  if (bestaand === null) return <div className="hint">Licentiewijzigingen van dit ticket ophalen...</div>;
  return (
    <div className="card" style={{ padding: '8px 12px', marginTop: 8, borderColor: 'var(--ac, #00aeef)' }}>
      <b style={{ color: 'var(--navy)' }}>Welke licentie, telefonie, abonnement of pakket is er bij of af gegaan?</b>
      <div className="hint" style={{ marginTop: 2 }}>Gaat bij het afronden direct op het standaard servicedeskcontract van de klant en komt bij de abonnementswijzigingen voor Exact
        (Facturatie). Alleen een vrij ingetypte licentie gaat eerst langs de directie. Pax8/IPOne zelf bestellen of opzeggen blijft handwerk.
        Zodra alles in Exact staat, gaat het ticket vanzelf van Ready to Invoice naar Complete.</div>
      {bestaand.length > 0 && <div style={{ margin: '6px 0' }}>
        <div className="hint" style={{ margin: 0 }}>Al vastgelegd bij dit ticket:</div>
        {bestaand.map((x) => <div key={x.id} style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 3 }}>{x.tel ? <Phone size={13} /> : <KeyRound size={13} />}<span>{x.text}</span>
          <Chip k={x.status === 'afgerond' ? 'g' : 'o'}>{x.status === 'afgerond' ? `verwerkt${x.doneBy ? ` door ${x.doneBy}` : ''}` : x.status === 'opgepakt' ? 'opgepakt' : 'nog te verwerken'}</Chip></div>)}
      </div>}
      {v.rows.map((r, i) => {
        const n = parseInt(r.qty, 10) || 0;
        return (
          <div key={i} style={{ borderTop: i || bestaand.length ? '1px solid var(--bd, #e3e8ee)' : 0, paddingTop: 8, marginTop: 8 }}>
            <div className="btns" style={{ margin: '0 0 6px', alignItems: 'center' }}>
              <Kies on={r.soort === 'licentie'} icon={KeyRound} onClick={() => zet(i, { soort: 'licentie' })}>Licentie</Kies>
              <Kies on={r.soort === 'telefonie'} icon={Phone} onClick={() => zet(i, { soort: 'telefonie' })}>Telefonie</Kies>
              <Kies on={r.soort === 'abonnement'} icon={Smartphone} onClick={() => zet(i, { soort: 'abonnement' })} title="Telefoon- en tabletbeheer (Intune), Secudoc">Abonnement</Kies>
              <Kies on={r.soort === 'pakket'} icon={Package} onClick={() => zet(i, { soort: 'pakket' })} title="Gebruiker erbij of eraf in het pakket (service bundle)">Pakket</Kies>
              <span style={{ marginLeft: 'auto' }} />
              <Btn s icon={Minus} onClick={() => zet(i, { qty: n - 1 === 0 ? -1 : n - 1 })} title="Eraf (bijv. uit dienst)" />
              <input type="number" value={r.qty} onChange={(e) => zet(i, { qty: e.target.value })} style={{ width: 70, textAlign: 'center' }} />
              <Btn s icon={Plus} onClick={() => zet(i, { qty: n + 1 === 0 ? 1 : n + 1 })} title="Erbij" />
              <span className="hint" style={{ margin: 0, minWidth: 70 }}>{n > 0 ? `${n} erbij` : n < 0 ? `${-n} eraf` : ''}</span>
              {(v.rows.length > 1 || bestaand.length > 0) && <Btn s icon={Trash2} title="Deze regel weghalen" onClick={() => onChange({ ...v, rows: v.rows.filter((_, k) => k !== i) })} />}
            </div>
            {r.soort === 'telefonie' ? <TelefonieKeuze t={{ companyId: t?.companyId, company: t?.company }} value={r.tel} onChange={(w) => zet(i, { tel: w })} />
              : r.soort === 'abonnement' ? <AbonnementKeuze kind="abonnement" value={r.abo || {}} onChange={(w) => zet(i, { abo: w })} />
                : r.soort === 'pakket' ? <AbonnementKeuze kind="pakket" value={r.pak || {}} onChange={(w) => zet(i, { pak: w })} />
                  : <LicentieKeuze value={r.lic} onChange={(w) => zet(i, { lic: w })} />}
            <input value={r.forWho} onChange={(e) => zet(i, { forWho: e.target.value })} placeholder="Voor wie (optioneel), bijv. de naam van de medewerker" style={{ width: '100%', marginTop: 6 }} />
          </div>);
      })}
      <div className="btns" style={{ marginTop: 6 }}>
        <Btn s icon={Plus} onClick={() => onChange({ ...v, rows: [...v.rows, nieuweRij()] })}>{v.rows.length ? 'Nog een wijziging' : 'Wijziging toevoegen'}</Btn>
        {!wijzigingOk(v) && <span className="hint" style={{ margin: 0, color: 'var(--or)' }}>{v.rows.length ? 'Kies wat er wijzigde en het aantal.' : 'Voeg de wijziging toe.'}</span>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- maandwijzigingen (Exact)
export default function Maandwijzigingen() {
  const [maand, setMaand] = useState('open');
  const [d, setD] = useState(null);
  const [sel, setSel] = useState([]);
  const [sluit, setSluit] = useState(true);
  const laad = (fresh) => api('lic.mw.lijst', { month: maand, fresh: !!fresh }, { quiet: true }).then((r) => { setD(r); setSel([]); }).catch((e) => setD({ error: e.message }));
  const [wissel, setWissel] = useState(false);   // v2.157.1: andere maand: oude lijst gedimd i.p.v. leeg
  useEffect(() => { setWissel(true); laad(false).finally(() => setWissel(false)); }, [maand]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Maandwijzigingen ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const exact = async (ids, done) => {
    const r = await act('lic.mw.exact', { ids, done, closeTickets: sluit }, { msg: done ? 'Afvinken...' : 'Terugzetten...' });
    if (r) {
      toast(`${r.changed} wijziging(en) ${done ? 'verwerkt in Exact' : 'teruggezet'}${r.closed ? `; ${r.closed} ticket(s) naar Complete` : ''}.`
        + `${r.kept?.length ? ` Blijft op Ready to Invoice (nog uren of producten open in Facturatie): ${r.kept.join(', ')}.` : ''}${r.errors?.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`,
      r.errors?.length ? 'e' : r.kept?.length ? 'w' : 'g');
      laad(true);
    }
  };
  const nieuw = async (pre) => { if (await openModal((close) => <NieuweWijziging pre={pre} kinds={d.kinds} close={close} />)) laad(true); };
  const geen = async (t) => {
    if (!await ask(`${t.number}: er hoefde niets in Exact? Het ticket gaat van Ready to Invoice naar Complete (niet als er nog uren of producten in Facturatie openstaan).`, 'Op Complete')) return;
    const r = await act('lic.mw.geen', { ids: [t.id] }, { msg: 'Op Complete zetten...' });
    if (!r) return;
    if (r.kept?.length) toast(`${t.number} blijft op Ready to Invoice: er staan nog uren of producten open in Facturatie. 'Verwerkt in Exact' in Facturatie zet het daarna op Complete.`, 'w');
    else if (r.errors?.length) toast(`Niet gelukt: ${r.errors.join('; ')}`, 'e');
    laad(true);
  };
  const weg = async (x) => { if (await ask(`'${x.qty ? `${x.qty > 0 ? '+' : ''}${x.qty} ` : ''}${x.item}' weghalen uit de maandwijzigingen? (Het contract verandert niet.)`, 'Weghalen', true) && await act('lic.mw.weg', { id: x.id }, { msg: 'Weghalen...' })) laad(true); };
  const naarLicenties = () => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'licenties' } }));
  const zonder = d.readyToInvoice.filter((t) => !t.changes && !t.requestsOpen.length);
  const alleIds = d.customers.flatMap((k) => k.items.filter((x) => !x.exact).map((x) => x.id));
  return (
    <div>
      <div className="btns" style={{ alignItems: 'center', margin: '0 0 10px' }}>
        <select value={maand} onChange={(e) => setMaand(e.target.value)} style={{ width: 'auto' }}>
          <option value="open">Nog niet in Exact (alle maanden)</option>
          {d.months.map((m) => <option key={m} value={m}>{MAAND(m)}</option>)}
        </select>
        <Vernieuw s onClick={() => laad(true)} />
        {d.canCheck && <Btn s icon={Plus} onClick={() => nieuw(null)} title="Iets wat buiten de app is gewijzigd en nog in Exact moet">Wijziging zelf vastleggen</Btn>}
        <span className="hint" style={{ margin: '0 0 0 auto' }}>{d.totals.open} wijziging(en) nog niet in Exact</span>
      </div>
      <div className={wissel ? 'bijwerken' : undefined}>
      <div className="hint" style={{ marginTop: 0 }}>Alles wat via de app op contracten is gewijzigd (licenties, telefonie, pakketten, abonnementen en diensten), plus wat bij het afronden van tickets is opgegeven.
        Vink af wat in Exact is verwerkt. Zijn alle wijzigingen van een ticket verwerkt, dan gaat het ticket van Ready to Invoice naar Complete.</div>

      {d.pending.length > 0 && <Card title={`Nog te verwerken door de directie (${d.pending.length})`} icon={KeyRound} right={<Btn s onClick={naarLicenties}>Naar Licenties</Btn>}>
        <div className="hint" style={{ marginTop: 0 }}>Aanvragen die nog in Pax8/IPOne en op het contract moeten (Servicedesk &gt; Licenties). Na afronden komen ze hieronder om in Exact te verwerken.</div>
        <table style={{ width: '100%' }}><tbody>{d.pending.map((x) => (
          <tr key={x.id}><td><Chip k={SOORT_KLEUR[x.kind]}>{d.kinds[x.kind]}</Chip></td><td><b>{x.text}</b></td><td>{x.company}</td>
            <td>{x.ticketId ? <button type="button" className="linkknop" onClick={() => openTicket(x.ticketId)}>{x.ticketNumber || 'ticket'}</button> : ''}</td>
            <td className="hint">{x.atClose ? 'opgegeven bij afronden' : 'aangevraagd'} door {x.by} · {dmj(x.at)}</td><td><Chip k={x.status === 'opgepakt' ? 'b' : 'o'}>{x.status}</Chip></td></tr>))}</tbody></table>
      </Card>}

      <div style={{ height: 10 }} />
      <Card title={maand === 'open' ? 'In Exact verwerken' : `Wijzigingen ${MAAND(maand)}`} icon={ClipboardCheck}
        right={d.canCheck && alleIds.length > 0 ? <AllesVink ids={alleIds} value={sel} onChange={setSel} label="Alles selecteren" /> : null}>
        {d.canCheck && sel.length > 0 && <div className="sdq-bulk"><b>{sel.length} gekozen</b>
          <Btn s v="p" icon={CheckCircle2} onClick={() => exact(sel, true)}>Verwerkt in Exact</Btn>
          <label className="chk" style={{ margin: 0 }}><input type="checkbox" checked={sluit} onChange={(e) => setSluit(e.target.checked)} /><span>tickets daarna op Complete</span></label>
          <Btn s onClick={() => setSel([])}>Selectie opheffen</Btn></div>}
        {!d.customers.length && <div className="hint">{maand === 'open' ? 'Alles staat in Exact.' : 'Geen wijzigingen in deze maand.'}</div>}
        {d.customers.map((k) => (
          <div key={k.id} style={{ marginBottom: 12 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '8px 0 4px' }}><b style={{ color: 'var(--navy)' }}>{k.name || 'Onbekende klant'}</b>
              {k.open > 0 ? <Chip k="o">{k.open} nog in Exact</Chip> : <Chip k="g">alles in Exact</Chip>}</div>
            <table style={{ width: '100%' }}><tbody>{k.items.map((x) => (
              <tr key={x.id} style={{ opacity: x.exact ? 0.6 : 1 }}>
                {d.canCheck && <td style={{ width: 28 }}>{!x.exact && <input type="checkbox" checked={sel.includes(x.id)} onChange={(e) => setSel(e.target.checked ? [...sel, x.id] : sel.filter((y) => y !== x.id))} />}</td>}
                <td style={{ width: 120 }}><Chip k={SOORT_KLEUR[x.kind]}>{d.kinds[x.kind] || x.kind}</Chip></td>
                <td><b>{x.qty ? `${x.qty > 0 ? '+' : ''}${x.qty} ` : ''}{x.item}</b>{x.forWho ? <span className="hint" style={{ margin: 0 }}> · {x.forWho}</span> : ''}
                  {x.contract && <div className="hint" style={{ margin: 0 }}>{x.contract}{x.price != null ? ` · € ${Number(x.price).toFixed(2).replace('.', ',')} p/st` : ''}</div>}</td>
                <td>{x.ticketId ? <button type="button" className="linkknop" onClick={() => openTicket(x.ticketId)}>{x.ticketNumber || 'ticket'}</button> : ''}</td>
                <td className="hint">{x.by}{x.by ? ' · ' : ''}{dmj(x.at)}</td>
                <td style={{ whiteSpace: 'nowrap' }}>{x.exact ? <span title={x.exact.note || ''}><Chip k="g">in Exact</Chip> <span className="hint" style={{ margin: 0 }}>{x.exact.by} {dmj(x.exact.at)}</span>
                  {d.canCheck && <Btn s icon={RotateCcw} title="Terugzetten: nog niet in Exact" onClick={() => exact([x.id], false)} />}</span>
                  : d.canCheck ? <><Btn s icon={CheckCircle2} onClick={() => exact([x.id], true)}>In Exact</Btn><Btn s icon={Trash2} title="Verkeerd vastgelegd: weghalen" onClick={() => weg(x)} /></> : <Chip k="o">nog in Exact</Chip>}</td>
              </tr>))}</tbody></table>
          </div>))}
      </Card>

      <div style={{ height: 10 }} />
      <Card title={`Tickets op Ready to Invoice (${d.readyToInvoice.length})`} icon={ExternalLink}>
        {d.rtiError && <Msg kind="warn">{d.rtiError}</Msg>}
        {zonder.length > 0 && <Msg kind="warn">{zonder.length} ticket(s) op Ready to Invoice zonder vastgelegde wijziging: leg vast wat er moet worden verwerkt, of zet het ticket op Complete als er niets in Exact hoeft.</Msg>}
        {!d.readyToInvoice.length && <div className="hint">Geen tickets op Ready to Invoice.</div>}
        <div className="rti-lijst">{d.readyToInvoice.map((t) => (
          <div key={t.id} className="rti-kaart">
            <div className="rti-kop">
              <button type="button" className="linkknop" onClick={() => openTicket(t.id)}>{t.number}</button>
              <div className="rti-titel"><b>{t.title}</b><div className="hint" style={{ margin: 0 }}>{t.company} · {dmj(t.date)}</div></div>
              {t.requestsOpen.length ? <Chip k="o">{t.requestsOpen.length} aanvraag nog bij de directie</Chip>
                : t.changesOpen ? <Chip k="o">{t.changesOpen} nog in Exact</Chip> : t.changes ? <Chip k="g">alles in Exact</Chip> : <Chip k="r">geen wijziging vastgelegd</Chip>}
              <div className="rti-knoppen">{d.canCheck && !t.changes && !t.requestsOpen.length && <>
                <Btn s icon={Plus} onClick={() => nieuw({ companyId: t.companyId, company: t.company, ticketId: t.id, ticketNumber: t.number })}>Wijziging vastleggen</Btn>
                <Btn s onClick={() => geen(t)}>Niets in Exact: op Complete</Btn></>}
                {d.canCheck && t.changes > 0 && !t.changesOpen && !t.requestsOpen.length && <Btn s onClick={() => geen(t)}>Op Complete</Btn>}</div>
            </div>
            <RtiDetails t={t} kinds={d.kinds} />
          </div>))}</div>
      </Card>
      </div>
    </div>);
}

// Per ticket op Ready to Invoice: wat er precies besteld, opgezegd of gewijzigd is (v2.110.4)
const STAAT = { exact: ['g', 'in Exact'], open: ['o', 'nog in Exact'], requested: ['o', 'aangevraagd, nog niet besteld'], picked: ['o', 'opgepakt door de directie'], done: ['b', 'verwerkt'] };
const BRON = { notitie: 'notitie', tijdregel: 'tijdregel', oplossing: 'oplossing', beschrijving: 'beschrijving' };
function RtiDetails({ t, kinds }) {
  const det = t.details || [];
  const uit = t.fromTicket || [];
  if (!det.length && !uit.length) return <div className="hint rti-niets">Niets over licenties of abonnementen gevonden in dit ticket.</div>;
  return (
    <div className="rti-det">
      {det.map((x, i) => (
        <div key={i} className="rti-regel">
          <span className={`rti-qty ${x.qty < 0 ? 'min' : 'plus'}`}>{x.qty ? `${x.qty > 0 ? '+' : ''}${x.qty}` : '•'}</span>
          <span className="rti-tekst"><b>{x.text}</b>
            <small>{[kinds?.[x.kind] || x.kind, x.forWho && `voor ${x.forWho}`, x.contract, x.until, x.by && `${x.by}${x.at ? ` · ${dmj(x.at)}` : ''}`].filter(Boolean).join(' · ')}</small></span>
          <Chip k={(STAAT[x.state] || STAAT.done)[0]}>{(STAAT[x.state] || STAAT.done)[1]}</Chip>
        </div>))}
      {!det.length && <>
        <div className="hint" style={{ margin: '4px 0 2px' }}>Nog niet vastgelegd in de app. Dit staat in het ticket:</div>
        {uit.map((x, i) => <div key={i} className="rti-regel uit"><span className="rti-qty">•</span><span className="rti-tekst">{x.text}<small>{BRON[x.src] || x.src}</small></span></div>)}
      </>}
    </div>);
}

function NieuweWijziging({ pre, kinds, close }) {
  const [v, setV] = useState({ kind: 'licentie', text: '', qty: 1, companyId: pre?.companyId ?? null, company: pre?.company || '' });
  const [q, setQ] = useState('');
  const [lijst, setLijst] = useState([]);
  const tm = useRef(null);
  useEffect(() => {
    clearTimeout(tm.current);
    if (pre || q.trim().length < 2) { setLijst([]); return undefined; }
    tm.current = setTimeout(() => api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => {}), 300);
    return () => clearTimeout(tm.current);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  const opslaan = async () => {
    const r = await act('lic.mw.nieuw', { ...v, qty: parseInt(v.qty, 10) || 0, ticketId: pre?.ticketId || null, ticketNumber: pre?.ticketNumber || '' }, { msg: 'Vastleggen...' });
    if (r) close(true);
  };
  return (
    <>
      <h3>Wijziging vastleggen{pre?.ticketNumber ? ` (${pre.ticketNumber})` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor iets wat buiten de app is gewijzigd en nog in Exact moet. Het contract in Autotask verandert hier niet.</div>
      <label className="f">Klant</label>
      {v.companyId != null ? <div className="btns" style={{ margin: 0, alignItems: 'center' }}><b>{v.company}</b>{!pre && <Btn s onClick={() => setV({ ...v, companyId: null, company: '' })}>Andere klant</Btn>}</div> : <>
        <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant in Autotask..." /></div>
        <div className="list" style={{ maxHeight: 180 }}>{lijst.map((c) => <div key={c.id} className="li" onClick={() => setV({ ...v, companyId: c.id, company: c.name })}><span className="m">{c.name}</span></div>)}</div></>}
      <label className="f">Soort</label>
      <div className="btns" style={{ margin: 0 }}>{Object.entries(kinds).map(([k, l]) => <Kies key={k} on={v.kind === k} onClick={() => setV({ ...v, kind: k })}>{l}</Kies>)}</div>
      <div className="row" style={{ gap: 10, alignItems: 'flex-end' }}>
        <div style={{ flex: 1 }}><label className="f">Wat is er gewijzigd?</label><input value={v.text} onChange={(e) => setV({ ...v, text: e.target.value })} placeholder="Bijv. Microsoft 365 Business Premium (maand-jaar)" style={{ width: '100%' }} /></div>
        <div><label className="f">Aantal (+/-)</label><input type="number" value={v.qty} onChange={(e) => setV({ ...v, qty: e.target.value })} style={{ width: 80 }} /></div>
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={v.companyId == null || v.text.trim().length < 3} onClick={opslaan}>Vastleggen</button></div>
    </>);
}
