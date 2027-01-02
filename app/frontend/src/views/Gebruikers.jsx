import { useEffect, useMemo, useState } from 'react';
import { startTab } from '../store.jsx';
import { inAutotask } from '../KoppelVensters.jsx';
import { ShieldCheck, ArchiveRestore, History, ListFilter, UserCheck, UserX, Globe2, AtSign, Ban, Cloud, ExternalLink, FileText, Fingerprint, IdCard, KeyRound, LockKeyhole, LogIn, LogOut, Mailbox, Plus, RefreshCw, Save, Trash2, Unlock, UserPlus, Users, X, SearchX } from 'lucide-react';
import { act, api } from '../api.js';
import Mislukt from '../Mislukt.jsx';
import { Msg, ask, askType, openModal, toast } from '../overlays.jsx';
import { toonKlus } from '../Klus.jsx';
import MedewerkersRapport from './MedewerkersRapport.jsx';
import Rollen from './Rollen.jsx';
import { Aanmeldingen, Leidinggevende, PostvakExtra, gastUitnodigen, toegangspas, verwijderdeGebruikers } from './M365Extra.jsx';
import { clearCache, doorgeven, getShared, getSkus, getUsers, useApp, useVers } from '../store.jsx';
import { Kpi, KopTegels } from '../Rijk.jsx';
import { AllesVink, Avatar, Btn, Card, Check, Chip, Field, Loading, Picker, SearchBox, Tabs, useFilter, MAX_RIJEN, Meer, Leeg, Vernieuw } from '../ui.jsx';

export const freeTxt = (s) => (s.kind === 'gratis' && s.total >= 1000 ? <Chip>geen limiet</Chip>
  : s.free < 0 ? <><b style={{ color: 'var(--rd)' }}>{s.free}</b> {s.warning > 0 || s.suspended > 0 ? <Chip k="o" title="Eenheden van een aflopend of geschorst abonnement: verlengen in plaats van bijbestellen">abonnement loopt af</Chip> : <Chip k="r">tekort</Chip>}</>
    : s.free === 0 ? <><b style={{ color: 'var(--or)' }}>0</b> <Chip k="o">op</Chip></>
      : <b style={{ color: 'var(--gr)' }}>{s.free}</b>);

export const typeChip = (t) => <Chip k={t === 'Dynamisch' || t === 'Overig' ? 'o' : ''}>{t}</Chip>;

export default function Gebruikers() {
  const [users, setUsers] = useState(null);
  // Vanuit de zoekbalk bovenin: direct de gevonden gebruiker openen
  const [start] = useState(() => { const z = doorgeven.zoek; if (z && z.soort === 'user') { delete doorgeven.zoek; return z; } return null; });
  const [q, setQ] = useState(start ? start.q : '');
  const [toon, setToon] = useState('alle');
  const [sel, setSel] = useState(start ? start.id : null);
  const laad = (fresh) => getUsers(fresh).then(setUsers).catch(() => setUsers([]));
  useVers('users', setUsers);
  useEffect(() => { getSkus().catch(() => {}); laad(false); }, []);
  useEffect(() => {   // vanuit een koppeling (bijv. Autotask-contactpersoon): één exacte treffer op e-mail of naam direct openen
    if (!users || !start || start.id) return;
    const z = String(start.q || '').toLowerCase();
    const t = users.filter((x) => [x.upn, x.mail, x.name].some((w) => String(w || '').toLowerCase() === z));
    if (t.length === 1) setSel(t[0].id);
  }, [users]); // eslint-disable-line react-hooks/exhaustive-deps
  const [vink, setVink] = useState([]);
  const gefilterd = useFilter(users || [], q, (u) => [u.name, u.upn, u.title, u.dept]);
  const lijst = gefilterd.filter((u) => toon === 'alle' || (toon === 'gast' ? u.guest : toon === 'blok' ? !u.on : !u.lic.length && !u.guest));
  const zichtbaar = lijst.slice(0, MAX_RIJEN);
  const alles = zichtbaar.length > 0 && zichtbaar.every((u) => vink.includes(u.id));
  const naBulk = () => setVink([]);
  const naKlus = () => { clearCache('users', 'skus'); laad(true); };   // M12: pas als de klus klaar is, niet bij het sluiten van het venster

  return (
    <>
      <h2 style={{ display: 'flex', alignItems: 'center', gap: 10 }}>Gebruikers beheren
        <span className="btns" style={{ marginLeft: 'auto' }}><Btn s icon={UserPlus} onClick={async () => { if (await gastUitnodigen()) laad(true); }}>Gast uitnodigen</Btn><Btn s icon={ArchiveRestore} onClick={async () => { if (await verwijderdeGebruikers()) laad(true); }}>Verwijderde gebruikers</Btn><Btn s icon={FileText} onClick={() => openModal((close) => <MedewerkersRapport close={close} />, { xl: true })}>Rapport actieve medewerkers</Btn></span></h2>
      <p className="sub">Kies een gebruiker om gegevens, aliassen, groepen, licenties, OneDrive, gedeelde postvakken en MFA aan te passen. Vink gebruikers aan voor acties op meerdere tegelijk.</p>
      {users && <KopTegels>
        <Kpi icon={Users} n={users.length} l="Alle gebruikers" s={`${users.filter((u) => u.on && !u.guest).length} actieve medewerkers`} k="c" on={toon === 'alle'} onClick={() => setToon('alle')} />
        <Kpi icon={Ban} n={users.filter((u) => !u.on).length} l="Geblokkeerd" s="aanmelden uitgeschakeld" k={users.some((u) => !u.on) ? 'o' : 'g'} on={toon === 'blok'} onClick={() => setToon(toon === 'blok' ? 'alle' : 'blok')} />
        <Kpi icon={KeyRound} n={users.filter((u) => !u.lic.length && !u.guest).length} l="Zonder licentie" s="geen gasten" k="p" on={toon === 'zonder'} onClick={() => setToon(toon === 'zonder' ? 'alle' : 'zonder')} />
        <Kpi icon={Globe2} n={users.filter((u) => u.guest).length} l="Gasten" s="externe accounts" k="b" on={toon === 'gast'} onClick={() => setToon(toon === 'gast' ? 'alle' : 'gast')} />
      </KopTegels>}
      {vink.length > 0 && <BulkBalk ids={vink} users={users || []} inBeeld={lijst} onKlaar={naBulk} naKlus={naKlus} onLeeg={() => setVink([])} onAlleenBeeld={setVink} />}
      <div className="cols">
        <div className="sticky">
          <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, e-mailadres, functie..." autoFocus />
          <div className="filters" style={{ margin: '8px 0 0' }}>
            {[['alle', 'Alle'], ['blok', 'Geblokkeerd'], ['zonder', 'Zonder licentie'], ['gast', 'Gasten']].map(([k, l]) => (
              <button key={k} className={toon === k ? 'on' : ''} onClick={() => setToon(k)}>{l}</button>
            ))}
            <button style={{ marginLeft: 'auto' }} title="Lijst opnieuw ophalen bij Microsoft" onClick={(e) => { const b = e.currentTarget; b.classList.add('draait'); b.disabled = true; laad(true).finally(() => { b.classList.remove('draait'); b.disabled = false; }); }}><RefreshCw size={13} />Vernieuwen</button>
          </div>
          <div className="list" style={{ maxHeight: 'calc(100vh - 360px)' }}>
            {users && zichtbaar.length > 0 && (
              <label className="li" style={{ background: 'var(--bg)', fontSize: 12.5, color: 'var(--mu)' }}>
                <input type="checkbox" checked={alles} onChange={(e) => setVink(e.target.checked ? [...new Set([...vink, ...zichtbaar.map((u) => u.id)])] : vink.filter((x) => !zichtbaar.some((u) => u.id === x)))} />
                <span className="m">Alles in deze lijst selecteren ({zichtbaar.length})</span>
              </label>
            )}
            {!users ? <Loading /> : zichtbaar.map((u) => (
              <div key={u.id} className={'li ' + (u.id === sel ? 'on ' : '') + (u.on ? '' : 'grey')} onClick={() => setSel(u.id)}>
                <input type="checkbox" checked={vink.includes(u.id)} onClick={(e) => e.stopPropagation()}
                  onChange={(e) => setVink((v) => (e.target.checked ? [...v, u.id] : v.filter((x) => x !== u.id)))} />
                <Avatar name={u.name} size={32} />
                <span className="m"><b>{u.name}</b><small>{u.upn}</small></span>
                {!u.on && <Chip k="r">geblokkeerd</Chip>}
                {u.guest && <Chip k="mu">gast</Chip>}
                {u.sync && <Chip k="mu" title="Komt uit de Active Directory van de klant (eigen server)">AD</Chip>}
              </div>
            ))}
            {users && !lijst.length && <Leeg klein icon={SearchX} titel={q ? `Niemand gevonden voor '${q}'` : 'Niemand in deze selectie'} uitleg="Zoek op voornaam, achternaam, e-mailadres of functie.">
              <Btn s onClick={() => { setQ(''); setToon('alle'); }}>Iedereen tonen</Btn></Leeg>}
            <Meer totaal={users ? lijst.length : 0} />
          </div>
          <div className="count">{users ? `${lijst.length} van ${users.length} gebruikers` : ''}</div>
        </div>
        <div>{sel ? <Detail key={sel} id={sel} onChanged={() => laad(true)} /> : <div className="card muted"><Users size={18} />Kies links een gebruiker.</div>}</div>
      </div>
    </>
  );
}

