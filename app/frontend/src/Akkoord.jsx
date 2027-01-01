// v2.141: 'Klant is akkoord': alles wat er daarna moet gebeuren in één scherm met één knop (was: vijf losse stappen en vensters).
// De lijst toont alleen wat bij deze offerte hoort: akkoord vastleggen, prospect wordt klant (Autotask, Datto RMM, Pax8), opdracht of contract in
// Autotask (met ticket of project en hardware), NDA/VWO/SLA laten tekenen, project voor een contract. Lukt een onderdeel niet, dan gaat de rest door
// waar dat kan en blijft alleen dat onderdeel open: 'Opnieuw proberen' slaat over wat al gelukt is.
// Licenties bestellen in Pax8 blijft een eigen knop daarna: dat kost geld en vraagt een eigen controle.
import TemplateInhoud, { LEEG_PLAN, planLeeg } from './TemplateInhoud.jsx';
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Building2, CheckCircle2, Circle, FileSignature, FileText, FolderPlus, KeyRound, ThumbsUp, Wrench, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';
import { contactVoorstel, signifyStatus } from './Signify.jsx';
import { contractDocs } from './ContractDocs.jsx';
import { eur, isKlus, klusAbo, offerteTotalen } from './OfferteRegels.jsx';
import { openTicket } from './store.jsx';

const code = (r) => String(r.code || '').slice(0, 1).toUpperCase();
const bedrag = (r) => (Number(r.prijs) || 0) * (Number(r.aantal) || 0);

// Geeft true als er iets is vastgelegd of verwerkt (dan de lijst opnieuw ophalen). o = kans {id, companyId, company, title, prospect, final, project}
export function klantAkkoord({ o, s, onProject }) {
  return openModal((close) => <KlantAkkoord o={o} s0={s} onProject={onProject} close={close} />, { wide: true });
}
export const offerteDefinitief = klantAkkoord;

