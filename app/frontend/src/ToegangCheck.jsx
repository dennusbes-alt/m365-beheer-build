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
  const [stap, setStap] = useState(null);
  useEffect(() => {   // v2.104.9: laten zien wat er gebeurt (herstellen duurt enkele minuten)
    if (!bezig || !d?.tenantId) return undefined;
    const kijk = () => api('tenant.progress', { id: d.tenantId }, { quiet: true, nobusy: true }).then((p) => p?.text && setStap(p)).catch(() => {});
    kijk();
    const i = setInterval(kijk, 2000);
    return () => clearInterval(i);
  }, [bezig, d?.tenantId]);
  const [soort, setSoort] = useState('definitief');
  const [link, setLink] = useState(null);
  const [zeker, setZeker] = useState(false);
  const opnieuw = async (nieuw = false) => {
    setZeker(false);
    const r = await act('gdap.opnieuw', { soort, nieuw }, { msg: 'Relatie beeindigen en goedkeuringslink klaarzetten...' });
    if (r) setLink({ ...r, opnieuw: true });
  };
  const nieuweLink = async () => {
    const r = await act('gdap.nieuw', { name: d.tenant, tenantId: d.tenantId, soort }, { msg: 'Nieuwe onboardinglink aanmaken bij Microsoft...' });
    if (r) setLink(r);
  };
  useEffect(() => { api('gdap.check', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []);
  const herstel = async () => {
    setBezig(true); setStap(null);
    const r = await act('gdap.herstel', {}, { msg: 'Toegang herstellen (kan enkele minuten duren)...' });
    setBezig(false); setStap(null);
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
      {!d.ok && !d.needNew && !link?.opnieuw && (
        <div className="card" style={{ margin: '12px 0 0', padding: 12 }}>
          <b>Werkt herstellen niet? Opnieuw beginnen</b>
          <div className="hint" style={{ marginTop: 2 }}>De huidige relatie van Justdata met {d.tenant} wordt beeindigd en je krijgt één goedkeuringslink. Tot een Global Administrator van {d.tenant} die goedkeurt, heb je bij deze klant geen toegang. Daarna wijst de app de rollen vanzelf toe (binnen 10 minuten).</div>
          {!zeker
            ? <div className="btns" style={{ alignItems: 'center', marginTop: 8 }}>
              <select value={soort} onChange={(e) => setSoort(e.target.value)} style={{ width: 'auto' }}>
                <option value="tijdelijk">Tijdelijk (3 maanden)</option><option value="definitief">Definitief (2 jaar, automatisch verlengd)</option></select>
              <Btn v="dl" onClick={() => setZeker(true)}>Opnieuw beginnen</Btn></div>
            : <div className="btns" style={{ alignItems: 'center', marginTop: 8 }}><b>Zeker weten?</b>
              <Btn v="dl" onClick={() => opnieuw(false)}>Ja, relatie beeindigen en link maken</Btn><Btn onClick={() => setZeker(false)}>Annuleren</Btn></div>}
        </div>)}
      {link?.opnieuw && (
        <div className="card" style={{ margin: '12px 0 0', padding: 12 }}>
          <b>Goedkeuringslink voor {d.tenant}</b>{link.terminated?.length ? <div className="hint" style={{ margin: '2px 0 0' }}>Beeindigd: {link.terminated.join(', ')}</div> : null}
          <div className="hint" style={{ margin: '2px 0 6px' }}>{link.reused ? `Dit is de relatie die al op goedkeuring wachtte ('${link.name}').` : `Nieuwe relatie '${link.name}' met ${link.roles} rollen.`}</div>
          <Field label="Goedkeuringslink" value={link.link} onChange={() => {}} />
          <div className="btns"><Btn v="p" onClick={() => { navigator.clipboard?.writeText(link.link); toast('Goedkeuringslink gekopieerd.', 'g'); }}>Link kopiëren</Btn>
            {link.reused && <Btn onClick={() => opnieuw(true)} title="Als ook deze link 'could not be accepted' geeft">Toch een nieuwe link maken</Btn>}</div>
          <Msg kind="info"><b>Zo keurt de klant goed:</b><ol style={{ margin: '4px 0 0', paddingLeft: 18 }}>
            <li>Open de link in een <b>InPrivate-/incognitovenster</b> (anders gebruikt de browser je Justdata-account en mislukt het).</li>
            <li>Meld aan met een <b>Global Administrator van {d.tenant}</b> (niet met een Justdata-account).</li>
            <li>Zet een eventuele VPN uit. Klik op Goedkeuren.</li>
            <li>Is de link net gemaakt? Microsoft heeft soms tot 15 minuten nodig voordat hij werkt.</li></ol></Msg>
        </div>)}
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
      {bezig && <div className="card" style={{ margin: '12px 0 0', padding: 12 }}>
        <Loading text={stap ? `${stap.text} (${stap.seconds} s)` : 'Toegang herstellen gestart...'} />
        <div className="hint" style={{ margin: '4px 0 0' }}>Dit duurt meestal 2 tot 8 minuten: Microsoft moet de rollen toewijzen. Je kunt dit venster open laten staan.</div>
      </div>}
      <div className="foot">
        {!d.ok && !d.needNew && <Btn v="p" icon={Wrench} disabled={bezig} onClick={herstel} title="Ontbrekende rollen aan AdminAgents toewijzen, tokens vernieuwen, koppeling aanvullen en Exchange opnieuw verbinden">Toegang herstellen</Btn>}
        {d.ok && <Btn v="p" icon={CheckCircle2} onClick={() => close()}>Klaar</Btn>}
      </div>
    </>);
}
