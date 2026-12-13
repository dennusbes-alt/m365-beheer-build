// Projecttaak als eigen venster (zoals het ticketvenster): openen met openTaak(projectId, taskId) of event 'jd-taak'.
// Blijft open terwijl je elders in de app werkt; minimaliseren naar de balk onderin en weer groot maken.
import { useEffect, useState } from 'react';
import { AppWindow, BriefcaseBusiness, CheckCircle2, Clock, Hand, Link2, RefreshCw, StickyNote, UserCheck, X } from 'lucide-react';
import { act, api, nieuwVenster, lees } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import { zetActiefTicket } from './ActiefTicket.jsx';
import { boekTaakTijd } from './Projecten.jsx';
import { TijdKlok, klokMinuten } from './Klok.jsx';
import { TaakWerkBlok } from './ProjectWerk.jsx';

const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '-');

export default function TaakVenster({ projectId, taskId, onClose, onMin, onInfo }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [me, setMe] = useState(null);
  const laad = () => lees('pr.project', { id: projectId }, (r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(); api('pr.overzicht', {}, { quiet: true }).then((x) => setMe(x.me)).catch(() => {}); }, [projectId, taskId]); // eslint-disable-line react-hooks/exhaustive-deps
  const t = d?.tasks?.find((x) => String(x.id) === String(taskId));
  useEffect(() => {   // 'Boeken' bij de timer bovenin
    const op = (e) => { if (e.detail?.key === `taak:${taskId}` && TaakVenster._boek?.key === `taak:${taskId}`) TaakVenster._boek.fn(); };
    window.addEventListener('jd-klok-boek', op);
    return () => window.removeEventListener('jd-klok-boek', op);
  }, [taskId]);
  useEffect(() => { if (t && onInfo) onInfo({ number: 'Taak', title: t.title }); }, [t?.title]); // eslint-disable-line react-hooks/exhaustive-deps
  const kop = (
    <div className="tv-kop">
      <div style={{ minWidth: 0, flex: 1 }}>
        <div className="tv-nr"><BriefcaseBusiness size={13} style={{ verticalAlign: -2 }} /> Projecttaak{d?.project ? ` · ${d.project.name}` : ''}{d?.project?.company ? ` · ${d.project.company}` : ''}</div>
        <h2 className="tv-titel">{t ? t.title : 'Taak'}</h2>
        {t && <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', marginTop: 4 }}>
          {t.status && <Chip>{t.status}</Chip>}{t.late && <Chip k="r">te laat</Chip>}
          <Chip k="mu">{nl(t.worked, 1)}{t.estimated ? ` / ${nl(t.estimated, 1)}` : ''} uur</Chip>{t.end && <Chip k="mu">tot {datum(t.end)}</Chip>}</div>}
      </div>
      <div className="btns">
        {t && <Btn s icon={Link2} onClick={() => zetActiefTicket({ id: t.id, soort: 'taak', number: '', title: t.title, project: d.project.name, projectId, company: d.project.company })}
          title="Koppel je verdere werk in de app aan deze taak">Hieraan werk ik</Btn>}
        <Btn s icon={RefreshCw} onClick={laad} title="Vernieuwen" />
        <Btn s icon={AppWindow} onClick={() => nieuwVenster(`taak:${projectId}:${taskId}`)} title="Deze taak in een nieuw venster (zelfde login)" />
        {/* v2.159: minimaliseren en sluiten doet de titelbalk van het venster; schermvullend één kruisje */}
        {!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten" aria-label="Sluiten" />}
      </div>
    </div>);
  if (!d || fout) return <div className="tv">{kop}<div className="tv-body">{fout ? <Msg kind="warn">{fout}</Msg> : <Loading text="Taak openen..." />}</div></div>;
  if (!t) return <div className="tv">{kop}<div className="tv-body"><Msg kind="warn">Deze taak staat niet (meer) in het project.</Msg></div></div>;
  const statusKlaar = (d.taskStatuses.find((s) => s.value === 5) || {}).value ?? 5;
  const bezig = (d.taskStatuses.find((s) => /in progress|bezig|in behandeling/i.test(s.label)) || {}).value;
  const wijzig = async (body, wat) => { if (await act('pr.taak', { projectId, id: t.id, ...body }, { msg: `${wat}...` })) { toast(`${wat}: ${t.title}`, 'g'); laad(); } };
  const tijd = async (minuten = null, vanTimer = false) => { if (await boekTaakTijd(projectId, t, statusKlaar, minuten, vanTimer)) laad(); };
  const fase = d.phases.find((f) => f.id === t.phaseId);
  TaakVenster._boek = { key: `taak:${t.id}`, fn: () => tijd(klokMinuten('taak', t.id), true) };   // 'Boeken' bij de timer: gemeten tijd (audit B7), timer daarna weg (B4)
  return (
    <div className="tv">
      {kop}
      <div className="tv-reg"><TijdKlok soort="taak" id={t.id} label={t.title} extra={{ projectId }} onBoek={(m) => tijd(m, true)} />
        <span>Timer voor deze projecttaak: start, pauzeer en boek de tijd (per kwartier) op jouw naam.</span></div>
      <div className="tv-body">
        <div className="tv-links">
          <Card title="Omschrijving" icon={StickyNote}><div className="tv-tekst">{t.description || <span className="hint">Geen omschrijving.</span>}</div></Card>
          {d.notes.length > 0 && <Card title={`Notities bij het project (${d.notes.length})`} icon={StickyNote}>
            {d.notes.slice(0, 30).map((n) => <div key={n.id} className="tv-item"><div className="tv-item-kop"><b>{n.title}</b><span className="hint" style={{ margin: 0 }}>{n.at}</span></div><div className="tv-tekst klein">{n.text}</div></div>)}
          </Card>}
        </div>
        <div className="tv-rechts">
          <TaakWerkBlok project={{ id: projectId, name: d.project.name, company: d.project.company, companyId: d.project.companyId }} tasks={d.tasks} t={t} onMin={onMin} d={d} />
          <Card title="Gegevens" icon={BriefcaseBusiness}>
            <div className="tv-veld"><label>Project</label><button type="button" className="tv-open" onClick={() => { window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: projectId } })); }}>{d.project.name}</button></div>
            {fase && <div className="tv-veld"><label>Fase</label>{fase.title}</div>}
            <div className="tv-veld"><label>Status</label>
              <select value={t.statusId ?? ''} onChange={(e) => wijzig({ status: +e.target.value }, 'Status gewijzigd')}>{d.taskStatuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>
            <div className="tv-veld"><label>Toegewezen aan</label>
              <select value={t.assignedId || ''} onChange={(e) => wijzig({ assignedId: e.target.value ? +e.target.value : null }, 'Toegewezen')}>
                <option value="">Niemand</option>{d.people.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
              {me && t.assignedId !== me && !t.done && <button className="linkknop" onClick={() => wijzig({ assignedId: me, status: bezig }, 'Opgepakt')}><Hand size={12} /> Zelf oppakken</button>}</div>
          </Card>
          <Card title="Wat wil je doen?" icon={CheckCircle2}>
            <div className="btns" style={{ margin: 0 }}>
              <Btn v="p" icon={Clock} onClick={() => tijd()}>Tijd boeken</Btn>
              {!t.done ? <Btn icon={CheckCircle2} onClick={() => wijzig({ status: statusKlaar }, 'Afgerond')}>Afronden</Btn>
                : <Btn icon={RefreshCw} onClick={() => wijzig({ status: bezig || 1 }, 'Heropend')}>Heropenen</Btn>}
              {me && t.assignedId !== me && <Btn icon={UserCheck} onClick={() => wijzig({ assignedId: me, status: bezig }, 'Opgepakt')}>Oppakken</Btn>}
            </div>
          </Card>
        </div>
      </div>
    </div>);
}
