// Afronden van een nieuwe medewerker of uit dienst (v2.153):
// - UitlegVoorstel: welkomstmail met handleidingen, al voorgesteld op wat er gedaan is (computer altijd, Office bij een licentie,
//   server/VPN bij een serveraccount, MyGlue bij klanten met de wachtwoordmanager).
// - MyGlueStap: alleen bij klanten met de wachtwoordmanager: medewerker in de juiste afdelingen (groepen) zetten en uitnodigen,
//   of bij uit dienst uit de groepen halen en het MyGlue-account verwijderen. Het account zelf kan niet via de IT Glue-API.
import { useEffect, useState } from 'react';
import { CheckCircle2, Copy, KeyRound, Megaphone } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Check } from './ui.jsx';

const GROEPEN = [
  { k: 'computer', l: 'Computer en account', uitleg: 'eerste aanmelding, wachtwoord, tweede stap (MFA), Windows Hello, hulp vragen', p: ['w:welkom', 'w:wachtwoord', 'u:mfa', 'u:hello', 'w:hulp'] },
  { k: 'office', l: 'Office: Outlook, Teams en OneDrive', uitleg: 'e-mail en handtekening, chatten en vergaderen, bestanden opslaan', p: ['w:outlook', 'w:teams', 'w:onedrive'] },
  { k: 'server', l: 'Server en thuiswerken', uitleg: 'aanmelden op de server en thuis via de VPN', p: ['w:server', 'w:vpn'] },
  { k: 'myglue', l: 'Wachtwoordmanager (MyGlue)', uitleg: 'account aanmaken via de uitnodiging, extensie en app', p: ['myglue'] },
];

// Klant met een beheerde e-mailhandtekening: welke gegevens van een nieuwe medewerker erin komen, en wat er op het ticket al is ingevuld
export const HT_VELD = { functie: ['title', 'functie'], afdeling: ['dept', 'afdeling'], mobiel: ['mobile', '06-nummer'], vast: ['phone', 'vast nummer'], werkdagen: ['days', 'werkdagen'] };
export function useHandtekening({ tid, companyId, company, ticketId }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    let weg = false;
    if (tid || companyId != null || company) api('lijst.handtekening', { tid, companyId, company, ticketId }, { quiet: true }).then((r) => { if (!weg) setD(r); }).catch(() => {});
    return () => { weg = true; };
  }, [tid, companyId, company, ticketId]);
  return d;
}
/** Namen van de gegevens voor de handtekening die nog leeg zijn. */
export const htMist = (ht, v) => (ht?.velden || []).filter((k) => HT_VELD[k] && !(v[HT_VELD[k][0]] || '').trim()).map((k) => HT_VELD[k][1]);
/** Wat er al in de aanvraag op het ticket staat, voor de velden die hier nog leeg zijn. */
export const htVul = (d, v) => {
  const wie = `${v.given || ''} ${v.sur || ''}`.trim().toLowerCase();
  const a = (d?.aanvragen || []).find((x) => x.medewerker.toLowerCase() === wie) || (!wie && d?.aanvragen?.length === 1 ? d.aanvragen[0] : null);
  return a ? Object.fromEntries(['title', 'dept', 'mobile', 'phone', 'days'].filter((k) => a[k] && !(v[k] || '').trim()).map((k) => [k, a[k]])) : {};
};
export function HtMelding({ d, v }) {
  const mist = htMist(d?.ht, v);
  if (!d?.ht) return d?.melding ? <Msg kind="warn">{d.melding}</Msg> : null;
  return <Msg kind={mist.length ? 'warn' : 'ok'}><b>Deze klant heeft een beheerde e-mailhandtekening.</b> {mist.length ? `Vul ook in: ${mist.join(', ')}. Anders staat dat straks niet in de handtekening.` : 'Alle gegevens daarvoor zijn ingevuld.'}</Msg>;
}

