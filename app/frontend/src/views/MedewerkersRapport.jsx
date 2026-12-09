import { useEffect, useMemo, useState } from 'react';
import { FileDown, FileSpreadsheet, RefreshCw, RotateCcw, Save } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, toast } from '../overlays.jsx';
import { AllesVink, Btn, Check, Chip, Loading, SearchBox, csv, datum } from '../ui.jsx';

// Rapport 'Actieve medewerkers' voor de klant: voorstel van de app, aan te passen (scanaccounts e.d. eruit), dan PDF of Excel.
const KOLOMMEN = [['mail', 'E-mailadres'], ['title', 'Functie'], ['dept', 'Afdeling'], ['office', 'Locatie'], ['licenses', 'Licenties']];

export default function MedewerkersRapport({ close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [mee, setMee] = useState(new Set());
  const [q, setQ] = useState('');
  const [toon, setToon] = useState('alle');
  const [kol, setKol] = useState({ mail: true, title: true, dept: false, office: false, licenses: true });
  const [noot, setNoot] = useState('');
  const [bezig, setBezig] = useState('');

  const laad = () => {
    setD(null); setFout('');
    api('mw.rapport').then((r) => { setD(r); setMee(new Set(r.rows.filter((x) => x.include).map((x) => x.id))); }).catch((e) => setFout(e.message));
  };
  useEffect(laad, []);

  const rows = d?.rows || [];
  const lijst = useMemo(() => {
    const t = q.trim().toLowerCase();
    return rows.filter((r) => (toon === 'alle' || (toon === 'mee' ? mee.has(r.id) : toon === 'uit' ? !mee.has(r.id) : r.reasons.length))
      && (!t || [r.name, r.upn, r.mail, r.title, r.dept, ...(r.licenses || [])].join(' ').toLowerCase().includes(t)));
  }, [rows, q, toon, mee]);
  const gekozen = rows.filter((r) => mee.has(r.id));
  const afwijkend = rows.filter((r) => mee.has(r.id) !== r.suggest);

  const zet = (id, aan) => setMee((s) => { const n = new Set(s); aan ? n.add(id) : n.delete(id); return n; });

  const bewaar = async (stil) => {
    try {
      await api('mw.keuze', { exclude: rows.filter((r) => !mee.has(r.id) && r.suggest).map((r) => r.id), include: rows.filter((r) => mee.has(r.id) && !r.suggest).map((r) => r.id) });
      if (!stil) toast('Keuze bewaard voor deze klant (ook voor collega\'s).');
    } catch (e) { if (!stil) toast(e.message, 'err'); }
  };

  const pdf = async () => {
    setBezig('pdf');
    try {
      bewaar(true);
      const r = await act('mw.pdf', { rows: gekozen, columns: kol, company: d.company, note: noot }, { msg: 'Rapport maken...' });
      toast('Rapport opgeslagen in Downloads: ' + r.path.split(/[\\/]/).pop());
    } catch (e) { toast(e.message, 'err'); } finally { setBezig(''); }
  };
  const excel = () => {
    bewaar(true);
    const kop = ['Naam', 'Voornaam', 'Achternaam', ...KOLOMMEN.filter(([k]) => kol[k]).map(([, l]) => l)];
    const veld = (r, k) => (k === 'licenses' ? (r.licenses || []).join(', ') : k === 'mail' ? (r.mail || r.upn) : r[k]);
    csv(`Actieve-medewerkers-${(d.company || 'klant').replace(/[^\w-]+/g, '-')}.csv`,
      [kop, ...gekozen.map((r) => [r.name, r.given, r.surname, ...KOLOMMEN.filter(([k]) => kol[k]).map(([k]) => veld(r, k))])]);
  };

  if (fout) return <><h3>Rapport actieve medewerkers</h3><Msg kind="err">{fout}</Msg><div className="btns"><Btn onClick={laad} icon={RefreshCw}>Opnieuw</Btn><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  if (!d) return <><h3>Rapport actieve medewerkers</h3><Loading text="Medewerkers met licentie ophalen..." /></>;
  const twijfel = rows.filter((r) => r.reasons.length).length;

  return (
    <div className="mwr">
      <h3>Rapport actieve medewerkers - {d.company}</h3>
      <p className="sub" style={{ marginTop: 0 }}>
        Actieve accounts met een betaalde licentie. Accounts die waarschijnlijk geen medewerker zijn (scanner, functiepostvak, beheerder{d.signIn ? ', lang niet aangemeld' : ''}) staan al uitgevinkt.
        Vink aan of uit wat wel of niet in het rapport hoort; de keuze wordt per klant bewaard.
      </p>
      <div className="mwr-tegels">
        <div className="mwr-t mwr-hoofd"><b>{gekozen.length}</b><span>in het rapport</span></div>
        <div className="mwr-t"><b>{rows.length}</b><span>accounts met licentie</span></div>
        <div className="mwr-t"><b>{twijfel}</b><span>mogelijk geen medewerker</span></div>
        <div className="mwr-t"><b>{afwijkend.length}</b><span>zelf aangepast</span></div>
      </div>
      <div className="filters" style={{ margin: '10px 0 6px' }}>
        {[['alle', 'Alle'], ['mee', 'In rapport'], ['uit', 'Weggelaten'], ['twijfel', 'Mogelijk geen medewerker']].map(([k, l]) => (
          <button key={k} className={toon === k ? 'on' : ''} onClick={() => setToon(k)}>{l}</button>))}
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          {afwijkend.length > 0 && <button title="Terug naar het voorstel van de app" onClick={() => setMee(new Set(rows.filter((r) => r.suggest).map((r) => r.id)))}><RotateCcw size={13} />Voorstel</button>}
          <button onClick={laad}><RefreshCw size={13} />Vernieuwen</button>
        </span>
      </div>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam, adres, functie, licentie..." />
      <div className="mwr-lijst">
        <div className="mwr-rij mwr-kop">
          <AllesVink ids={lijst.map((r) => r.id)} value={[...mee]} onChange={(v) => setMee(new Set(v))} label="Naam" />
          <span>Licenties</span><span>Laatst aangemeld</span>
        </div>
        {lijst.map((r) => (
          <label key={r.id} className={'mwr-rij' + (mee.has(r.id) ? '' : ' mwr-uit')}>
            <input type="checkbox" checked={mee.has(r.id)} onChange={(e) => zet(r.id, e.target.checked)} />
            <span><b>{r.name}</b><small>{r.mail || r.upn}{r.title ? ' · ' + r.title : ''}</small>
              {r.reasons.length > 0 && <small className="mwr-reden">{r.reasons.join(' · ')}</small>}</span>
            <span className="mwr-lic">{(r.licenses || []).map((l) => <Chip key={l}>{l}</Chip>)}</span>
            <span className="mwr-dat">{d.signIn ? (r.lastSignIn ? datum(r.lastSignIn) : 'nooit') : '-'}</span>
          </label>))}
        {!lijst.length && <div className="hint" style={{ padding: 12 }}>Niets gevonden.</div>}
      </div>
      <div className="mwr-opties">
        <span className="mwr-label">Kolommen in het rapport:</span>
        {KOLOMMEN.map(([k, l]) => <Check key={k} checked={!!kol[k]} onChange={(v) => setKol({ ...kol, [k]: v })}>{l}</Check>)}
      </div>
      <input className="mwr-noot" value={noot} onChange={(e) => setNoot(e.target.value)} placeholder="Optionele opmerking bovenaan het rapport (bijv. 'Overzicht op verzoek van de directie')" />
      <div className="btns">
        <Btn onClick={() => close()}>Sluiten</Btn>
        <Btn icon={Save} onClick={() => bewaar(false)}>Keuze bewaren</Btn>
        <Btn icon={FileSpreadsheet} disabled={!gekozen.length} onClick={excel}>Excel (CSV)</Btn>
        <Btn v="p" icon={FileDown} disabled={!gekozen.length || bezig} onClick={pdf}>{bezig ? 'Bezig...' : `PDF-rapport (${gekozen.length})`}</Btn>
      </div>
    </div>
  );
}
