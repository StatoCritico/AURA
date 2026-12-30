import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { web } from './ts.js';

const { controllaCampo, FiltroNonValido, Valutatore } = await web('dati/filtri');

test('filtri del browser: gli stessi esiti di common/bim/esplora.py', () => {
  const d = JSON.parse(readFileSync(new URL('./dati/filtri_casi.json', import.meta.url), 'utf8'));
  assert.ok(d.casi.length > 40);
  const v = new Valutatore(d.elementi, d.piani);
  for (const c of d.casi) {
    const nome = JSON.stringify(c.filtri);
    if (c.attesi === null) assert.throws(() => v.prova(c.filtri, c.modo), FiltroNonValido, nome);
    else {
      const prova = v.prova(c.filtri, c.modo);
      assert.deepEqual(d.elementi.filter((_, i) => prova(i)).map((e) => e.id), c.attesi, nome);
    }
  }
});

test('i campi delle lenti valgono solo nelle lenti', () => {
  assert.throws(() => controllaCampo('disciplina'), FiltroNonValido);
  assert.equal(controllaCampo('disciplina', true), 'disciplina');
  const e = [{ id: 1, guid: 'a', classe: 'IfcWall' }];
  assert.throws(() => new Valutatore(e, []).prova([{ campo: 'verifica.ids', op: 'esiste' }]), FiltroNonValido);
  assert.equal(new Valutatore(e, [], () => ['x']).prova([{ campo: 'verifica.ids', op: '=', valore: 'X' }])(0), true);
});
