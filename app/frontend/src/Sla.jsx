// Instellingen > SLA (v2.121): de SLA van Justdata (SLA 1.0 uit Contractdocumenten) als standaard, in de app én in Autotask.
// Autotask kan een SLA zelf niet via de API aanmaken: eenmalig in Autotask maken (instructie), hier kiezen; daarna krijgt elk contract
// dat de app aanmaakt deze SLA, en zet je hem in één keer op alle lopende contracten en open tickets. Werktijden en feestdagen gaan wel via de API.
import { useEffect, useState } from 'react';
import { CalendarClock, CheckCircle2, ClipboardList, RefreshCw, ShieldCheck } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading } from './ui.jsx';

const DAG = { monday: 'ma', tuesday: 'di', wednesday: 'wo', thursday: 'do', friday: 'vr', saturday: 'za', sunday: 'zo' };

export default function SlaInstellingen() {
  const [d, setD] = useState(null);
  const [keuze, setKeuze] = useState('');
  const laad = (fresh = false) => api('sla.status', { fresh, counts: true }, { quiet: true })
    .then((r) => { setD(r); setKeuze(String(r.chosen?.slaId ?? r.suggest?.id ?? '')); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="SLA en Autotask lezen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const gekozen = d.chosen && d.known;
  const kies = async () => {
    const r = await act('sla.kies', { slaId: Number(keuze) }, { msg: 'Standaard-SLA opslaan...' });
    if (r) { toast(`Standaard-SLA: ${r.chosen.slaName}. Nieuwe contracten krijgen deze SLA.`, 'g'); laad(); }
  };
  const toepassen = async () => {
    const t = await act('sla.toepassen', { what: 'both' }, { msg: 'Tellen...' });
    if (!t) return;
    if (!t.contracts && !t.tickets) { toast('Alle lopende contracten en open tickets hebben de standaard-SLA al.', 'g'); return; }
    if (!await ask(`De standaard-SLA '${d.chosen.slaName}' zetten op ${t.contracts} lopend(e) contract(en) en ${t.tickets} open ticket(s) in Autotask?\n\nLanglopende tickets (bewust buiten de SLA) worden overgeslagen. Autotask rekent de deadlines van die tickets daarna opnieuw uit.`, 'Op alles zetten')) return;
    const r = await act('sla.toepassen', { what: 'both', apply: true }, { msg: 'SLA op contracten en tickets zetten...' });
    if (r) { toast(`${r.ok} bijgewerkt${r.failed ? `, ${r.failed} niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}.`, r.failed ? 'e' : 'g'); laad(); }
  };
  const werktijden = async () => {
    if (!await ask(`In Autotask (Justdata zelf, standaardlocatie):\n- werktijden ma-vr ${d.werktijd.van}-${d.werktijd.tot}, weekend geen kantoortijd\n- ${h?.holidaySet ? `bestaande feestdagenset '${h.holidaySet}' aangevuld` : "feestdagenset 'Nederland (SLA Justdata)'"} met de algemeen erkende feestdagen van dit en volgend jaar, op feestdagen geen kantoortijd\n- tijdzone Amsterdam\n\nDe SLA-klok van Autotask telt daarna alleen deze kantooruren.`, 'Instellen')) return;
    const r = await act('sla.werktijden', {}, { msg: 'Werktijden en feestdagen in Autotask zetten...' });
    if (r) { toast(r.steps.join('. ') + '.', 'g'); laad(); }
  };
  const h = d.hours;
  return (
    <>
      <Card title="Standaard-SLA in Autotask" icon={ShieldCheck} right={<Btn s icon={RefreshCw} onClick={() => laad(true)} title="SLA's opnieuw uit Autotask lezen">Vernieuwen</Btn>}>
        <div className="hint" style={{ marginTop: 0 }}>De SLA die de app als contractdocument maakt is de SLA van Justdata. Kies hier dezelfde SLA in Autotask: elk contract dat de app aanmaakt
          (samensteller, Full Service, Time &amp; Materials, vaste prijs, diensten, kopie) krijgt hem dan automatisch, en tickets op die contracten volgen hem.</div>
        {!gekozen && !d.suggest && <Msg kind="warn">Autotask heeft nog geen SLA van Justdata. Autotask laat een SLA niet via de API aanmaken: maak hem eenmalig in Autotask (stappen hieronder) en klik dan op Vernieuwen.</Msg>}
        {d.chosen && !d.known && <Msg kind="warn">De gekozen SLA '{d.chosen.slaName}' bestaat niet meer in Autotask. Kies opnieuw.</Msg>}
        {d.canEdit ? (
          <div className="btns" style={{ alignItems: 'center' }}>
            <select value={keuze} onChange={(e) => setKeuze(e.target.value)} style={{ minWidth: 260 }}>
              <option value="">Kies de SLA in Autotask...</option>
              {d.slas.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <Btn v="p" icon={CheckCircle2} disabled={!keuze || (gekozen && String(d.chosen.slaId) === keuze)} onClick={kies}>Als standaard gebruiken</Btn>
            {gekozen && <Chip k="g">standaard: {d.chosen.slaName}</Chip>}
            {!gekozen && d.suggest && <Chip k="b">voorstel: {d.suggest.name}</Chip>}
          </div>) : gekozen ? <Chip k="g">standaard: {d.chosen.slaName}</Chip> : null}
        {gekozen && (
          <div className="card" style={{ padding: '8px 12px', marginTop: 10, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            {d.countError ? <span className="hint" style={{ margin: 0 }}>Tellen lukte niet: {d.countError}</span> : <>
              <Chip k={d.contracts?.other ? 'o' : 'g'}>{d.contracts?.other ? `${d.contracts.other} van ${d.contracts.total} lopende contracten met een andere SLA` : `alle ${d.contracts?.total ?? 0} lopende contracten op de SLA`}</Chip>
              <Chip k={d.tickets?.other ? 'o' : 'g'}>{d.tickets?.other ? `${d.tickets.other} van ${d.tickets.total} open tickets met een andere SLA` : `alle ${d.tickets?.total ?? 0} open tickets op de SLA`}</Chip></>}
            {d.canEdit && (d.contracts?.other > 0 || d.tickets?.other > 0) && <Btn s v="p" style={{ marginLeft: 'auto' }} onClick={toepassen}>Op alle lopende contracten en open tickets zetten</Btn>}
          </div>)}
        <details style={{ marginTop: 10 }} open={!gekozen && !d.suggest}>
          <summary style={{ cursor: 'pointer', fontWeight: 700, color: 'var(--navy)' }}><ClipboardList size={14} /> De SLA eenmalig in Autotask aanmaken</summary>
          <ol style={{ margin: '6px 0 0', paddingLeft: 20 }}>{d.instructie.map((s, i) => <li key={i} style={{ margin: '3px 0' }}>{s}</li>)}</ol>
        </details>
      </Card>
      <div style={{ height: 14 }} />
      <Card title="Werktijden en feestdagen in Autotask" icon={CalendarClock} right={d.canEdit && <Btn s v={h?.ok ? '' : 'p'} onClick={werktijden}>Werktijden en feestdagen instellen</Btn>}>
        <div className="hint" style={{ marginTop: 0 }}>Volgens de SLA (artikel 2.1): ma-vr {d.werktijd.van}-{d.werktijd.tot} ({d.werktijd.tz}), niet op Nederlandse feestdagen; een werkdag = {String(d.werktijd.werkdagUren).replace('.', ',')} kantooruur. Autotask rekent de SLA-deadlines met deze tijden.</div>
        {d.hoursError ? <Msg kind="warn">Werktijden lezen lukte niet: {d.hoursError}</Msg> : !h?.found ? <div className="hint">Geen standaardlocatie gevonden in Autotask.</div> : (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <b>{h.name}:</b>
            {Object.entries(h.days).map(([k, [van, tot]]) => <Chip key={k} k={(k === 'saturday' || k === 'sunday') ? (van ? 'o' : '') : (van === d.werktijd.van && tot === d.werktijd.tot ? 'g' : 'o')}>{DAG[k]} {van ? `${van}-${tot}` : 'dicht'}</Chip>)}
            <Chip k={h.holidaySet ? 'g' : 'o'}>{h.holidaySet ? `feestdagen: ${h.holidaySet}` : 'geen feestdagenset'}</Chip>
            {h.timeZone && <span className="hint" style={{ margin: 0 }}>{h.timeZone}</span>}
            {h.ok && <Chip k="g">volgens de SLA</Chip>}
          </div>)}
      </Card>
      <div style={{ height: 14 }} />
      <Card title="Normen uit de SLA" icon={ShieldCheck}>
        <table style={{ width: '100%' }}><thead><tr style={{ whiteSpace: 'nowrap' }}><th>Prioriteit</th><th>In Autotask</th><th>Wanneer</th><th>Respons</th><th>Streefherstel</th><th>Voortgang</th></tr></thead>
          <tbody>{d.normen.map((n) => (
            <tr key={n.p}><td style={{ whiteSpace: 'nowrap' }}><b>{n.p} {n.naam}</b></td><td>{n.autotask}</td><td className="hint" style={{ margin: 0 }}>{n.wat}</td>
              <td style={{ whiteSpace: 'nowrap' }}>{n.responsTekst}</td><td style={{ minWidth: 120 }}>{n.herstelTekst}</td><td style={{ minWidth: 110 }}>{n.voortgang}</td></tr>))}</tbody></table>
        <div style={{ marginTop: 10 }}>{d.overig.map(([k, v]) => <div key={k} style={{ margin: '3px 0' }}><b>{k}:</b> {v}</div>)}</div>
      </Card>
    </>);
}
