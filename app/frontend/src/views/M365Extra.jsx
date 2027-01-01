// v2.170: beheerfuncties waarvoor je eerder nog naar de portalen van Microsoft moest (backend h_m365extra.py).
// Gebruikers: aanmeldingen, postvakregels en telefoons, gast, verwijderde gebruikers, leidinggevende, tijdelijke toegangspas.
// Apparaten: wissen en andere acties, FileVault. Groepen: eigenaren, ruimtes. E-mail: toestaan/blokkeren en geblokkeerde afzenders. Auditlog.
import { useEffect, useMemo, useState } from 'react';
import { Ban, CalendarCog, Copy, Download, Eraser, FileSearch, KeyRound, ListX, Lock, MonitorX, Plus, RefreshCw, RotateCcw, Save, Search, ShieldCheck, Smartphone, Trash2, Unlock, UserPlus, UserRoundCog } from 'lucide-react';
import { act } from '../api.js';
import Mislukt from '../Mislukt.jsx';
import { Msg, ask, askType, openModal, toast, vraagTekst } from '../overlays.jsx';
import { clearCache, getUsers, useApp } from '../store.jsx';
import { AllesVink, Btn, Card, Check, Chip, Field, Leeg, Loading, Picker, SearchBox, csv, datum, dt, useFilter } from '../ui.jsx';

const kopieer = (t, wat = 'Gekopieerd.') => navigator.clipboard.writeText(t).then(() => toast(wat, 'g'), () => toast('Kopiëren lukte niet. Selecteer de tekst en kopieer hem zelf.', 'e'));

// Gegevens ophalen met drie standen: laden, mislukt (met Opnieuw) en klaar
function useLaad(actie, body, sleutel = '') {
  const [r, setR] = useState(null);
  const laad = async () => { setR(null); setR(await act(actie, body, { quiet: false }) || { fout: true }); };
  useEffect(() => { laad(); }, [actie, sleutel]); // eslint-disable-line react-hooks/exhaustive-deps
  return [r, laad];
}

// ---------------- Gebruiker: aanmeldingen ----------------
export function Aanmeldingen({ u }) {
  const [dagen, setDagen] = useState(7);
  const [alleen, setAlleen] = useState('alle');
  const [r, laad] = useLaad('user.signins', { id: u.id, days: dagen }, dagen);
  const items = (r?.items || []).filter((i) => alleen === 'alle' || (alleen === 'mis' ? !i.ok && !i.tussen : i.land && i.land !== 'NL'));
  const mis = (r?.items || []).filter((i) => !i.ok && !i.tussen).length;
  const buiten = (r?.items || []).filter((i) => i.land && i.land !== 'NL').length;
  return (
    <>
      <p style={{ marginTop: 0 }}>Waar en wanneer {u.name} zich aanmeldde. Handig bij 'ik kan niet inloggen' en bij een mogelijk gehackt account.</p>
      <div className="filters" style={{ margin: '0 0 10px' }}>
        {[[1, 'Vandaag en gisteren'], [7, '7 dagen'], [30, '30 dagen']].map(([d, l]) => <button key={d} className={dagen === d ? 'on' : ''} onClick={() => setDagen(d)}>{l}</button>)}
        <span style={{ width: 14 }} />
        {[['alle', 'Alles'], ['mis', `Mislukt (${mis})`], ['buiten', `Buiten Nederland (${buiten})`]].map(([k, l]) => <button key={k} className={alleen === k ? 'on' : ''} onClick={() => setAlleen(k)}>{l}</button>)}
        <button style={{ marginLeft: 'auto' }} onClick={laad}><RefreshCw size={13} />Vernieuwen</button>
      </div>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="Het aanmeldlogboek" opnieuw={laad} />
        : r.geenP1 ? <Msg kind="info">Het aanmeldlogboek is bij deze klant niet op te vragen: daarvoor is minstens één Entra ID P1-licentie nodig (zit in Business Premium). De auditlog laat wel zien wanneer iemand zich aanmeldde.</Msg>
          : !items.length ? <Leeg klein icon={Search} titel="Geen aanmeldingen gevonden" uitleg="In deze periode, of met dit filter, staan er geen aanmeldingen in het logboek." />
            : (
              <table>
                <thead><tr><th>Wanneer</th><th>App</th><th>Waar</th><th>Apparaat</th><th>Uitkomst</th></tr></thead>
                <tbody>{items.map((i) => (
                  <tr key={i.id}>
                    <td style={{ whiteSpace: 'nowrap' }}>{dt(i.at)}</td>
                    <td>{i.app}{i.client && <div className="hint" style={{ margin: 0 }}>{i.client}</div>}</td>
                    <td>{i.plaats || '-'}<div className="hint" style={{ margin: 0 }}>{i.ip}</div></td>
                    <td>{i.apparaat || i.os || '-'}{i.browser && <div className="hint" style={{ margin: 0 }}>{i.browser}</div>}</td>
                    <td>{i.ok ? <Chip k="g">gelukt</Chip> : i.tussen ? <Chip k="mu">tussenstap</Chip> : <Chip k="r">mislukt</Chip>} {i.risico && <Chip k="o">verdacht</Chip>}
                      {i.uitleg && <div className="hint" style={{ margin: 0 }}>{i.uitleg}</div>}{i.ca === 'Geblokkeerd' && <div className="hint" style={{ margin: 0 }}>Voorwaardelijke toegang hield dit tegen.</div>}</td>
                  </tr>))}</tbody>
              </table>)}
      {r?.meer && <div className="hint">Er zijn meer aanmeldingen dan hier staan (de nieuwste 200). Kies een kortere periode.</div>}
    </>
  );
}

