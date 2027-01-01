// Patchbeheer: de lijst met werkplekken of servers, voor alle klanten samen of binnen één klant. Kerncijfers zijn het snelfilter; een klik op een regel opent de computer.
import { useMemo, useState } from 'react';
import { CalendarClock, Download, RefreshCw, RotateCcw, Undo2, Zap } from 'lucide-react';
import { Btn, csv, MeerMenu, norm, SearchBox } from './ui.jsx';
import { BulkBalk, Filterbalk, KpiStrook, StatusPill, WbKeuze } from './Rijk.jsx';
import KlantFilter, { GEEN, past as pastKlant } from './KlantFilter.jsx';
import { BEHEER, BVOLG, dagNl, gezien, Schema, STAND, VOLG } from './PatchDelen.jsx';
import { controleer, herstartIntrekken, serverDoe, terugdraaien } from './PatchActies.jsx';

export const LEEG = { q: '', kf: GEEN, status: '', beheer: '', weg: '', extra: '' };
const KRAP = 10;
export const EXTRA = {
  mislukt: ['Installeren mislukt', (x) => x.m?.failed > 0], schijf: [`Minder dan ${KRAP} GB vrij`, (x) => x.m?.free != null && x.m.free < KRAP], dicht: ['Update tegengehouden', (x) => x.held?.length > 0],
  eos: ['Ondersteuning stopt binnen een jaar', (x) => x.status === 'old' || (x.eos && x.eos < new Date(Date.now() + 365 * 864e5).toISOString().slice(0, 10))], dubbel: ['Dubbel beheerd', (x) => x.dubbel],
};
const beheerKort = { datto: 'Datto RMM', intune: 'Intune', lokaal: 'Datto RMM', geen: 'Niemand', onbekend: 'Onbekend', prive: 'Privé' };
const stand = { k: 'status', l: 'Stand', w: (x) => VOLG[x.status], c: (x) => <><StatusPill k={STAND[x.status][1]}>{STAND[x.status][0]}</StatusPill><small className="ptc-twee-r" title={x.reason}>{x.reason}</small></> };
const klant = { k: 'org', l: 'Klant', w: (x) => x.org, c: (x) => x.org };
const door = { k: 'beheer', l: 'Updates via', w: (x) => BVOLG[x.beheer] - (x.dubbel ? 0.5 : 0), c: (x) => <span title={x.beheerWhy}><StatusPill k={x.wacht ? 'b' : { g: 'gb', b: 'gb', r: 'r', mu: 'mu' }[BEHEER[x.beheer][1]]}>{x.wacht ? 'Staat klaar' : beheerKort[x.beheer]}</StatusPill>{x.dubbel && <> <StatusPill k="o">dubbel</StatusPill></>}{x.when && <small>{x.when}</small>}</span> };
const gezienK = { k: 'days', l: 'Laatst gezien', w: (x) => (x.online ? -1 : x.days), c: (x) => <span style={x.away ? { color: 'var(--or)' } : undefined}>{x.online ? <><i className="ptc-aan" />online</> : gezien(x)}</span> };
const kolPc = [{ k: 'name', l: 'Computer', w: (x) => x.name, c: (x) => <><b>{x.name}</b>{x.user && <small>{x.user}</small>}</> }, klant, stand,
  { k: 'release', l: 'Windows', w: (x) => `${x.release} ${x.build}`, c: (x) => <>{x.release}{x.build && <small>{x.build}</small>}</> }, door, gezienK];
const kolSrv = [{ k: 'name', l: 'Server', w: (x) => x.name, c: (x) => <><b>{x.name}</b><small>{x.release || 'Windows Server'}{x.m?.dc ? ' · domeincontroller' : ''}</small>{!x.online && <small style={{ color: 'var(--or)' }}>laatst gezien: {gezien(x)}</small>}</> }, klant, stand,
  { k: 'sec', l: 'Ontbreekt', w: (x) => (x.m ? -(x.m.sec * 100 + x.m.other) : 1), c: (x) => (!x.m ? '-' : !x.m.sec && !x.m.other ? <span className="ptc-mu">niets</span> : <>{x.m.sec > 0 && <b style={{ color: 'var(--rd)' }}>{x.m.sec} beveiliging</b>}{x.m.other > 0 && <small>{x.m.other} overige</small>}</>) },
  { k: 'last', l: 'Laatst bijgewerkt', w: (x) => x.m?.last || '', c: (x) => (x.m?.last ? <>{dagNl(x.m.last)}{x.m.failed > 0 && <small style={{ color: 'var(--rd)' }}>{x.m.failed} mislukt</small>}</> : '-') },
  { k: 'boot', l: 'Laatste herstart', w: (x) => x.m?.boot || '', c: (x) => (x.m?.boot ? dagNl(x.m.boot.slice(0, 10)) : '-') },
  { k: 'free', l: 'Vrij', r: true, w: (x) => x.m?.free, c: (x) => (x.m?.free == null ? '-' : <span style={{ whiteSpace: 'nowrap', ...(x.m.free < KRAP ? { color: 'var(--rd)', fontWeight: 700 } : {}) }}>{Math.round(x.m.free)} GB</span>) },
  { k: 'when', l: 'Patchmoment', w: (x) => (x.beheer === 'geen' && !x.wacht ? '' : x.when || 'zz'), c: (x) => (x.wacht ? <>{x.when}<small>zodra hij online is</small></> : x.beheer === 'geen' ? <StatusPill k="r">Niet ingesteld</StatusPill> : x.when || 'volgens Datto-beleid') }];

