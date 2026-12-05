// Ticketstatus als duidelijk gekleurd label (Mijn tickets, Mijn dag): altijd de echte Autotask-status, kleur per soort.
// Actie nodig (klant of collega heeft gereageerd) springt eruit; wachten is oranje; nieuw blauw; escalatie rood.
import { WACHT } from './Wachten.jsx';

const SOORTEN = [
  ['actie', /geantwoord|gereageerd|reactie|note added|respon|repl|answer/i, 'Er is gereageerd: jij bent aan zet'],
  ['escal', /escal/i, 'Geëscaleerd'],
  ['nieuw', /^\s*(new|nieuw)\s*$/i, 'Nieuw ticket, nog niet opgepakt'],
  ['wacht', /wait|wacht|hold|pauze/i, 'Ticket wacht; de SLA staat stil (als dat in Autotask zo is ingesteld)'],
  ['gepland', /plan|schedul|gepland/i, 'Ingepland'],
  ['klaar', /complete|afgerond|klaar|invoic|factur/i, 'Afgerond'],
];

export function statusSoort(t) {
  const s = String(t?.status || '');
  if (t?.waiting && !SOORTEN[0][1].test(s)) return ['wacht', WACHT[t.waiting] || SOORTEN[3][2]];
  const x = SOORTEN.find(([, re]) => re.test(s));
  return x ? [x[0], x[2]] : ['bezig', 'Wordt aan gewerkt'];
}

export function StatusChip({ t, klein }) {
  const s = t?.status || (t?.waiting ? WACHT[t.waiting] : '');
  if (!s) return null;
  const [soort, uitleg] = statusSoort(t);
  return <span className={`st-chip st-${soort}${klein ? ' st-klein' : ''}`} title={`Status in Autotask: ${s}. ${uitleg}`}><i />{s}</span>;
}
