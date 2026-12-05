// Ontbrekende klanten (wel in Pax8 of met een verlopen GDAP-relatie, niet in de app) en een nieuwe GDAP-relatie aanmaken:
// de app maakt de relatie met de juiste rollen en zet hem klaar; de klant (Global Administrator) keurt hem goed via de link.
import { useEffect, useState } from 'react';
import { AlertTriangle, Building2, CalendarClock, ChevronDown, ChevronRight, Copy, Handshake, ShieldCheck, ShieldPlus, TrendingUp } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip } from './ui.jsx';

const kopieer = (t, wat = 'Gekopieerd.') => navigator.clipboard.writeText(t).then(() => toast(wat, 'g'));

export async function nieuweGdap({ name, tenantId, domain }) {
  if (!tenantId) {   // v2.104.11: zonder tenant-ID geeft Microsoft 'invalid partner id': eerst domein/tenant-ID laten invullen
    const v = await openModal((close) => <OnboardingStart close={close} begin={{ name, tenantId: domain || '', soort: 'definitief' }} />, { wide: true });
    if (!v) return false;
    const r = await act('gdap.nieuw', { name: v.name, tenantId: v.tenantId, soort: v.soort }, { msg: 'GDAP-relatie aanmaken bij Microsoft...' });
    if (!r) return false;
    await openModal((close) => <Link r={r} naam={v.name} close={close} />, { wide: true });
    return true;
  }
  if (!await ask(`Nieuwe GDAP-relatie aanmaken voor ${name}?\n\nDe app maakt de relatie aan met alle rollen die Justdata nodig heeft (geen Global Administrator), 2 jaar geldig en daarna automatisch verlengd. `
    + 'Daarna krijg je een goedkeuringslink: die stuur je naar de klant. Een Global Administrator van de klant opent de link en keurt goed; daarna regelt de app de toegang zelf bij het openen van de klant.', 'Aanmaken')) return false;
  const r = await act('gdap.nieuw', { name, tenantId: tenantId || null }, { msg: 'GDAP-relatie aanmaken bij Microsoft...' });
  if (!r) return false;
  await openModal((close) => <Link r={r} naam={name} close={close} />, { wide: true });
  return true;
}

// Klantenoverzicht > 'Onboardinglink': nieuwe klant (definitief) of tijdelijke toegang (proefmeting), daarna optioneel
// de klant aanmaken in Autotask/Datto RMM met pakket en contract (zoals bij Sales) of verder in Sales.
export async function onboarding({ sales = true } = {}) {
  const v = await openModal((close) => <OnboardingStart close={close} />, { wide: true });
  if (!v) return false;
  const r = await act('gdap.nieuw', { name: v.name, tenantId: v.tenantId || null, soort: v.soort }, { msg: 'Onboardinglink aanmaken bij Microsoft...' });
  if (!r) return false;
  const tijdelijk = r.soort === 'tijdelijk';
  const vervolg = await openModal((close) => <Link r={r} naam={v.name} close={close} vervolg={sales} />, { wide: true });
  if (vervolg === 'klant') {
    const { NieuweKlant, nieuweKlantMaken } = await import('./Sales.jsx');
    const k = await openModal((close) => <NieuweKlant naam={v.name} close={close} rmmStandaard={!tijdelijk} vervolgKeuze={false} />, { wide: true });
    if (k) {
      const x = await nieuweKlantMaken(k, tijdelijk ? 'Tijdelijke toegang / proefmeting' : 'Nieuwe klant (onboarding)');
      if (x) {
        const kans = await openModal((close) => <KlaarLijst done={x.done} close={close} kansMogelijk />);
        if (kans) {
          const o = await openModal((close) => <KansSnel company={x.company} contact={x.contact} tijdelijk={tijdelijk} close={close} />);
          if (o === 'sales') window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'sales' } }));
        }
      }
    }
  } else if (vervolg === 'sales') {
    window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'sales' } }));
  }
  return true;
}

