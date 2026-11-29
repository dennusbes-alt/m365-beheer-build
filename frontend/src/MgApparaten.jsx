// Management > Apparaten: Datto (AV/EDR, patches) en Intune (compliance, updates), totaal of per organisatie, met PDF voor de klant.
import { useEffect, useRef, useState } from 'react';
import { FileText, MonitorSmartphone, RefreshCw, ShieldCheck } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

const AV = { datto: ['Beschermd (Datto AV/EDR)', 'g'], verouderd: ['Datto, niet actueel', 'o'], ander: ['Ander antivirus', 'o'], geen: ['Niet beschermd', 'r'] };
const PATCH = { ok: ['Volledig gepatcht', 'g'], achter: ['Updates achter', 'o'], geen: ['Geen updatepolicy', 'r'], onbekend: ['Onbekend', 'mu'] };
const COMP = { ok: ['Compliant', 'g'], nee: ['Niet compliant', 'r'], overig: ['Overig', 'o'] };
const UPD = { ok: ['Up-to-date', 'g'], behind: ['Updates achter', 'o'], unsupported: ['Niet meer ondersteund', 'r'], unknown: ['Onbekend', 'mu'] };
const kleur = (k) => `var(--${k === 'g' ? 'ok' : k === 'o' ? 'warn' : k === 'r' ? 'err' : 'mu'}, ${k === 'g' ? '#1b8a55' : k === 'o' ? '#a86400' : k === 'r' ? '#c0392b' : '#8a97a5'})`;
const pct = (v) => (v == null ? '-' : `${v}%`);

function Verdeling({ titel, data, def, totaal }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <b style={{ fontSize: 13 }}>{titel}</b>
      <div style={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden', background: '#eef2f5', margin: '6px 0' }}>
        {Object.entries(def).map(([k, [, c]]) => (data[k] ? <i key={k} style={{ width: `${(data[k] * 100) / (totaal || 1)}%`, background: kleur(c) }} title={`${def[k][0]}: ${data[k]}`} /> : null))}
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', fontSize: 12.5 }}>
        {Object.entries(def).map(([k, [l, c]]) => <span key={k}><b style={{ color: kleur(c) }}>{data[k] || 0}</b> {l}</span>)}
      </div>
    </div>);
}

