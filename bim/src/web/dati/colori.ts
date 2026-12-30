import { valoreLeggibile } from "../pannelli/proprieta";
import { numero } from "../ui/dom";
import { nomeClasse } from "./classi_it";
import { aggiungi, type Insieme, type Modello, quanti } from "./modello";
import type { Colorazione, VoceLegenda } from "./scena";
import { nomeCampo, valoriCampo } from "./valori";

/** Otto tinte in ordine fisso, scelte per restare distinguibili anche con un difetto della vista dei colori. */
export const TINTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
/** Grandezze: una sola tinta dal chiaro allo scuro. */
export const SCALA = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"];
const ALTRI = "#8a8f98";
const NIENTE = "#d3d6db";

/** Colori per valore di una proprietà: categorie (le più numerose) o fasce, se i valori sono numeri. */
export function coloraPer(modelli: Iterable<Modello>, campo: string): Colorazione {
  const elenco = [...modelli];
  const per = new Map<string, { v: unknown; s: Insieme }>();
  const senza: Insieme = new Map();
  let numerico = true;
  for (const m of elenco) {
    for (let i = 0; i < m.elementi.length; i++) {
      if (!m.geometria[i]) continue;
      const vv = valoriCampo(m, i, campo);
      if (!vv.length) {
        aggiungi(senza, m.id, i);
        continue;
      }
      const v = vv.length > 1 ? vv.map(valoreLeggibile).join(" + ") : vv[0];
      if (typeof v !== "number") numerico = false;
      const k = typeof v === "object" ? JSON.stringify(v) : String(v);
      let x = per.get(k);
      if (!x) per.set(k, (x = { v, s: new Map() }));
      aggiungi(x.s, m.id, i);
    }
  }
  const voci: VoceLegenda[] = [];
  const unisci = (a: Insieme, b: Insieme) => {
    for (const [id, s] of b) for (const i of s) aggiungi(a, id, i);
  };
  if (numerico && per.size > TINTE.length) {
    const valori = [...per.values()].map((x) => x.v as number);
    const min = valori.reduce((a, b) => Math.min(a, b), Infinity);
    const max = valori.reduce((a, b) => Math.max(a, b), -Infinity);
    const passo = (max - min) / SCALA.length || 1;
    const fasce: Insieme[] = SCALA.map(() => new Map());
    for (const x of per.values()) {
      unisci(fasce[Math.min(SCALA.length - 1, Math.floor(((x.v as number) - min) / passo))], x.s);
    }
    fasce.forEach((s, k) => {
      if (quanti(s)) {
        voci.push({
          etichetta: `${numero(min + k * passo, 2)} – ${numero(min + (k + 1) * passo, 2)}`, colore: SCALA[k], elementi: s,
          quanti: quanti(s),
        });
      }
    });
  } else {
    const ordinati = [...per.values()].map((x) => ({ ...x, n: quanti(x.s) }))
      .sort((a, b) => b.n - a.n || String(a.v).localeCompare(String(b.v), "it"));
    // l'ultima tinta serve anche lei se i valori sono otto in tutto
    ordinati.slice(0, TINTE.length).forEach((x, k) => voci.push({
      etichetta: campo === "classe" ? nomeClasse(String(x.v)) : valoreLeggibile(x.v), colore: TINTE[k], elementi: x.s, quanti: x.n,
    }));
    const resto = ordinati.slice(TINTE.length);
    if (resto.length) {
      const s: Insieme = new Map();
      for (const x of resto) unisci(s, x.s);
      voci.push({ etichetta: `Altri ${numero(resto.length)} valori`, colore: ALTRI, elementi: s, quanti: quanti(s) });
    }
  }
  if (quanti(senza)) voci.push({ etichetta: "Senza valore", colore: NIENTE, elementi: senza, quanti: quanti(senza) });
  return { origine: `campo:${campo}`, titolo: nomeCampo(campo), voci };
}
