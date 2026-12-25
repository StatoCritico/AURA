// Esecuzione dei lavori nei processi figli: limite di parallelismo, di tempo e di memoria.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ErroreServizio } from './errori.js';

const LAVORO = path.join(path.dirname(fileURLToPath(import.meta.url)), 'lavoro.js');
const TROPPA_MEMORIA = 'Modello troppo grande per la memoria assegnata al servizio BIM';

function memoriaMb(pid) {
  try {
    const r = /^VmRSS:\s+(\d+) kB/m.exec(fs.readFileSync(`/proc/${pid}/status`, 'utf8'));
    return r ? Number(r[1]) / 1024 : 0;
  } catch { return 0; } // non Linux, o processo appena finito
}

export class Esecutore {
  constructor(config) {
    this.config = config;
    this.inCorso = 0;
    this.figli = new Set();
  }

  /** Prende un posto o rifiuta subito con 429: chi chiama ha già la sua coda. */
  prendiPosto() {
    if (this.inCorso >= this.config.parallele) {
      throw new ErroreServizio(429, 'Il servizio BIM sta già lavorando al massimo: riprovare fra poco', `lavori insieme: ${this.config.parallele}`);
    }
    this.inCorso++;
    let libero = false;
    return () => { if (!libero) { libero = true; this.inCorso--; } };
  }

  /** @param {AbortSignal} annulla scatta se il chiamante chiude la connessione */
  async esegui(cartella, lavoro, annulla) {
    const { memoriaMb: limite, tempoMassimoS, registra } = this.config;
    await fsp.writeFile(path.join(cartella, 'lavoro.json'), JSON.stringify(lavoro));
    if (annulla.aborted) throw new ErroreServizio(499, 'Richiesta annullata');
    // il limite di V8 copre solo gli oggetti: buffer e WebAssembly li sorveglia il controllo della memoria residente
    const figlio = spawn(process.execPath, [`--max-old-space-size=${Math.max(128, Math.floor(limite * 0.75))}`, LAVORO, cartella], {
      stdio: ['ignore', 'ignore', 'pipe'],
      env: { PATH: process.env.PATH, TMPDIR: cartella, NODE_ENV: 'production' }, // niente chiavi al figlio
    });
    this.figli.add(figlio);
    let motivo = null;
    const uccidi = (m) => { motivo ??= m; figlio.kill('SIGKILL'); };
    const tempo = setTimeout(() => uccidi('tempo'), tempoMassimoS * 1000);
    const controllo = setInterval(() => { if (memoriaMb(figlio.pid) > limite) uccidi('memoria'); }, 200);
    const suAnnulla = () => uccidi('annullato');
    annulla.addEventListener('abort', suAnnulla, { once: true });
    let coda = '';
    figlio.stderr.on('data', (b) => { coda = (coda + b).slice(-4000); });
    try {
      const { codice, segnale } = await new Promise((risolvi, rifiuta) => {
        figlio.on('error', rifiuta);
        figlio.on('close', (c, s) => risolvi({ codice: c, segnale: s }));
      });
      if (motivo === 'annullato') throw new ErroreServizio(499, 'Richiesta annullata');
      if (motivo === 'tempo') throw new ErroreServizio(504, `Lavoro interrotto dopo ${tempoMassimoS} secondi`, 'aumentare BIM_TEMPO_MAX_S o dividere il modello');
      if (motivo === 'memoria') throw new ErroreServizio(413, TROPPA_MEMORIA, `limite ${limite} MB (BIM_MEMORIA_MB)`);
      let fine = null;
      try { fine = JSON.parse(await fsp.readFile(path.join(cartella, 'fine.json'), 'utf8')); } catch { /* il figlio è caduto */ }
      if (!fine) {
        registra('errore', `processo figlio caduto (codice ${codice}, segnale ${segnale})`, coda);
        const memoria = codice === 134 || segnale === 'SIGABRT' || segnale === 'SIGKILL' || /out of memory|heap limit/i.test(coda);
        throw memoria ? new ErroreServizio(413, TROPPA_MEMORIA, `limite ${limite} MB (BIM_MEMORIA_MB)`)
          : new ErroreServizio(500, 'La conversione si è interrotta', `codice ${codice ?? segnale}`);
      }
      if (fine.errore) {
        if (fine.codice >= 500) registra('errore', fine.errore, coda || fine.dettagli);
        throw new ErroreServizio(fine.codice, fine.errore, fine.dettagli);
      }
      return { percorso: path.join(cartella, fine.risultato), tipo: fine.tipo };
    } finally {
      clearTimeout(tempo); clearInterval(controllo);
      annulla.removeEventListener('abort', suAnnulla);
      this.figli.delete(figlio);
    }
  }

  ferma() { for (const f of this.figli) f.kill('SIGKILL'); }
}