export default function MgApparaten({ klanten, tabs }) {
  const [s, setS] = useState(null);
  const [org, setOrg] = useState('');
  const [opties, setOpties] = useState({ datto: true, intune: true, devices: true });
  const timer = useRef(null);
  const laad = async (o = org) => {
    clearTimeout(timer.current);
    try {
      const x = await api('mg.apparaten.status', { org: o || null }, { quiet: true });
      setS(x);
      if (x.busy) timer.current = setTimeout(() => laad(o), 2000);
    } catch (e) { toast(e.message, 'e'); }
  };
  const start = async () => {
    const lijst = (klanten || []).filter((k) => k.access !== false).map((k) => ({ id: k.id, name: k.name, access: k.access !== false }));
    const x = await act('mg.apparaten.start', { customers: lijst, intune: true }, { nobusy: true, quiet: true });
    if (x) { setS((v) => ({ ...(v || {}), ...x })); setTimeout(() => laad(org), 1500); }
  };
  useEffect(() => { laad(''); return () => clearTimeout(timer.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (s && !s.busy && !s.ready && !s.orgs) start(); }, [s?.ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = (o) => { setOrg(o); laad(o); };
  const pdf = () => act('mg.apparaten.pdf', { org: org || null, ...opties }, { msg: 'Apparatenrapportage opstellen...' });
  const d = s?.org;
  return (
    <>
      {tabs}
      <div className="card" style={{ marginTop: 10 }}>
        <div className="headrow" style={{ margin: 0 }}>
          <h3 style={{ margin: 0, display: 'flex', gap: 8, alignItems: 'center' }}><MonitorSmartphone size={18} />Apparaten: beveiliging en compliance</h3>
          <div className="btns" style={{ margin: 0 }}>
            <Btn s icon={RefreshCw} disabled={s?.busy} onClick={start}>{s?.busy ? `Ophalen ${s.done}/${s.total}...` : 'Vernieuwen'}</Btn>
            <Btn s v="p" icon={FileText} disabled={!s?.ready} onClick={pdf}>PDF{org ? ' voor deze organisatie' : ' (alle organisaties)'}</Btn>
          </div>
        </div>
        <div className="btns" style={{ alignItems: 'center', marginTop: 10 }}>
          <select value={org} onChange={(e) => kies(e.target.value)} style={{ minWidth: 280, width: 'auto' }} disabled={!s?.orgs}>
            <option value="">Alle organisaties</option>
            {(s?.orgs || []).map((o) => <option key={o.key} value={o.key}>{o.name} ({o.datto.total + o.intune.total})</option>)}
          </select>
          {[['datto', 'Datto'], ['intune', 'Intune'], ['devices', 'Apparatenlijst in de PDF']].map(([k, l]) => (
            <label key={k} className="chk"><input type="checkbox" checked={opties[k]} onChange={(e) => setOpties({ ...opties, [k]: e.target.checked })} /><span>{l}</span></label>))}
          {s?.at && <span className="hint" style={{ margin: 0 }}>Stand {s.at}{s.stale ? ' (ouder dan 15 min)' : ''}</span>}
        </div>
        {s?.dattoError && <Msg kind="warn">Datto: {s.dattoError}</Msg>}
        {s?.errors && Object.keys(s.errors).length > 0 && <details style={{ marginTop: 6 }}><summary className="hint" style={{ cursor: 'pointer' }}>Intune niet beschikbaar bij {Object.keys(s.errors).length} klant(en)</summary>
          <div className="hint">{Object.entries(s.errors).map(([k, v]) => <div key={k}><b>{k}</b>: {v}</div>)}</div></details>}
      </div>
      {!s ? <Loading text="Overzicht ophalen..." /> : !d ? <Loading text={s.busy ? `Datto en Intune ophalen (${s.done} van ${s.total} klanten)...` : 'Nog geen overzicht.'} /> : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 12, marginTop: 12 }}>
          <div className="card">
            <h3 style={{ marginTop: 0 }}><ShieldCheck size={18} /> Datto RMM <span className="hint" style={{ margin: 0 }}>· {d.datto.total} apparaten</span></h3>
            <div style={{ display: 'flex', gap: 24, marginBottom: 10 }}><div><div style={{ fontSize: 26, fontWeight: 900 }}>{pct(d.datto.protectedPct)}</div><small>beschermd met Datto AV/EDR</small></div>
              <div><div style={{ fontSize: 26, fontWeight: 900 }}>{pct(d.datto.patchedPct)}</div><small>volledig gepatcht</small></div></div>
            <Verdeling titel="Antivirus / EDR" data={d.datto.av} def={AV} totaal={d.datto.total} />
            <Verdeling titel="Updatepolicy" data={d.datto.patch} def={PATCH} totaal={d.datto.total} />
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}><MonitorSmartphone size={18} /> Microsoft Intune <span className="hint" style={{ margin: 0 }}>· {d.intune.total} apparaten</span></h3>
            <div style={{ display: 'flex', gap: 24, marginBottom: 10 }}><div><div style={{ fontSize: 26, fontWeight: 900 }}>{pct(d.intune.compliantPct)}</div><small>compliant</small></div>
              <div><div style={{ fontSize: 26, fontWeight: 900 }}>{pct(d.intune.upToDatePct)}</div><small>up-to-date</small></div></div>
            <Verdeling titel="Compliance" data={d.intune.comp} def={COMP} totaal={d.intune.total} />
            <Verdeling titel="Updates" data={d.intune.upd} def={UPD} totaal={d.intune.total} />
          </div>
          {!org && s.orgs?.length > 0 && <div className="card" style={{ gridColumn: '1 / -1' }}>
            <h3 style={{ marginTop: 0 }}>Per organisatie</h3>
            <div style={{ overflowX: 'auto' }}><table style={{ width: '100%' }}>
              <thead><tr><th>Organisatie</th><th style={{ textAlign: 'right' }}>Datto</th><th style={{ textAlign: 'right' }}>Beschermd</th><th style={{ textAlign: 'right' }}>Gepatcht</th>
                <th style={{ textAlign: 'right' }}>Intune</th><th style={{ textAlign: 'right' }}>Compliant</th><th style={{ textAlign: 'right' }}>Up-to-date</th></tr></thead>
              <tbody>{s.orgs.map((o) => (
                <tr key={o.key} onClick={() => kies(o.key)} style={{ cursor: 'pointer' }} title="Organisatie bekijken">
                  <td><button type="button" className="linkknop">{o.name}</button></td>
                  <td style={{ textAlign: 'right' }}>{o.datto.total || '-'}</td><td style={{ textAlign: 'right' }}>{pct(o.datto.protectedPct)}</td><td style={{ textAlign: 'right' }}>{pct(o.datto.patchedPct)}</td>
                  <td style={{ textAlign: 'right' }}>{o.intune.total || '-'}</td><td style={{ textAlign: 'right' }}>{pct(o.intune.compliantPct)}</td><td style={{ textAlign: 'right' }}>{pct(o.intune.upToDatePct)}</td></tr>))}</tbody>
            </table></div></div>}
          {org && (d.datto.devices || []).length + (d.intune.devices || []).length > 0 && <div className="card" style={{ gridColumn: '1 / -1' }}>
            <h3 style={{ marginTop: 0 }}>Apparaten</h3>
            <div style={{ overflowX: 'auto' }}><table style={{ width: '100%' }}>
              <thead><tr><th>Apparaat</th><th>Bron</th><th>Gebruiker</th><th>Beveiliging / compliance</th><th>Updates</th><th>Laatst gezien</th></tr></thead>
              <tbody>
                {(d.datto.devices || []).map((x) => <tr key={`d${x.name}`}><td>{x.name}</td><td>Datto</td><td>{x.user || '-'}</td>
                  <td style={{ color: kleur(AV[x.av][1]) }}>{AV[x.av][0]}{x.av === 'ander' && x.avProduct ? ` (${x.avProduct})` : ''}</td><td style={{ color: kleur(PATCH[x.patchState][1]) }}>{PATCH[x.patchState][0]}</td><td>{x.last}</td></tr>)}
                {(d.intune.devices || []).map((x) => <tr key={`i${x.name}`}><td>{x.name}</td><td>Intune</td><td>{x.user || '-'}</td>
                  <td style={{ color: kleur(COMP[x.comp][1]) }}>{COMP[x.comp][0]}</td><td style={{ color: kleur((UPD[x.upd] || UPD.unknown)[1]) }} title={x.reason}>{(UPD[x.upd] || UPD.unknown)[0]}</td><td>{x.last}</td></tr>)}
              </tbody></table></div></div>}
        </div>)}
    </>);
}
