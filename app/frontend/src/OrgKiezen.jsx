// IT Glue-organisatie kiezen als de klantnaam er geen of meer dan een oplevert (ig.vastleggen, doc.project, doc.nieuw).
// metOrganisatie(naam, body, opts) werkt als act(), maar vraagt zo nodig eerst welke organisatie; de app onthoudt die keuze.
import { useState } from 'react';
import { Building2, Search } from 'lucide-react';
import { act } from './api.js';
import { Msg, openModal } from './overlays.jsx';

export async function metOrganisatie(naam, body, opts) {
  const r = await act(naam, { ...body, kiezen: true }, opts);
  if (!r?.chooseOrg) return r;
  const orgId = await openModal((close) => <Kiezen r={r} close={close} />);
  return orgId ? act(naam, { ...body, orgId }, opts) : null;
}

function Kiezen({ r, close }) {
  const [q, setQ] = useState('');
  const w = q.trim().toLowerCase();
  const lijst = r.orgs.filter((o) => (w ? o.name.toLowerCase().includes(w) : true));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Building2 size={18} />Welke klant in IT Glue is dit?</h3>
      <Msg kind="info">{r.text} De app onthoudt je keuze voor {r.company || 'deze klant'}.</Msg>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in IT Glue..." /></div>
      <div className="list" style={{ maxHeight: 340, marginTop: 6 }}>{lijst.slice(0, 100).map((o) => (
        <div key={o.id} className="li" onClick={() => close(o.id)}><span className="m"><b>{o.name}</b>{o.match && <small>lijkt op {r.company}</small>}</span></div>))}
        {!lijst.length && <div className="li empty">Niets gevonden.</div>}</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}
