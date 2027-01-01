import { useEffect, useState } from 'react';
import { ClipboardCheck, LogOut, Mailbox, ListChecks, Ticket, UserMinus, UserRound } from 'lucide-react';
import { act } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { clearCache, doorgegeven, getUsers, naast, openTicket, useApp } from '../store.jsx';
import { useProcedure, verderMetProcedure } from '../TelProc.jsx';
import { Avatar, Btn, Card, Check, CheckList, Loading, Picker } from '../ui.jsx';
import { MyGlueStap, useMyGlue } from '../NieuwAfronden.jsx';

const START = { debtt: false, ren: false, pre: '_Archief_ ', shared: true, block: true, revoke: true, groups: true, licenses: true };

const VAST = { ...START, ren: true };

export default function UitDienst() {
  const { info } = useApp();
  const [users, setUsers] = useState(null);
  const [sel, setSel] = useState(null);
  const [o, setO] = useState(START);
  const [acc, setAcc] = useState([]);
  const [r, setR] = useState({ full: true, send: true, auto: true });
  const [klaar, setKlaar] = useState('');
  const [probleem, setProbleem] = useState([]);   // M11: wat niet (helemaal) lukte
  const [vooraf] = useState(() => doorgegeven('uitDienst', info.tenantId));   // vanuit een ticket (M5: alleen bij deze klant)
  useEffect(() => { getUsers().then(setUsers).catch(() => setUsers([])); }, []);
  useEffect(() => {   // medewerker uit het ticket alvast kiezen (e-mailadres, anders een unieke naam)
    if (!users || !vooraf || sel) return;
    const mail = String(vooraf.email || '').toLowerCase();
    const naam = String(vooraf.name || '').toLowerCase();
    const opMail = mail && users.find((u) => String(u.upn || '').toLowerCase() === mail || String(u.mail || '').toLowerCase() === mail);
    const opNaam = naam ? users.filter((u) => String(u.name || '').toLowerCase() === naam) : [];
    if (opMail || opNaam.length === 1) setSel(opMail || opNaam[0]);
  }, [users]);   // eslint-disable-line react-hooks/exhaustive-deps
  const proc = useProcedure(vooraf?.company || info.tenant);
  const mg = useMyGlue({ tid: info.tenantId, company: vooraf?.company || info.tenant, email: klaar && sel ? sel.upn : '' });
  const verder = proc || (vooraf?.runId ? 'm365' : '');   // hierna volgt nog een stap van de procedure
  const hierna = proc === 'tel' ? 'telefonie' : 'de procedure';
  const vast = proc === 'tel';   // klant met vaste afspraken: de keuzes staan vast, daarna volgt telefonie
  useEffect(() => { if (vast) setO((x) => ({ ...x, ...VAST })); }, [vast]);
  const terug = vooraf?.ticket && (!verder || !klaar) && <Btn s v={klaar ? 'p' : ''} icon={Ticket} {...naast('ticket', vooraf.ticket.id)} onClick={() => openTicket(vooraf.ticket.id)}>Terug naar ticket {vooraf.ticket.number}</Btn>;
  if (!users) return <Loading text="Gebruikers ophalen..." />;
  const z = (k) => (v) => setO((x) => {
    const n = { ...x, [k]: v };
    if (k === 'debtt' && v) Object.assign(n, { ren: true, pre: '_Archief_ ', shared: true, licenses: true, revoke: true });
    return n;
  });

  const go = async () => {
    if (!sel) return toast('Kies eerst een medewerker.', 'e');
    const rename = o.ren ? o.pre : '';
    if (o.ren && !rename.trim()) return toast('Vul de tekst in die voor de naam moet komen.', 'e');
    if (o.shared && info.exo === false) return toast('Exchange Online is niet verbonden: omzetten naar gedeeld postvak kan niet.', 'e');
    const b = { id: sel.id, name: sel.name, procRun: vooraf?.runId || '', rename, revoke: o.revoke, shared: o.shared, block: o.block, groups: o.groups, licenses: o.licenses, access: o.shared ? acc : [], ...r };
    const t = [`${sel.name} uit dienst melden bij ${info.tenant}?`, ''];
    const deel = (x) => String(x || '').toLowerCase().split(/\s+/).filter((w) => w.length > 2 && !['van', 'den', 'der', 'het'].includes(w));
    if (vooraf?.name && !deel(vooraf.name).some((w) => deel(sel.name).includes(w))) t.push(`LET OP: het ticket gaat over ${vooraf.name}, je hebt ${sel.name} gekozen.`, '');
    if (b.shared) t.push('- postvak wordt gedeeld postvak');
    if (b.rename) t.push(`- hernoemd naar: ${b.rename}${sel.name}`);
    if (b.block) t.push('- aanmelden geblokkeerd');
    if (b.revoke) t.push('- alle sessies afgemeld');
    if (b.groups) t.push('- uit groepen verwijderd');
    if (b.licenses) t.push('- licenties verwijderd');
    if (b.shared && b.access.length) t.push(`- toegang voor ${b.access.length} collega('s)`);
    if (!b.shared && b.licenses) t.push('', 'Let op: zonder gedeeld postvak wordt de mailbox na 30 dagen verwijderd.');
    if (!await ask(t.join('\n'), 'Uit dienst melden', true)) return;
    let d = await act('offboard', b, { msg: 'Bezig met afhandelen...' });
    if (d && d.confirm) {
      if (!await ask(d.confirm, 'Toch doorgaan', true)) return;
      d = await act('offboard', { ...b, force: true }, { msg: 'Bezig met afhandelen...' });
    }
    if (d) {
      clearCache('users', 'skus');
      setProbleem(d.problems || []);
      setKlaar(sel.name);
      document.querySelector('main.main')?.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  return (
    <>
      <h2>Medewerker uit dienst</h2>
      <p className="sub">Kies de medewerker en wat er moet gebeuren. De app blokkeert eerst het aanmelden en doet daarna de rest. De licentie gaat er pas af als het postvak is omgezet.</p>
      {vooraf?.ticket && !klaar && <Msg kind="info">Vanuit ticket {vooraf.ticket.number}{vooraf.name ? ` (${vooraf.name})` : ''}: wat je hier doet komt met tijd op dat ticket.{!sel && vooraf.name ? ' Kies de medewerker in de lijst.' : ''}
        <div className="btns" style={{ marginTop: 6 }}>{terug}</div></Msg>}
      {klaar && <Msg kind={probleem.length ? 'warn' : 'ok'}><b>{klaar}</b> is uit dienst gemeld{probleem.length ? ', maar niet alles is gelukt' : ''}. Bekijk de details in "Activiteit" rechtsboven.
        {probleem.length > 0 && <div style={{ marginTop: 6 }}><b>Let op, dit is niet (helemaal) gelukt:</b>{probleem.map((p) => <div key={p}>{p}</div>)}</div>}{vooraf?.ticket ? ` Alles staat met tijd in ticket ${vooraf.ticket.number}.` : ''}
        {terug && <div className="btns" style={{ marginTop: 6 }}>{terug}</div>}
        {verder && (vooraf?.ticket ? <div style={{ marginTop: 8 }}><b>Je bent er nog niet: ga verder met {hierna}.</b><div className="btns" style={{ marginTop: 6 }}><Btn v="p" icon={ListChecks} onClick={() => verderMetProcedure(vooraf.ticket.id, vooraf.runId)}>Verder met {hierna}</Btn></div></div>
          : <div style={{ marginTop: 8 }}><b>Je bent er nog niet: maak de vaste procedure af.</b> De app zet de procedure klaar op het ticket van deze medewerker (onderwerp 'Uit dienst: {klaar}', of het ticket waar je aan werkt).</div>)}</Msg>}
      {klaar && sel && <MyGlueStap mg={mg} soort="uit" email={sel.upn} naam={klaar} ticketId={vooraf?.ticket?.id} />}
      <div className="cols">
        <div>
          <Card title="1. Medewerker" icon={UserRound}>
            {sel ? (
              <div className="headrow" style={{ marginBottom: 10 }}>
                <Avatar name={sel.name} size={40} />
                <div className="m"><b>{sel.name}</b><div className="hint" style={{ margin: 0 }}>{sel.upn}</div></div>
                <Btn s onClick={() => { setSel(null); setKlaar(''); }}>Andere kiezen</Btn>
              </div>
            ) : (
              <Picker items={users.filter((u) => !u.guest).map((u) => ({ v: u.id, l: u.name, s: u.upn }))} height={380}
                placeholder="Zoek medewerker..." onPick={(i) => { setSel(users.find((u) => u.id === i.v)); setKlaar(''); }} />
            )}
          </Card>
        </div>
        <div>
          <Card title="2. Wat moet er gebeuren?" icon={ClipboardCheck}>
            {sel?.sync && <Msg kind="warn"><b>{sel.name} komt uit de Active Directory van de klant (eigen server).</b> Blokkeer het account en wijzig de naam daar: Microsoft weigert dat hier, of de eigen server draait het bij de volgende synchronisatie terug. De andere stappen voert de app gewoon uit.</Msg>}
            {vast && <Msg kind="info"><b>Vaste afspraken voor deze klant.</b> Deze keuzes staan vast, zodat het altijd hetzelfde gaat. Kies alleen nog wie toegang krijgt tot het postvak.</Msg>}
            {!vast && (
            <Check checked={o.debtt} onChange={z('debtt')}><b>Is dit een medewerker van Debtt?</b><div className="hint" style={{ margin: 0 }}>Zet _Archief_ voor de naam, maakt er een gedeeld postvak van, haalt de licentie eraf en meldt alle sessies af.</div></Check>
            )}
            <Check checked={o.ren} onChange={z('ren')} disabled={vast}>Gebruiker hernoemen (tekst voor de weergavenaam zetten)</Check>
            {o.ren && <input type="text" value={o.pre} disabled={vast} onChange={(e) => z('pre')(e.target.value)} style={{ margin: '0 0 8px 26px', width: 'calc(100% - 26px)' }} />}
            <Check checked={o.shared} onChange={z('shared')} disabled={vast || info.exo === false}><b>Postvak omzetten naar gedeeld postvak</b><div className="hint" style={{ margin: 0 }}>Gebeurt voor het verwijderen van de licentie. Zonder omzetten verdwijnt het postvak na 30 dagen.</div></Check>
            <Check checked={o.block} onChange={z('block')} disabled={vast}>Aanmelden blokkeren</Check>
            <Check checked={o.revoke} onChange={z('revoke')} disabled={vast}>Alle sessies afmelden (de gebruiker wordt overal uitgelogd)</Check>
            <Check checked={o.groups} onChange={z('groups')} disabled={vast}>Verwijderen uit groepen en distributielijsten</Check>
            <Check checked={o.licenses} onChange={z('licenses')} disabled={vast}>Licenties verwijderen</Check>
          </Card>
          {o.shared && info.exo !== false && (
            <Card title="3. Wie krijgt toegang tot het gedeelde postvak?" icon={Mailbox}>
              <CheckList items={users.filter((u) => u.on && !u.guest && (!sel || u.id !== sel.id)).map((u) => ({ v: u.upn, l: u.name, s: u.upn }))} value={acc} onChange={setAcc} height={190} />
              <div className="row" style={{ marginTop: 4 }}>
                <Check checked={r.full} onChange={(v) => setR({ ...r, full: v })}>Volledige toegang</Check>
                <Check checked={r.send} onChange={(v) => setR({ ...r, send: v })}>Verzenden als</Check>
                <Check checked={r.auto} onChange={(v) => setR({ ...r, auto: v })}>Automapping</Check>
              </div>
            </Card>
          )}
          <Btn v="d lg" w icon={UserMinus} disabled={!sel} onClick={go}>Uit dienst melden</Btn>
          <div style={{ marginTop: 8 }}>
            <Btn w icon={LogOut} disabled={!sel} onClick={async () => { if (await ask(`Alle sessies van ${sel.name} afmelden?`, 'Afmelden', true)) act('user.revoke', { id: sel.id }); }}>Alleen alle sessies afmelden</Btn>
          </div>
        </div>
      </div>
    </>
  );
}
