// v2.149: Datto SaaS Protection per gebruiker beheren (Back-up > SaaS per gebruiker). Per klant: wie heeft een mailboxlicentie maar
// geen back-up, wie kost onnodig, wie zit in de wachttijd, wat Datto nog niet ziet; beleid (uit / alleen melden / automatisch) en een logboek.
// Backend: h_saasbeleid.py (bk.saasbeleid.*).
import { useEffect, useState } from 'react';
import { AlertTriangle, ArrowLeft, Clock, History, PauseCircle, RefreshCw, Settings, ShieldCheck, ShieldPlus, UserX, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, dt } from './ui.jsx';
import { Hero, TegelKpi } from './Rijk.jsx';

const MODUS = { uit: ['Uit', 'mu'], melden: ['Alleen melden', 'b'], auto: ['Automatisch', 'g'] };
const LEAVER = { pauzeren: 'pauzeren (gegevens blijven, telt nog als licentie)', stoppen: 'uit de back-up halen (geen kosten; Datto wist de gegevens na 30 dagen)', melden: 'alleen melden' };
const datum = (t) => (t ? new Date(t * 1000).toLocaleString('nl-NL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '-');

function Beleid({ k, tenants, close }) {
  const p = k.policy;
  const [f, setF] = useState({ mode: p.mode, bijLeaver: p.bijLeaver, wachtDagen: p.wachtDagen, gedeeld: p.gedeeld, geblokkeerdIsLeaver: !!p.geblokkeerdIsLeaver, uitzonderingen: (p.uitzonderingen || []).join('\n'), tid: p.tid || '' });
  const zet = (x) => setF({ ...f, ...x });
  const opslaan = async () => {
    const r = await act('bk.saasbeleid.zet', { sid: k.sid, ...f, wachtDagen: Number(f.wachtDagen) || 0, uitzonderingen: f.uitzonderingen.split(/[\s,;]+/).filter(Boolean) }, { msg: 'Beleid opslaan...' });
    if (r) { toast('Beleid opgeslagen.', 'g'); close(true); }
  };
  return (<>
    <h3>Back-upbeleid: {k.name}</h3>
    <div className="saas-form">
      <label className="f">Wat doet de app?</label>
      <div className="saas-keus">{Object.entries({ uit: 'Uit: niets', melden: 'Alleen melden: tonen wat er moet gebeuren, jij klikt', auto: 'Automatisch: de app houdt het elke 6 uur gelijk' }).map(([v, t]) => (
        <label key={v} className="chk"><input type="radio" checked={f.mode === v} onChange={() => zet({ mode: v })} /> {t}</label>))}</div>
      <label className="f">Nieuwe medewerker met mailboxlicentie</label>
      <div className="hint" style={{ margin: 0 }}>Altijd beschermen (zodra Datto de gebruiker ziet; Datto zoekt dagelijks naar nieuwe gebruikers).</div>
      <label className="f">Mailboxlicentie eraf</label>
      <select value={f.bijLeaver} onChange={(e) => zet({ bijLeaver: e.target.value })}>{Object.entries(LEAVER).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
      <label className="f">Wachttijd</label>
      <div><input type="number" min="0" max="90" value={f.wachtDagen} onChange={(e) => zet({ wachtDagen: e.target.value })} style={{ width: 80 }} /> dagen zonder mailboxlicentie voordat de app iets doet (licentiewissel = geen actie)</div>
      <label className="f">Gedeelde postvakken</label>
      <select value={f.gedeeld} onChange={(e) => zet({ gedeeld: e.target.value })}><option value="beschermen">Altijd beschermen (hebben geen licentie nodig)</option><option value="negeren">Niet automatisch</option></select>
      <label className="f">Aanmelden geblokkeerd</label>
      <label className="chk"><input type="checkbox" checked={f.geblokkeerdIsLeaver} onChange={(e) => zet({ geblokkeerdIsLeaver: e.target.checked })} /> telt als uit dienst (ook als de licentie er nog op staat)</label>
      <label className="f">Altijd beschermen (uitzonderingen)</label>
      <textarea rows={3} value={f.uitzonderingen} onChange={(e) => zet({ uitzonderingen: e.target.value })} placeholder="e-mailadressen, één per regel" />
      <label className="f">Microsoft 365-klant</label>
      <select value={f.tid} onChange={(e) => zet({ tid: e.target.value })}><option value="">Automatisch (via het domein{k.analysis?.tid ? ', gevonden' : ''})</option>
        {tenants.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.domain})</option>)}</select>
    </div>
    {f.bijLeaver === 'stoppen' && <Msg kind="warn">Uit de back-up halen kan Datto alleen als "niet beschermd": de bestaande back-ups worden na 30 dagen gewist. Archiveren (bewaren) kan niet via de API; dat doet Datto zelf als de gebruiker uit Microsoft 365 wordt verwijderd.</Msg>}
    <div className="hint">Veilig: nooit iets uit de back-up als de licenties niet te lezen zijn, en bij meer dan 15% (minimaal 5) tegelijk wacht de app op een klik.</div>
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" onClick={opslaan}>Opslaan</Btn></div>
  </>);
}

