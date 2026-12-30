import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { web } from './ts.js';

const { AGGANCI, Avanzamenti, mancaPer, passiSenzaPermesso, PERCORSI } = await web('dati/guide');
const radice = new URL('../src/web/', import.meta.url);
const sorgenti = readdirSync(radice, { recursive: true }).filter((f) => f.endsWith('.ts') && !/dati[\\/]guide\.ts$/.test(f)).map((f) => readFileSync(new URL(f.replaceAll('\\', '/'), radice), 'utf8'));
const tutto = sorgenti.join('\n');
const voci = [...tutto.slice(tutto.indexOf('const GRUPPI'), tutto.indexOf('const gruppoDi')).matchAll(/\{ id: "(\w+)", testo: "[^"]+", titolo: "[^"]*" \}/g)].map((m) => m[1]);

test('ogni percorso è valido: passi, testi, agganci e pannelli che esistono', () => {
  assert.deepEqual(PERCORSI.map((p) => p.id), ['modello', 'sezioni', 'misure', 'classi', 'lenti', 'esplora', 'ids', 'interferenze', 'carta', 'rilievi']);
  const usati = new Set();
  for (const p of PERCORSI) {
    assert.ok(p.titolo && p.descrizione && p.passi.length >= 4, p.id);
    assert.equal(new Set(p.passi.map((x) => x.id)).size, p.passi.length, `${p.id}: passi con lo stesso nome`);
    for (const x of p.passi) {
      const dove = `${p.id}/${x.id}`;
      assert.ok(x.titolo.length > 3 && x.titolo.length <= 60, dove);
      assert.ok(x.testo.length > 15 && x.testo.length <= 260, `${dove}: ${x.testo.length} caratteri`);
      if (x.aggancio) assert.ok(Object.hasOwn(AGGANCI, x.aggancio), `${dove}: ${x.aggancio}`);
      if (x.pannello) assert.ok(voci.includes(x.pannello), `${dove}: pannello ${x.pannello}`);
      if (x.fatto.tipo === 'appare') { assert.ok(Object.hasOwn(AGGANCI, x.fatto.aggancio), dove); usati.add(x.fatto.aggancio); }
      if (['uso', 'scritto'].includes(x.fatto.tipo)) assert.ok(x.aggancio, `${dove}: si aspetta un uso, ma di che cosa?`);
      usati.add(x.aggancio);
    }
    assert.ok(!p.passi.at(-1).pannello || p.passi.some((x) => x.aggancio === `voce-${p.passi.at(-1).pannello}`), `${p.id}: il pannello lo apre un passo`);
  }
  assert.deepEqual(Object.keys(AGGANCI).filter((a) => !usati.has(a)), [], 'agganci che nessun passo usa');
});

test('ogni comando citato da una guida c\'è in un pannello, e ogni data-guida dei pannelli è noto', () => {
  for (const nome of Object.keys(AGGANCI)) {
    if (nome.startsWith('voce-')) { assert.ok(voci.includes(nome.slice(5)), nome); continue; }
    if (nome.startsWith('misure-') && nome !== 'misure-togli') { assert.match(tutto, new RegExp(`tipo: "${nome.slice(7)}"`), nome); continue; }
    assert.ok(tutto.includes(`"${nome}"`), `${nome}: nessun pannello mette questo data-guida`);
  }
  assert.match(tutto, /"data-guida": `voce-\$\{v\.id\}`/);
  assert.match(tutto, /guida: `misure-\$\{x\.tipo\}`/);
  const messi = [...tutto.matchAll(/(?:guida: |"data-guida": |dataset\.guida = )"([\w-]+)"/g)].map((m) => m[1]);
  assert.ok(messi.length > 30);
  const soloProve = ['aiuto', 'lenti-regola', 'lenti-duplica', 'lenti-spegni']; // li usano le prove nel browser, non i percorsi
  assert.deepEqual(messi.filter((n) => !soloProve.includes(n) && !Object.hasOwn(AGGANCI, n)), [], 'data-guida scritti in un pannello ma che nessuna guida conosce');
});

test('modello o permesso che mancano: il percorso lo dice', () => {
  const lenti = PERCORSI.find((p) => p.id === 'lenti');
  assert.match(mancaPer(lenti, 0), /modello aperto/);
  assert.equal(mancaPer(lenti, 1), null);
  assert.equal(mancaPer(PERCORSI[0], 0), null, 'il primo insegna proprio ad aprirlo');
  assert.deepEqual(passiSenzaPermesso(lenti, false).map((x) => x.id), ['salva']);
  assert.deepEqual(passiSenzaPermesso(lenti, true), []);
});

test('avanzamento: si conserva, sopporta dati rovinati e un browser che lo vieta', () => {
  const m = new Map();
  const dove = { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) };
  new Avanzamenti(dove).segna('lenti', { passo: 'altri', finito: false });
  assert.deepEqual(new Avanzamenti(dove).di('lenti'), { passo: 'altri', finito: false });
  assert.equal(new Avanzamenti(dove).di('sezioni'), null);
  for (const v of ['{', 'null', '[]', '3', '{"formato":2,"percorsi":{"lenti":{"passo":"altri"}}}', '{"formato":1,"percorsi":{"lenti":{"passo":"tolto"},"boh":1}}', '{"formato":1,"percorsi":null}']) {
    m.set('aura.bim.guide', v);
    assert.equal(new Avanzamenti(dove).di('lenti'), null, v);
  }
  const vietato = { getItem() { throw new Error('vietato'); }, setItem() { throw new Error('vietato'); } };
  const a = new Avanzamenti(vietato);
  a.segna('lenti', { passo: 'altri', finito: false });
  assert.equal(a.di('lenti').passo, 'altri', 'vale finché la pagina resta aperta');
  assert.equal(new Avanzamenti(null).di('lenti'), null);
});
