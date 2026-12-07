// v2.122: Pax8-bedrijf aanmaken (licht bestand): gebruikt door Pax8 (bestellen, klantenoverzicht), Sales (nieuwe klant) en het bedrijfsvenster.
import { useEffect, useState } from 'react';
import { Building2, KeyRound, Plus, ShoppingCart } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, SearchBox } from './ui.jsx';
import { doorgeven } from './store.jsx';

// ---------------------------------------------------------------- Pax8-bedrijf aanmaken (ook vanuit Sales en het bedrijfsvenster)
export async function pax8BedrijfMaken({ autotaskCompanyId = null, naam = '' } = {}) {
  return openModal((close) => <Pax8BedrijfNieuw autotaskCompanyId={autotaskCompanyId} naam={naam} close={close} />, { wide: true });
}

function Pax8BedrijfNieuw({ autotaskCompanyId, naam, close }) {
  const [at, setAt] = useState(autotaskCompanyId);
  const [atNaam, setAtNaam] = useState(naam);
  const [q, setQ] = useState('');
  const [treffers, setTreffers] = useState([]);
  const [v, setV] = useState(null);       // {company, contacts}
  const [co, setCo] = useState({ name: naam || '', street: '', street2: '', postalCode: '', city: '', country: 'NL', phone: '', website: '' });
  const [ct, setCt] = useState({ firstName: '', lastName: '', email: '', phone: '' });
  const [fout, setFout] = useState('');
  useEffect(() => {
    if (at == null || at === '') return;
    api('px.inkoop.bedrijf.voorstel', { autotaskCompanyId: at }, { quiet: true }).then((r) => {
      setV(r); setCo({ ...r.company });
      const p = r.contacts.find((x) => x.primary) || r.contacts[0];
      if (p) setCt({ firstName: p.firstName, lastName: p.lastName, email: p.email, phone: p.phone || r.company.phone });
    }).catch((e) => setFout(e.message || String(e)));
  }, [at]);
  useEffect(() => {
    if (at != null || q.trim().length < 2) { setTreffers([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q }, { quiet: true }).then((r) => setTreffers(r.companies || [])).catch(() => setTreffers([])), 300);
    return () => clearTimeout(t);
  }, [q, at]);
  const z = (zet, obj, k) => (e) => zet({ ...obj, [k]: e.target.value });
  const ok = co.name.trim() && co.street.trim() && co.postalCode.trim() && co.city.trim() && co.phone.trim() && ct.firstName.trim() && ct.lastName.trim() && /@/.test(ct.email) && ct.phone.trim();
  const maak = async () => {
    const r = await act('px.inkoop.bedrijf.nieuw', { autotaskCompanyId: at, company: { ...co, externalId: at != null ? String(at) : '' }, contact: ct }, { msg: 'Bedrijf aanmaken in Pax8...' });
    if (r) { toast(r.existing ? `${r.name} stond al in Pax8 (zelfde website) en is nu gekoppeld.` : `${r.name} staat in Pax8${r.status ? ` (${r.status})` : ''}.`, 'g'); close(r); }
  };
  const EIS = { name: 1, street: 1, postalCode: 1, city: 1, phone: 1, firstName: 1, lastName: 1, email: 1 };
  const veld = (obj, zet, k, l, w = 200, type = 'text') => {
    const eis = EIS[k] || (k === 'phone');
    const leeg = eis && (k === 'email' ? !/@/.test(obj[k] || '') : !String(obj[k] || '').trim());
    return <div><label className="f">{l}{eis && <span className="verplicht-ster" title="Verplicht voor Pax8"> *</span>}</label><input type={type} value={obj[k] || ''} onChange={z(zet, obj, k)} style={{ width: w }} className={leeg ? 'veld-leeg' : ''} /></div>;
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Building2 size={18} />Nieuw bedrijf in Pax8</h3>
      <div className="hint" style={{ marginTop: 0 }}>Pax8 zet een bedrijf pas op <b>actief</b> (en laat je pas bestellen) als er een contactpersoon is voor Admin, Billing en Technical. De app maakt de contactpersoon hieronder voor alle drie primair. Het bedrijf wordt meteen aan het Autotask-bedrijf gekoppeld.</div>
      {fout && <Msg kind="warn">{fout}</Msg>}
      <label className="f">Autotask-bedrijf</label>
      {at != null && at !== '' ? <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}><Chip k="g">{atNaam || co.name || `#${at}`}</Chip>{!autotaskCompanyId && <button className="linkknop" onClick={() => { setAt(null); setV(null); }}>Ander bedrijf</button>}</div>
        : <>
          <SearchBox value={q} onChange={setQ} placeholder="Zoek het bedrijf in Autotask (gegevens worden overgenomen)..." autoFocus />
          {treffers.slice(0, 8).map((x) => <button key={x.id} className="px-optie" onClick={() => { setAt(x.id); setAtNaam(x.name); }}><Building2 size={14} />{x.name}</button>)}
          <div className="hint">Geen Autotask-bedrijf? Vul de gegevens hieronder zelf in (dan geen koppeling).</div>
        </>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, flexWrap: 'wrap' }}>{veld(co, setCo, 'name', 'Bedrijfsnaam', 300)}{veld(co, setCo, 'phone', 'Telefoon', 160)}{veld(co, setCo, 'website', 'Website', 200)}</div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, flexWrap: 'wrap' }}>{veld(co, setCo, 'street', 'Adres', 260)}{veld(co, setCo, 'postalCode', 'Postcode', 110)}{veld(co, setCo, 'city', 'Plaats', 180)}{veld(co, setCo, 'country', 'Land (NL, BE ...)', 90)}</div>
      <label className="f" style={{ marginTop: 12 }}><b>Contactpersoon (Admin, Billing en Technical)</b></label>
      {v?.contacts?.length > 0 && (
        <select value="" onChange={(e) => { const p = v.contacts.find((x) => String(x.id) === e.target.value); if (p) setCt({ firstName: p.firstName, lastName: p.lastName, email: p.email, phone: p.phone || co.phone }); }} style={{ marginBottom: 6 }}>
          <option value="">Kies uit de contactpersonen in Autotask ({v.contacts.length})...</option>
          {v.contacts.map((x) => <option key={x.id} value={x.id}>{x.firstName} {x.lastName}{x.email ? ` · ${x.email}` : ''}{x.primary ? ' (primair)' : ''}</option>)}
        </select>)}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, flexWrap: 'wrap' }}>{veld(ct, setCt, 'firstName', 'Voornaam', 160)}{veld(ct, setCt, 'lastName', 'Achternaam', 180)}{veld(ct, setCt, 'email', 'E-mail', 240, 'email')}{veld(ct, setCt, 'phone', 'Telefoon', 150)}</div>
      {!ok && <div className="px-eis"><b>Nog nodig voor Pax8</b> (velden met *): naam, adres, postcode, plaats, telefoon en een contactpersoon met e-mail en telefoon.</div>}
      <div className="hint">Geen website? Laat leeg: de app gebruikt het domein van het e-mailadres. Staat dat domein al in Pax8, dan koppelt de app dat bestaande bedrijf.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={!ok} onClick={maak}>Aanmaken in Pax8</button></div>
    </>);
}

