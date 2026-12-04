// v2.104.6: GDAP-toegang bij de open klant controleren en herstellen (rollen toegewezen? groep AdminAgents? app-koppeling? Exchange?).
// Bijv. na een (tijdelijke) onboardinglink: de relatie is goedgekeurd maar een deel van de rollen werkt nog niet.
import { useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert, ShieldCheck, Wrench } from 'lucide-react';
import { act, api } from './api.js';
import { Field } from './ui.jsx';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';

export const toegangControleren = () => openModal((close) => <ToegangCheck close={close} />, { wide: true });

function ToegangCheck({ close }) {
  const [d, setD] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [soort, setSoort] = useState('definitief');
  const [link, setLink] = useState(null);
  const nieuweLink = async () => {
    const r = await act('gdap.nieuw', { name: d.tenant, tenantId: d.tenantId, soort }, { msg: 'Nieuwe onboardinglink aanmaken bij Microsoft...' });
    if (r) setLink(r);
  };
  useEffect(() => { api('gdap.check', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []);
  const herstel = async () => {
    setBezig(true);
    const r = await act('gdap.herstel', {}, { msg: 'Toegang herstellen (kan enkele minuten duren)...' });
    setBezig(false);
    if (r) { setD(r); toast(r.ok ? 'Toegang in orde. Open het scherm opnieuw.' : 'Nog niet alles in orde, zie de uitleg.', r.ok ? 'g' : 'o'); if (r.ok) window.dispatchEvent(new Event('jd-info-verversen')); }
  };
  if (!d) return <><h3><ShieldCheck size={18} /> Toegang controleren</h3><Loading text="GDAP-relaties, toewijzingen en rechten nakijken..." /></>;
  if (d.error) return <><h3><ShieldCheck size={18} /> Toegang controleren</h3><Msg kind="err">{d.error}</Msg></>;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{d.ok ? <ShieldCheck size={18} /> : <ShieldAlert size={18} />} Toegang bij {d.tenant}</h3>
      {d.ok ? <Msg kind="ok">Alles in orde: actieve GDAP-relatie, alle rollen toegewezen, app gekoppeld{d.exo ? ' en Exchange verbonden' : ''}.</Msg>
        : <Msg kind="warn"><b>Wat er mis is:</b><ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{d.problems.map((p) => <li key={p}>{p}</li>)}</ul></Msg>}
      <h4 style={{ margin: '12px 0 4px' }}>GDAP-relaties</h4>
      <table><thead><tr><th>Relatie</th><th>Status</th><th>Tot</th><th>Rollen</th><th>Toegewezen aan</th></tr></thead>
        <tbody>{d.relations.map((r) => (
          <tr key={r.name}><td>{r.name}</td><td>{r.active ? <Chip k="g">actief</Chip> : <Chip k="o">{r.status}</Chip>}{r.link && <div><small><a href="#" onClick={(e) => { e.preventDefault(); navigator.clipboard?.writeText(r.link); toast('Goedkeuringslink gekopieerd.', 'g'); }}>goedkeuringslink kopiëren</a></small></div>}</td>
            <td><small>{r.end}</small></td><td>{r.roles}</td>
            <td>{r.assignments.length ? r.assignments.map((a, i) => <div key={i}><small>{a.group}{a.mine ? ' (jij)' : ''} · {a.roles} rollen · {a.status}{a.status === 'pending' && a.minutes ? ` (${a.minutes} min)` : ''}</small></div>) : <small className="rood">niets toegewezen</small>}</td></tr>))}
        {!d.relations.length && <tr><td colSpan={5}><small>Geen lopende relaties.</small></td></tr>}</tbody></table>
      {d.missing.length > 0 && <><h4 style={{ margin: '12px 0 4px' }}>Ontbrekende rollen voor jou</h4><div className="btns">{d.missing.map((m) => <Chip key={m} k="r">{m}</Chip>)}</div></>}
      {d.refused?.length > 0 && <div className="hint" style={{ marginTop: 8 }}>Microsoft wijst deze rollen bij deze klant niet toe (de rest werkt wel): {d.refused.join(', ')}</div>}
      <details style={{ marginTop: 10 }}><summary className="hint">Rollen die je nu hebt ({d.effective.length})</summary><div className="btns" style={{ marginTop: 6 }}>{d.effective.map((m) => <Chip key={m} k="g">{m}</Chip>)}</div></details>
      {d.needNew && (
        <div className="card" style={{ margin: '12px 0 0', padding: 12 }}>
          <b>Nieuwe onboardinglink voor {d.tenant}</b>
          <div className="hint" style={{ marginTop: 2 }}>Met alle rollen die de app nodig heeft (geen Global Administrator). Een Global Administrator van de klant opent de link en keurt goed; daarna regelt de app de rest zelf.</div>
          {!link ? <div className="btns" style={{ alignItems: 'center', marginTop: 8 }}>
            <select value={soort} onChange={(e) => setSoort(e.target.value)} style={{ width: 'auto' }}>
              <option value="definitief">Definitief (2 jaar, automatisch verlengd)</option><option value="tijdelijk">Tijdelijk (3 maanden)</option></select>
            <Btn v="p" onClick={nieuweLink}>Link aanmaken</Btn></div>
            : <><Field label={`Goedkeuringslink (${link.roles} rollen)`} value={link.link} onChange={() => {}} />
              <Btn s onClick={() => { navigator.clipboard?.writeText(link.link); toast('Goedkeuringslink gekopieerd.', 'g'); }}>Link kopiëren</Btn></>}
        </div>)}
      <div className="hint">App-koppeling: {d.consent === true ? 'compleet' : d.consent === false ? 'mist rechten' : 'niet te controleren'} · Exchange: {d.exo ? 'verbonden' : `niet verbonden${d.exoError ? ` (${d.exoError})` : ''}`}</div>
      <div className="foot">
        {!d.ok && !d.needNew && <Btn v="p" icon={Wrench} disabled={bezig} onClick={herstel} title="Ontbrekende rollen aan AdminAgents toewijzen, tokens vernieuwen, koppeling aanvullen en Exchange opnieuw verbinden">Toegang herstellen</Btn>}
        {d.ok && <Btn v="p" icon={CheckCircle2} onClick={() => close()}>Klaar</Btn>}
      </div>
    </>);
}
