// Exports van Dark Web ID (Compromise List) en BullPhish ID (Training/Phishing per organisatie) inlezen (v2.99), voor de
// historie van voor de koppelingen. Eerst een voorbeeld met per organisatie het Autotask-bedrijf (aan te passen), dan inlezen.
import { useEffect, useRef, useState } from 'react';
import { Building2, FileUp, GraduationCap, KeyRound, Search, Trash2, Upload } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';

const SOORT = { darkweb: ['Dark Web ID', KeyRound], bullphish: ['BullPhish ID', GraduationCap] };

const lees = (f) => new Promise((ok, fout) => { const r = new FileReader(); r.onload = () => ok({ name: f.name, text: String(r.result || '') }); r.onerror = fout; r.readAsText(f, 'utf-8'); });

export const exportsInlezen = () => openModal((close) => <Inlezen close={close} />, { wide: true });

function BedrijfKiezer({ waarde, onChange }) {
  const [q, setQ] = useState('');
  const [r, setR] = useState([]);
  const tm = useRef(null);
  useEffect(() => {
    clearTimeout(tm.current);
    if (q.trim().length < 2) { setR([]); return undefined; }
    tm.current = setTimeout(() => api('sd.bedrijven', { q }, { quiet: true }).then((x) => setR(x.companies || [])).catch(() => setR([])), 300);
    return () => clearTimeout(tm.current);
  }, [q]);
  return (
    <div className="imp-kiezer">
      <div className="search"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder={waarde ? `${waarde.name} (wijzigen: zoek)` : 'Zoek Autotask-bedrijf...'} /></div>
      {r.length > 0 && <div className="imp-treffers">{r.slice(0, 8).map((b) => <button key={b.id} type="button" onClick={() => { onChange(b); setQ(''); setR([]); }}>{b.name}</button>)}</div>}
    </div>);
}

function Inlezen({ close }) {
  const [files, setFiles] = useState([]);
  const [vb, setVb] = useState(null);
  const [keuze, setKeuze] = useState({});
  const [bezig, setBezig] = useState(false);
  const [klaar, setKlaar] = useState(null);
  const kies = async (lijst) => {
    const f = await Promise.all([...lijst].filter((x) => /\.csv$/i.test(x.name)).map(lees));
    if (!f.length) { toast('Kies CSV-bestanden (exports van Dark Web ID of BullPhish ID).', 'r'); return; }
    setFiles(f); setVb(null); setKeuze({});
    setBezig(true);
    try { const r = await act('dw.import.voorbeeld', { files: f }, { msg: 'Bestanden lezen...' }); if (r) setVb(r.orgs); } finally { setBezig(false); }
  };
  const uitvoeren = async () => {
    setBezig(true);
    try {
      const companies = {};
      (vb || []).filter((o) => o.kind !== '?').forEach((o) => { const k = `${o.kind}:${o.key}`; companies[k] = k in keuze ? (keuze[k]?.id ?? null) : 'auto'; });
      const r = await act('dw.import', { files, companies }, { msg: 'Inlezen en gedeeld bewaren...' });
      if (r) setKlaar(r.done);
    } finally { setBezig(false); }
  };
  if (klaar) return (
    <>
      <h3><Upload size={18} style={{ verticalAlign: -3 }} /> Ingelezen</h3>
      <div className="imp-lijst">{klaar.map((o) => (
        <div key={o.kind + o.org} className="imp-rij"><Chip k={o.kind === 'darkweb' ? 'r' : 'b'}>{SOORT[o.kind][0]}</Chip><b>{o.org}</b>
          <span className="hint" style={{ margin: 0 }}>{o.kind === 'darkweb' ? `${o.records} lekken (${o.new} nieuw)` : `${o.reports} periode(s), ${o.users} gebruikers`}{o.company ? ` · ${o.company}` : ' · geen Autotask-bedrijf'}</span></div>))}</div>
      <div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div>
    </>);
  return (
    <>
      <h3><FileUp size={18} style={{ verticalAlign: -3 }} /> Exports inlezen (Dark Web ID en BullPhish ID)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor de historie van voor de koppelingen. Dark Web ID: <b>Compromise List</b> per organisatie (CSV). BullPhish ID: de gebruikersrapporten <b>Organisatie_van_tot_Training.csv</b> en <b>..._Phishing.csv</b>. Opnieuw inlezen vult aan; er komt niets dubbel in. Van persoonsgegevens (adres, telefoon, geboortedatum) bewaart de app alleen wélke soort gelekt is, niet de gegevens zelf.</div>
      <label className="imp-drop" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); kies(e.dataTransfer.files); }}>
        <Upload size={22} /><b>Sleep de CSV-bestanden hierheen</b><span>of klik om ze te kiezen (meerdere tegelijk)</span>
        <input type="file" accept=".csv" multiple onChange={(e) => kies(e.target.files)} style={{ display: 'none' }} />
      </label>
      {bezig && !vb && <Loading text="Bestanden lezen..." />}
      {vb && <div className="imp-lijst">
        {vb.map((o) => {
          const k = `${o.kind}:${o.key}`;
          const gekozen = k in keuze ? keuze[k] : o.company;
          if (o.kind === '?') return <div key={o.org} className="imp-rij onbekend"><Chip k="mu">Onbekend</Chip><b>{o.org}</b><span className="hint" style={{ margin: 0 }}>geen export van Dark Web ID of BullPhish ID; wordt overgeslagen</span></div>;
          const [l, I] = SOORT[o.kind];
          return (
            <div key={k} className="imp-rij">
              <div className="imp-kop"><I size={16} /><Chip k={o.kind === 'darkweb' ? 'r' : 'b'}>{l}</Chip><b>{o.org}</b></div>
              <div className="imp-info">{o.kind === 'darkweb'
                ? <>{o.records} lekken · {o.people} personen · {o.passwords || 0} met wachtwoord{o.period ? ` · ${o.period}` : ''}</>
                : <>{o.users ? `${o.users} gebruikers` : 'nog geen deelnemers in deze export'} · {o.parts.join(' + ')}{o.period ? ` · ${o.period}` : ''}</>}</div>
              <div className="imp-bedrijf"><Building2 size={14} />
                {gekozen ? <b>{gekozen.name}</b> : <span className="hint" style={{ margin: 0 }}>Geen Autotask-bedrijf gevonden</span>}
                {gekozen && <button type="button" className="linkknop" onClick={() => setKeuze((x) => ({ ...x, [k]: null }))}>ontkoppelen</button>}
                <BedrijfKiezer waarde={gekozen} onChange={(b) => setKeuze((x) => ({ ...x, [k]: b }))} />
              </div>
            </div>);
        })}
      </div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={bezig || !vb || !vb.some((o) => o.kind !== '?')} onClick={uitvoeren}>{bezig && vb ? 'Bezig...' : 'Inlezen'}</button></div>
    </>);
}