function Lijst({ titel, items, kleur, icon: I, uitleg, kies, setKies, kiesbaar, extra }) {
  if (!items?.length) return null;
  return (
    <div className={`saas-blok ${kleur}`}>
      <div className="saas-blok-kop"><I size={16} /><b>{titel} ({items.length})</b>{uitleg && <span className="hint" style={{ margin: 0 }}>{uitleg}</span>}</div>
      <table className="prb-tabel"><tbody>{items.map((r) => (
        <tr key={r.key || r.address}>
          {kiesbaar && <td style={{ width: 26 }}><input type="checkbox" checked={kies.includes(r.key)} onChange={(e) => setKies(e.target.checked ? [...kies, r.key] : kies.filter((x) => x !== r.key))} /></td>}
          <td><b>{r.user || r.name}</b><div className="hint" style={{ margin: 0 }}>{r.address}</div></td>
          <td><small>{r.type === 'SharedMailbox' ? 'gedeeld postvak' : ''}{r.reden ? `${r.type === 'SharedMailbox' ? ' · ' : ''}${r.reden}` : ''}</small></td>
          <td style={{ textAlign: 'right' }}><small>{extra ? extra(r) : ''}</small></td>
        </tr>))}</tbody></table>
    </div>);
}

function Klant({ sid, terug, tenants, kanBeleid }) {
  const [a, setA] = useState(null);
  const [fout, setFout] = useState('');
  const [kies, setKies] = useState([]);
  const [log, setLog] = useState(null);
  const laad = (fresh) => { setFout(''); api('bk.saasbeleid.klant', { sid, fresh: !!fresh }, { quiet: true }).then(setA).catch((e) => setFout(e.message)); api('bk.saasbeleid.log', { sid }, { quiet: true }).then((x) => setLog(x.items)).catch(() => setLog([])); };
  useEffect(() => { laad(true); }, [sid]); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout) return <><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn><Msg kind="err">{fout}</Msg></>;
  if (!a) return <div className="hint">Datto en de Microsoft 365-licenties van deze klant vergelijken...</div>;
  const p = a.plan, t = a.counts, pol = a.policy;
  const leaverActie = (r) => (pol.bijLeaver === 'pauzeren' ? (r.stand === 'actief' ? 'pauzeren' : null)   // zoals h_saasbeleid.leaver_actie
    : pol.bijLeaver === 'stoppen' ? (['actief', 'pauze'].includes(r.stand) ? 'uit back-up' : null) : null);
  const toepassen = async (keys, force) => {
    // D14: dezelfde regels als de backend (h_saasbeleid.toepassen): vertrekkers alleen als de licenties te lezen zijn, het veilig is
    // (of je kiest zelf) en het beleid iets met deze stand doet. De rest wordt alleen gemeld en apart genoemd.
    const binnen = (r) => !keys || keys.includes(r.key);
    const bes = p.beschermen.filter(binnen);
    const vertrek = p.leaver.filter(binnen);
    const doen = a.licensesRead && a.tid && (p.veilig || force) ? vertrek.filter((r) => leaverActie(r)) : [];
    const alleenMelden = vertrek.filter((r) => !doen.includes(r));
    const namen = [...bes, ...doen];
    if (!namen.length) { toast(alleenMelden.length ? `Niets uit te voeren: ${alleenMelden.length} vertrekker(s) worden alleen gemeld${a.licensesRead && a.tid ? ' (zo staat het beleid)' : ' (licenties niet te lezen)'}.` : 'Niets te doen.', 'o'); return; }
    const uit = doen.length;
    if (!await ask(`${namen.length} wijziging(en) in Datto SaaS Protection uitvoeren?\n\n${namen.slice(0, 12).map((r) => `${doen.includes(r) ? leaverActie(r) : 'beschermen'}: ${r.address || r.name}`).join('\n')}${namen.length > 12 ? `\n... en ${namen.length - 12} meer` : ''}${alleenMelden.length ? `\n\nAlleen gemeld, wordt niet gewijzigd: ${alleenMelden.slice(0, 6).map((r) => r.address || r.name).join(', ')}${alleenMelden.length > 6 ? ` en ${alleenMelden.length - 6} meer` : ''}.` : ''}${uit && pol.bijLeaver === 'stoppen' ? '\n\nLet op: bij "uit de back-up" wist Datto de bestaande back-ups na 30 dagen.' : ''}`, 'Uitvoeren', uit > 0 && pol.bijLeaver === 'stoppen')) return;
    const r = await act('bk.saasbeleid.toepassen', { sid, keys: keys || undefined, force: !!force }, { msg: 'Wijzigen in Datto...' });
    if (r) { if (r.done.length || !r.errors?.length) toast(r.done.length ? r.done.join('; ') : 'Niets gewijzigd.', r.done.length ? 'g' : 'o'); if (r.errors?.length) toast(`Niet gelukt: ${r.errors.join('; ')}`, 'e'); if (r.held?.length) toast(r.held.join('; '), 'o'); setKies([]); setA(null); laad(true); }
  };
  const teDoen = p.beschermen.length + (a.licensesRead && a.tid ? p.leaver.filter((r) => leaverActie(r)).length : 0);   // D14: wat er echt gebeurt
  return (<>
    <div className="btns" style={{ margin: '0 0 8px' }}><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn><span className="spacer" />
      <Btn s icon={RefreshCw} onClick={() => { setA(null); laad(true); }}>Opnieuw vergelijken</Btn></div>
    <Hero icon={ShieldCheck} titel={a.name} sub={<>Beleid: <Chip k={MODUS[pol.mode][1]}>{MODUS[pol.mode][0]}</Chip> · licentie eraf: {LEAVER[pol.bijLeaver]} na {pol.wachtDagen} dagen
      {pol.last?.at ? <> · laatst {pol.last.by === 'automatisch (Justdata beheer)' ? 'automatisch' : 'door ' + pol.last.by} op {datum(pol.last.at)}</> : null}</>}
      acties={<>{kanBeleid && <Btn icon={Settings} onClick={() => openModal((close) => <Beleid k={{ sid, name: a.name, policy: pol, analysis: a }} tenants={tenants} close={close} />, { wide: true }).then((r) => r && (setA(null), laad(true)))}>Beleid</Btn>}
        {teDoen > 0 && <Btn v="p" icon={ShieldPlus} onClick={() => toepassen(null, !p.veilig)}>Alles toepassen ({teDoen})</Btn>}</>}>
      <TegelKpi icon={Users} label="Met mailboxlicentie" n={t.mailbox ?? '?'} sub="in Microsoft 365" />
      <TegelKpi icon={ShieldCheck} label="Beschermd" n={t.actief} sub={`gebruikers${t.gedeeldActief ? ` + ${t.gedeeldActief} gedeeld` : ''}`} />
      <TegelKpi icon={AlertTriangle} label="Zonder back-up" n={p.beschermen.length + p.ontbreekt.length} kleur={p.beschermen.length + p.ontbreekt.length ? 'rd' : 'gr'} sub="licentie, niet beschermd" />
      <TegelKpi icon={UserX} label="Onnodige kosten" n={p.leaver.length + p.zonderLicentie.length} kleur={p.leaver.length + p.zonderLicentie.length ? 'or' : 'gr'} sub="beschermd of pauze zonder licentie" />
      <TegelKpi icon={Clock} label="In wachttijd" n={p.wachten.length} sub={`licentie eraf, < ${pol.wachtDagen} dagen`} />
      {t.archief > 0 && <TegelKpi icon={History} label="Gearchiveerd" n={t.archief} sub="apart gefactureerd door Datto" />}
    </Hero>
    {!a.licensesRead && <Msg kind="warn">De Microsoft 365-licenties konden niet gelezen worden{a.tid ? '' : ' (geen Microsoft 365-klant gevonden; kies hem bij Beleid)'}: de app haalt niemand uit de back-up.</Msg>}
    {p.reden && <Msg kind="warn">{p.reden}</Msg>}
    {pol.last?.held && <Msg kind="warn">Laatste ronde vastgehouden: {pol.last.held}</Msg>}
    {kies.length > 0 && <div className="sdq-bulk"><b>{kies.length} gekozen</b><Btn s v="p" onClick={() => toepassen(kies, true)}>Gekozen toepassen</Btn><Btn s onClick={() => setKies([])}>Selectie opheffen</Btn></div>}
    <Lijst titel="Beschermen: mailboxlicentie maar geen back-up" items={p.beschermen} kleur="r" icon={ShieldPlus} kies={kies} setKies={setKies} kiesbaar />
    <Lijst titel="Datto kent deze gebruikers nog niet" items={p.ontbreekt} kleur="o" icon={AlertTriangle} uitleg="Datto zoekt dagelijks naar nieuwe gebruikers; daarna beschermt de app ze. Na 2 dagen nog niet? Controleer in Datto of de klant goed gekoppeld is." extra={(r) => (r.created ? `aangemaakt ${dt(r.created)}` : '')} />
    <Lijst titel={`Licentie eraf, wachttijd voorbij: ${pol.bijLeaver === 'stoppen' ? 'uit de back-up' : pol.bijLeaver === 'pauzeren' ? 'pauzeren' : 'alleen gemeld'}`} items={p.leaver} kleur="o" icon={UserX} kies={kies} setKies={setKies} kiesbaar={pol.bijLeaver !== 'melden' && kanBeleid} extra={(r) => `sinds ${datum(r.sinds)}`} />
    <Lijst titel="Licentie eraf, nog in de wachttijd" items={p.wachten} kleur="b" icon={Clock} extra={(r) => `nog ${r.over} dag(en)`} />
    <Lijst titel="Gepauzeerd zonder licentie (kost nog een licentie)" items={p.zonderLicentie.filter((r) => r.stand === 'pauze')} kleur="mu" icon={PauseCircle} uitleg="Kies bij Beleid 'uit de back-up halen' als deze gegevens niet bewaard hoeven te worden." />
    <Lijst titel="Niet meer in Microsoft 365, nog beschermd (kost nog een licentie)" items={p.zonderLicentie.filter((r) => r.stand !== 'pauze')} kleur="o" icon={UserX} uitleg="Normaal archiveert Datto deze zelf. Staan ze hier langer dan een paar dagen, archiveer ze dan in Datto." />
    <Lijst titel="Uit Microsoft 365 verwijderd" items={p.verwijderd.filter((r) => r.stand !== 'actief')} kleur="mu" icon={History} uitleg="Datto archiveert deze zelf (gegevens blijven bewaard, apart gefactureerd)." />
    <Lijst titel="Uitzonderingen: altijd beschermd" items={p.uitzondering} kleur="mu" icon={ShieldCheck} />
    {teDoen === 0 && !p.ontbreekt.length && !p.wachten.length && <Msg kind="ok">Alles klopt: iedereen met een mailboxlicentie is beschermd en niemand kost onnodig.</Msg>}
    <h3 style={{ marginTop: 18 }}>Logboek</h3>
    {!log ? <div className="hint">Laden...</div> : !log.length ? <div className="hint">Nog niets gewijzigd.</div> : (
      <table className="prb-tabel"><tbody>{log.slice(0, 50).map((x, i) => <tr key={i}><td style={{ whiteSpace: 'nowrap' }}><small>{datum(x.at)}</small></td><td><small>{x.text}</small></td><td><small className="hint">{x.by}</small></td></tr>)}</tbody></table>)}
  </>);
}

