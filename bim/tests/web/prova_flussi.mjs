// Storia di un elemento dal riquadro delle proprietà, in un browser vero (vedi prova.mjs).
//
//   npm run build && node tests/web/prova_flussi.mjs [cartella degli screenshot]
import assert from 'node:assert/strict';
import path from 'node:path';
import { apriBrowser, apriPagina, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
const S = await avvia(0);
const browser = await apriBrowser();
let esito = 0;
try {
  for (const [nome, larga] of [['computer', 1360], ['telefono', 380]]) {
    const p = await apriPagina(browser, S.porta, { larga, alta: 780 });
    const [V1] = S.versioni;
    await p.manda({ tipo: 'apri', versioni: [V1], permesso: 'mostra', tema: 'chiaro' });
    await p.attendi('caricato');
    await pausa(1200);
    const trova = (testo) => p.cornice.waitForFunction((t) => [...document.querySelectorAll('button')]
      .find((b) => b.offsetParent && [b.innerText.trim(), b.getAttribute('aria-label')].includes(t)), { timeout: 15_000 }, testo);
    // si tocca il modello finché si sceglie un elemento
    const q = await p.cornice.$$eval('canvas', (l) => l.map((e) => e.getBoundingClientRect()).map((r) => ({ x: r.x, y: r.y, w: r.width, h: r.height }))
      .sort((x, y) => y.w * y.h - x.w * x.h)[0]);
    let guid;
    for (const [a, b] of [[0.5, 0.5], [0.45, 0.6], [0.55, 0.4], [0.4, 0.5], [0.6, 0.6], [0.5, 0.7]]) {
      await p.dimentica('selezione');
      await p.pagina.mouse.click(q.x + q.w * a, q.y + q.h * b);
      guid = (await p.attendi('selezione', 4000).catch(() => null))?.elementi?.[0]?.guid;
      if (guid) break;
    }
    assert.ok(guid, `${nome}: nessun elemento scelto`);
    if (larga < 760) await (await trova('Proprietà')).evaluate((x) => x.click());
    await (await trova('Storia')).evaluate((b) => b.click());
    await p.cornice.waitForSelector('.storia-elenco li');
    const leggi = () => p.cornice.$eval('.storia', (e) => e.innerText);
    let t = await leggi();
    for (const x of ['Versione 5 – Modificato', 'Rispetto alla versione 3', 'Spostati i tramezzi', 'Muro → Muro nuovo', 'Posizione o ingombro', 'cambiata',
      'Pset_WallCommon.IsExternal', 'Sì → No', 'Versione 4 – Versione non letta', 'La versione non è stata convertita', guid]) assert.ok(t.includes(x), `${nome}: ${x}\n${t}`);
    if (foto) await p.pagina.screenshot({ path: path.join(foto, `storia_${nome}.png`) });
    await (await trova('Versioni più vecchie')).evaluate((b) => b.click());
    await p.cornice.waitForFunction(() => document.querySelectorAll('.storia-elenco li').length === 5);
    t = await leggi();
    assert.ok(t.includes('Versione 2 – Aggiunto') && !t.includes('Versioni più vecchie'), t);
    const largo = await p.cornice.$eval('.finestra', (e) => e.scrollWidth <= e.clientWidth);
    assert.ok(largo, `${nome}: la finestra scorre di lato`);
    assert.ok(S.stato.richieste.some((r) => r.includes(`/elementi/${encodeURIComponent(guid)}/storia`)), S.stato.richieste.join('\n'));
    assert.deepEqual(p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED/.test(e)), []);
    assert.deepEqual(p.esterne, []);
    console.log(`ok   storia dell'elemento, ${nome}`);
    await p.pagina.close();
  }
} catch (e) {
  esito = 1;
  if (foto) await (await browser.pages()).at(-1).screenshot({ path: path.join(foto, 'errore.png') }).catch(() => {});
  console.error(e);
} finally {
  await browser.close();
  S.server.close();
}
process.exit(esito);
