import { FiltroNonValido, senzaValore, Valutatore } from "../dati/filtri";
import { type Insieme, type Modello, quanti } from "../dati/modello";
import type { ElementiModello } from "../dati/simulazione";
import type { CambioElementi } from "../dati/simulazione_api";
import { campiDi, suggerimenti } from "../dati/valori";
import type { Filtro, Operatore } from "../tipi";
import { avviso, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, numero, sostituisci } from "../ui/dom";
import type { Contesto } from "./contesto";

const NOMI: Record<Operatore, string> = { "=": "è uguale a", "!=": "è diverso da", contiene: "contiene", ">": "maggiore di", ">=": "almeno", "<": "minore di", "<=": "al massimo", esiste: "è presente", manca: "manca" };

/** Elementi dei modelli aperti che rispondono ai filtri: la stessa regola che applica il server. */
export function prova(modelli: Iterable<Modello>, filtri: readonly Filtro[], modo: "tutti" | "uno"): Insieme {
  const r: Insieme = new Map();
  for (const m of modelli) {
    const p = new Valutatore(m.elementi, m.piani).prova(filtri, modo);
    const s = new Set<number>();
    for (let i = 0; i < m.elementi.length; i++) if (m.elementi[i].guid && p(i)) s.add(i);
    if (s.size) r.set(m.id, s);
  }
  return r;
}

/** La regola di un'attività: filtri come in Esplora. Prende anche gli elementi nuovi delle versioni che verranno. */
export class EditorRegola {
  readonly elemento: HTMLElement;
  #filtri: Filtro[];
  #modo: "tutti" | "uno";
  #righe = h("div", { class: "filtri" });
  #conto = h("p", { class: "nota", "aria-live": "polite" });
  readonly #cera: boolean;

  constructor(private readonly c: Contesto, private readonly modelli: ElementiModello[], private readonly salva: (cambi: CambioElementi[], fatto: string) => void) {
    const con = modelli.filter((m) => m.filtri.length);
    this.#cera = con.length > 0;
    this.#filtri = this.#cera ? structuredClone(con[0].filtri) : [{ campo: "classe", op: "=", valore: "" }];
    this.#modo = con[0]?.modo ?? "tutti";
    const diverse = new Set(con.map((m) => JSON.stringify([m.filtri, m.modo]))).size > 1;
    this.elemento = h("details", { open: this.#cera, class: "sim-regola" }, h("summary", null, this.#cera ? "Regola" : "Aggiungi una regola"), h("div", { class: "pila" },
      diverse && h("p", { class: "avviso-riga" }, "I modelli aperti hanno regole diverse: salvando si sostituiscono tutte con questa."),
      this.#righe, this.#conto,
      h("div", { class: "azioni" }, pulsante({ testo: "Prova", tipo: "contorno", titolo: "Sceglie nel modello gli elementi che la regola prende", su: () => this.#prova() }),
        pulsante({ testo: "Salva la regola", tipo: "tonale", su: () => this.#salva() }),
        this.#cera && pulsante({ testo: "Togli la regola", tipo: "testo", su: () => this.salva(con.map((m) => ({ versione: m.versione, filtri: [] })), "Regola tolta.") }))));
    this.#disegna();
  }
  #disegna(): void {
    const modelli = [...this.c.scena.modelli.values()];
    const campi = campiDi(modelli);
    sostituisci(this.#righe, this.#filtri.map((f, i) => {
      const lista = h("datalist", { id: `sim-valori-${i}` });
      const gruppi = new Map<string, HTMLElement>();
      for (const x of campi) {
        if (!gruppi.has(x.gruppo)) gruppi.set(x.gruppo, h("optgroup", { label: x.gruppo }));
        gruppi.get(x.gruppo)!.append(h("option", { value: x.campo }, x.testo));
      }
      const campo = h("select", { "aria-label": `Campo del filtro ${i + 1}`, onchange: () => { f.campo = campo.value; if (!senzaValore(f.op)) f.valore = ""; this.#disegna(); } }, [...gruppi.values()],
        !campi.some((x) => x.campo === f.campo) && h("option", { value: f.campo }, `${f.campo} (non in questi modelli)`));
      campo.value = f.campo;
      const valore = h("input", { type: "text", value: f.valore ?? "", placeholder: "valore", list: lista.id, "aria-label": `Valore del filtro ${i + 1}`,
        onfocus: () => sostituisci(lista, suggerimenti(modelli, f.campo).map((s) => h("option", { value: s.valore }, s.testo))), oninput: () => { f.valore = valore.value.trim(); } });
      return h("div", { class: "filtro", role: "group", "aria-label": `Filtro ${i + 1}` }, campo,
        scelta((Object.keys(NOMI) as Operatore[]).map((o) => ({ valore: o, testo: NOMI[o] })), f.op, (o) => { f.op = o; if (senzaValore(o)) delete f.valore; this.#disegna(); }, `Confronto del filtro ${i + 1}`),
        senzaValore(f.op) ? h("span") : valore, lista,
        pulsante({ icona: "chiudi", titolo: "Togli il filtro", disabilitato: this.#filtri.length === 1, su: () => { this.#filtri.splice(i, 1); this.#disegna(); } }));
    }), h("div", { class: "azioni" }, pulsante({ testo: "Aggiungi filtro", icona: "piu", tipo: "testo", disabilitato: this.#filtri.length >= 20,
      su: () => { this.#filtri.push({ campo: "nome", op: "contiene", valore: "" }); this.#disegna(); } }),
    this.#filtri.length > 1 && scelta([{ valore: "tutti", testo: "Valgono tutti" }, { valore: "uno", testo: "Ne basta uno" }], this.#modo, (v) => (this.#modo = v), "Come si combinano i filtri")));
  }
  #trova(): Insieme | null {
    try {
      const s = prova(this.c.scena.modelli.values(), this.#filtri, this.#modo);
      this.#conto.textContent = `La regola prende ${numero(quanti(s))} elementi nei modelli aperti.`;
      return s;
    } catch (e) {
      this.#conto.textContent = "";
      avviso(e instanceof FiltroNonValido ? e.message : messaggioErrore(e), "errore");
      return null;
    }
  }
  #prova(): void {
    const s = this.#trova();
    if (!s) return;
    this.c.scena.seleziona(s);
    void this.c.inquadra(s);
  }
  #salva(): void {
    const s = this.#trova();
    if (!s) return;
    if (!quanti(s)) return avviso("La regola non prende nessun elemento: controlla i filtri.", "errore");
    // solo nei modelli dove prende qualcosa; dove c'era e non prende più niente si toglie
    const cambi: CambioElementi[] = [...s.keys()].map((versione) => ({ versione, filtri: this.#filtri, modo: this.#modo }));
    for (const m of this.modelli) if (m.filtri.length && !s.has(m.versione)) cambi.push({ versione: m.versione, filtri: [] });
    this.salva(cambi, "Regola salvata.");
  }
}
