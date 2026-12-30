// Prove di lenti e guide in un browser vero, come prova.mjs:
//
//   npm run build && node tests/web/prova_lenti.mjs [cartella degli screenshot] [grande.ifc]
//
// Con un IFC grande (tests/web/genera_grande.mjs) misura anche i tempi. SOLO=<espressione> sceglie le prove.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { apriBrowser, apriPagina, apriVoce, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const qui = path.dirname(fileURLToPath(import.meta.url));
const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
if (foto) fs.mkdirSync(foto, { recursive: true });
const S = await avvia(0, process.argv.slice(3).map((f) => path.resolve(f)));
const [V1, , IMP, , GRANDE] = S.versioni;
const browser = await apriBrowser();
const solo = process.env.SOLO ? new RegExp(process.env.SOLO) : null;
let riuscite = 0;
const fallite = [];

async function prova(nome, f, opzioni) {
  if (solo && !solo.test(nome)) return;
  Object.assign(S.stato, { viste: [], lenti: [] });
  const p = await apriPagina(browser, S.porta, opzioni);
  Object.assign(p, attrezzi(p));
  try {
    await f(p);
    assert.deepEqual(p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED/.test(e)), [], 'errori in console');
    assert.deepEqual(p.esterne, [], 'richieste a siti esterni');
    riuscite++;
    console.log(`ok   ${nome}`);
  } catch (e) {
    fallite.push(nome);
    console.log(`NO   ${nome}\n${e.stack}\n${p.errori.join('\n')}`);
    await p.pagina.screenshot({ path: path.join(foto ?? '/tmp', `errore_lenti_${fallite.length}.png`) }).catch(() => {});
  }
  await p.pagina.close();
}
function attrezzi(p) {
  const { pagina, cornice } = p;
  const chiedi = async (domanda, risposta) => {
    await p.dimentica(risposta);
    await p.manda({ tipo: domanda });
    return p.attendi(risposta);
  };
  const aspetta = (f, ...a) => cornice.waitForFunction(f, { timeout: 30_000, polling: 100 }, ...a);
  return {
    aspetta,
    scatta: async (nome) => { if (foto) await pagina.screenshot({ path: path.join(foto, `${nome}.png`) }); },
    apri: async (versioni, altro = {}) => {
      await p.manda({ tipo: 'apri', versioni, permesso: 'usa', tema: 'chiaro', ...altro });
      await p.attendi('caricato', 300_000);
      await pausa(1200);
    },
    stato: async () => (await chiedi('stato?', 'stato')).dati,
    viewpoint: () => chiedi('viewpoint?', 'viewpoint'),
    testo: (sel) => cornice.$eval(sel, (e) => e.innerText),
    premi: async (testo, dove = 'body') => {
      const x = await aspetta((t, d) => {
        const l = [...document.querySelectorAll(`${d} button`)].filter((b) => b.offsetParent && !b.disabled);
        return l.find((b) => b.innerText.trim() === t) ?? l.find((b) => b.getAttribute('aria-label') === t);
      }, testo, dove);
      await x.click();
    },
    guida: async (nome) => (await aspetta((n) => [...document.querySelectorAll(`[data-guida="${n}"]`)].find((e) => e.offsetParent && !e.disabled), nome)).asElement(),
    pronta: async (idl) => {
      await (await aspetta((i) => document.querySelector(`[data-lente="${i}"]:not(:disabled)`), idl)).click();
      await aspetta(() => document.querySelector('.pillola-lente'));
      await pausa(700);
    },
    /** nome della regola → conteggio */
    legenda: () => cornice.$$eval('.regola', (l) => Object.fromEntries(l.map((r) => [r.querySelector('.legenda-nome').innerText, r.querySelector('.conta').innerText]))),
    diversi: (a, b) => pagina.evaluate(async (x, y) => {
      const leggi = async (u) => {
        const i = new Image();
        i.src = u;
        await i.decode();
        const g = new OffscreenCanvas(i.width, i.height).getContext('2d');
        g.drawImage(i, 0, 0);
        return g.getImageData(0, 0, i.width, i.height).data;
      };
      const [m, n] = [await leggi(x), await leggi(y)];
      let d = 0;
      for (let i = 0; i < m.length; i += 4) if (Math.abs(m[i] - n[i]) + Math.abs(m[i + 1] - n[i + 1]) + Math.abs(m[i + 2] - n[i + 2]) > 24) d++;
      return m.length === n.length ? d / (m.length / 4) : 1;
    }, a, b),
    centro: () => cornice.$eval('.tela', (e) => { const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, l: r.width, a: r.height }; }),
  };
}
const conGeometria = (v) => S.indice(v.id).elementi.filter((e) => e.box && !['IfcOpeningElement'].includes(e.classe));

