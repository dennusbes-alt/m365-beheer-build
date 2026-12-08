// Vrije (niet toegewezen) Microsoft 365-licenties van een klant: bij bestellen in Pax8, bij een licentieaanvraag en in het ticket.
// Werkt via de centrale klantkoppeling (Autotask <-> Microsoft 365 <-> Pax8): geef companyId, tid of pax8Id.
import { useEffect, useState } from 'react';
import { CheckCircle2, KeyRound, LogIn, RefreshCw, Users } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';
import { naarM365 } from './koppelingen.js';
import { aanmelden } from './Aanmelden.jsx';

export function useVrij({ companyId, company, pax8Id, tid, product }) {
  const [d, setD] = useState(null);
  const laad = (fresh) => { setD(null); api('lic.vrij', { companyId, company, pax8Id, tid, product, fresh }, { quiet: true }).then(setD).catch((e) => setD({ reason: e.message, licenses: [], match: [] })); };
  useEffect(() => { if (companyId != null || tid || pax8Id) laad(false); }, [companyId, tid, pax8Id, product]); // eslint-disable-line react-hooks/exhaustive-deps
  return [d, laad];
}

const open = (d, company) => naarM365({ tid: d.tid, company: d.tenant || company, view: 'users' });

// Waarschuwing bij bestellen: dezelfde licentie is nog vrij in de tenant.
export function VrijWaarschuwing(p) {
  const [d] = useVrij(p);
  if (!d || !p.product) return null;
  const vrij = (d.match || []).filter((s) => s.free > 0);
  if (!vrij.length) return (d.match || []).length ? <div className="vl-ok"><CheckCircle2 size={14} />Geen vrije {d.match[0].name} in {d.tenant || 'de tenant'}: alle {d.match[0].total} zijn toegewezen.</div> : null;
  return (
    <div className="vl-let">
      <KeyRound size={18} />
      <div><b>Er is nog licentie vrij bij {d.tenant || p.company}.</b> {vrij.map((s) => `${s.free}x ${s.name} (van ${s.total})`).join(', ')} niet toegewezen.
        Wijs die eerst toe aan de gebruiker; bijbestellen is dan niet nodig.</div>
      <Btn s icon={Users} onClick={() => open(d, p.company)}>Toewijzen in Microsoft 365</Btn>
    </div>);
}

// Overzicht voor het ticket: alle licenties van de klant met vrije plekken.
export default function VrijeLicenties(p) {
  const [d, laad] = useVrij(p);
  if (!d) return <Loading text="Licenties in Microsoft 365 ophalen..." />;
  if (d.reason) return <Msg kind="warn">{d.reason}{d.relogin && <div className="btns" style={{ marginTop: 6 }}><Btn s icon={LogIn} onClick={() => aanmelden().then(() => laad(true)).catch(() => {})}>Opnieuw aanmelden</Btn></div>}</Msg>;
  const l = [...(d.licenses || [])].sort((a, b) => b.free - a.free || a.name.localeCompare(b.name, 'nl'));
  const vrij = l.filter((s) => s.free > 0);
  return (
    <div className="vl">
      <div className="vl-kop"><span>{vrij.length ? <><b>{vrij.reduce((a, s) => a + s.free, 0)}</b> licentie(s) vrij bij {d.tenant}</> : <>Geen vrije licenties bij {d.tenant}: bestellen is nodig.</>}<small> · stand {d.at}</small></span>
        <span className="btns"><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn><Btn s icon={Users} onClick={() => open(d, p.company)}>Microsoft 365</Btn></span></div>
      {l.map((s) => (
        <div key={s.id} className={`vl-rij${s.free > 0 ? ' vrij' : ''}`}>
          <span className="vl-naam">{s.name}</span>
          <Chip k="mu">{s.used} van {s.total} in gebruik</Chip>
          <Chip k={s.free > 0 ? 'g' : 'mu'}>{s.free > 0 ? `${s.free} vrij` : 'geen vrij'}</Chip>
        </div>))}
    </div>);
}