function OnboardingStart({ close, begin }) {
  const [v, setV] = useState(begin || { name: '', tenantId: '', soort: 'definitief' });
  const [tid, setTid] = useState({ q: '', id: '', fout: '', bezig: false });   // gevonden tenant-ID bij het ingevulde domein
  useEffect(() => {
    const q = v.tenantId.trim();
    if (q.length < 4) { setTid({ q, id: '', fout: '', bezig: false }); return undefined; }
    setTid((t) => ({ ...t, q, bezig: true }));
    const h = setTimeout(() => api('gdap.tenant', { q }, { quiet: true })
      .then((r) => setTid({ q, id: r.tenantId, fout: '', bezig: false }))
      .catch((e) => setTid({ q, id: '', fout: e.message || 'Niet gevonden.', bezig: false })), 500);
    return () => clearTimeout(h);
  }, [v.tenantId]);
  const klaar = v.name.trim().length >= 2 && tid.id && tid.q === v.tenantId.trim();
  const Keuze = ({ k, icon: I, titel, regels }) => (
    <div className="card tegelklik" onClick={() => setV({ ...v, soort: k })} style={{ margin: 0, display: 'flex', gap: 12, alignItems: 'flex-start',
      ...(v.soort === k ? { borderColor: 'var(--cy)', boxShadow: '0 0 0 2px rgba(0,174,239,.25)' } : {}) }}>
      <input type="radio" checked={v.soort === k} readOnly style={{ marginTop: 4 }} /><I size={22} style={{ flex: 'none', color: 'var(--navy)' }} />
      <div><b>{titel}</b>{regels.map((r) => <div key={r} className="hint" style={{ margin: '2px 0 0' }}>{r}</div>)}</div>
    </div>);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ShieldPlus size={18} />Onboardinglink voor een klant</h3>
      <div className="hint" style={{ marginTop: 0 }}>De app maakt bij Microsoft een GDAP-relatie aan met alle rollen die Justdata nodig heeft (geen Global Administrator) en geeft een link die de klant goedkeurt. Na goedkeuring wijst de app de groep <b>AdminAgents</b> vanzelf toe en staat de klant in het overzicht.</div>
      <div style={{ display: 'grid', gap: 8, margin: '10px 0' }}>
        <Keuze k="definitief" icon={ShieldCheck} titel="Definitieve nieuwe klant" regels={['730 dagen geldig en daarna automatisch verlengd (steeds 180 dagen).', 'Voor klanten die echt overstappen naar Justdata.']} />
        <Keuze k="tijdelijk" icon={CalendarClock} titel="Tijdelijke toegang (proefmeting)" regels={['3 maanden geldig, niet verlengd: daarna vervalt de toegang vanzelf.', 'Voor een proefmeting, een scan of tijdelijke hulp; dezelfde rollen.']} />
      </div>
      <div className="row">
        <div><label className="f">Naam van de klant</label><input autoFocus value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="bijv. Bakkerij De Korenaar" /></div>
        <div><label className="f">Domein of tenant-ID van de klant (verplicht)</label><input value={v.tenantId} onChange={(e) => setV({ ...v, tenantId: e.target.value })} placeholder="bijv. bedrijf.nl of bedrijf.onmicrosoft.com" />
          <div className="hint" style={{ margin: '4px 0 0', color: tid.fout ? 'var(--rd)' : undefined }}>
            {tid.bezig ? 'Tenant opzoeken bij Microsoft...' : tid.id ? `Tenant gevonden: ${tid.id}` : tid.fout || "Nodig: zonder tenant-ID krijgt de klant bij het goedkeuren 'invalid partner id'."}</div></div>
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!klaar} onClick={() => close({ ...v, name: v.name.trim(), tenantId: tid.id })}><ShieldPlus size={14} /> Link aanmaken</button></div>
    </>);
}

function KlaarLijst({ done, close, kansMogelijk }) {
  return (
    <>
      <h3>Klant aangemaakt</h3>
      {done.map((d, i) => <Msg key={i} kind={d.ok ? 'ok' : 'warn'}>{d.t}</Msg>)}
      {kansMogelijk && <div className="hint">Wil je er meteen een saleskans aan hangen (bijv. voor de proefmeting of de overstap)? Dit mag je overslaan.</div>}
      <div className="foot">{kansMogelijk && <Btn icon={TrendingUp} onClick={() => close(true)}>Saleskans toevoegen</Btn>}
        <button className="btn p" onClick={() => close(false)}>{kansMogelijk ? 'Klaar (overslaan)' : 'Klaar'}</button></div>
    </>);
}