// ---------------- Gebruiker: postvakregels en telefoons ----------------
export function PostvakExtra({ u }) {
  const mail = u.mail || u.upn;
  const [r, laad] = useLaad('mbx.rules', { mailbox: mail });
  const [m, laadM] = useLaad('mbx.mobile', { mailbox: mail });
  const regel = async (g, action) => {
    if (action === 'remove' && !await ask(`Regel '${g.name}' verwijderen uit het postvak van ${u.name}?`, 'Verwijderen', true)) return;
    if (await act('cal.rule', { mailbox: mail, id: g.id, name: g.name, action }, { msg: 'Regel aanpassen...' })) laad();
  };
  const telefoon = async (d, action) => {
    const t = action === 'wis' ? `De werkmail van ${u.name} wissen op '${d.naam}'?\n\nAlleen het werkaccount verdwijnt van het apparaat; foto's en andere gegevens blijven staan. Het gebeurt zodra het apparaat weer verbinding maakt.`
      : `'${d.naam}' loskoppelen van het postvak van ${u.name}?\n\nE-mail die al op het apparaat staat, blijft daar. Gebruik 'Werkmail wissen' als het apparaat kwijt is.`;
    if (!await ask(t, action === 'wis' ? 'Werkmail wissen' : 'Loskoppelen', true)) return;
    if (await act('mbx.mobile.actie', { id: d.id, naam: d.naam, mailbox: mail, action }, { msg: 'Bezig...' })) laadM();
  };
  return (
    <>
      <h4 style={{ marginTop: 0 }}>Regels in het postvak</h4>
      <p>Alle regels, ook de verborgen regels die je in Outlook niet ziet. Bij een gehackt account staat hier vaak een regel die e-mail doorstuurt, verwijdert of verstopt.</p>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="De regels" opnieuw={laad} /> : !r.rules.length ? <Msg kind="ok">Er staan geen regels in dit postvak.</Msg> : (
        <table>
          <thead><tr><th>Regel</th><th>Wat doet hij?</th><th /></tr></thead>
          <tbody>{r.rules.map((g) => (
            <tr key={g.id}>
              <td><b>{g.name}</b><div>{g.verdacht && <Chip k="o" title="Stuurt door, verwijdert of verplaatst naar een map die mensen zelden openen">controleren</Chip>} {g.hidden && <Chip k="mu">verborgen</Chip>} {!g.enabled && <Chip k="mu">staat uit</Chip>}</div></td>
              <td>{g.doet.length ? <div>{g.doet.join('; ')}</div> : null}{g.text && <div className="hint" style={{ margin: 0, whiteSpace: 'pre-line' }}>{g.text}</div>}</td>
              <td className="r"><div className="btns" style={{ justifyContent: 'flex-end' }}>
                {g.enabled && <Btn s icon={Ban} onClick={() => regel(g, 'disable')}>Uitzetten</Btn>}<Btn s v="dl" icon={Trash2} onClick={() => regel(g, 'remove')}>Verwijderen</Btn></div></td>
            </tr>))}</tbody>
        </table>)}
      <h4>Telefoons en tablets met deze e-mail</h4>
      {!m ? <Loading /> : m.fout ? <Mislukt wat="De mobiele apparaten" opnieuw={laadM} /> : !m.devices.length ? <div className="hint">Er zijn geen mobiele apparaten aan dit postvak gekoppeld.</div> : (
        <table>
          <thead><tr><th>Apparaat</th><th>Laatste synchronisatie</th><th /></tr></thead>
          <tbody>{m.devices.map((d) => (
            <tr key={d.id}>
              <td><Smartphone size={14} /> <b>{d.naam}</b><div className="hint" style={{ margin: 0 }}>{[d.os, d.soort].filter(Boolean).join(' · ')}</div></td>
              <td>{dt(d.laatste)}{d.gewist ? <div><Chip k="g">werkmail gewist</Chip></div> : d.wisgevraagd ? <div><Chip k="o">wissen gevraagd</Chip></div> : null}</td>
              <td className="r"><div className="btns" style={{ justifyContent: 'flex-end' }}><Btn s v="dl" icon={Eraser} onClick={() => telefoon(d, 'wis')}>Werkmail wissen</Btn><Btn s onClick={() => telefoon(d, 'weg')}>Loskoppelen</Btn></div></td>
            </tr>))}</tbody>
        </table>)}
    </>
  );
}

// ---------------- Gebruiker: leidinggevende ----------------
export function Leidinggevende({ u }) {
  const [r, laad] = useLaad('user.manager', { id: u.id });
  const kies = async () => {
    const users = await getUsers().catch(() => null);
    if (!users) return toast('De gebruikers zijn nog niet op te halen. Probeer het zo opnieuw.', 'e');
    const x = await openModal((close) => (
      <><h3>Leidinggevende van {u.name}</h3>
        <Picker placeholder="Zoek op naam..." height={320} items={users.filter((g) => g.id !== u.id && !g.guest && g.on).map((g) => ({ v: g.id, l: g.name, s: g.upn }))} onPick={close} />
        <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn></div></>));
    if (x && await act('user.manager.set', { id: u.id, name: u.name, managerId: x.v, managerName: x.l })) laad();
  };
  const leeg = async () => { if (await ask(`De leidinggevende van ${u.name} leegmaken?`, 'Leegmaken') && await act('user.manager.set', { id: u.id, name: u.name, managerId: '' })) laad(); };
  return (
    <>
      <label className="f">Leidinggevende</label>
      <div className="row" style={{ alignItems: 'center' }}>
        <div>{!r ? 'Ophalen...' : r.fout ? 'Niet op te halen' : r.manager ? <><b>{r.manager.name}</b> <span className="hint" style={{ margin: 0 }}>{r.manager.upn}</span></> : 'Niet ingevuld'}</div>
        <div className="n btns"><Btn s icon={UserRoundCog} disabled={u.sync || !r} title={u.sync ? 'Komt uit de Active Directory van de klant: wijzig het daar' : undefined} onClick={kies}>Kiezen</Btn>
          {r?.manager && <Btn s disabled={u.sync} onClick={leeg}>Leegmaken</Btn>}</div>
      </div>
    </>
  );
}