function Detail({ id, onChanged }) {
  const { info } = useApp();
  const [u, setU] = useState(null);
  const [tab, setTab] = useState(() => startTab('users-detail', 'gegevens'));
  const open = async () => {
    const d = await act('user.get', { id }, { msg: 'Gebruiker ophalen...' });
    if (d) {
      setU(d);
      // Postvakrechten alvast op de achtergrond ophalen: het tabblad staat dan direct klaar
      if (info.exo !== false) setTimeout(() => api('group.members', { type: 'Gedeeld postvak', mail: d.mail || d.upn }, { quiet: true }).catch(() => {}), 400);
    }
  };
  useEffect(() => { open(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!u) return <Loading />;
  const herlaad = async (lijstOok) => { await open(); if (lijstOok) { clearCache('users'); onChanged(); } };

  const revoke = async () => { if (await ask(`Alle sessies van ${u.name} afmelden? De gebruiker moet overal opnieuw inloggen.`, 'Afmelden', true)) act('user.revoke', { id }); };
  const blok = async () => {
    if (u.on && !await ask(`Aanmelden blokkeren voor ${u.name} en alle sessies intrekken?`, 'Blokkeren', true)) return;
    if (await act('user.block', { id, blocked: u.on })) herlaad(true);
  };
  // Een gast heeft hier geen postvak en geen OneDrive: die tabbladen geven alleen fouten
  const tabs = [['gegevens', 'Gegevens', IdCard], ['alias', 'Aliassen', AtSign], ['groepen', 'Groepen', Users],
    ['lic', 'Licenties', KeyRound], ['onedrive', 'OneDrive', Cloud], ['shared', 'Gedeelde postvakken', Mailbox], ['rechten', 'Postvakrechten', LockKeyhole], ['postvak', 'Regels en telefoons', ListFilter], ['mfa', 'Beveiliging (MFA)', Fingerprint], ['rollen', 'Beheerdersrollen', ShieldCheck], ['aanmeld', 'Aanmeldingen', History]]
    .filter(([k]) => !u.guest || !['alias', 'onedrive', 'shared', 'rechten', 'postvak'].includes(k));
  const nu = tabs.some(([k]) => k === tab) ? tab : 'gegevens';
  const T = { gegevens: Gegevens, alias: Aliassen, groepen: Groepen, lic: Lic, onedrive: OneDrive, shared: Gedeeld, rechten: PostvakRechten, mfa: Mfa, rollen: Rollen, postvak: PostvakExtra, aanmeld: Aanmeldingen }[nu];
  return (
    <>
      <div className="card">
        <div className="headrow">
          <Avatar name={u.name} size={48} />
          <div className="m">
            <h3>{u.name}</h3>
            <div className="hint" style={{ margin: 0 }}>{u.upn} {u.on ? <Chip k="g">actief</Chip> : <Chip k="r">geblokkeerd</Chip>}{u.title && <> · {u.title}</>}</div>
          </div>
          <div className="btns">
            <Btn icon={ExternalLink} onClick={() => inAutotask(u, info)} title="Contactpersoon in Autotask, met bedrijf en open tickets">In Autotask</Btn>
            <Btn icon={KeyRound} onClick={() => wachtwoordReset(u)}>Wachtwoord opnieuw instellen</Btn>
            <Btn icon={LogOut} onClick={revoke}>Sessies afmelden</Btn>
            <Btn v={u.on ? 'dl' : 'p'} icon={u.on ? Ban : Unlock} onClick={blok}>{u.on ? 'Aanmelden blokkeren' : 'Aanmelden toestaan'}</Btn>
          </div>
        </div>
      </div>
      <div className="card">
        <Tabs value={nu} onChange={setTab} tabs={tabs} />
        {u.sync && ['gegevens', 'alias'].includes(nu) && <Msg kind="info">{u.name} komt uit de <b>Active Directory van de klant</b> (eigen server). {nu === 'alias' ? 'E-mailadressen wijzig je meestal daar' : 'Naam, functie, telefoon en inlognaam wijzig je daar'}; na de synchronisatie (meestal binnen een half uur) staat het ook in Microsoft 365. Ook blokkeren en een nieuw wachtwoord gaan bij zo&apos;n account meestal via de eigen server.</Msg>}
        <T u={u} info={info} herlaad={herlaad} />
      </div>
    </>
  );
}

function Gegevens({ u, info, herlaad }) {
  const [lp0, dom0] = u.upn.split('@');
  const [f, setF] = useState({ name: u.name, given: u.given, sur: u.sur, title: u.title, dept: u.dept, office: u.office, mobile: u.mobile, phone: u.phone || '', lp: lp0, dom: dom0 });
  const s = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const doms = info.domains.some((d) => d.id === dom0) ? info.domains : [...info.domains, { id: dom0 }];
  const opslaan = async () => {
    if (!f.name.trim()) return toast('Weergavenaam mag niet leeg zijn.', 'e');
    // Alleen wat echt gewijzigd is: bij beheerders en gesynchroniseerde accounts weigert Microsoft anders alles om één veld (bijv. mobiel)
    const b = { id: u.id, ...Object.fromEntries(['name', 'given', 'sur', 'title', 'dept', 'office', 'mobile', 'phone'].filter((k) => (f[k] || '').trim() !== (u[k] || '').trim()).map((k) => [k, f[k]])) };
    const nu = f.lp.trim() + '@' + f.dom;
    if (nu.toLowerCase() !== u.upn.toLowerCase()) {
      if (!await ask(`Inlognaam wijzigen van ${u.upn} naar ${nu}?\n\nDe gebruiker moet daarna met het nieuwe adres inloggen.`)) return;
      b.upn = nu;
    }
    if (Object.keys(b).length === 1) return toast('Er is niets gewijzigd.');
    if (await act('user.update', b, { msg: 'Opslaan...' })) herlaad(true);
  };
  return (
    <>
      <div className="row"><Field label="Weergavenaam" value={f.name} onChange={s('name')} /><Field label="Voornaam" value={f.given} onChange={s('given')} /><Field label="Achternaam" value={f.sur} onChange={s('sur')} /></div>
      <label className="f">Inlognaam (e-mailadres)</label>
      <div className="row"><input type="text" value={f.lp} onChange={(e) => s('lp')(e.target.value)} />
        <select value={f.dom} onChange={(e) => s('dom')(e.target.value)}>{doms.map((d) => <option key={d.id}>{d.id}</option>)}</select></div>
      <div className="row"><Field label="Functie" value={f.title} onChange={s('title')} /><Field label="Afdeling" value={f.dept} onChange={s('dept')} /></div>
      <div className="row"><Field label="Kantoorlocatie" value={f.office} onChange={s('office')} /><Field label="Mobiel" value={f.mobile} onChange={s('mobile')} /><Field label="Vast nummer" value={f.phone} onChange={s('phone')} /></div>
      <Leidinggevende u={u} />
      <div className="hint">Verandert de inlognaam, dan moet de gebruiker met het nieuwe adres inloggen. Het oude adres wordt in Exchange vaak als alias bewaard.</div>
      <div style={{ marginTop: 14 }}><Btn v="p" icon={Save} disabled={u.sync} title={u.sync ? 'Komt uit de Active Directory van de klant: wijzig het daar' : undefined} onClick={opslaan}>Opslaan</Btn></div>
    </>
  );
}

// Het adres is al in gebruik: laten zien bij wie, en aanbieden om het te verplaatsen
function AdresBezet({ x, naar, close }) {
  return (
    <>
      <h3>{x.alias} is al in gebruik</h3>
      <Msg kind="warn"><span>Het adres hoort nu bij <b>{x.name}</b> ({x.kind}{x.on === false ? ', aanmelden geblokkeerd' : ''}) en is daar {x.primary ? 'het primaire adres' : 'een alias'}. Een adres kan maar op één plek staan.</span></Msg>
      {x.can ? (
        <>
          <div><b>Verplaatsen naar {naar} betekent:</b></div>
          <ul>
            <li>Nieuwe e-mail aan {x.alias} komt voortaan bij {naar} binnen.</li>
            {x.primary && x.next && <li>{x.name} krijgt {x.next} als primair adres.</li>}
            {x.login && <li>De inlognaam van {x.name} verandert naar een onmicrosoft.com-adres, omdat {x.alias} nu de inlognaam is.</li>}
            <li>Bestaande e-mail van {x.name} blijft staan.</li>
          </ul>
        </>) : <div>Verplaatsen kan hier niet. {x.why}</div>}
      <div className="foot">
        <button type="button" className={`btn${x.can ? '' : ' p'}`} onClick={() => close(false)}>{x.can ? 'Annuleren' : 'Sluiten'}</button>
        {x.can && <button type="button" className="btn p" onClick={() => close(true)}>Verplaatsen</button>}
      </div>
    </>);
}

function Aliassen({ u, info, herlaad }) {
  const [lp, setLp] = useState('');
  const [dom, setDom] = useState(info.defaultDomain);
  const run = async (action, alias) => {
    const r = await act('user.alias', { upn: u.upn, action, alias }, action === 'move' ? { msg: 'Adres verplaatsen...' } : undefined);
    if (r?.conflict) { if (await openModal((close) => <AdresBezet x={r.conflict} naar={u.name} close={close} />)) run('move', alias); } else if (r) { setLp(''); herlaad(); }
  };
  return (
    <>
      {info.exo === false && <Msg kind="warn">Exchange Online is niet verbonden: aliassen aanpassen werkt niet.</Msg>}
      <table>
        <thead><tr><th>E-mailadres</th><th /></tr></thead>
        <tbody>
          {u.aliases.map((a) => (
            <tr key={a.addr}>
              <td>{a.addr} {a.primary && <Chip k="g">primair</Chip>}</td>
              <td className="r">{!a.primary && <div className="btns" style={{ justifyContent: 'flex-end' }}>
                <Btn s onClick={() => run('primary', a.addr)}>Primair maken</Btn>
                <Btn s v="dl" icon={Trash2} onClick={async () => { if (await ask(`Alias ${a.addr} verwijderen?`, 'Verwijderen', true)) run('remove', a.addr); }}>Verwijderen</Btn>
              </div>}</td>
            </tr>
          ))}
          {!u.aliases.length && <tr><td colSpan={2} className="hint">Geen adressen (geen mailbox?)</td></tr>}
        </tbody>
      </table>
      <label className="f">Alias toevoegen</label>
      <div className="row">
        <input type="text" value={lp} placeholder="naam" onChange={(e) => setLp(e.target.value)} />
        <select value={dom} onChange={(e) => setDom(e.target.value)}>{info.domains.map((d) => <option key={d.id}>{d.id}</option>)}</select>
        <div className="n"><Btn v="p" icon={Plus} disabled={!lp.trim()} onClick={() => run('add', lp.trim() + '@' + dom)}>Toevoegen</Btn></div>
      </div>
    </>
  );
}

function Groepen({ u }) {
  const [d, setD] = useState(null);
  const laad = async () => { const r = await act('user.groups', { id: u.id }, { msg: 'Groepen ophalen...' }); setD(r || { fout: true }); };
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading />;
  if (d.fout) return <Mislukt wat="De groepen" opnieuw={() => { setD(null); laad(); }} />;
  const mijn = new Set(d.groups.map((g) => g.id));
  const rest = d.all.filter((g) => g.edit && !mijn.has(g.id));
  const run = async (action, groupId) => { if (await act('user.group', { userId: u.id, groupId, action }, { msg: 'Bezig...' })) laad(); };
  return (
    <div className="cols2">
      <div>
        <table>
          <thead><tr><th>Lid van</th><th>Type</th><th /></tr></thead>
          <tbody>
            {d.groups.map((g) => (
              <tr key={g.id}>
                <td>{g.name}<div className="hint" style={{ margin: 0 }}>{g.mail}</div></td>
                <td>{typeChip(g.type)}{g.sync && <> <Chip k="o">on-premises</Chip></>}</td>
                <td className="r">{g.edit && <Btn s v="dl" icon={Trash2} onClick={async () => { if (await ask(`${u.name} uit ${g.name} verwijderen?`, 'Verwijderen', true)) run('remove', g.id); }}>Verwijderen</Btn>}</td>
              </tr>
            ))}
            {!d.groups.length && <tr><td colSpan={3} className="hint">Lid van geen enkele groep.</td></tr>}
          </tbody>
        </table>
      </div>
      <div>
        <label className="f" style={{ marginTop: 0 }}>Toevoegen aan groep (klik om toe te voegen)</label>
        <Picker items={rest.map((g) => ({ v: g.id, l: g.name, s: `${g.type}${g.mail ? ' · ' + g.mail : ''}` }))} placeholder="Zoek groep..."
          onPick={async (i) => { if (await ask(`${u.name} toevoegen aan ${i.l}?`, 'Toevoegen')) run('add', i.v); }} />
      </div>
    </div>
  );
}

function Lic({ u, herlaad }) {
  const [skus, setSkus] = useState(null);
  const heeft = useMemo(() => new Map(u.licenses.map((l) => [l.sku, l])), [u]);
  const [aan, setAan] = useState(() => new Set(u.licenses.map((l) => l.sku)));
  useEffect(() => { getSkus().then(setSkus).catch(() => setSkus([])); }, []);
  if (!skus) return <Loading />;
  const rij = (s) => {
    const h = heeft.get(s.id);
    const via = h && !h.direct;
    return (
      <tr key={s.id}>
        <td style={{ width: 34 }}><input type="checkbox" checked={aan.has(s.id)} disabled={via || (!h && s.free <= 0 && !aan.has(s.id))}
          onChange={(e) => setAan((x) => { const n = new Set(x); e.target.checked ? n.add(s.id) : n.delete(s.id); return n; })} /></td>
        <td className="sk"><b>{s.name}</b> {via && <Chip k="o">via groep</Chip>}<small>{s.desc}</small></td>
        <td>{freeTxt(s)}</td>
      </tr>
    );
  };
  const betaald = skus.filter((s) => s.kind !== 'gratis');
  const gratis = skus.filter((s) => s.kind === 'gratis');
  const opslaan = async () => {
    const add = [...aan].filter((x) => !heeft.has(x));
    const rem = [...heeft.keys()].filter((x) => !aan.has(x) && heeft.get(x).direct);
    if (!add.length && !rem.length) return toast('Geen wijzigingen.');
    if (await act('user.license', { id: u.id, add, remove: rem }, { msg: 'Licenties bijwerken...' })) { clearCache('skus'); herlaad(true); }
  };
  return (
    <>
      <table>
        <thead><tr><th /><th>Licentie</th><th>Nog beschikbaar</th></tr></thead>
        <tbody>
          <tr className="sec"><td colSpan={3}>Betaalde licenties</td></tr>
          {betaald.length ? betaald.map(rij) : <tr><td colSpan={3} className="hint">Geen</td></tr>}
          {gratis.length > 0 && <tr className="sec"><td colSpan={3}>Gratis, proefversies en technische licenties</td></tr>}
          {gratis.map(rij)}
        </tbody>
      </table>
      <div className="hint">Een licentie die "via groep" is toegewezen, wijzig je alleen via die groep.{u.loc ? '' : ' De gebruikslocatie ontbreekt en wordt automatisch op NL gezet.'}</div>
      <div style={{ marginTop: 14 }}><Btn v="p" icon={Save} onClick={opslaan}>Opslaan</Btn></div>
    </>
  );
}

function Gedeeld({ u, info }) {
  const [all, setAll] = useState(null);
  const [res, setRes] = useState({});
  const [klaar, setKlaar] = useState(0);
  const [keuze, setKeuze] = useState('');
  const [r, setR] = useState({ full: true, send: true, auto: true });
  const [mis, setMis] = useState(false);
  const [poging, setPoging] = useState(0);
  useEffect(() => {
    if (info.exo === false) return undefined;
    let stop = false;
    (async () => {
      let lijst;
      try { lijst = await getShared(); } catch { if (!stop) setMis(true); return undefined; }
      if (stop) return undefined;
      setAll(lijst);
      // Eén aanvraag: de backend houdt de rechten van alle gedeelde postvakken van deze klant bij,
      // dus na de eerste keer is dit voor elke gebruiker direct klaar.
      const d = await act('user.sharedscan', { upn: u.upn }, { nobusy: true });
      if (stop) return undefined;
      if (!d) return setMis(true);
      setRes(Object.fromEntries(d.results.map((y) => [y.mail, y])));
      return setKlaar(lijst.length);
    })();
    return () => { stop = true; };
  }, [u.upn, info.exo, poging]);
  if (info.exo === false) return <Msg kind="warn">Exchange Online is niet verbonden.</Msg>;
  if (mis) return <Mislukt wat="De rechten op gedeelde postvakken" opnieuw={() => { setMis(false); setPoging(poging + 1); }} />;
  if (!all) return <Loading text="Gedeelde postvakken ophalen..." />;
  const scan = async (mail) => {
    const d = await act('user.sharedscan', { upn: u.upn, mailboxes: [mail] }, { nobusy: true });
    if (d) setRes((x) => ({ ...x, [mail]: d.results[0] }));
  };
  const rows = all.filter((s) => res[s.mail] && (res[s.mail].full || res[s.mail].send));
  const onleesbaar = all.filter((s) => res[s.mail]?.fout);
  return (
    <>
      {klaar < all.length
        ? <><div className="hint">Rechten van alle {all.length} gedeelde postvakken ophalen (eenmalig per klant, daarna direct)...</div>
          <div className="bar indet" style={{ margin: '6px 0 12px' }}><i /></div></>
        : <div className="hint" style={{ marginBottom: 10 }}>{all.length} gedeelde postvakken gecontroleerd.</div>}
      {onleesbaar.length > 0 && <Msg kind="warn">Van {onleesbaar.length} postvak(ken) konden de rechten niet worden gelezen: {onleesbaar.slice(0, 5).map((s) => s.name).join(', ')}{onleesbaar.length > 5 ? ' en meer' : ''}.</Msg>}
      <table>
        <thead><tr><th>Postvak</th><th>Rechten</th><th /></tr></thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.mail}>
              <td>{s.name}<div className="hint" style={{ margin: 0 }}>{s.mail}</div></td>
              <td>{res[s.mail].full && <Chip>Volledige toegang</Chip>} {res[s.mail].send && <Chip>Verzenden als</Chip>}</td>
              <td className="r"><Btn s v="dl" icon={Trash2} onClick={async () => {
                if (!await ask(`Rechten van ${u.name} op ${s.mail} verwijderen?`, 'Verwijderen', true)) return;
                if (await act('user.sharedset', { action: 'remove', upn: u.upn, mailbox: s.mail, full: res[s.mail].full, send: res[s.mail].send })) scan(s.mail);
              }}>Verwijderen</Btn></td>
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={3} className="hint">{klaar >= all.length ? 'Geen toegang tot gedeelde postvakken.' : 'Nog niets gevonden...'}</td></tr>}
        </tbody>
      </table>
      <label className="f">Toegang geven tot</label>
      <select value={keuze} onChange={(e) => setKeuze(e.target.value)}>
        <option value="">Kies een gedeeld postvak...</option>
        {all.map((s) => <option key={s.mail} value={s.mail}>{s.name} ({s.mail})</option>)}
      </select>
      <div className="row" style={{ marginTop: 6 }}>
        <Check checked={r.full} onChange={(v) => setR({ ...r, full: v })}>Volledige toegang</Check>
        <Check checked={r.send} onChange={(v) => setR({ ...r, send: v })}>Verzenden als</Check>
        <Check checked={r.auto} onChange={(v) => setR({ ...r, auto: v })}>Automapping in Outlook</Check>
      </div>
      <Btn v="p" icon={Plus} disabled={!keuze || !(r.full || r.send)} onClick={async () => {
        if (await act('user.sharedset', { action: 'add', upn: u.upn, mailbox: keuze, ...r }, { msg: 'Rechten instellen...' })) scan(keuze);
      }}>Toevoegen</Btn>
    </>
  );
}

