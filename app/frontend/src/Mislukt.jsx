// Ophalen mislukt: dat zeggen in plaats van een lege lijst tonen (die leest als 'er is niets'), met een knop om het opnieuw te proberen.
import { RefreshCw } from 'lucide-react';
import { Msg } from './overlays.jsx';
import { Btn } from './ui.jsx';

export default function Mislukt({ wat, tekst, opnieuw, children }) {
  return (
    <Msg kind="err">{wat} ophalen is niet gelukt.{tekst ? ` ${tekst}` : ''}
      <div className="btns" style={{ marginTop: 8 }}>{opnieuw && <Btn s icon={RefreshCw} onClick={opnieuw}>Opnieuw proberen</Btn>}{children}</div>
    </Msg>);
}