// ---------------- Gebruiker: tijdelijke toegangspas ----------------
function Toegangspas({ u, close }) {
  const [min, setMin] = useState(60);
  const [eenmalig, setEenmalig] = useState(true);
  const [r, setR] = useState(null);
  const maak = async () => { const x = await act('user.tap', { id: u.id, name: u.name, minutes: Number(min), once: eenmalig }, { msg: 'Toegangspas maken...' }); if (x) setR(x); };
  return (
    <>
      <h3>Tijdelijke toegangspas voor {u.name}</h3>
      {r ? (
        <>
          <Msg kind="ok">De pas is {r.minutes >= 60 ? `${Math.round(r.minutes / 6) / 10} uur` : `${r.minutes} minuten`} geldig{r.once ? ' en werkt één keer' : ''}. Deze code zie je maar één keer.</Msg>
          <div className="row" style={{ alignItems: 'center' }}><div className="pw" style={{ fontSize: 20, letterSpacing: 1 }}>{r.code}</div><div className="n"><Btn icon={Copy} onClick={() => kopieer(r.code)}>Kopieer</Btn></div></div>
          <p>Zo gebruikt de medewerker hem:</p>
          <ol><li>Ga naar <b>aka.ms/mysecurityinfo</b> en vul het e-mailadres in.</li><li>Vul deze code in op de plek van het wachtwoord.</li><li>Voeg de nieuwe telefoon of Authenticator toe.</li></ol>
          <div className="foot"><Btn v="p" onClick={() => close(true)}>Klaar</Btn></div>
        </>
      ) : (
        <>
          <p>Hiermee meldt iemand zich tijdelijk aan zonder telefoon of Authenticator, bijvoorbeeld bij een nieuwe of verloren telefoon. Daarna stelt de medewerker de beveiliging zelf opnieuw in.</p>
          <label className="f">Hoe lang geldig?</label>
          <select value={min} onChange={(e) => setMin(e.target.value)}><option value={60}>1 uur</option><option value={240}>4 uur</option><option value={480}>8 uur</option><option value={1440}>1 dag (alleen als het beleid van de klant dat toestaat)</option></select>
          <Check checked={eenmalig} onChange={setEenmalig}>Werkt maar één keer (aanbevolen)</Check>
          <Msg kind="warn">Geef de code alleen door als je zeker weet dat je de medewerker zelf spreekt. Bel zo nodig terug op een bekend nummer.</Msg>
          <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" icon={KeyRound} onClick={maak}>Code maken</Btn></div>
        </>)}
    </>
  );
}
export const toegangspas = (u) => openModal((close) => <Toegangspas u={u} close={close} />);

// ---------------- Gast uitnodigen ----------------
function Gast({ close }) {
  const [f, setF] = useState({ mail: '', name: '', message: '', send: true });
  const [url, setUrl] = useState('');
  const s = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const ok = async () => {
    const r = await act('user.guest', f, { msg: 'Uitnodigen...' });
    if (!r) return;
    clearCache('users');
    if (r.url) setUrl(r.url); else close(true);
  };
  if (url) return <><h3>Gast toegevoegd</h3><p>Er is geen e-mail verstuurd. Geef deze link zelf door aan {f.mail}:</p><textarea readOnly rows={4} value={url} onFocus={(e) => e.target.select()} /><div className="foot"><Btn icon={Copy} onClick={() => kopieer(url, 'Link gekopieerd.')}>Kopieer</Btn><Btn v="p" onClick={() => close(true)}>Klaar</Btn></div></>;
  return (
    <>
      <h3>Gast uitnodigen</h3>
      <p>Voor iemand van buiten de organisatie, zoals een accountant of leverancier. Na het uitnodigen geef je de gast toegang via een groep, team of map.</p>
      <div className="row"><Field label="E-mailadres *" value={f.mail} onChange={s('mail')} autoFocus /><Field label="Naam" value={f.name} onChange={s('name')} /></div>
      <Check checked={f.send} onChange={s('send')}>Microsoft stuurt de uitnodiging per e-mail</Check>
      {f.send && <><label className="f">Persoonlijk bericht (mag leeg)</label><textarea rows={3} value={f.message} onChange={(e) => s('message')(e.target.value)} /></>}
      <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" icon={UserPlus} disabled={!f.mail.trim()} onClick={ok}>Uitnodigen</Btn></div>
    </>
  );
}
export const gastUitnodigen = () => openModal((close) => <Gast close={close} />);