function Mfa({ u }) {
  const [d, setD] = useState(null);
  const [rev, setRev] = useState(true);
  const [over, setOver] = useState([]);   // methoden die na een reset zijn blijven staan
  const laad = async () => { const r = await act('user.mfa', { id: u.id }, { msg: 'MFA-methoden ophalen...' }); setD(r || { fout: true }); };
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading />;
  if (d.fout) return <Mislukt wat="De MFA-methoden" tekst="Hiervoor is minimaal de rol Authentication Administrator nodig." opnieuw={() => { setD(null); laad(); }} />;
  const run = async (ids, t) => {
    if (!await ask(t, 'Resetten', true)) return;
    const r = await act('user.mfareset', { id: u.id, ids, revoke: rev }, { msg: 'MFA resetten...' });
    if (r) { setOver(r.skipped || []); laad(); }
  };
  return (
    <>
      {over.length > 0 && <Msg kind="warn">{over.length === 1 ? 'Er staat nog 1 methode' : `Er staan nog ${over.length} methoden`} die de app niet kan verwijderen: <b>{over.join(', ')}</b>. Verwijder die in Entra (Gebruikers &gt; {u.name} &gt; Verificatiemethoden).</Msg>}
      <p style={{ marginTop: 0 }}>Zo beveiligt {u.name} zich nu extra (MFA). Na een reset moet de gebruiker bij de volgende keer inloggen opnieuw MFA instellen, bijvoorbeeld bij een nieuwe telefoon of een verloren toestel.</p>
      <table>
        <thead><tr><th>Geregistreerde methode</th><th /></tr></thead>
        <tbody>
          {d.methods.map((m) => (
            <tr key={m.id}><td>{m.name}</td><td className="r">{m.supported && <Btn s v="dl" icon={Trash2} onClick={() => run([m.id], `Deze methode verwijderen?\n\n${m.name}`)}>Verwijderen</Btn>}</td></tr>
          ))}
          {!d.methods.length && <tr><td colSpan={2} className="hint">Geen MFA-methoden geregistreerd.</td></tr>}
        </tbody>
      </table>
      <Check checked={rev} onChange={setRev} className="" >Ook alle aanmeldsessies intrekken (aanbevolen: de gebruiker moet dan opnieuw inloggen)</Check>
      <Btn v="d" icon={Fingerprint} disabled={!d.methods.length} onClick={() => run(null, `Alle MFA-methoden van ${u.name} verwijderen?\n\nDe gebruiker moet bij de volgende aanmelding MFA opnieuw instellen.`)}>MFA volledig resetten</Btn>{' '}
      <Btn icon={KeyRound} disabled={u.guest} onClick={async () => { if (await toegangspas(u)) laad(); }}>Tijdelijke toegangspas</Btn>
      <div className="hint">Hiervoor heb je minimaal de rol Authentication Administrator nodig (voor beheerders: Privileged Authentication Administrator).</div>
    </>
  );
}

