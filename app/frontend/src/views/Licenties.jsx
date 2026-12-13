import { useEffect, useState } from 'react';
import { AlertTriangle, Download, Gift, KeyRound, PackageOpen, Users } from 'lucide-react';
import { getSkus, getUsers } from '../store.jsx';
import { Btn, Card, Chip, Loading, csv } from '../ui.jsx';
import { Kpi, KopTegels } from '../Rijk.jsx';
import { freeTxt } from './Gebruikers.jsx';

const STATUS = { Warning: 'Loopt af', Suspended: 'Geschorst', LockedOut: 'Geblokkeerd' };

export default function Licenties() {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState(null);
  const [toon, setToon] = useState('alle');
  useEffect(() => {
    Promise.all([getSkus(), getUsers()]).then(([skus, users]) => setD({ skus, users })).catch(() => setD({ skus: [], users: [] }));
  }, []);
  if (!d) return <Loading text="Licenties ophalen..." />;
  const betaald = d.skus.filter((s) => s.kind !== 'gratis');
  const gratis = d.skus.filter((s) => s.kind === 'gratis');
  // M15: een abonnement dat afloopt of geschorst is, is geen tekort: dan verlengen in plaats van bijbestellen
  const afloop = (x) => x.warning > 0 || x.suspended > 0 || x.lockedOut > 0 || ['Warning', 'Suspended', 'LockedOut'].includes(x.status);
  const tekort = betaald.filter((s) => s.free < 0 && !afloop(s));
  const aflopend = betaald.filter(afloop);
  const ongebruikt = betaald.reduce((n, s) => n + Math.max(0, s.free), 0);
  const s = d.skus.find((x) => x.id === sel);
  const wie = s ? d.users.filter((u) => u.lic.includes(s.id)) : [];
  const rij = (x) => {
    const pct = x.total && x.total < 1000 ? Math.min(100, (x.used / x.total) * 100) : 0;
    return (
      <tr key={x.id} className={'click' + (sel === x.id ? ' on' : '')} onClick={() => setSel(x.id)}>
        <td className="sk"><b>{x.name}</b><small>{x.desc}</small>
          {afloop(x) && <small style={{ color: 'var(--or)' }}>{[STATUS[x.status], x.warning > 0 && `${x.warning} in verloopperiode`, x.suspended > 0 && `${x.suspended} geschorst`, x.lockedOut > 0 && `${x.lockedOut} geblokkeerd`].filter(Boolean).join(' · ')}: verlengen, niet bijbestellen</small>}</td>
        <td>{x.kind === 'gratis' && x.total >= 1000 ? 'onbeperkt' : x.total}</td>
        <td>{x.used}</td>
        <td>{freeTxt(x)}</td>
        <td style={{ width: '16%' }}><div className={'bar' + (x.free < 0 ? ' over' : x.free === 0 && x.total < 1000 ? ' full' : '')}><i style={{ width: pct + '%' }} /></div></td>
      </tr>
    );
  };
  return (
    <>
      <h2>Licenties</h2>
      <p className="sub">Wat is ingekocht, wat is toegewezen en wat is nog vrij. Klik op een licentie om te zien wie hem heeft.</p>
      <KopTegels>
        <Kpi icon={KeyRound} n={betaald.length} l="Betaalde licentiesoorten" s={`${betaald.reduce((n, x) => n + (x.used || 0), 0)} toegewezen`} k="c" on={toon === 'alle'} onClick={() => setToon('alle')} />
        <Kpi icon={PackageOpen} n={ongebruikt} l="Ongebruikt (betaald)" s="klik: alleen licenties met vrije plekken" k={ongebruikt ? 'o' : 'g'} on={toon === 'vrij'} onClick={() => setToon(toon === 'vrij' ? 'alle' : 'vrij')} />
        <Kpi icon={AlertTriangle} n={tekort.length} l="Licenties met tekort" s="meer toegewezen dan ingekocht" k={tekort.length ? 'r' : 'g'} on={toon === 'tekort'} onClick={() => setToon(toon === 'tekort' ? 'alle' : 'tekort')} />
        {aflopend.length > 0 && <Kpi icon={AlertTriangle} n={aflopend.length} l="Abonnement loopt af" s="verlengen in plaats van bijbestellen" k="o" on={toon === 'afloop'} onClick={() => setToon(toon === 'afloop' ? 'alle' : 'afloop')} />}
        <Kpi icon={Gift} n={gratis.length} l="Gratis / proef" s="technische en proeflicenties" k="b" on={toon === 'gratis'} onClick={() => setToon(toon === 'gratis' ? 'alle' : 'gratis')} />
      </KopTegels>
      <div className="cols2" style={{ gridTemplateColumns: 'minmax(0, 1.5fr) minmax(0, 1fr)' }}>
        <Card title="Overzicht" icon={KeyRound}>
          <table>
            <thead><tr><th>Licentie</th><th>Ingekocht</th><th>Toegewezen</th><th>Nog vrij</th><th /></tr></thead>
            <tbody>
              {toon !== 'gratis' && <>
                <tr className="sec"><td colSpan={5}>Betaalde licenties</td></tr>
                {betaald.filter((x) => (toon === 'vrij' ? x.free > 0 : toon === 'tekort' ? x.free < 0 && !afloop(x) : toon === 'afloop' ? afloop(x) : true)).map(rij)}</>}
              {(toon === 'alle' || toon === 'gratis') && gratis.length > 0 && <tr className="sec"><td colSpan={5}>Gratis, proefversies en technische licenties</td></tr>}
              {(toon === 'alle' || toon === 'gratis') && gratis.map(rij)}
            </tbody>
          </table>
        </Card>
        <div className="sticky">
          {s ? (
            <Card title={`${s.name}: ${wie.length} gebruiker(s)`} icon={Users}
              right={<Btn s icon={Download} onClick={() => csv(`licentie-${s.part}.csv`, [['Naam', 'E-mailadres', 'Actief'], ...wie.map((u) => [u.name, u.upn, u.on ? 'ja' : 'nee'])])}>CSV</Btn>}>
              <table><tbody>
                {wie.map((u) => <tr key={u.id}><td>{u.name}<div className="hint" style={{ margin: 0 }}>{u.upn}</div></td><td className="r">{!u.on && <Chip k="r">geblokkeerd</Chip>}</td></tr>)}
                {!wie.length && <tr><td className="hint">Geen gebruikers.</td></tr>}
              </tbody></table>
              <div className="hint">Technische naam: <code>{s.part}</code></div>
            </Card>
          ) : <div className="card muted"><Users size={18} />Klik op een licentie om te zien wie hem heeft.</div>}
        </div>
      </div>
    </>
  );
}
