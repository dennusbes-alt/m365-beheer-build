// Kleine koppelvensters: van een Microsoft 365-gebruiker naar de Autotask-contactpersoon (bedrijf, open tickets).
import { useEffect, useState } from 'react';
import { Building2, Ticket } from 'lucide-react';
import { api } from './api.js';
import { Msg, openModal } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { naast, openBedrijf, openTicket } from './store.jsx';
import { ContactSnel } from './Contact.jsx';

export const inAutotask = (u, info) => openModal((close) => <InAutotask u={u} info={info} close={close} />, { wide: true });

function InAutotask({ u, info, close }) {
  const [d, setD] = useState(null);
  const [nieuw, setNieuw] = useState(false);
  const mail = u.mail || u.upn;
  const laad = () => api('bd.contact.zoek', { email: mail, tid: info?.tenantId }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const ga = (f) => { close(); setTimeout(f, 50); };
  return (
    <>
      <h3>{u.name} in Autotask</h3>
      <div className="hint" style={{ marginTop: 0 }}>Gezocht op {mail}.</div>
      {!d ? <Loading text="Zoeken in Autotask..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        {!d.contacts.length && <Msg kind="info">Geen contactpersoon met dit e-mailadres in Autotask.{d.company ? ` Klant: ${d.company.name}.` : ' Deze Microsoft 365-klant is nog niet aan een Autotask-bedrijf gekoppeld (ticketbalk).'}</Msg>}
        {!d.contacts.length && d.company && !nieuw && <Btn v="p" onClick={() => setNieuw(true)}>Contactpersoon aanmaken bij {d.company.name}</Btn>}
        {nieuw && d.company && <ContactSnel bedrijf={d.company} start={u.name} onAnnuleer={() => setNieuw(false)} onKlaar={() => { setNieuw(false); laad(); }} />}
        {d.contacts.map((c) => (
          <div key={c.id} className="card" style={{ padding: 12, marginTop: 8 }}>
            <div className="headrow" style={{ margin: 0 }}>
              <div><b>{c.name}</b>{!c.active && <Chip k="mu">inactief</Chip>}<div className="hint" style={{ margin: 0 }}>{[c.title, c.company, c.mobile || c.phone].filter(Boolean).join(' · ')}</div></div>
              {c.companyId != null && <Btn s icon={Building2} {...naast('bedrijf', c.companyId)} onClick={() => ga(() => openBedrijf(c.companyId))}>Bedrijf openen</Btn>}
            </div>
            <div className="hint" style={{ margin: '8px 0 4px' }}>{c.tickets.length ? `Open tickets (${c.tickets.length})` : 'Geen open tickets.'}</div>
            <div className="list">{c.tickets.map((t) => (
              <div key={t.id} className="li" {...naast('ticket', t.id)} onClick={() => ga(() => openTicket(t.id))}><Ticket size={15} />
                <span className="m"><b>{t.title}</b><small>{[t.number, t.status, t.created].filter(Boolean).join(' · ')}</small></span>{t.overdue && <Chip k="r">te laat</Chip>}</div>))}</div>
          </div>))}
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div>
    </>);
}
