// Apparaten kiezen (v2.80), overal hetzelfde en net zo compleet als Servicedesk > Apparaten: per klant gegroepeerd, met apparaatinformatie,
// zoeken, filteren en sorteren op elke kolom. Gebruikt bij meekijken vanuit een ticket of snelle actie, Datto-componenten en installaties.
// - een: klik = kiezen (details rechts), dubbelklik = meteen doorgaan;  meer: aanvinken, ook per klant en alles tegelijk.
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { Building2, ChevronDown, ChevronRight, Laptop, RefreshCw, Server, Wifi, WifiOff } from 'lucide-react';
import { lees, rust } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox } from './ui.jsx';
import { EdrBlok } from './Edr.jsx';

const isServer = (x) => /server/i.test(`${x.type || ''} ${x.os || ''}`);
const osKort = (os) => String(os || '').replace(/^Microsoft\s+/i, '').replace(/\s+10\.0\.(\d+).*$/, ' ($1)');
const gebruiker = (u) => String(u || '').split('\\').pop();
const patchOk = (p) => /fullypatched|no ?missing|up ?to ?date/i.test(String(p || '').replace(/\s/g, ''));
const PATCH = { FullyPatched: 'bijgewerkt', ApprovedPending: 'updates klaar', NoPolicy: 'geen beleid', NoData: 'geen gegevens', InstallError: 'installatiefout', RebootRequired: 'herstart nodig' };
const patchNL = (p) => PATCH[p] || p || '';
const KOLOMMEN = [['name', 'Computer'], ['user', 'Ingelogde gebruiker'], ['os', 'Besturingssysteem'], ['ip', 'Intern IP'], ['extIp', 'Publiek IP'], ['av', 'Beveiliging'], ['patch', 'Updates'], ['lastSeen', 'Laatst gezien'], ['online', 'Status']];
const datumSleutel = (s) => { const m = String(s || '').match(/^(\d\d)-(\d\d)-(\d{4})(.*)$/); return m ? `${m[3]}${m[2]}${m[1]}${m[4]}` : String(s || ''); };