// ---------------- Verwijderde gebruikers ----------------
function Verwijderd({ close }) {
  const [r, laad] = useLaad('user.deleted', {});
  const [q, setQ] = useState('');
  const lijst = useFilter(r?.users || [], q, (u) => [u.name, u.upn]);
  return (
    <>
      <h3>Verwijderde gebruikers</h3>
      <p>Microsoft bewaart een verwijderde gebruiker 30 dagen, met postvak en OneDrive. Daarna is terughalen niet meer mogelijk.</p>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="De verwijderde gebruikers" opnieuw={laad} /> : (
        <>{r.users.length > 5 && <SearchBox value={q} onChange={setQ} />}
          <table><thead><tr><th>Naam</th><th>Verwijderd op</th><th>Nog te herstellen</th><th /></tr></thead><tbody>
            {lijst.map((u) => <tr key={u.id}><td><b>{u.name}</b><div className="hint" style={{ margin: 0 }}>{u.upn}</div></td><td>{datum(u.deleted)}</td>
              <td>{u.left == null ? '-' : <Chip k={u.left <= 5 ? 'r' : u.left <= 10 ? 'o' : 'g'}>{u.left} {u.left === 1 ? 'dag' : 'dagen'}</Chip>}</td><td className="r"><Btn s icon={RotateCcw} onClick={() => close({ u })}>Terughalen</Btn></td></tr>)}
            {!lijst.length && <tr><td colSpan={4} className="hint">{r.users.length ? 'Niemand gevonden.' : 'Er zijn de afgelopen 30 dagen geen gebruikers verwijderd.'}</td></tr>}
          </tbody></table></>)}
      <div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn></div>
    </>
  );
}
// De app toont één venster tegelijk: na een bevestiging komt de lijst terug. Uitkomst: is er iemand teruggehaald?
export async function verwijderdeGebruikers() {
  for (let iets = false; ;) {
    const k = await openModal((close) => <Verwijderd close={close} />, { wide: true });
    const u = k?.u;
    if (!u) return iets;
    if (!await ask(`${u.name} terughalen?\n\nInlognaam: ${u.upn}\nLicenties, groepen en het postvak komen mee terug als ze er nog zijn. Controleer daarna de licentie en stel een nieuw wachtwoord in.`, 'Terughalen')) continue;
    let x = await act('user.restore', { id: u.id, name: u.name }, { msg: 'Terughalen...' });
    if (x?.conflict) x = await ask(`Een e-mailadres van ${u.name} is intussen bij iemand anders in gebruik.\n\nToch terughalen zonder dat dubbele adres?\n\nMicrosoft meldt: ${x.why}`, 'Terughalen zonder dubbel adres')
      ? await act('user.restore', { id: u.id, name: u.name, reconcile: true }, { msg: 'Terughalen...' }) : null;
    if (x) { iets = true; clearCache('users', 'skus'); }
  }
}

// ---------------- Apparaat: acties via Intune ----------------
const ios = (d) => /ios|ipad/i.test(d.os), android = (d) => /android/i.test(d.os), mac = (d) => /mac/i.test(d.os), win = (d) => /windows/i.test(d.os);

export async function wisApparaat(d, klaar) {
  let pin = '';
  if (mac(d)) {
    pin = await vraagTekst('Kies een pincode van 6 cijfers. Een Mac zonder Apple-chip vraagt daar na het wissen om; bewaar hem dus.', { title: `${d.name} wissen`, okText: 'Verder', plek: '6 cijfers' });
    if (pin === null) return;
    if (!/^\d{6}$/.test(pin)) { toast('De pincode moet precies 6 cijfers zijn.', 'e'); return; }
  }
  if (!await askType(`${d.name} VOLLEDIG WISSEN.\n\nAlle bestanden, apps en accounts op dit apparaat verdwijnen${d.user ? ` (gebruiker: ${d.user})` : ''}. Dit kan niet ongedaan worden gemaakt. Het gebeurt zodra het apparaat verbinding heeft.`
    + (win(d) ? '\n\nMoet de laptop van de organisatie blijven en zichzelf weer inrichten? Kies dan Autopilot Reset.' : ios(d) || android(d) ? '\n\nIs het een telefoon van de medewerker zelf? Kies dan Buiten gebruik stellen: dan blijven persoonlijke gegevens staan.' : ''), d.name.trim().toUpperCase(), 'Wissen')) return;   // askType vergelijkt in hoofdletters
  if (await act('dev.actie', { id: d.id, action: 'wis', confirm: d.name, pin }, { msg: 'Opdracht geven...' })) klaar?.();
}

function ApparaatActies({ d, close }) {
  const doe = async (action, vraag, knop, extra = {}) => {
    if (vraag && !await ask(vraag, knop, true)) return;
    if (await act('dev.actie', { id: d.id, action, ...extra }, { msg: 'Opdracht geven...' })) close(true);
  };
  const K = ({ icon, titel, uitleg, onClick, gevaar }) => <div className="row" style={{ alignItems: 'center', borderBottom: '1px solid var(--bd)', padding: '10px 0' }}><div><b>{titel}</b><div className="hint" style={{ margin: 0 }}>{uitleg}</div></div><div className="n"><Btn v={gevaar ? 'dl' : undefined} icon={icon} onClick={onClick}>{titel}</Btn></div></div>;
  return (
    <>
      <h3>Acties voor {d.name}</h3>
      <p>Het apparaat voert de opdracht uit zodra het verbinding met internet heeft.</p>
      {win(d) && <K icon={ShieldCheck} titel="Virusscan starten" uitleg="Een snelle controle met Microsoft Defender. De medewerker kan doorwerken." onClick={() => doe('scan')} />}
      {(ios(d) || android(d) || mac(d)) && <K icon={Lock} titel="Vergrendelen" uitleg="Zet het scherm op slot, bijvoorbeeld bij verlies. Werkt alleen bij apparaten waarvoor Intune dit ondersteunt." onClick={() => doe('vergrendel', `${d.name} nu vergrendelen?`, 'Vergrendelen')} />}
      {(ios(d) || android(d)) && <K icon={KeyRound} titel="Toegangscode resetten" uitleg="Haalt de code weg (iPhone/iPad) of stelt een nieuwe in (Android van de organisatie). Bij de privételefoon van een medewerker kan dit meestal niet." onClick={() => doe('code', `De toegangscode van ${d.name} resetten?`, 'Resetten')} />}
      <K icon={MonitorX} titel="Buiten gebruik stellen" uitleg="Haalt bedrijfsgegevens, instellingen en apps van de organisatie eraf. Persoonlijke gegevens blijven staan." gevaar
        onClick={() => doe('buiten', `${d.name} buiten gebruik stellen?\n\nBedrijfsgegevens en instellingen gaan van het apparaat af en het verdwijnt uit Intune.${win(d) ? '\n\nLet op: bij een computer van de organisatie kan daarna alleen nog een lokaal account aanmelden.' : ''}`, 'Buiten gebruik stellen')} />
      <K icon={Eraser} titel="Volledig wissen" uitleg="Alles eraf, terug naar de fabrieksinstellingen. Voor een gestolen of afgeschreven apparaat." gevaar onClick={() => wisApparaat(d, () => close(true))} />
      <div className="foot"><Btn onClick={() => close(false)}>Sluiten</Btn></div>
    </>
  );
}
export const apparaatActies = (d) => openModal((close) => <ApparaatActies d={d} close={close} />);

