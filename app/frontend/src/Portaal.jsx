// Klantenportaal (Klanten, v2.174): per klant instellen wie erbij mag en wat die ziet, uitnodigen met handleiding, meekijken, mededelingen en
// documenten. Inrichten alleen voor de app-beheerder en de directie. Backend: h_portaal.py (po.*); de website zelf: server/portaal.
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, BookOpen, CheckCircle2, ClipboardCopy, Eye, FileText, Globe, History, KeyRound, Mail, Megaphone, Pencil, Plus, Power, RefreshCw, Send, Settings, ShieldCheck, Star, Trash2, Upload, UserPlus, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, askType, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, Check, CheckList, Chip, Leeg, Loading, MeerMenu, SearchBox, SubNav, Vernieuw } from './ui.jsx';
import { BulkBalk, Filterbalk, Hero, Kpi, StatusPill, UitlegKnop, Uitlegblok, WbKeuze } from './Rijk.jsx';
import { KlantKiezen } from './ContractDocs.jsx';
import { openTicket } from './store.jsx';
import './portaal.css';

const STAND = { actief: ['g', 'Gebruikt het portaal'], klaar: ['g', 'Ingesteld'], uitgenodigd: ['b', 'Uitgenodigd'], verlopen: ['o', 'Uitnodiging verlopen'], nieuw: ['gb', 'Nog niet uitgenodigd'], uit: ['r', 'Toegang uit'] };
const BERICHT = { storing: ['r', 'Storing'], onderhoud: ['o', 'Onderhoud'], nieuws: ['b', 'Nieuws'] };
const moment = (s) => (s ? new Date(s * 1000).toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const dag = (s) => (s ? new Date(s * 1000).toLocaleDateString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '');
const invoerTijd = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const kopieer = (t, wat) => navigator.clipboard.writeText(t).then(() => toast(`${wat} gekopieerd.`, 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));
const lees = (f) => new Promise((ok, mis) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = mis; r.readAsDataURL(f); });

const UITLEG = [
  ['Klant toevoegen', 'Kies een klant en vink aan welke onderdelen die klant ziet. De app stelt voor wat past. De gegevens worden daarna elke dag vanzelf bijgewerkt.'],
  ['Wie mag wat', 'Per persoon kies je een rol: directie, contactpersoon, personeelszaken of medewerker. Je kunt daarna per persoon iets aan- of uitzetten. Iemand ziet iets alleen als het ook voor de klant aan staat.'],
  ['Uitnodigen', 'De persoon krijgt een e-mail met een eigen link en een handleiding die past bij de rol. De link werkt 14 dagen.'],
  ['Meekijken', 'Hiermee zie je het portaal zoals die persoon het ziet. Je kunt niets wijzigen en het staat in het logboek.']];

