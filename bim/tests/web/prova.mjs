// Prove del visualizzatore in un browser vero (Chrome senza finestra), con la CSP di produzione attiva.
//
//   npm run build && node tests/web/prova.mjs [cartella degli screenshot] [altro.ifc]
//
// Servono puppeteer-core (npm i --no-save puppeteer-core) e Chrome (variabile CHROME se non è /usr/bin/google-chrome).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { apriBrowser, apriPagina, apriVoce, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const qui = path.dirname(fileURLToPath(import.meta.url));
const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
if (foto) fs.mkdirSync(foto, { recursive: true });
const altri = process.argv.slice(3).map((f) => path.resolve(f));
const S = await avvia(0, altri);
const [V1, V2, IMP, LON, GRANDE] = S.versioni;
const browser = await apriBrowser();
const solo = process.env.SOLO ? new RegExp(process.env.SOLO) : null;
let riuscite = 0;
const fallite = [];

/** Una prova: pagina nuova, nessun errore in console, nessuna richiesta fuori dal server. */
async function prova(nome, f, opzioni) {
  if (solo && !solo.test(nome)) return;
  const p = await apriPagina(browser, S.porta, opzioni);
  Object.assign(p, attrezzi(p));
  try {
    await f(p);
    const brutti = p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED/.test(e));
    assert.deepEqual(brutti, [], 'errori in console');
    assert.deepEqual(p.esterne, [], 'richieste a siti esterni');
    riuscite++;
    console.log(`ok   ${nome}`);
  } catch (e) {
    fallite.push(nome);
    console.log(`NO   ${nome}\n${e.stack}\n${p.errori.join('\n')}`);
    await p.pagina.screenshot({ path: path.join(foto ?? '/tmp', `errore_${fallite.length}.png`) }).catch(() => {});
  }
  await p.pagina.close();
}

function attrezzi(p) {
  const { pagina, cornice } = p;
  const immagine = async () => {
    await p.dimentica('viewpoint');
    await p.manda({ tipo: 'viewpoint?' });
    return p.attendi('viewpoint');
  };
  return {
    immagine,
    scatta: async (nome) => { if (foto) await pagina.screenshot({ path: path.join(foto, `${nome}.png`) }); },
    apri: async (versioni, altro = {}) => {
      await p.manda({ tipo: 'apri', versioni, permesso: 'usa', tema: 'chiaro', ...altro });
      const c = await p.attendi('caricato');
      await pausa(1200);
      return c;
    },
    testo: (sel) => cornice.$eval(sel, (e) => e.innerText),
    /** clic sul pulsante con questo testo (o questa etichetta) dentro [dove] */
    premi: async (testo, dove = 'body') => {
      const h = await cornice.waitForFunction((t, d) => {
        const l = [...(document.querySelector(d)?.querySelectorAll('button') ?? [])].filter((b) => b.offsetParent && !b.disabled);
        return l.find((b) => (b.innerText.trim() || b.getAttribute('aria-label')) === t) ?? l.find((b) => (b.getAttribute('aria-label') ?? '') === t);
      }, { timeout: 15_000 }, testo, dove);
      await h.click();
    },
    /** riga dell'albero delle classi che comincia con [nome] */
    riga: async (nome) => cornice.waitForFunction((n) => [...document.querySelectorAll('[role=treeitem]')]
      .find((r) => r.getAttribute('aria-label')?.startsWith(n)), { timeout: 10_000 }, nome),
    /** accende o spegne una riga dell'albero, come fa un clic sulla casella */
    casella: async (nome) => {
      await cornice.waitForFunction((n) => {
        const r = [...document.querySelectorAll('[role=treeitem]')].find((x) => x.getAttribute('aria-label')?.startsWith(n));
        r?.querySelector('.casella').click();
        return !!r;
      }, { timeout: 10_000 }, nome);
      await pausa(150);
    },
    stato: async () => {
      await p.dimentica('stato');
      await p.manda({ tipo: 'stato?' });
      return (await p.attendi('stato')).dati;
    },
    /** quota di punti diversi fra due immagini */
    diversi: (a, b) => pagina.evaluate(async (x, y) => {
      const leggi = async (u) => {
        const i = new Image();
        i.src = u;
        await i.decode();
        const c = new OffscreenCanvas(i.width, i.height);
        const g = c.getContext('2d');
        g.drawImage(i, 0, 0);
        return g.getImageData(0, 0, i.width, i.height).data;
      };
      const [m, n] = [await leggi(x), await leggi(y)];
      if (m.length !== n.length) return 1;
      let d = 0;
      for (let i = 0; i < m.length; i += 4) if (Math.abs(m[i] - n[i]) + Math.abs(m[i + 1] - n[i + 1]) + Math.abs(m[i + 2] - n[i + 2]) > 24) d++;
      return d / (m.length / 4);
    }, a, b),
    /** centro della tela nella pagina ospite */
    centro: async () => cornice.$eval('.tela', (e) => { const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, l: r.width, a: r.height }; }),
    scaricato: async (azione) => {
      await cornice.evaluate(() => {
        window.scaricati = [];
        const vero = URL.createObjectURL;
        URL.createObjectURL = (b) => { window.scaricati.push(b); URL.createObjectURL = vero; return vero.call(URL, b); };
        HTMLAnchorElement.prototype.click = function () { window.nomeScaricato = this.download; };
      });
      await azione();
      await cornice.waitForFunction(() => window.scaricati.length && window.nomeScaricato, { timeout: 30_000 });
      return cornice.evaluate(async () => {
        const b = new Uint8Array(await window.scaricati[0].arrayBuffer());
        let t = '';
        for (let i = 0; i < b.length; i += 4096) t += String.fromCharCode(...b.subarray(i, i + 4096));
        const nome = window.nomeScaricato;
        window.nomeScaricato = null;
        return { nome, testo: t };
      });
    },
  };
}

