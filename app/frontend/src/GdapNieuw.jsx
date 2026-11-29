// Ontbrekende klanten (wel in Pax8 of met een verlopen GDAP-relatie, niet in de app) en een nieuwe GDAP-relatie aanmaken:
// de app maakt de relatie met de juiste rollen en zet hem klaar; de klant (Global Administrator) keurt hem goed via de link.
import { useEffect, useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, Copy, ShieldPlus } from 'lucide-react';
import { act, api } from './api.js';
import { ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip } from './ui.jsx';

const kopieer = (t, wat = 'Gekopieerd.') => navigator.clipboard.writeText(t).then(() => toast(wat, 'g'));

export async function nieuweGdap({ name, tenantId }) {
  if (!await ask(`Nieuwe GDAP-relatie aanmaken voor ${name}?\n\nDe app maakt de relatie aan met alle rollen die Justdata nodig heeft (geen Global Administrator), 2 jaar geldig en daarna automatisch verlengd. `
    + 'Daarna krijg je een goedkeuringslink: die stuur je naar de klant. Een Global Administrator van de klant opent de link en keurt goed; daarna regelt de app de toegang zelf bij het openen van de klant.', 'Aanmaken')) return false;
  const r = await act('gdap.nieuw', { name, tenantId: tenantId || null }, { msg: 'GDAP-relatie aanmaken bij Microsoft...' });
  if (!r) return false;
  await openModal((close) => <Link r={r} naam={name} close={close} />, { wide: true });
  return true;
}

function Link({ r, naam, close }) {
  const tekst = `Beste ${naam},\n\nOm uw Microsoft 365-omgeving goed te kunnen beheren hebben wij (Justdata) beheerdersrechten nodig via Microsoft (GDAP). `
    + 'Wilt u, of iemand met de rol Global Administrator, onderstaande link openen, inloggen met uw beheeraccount en op "Goedkeuren" klikken?\n\n'
    + `${r.link}\n\nAlvast bedankt!\n\nMet vriendelijke groet,\nJustdata`;
  return (
    <>
      <h3><ShieldPlus size={18} style={{ verticalAlign: -3 }} /> GDAP-relatie klaar voor goedkeuring</h3>
      <div className="hint" style={{ marginTop: 0 }}>Relatie <b>{r.name}</b> is aangemaakt. Stuur de link naar de klant; zodra een Global Administrator goedkeurt, staat de klant in de app (Vernieuwen in het klantenoverzicht).</div>
      <label className="f">Goedkeuringslink</label>
      <div className="btns" style={{ margin: 0 }}><input readOnly value={r.link} style={{ flex: 1 }} onFocus={(e) => e.target.select()} />
        <Btn s v="p" icon={Copy} onClick={() => kopieer(r.link, 'Link gekopieerd.')}>Link kopiëren</Btn></div>
      <label className="f">Tekst voor de klant</label>
      <textarea readOnly rows={9} value={tekst} />
      <div className="foot"><Btn icon={Copy} onClick={() => kopieer(tekst, 'Tekst gekopieerd: plak hem in je mail aan de klant.')}>Tekst kopiëren</Btn>
        <button className="btn p" onClick={() => close(true)}>Klaar</button></div>
    </>);
}

// Onder het klantenoverzicht: wie ontbreekt er, en waarom
export function Ontbrekend({ gen = 0 }) {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(false);
  const laad = (fresh) => api('gdap.ontbrekend', { fresh: !!fresh }, { quiet: true, achter: true }).then(setD).catch(() => setD(null));
  useEffect(() => { laad(gen > 0); }, [gen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || !d.missing?.length) return null;
  const pax8 = d.missing.filter((x) => x.source === 'pax8').length;
  const verlopen = d.missing.filter((x) => x.source === 'verlopen').length;
  return (
    <div className="card" style={{ padding: '10px 14px', marginTop: 14, borderLeft: '4px solid var(--or)' }}>
      <button type="button" className="linkknop" style={{ display: 'flex', gap: 8, alignItems: 'center', fontWeight: 800, color: 'var(--tx)' }} onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}<AlertTriangle size={16} style={{ color: 'var(--or)' }} />
        {d.missing.length} klant(en) ontbreken in de app
        <span className="hint" style={{ margin: 0, fontWeight: 400 }}>{[pax8 && `${pax8} wel in Pax8, geen GDAP-relatie`, verlopen && `${verlopen} met een verlopen GDAP-relatie`].filter(Boolean).join(' · ')}</span>
      </button>
      {open && <>
        <div className="hint">Oplossing: een <b>nieuwe GDAP-relatie</b> (toegang regelen werkt pas als er een relatie is). De app maakt hem aan met de juiste rollen; de klant keurt goed via de link.{d.pax8Error ? ` Pax8: ${d.pax8Error}` : ''}</div>
        <div className="list" style={{ maxHeight: 360, marginTop: 6 }}>{d.missing.map((x) => (
          <div key={x.key} className="li" style={{ cursor: 'default' }}>
            <span className="m"><b>{x.name}</b><small>{x.reason}</small></span>
            <Chip k={x.source === 'pax8' ? 'b' : 'o'}>{x.source === 'pax8' ? 'Pax8' : 'verlopen'}</Chip>
            {d.canCreate && <Btn s v="p" icon={ShieldPlus} onClick={async () => { if (await nieuweGdap({ name: x.name, tenantId: x.tenantId })) laad(true); }}>Nieuwe GDAP-relatie</Btn>}
            {d.canCreate && <Btn s onClick={async () => { if (await act('gdap.verberg', { keys: [x.key] }, { quiet: true })) laad(true); }} title="Geen klant meer van Justdata: niet meer tonen (voor iedereen)">Geen klant meer</Btn>}
          </div>))}</div>
        {!d.canCreate && <div className="hint">Een nieuwe GDAP-relatie aanmaken doet de directie.</div>}
        {d.hidden > 0 && <div className="hint">{d.hidden} klant(en) verborgen als 'geen klant meer'.</div>}
      </>}
    </div>);
}