// ---------------- Acties op meerdere gebruikers ----------------
function LicentieKeuze({ close, n, wie, buiten }) {
  const [skus, setSkus] = useState(null);
  const [add, setAdd] = useState([]);
  const [rem, setRem] = useState([]);
  useEffect(() => { getSkus().then(setSkus).catch(() => setSkus([])); }, []);
  const zet = (lijst, set, id, aan) => set(aan ? [...lijst, id] : lijst.filter((x) => x !== id));
  return (
    <>
      <h3>Licenties voor {n} gebruiker(s)</h3>
      {wie && <div className="hint" style={{ marginTop: 0 }}>Voor: {wie}</div>}
      {buiten > 0 && <Msg kind="warn">{buiten} van deze gebruikers staan niet in de huidige lijst (ander filter of zoekopdracht).</Msg>}
      {!skus ? <Loading /> : (
        <table>
          <thead><tr><th>Licentie</th><th>Nog vrij</th><th className="r">Toevoegen</th><th className="r">Verwijderen</th></tr></thead>
          <tbody>{skus.map((s) => (
            <tr key={s.id}>
              <td className="sk"><b>{s.name}</b><small>{s.desc}</small></td><td>{freeTxt(s)}</td>
              <td className="r"><input type="checkbox" checked={add.includes(s.id)} onChange={(e) => { zet(add, setAdd, s.id, e.target.checked); if (e.target.checked) setRem(rem.filter((x) => x !== s.id)); }} /></td>
              <td className="r"><input type="checkbox" checked={rem.includes(s.id)} onChange={(e) => { zet(rem, setRem, s.id, e.target.checked); if (e.target.checked) setAdd(add.filter((x) => x !== s.id)); }} /></td>
            </tr>))}</tbody>
        </table>
      )}
      <div className="hint">Gebruikers zonder gebruikslocatie krijgen automatisch NL. Licenties die via een groep komen worden niet weggehaald (dat gaat via de groep); de klus meldt per gebruiker als dat zo is. Elke licentie wordt apart toegewezen: is er van een licentie geen plek vrij, dan krijgen ze de andere wel.</div>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" disabled={!add.length && !rem.length} onClick={() => close({ add, remove: rem })}>Toepassen</Btn></div>
    </>
  );
}

