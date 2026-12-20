// Voortgang van klussen die in de backend doorlopen (job.status). Een klus volgt zichzelf hier, los van het venster: sluit je het venster,
// dan staat hij rechtsonder (KlusDock) met het percentage en wat er nu gebeurt. Klik = venster weer open.
import { useEffect, useState, useSyncExternalStore } from 'react';
import { AlertTriangle, CheckCircle2, Download, X, XCircle } from 'lucide-react';
import { api, getTenant } from './api.js';
import { openModal } from './overlays.jsx';
import { Btn, csv } from './ui.jsx';

let klussen = [];   // [{id, k, opts, open, klant}]
const subs = new Set();
const zet = (l) => { klussen = l; subs.forEach((f) => f()); };
const wijzig = (id, p) => zet(klussen.map((x) => (x.id === id ? { ...x, ...p } : x)));
const useKlussen = () => useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => klussen);

// M12: het scherm dat de klus startte bijwerken als de klus echt klaar is (niet al bij het sluiten van het venster), en alleen bij dezelfde klant
const naKlaar = (x, k) => {
  const f = x.opts?.naKlaar;
  if (!f || (k.tenant && k.tenant !== getTenant())) return;
  try { f(k); } catch { /* scherm is al gesloten */ }
};

async function volg(id) {
  let mis = 0;
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    const x = klussen.find((y) => y.id === id);
    if (!x) return;
    let n = null;
    try { n = await api('job.status', { id }, { quiet: true, nobusy: true, tenant: '' }); mis = 0; } catch { mis += 1; }   // geen klant meesturen: wisselen van klant stopt het volgen niet
    if (n?.onbekend || mis > 20) { wijzig(id, { k: { ...x.k, bezig: false, kwijt: true, pct: 100 } }); naKlaar(x, { ...x.k, kwijt: true }); return; }
    if (n) {
      wijzig(id, { k: n });
      if (!n.bezig) { window.dispatchEvent(new CustomEvent('jd-klus-klaar', { detail: { id, titel: n.titel, klant: x.klant } })); naKlaar(x, n); return; }
    }
  }
}
const duur = (s) => (s < 60 ? `${s || 0} s` : `${Math.floor(s / 60)} min ${s % 60} s`);
// M16: gelukt, maar met een fout of aandachtspunt binnen dat item (bijv. een onderdeel van de NEN-inrichting): geen groen vinkje
const aandacht = (r) => r.ok && ((r.problems && r.problems.length > 0) || r.errors > 0);
const uitslag = (k) => {
  if (k.kwijt) return 'De voortgang is niet meer te volgen. Kijk op het scherm zelf of het gelukt is.';
  const a = (k.resultaten || []).filter(aandacht).length;
  return `Klaar: ${k.ok} gelukt${a ? ` (waarvan ${a} met een fout of aandachtspunt)` : ''}${k.fout ? `, ${k.fout} mislukt` : ''}.`;
};

