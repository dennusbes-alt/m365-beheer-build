// Verversen (v2.103.8): Ctrl+R, F5 of de knop bovenin laadt de app opnieuw, je blijft ingelogd en komt terug waar je was:
// het open ticket-, bedrijfs- of taakvenster, anders het scherm (startscherm-tabblad of Microsoft 365-klant). Gebruikt hetzelfde
// '#open=...' als een tweede venster (api.js / App.jsx). Timers lopen in de backend en blijven gewoon doorlopen.
let VENSTER = null;   // {soort, id, taskId, projectId} van het venster op de voorgrond (Vensters.jsx)
let SCHERM = '';      // 'start:<tab>' of 'm365:<tenant>:<scherm>' (App.jsx)

export const zetVenster = (v) => { VENSTER = v || null; };
export const zetScherm = (s) => { SCHERM = s || ''; };

export function verversen() {
  const v = VENSTER;
  const doel = v?.soort === 'ticket' ? `ticket:${v.id}` : v?.soort === 'bedrijf' ? `bedrijf:${v.id}`
    : v?.soort === 'taak' && v.projectId ? `taak:${v.projectId}:${v.taskId}` : SCHERM;
  if (doel) history.replaceState(null, '', `${location.pathname}#open=${encodeURIComponent(doel)}`);
  location.reload();
}

if (typeof window !== 'undefined') {
  window.addEventListener('keydown', (e) => {
    const r = (e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'r';
    if (!(e.key === 'F5' || r) || e.defaultPrevented) return;
    if (e.target?.closest?.('.xterm')) return;   // console (PowerShell/CMD): Ctrl+R hoort daar bij de shell
    e.preventDefault();
    verversen();
  });
}