export function useMyGlue({ tid, company, email }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    let weg = false;
    api('wm.medewerker.opties', { tid: tid || '', company: company || '', email: email || '' }, { quiet: true }).then((r) => { if (!weg) setD(r || { myglue: false }); }).catch(() => !weg && setD({ myglue: false }));
    return () => { weg = true; };
  }, [tid, company, email]);
  return d;
}

// klant: {tid?, companyId?, company?} zoals aankondigen() hem verwacht; ticket: {id, number}
export function UitlegVoorstel({ klant = {}, naam, email, office = true, server = false, myglue = false, ticket }) {
  const [aan, setAan] = useState(() => ({ computer: true, office: !!office, server: !!server, myglue: !!myglue }));
  const [mail, setMail] = useState(email || '');
  const [klaar, setKlaar] = useState(false);
  useEffect(() => setAan((x) => ({ ...x, myglue: !!myglue })), [myglue]);
  useEffect(() => { if (email) setMail(email); }, [email]);
  const zichtbaar = GROEPEN.filter((g) => g.k !== 'myglue' || myglue);
  const products = zichtbaar.filter((g) => aan[g.k]).flatMap((g) => g.p);
  const open = async () => {
    const m = await import('./Aankondigen.jsx');
    const r = await m.aankondigen({ products, klant, aan: mail.trim() ? [mail.trim()] : [], ticket });
    if (r) setKlaar(true);
  };
  return (
    <div className="card" style={{ padding: 12, marginTop: 12 }}>
      <b style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Megaphone size={16} /> Ter afronding: uitleg aan {naam || 'de nieuwe medewerker'}</b>
      {klaar ? <Msg kind="ok">Uitleg verstuurd of ingepland{ticket ? '; dat staat ook als notitie in het ticket' : ''}.</Msg> : <>
        <div className="hint" style={{ margin: '2px 0 8px' }}>Eén welkomstmail met per onderwerp een korte uitleg en een handleiding stap voor stap (PDF). Voorgesteld op wat je net hebt ingericht; je kunt hem ook inplannen op de eerste werkdag.</div>
        {zichtbaar.map((g) => <Check key={g.k} checked={!!aan[g.k]} onChange={(v) => setAan((x) => ({ ...x, [g.k]: v }))}
          ><span><b>{g.l}</b> <span className="hint" style={{ margin: 0 }}>· {g.uitleg}</span></span></Check>)}
        <div className="btns" style={{ margin: '8px 0 0' }}>
          <input type="text" value={mail} onChange={(e) => setMail(e.target.value)} placeholder="E-mailadres van de nieuwe medewerker" style={{ flex: 1, minWidth: 240 }} />
          <Btn s v="p" icon={Megaphone} disabled={!products.length} onClick={open}>Uitleg bekijken en versturen</Btn>
        </div></>}
    </div>);
}

function Instructie({ step }) {
  if (!step) return null;
  const tekst = step.fields.map(([a, b]) => `${a}: ${b}`).join('\n');
  return <div className="card" style={{ padding: 8, marginTop: 6, background: 'var(--bg2, #f6f8fa)' }}>
    <div><b>In IT Glue:</b> {step.where}</div>
    <table className="prb-tabel"><tbody>{step.fields.map(([a, b]) => <tr key={a}><td style={{ whiteSpace: 'nowrap' }}><small>{a}</small></td><td><small style={{ userSelect: 'text' }}>{b}</small></td></tr>)}</tbody></table>
    <Btn s icon={Copy} onClick={() => navigator.clipboard.writeText(tekst).then(() => toast('Gekopieerd.', 'g'), () => toast('Kopiëren is niet gelukt.', 'e'))}>Kopiëren</Btn>
  </div>;
}