export default function PatchLijst({ soort, alle, d, st, f, zet, open, forceer, klaar, metKlant = true }) {
  const srv = soort === 'server';
  const [sel, setSel] = useState(new Set());
  const basis = useMemo(() => alle.filter((x) => x.server === srv && pastKlant(f.kf, x.orgKey)), [alle, srv, f.kf]);
  const rijen = useMemo(() => {
    const t = norm(f.q).trim();
    return basis.filter((x) => (!t || [x.name, x.user, x.org, x.release, x.build, x.model].some((y) => norm(y).includes(t))) && (!f.status || x.status === f.status) && (!f.weg || (f.weg === 'ja' ? x.away : !x.away))
      && (!f.beheer || (f.beheer === 'viadatto' ? ['datto', 'lokaal'].includes(x.beheer) : f.beheer === 'wacht' ? x.wacht : x.beheer === f.beheer && !x.wacht)) && (!f.extra || EXTRA[f.extra][1](x)));
  }, [basis, f]);
  const gekozen = rijen.filter((x) => sel.has(x.id));
  const tel = (s) => basis.filter((x) => x.status === s).length;
  const n = (k) => basis.filter(EXTRA[k][1]).length;
  const vlag = (k, l, kl, titel) => ({ key: k, l, n: tel(k), k: kl, stil: !tel(k), on: f.status === k, title: titel, onClick: () => zet({ status: f.status === k ? '' : k }) });
  const extra = (k, l, kl) => ({ key: k, l, n: n(k), k: kl, stil: !n(k), on: f.extra === k, title: EXTRA[k][0], onClick: () => zet({ extra: f.extra === k ? '' : k }) });
  const geen = basis.filter((x) => x.beheer === 'geen' && !x.wacht).length;
  const items = [{ key: 'alle', l: srv ? 'Servers' : 'Werkplekken', n: basis.length, on: false, onClick: () => zet({ ...LEEG, kf: f.kf }), title: 'Alles tonen' },
    vlag('ok', 'Bijgewerkt', 'g'), vlag('plan', 'Komt vanzelf', 'b', 'Patchbeheer staat aan; de update komt op het volgende moment'), vlag('behind', 'Loopt achter', 'r', 'Hier moet iets gebeuren'), vlag('reboot', 'Herstart nodig', 'o'),
    ...(srv ? [vlag('old', 'Te oud', 'r'), vlag('unknown', 'Niet gemeten', 'o'), extra('mislukt', 'Mislukt', 'r'), extra('schijf', 'Schijf vol', 'o')] : [vlag('old', 'Windows te oud', 'r')]),
    ...(n('dicht') ? [extra('dicht', 'Tegengehouden', 'o')] : []),
    { key: 'geen', l: 'Geen patchbeheer', n: geen, k: 'r', stil: !geen, on: f.beheer === 'geen', onClick: () => zet({ beheer: f.beheer === 'geen' ? '' : 'geen' }) }];
  const wis = () => setSel(new Set());
  const na = () => { wis(); klaar(); };
  const vast = st?.force?.bezig;
  const nietKlaar = d.componentPatchMissing ? 'Zet eerst Justdata Patchbeheer klaar in Datto RMM (melding bovenaan).' : '';
  const meten = gekozen.filter((x) => x.uid && x.online);
  const kanDatto = gekozen.filter((x) => x.uid && x.owner !== 'personal');
  const force = gekozen.filter((x) => x.via && !['ok', 'held'].includes(x.status));
  const uitvoer = () => csv(srv ? 'servers-updates.csv' : 'werkplekken-updates.csv', [['Naam', 'Klant', 'Gebruiker', 'Windows', 'Build', 'Stand', 'Uitleg', 'Updates via', 'Patchmoment', 'Beveiligingsupdates ontbreken', 'Mislukt', 'Laatst bijgewerkt', 'Laatste herstart', 'Vrije schijfruimte GB', 'Tegengehouden', 'Laatst gezien'],
    ...rijen.map((x) => [x.name, x.org, x.user, x.release, x.build, STAND[x.status][0], x.reason, beheerKort[x.beheer], x.when, x.m?.sec ?? '', x.m?.failed ?? '', x.m?.last || '', x.m?.boot || '', x.m?.free ?? '', (x.held || []).map((k) => `KB${k}`).join(' '), gezien(x)])]);
  const orgs = [...new Map(alle.map((x) => [x.orgKey, x.org]))].sort((a, b) => a[1].localeCompare(b[1], 'nl'));
  const kol = (srv ? kolSrv : kolPc).filter((k) => metKlant || k.k !== 'org');
  return (
    <div className="ptc-lijst">
      <KpiStrook className="ptc-strook" items={items} label={srv ? 'Servers per stand' : 'Werkplekken per stand'} />
      <Filterbalk rechts={<><span className="ptc-mu">{rijen.length} van {basis.length}</span><Btn s icon={Download} disabled={!rijen.length} onClick={uitvoer}>CSV</Btn></>}>
        <SearchBox value={f.q} onChange={(q) => zet({ q })} placeholder={srv ? 'Zoek server of klant...' : 'Zoek computer, gebruiker of klant...'} />
        {metKlant && <KlantFilter klanten={orgs} value={f.kf} onChange={(kf) => { zet({ kf }); wis(); }} />}
        <WbKeuze label="Updates via" leeg="Elk beheer" value={f.beheer} onChange={(beheer) => zet({ beheer })} opties={srv ? [['viadatto', 'Via Datto RMM'], ['wacht', 'Staat klaar'], ['geen', 'Niemand']] : [['intune', 'Via Intune'], ['viadatto', 'Via Datto RMM'], ['wacht', 'Staat klaar'], ['geen', 'Niemand'], ['onbekend', 'Niet te bepalen'], ['prive', 'Privéapparaat']]} />
        <WbKeuze label="Bijzonderheden" leeg="Bijzonderheden" value={f.extra} onChange={(x) => zet({ extra: x })} opties={Object.entries(EXTRA).filter(([k]) => n(k)).map(([k, [l]]) => [k, `${l} (${n(k)})`])} />
        <WbKeuze label="Laatst gezien" leeg="Online en niet" value={f.weg} onChange={(weg) => zet({ weg })} opties={[['nee', 'Recent online'], ['ja', 'Langer dan 14 dagen weg']]} />
      </Filterbalk>
      <BulkBalk n={gekozen.length} wis={wis}>
        <Btn s icon={RefreshCw} title={nietKlaar || 'Kijken wat er ontbreekt; er verandert niets'} disabled={!meten.length || !!nietKlaar} onClick={() => controleer(meten.map((x) => x.id), na)}>Nu controleren ({meten.length})</Btn>
        {d.may && (srv ? <>
          <Btn s v="p" icon={Zap} title={nietKlaar} disabled={!kanDatto.length || !!nietKlaar} onClick={() => serverDoe('installeren', kanDatto, na)}>Nu bijwerken ({kanDatto.length})</Btn>
          <Btn s icon={CalendarClock} title={nietKlaar} disabled={!kanDatto.length || !!nietKlaar} onClick={() => serverDoe('herstart', kanDatto, na)}>Herstart plannen</Btn>
          <MeerMenu disabled={!kanDatto.length || !!nietKlaar} items={[{ icon: RotateCcw, label: 'Geplande herstart intrekken', onClick: () => herstartIntrekken(kanDatto, na) }, { icon: Undo2, label: 'Update terugdraaien', onClick: () => terugdraaien({ dev: kanDatto, d, klaar: na }) }]} /></> : <>
          <Btn s v="p" icon={Zap} disabled={!force.length || vast} onClick={() => forceer(force.map((x) => x.id), wis)}>Nu bijwerken ({force.length})</Btn>
          <Btn s icon={Undo2} title={nietKlaar} disabled={!!nietKlaar} onClick={() => terugdraaien({ dev: gekozen, d, klaar: na })}>Update terugdraaien</Btn></>)}
      </BulkBalk>
      <Schema key={soort} rijen={rijen} kolommen={kol} sorteer={['status', 1]} gekozen={sel} onRij={open} kies={(ids, aan) => setSel((o) => { const x = new Set(o); ids.forEach((i) => (aan ? x.add(i) : x.delete(i))); return x; })}
        leeg={basis.length ? 'Niets gevonden met deze filters.' : srv ? 'Geen servers in Datto RMM.' : 'Geen werkplekken gevonden.'} />
    </div>);
}