await prova('apre due modelli e mostra l\'albero delle classi', async (p) => {
  const c = await p.apri([V1, IMP]);
  assert.deepEqual(c.versioni, [V1.id, IMP.id]);
  const t = await p.testo('[role=tree]');
  for (const x of ['Edificio di prova v1', 'Muro', 'IfcWall', 'Tratto di tubazione', 'Scala']) assert.ok(t.includes(x), x);
  assert.match(await p.testo('.conto'), /44 elementi visibili su 50/); // i 6 locali partono spenti
  await p.scatta('01_modelli_e_classi');
  assert.equal(await (await p.riga('Locale')).evaluate((e) => e.getAttribute('aria-checked')), 'false');
  assert.equal(await (await p.riga('Edificio di prova v1')).evaluate((e) => e.getAttribute('aria-checked')), 'mixed');
});

await prova('spegnere una classe cambia il disegno', async (p) => {
  await p.apri([V1, IMP]);
  const prima = (await p.immagine()).immagine;
  assert.equal(await p.diversi(prima, (await p.immagine()).immagine), 0, 'il disegno fermo non cambia');
  await p.casella('Copertura');
  await pausa(700);
  const senza = (await p.immagine()).immagine;
  const d = await p.diversi(prima, senza);
  assert.ok(d > 0.05, `disegno cambiato solo per ${d}`);
  await p.scatta('02_copertura_spenta');
  await p.casella('Copertura');
  await pausa(700);
  assert.equal(await p.diversi(prima, (await p.immagine()).immagine), 0, 'riaccesa torna come prima');
  // un tipo solo: la classe diventa «in parte»
  await (await (await p.riga('Muro')).$('.apri')).click();
  await p.casella('Tramezzo 10');
  await pausa(300);
  assert.equal(await (await p.riga('Muro')).evaluate((e) => e.getAttribute('aria-checked')), 'mixed');
  // «Nessuna», «Solo questa», «Tutte»
  await p.premi('Nessuna');
  await pausa(300);
  assert.match(await p.testo('.conto'), /^0 elementi/);
  await (await p.riga('Scala')).click();
  await p.premi('Solo questa');
  await pausa(900);
  assert.match(await p.testo('.conto'), /^10 elementi/); // la scala non ha geometria sua: si vedono i dieci gradini
  await p.scatta('03_solo_scala');
  await p.premi('Tutte');
  await pausa(300);
  assert.match(await p.testo('.conto'), /^50 elementi/);
  // ricerca, e tastiera: giù, spazio
  await p.cornice.type('.pannello input[type=search]', 'tub');
  await pausa(200);
  assert.equal(await p.cornice.$$eval('[role=treeitem]', (r) => r.length), 2);
  await p.cornice.focus('[role=tree]');
  await p.pagina.keyboard.press('ArrowDown');
  await p.pagina.keyboard.press('ArrowDown');
  await p.pagina.keyboard.press('Space');
  await pausa(300);
  assert.match(await p.testo('.conto'), /^42 elementi/);
});

await prova('selezione, proprietà, isola, nascondi, fantasma', async (p) => {
  await p.apri([V1, IMP]);
  const c = await p.centro();
  await p.dimentica('selezione');
  await p.pagina.mouse.click(c.x, c.y - 150);
  const s = await p.attendi('selezione');
  assert.equal(s.elementi.length, 1);
  assert.equal(s.elementi[0].classe, 'IfcRoof');
  await pausa(600);
  assert.match(await p.testo('.destra'), /Copertura[\s\S]*Calcestruzzo/);
  await p.scatta('04_proprieta');
  await p.premi('Nascondi (H)');
  await p.dimentica('selezione');
  await p.pagina.mouse.click(c.x, c.y - 150);
  await pausa(500);
  const dopo = await p.attendi('selezione');
  assert.notEqual(dopo.elementi[0]?.classe, 'IfcRoof');
  await p.manda({ tipo: 'evidenzia', elementi: [{ versione: IMP.id, guid: S.indice(IMP.id).elementi.find((e) => e.nome === 'Pompa P1').guid }], zoom: false });
  await pausa(400);
  await p.premi('Inquadra (F)', '.selezione');
  await pausa(1200);
  assert.match(await p.testo('.selezione'), /Pompa/);
  await p.premi('Rendi trasparente il resto (G)');
  await pausa(900);
  await p.scatta('05_fantasma');
  await p.premi('Isola (I)');
  await pausa(700);
  assert.equal((await p.stato()).isolati[IMP.id].length, 1);
  assert.match(await p.testo('.pillole'), /isolati/);
  await p.premi('Mostra tutto', '.pillole');
  await pausa(500);
  assert.equal((await p.stato()).isolati, null);
});

await prova('coordinate del viewpoint uguali a quelle dell\'IFC', async (p) => {
  await p.apri([V1, IMP]);
  await apriVoce(p.cornice, 'Viste');
  await p.premi('Dall\'alto');
  await pausa(900);
  const { bcf } = await p.immagine();
  const c = bcf.perspective_camera;
  // sopra il centro dell'edificio (12 × 8 m), sguardo in giù
  assert.ok(Math.abs(c.camera_view_point.x - 6) < 0.3 && Math.abs(c.camera_view_point.y - 4) < 0.3, JSON.stringify(c));
  assert.ok(c.camera_view_point.z > 10 && c.camera_direction.z < -0.99);
  assert.ok(c.camera_up_vector.y > 0.99, 'nord in alto');
});

await prova('punti fra scena e IFC, anche con modelli spostati e coordinate geografiche', async (p) => {
  // inquadrando un elemento il suo box (coordinate IFC dell'indice) riempie la vista a meno del margine: 1 / 1,25
  const guarda = async (v, nome) => {
    const e = S.indice(v.id).elementi.find((x) => x.nome === nome);
    await p.manda({ tipo: 'evidenzia', elementi: [{ versione: v.id, guid: e.guid }], zoom: true });
    await pausa(1800);
    const quota = occupano((await p.immagine()).bcf.perspective_camera, [e.box]);
    assert.ok(Math.abs(quota - 0.8) < 0.02, `${nome}: il suo box arriva a ${quota} invece di 0,8`);
  };
  await p.apri([V1, IMP]);
  await guarda(V1, 'Pilastro PT-1');
  await guarda(IMP, 'Pompa P1');
  await p.apri([LON]);
  await guarda(LON, 'Pilastro lontano');
  await apriVoce(p.cornice, 'Sezioni');
  await p.premi('Orizzontale');
  await pausa(1200);
  const [s] = (await p.stato()).sezioni;
  assert.ok(Math.abs(s.punto[2] - 27) < 0.01, `quota del taglio ${s.punto[2]}`); // da 25 a 29 m
  assert.match(await p.testo('.scheda .conta'), /27,00 m/);
});