export function FileVault({ d }) {
  const [r, setR] = useState(null);
  const toon = async () => { const x = await act('dev.filevault', { id: d.id, name: d.name }, { msg: 'Sleutel ophalen...' }); if (x) setR(x); };
  return (
    <>
      <p style={{ marginTop: 0 }}>De herstelsleutel van de schijfversleuteling (FileVault) van deze Mac. Nodig als de gebruiker het wachtwoord van de Mac kwijt is.</p>
      {!r ? <Btn icon={KeyRound} onClick={toon}>Sleutel tonen</Btn> : r.key ? <div className="row" style={{ alignItems: 'center' }}><div className="pw" style={{ fontSize: 17, letterSpacing: 1 }}>{r.key}</div><div className="n"><Btn s icon={Copy} onClick={() => kopieer(r.key)}>Kopieer</Btn></div></div>
        : <Msg kind="warn">Intune heeft geen FileVault-sleutel van deze Mac. Dat kan als FileVault niet via Intune is aangezet.</Msg>}
      <div className="hint">Microsoft legt het opvragen van een sleutel vast in de auditlog.</div>
    </>
  );
}

// ---------------- Groep: eigenaren en e-mail van buiten ----------------
export function GroepEigenaren({ g, users }) {
  const dl = ['Distributielijst', 'Mail-beveiliging'].includes(g.type);
  const basis = { type: g.type, id: g.id, mail: g.mail, name: g.name };
  const [r, laad] = useLaad('group.owners', basis, g.id);
  const naam = (o) => users.find((u) => u.id === o.id)?.name || o.name;
  const zet = async (action, o) => {
    if (action === 'remove' && !await ask(`${naam(o)} als eigenaar van ${g.name} weghalen?`, 'Weghalen', true)) return;
    if (await act('group.owner', { ...basis, action, userId: o.id, userName: naam(o) })) laad();
  };
  const kies = async () => {
    const heeft = new Set(r.owners.map((o) => o.id));
    const x = await openModal((close) => <><h3>Eigenaar toevoegen aan {g.name}</h3><Picker height={320} placeholder="Zoek op naam..." items={users.filter((u) => !u.guest && u.on && !heeft.has(u.id)).map((u) => ({ v: u.id, l: u.name, s: u.upn }))} onPick={close} /><div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn></div></>);
    if (x) zet('add', { id: x.v, name: x.l });
  };
  return (
    <Card title={dl ? 'Eigenaren en e-mail van buiten' : 'Eigenaren'} icon={UserRoundCog} right={r && !r.fout && g.edit ? <Btn s icon={Plus} onClick={kies}>Eigenaar toevoegen</Btn> : null}>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="De eigenaren" opnieuw={laad} /> : (
        <>
          {dl && <Check checked={!!r.extern} disabled={!g.edit} onChange={async (v) => {
            if (v && !await ask(`Iedereen op internet kan dan mailen naar ${g.mail}, en alle leden krijgen dat bericht. Doorgaan?`, 'Toestaan')) return;
            if (await act('group.extern', { ...basis, aan: v })) laad();
          }}>Mensen van buiten de organisatie mogen naar dit adres mailen</Check>}
          <table><tbody>{r.owners.map((o) => <tr key={o.id}><td>{naam(o)}{o.upn && <div className="hint" style={{ margin: 0 }}>{o.upn}</div>}</td><td className="r">{g.edit && <Btn s v="dl" icon={Trash2} onClick={() => zet('remove', o)}>Weghalen</Btn>}</td></tr>)}
            {!r.owners.length && <tr><td className="hint">Nog geen eigenaar. Een eigenaar kan zelf leden toevoegen en weghalen.</td></tr>}</tbody></table>
        </>)}
    </Card>
  );
}

// ---------------- Vergaderruimtes en apparatuur ----------------
function RuimteZet({ r, close }) {
  const [f, setF] = useState({ auto: r.auto !== false, dubbel: !!r.dubbel, dagen: r.dagen || 365, plaatsen: r.plaatsen || '' });
  const s = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  return (
    <>
      <h3>Instellingen van {r.name}</h3>
      <Check checked={f.auto} onChange={s('auto')}>Uitnodigingen vanzelf accepteren als de tijd vrij is</Check>
      <Check checked={f.dubbel} onChange={s('dubbel')}>Dubbel reserveren toestaan</Check>
      <div className="row"><Field label="Hoeveel dagen vooruit te reserveren" type="number" value={f.dagen} onChange={s('dagen')} />{r.soort === 'Ruimte' && <Field label="Aantal plaatsen" type="number" value={f.plaatsen} onChange={s('plaatsen')} />}</div>
      <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" icon={Save} onClick={async () => { if (await act('ruimte.zet', { mail: r.mail, name: r.name, ...f }, { msg: 'Opslaan...' })) close(true); }}>Opslaan</Btn></div>
    </>
  );
}