// Snel een saleskans bij de net aangemaakte klant (met de primaire contactpersoon); bedrag en details kunnen later in Sales
function KansSnel({ company, contact, tijdelijk, close }) {
  const [v, setV] = useState({ title: tijdelijk ? `Proefmeting ${company.name}` : `Overstap ${company.name} naar Justdata`, monthly: '', onetime: '', months: 12,
    close: new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10), description: tijdelijk ? 'Tijdelijke toegang (3 maanden) voor een proefmeting; daarna besluit over overstap.' : '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const opslaan = async () => {
    const r = await act('sa.opslaan', { companyId: company.id, contactId: contact?.id || null, title: v.title.trim(), monthly: +v.monthly || 0, onetime: +v.onetime || 0,
      months: +v.months || 0, close: v.close, description: v.description.trim(), probability: tijdelijk ? 30 : 60 }, { msg: 'Saleskans aanmaken in Autotask...' });
    if (r) { toast(`Saleskans '${v.title.trim()}' aangemaakt bij ${company.name}.`, 'g'); close('ok'); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><TrendingUp size={18} />Saleskans bij {company.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Contactpersoon: {contact?.name || '-'}. Bedragen mag je leeg laten en later in Sales aanvullen.</div>
      <label className="f">Titel</label><input value={v.title} onChange={z('title')} style={{ width: '100%' }} />
      <div className="row">
        <div><label className="f">Per maand (€)</label><input type="number" min={0} value={v.monthly} onChange={z('monthly')} /></div>
        <div><label className="f">Eenmalig (€)</label><input type="number" min={0} value={v.onetime} onChange={z('onetime')} /></div>
        <div><label className="f">Looptijd (maanden)</label><input type="number" min={0} value={v.months} onChange={z('months')} /></div>
        <div><label className="f">Verwachte beslisdatum</label><input type="date" value={v.close} onChange={z('close')} /></div>
      </div>
      <label className="f">Omschrijving</label><textarea rows={3} value={v.description} onChange={z('description')} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Overslaan</button>
        <Btn onClick={async () => { await opslaan(); }} v="p" icon={TrendingUp} disabled={v.title.trim().length < 3}>Saleskans aanmaken</Btn></div>
    </>);
}

function Link({ r, naam, close, vervolg = false }) {
  const tijdelijk = r.soort === 'tijdelijk';
  const tekst = tijdelijk
    ? `Beste ${naam},\n\nVoor de afgesproken proefmeting hebben wij (Justdata) tijdelijk beheerdersrechten nodig op uw Microsoft 365-omgeving via Microsoft (GDAP). `
      + 'Deze toegang is 3 maanden geldig en vervalt daarna vanzelf. Wilt u, of iemand met de rol Global Administrator, onderstaande link openen, inloggen met uw beheeraccount en op "Goedkeuren" klikken?\n\n'
      + `${r.link}\n\nAlvast bedankt!\n\nMet vriendelijke groet,\nJustdata`
    : `Beste ${naam},\n\nOm uw Microsoft 365-omgeving goed te kunnen beheren hebben wij (Justdata) beheerdersrechten nodig via Microsoft (GDAP). `
      + 'Wilt u, of iemand met de rol Global Administrator, onderstaande link openen, inloggen met uw beheeraccount en op "Goedkeuren" klikken?\n\n'
      + `${r.link}\n\nAlvast bedankt!\n\nMet vriendelijke groet,\nJustdata`;
  return (
    <>
      <h3><ShieldPlus size={18} style={{ verticalAlign: -3 }} /> GDAP-relatie klaar voor goedkeuring</h3>
      <div className="hint" style={{ marginTop: 0 }}>Relatie <b>{r.name}</b> is aangemaakt{r.soort ? (tijdelijk ? ': 3 maanden geldig, niet verlengd' : `: ${r.days} dagen geldig${r.autoExtend ? ', daarna automatisch verlengd' : ''}`) : ''}. Stuur de link naar de klant; zodra een Global Administrator goedkeurt, wijst de app de groep AdminAgents vanzelf toe en staat de klant in de app (binnen ongeveer 10 minuten, of direct met Vernieuwen).</div>
      <label className="f">Goedkeuringslink</label>
      <div className="btns" style={{ margin: 0 }}><input readOnly value={r.link} style={{ flex: 1 }} onFocus={(e) => e.target.select()} />
        <Btn s v="p" icon={Copy} onClick={() => kopieer(r.link, 'Link gekopieerd.')}>Link kopiëren</Btn></div>
      <label className="f">Tekst voor de klant</label>
      <textarea readOnly rows={9} value={tekst} />
      {vervolg && (
        <div className="card" style={{ padding: 12, marginTop: 12, boxShadow: 'none', background: 'var(--bg)' }}>
          <b>Vervolg (optioneel)</b>
          <div className="hint" style={{ margin: '2px 0 8px' }}>{tijdelijk ? 'Bijvoorbeeld het bedrijf en de contactpersoon vastleggen en er een saleskans voor de proefmeting aan hangen. Niet verplicht: je kunt dit overslaan.' : 'Gaat het echt door? Zet de klant dan meteen klaar. Je kunt dit ook overslaan en later doen.'}</div>
          <div className="btns" style={{ margin: 0 }}>
            <Btn s icon={Building2} onClick={() => close('klant')}>{tijdelijk ? 'Bedrijf en contactpersoon aanmaken in Autotask, met saleskans' : 'Klant aanmaken in Autotask en Datto RMM, met pakket, contract en saleskans'}</Btn>
            <Btn s icon={TrendingUp} onClick={() => close('sales')}>Verder in Sales (kans, offerte)</Btn>
          </div>
        </div>)}
      <div className="foot"><Btn icon={Copy} onClick={() => kopieer(tekst, 'Tekst gekopieerd: plak hem in je mail aan de klant.')}>Tekst kopiëren</Btn>
        <button className="btn p" onClick={() => close(true)}>{vervolg ? 'Klaar (overslaan)' : 'Klaar'}</button></div>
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
            {d.canCreate && <Btn s v="p" icon={ShieldPlus} onClick={async () => { if (await nieuweGdap({ name: x.name, tenantId: x.tenantId, domain: x.domain })) laad(true); }}>Nieuwe GDAP-relatie</Btn>}
            {d.canCreate && <Btn s onClick={async () => { if (await act('gdap.verberg', { keys: [x.key] }, { quiet: true })) laad(true); }} title="Geen klant meer van Justdata: niet meer tonen (voor iedereen)">Geen klant meer</Btn>}
          </div>))}</div>
        {!d.canCreate && <div className="hint">Een nieuwe GDAP-relatie aanmaken doet de directie.</div>}
        {d.hidden > 0 && <div className="hint">{d.hidden} klant(en) verborgen als 'geen klant meer'.</div>}
      </>}
    </div>);
}
