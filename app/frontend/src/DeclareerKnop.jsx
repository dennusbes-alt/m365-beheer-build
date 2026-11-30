// Klein knopje 'Declareren' bovenin (licht: het venster en de rest van Declaraties.jsx laden pas bij klikken)
import { Receipt } from 'lucide-react';

export function DeclareerKnop() {
  const open = async () => { const m = await import('./Declaraties.jsx'); m.declareren(); };
  return <button type="button" className="topbtn" onClick={open} title="Declareren (bijv. parkeerkosten of een kabel voor een klant)"><Receipt size={15} /><span className="lbl"> Declareren</span></button>;
}
