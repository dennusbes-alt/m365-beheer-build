// Nulmeting en voortgangsrapport (PDF) voor de Standaardinrichting en de Inrichting NEN 7510 / NIS2 (ir.*, v2.163.9).
import { useEffect, useState } from 'react';
import { FileText, Flag } from 'lucide-react';
import { act, api } from '../api.js';
import { ask, toast } from '../overlays.jsx';
import { Btn } from '../ui.jsx';

const NAAM = { std: 'Standaardinrichting', mac: 'Standaardinrichting Mac', nen: 'NEN 7510', nis2: 'NIS2' };
const datum = (iso) => { try { return new Date(iso).toLocaleDateString('nl-NL', { day: 'numeric', month: 'long', year: 'numeric' }); } catch { return ''; } };

// Geeft de twee knoppen (voor in de Hero) en een regel met de vastgelegde nulmeting.
export function useInrichtingRapport(kind) {
  const [b, setB] = useState(undefined);
  const [bezig, setBezig] = useState('');
  useEffect(() => {
    let weg = false;
    setB(undefined);
    api('ir.stand', { kind }, { quiet: true }).then((r) => { if (!weg) setB(r.baseline || null); }).catch(() => { if (!weg) setB(null); });
    return () => { weg = true; };
  }, [kind]);
  const nulmeting = async () => {
    if (b && !await ask(`Er is al een nulmeting ${NAAM[kind]} van ${datum(b.at)}${b.by ? ` (${b.by})` : ''}, score ${b.score}%.\n\nEen nieuwe nulmeting vervangt die. Het voortgangsrapport vergelijkt daarna met vandaag.`, 'Nieuwe nulmeting vastleggen')) return;
    setBezig('n');
    try {
      const r = await act('ir.nulmeting', { kind }, { msg: 'Meten en nulmeting vastleggen...' });
      if (r) { setB(r.baseline); toast(`Nulmeting vastgelegd en geopend: ${r.path}`, 'g'); }
    } finally { setBezig(''); }
  };
  const rapport = async () => {
    setBezig('r');
    try {
      const r = await act('ir.rapport', { kind }, { msg: 'Meten en rapport opstellen...' });
      if (r) toast(r.baseline ? `Voortgangsrapport opgeslagen en geopend: ${r.better} verbeterd, ${r.open} nog open. ${r.path}` : `Rapport opgeslagen en geopend: ${r.path}`, 'g');
    } finally { setBezig(''); }
  };
  const knoppen = (<>
    <Btn icon={Flag} onClick={nulmeting} disabled={!!bezig} title="De stand van nu vastleggen als nulmeting en als PDF opslaan">{bezig === 'n' ? 'Bezig...' : 'Nulmeting (PDF)'}</Btn>
    <Btn icon={FileText} onClick={rapport} disabled={!!bezig} title={b ? 'De stand van nu vergeleken met de nulmeting, als PDF' : 'De stand van nu als PDF'}>{bezig === 'r' ? 'Bezig...' : b ? 'Voortgangsrapport (PDF)' : 'Rapport (PDF)'}</Btn>
  </>);
  const regel = b === undefined ? null : (<div className="hint">{b
    ? `Nulmeting ${NAAM[kind]} vastgelegd op ${datum(b.at)}${b.by ? ` door ${b.by}` : ''} (score ${b.score}%). Het voortgangsrapport laat zien wat er sindsdien is verbeterd en wat nog open staat.`
    : `Nog geen nulmeting ${NAAM[kind]} vastgelegd. Leg die vast vóór het inrichten, dan laat het voortgangsrapport later zien wat er is verbeterd.`}</div>);
  return { knoppen, regel };
}