// Kaart in het bedrijfsvenster (zoals Datto RMM): staat dit bedrijf in Pax8, anders aanmaken of een bestaand Pax8-bedrijf koppelen.
export function Pax8Kaart({ companyId, naam }) {
  const [s, setS] = useState(undefined);
  const laad = () => api('px.inkoop.bedrijf.stand', { autotaskCompanyId: companyId, name: naam }, { quiet: true }).then(setS).catch(() => setS({ allowed: false }));
  useEffect(() => { laad(); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!s || !s.allowed) return null;
  const koppel = async () => { if (await act('px.inkoop.bedrijf.koppel', { autotaskCompanyId: companyId, pax8Id: s.match.id }, { msg: 'Koppelen...' })) { toast('Gekoppeld aan het Pax8-bedrijf.', 'g'); laad(); } };
  return (
    <Card title="Pax8" icon={KeyRound}>
      {s.linked ? <><div><b>{s.linked.name}</b> <Chip k={s.linked.status === 'Active' ? 'g' : 'o'}>{s.linked.status === 'Active' ? 'actief' : s.linked.status}</Chip></div>
        <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" icon={ShoppingCart} onClick={() => { doorgeven.pax8 = { pax8Id: s.linked.id }; window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'pax8' } })); setTimeout(() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })), 50); }}>Bestellen in Pax8</Btn></div></>
        : s.match ? <><div className="hint" style={{ marginTop: 0 }}>In Pax8 staat <b>{s.match.name}</b>, maar nog niet gekoppeld aan dit bedrijf.</div>
          <div className="btns"><Btn s v="p" onClick={koppel}>Koppelen</Btn><Btn s icon={Plus} onClick={async () => { if (await pax8BedrijfMaken({ autotaskCompanyId: companyId, naam })) laad(); }}>Toch nieuw aanmaken</Btn></div></>
          : <><div className="hint" style={{ marginTop: 0 }}>Dit bedrijf staat nog niet in Pax8.</div>
            <Btn s v="p" icon={Plus} onClick={async () => { if (await pax8BedrijfMaken({ autotaskCompanyId: companyId, naam })) laad(); }}>Aanmaken in Pax8</Btn></>}
    </Card>);
}