// Wachtwoord van één gebruiker opnieuw instellen: willekeurig of zelf gekozen, met of zonder verplicht wijzigen bij de volgende aanmelding
async function wachtwoordReset(u) {
  const k = await openModal((close) => <WachtwoordEen u={u} close={close} />);
  if (!k) return;
  const r = await act('user.password', { id: u.id, ...k }, { msg: 'Wachtwoord instellen...' });
  if (!r) return;
  openModal((close) => (
    <>
      <h3>Nieuw wachtwoord voor {u.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{u.upn}</div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '8px 0' }}>
        <code style={{ fontSize: 18, padding: '6px 10px', borderRadius: 6, background: 'var(--acl)', userSelect: 'all' }}>{r.password}</code>
        <Btn s onClick={() => { navigator.clipboard?.writeText(r.password); toast('Gekopieerd.', 'g'); }}>Kopieren</Btn>
      </div>
      <div className="hint">{k.force ? 'De gebruiker moet het wachtwoord bij de volgende aanmelding zelf wijzigen.' : 'De gebruiker kan dit wachtwoord blijven gebruiken (niet verplicht wijzigen).'}
        {k.revoke ? ' Alle sessies zijn afgemeld.' : ''} Het wachtwoord wordt nergens bewaard: geef het nu door.</div>
      <div className="foot"><Btn v="p" onClick={() => close(true)}>Klaar</Btn></div>
    </>));
}

