// Collega inschakelen bij een ticket (sd.collega): e-mail aan een of meer collega's, interne notitie en optioneel 'Wachten op collega'.
// Antwoordt de collega op die mail (ook vanaf zijn telefoon), dan komt dat via het antwoordpostvak als notitie in het ticket
// en gaat het ticket op 'Collega heeft geantwoord' (h_mailantwoord).
import { useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Loading, SearchBox } from './ui.jsx';

function CollegaVenster({ t, close }) {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState([]);
  const [tekst, setTekst] = useState('');
  const [wacht, setWacht] = useState(true);
  const [q, setQ] = useState('');
  useEffect(() => { api('sd.collega.opties', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []);
  const lijst = (d?.colleagues || []).filter((m) => !q || m.name.toLowerCase().includes(q.toLowerCase()));
  const zet = (k, aan) => setKies(aan ? [...kies, k] : kies.filter((x) => x !== k));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Users size={18} />Collega inschakelen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number} · {t.title}</div>
      {!d ? <Loading text="Collega's ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        <label className="f">Welke collega('s)?</label>
        {(d.colleagues || []).length > 8 && <SearchBox value={q} onChange={setQ} placeholder="Collega zoeken..." />}
        <div className="sdq-kies" style={{ maxHeight: 200, overflowY: 'auto' }}>{lijst.map((m) => (
          <label key={m.key} className="chk"><input type="checkbox" checked={kies.includes(m.key)} onChange={(e) => zet(m.key, e.target.checked)} /><span>{m.name}</span></label>))}</div>
        <label className="f">Wat wil je vragen?</label>
        <textarea value={tekst} onChange={(e) => setTekst(e.target.value)} rows={5} style={{ width: '100%' }} autoFocus
          placeholder="Bijv. Weet jij hoe de VPN bij deze klant is ingericht? De gebruiker krijgt foutmelding 809." />
        <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={wacht} onChange={(e) => setWacht(e.target.checked)} />
          <span>Ticket op <b>{d.waitStatus || 'Wachten op collega'}</b> zetten (de SLA staat stil zolang het ticket wacht)</span></label>
        {d.replyBox
          ? <div className="hint">De collega krijgt een e-mail van jou. Antwoordt hij op die mail (ook vanaf zijn telefoon), dan komt zijn antwoord als notitie in het ticket, krijg jij een mail en gaat het ticket op <b>{d.answeredStatus || 'Collega heeft geantwoord'}</b>.
            {!d.answeredStatus && ' (Die status bestaat nog niet in Autotask; tot hij er is, gaat het ticket terug naar de status van voor het wachten.)'}</div>
          : <Msg kind="warn">Er is nog geen antwoordpostvak ingesteld (Instellingen &gt; E-mail): de collega krijgt de mail wel, maar zijn antwoord komt dan niet vanzelf in het ticket.</Msg>}
        {!d.waitStatus && wacht && <Msg kind="info">De status 'Wachten op collega' bestaat nog niet in Autotask; het ticket blijft dan op zijn huidige status.</Msg>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!kies.length || tekst.trim().length < 3} onClick={() => close({ colleagues: kies, message: tekst.trim(), wait: wacht })}>Versturen</button></div>
    </>);
}

export async function collegaInschakelen(t) {
  const r = await openModal((close) => <CollegaVenster t={t} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('sd.collega', { id: t.id, ticketNumber: t.number, ...r }, { msg: 'Collega mailen...' });
  if (x) toast(`Collega ingeschakeld: ${x.done.join(', ')}.`, 'g');
  return !!x;
}
