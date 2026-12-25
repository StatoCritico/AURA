// Zip in ingresso (.ifczip) e in uscita. In ingresso non ci si fida delle dimensioni dichiarate: si contano i byte veri.
import fs from 'node:fs';
import { Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { promisify } from 'node:util';
import yauzl from 'yauzl';
import yazl from 'yazl';
import { ErroreServizio } from './errori.js';

const VOCI_MASSIME = 200;
const RAPPORTO_MASSIMO = 100; // un IFC è testo e si comprime 5-20 volte: oltre 100 è una bomba
const SOGLIA_RAPPORTO = 16 * 1024 * 1024;

function inizio(percorso, byte = 4096) {
  const fd = fs.openSync(percorso, 'r');
  try {
    const b = Buffer.alloc(byte);
    return b.subarray(0, fs.readSync(fd, b, 0, byte, 0));
  } finally { fs.closeSync(fd); }
}

export const eZip = (percorso) => inizio(percorso, 4).equals(Buffer.from([0x50, 0x4b, 0x03, 0x04]));

export function controllaIfc(percorso) {
  const testa = inizio(percorso).toString('latin1');
  if (testa.includes('ISO-10303-21')) return;
  if (/<\?xml|<ifcXML/i.test(testa)) throw new ErroreServizio(422, 'Il formato ifcXML non è gestito: serve un IFC in formato STEP (.ifc)');
  throw new ErroreServizio(422, 'Il file non è un IFC', 'manca l’intestazione ISO-10303-21');
}

/** Estrae l'unico IFC di un .ifczip. */
export async function estraiIfc(zip, uscita, massimoByte) {
  let archivio;
  try {
    archivio = await promisify(yauzl.open)(zip, { lazyEntries: true, autoClose: false });
  } catch (e) {
    throw new ErroreServizio(422, 'L’archivio .ifczip è rovinato', e.message);
  }
  try {
    if (archivio.entryCount > VOCI_MASSIME) throw new ErroreServizio(422, 'L’archivio .ifczip contiene troppi file', `${archivio.entryCount} voci`);
    const trovati = [];
    await new Promise((risolvi, rifiuta) => {
      archivio.on('entry', (v) => {
        if (/\.ifc$/i.test(v.fileName) && !/(^|\/)(__MACOSX\/|\.)/.test(v.fileName)) trovati.push(v);
        archivio.readEntry();
      });
      archivio.on('end', risolvi);
      archivio.on('error', rifiuta);
      archivio.readEntry();
    });
    if (trovati.length !== 1) {
      throw new ErroreServizio(422, trovati.length ? 'L’archivio .ifczip contiene più di un IFC: caricarli uno alla volta' : 'L’archivio .ifczip non contiene un file .ifc');
    }
    const [voce] = trovati;
    if (voce.isEncrypted?.() ?? (voce.generalPurposeBitFlag & 1)) throw new ErroreServizio(422, 'L’archivio .ifczip è protetto da password');
    if (voce.uncompressedSize > massimoByte) throw new ErroreServizio(413, 'L’IFC dentro l’archivio supera la dimensione massima');
    let byte = 0;
    const conta = new Transform({
      transform(blocco, _c, fine) {
        byte += blocco.length;
        if (byte > massimoByte) fine(new ErroreServizio(413, 'L’IFC dentro l’archivio supera la dimensione massima'));
        else if (byte > SOGLIA_RAPPORTO && byte > voce.compressedSize * RAPPORTO_MASSIMO) fine(new ErroreServizio(422, 'Archivio .ifczip rifiutato: compressione anomala'));
        else fine(null, blocco);
      },
    });
    const flusso = await promisify(archivio.openReadStream.bind(archivio))(voce);
    await pipeline(flusso, conta, fs.createWriteStream(uscita));
    return voce.fileName.split('/').pop();
  } catch (e) {
    if (e instanceof ErroreServizio) throw e;
    if (e?.code === 'ENOSPC') throw e;
    throw new ErroreServizio(422, 'L’archivio .ifczip è rovinato', e.message);
  } finally {
    archivio.close();
  }
}

/** Zip con i file indicati: [{percorso, nome, comprimi}]. */
export async function creaZip(uscita, file) {
  const z = new yazl.ZipFile();
  const fatto = pipeline(z.outputStream, fs.createWriteStream(uscita));
  z.on('error', (e) => z.outputStream.destroy(e));
  for (const f of file) z.addFile(f.percorso, f.nome, { compress: f.comprimi });
  z.end();
  await fatto;
}