const sterk = (w) => w.length >= 8 && [/[a-z]/, /[A-Z]/, /[0-9]/, /[^A-Za-z0-9]/].filter((r) => r.test(w)).length >= 3;

function WachtwoordEen({ u, close }) {
  const [zelf, setZelf] = useState(false);
  const [ww, setWw] = useState('');
  const [force, setForce] = useState(true);
  const [revoke, setRevoke] = useState(true);
  const [noExpire, setNoExpire] = useState(false);
  return (
    <>
      <h3>Wachtwoord opnieuw instellen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{u.name} · {u.upn}</div>
      <Check checked={!zelf} onChange={(v) => setZelf(!v)}>Willekeurig sterk wachtwoord laten maken</Check>
      <Check checked={zelf} onChange={setZelf}>Zelf een wachtwoord kiezen</Check>
      {zelf && <><input type="text" value={ww} onChange={(e) => setWw(e.target.value)} placeholder="Minimaal 8 tekens" autoFocus style={{ marginLeft: 26, width: 'calc(100% - 26px)' }} />
        {ww && !sterk(ww) && <div className="hint" style={{ marginLeft: 26 }}>Microsoft eist minimaal 8 tekens en 3 van de 4: kleine letter, hoofdletter, cijfer, leesteken.</div>}</>}
      <div style={{ marginTop: 10 }}><b>Na het instellen</b></div>
      <Check checked={force} onChange={setForce}>Gebruiker moet het wachtwoord bij de volgende aanmelding wijzigen</Check>
      {!force && <div className="hint" style={{ marginLeft: 26, marginTop: 0 }}>De gebruiker kan met dit wachtwoord blijven werken.</div>}
      <Check checked={noExpire} onChange={setNoExpire}>Wachtwoord verloopt niet (geen periodieke wijziging)</Check>
      <Check checked={revoke} onChange={setRevoke}>Alle sessies afmelden (overal opnieuw inloggen)</Check>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn>
        <Btn v="p" disabled={zelf && !sterk(ww)} onClick={() => close({ password: zelf ? ww : '', force, revoke, noExpire })}>Wachtwoord instellen</Btn></div>
    </>);
}

function WachtwoordKeuze({ close, n, wie, buiten }) {
  const [vast, setVast] = useState('');
  const [eigen, setEigen] = useState(false);
  const [force, setForce] = useState(true);
  const [revoke, setRevoke] = useState(true);
  return (
    <>
      <h3>Nieuw wachtwoord voor {n} gebruiker(s)</h3>
      {wie && <div className="hint" style={{ marginTop: 0 }}>Voor: {wie}</div>}
      {buiten > 0 && <Msg kind="warn">{buiten} van deze gebruikers staan niet in de huidige lijst (ander filter of zoekopdracht).</Msg>}
      <Check checked={!eigen} onChange={(v) => setEigen(!v)}>Voor iedereen een eigen willekeurig wachtwoord (aanbevolen)</Check>
      <Check checked={eigen} onChange={setEigen}>Hetzelfde wachtwoord voor iedereen</Check>
      {eigen && <input type="text" value={vast} onChange={(e) => setVast(e.target.value)} placeholder="Minimaal 8 tekens" style={{ marginLeft: 26, width: 'calc(100% - 26px)' }} />}
      {eigen && vast && !sterk(vast) && <div className="hint" style={{ marginLeft: 26, color: 'var(--rd)' }}>Microsoft eist minimaal 8 tekens en 3 van de 4: kleine letter, hoofdletter, cijfer, leesteken.</div>}
      <Check checked={force} onChange={setForce}>Wachtwoord moet bij de volgende aanmelding gewijzigd worden</Check>
      <Check checked={revoke} onChange={setRevoke}>Alle sessies afmelden</Check>
      <div className="hint">Na afloop kun je de nieuwe wachtwoorden als CSV exporteren.</div>
      <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn>
        <Btn v="p" disabled={eigen && !sterk(vast)} onClick={() => close({ password: eigen ? vast : '', force, revoke })}>Wachtwoorden instellen</Btn></div>
    </>
  );
}

function BulkBalk({ ids, users, inBeeld, onKlaar, onLeeg, onAlleenBeeld, naKlus }) {
  const n = ids.length;
  const namen = users.filter((u) => ids.includes(u.id)).map((u) => u.name);
  const beeld = new Set((inBeeld || []).map((u) => u.id));
  const buiten = ids.filter((i) => !beeld.has(i)).length;   // M3: gekozen, maar niet (meer) in de lijst op het scherm
  const wie = `${namen.slice(0, 10).join(', ')}${n > 10 ? ` en ${n - 10} meer` : ''}`;
  const let_op = buiten ? `\n\nLet op: ${buiten} hiervan staan niet in de huidige lijst (ander filter of zoekopdracht).` : '';
  const klaar = (k) => { if (k) onKlaar(); };
  const verwijder = async () => {
    if (!await askType(`${n} gebruiker(s) verwijderen:\n\n${namen.slice(0, 15).join('\n')}${n > 15 ? `\n... en ${n - 15} meer` : ''}${let_op}\n\nZe staan daarna 30 dagen in de prullenbak van Entra (Verwijderde gebruikers) en zijn daar terug te zetten.`, 'VERWIJDEREN')) return;
    klaar(await toonKlus(await act('users.bulkdelete', { ids }, { msg: 'Starten...' }), { naKlaar: naKlus }));
  };
  const licenties = async () => {
    const k = await openModal((close) => <LicentieKeuze close={close} n={n} wie={wie} buiten={buiten} />, { wide: true });
    if (k) klaar(await toonKlus(await act('users.bulklicense', { ids, ...k }, { msg: 'Starten...' }), { naKlaar: naKlus, kolommen: [['added', 'Toegevoegd'], ['removed', 'Verwijderd'], ['viaGroep', 'Via een groep (niet weggehaald)']] }));
  };
  const wachtwoorden = async () => {
    const k = await openModal((close) => <WachtwoordKeuze close={close} n={n} wie={wie} buiten={buiten} />);
    if (k) klaar(await toonKlus(await act('users.bulkpassword', { ids, ...k }, { msg: 'Starten...' }), { kolommen: [['upn', 'Account'], ['password', 'Wachtwoord']], csv: 'nieuwe-wachtwoorden.csv' }));
  };
  const onedrive = async () => {
    if (!await ask(`OneDrive aanmaken voor ${n} gebruiker(s)? Bij gebruikers die al een OneDrive hebben gebeurt er niets.\n\n${namen.slice(0, 10).join('\n')}${n > 10 ? `\n... en ${n - 10} meer` : ''}${let_op}`, 'OneDrive aanmaken')) return;
    let k = null;
    try { k = await api('users.bulkonedrive', { ids }, { quiet: true, msg: 'Starten...' }); } catch (e) {
      if (e.stale) return;
      if (!e.klantLogin) { toast(e.message, 'e'); return; }
      if (!await openModal((close) => <OneDriveInlog close={close} tekst={e.message} />)) return;
      k = await act('users.bulkonedrive', { ids }, { msg: 'Starten...' });
    }
    if (k) await toonKlus(k, { kolommen: [['status', 'Status'], ['url', 'OneDrive'], ['gebruikt', 'Gebruikt']], csv: 'onedrive.csv' });
  };
  return (
    <div className="updbalk bulkbalk">
      <Users size={18} style={{ flex: 'none' }} />
      <div style={{ flex: 1 }}><b>{n} geselecteerd</b>{buiten > 0 && <span className="hint" style={{ margin: '0 0 0 8px' }}>waarvan {buiten} niet in de huidige lijst · <button className="linkknop" onClick={() => onAlleenBeeld(ids.filter((i) => beeld.has(i)))}>alleen wat in beeld is</button></span>}</div>
      <Btn s icon={KeyRound} onClick={licenties}>Licenties</Btn>
      <Btn s icon={Fingerprint} onClick={wachtwoorden}>Wachtwoorden</Btn>
      <Btn s icon={Cloud} onClick={onedrive}>OneDrive aanmaken</Btn>
      <Btn s v="dl" icon={Trash2} onClick={verwijder}>Verwijderen</Btn>
      <Btn s icon={X} onClick={onLeeg}>Selectie wissen</Btn>
    </div>
  );
}