function RuimteNieuw({ close }) {
  const { info } = useApp();
  const [f, setF] = useState({ soort: 'Ruimte', name: '', alias: '', domain: info.defaultDomain, plaatsen: '' });
  const [over, setOver] = useState(null);
  const s = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const maakAlias = (t) => t.toLowerCase().normalize('NFD').replace(/[^a-z0-9]+/g, '.').replace(/^\.|\.$/g, '');
  const ok = async () => { const r = await act('ruimte.nieuw', f, { msg: 'Aanmaken...' }); if (r) { if (r.over?.length) setOver(r.over); else close(true); } };
  if (over) return <><h3>{f.name} is aangemaakt</h3>{over.map((t) => <Msg key={t} kind="warn">{t}</Msg>)}<div className="foot"><Btn v="p" onClick={() => close(true)}>Sluiten</Btn></div></>;
  return (
    <>
      <h3>Nieuwe ruimte of apparatuur</h3>
      <p>Medewerkers nodigen de ruimte in Outlook uit, net als een collega. Uitnodigingen worden vanzelf geaccepteerd als de tijd vrij is. Hiervoor is geen licentie nodig.</p>
      <label className="f">Soort</label><select value={f.soort} onChange={(e) => s('soort')(e.target.value)}><option value="Ruimte">Vergaderruimte</option><option value="Apparatuur">Apparatuur (beamer, auto)</option></select>
      <div className="row"><Field label="Naam *" value={f.name} autoFocus onChange={(v) => setF((x) => ({ ...x, name: v, alias: !x.alias || x.alias === maakAlias(x.name) ? maakAlias(v) : x.alias }))} />{f.soort === 'Ruimte' && <Field label="Aantal plaatsen" type="number" value={f.plaatsen} onChange={s('plaatsen')} />}</div>
      <label className="f">E-mailadres *</label><div className="row"><input type="text" value={f.alias} onChange={(e) => s('alias')(e.target.value)} /><select value={f.domain} onChange={(e) => s('domain')(e.target.value)}>{info.domains.map((d) => <option key={d.id}>{d.id}</option>)}</select></div>
      <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" icon={Plus} disabled={!f.name.trim() || !f.alias.trim()} onClick={ok}>Aanmaken</Btn></div>
    </>
  );
}

function Ruimtes({ close }) {
  const [r, laad] = useLaad('ruimte.lijst', {});
  return (
    <>
      <h3>Vergaderruimtes en apparatuur</h3>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="De ruimtes" opnieuw={laad} /> : (
        <table><thead><tr><th>Naam</th><th>Soort</th><th>Uitnodigingen</th><th /></tr></thead><tbody>
          {r.items.map((i) => <tr key={i.mail}><td><b>{i.name}</b><div className="hint" style={{ margin: 0 }}>{i.mail}{i.plaatsen ? ` · ${i.plaatsen} plaatsen` : ''}</div></td><td>{i.soort}</td>
            <td>{i.auto === null ? <Chip k="mu">onbekend</Chip> : i.auto ? <Chip k="g">vanzelf geaccepteerd</Chip> : <Chip k="o">handmatig accepteren</Chip>}{i.dubbel && <> <Chip k="o">dubbel mag</Chip></>}</td>
            <td className="r"><Btn s icon={CalendarCog} onClick={() => close({ zet: i })}>Instellingen</Btn></td></tr>)}
          {!r.items.length && <tr><td colSpan={4} className="hint">Er zijn nog geen vergaderruimtes of apparatuur.</td></tr>}
        </tbody></table>)}
      <div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn><Btn v="p" icon={Plus} onClick={() => close({ nieuw: true })}>Nieuwe ruimte</Btn></div>
    </>
  );
}
export async function ruimtesOpenen() {
  for (;;) {
    const k = await openModal((close) => <Ruimtes close={close} />, { wide: true });
    if (!k) return;
    await openModal((c) => (k.zet ? <RuimteZet r={k.zet} close={c} /> : <RuimteNieuw close={c} />));
  }
}

// ---------------- Bedreigingsbeheer: toestaan en blokkeren ----------------
const SOORTEN = [['Sender', 'Afzender of domein', 'bijv. boef@voorbeeld.nl of voorbeeld.nl'], ['Url', 'Webadres', 'bijv. voorbeeld.nl of *.voorbeeld.nl'], ['FileHash', 'Bestand (SHA-256)', 'code van 64 tekens']];

