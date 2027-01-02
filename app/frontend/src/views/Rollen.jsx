// Gebruikers beheren > Beheerdersrollen: welke rollen heeft deze gebruiker in Microsoft 365, en rollen geven of weghalen (backend h_gebruikersrollen).
import { useEffect, useState } from 'react';
import { Crown, LogIn, Plus, Save, Search, ShieldCheck, Trash2, Undo2 } from 'lucide-react';
import { act, api } from '../api.js';
import { metKlantlogin } from '../klantlogin.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, Chip, Loading } from '../ui.jsx';

export default function Rollen({ u }) {
  const [d, setD] = useState(null); const [fout, setFout] = useState('');
  const [bij, setBij] = useState([]); const [weg, setWeg] = useState([]); const [q, setQ] = useState(''); const [open, setOpen] = useState(false); const [bezig, setBezig] = useState(false);
  const laad = () => api('user.rollen', { id: u.id }, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { setD(null); setBij([]); setWeg([]); setOpen(false); laad(); }, [u.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout) return <Msg kind="warn">{fout} <Btn s onClick={laad}>Opnieuw proberen</Btn></Msg>;
  if (!d) return <Loading text="Rollen ophalen..." />;
  const heeft = new Set(d.roles.filter((r) => !r.part).map((r) => r.id));
  const nieuw = d.all.filter((r) => bij.includes(r.id)); const eraf = d.roles.filter((r) => weg.includes(r.assignmentId));
  const z = q.trim().toLowerCase();
  const keuze = d.all.filter((r) => !heeft.has(r.id) && (!z || `${r.name} ${r.text} ${r.group}`.toLowerCase().includes(z)));
  const login = async () => { const r = await act('user.rollen.login', { ander: true }, { msg: 'Inloggen met een Global Administrator van de klant (browser)...' }); if (r) { toast(`Ingelogd met ${r.account}. Alleen in deze sessie.`, 'g'); laad(); } };
  const opslaan = async () => {
    const ga = nieuw.some((r) => r.ga); const gaWeg = eraf.some((r) => r.ga);
    const tekst = [nieuw.length && `Erbij:\n${nieuw.map((r) => `• ${r.name}`).join('\n')}`, eraf.length && `Eraf:\n${eraf.map((r) => `• ${r.name}`).join('\n')}`,
      ga && `Let op: ${u.name} kan daarna álles in deze Microsoft 365-omgeving, ook andere beheerders weghalen. Zorg dat MFA aanstaat en gebruik hiervoor liever een apart beheeraccount.`,
      ga && d.admins >= 4 && `Deze klant heeft al ${d.admins} globale beheerders. Microsoft raadt aan het onder de vijf te houden.`,
      gaWeg && d.admins === 2 && 'Er blijft dan nog één globale beheerder over. Houd er liever twee, voor als iemand er niet meer in kan.'].filter(Boolean).join('\n\n');
    if (!await ask(tekst, 'Opslaan', ga || gaWeg, `Beheerdersrollen van ${u.name} wijzigen`)) return;
    setBezig(true);
    const r = await metKlantlogin('user.rollen.zet', { id: u.id, name: u.name, add: bij, remove: weg }, { msg: 'Rollen wijzigen...', login: 'user.rollen.login' });
    setBezig(false);
    if (!r) { laad(); return; }
    if (r.errors.length) toast(r.errors.join(' '), 'e');
    if (r.done.length) toast(`${r.done.join('. ')}. Het werkt zodra ${u.name} opnieuw inlogt; dat kan een paar minuten duren.`, 'g');
    setBij([]); setWeg([]); setOpen(false); laad();
  };
  const wissel = (r) => setBij((v) => (v.includes(r.id) ? v.filter((x) => x !== r.id) : [...v, r.id]));
  return (
    <div className="rol">
      <p className="hint" style={{ marginTop: 0 }}>Een beheerdersrol bepaalt wat {u.name} mag in het beheer van Microsoft 365. Gewone medewerkers hebben geen rol nodig. Kies de kleinste rol waarmee iemand zijn werk kan doen.</p>
      {u.guest && <Msg kind="warn">Dit is een gast van buiten de organisatie. Geef een gast alleen een beheerdersrol als dat echt moet.</Msg>}
      {!d.roles.length && !d.via.length && !nieuw.length && <div className="rol-leeg"><ShieldCheck size={18} />Geen beheerdersrollen: {u.name} is een gewone gebruiker.</div>}
      <div className="rol-lijst">
        {d.roles.map((r) => { const w = weg.includes(r.assignmentId); return (
          <div key={r.assignmentId || r.id} className={`rol-rij${w ? ' weg' : ''}`}>
            {r.ga ? <Crown size={18} color="#a86400" /> : <ShieldCheck size={18} color="#1b7ea9" />}
            <span><b>{r.name}</b>{r.heavy && <Chip k="o">zware rol</Chip>}{r.part && <Chip>alleen een deel van de organisatie</Chip>}<small>{w ? 'Wordt weggehaald na Opslaan' : r.text}</small></span>
            <Btn s v={w ? undefined : 'dl'} icon={w ? Undo2 : Trash2} disabled={!r.assignmentId} title={r.assignmentId ? undefined : 'Net gegeven: over een minuut weg te halen'} onClick={() => setWeg((v) => (w ? v.filter((x) => x !== r.assignmentId) : [...v, r.assignmentId]))}>{w ? 'Toch houden' : 'Weghalen'}</Btn>
          </div>); })}
        {nieuw.map((r) => <div key={r.id} className="rol-rij bij"><Plus size={18} color="#1b8a55" /><span><b>{r.name}</b>{r.heavy && <Chip k="o">zware rol</Chip>}<small>Wordt gegeven na Opslaan</small></span><Btn s icon={Undo2} onClick={() => wissel(r)}>Toch niet</Btn></div>)}
        {d.via.map((r) => <div key={'v' + r.id} className="rol-rij"><ShieldCheck size={18} color="#66788a" /><span><b>{r.name}</b><small>Komt via een groep. Haal {u.name} uit die groep om de rol weg te halen (tabblad Groepen).</small></span></div>)}
        {d.eligible.map((r) => <div key={'e' + r.id} className="rol-rij"><ShieldCheck size={18} color="#66788a" /><span><b>{r.name}</b><small>Staat klaar: {u.name} kan deze rol zelf tijdelijk aanzetten (PIM).</small></span></div>)}
      </div>
      <div className="btns" style={{ margin: '12px 0' }}>
        {!open && <Btn icon={Plus} onClick={() => setOpen(true)}>Rol geven</Btn>}
        {(bij.length > 0 || weg.length > 0) && <Btn v="p" icon={Save} disabled={bezig} onClick={opslaan}>Opslaan</Btn>}
      </div>
      {open && <div className="rol-keus">
        <div className="ts-zoek"><Search size={14} /><input aria-label="Rol zoeken" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek, bijvoorbeeld e-mail, licenties of global" /></div>
        <div className="rol-groepen">
          {d.groups.map((g) => { const l = keuze.filter((r) => r.group === g); if (!l.length) return null; const inhoud = l.map((r) => (
            <label key={r.id} className={`rol-opt${bij.includes(r.id) ? ' aan' : ''}`}><input type="checkbox" checked={bij.includes(r.id)} onChange={() => wissel(r)} /><span><b>{r.name}</b>{r.heavy && <Chip k="o">zware rol</Chip>}<small>{r.text}</small></span></label>));
            return g === 'Overige rollen' && !z ? <details key={g}><summary>{g} ({l.length}), met de uitleg van Microsoft</summary>{inhoud}</details> : <div key={g}><h4>{g}</h4>{inhoud}</div>; })}
          {!keuze.length && <p className="hint">Geen rol gevonden.</p>}
        </div></div>}
      <div className="rol-login"><LogIn size={16} /><span>{d.account ? <>Rollen wijzigen gaat met <b>{d.account}</b>, alleen in deze sessie.</> : 'Microsoft laat rollen alleen wijzigen door een Global Administrator van de klant zelf. Bij Opslaan vraagt de app je één keer daarmee in te loggen. De eerste keer vraagt Microsoft daar ook toestemming voor "Microsoft Graph Command Line Tools"; dat is van Microsoft zelf.'}</span>
        <Btn s onClick={login}>{d.account ? 'Ander account' : 'Nu inloggen'}</Btn></div>
    </div>);
}