// ---------------- OneDrive ----------------
// OneDrive aanmaken kan alleen via de SharePoint-beheertool van Microsoft zelf: daar een keer per klant inloggen (tot de app sluit)
function OneDriveKnoppen({ klaar }) {
  const login = async (other) => {
    if (await act('user.onedrivelogin', { other }, { msg: 'Inloggen bij Microsoft (browser)...' })) klaar();
  };
  return (
    <div className="btns" style={{ marginTop: 10, marginBottom: 0 }}>
      <Btn s v="p" icon={LogIn} onClick={() => login(false)}>Inloggen met je Justdata-account</Btn>
      <Btn s icon={LogIn} onClick={() => login(true)}>Ander account, bijvoorbeeld van de klant</Btn>
    </div>
  );
}
function OneDriveInlog({ close, tekst }) {
  return <><h2>Eerst inloggen bij Microsoft</h2><p>{tekst}</p><OneDriveKnoppen klaar={() => close(true)} /></>;
}

function OneDrive({ u }) {
  const [d, setD] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [fout, setFout] = useState(null);
  const [wacht, setWacht] = useState(0);   // na het aanvragen kijkt het scherm zelf of OneDrive er al is
  const haal = async (provision, stil) => {
    if (!stil) { setBezig(true); setFout(null); }
    try {
      const r = await api('user.onedrive', { id: u.id, provision }, { quiet: true, nobusy: stil });
      setD((oud) => (!r.exists && oud?.queued ? { ...r, queued: true } : r));
      if (r.queued) setWacht(1);
    } catch (e) { if (!e.stale && !stil) setFout(e); }
    if (!stil) setBezig(false);
  };
  useEffect(() => {
    if (!wacht || wacht > 20 || d?.exists) return undefined;
    const t = setTimeout(async () => { await haal(false, true); setWacht((n) => n + 1); }, 15000);
    return () => clearTimeout(t);
  }, [wacht, d?.exists]); // eslint-disable-line react-hooks/exhaustive-deps
  const pct = d && d.totalGb ? Math.min(100, (d.usedGb / d.totalGb) * 100) : 0;
  return (
    <>
      <p style={{ marginTop: 0 }}>OneDrive wordt normaal pas aangemaakt als de gebruiker zich voor het eerst aanmeldt. Hier kun je dat vooraf doen,
        bijvoorbeeld na het aanmaken van nieuwe gebruikers, en zie je de opslag zoals in het beheercentrum.</p>
      {!d && <Btn v="p" icon={Cloud} disabled={bezig} onClick={() => haal(true)}>{bezig ? 'Bezig...' : 'OneDrive ophalen en zo nodig aanmaken'}</Btn>}
      {bezig && <Loading text="OneDrive ophalen of aanmaken (de eerste keer kan dit even duren)..." />}
      {fout && !bezig && <Msg kind="warn">{fout.message}{fout.klantLogin && <OneDriveKnoppen klaar={() => haal(true)} />}</Msg>}
      {d && !d.exists && (d.queued
        ? <Msg kind="ok">OneDrive wordt aangemaakt. Dat is meestal binnen enkele minuten klaar; dit scherm kijkt zelf of hij er al is.</Msg>
        : <Msg kind="warn">Deze gebruiker heeft nog geen OneDrive.</Msg>)}
      {d && !d.exists && <div style={{ marginTop: 8 }}><Btn s icon={RefreshCw} onClick={() => haal(false)}>Vernieuwen</Btn></div>}
      {d && d.exists && (
        <>
          <div className="kv" style={{ marginBottom: 14 }}>
            <div><label>OneDrive-adres</label><div style={{ fontWeight: 400 }}><a href="#" onClick={(e) => { e.preventDefault(); act('open.url', { url: d.url }); }}>{d.url} <ExternalLink size={12} /></a></div></div>
            <div><label>Gebruikte opslag</label><div>{d.usedGb >= 1 ? `${d.usedGb} GB` : `${d.usedMb ?? 0} MB`} van {d.totalGb} GB</div></div>
            <div><label>Prullenbak</label><div>{d.deletedGb} GB</div></div>
            <div><label>Status</label><div>{{ normal: 'Normaal', nearing: 'Bijna vol', critical: 'Kritiek', exceeded: 'Vol' }[d.state] || d.state || '-'}</div></div>
          </div>
          <div className={'bar' + (pct > 90 ? ' over' : pct > 75 ? ' full' : '')}><i style={{ width: pct + '%' }} /></div>
          <div style={{ marginTop: 12 }}><Btn s icon={RefreshCw} onClick={() => haal(false)}>Vernieuwen</Btn></div>
        </>
      )}
    </>
  );
}


