// Welke Microsoft 365-licenties heeft de klant nu vrij? Live uit Microsoft, zodat een medewerker dat bij een nieuwe gebruiker meteen ziet.
// value/onChange (optioneel): de gekozen licentie, die gaat mee naar het scherm Nieuwe gebruiker.
import { useEffect, useState } from 'react';
import { CheckCircle2, KeyRound, RefreshCw } from 'lucide-react';
import { api } from './api.js';
import { Btn, Loading } from './ui.jsx';

export function useLicentiesNu(t, aan = true) {   // undefined = bezig
  const [d, setD] = useState(undefined);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!aan) return undefined;
    let weg = false;
    setD(undefined);
    api('lic.vrij', { companyId: t.companyId, company: t.company || '', fresh: true }, { quiet: true })
      .then((r) => {
        if (weg) return;
        const l = r.licenses.filter((s) => s.kind !== 'gratis').sort((a, b) => (a.mailbox === false) - (b.mailbox === false) || (a.free === 0) - (b.free === 0) || a.name.localeCompare(b.name, 'nl'));
        setD({ ok: !r.reason, reason: r.reason || '', at: r.at || '', licenses: l, vrij: l.reduce((n_, s) => n_ + s.free, 0) });
      })
      .catch((e) => { if (!weg) setD({ ok: false, reason: e.message, licenses: [] }); });
    return () => { weg = true; };
  }, [t.companyId, t.company, aan, n]); // eslint-disable-line react-hooks/exhaustive-deps
  return [d, () => setN((x) => x + 1)];
}

export function LicentiesNu({ d, opnieuw, value, onChange }) {
  return (
    <div className="nlv-blok">
      <div className="nlv-kop"><KeyRound size={14} /><b>Licenties van deze klant{d?.at ? `, stand ${d.at}` : ''}</b><span />{d && <Btn s icon={RefreshCw} onClick={opnieuw}>Opnieuw kijken</Btn>}</div>
      {!d ? <Loading text="Kijken welke licenties vrij zijn..." /> : !d.ok ? <div className="hint" style={{ margin: 0 }}>{d.reason}</div>
        : !d.licenses.length ? <div className="hint" style={{ margin: 0 }}>Deze klant heeft geen betaalde Microsoft 365-licenties.</div>
          : d.licenses.map((x) => {
            const kies = onChange && x.free > 0;
            const Rij = kies ? 'button' : 'div';
            return (
              <Rij key={x.id} {...(kies ? { type: 'button', onClick: () => onChange(value === x.id ? '' : x.id), 'aria-pressed': value === x.id } : {})} className={`nlv-rij${x.free ? '' : ' op'}${value === x.id ? ' on' : ''}`}>
                <span className="nlv-aantal">{x.free}</span><span className="nlv-naam"><b>{x.name}</b><small>{x.used} van {x.total} in gebruik{x.mailbox === false ? ' · geen postvak' : ''}</small></span>
                {value === x.id ? <CheckCircle2 size={17} /> : <em>{x.free ? `${x.free} vrij` : 'geen vrij'}</em>}
              </Rij>);
          })}
    </div>);
}