// Instellingen: wat er al is ingelezen, met verwijderen
export function IngelezenExports() {
  const [d, setD] = useState(null);
  const laad = () => api('dw.import.lijst', {}, { quiet: true }).then(setD).catch(() => setD({ items: [] }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading />;
  return (
    <div className="card" style={{ padding: 18, marginBottom: 12 }}>
      <h3 style={{ marginTop: 0 }}><FileUp size={18} /> Ingelezen exports</h3>
      <div className="hint" style={{ marginTop: 0 }}>Historie uit exports van Dark Web ID en BullPhish ID, naast wat de koppelingen automatisch binnenhalen.</div>
      {!d.items.length && <Msg kind="info">Nog niets ingelezen.</Msg>}
      <div className="imp-lijst">{d.items.map((o) => (
        <div key={o.kind + o.key} className="imp-rij"><div className="imp-kop"><Chip k={o.kind === 'darkweb' ? 'r' : 'b'}>{SOORT[o.kind][0]}</Chip><b>{o.org}</b>
          <span className="hint" style={{ margin: 0 }}>{o.kind === 'darkweb' ? `${o.count} lekken` : `${o.count} periode(s)`} · {o.company || 'geen Autotask-bedrijf'} · {o.importedAt}{o.by ? ` door ${o.by}` : ''}</span>
          {d.canImport && <Btn s v="dl" icon={Trash2} style={{ marginLeft: 'auto' }} onClick={async () => { if (await ask(`De ingelezen ${SOORT[o.kind][0]}-gegevens van ${o.org} verwijderen?`, 'Verwijderen', true) && await act('dw.import.weg', { kind: o.kind, key: o.key }, { msg: 'Verwijderen...' })) laad(); }}>Verwijderen</Btn>}</div></div>))}</div>
      {d.canImport && <div className="btns" style={{ marginTop: 10 }}><Btn v="p" icon={Upload} onClick={async () => { if (await exportsInlezen()) laad(); }}>Exports inlezen</Btn></div>}
    </div>);
}
