import { api } from "../api";
import { DISCIPLINE } from "../dati/classi_it";
import { CAMPI_LENTE, condizione, OPERATORI, senzaValore } from "../dati/filtri";
import {
  calcolaLente, controllaDati, ePronta, esitiLetti, leggiFile, lentePer, lentePronta, MASSIMO_FILTRI, MASSIMO_REGOLE, NON_SUPERATO,
  nomeLente, preparaLente, PRONTE, scriviFile, tinta, TRATTAMENTI, trattamentoDi, type Trattamento, type VoceLente,
} from "../dati/lenti";
import type { LenteAttiva } from "../dati/scena";
import { type CampoRicerca, campiDi, suggerimenti } from "../dati/valori";
import type { DatiLente, Filtro, LenteSalvata, Operatore, RegolaLente } from "../tipi";
import { campo, avviso, conferma, finestra, interruttore, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, nomeFile, numero, plurale, ritarda, scaricaFile, sostituisci } from "../ui/dom";
import type { Contesto, Pannello } from "./contesto";

const NOMI_OPERATORI: Record<Operatore, string> = {
  "=": "è uguale a", "!=": "è diverso da", contiene: "contiene", ">": "maggiore di", ">=": "almeno", "<": "minore di",
  "<=": "al massimo", esiste: "è presente", manca: "manca",
};
const STATI_CLASH = ["nuovo", "accettato", "risolto", "ignorato"];

interface Aperta {
  id: string | null;
  titolo: string;
  descrizione: string | null;
  dati: DatiLente;
  salvata: LenteSalvata | null;
  modificata: boolean;
  /** una lente pronta con regole spente o altri elementi diversi: non c'è niente da salvare, ma non è più quella */
  ritoccata?: boolean;
}

/** «Lenti»: regole di colore salvate e condivise, con la legenda dei conteggi. */
export class PannelloLenti implements Pannello {
  readonly id = "lenti";
  readonly titolo = "Lenti";
  readonly elemento = h("div", { class: "pannello-corpo" });

  #salvate: LenteSalvata[] = [];
  #errore = "";
  #lente: Aperta | null = null;
  #espansa = -1;
  #campi: CampoRicerca[] = [];
  #modelli = "";
  #conti: HTMLElement[] = [];
  #note = h("div", { class: "pila", "aria-live": "polite" });
  #attivazione = h("div");
  #giro = 0;
  #rifai = ritarda(() => void this.#applica(), 120);