await prova('sezioni con riempimento, camera ortografica, vista salvata e ripristinata', async (p) => {
  await p.apri([V1, IMP]);
  const prima = (await p.immagine()).immagine;
  await apriVoce(p.cornice, 'Sezioni');
  await p.premi('Orizzontale');
  await pausa(1500);
  await p.scatta('06_sezione');
  const tagliata = (await p.immagine()).immagine;
  assert.ok(await p.diversi(prima, tagliata) > 0.1);
  const { sezioni } = await p.stato();
  assert.equal(sezioni.length, 1);
  assert.ok(sezioni[0].normale[2] < -0.99, 'resta la parte sotto');
  assert.ok(sezioni[0].punto[2] > 2 && sezioni[0].punto[2] < 4);
  // il riempimento sparisce con la classe spenta: la sezione segue la visibilità
  await apriVoce(p.cornice, 'Classi');
  await p.casella('Muro');
  await pausa(1200);
  await p.scatta('07_sezione_senza_muri');
  await apriVoce(p.cornice, 'Viste');
  await p.premi('Salva la vista di adesso');
  await p.cornice.type('dialog input[type=text]', 'Piano terra senza muri');
  await p.premi('Salva', 'dialog');
  await p.cornice.waitForFunction(() => document.querySelector('.elenco')?.innerText.includes('Piano terra senza muri'));
  const salvata = S.stato.viste.at(-1);
  assert.equal(salvata.dati.classi_spente[V1.id].length, 3); // due tipi di muro e i locali
  const com = (await p.immagine()).immagine;
  await apriVoce(p.cornice, 'Sezioni');
  await p.premi('Togli tutte');
  await p.premi('Passa alla vista ortografica');
  await pausa(900);
  assert.equal((await p.stato()).camera.proiezione, 'ortografica');
  await p.manda({ tipo: 'vista', dati: salvata.dati });
  await pausa(2500);
  const di = await p.diversi(com, (await p.immagine()).immagine);
  assert.ok(di < 0.01, `vista ripristinata diversa: ${di}`);
});

await prova('viewpoint BCF: crea, cambia tutto, ripristina', async (p) => {
  await p.apri([V1, IMP]);
  await apriVoce(p.cornice, 'Sezioni');
  await p.premi('Verticale X');
  await apriVoce(p.cornice, 'Classi');
  await p.casella('Copertura');
  await p.manda({ tipo: 'evidenzia', elementi: [{ versione: V1.id, guid: S.indice(V1.id).elementi.find((e) => e.nome === 'Porta d\'ingresso').guid }], zoom: false });
  await pausa(1500);
  const a = await p.immagine();
  assert.equal(a.bcf.components.selection.length, 1);
  assert.equal(a.bcf.components.visibility.default_visibility, true);
  assert.equal(a.bcf.components.visibility.exceptions.length, 1);
  assert.equal(a.bcf.clipping_planes.length, 1);
  assert.match(a.immagine, /^data:image\/png;base64,/);
  await p.premi('Tutte');
  await apriVoce(p.cornice, 'Viste');
  await p.premi('Retro');
  await pausa(1500);
  await p.manda({ tipo: 'vista', dati: a.bcf });
  await pausa(2500);
  const b = await p.immagine();
  const d = await p.diversi(a.immagine, b.immagine);
  assert.ok(d < 0.01, `diversi ${d}`);
});

await prova('misura una lunghezza e un volume', async (p) => {
  await p.apri([V1]);
  await apriVoce(p.cornice, 'Misure');
  await p.premi('Volume');
  const c = await p.centro();
  await p.pagina.mouse.click(c.x, c.y - 150);
  await pausa(1200);
  const v = await p.testo('.totale strong');
  assert.equal(v, '27,09 m³'); // 12,6 × 8,6 × 0,25
  await p.premi('Lunghezza');
  await p.pagina.mouse.move(c.x - 60, c.y - 40);
  await pausa(500);
  await p.pagina.mouse.click(c.x - 60, c.y - 40);
  await pausa(700);
  await p.pagina.mouse.move(c.x + 60, c.y - 60, { steps: 4 });
  await pausa(700);
  await p.pagina.mouse.click(c.x + 60, c.y - 60);
  await pausa(900);
  assert.match(await p.testo('.elenco'), /Lunghezza\s+\d+,\d\d m/);
  await p.premi('Faccia');
  await p.pagina.mouse.move(c.x, c.y - 140, { steps: 3 });
  await pausa(500);
  await p.pagina.mouse.click(c.x, c.y - 140);
  await pausa(900);
  await p.premi('Angolo');
  for (const [x, y] of [[-150, -60], [0, 20], [150, -30]]) {
    await p.pagina.mouse.move(c.x + x, c.y + y, { steps: 3 });
    await pausa(500);
    await p.pagina.mouse.click(c.x + x, c.y + y);
    await pausa(500);
  }
  await p.scatta('08_misure');
  assert.match(await p.testo('.elenco'), /Angolo\s+\d+,\d°/);
  assert.match(await p.testo('.elenco'), /Area\s+108,36 m²/); // 12,6 × 8,6
});

await prova('colora per proprietà con legenda', async (p) => {
  await p.apri([V1, IMP]);
  await apriVoce(p.cornice, 'Colora');
  await p.cornice.select('.pannello select', 'classe');
  await pausa(900);
  assert.match(await p.testo('.legenda'), /Muro[\s\S]*12/);
  await p.scatta('09_colora_per_classe');
  await p.cornice.select('.pannello select', 'pset.Pset_WallCommon.FireRating');
  await pausa(500);
  assert.match(await p.testo('.legenda'), /REI 60[\s\S]*Senza valore/);
});

