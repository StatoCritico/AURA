// Esegue con i filtri del visualizzatore i casi che arrivano da common/tests/test_bim_lenti.py (standard input, JSON
// {piani, elementi, casi: [{filtri, modo}]}) e scrive per ognuno gli id trovati, o null se il filtro non è valido.
import { readFileSync } from 'node:fs';
import { web } from './ts.js';

const { Valutatore, FiltroNonValido } = await web('dati/filtri');
const { piani, elementi, casi } = JSON.parse(readFileSync(0, 'utf8'));
const v = new Valutatore(elementi, piani);
process.stdout.write(JSON.stringify(casi.map(({ filtri, modo }) => {
  try {
    const prova = v.prova(filtri, modo);
    return elementi.filter((_, i) => prova(i)).map((e) => e.id);
  } catch (e) {
    if (e instanceof FiltroNonValido) return null;
    throw e;
  }
})));