export default function Portaal() {
  const [st, setSt] = useState(null);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [tab, setTab] = useState('klanten');
  const [open, setOpen] = useState(null);
  const laadStand = () => api('po.stand', {}, { quiet: true }).then((r) => { setSt(r); return r; });
  const laadLijst = () => api('po.lijst', {}, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  const laad = () => laadStand().then((r) => (r.server ? laadLijst() : setFout(r.fout))).catch((e) => setFout(e.message));
  useEffect(() => { laad().then(() => setSt((s) => { if (s?.mag && !s.klaar) setTab('inrichten'); return s; })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!st) return <div className="klanten breed portaal"><Hero icon={Globe} titel="Klantenportaal" />{fout ? <><Msg kind="warn">{fout}</Msg><Btn icon={RefreshCw} onClick={laad}>Opnieuw proberen</Btn></> : <Loading text="Klantenportaal openen..." />}</div>;
  const klant = open && (d?.bedrijven.find((k) => k.id === open.id) || { ...open, nieuw: true, onderdelen: [], opties: {}, ids: [], gebruikers: [], actief: 1 });
  if (klant) return <Klant key={klant.id} k={klant} st={st} laad={laadLijst} terug={() => setOpen(null)} />;
  const alle = (d?.bedrijven || []).flatMap((k) => k.gebruikers);
  const n = (f) => alle.filter(f).length;
  return (
    <div className="klanten breed portaal">
      <Hero icon={Globe} titel="Klantenportaal" sub={st.server?.adres ? st.server.adres.replace(/^https?:\/\/|\/$/g, '') : 'Tickets, projecten en cijfers voor de klant'} acties={<Vernieuw onClick={laad} />}>
        <Kpi icon={Users} n={d?.bedrijven.filter((k) => k.actief).length ?? '-'} l="Klanten met een portaal" k="b" />
        <Kpi icon={CheckCircle2} n={n((g) => g.stand === 'actief')} l="Gebruikers ingelogd" s={`van ${alle.length}`} k="g" />
        <Kpi icon={Mail} n={n((g) => ['nieuw', 'verlopen'].includes(g.stand))} l="Nog uit te nodigen" k="o" stil={!n((g) => ['nieuw', 'verlopen'].includes(g.stand))} />
      </Hero>
      <SubNav items={[['klanten', 'Klanten', Users, d?.bedrijven.length || undefined], ['berichten', 'Mededelingen', Megaphone, d?.berichten.length || undefined], st.mag && ['inrichten', 'Inrichten', Settings]]} value={tab} onChange={setTab} />
      {tab === 'inrichten' && st.mag ? <Inrichten st={st} laad={laad} laadStand={laadStand} />
        : !st.server ? (st.fout ? <><Msg kind="warn">{st.fout}</Msg><Btn icon={RefreshCw} onClick={laad}>Opnieuw proberen</Btn></>
          : <Leeg icon={Globe} titel="Het klantenportaal is nog niet ingericht" uitleg={st.mag ? 'Loop eerst de stappen bij Inrichten na.' : 'De directie of de app-beheerder richt het één keer in. Daarna kun je hier klanten toevoegen.'}>{st.mag && <Btn v="p" icon={Settings} onClick={() => setTab('inrichten')}>Naar Inrichten</Btn>}</Leeg>)
          : fout && !d ? <><Msg kind="warn">{fout}</Msg><Btn icon={RefreshCw} onClick={laad}>Opnieuw proberen</Btn></>
            : !d ? <Loading text="Klanten ophalen..." />
              : tab === 'berichten' ? <Berichten d={d} laad={laadLijst} /> : <Klanten d={d} st={st} open={setOpen} />}
    </div>);
}

// ================================================================ alle klanten
function Klanten({ d, st, open }) {
  const [q, setQ] = useState('');
  const [f, setF] = useState('');
  const [uitleg, setUitleg] = useState(false);
  const past = { open: (k) => k.gebruikers.some((g) => ['nieuw', 'verlopen'].includes(g.stand)), geen: (k) => !k.gebruikers.length, uit: (k) => !k.actief };
  const rijen = d.bedrijven.filter((k) => (!f || past[f](k)) && (!q || `${k.naam} ${k.gebruikers.map((g) => `${g.naam} ${g.email}`).join(' ')}`.toLowerCase().includes(q.toLowerCase())));
  const nieuw = async () => {
    const c = await openModal((close) => <KlantKiezen close={close} titel="Klantenportaal: klant kiezen" uitleg="Welke klant krijgt een klantenportaal? Er gaat nog niets naar de klant." />);
    if (c) open({ id: c.id, naam: c.name });
  };
  return (
    <>
      {!st.klaar && <Msg kind="warn">Het portaal is nog niet helemaal ingericht. {st.mag ? 'Kijk bij Inrichten welke stap nog open staat.' : 'De directie of de app-beheerder rondt dit af.'} Nodig tot die tijd nog niemand uit.</Msg>}
      <Filterbalk rechts={<><UitlegKnop open={uitleg} onClick={() => setUitleg(!uitleg)} /><Btn s v="p" icon={Plus} onClick={nieuw}>Klant toevoegen</Btn></>}>
        <div className="po-zoek"><SearchBox value={q} onChange={setQ} placeholder="Klant of persoon zoeken..." /></div>
        <WbKeuze value={f} onChange={setF} leeg="Alle klanten" label="Filter" opties={[['open', 'Nog iemand uit te nodigen'], ['geen', 'Zonder gebruikers'], ['uit', 'Portaal staat uit']]} />
      </Filterbalk>
      {uitleg && <Uitlegblok regels={UITLEG} />}
      {!rijen.length ? <Leeg icon={Users} titel={d.bedrijven.length ? 'Geen klanten gevonden' : 'Nog geen klanten in het portaal'} uitleg={d.bedrijven.length ? 'Pas het filter of de zoekterm aan.' : 'Begin met één klant die je goed kent, en kijk mee voordat je iemand uitnodigt.'}>{!d.bedrijven.length && <Btn v="p" icon={Plus} onClick={nieuw}>Klant toevoegen</Btn>}</Leeg> : (
        <div className="tbl"><table className="vastkop">
          <thead><tr><th>Klant</th><th>Gebruikers</th><th>Onderdelen</th><th>Laatst ingelogd</th><th>Gegevens bijgewerkt</th></tr></thead>
          <tbody>{rijen.map((k) => {
            const laatst = Math.max(0, ...k.gebruikers.map((g) => g.laatst));
            const wacht = k.gebruikers.filter((g) => ['nieuw', 'verlopen'].includes(g.stand)).length;
            return (
              <tr key={k.id} onClick={() => open(k)} style={{ cursor: 'pointer' }}>
                <td><button type="button" className="linkknop" onClick={(e) => { e.stopPropagation(); open(k); }}><b>{k.naam}</b></button>{!k.actief && <> <Chip k="r">portaal uit</Chip></>}</td>
                <td>{k.gebruikers.length || <span className="po-mu">nog niemand</span>}{wacht > 0 && <> <Chip k="o">{wacht} uit te nodigen</Chip></>}</td>
                <td>{k.onderdelen.length} van {st.onderdelen.length}</td>
                <td>{laatst ? moment(laatst) : <span className="po-mu">nog niet</span>}</td>
                <td>{k.ververst ? moment(k.ververst) : <span className="po-mu">nog niet</span>}</td>
              </tr>);
          })}</tbody>
        </table></div>)}
    </>);
}

// ================================================================ één klant
function Klant({ k, st, laad, terug }) {
  const [tab, setTab] = useState(k.nieuw ? 'zien' : 'mensen');
  const [bij, setBij] = useState(null);   // {bezig, fout, mist}
  const leeft = useRef(true);
  useEffect(() => { leeft.current = true; return () => { leeft.current = false; }; }, []);
  const volg = async () => {
    for (let i = 0; i < 90 && leeft.current; i += 1) {
      const r = await api('po.bijwerken', { companyId: k.id, alleenStand: true }, { quiet: true }).catch(() => null);
      if (!leeft.current) return;
      setBij(r);
      if (!r?.bezig) { laad(); return; }
      await new Promise((w) => { setTimeout(w, 2500); });
    }
  };
  const bijwerken = async () => { const r = await act('po.bijwerken', { companyId: k.id }, { nobusy: true }); if (r) { setBij(r); volg(); } };
  const weg = async () => {
    if (await askType(`Het klantenportaal van ${k.naam} weghalen? Alle gebruikers verliezen hun toegang en de documenten in het portaal worden gewist. Tickets in Autotask blijven bestaan.\n\nWil je het alleen tijdelijk dicht? Zet het portaal dan uit bij Wat de klant ziet.`, 'VERWIJDER', 'Verwijderen')
      && await act('po.klant.weg', { companyId: k.id })) { await laad(); terug(); }
  };
  const p = { k, st, laad, volg };
  const actief = k.gebruikers.filter((g) => g.stand === 'actief').length;
  return (
    <div className="klanten breed portaal">
      <Hero icon={Globe} titel={k.naam} sub={k.nieuw ? 'Nieuw in het klantenportaal' : k.actief ? 'Klantenportaal' : 'Het portaal staat uit voor deze klant'} acties={<><Btn icon={ArrowLeft} onClick={terug}>Alle klanten</Btn>{!k.nieuw && <MeerMenu s={false} items={[{ icon: RefreshCw, label: 'Gegevens nu bijwerken', onClick: bijwerken, disabled: bij?.bezig }, { icon: Trash2, label: 'Portaal weghalen', v: 'd', onClick: weg }]} />}</>}>
        {!k.nieuw && <>
          <Kpi icon={Users} n={k.gebruikers.length} l="Gebruikers" s={`${actief} ingelogd`} k="b" onClick={() => setTab('mensen')} />
          <Kpi icon={ShieldCheck} n={k.onderdelen.length} l="Onderdelen aan" s={`van ${st.onderdelen.length}`} k="c" onClick={() => setTab('zien')} />
          <Kpi icon={RefreshCw} n={bij?.bezig ? 'Bezig...' : k.ververst ? dag(k.ververst) : 'Nog niet'} l="Gegevens bijgewerkt" s={bij?.bezig ? 'dit duurt een paar minuten' : ''} k="g" />
        </>}
      </Hero>
      {bij?.fout && <Msg kind="warn">Bijwerken is niet gelukt: {bij.fout}</Msg>}
      {bij?.mist?.length > 0 && <Msg kind="warn">Niet opgehaald: {bij.mist.join(', ')}. In het portaal blijft de vorige stand staan.</Msg>}
      {!k.nieuw && <SubNav items={[['mensen', 'Gebruikers', Users, k.gebruikers.length || undefined], ['zien', 'Wat de klant ziet', Eye], ['docs', 'Documenten', FileText], ['oordeel', 'Beoordelingen', Star], ['log', 'Logboek', History]]} value={tab} onChange={setTab} />}
      {tab === 'zien' ? <Zien {...p} naar={setTab} /> : tab === 'docs' ? <Documenten {...p} /> : tab === 'oordeel' ? <Oordeel k={k} /> : tab === 'log' ? <Logboek k={k} /> : <Mensen {...p} />}
    </div>);
}

// ---------------------------------------------------------------- gebruikers
function Mensen({ k, st, laad }) {
  const [kies, setKies] = useState([]);
  const rol = Object.fromEntries(st.rollen.map((r) => [r.key, r]));
  const gekozen = k.gebruikers.filter((g) => kies.includes(g.id));
  const klaar = (r) => { if (r?.fouten?.length) toast(r.fouten.join(' '), 'e'); setKies([]); return laad(); };
  const bewaar = async (gs, x) => { const r = await act('po.gebruiker', { companyId: k.id, items: gs.map((g) => ({ ...g, ...x })) }); if (r) klaar(r); };
  const uitnodigen = async (gs) => { const r = await openModal((close) => <Uitnodigen k={k} gs={gs} st={st} close={close} />, { wide: true }); if (r) klaar(r); };
  const toevoegen = async () => {
    const r = await openModal((close) => <Toevoegen k={k} st={st} close={close} />, { wide: true });
    if (!r) return;
    await klaar(r);
    if (r.uitnodigen && r.klaar.length) uitnodigen(r.klaar.map((x) => ({ ...x, ms: 0, ww: 0 })));
  };
  const bewerken = async (g) => { const r = await openModal((close) => <Bewerken k={k} g={g} st={st} close={close} />, { wide: true, concept: g.id }); if (r) klaar(r); };
  const aan = async (gs, x) => { if (x || await ask(`${gs.length === 1 ? gs[0].naam : `${gs.length} personen`} kan dan niet meer inloggen en wordt direct uitgelogd. Later weer aanzetten kan altijd.`, 'Toegang uitzetten', true)) bewaar(gs, { actief: x }); };
  const weg = async (gs) => {
    if (!await ask(`${gs.map((g) => g.naam).join(', ')} uit het klantenportaal verwijderen? De contactpersoon in Autotask blijft bestaan.`, 'Verwijderen', true)) return;
    for (const g of gs) await act('po.gebruiker.weg', { id: g.id });
    klaar();
  };
  const kijk = (g) => act('po.inkijk', { id: g.id }, { msg: 'Portaal openen...' });
  return (
    <>
      <BulkBalk n={kies.length} wis={() => setKies([])}>
        <Btn s icon={Send} onClick={() => uitnodigen(gekozen)}>Uitnodigen</Btn>
        <select value="" aria-label="Rol geven" onChange={(e) => bewaar(gekozen, { rol: e.target.value, rechten: rol[e.target.value].rechten })}><option value="">Rol geven...</option>{st.rollen.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</select>
        <Btn s icon={Power} onClick={() => aan(gekozen, false)}>Toegang uit</Btn>
        <Btn s v="d" icon={Trash2} onClick={() => weg(gekozen)}>Verwijderen</Btn>
      </BulkBalk>
      <Card title="Wie mag erin?" icon={Users} right={<Btn s v="p" icon={UserPlus} onClick={toevoegen}>Personen toevoegen</Btn>}>
        {!k.gebruikers.length ? <Leeg klein icon={UserPlus} titel="Nog niemand heeft toegang" uitleg="Voeg bijvoorbeeld de directie en de contactpersoon toe. Ze krijgen pas bericht als je ze uitnodigt." /> : (
          <div className="tbl"><table>
            <thead><tr><th style={{ width: 30 }}><AllesVink label="" ids={k.gebruikers.map((g) => g.id)} value={kies} onChange={setKies} /></th><th>Naam</th><th>Rol</th><th>Stand</th><th>Laatst ingelogd</th><th /></tr></thead>
            <tbody>{k.gebruikers.map((g) => {
              const afwijkend = rol[g.rol] && (rol[g.rol].rechten.length !== g.rechten.length || rol[g.rol].rechten.some((r) => !g.rechten.includes(r)));
              return (
                <tr key={g.id}>
                  <td><input type="checkbox" aria-label={`${g.naam} selecteren`} checked={kies.includes(g.id)} onChange={(e) => setKies(e.target.checked ? [...kies, g.id] : kies.filter((x) => x !== g.id))} /></td>
                  <td><button type="button" className="linkknop" onClick={() => bewerken(g)}><b>{g.naam}</b></button><small>{g.email}</small></td>
                  <td>{rol[g.rol]?.label || g.rol}{afwijkend && <> <Chip title="Voor deze persoon is iets extra aan- of uitgezet">aangepast</Chip></>}</td>
                  <td><StatusPill k={STAND[g.stand][0]}>{STAND[g.stand][1]}</StatusPill>{g.stand === 'uitgenodigd' && <small>link geldig tot {dag(g.uitn_tot)}</small>}</td>
                  <td>{g.laatst ? moment(g.laatst) : <span className="po-mu">nog niet</span>}{g.laatst > 0 && <small>{g.ms ? 'met Microsoft' : 'met wachtwoord en code'}</small>}</td>
                  <td><div className="po-acties">
                    {['nieuw', 'verlopen'].includes(g.stand) && <Btn s icon={Send} onClick={() => uitnodigen([g])}>Uitnodigen</Btn>}
                    {g.stand !== 'uit' && <Btn s icon={Eye} onClick={() => kijk(g)}>Meekijken</Btn>}
                    <MeerMenu items={[{ icon: Pencil, label: 'Bewerken', onClick: () => bewerken(g) },
                      { icon: Send, label: g.ms || g.ww ? 'Opnieuw laten instellen' : 'Uitnodiging opnieuw sturen', onClick: () => uitnodigen([g]), hidden: ['nieuw', 'verlopen', 'uit'].includes(g.stand) },
                      { icon: BookOpen, label: 'Handleiding openen', onClick: () => act('po.handleiding', { id: g.id }, { msg: 'Handleiding maken...' }) },
                      { icon: Power, label: g.actief ? 'Toegang uitzetten' : 'Toegang aanzetten', onClick: () => aan([g], !g.actief) }, { icon: Trash2, label: 'Verwijderen', v: 'd', onClick: () => weg([g]) }]} />
                  </div></td>
                </tr>);
            })}</tbody>
          </table></div>)}
      </Card>
    </>);
}

const RolKeuze = ({ st, value, onChange }) => (
  <div className="po-rollen" role="radiogroup" aria-label="Rol">{st.rollen.map((r) => (
    <button key={r.key} type="button" role="radio" aria-checked={value === r.key} className={value === r.key ? 'aan' : ''} onClick={() => onChange(r.key)}><b>{r.label}</b><small>{r.uitleg}</small></button>))}</div>);

function Toevoegen({ k, st, close }) {
  const [bron, setBron] = useState('autotask');
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [kies, setKies] = useState([]);
  const [rol, setRol] = useState('contact');
  const [eigen, setEigen] = useState({ naam: '', email: '' });
  useEffect(() => {
    let weg = false;
    setD(null); setFout('');
    api('po.mensen', { companyId: k.id, company: k.naam, ids: k.ids, bron }, { quiet: true }).then((r) => { if (!weg) { setD(r); setFout(r.fout); } }).catch((e) => { if (!weg) { setD({ mensen: [] }); setFout(e.message); } });
    return () => { weg = true; };
  }, [bron]); // eslint-disable-line react-hooks/exhaustive-deps
  const vrij = (d?.mensen || []).filter((m) => !m.al);
  const extra = eigen.naam.trim() && /^\S+@\S+\.\S{2,}$/.test(eigen.email.trim());
  const items = [...vrij.filter((m) => kies.includes(m.email)), ...(extra ? [{ naam: eigen.naam.trim(), email: eigen.email.trim() }] : [])];
  const klaar = async (uitnodigen) => { const r = await act('po.gebruiker', { companyId: k.id, items: items.map((m) => ({ ...m, rol })) }); if (r) close({ ...r, uitnodigen }); };
  return (
    <>
      <h3>Personen toevoegen</h3>
      <label className="f">1. Kies een rol</label>
      <RolKeuze st={st} value={rol} onChange={setRol} />
      <label className="f">2. Kies de personen</label>
      <div className="po-bron"><WbKeuze value={bron === 'm365' ? 'm365' : ''} onChange={(x) => setBron(x || 'autotask')} leeg="Contactpersonen uit Autotask" label="Waar staan de personen" opties={[['m365', 'Ook medewerkers uit Microsoft 365']]} /></div>
      {fout && <Msg kind="warn">{fout}</Msg>}
      {!d ? <Loading text="Personen ophalen..." /> : <CheckList items={vrij.map((m) => ({ v: m.email, l: `${m.naam}${m.hoofd ? ' (hoofdcontact)' : ''}`, s: [m.functie, m.email].filter(Boolean).join(' · ') }))} value={kies} onChange={setKies} height={230} placeholder="Zoek op naam of e-mailadres..." />}
      {d?.mensen.some((m) => m.al) && <div className="hint">{d.mensen.filter((m) => m.al).length} {d.mensen.filter((m) => m.al).length === 1 ? 'persoon heeft' : 'personen hebben'} al toegang en staan niet in de lijst.</div>}
      <label className="f">Staat iemand er niet bij?</label>
      <div className="po-twee"><input value={eigen.naam} onChange={(e) => setEigen({ ...eigen, naam: e.target.value })} placeholder="Voor- en achternaam" aria-label="Voor- en achternaam" /><input type="email" value={eigen.email} onChange={(e) => setEigen({ ...eigen, email: e.target.value })} placeholder="E-mailadres" aria-label="E-mailadres" /></div>
      <div className="hint">Wie nog geen contactpersoon in Autotask is, maakt de app daar aan. Dat is nodig om tickets op naam te zetten.</div>
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn disabled={!items.length} onClick={() => klaar(false)}>Toevoegen</Btn><Btn v="p" icon={Send} disabled={!items.length || !st.klaar} title={st.klaar ? '' : 'Rond eerst het inrichten af'} onClick={() => klaar(true)}>Toevoegen en uitnodigen</Btn></div>
    </>);
}

function Bewerken({ k, g, st, close }) {
  const [v, setV] = useState({ naam: g.naam, email: g.email, upn: g.upn, rol: g.rol, rechten: g.rechten, actief: !!g.actief });
  const zet = (x) => setV((o) => ({ ...o, ...x }));
  const rol = (r) => zet({ rol: r, rechten: st.rollen.find((x) => x.key === r).rechten });
  const anders = v.email.trim().toLowerCase() !== g.email || v.upn.trim().toLowerCase() !== g.upn;
  const opslaan = async () => { const r = await act('po.gebruiker', { companyId: k.id, items: [{ ...g, ...v, ...(v.email.trim().toLowerCase() !== g.email ? { contact: null, at_bedrijf: null } : {}) }] }); if (r) close(r); };
  return (
    <>
      <h3>{g.naam}</h3>
      <div className="po-twee">
        <div><label className="f">Naam</label><input value={v.naam} onChange={(e) => zet({ naam: e.target.value })} /></div>
        <div><label className="f">E-mailadres</label><input type="email" value={v.email} onChange={(e) => zet({ email: e.target.value })} /></div>
      </div>
      <label className="f">Inlognaam bij Microsoft (alleen als die anders is dan het e-mailadres)</label><input value={v.upn} onChange={(e) => zet({ upn: e.target.value })} placeholder={v.email} />
      {anders && (g.ms || g.ww) ? <Msg kind="warn">Je wijzigt het adres waarmee deze persoon inlogt. Stuur daarna een nieuwe uitnodiging.</Msg> : null}
      <label className="f">Rol</label>
      <RolKeuze st={st} value={v.rol} onChange={rol} />
      <label className="f">Wat mag deze persoon?</label>
      <div className="po-rechten">{st.rechten.map((r) => {
        const uit = r.nodig && !k.onderdelen.includes(r.nodig);
        return <Check key={r.key} checked={v.rechten.includes(r.key)} onChange={(x) => zet({ rechten: st.rechten.map((y) => y.key).filter((y) => (y === r.key ? x : v.rechten.includes(y))) })}>{r.label}{uit && <small> staat uit voor deze klant</small>}</Check>;
      })}</div>
      {!v.rechten.includes('tickets_alle') && <div className="hint">Zonder 'Alle tickets van de organisatie' ziet deze persoon alleen de eigen tickets.</div>}
      <Check checked={v.actief} onChange={(x) => zet({ actief: x })}>Mag inloggen</Check>
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!v.naam.trim() || !v.email.trim()} onClick={opslaan}>Opslaan</Btn></div>
    </>);
}

function Uitnodigen({ k, gs, st, close }) {
  const [ms, toestaan] = useMs(k, !!(st.server?.microsoft && k.tid));
  const [tekst, setTekst] = useState('');
  const al = gs.filter((g) => g.ms || g.ww);
  const stuur = async (proef) => {
    const r = await act('po.uitnodigen', { ids: gs.map((g) => g.id), tekst, proef, opnieuw: al.length > 0 }, { msg: proef ? 'Proef versturen...' : 'Uitnodigingen versturen...' });
    if (!r) return;
    if (proef) toast(`De proef is onderweg naar ${r.aan}.`, 'g'); else close(r);   // per persoon komt er al een melding
  };
  return (
    <>
      <h3>{gs.length === 1 ? `${gs[0].naam} uitnodigen` : `${gs.length} personen uitnodigen`}</h3>
      {!st.klaar && <Msg kind="warn">Het portaal is nog niet helemaal ingericht. Stuur nu alleen een proef naar jezelf.</Msg>}
      {['nee', 'dicht'].includes(ms?.stand) && <Msg kind="warn">{ms.stand === 'nee' ? 'Inloggen met Microsoft is bij deze klant nog niet toegestaan. Zonder dat komen medewerkers niet verder dan een vraag van Microsoft.' : 'De klant heeft het klantenportaal zelf uitgezet of beperkt in Microsoft 365. Inloggen met Microsoft lukt dan niet.'}{ms.stand === 'nee' && <> <Btn s v="p" icon={CheckCircle2} onClick={toestaan}>Nu toestaan</Btn></>}</Msg>}
      {ms?.stand === 'ja' && <Msg kind="ok">Inloggen met Microsoft is bij deze klant toegestaan.</Msg>}
      <p className="po-uitleg">Iedereen krijgt een eigen e-mail met een persoonlijke link en een handleiding (pdf) die past bij de rol. De link werkt 14 dagen.</p>
      <div className="po-namen">{gs.map((g) => <Chip key={g.id}>{g.naam} ({g.email})</Chip>)}</div>
      {al.length > 0 && <Msg kind="warn">{al.map((g) => g.naam).join(', ')} kan nu al inloggen. Met een nieuwe uitnodiging vervalt dat en stelt die persoon het inloggen opnieuw in. Doe dit bij een nieuwe telefoon of een vergeten wachtwoord.</Msg>}
      <label className="f">Eigen inleiding (mag leeg blijven)</label>
      <textarea rows={5} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Leeg: een korte standaardtekst. De uitleg over inloggen en wat iemand kan zien staat er altijd onder." />
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn icon={BookOpen} onClick={() => act('po.handleiding', { id: gs[0].id }, { msg: 'Handleiding maken...' })}>Handleiding bekijken</Btn><Btn icon={Mail} onClick={() => stuur(true)}>Proef naar mij</Btn><Btn v="p" icon={Send} disabled={!st.klaar} onClick={() => stuur(false)}>Versturen</Btn></div>
    </>);
}

// Inloggen met Microsoft bij deze klant: wij staan het portaal daar één keer toe, zodat medewerkers de vraag van Microsoft niet krijgen
function useMs(k, aan) {
  const [ms, setMs] = useState(null);
  const haal = () => { setMs(null); api('po.ms.klant', { companyId: k.id }, { quiet: true }).then(setMs).catch((e) => setMs({ stand: 'onbekend', fout: e.message })); };
  useEffect(() => { if (aan) haal(); }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  const toestaan = async () => { const r = await act('po.ms.toestaan', { companyId: k.id }, { msg: 'Toestaan bij de klant...' }); if (r) setMs({ stand: r.stand, fout: '' }); };
  return [ms, toestaan, haal];
}

function MsKlant({ k, link }) {
  const [ms, toestaan, haal] = useMs(k, true);
  const s = ms?.stand;
  const klik = async () => { if (await ask(`Het klantenportaal wordt in Microsoft 365 van ${k.naam} toegestaan voor alle medewerkers. Het portaal ziet alleen de naam en het e-mailadres van wie inlogt. Wie in het portaal mag, bepaal je nog steeds bij Gebruikers.`, 'Toestaan')) toestaan(); };
  return (
    <Card title="Inloggen met Microsoft" icon={KeyRound} right={s === 'nee' ? <Btn s v="p" icon={CheckCircle2} onClick={klik}>Toestaan bij deze klant</Btn> : s && s !== 'ja' ? <Btn s icon={RefreshCw} onClick={haal}>Opnieuw controleren</Btn> : null}>
      {!s ? <Loading text="Kijken of het bij deze klant mag..." />
        : s === 'ja' ? <Msg kind="ok">Toegestaan. Medewerkers die toegang hebben, kunnen direct inloggen met hun eigen Microsoft-account.</Msg>
          : s === 'bezig' ? <Msg kind="info">Aangezet. Microsoft verwerkt dit nog; controleer het over een paar minuten opnieuw.</Msg>
            : s === 'dicht' ? <Msg kind="warn">De klant heeft het klantenportaal zelf uitgezet of beperkt in Microsoft 365. Overleg dit eerst met de klant.</Msg>
              : s === 'nee' ? <p className="po-uitleg">Nog niet toegestaan. Medewerkers krijgen nu een vraag van Microsoft die ze meestal niet zelf mogen goedkeuren. Sta het hier één keer toe, dan zien ze die vraag niet.</p>
                : <Msg kind="warn">{ms.fout || 'Dit is nu niet te controleren.'}</Msg>}
      {['nee', 'onbekend'].includes(s) && <p className="po-uitleg">Lukt het niet via de app? <button type="button" className="linkknop" onClick={link}>Kopieer de link</button> en laat een beheerder van de klant die één keer openen.</p>}
    </Card>);
}

// ---------------------------------------------------------------- wat de klant ziet
function Zien({ k, st, laad, volg, naar }) {
  const [o, setO] = useState(null);
  const [fout, setFout] = useState('');
  const [v, setV] = useState(k.nieuw ? null : { actief: !!k.actief, onderdelen: k.onderdelen, ids: k.ids, opties: { werk: true, notities: 'klant', taken: 'alles', ...k.opties } });
  const haal = () => { setFout(''); api('po.klant.opties', { companyId: k.id, company: k.naam }, { quiet: true }).then((r) => {
    setO(r);
    setV((x) => x || { actief: true, onderdelen: st.onderdelen.map((y) => y.key).filter((y) => r.geldt[y]), ids: r.kidsAan ? r.kids.map((y) => y.id) : [], opties: { werk: true, uren: false, meldingen: false, notities: 'klant', taken: 'alles', vanaf: `${new Date().getFullYear()}-01-01`, aanspreek: '' } });
  }).catch((e) => setFout(e.message)); };
  useEffect(haal, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!v) return fout ? <><Msg kind="warn">{fout}</Msg><Btn icon={RefreshCw} onClick={haal}>Opnieuw proberen</Btn></> : <Loading text="Kijken wat bij deze klant past..." />;
  const opt = (x) => setV({ ...v, opties: { ...v.opties, ...x } });
  const bewaar = async () => {
    if (!await act('po.klant', { companyId: k.id, company: k.naam, ...v })) return;
    await laad(); volg();
    if (k.nieuw) { toast('Het portaal staat klaar. Voeg nu personen toe.', 'g'); naar('mensen'); }
  };
  const link = async () => { const r = await act('po.toestemming', { companyId: k.id }); if (r) kopieer(r.link, 'Link'); };
  return (
    <>
      {fout && <Msg kind="warn">De app kan nu niet nagaan wat bij deze klant past: {fout}</Msg>}
      <Card title="Onderdelen" icon={Eye}>
        <p className="po-uitleg">Eigen tickets ziet iedereen altijd. Kies wat deze klant nog meer ziet. Per persoon kun je daarna beperken wie wat mag zien.</p>
        <div className="po-onderdelen">{st.onderdelen.map((x) => {
          const on = v.onderdelen.includes(x.key);
          const g = o?.geldt[x.key];
          return (
            <div key={x.key} className={on ? 'aan' : ''}>
              <Check checked={on} onChange={(y) => setV({ ...v, onderdelen: st.onderdelen.map((z) => z.key).filter((z) => (z === x.key ? y : v.onderdelen.includes(z))) })}><b>{x.label}</b></Check>
              <small>{x.uitleg}</small>{g === false && <small className="po-let">Niet gevonden bij deze klant</small>}
            </div>);
        })}</div>
        {o && !o.m365 && <Msg>Deze klant is niet gekoppeld aan Microsoft 365. Inloggen gaat dan met een wachtwoord en een code, en bij een nieuwe medewerker zijn er geen keuzelijsten.</Msg>}
      </Card>
      <Card title="Tickets en projecten" icon={Settings}>
        <div className="po-twee">
          <div><label className="f">Afgesloten tickets tonen vanaf</label><input type="date" value={v.opties.vanaf || ''} onChange={(e) => opt({ vanaf: e.target.value })} /><div className="hint">Open tickets staan er altijd in.</div></div>
          <div><label className="f">Vast aanspreekpunt</label><input list="po-mensen" value={v.opties.aanspreek || ''} onChange={(e) => opt({ aanspreek: e.target.value })} placeholder="Mag leeg blijven" /><datalist id="po-mensen">{(o?.mensen || []).map((m) => <option key={m} value={m} />)}</datalist></div>
          <div><label className="f">Notities op een ticket</label><select value={v.opties.notities} onChange={(e) => opt({ notities: e.target.value })}><option value="klant">Alleen berichten van en aan de klant</option><option value="alles">Ook andere notities die niet intern zijn</option></select>
            {v.opties.notities === 'alles' && <div className="hint po-let">Let op: collega's schrijven notities vaak voor elkaar. Kijk eerst mee voordat je dit aan laat staan.</div>}</div>
          <div><label className="f">Taken van een project</label><select value={v.opties.taken} onChange={(e) => opt({ taken: e.target.value })}><option value="alles">Alle taken</option><option value="gemarkeerd">Alleen taken die in Autotask zichtbaar zijn voor de klant</option><option value="fasen">Alleen de fasen</option></select></div>
        </div>
        <Check checked={v.opties.werk !== false} onChange={(x) => opt({ werk: x })}>Toon wat er is gedaan (de omschrijving bij geboekte tijd, zonder interne notities)</Check>
        <Check checked={!!v.opties.uren} onChange={(x) => opt({ uren: x })}>Toon ook hoeveel tijd dat heeft gekost</Check>
        <Check checked={!!v.opties.meldingen} onChange={(x) => opt({ meldingen: x })}>Toon ook automatische meldingen van de bewaking</Check>
        {o?.kids.length > 0 && <><label className="f">Hoort erbij</label>{o.kids.map((x) => <Check key={x.id} checked={v.ids.includes(x.id)} onChange={(y) => setV({ ...v, ids: y ? [...v.ids, x.id] : v.ids.filter((z) => z !== x.id) })}>{x.name}</Check>)}</>}
      </Card>
      {!k.nieuw && st.server?.microsoft && o?.m365 && <MsKlant k={k} link={link} />}
      <div className="po-bewaar">{!k.nieuw && <Check checked={v.actief} onChange={(x) => setV({ ...v, actief: x })}>Portaal staat aan voor deze klant</Check>}<Btn v="p" icon={CheckCircle2} onClick={bewaar}>{k.nieuw ? 'Portaal aanzetten' : 'Opslaan'}</Btn></div>
    </>);
}

// ---------------------------------------------------------------- documenten, beoordelingen, logboek
function Documenten({ k }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const laad = () => api('po.bestanden', { companyId: k.id }, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const rapport = async () => { if (await openModal((close) => <Rapport k={k} d={d} close={close} />, { wide: true })) laad(); };
  const document = async () => { if (await openModal((close) => <Document k={k} close={close} />)) laad(); };
  const weg = async (x) => { if (await ask(`${x.titel} uit het portaal halen?`, 'Weghalen', true) && await act('po.bestand.weg', { id: x.id })) laad(); };
  const S = { rapport: 'Rapport', handleiding: 'Handleiding', overig: 'Document' };
  if (!d) return fout ? <><Msg kind="warn">{fout}</Msg><Btn icon={RefreshCw} onClick={laad}>Opnieuw proberen</Btn></> : <Loading text="Documenten ophalen..." />;
  return (
    <Card title="Documenten in het portaal" icon={FileText} right={<div className="btns" style={{ margin: 0 }}><Btn s icon={Upload} onClick={document}>Pdf toevoegen</Btn><Btn s v="p" icon={FileText} onClick={rapport}>Klantrapport plaatsen</Btn></div>}>
      {!k.onderdelen.includes('documenten') && <Msg kind="warn">Het onderdeel Documenten staat uit voor deze klant. De klant ziet deze lijst nu niet.</Msg>}
      {!d.bestanden.length ? <Leeg klein icon={FileText} titel="Nog geen documenten" uitleg="Zet hier een klantrapport of een handleiding neer. De klant krijgt daar geen bericht van." /> : (
        <div className="tbl"><table><thead><tr><th>Titel</th><th>Soort</th><th>Wie ziet het</th><th>Geplaatst</th><th /></tr></thead>
          <tbody>{d.bestanden.map((x) => <tr key={x.id}><td><b>{x.titel}</b><small>{Math.max(0.1, x.grootte / 1e6).toLocaleString('nl-NL', { maximumFractionDigits: 1 })} MB</small></td><td>{S[x.soort]}</td><td>{x.recht === 'contract' ? 'Wie contract en uren mag zien' : 'Wie documenten mag zien'}</td><td>{dag(x.tijd)}</td><td><Btn s icon={Trash2} onClick={() => weg(x)}>Weghalen</Btn></td></tr>)}</tbody></table></div>)}
    </Card>);
}

function Rapport({ k, d, close }) {
  const [period, setPeriod] = useState(d.periodes[1]?.key || d.periodes[0]?.key || '');
  const [parts, setParts] = useState(d.delen.map((x) => x.key).filter((x) => x !== 'blokuren'));
  const plaats = async () => {
    const r = await act('po.rapport', { companyId: k.id, company: k.naam, period, parts }, { msg: 'Rapport maken en plaatsen...' });
    if (r) { if (r.overgeslagen.length) toast(`Geplaatst. Zonder gegevens en dus weggelaten: ${r.overgeslagen.join(', ')}.`); close(true); }
  };
  return (
    <>
      <h3>Klantrapport plaatsen</h3>
      <p className="po-uitleg">Dit is hetzelfde rapport als bij Management. Plaats je dezelfde periode nog eens, dan vervangt het nieuwe rapport het oude.</p>
      <label className="f">Periode</label><select value={period} onChange={(e) => setPeriod(e.target.value)}>{d.periodes.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}</select>
      <label className="f">Wat staat erin</label>
      <div className="po-rechten">{d.delen.map((x) => <Check key={x.key} checked={parts.includes(x.key)} onChange={(y) => setParts(d.delen.map((z) => z.key).filter((z) => (z === x.key ? y : parts.includes(z))))}>{x.label}</Check>)}</div>
      {parts.includes('blokuren') && <div className="hint">Met blokuren erin zien alleen personen met recht op contract en uren dit rapport.</div>}
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={FileText} disabled={!period || !parts.length} onClick={plaats}>Maken en plaatsen</Btn></div>
    </>);
}

function Document({ k, close }) {
  const [v, setV] = useState({ titel: '', soort: 'handleiding', contract: false });
  const [f, setF] = useState(null);
  const plaats = async () => {
    const data = await lees(f).catch(() => null);
    if (data == null) { toast('Het bestand is niet te lezen.', 'e'); return; }
    if (await act('po.bestand', { companyId: k.id, ...v, naam: f.name, data })) close(true);
  };
  return (
    <>
      <h3>Pdf toevoegen</h3>
      <label className="f">Bestand</label><input type="file" accept="application/pdf,.pdf" onChange={(e) => { const x = e.target.files[0] || null; setF(x); if (x && !v.titel) setV({ ...v, titel: x.name.replace(/\.pdf$/i, '') }); }} />
      <label className="f">Titel voor de klant</label><input value={v.titel} onChange={(e) => setV({ ...v, titel: e.target.value })} />
      <label className="f">Soort</label><select value={v.soort} onChange={(e) => setV({ ...v, soort: e.target.value })}><option value="handleiding">Handleiding</option><option value="overig">Ander document</option></select>
      <Check checked={v.contract} onChange={(x) => setV({ ...v, contract: x })}>Alleen voor wie contract en uren mag zien</Check>
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={Upload} disabled={!f || !v.titel.trim()} onClick={plaats}>Toevoegen</Btn></div>
    </>);
}

function Oordeel({ k }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('po.beoordelingen', { companyId: k.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Beoordelingen ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const gem = d.lijst.length ? d.lijst.reduce((a, x) => a + x.cijfer, 0) / d.lijst.length : 0;
  return (
    <Card title="Beoordelingen van tickets" icon={Star} right={gem ? <b>Gemiddeld {gem.toLocaleString('nl-NL', { maximumFractionDigits: 1 })} van 5</b> : null}>
      {!d.lijst.length ? <Leeg klein icon={Star} titel="Nog geen beoordelingen" uitleg="Bij een opgelost ticket kan de klant aangeven hoe tevreden die is. Je ziet het hier en bij Klanttevredenheid." /> : (
        <div className="tbl"><table><thead><tr><th>Cijfer</th><th>Ticket</th><th>Toelichting</th><th>Van</th><th>Wanneer</th></tr></thead>
          <tbody>{d.lijst.map((x) => <tr key={`${x.ticket}-${x.door}`}><td><b className={x.cijfer <= 2 ? 'po-rood' : ''}>{x.cijfer} van 5</b></td><td><button type="button" className="linkknop" onClick={() => openTicket(x.ticket)}>{x.nummer}</button></td><td>{x.tekst || <span className="po-mu">geen</span>}</td><td>{x.door}</td><td>{x.at ? new Date(x.at).toLocaleDateString('nl-NL') : ''}</td></tr>)}</tbody></table></div>)}
    </Card>);
}

function Logboek({ k }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('po.logboek', { companyId: k.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Logboek ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  return (
    <Card title="Wat is er gebeurd" icon={History}>
      {!d.regels.length ? <Leeg klein icon={History} titel="Nog niets gebeurd" /> : (
        <div className="tbl po-log"><table className="vastkop"><thead><tr><th>Wanneer</th><th>Wie</th><th>Wat</th><th>Vanaf</th></tr></thead>
          <tbody>{d.regels.map((x, i) => <tr key={i}><td>{moment(x.tijd)}</td><td>{x.naam}</td><td>{x.actie}{x.detail && <small>{x.detail}</small>}</td><td>{x.ip}</td></tr>)}</tbody></table></div>)}
    </Card>);
}

// ================================================================ mededelingen
function Berichten({ d, laad }) {
  const naam = Object.fromEntries(d.bedrijven.map((k) => [k.id, k.naam]));
  const nu = Date.now() / 1000;
  const nieuw = async () => { if (await openModal((close) => <Bericht d={d} close={close} />, { wide: true })) laad(); };
  const weg = async (x) => { if (await ask(`${x.titel} weghalen?`, 'Weghalen', true) && await act('po.bericht.weg', { id: x.id })) laad(); };
  return (
    <Card title="Mededelingen" icon={Megaphone} right={<Btn s v="p" icon={Plus} onClick={nieuw}>Nieuwe mededeling</Btn>}>
      <p className="po-uitleg">Een mededeling staat bovenaan het overzicht in het portaal. Er gaat geen e-mail uit.</p>
      {!d.berichten.length ? <Leeg klein icon={Megaphone} titel="Geen mededelingen" uitleg="Handig bij een storing of gepland onderhoud: klanten zien dan dat je ermee bezig bent." /> : (
        <div className="tbl"><table><thead><tr><th>Mededeling</th><th>Voor</th><th>Zichtbaar</th><th /></tr></thead>
          <tbody>{d.berichten.map((x) => <tr key={x.id}><td><StatusPill k={BERICHT[x.soort][0]}>{BERICHT[x.soort][1]}</StatusPill> <b>{x.titel}</b><small>{x.tekst}</small></td><td>{x.bedrijf === -1 ? 'Alle klanten' : naam[x.bedrijf] || 'Onbekend'}</td>
            <td>{x.tot < nu ? <span className="po-mu">Verlopen op {moment(x.tot)}</span> : x.van > nu ? `Vanaf ${moment(x.van)}` : `Tot ${moment(x.tot)}`}</td><td><Btn s icon={Trash2} onClick={() => weg(x)}>Weghalen</Btn></td></tr>)}</tbody></table></div>)}
    </Card>);
}

function Bericht({ d, close }) {
  const [v, setV] = useState(() => ({ companyId: '', soort: 'onderhoud', titel: '', tekst: '', van: invoerTijd(new Date()), tot: invoerTijd(new Date(Date.now() + 86400000)) }));
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const plaats = async () => { if (await act('po.bericht', { ...v, companyId: v.companyId ? Number(v.companyId) : null })) close(true); };
  return (
    <>
      <h3>Nieuwe mededeling</h3>
      <div className="po-twee">
        <div><label className="f">Voor wie</label><select value={v.companyId} onChange={z('companyId')}><option value="">Alle klanten</option>{d.bedrijven.map((k) => <option key={k.id} value={k.id}>{k.naam}</option>)}</select></div>
        <div><label className="f">Soort</label><select value={v.soort} onChange={z('soort')}>{Object.entries(BERICHT).map(([k, [, l]]) => <option key={k} value={k}>{l}</option>)}</select></div>
      </div>
      <label className="f">Titel</label><input value={v.titel} maxLength={160} onChange={z('titel')} />
      <label className="f">Tekst</label><textarea rows={4} value={v.tekst} onChange={z('tekst')} placeholder="Wat is er aan de hand en wat merkt de klant ervan?" />
      <div className="po-twee"><div><label className="f">Zichtbaar vanaf</label><input type="datetime-local" value={v.van} onChange={z('van')} /></div><div><label className="f">Zichtbaar tot</label><input type="datetime-local" value={v.tot} onChange={z('tot')} /></div></div>
      <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={Megaphone} disabled={!v.titel.trim() || !v.tot} onClick={plaats}>Plaatsen</Btn></div>
    </>);
}

// ================================================================ inrichten (directie en app-beheerder)
function Inrichten({ st, laad, laadStand }) {
  const eerst = st.stappen.find((x) => !x.ok)?.key || '';
  const [open, setOpen] = useState(eerst);
  useEffect(() => { setOpen(eerst); }, [eerst]);
  const gekoppeld = st.stappen[0].ok;
  const INHOUD = { koppel: Koppel, adres: Adres, autotask: Sleutel, woorden: Woorden, microsoft: Microsoft };
  return (
    <>
      {st.fout && <Msg kind="warn">{st.fout}</Msg>}
      {st.klaar && <Msg kind="ok">Het portaal is ingericht. {st.server?.microsoft ? '' : 'Inloggen met Microsoft staat nog uit; klanten kiezen zolang een eigen wachtwoord.'}</Msg>}
      <div className="po-stappen">{st.stappen.map((x, i) => {
        const Deel = INHOUD[x.key];
        const aan = open === x.key;
        const dicht = i > 0 && !gekoppeld;
        return (
          <section key={x.key} className={`po-stap${x.ok ? ' ok' : ''}${aan ? ' open' : ''}`}>
            <button type="button" className="po-stap-kop" aria-expanded={aan} disabled={dicht} onClick={() => setOpen(aan ? '' : x.key)}>
              <i>{x.ok ? <CheckCircle2 size={18} /> : i + 1}</i><span><b>{x.titel}</b><small>{x.uitleg}</small></span>{x.ok ? <Chip k="g">klaar</Chip> : x.key === 'microsoft' ? <Chip>mag later</Chip> : null}</button>
            {aan && !dicht && <div className="po-stap-in"><Deel st={st} ok={x.ok} laad={laad} laadStand={laadStand} /></div>}
          </section>);
      })}</div>
      {gekoppeld && <Doorgeef st={st} laad={laad} />}
    </>);
}

function Koppel({ ok, laad }) {
  return ok ? <p className="po-uitleg">De app en het portaal zijn gekoppeld.</p>
    : <Btn v="p" icon={KeyRound} onClick={async () => { if (await act('po.koppelen', {}, { msg: 'Koppelen...' })) laad(); }}>Nu koppelen</Btn>;
}

function Adres({ st, laad }) {
  const [v, setV] = useState({ adres: st.inst?.adres || '', contact: { tel: '', mail: '', uren: '', spoed: '', ...st.inst?.contact } });
  const con = (k) => (e) => setV({ ...v, contact: { ...v.contact, [k]: e.target.value } });
  return (
    <>
      <label className="f">Webadres van het portaal</label><input value={v.adres} onChange={(e) => setV({ ...v, adres: e.target.value })} placeholder="klantportaal.voorbeeld.nl" />
      <div className="hint">Dit adres staat in elke uitnodiging. Verander het alleen als het nieuwe adres al werkt.</div>
      <div className="po-twee">
        <div><label className="f">Telefoonnummer servicedesk</label><input value={v.contact.tel} onChange={con('tel')} /></div>
        <div><label className="f">E-mailadres servicedesk</label><input type="email" value={v.contact.mail} onChange={con('mail')} /></div>
      </div>
      <label className="f">Wanneer bereikbaar</label><input value={v.contact.uren} onChange={con('uren')} />
      <label className="f">Wat doet de klant bij spoed</label><textarea rows={2} value={v.contact.spoed} onChange={con('spoed')} />
      <div className="btns"><Btn v="p" disabled={!v.adres.trim()} onClick={async () => { if (await act('po.inrichten', v)) laad(); }}>Opslaan</Btn></div>
    </>);
}

function Sleutel({ ok, st, laad }) {
  const [v, setV] = useState({ user: '', secret: '', code: '' });
  const [proef, setProef] = useState(null);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const test = async () => { const r = await act('po.proef', {}, { msg: 'Het portaal leest een proef uit Autotask...' }); if (r) setProef(r.delen); };
  return (
    <>
      <ol className="po-lijst"><li>Maak in Autotask een eigen API-gebruiker voor het portaal (Admin, Resources/Users, New API User).</li><li>Laat die gebruiker lezen, tickets en notities maken, en werken namens een contactpersoon. Verwijderen is niet nodig.</li><li>Vul hieronder de gegevens in. Ze gaan versleuteld naar het portaal en zijn daarna niet meer te bekijken.</li></ol>
      {ok && <Msg kind="ok">Er is een sleutel ingesteld. Vul alleen iets in als je die wilt vervangen.</Msg>}
      <div className="po-twee">
        <div><label className="f">Gebruikersnaam (key)</label><input value={v.user} autoComplete="off" onChange={z('user')} /></div>
        <div><label className="f">Geheim (secret)</label><input type="password" autoComplete="new-password" value={v.secret} onChange={z('secret')} /></div>
      </div>
      <label className="f">Integratiecode (tracking identifier)</label><input type="password" autoComplete="new-password" value={v.code} onChange={z('code')} />
      <div className="btns"><Btn v="p" disabled={!v.user.trim() || !v.secret || !v.code} onClick={async () => { if (await act('po.inrichten', { autotask: v }, { msg: 'Sleutel controleren...' })) { setV({ user: '', secret: '', code: '' }); await laad(); test(); } }}>Controleren en opslaan</Btn>{ok && <Btn icon={CheckCircle2} onClick={test}>Proef doen</Btn>}{st.inst?.getest && <span className="hint">Laatste geslaagde proef: {moment(new Date(st.inst.getest) / 1000)}</span>}</div>
      {proef && <div className="po-proef">{proef.map((x) => <StatusPill key={x.n} k={x.ok ? 'g' : 'r'} title={x.fout}>{x.n}{x.ok ? '' : ': niet gelukt'}</StatusPill>)}{proef.some((x) => !x.ok) && <Msg kind="warn">Het portaal mag niet alles lezen. Geef de API-gebruiker in Autotask de rechten die ontbreken. Melding: {proef.find((x) => !x.ok).fout}</Msg>}</div>}
    </>);
}

const NIEUW = [['status', 'Status van een nieuw ticket', 'status'], ['status_reactie', 'Status als de klant reageert', 'status'], ['queue', 'Wachtrij', 'queue'], ['bron', 'Bron', 'bron'], ['haast_hoog', 'Prioriteit bij Dringend', 'prioriteit'], ['haast_normaal', 'Prioriteit bij Normaal', 'prioriteit'],
  ['haast_laag', 'Prioriteit bij Kan wachten', 'prioriteit'], ['soort_storing', 'Soort bij Er werkt iets niet', 'soort'], ['soort_vraag', 'Soort bij Ik heb een vraag', 'soort'], ['soort_wijziging', 'Soort bij Ik wil iets aanpassen', 'soort'], ['notitie', 'Soort notitie bij een reactie', 'notitie']];

function Woorden({ st, laad }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const haal = () => { setFout(''); api('po.woorden', {}, { quiet: true }).then(setD).catch((e) => setFout(e.message)); };
  useEffect(haal, []);
  if (!d) return fout ? <><Msg kind="warn">{fout}</Msg><Btn icon={RefreshCw} onClick={haal}>Opnieuw proberen</Btn></> : <Loading text="Statussen uit Autotask ophalen..." />;
  const zet = (k, id, groep) => setD({ ...d, [k]: d[k].map((x) => (x.id === id ? { ...x, groep } : x)) });
  const kaart = (k) => Object.fromEntries(d[k].map((x) => [x.id, x.groep]));
  const Tabel = (k, groepen, titel) => (
    <div><h4>{titel}</h4><div className="po-woorden">{d[k].map((x) => <label key={x.id}><span>{x.label}</span><select value={x.groep} onChange={(e) => zet(k, x.id, e.target.value)}>{groepen.map((g) => <option key={g.key} value={g.key}>{g.label}</option>)}</select></label>)}</div></div>);
  return (
    <>
      <p className="po-uitleg">Links staat de status in Autotask, rechts wat de klant ziet. De klant ziet nooit de naam van de status zelf.</p>
      <div className="po-twee boven">{Tabel('status', d.groepen, 'Tickets')}{Tabel('project', d.projectgroepen, 'Projecten')}</div>
      <h4>Tickets die de klant aanmaakt</h4>
      <div className="po-twee">{NIEUW.map(([k, l, lijst]) => <div key={k}><label className="f">{l}</label><select value={d.nieuw[k] || ''} onChange={(e) => setD({ ...d, nieuw: { ...d.nieuw, [k]: e.target.value } })}><option value="">Automatisch</option>{d.keuzes[lijst].map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}</select></div>)}</div>
      <div className="btns"><Btn v="p" onClick={async () => { if (await act('po.inrichten', { status: kaart('status'), project: kaart('project'), nieuw: d.nieuw })) laad(); }}>Nagekeken en opslaan</Btn>{st.inst?.nagekeken && <span className="hint">Laatst nagekeken: {moment(new Date(st.inst.nagekeken) / 1000)}</span>}</div>
    </>);
}

function Microsoft({ st, ok, laadStand, laad }) {
  const j = st.job;
  useEffect(() => {
    if (!j?.busy) return undefined;
    const t = setInterval(() => laadStand().catch(() => {}), 1500);
    return () => clearInterval(t);
  }, [j?.busy]); // eslint-disable-line react-hooks/exhaustive-deps
  const start = async () => { if (await act('po.ms.start')) laad(); };
  return (
    <>
      <p className="po-uitleg">De app maakt één keer een registratie in de Microsoft-omgeving van Justdata. Je logt daarvoor in als algemene beheerder. Het portaal krijgt alleen de naam en het e-mailadres van wie inlogt, en geen toegang tot gegevens van klanten.</p>
      {j?.steps?.length > 0 && <ul className="po-lijst">{j.steps.map((x, i) => <li key={i}>{typeof x === 'string' ? x : x.text}</li>)}</ul>}
      {j?.error && <Msg kind="warn">{j.error}</Msg>}
      <div className="btns"><Btn v={ok ? '' : 'p'} icon={KeyRound} disabled={j?.busy} onClick={start}>{j?.busy ? 'Bezig, kijk in de browser...' : ok ? 'Opnieuw instellen (bij een nieuw adres)' : 'Inloggen met Microsoft aanzetten'}</Btn></div>
    </>);
}

function Doorgeef({ st, laad }) {
  const aan = st.server?.doorgeef;
  const zet = async () => {
    if (aan ? !await ask('Het portaal is dan ook weer rechtstreeks op de server te openen.', 'Uitzetten', true) : !await ask('Het portaal is daarna alleen nog te openen via je eigen adres. De sleutel komt op het klembord; plak die direct bij het doorgeefluik. Werkt het doorgeefluik nog niet, dan is het portaal tot die tijd dicht voor klanten.', 'Aanzetten')) return;
    if (await act('po.doorgeef', { aan: !aan })) laad();
  };
  return (
    <Card title="Eigen adres via een doorgeefluik" icon={ShieldCheck} right={<Btn s onClick={zet}>{aan ? 'Uitzetten' : 'Aanzetten'}</Btn>}>
      <p className="po-uitleg">{aan ? 'Aan: het portaal neemt alleen bezoek aan via het eigen adres.' : 'Alleen nodig als het eigen adres via Cloudflare naar de server gaat. Heeft het portaal een eigen site op de server, dan laat je dit uit.'}</p>
    </Card>);
}