await prova('esplora: filtri, tabella, isola, ricerca salvata, esporta', async (p) => {
  await p.apri([V1, IMP], { modo: 'esplora' });
  const [campo, op] = await p.cornice.$$('.filtro select');
  await campo.select('pset.Pset_WallCommon.IsExternal');
  await p.cornice.type('.filtro input', 'vero');
  await p.cornice.select('.pannello form .azioni select', 'piano');
  await p.premi('Cerca', 'form');
  await p.cornice.waitForFunction(() => document.querySelector('.esito')?.innerText.includes('8 elementi trovati'), { timeout: 10_000 });
  assert.match(await p.testo('.gruppi'), /Piano terra\s+4/);
  await p.premi('Isola', '.esito');
  await pausa(1200);
  await p.scatta('10_esplora');
  assert.equal((await p.stato()).isolati[V1.id].length, 8);
  await p.premi('Salva la ricerca');
  await p.cornice.type('dialog input[type=text]', 'Muri esterni');
  await p.premi('Salva', 'dialog');
  await p.cornice.waitForFunction(() => document.querySelector('.pannello')?.innerText.includes('Muri esterni'));
  assert.deepEqual(S.stato.ricerche.at(-1).dati.filtri, [{ campo: 'pset.Pset_WallCommon.IsExternal', op: '=', valore: 'vero' }]);
  const f = await p.scaricato(() => p.premi('CSV'));
  assert.equal(f.nome, 'ricerca.csv');
  assert.equal(f.testo.split('\r\n').length, 9);
  void op;
});

await prova('verifica IDS: esiti per specifica ed elemento, colori, salvataggio', async (p) => {
  await p.apri([V1], { modo: 'verifica' });
  assert.equal(await p.cornice.$eval('.sinistra', (e) => e.hidden), true, 'in verifica si parte senza pannelli');
  await apriVoce(p.cornice, 'Verifica');
  await (await p.cornice.$('input[type=file]')).uploadFile(path.join(qui, 'requisiti.ids'));
  const r = await p.attendi('ids', 60_000);
  assert.deepEqual(r.riepilogo.specifiche.map((s) => s.esito), ['non_superata', 'superata', 'non_superata', 'non_eseguita']);
  assert.equal(r.esiti.length, 1);
  assert.equal(r.esiti[0].nome, 'Tramezzo A P1');
  await pausa(900);
  await p.scatta('11_ids');
  await p.premi('Salva gli esiti');
  await pausa(500);
  assert.equal(S.stato.verifiche.at(-1).tipo, 'ids');
  assert.match(S.stato.verifiche.at(-1).esiti[0].chiave, /^[A-Za-z0-9_$:.-]{1,191}$/);
});

await prova('IDS dall\'archivio: esecuzione qui, ciò che il browser non sa controllare, esecuzione sul server', async (p) => {
  await p.apri([V1], { modo: 'verifica' });
  await apriVoce(p.cornice, 'Verifica');
  for (const [id, esiti] of [['ids-1', ['non_superata', 'superata', 'non_superata', 'non_eseguita']], ['ids-2', null]]) {
    await p.premi('Dall\'archivio');
    await (await p.cornice.waitForSelector(`[data-ids="${id}"]`)).click();
    const r = await p.attendi('ids', 60_000);
    if (esiti) assert.deepEqual(r.riepilogo.specifiche.map((s) => s.esito), esiti);
    else {
      const ferme = r.riepilogo.specifiche.filter((s) => s.esito === 'non_eseguita');
      assert.equal(ferme.length, r.riepilogo.non_eseguite);
      for (const n of ['Classificazione assente', 'Facoltativa ma sbagliata', 'Riempie un muro', 'Condizione su un attributo']) {
        assert.match(ferme.find((s) => s.nome === n)?.nota ?? '', /eseguila sul server/, n);
      }
    }
  }
  await pausa(500);
  await p.scatta('11_ids_archivio');
  await p.premi('Esegui sul server');
  assert.deepEqual((await p.attendi('verifica_avviata')).verifiche, ['v-ids']);
  assert.deepEqual([S.stato.idsSulServer.ids, S.stato.idsSulServer.versioni], [['ids-2'], [V1.id]]);
});

await prova('interferenze: zoom sulla coppia con due colori', async (p) => {
  await p.apri([V1, IMP], { modo: 'verifica' });
  await apriVoce(p.cornice, 'Verifica');
  await p.premi('Interferenze');
  await p.premi('Impianti contro edificio', '.elenco').catch(async () => (await p.cornice.waitForSelector('.voce')).click());
  await p.cornice.waitForSelector('.riga-esito');
  await p.premi('Successiva');
  await pausa(1600);
  await p.scatta('12_interferenza');
  const t = await p.testo('.sinistra');
  assert.match(t, /si compenetrano di 100 mm/);
  assert.match(t, /2 contatti complessi esaminati a campione: controllali a mano/);
  assert.match(await p.testo('.primo-piano'), /Muro est PT[\s\S]*Tubo dorsale PT[\s\S]*Torna alla vista normale/);
  const { immagine, bcf } = await p.immagine();
  assert.deepEqual(bcf.components.coloring.map((c) => c.color), ['E5484D', '257DE0']);
  assert.ok(immagine.length > 10_000);
});

