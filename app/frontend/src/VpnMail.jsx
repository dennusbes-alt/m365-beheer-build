// Thuiswerken regelen: VPN-gebruiker kiezen of aanmaken en het VPN-bestand met het .rdp-bestand (verbinding met de server) mailen.
// Vanuit een ticket (naar de contactpersoon van het ticket) of vanuit Servernetwerken (contactpersoon naar keuze).
import { useEffect, useState } from 'react';
import { CheckCircle2, Laptop, Mail, RefreshCw } from 'lucide-react';
import { act, api } from './api.js';
import { GebruikerKiezen, MailNaar, useTicketContact } from './Contact.jsx';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

const besteCert = (u) => [...(u?.certs || [])].sort((a, b) => (b.days ?? -1e9) - (a.days ?? -1e9))[0];
const nieuwWw = () => {
  const t = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789';
  for (;;) {
    const a = new Uint32Array(14); crypto.getRandomValues(a);
    const w = [...a].map((x) => t[x % t.length]).join('');
    if (/[A-Z]/.test(w) && /[a-z]/.test(w) && /\d/.test(w)) return w;
  }
};
const FASE = { aanmaken: 'VPN-gebruiker aanmaken op de firewall', bestand: 'VPN-bestand ophalen', mailen: 'E-mail versturen' };

/** ticket = {id, number, companyId, company, contact} of firewall = {id, companyId, companyName}; gebruiker = VPN-gebruikersnaam die vooraf gekozen is;
 *  procedure = {runId, naam, sam}: stap van de vaste procedure op het ticket (naam en serveraccount staan dan al ingevuld). */
export const vpnMailen = ({ ticket, firewall, gebruiker, procedure }) => openModal((close) => <VpnMail t={ticket} f={firewall} gebruiker={gebruiker} p={procedure} close={close} />, { wide: true });
const vpnNaam = (p) => (p?.sam || p?.naam?.replace(/^(\S)\S*\s+/, '$1.').replace(/\s+/g, '') || '').toLowerCase().normalize('NFD').replace(/[^a-z0-9._-]/g, '').slice(0, 32);

