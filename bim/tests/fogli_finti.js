// Fogli e disegni finti per le prove delle tavole, e il modulo dei fogli impacchettato per Node.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const qui = path.dirname(fileURLToPath(import.meta.url));
let modulo;
export async function carica() {
  if (modulo) return modulo;
  const { build } = await import('vite');
  const uscita = fs.mkdtempSync(path.join(os.tmpdir(), 'aura_fogli_'));
  await build({ configFile: false, logLevel: 'error', root: path.join(qui, 'web'), build: {
    outDir: uscita, emptyOutDir: true, minify: false, lib: { entry: path.join(qui, 'web/modulo_fogli.ts'), formats: ['es'], fileName: () => 'fogli.mjs' } } });
  modulo = await import(pathToFileURL(path.join(uscita, 'fogli.mjs')).href);
  fs.rmSync(uscita, { recursive: true, force: true });
  return modulo;
}
const car = (n) => new Uint8Array(fs.readFileSync(path.join(qui, `../src/web/caratteri/roboto-${n}.ttf`)));
export const CARATTERI = { normale: car('normale'), grassetto: car('grassetto') };
export const MISURE = { A4: [297, 210], A3: [420, 297], A2: [594, 420], A1: [841, 594], A0: [1189, 841] };

/** Una pianta di [m] × [n] stanze di 5 × 4 metri, muri da 30 cm, con l'angolo in (0, 0). */
export function pianta(m = 4, n = 3, altre = 0) {
  const s = [];
  const rett = (x, y, l, a) => s.push(x, y, x + l, y, x + l, y, x + l, y + a, x + l, y + a, x, y + a, x, y + a, x, y);
  rett(0, 0, m * 5 + 0.3, n * 4 + 0.3);
  for (let i = 0; i < m; i++) for (let j = 0; j < n; j++) rett(i * 5 + 0.3, j * 4 + 0.3, 4.7, 3.7);
  const p = [];
  for (let i = 0; i < m; i++) p.push(i * 5 + 1, 0.15, i * 5 + 2.2, 0.15, i * 5 + 1, 0.2, i * 5 + 2.2, 0.2);
  for (let i = 0; i < altre; i++) {
    const x = (i * 0.37) % (m * 5), y = (i * 0.73) % (n * 4);
    p.push(x, y, x + 0.3, y + 0.2);
  }
  return { sezione: new Float32Array(s), proiezione: new Float32Array(p), nascoste: new Float32Array([1, 1, 4, 3]), riquadro: [0, 0, m * 5 + 0.3, n * 4 + 0.3] };
}
export const PENNE = {
  sezione: { spessore: 0.4, colore: '#000000' }, proiezione: { spessore: 0.13, colore: '#4a525c' },
  nascoste: { spessore: 0.1, colore: '#8c939b', tratteggio: [1, 1] }, quote: { spessore: 0.13, colore: '#1f4e79' },
  testi: { spessore: 0.18, colore: '#000000' }, segni: { spessore: 0.25, colore: '#d03238' }, squadratura: { spessore: 0.5, colore: '#000000' },
};
export const finestra = (altro = {}) => ({
  id: 'f1', soggetto: { tipo: 'pianta', piano: 'Piano terra', quota: 0, taglio: 1.2, profondita: 1.25 }, versioni: ['00000000-0000-4000-8000-000000000001'],
  x: 25, y: 12, larga: 230, alta: 150, scala: 100, ruota: 0, centro: null, titolo: '', mostra_titolo: true, cornice: false, bloccata: false, nascoste: false,
  classi_spente: [], lente: null, quote: [], ...altro,
});
export const foglio = (formato = 'A3', altro = {}) => ({
  formato: 1, carta: { nome: formato, larga: MISURE[formato][0], alta: MISURE[formato][1], margini: { sinistra: 20, destra: 10, alto: 10, basso: 10 } },
  cartiglio: null, campi: {}, finestre: [finestra()], annotazioni: [], penne: PENNE, ...altro,
});
export const VALORI = {
  ente: 'Azienda sanitaria di prova', sede: '1ABC – Edificio di città', oggetto: 'Lavori di riqualificazione dell’ala est: è previsto l’adeguamento antincendio più '
    + 'l’efficientamento energetico con sostituzione degli infissi e degli impianti di climatizzazione', titolo: 'Pianta piano terra – così com’è', contratto: '26L001XX',
  cig: 'Z000000000', cup: 'A00A00000000000', progettista: 'Studio di prova', data: '25/12/2026', numero: 'A-101', revisione: '01', stato: 'In verifica',
};
/** PNG 2×2: rosso, verde, viola e giallo trasparente (seconda riga con il filtro «Up»). */
export const PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAGklEQVR4nGP4z8Dwn2EBw38mRoYTDAwJDIwANlQEytxiMoMAAAAASUVORK5CYII=';
export function fogliCompleto() {
  const f = foglio('A3', { finestre: [
    finestra({ nascoste: true, cornice: true, quote: [{ id: 'q1', a: [0, 0], b: [20.3, 0], distanza: -1.5 }, { id: 'q2', a: [0, 0], b: [0, 12.3], distanza: 1.5 }] }),
    finestra({ id: 'f2', x: 270, y: 15, larga: 130, alta: 70, scala: 200, ruota: 30, titolo: 'Dettaglio ruotato', cornice: true, lente: 'l1' }),
  ], annotazioni: [
    { id: 'a1', tipo: 'testo', x: 30, y: 195, testo: 'Nota: le misure sono in metri. Verificare in cantiere perché l’edificio è già in uso; àèìòù ÀÈÌÒÙ € ² ≤ Ø 120', alto: 2.5, larga: 90 },
    { id: 'a2', tipo: 'nord', x: 380, y: 110, angolo: 20, alto: 18 }, { id: 'a3', tipo: 'scala_grafica', x: 130, y: 200, finestra: 'f1' },
    { id: 'a4', tipo: 'freccia', punti: [[200, 190], [180, 170], [150, 120]] }, { id: 'a5', tipo: 'nuvola', x: 90, y: 70, larga: 50, alta: 30, revisione: '01' },
    { id: 'a6', tipo: 'legenda', x: 275, y: 100, larga: 60, lente: 'l1' }, { id: 'a7', tipo: 'segnalazione', x: 60, y: 60, segnalazione: 's', numero: 12 },
    { id: 'a8', tipo: 'testo', x: 262, y: 100, testo: 'Ruotato', alto: 3, ruota: 90, grassetto: true }, { id: 'a9', tipo: 'immagine', x: 30, y: 215, larga: 20, alta: 20, dati: PNG },
    { id: 'b1', tipo: 'rettangolo', x: 60, y: 215, larga: 20, alta: 12 }, { id: 'b2', tipo: 'linea', punti: [[85, 215], [105, 225], [110, 215]] },
  ] });
  const d1 = pianta();
  const d2 = { ...pianta(3, 2), colorati: new Map([['#d03238', new Float32Array([1, 1, 14, 7])]]), colorati_sezione: new Map([['#1f6e2e', new Float32Array([1, 7, 14, 1])]]) };
  return { foglio: f, disegni: new Map([['f1', d1], ['f2', d2]]), contorno: { cartiglio: null, valori: VALORI, revisioni: [
    { indice: '00', descrizione: 'Prima emissione', data: '01/12/2026', autore: 'Tecnico di prova' },
    { indice: '01', descrizione: 'Modificati i tramezzi del piano terra e le porte dell’ingresso', data: '25/12/2026', autore: 'Tecnico di prova' }],
  lenti: { l1: { titolo: 'Resistenza al fuoco', regole: [{ nome: 'REI 120', colore: '#d03238' }, { nome: 'REI 60', colore: '#1f6e2e' }] } } } };
}