export default function SaasBeheer({ terug }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [open, setOpen] = useState('');
  const [q, setQ] = useState('');
  const laad = () => api('bk.saasbeleid.overzicht', {}, { quiet: true }).then(setD).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []);
  if (fout) return <><Btn s icon={ArrowLeft} onClick={terug}>Back-up</Btn><Msg kind="err">{fout}</Msg></>;
  if (!d) return <div className="hint">Klanten in Datto SaaS Protection ophalen...</div>;
  if (open) return <div className="klanten breed"><Klant sid={open} terug={() => { setOpen(''); laad(); }} tenants={d.tenants} kanBeleid={d.canPolicy} /></div>;
  const zoek = q.trim().toLowerCase();
  const lijst = d.customers.filter((k) => !zoek || (k.name + ' ' + k.domain).toLowerCase().includes(zoek));
  const auto = d.customers.filter((k) => k.policy.mode === 'auto').length;
  return (
    <div className="klanten breed">
      <div className="btns" style={{ margin: '0 0 8px' }}><Btn s icon={ArrowLeft} onClick={terug}>Back-up</Btn></div>
      <Hero icon={ShieldCheck} titel="SaaS Protection per gebruiker" sub="Iedereen met een mailboxlicentie in de back-up, niemand zonder licentie onnodig betaald. Per klant: uit, alleen melden of automatisch."
        acties={<Btn icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Vernieuwen</Btn>}>
        <TegelKpi icon={Users} label="Klanten" n={d.customers.length} sub="in Datto SaaS Protection" />
        <TegelKpi icon={ShieldCheck} label="Automatisch" n={auto} kleur={auto ? 'gr' : 'mu'} sub="houdt de app gelijk" />
      </Hero>
      <Msg kind="info">Zo werkt Datto: <b>beschermen</b> kost een licentie; <b>pauzeren</b> bewaart de gegevens maar telt nog mee; <b>uit de back-up</b> kost niets maar Datto wist de gegevens na 30 dagen; <b>archiveren</b> doet Datto zelf als een gebruiker uit Microsoft 365 verwijderd is (bewaard, apart gefactureerd).</Msg>
      <input type="text" placeholder="Zoek klant..." value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 260, margin: '6px 0' }} />
      <table className="prb-tabel"><thead><tr><th>Klant</th><th>Beleid</th><th>Laatste stand</th><th>Laatst gewijzigd</th><th /></tr></thead><tbody>
        {lijst.map((k) => {
          const a = k.analysis, p = a?.plan;
          return (<tr key={k.sid} className="saas-rij" onClick={() => setOpen(k.sid)}>
            <td><b>{k.name}</b><div className="hint" style={{ margin: 0 }}>{k.domain}</div></td>
            <td><Chip k={MODUS[k.policy.mode][1]}>{MODUS[k.policy.mode][0]}</Chip></td>
            <td>{!a ? <small className="hint">nog niet vergeleken (klik)</small> : <>
              {p.beschermen.length + p.ontbreekt.length > 0 && <Chip k="r">{p.beschermen.length + p.ontbreekt.length} zonder back-up</Chip>}{' '}
              {p.leaver.length + p.zonderLicentie.length > 0 && <Chip k="o">{p.leaver.length + p.zonderLicentie.length} onnodig</Chip>}{' '}
              {p.wachten.length > 0 && <Chip k="b">{p.wachten.length} in wachttijd</Chip>}
              {!(p.beschermen.length + p.ontbreekt.length + p.leaver.length + p.zonderLicentie.length + p.wachten.length) && <Chip k="g">klopt</Chip>}
              <div className="hint" style={{ margin: 0 }}>{a.counts.actief} beschermd · {a.counts.mailbox ?? '?'} met mailboxlicentie</div></>}</td>
            <td><small>{k.policy.last?.at ? `${datum(k.policy.last.at)}${k.policy.last.held ? ' · vastgehouden' : ''}` : '-'}</small></td>
            <td><Btn s>Openen</Btn></td>
          </tr>);
        })}
      </tbody></table>
    </div>
  );
}