  constructor(private readonly c: Contesto) {
    const rifai = ritarda(() => void this.#modelliCambiati(), 50);
    c.scena.su("modelli", rifai);
    c.scena.su("colori", () => {
      if (this.c.aperto() === this.id) this.#segui();
    });
  }

  mostra(): void {
    this.#leggiCampi();
    this.#segui(true);
    void this.#leggi();
  }
  /** La lente accesa da fuori (vista salvata, scorciatoia) si apre qui; altrimenti si aggiorna la legenda. */
  #segui(intero = false): void {
    const accesa = this.c.scena.colorazioneScelta?.lente ?? null;
    if (accesa && accesa.dati !== this.#lente?.dati) {
      this.#lente = this.#da(accesa);
      this.#espansa = -1;
      return this.#disegna();
    }
    if (intero) this.#disegna();
    else this.#aggiorna();
  }
  #da(l: LenteAttiva): Aperta {
    const salvata = this.#salvate.find((x) => x.id === l.id) ?? null;
    return { id: l.id, titolo: l.titolo, descrizione: salvata?.descrizione ?? null, dati: l.dati, salvata, modificata: false };
  }
  #leggiCampi(): void {
    const id = [...this.c.scena.modelli.keys()].join();
    if (id === this.#modelli && this.#campi.length) return;
    this.#modelli = id;
    this.#campi = [...campiDi(this.c.scena.modelli.values()),
      ...Object.entries(CAMPI_LENTE).map(([k, testo]) => ({ campo: k, testo, gruppo: "Modello e verifiche" }))];
  }
  async #leggi(): Promise<void> {
    try {
      this.#salvate = await api.lenti(this.c.sede);
      this.#errore = "";
    } catch (e) {
      this.#errore = `Lenti salvate non lette: ${messaggioErrore(e)}`;
    }
    const l = this.#lente;
    const salvata = l && this.#salvate.find((x) => x.id === l.id);
    if (l && salvata && !l.salvata) {
      l.salvata = salvata;
      l.descrizione = salvata.descrizione ?? null;
      this.#disegna();
    } else if (!l) this.#disegnaSalvate(); // le pronte restano ferme sotto il dito
  }
  /** Con altri modelli aperti cambiano gli elementi da colorare e, per le lenti pronte, anche le regole. */
  async #modelliCambiati(): Promise<void> {
    this.#leggiCampi();
    const { scena } = this.c;
    const accesa = scena.colorazioneScelta?.lente;
    if (!accesa || !scena.modelli.size) return;
    const nuova = ePronta(accesa.id) ? lentePronta(scena, accesa.id!) ?? accesa : accesa;
    if (this.#lente?.dati === accesa.dati) this.#lente.dati = nuova.dati;
    accesa.dati = nuova.dati;
    await preparaLente(scena, nuova).catch(() => undefined);
    if (scena.colorazioneScelta?.lente !== accesa) return; // nel frattempo si è scelto altro
    const k = calcolaLente(scena, nuova);
    if (scena.primoPiano) scena.primoPiano.prima.colorazione = k;
    else scena.colora(k);
    if (this.c.aperto() === this.id) this.#disegna();
  }

  // ---- lente accesa ------------------------------------------------------------------------------------
  /** Accende la lente aperta (o la rifà dopo una modifica). */
  async #applica(rileggi = false): Promise<void> {
    const l = this.#lente;
    if (!l) return;
    const giro = ++this.#giro;
    // cambiata e non salvata: chi salva la vista deve ritrovare questa, non quella in archivio
    const attiva: LenteAttiva = { id: l.modificata || l.ritoccata ? null : l.id, titolo: l.titolo, dati: l.dati };
    try {
      await preparaLente(this.c.scena, attiva, rileggi);
    } catch (e) {
      avviso(`Esiti delle verifiche non letti: ${messaggioErrore(e)}`, "errore");
    }
    if (giro !== this.#giro || this.#lente !== l) return;
    try {
      this.c.scena.colora(calcolaLente(this.c.scena, attiva));
    } catch (e) {
      avviso(`Lente non applicata: ${messaggioErrore(e)}`, "errore");
    }
  }
  #apri(l: Aperta): void {
    const vai = () => {
      this.#lente = l;
      this.#espansa = -1;
      this.#disegna();
      this.elemento.scrollTop = 0;
      this.elemento.querySelector<HTMLElement>(".lente-testa button")?.focus({ preventScroll: true });
      void this.#applica(true);
    };
    if (this.#lente?.modificata) {
      conferma("Modifiche non salvate", `Le modifiche a «${this.#lente.titolo}» si perdono.`, "Lasciale perdere", vai);
    } else vai();
  }
  #chiudi(): void {
    const vai = () => {
      this.#lente = null;
      this.#giro++;
      if (this.c.scena.colorazioneScelta?.lente) this.c.scena.colora(null);
      this.#disegna();
      this.elemento.querySelector<HTMLElement>("button")?.focus({ preventScroll: true });
    };
    if (this.#lente?.modificata) conferma("Modifiche non salvate", `Le modifiche a «${this.#lente.titolo}» si perdono.`, "Lasciale perdere", vai);
    else vai();
  }
  /** Scorciatoia: una lente nuova con una regola per ogni valore della proprietà. */
  nuovaPer(k: string): void {
    this.#leggiCampi();
    const { titolo, dati, fasce, esclusi } = lentePer(this.c.scena, k);
    if (!dati.regole.length) return avviso("Nei modelli aperti nessun elemento ha questa proprietà.");
    this.#dettaProposta(dati.regole.length, fasce, esclusi);
    this.#apri({ id: null, titolo, descrizione: null, dati, salvata: null, modificata: true });
  }
  #dettaProposta(n: number, fasce: boolean, esclusi: number): void {
    avviso(fasce ? "I valori sono grandezze: una regola per ognuna di cinque fasce."
      : esclusi ? `Una regola per i ${n - 1} valori più frequenti; gli altri ${numero(esclusi)} stanno in una regola sola.`
        : `${plurale(n, "regola aggiunta", "regole aggiunte")}.`);
  }
  #cambia(strutturale = true): void {
    if (!this.#lente) return;
    this.#lente.modificata = true;
    if (strutturale) this.#disegna();
    else this.#disegnaAzioni();
    this.#rifai();
  }

  #ritocca(l: Aperta): void {
    l.ritoccata = true;
    this.#rifai();
  }

  // ---- disegno -------------------------------------------------------------------------------------------
  #disegna(): void {
    this.#conti = [];
    if (this.#lente) this.#disegnaLente(this.#lente);
    else this.#disegnaElenco();
    this.#aggiorna();
  }
  #elencoSalvate = h("div", { class: "pila" });
  #disegnaSalvate(): void {
    const vuota = !this.c.scena.modelli.size;
    const gruppo = (titolo: string, l: LenteSalvata[]) => l.length > 0 && [h("h3", null, titolo), h("ul", { class: "elenco" }, l.map((x) => h("li", null,
      h("button", { type: "button", class: "voce", disabled: vuota, onclick: () => this.#salvata(x) }, x.titolo,
        x.descrizione && h("span", { class: "nota" }, x.descrizione),
        h("span", { class: "nota" }, [x.sede_id == null ? "tutto l'ente" : "questa sede", !x.mia && x.creato_da ? `di ${x.creato_da}` : ""].filter(Boolean).join(" · "))),
      this.c.puoScrivere() && x.mia && pulsante({ icona: "cestino", titolo: `Elimina la lente ${x.titolo}`,
        su: () => conferma("Elimina la lente", `Elimino «${x.titolo}»? Le viste salvate con questa lente tengono i loro colori.`, "Elimina", () => void this.#togli(x)) }))))];
    sostituisci(this.#elencoSalvate,
      this.#errore && h("p", { class: "errore-riga", role: "alert" }, this.#errore),
      gruppo("Le mie lenti", this.#salvate.filter((x) => x.mia)),
      gruppo("Condivise dagli altri", this.#salvate.filter((x) => !x.mia)),
      !this.#errore && !this.#salvate.length && h("p", { class: "nota" }, "Nessuna lente salvata."));
  }
  #disegnaElenco(): void {
    const { scena } = this.c;
    const vuota = !scena.modelli.size;
    this.#disegnaSalvate();
    sostituisci(this.elemento,
      vuota && h("p", { class: "vuoto" }, "Apri prima un modello."),
      h("div", { class: "azioni" },
        pulsante({ testo: "Nuova lente", icona: "piu", tipo: "tonale", disabilitato: vuota, guida: "lenti-nuova", su: () => this.#nuova() }),
        this.#importa()),
      h("h3", null, "Pronte"),
      h("ul", { class: "elenco", "data-guida": "lenti-pronte" }, PRONTE.map((p) => {
        const manca = vuota ? null : p.manca(scena);
        return h("li", null, h("button", { type: "button", class: "voce", disabled: vuota || !!manca, "data-lente": p.id,
          onclick: () => this.#pronta(p.id) }, p.titolo, h("span", { class: "nota" }, manca ?? p.descrizione)));
      })),
      this.#elencoSalvate,
      h("p", { class: "nota" }, "Ogni regola colora gli elementi che rispondono ai suoi filtri, gli stessi di Esplora. Vince la prima regola che vale."));
  }
  #importa(): HTMLElement[] {
    const file = h("input", { type: "file", accept: ".json,application/json", class: "nascosto", tabindex: "-1", "aria-hidden": "true",
      onchange: () => { const f = file.files?.[0]; file.value = ""; if (f) void this.#leggiFile(f); } });
    return [file, pulsante({ testo: "Importa", icona: "carica", tipo: "testo", titolo: "Apri una lente da un file JSON", disabilitato: !this.c.scena.modelli.size, su: () => file.click() })];
  }
  async #leggiFile(f: File): Promise<void> {
    try {
      if (f.size > 1_000_000) throw new Error("il file supera 1 MB.");
      this.#apri({ id: null, ...leggiFile(await f.text(), f.name), salvata: null, modificata: true });
    } catch (e) {
      avviso(`Lente non importata: ${messaggioErrore(e)}`, "errore");
    }
  }
  #pronta(id: string): void {
    const l = lentePronta(this.c.scena, id);
    if (l) this.#apri(this.#da(l));
  }
  #salvata(x: LenteSalvata): void {
    try {
      this.#apri({ id: x.id, titolo: x.titolo, descrizione: x.descrizione ?? null, dati: controllaDati(x.dati), salvata: x, modificata: false });
    } catch (e) {
      avviso(`Lente non aperta: ${messaggioErrore(e)}`, "errore");
    }
  }
  #nuova(): void {
    this.#apri({ id: null, titolo: "Nuova lente", descrizione: null, salvata: null, modificata: false,
      dati: { formato: 1, regole: [], altri: { ...TRATTAMENTI.grigio.altri } } });
  }

  #azioni = h("div", { class: "azioni" });
  #disegnaLente(l: Aperta): void {
    const pronta = ePronta(l.id);
    const mancanti = pronta && l.id!.startsWith("pronta:mancanti");
    this.#disegnaAzioni();
    sostituisci(this.elemento,
      h("div", { class: "azioni lente-testa" }, pulsante({ testo: "Tutte le lenti", tipo: "testo", guida: "lenti-tutte", su: () => this.#chiudi() })),
      h("div", null, h("h3", null, l.titolo),
        l.descrizione && h("p", { class: "nota" }, l.descrizione),
        pronta && h("p", { class: "nota" }, "Lente pronta: si calcola sui modelli aperti. Per cambiarla, duplicala.")),
      this.#attivazione,
      mancanti && campo("Proprietà da controllare", this.#selettore(l.id!.slice(16) || "tipo", (k) => this.#pronta(`pronta:mancanti:${k}`))),
      h("ul", { class: "elenco regole", "data-guida": "lenti-legenda" }, l.dati.regole.map((r, i) => this.#riga(l, r, i, pronta))),
      !l.dati.regole.length && h("p", { class: "vuoto" }, "Nessuna regola: aggiungine una, o falle proporre da una proprietà."),
      campo("Gli altri elementi", this.#altri(l)),
      this.#note,
      !pronta && l.dati.regole.length < MASSIMO_REGOLE && [
        h("div", { class: "azioni" }, pulsante({ testo: "Aggiungi una regola", icona: "piu", tipo: "contorno", guida: "lenti-regola", su: () => {
          l.dati.regole.push({ nome: `Regola ${l.dati.regole.length + 1}`, filtri: [{ campo: "classe", op: "=", valore: "" }], modo: "tutti", colore: tinta(l.dati.regole.length), opacita: 1 });
          this.#espansa = l.dati.regole.length - 1;
          this.#cambia();
          this.elemento.querySelector<HTMLElement>(".regola-corpo input")?.focus();
        } })), this.#proposta(l)],
      this.#azioni);
  }
  #disegnaAzioni(): void {
    const l = this.#lente;
    if (!l) return;
    const scrive = this.c.puoScrivere();
    const pronta = ePronta(l.id);
    sostituisci(this.#azioni,
      pronta && pulsante({ testo: "Duplica e modifica", icona: "copia", tipo: "tonale", guida: "lenti-duplica", su: () => this.#duplica(l) }),
      scrive && l.salvata?.mia && pulsante({ testo: "Salva", icona: "salva", tipo: "pieno", disabilitato: !l.modificata, guida: "lenti-salva", su: () => void this.#aggiornaSalvata(l) }),
      scrive && l.salvata?.mia && pulsante({ testo: "Titolo e condivisione", tipo: "testo", su: () => this.#chiediDati(l, true) }),
      scrive && !pronta && pulsante({ testo: l.salvata ? "Salva come nuova" : "Salva", icona: l.salvata ? undefined : "salva",
        tipo: l.salvata ? "testo" : "pieno", guida: l.salvata ? undefined : "lenti-salva", disabilitato: !l.dati.regole.length, su: () => this.#chiediDati(l, false) }),
      scrive && l.dati.regole.length > 0 && pulsante({ testo: "Esporta", icona: "scarica", tipo: "testo", titolo: "Scarica la lente in un file JSON",
        su: () => scaricaFile(`lente_${nomeFile(l.titolo)}.json`, scriviFile(l), "application/json") }),
      !scrive && !pronta && h("p", { class: "nota" }, "Con il permesso di sola consultazione la lente vale finché resta aperta: non si salva."),
      l.modificata && h("span", { class: "nota" }, "Modifiche non salvate"));
  }
  #altri(l: Aperta): HTMLSelectElement {
    const t = trattamentoDi(l.dati.altri);
    const s = scelta<Trattamento | "altro">([...(Object.keys(TRATTAMENTI) as Trattamento[]).map((k) => ({ valore: k, testo: TRATTAMENTI[k].testo })),
      ...(t ? [] : [{ valore: "altro" as const, testo: "come nella lente importata" }])], t ?? "altro", (v) => {
      if (v === "altro") return;
      l.dati.altri = { ...TRATTAMENTI[v].altri };
      if (ePronta(l.id)) this.#ritocca(l);
      else this.#cambia(false);
    });
    s.dataset.guida = "lenti-altri";
    return s;
  }
  #selettore(valore: string, su: (campo: string) => void, vuoto = ""): HTMLSelectElement {
    const gruppi = new Map<string, HTMLElement>();
    for (const c of this.#campi) {
      let g = gruppi.get(c.gruppo);
      if (!g) gruppi.set(c.gruppo, (g = h("optgroup", { label: c.gruppo })));
      g.append(h("option", { value: c.campo }, c.testo));
    }
    const s = h("select", { onchange: () => s.value && su(s.value) }, vuoto && h("option", { value: "" }, vuoto), [...gruppi.values()],
      valore && !this.#campi.some((c) => c.campo === valore) && h("option", { value: valore }, nomeFuori(valore)));
    s.value = valore;
    return s;
  }
  #proposta(l: Aperta): HTMLElement {
    const s = this.#selettore("", (k) => {
      const { dati, fasce, esclusi } = lentePer(this.c.scena, k);
      s.value = "";
      if (!dati.regole.length) return avviso("Nei modelli aperti nessun elemento ha questa proprietà.");
      const posto = MASSIMO_REGOLE - l.dati.regole.length;
      if (dati.regole.length > posto) return avviso(`Le regole sarebbero più di ${MASSIMO_REGOLE}: togline qualcuna.`, "errore");
      l.dati.regole.push(...dati.regole);
      if (l.titolo === "Nuova lente") l.titolo = `Per ${nomeLente(k).toLowerCase()}`;
      this.#dettaProposta(dati.regole.length, fasce, esclusi);
      this.#cambia();
    }, "Scegli una proprietà…");
    s.dataset.guida = "lenti-proposta";
    return campo("Una regola per ogni valore di", s);
  }

  #riga(l: Aperta, r: RegolaLente, i: number, pronta: boolean): HTMLElement {
    const aperta = this.#espansa === i && !pronta;
    const conto = h("span", { class: "conta" });
    this.#conti[i] = conto;
    const accendi = h("input", { type: "checkbox", role: "switch", checked: !r.spenta, "aria-label": `Regola «${r.nome}» accesa`, onchange: () => {
      if (accendi.checked) delete r.spenta;
      else r.spenta = true;
      riga.classList.toggle("spenta", !accendi.checked);
      if (pronta) this.#ritocca(l);
      else this.#cambia(false);
    } });
    const colore = pronta ? h("span", { class: "tinta", style: `background:${r.colore}` })
      : h("input", { type: "color", value: r.colore, class: "colore", "aria-label": `Colore di «${r.nome}»`, title: "Cambia il colore", oninput: () => {
        r.colore = (colore as HTMLInputElement).value;
        this.#cambia(false);
      } });
    const nome = h("span", { class: "legenda-nome" }, r.nome);
    const riga = h("li", { class: `regola ${r.spenta ? "spenta" : ""}` },
      h("div", { class: "regola-testa" }, h("label", { class: "interruttore" }, accendi), colore,
        h("button", { type: "button", class: "voce regola-nome", title: `Scegli gli elementi di «${r.nome}»`, onclick: () => this.#scegli(i, false) }, nome, conto),
        pulsante({ icona: "isola", titolo: `Isola «${r.nome}»`, su: () => this.#scegli(i, true) }),
        !pronta && (() => {
          const b = pulsante({ icona: "freccia", titolo: `${aperta ? "Chiudi" : "Modifica"} «${r.nome}»`, classe: aperta ? "girata" : "", su: () => {
            this.#espansa = aperta ? -1 : i;
            this.#disegna();
            this.elemento.querySelectorAll<HTMLElement>(".regola-testa .pulsante[aria-expanded]")[i]?.focus();
          } });
          b.setAttribute("aria-expanded", String(aperta));
          return b;
        })()));
    if (aperta) riga.append(this.#corpo(l, r, i, nome));
    return riga;
  }
  #corpo(l: Aperta, r: RegolaLente, i: number, nome: HTMLElement): HTMLElement {
    const { regole } = l.dati;
    const testo = h("input", { type: "text", value: r.nome, maxlength: "200", oninput: () => {
      r.nome = testo.value.trim() || `Regola ${i + 1}`;
      nome.textContent = r.nome;
      this.#cambia(false);
    } });
    const quota = h("output", { class: "conta" });
    const dice = () => (quota.textContent = r.opacita === 0 ? "nascosti" : `${Math.round(r.opacita * 100)}%`);
    dice();
    const opacita = h("input", { type: "range", min: "0", max: "1", step: "0.05", value: r.opacita, "aria-label": `Opacità di «${r.nome}»`, oninput: () => {
      r.opacita = Number(opacita.value);
      dice();
      this.#cambia(false);
    } });
    const sposta = (verso: number) => {
      regole.splice(i, 1);
      regole.splice(i + verso, 0, r);
      this.#espansa = i + verso;
      this.#cambia();
      const b = this.elemento.querySelector<HTMLButtonElement>(`.regola-corpo [data-sposta="${verso}"]`);
      (b?.disabled ? this.elemento.querySelector<HTMLElement>(".regola-corpo [data-sposta]:not(:disabled)") : b)?.focus();
    };
    const muovi = (verso: number, titolo: string, fermo: boolean) => {
      const b = pulsante({ icona: verso < 0 ? "su" : "giu", titolo, disabilitato: fermo, su: () => sposta(verso) });
      b.dataset.sposta = String(verso);
      return b;
    };
    return h("div", { class: "regola-corpo pila" }, campo("Nome nella legenda", testo),
      campo("Opacità", h("div", { class: "cursore" }, opacita, quota)),
      this.#filtri(r),
      h("div", { class: "azioni" },
        muovi(-1, "Sposta prima", i === 0), muovi(1, "Sposta dopo", i === regole.length - 1),
        pulsante({ icona: "copia", titolo: "Duplica la regola", disabilitato: regole.length >= MASSIMO_REGOLE, su: () => {
          regole.splice(i + 1, 0, { ...structuredClone(r), nome: `${r.nome} (copia)`.slice(0, 200) });
          this.#espansa = i + 1;
          this.#cambia();
        } }),
        pulsante({ icona: "cestino", titolo: "Elimina la regola", su: () => {
          regole.splice(i, 1);
          this.#espansa = -1;
          this.#cambia();
        } })));
  }
  #filtri(r: RegolaLente): HTMLElement {
    const righe = r.filtri.map((f, j) => {
      const lista = h("datalist", { id: `lente-valori-${j}` });
      const campi = this.#selettore(f.campo, (k) => {
        f.campo = k;
        if (!senzaValore(f.op)) f.valore = "";
        this.#cambia();
      });
      campi.setAttribute("aria-label", `Campo del filtro ${j + 1}`);
      const valore = h("input", { type: "text", value: f.valore ?? "", placeholder: "valore", list: lista.id, "aria-label": `Valore del filtro ${j + 1}`,
        onfocus: () => sostituisci(lista, this.#suggerimenti(f.campo).map((s) => h("option", { value: s.valore }, s.testo))),
        oninput: () => { f.valore = valore.value.trim(); this.#cambia(false); } });
      return h("div", { class: "filtro", role: "group", "aria-label": `Filtro ${j + 1}` }, campi,
        scelta(OPERATORI.map((o) => ({ valore: o, testo: NOMI_OPERATORI[o] })), f.op, (o) => {
          f.op = o;
          if (senzaValore(o)) delete f.valore;
          this.#cambia();
        }, `Confronto del filtro ${j + 1}`),
        senzaValore(f.op) ? h("span") : valore, lista,
        pulsante({ icona: "chiudi", titolo: "Togli il filtro", su: () => { r.filtri.splice(j, 1); this.#cambia(); } }));
    });
    return h("div", { class: "filtri" }, righe,
      !righe.length && h("p", { class: "nota" }, "Senza filtri la regola vale per tutti gli elementi."),
      h("div", { class: "azioni" },
        r.filtri.length < MASSIMO_FILTRI && pulsante({ testo: "Aggiungi filtro", icona: "piu", tipo: "testo", su: () => {
          r.filtri.push({ campo: "nome", op: "contiene", valore: "" });
          this.#cambia();
        } }),
        r.filtri.length > 1 && scelta([{ valore: "tutti", testo: "Valgono tutti" }, { valore: "uno", testo: "Ne basta uno" }], r.modo,
          (v) => { r.modo = v; this.#cambia(false); }, "Come si combinano i filtri")));
  }
  #suggerimenti(k: string): { valore: string; testo: string }[] {
    const semplici = (l: string[]) => l.map((valore) => ({ valore, testo: valore }));
    if (k === "disciplina") return Object.entries(DISCIPLINE).map(([valore, testo]) => ({ valore, testo }));
    if (k === "verifica.ids") return semplici([NON_SUPERATO, "superato"]);
    if (k === "verifica.interferenze") return semplici(STATI_CLASH);
    return suggerimenti(this.c.scena.modelli.values(), k);
  }

  /** Conteggi, avvisi e pulsante per riaccendere, senza rifare i comandi che si stanno usando. */
  #aggiorna(): void {
    const l = this.#lente;
    if (!l) return;
    const k = this.c.scena.colorazioneScelta;
    const accesa = k?.lente?.dati === l.dati;
    const voci = (accesa ? k!.voci : []) as VoceLente[];
    l.dati.regole.forEach((r, i) => {
      const c = this.#conti[i];
      if (!c) return;
      const v = voci.find((x) => x.regola === i);
      c.textContent = r.spenta ? "spenta" : v ? numero(v.quanti) : "";
      c.title = !v || v.rispondono === v.quanti ? "" : `${plurale(v.rispondono, "elemento risponde", "elementi rispondono")} ai filtri; ${numero(v.quanti)} hanno questo colore: `
        + "gli altri li ha presi una regola prima, oppure non hanno una geometria loro.";
    });
    sostituisci(this.#attivazione, !accesa && this.c.scena.modelli.size > 0 && pulsante({ testo: "Accendi la lente", icona: "lente", tipo: "pieno", su: () => void this.#applica() }),
      accesa && pulsante({ testo: "Spegni la lente", tipo: "contorno", guida: "lenti-spegni", su: () => this.c.scena.colora(null) }));
    const note: string[] = [];
    for (const r of l.dati.regole) if (!r.spenta && r.filtri.some((f) => !completo(f))) note.push(`«${r.nome}»: manca il valore di un filtro, la regola per ora non vale.`);
    for (const [f, nome] of [["verifica.ids", "verifica IDS"], ["verifica.interferenze", "ricerca di interferenze"]] as const) {
      if (!accesa || !l.dati.regole.some((r) => !r.spenta && r.filtri.some((x) => x.campo === f))) continue;
      const x = esitiLetti(this.c.scena, f);
      if (!x) continue;
      for (const y of x.fonti) note.push(`Dalla ${nome} «${y.titolo}»${y.quando ? ` del ${y.quando}` : ""}.`);
      if (x.senza.length) {
        note.push(`${x.fonti.length ? `Per ${plurale(x.senza.length, "modello aperto", "modelli aperti")} non c'è` : "Non c'è"} una ${nome} salvata: controllo non eseguito.`);
      }
      if (f === "verifica.ids" && x.fonti.length) note.push("Una verifica salvata conserva gli elementi da correggere, non l'elenco di quelli a posto.");
    }
    sostituisci(this.#note, note.map((t) => h("p", { class: "nota" }, t)));
  }
  #scegli(i: number, isola: boolean): void {
    const v = (this.c.scena.colorazioneScelta?.voci as VoceLente[] | undefined)?.find((x) => x.regola === i);
    if (!v?.quanti) return avviso("Nessun elemento ha questo colore.");
    if (isola) {
      this.c.scena.isola(v.elementi);
      void this.c.inquadra(v.elementi);
    } else this.c.scena.seleziona(new Map(v.elementi));
  }

  // ---- salvataggio -----------------------------------------------------------------------------------------
  #duplica(l: Aperta): void {
    this.#lente = { id: null, titolo: `${l.titolo} (copia)`, descrizione: l.descrizione, salvata: null, modificata: true, dati: structuredClone(l.dati) };
    this.#disegna();
    void this.#applica();
  }
  #completa(l: Aperta): DatiLente | null {
    try {
      return controllaDati(l.dati);
    } catch (e) {
      avviso(messaggioErrore(e), "errore");
      return null;
    }
  }
  #chiediDati(l: Aperta, esistente: boolean): void {
    const dati = this.#completa(l);
    if (!dati) return;
    const titolo = h("input", { type: "text", value: l.titolo, maxlength: "255", autofocus: true });
    const descrizione = h("input", { type: "text", value: l.descrizione ?? "", maxlength: "2000" });
    let condivisa = (esistente && l.salvata?.condivisa) || false;
    const sede = this.c.sede == null ? null : Number(this.c.sede);
    const dove = scelta([{ valore: "ente", testo: "Tutto l'ente" }, ...(sede == null ? [] : [{ valore: "sede", testo: "Solo questa sede" }])],
      esistente && l.salvata?.sede_id != null ? "sede" : "ente", () => undefined);
    const corpo = () => ({ titolo: titolo.value.trim(), descrizione: descrizione.value.trim() || null, condivisa, dati,
      sede_id: dove.value === "sede" ? (esistente ? l.salvata?.sede_id ?? sede : sede) : null });
    finestra(esistente ? "Titolo e condivisione" : "Salva la lente", [campo("Titolo", titolo), campo("Descrizione (facoltativa)", descrizione),
      campo("Vale per", dove), interruttore("Condivisa con gli altri utenti", condivisa, (v) => (condivisa = v))], (chiudi) => [
      pulsante({ testo: "Annulla", tipo: "testo", su: chiudi }),
      pulsante({ testo: "Salva", tipo: "pieno", su: () => {
        const x = corpo();
        if (!x.titolo) return titolo.focus();
        chiudi();
        void this.#scrivi(l, () => (esistente ? api.cambiaLente(l.id!, x) : api.salvaLente(x)));
      } }),
    ]);
    titolo.select();
  }
  #aggiornaSalvata(l: Aperta): Promise<void> {
    const dati = this.#completa(l);
    return dati ? this.#scrivi(l, () => api.cambiaLente(l.id!, { dati })) : Promise.resolve();
  }
  async #scrivi(l: Aperta, f: () => Promise<LenteSalvata>): Promise<void> {
    try {
      const x = await f();
      this.#salvate = [...this.#salvate.filter((y) => y.id !== x.id), x].sort((a, b) => a.titolo.localeCompare(b.titolo, "it"));
      avviso("Lente salvata.");
      if (this.#lente !== l) return;
      this.#lente = { id: x.id, titolo: x.titolo, descrizione: x.descrizione ?? null, dati: controllaDati(x.dati), salvata: x, modificata: false };
      this.#disegna();
      await this.#applica();
    } catch (e) {
      avviso(`Lente non salvata: ${messaggioErrore(e)}`, "errore");
    }
  }
  async #togli(x: LenteSalvata): Promise<void> {
    try {
      await api.togliLente(x.id);
      this.#salvate = this.#salvate.filter((y) => y.id !== x.id);
      this.#disegna();
    } catch (e) {
      avviso(`Lente non eliminata: ${messaggioErrore(e)}`, "errore");
    }
  }
}
const nomeFuori = (k: string): string => `${nomeLente(k)} (non in questi modelli)`;
function completo(f: Filtro): boolean {
  try {
    condizione(f, true);
    return true;
  } catch {
    return false;
  }
}
