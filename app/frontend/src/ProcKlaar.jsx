// Na de laatste stap van de procedure in dienst / uit dienst (backend h_procklaar.py): klant inlichten, tijd boeken en het ticket afronden met een knop.
// Het bericht staat al klaar; de medewerker kijkt het na. Gaat de e-mail niet, dan wordt er ook niets geboekt of afgerond.
import { useEffect, useState } from 'react';
import { CheckCircle2, Mail, RefreshCw } from 'lucide-react';
import { api } from './api.js';
import { EindKeuze } from './Autotask.jsx';
import { MailNaar, useTicketContact } from './Contact.jsx';
import { klokGeboekt } from './Klok.jsx';
import { BuitenContract, NiveauKeuze } from './Niveau.jsx';
import { Msg, toast } from './overlays.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';
import { TijdErbij, standaardTijd } from './TijdErbij.jsx';
import { WijzigingInvoer, wijzigingOk, wijzigingVelden } from './Wijzigingen.jsx';
import { Btn, Loading } from './ui.jsx';
import { GeenTijdReden, geenTijdOk, metToch } from './Afsluiten.jsx';

export default function ProcKlaar({ t, naarRun, dicht }) {
  const [d, setD] = useState(null);
  const [naar, setNaar] = useTicketContact(t);
  const [mailen, setMailen] = useState(true);
  const [bericht, setBericht] = useState('');
  const [gedaan, setGedaan] = useState('');
  const [min, setMin] = useState(() => standaardTijd(t) || 15);
  const [eind, setEind] = useState('complete');
  const [wijz, setWijz] = useState(null);
  const [niveau, setNiveau] = useState('');
  const [buiten, setBuiten] = useState(false);
  const [reden, setReden] = useState('');
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  const laad = () => api('tel.proc.klaar', { ticketId: t.id }, { quiet: true }).then((r) => {
    setD(r); setBericht(r.bericht); setGedaan(r.gedaan); setMailen(!r.ingelicht); setEind(r.wijzigingen ? 'invoice' : 'complete');
  }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, [t.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Bericht aan de klant klaarzetten..." />;
  if (d.error) return <Msg kind="warn">{d.error} <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Opnieuw</Btn></Msg>;
  if (d.dicht) return <Msg kind="ok"><b>Dit ticket is al afgerond.</b>{d.ingelicht ? ` De klant is ingelicht: ${d.ingelicht.hoe}.` : ''}</Msg>;
  if (d.loopt.length) return (
    <Msg kind="info"><b>Er loopt op dit ticket nog een procedure.</b> Je rondt het ticket af als iedereen klaar is.{' '}
      {d.loopt.map((x) => <button key={x.id} type="button" className="linkknop" onClick={() => naarRun(x.id)}>Verder met {x.naam}</button>)}</Msg>);
  const vast = d.wijzigingen > 0;   // de licentie of telefonie staat al bij de maandwijzigingen: niet nog een keer vragen
  const zelf = mailen && naar?.email && d.uitAdressen.includes(naar.email.toLowerCase());
  const mist = mailen && !naar?.email ? 'Kies eerst naar wie de e-mail gaat.' : mailen && bericht.trim().length < 5 ? 'Het bericht aan de klant is nog leeg.'
    : gedaan.trim().length < 5 ? 'Vul in wat er is gedaan.' : !geenTijdOk(min, reden) ? 'Kies waarom er geen tijd bij hoort.' : eind === 'invoice' && !vast && !wijzigingOk(wijz) ? 'Vul in welke licentie of telefonie erbij of eraf ging.' : '';
  const klaar = async () => {
    setBezig(true); setFout('');
    const r = await metToch('tel.proc.klaar.afronden', { ticketId: t.id, reden, bericht: mailen ? bericht.trim() : '', gedaan: gedaan.trim(), minutes: +min || 0, end: eind, niveau: niveau || null, outside: buiten,
      changes: eind === 'invoice' ? wijzigingVelden(wijz) : [] }, { msg: 'Ticket afronden in Autotask...' });
    setBezig(false);
    if (!r) return;
    if (!r.ok) { if (r.mail) setMailen(false); setFout(`${r.mail ? 'De klant is wel ingelicht, maar het ticket is nog niet afgerond. ' : ''}${r.error}`); return; }
    klokGeboekt('ticket', t.id);
    toast(`${t.number} is afgerond.${r.mail ? ` ${r.mail[0].toUpperCase()}${r.mail.slice(1)}.` : ''}${r.minutes ? ` ${r.minutes} min geboekt.` : ''}`, 'g');
    dicht();
  };
  return (
    <section className="pkl" aria-label="Klant inlichten en ticket afronden">
      <h4><CheckCircle2 size={17} /> Klant inlichten en ticket afronden</h4>
      {d.letOp.length > 0 && <Msg kind="warn"><b>Staat niet in het bericht, kijk dit even na:</b><ul className="pkl-op">{d.letOp.map((x) => <li key={x}>{x}</li>)}</ul></Msg>}
      <label className="chk"><input type="checkbox" checked={mailen} onChange={(e) => setMailen(e.target.checked)} /><span><b>Klant inlichten per e-mail</b>{d.ingelicht ? ` (al gedaan op ${d.ingelicht.at.slice(8, 10)}-${d.ingelicht.at.slice(5, 7)}: ${d.ingelicht.hoe})` : ''}</span></label>
      {mailen && <div className="pkl-mail">
        <MailNaar t={t} contact={naar} onChange={setNaar} />
        {zelf && <Msg kind="warn">Dit is de medewerker die uit dienst is. Kies iemand anders bij de klant.</Msg>}
        <textarea aria-label="Bericht aan de klant" rows={Math.min(14, bericht.split('\n').length + 1)} value={bericht} onChange={(e) => setBericht(e.target.value)} />
        <Schrijfhulp tekst={bericht} soort="klant" titel={t.title} onVervang={setBericht} />
        <div className="hint"><Mail size={13} /> De aanhef en de afsluiting komen er vanzelf bij. Wachtwoorden staan hier bewust niet in. Het bericht komt ook als notitie op het ticket.</div>
      </div>}
      <label className="f" htmlFor="pkl-gedaan">Wat is er gedaan (tijdregel en oplossing)</label>
      <textarea id="pkl-gedaan" rows={3} value={gedaan} onChange={(e) => setGedaan(e.target.value)} />
      <div className="pkl-rij"><TijdErbij t={t} value={min} onChange={setMin} label="Tijd boeken" /><GeenTijdReden min={min} value={reden} onChange={setReden} /></div>
      {+min > 0 && <div className="pkl-rij"><NiveauKeuze value={niveau} onChange={setNiveau} uitleg={false} /><BuitenContract value={buiten} onChange={setBuiten} /></div>}
      <label className="f">Ticket afronden als</label>
      <EindKeuze value={eind} onChange={setEind} />
      {eind === 'invoice' && (vast ? <div className="hint">De wijziging van dit ticket is al vastgelegd; je hoeft niets in te vullen.</div> : <WijzigingInvoer t={t} value={wijz} onChange={setWijz} />)}
      {fout && <Msg kind="warn">{fout}</Msg>}
      <div className="btns pkl-knop"><Btn v="p" icon={CheckCircle2} disabled={!!mist || zelf || bezig} onClick={klaar}>{mailen ? 'Klant inlichten en ticket afronden' : 'Ticket afronden'}</Btn>
        {mist && <span className="hint" style={{ margin: 0 }}>{mist}</span>}</div>
    </section>);
}
