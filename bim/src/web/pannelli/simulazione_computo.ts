import type { Attivita } from "../dati/simulazione";
import { apiSimulazione as api, type CambioAttivita, type RigaProposta } from "../dati/simulazione_api";
import { finestra, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, plurale, sostituisci } from "../ui/dom";

interface Opzioni {
  contratto: number;
  versioni: string[];
  attivita: Attivita[];
  /** hanno già elementi: gli altri si aggiungono */
  collegate: Set<string>;
  applica: (voci: CambioAttivita[]) => Promise<boolean>;
}

/** Gli elementi misurati nel computo, categoria per categoria, con l'attività che ha lo stesso nome: si conferma, si cambia o si lascia fuori. */
export function chiediDalComputo(o: Opzioni): void {
  const corpo = h("div", { class: "pila", "aria-live": "polite" }, h("p", { class: "nota" }, "Cerco i computi…"));
  let bozza = "";
  let per: "categorie" | "capitoli" = "categorie";
  let righe: { r: RigaProposta; a: string }[] = [];
  let giro = 0;
  const usa = pulsante({ testo: "Collega", tipo: "pieno", disabilitato: true, su: () => void conferma() });
  const chiudi = finestra("Elementi dal computo", [corpo], (c) => [pulsante({ testo: "Annulla", tipo: "testo", su: c }), usa]);
  corpo.closest("dialog")?.classList.add("sim-finestra");
  const sbaglio = (e: unknown) => sostituisci(corpo, h("p", { class: "errore-riga", role: "alert" }, messaggioErrore(e)));
  const pronta = () => { usa.disabled = !righe.some((x) => x.a); };

  const conferma = async () => {
    // due categorie possono finire nella stessa attività
    const per_ = new Map<string, Map<string, Set<string>>>();
    for (const { r, a } of righe) if (a) for (const m of r.modelli) {
      if (!per_.has(a)) per_.set(a, new Map());
      const v = per_.get(a)!;
      if (!v.has(m.versione)) v.set(m.versione, new Set());
      for (const g of m.guid) v.get(m.versione)!.add(g);
    }
    usa.disabled = true;
    if (await o.applica([...per_].map(([attivita_id, v]) => ({ attivita_id, elementi: [...v].map(([versione, g]) => ({ versione, aggiungi: [...g] })) })))) chiudi();
    else usa.disabled = false;
  };
  const leggi = async (testa: HTMLElement, dove: HTMLElement) => {
    const mio = ++giro;
    righe = [];
    pronta();
    sostituisci(dove, h("p", { class: "nota" }, "Leggo le misure…"));
    try {
      const p = await api.proposta(o.contratto, o.versioni, bozza, per);
      if (mio !== giro || !testa.isConnected) return;
      righe = p.righe.map((r) => ({ r, a: r.elementi ? r.attivita_id ?? "" : "" }));
      sostituisci(dove, righe.length ? h("ul", { class: "elenco" }, righe.map((x) => h("li", { class: "sim-perso" }, h("div", null, h("strong", null, x.r.gruppo),
        h("p", { class: "nota" }, [plurale(x.r.elementi, "elemento", "elementi"), x.r.non_trovati && `${x.r.non_trovati} non più nel modello`,
          x.r.detrazioni && plurale(x.r.detrazioni, "detrazione lasciata fuori", "detrazioni lasciate fuori"), x.r.motivo].filter(Boolean).join(" · ")),
        x.r.elementi > 0 && scelta([{ valore: "", testo: "Non collegare" }, ...o.attivita.map((a) => ({ valore: a.id, testo: `${a.codice} ${a.nome}${o.collegate.has(a.id) ? " (ha già elementi)" : ""}` }))], x.a,
          (v) => { x.a = v; pronta(); }, `Attività per ${x.r.gruppo}`))))) : h("p", { class: "vuoto" }, "Il computo non ha misure prese da questi modelli."));
      pronta();
    } catch (e) {
      if (mio === giro) sostituisci(dove, h("p", { class: "errore-riga", role: "alert" }, messaggioErrore(e)));
    }
  };
  void api.computi(o.contratto, o.versioni).then(({ computi, altri }) => {
    if (!computi.length) {
      return sostituisci(corpo, h("p", null, "Nessun computo del contratto ha misure prese dai modelli aperti. Si mettono in Contabilità → Computi e SAL, con «Dal modello IFC»."),
        altri > 0 && h("p", { class: "nota" }, `${plurale(altri, "computo ha", "computi hanno")} solo misure scritte a mano o di altri modelli.`));
    }
    bozza = computi[0].id;
    const dove = h("div");
    const testa = h("div", { class: "azioni" }, scelta(computi.map((c) => ({ valore: c.id, testo: c.titolo })), bozza, (v) => { bozza = v; void leggi(testa, dove); }, "Computo"),
      scelta([{ valore: "categorie", testo: "Per categoria" }, { valore: "capitoli", testo: "Per capitolo" }], per, (v) => { per = v; void leggi(testa, dove); }, "Raggruppa"));
    sostituisci(corpo, testa, h("p", { class: "nota" }, "L'attività proposta è quella con lo stesso nome: controlla prima di collegare."), dove);
    void leggi(testa, dove);
  }).catch(sbaglio);
}