await prova('interferenze raggruppate: il gruppo filtra l’elenco e si evidenzia con due colori', async (p) => {
  await p.apri([V1, IMP], { modo: 'verifica' });
  await apriVoce(p.cornice, 'Verifica');
  await p.premi('Interferenze');
  await (await p.cornice.waitForSelector('.voce')).click();
  await p.cornice.waitForSelector('.gruppi-esiti select');
  const tutti = S.stato.verifiche[0].esiti.length;
  await p.cornice.select('.gruppi-esiti select', 'elemento');
  await p.cornice.waitForSelector('.lista-gruppi .riga-esito');
  assert.ok(S.stato.richieste.includes('GET /api/v1/bim/verifiche/clash-1/gruppi'));
  await (await p.cornice.$('.lista-gruppi .riga-esito')).click();
  await pausa(1600);
  await p.scatta('12b_gruppo');
  const [, n] = /(\d+) di (\d+) interferenz/.exec(await p.testo('.sinistra')) ?? [];
  assert.ok(Number(n) > 1 && Number(n) < tutti, `${n} di ${tutti}`);
  assert.match(await p.testo('.primo-piano'), /Torna alla vista normale/);
  const { bcf } = await p.immagine();
  assert.equal(bcf.components.coloring.length, 2);
  assert.equal(Math.min(...bcf.components.coloring.map((c) => c.components.length)), 1, 'l’elemento in comune ha il suo colore');
  await p.cornice.select('.gruppi-esiti select', '');
  await pausa(300);
  assert.match(await p.testo('.sinistra'), new RegExp(`${tutti} interferenze`));
  // dall'app: un gruppo con i due colori
  const g = S.stato.verifiche[0].esiti;
  const v = (x) => ({ versione: [V1.id, IMP.id][x.modello], guid: x.guid });
  await p.manda({ tipo: 'evidenzia', elementi: g.flatMap((e) => [v(e.a), v(e.b)]), gruppi: [g.map((e) => v(e.a)), g.map((e) => v(e.b))], zoom: true });
  await pausa(1200);
  assert.equal((await p.immagine()).bcf.components.coloring.length, 2);
});

/** Quanto occupano i box IFC nell'inquadratura: 1 = toccano il bordo. */
function occupano(camera, box) {
  const v = (o) => [o.x, o.y, o.z];
  const [o, d, u] = [v(camera.camera_view_point), v(camera.camera_direction), v(camera.camera_up_vector)];
  const per = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const r = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]];
  const t = Math.tan((camera.field_of_view * Math.PI) / 360);
  let massimo = 0;
  for (const b of box) for (let i = 0; i < 8; i++) {
    const w = [b[i & 1 ? 3 : 0], b[i & 2 ? 4 : 1], b[i & 4 ? 5 : 2]].map((x, k) => x - o[k]);
    const z = per(w, d);
    if (z <= 0) return Infinity;
    massimo = Math.max(massimo, Math.abs(per(w, r)) / z / t / camera.aspect_ratio, Math.abs(per(w, u)) / z / t);
  }
  return massimo;
}

await prova('evidenzia una coppia dall\'app: solo loro, due colori, anche con la classe spenta (940 px)', async (p) => {
  await p.apri([V1, IMP], { modo: 'verifica' });
  await apriVoce(p.cornice, 'Classi');
  await p.casella('Muro');
  await p.premi('Chiudi Elementi');
  await pausa(600);
  const el = (v, nome) => S.indice(v.id).elementi.find((x) => x.nome === nome);
  const [muro, tubo] = [el(V1, 'Tramezzo B P1'), el(IMP, 'Tubo P1-1')];
  await p.dimentica('selezione');
  await p.manda({ tipo: 'evidenzia', elementi: [{ versione: V1.id, guid: muro.guid }, { versione: IMP.id, guid: tubo.guid }], zoom: true });
  await pausa(2000);
  await p.scatta('24_coppia_dall_app_940');
  assert.equal(await p.cornice.$eval('.destra', (e) => e.hidden), true, 'le proprietà non si aprono da sole');
  assert.equal((await p.attendi('selezione')).elementi.length, 2);
  const { bcf, immagine } = await p.immagine();
  const quota = occupano(bcf.perspective_camera, [muro.box, tubo.box]);
  assert.ok(quota > 0.6 && quota < 1, `i due elementi occupano ${quota} dell'inquadratura`);
  assert.deepEqual(bcf.components.coloring.map((c) => c.color), ['E5484D', '257DE0']);
  assert.ok(!bcf.components.visibility.exceptions.some((x) => x.ifc_guid === muro.guid), 'il muro si vede anche con la classe spenta');
  assert.equal(bcf.components.selection.length, 2);
  // rosso e blu davvero nel disegno
  const tinte = await p.pagina.evaluate(async (u) => {
    const i = new Image();
    i.src = u;
    await i.decode();
    const c = new OffscreenCanvas(i.width, i.height);
    const g = c.getContext('2d');
    g.drawImage(i, 0, 0);
    const d = g.getImageData(0, 0, i.width, i.height).data;
    let rossi = 0, blu = 0;
    for (let k = 0; k < d.length; k += 4) {
      if (d[k] > d[k + 1] + 40 && d[k] > d[k + 2] + 40) rossi++;
      if (d[k + 2] > d[k] + 60 && d[k + 2] > d[k + 1] + 30) blu++;
    }
    return { rossi: rossi / (d.length / 4), blu: blu / (d.length / 4) };
  }, immagine);
  assert.ok(tinte.rossi > 0.02 && tinte.blu > 0.002, JSON.stringify(tinte));
  await p.premi('Torna alla vista normale');
  await pausa(1200);
  const dopo = await p.immagine();
  assert.equal(dopo.bcf.components.coloring.length, 0);
  assert.ok(dopo.bcf.components.visibility.exceptions.some((x) => x.ifc_guid === muro.guid), 'la classe era spenta e lo resta');
  assert.equal(await p.cornice.$('.primo-piano'), null);
}, { larga: 940, alta: 610 });

