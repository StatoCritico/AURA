import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ModelloFrammenti, convertiIfc } from '../src/server/adattatore.js';
import { scriviIndice } from '../src/server/indice.js';

export const IFC = (nome) => path.join(path.dirname(fileURLToPath(import.meta.url)), 'ifc', nome);

const aperti = new Map();
/** {modello, indice, statistiche, frag} di un IFC delle prove, convertito una volta sola. */
export async function apri(nome) {
  if (!aperti.has(nome)) {
    aperti.set(nome, (async () => {
      const frag = await convertiIfc(IFC(`${nome}.ifc`));
      const modello = await ModelloFrammenti.apri(frag);
      const cartella = fs.mkdtempSync(path.join(os.tmpdir(), 'bim-prova-'));
      const statistiche = scriviIndice(modello, path.join(cartella, 'indice.json'));
      const indice = JSON.parse(fs.readFileSync(path.join(cartella, 'indice.json'), 'utf8'));
      fs.rmSync(cartella, { recursive: true });
      return { modello, indice, statistiche, frag };
    })());
  }
  return aperti.get(nome);
}

export const perNome = (indice, nome) => indice.elementi.find((e) => e.nome === nome);
