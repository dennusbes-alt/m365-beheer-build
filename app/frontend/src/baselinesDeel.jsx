// Gedeelde onderdelen van Beveiliging > Baselines (Baselines.jsx, BaselinesBeheer.jsx, BaselinesBewaking.jsx).
import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, CircleSlash, ClipboardCheck, ListChecks, ShieldQuestion } from 'lucide-react';
import { api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { toonKlus } from './Klus.jsx';
import { Btn, Chip, cx, Leeg, Loading } from './ui.jsx';

export const STATUS = {
  ok: ['In orde', 'g', CheckCircle2], afwijking: ['Afwijking', 'r', AlertTriangle], rapport: ['Alleen rapporteren', 'o', ShieldQuestion],
  geaccepteerd: ['Geaccepteerd', 'b', ClipboardCheck], nvt: ['Niet in licentie', 'mu', CircleSlash], onbekend: ['Onbekend', 'mu', ShieldQuestion],
};
export const VOLG = { afwijking: 0, rapport: 1, onbekend: 2, geaccepteerd: 3, ok: 4, nvt: 5 };
export const SOORT = { pakket: 'Pakketten', norm: 'Normenkaders', eigen: 'Eigen baselines' };
const scoreKleur = (s) => (s == null ? 'mu' : s >= 90 ? 'g' : s >= 70 ? 'o' : 'r');

export function Score({ s, klein }) {
  if (s == null) return <span className="bl-score mu">nog niet gemeten</span>;
  return <span className={cx('bl-score', scoreKleur(s), klein && 'klein')} title={`${s}% volgens de baseline`}><i style={{ width: `${s}%` }} /><b>{s}%</b></span>;
}

export const StatusChip = ({ s }) => { const [l, k, I] = STATUS[s] || STATUS.onbekend; return <Chip k={k}><I size={12} style={{ verticalAlign: -2, marginRight: 3 }} />{l}</Chip>; };

export const OrgChip = ({ org }) => (org ? <Chip k={org.done === org.total ? 'g' : 'mu'} title="Organisatorische maatregelen afgevinkt">organisatorisch {org.done}/{org.total}</Chip> : null);

// Volg een klus zonder venster: geeft {pct, klaar, totaal, resultaten, bezig}
export function useKlusStand(id) {
  const [k, setK] = useState(null);
  useEffect(() => {
    if (!id) { setK(null); return undefined; }
    let uit = false;
    const tik = async () => {
      const n = await api('job.status', { id }, { quiet: true }).catch(() => null);
      if (uit) return;
      if (n) setK(n);
      if (!n || n.bezig) setTimeout(tik, 1200);
    };
    tik();
    return () => { uit = true; };
  }, [id]);
  return k;
}

// Wat er per klant verandert (resultaten van bl.voorbeeld)
export function Voorbeeld({ stand, regel }) {
  if (!stand) return <Loading text="Klanten controleren..." />;
  const res = [...(stand.resultaten || [])].sort((a, b) => String(a.naam).localeCompare(String(b.naam), 'nl'));
  return (
    <div className="bl-voorbeeld">
      {stand.bezig && <div className="klus-kop"><span>{stand.klaar} van {stand.totaal} klanten gecontroleerd</span><b>{stand.pct}%</b></div>}
      {stand.bezig && <div className="bar" style={{ margin: '6px 0 12px' }}><i style={{ width: `${stand.pct}%` }} /></div>}
      {res.map((r) => !r.ok ? (
        <div key={r.naam} className="bl-vb fout"><b>{r.naam}</b><Msg kind="err">{r.fout}</Msg></div>
      ) : (
        <details key={r.tid} className="bl-vb" open={res.length <= 3}>
          <summary><b>{r.name}</b> <small className="mu">{r.product}</small>{' '}
            {r.plan.change.length ? <Chip k="o">{r.plan.change.length} wijziging(en)</Chip> : <Chip k="g">niets te wijzigen</Chip>}
            {r.plan.login?.length > 0 && <Chip k="b">{r.plan.login.length} met klantaanmelding</Chip>}
            {r.plan.manual.length > 0 && <Chip k="mu">{r.plan.manual.length} handmatig</Chip>}
            <Chip k="g">{r.plan.ok.length} al in orde</Chip>{r.plan.nvt.length > 0 && <Chip k="mu">{r.plan.nvt.length} niet in licentie</Chip>}
            {r.plan.change.some((x) => regel[x.key]?.ca) && <Chip k="b">voorwaardelijke toegang: eerst alleen rapporteren</Chip>}
          </summary>
          <ul>{r.plan.change.map((x) => <li key={x.key}><b>{regel[x.key]?.title || x.key}</b>: <span className="mu">{x.text}</span></li>)}</ul>
          {r.plan.login?.length > 0 && <><h5>Alleen met een beheerder van de klant (daarna per klant met 'Inloggen en herstellen')</h5><ul>{r.plan.login.map((x) => <li key={x.key}><b>{regel[x.key]?.title || x.key}</b>: <span className="mu">{x.text}</span></li>)}</ul></>}
          {r.plan.manual.length > 0 && <><h5>Handmatig</h5><ul>{r.plan.manual.map((x) => <li key={x.key}><b>{regel[x.key]?.title || x.key}</b>: {x.how}</li>)}</ul></>}
          {r.plan.unknown.length > 0 && <><h5>Niet te lezen (wordt wel geprobeerd)</h5><ul>{r.plan.unknown.map((x) => <li key={x.key}>{regel[x.key]?.title || x.key}: <span className="mu">{x.text}</span></li>)}</ul></>}
        </details>))}
      {!stand.bezig && !res.length && <Leeg klein icon={ListChecks} titel="Geen klanten gecontroleerd" />}
    </div>);
}

// Inhoud van een vastgelegde policy of een back-up (JSON, leesbaar)
export function JsonBlok({ data, max = '46vh' }) {
  return <pre className="bl-json" style={{ maxHeight: max }}>{JSON.stringify(data, null, 2)}</pre>;
}

export function beleidBekijken(key) {
  return openModal((close) => <BeleidVenster k={key} close={close} />, { wide: true });
}

function BeleidVenster({ k, close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { api('bl.beleid', { key: k }, { quiet: true }).then(setD).catch((e) => setFout(String(e.message || e))); }, [k]);
  return (
    <>
      <h3>{d?.title || 'Vastgelegde policy'}</h3>
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading /> : (
        <>
          <p className="mu">Zo staat de policy in de baseline: groepen, locaties en authenticatiesterktes op naam (grp:, loc:, str:), zonder ids van de voorbeeldklant.
            Bij elke klant zoekt de app ze op naam op; een ontbrekende groep wordt als lege beveiligingsgroep aangemaakt.</p>
          {d.skip && <Msg kind="warn">{d.skip}</Msg>}
          {d.warn?.length > 0 && <Msg kind="info">{d.warn.join(' ')}</Msg>}
          <JsonBlok data={d.content} />
        </>)}
      <div className="foot"><Btn v="p" onClick={() => close()}>Sluiten</Btn></div>
    </>);
}

// Bevestigen binnen een venster (de app toont één venster tegelijk: ask() zou het klantvenster sluiten)
export function Bevestig({ children, ok, nee, okTekst = 'Ja', bezig, gevaar }) {
  return (
    <div className={'bl-bevestig' + (gevaar ? ' gevaar' : '')}>
      <div>{children}</div>
      <div className="bl-balk" style={{ margin: '8px 0 0' }}><span className="sp" /><Btn s onClick={nee} disabled={bezig}>Annuleren</Btn><Btn s v="p" onClick={ok} disabled={bezig}>{okTekst}</Btn></div>
    </div>);
}

// Klus tonen en wachten tot hij echt klaar is (ook als het venster eerder is gesloten): geeft de eindstand met resultaten
export async function klusKlaar(k, opts) {
  let r = await toonKlus(k, opts);
  if (!k?.id || (r && !r.bezig)) return r;
  toast('Loopt nog op de achtergrond; het overzicht verschijnt zodra het klaar is.', '');
  for (;;) {
    await new Promise((ok) => setTimeout(ok, 2000));
    r = await api('job.status', { id: k.id }, { quiet: true }).catch(() => null);
    if (!r || !r.bezig) return r;
  }
}