function LijstNieuw({ close }) {
  const [f, setF] = useState({ soort: 'Sender', actie: 'Block', waarden: '', dagen: 0, notitie: '' });
  const s = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  return (
    <>
      <h3>Afzender, webadres of bestand toevoegen</h3>
      <div className="row"><div><label className="f">Wat wil je doen?</label><select value={f.actie} onChange={(e) => s('actie')(e.target.value)}><option value="Block">Blokkeren</option><option value="Allow">Toestaan</option></select></div>
        <div><label className="f">Soort</label><select value={f.soort} onChange={(e) => s('soort')(e.target.value)}>{SOORTEN.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div></div>
      <label className="f">Een of meer, elk op een eigen regel</label>
      <textarea rows={4} value={f.waarden} placeholder={SOORTEN.find(([k]) => k === f.soort)[2]} onChange={(e) => s('waarden')(e.target.value)} />
      {f.actie === 'Block' ? <><label className="f">Hoe lang?</label><select value={f.dagen} onChange={(e) => s('dagen')(Number(e.target.value))}><option value={0}>Altijd</option><option value={7}>7 dagen</option><option value={30}>30 dagen</option><option value={90}>90 dagen</option></select></>
        : <Msg kind="warn">Toestaan laat e-mail door die Microsoft verdacht vindt. Doe dit alleen als je de afzender zeker kent. Microsoft haalt de regel vanzelf weg, 45 dagen nadat hij voor het laatst nodig was.</Msg>}
      {f.actie === 'Block' && f.soort === 'Sender' && <div className="hint">Medewerkers kunnen dan ook zelf niet meer naar dit adres of domein mailen.</div>}
      <Field label="Notitie (bijv. ticketnummer)" value={f.notitie} onChange={s('notitie')} />
      <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" disabled={!f.waarden.trim()} onClick={async () => { if (await act('tabl.nieuw', f, { msg: 'Opslaan...' })) close(true); }}>{f.actie === 'Block' ? 'Blokkeren' : 'Toestaan'}</Btn></div>
    </>
  );
}

export function ToestaanBlokkeren() {
  const [r, laad] = useLaad('tabl.lijst', {});
  const [q, setQ] = useState('');
  const [vink, setVink] = useState([]);
  const lijst = useFilter(r?.items || [], q, (i) => [i.waarde, i.notitie]);
  const weg = async () => {
    const items = r.items.filter((i) => vink.includes(i.id));
    if (!await ask(`Uit de lijst halen:\n\n${items.slice(0, 15).map((i) => i.waarde).join('\n')}${items.length > 15 ? `\n... en ${items.length - 15} meer` : ''}`, 'Verwijderen', true)) return;
    if (await act('tabl.weg', { items }, { msg: 'Verwijderen...' })) { setVink([]); laad(); }
  };
  const L = Object.fromEntries(SOORTEN.map(([k, l]) => [k, l]));
  return (
    <Card title="Afzenders, webadressen en bestanden" icon={ListX} right={<div className="btns">{vink.length > 0 && <Btn s v="d" icon={Trash2} onClick={weg}>{vink.length} verwijderen</Btn>}<Btn s v="p" icon={Plus} onClick={async () => { if (await openModal((c) => <LijstNieuw close={c} />)) laad(); }}>Toevoegen</Btn><Btn s icon={RefreshCw} onClick={laad}>Vernieuwen</Btn></div>}>
      <p style={{ marginTop: 0 }}>Geldt voor alle postvakken van deze klant en gaat boven het gewone spamfilter. Gebruikt de klant INKY, regel het dan daar.</p>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="De lijst" opnieuw={laad} /> : (
        <>{Object.entries(r.errors).map(([k, v]) => <Msg key={k} kind="warn">{k} ophalen lukte niet: {v}</Msg>)}
          {r.items.length > 5 && <SearchBox value={q} onChange={setQ} placeholder="Zoek op adres of notitie..." />}
          {lijst.length > 0 && <AllesVink ids={lijst.map((i) => i.id)} value={vink} onChange={setVink} />}
          <table><thead><tr><th style={{ width: 30 }} /><th>Wat</th><th>Soort</th><th>Geldig tot</th><th>Notitie</th></tr></thead><tbody>
            {lijst.map((i) => <tr key={i.id}><td><input type="checkbox" checked={vink.includes(i.id)} onChange={(e) => setVink((v) => (e.target.checked ? [...v, i.id] : v.filter((x) => x !== i.id)))} /></td>
              <td style={{ wordBreak: 'break-all' }}><b>{i.waarde}</b> {i.actie === 'Allow' ? <Chip k="g">toegestaan</Chip> : <Chip k="r">geblokkeerd</Chip>}</td><td>{L[i.soort]}</td><td>{i.tot ? datum(i.tot) : i.actie === 'Allow' ? '45 dagen na laatste gebruik' : 'altijd'}</td><td>{i.notitie || '-'}</td></tr>)}
            {!lijst.length && <tr><td colSpan={5} className="hint">{r.items.length ? 'Niets gevonden.' : 'De lijst is leeg.'}</td></tr>}
          </tbody></table></>)}
    </Card>
  );
}

export function GeblokkeerdeAfzenders() {
  const [r, laad] = useLaad('blok.afzenders', {});
  const vrij = async (i) => {
    if (!await ask(`${i.adres} weer laten versturen?\n\nDoe dit pas als het account veilig is: wachtwoord gewijzigd, sessies afgemeld, MFA gecontroleerd en vreemde postvakregels verwijderd.`, 'Vrijgeven')) return;
    if (await act('blok.afzender.vrij', { adres: i.adres })) laad();
  };
  return (
    <Card title="Eigen adressen die niet meer mogen versturen" icon={Ban} right={<Btn s icon={RefreshCw} onClick={laad}>Vernieuwen</Btn>}>
      <p style={{ marginTop: 0 }}>Microsoft blokkeert een eigen adres als het te veel of verdachte e-mail verstuurt. Meestal is het account dan gehackt.</p>
      {!r ? <Loading /> : r.fout ? <Mislukt wat="De geblokkeerde afzenders" opnieuw={laad} /> : !r.items.length ? <Msg kind="ok">Alle adressen van deze klant mogen gewoon versturen.</Msg> : (
        <table><thead><tr><th>Adres</th><th>Sinds</th><th>Reden</th><th /></tr></thead><tbody>{r.items.map((i) => <tr key={i.adres}><td><b>{i.adres}</b></td><td>{dt(i.sinds)}</td><td>{i.kort || '-'}<div className="hint" style={{ margin: 0 }}>{i.reden}</div></td><td className="r"><Btn s icon={Unlock} onClick={() => vrij(i)}>Vrijgeven</Btn></td></tr>)}</tbody></table>)}
    </Card>
  );
}

