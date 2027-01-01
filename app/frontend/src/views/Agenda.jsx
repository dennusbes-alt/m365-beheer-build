import { useEffect, useMemo, useState } from 'react';
import { CalendarDays, Eye, Plus, RefreshCw, Share2, Trash2 } from 'lucide-react';
import { act } from '../api.js';
import Mislukt from '../Mislukt.jsx';
import { Msg, ask, toast } from '../overlays.jsx';
import { getShared, getUsers, useApp } from '../store.jsx';
import AgendaOverig from './AgendaOverig.jsx';
import { AllesVink, Btn, Card, Check, Chip, Loading, SearchBox, useFilter, MAX_RIJEN, Meer } from '../ui.jsx';

// Wat Exchange toestaat (Set/Add-MailboxFolderPermission):
// - Gemachtigde (SharingPermissionFlags Delegate) alleen bij het recht Bewerker en alleen voor een persoon (niet Standaard/Anoniem/groepen/extern).
// - Privé-afspraken zien (CanViewPrivateItems) alleen samen met Gemachtigde.
// - Melding (SendNotificationToUser) alleen voor een persoon en bij Alleen beschikbaarheid, Beperkte details, Lezer, Auteur of Bewerker.
// - Anoniem kan alleen Geen toegang, Alleen beschikbaarheid, Beperkte details of Lezer krijgen. Standaard en Anoniem zijn niet te verwijderen.
const MELDING_ROLLEN = ['AvailabilityOnly', 'LimitedDetails', 'Reviewer', 'Author', 'Editor'];
const ANONIEM_ROLLEN = ['None', 'AvailabilityOnly', 'LimitedDetails', 'Reviewer'];
const SOORT = { shared: ['gedeeld', 'mu'], room: ['ruimte', 'b'], equipment: ['apparatuur', 'b'] };
const WIE_SOORT = {
  group: ['groep', 'b', 'Een groep kan geen gemachtigde zijn en krijgt geen melding'],
  external: ['extern', 'o', 'Iemand buiten de organisatie kan geen gemachtigde zijn'],
  orphan: ['verwijderd', 'r', 'Een gebruiker of groep die niet meer bestaat. Dit recht doet niets meer; verwijder het.'],
  unknown: ['onbekend', 'mu', 'Exchange kent deze vermelding niet als gebruiker of groep (bijv. een verwijderde gebruiker). Verwijder hem als hij niet meer nodig is.'],
};
const NAAM_SPECIAAL = { default: ['Standaard', 'iedereen in de organisatie zonder eigen recht'], anonymous: ['Anoniem', 'mensen buiten de organisatie (gepubliceerde agenda)'] };
const kanGemachtigde = (kind) => kind === 'user' || kind === 'unknown';
const kanMelding = (kind, role) => (kind === 'user' || kind === 'unknown') && MELDING_ROLLEN.includes(role);

// Een recht (rol + vlaggen) consistent houden: Gemachtigde -> Bewerker, privé -> Gemachtigde, ander recht -> geen Gemachtigde
function bijwerken(v, k, val) {
  const n = { ...v, [k]: val };
  if (k === 'delegate' && val) n.role = 'Editor';
  if (k === 'priv' && val) { n.delegate = true; n.role = 'Editor'; }
  if (n.role !== 'Editor') { n.delegate = false; n.priv = false; }
  if (!n.delegate) n.priv = false;
  if (!MELDING_ROLLEN.includes(n.role)) n.notify = false;
  return n;
}

function RolKeuze({ value, onChange, roles, anoniem, custom, style }) {
  const lijst = anoniem ? roles.filter((x) => ANONIEM_ROLLEN.includes(x.key)) : roles;
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} style={style}>
      {value === 'Custom' && <option value="Custom">Aangepast{custom ? `: ${custom}` : ''}</option>}
      {value !== 'Custom' && !lijst.some((x) => x.key === value) && <option value={value}>{value}</option>}
      {lijst.map((x) => <option key={x.key} value={x.key} title={x.label}>{x.label.split(' - ')[0]}</option>)}
    </select>
  );
}

const rolUitleg = (roles, role, custom) => (role === 'Custom' ? `Aangepaste rechten: ${custom || 'onbekend'}` : ((roles.find((r) => r.key === role) || {}).label || '').split(' - ')[1] || '');

