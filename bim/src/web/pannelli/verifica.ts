import { api } from "../api";
import type { SpecificaIds } from "../adattatore/ids";
import { nomeClasse } from "../dati/classi_it";
import { aggiungi, type Insieme, quanti } from "../dati/modello";
import { nomeCampo } from "../dati/valori";
import { COPPIA, type VoceLegenda } from "../dati/scena";
import { invia } from "../messaggi";
import type { EsitoClash, EsitoIds, GruppoEsiti, IdsArchiviato, RiepilogoIds, RiepilogoSpecifica, Verifica } from "../tipi";
import { h, messaggioErrore, numero, plurale, sostituisci } from "../ui/dom";
import { icona } from "../ui/icone";
import { ListaVirtuale } from "../ui/lista";
import { avviso, campo, finestra, pulsante, scelta } from "../ui/comuni";
import { legenda } from "./colora";
import type { Contesto, Pannello } from "./contesto";

const BENE = "#008a17";
const MALE = "#d03238";
const CONFRONTO = { aggiunto: "#008a17", tolto: "#d03238", modificato: "#f2a600" } as const;
type Cambio = keyof typeof CONFRONTO;
const NOMI_CAMBIO: Record<Cambio, string> = { aggiunto: "Aggiunti", tolto: "Tolti", modificato: "Modificati" };
const STATI: Record<string, string> = { nuovo: "nuovo", accettato: "accettato", risolto: "risolto", ignorato: "ignorato" };
const ESITI: Record<RiepilogoSpecifica["esito"], string> = {
  superata: "Superata", non_superata: "Non superata", non_applicabile: "Nessun elemento interessato", non_eseguita: "Non eseguita",
};
type Scheda = "ids" | "clash" | "confronto";

/** «Verifica»: IDS eseguiti qui (o sul server, se vengono dall'archivio), interferenze e confronti fra versioni eseguiti dal server. */
export class PannelloVerifica implements Pannello {
  readonly id = "verifica";
  readonly titolo = "Verifica";
  readonly largo = true;
  readonly elemento: HTMLElement;
  #schede: Record<Scheda, HTMLElement> = { ids: h("div", { class: "colonna" }), clash: h("div", { class: "colonna" }), confronto: h("div", { class: "colonna" }) };
  #bottoni = new Map<Scheda, HTMLButtonElement>();
  #scheda: Scheda = "ids";
  #verifiche: Verifica[] | null = null;
  /** la ricerca di interferenze avviata da qui, finché non è finita */
  #attesa: { id: string; titolo: string } | null = null;
  #clash = { a: "", b: "", tolleranza: "10" };

  // IDS
  #file = "";
  /** l'IDS aperto, se viene dall'archivio: solo così si può eseguire sul server */
  #archiviato: IdsArchiviato | null = null;
  #specifiche: SpecificaIds[] = [];
  #riepilogo: RiepilogoIds | null = null;
  #esiti: EsitoIds[] = [];
  /** controllati e senza errori in nessuna specifica */
  #aPosto: Insieme = new Map();
  #aperta = -1;
  #inCorso = "";
  #fermato = false;