// ---------------- Auditlog ----------------
const SOORT = [['hack', 'Sporen van een gehackt account'], ['bestanden', 'Verwijderde, verplaatste en gedownloade bestanden'], ['delen', 'Gedeelde bestanden en links'], ['aanmelden', 'Aanmeldingen'], ['alles', 'Alles']];
const dag = (n) => { const d = new Date(Date.now() - n * 864e5); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

export default function Auditlog() {
  const { info } = useApp();
  const [f, setF] = useState({ soort: 'hack', user: '', tekst: '', van: dag(7), tot: dag(0) });
  const [r, setR] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState('');
  const s = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const gevonden = useFilter(r?.items || [], q, (i) => [i.wie, i.wat, i.op_wat, i.ip, i.details]);
  const toon = useMemo(() => gevonden.slice(0, 500), [gevonden]);
  if (info.exo === false) return <><h2>Auditlog</h2><Msg kind="err">Exchange Online is niet verbonden bij deze klant. De auditlog is daarom niet op te vragen.</Msg></>;
  const kiesGebruiker = async () => {
    const users = await getUsers().catch(() => null);
    if (!users) return toast('De gebruikers zijn nog niet op te halen. Probeer het zo opnieuw.', 'e');
    const x = await openModal((close) => <><h3>Van wie?</h3><Picker height={320} placeholder="Zoek op naam..." items={users.map((u) => ({ v: u.upn, l: u.name, s: u.upn }))} onPick={close} /><div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn></div></>);
    if (x) s('user')(x.v);
  };
  const zoek = async () => {
    setBezig(true); setOpen('');
    const x = await act('audit.zoek', { soort: f.soort, user: f.user, tekst: f.tekst, from: new Date(f.van + 'T00:00:00').toISOString(), to: new Date(Math.min(Date.now(), new Date(f.tot + 'T23:59:59').getTime())).toISOString() });
    setBezig(false); setR(x || { fout: true });
  };
  return (
    <>
      <h2>Auditlog</h2>
      <p className="sub">Wie deed wat en wanneer: bestanden verwijderd of gedeeld, postvakregels gemaakt, rechten gewijzigd, aangemeld. Microsoft bewaart dit 180 dagen. Iets van de laatste twee uur kan nog ontbreken.</p>
      <Card title="Zoeken" icon={FileSearch}>
        <div className="row">
          <div><label className="f">Wat zoek je?</label><select value={f.soort} onChange={(e) => s('soort')(e.target.value)}>{SOORT.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
          <div><label className="f">Van wie? (leeg = iedereen)</label><div className="row" style={{ margin: 0 }}><input type="text" value={f.user} placeholder="e-mailadres" onChange={(e) => s('user')(e.target.value)} /><div className="n"><Btn onClick={kiesGebruiker}>Kiezen</Btn></div></div></div>
        </div>
        <div className="row"><Field label="Van" type="date" value={f.van} onChange={s('van')} /><Field label="Tot en met" type="date" value={f.tot} onChange={s('tot')} /><Field label="Bevat (bijv. een bestandsnaam)" value={f.tekst} onChange={s('tekst')} /></div>
        <div className="btns" style={{ marginTop: 10 }}><Btn v="p" icon={Search} disabled={bezig || !f.van || !f.tot} onClick={zoek}>{bezig ? 'Zoeken...' : 'Zoeken'}</Btn></div>
        {bezig && <div className="hint">Microsoft doet hier soms een minuut of langer over.</div>}
      </Card>
      {bezig ? <Loading text="De auditlog doorzoeken..." /> : !r ? null : r.fout ? <Mislukt wat="De auditlog" opnieuw={zoek} /> : (
        <Card title={`Gevonden (${r.items.length})`} icon={FileSearch} right={r.items.length > 0 && <Btn s icon={Download} onClick={() => csv('Auditlog.csv', [['Wanneer', 'Wie', 'Wat', 'Waarop', 'Dienst', 'IP-adres', 'Gelukt', 'Details'], ...gevonden.map((i) => [dt(i.at), i.wie, i.wat, i.op_wat, i.dienst, i.ip, i.ok ? 'ja' : 'nee', [i.extra, i.details].filter(Boolean).join(' ')])])}>Exporteren</Btn>}>
          {r.uit && <Msg kind="warn">Het vastleggen staat bij deze klant uit, daarom is er niets te vinden. Zet het aan bij Secure Score of Tenanthardening (auditlog). Het geldt alleen voor wat daarna gebeurt.</Msg>}
          {r.vol && <Msg kind="warn">Er is meer dan 5000 keer iets gevonden. Kies een kortere periode of een gebruiker om alles te zien.</Msg>}
          {r.items.length > 0 && <SearchBox value={q} onChange={setQ} placeholder="Zoek in de uitkomst..." />}
          <table><thead><tr><th>Wanneer</th><th>Wie</th><th>Wat</th><th>Waarop</th></tr></thead><tbody>
            {toon.map((i) => <tr key={i.id} onClick={() => setOpen(open === i.id ? '' : i.id)} style={{ cursor: 'pointer' }}><td style={{ whiteSpace: 'nowrap' }}>{dt(i.at)}</td><td>{i.wie}<div className="hint" style={{ margin: 0 }}>{i.ip}</div></td>
              <td><b>{i.wat}</b> {!i.ok && <Chip k="r">mislukt</Chip>}<div className="hint" style={{ margin: 0 }}>{i.dienst}</div></td>
              <td style={{ wordBreak: 'break-word' }}>{i.op_wat || '-'}{open === i.id ? <div className="hint" style={{ margin: 0 }}>{[i.extra, i.details].filter(Boolean).join(' · ') || 'Geen verdere details.'} ({i.op})</div> : null}</td></tr>)}
            {!toon.length && <tr><td colSpan={4} className="hint">{r.items.length ? 'Niets gevonden met deze zoekterm.' : 'Niets gevonden in deze periode.'}</td></tr>}
          </tbody></table>
          {gevonden.length > toon.length && <div className="hint">De eerste 500 van {gevonden.length} regels. De export bevat alles.</div>}
        </Card>)}
    </>
  );
}