await prova('spazio al modello: un pannello per volta sotto 1100 px, mai meno di metà', async (p) => {
  const misura = async () => {
    const m = await p.cornice.evaluate(() => ({ palco: document.querySelector('.palco').clientWidth, tutto: innerWidth,
      aperti: ['.sinistra', '.destra'].filter((s) => !document.querySelector(s).hidden) }));
    assert.ok(m.palco >= m.tutto / 2 - 1, JSON.stringify(m));
    return m.aperti.join();
  };
  await p.apri([V1, IMP]);
  assert.equal(await misura(), '.sinistra');
  const c = await p.centro();
  await p.pagina.mouse.click(c.x, c.y);
  await pausa(900);
  assert.equal(await misura(), '.sinistra', 'un clic sul modello non toglie il pannello aperto');
  await p.premi('Proprietà', '.selezione');
  assert.equal(await misura(), '.destra');
  await p.scatta('25_proprieta_940');
  await apriVoce(p.cornice, 'esplora');
  assert.equal(await misura(), '.sinistra');
  await p.pagina.setViewport({ width: 1200, height: 800 });
  await pausa(400);
  await misura();
  await p.pagina.setViewport({ width: 1500, height: 800 });
  await apriVoce(p.cornice, 'classi');
  await p.premi('Proprietà', '.selezione');
  assert.equal(await misura(), '.sinistra,.destra');
  await p.pagina.setViewport({ width: 1000, height: 800 });
  await pausa(500);
  assert.equal(await misura(), '.sinistra');
}, { larga: 940, alta: 610 });

await prova('confronto fra versioni a colori', async (p) => {
  await p.apri([V1, V2], { modo: 'verifica', verifica: 'confronto-1' });
  await p.cornice.waitForSelector('.legenda');
  await pausa(1500);
  const t = await p.testo('.legenda');
  assert.match(t, /Aggiunti\s+1/);
  assert.match(t, /Tolti\s+1/);
  assert.match(t, /Modificati\s+2/);
  await p.scatta('13_confronto');
});

await prova('pianta, quota, DXF, PDF e PNG', async (p) => {
  await p.apri([V1, IMP], { modo: 'tavole' });
  await p.premi('Vedi nel 3D');
  await pausa(2000);
  await p.scatta('14_pianta_3d');
  await p.premi('Esci dalla pianta');
  await pausa(800);
  await p.premi('Genera la tavola');
  await p.cornice.waitForFunction(() => /linee\./.test(document.querySelector('.pannello').innerText), { timeout: 90_000 });
  await pausa(500);
  await p.premi('Quota');
  const r = await p.cornice.$eval('.foglio canvas', (e) => { const b = e.getBoundingClientRect(); return { x: b.x, y: b.y, l: b.width, a: b.height }; });
  for (const [x, y] of [[0.3, 0.62], [0.68, 0.62], [0.5, 0.72]]) {
    await p.pagina.mouse.move(r.x + r.l * x, r.y + r.a * y, { steps: 2 });
    await p.pagina.mouse.click(r.x + r.l * x, r.y + r.a * y);
    await pausa(200);
  }
  await p.scatta('15_tavola');
  const dxf = await p.scaricato(() => p.premi('DXF'));
  assert.match(dxf.testo, /AURA_SEZIONE[\s\S]*AURA_PROIEZIONE[\s\S]*ENTITIES[\s\S]*LINE[\s\S]*EOF/);
  // i muri esterni vanno da 0 a 12 e da 0 a 8 metri, come nell'IFC
  const coppie = dxf.testo.slice(dxf.testo.indexOf('ENTITIES')).split('\n');
  const valori = (codice) => coppie.flatMap((x, i) => (i % 2 === coppie.indexOf('0') % 2 && x === codice ? [Number(coppie[i + 1])] : []));
  const x = valori('10');
  assert.ok(Math.abs(Math.min(...x)) < 0.01 && Math.abs(Math.max(...x) - 12) < 0.01, `x da ${Math.min(...x)} a ${Math.max(...x)}`);
  assert.ok(Math.abs(Math.max(...valori('20')) - 8) < 0.01, 'y fino a 8');
  if (foto) fs.writeFileSync(path.join(foto, 'pianta.dxf'), dxf.testo, 'latin1');
  const pdf = await p.scaricato(() => p.premi('PDF'));
  assert.match(pdf.testo, /^%PDF-1\.4/);
  if (foto) fs.writeFileSync(path.join(foto, 'pianta.pdf'), pdf.testo, 'latin1');
  const png = await p.scaricato(() => p.premi('PNG'));
  assert.equal(png.testo.slice(1, 4), 'PNG');
  if (foto) fs.writeFileSync(path.join(foto, 'tavola.png'), png.testo, 'latin1');
});

await prova('struttura spaziale e piani', async (p) => {
  await p.apri([V1]);
  await apriVoce(p.cornice, 'Struttura');
  const t = await p.testo('[role=tree]');
  assert.match(t, /Edificio di prova[\s\S]*Piano primo[\s\S]*Piano terra/);
  await (await p.cornice.waitForFunction(() => [...document.querySelectorAll('[role=treeitem]')].find((r) => r.innerText.includes('Piano terra')))).click();
  await p.premi('Isola', '.sinistra');
  await pausa(1300);
  await p.scatta('16_piano_isolato');
  const n = (await p.stato()).isolati[V1.id].length;
  assert.equal(n, S.indice(V1.id).elementi.filter((e) => e.box && e.piano === S.indice(V1.id).piani[0].id && e.classe !== 'IfcOpeningElement').length);
});

await prova('prima persona', async (p) => {
  await p.apri([V1]);
  await p.premi('Cammina nel modello (W A S D)');
  await pausa(500);
  const prima = (await p.stato()).camera.posizione;
  await p.pagina.keyboard.down('KeyW');
  await pausa(700);
  await p.pagina.keyboard.up('KeyW');
  await pausa(300);
  const dopo = (await p.stato()).camera.posizione;
  assert.ok(Math.hypot(...prima.map((x, i) => x - dopo[i])) > 0.3, JSON.stringify([prima, dopo]));
});

await prova('permesso «mostra»: nessuna scrittura', async (p) => {
  await p.apri([V1], { permesso: 'mostra', tema: 'scuro' });
  await apriVoce(p.cornice, 'Viste');
  await pausa(600);
  assert.ok(!(await p.testo('.sinistra')).includes('Salva la vista'));
  assert.equal(await p.cornice.$('.sinistra button[aria-label^="Elimina"]'), null);
  await apriVoce(p.cornice, 'Esplora');
  await pausa(600);
  assert.ok(!(await p.testo('.sinistra')).includes('Salva la ricerca'));
  await apriVoce(p.cornice, 'Verifica');
  await (await p.cornice.$('input[type=file]')).uploadFile(path.join(qui, 'requisiti.ids'));
  await p.attendi('ids', 60_000);
  assert.ok(!(await p.testo('.sinistra')).includes('Salva gli esiti'));
  await p.scatta('17_scuro_consultazione');
});

