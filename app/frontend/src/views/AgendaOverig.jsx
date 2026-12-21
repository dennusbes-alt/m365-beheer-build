import { useEffect, useState } from 'react';
import { BellRing, RefreshCw } from 'lucide-react';
import { act } from '../api.js';
import { ask } from '../overlays.jsx';
import { Btn, Card, Chip, Loading } from '../ui.jsx';

// Alles buiten de agendarechten waardoor iemand meldingen, vergaderverzoeken of herinneringen van dit postvak krijgt.
// Veel voorkomend: iemand heeft volledige toegang (het postvak staat in zijn Outlook, met herinneringen), of is in
// Outlook classic ooit als gemachtigde ingesteld (verzenden namens + een verborgen regel die vergaderverzoeken doorstuurt).

const RECHT = { full: 'volledige toegang', send: 'verzenden als', behalf: 'verzenden namens' };

const lijst = (to) => [...(to.forward || []), ...(to.redirect || []), ...(to.attachment || [])];

export default function AgendaOverig({ postvak }) {
  const [d, setD] = useState(null);
  const laden = async (fresh) => {
    setD(null);
    const r = await act('cal.extra', { mailbox: postvak, fresh: !!fresh }, { quiet: true });
    setD(r || { access: [], rules: [], forward: {}, errors: { alles: 'Ophalen is niet gelukt.' } });
  };
  useEffect(() => { laden(false); }, [postvak]);

  const toegangWeg = async (a) => {
    const wat = Object.keys(RECHT).filter((k) => a[k]).map((k) => RECHT[k]).join(', ');
    if (!await ask(`${a.key} de toegang tot ${postvak} afnemen (${wat})?\n\nHet postvak verdwijnt dan uit Outlook van deze persoon en de meldingen stoppen.`, 'Toegang weghalen')) return;
    const r = await act('group.remove', { type: 'Gedeeld postvak', mail: postvak, members: [{ key: a.key, name: a.key, full: !!a.full, send: !!a.send, behalf: !!a.behalf }] }, { msg: 'Toegang weghalen...' });
    if (r) laden(true);
  };
  const regel = async (g, action) => {
    const naar = lijst(g.to).join(', ');
    const vraag = action === 'remove'
      ? `Regel '${g.name}' verwijderen uit ${postvak}?\n\nDeze regel stuurt berichten naar ${naar}. Verwijderen is niet terug te draaien.`
      : `Regel '${g.name}' uitzetten in ${postvak}?\n\nDeze regel stuurt berichten naar ${naar}.`;
    if (!await ask(vraag, action === 'remove' ? 'Verwijderen' : 'Uitzetten')) return;
    const r = await act('cal.rule', { mailbox: postvak, id: g.id, name: g.name, action }, { msg: 'Regel aanpassen...' });
    if (r) laden(true);
  };
  const doorsturenUit = async () => {
    if (!await ask(`Doorsturen uitzetten voor ${postvak}?`, 'Uitzetten')) return;
    const r = await act('fwd.set', { mailbox: postvak, on: false }, { msg: 'Doorsturen uitzetten...' });
    if (r) laden(true);
  };

  const fwd = d?.forward || {};
  const fwdNaar = fwd.smtp || fwd.address;
  const leeg = d && !d.access.length && !d.rules.length && !fwdNaar;
  const fouten = Object.values(d?.errors || {});

  return (
    <Card title="Krijgt iemand meldingen van deze agenda zonder agendarecht?" icon={BellRing}
      right={<Btn s icon={RefreshCw} title="Opnieuw ophalen" onClick={() => laden(true)} />}>
      <div className="hint" style={{ marginTop: 0 }}>
        Meldingen, herinneringen en vergaderverzoeken kunnen ook via andere wegen bij iemand komen. Hieronder staat alles wat Exchange daarover weet.
      </div>
      {!d ? <Loading text="Overige toegang ophalen..." /> : (
        <>
          {fouten.length > 0 && <div className="hint" style={{ color: 'var(--err, #c0392b)' }}>Niet alles kon worden opgehaald: {fouten.join('; ')}</div>}
          {leeg && <div style={{ padding: '8px 0' }}>Niemand heeft via het postvak, een regel of doorsturen toegang. Krijgt iemand toch meldingen, kijk dan in Outlook van die persoon (zie onder).</div>}

          {d.access.length > 0 && <>
            <h4 style={{ margin: '12px 0 4px' }}>Toegang tot het hele postvak</h4>
            <div className="hint" style={{ marginTop: 0 }}>Met volledige toegang staat het postvak (met agenda en herinneringen) in Outlook van die persoon. Verzenden namens hoort bij een gemachtigde uit Outlook classic: die krijgt vergaderverzoeken.</div>
            {d.access.map((a) => (
              <div key={a.key} className="li" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ flex: 1 }}>{a.key} {Object.keys(RECHT).filter((k) => a[k]).map((k) => <Chip key={k}>{RECHT[k]}</Chip>)}</span>
                <Btn s v="d" onClick={() => toegangWeg(a)}>Toegang weghalen</Btn>
              </div>
            ))}
          </>}

          {d.rules.length > 0 && <>
            <h4 style={{ margin: '12px 0 4px' }}>Regels die berichten doorsturen</h4>
            {d.rules.map((g) => (
              <div key={g.id} className="li" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ flex: 1 }}>
                  <b>{g.name || '(zonder naam)'}</b>{' '}
                  {g.hidden && <Chip k="o" title="Niet zichtbaar in Outlook. Zo'n regel maakt Outlook classic voor een gemachtigde: vergaderverzoeken gaan naar die persoon.">verborgen (gemachtigde)</Chip>}{' '}
                  {!g.enabled && <Chip>uit</Chip>}
                  <div className="hint" style={{ margin: 0 }}>naar {lijst(g.to).join(', ')}</div>
                </span>
                {g.enabled && <Btn s onClick={() => regel(g, 'disable')}>Uitzetten</Btn>}
                <Btn s v="d" onClick={() => regel(g, 'remove')}>Verwijderen</Btn>
              </div>
            ))}
          </>}

          {fwdNaar && <>
            <h4 style={{ margin: '12px 0 4px' }}>Doorsturen op het postvak</h4>
            <div className="li" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ flex: 1 }}>Alle mail gaat naar {fwdNaar}{fwd.keep ? ' (kopie blijft in het postvak)' : ''}</span>
              <Btn s v="d" onClick={doorsturenUit}>Doorsturen uitzetten</Btn>
            </div>
          </>}

          <div className="hint" style={{ marginTop: 12 }}>
            Staat hier niets bij de persoon die meldingen krijgt? Dan zit het in Outlook bij die persoon: de agenda is daar zelf toegevoegd (via 'Agenda openen' of een
            deeluitnodiging; die blijft staan, ook als het recht al weg is) of het postvak is als extra account toegevoegd. Verwijder de agenda of het account
            dan in Outlook van die persoon. Herinneringen van een gedeelde agenda horen alleen te komen bij een postvak dat als account in Outlook staat.
          </div>
        </>
      )}
    </Card>
  );
}