export function ApparaatKiezer({ companyId, company, meer = false, value, onChange, onKies, hoogte = '56vh' }) {
  const [alle, setAlle] = useState(companyId == null && !company);
  const [d, setD] = useState(null);
  const beurt = useRef(0);
  const [q, setQ] = useState('');
  const [soort, setSoort] = useState('');
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState(['online', 1]);
  const [dicht, setDicht] = useState(() => new Set());
  const laad = (fresh) => {
    setD(null);
    const n = (beurt.current += 1);
    const zet = (x) => { if (beurt.current === n) setD(x); };
    (alle ? lees('rmm.apparaten', { all: true, fresh: !!fresh }, zet) : lees('rmm.siteapparaten', { companyId, companyName: company, fresh: !!fresh }, zet))
      .catch((e) => setD({ error: e.message, devices: [] }));
  };
  useEffect(() => { laad(false); }, [alle, companyId, company]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // v2.126.4: online/offline werkt zichzelf bij
    let t; const tik = () => { t = setTimeout(() => { const n = beurt.current; const zet = (x) => { if (beurt.current === n && x) setD(x); };
      if (!document.hidden) (alle ? lees('rmm.apparaten', { all: true }, zet, { achter: true }) : lees('rmm.siteapparaten', { companyId, companyName: company }, zet, { achter: true })).catch(() => {}); tik(); }, rust(30000)); };
    tik(); return () => clearTimeout(t);
  }, [alle, companyId, company]); // eslint-disable-line react-hooks/exhaustive-deps
  const lijst = d?.devices || [];
  const gekozen = meer ? value || [] : value ? [value] : [];
  const aan = (x) => gekozen.some((y) => y.uid === x.uid);
  const zicht = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const l = lijst.filter((x) => (!soort || (soort === 'server') === isServer(x)) && (!status || (status === 'online' ? x.online : status === 'offline' ? !x.online : x.reboot || (x.patch && !patchOk(x.patch))))
      && w.every((t) => `${x.name} ${x.user} ${x.os} ${x.ip} ${x.extIp} ${x.site} ${x.description} ${x.type}`.toLowerCase().includes(t)));
    const [k, r] = sort;
    const val = (x) => (k === 'online' ? (x.online ? 0 : 1) : k === 'lastSeen' ? datumSleutel(x.lastSeen) : k === 'user' ? gebruiker(x.user) : x[k] || '');
    return l.sort((a, b) => { const va = val(a); const vb = val(b); const c = typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb), 'nl', { numeric: true }); return c * r || String(a.name).localeCompare(String(b.name), 'nl', { numeric: true }); });
  }, [d, q, soort, status, sort]); // eslint-disable-line react-hooks/exhaustive-deps
  const groepen = useMemo(() => { const m = new Map(); zicht.forEach((x) => { const s = x.site || 'Zonder klant'; if (!m.has(s)) m.set(s, []); m.get(s).push(x); }); return [...m].sort((a, b) => a[0].localeCompare(b[0], 'nl')); }, [zicht]);
  const kies = (x) => (meer ? onChange(aan(x) ? gekozen.filter((y) => y.uid !== x.uid) : [...gekozen, x]) : onChange(x));
  const zetAlle = (l, w) => onChange(w ? [...gekozen, ...l.filter((x) => !aan(x))] : gekozen.filter((y) => !l.some((x) => x.uid === y.uid)));
  const th = ([k, l]) => <th key={k} className="sorteer" onClick={() => setSort(([a, r]) => [k, a === k ? -r : 1])} title="Klik om te sorteren">{l}{sort[0] === k ? (sort[1] > 0 ? ' ▲' : ' ▼') : ''}</th>;
  const open = (n) => (groepen.length === 1 || (q.trim() && zicht.length <= 150) ? !dicht.has(n) : dicht.has(`+${n}`));
  const wissel = (n) => setDicht((s) => { const t = new Set(s); const k = groepen.length === 1 || (q.trim() && zicht.length <= 150) ? n : `+${n}`; if (t.has(k)) t.delete(k); else t.add(k); return t; });
  const det = !meer ? value : null;
  return (
    <div className="ak">
      <div className="ak-balk">
        <div className="ak-zoek"><SearchBox value={q} onChange={setQ} placeholder="Zoek op computer, gebruiker, IP of besturingssysteem..." autoFocus /></div>
        <select value={soort} onChange={(e) => setSoort(e.target.value)} title="Soort"><option value="">Alle soorten</option><option value="pc">Werkplekken</option><option value="server">Servers</option></select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} title="Status"><option value="">Online en offline</option><option value="online">Alleen online</option><option value="offline">Alleen offline</option><option value="aandacht">Updates of herstart nodig</option></select>
        {(companyId != null || company) && <label className="chk" style={{ margin: 0 }}><input type="checkbox" checked={alle} onChange={(e) => setAlle(e.target.checked)} /><span>Alle klanten</span></label>}
        <Btn s icon={RefreshCw} onClick={() => laad(true)} title="Opnieuw ophalen uit Datto RMM" />
      </div>
      {!d ? <Loading text="Apparaten ophalen uit Datto RMM..." /> : d.configured === false ? <Msg kind="warn">Datto RMM is nog niet gekoppeld (Instellingen).</Msg> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <div className={`ak-twee${det ? ' det' : ''}`}>
          <div className="ak-lijst" style={{ maxHeight: hoogte }}>
            <table><thead><tr>{meer && <th style={{ width: 30 }}><input type="checkbox" checked={zicht.length > 0 && zicht.every(aan)} onChange={(e) => zetAlle(zicht, e.target.checked)} title="Alles selecteren" /></th>}{KOLOMMEN.map(th)}</tr></thead>
              <tbody>{groepen.map(([n, l]) => (
                <Fragment key={n}>
                  <tr className="ak-klant" onClick={() => wissel(n)}><td colSpan={KOLOMMEN.length + (meer ? 1 : 0)}>
                    {open(n) ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                    {meer && <input type="checkbox" checked={l.every(aan)} onClick={(e) => e.stopPropagation()} onChange={(e) => zetAlle(l, e.target.checked)} title="Alle apparaten van deze klant" />}
                    <Building2 size={14} /> <b>{n}</b> <span>{l.length} {l.length === 1 ? 'apparaat' : 'apparaten'} · {l.filter((x) => x.online).length} online · {l.filter(isServer).length} server{l.filter(isServer).length === 1 ? '' : 's'}</span></td></tr>
                  {open(n) && l.map((x) => (
                    <tr key={x.uid} className={(aan(x) ? 'on' : '') + (x.online ? '' : ' uit')} onClick={() => kies(x)} onDoubleClick={() => !meer && onKies && onKies(x)}>
                      {meer && <td><input type="checkbox" checked={aan(x)} readOnly /></td>}
                      <td><span className="ak-naam">{isServer(x) ? <Server size={14} /> : <Laptop size={14} />}<b>{x.name}</b></span>{x.description && x.description !== x.name && <small>{x.description}</small>}</td>
                      <td title={x.user}>{gebruiker(x.user)}</td><td title={x.os}>{osKort(x.os)}</td><td>{x.ip}</td><td>{x.extIp}</td><td>{x.av}</td>
                      <td>{x.patch ? <Chip k={patchOk(x.patch) ? 'g' : 'o'}>{patchNL(x.patch)}</Chip> : ''}{x.reboot && <Chip k="o">herstart</Chip>}</td><td>{x.lastSeen}</td>
                      <td>{x.online ? <Chip k="g"><Wifi size={11} /> online</Chip> : <Chip k="mu"><WifiOff size={11} /> offline</Chip>}</td></tr>))}
                </Fragment>))}</tbody></table>
            {!zicht.length && <div className="hint" style={{ padding: 14 }}>{lijst.length ? 'Geen apparaten met dit filter.' : `Geen apparaten gevonden${!alle && company ? ` voor ${company} in Datto RMM. Zoek eventueel bij alle klanten.` : '.'}`}</div>}
          </div>
          {det && <div className="ak-det" style={{ maxHeight: hoogte }}>
            <div className="headrow" style={{ margin: 0 }}><b className="ak-dn">{isServer(det) ? <Server size={17} /> : <Laptop size={17} />} {det.name}</b>{det.online ? <Chip k="g">online</Chip> : <Chip k="mu">offline</Chip>}</div>
            {det.description && <div className="hint" style={{ margin: '2px 0 6px' }}>{det.description}</div>}
            {[['Klant', det.site], ['Gebruiker', det.user], ['Besturingssysteem', det.os], ['Soort', det.type], ['Domein', det.domain], ['Intern IP', det.ip], ['Publiek IP', det.extIp], ['Beveiliging', [det.av, det.avStatus && det.avStatus !== det.av ? det.avStatus : ''].filter(Boolean).join(' · ')],
              ['Updates', patchNL(det.patch)], ['Herstart nodig', det.reboot ? 'ja' : ''], ['Laatst gezien', det.lastSeen]].filter(([, w]) => w).map(([l, w]) => <div key={l} className="mk-rij"><span>{l}</span><b>{w}</b></div>)}
            <EdrBlok hostname={det.name} />
          </div>}
        </div>
        <div className="hint" style={{ margin: '6px 0 0' }}>{zicht.length} van {lijst.length} {lijst.length === 1 ? 'apparaat' : 'apparaten'}{meer ? ` · ${gekozen.length} gekozen` : ' · klik = details, dubbelklik = meteen doorgaan'}</div>
      </>}
    </div>);
}