await prova('lenti pronte: piano, disciplina, dati mancanti, verifiche, fase', async (p) => {
  await p.apri([V1, IMP]);
  const prima = (await p.viewpoint()).immagine;
  await apriVoce(p.cornice, 'Lenti');
  assert.match(await p.testo('[data-lente="pronta:fase"]'), /nessun elemento ha la proprietà Status/);
  await p.pronta('pronta:piano');
  const l = await p.legenda();
  assert.deepEqual(Object.keys(l), ['Piano terra', 'Piano primo']);
  assert.ok(Number(l['Piano terra']) > 10 && Number(l['Piano primo']) > 10, JSON.stringify(l));
  assert.match(await p.testo('.pillola-lente'), /Per piano/);
  await p.scatta('30_lente_per_piano');
  const colorata = (await p.viewpoint()).immagine;
  assert.ok(await p.diversi(prima, colorata) > 0.1);
  // gli altri nascosti: spenta la regola del piano primo restano solo gli elementi del terra
  await (await p.guida('lenti-altri')).select('nascosti');
  await (await p.cornice.$$('.regola input[role=switch]'))[1].click();
  await pausa(1000);
  assert.match(await p.testo('.pillola-lente'), /altri nascosti/);
  await p.scatta('31_lente_altri_nascosti');
  await apriVoce(p.cornice, 'Classi');
  const [, visti] = /^(\d+) elementi/.exec(await p.testo('.conto'));
  assert.ok(Number(visti) > 0 && Number(visti) <= Number(l['Piano terra']), `${visti} visibili`);
  await p.premi('Spegni', '.pillola-lente');
  await pausa(800);
  assert.equal(await p.diversi(prima, (await p.viewpoint()).immagine), 0, 'spenta la lente il modello è quello di prima');

  await apriVoce(p.cornice, 'Lenti');
  await p.premi('Tutte le lenti');
  await p.pronta('pronta:disciplina');
  assert.deepEqual(Object.keys(await p.legenda()).sort(), ['Architettonico', 'Idrico']);
  await p.premi('Tutte le lenti');
  await p.pronta('pronta:mancanti');
  await p.cornice.select('.sinistra label select', 'pset.Pset_WallCommon.FireRating');
  await p.aspetta(() => /FireRating/.test(document.querySelector('.pillola-lente')?.innerText));
  await pausa(500);
  const dati = conGeometria(V1).concat(conGeometria(IMP));
  const senza = dati.filter((e) => !e.pset?.Pset_WallCommon?.FireRating).length;
  const m = await p.legenda();
  assert.equal(Number(m['Con «FireRating»']) + Number(m['Senza «FireRating»']), dati.length);
  assert.equal(Number(m['Senza «FireRating»']), senza);
  await p.scatta('32_dati_mancanti');
  await p.premi('Tutte le lenti');
  await p.pronta('pronta:interferenze');
  assert.match(await p.testo('.sinistra'), /Dalla ricerca di interferenze «Impianti contro edificio»/);
  assert.ok(Number((await p.legenda()).Nuova) > 1);
  await p.scatta('33_lente_interferenze');
  await p.premi('Tutte le lenti');
  await p.pronta('pronta:ids');
  assert.match(await p.testo('.sinistra'), /Non c'è una verifica IDS salvata: controllo non eseguito/);
});

await prova('lente nuova: proposta, modifiche, salvataggio, vista salvata', async (p) => {
  await p.apri([V1, IMP], { sede_id: 7 });
  await apriVoce(p.cornice, 'Lenti');
  await (await p.guida('lenti-nuova')).click();
  await (await p.guida('lenti-proposta')).select('classe');
  await pausa(900);
  const l = await p.legenda();
  assert.equal(l.Muro, '12');
  assert.ok(Object.keys(l).length >= 6);
  await p.scatta('34_lente_proposta');
  // apre la prima regola, cambia nome, la sposta sotto, la duplica, aggiunge un filtro
  const [prima, seconda] = Object.keys(l);
  await p.premi(`Modifica «${prima}»`);
  await p.premi('Sposta dopo');
  assert.deepEqual(Object.keys(await p.legenda()).slice(0, 2), [seconda, prima]);
  assert.equal(await p.cornice.evaluate(() => document.activeElement.getAttribute('aria-label')), 'Sposta dopo', 'la tastiera resta sul comando');
  await p.premi('Aggiungi filtro');
  await pausa(300);
  assert.match(await p.testo('.sinistra'), /manca il valore di un filtro/);
  await p.scatta('35_lente_regola_aperta');
  await p.cornice.type('.regola-corpo [aria-label="Valore del filtro 2"]', 'zzz');
  await pausa(900);
  assert.equal((await p.legenda())[prima], '0');
  await p.premi('Elimina la regola');
  // salva per la sede, condivisa
  await (await p.guida('lenti-salva')).click();
  await p.cornice.$eval('dialog input[type=text]', (e) => { e.value = ''; });
  await p.cornice.type('dialog input[type=text]', 'Classi colorate');
  await p.cornice.select('dialog select', 'sede');
  await (await p.cornice.$('dialog input[role=switch]')).click();
  await p.premi('Salva', 'dialog');
  await p.aspetta(() => document.querySelector('.sinistra h3')?.innerText === 'Classi colorate');
  const salvata = S.stato.lenti.at(-1);
  assert.deepEqual([salvata.titolo, salvata.condivisa, salvata.sede_id, salvata.dati.formato], ['Classi colorate', true, 7, 1]);
  assert.ok(!salvata.dati.regole.some((r) => r.nome === prima));
  await pausa(600);
  // vista con la lente salvata
  await apriVoce(p.cornice, 'Viste');
  await p.premi('Salva la vista di adesso');
  await p.cornice.type('dialog input[type=text]', 'Con lente');
  await p.premi('Salva', 'dialog');
  await pausa(500);
  const vista = S.stato.viste.at(-1).dati;
  assert.equal(vista.lente, salvata.id);
  const com = (await p.viewpoint()).immagine;
  await p.premi('Spegni', '.pillola-lente');
  await p.premi('Retro');
  await pausa(1200);
  await p.manda({ tipo: 'vista', dati: vista });
  await pausa(2500);
  assert.ok(await p.diversi(com, (await p.viewpoint()).immagine) < 0.01);
  assert.equal((await p.stato()).lente, salvata.id);
  // la lente non c'è più: vale la copia nella vista
  S.stato.lenti = [];
  await p.premi('Spegni', '.pillola-lente');
  await p.manda({ tipo: 'vista', dati: vista });
  await pausa(2500);
  assert.ok(await p.diversi(com, (await p.viewpoint()).immagine) < 0.01);
  assert.equal((await p.stato()).lente, null);
  p.errori.splice(0, p.errori.length, ...p.errori.filter((x) => !/404/.test(x)));
  // una vista di prima delle lenti
  const { lente, lente_dati, ...vecchia } = vista;
  void lente, lente_dati;
  await p.manda({ tipo: 'vista', dati: { ...vecchia, colora: 'classe' } });
  await pausa(1500);
  assert.equal(await p.cornice.$('.pillola-lente'), null);
  assert.equal((await p.stato()).colora, 'classe');
});

await prova('segnalazione BCF: chi la apre vede la stessa lente', async (p) => {
  await p.apri([V1, IMP]);
  await apriVoce(p.cornice, 'Lenti');
  await p.pronta('pronta:interferenze');
  await (await p.guida('lenti-altri')).select('trasparenti');
  await p.manda({ tipo: 'evidenzia', elementi: [{ versione: V1.id, guid: S.indice(V1.id).elementi.find((e) => e.nome === 'Porta d\'ingresso').guid }], zoom: false });
  await pausa(900);
  const a = await p.viewpoint();
  assert.equal(a.bcf.lente.titolo, 'Interferenze');
  assert.deepEqual(a.bcf.lente.altri, { colore: null, opacita: 0.12 });
  assert.equal(a.bcf.components.coloring.length, a.bcf.lente.voci.length);
  for (const c of a.bcf.components.coloring) assert.match(c.color, /^[0-9A-F]{6}([0-9A-F]{2})?$/);
  await p.premi('Spegni', '.pillola-lente');
  await p.premi('Annulla la scelta (Esc)');
  await apriVoce(p.cornice, 'Viste');
  await p.premi('Retro');
  await pausa(1500);
  await p.manda({ tipo: 'vista', dati: a.bcf });
  await pausa(2500);
  assert.ok(await p.diversi(a.immagine, (await p.viewpoint()).immagine) < 0.01, 'stessa immagine');
  await apriVoce(p.cornice, 'Colora');
  assert.match(await p.testo('.sinistra'), /lente «Interferenze»[\s\S]*Nuova/);
  // anche con gli altri in grigio e nascosti
  await apriVoce(p.cornice, 'Lenti');
  await p.premi('Tutte le lenti').catch(() => {});
  await p.pronta('pronta:piano');
  for (const [k, quanti] of [['grigio', 2], ['nascosti', 2]]) {
    await (await p.guida('lenti-altri')).select(k);
    await (await p.cornice.$$('.regola input[role=switch]'))[0].evaluate((e) => { if (e.checked) e.click(); });
    await pausa(900);
    const b = await p.viewpoint();
    assert.equal(b.bcf.lente.voci.length, k === 'grigio' ? quanti : 1, k);
    await p.manda({ tipo: 'vista', dati: a.bcf });
    await pausa(1500);
    await p.manda({ tipo: 'vista', dati: b.bcf });
    await pausa(2500);
    assert.ok(await p.diversi(b.immagine, (await p.viewpoint()).immagine) < 0.01, k);
    await p.premi('Accendi la lente');
    await pausa(500);
  }
});

await prova('da «Colora» a una lente; importa ed esporta; sola consultazione', async (p) => {
  await p.apri([V1]);
  await apriVoce(p.cornice, 'Colora');
  await p.cornice.select('.pannello select', 'pset.Pset_WallCommon.FireRating');
  await pausa(400);
  await p.premi('Trasforma in lente');
  await p.aspetta(() => document.querySelector('.pillola-lente'));
  assert.ok('REI 60' in await p.legenda());
  await p.cornice.evaluate(() => {
    const vero = URL.createObjectURL;
    URL.createObjectURL = (b) => { window.scaricato = b; return vero.call(URL, b); };
    HTMLAnchorElement.prototype.click = function () { window.nomeScaricato = this.download; };
  });
  await p.premi('Esporta');
  const { nome, testo } = await p.cornice.evaluate(async () => ({ nome: window.nomeScaricato, testo: await window.scaricato.text() }));
  assert.match(nome, /^lente_.*\.json$/);
  const file = path.join(os.tmpdir(), `lente_prova_${process.pid}.json`);
  fs.writeFileSync(file, testo);
  await p.apri([V1], { permesso: 'mostra' });
  await p.premi('Tutte le lenti');
  await p.premi('Lasciale perdere', 'dialog');
  await (await p.cornice.waitForSelector('.sinistra input[type=file]')).uploadFile(file);
  await p.aspetta(() => document.querySelector('.pillola-lente'));
  assert.ok('REI 60' in await p.legenda());
  const t = await p.testo('.sinistra');
  assert.ok(!/Esporta/.test(t) && !/Salva\b/.test(t) && /non si salva/.test(t), t);
  fs.writeFileSync(file, '{"formato":1,"regole":[{"filtri":[],"colore":"red"}]}');
  await p.premi('Tutte le lenti');
  await p.premi('Lasciale perdere', 'dialog');
  await (await p.cornice.waitForSelector('.sinistra input[type=file]')).uploadFile(file);
  await p.aspetta(() => /Lente non importata: Regola 1: il colore/.test(document.querySelector('.avvisi')?.innerText));
  fs.rmSync(file);
});

// ---- guide -------------------------------------------------------------------------------------------------------
/** Aspetta che la guida sia al passo con questo titolo e controlla che il contorno stia sul comando. */
async function passo(p, titolo, aggancio = null) {
  await p.aspetta((t) => document.querySelector('#guida-titolo')?.innerText === t, titolo).catch(async () => {
    throw new Error(`atteso il passo «${titolo}», la guida dice «${await p.testo('.guida').catch(() => 'niente')}»`);
  });
  await pausa(350);
  const m = await p.cornice.evaluate((n) => {
    const r = (e) => { const x = e.getBoundingClientRect(); return [x.left, x.top, x.right, x.bottom]; };
    const g = document.querySelector('.guida-contorno');
    const b = r(document.querySelector('.guida'));
    const e = n && [...document.querySelectorAll(`[data-guida="${n}"]`)].find((x) => x.getClientRects().length);
    return { contorno: g.hidden ? null : r(g), riquadro: b, comando: e ? r(e) : null, finestra: [innerWidth, innerHeight] };
  }, aggancio);
  assert.ok(m.riquadro[0] >= 0 && m.riquadro[1] >= 0 && m.riquadro[2] <= m.finestra[0] && m.riquadro[3] <= m.finestra[1], `riquadro fuori: ${JSON.stringify(m)}`);
  if (aggancio) {
    assert.ok(m.contorno && m.comando, `${titolo}: nessun contorno`);
    m.contorno.forEach((x, i) => assert.ok(Math.abs(x - m.comando[i]) <= 8 || x <= 3 || x >= m.finestra[i % 2] - 3, `${titolo}: contorno ${m.contorno} comando ${m.comando}`));
    const [a, b] = [m.riquadro, m.comando];
    const grande = (b[2] - b[0]) * (b[3] - b[1]) > m.finestra[0] * m.finestra[1] * 0.3;
    if (!grande && m.finestra[0] >= 760) assert.ok(a[2] <= b[0] || a[0] >= b[2] || a[3] <= b[1] || a[1] >= b[3], `${titolo}: il riquadro copre il comando`);
  }
  return m;
}
const usa = async (p, titolo, aggancio) => {
  if (aggancio.startsWith('voce-')) { // la linguetta, o il gruppo della barra che la contiene
    const voce = aggancio.slice(5);
    const m = await passo(p, titolo);
    assert.ok(m.contorno, `${titolo}: nessun contorno`);
    if (await p.cornice.evaluate((v) => !document.querySelector(`.schede.gruppo [data-voce="${v}"]`) && document.querySelector(`.voce-barra[data-voci~="${v}"]`).dataset.voci.includes(' '), voce)) {
      assert.match(await p.testo('.guida'), /Sta nel gruppo «.+»/, titolo);
    }
    await apriVoce(p.cornice, voce);
    return;
  }
  await passo(p, titolo, aggancio);
  await (await p.guida(aggancio)).click();
};
// l'avanzamento resta nel browser fra una prova e l'altra: si parte comunque da capo
const inizia = async (p, percorso, testo = '^(Inizia|Da capo|Rifalla)$') => {
  // un secondo tocco sulla voce chiuderebbe il pannello
  if (!await p.cornice.evaluate(() => !!document.querySelector('.percorsi')?.offsetParent)) await apriVoce(p.cornice, 'Guide');
  await (await p.aspetta((id, t) => [...document.querySelectorAll(`[data-percorso="${id}"]`)].find((b) => new RegExp(t).test(b.innerText.trim()) && !b.disabled), percorso, testo)).click();
};
const finita = async (p, saltati = null) => {
  await passo(p, 'Guida finita');
  assert.match(await p.testo('#guida-testo'), saltati ?? /Hai fatto tutti i passi/);
  await p.premi('Chiudi', '.guida');
};

await prova('guide: modello, sezioni, misure', async (p) => {
  await p.apri([]);
  await apriVoce(p.cornice, 'Guide');
  assert.match(await p.testo('.sinistra'), /Tagliare con le sezioni[\s\S]*Serve un modello aperto/);
  assert.equal(await p.cornice.$eval('[data-percorso="sezioni"]', (b) => b.disabled), true);
  await inizia(p, 'modello');
  await passo(p, 'Apri un modello');
  assert.equal(await p.cornice.evaluate(() => document.activeElement.className), 'guida', 'la tastiera parte dal riquadro');
  await p.apri([V1, IMP]);
  await passo(p, 'Gira intorno', 'modello');
  const c = await p.centro();
  await pausa(900);
  await passo(p, 'Gira intorno'); // non va avanti da sola
  await p.scatta('40_guida_gira');
  await p.pagina.mouse.move(c.x, c.y);
  await p.pagina.mouse.down();
  await p.pagina.mouse.move(c.x + 160, c.y + 10, { steps: 8 });
  await p.pagina.mouse.up();
  await passo(p, 'Avvicina o allontana');
  await p.pagina.mouse.wheel({ deltaY: -400 });
  await passo(p, 'Scegli un elemento');
  await pausa(900);
  await p.pagina.mouse.click(c.x, c.y);
  await usa(p, 'Inquadra tutto', 'inquadra');
  await usa(p, 'Apri «Viste»', 'voce-viste');
  await passo(p, 'Prova una vista standard', 'viste-standard');
  await p.premi('Dall\'alto');
  await finita(p);

  await inizia(p, 'sezioni');
  await usa(p, 'Apri «Sezioni»', 'voce-sezioni');
  await passo(p, 'Fai un taglio orizzontale', 'sezioni-orizzontale');
  await p.scatta('41_guida_sezioni');
  await (await p.guida('sezioni-orizzontale')).click();
  await passo(p, 'Sposta il taglio', 'sezioni-cursore');
  // da tastiera: «Vai al comando» porta il fuoco sul cursore, le frecce lo muovono
  await p.premi('Vai al comando', '.guida');
  assert.equal(await p.cornice.evaluate(() => document.activeElement.type), 'range');
  for (let i = 0; i < 5; i++) await p.pagina.keyboard.press('ArrowRight');
  await usa(p, 'Togli le sezioni', 'sezioni-togli');
  await finita(p);

  await inizia(p, 'misure');
  await usa(p, 'Apri «Misure»', 'voce-misure');
  await usa(p, 'Scegli «Lunghezza»', 'misure-lunghezza');
  await passo(p, 'Tocca due punti', 'modello');
  const d = await p.centro();
  for (const [x, y] of [[-60, -10], [60, 20]]) {
    await p.pagina.mouse.move(d.x + x, d.y + y, { steps: 4 });
    await pausa(700);
    await p.pagina.mouse.click(d.x + x, d.y + y);
    await pausa(700);
  }
  await usa(p, 'Passa a «Volume»', 'misure-volume');
  await passo(p, 'Tocca un elemento', 'modello');
  await p.pagina.mouse.click(d.x, d.y);
  await usa(p, 'Togli le misure', 'misure-togli');
  await finita(p);
  await apriVoce(p.cornice, 'Guide');
  assert.ok((await p.testo('.percorsi')).match(/fatta/g).length >= 3);
});

await prova('guide: classi e piani, lenti, Esplora', async (p) => {
  await p.apri([V1, IMP]);
  await p.premi('Chiudi Elementi');
  await inizia(p, 'classi');
  await usa(p, 'Apri «Classi»', 'voce-classi');
  await passo(p, 'Spegni una classe', 'classi-lista');
  await (await p.cornice.$$('.casella'))[2].click();
  await passo(p, 'Cerca una classe', 'classi-cerca');
  await p.cornice.type('[data-guida="classi-cerca"]', 'port');
  await usa(p, 'Riaccendi tutto', 'classi-tutte');
  await usa(p, 'Apri «Struttura»', 'voce-struttura');
  await passo(p, 'Scegli un piano', 'struttura-lista');
  await (await p.aspetta(() => [...document.querySelectorAll('[role=treeitem]')].find((r) => r.innerText.includes('Piano terra')))).click();
  await usa(p, 'Isola il piano', 'struttura-isola');
  await usa(p, 'Rimetti tutto in vista', 'mostra-tutto');
  await finita(p);

  await inizia(p, 'lenti');
  await usa(p, 'Apri «Lenti»', 'voce-lenti');
  await passo(p, 'Scegli una lente pronta', 'lenti-pronte');
  await p.cornice.click('[data-lente="pronta:piano"]');
  await passo(p, 'Tocca una regola', 'lenti-legenda');
  await p.scatta('42_guida_lenti');
  await p.cornice.click('.regola-nome');
  await passo(p, 'Decidi per gli altri', 'lenti-altri');
  await (await p.guida('lenti-altri')).select('trasparenti');
  await usa(p, 'Torna all\'elenco', 'lenti-tutte');
  await usa(p, 'Nuova lente', 'lenti-nuova');
  await passo(p, 'Fatti proporre le regole', 'lenti-proposta');
  // si lascia qui e si riprende dallo stesso passo, anche dopo aver ricaricato la pagina
  await p.premi('Lascia la guida: si può riprendere', '.guida');
  assert.equal(await p.cornice.$('.guida'), null);
  await apriVoce(p.cornice, 'Guide');
  assert.match(await p.testo('.percorsi'), /Lasciata al passo 7 di 8/);
  await inizia(p, 'lenti', 'Riprendi');
  await passo(p, 'Fatti proporre le regole');
  assert.match(await p.testo('.guida'), /riaprilo dal pulsante indicato/, 'il pannello giusto è chiuso');
  await apriVoce(p.cornice, 'Lenti');
  await passo(p, 'Fatti proporre le regole', 'lenti-proposta');
  await (await p.guida('lenti-proposta')).select('tipo');
  await usa(p, 'Salva la lente', 'lenti-salva');
  await p.premi('Salva', 'dialog');
  await finita(p);

  await inizia(p, 'esplora');
  await usa(p, 'Apri «Esplora»', 'voce-esplora');
  await passo(p, 'Scrivi un filtro', 'esplora-filtri');
  await p.cornice.type('.filtro input', 'IfcDoor');
  await usa(p, 'Premi «Cerca»', 'esplora-cerca');
  await usa(p, 'Isola gli elementi trovati', 'esplora-isola');
  await usa(p, 'Rimetti tutto in vista', 'mostra-tutto');
  await finita(p);
});

await prova('guide: IDS, interferenze e segnalazione; ciò che non c\'è si salta e si dice', async (p) => {
  await p.apri([V1, IMP]);
  await inizia(p, 'ids');
  await usa(p, 'Apri «Verifica»', 'voce-verifica');
  await passo(p, 'Resta su «IDS»');
  await p.premi('IDS', '.schede');
  await passo(p, 'Scegli un IDS');
  await (await p.cornice.$('input[type=file]')).uploadFile(path.join(qui, 'requisiti.ids'));
  await passo(p, 'Guarda gli esiti');
  await p.scatta('43_guida_ids');
  await p.premi('Avanti', '.guida');
  await passo(p, 'Salva gli esiti');
  await p.premi('Indietro', '.guida');
  await passo(p, 'Guarda gli esiti');
  await p.premi('Avanti', '.guida');
  await passo(p, 'Salva gli esiti');
  await p.premi('Salva gli esiti');
  await finita(p);
  // con la verifica salvata la lente IDS ha di che colorare
  await apriVoce(p.cornice, 'Lenti');
  await p.pronta('pronta:ids');
  assert.equal((await p.legenda())['Non superato'], '1');

  await inizia(p, 'interferenze');
  await usa(p, 'Apri «Verifica»', 'voce-verifica');
  await passo(p, 'Apri «Interferenze»');
  await p.premi('Interferenze', '.schede');
  await passo(p, 'Scegli una ricerca');
  await (await p.cornice.waitForSelector('.sinistra .elenco .voce')).click();
  await passo(p, 'Passa da un\'interferenza all\'altra');
  await p.premi('Successiva');
  await passo(p, 'Fai una segnalazione');
  await p.manda({ tipo: 'viewpoint?' });
  await finita(p);
});

await prova('guide: comandi che mancano e sola consultazione', async (p) => {
  await p.apri([V1], { permesso: 'mostra' });
  await apriVoce(p.cornice, 'Guide');
  assert.match(await p.testo('.percorsi'), /1 passo da saltare: chiedono il permesso «Usa»|1 passo da saltare/);
  await inizia(p, 'ids');
  await usa(p, 'Apri «Verifica»', 'voce-verifica');
  await p.premi('IDS', '.schede');
  await (await p.cornice.$('input[type=file]')).uploadFile(path.join(qui, 'requisiti.ids'));
  await passo(p, 'Guarda gli esiti');
  await p.premi('Avanti', '.guida');
  await finita(p, /1 passo saltato[\s\S]*Salva gli esiti/);
  await inizia(p, 'rilievi');
  await usa(p, 'Apri «Rilievi»', 'voce-nuvole');
  await p.aspetta(() => /Passo «Accendi un rilievo» saltato/.test(document.querySelector('.avvisi')?.innerText));
  await finita(p, /5 passi saltati/);
});

await prova('telefono, 360 px: lente e guida', async (p) => {
  await p.apri([V1, IMP]);
  await inizia(p, 'lenti');
  await usa(p, 'Apri «Lenti»', 'voce-lenti');
  await passo(p, 'Scegli una lente pronta', 'lenti-pronte');
  await p.scatta('44_360px_guida');
  await (await p.cornice.$('[data-lente="pronta:piano"]')).evaluate((e) => e.scrollIntoView({ block: 'center' }));
  await p.pronta('pronta:piano');
  await passo(p, 'Tocca una regola', 'lenti-legenda');
  await p.scatta('45_360px_lente');
  await p.premi('Lascia la guida: si può riprendere', '.guida');
  await p.premi('Duplica e modifica');
  await p.premi('Modifica «Piano terra»');
  await pausa(500);
  await p.scatta('46_360px_regola');
  assert.equal(await p.cornice.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
  assert.ok(await p.cornice.$eval('.sinistra .pannello-corpo', (e) => e.scrollWidth <= e.clientWidth + 1), 'niente scorrimento di lato');
}, { larga: 360, alta: 740 });

if (GRANDE) await prova('modello grande: tempi', async (p) => {
  await p.apri([GRANDE]);
  const n = S.indice(GRANDE.id).elementi.length;
  await apriVoce(p.cornice, 'Lenti');
  // quanto resta bloccata la pagina, e quanto ci mette il disegno a essere a posto
  const misura = async (nome, azione) => {
    await p.cornice.evaluate(() => {
      window.lunghi = [];
      window.oss ??= new PerformanceObserver((l) => window.lunghi.push(...l.getEntries().map((e) => e.duration)));
      window.oss.observe({ entryTypes: ['longtask'] });
    });
    const t = Date.now();
    await azione();
    const v = await p.viewpoint();
    const lunghi = await p.cornice.evaluate(() => window.lunghi);
    console.log(`     ${nome}: ${Date.now() - t} ms, blocco più lungo ${Math.round(Math.max(0, ...lunghi))} ms, viewpoint ${(JSON.stringify(v.bcf).length / 1e6).toFixed(1)} MB`);
  };
  console.log(`     ${n} elementi`);
  await misura('per piano', async () => { await p.cornice.click('[data-lente="pronta:piano"]'); await p.aspetta(() => document.querySelector('.pillola-lente')); });
  await p.scatta('47_grande_per_piano');
  await p.premi('Tutte le lenti');
  await misura('per fase', async () => { await p.cornice.click('[data-lente="pronta:fase"]'); await p.aspetta(() => document.querySelector('.pillola-lente')); });
  await p.scatta('48_grande_per_fase');
  const l = await p.legenda();
  assert.deepEqual([l.Esistente, l.Nuovo, l.Demolito], ['8000', '8000', '8000']);
  await p.premi('Tutte le lenti');
  await (await p.guida('lenti-nuova')).click();
  await misura('24 regole da una proprietà', async () => { await (await p.guida('lenti-proposta')).select('pset.Pset_WallCommon.Zona'); await pausa(300); });
  await misura('altri nascosti', async () => { await (await p.guida('lenti-altri')).select('nascosti'); await pausa(300); });
  await misura('cambia un colore', async () => {
    await p.cornice.$eval('input.colore', (e) => { e.value = '#123456'; e.dispatchEvent(new Event('input')); });
    await pausa(300);
  });
});

await browser.close();
S.server.close();
console.log(`${riuscite} prove riuscite, ${fallite.length} non riuscite${fallite.length ? `: ${fallite.join('; ')}` : ''}`);
process.exit(fallite.length ? 1 : 0);
