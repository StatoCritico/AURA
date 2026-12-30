// Fa importare ai test i moduli TypeScript del visualizzatore (src/web) così come sono, senza costruirlo: Node toglie i
// tipi e qui si aggiunge l'estensione che nei sorgenti non c'è. Da importare per primo; i moduli si prendono con `web`.
import { readFileSync } from 'node:fs';
import { registerHooks, stripTypeScriptTypes } from 'node:module';
import { fileURLToPath } from 'node:url';

const emetti = process.emitWarning;
process.emitWarning = (m, ...x) => { if (!/stripTypeScriptTypes/.test(String(m?.message ?? m))) emetti.call(process, m, ...x); };
registerHooks({
  resolve: (nome, contesto, dopo) => (/^\.{1,2}\//.test(nome) && /\/src\/web\//.test(contesto.parentURL ?? '') && !/\.\w+$/.test(nome) ? dopo(`${nome}.ts`, contesto) : dopo(nome, contesto)),
  load: (url, contesto, dopo) => (/\/src\/web\/.*\.ts$/.test(url)
    ? { format: 'module', shortCircuit: true, source: stripTypeScriptTypes(readFileSync(fileURLToPath(url), 'utf8'), { mode: 'transform' }) }
    : dopo(url, contesto)),
});
/** Un modulo del visualizzatore: `await web('dati/filtri')`. */
export const web = (nome) => import(new URL(`../src/web/${nome}.ts`, import.meta.url).href);
