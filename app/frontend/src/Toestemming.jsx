// Eigen Justdata-tenant: de app mist nog toestemming voor nieuwe rechten (vroeger: opzetten_app.py). Eén knop, inloggen als Global Administrator.
import { useEffect, useRef, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { act, api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn } from './ui.jsx';

export function Toestemming({ tekst, klaar }) {
  const [job, setJob] = useState(null);
  const t = useRef(null);
  useEffect(() => () => clearTimeout(t.current), []);
  const volg = () => api('app.rechten.status', {}, { quiet: true, nobusy: true }).then((r) => {
    setJob(r.job);
    if (r.job.busy) t.current = setTimeout(volg, 1500);
    else if (r.job.done) setTimeout(klaar, 1500);
  }).catch(() => { t.current = setTimeout(volg, 3000); });
  const start = async () => { if (await act('app.rechten.inrichten', {}, { msg: 'Browser openen...' })) { setJob({ busy: true, steps: [] }); volg(); } };
  return <div className="ap-blok">
    <Msg kind="warn">{tekst}</Msg>
    {job?.steps?.length > 0 && <ul className="hint" style={{ margin: '4px 0' }}>{job.steps.map((x, i) => <li key={i}>{x}</li>)}</ul>}
    {job?.error && <Msg kind="err">{job.error}</Msg>}
    <div className="btns"><Btn v="p" icon={ShieldCheck} disabled={job?.busy} onClick={start}>{job?.busy ? 'Bezig (log in in de browser)...' : 'Toestemming bijwerken'}</Btn></div>
  </div>;
}