// Wie heeft rechten op het postvak van deze gebruiker (volledige toegang, verzenden als, verzenden namens, automapping)
function PostvakRechten({ u, info }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [users, setUsers] = useState([]);
  const [wijzig, setWijzig] = useState({});
  const [vink, setVink] = useState([]);
  const [r, setR] = useState({ full: true, send: false, behalf: false, auto: true });
  const mb = u.mail || u.upn;
  const laad = async (fresh) => {
    setWijzig({}); setVink([]); setFout('');
    try {
      const x = await api('group.members', { type: 'Gedeeld postvak', mail: mb, ...(fresh === true ? { fresh: true } : {}) }, { quiet: true });
      setD(x ? x.members.filter((m) => m.key.toLowerCase() !== mb.toLowerCase()) : []);
    } catch (e) { setFout(/mailbox|couldn.?t (be )?f(i|ou)nd|as a recipient/i.test(e.techniek || "") ? "niet gevonden" : e.message || String(e)); setD([]); }
  };
  useEffect(() => { if (info.exo !== false) { laad(); getUsers().then(setUsers).catch(() => {}); } }, [mb]); // eslint-disable-line react-hooks/exhaustive-deps
  if (info.exo === false) return <Msg kind="err">Exchange Online is niet verbonden bij deze klant.</Msg>;
  if (!d) return <Loading text="Rechten op het postvak ophalen..." />;
  const al = new Set([mb.toLowerCase(), ...d.map((m) => m.key.toLowerCase())]);
  const toevoegen = async (i) => {
    if (!(r.full || r.send || r.behalf)) return toast('Vink minimaal een recht aan.', 'e');
    const rechten = [r.full && `volledige toegang${r.auto ? ' (met automapping)' : ' (zonder automapping)'}`, r.send && 'verzenden als', r.behalf && 'verzenden namens'].filter(Boolean).join(', ');
    if (!await ask(`${i.l} krijgt ${rechten} op het postvak van ${u.name}.\n\nMet volledige toegang kan ${i.l} alle mail, agenda en contactpersonen van ${u.name} lezen en wijzigen.`, 'Rechten geven')) return;
    if (await act('shared.member.set', { mail: mb, key: i.s, full: r.full, send: r.send, behalf: r.behalf, auto: r.full ? r.auto : null, was: {} }, { msg: 'Rechten geven...' })) laad();
  };
  const weg = async () => {
    const m = d.filter((x) => vink.includes(x.id));
    if (!await ask(`Alle rechten op het postvak van ${u.name} intrekken voor:\n\n${m.map((x) => x.name).join('\n')}`, 'Intrekken', true)) return;
    if (await act('group.remove', { type: 'Gedeeld postvak', mail: mb, members: m }, { msg: 'Intrekken...' })) laad();
  };
  return (
    <>
      <div className="hint" style={{ marginTop: 0 }}>Wie mag het postvak van {u.name} ({mb}) openen of namens {u.name} mailen. Handig bij afwezigheid, een assistent of overdracht bij uitdiensttreding.
        Agendarechten stel je in onder Samenwerken &gt; Agendarechten.</div>
      {fout && <Msg kind="warn">{/mailbox|couldn.?t (be )?f(i|ou)nd|as a recipient|niet gevonden/i.test(fout) ? `${u.name} heeft geen postvak (geen licentie met Exchange).` : fout}</Msg>}
      {!fout && (
        <>
          <div className="headrow" style={{ margin: '6px 0' }}>
            <b>Wie heeft toegang ({d.length})</b>
            <span className="btns"><Vernieuw s onClick={() => laad(true)} /></span>
          </div>
          {vink.length > 0 && <div className="sdq-bulk"><b>{vink.length} gekozen</b><Btn s v="d" icon={Trash2} onClick={weg}>{vink.length} intrekken</Btn><Btn s onClick={() => setVink([])}>Selectie opheffen</Btn></div>}
          {!d.length ? <div className="hint">Niemand anders heeft rechten op dit postvak.</div> : (
            <table>
              <thead><tr><th style={{ width: 30 }}><AllesVink ids={d.map((m) => m.id)} value={vink} onChange={setVink} label="" style={{ margin: 0 }} /></th><th>Wie</th><th>Volledige toegang</th><th>Verzenden als</th><th>Verzenden namens</th><th>Automapping</th><th /></tr></thead>
              <tbody>{d.map((m) => {
                const w = wijzig[m.id];
                const v = w || { full: !!m.full, send: !!m.send, behalf: !!m.behalf, auto: '' };
                const zet = (k, val) => setWijzig((o) => ({ ...o, [m.id]: { ...v, [k]: val } }));
                const anders = w && (w.full !== !!m.full || w.send !== !!m.send || w.behalf !== !!m.behalf || (w.auto !== '' && w.full));
                const naam = (users.find((x) => x.upn.toLowerCase() === m.key.toLowerCase()) || {}).name;
                const bewaar = async () => {
                  if (!v.full && !v.send && !v.behalf) return toast('Laat minimaal een recht aan, of trek alles in met het vinkje links.', 'e');
                  if (await act('shared.member.set', { mail: mb, key: m.key, full: v.full, send: v.send, behalf: v.behalf, auto: v.auto === '' ? null : v.auto === 'aan',
                    was: { full: !!m.full, send: !!m.send, behalf: !!m.behalf } }, { msg: `Rechten van ${m.key} opslaan...` })) laad();
                };
                return (
                  <tr key={m.id}>
                    <td><input type="checkbox" checked={vink.includes(m.id)} onChange={(e) => setVink((x) => (e.target.checked ? [...x, m.id] : x.filter((y) => y !== m.id)))} /></td>
                    <td>{naam || m.name}{naam && <div className="hint" style={{ margin: 0 }}>{m.key}</div>}</td>
                    <td><input type="checkbox" checked={v.full} onChange={(e) => zet('full', e.target.checked)} /></td>
                    <td><input type="checkbox" checked={v.send} onChange={(e) => zet('send', e.target.checked)} /></td>
                    <td><input type="checkbox" checked={v.behalf} onChange={(e) => zet('behalf', e.target.checked)} /></td>
                    <td><select value={v.auto} disabled={!v.full} onChange={(e) => zet('auto', e.target.value)} title="Automapping is bij Microsoft niet uit te lezen. Kies aan of uit om het opnieuw in te stellen.">
                      <option value="">{m.full ? 'Ongewijzigd' : 'Aan (standaard)'}</option><option value="aan">Aan</option><option value="uit">Uit</option></select></td>
                    <td className="r">{anders && <><Btn s v="p" onClick={bewaar}>Opslaan</Btn> <Btn s onClick={() => setWijzig((o) => { const n = { ...o }; delete n[m.id]; return n; })}>Annuleren</Btn></>}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          )}
          <h4 style={{ margin: '18px 0 6px', display: 'flex', alignItems: 'center', gap: 6 }}><UserPlus size={16} />Toegang geven aan iemand anders</h4>
          <div className="row" style={{ marginBottom: 6 }}>
            <Check checked={r.full} onChange={(v) => setR({ ...r, full: v })}>Volledige toegang</Check>
            <Check checked={r.send} onChange={(v) => setR({ ...r, send: v })}>Verzenden als</Check>
            <Check checked={r.behalf} onChange={(v) => setR({ ...r, behalf: v })}>Verzenden namens</Check>
            <Check checked={r.auto} disabled={!r.full} onChange={(v) => setR({ ...r, auto: v })}>Automapping (postvak verschijnt vanzelf in Outlook)</Check>
          </div>
          <Picker placeholder="Zoek collega en klik om rechten te geven..." height={200}
            items={users.filter((x) => !x.guest && !al.has(x.upn.toLowerCase())).map((x) => ({ v: x.id, l: x.name, s: x.upn }))} onPick={toevoegen} />
        </>
      )}
    </>
  );
}