function VpnMail({ t, f, gebruiker, p, close }) {
  const [fws, setFws] = useState(f ? [f] : null);
  const [fid, setFid] = useState(f?.id || '');
  const [fout, setFout] = useState('');
  useEffect(() => {
    if (f) return;
    api('pf.vpn.klant', { companyId: t.companyId, companyName: t.company }, { quiet: true }).then((r) => { setFws(r.firewalls); setFid(r.firewalls[0]?.id || ''); }).catch((e) => setFout(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Laptop size={18} /> Thuiswerken regelen{t ? ` · ${t.number}` : ` · ${f.companyName}`}</h3>
    {fout ? <Msg kind="warn">{fout}</Msg> : !fws ? <Loading text="Firewall van de klant zoeken..." /> : !fws.length ? (<>
      <Msg kind="info">Voor {t.company} is nog geen pfSense-firewall gekoppeld. De directie kan die toevoegen bij Bewaking &gt; Netwerk &gt; Servernetwerken.</Msg>
      <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>) : (<>
      {fws.length > 1 && <><label className="f">Firewall</label><select value={fid} onChange={(e) => setFid(e.target.value)}>{fws.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></>}
      <Formulier key={fid} fid={fid} t={t} gebruiker={gebruiker} p={p} close={close} />
    </>)}
  </>);
}

function Formulier({ fid, t, gebruiker, p, close }) {
  const [naar, setNaar] = useTicketContact(t || {});
  const [d, setD] = useState(null);
  const [v, setV] = useState({ soort: gebruiker ? 'bestaand' : 'nieuw', userName: gebruiker || '', name: vpnNaam(p), descr: p?.naam || '', uitleg: true, password: nieuwWw(), serverId: null, host: null, rdp: true, rdpHost: null, rdpUser: p?.sam || '', contactId: null, tekst: '' });
  const [bezig, setBezig] = useState(null);   // {job, state, fase, error, result}
  const z = (k) => (e) => { const w = e.target.value; setV((x) => ({ ...x, [k]: w })); };
  const laad = () => api('pf.status', { id: fid }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!d || d.error || d.stand || d.job?.state === 'fout') return undefined; const x = setTimeout(laad, 4000); return () => clearTimeout(x); }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (bezig?.state !== 'wacht') return undefined;
    const x = setTimeout(() => api('pf.job', { job: bezig.job }, { quiet: true }).then((r) => {
      if (r.state === 'klaar') toast(`Verbinding gemaild naar ${r.result?.to}.`, 'g');
      setBezig((y) => ({ ...y, state: r.state === 'onbekend' ? 'fout' : r.state, fase: r.fase, seconds: r.seconds, error: r.error || (r.state === 'onbekend' ? 'De opdracht is niet meer bekend.' : ''), result: r.result, n: (y.n || 0) + 1 }));
    }).catch(() => setBezig((y) => ({ ...y, n: (y.n || 0) + 1 }))), 2000);
    return () => clearTimeout(x);
  }, [bezig]);

  if (!d) return <Loading />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const st = d.stand; const fw = d.firewall;
  if (!st) return d.job?.state === 'fout' ? <Msg kind="warn">De firewall kon niet worden uitgelezen: {d.job.error}</Msg> : <Loading text="Firewall uitlezen via Datto (30-90 s)..." />;
  const servers = (st.ovpnServers || []).filter((x) => !x.disabled);
  const users = (st.users || []).filter((u) => u.name !== 'admin' && !u.disabled);
  const nieuw = v.soort === 'nieuw';
  const u = users.find((x) => x.name === v.userName);
  const cert = besteCert(u);
  const serverId = v.serverId ?? (nieuw ? null : servers.find((x) => x.caref === cert?.caref)?.id) ?? servers[0]?.id ?? '';
  const ca = (st.cas || []).find((c) => c.refid === servers.find((x) => String(x.id) === String(serverId))?.caref) || (st.cas || [])[0];
  const host = v.host ?? (fw.vpnHost || (st.interfaces || []).find((i) => i.id === (servers[0]?.iface || 'wan'))?.ip || '');
  const rdpHost = v.rdpHost ?? (fw.rdpHost || '');
  const mist = !servers.length ? 'Op deze firewall staat geen actieve OpenVPN-server.'
    : t && !naar ? 'Kies een contactpersoon of maak er een aan.'
      : t && !naar.email ? `Vul het e-mailadres van ${naar.name || 'de contactpersoon'} in.`
        : nieuw && !/^[a-z0-9._-]{2,32}$/.test(v.name) ? 'Vul een gebruikersnaam in (letters, cijfers, punt of streepje).'
          : nieuw && (st.users || []).some((x) => x.name.toLowerCase() === v.name) ? `Gebruiker ${v.name} bestaat al. Kies 'Bestaande gebruiker'.`
            : nieuw && (v.password.length < 12 || !/[A-Z]/.test(v.password) || !/[a-z]/.test(v.password) || !/\d/.test(v.password)) ? 'Wachtwoord: minstens 12 tekens met hoofdletter, kleine letter en cijfer.'
              : !nieuw && !u ? 'Kies een VPN-gebruiker.' : !nieuw && !cert ? `${u.name} heeft geen certificaat. Vernieuw dat eerst bij Servernetwerken.`
                : !nieuw && cert.days < 0 ? `Het certificaat van ${u.name} is verlopen. Vernieuw het eerst bij Servernetwerken.`
                  : !host.trim() ? 'Vul het adres in waarop de VPN bereikbaar is.' : v.rdp && !rdpHost.trim() ? 'Vul het adres van de server in.'
                    : !t && !v.contactId ? 'Kies naar wie de mail gaat.' : '';
  const verstuur = async () => {
    const r = await act('pf.vpn.mail', { id: fid, ...(nieuw ? { nieuw: { name: v.name, password: v.password, descr: v.descr, serverId, caref: ca?.refid, days: 3650 } } : { userName: v.userName }),
      serverId, host: host.trim(), rdp: v.rdp, rdpHost: rdpHost.trim(), rdpUser: v.rdpUser.trim(), tekst: v.tekst.trim(), uitleg: v.uitleg, procRun: p?.runId || '', ...(t ? { ticketId: t.id, contactId: naar?.id } : { contactId: v.contactId }) }, { msg: 'Versturen naar de firewall...' });
    if (r) setBezig({ job: r.job, state: 'wacht', to: r.to, email: r.email });
  };
  const kopie = (x, wat) => navigator.clipboard?.writeText(x).then(() => toast(`${wat} gekopieerd.`, 'g'));

  if (bezig) return (<>
    {bezig.state === 'wacht' ? <Msg kind="info"><RefreshCw size={13} className="spin-ic" /> {FASE[bezig.fase] || 'Bezig'}{bezig.seconds ? ` · ${bezig.seconds} s` : ''}. Dit duurt meestal 1 tot 3 minuten. Je mag dit venster sluiten: het gaat vanzelf door.</Msg>
      : bezig.state === 'fout' ? <Msg kind="warn">{bezig.error}</Msg>
        : <Msg kind="ok"><CheckCircle2 size={14} /> Gemaild naar {bezig.result.to} ({bezig.result.email}): het VPN-bestand{bezig.result.rdp ? `, de verbinding met de server (${bezig.result.rdp})` : ''}{v.uitleg ? ' en de handleiding' : ''}.</Msg>}
    {bezig.state !== 'fout' && <div className="vpm-door">
      <b>{p ? 'Deze gegevens mail je in de volgende stap' : 'Geef dit nog apart door, bijvoorbeeld telefonisch'}</b>
      <div><span>VPN-gebruikersnaam</span><code>{nieuw ? v.name : v.userName}</code><Btn s onClick={() => kopie(nieuw ? v.name : v.userName, 'Gebruikersnaam')}>Kopiëren</Btn></div>
      <div><span>VPN-wachtwoord</span>{nieuw ? <><code>{v.password}</code><Btn s onClick={() => kopie(v.password, 'Wachtwoord')}>Kopiëren</Btn></> : <em>bekend bij de gebruiker</em>}</div>
      {v.rdp && <div><span>Server</span><em>de gewone Windows-gebruikersnaam{v.rdpUser.trim() ? ` (${v.rdpUser.trim()})` : ''} en het wachtwoord van de server</em></div>}
      {nieuw && <small>{t ? "Ze staan ook als interne notitie 'Inloggegevens VPN' op het ticket." : 'Het wachtwoord wordt nergens bewaard. Noteer het voordat je dit venster sluit.'}</small>}
    </div>}
    <div className="foot">{bezig.state === 'fout' && <Btn onClick={() => { setBezig(null); laad(); }}>Terug</Btn>}<Btn v="p" onClick={() => close(bezig.state !== 'fout')}>{p ? 'Terug naar de procedure' : 'Sluiten'}</Btn></div>
  </>);

  return (<>
    <div className="hint" style={{ marginTop: 0 }}>De contactpersoon krijgt een mail met het VPN-bestand, een bestand dat de verbinding met de server opent en een handleiding. {p ? 'Gebruikersnaam en wachtwoord mail je in de volgende stap apart.' : 'Gebruikersnaam en wachtwoord geef je daarna zelf door.'}</div>
    <div className="pf-soorten">
      <label className={nieuw ? 'on' : ''}><input type="radio" checked={nieuw} onChange={() => setV({ ...v, soort: 'nieuw' })} /><span><b>Nieuwe VPN-gebruiker</b><small>Met eigen certificaat.</small></span></label>
      <label className={nieuw ? '' : 'on'}><input type="radio" checked={!nieuw} onChange={() => setV({ ...v, soort: 'bestaand' })} /><span><b>Bestaande gebruiker</b><small>Het wachtwoord verandert niet.</small></span></label>
    </div>
    <div className="pf-velden">
      {nieuw ? <>
        <span><label className="f">VPN-gebruikersnaam</label><input autoFocus value={v.name} onChange={(e) => setV({ ...v, name: e.target.value.toLowerCase().trim() })} placeholder="bijv. j.jansen" /></span>
        <span><label className="f">Naam van de medewerker</label><input value={v.descr} onChange={z('descr')} placeholder="optioneel" /></span>
        <span><label className="f">VPN-wachtwoord</label><span className="pf-pw"><input value={v.password} onChange={z('password')} /><Btn s onClick={() => setV({ ...v, password: nieuwWw() })}>Nieuw</Btn></span></span>
      </> : <span><label className="f">VPN-gebruiker</label><select value={v.userName} onChange={z('userName')}><option value="">Kies...</option>{users.map((x) => <option key={x.id} value={x.name}>{x.name}{x.descr ? ` (${x.descr})` : ''}</option>)}</select></span>}
      <span><label className="f">Adres waarop de VPN bereikbaar is</label><input value={host} onChange={z('host')} placeholder="vpn.klant.nl of extern IP" /></span>
      {servers.length > 1 && <span><label className="f">OpenVPN-server</label><select value={serverId} onChange={z('serverId')}>{servers.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></span>}
    </div>
    <label className="vpm-vink"><input type="checkbox" checked={v.rdp} onChange={(e) => setV({ ...v, rdp: e.target.checked })} /><span><b>Verbinding met de server meesturen (.rdp-bestand)</b><small>Dubbelklikken opent de server via de VPN.</small></span></label>
    <label className="vpm-vink"><input type="checkbox" checked={v.uitleg} onChange={(e) => setV({ ...v, uitleg: e.target.checked })} /><span><b>Handleiding meesturen (PDF)</b><small>In gewone taal: OpenVPN installeren, verbinden{v.rdp ? ', de server openen' : ''} en afsluiten. De app maakt hem zelf, met de juiste bestandsnamen.</small></span></label>
    {v.rdp && <div className="pf-velden">
      <span><label className="f">Adres van de server</label><input value={rdpHost} onChange={z('rdpHost')} placeholder="bijv. 10.0.0.10" /><small className="hint">{fw.rdpHost ? 'Onthouden voor deze klant.' : 'Eenmalig invullen; de app onthoudt het voor deze klant.'}</small></span>
      <span><label className="f">Windows-gebruikersnaam (optioneel)</label><input value={v.rdpUser} onChange={z('rdpUser')} placeholder="bijv. KLANT\j.jansen" /><small className="hint">Staat dan al ingevuld bij het verbinden.</small></span>
    </div>}
    {t ? <MailNaar t={t} contact={naar} onChange={setNaar} />
      : <GebruikerKiezen companyId={fw.companyId} company={fw.companyName} value={v.contactId} onChange={(contactId) => setV((x) => ({ ...x, contactId }))} label="Naar welke contactpersoon" leeg="Kies een contactpersoon" mailNodig />}
    <label className="f">Extra tekst in de mail (optioneel)</label>
    <textarea rows={2} value={v.tekst} onChange={z('tekst')} style={{ width: '100%' }} />
    <div className="foot">{mist && <span className="hint" style={{ margin: '0 auto 0 0' }}>{mist}</span>}<Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" icon={Mail} disabled={!!mist} onClick={verstuur}>{nieuw ? 'Aanmaken en mailen' : 'Mailen'}</Btn></div>
  </>);
}
