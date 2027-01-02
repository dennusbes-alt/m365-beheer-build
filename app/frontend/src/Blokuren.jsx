// Blokuren (v2.173): stand van het blokurencontract, een nieuw contract in één scherm en uren bijkopen (backend h_blokuren.py).
import { useEffect, useState } from 'react';
import { Hourglass, Plus } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import { dagNl } from './RapportSturen.jsx';

const u = (h) => nl(h, h % 1 ? (Math.round(h * 10) === h * 10 ? 1 : 2) : 0);
const euro = (b) => Number(b || 0).toLocaleString('nl-NL', { style: 'currency', currency: 'EUR' });
const getal = (s) => { const t = String(s ?? '').replace(/[€\s]/g, ''); return Number(t.includes(',') ? t.replaceAll('.', '').replace(',', '.') : t) || 0; };
const tekst = (n) => (n === '' || n == null ? '' : String(n).replace('.', ','));

export function BlokBalk({ k, warn = 80 }) {
  const op = k.left <= 0, bijna = !op && (k.pct || 0) >= warn;
  return (
    <div className="kt-blok">
      <div className="kt-blok-kop"><b>{k.name}</b><span>{dagNl(k.from)} t/m {dagNl(k.to)}</span>{op ? <Chip k="r">uren op</Chip> : bijna && <Chip k="o">bijna op</Chip>}</div>
      <div className="kt-balk" role="img" aria-label={`${k.pct || 0}% gebruikt`}><i className={op ? 'rood' : bijna ? 'oranje' : ''} style={{ width: `${Math.min(100, k.pct || 0)}%` }} /></div>
      <div className="kt-blok-cijfers"><span><b>{u(k.bought)}</b> ingekocht</span><span><b>{u(k.used)}</b> gebruikt</span><span><b>{u(Math.abs(k.left))}</b> {k.left >= 0 ? 'over' : 'boven de blokuren, staat in Facturatie'}</span>{k.billed > 0 && <span><b>{u(k.billed)}</b> al apart gefactureerd</span>}
        {k.rate > 0 && <span>{euro(k.rate)} per uur</span>}{k.runsOut && <span>Bij dit tempo op rond {dagNl(k.runsOut)}</span>}</div>
    </div>);
}