await prova('messaggi di altri mittenti ignorati, modello mancante segnalato', async (p) => {
  // un messaggio dalla finestra stessa ha la stessa origine ma non viene dall'ospite
  await p.cornice.evaluate((v) => window.postMessage({ tipo: 'apri', versioni: [v] }, location.origin), V1);
  await pausa(800);
  assert.equal(await p.pagina.evaluate(() => window.messaggi.some((m) => m.tipo === 'caricato')), false);
  await p.manda({ tipo: 'apri', versioni: [{ id: 'non-esiste', titolo: 'Sparito' }], permesso: 'mostra', tema: 'chiaro' });
  const e = await p.attendi('errore');
  assert.match(e.messaggio, /Sparito: Versione non trovata/);
  p.errori.splice(0, p.errori.length, ...p.errori.filter((x) => !/404/.test(x)));
});

await prova('riapre altri modelli senza lasciare quelli vecchi', async (p) => {
  await p.apri([V1, IMP]);
  for (let i = 0; i < 3; i++) {
    await p.apri([V2]);
    await p.apri([V1, IMP]);
  }
  // due richieste ravvicinate: vale l'ultima
  await p.manda({ tipo: 'apri', versioni: [V1, IMP, V2] });
  await p.manda({ tipo: 'apri', versioni: [IMP] });
  await p.dimentica('caricato');
  await pausa(3000);
  assert.deepEqual((await p.stato()).versioni, [IMP.id]);
});