// soort: 'nieuw' | 'uit'; mg = uitkomst van useMyGlue
export function MyGlueStap({ mg, soort = 'nieuw', email, naam, ticketId }) {
  const [afd, setAfd] = useState([]);
  const [res, setRes] = useState(null);
  const [handKlaar, setHandKlaar] = useState(false);
  useEffect(() => { if (mg?.in?.afdelingen) setAfd(mg.in.afdelingen); }, [mg]);
  if (!mg?.myglue) return null;
  const doen = async () => {
    const r = await act('wm.medewerker', { orgId: mg.orgId, email, naam, afdelingen: afd, soort, ticketId: ticketId || null },
      { msg: soort === 'nieuw' ? 'Medewerker in MyGlue zetten...' : 'Medewerker uit MyGlue halen...' });
    if (r) setRes(r);
  };
  const klaarHand = async () => {
    if (ticketId) await act('wm.medewerker.klaar', { ticketId, email }, { quiet: true });
    setHandKlaar(true);
  };
  return (
    <div className="card" style={{ padding: 12, marginTop: 12 }}>
      <b style={{ display: 'flex', gap: 6, alignItems: 'center' }}><KeyRound size={16} /> Wachtwoordmanager (MyGlue) van {mg.name}</b>
      {!res ? <>
        <div className="hint" style={{ margin: '2px 0 8px' }}>{soort === 'nieuw'
          ? `Deze klant werkt met MyGlue. Kies de afdelingen van ${naam || 'de medewerker'}: die krijgt dan de map 'Algemeen' en de afgeschermde mappen van die afdelingen.`
          : `Deze klant werkt met MyGlue. ${naam || 'De medewerker'} gaat uit alle groepen (geen toegang meer tot de mappen) en het MyGlue-account moet weg.`}</div>
        {soort === 'nieuw' && (mg.afdelingen.length ? mg.afdelingen.map((a) => <Check key={a} checked={afd.includes(a)} onChange={(v) => setAfd((x) => (v ? [...x, a] : x.filter((y) => y !== a)))}>{a}</Check>)
          : <div className="hint" style={{ margin: 0 }}>Er zijn geen afgeschermde afdelingsmappen: de medewerker krijgt de map 'Algemeen'.</div>)}
        <div className="btns" style={{ margin: '8px 0 0' }}>
          <Btn s v="p" icon={KeyRound} disabled={!email} onClick={doen}>{soort === 'nieuw' ? 'Toevoegen aan MyGlue' : 'Uit MyGlue halen'}</Btn>
          {!email && <span className="hint" style={{ margin: 0 }}>Het e-mailadres is nog niet bekend.</span>}
        </div></> : <>
        {res.errors?.length > 0 && <Msg kind="warn">{res.errors.join('; ')}</Msg>}
        {soort === 'nieuw' ? (res.exists
          ? <Msg kind="ok">Staat al in IT Glue: in de groepen gezet ({['Iedereen', ...res.afdelingen].join(', ')}).</Msg>
          : <><Msg kind="info"><b>Nog één stap: uitnodigen in IT Glue</b> (daar is geen API voor). Zodra de medewerker de uitnodiging accepteert, zet de app hem vanzelf in de groepen ({['Iedereen', ...res.afdelingen].join(', ')}) en vinkt de stap af op het ticket.</Msg>
            <Instructie step={res.step} /></>)
          : (res.exists ? <>
            <Msg kind="info"><b>Uit alle groepen gehaald.</b> Verwijder nu het MyGlue-account in IT Glue (daar is geen API voor).</Msg>
            <Instructie step={res.step} />
            {handKlaar ? <Msg kind="ok"><CheckCircle2 size={14} /> Afgevinkt.</Msg> : <div className="btns" style={{ margin: '6px 0 0' }}><Btn s v="p" icon={CheckCircle2} onClick={klaarHand}>Gedaan: account verwijderd</Btn></div>}
          </> : <Msg kind="ok">Uit alle groepen gehaald; er is geen MyGlue-account (meer).</Msg>)}
      </>}
    </div>);
}