function Vlag({ mag, waarom, checked, onChange }) {
  if (!mag) return <span className="hint" style={{ margin: 0, cursor: 'help' }} title={waarom}>n.v.t.</span>;
  return <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />;
}

export default function Agenda() {
  const { info } = useApp();
  const roles = info.roles || [];
  const [items, setItems] = useState(null);
  const [q, setQ] = useState('');
  const [vink, setVink] = useState([]);
  const [huidig, setHuidig] = useState(null);
  const [rechten, setRechten] = useState(null);
  const [map, setMap] = useState('');
  const [wieSoort, setWieSoort] = useState('u');
  const [wie, setWie] = useState('');
  const [bulk, setBulk] = useState({ role: 'Reviewer', delegate: false, priv: false, notify: false });
  const [mut, setMut] = useState(false);
  const [wijzig, setWijzig] = useState({});   // aangepaste rechten in de lijst (nog niet opgeslagen)
  const [nieuw, setNieuw] = useState(null);   // iemand toevoegen aan de open agenda

  // Elk adres maar één keer: een gedeeld postvak is ook een gebruiker in Entra. Dubbele sleutels lieten React bij zoeken
  // oude rijen staan (zoeken leek niets te doen). Een latere vermelding (gedeeld/ruimte) gaat voor 'gebruiker'.
  const uniek = (l) => {
    const m = new Map();
    l.forEach((i) => { const k = (i.v || '').toLowerCase(); if (k && (!m.has(k) || i.k !== 'user')) m.set(k, i); });
    return [...m.values()].sort((a, b) => (a.l || '').localeCompare(b.l || '', 'nl', { sensitivity: 'base' }));
  };
  const lijstLaden = async (fresh) => {
    const d = await act('cal.mailboxes', { fresh: !!fresh }, { quiet: !fresh });
    if (d && d.mailboxes) return setItems(uniek(d.mailboxes.map((x) => ({ v: x.mail, l: x.name, s: x.mail, k: x.kind }))));
    // Terugval: personen en gedeelde postvakken uit de algemene lijsten
    return Promise.all([getUsers(), getShared()]).then(([u, s]) => setItems(uniek([
      ...u.filter((x) => !x.guest).map((x) => ({ v: x.upn, l: x.name, s: x.upn, k: 'user' })),
      ...s.map((x) => ({ v: x.mail, l: x.name, s: x.mail, k: 'shared' })),
    ]))).catch(() => setItems([]));
  };
  useEffect(() => { if (info.exo !== false) lijstLaden(false); }, [info.exo]);
  const shown = useFilter(items || [], q, (i) => [i.l, i.s, (SOORT[i.k] || [])[0]]);
  const mensen = useMemo(() => (items || []).filter((i) => i.k === 'user').map((i) => [`${i.l} (${i.v})`, i.v]), [items]);
  const naarAdres = (t) => { const x = mensen.find((p) => p[0] === t); return x ? x[1] : t.trim(); };

  if (info.exo === false) return <><h2>Agendarechten</h2><Msg kind="err">Exchange Online is niet verbonden bij deze klant. Agendarechten zijn niet beschikbaar.</Msg></>;
  if (!items) return <Loading text="Agenda's ophalen..." />;

  const laad = async (m) => {
    setHuidig(m); setRechten(null); setWijzig({}); setNieuw(null);
    const d = await act('cal.get', { mailbox: m }, { msg: 'Rechten ophalen...' });
    setRechten(d ? d.rights : false); setMap(d?.folder || '');   // false = ophalen mislukt
  };
  const meld = (d, wat) => {
    if (d?.errors?.length) toast(`${wat}: ${d.done} gelukt, ${d.errors.length} niet gelukt. ${d.errors.slice(0, 3).join('; ')}`, 'e');
  };

  const toewijzen = async () => {
    if (!vink.length) return toast("Vink eerst een of meer agenda's aan.", 'e');
    if (mut && vink.length < 2) return toast("Vink minimaal twee agenda's aan voor onderlinge rechten.", 'e');
    let w = wieSoort;
    if (!mut && wieSoort === 'u') {
      w = naarAdres(wie);
      if (!w) return toast('Kies of typ een persoon of groep.', 'e');
    }
    const label = ((roles.find((r) => r.key === bulk.role) || {}).label || bulk.role).split(' - ')[0];
    const t = mut ? `Onderling tussen ${vink.length} agenda's` : `${w === 'Default' ? 'Standaard (iedereen)' : w === 'Anonymous' ? 'Anoniem' : w} op ${vink.length} agenda('s)`;
    const persoon = mut || wieSoort === 'u';
    const extra = persoon ? [bulk.delegate && 'als gemachtigde', bulk.priv && 'met privé-afspraken', bulk.notify && 'met melding'].filter(Boolean).join(', ') : '';
    if (!await ask(`Recht '${label}'${extra ? ` (${extra})` : ''} toewijzen?\n\n${t}`, 'Toewijzen')) return;
    const d = await act('cal.set', { targets: vink, who: w, role: bulk.role, delegate: persoon && bulk.delegate, priv: persoon && bulk.priv, mutual: mut, notify: persoon && bulk.notify },
      { msg: 'Rechten instellen...' });
    meld(d, 'Toewijzen');
    if (d && huidig && vink.some((x) => x.toLowerCase() === huidig.toLowerCase())) laad(huidig);
  };

  const toevoegen = async () => {
    const w = naarAdres(nieuw.wie || '');
    if (!w) return toast('Kies of typ een persoon of groep.', 'e');
    if (w.toLowerCase() === huidig.toLowerCase()) return toast('De eigenaar heeft altijd al volledige toegang tot de eigen agenda.', 'e');
    if ((rechten || []).some((r) => r.key.toLowerCase() === w.toLowerCase()) && !await ask(`${w} heeft al een recht op deze agenda. Vervangen?`, 'Vervangen')) return;
    const d = await act('cal.set', { targets: [huidig], who: w, role: nieuw.role, delegate: nieuw.delegate, priv: nieuw.priv, notify: nieuw.notify }, { msg: `Recht voor ${w} toevoegen...` });
    if (d) { setNieuw(null); laad(huidig); }
  };

  const bulkSpeciaal = !mut && wieSoort !== 'u';

  return (
    <>
      <h2>Agendarechten</h2>
      <p className="sub">Klik op een agenda om te zien wie er welke rechten heeft en om ze te wijzigen. Vink agenda's aan om in één keer rechten toe te wijzen.</p>
      <div className="cols">
        <Card title="Agenda's" icon={CalendarDays} right={<>
          {vink.length ? <Btn s onClick={() => setVink([])}>{vink.length} aangevinkt · wissen</Btn> : null}
          <Btn s icon={RefreshCw} onClick={() => lijstLaden(true)} title="Lijst vernieuwen" /></>}>
          <SearchBox value={q} onChange={setQ} placeholder="Zoek persoon, gedeeld postvak of ruimte..." />
          <AllesVink ids={shown.slice(0, MAX_RIJEN).map((i) => i.v)} value={vink} onChange={setVink} label={q ? 'Alle gevonden selecteren' : 'Alles selecteren'} />
          <div className="list" style={{ maxHeight: 'calc(100vh - 360px)' }}>
            {shown.slice(0, MAX_RIJEN).map((i) => (
              <div key={i.v} className={'li' + (huidig === i.v ? ' on' : '')}>
                <input type="checkbox" checked={vink.includes(i.v)} onChange={(e) => setVink((x) => (e.target.checked ? [...x, i.v] : x.filter((y) => y !== i.v)))} />
                <span className="m" onClick={() => laad(i.v)}><b>{i.l} {SOORT[i.k] && <Chip k={SOORT[i.k][1]}>{SOORT[i.k][0]}</Chip>}</b><small>{i.s}</small></span>
                <Btn s icon={Eye} onClick={() => laad(i.v)} title="Rechten bekijken" />
              </div>
            ))}
            <Meer totaal={shown.length} />
          </div>
        </Card>
        <div>
          <Card title={huidig ? `Huidige rechten op ${huidig}` : 'Huidige rechten'} icon={Eye}
            right={huidig && <Btn s icon={RefreshCw} onClick={() => laad(huidig)} title="Opnieuw ophalen bij Microsoft" />}>
            {!huidig ? <div className="hint">Kies links een agenda.</div> : rechten === false ? <Mislukt wat="De agendarechten" opnieuw={() => laad(huidig)} /> : !rechten ? <Loading /> : (
              <>
                {map && <div className="hint" style={{ marginTop: 0 }}>Agendamap: {map} · zo staat het nu in Exchange.</div>}
                <table>
                  <thead><tr style={{ whiteSpace: 'nowrap' }}><th>Wie</th><th>Recht</th>
                    <th title="Ontvangt vergaderverzoeken en kan namens de eigenaar reageren. Alleen voor een persoon, en alleen met het recht Bewerker (wordt vanzelf gekozen).">Gemachtigde</th>
                    <th title="Ziet ook afspraken die als privé zijn gemarkeerd. Alleen voor een gemachtigde (wordt vanzelf aangevinkt).">Privé-items</th><th /></tr></thead>
                  <tbody>
                    {rechten.map((r) => {
                      const id = r.key + '|' + r.name;
                      const w = wijzig[id];
                      const v = w || { role: r.role, delegate: r.delegate, priv: r.priv, notify: false };
                      const zet = (k, val) => setWijzig((o) => ({ ...o, [id]: bijwerken(v, k, val) }));
                      const anders = w && (w.role !== r.role || w.delegate !== r.delegate || w.priv !== r.priv);
                      const bewaar = async () => {
                        if (v.role === 'Custom') return toast('Kies een recht uit de lijst.', 'e');
                        const d = await act('cal.set', { targets: [huidig], who: r.key, role: v.role, delegate: v.delegate, priv: v.priv, notify: v.notify },
                          { msg: `Rechten van ${r.name} opslaan...` });
                        if (d) laad(huidig);
                      };
                      const sp = NAAM_SPECIAAL[r.kind];
                      const ws = WIE_SOORT[r.kind];
                      const waarom = r.special ? 'Kan niet bij Standaard of Anoniem' : ws ? ws[2] : '';
                      return (
                        <tr key={id}>
                          <td>
                            {sp ? <><b>{sp[0]}</b><div className="hint" style={{ margin: 0 }}>{sp[1]}</div></>
                              : <>{r.name} {ws && <Chip k={ws[1]} title={ws[2]}>{ws[0]}</Chip>}{r.key !== r.name && <div className="hint" style={{ margin: 0 }}>{r.key}</div>}</>}
                          </td>
                          <td>
                            <RolKeuze value={v.role} onChange={(x) => zet('role', x)} roles={roles} anoniem={r.kind === 'anonymous'} custom={r.rightsText} style={{ minWidth: 160 }} />
                            <div className="hint" style={{ margin: 0, maxWidth: 260 }}>{rolUitleg(roles, v.role, r.rightsText)}</div>
                          </td>
                          <td><Vlag mag={kanGemachtigde(r.kind)} waarom={waarom} checked={v.delegate} onChange={(x) => zet('delegate', x)} /></td>
                          <td><Vlag mag={kanGemachtigde(r.kind)} waarom={waarom} checked={v.priv} onChange={(x) => zet('priv', x)} /></td>
                          <td className="r" style={{ whiteSpace: 'nowrap', width: 1 }}>
                            {anders ? (
                              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
                                {kanMelding(r.kind, v.role) && (
                                  <label className="chk n" style={{ display: 'inline-flex' }} title="Bij opslaan een e-mail naar de persoon sturen dat de agenda met hem of haar gedeeld is">
                                    <input type="checkbox" checked={v.notify} onChange={(e) => zet('notify', e.target.checked)} />melding</label>
                                )}
                                <span><Btn s v="p" onClick={bewaar}>Opslaan</Btn> <Btn s onClick={() => setWijzig((o) => { const n = { ...o }; delete n[id]; return n; })}>Annuleren</Btn></span>
                              </div>
                            ) : !r.special && <Btn s v="dl" icon={Trash2} onClick={async () => {
                              if (await ask(`Rechten van ${r.name} op ${huidig} verwijderen?`, 'Verwijderen', true) && await act('cal.remove', { mailbox: huidig, users: [r.key] })) laad(huidig);
                            }} title="Verwijderen" />}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {nieuw ? (
                  <div className="row" style={{ marginTop: 10, gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <input type="text" list="ag_dl" value={nieuw.wie} onChange={(e) => setNieuw({ ...nieuw, wie: e.target.value })} placeholder="Persoon of groep (naam of e-mailadres)" style={{ flex: '1 1 220px' }} autoFocus />
                    <RolKeuze value={nieuw.role} onChange={(x) => setNieuw(bijwerken(nieuw, 'role', x))} roles={roles} />
                    <Check checked={nieuw.delegate} onChange={(x) => setNieuw(bijwerken(nieuw, 'delegate', x))}>Gemachtigde</Check>
                    <Check checked={nieuw.priv} onChange={(x) => setNieuw(bijwerken(nieuw, 'priv', x))}>Privé-items</Check>
                    {MELDING_ROLLEN.includes(nieuw.role) && <Check checked={nieuw.notify} onChange={(x) => setNieuw({ ...nieuw, notify: x })}>Melding sturen</Check>}
                    <span style={{ display: 'inline-flex', gap: 6, flex: '0 0 auto' }}><Btn s v="p" onClick={toevoegen}>Toevoegen</Btn><Btn s onClick={() => setNieuw(null)}>Annuleren</Btn></span>
                  </div>
                ) : <Btn s icon={Plus} style={{ marginTop: 10 }} onClick={() => setNieuw({ wie: '', role: 'Reviewer', delegate: false, priv: false, notify: false })}>Iemand toevoegen aan deze agenda</Btn>}
                <div className="hint">Gemachtigde en Privé-items kunnen alleen bij een persoon; aanvinken zet het recht vanzelf op Bewerker. Een melding (e-mail dat de agenda gedeeld is) kies je bij het opslaan.
                  Standaard geldt voor iedereen in de organisatie zonder eigen recht en Anoniem voor mensen buiten de organisatie; die twee kun je niet verwijderen, wel op Geen toegang zetten.</div>
              </>
            )}
          </Card>
          {huidig && <AgendaOverig key={huidig} postvak={huidig} />}
          <Card title={`Rechten toewijzen aan aangevinkte agenda's (${vink.length})`} icon={Share2}>
            <Check checked={mut} onChange={setMut}>Onderling: alle aangevinkte agenda's krijgen dit recht op elkaars agenda</Check>
            {!mut && (
              <>
                <div className="row" style={{ marginBottom: 6 }}>
                  {[['u', 'Persoon of groep'], ['Default', 'Standaard (iedereen)'], ['Anonymous', 'Anoniem']].map(([k, l]) => (
                    <label key={k} className="chk n"><input type="radio" checked={wieSoort === k} onChange={() => {
                      setWieSoort(k);
                      if (k === 'Anonymous') setBulk((b) => (ANONIEM_ROLLEN.includes(b.role) ? b : bijwerken(b, 'role', 'AvailabilityOnly')));
                    }} />{l}</label>
                  ))}
                </div>
                {wieSoort === 'u' && <input type="text" list="ag_dl" value={wie} onChange={(e) => setWie(e.target.value)} placeholder="Typ een naam of e-mailadres..." />}
              </>
            )}
            <datalist id="ag_dl">{mensen.map((p) => <option key={p[1]} value={p[0]} />)}</datalist>
            <label className="f">Recht</label>
            <RolKeuze value={bulk.role} onChange={(x) => setBulk(bijwerken(bulk, 'role', x))} roles={roles} anoniem={!mut && wieSoort === 'Anonymous'} style={{ width: '100%' }} />
            <div className="hint" style={{ margin: '2px 0 6px' }}>{rolUitleg(roles, bulk.role)}</div>
            {!bulkSpeciaal ? (
              <>
                <Check checked={bulk.delegate} onChange={(x) => setBulk(bijwerken(bulk, 'delegate', x))}>Gemachtigde: ontvangt ook vergaderverzoeken (zet het recht op Bewerker; alleen voor een persoon)</Check>
                <Check checked={bulk.priv} onChange={(x) => setBulk(bijwerken(bulk, 'priv', x))} className="ind">Privé-afspraken kunnen zien</Check>
                {MELDING_ROLLEN.includes(bulk.role) && (
                  <Check checked={bulk.notify} onChange={(x) => setBulk({ ...bulk, notify: x })}>Melding naar de persoon sturen
                    <div className="hint" style={{ margin: 0 }}>De persoon krijgt een e-mail dat de agenda met hem of haar gedeeld is (niet bij een groep).</div></Check>
                )}
              </>
            ) : <div className="hint">Gemachtigde, privé-items en melding kunnen niet bij {wieSoort === 'Default' ? 'Standaard' : 'Anoniem'}.</div>}
            <Btn v="p" icon={Share2} onClick={toewijzen} disabled={!vink.length}>Rechten toewijzen</Btn>
          </Card>
        </div>
      </div>
    </>
  );
}
