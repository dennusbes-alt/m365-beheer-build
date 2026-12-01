// Console (PowerShell / CMD op een computer): mag en kan het, en het venster openen. Los van het venster zelf, zodat dat pas laadt als je het opent.
import { useEffect, useState } from 'react';
import { api } from './api.js';

let _st = null; let _stT = 0;
export function useConsole() {   // {allowed, ready, reason}: voor knoppen (grijs met de reden)
  const [s, setS] = useState(_st);
  useEffect(() => {
    if (_st && Date.now() - _stT < 120000) return;
    api('con.status', {}, { quiet: true, achter: true }).then((r) => { _st = r; _stT = Date.now(); setS(r); }).catch(() => {});
  }, []);
  return s;
}
export const consoleVergeten = () => { _st = null; };
export const openConsole = (dev, shell, ticket) => window.dispatchEvent(new CustomEvent('jd-console', { detail: { uid: dev.uid, name: dev.name, shell, ticket } }));