function KlantAkkoord({ o, s0, onProject, close }) {
  const [s, setS] = useState(s0 && !s0.error ? s0 : null);
  const [fout, setFout] = useState('');
  useEffect(() => { if (!s) api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then(setS).catch((e) => setFout(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout) return <><h3>Klant is akkoord</h3><Msg kind="warn">{fout}</Msg><div className="foot"><button className="btn p" onClick={() => close(null)}>Sluiten</button></div></>;
  if (!s) return <><h3>Klant is akkoord: {o.company}</h3><Loading text="Offerte ophalen..." /></>;
  return <Verwerken o={o} s={s} onProject={onProject} close={close} />;
}

// v2.123.8: hardware van de offerte die al op voorraad ligt, gaat direct op het ticket of project (niets bestellen)
function useHardwareVoorraad(hw) {
  const [stock, setStock] = useState(null);   // {productId: aantal}
  const [uitV, setUitV] = useState([]);   // codes van regels die uit de voorraad komen
  useEffect(() => {
    if (!hw.some((r) => r.productId)) { setStock({}); return; }
    api('vr.overzicht', {}, { quiet: true }).then((d) => {
      const m = {}; (d.products || []).forEach((p) => { m[p.id] = Number(p.stock) || 0; });
      setStock(m);
      setUitV(hw.filter((r) => r.productId && (m[r.productId] || 0) >= (Number(r.aantal) || 1)).map((r) => String(r.code)));
    }).catch((e) => { setStock({}); toast(`De voorraad kon niet worden bekeken, dus alles staat op bestellen: ${e.message}`, 'w'); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const blok = hw.length > 0 && (stock === null ? <Loading text="Voorraad bekijken..." /> : (
    <div className="so-hw">{hw.map((r) => {
      const n = r.productId ? stock[r.productId] || 0 : null;
      const genoeg = n !== null && n >= (Number(r.aantal) || 1);
      const aan = uitV.includes(String(r.code));
      return (
        <label key={r.code}><span><b>{r.aantal}x {r.naam}</b><small>{n === null ? 'wordt besteld' : `${n} op voorraad${genoeg ? '' : ', te weinig: wordt besteld'}`}</small></span>
          {genoeg && <select value={aan ? 'v' : 'b'} onChange={(e) => setUitV(e.target.value === 'v' ? [...uitV, String(r.code)] : uitV.filter((x) => x !== String(r.code)))}>
            <option value="v">uit de voorraad</option><option value="b">bestellen</option></select>}</label>);
    })}</div>));
  return { blok, uitV, klaar: stock !== null };
}

// Hoe wordt het uitgevoerd: ticket (klein werk) of project (groter werk), altijd met wie (v2.123.14/15). opt = mag ook 'nu niets'.
function useUitvoering(o, nodig, { std = 'ticket', vast = false, opt = false } = {}) {
  const [via, setVia] = useState(opt ? '' : std);
  const [wie, setWie] = useState('');
  const [tpl, setTpl] = useState('');
  const [plan, setPlan] = useState(LEEG_PLAN);
  const [eind, setEind] = useState('');
  const [keuzes, setKeuzes] = useState(null);
  useEffect(() => { if (nodig) api('pr.templates', { opportunityId: o.id || null }, { quiet: true }).then(setKeuzes).catch((e) => setKeuzes({ templates: [], people: [], error: e.message })); }, [nodig]); // eslint-disable-line react-hooks/exhaustive-deps
  const knop = (k, t, u, uit) => <button type="button" className={via === k ? 'on' : ''} disabled={uit} onClick={() => setVia(k)}><b>{t}</b><small>{u}</small></button>;
  const blok = nodig && (
    <>
      <div className="so-uitv">
        {opt ? knop('', 'Nu geen project', 'Er hoeft niets uitgevoerd te worden') : knop('ticket', 'Via een ticket', `Klein werk${vast ? ', op de vaste prijs' : ''}`)}
        {knop('project', 'Via een project', o.id ? `Groter werk met fasen en taken${vast ? ', op de vaste prijs' : ''}` : 'Kan alleen bij een kans', !o.id)}
      </div>
      {via && keuzes?.error && <Msg kind="warn">De medewerkers konden niet worden opgehaald: {keuzes.error} Sluit dit venster en open het opnieuw.</Msg>}
      {via && (!keuzes ? <Loading text="Medewerkers ophalen..." /> : <div className="so-velden">
        <div style={{ minWidth: 220 }}><label className="f">{via === 'ticket' ? 'Wie voert het uit?' : 'Wie is projectleider?'}</label>
          <select value={wie} onChange={(e) => setWie(e.target.value)} className={wie ? '' : 'veld-leeg'} style={{ width: '100%' }}><option value="">Kies een collega...</option>
            {(keuzes.people || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
        {via === 'project' && <div style={{ minWidth: 220 }}><label className="f">Template</label>
          <select value={tpl} onChange={(e) => setTpl(e.target.value)} style={{ width: '100%' }}><option value="">Leeg project</option>
            {(keuzes.templates || []).map((x) => <option key={x.id} value={x.id}>{x.name}{x.std ? ' (wordt aangemaakt)' : ''}</option>)}</select></div>}
        {via === 'project' && <div><label className="f">Klaar op (optioneel)</label><input type="date" value={eind} onChange={(e) => setEind(e.target.value)} style={{ width: 160 }} /></div>}
      </div>)}
      {via === 'project' && keuzes && <TemplateInhoud templateId={tpl} plan={plan} onPlan={setPlan} />}
    </>);
  const body = nodig && via ? { via, assignee: via === 'ticket' ? wie : null, leadId: via === 'project' ? wie : null, templateId: via === 'project' ? tpl || null : null, plan: via === 'project' && !planLeeg(plan) ? plan : null, end: via === 'project' ? eind || null : null } : {};
  return { blok, body, via: nodig ? via : '', klaar: !nodig || (opt && !via) || (!!via && !!wie) };
}

// Prospect wordt klant: Customer in Autotask, site in Datto RMM en bedrijf in Pax8 (ook gebruikt door Verkooptraject > KlantWorden)
export function useKlantWorden(o, actief) {
  const [d, setD] = useState(null);
  const [rmm, setRmm] = useState(null);
  const [px, setPx] = useState(null);
  const [x, setX] = useState({ rmm: true, pax8: true });
  const [v, setV] = useState({});
  useEffect(() => {
    if (!actief) return;
    api('bd.detail', { id: o.companyId }, { quiet: true }).then((r) => {
      setD(r);
      const c = r.company || {};
      const p = (r.contacts || []).find((k) => k.primary && k.active) || (r.contacts || []).find((k) => k.active) || {};
      setV({ street: c.address1 || '', postalCode: c.postalCode || '', city: c.city || '', phone: c.phone || '', web: c.webAddress || '',
        firstName: p.firstName || '', lastName: p.lastName || '', email: p.emailAddress || '', cphone: p.mobilePhone || p.phone || c.phone || '' });
    }).catch((e) => setD({ error: e.message }));
    api('rmm.status', {}, { quiet: true }).then((s) => setRmm(!!s.configured)).catch(() => setRmm(false));
    api('px.inkoop.bedrijf.stand', {}, { quiet: true }).then((s) => setPx(!!s.allowed)).catch(() => setPx(false));
  }, [actief]); // eslint-disable-line react-hooks/exhaustive-deps
  const VELDEN = [['street', 'Adres', 230], ['postalCode', 'Postcode', 100], ['city', 'Plaats', 160], ['phone', 'Telefoon bedrijf', 150], ['firstName', 'Voornaam contact', 140], ['lastName', 'Achternaam', 160], ['email', 'E-mail', 220], ['cphone', 'Telefoon contact', 150]];
  const metPx = x.pax8 && !!px;
  const metRmm = x.rmm && !!rmm;
  const mist = metPx ? VELDEN.filter(([k]) => !String(v[k] || '').trim()) : [];
  const [toon, setToon] = useState([]);   // velden die bij openen leeg waren blijven staan terwijl je typt
  useEffect(() => { if (d && metPx) setToon((t) => [...new Set([...t, ...mist.map(([k]) => k)])]); }, [d, metPx]); // eslint-disable-line react-hooks/exhaustive-deps
  const blok = !actief ? null : !d || rmm === null || px === null ? <Loading text="Gegevens van de klant ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : (
    <>
      <label className="chk"><input type="checkbox" checked={metRmm} disabled={!rmm} onChange={(e) => setX({ ...x, rmm: e.target.checked })} /><span>Site aanmaken in Datto RMM{rmm ? '' : ' (niet gekoppeld)'}</span></label>
      <label className="chk"><input type="checkbox" checked={metPx} disabled={!px} onChange={(e) => setX({ ...x, pax8: e.target.checked })} /><span>Bedrijf aanmaken in Pax8 (nodig om licenties te bestellen){px ? '' : ': geen rechten'}</span></label>
      {metPx && toon.length > 0 && <div className="so-velden">{VELDEN.filter(([k]) => toon.includes(k)).map(([k, l, w]) => <div key={k}><label className="f">{l}</label>
        <input value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: w }} className={String(v[k] || '').trim() ? '' : 'veld-leeg'} /></div>)}</div>}
      {mist.length > 0 && <div className="px-eis"><b>Nog nodig voor Pax8:</b> {mist.map(([, l]) => l.toLowerCase()).join(', ')}. Of zet het vinkje uit en doe dit later.</div>}
    </>);
  const taken = !actief ? [] : [
    { k: 'klant', l: 'Klant maken in Autotask', doe: async () => { await api('sa.klant.activeren', { companyId: o.companyId, company: o.company, opportunityId: o.id }, { quiet: true }); return { t: `${o.company} is nu klant` }; } },
    metRmm && { k: 'rmm', l: 'Site in Datto RMM', doe: async () => { const r = await api('rmm.site.nieuw', { name: o.company, description: o.title }, { quiet: true }); return { t: `Site ${r.site.name} ${r.exists ? 'bestond al' : 'aangemaakt'}` }; } },
    metPx && { k: 'pax8', l: 'Bedrijf in Pax8', doe: async () => {
      const p = await api('px.inkoop.bedrijf.nieuw', { autotaskCompanyId: o.companyId, company: { name: o.company, street: v.street, postalCode: v.postalCode, city: v.city, country: 'NL', phone: v.phone, website: v.web },
        contact: { firstName: v.firstName, lastName: v.lastName, email: v.email, phone: v.cphone } }, { quiet: true });
      return { t: `Bedrijf ${p.name} aangemaakt` };
    } },
  ].filter(Boolean);
  return { blok, taken, klaar: !actief || (!!d && !d.error && rmm !== null && px !== null && !mist.length) };
}

// Taken na elkaar uitvoeren; stand = {k: {st: 'bezig'|'ok'|'fout'|'wacht', t, let}}. Wat al gelukt is wordt nooit opnieuw gedaan.
export function useTaken() {
  const [stand, setStand] = useState({});
  const [loopt, setLoopt] = useState(false);
  const ref = useRef({});
  const zet = (k, w) => { ref.current = { ...ref.current, [k]: w }; setStand(ref.current); };
  const start = async (taken) => {
    if (loopt) return false;
    setLoopt(true);
    for (const t of taken) {
      if (ref.current[t.k]?.st === 'ok') continue;
      const mist = (t.na || []).find((n) => taken.some((x) => x.k === n) && ref.current[n]?.st !== 'ok');
      if (mist) { zet(t.k, { st: 'wacht', t: 'Niet gedaan: eerst moet het onderdeel hierboven lukken' }); continue; }
      zet(t.k, { st: 'bezig', t: '' });
      try { const r = await t.doe(); zet(t.k, { st: 'ok', t: r?.t || '', let: r?.let || [] }); } catch (e) { zet(t.k, { st: 'fout', t: e.message || String(e) }); }   // eslint-disable-line no-await-in-loop
    }
    setLoopt(false);
    return taken.every((t) => ref.current[t.k]?.st === 'ok');
  };
  return { stand, loopt, start, begonnen: Object.keys(stand).length > 0 };
}

export function TakenLijst({ taken, stand }) {
  return (
    <div className="so-taken">{taken.map((t) => {
      const x = stand[t.k];
      const I = { ok: CheckCircle2, fout: XCircle, wacht: AlertTriangle }[x?.st] || Circle;
      return (
        <div key={t.k} className={`so-taak ${x?.st || ''}`}>{x?.st === 'bezig' ? <span className="spin" /> : <I size={18} />}
          <span><b>{t.l}</b><small>{x?.st === 'bezig' ? 'Bezig...' : x?.t || 'Nog niet gedaan'}</small>{(x?.let || []).map((w) => <small key={w} className="let">Let op: {w}</small>)}</span></div>);
    })}</div>);
}

function Verwerken({ o, s, onProject, close }) {
  const off = s.data?.offerte || {};
  const klus = isKlus(off);
  const regels = (off.regels || []).filter((r) => String(r.naam || '').trim());
  const abos = klus ? regels.filter(klusAbo) : [];
  const hw = regels.filter((r) => code(r) === 'P' && (klus ? !klusAbo(r) : !['maand', 'jaar'].includes(r.periode)));
  const werk = klus ? regels.filter((r) => !klusAbo(r) && code(r) !== 'P') : [];
  const werkBedrag = werk.reduce((a, r) => a + bedrag(r), 0);
  const heeftPakket = regels.some((r) => ['B', 'V', 'E'].includes(code(r)) || /^(base|extra)/.test(String(r.key || '')));
  const licenties = regels.some((r) => String(r.key || '').startsWith('lic.') || code(r) === 'M');
  const nieuw = !!o.prospect || !!s.data?.nieuweKlant;
  const al = off.contract || null;   // al verwerkt: alleen wat er nog openstaat
  const [getekend] = useState(!!s.signed?.offerte);
  const [kind, setKind] = useState(off.niveau === 'tm' || !heeftPakket ? 'tm' : 'full');
  const [start, setStart] = useState(String((klus ? off.uitvoerdatum : s.data?.ingangsdatum) || new Date().toISOString()).slice(0, 10));
  const [maanden, setMaanden] = useState(off.looptijdMaanden || 12);
  const [std, setStd] = useState(true);
  const [uit, setUit] = useState(null);   // antwoord van sa.offerte.definitief
  const [proj, setProj] = useState(null);
  const kw = useKlantWorden(o, !!o.prospect);
  const hv = useHardwareVoorraad(al ? [] : hw);
  const moetUitv = !al && (klus ? werkBedrag > 0 || hw.length > 0 : hw.length > 0);
  const uv = useUitvoering(o, moetUitv, { std: nieuw && !klus && o.id ? 'project' : 'ticket', vast: klus && werkBedrag > 0 });
  const optProject = !klus && !hw.length && !!o.id && !o.project && !al;
  const pv = useUitvoering(o, optProject, { opt: true });
  // NDA, verwerkersovereenkomst, SLA: alleen bij een contract en alleen wat nog niet getekend is of al bij de klant ligt
  const openDocs = klus ? [] : ['nda', 'vwo', 'sla'].filter((d) => !s.signed?.[d] && s.docState?.[d]?.state !== 'wacht');
  const docsMist = (s.missing || []).filter((m) => (m.docs || []).some((d) => openDocs.includes(d))).map((m) => m.label);
  const c0 = contactVoorstel(s.data || {});
  const [sign, setSign] = useState(null);
  const [metDocs, setMetDocs] = useState(false);
  useEffect(() => { if (openDocs.length) signifyStatus().then(setSign); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const jd = !!sign?.settings?.justdataTekent;
  const docsKan = openDocs.length > 0 && !!sign?.configured && !docsMist.length && !!c0?.email && (!jd || (!!sign.justdataName && !!sign.settings?.justdataMail));
  const t = useTaken();
  const k = { companyId: o.companyId, company: o.company, opportunityId: o.id };
  const tot = offerteTotalen(regels);

  const taken = [
    !getekend && !al && { k: 'akkoord', l: 'Akkoord van de klant vastleggen', doe: async () => { await api('sa.docs.getekend', { companyId: o.companyId, opportunityId: o.id || null, doc: 'offerte', signed: true }, { quiet: true }); return { t: 'Vastgelegd' }; } },
    ...kw.taken,
    !al && { k: 'opdracht', l: klus ? 'Opdracht in Autotask' : 'Contract in Autotask', na: ['klant'], doe: async () => {
      const r = await api('sa.offerte.definitief', { companyId: o.companyId, opportunityId: o.id || null, kind: klus ? 'klus' : kind, start, ...(klus ? {} : { months: maanden, default: std }), won: !!o.id && !o.final, fromStock: hv.uitV, ...uv.body }, { quiet: true });
      setUit(r);
      const c = r.contract || {};
      return { t: [(c.contracts || []).map((x) => x.name).join(', '), c.workTicket && `ticket ${c.workTicket.ticketNumber}${c.workTicket.assignee ? ` voor ${c.workTicket.assignee}` : ''}`, c.project && `project ${c.project.number || ''} ${c.project.name || ''}`.trim(),
        r.ordered > 0 && `${r.ordered} product(en) op de bestellijst`, r.fromStock?.length > 0 && `uit voorraad: ${r.fromStock.map((x) => `${x.qty}x ${x.name}`).join(', ')}`,
        (c.abos || []).length > 0 && `${c.abos.length} abonnement(en) op het contract`, r.won && 'kans op gewonnen'].filter(Boolean).join(' · ') || 'Verwerkt', let: r.errors || [] };
    } },
    optProject && pv.via === 'project' && { k: 'project', l: 'Project voor de uitvoering', na: ['opdracht'], doe: async () => {
      const r = await api('pr.vankans', { opportunityId: o.id, name: o.title || off.titel || `Offerte ${off.nummer}`, start, end: pv.body.end || new Date(new Date(start).getTime() + 30 * 864e5).toISOString().slice(0, 10), leadId: Number(pv.body.leadId),
        templateId: pv.body.templateId, plan: pv.body.plan, description: o.description || '', contractId: null, fixedAmount: null, fixedHours: null }, { quiet: true });
      setProj(r); return { t: 'Project gemaakt', let: r.errors || [] };
    } },
    metDocs && docsKan && { k: 'docs', l: 'Contractdocumenten laten tekenen', doe: async () => {
      const namen = { nda: 'Geheimhoudingsovereenkomst (NDA)', vwo: 'Verwerkersovereenkomst', sla: 'Service Level Agreement (SLA)' };
      const tekst = String(sign.settings?.bericht || '').replaceAll('{naam}', c0.naam).replaceAll('{documenten}', openDocs.map((d) => namen[d]).join(', ')).replaceAll('{klant}', s.data?.naam || o.company);
      const r = await api('sa.sign.versturen', { ...k, docs: openDocs, data: s.data, signer: { contactId: c0.id, name: c0.naam, email: c0.email, mobile: '', saveContact: true }, justdataSigns: jd, message: tekst.trim() || null, replaces: null }, { quiet: true });
      return { t: `Via Signify naar ${c0.naam}`, let: r.notes || [] };
    } },
  ].filter(Boolean);

  const kan = kw.klaar && hv.klaar && uv.klaar && pv.klaar;
  const alles = async () => { const ok = await t.start(taken); if (ok) toast('Alles is verwerkt.', 'g'); };
  const alleenAkkoord = async () => { if (await act('sa.docs.getekend', { companyId: o.companyId, opportunityId: o.id || null, doc: 'offerte', signed: true }, { msg: 'Akkoord vastleggen...' })) { toast('Akkoord vastgelegd. De offerte staat klaar om te verwerken.', 'g'); close(true); } };
  const daarna = (fn) => () => { close(true); setTimeout(fn, 60); };
  const gedaan = t.begonnen && !t.loopt;
  const fouten = gedaan && taken.some((x) => t.stand[x.k]?.st !== 'ok');
  const c = uit?.contract || al || {};

  if (t.begonnen) {
    const docsOpen = openDocs.length > 0 && t.stand.docs?.st !== 'ok';
    const verder = gedaan && !fouten && (licenties || docsOpen || c.workTicket || c.project || proj);
    return (
      <div data-geen-concept>
        <h3 className="so-kop">{fouten ? <AlertTriangle size={18} /> : <CheckCircle2 size={18} />}{t.loopt ? 'Bezig met verwerken' : fouten ? 'Nog niet alles is gelukt' : 'Alles is verwerkt'}: {o.company}</h3>
        <TakenLijst taken={taken} stand={t.stand} />
        {fouten && <Msg kind="warn">Wat een groen vinkje heeft is klaar en wordt niet nog eens gedaan. Klik op Opnieuw proberen voor de rest, of sluit dit venster: de offerte blijft dan in je werklijst staan.</Msg>}
        {verder && <div className="so-daarna"><b>Hierna</b><div className="btns">
          {licenties && klus !== null && <Btn v="p" icon={KeyRound} onClick={daarna(async () => { const { offerteBestellen } = await import('./Pax8Inkoop.jsx'); offerteBestellen(k); })}>Licenties bestellen in Pax8</Btn>}
          {docsOpen && <Btn v={licenties ? '' : 'p'} icon={FileSignature} onClick={daarna(() => contractDocs(k))}>NDA, verwerkersovereenkomst en SLA</Btn>}
          {c.workTicket && <Btn icon={FileText} onClick={daarna(() => openTicket(c.workTicket.id))}>Ticket {c.workTicket.ticketNumber} openen</Btn>}
          {(c.project || proj) && onProject && <Btn icon={FolderPlus} onClick={daarna(() => onProject((c.project || proj).id))}>Project openen</Btn>}
        </div></div>}
        <div className="foot so-foot">
          {fouten && <Btn v="p" disabled={t.loopt} onClick={alles}>Opnieuw proberen</Btn>}
          <button className={`btn${fouten ? '' : ' p'}`} disabled={t.loopt} onClick={() => close(true)}>{fouten ? 'Sluiten' : 'Klaar'}</button></div>
      </div>);
  }

  const Deel = ({ icon: I, t: titel, u, children, nr }) => <section className="so-deel" key={nr}><I size={18} /><div><b>{titel}</b>{u && <small>{u}</small>}{children}</div></section>;
  return (
    <div data-geen-concept>
      <h3 className="so-kop"><ThumbsUp size={18} />{al ? 'Nog te regelen' : 'Klant is akkoord'}: {o.company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{off.nummer} {off.titel} · {[tot.eenmalig && `${eur(tot.eenmalig)} eenmalig`, tot.maand && `${eur(tot.maand)} per maand`, tot.jaar && `${eur(tot.jaar)} per jaar`].filter(Boolean).join(' + ')}. Dit gaat de app regelen:</div>
      {!regels.length && !al && <Msg kind="warn">Er staat nog niets in de offerte. Vul eerst de offerte in.</Msg>}
      <div className="so-delen">
        {!al && Deel({ nr: 'a', icon: CheckCircle2, t: getekend ? 'De klant heeft akkoord gegeven' : 'Akkoord van de klant vastleggen', u: getekend ? `${s.signed.offerte.at || ''}${s.signed.offerte.by ? `, ${s.signed.offerte.by}` : ''}` : 'Met de datum van vandaag en jouw naam' })}
        {o.prospect && Deel({ nr: 'k', icon: Building2, t: 'Van prospect naar klant', u: 'Klant in Autotask, zodat er geleverd en gefactureerd kan worden', children: <div className="so-in">{kw.blok}</div> })}
        {!al && klus && Deel({ nr: 'o', icon: Wrench, t: 'Opdracht in Autotask', u: [werkBedrag > 0 && `werk tegen vaste prijs: ${eur(werkBedrag)}`, hw.length > 0 && `hardware: ${eur(hw.reduce((a, r) => a + bedrag(r), 0))}`, abos.length > 0 && `${abos.length} abonnement(en) op het contract van de klant`, o.id && !o.final && 'kans op gewonnen'].filter(Boolean).join(' · '),
          children: <div className="so-in">{uv.blok}<div className="so-velden"><div><label className="f">Gewenste datum</label><input type="date" value={start} onChange={(e) => setStart(e.target.value)} style={{ width: 160 }} /></div></div></div> })}
        {!al && !klus && Deel({ nr: 'c', icon: FileText, t: 'Contract in Autotask', u: 'Met precies de regels en prijzen uit de offerte; staat daarna klaar voor Exact',
          children: <div className="so-in"><div className="so-uitv">
            <button type="button" className={kind === 'full' ? 'on' : ''} disabled={!heeftPakket} onClick={() => setKind('full')}><b>Full Service</b><small>{heeftPakket ? 'Vaste prijs per maand, support zit erin' : 'Er staat geen pakket in de offerte'}</small></button>
            <button type="button" className={kind === 'tm' ? 'on' : ''} onClick={() => setKind('tm')}><b>Uurtje factuurtje</b><small>Support per uur, abonnementen per maand</small></button></div>
            <div className="so-velden"><div><label className="f">Ingangsdatum</label><input type="date" value={start} onChange={(e) => setStart(e.target.value)} style={{ width: 160 }} /></div>
              <div><label className="f">Looptijd (maanden)</label><input type="number" min={1} value={maanden} onChange={(e) => setMaanden(Math.max(1, parseInt(e.target.value, 10) || 12))} style={{ width: 110 }} /></div></div>
            <label className="chk"><input type="checkbox" checked={std} onChange={(e) => setStd(e.target.checked)} /><span>Standaardcontract van de klant: nieuwe tickets en wijzigingen komen hierop</span></label>
            {moetUitv && <><b className="so-sub">Wie levert en installeert de hardware?</b>{uv.blok}</>}</div> })}
        {!al && hw.length > 0 && Deel({ nr: 'h', icon: Building2, t: 'Hardware', u: 'Komt op de bestellijst of direct uit de voorraad, en bij binnenkomst op het ticket of project', children: <div className="so-in">{hv.blok}</div> })}
        {optProject && Deel({ nr: 'p', icon: FolderPlus, t: 'Project voor de uitvoering', u: 'Bijvoorbeeld onboarding, migratie of inrichting', children: <div className="so-in">{pv.blok}</div> })}
        {openDocs.length > 0 && Deel({ nr: 'd', icon: FileSignature, t: 'NDA, verwerkersovereenkomst en SLA', u: !sign ? 'Bekijken wat er nog nodig is...' : docsKan ? null : docsMist.length ? `Nog invullen: ${docsMist.join(', ')}. Na het verwerken staat de knop klaar.` : 'Na het verwerken staat de knop klaar om ze te maken en te versturen.',
          children: docsKan && <label className="chk"><input type="checkbox" checked={metDocs} onChange={(e) => setMetDocs(e.target.checked)} /><span>Meteen via Signify naar {c0.naam} ({c0.email}) sturen om te tekenen</span></label> })}
        {licenties && Deel({ nr: 'l', icon: KeyRound, t: 'Licenties bestellen in Pax8', u: 'Na het verwerken staat de knop klaar: je controleert de bestelling eerst zelf' })}
      </div>
      <div className="foot so-foot">
        {!getekend && !al && <Btn onClick={alleenAkkoord} title="Alleen vastleggen dat de klant akkoord is; verwerken doe je later">Alleen akkoord vastleggen</Btn>}
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <Btn v="p" icon={CheckCircle2} disabled={!kan || (!regels.length && !al) || !taken.length} onClick={alles}>{al ? 'Verwerken' : 'Alles verwerken'}</Btn></div>
      {(!uv.klaar || !pv.klaar) && <div className="hint" style={{ textAlign: 'right' }}>Kies eerst wie het uitvoert.</div>}
    </div>);
}