// close(true) = er is iets aangemaakt
export function BlokurenNieuw({ companyId, company, close, start = '' }) {
  const [o, setO] = useState(null);
  const [v, setV] = useState(null);
  const [wat, setWat] = useState(start || 'nieuw');
  const [klaar, setKlaar] = useState(null);
  const [bezig, setBezig] = useState(false);
  useEffect(() => {
    api('bd.blok.opties', { companyId }, { quiet: true }).then((r) => {
      setO(r);
      const loopt = r.contracts.find((k) => k.running);
      setV({ ...r.suggest, hours: tekst(r.suggest.hours), rate: tekst(r.suggest.rate), carry: tekst(r.suggest.carry), mee: false, default: true, contractId: loopt?.id || '', bijUren: '', bijTarief: tekst(loopt?.rate) });
      if (start === 'bij' && !loopt) setWat('nieuw');
    }).catch((e) => setO({ error: e.message }));
  }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!o) return <Loading text="Blokuren ophalen..." />;
  if (o.error) return <><Msg kind="warn">{o.error}</Msg><Btn data-paneel onClick={() => close(false)}>Sluiten</Btn></>;
  if (klaar) return (
    <div className="kt-klaar">
      <Msg kind="ok">{klaar.tekst} Zet het abonnement van {euro(klaar.amount)} (excl. btw) nog in Exact.</Msg>
      {klaar.warnings.map((w) => <Msg key={w} kind="warn">{w}</Msg>)}
      <Btn v="p" onClick={() => close(true)}>Klaar</Btn>
    </div>);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const lopend = o.contracts.filter((k) => k.running);
  const bij = wat === 'bij' && lopend.length > 0;
  const uren = getal(bij ? v.bijUren : v.hours), tarief = getal(bij ? v.bijTarief : v.rate), mee = !bij && v.mee ? getal(v.carry) : 0;
  const kan = uren > 0 && String(bij ? v.bijTarief : v.rate).trim() !== '' && (bij ? v.contractId : v.name.trim() && v.start && v.end && v.end > v.start) && !bezig;
  const opslaan = async () => {
    setBezig(true);
    const r = bij ? await act('bd.blok.bij', { companyId, company, contractId: v.contractId, hours: v.bijUren, rate: v.bijTarief }, { msg: 'Uren toevoegen...' })
      : await act('bd.blok.nieuw', { companyId, company, name: v.name, start: v.start, end: v.end, hours: v.hours, rate: v.rate, carry: mee, default: v.default }, { msg: 'Contract aanmaken...' });
    setBezig(false);
    if (!r) return;
    toast(bij ? 'Uren bijgekocht.' : 'Blokurencontract aangemaakt.');
    setKlaar({ ...r, warnings: r.warnings || [], tekst: bij ? `${u(uren)} uur toegevoegd. Er zijn nu ${u(r.left)} uur over.` : `'${r.name}' staat in Autotask met ${u(uren + mee)} uur.` });
  };
  return (
    <div className="kt-bloknieuw">
      {o.contracts.length > 0 && <div style={{ marginBottom: 10 }}>{o.contracts.slice(0, 2).map((k) => <BlokBalk key={k.id} k={k} />)}</div>}
      {lopend.length > 0 && <div className="rp-wissel licht">
        <button type="button" className={bij ? '' : 'aan'} onClick={() => setWat('nieuw')}><Hourglass size={15} />Nieuw contract</button>
        <button type="button" className={bij ? 'aan' : ''} onClick={() => setWat('bij')}><Plus size={15} />Uren bijkopen</button>
      </div>}
      {!o.typeKnown && <Msg kind="warn">Autotask kent het contracttype Block Hours niet. Zet dat eerst aan in Autotask.</Msg>}
      {!bij && o.already && <Msg>Er loopt al een contract over dit jaar: {o.already}. Wil je alleen meer uren, kies dan Uren bijkopen.</Msg>}
      {bij ? <div className="rp-grid">
        {lopend.length > 1 && <div><label className="f">Contract</label><select value={v.contractId} onChange={(e) => setV({ ...v, contractId: Number(e.target.value), bijTarief: tekst(lopend.find((k) => k.id === Number(e.target.value))?.rate) })} style={{ width: '100%' }}>{lopend.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</select></div>}
        <div><label className="f">Aantal uren erbij</label><input autoFocus inputMode="decimal" value={v.bijUren} onChange={z('bijUren')} placeholder="Bijv. 20" style={{ width: '100%' }} /></div>
        <div><label className="f">Prijs per uur (excl. btw)</label><input inputMode="decimal" value={v.bijTarief} onChange={z('bijTarief')} style={{ width: '100%' }} /></div>
      </div> : <>
        <div className="rp-grid">
          <div><label className="f">Aantal uren</label><input autoFocus inputMode="decimal" value={v.hours} onChange={z('hours')} placeholder="Bijv. 100" style={{ width: '100%' }} /></div>
          <div><label className="f">Prijs per uur (excl. btw)</label><input inputMode="decimal" value={v.rate} onChange={z('rate')} style={{ width: '100%' }} /></div>
          <div><label className="f">Begint op</label><input type="date" value={v.start} onChange={z('start')} style={{ width: '100%' }} /></div>
          <div><label className="f">Loopt t/m</label><input type="date" value={v.end} min={v.start} onChange={z('end')} style={{ width: '100%' }} /></div>
          <div><label className="f">Naam</label><input value={v.name} onChange={z('name')} style={{ width: '100%' }} /></div>
        </div>
        {v.from && getal(v.carry) > 0 && <div className="kt-mee"><Check checked={v.mee} onChange={(x) => setV({ ...v, mee: x })}>Uren die over zijn van {v.from} gratis meenemen</Check>
          {v.mee && <input inputMode="decimal" value={v.carry} onChange={z('carry')} aria-label="Aantal uren meenemen" />}</div>}
        <Check checked={v.default} onChange={(x) => setV({ ...v, default: x })}>Nieuwe tickets en tijd komen vanzelf op dit contract</Check>
      </>}
      {uren > 0 && <div className="kt-som"><span>{u(uren)} uur{mee > 0 ? ` en ${u(mee)} uur meegenomen` : ''}</span><b>{euro(uren * tarief)}</b><small>excl. btw · {euro(uren * tarief * 1.21)} incl. btw</small></div>}
      <div className="btns" style={{ marginTop: 12 }}><Btn v="p" disabled={!kan || !o.typeKnown} onClick={opslaan}>{bij ? 'Uren toevoegen' : 'Contract aanmaken'}</Btn><Btn onClick={() => close(false)}>Annuleren</Btn></div>
    </div>);
}