function Voortgang({ id, close }) {
  const x = useKlussen().find((y) => y.id === id);
  if (!x) return null;
  const { k, opts } = x;
  const { kolommen, csv: csvNaam } = opts;
  const res = k.resultaten || [];
  const nu = k.nu || [];
  return (
    <>
      <h3>{k.titel}</h3>
      <div className="klus-kop"><span>{k.bezig ? `${k.klaar} van ${k.totaal} klaar${k.sec > 4 ? `, ${duur(k.sec)} bezig` : ''}` : uitslag(k)}</span><b>{k.pct ?? 0}%</b></div>
      <div className={'bar' + (k.bezig ? '' : k.fout ? ' full' : '')} style={{ margin: '8px 0 12px' }}><i style={{ width: `${k.pct ?? 0}%` }} /></div>
      <div className="list" style={{ maxHeight: '42vh' }}>
        {res.map((r, i) => (
          <div key={i} className="li" style={{ cursor: 'default', alignItems: 'flex-start' }}>
            {!r.ok ? <XCircle size={16} color="var(--rd)" style={{ flex: 'none', marginTop: 3 }} />
              : aandacht(r) ? <AlertTriangle size={16} color="var(--or)" style={{ flex: 'none', marginTop: 3 }} />
                : <CheckCircle2 size={16} color="var(--gr)" style={{ flex: 'none', marginTop: 3 }} />}
            <span className="m"><b>{r.naam}</b>
              <small style={{ whiteSpace: 'normal' }}>
                {r.ok ? (kolommen || []).map(([key, label]) => (r[key] ? `${label}: ${r[key]}` : '')).filter(Boolean).join(' · ') : r.fout}
                {r.problems?.length === 1 ? ' · Let op: ' + r.problems[0] : ''}
                {r.problems?.length > 1 && <><br />Let op:<ul className="klus-let">{r.problems.map((p, j) => <li key={j}>{p}</li>)}</ul></>}
              </small></span>
          </div>
        ))}
        {nu.map((r) => (
          <div key={r.naam} className="li" style={{ cursor: 'default', alignItems: 'flex-start' }}>
            <span className="klus-draai" aria-hidden="true" /><span className="m"><b>{r.naam}</b><small style={{ whiteSpace: 'normal' }}>{r.stap || 'Bezig'}</small></span>
          </div>))}
        {!res.length && !nu.length && k.bezig && <div className="li empty">Wordt gestart...</div>}
      </div>
      <div className="foot">
        {csvNaam && !k.bezig && res.length > 0 && (
          <Btn icon={Download} onClick={() => csv(csvNaam, [['Naam', 'Gelukt', ...(kolommen || []).map((y) => y[1]), 'Fout'],
            ...res.map((r) => [r.naam, r.ok ? 'ja' : 'nee', ...(kolommen || []).map((y) => r[y[0]] ?? ''), r.fout || ''])])}>Exporteren (CSV)</Btn>
        )}
        <Btn v="p" onClick={() => close(true)}>{k.bezig ? 'Verder werken, volgen rechtsonder' : 'Sluiten'}</Btn>
      </div>
    </>
  );
}

function tonen(id) {
  wijzig(id, { open: true });
  return openModal((close) => <Voortgang id={id} close={close} />, { wide: true }).then(() => {
    const x = klussen.find((y) => y.id === id);
    if (x && !x.k.bezig) zet(klussen.filter((y) => y.id !== id)); else wijzig(id, { open: false });
    return x ? x.k : null;
  });
}

// Start een klus (resultaat van een api-aanroep die een klus teruggeeft) en toon de voortgang. Resolves bij sluiten.
export function toonKlus(start, opts = {}) {
  if (!start) return Promise.resolve(null);
  const klant = document.querySelector('.nav-klant b')?.textContent || '';
  zet([...klussen.filter((x) => x.id !== start.id), { id: start.id, k: start, opts, open: true, klant }]);
  volg(start.id);
  return tonen(start.id);
}

// Rechtsonder, op elk scherm: lopende en net afgeronde klussen waarvan het venster dicht is.
export function KlusDock() {
  const l = useKlussen().filter((x) => !x.open);
  const [, tik] = useState(0);
  useEffect(() => { const f = () => tik((n) => n + 1); window.addEventListener('jd-klus-klaar', f); return () => window.removeEventListener('jd-klus-klaar', f); }, []);
  useEffect(() => {   // plek maken voor de meldingen, die ook rechtsonder staan
    document.body.style.setProperty('--klus-h', l.length ? `${Math.min(l.length, 4) * 70}px` : '0px');
  }, [l.length]);
  if (!l.length) return null;
  return (
    <div className="klus-dock" aria-live="polite">
      {l.slice(-4).map(({ id, k, klant }) => {
        const s = !k.bezig ? (k.kwijt || k.fout ? 'fout' : 'ok') : 'loopt';
        const nu = (k.nu || [])[0];
        return (
          <div key={id} className={`klus-chip ${s}`}>
            <button type="button" className="klus-open" onClick={() => tonen(id)} title="Openen">
              <span className="klus-ring" style={{ '--p': k.pct ?? 0 }}><b>{s === 'ok' ? <CheckCircle2 size={18} /> : s === 'fout' ? <XCircle size={18} /> : `${k.pct ?? 0}%`}</b></span>
              <span className="klus-t"><b>{k.titel}{klant ? ` · ${klant}` : ''}</b><small>{k.bezig ? (nu ? `${nu.naam}${nu.stap ? `: ${nu.stap}` : ''}` : 'Wordt gestart') : uitslag(k)}</small></span>
            </button>
            {!k.bezig && <button type="button" className="klus-x" aria-label="Weghalen" onClick={() => zet(klussen.filter((x) => x.id !== id))}><X size={15} /></button>}
          </div>);
      })}
    </div>);
}