await prova('interferenze: si avviano dal pannello e gli esiti si aprono da soli', async (p) => {
  await p.apri([V1, IMP], { modo: 'verifica', sede_id: 7 });
  await p.premi('Verifica');
  await p.premi('Interferenze');
  await p.scatta('24_interferenze_nuova');
  await p.premi('Cerca le interferenze');
  const avviata = await p.attendi('verifica');
  await p.cornice.waitForFunction(() => /\d+ interferenz/.test(document.querySelector('.azioni strong')?.innerText ?? ''), { timeout: 30_000 });
  const v = S.stato.verifiche.find((x) => x.id === avviata.id);
  assert.deepEqual(v.versioni, [V1.id, IMP.id]);
  assert.deepEqual(v.parametri, { tipo: 'rigido', tolleranza_mm: 10, escludi_stesso_elemento: true,
    gruppi: { a: { modelli: [0], filtro: { classi: [] } }, b: { modelli: [1], filtro: { classi: [] } } } });
  await p.scatta('25_interferenze_esiti');
  // con «Mostra» si guarda e basta
  await p.apri([V1, IMP], { modo: 'verifica', permesso: 'mostra' });
  await p.premi('Verifica');
  await p.premi('Interferenze');
  await p.premi('Tutte le verifiche');
  await p.cornice.waitForFunction(() => document.querySelector('.elenco'));
  assert.equal(await p.cornice.evaluate(() => [...document.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Cerca le interferenze')), false);
});

await prova('pieno schermo: finestra a parte con il nome della sede, che va avanti da sola', async (p) => {
  await p.apri([V1, IMP], { sede_id: 7, sede_nome: '1ABC – Edificio di prova' });
  await p.casella('Solaio');
  await pausa(600);
  const nuova = browser.waitForTarget((t) => t.type() === 'page' && t.url().includes('finestra=1'), { timeout: 20_000 }).then((t) => t.page());
  await p.premi('Apri a pieno schermo in una finestra a parte');
  const w = await nuova;
  const errori = [];
  w.on('pageerror', (e) => errori.push(e.message));
  await w.setViewport({ width: 1500, height: 850 });
  const pronta = () => w.waitForFunction(() => document.querySelector('.carico')?.hidden && document.querySelector('.tela canvas'), { timeout: 60_000 });
  await pronta();
  await pausa(2500);
  assert.equal(await w.title(), '1ABC – Edificio di prova');
  const pannelli = await w.evaluate(() => [...document.querySelectorAll('.pannello')].map((e) => !e.hidden));
  assert.deepEqual(pannelli, [true, true], 'le due tabelle laterali');
  const solaio = await w.evaluate(() => [...document.querySelectorAll('[role=treeitem]')].find((r) => r.getAttribute('aria-label')?.startsWith('Solaio'))?.getAttribute('aria-checked'));
  assert.equal(solaio, 'false', 'la vista di prima passa nella finestra');
  if (foto) await w.screenshot({ path: path.join(foto, '26_finestra.png') });
  // la pagina di partenza cambia: la finestra resta e si ricarica da sola
  await p.pagina.goto('about:blank');
  await w.reload();
  await pronta();
  await pausa(3500);
  assert.equal(await w.title(), '1ABC – Edificio di prova');
  assert.deepEqual(errori, []);
  await w.close();
});

const contesto = {
  interruttore: (p, testo) => p.cornice.evaluate((t) => [...document.querySelectorAll('.interruttore')].find((x) => x.innerText.startsWith(t)).querySelector('input').click(), testo),
  /** aspetta che il pannello dica quanti edifici si vedono e quanti stanno al posto del modello */
  conta: (p, visti, sotto) => p.cornice.waitForFunction((a, b) => {
    const t = document.querySelector('.pannello.sinistra').innerText;
    return t.includes(`${a} edific`) && t.includes(`al posto del modello (${b})`);
  }, { timeout: 30_000 }, visti, sotto),
  scrivi: (p, campo, valore) => p.cornice.evaluate((c, v) => {
    const i = [...document.querySelectorAll('.campo')].find((x) => x.innerText.startsWith(c)).querySelector('input');
    i.value = v;
    i.dispatchEvent(new Event('input'));
  }, campo, valore),
};
await prova('contesto: edifici e terreno attorno alla sede, posizione corretta a mano e salvata, vista', async (p) => {
  await p.apri([V1]);
  await apriVoce(p.cornice, 'Contesto');
  await contesto.interruttore(p, 'Mostra i dintorni');
  await contesto.conta(p, 3, 1);
  await p.cornice.waitForFunction(() => document.querySelector('.fonti-contesto').innerText.includes('RGB 2023') && document.querySelector('.fonti-contesto').innerText.includes('Edifici di prova'));
  await p.premi('Inquadra i dintorni');
  await pausa(1500);
  await p.scatta('24_contesto');
  // spostato a est e poi a nord il modello prende il posto di altri edifici; in mezzo non copre niente
  for (const [campo, valore, sotto] of [['Est', '66', 1], ['Est', '30', 0], ['Est', '-66', 0], ['Est', '0', 1], ['Nord', '45', 1], ['Nord', '-25', 0]]) {
    await contesto.scrivi(p, campo, valore);
    await p.cornice.waitForFunction(() => !document.querySelector('.pannello.sinistra .pieno').disabled);
    await contesto.interruttore(p, 'Mostra anche');
    await contesto.conta(p, 4, sotto);
    if (valore === '66') await p.scatta('25_contesto_est');
    await contesto.interruttore(p, 'Mostra anche');
    await contesto.conta(p, 4 - sotto, sotto);
  }
  await p.premi('Annulla');
  await contesto.conta(p, 3, 1);
  await contesto.scrivi(p, 'Nord', '45');
  await contesto.scrivi(p, 'Rotazione', '90');
  await p.premi('Salva per tutti');
  await p.cornice.waitForFunction(() => document.querySelector('.pannello.sinistra').innerText.includes('corretta a mano'));
  assert.equal(S.stato.posizione.rotazione, 90);
  assert.ok(Math.abs((S.stato.posizione.lat - S.stato.sede.lat) * 110574 - 45) < 0.01, 'il centro del modello è 45 m a nord');
  await contesto.conta(p, 3, 1);
  // la vista salvata si porta dietro il contesto
  await p.manda({ tipo: 'stato?' });
  const { dati } = await p.attendi('stato');
  assert.deepEqual(dati.contesto, { acceso: true, sfondo: 'ortofoto', finestre: true, sovrapposti: false });
  await contesto.interruttore(p, 'Mostra i dintorni');
  assert.equal(await p.cornice.$eval('.fonti-contesto', (e) => e.hidden), true);
  await p.manda({ tipo: 'vista', dati });
  await contesto.conta(p, 3, 1);
  const valori = await p.cornice.$$eval('.griglia-due input', (l) => l.map((x) => x.valueAsNumber));
  assert.deepEqual(valori, [90, 0, 0, 45], 'la posizione salvata torna uguale');
  await p.premi('Torna alla posizione automatica');
  await p.premi('Togli', 'dialog');
  await p.cornice.waitForFunction(() => document.querySelector('.pannello.sinistra').innerText.includes('non ha coordinate utilizzabili'));
  assert.equal(S.stato.posizione, null);
});

await prova('contesto: sede senza coordinate, e solo «Mostra» senza caselle', async (p) => {
  const { sede } = S.stato;
  S.stato.sede = null;
  await p.apri([V1], { permesso: 'mostra' });
  await apriVoce(p.cornice, 'Contesto');
  await contesto.interruttore(p, 'Mostra i dintorni');
  await p.cornice.waitForFunction(() => document.querySelector('.errore-riga')?.innerText.includes('non ha le coordinate'));
  S.stato.sede = sede;
  await contesto.interruttore(p, 'Mostra i dintorni');
  await contesto.conta(p, 3, 1);
  assert.equal(await p.cornice.$('.griglia-due'), null);
});

await prova('telefono, 400 px', async (p) => {
  await p.apri([V1, IMP]);
  await p.scatta('18_400px_modello');
  await apriVoce(p.cornice, 'Classi');
  await pausa(900);
  await p.scatta('19_400px_classi');
  const [tela, palco] = await p.cornice.evaluate(() => ['.tela canvas', '.palco'].map((s) => document.querySelector(s).clientHeight));
  assert.ok(Math.abs(tela - palco) <= 1 && palco < 400, `il disegno segue lo spazio che resta: ${tela} e ${palco}`);
  const fuori = await p.cornice.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.equal(fuori, 0);
  await apriVoce(p.cornice, 'Esplora');
  await p.cornice.type('.filtro input', 'IfcWall');
  await p.premi('Cerca', 'form');
  await p.cornice.waitForFunction(() => document.querySelector('.esito')?.innerText.includes('trovati'));
  await pausa(500);
  await p.scatta('20_400px_esplora');
}, { larga: 400, alta: 780 });

if (GRANDE) {
  await prova('modello vero: caricamento, classi, sezione, tavola', async (p) => {
    const t = Date.now();
    await p.apri([GRANDE]);
    console.log(`     ${GRANDE.titolo}: ${S.indice(GRANDE.id).elementi.length} elementi in ${Date.now() - t} ms`);
    await p.casella('Solaio');
    await pausa(1500);
    await p.scatta('21_modello_vero_senza_solai');
    await apriVoce(p.cornice, 'Sezioni');
    await p.premi('Verticale X');
    await pausa(2500);
    await p.scatta('22_modello_vero_sezione');
    await apriVoce(p.cornice, 'Piante e DXF');
    const g = Date.now();
    await p.premi('Genera la tavola');
    await p.cornice.waitForFunction(() => /linee\.|non generata/.test(document.body.innerText), { timeout: 240_000 });
    console.log(`     tavola in ${Date.now() - g} ms`);
    await pausa(800);
    await p.scatta('23_modello_vero_tavola');
  });
}

await browser.close();
S.server.close();
console.log(`${riuscite} prove riuscite, ${fallite.length} non riuscite${fallite.length ? `: ${fallite.join('; ')}` : ''}`);
process.exit(fallite.length ? 1 : 0);