  constructor(private readonly c: Contesto) {
    const nomi: Record<Scheda, string> = { ids: "IDS", clash: "Interferenze", confronto: "Confronto versioni" };
    this.elemento = h("div", { class: "pannello-corpo colonna" },
      h("div", { class: "schede", role: "tablist", "aria-label": "Tipo di verifica" },
        (Object.keys(nomi) as Scheda[]).map((s) => {
          const b = h("button", { type: "button", role: "tab", "aria-selected": s === this.#scheda, "data-guida": s === "ids" ? "verifica-ids" : s === "clash" ? "verifica-interferenze" : undefined, onclick: () => this.apriScheda(s) }, nomi[s]);
          this.#bottoni.set(s, b);
          return b;
        })),
      Object.values(this.#schede));
    c.scena.su("modelli", () => {
      // esiti di prima non valgono per modelli diversi
      if (this.#riepilogo && this.#riepilogo.versioni.some((v) => !c.scena.modelli.has(v))) {
        this.#riepilogo = null;
        this.#esiti = [];
        this.#disegnaIds();
      }
    });
    this.#disegnaIds();
    this.apriScheda("ids");
  }
  mostra(): void {
    this.apriScheda(this.#scheda);
  }
  nascondi(): void {
    // riaprendo il pannello si riparte dagli IDS: gli altri esiti si aprono di solito dal riquadro di AURA
    this.#scheda = "ids";
  }
  apriScheda(s: Scheda): void {
    this.#scheda = s;
    for (const [k, e] of Object.entries(this.#schede)) {
      e.hidden = k !== s;
      this.#bottoni.get(k as Scheda)!.setAttribute("aria-selected", String(k === s));
    }
    if (s !== "ids") void this.#elenco(s);
    else this.#disegnaIds();
  }

  // ---- IDS --------------------------------------------------------------------------------------
  #disegnaIds(): void {
    const e = this.#schede.ids;
    const scegli = h("input", { type: "file", accept: ".ids,.xml", class: "nascosto", tabindex: "-1", "aria-hidden": "true",
      onchange: () => { const f = scegli.files?.[0]; if (f) void this.#leggi(f); } });
    const r = this.#riepilogo;
    const falliti = this.#aperta >= 0 ? this.#esiti.filter((x) => x.chiave.startsWith(`s${this.#aperta}.`)) : [];
    sostituisci(e, scegli,
      h("div", { class: "azioni" },
        pulsante({ testo: "Dall'archivio", icona: "esplora", guida: "verifica-carica", tipo: this.#file ? "contorno" : "pieno", su: () => void this.#dallArchivio() }),
        pulsante({ testo: "Da un file", icona: "carica", tipo: "contorno", su: () => scegli.click() }),
        this.#specifiche.length > 0 && !this.#inCorso && pulsante({ testo: r ? "Ripeti" : "Esegui", tipo: r ? "contorno" : "pieno", su: () => void this.#esegui() }),
        this.#archiviato && !this.#inCorso && this.c.puoScrivere() && pulsante({ testo: "Esegui sul server", tipo: "tonale", su: () => void this.#sulServer() }),
        this.#inCorso && pulsante({ testo: "Ferma", tipo: "contorno", su: () => (this.#fermato = true) }),
        r && pulsante({ testo: "Colora", icona: "colora", tipo: "tonale", su: () => this.#coloraIds() }),
        r && this.c.puoScrivere() && pulsante({ testo: "Salva gli esiti", icona: "salva", tipo: "tonale", guida: "verifica-salva", su: () => void this.#salvaIds() })),
      !this.#file && h("p", { class: "vuoto" }, "Un IDS elenca le informazioni che un modello deve contenere. Il controllo si fa sui modelli aperti e gli esiti restano solo qui finché non li salvi. I pochi requisiti che qui restano «non eseguiti» li controlla il server, con «Esegui sul server»."),
      this.#file && h("p", { class: "nota" }, this.c.ids.titolo && this.c.ids.titolo !== this.#file ? `${this.c.ids.titolo} · ${this.#file}` : this.#file),
      this.#inCorso && h("p", { class: "nota", role: "status" }, this.#inCorso),
      !this.#archiviato && this.#specifiche.some((x) => x.limiti.length) && h("p", { class: "nota" },
        "Alcune specifiche le controlla solo il server: carica il file in «Verifica progetto» → «IDS» e scegli «Esegui»."),
      this.#specifiche.length > 0 && h("ul", { class: "specifiche", "data-guida": "verifica-specifiche" }, this.#specifiche.map((s, i) => {
        const x = r?.specifiche[i];
        const stato = x?.esito ?? "non_eseguita";
        return h("li", { class: `specifica ${stato}` },
          h("button", { type: "button", "aria-expanded": this.#aperta === i, disabled: !x?.falliti, onclick: () => {
            this.#aperta = this.#aperta === i ? -1 : i;
            this.#disegnaIds();
          } },
          h("span", { class: "segno" }, stato === "superata" ? icona("ok", 18) : stato === "non_superata" ? icona("attenzione", 18) : icona("altro", 18)),
          h("span", { class: "specifica-nome" }, s.nome,
            h("span", { class: "nota" }, x ? `${ESITI[stato]}${x.applicabili ? ` · ${numero(x.superati)} su ${plurale(x.applicabili, "elemento", "elementi")}` : ""}` : ESITI.non_eseguita),
            (s.descrizione || s.requisiti) && h("span", { class: "nota" }, s.descrizione || s.requisiti)),
          x?.falliti ? h("span", { class: "conta" }, numero(x.falliti)) : null),
          x?.nota ? h("p", { class: "nota" }, x.nota) : null);
      })),
      falliti.length > 0 && this.#listaElementi(falliti));
  }
  #listaElementi(falliti: EsitoIds[]): HTMLElement {
    const l: ListaVirtuale<EsitoIds> = new ListaVirtuale<EsitoIds>({
      altezza: 52, ruolo: "listbox", etichetta: "Elementi che non superano la specifica",
      riga: (x, i, attiva) => h("div", { class: "riga-esito", role: "option", "aria-selected": attiva, onclick: () => l.attivaRiga(i, false) },
        h("span", { class: "forte" }, x.nome, h("span", { class: "nota" }, ` ${nomeClasse(x.classe)}`)),
        h("span", { class: "nota", title: x.motivo }, x.motivo)),
      suAttiva: (x) => {
        if (!x) return;
        const s = this.c.scena.daRiferimenti([x]);
        this.c.scena.seleziona(s);
        void this.c.inquadra(s);
      },
    });
    l.imposta(falliti);
    return h("div", { class: "colonna riempi" },
      h("div", { class: "azioni" }, h("strong", null, plurale(falliti.length, "elemento da correggere", "elementi da correggere")),
        pulsante({ testo: "Isola", tipo: "testo", su: () => {
          const s = this.c.scena.daRiferimenti(falliti);
          this.c.scena.isola(s);
          void this.c.inquadra(s);
        } })), l.elemento);
  }
  async #dallArchivio(): Promise<void> {
    let voci: IdsArchiviato[];
    try {
      voci = await api.idsArchivio();
    } catch (e) {
      return avviso(`Archivio degli IDS non letto: ${messaggioErrore(e)}`, "errore");
    }
    const chiudi = finestra("IDS dell'archivio", [voci.length
      ? h("ul", { class: "elenco" }, voci.map((v) => h("li", null,
          h("button", { type: "button", class: "voce", "data-ids": v.id, onclick: () => {
            chiudi();
            void this.#apri(async () => ({ xml: await api.idsXml(v.id), nome: v.titolo, archiviato: v }));
          } }, v.titolo, h("span", { class: "nota" }, [v.numero ? `versione ${v.numero}` : "", v.specifiche ? plurale(v.specifiche, "specifica", "specifiche") : "", v.nota ?? ""].filter(Boolean).join(" · "))))))
      : h("p", { class: "vuoto" }, "L'archivio è vuoto. Gli IDS si caricano in «Verifica progetto» → «IDS».")],
      (c) => [pulsante({ testo: "Annulla", tipo: "testo", su: c })]);
  }
  async #sulServer(): Promise<void> {
    const versioni = [...this.c.scena.modelli.keys()];
    if (!this.#archiviato) return;
    if (!versioni.length) return avviso("Apri prima un modello.", "errore");
    try {
      const r = await api.idsSulServer(this.#archiviato.id, versioni, this.c.sede);
      avviso("Verifica in coda sul server: gli esiti arrivano fra le verifiche della sede.");
      invia({ tipo: "verifica_avviata", verifiche: r.verifiche });
    } catch (e) {
      avviso(`Verifica non avviata: ${messaggioErrore(e)}`, "errore");
    }
  }
  #leggi(f: File): Promise<void> {
    return this.#apri(async () => {
      if (f.size > 20_000_000) throw new Error("il file supera 20 MB.");
      return { xml: await f.text(), nome: f.name, archiviato: null };
    });
  }
  async #apri(prendi: () => Promise<{ xml: string; nome: string; archiviato: IdsArchiviato | null }>): Promise<void> {
    try {
      const x = await prendi();
      this.#specifiche = this.c.ids.carica(x.xml);
      this.#file = x.nome;
      this.#archiviato = x.archiviato;
      this.#riepilogo = null;
      this.#esiti = [];
      this.#aperta = -1;
      this.#disegnaIds();
      if (this.c.scena.modelli.size) await this.#esegui();
    } catch (e) {
      this.#file = "";
      this.#archiviato = null;
      this.#specifiche = [];
      this.#riepilogo = null;
      this.#esiti = [];
      this.#disegnaIds();
      avviso(`IDS non letto: ${messaggioErrore(e)}`, "errore");
    }
  }
  async #esegui(): Promise<void> {
    const { scena, ids } = this.c;
    const versioni = [...scena.modelli.keys()];
    if (!versioni.length) return avviso("Apri prima un modello.", "errore");
    this.#fermato = false;
    this.#aperta = -1;
    const specifiche: RiepilogoSpecifica[] = [];
    const esiti: EsitoIds[] = [];
    const controllati: Insieme = new Map();
    for (const s of this.#specifiche) {
      const base = { nome: s.nome, descrizione: s.descrizione, requisiti: s.requisiti, applicabili: 0, superati: 0, falliti: 0 };
      if (this.#fermato) {
        specifiche.push({ ...base, esito: "non_eseguita", nota: "Verifica fermata prima di questa specifica." });
        continue;
      }
      if (s.limiti.length) {
        specifiche.push({ ...base, esito: "non_eseguita", nota: `Nel browser non si controllano ${s.limiti.join(", ")}: eseguila sul server.` });
        continue;
      }
      this.#inCorso = `Controllo ${s.indice + 1} di ${this.#specifiche.length}: ${s.nome}`;
      this.#disegnaIds();
      // lascia respirare l'interfaccia fra una specifica e l'altra
      await new Promise((r) => setTimeout(r, 0));
      // una specifica vale per le sue versioni di IFC: le altre non si controllano
      const adatte = versioni.filter((v) => {
        const schema = scena.modelli.get(v)!.schema.toUpperCase();
        return !schema || !s.versioniIfc.length || s.versioniIfc.some((x) => schemaUguale(x, schema));
      });
      if (!adatte.length) {
        specifiche.push({ ...base, esito: "non_eseguita", nota: `Vale per ${s.versioniIfc.join(", ")}: i modelli aperti hanno uno schema diverso.` });
        continue;
      }
      try {
        const x = await ids.esegui(s.indice, adatte);
        let falliti = 0;
        for (const e of x.elementi) {
          const m = scena.modelli.get(e.versione)!;
          const i = m.posizione(e.id);
          if (i !== undefined) aggiungi(controllati, e.versione, i);
          const el = i === undefined ? null : m.elementi[i];
          const motivi = [...e.motivi, ...vuote(el?.pset, s.presenza)];
          if (e.superato && !motivi.length) continue;
          falliti++;
          const guid = el?.guid || e.guid;
          esiti.push({
            chiave: `s${s.indice}.${guid || e.id}`, specifica: s.nome, versione: e.versione, id: e.id, guid,
            classe: el?.classe ?? "", nome: i === undefined ? `#${e.id}` : m.nome(i), superato: false, motivi,
            motivo: motivi.join("; ") || "Requisito non rispettato",
          });
        }
        specifiche.push({
          ...base, applicabili: x.applicabili, falliti, superati: s.vietata ? 0 : x.applicabili - falliti,
          esito: !x.superata || falliti ? "non_superata" : x.applicabili || s.vietata ? "superata" : "non_applicabile",
          nota: [
            adatte.length < versioni.length && (versioni.length - adatte.length === 1
              ? "Un modello ha uno schema diverso e non è stato controllato."
              : `${versioni.length - adatte.length} modelli hanno uno schema diverso e non sono stati controllati.`),
            !x.superata && !falliti && (x.applicabili ? "Sono presenti elementi che la specifica vieta." : "La specifica richiede almeno un elemento, ma nel modello non ce n'è."),
          ].filter(Boolean).join(" ") || undefined,
        });
      } catch (e) {
        specifiche.push({ ...base, esito: "non_eseguita", nota: `Controllo non riuscito: ${messaggioErrore(e)}` });
      }
    }
    this.#inCorso = "";
    this.#esiti = esiti;
    for (const [id, s] of scena.daRiferimenti(esiti)) for (const i of s) controllati.get(id)?.delete(i);
    this.#aPosto = controllati;
    this.#riepilogo = {
      file: this.#file, titolo: ids.titolo || this.#file, versioni, specifiche,
      superate: specifiche.filter((s) => s.esito === "superata").length,
      non_superate: specifiche.filter((s) => s.esito === "non_superata").length,
      non_eseguite: specifiche.filter((s) => s.esito === "non_eseguita").length,
      elementi_falliti: new Set(esiti.map((e) => `${e.versione}/${e.id}`)).size,
    };
    this.#aperta = specifiche.findIndex((s) => s.falliti > 0);
    this.#disegnaIds();
    invia({ tipo: "ids", riepilogo: this.#riepilogo, esiti });
    this.#coloraIds();
  }
  #coloraIds(): void {
    if (!this.#riepilogo) return;
    const male = this.c.scena.daRiferimenti(this.#esiti);
    // gli elementi che nessuna specifica riguarda tengono il loro aspetto
    const voci: VoceLegenda[] = [
      { etichetta: "Requisiti rispettati", colore: BENE, elementi: this.#aPosto, quanti: quanti(this.#aPosto) },
      { etichetta: "Requisiti non rispettati", colore: MALE, elementi: male, quanti: quanti(male) },
    ];
    this.c.scena.colora({ origine: "ids", titolo: "esiti IDS", voci });
  }
  async #salvaIds(): Promise<void> {
    if (!this.#riepilogo) return;
    try {
      await api.salvaVerifica({ tipo: "ids", titolo: this.#riepilogo.titolo, versioni: this.#riepilogo.versioni, sede_id: this.c.sede,
        riepilogo: this.#riepilogo, esiti: this.#esiti });
      avviso("Esiti salvati fra le verifiche.");
    } catch (e) {
      avviso(`Esiti non salvati: ${messaggioErrore(e)}`, "errore");
    }
  }

  // ---- interferenze e confronti -------------------------------------------------------------------
  async #elenco(tipo: "clash" | "confronto"): Promise<void> {
    const e = this.#schede[tipo];
    if (e.dataset.aperta) return;
    if (tipo === "clash" && this.#attesa) return this.#disegnaAttesa();
    if (!this.#verifiche) sostituisci(e, h("p", { class: "nota" }, "Leggo le verifiche…"));
    try {
      this.#verifiche = await api.verifiche(this.c.sede);
    } catch (x) {
      sostituisci(e, h("p", { class: "errore-riga", role: "alert" }, `Verifiche non lette: ${messaggioErrore(x)}`));
      return;
    }
    const aperte = this.#verifiche.filter((v) => v.tipo === tipo);
    if (e.dataset.aperta || (tipo === "clash" && this.#attesa)) return; // intanto si è aperto altro
    sostituisci(e, tipo === "clash" && this.#nuovaClash(), aperte.length
      ? h("ul", { class: "elenco", "data-guida": "verifica-elenco" }, aperte.map((v) => h("li", null,
          h("button", { type: "button", class: "voce", onclick: () => void this.apriVerifica(v.id) }, v.titolo,
            h("span", { class: "nota" }, [v.creato_il ? new Date(v.creato_il).toLocaleDateString("it-IT") : "", descriviStato(v)].filter(Boolean).join(" · "))))))
      : h("p", { class: "vuoto" }, tipo === "clash"
        ? "Nessuna ricerca di interferenze su questa sede, finora."
        : "Nessun confronto fra versioni. Si avvia in BIM → Verifica progetto, con il pulsante «Nuova verifica»; qui se ne vedono gli esiti."));
  }
  /** Interferenze fra due dei modelli aperti; per scegliere le classi o cercare distanze c'è «Nuova verifica» nell'app. */
  #nuovaClash(): HTMLElement | null {
    const modelli = [...this.c.scena.modelli.values()].map((m) => ({ valore: m.id, testo: m.titolo }));
    if (!this.c.puoScrivere() || !modelli.length) return null;
    const c = this.#clash;
    const c_e = (id: string) => modelli.some((m) => m.valore === id);
    if (!c_e(c.a)) c.a = modelli[0].valore;
    if (!c_e(c.b)) c.b = (modelli.find((m) => m.valore !== c.a) ?? modelli[0]).valore;
    const t = h("input", { type: "number", min: "0", step: "1", value: c.tolleranza, oninput: () => (c.tolleranza = t.value) });
    return h("div", { class: "colonna nuova-verifica" },
      campo("Elementi di", scelta(modelli, c.a, (v) => (c.a = v))),
      campo("contro elementi di", scelta(modelli, c.b, (v) => (c.b = v))),
      campo("Tolleranza (mm)", t, "Le compenetrazioni più piccole non si segnalano"),
      h("div", { class: "azioni" }, pulsante({ testo: "Cerca le interferenze", icona: "verifica", tipo: "pieno", su: () => void this.#avviaClash() })));
  }
  async #avviaClash(): Promise<void> {
    const { a, b, tolleranza } = this.#clash;
    const mm = Number(tolleranza);
    if (tolleranza.trim() === "" || !Number.isFinite(mm) || mm < 0) return avviso("La tolleranza è un numero di millimetri.", "errore");
    const versioni = a === b ? [a] : [a, b];
    const nome = (id: string) => this.c.scena.modelli.get(id)?.titolo ?? id;
    const titolo = a === b ? nome(a) : `${nome(a)} / ${nome(b)}`;
    this.#attesa = { id: "", titolo };
    this.#disegnaAttesa();
    try {
      const v = await api.salvaVerifica({
        tipo: "clash", titolo, sede_id: this.c.sede, versioni,
        parametri: {
          tipo: "rigido", tolleranza_mm: mm, escludi_stesso_elemento: true,
          gruppi: { a: { modelli: [0], filtro: { classi: [] } }, b: { modelli: [versioni.length - 1], filtro: { classi: [] } } },
        },
      });
      this.#attesa = { id: v.id, titolo };
      invia({ tipo: "verifica", id: v.id });
      await this.#aspetta(v.id);
    } catch (e) {
      this.#attesa = null;
      avviso(`Ricerca non avviata: ${messaggioErrore(e)}`, "errore");
      void this.#elenco("clash");
    }
  }
  /** Ogni due secondi, finché il server non ha finito; un errore di rete passeggero non ferma l'attesa. */
  async #aspetta(id: string): Promise<void> {
    for (let errori = 0; this.#attesa?.id === id; ) {
      await new Promise((r) => setTimeout(r, 2000));
      let v: Verifica | undefined;
      try {
        v = (await api.verifiche(this.c.sede)).find((x) => x.id === id);
        errori = 0;
      } catch (e) {
        if (++errori < 5) continue;
        throw e;
      }
      if (v && (v.stato === "in_coda" || v.stato === "in_corso")) continue;
      if (this.#attesa?.id !== id) return;
      this.#attesa = null;
      if (v?.stato === "pronto") {
        if (this.c.aperto() === this.id && this.#scheda === "clash") return this.apriVerifica(id);
        avviso("La ricerca delle interferenze è finita: gli esiti sono in Verifica → Interferenze.");
      } else avviso(`Ricerca non riuscita${v?.errore ? `: ${v.errore}` : "."}`, "errore");
      if (this.#scheda === "clash") void this.#elenco("clash");
      return;
    }
  }
  #disegnaAttesa(): void {
    sostituisci(this.#schede.clash, h("p", { class: "nota", role: "status" }, `Cerco le interferenze: ${this.#attesa?.titolo ?? ""}. Di solito basta meno di un minuto; intanto puoi continuare a lavorare.`));
  }
  async apriVerifica(id: string): Promise<void> {
    try {
      const v = await api.verifica(id);
      if (v.tipo === "ids" || v.tipo === "dati") return avviso("Gli esiti di questa verifica si vedono nella scheda «Verifica progetto».");
      this.#schede[v.tipo].dataset.aperta = v.id;
      this.apriScheda(v.tipo);
      if (v.tipo === "clash") this.#mostraClash(v);
      else this.#mostraConfronto(v);
    } catch (e) {
      avviso(`Verifica non aperta: ${messaggioErrore(e)}`, "errore");
    }
  }
  #testa(v: Verifica, tipo: "clash" | "confronto"): HTMLElement[] {
    const mancano = (v.versioni ?? []).filter((x) => !this.c.scena.modelli.has(x)).length;
    return [
      h("div", { class: "azioni" }, pulsante({ testo: "Tutte le verifiche", tipo: "testo", su: () => {
        delete this.#schede[tipo].dataset.aperta;
        this.c.scena.vistaNormale();
        this.c.scena.fantasma(null);
        this.c.scena.colora(null);
        void this.#elenco(tipo);
      } })),
      h("h3", null, v.titolo),
      ...(mancano ? [h("p", { class: "errore-riga", role: "alert" },
        `${plurale(mancano, "modello di questa verifica non è aperto", "modelli di questa verifica non sono aperti")} nella versione controllata: alcuni elementi non si possono mostrare. La versione si sceglie in AURA, da «Modelli» sopra il visualizzatore.`)] : []),
    ];
  }
  #versione(v: Verifica, x: { modello?: string | number; versione?: string }): string {
    if (x.versione) return x.versione;
    return typeof x.modello === "number" ? v.versioni?.[x.modello] ?? "" : String(x.modello ?? "");
  }
  #mostraClash(v: Verifica): void {
    const esiti = (Array.isArray(v.esiti) ? v.esiti : []) as EsitoClash[];
    const incerte = Number(v.riepilogo?.incerte) || 0;
    const l: ListaVirtuale<EsitoClash> = new ListaVirtuale<EsitoClash>({
      altezza: 72, ruolo: "listbox", etichetta: "Interferenze trovate", vuoto: "Nessuna interferenza trovata.",
      riga: (x, i, attiva) => h("div", { class: "riga-esito", role: "option", "aria-selected": attiva, onclick: () => l.attivaRiga(i, false) },
        h("span", null, h("i", { class: "tinta", style: `background:${COPPIA[0]}` }), etichetta(x.a)),
        h("span", null, h("i", { class: "tinta", style: `background:${COPPIA[1]}` }), etichetta(x.b)),
        h("span", { class: "nota" }, descriviClash(x), x.riportata ? " · non riprovata" : "",
          x.stato && x.stato !== "nuovo" ? h("span", { class: "etichetta" }, STATI[x.stato] ?? x.stato) : null)),
      suAttiva: (x) => x && this.#vaiCoppia(v, x),
    });
    l.imposta(esiti);
    const conta = h("strong", null, plurale(esiti.length, "interferenza", "interferenze"));
    const scegliGruppo = (g: GruppoEsiti | null) => {
      const chiavi = g && new Set(g.chiavi);
      l.imposta(chiavi ? esiti.filter((x) => chiavi.has(x.chiave)) : esiti);
      sostituisci(conta, chiavi ? `${numero(l.righe.length)} di ${plurale(esiti.length, "interferenza", "interferenze")}` : plurale(esiti.length, "interferenza", "interferenze"));
      if (g) this.#vaiGruppo(v, g, l.righe);
      else this.c.scena.vistaNormale();
    };
    sostituisci(this.#schede.clash, this.#testa(v, "clash"),
      esiti.length > 1 && this.#gruppi(v, scegliGruppo),
      h("div", { class: "azioni" }, conta,
        pulsante({ testo: "Precedente", tipo: "contorno", su: () => l.attivaRiga(Math.max(0, l.attiva - 1)) }),
        pulsante({ testo: "Successiva", tipo: "contorno", guida: "verifica-successiva", su: () => l.attivaRiga(Math.min(l.righe.length - 1, l.attiva + 1)) }),
        pulsante({ testo: "Vista normale", tipo: "testo", su: () => this.c.scena.vistaNormale() })),
      incerte > 0 && h("p", { class: "errore-riga", role: "note" }, icona("attenzione", 18),
        h("span", null, incerte === 1 ? "1 contatto complesso esaminato a campione: controllalo a mano" : `${numero(incerte)} contatti complessi esaminati a campione: controllali a mano`)),
      l.elemento);
  }
  /** «Raggruppa per»: i gruppi li fa il server; scelto un gruppo, l'elenco sotto mostra solo le sue interferenze. */
  #gruppi(v: Verifica, scegli: (g: GruppoEsiti | null) => void): HTMLElement {
    type Criterio = "" | "elemento" | "vicinanza" | "piano";
    let criterio: Criterio = "";
    let richiesta = 0;
    const distanza = h("input", { type: "number", min: "0.1", max: "100", step: "0.1", value: "1", "aria-label": "Distanza in metri", onchange: () => void leggi() });
    const metri = h("label", { class: "campo", hidden: true }, h("span", { class: "campo-nome" }, "Distanza (m)"), distanza);
    const righe: ListaVirtuale<GruppoEsiti> = new ListaVirtuale<GruppoEsiti>({
      altezza: 48, ruolo: "listbox", etichetta: "Gruppi di interferenze", vuoto: "Nessun gruppo.",
      riga: (g, i, attiva) => h("div", { class: "riga-esito", role: "option", "aria-selected": attiva, onclick: () => righe.attivaRiga(i, false) },
        h("span", { title: g.titolo }, g.titolo),
        h("span", { class: "nota" }, plurale(g.conteggio, "interferenza", "interferenze"),
          g.peggiore_mm != null && g.peggiore_mm < 0 ? `, fino a ${numero(-g.peggiore_mm, 1)} mm` : "")),
      suAttiva: (g) => g && scegli(g),
    });
    const nota = h("p", { class: "nota", role: "status", hidden: true });
    righe.elemento.hidden = true;
    const leggi = async (): Promise<void> => {
      const n = ++richiesta;
      metri.hidden = criterio !== "vicinanza";
      righe.elemento.hidden = nota.hidden = !criterio;
      righe.imposta([]);
      scegli(null);
      if (!criterio) return;
      nota.textContent = "Raggruppo…";
      try {
        const g = await api.gruppiEsiti(v.id, criterio, distanza.value || "1");
        if (n !== richiesta) return;
        nota.textContent = `${plurale(g.length, "gruppo", "gruppi")}: sceglierne uno mostra le sue interferenze`;
        righe.imposta(g);
      } catch (e) {
        if (n === richiesta) nota.textContent = `Gruppi non letti: ${messaggioErrore(e)}`;
      }
    };
    righe.elemento.classList.add("lista-gruppi");
    return h("div", { class: "colonna gruppi-esiti" },
      h("label", { class: "campo" }, h("span", { class: "campo-nome" }, "Raggruppa per"),
        scelta<Criterio>([{ valore: "", testo: "Nessun gruppo" }, { valore: "elemento", testo: "Elemento in comune" },
          { valore: "vicinanza", testo: "Vicinanza" }, { valore: "piano", testo: "Piano" }], "", (x) => { criterio = x; void leggi(); }, "Raggruppa per")),
      metri, nota, righe.elemento);
  }
  #vaiGruppo(v: Verifica, g: GruppoEsiti, esiti: readonly EsitoClash[]): void {
    const comune = g.elemento?.guid;
    const uno: { versione: string; guid: string }[] = [];
    const altri: typeof uno = [];
    // l'elemento in comune di un colore e gli altri dell'altro; senza, i due lati delle interferenze
    for (const x of esiti) {
      for (const [lato, primo] of [[x.a, comune ? x.a.guid === comune : true], [x.b, x.b.guid === comune]] as const) {
        (primo ? uno : altri).push({ versione: this.#versione(v, lato), guid: lato.guid });
      }
    }
    const insiemi = [uno, altri].map((r) => this.c.scena.daRiferimenti(r)).filter((s) => quanti(s) > 0);
    if (!insiemi.length) return avviso("Gli elementi di questo gruppo non sono nei modelli aperti.");
    void this.c.primoPiano(insiemi);
  }
  #vaiCoppia(v: Verifica, x: EsitoClash): void {
    const { scena } = this.c;
    const a = scena.daRiferimenti([{ versione: this.#versione(v, x.a), guid: x.a.guid }]);
    const b = scena.daRiferimenti([{ versione: this.#versione(v, x.b), guid: x.b.guid }]);
    if (!quanti(a) && !quanti(b)) return avviso("Gli elementi di questa interferenza non sono nei modelli aperti.");
    void this.c.primoPiano([a, b]);
  }
  #mostraConfronto(v: Verifica): void {
    const { scena } = this.c;
    const cambi = leggiCambi(v.esiti);
    const [prima, dopo] = v.versioni ?? [];
    const insiemi: Record<Cambio, Insieme> = { aggiunto: new Map(), tolto: new Map(), modificato: new Map() };
    for (const x of cambi) {
      const dove = x.cambio === "tolto" ? prima : dopo;
      for (const [id, s] of scena.daRiferimenti([{ versione: dove, guid: x.guid }])) for (const i of s) aggiungi(insiemi[x.cambio], id, i);
    }
    const voci = (Object.keys(CONFRONTO) as Cambio[]).map((k) => {
      const s = scena.espandi(insiemi[k]);
      return { etichetta: NOMI_CAMBIO[k], colore: CONFRONTO[k], elementi: s, quanti: cambi.filter((x) => x.cambio === k).length };
    });
    const colora = () => {
      scena.colora({ origine: "confronto", titolo: "confronto fra versioni", voci });
      // della versione vecchia si guardano solo gli elementi tolti: il resto coprirebbe la nuova
      const fuoco: Insieme = new Map();
      for (const x of voci) for (const [id, s] of x.elementi) for (const i of s) aggiungi(fuoco, id, i);
      scena.fantasma(fuoco);
    };
    const l: ListaVirtuale<(typeof cambi)[number]> = new ListaVirtuale({
      altezza: 52, ruolo: "listbox", etichetta: "Elementi cambiati", vuoto: "Le due versioni hanno gli stessi elementi.",
      riga: (x, i, attiva) => h("div", { class: "riga-esito", role: "option", "aria-selected": attiva, onclick: () => l.attivaRiga(i, false) },
        h("span", null, h("i", { class: "tinta", style: `background:${CONFRONTO[x.cambio]}` }), x.nome || x.guid,
          h("span", { class: "nota" }, ` ${nomeClasse(x.classe)}`)),
        h("span", { class: "nota", title: x.dettaglio }, x.dettaglio || NOMI_CAMBIO[x.cambio].slice(0, -1) + "o")),
      suAttiva: (x) => {
        if (!x) return;
        const s = scena.daRiferimenti([{ versione: x.cambio === "tolto" ? prima : dopo, guid: x.guid }]);
        if (!quanti(s)) return avviso("L'elemento non è nei modelli aperti.");
        scena.seleziona(s);
        void this.c.inquadra(s);
      },
    });
    l.imposta(cambi);
    sostituisci(this.#schede.confronto, this.#testa(v, "confronto"), legenda(this.c, voci),
      h("div", { class: "azioni" }, pulsante({ testo: "Mostra i colori", tipo: "tonale", su: colora }),
        pulsante({ testo: "Vista normale", tipo: "testo", su: () => { scena.fantasma(null); scena.colora(null); } })), l.elemento);
    colora();
  }
}

/** Proprietà richieste e scritte nel modello ma senza valore: la libreria le accetta. */
function vuote(pset: Record<string, Record<string, unknown>> | undefined, presenza: SpecificaIds["presenza"]): string[] {
  const fuori: string[] = [];
  for (const { gruppi, nomi } of presenza) {
    const sue = gruppi.flatMap((g) => nomi.filter((n) => pset?.[g] && n in pset[g]).map((n) => pset![g][n]));
    if (sue.length && sue.every((v) => v === null)) fuori.push(`Proprietà «${nomi.length > 1 ? `uno fra ${nomi.join(", ")}` : nomi[0]}», valore: non presente`);
  }
  return fuori;
}
function descriviClash(x: EsitoClash): string {
  if (x.tipo === "duplicati") return "stesso posto e stessa forma: probabile doppione";
  if (x.distanza_mm == null) return "";
  const mm = `${numero(Math.abs(x.distanza_mm), 1)} mm`;
  if (x.tipo === "distanza" && x.distanza_mm > 0) return `distano ${mm}`;
  return x.distanza_mm === 0 ? "si toccano" : `si compenetrano di ${mm}`;
}
const schemaUguale = (ids: string, schema: string): boolean => {
  const a = ids.toUpperCase();
  if (a.startsWith("IFC4X3")) return schema.startsWith("IFC4X3");
  if (a === "IFC4") return schema === "IFC4" || schema.startsWith("IFC4_") || schema.startsWith("IFC4X1") || schema.startsWith("IFC4X2");
  return schema.startsWith(a);
};
const etichetta = (x: { nome?: string; classe?: string; guid: string }) =>
  `${x.nome || x.guid}${x.classe ? ` (${nomeClasse(x.classe)})` : ""}`;
function descriviStato(v: Verifica): string {
  if (v.stato === "in_coda") return "in coda";
  if (v.stato === "in_corso") return "in corso";
  if (v.stato === "errore") return "non riuscita";
  const n = (v.riepilogo ?? {}) as Record<string, unknown>;
  if (typeof n.trovati === "number") return plurale(n.trovati, "interferenza", "interferenze");
  return "";
}
/** Gli esiti di un confronto: elenco con il tipo di cambiamento, oppure tre elenchi separati. */
function leggiCambi(esiti: unknown): { cambio: Cambio; guid: string; nome: string; classe: string; dettaglio: string }[] {
  const r: ReturnType<typeof leggiCambi> = [];
  const metti = (cambio: Cambio, x: Record<string, unknown>) => {
    const el = (typeof x.elemento === "object" && x.elemento ? x.elemento : x) as Record<string, unknown>;
    const c = x.campi ?? x.modifiche ?? x.cambiamenti ?? x.proprieta ?? x.differenze;
    const nomi = Array.isArray(c)
      ? c.map((k) => (typeof k === "string" ? k : descriviCambio(k as Record<string, unknown>)))
      : c && typeof c === "object" ? Object.keys(c) : [];
    r.push({ cambio, guid: String(el.guid ?? x.guid ?? ""), nome: String(el.nome ?? ""), classe: String(el.classe ?? ""), dettaglio: nomi.join("; ") });
  };
  const quale = (s: unknown): Cambio | null => {
    const t = String(s ?? "").toLowerCase();
    return t.startsWith("aggiunt") ? "aggiunto" : t.startsWith("tolt") || t.startsWith("elimin") ? "tolto" : t.startsWith("modific") ? "modificato" : null;
  };
  if (Array.isArray(esiti)) {
    for (const x of esiti as Record<string, unknown>[]) {
      const c = quale(x.tipo) ?? quale(x.cambio) ?? quale(x.esito) ?? quale(x.stato);
      if (c) metti(c, x);
    }
  } else if (esiti && typeof esiti === "object") {
    for (const [k, l] of Object.entries(esiti)) {
      const c = quale(k);
      if (c && Array.isArray(l)) for (const x of l) metti(c, typeof x === "string" ? { guid: x } : x);
    }
  }
  return r;
}
function descriviCambio(k: Record<string, unknown>): string {
  const campo = String(k.campo ?? k.nome ?? k.proprieta ?? "");
  if (campo === "box") return "Posizione o ingombro";
  if (campo.startsWith("geometria.")) return `Forma (${campo.slice(10)})`;
  const nome = nomeCampo(campo);
  const a = k.prima ?? k.da;
  const b = k.dopo ?? k.a;
  const t = (v: unknown) => (v == null || v === "" ? "vuoto" : typeof v === "object" ? "…" : String(v));
  return a === undefined && b === undefined ? nome : `${nome}: ${t(a)} → ${t(b)}`;
}
