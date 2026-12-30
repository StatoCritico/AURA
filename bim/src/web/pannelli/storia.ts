import { api, type RigaStoria, type StoriaElemento } from "../api";
import { h, messaggioErrore, sostituisci } from "../ui/dom";
import { finestra, pulsante } from "../ui/comuni";
import { valoreLeggibile } from "./proprieta";

const ESITI: Record<RigaStoria["esito"], string> = {
  presente: "Già presente", aggiunto: "Aggiunto", modificato: "Modificato", invariato: "Senza modifiche", tolto: "Tolto",
  assente: "Non c'è", non_letta: "Versione non letta",
};
const CAMPI: Record<string, string> = {
  classe: "Classe", tipo: "Tipo", tipo_predefinito: "Tipo predefinito", nome: "Nome", nome_lungo: "Nome esteso", descrizione: "Descrizione",
  codice: "Codice", piano: "Piano", materiali: "Materiali", classificazioni: "Classificazioni", box: "Posizione o ingombro",
  "geometria.volume": "Volume della geometria", "geometria.area": "Area della geometria",
};
export const nomeCampo = (c: string): string => CAMPI[c] ?? c.replace(/^pset\./, "").replace(/^quantita\./, "Quantità ");

const classificazioni = (v: unknown): string =>
  (Array.isArray(v) ? v as { codice?: string; nome?: string }[] : []).map((x) => x.codice ?? x.nome).filter(Boolean).join(", ") || "–";
/** Il riquadro è una serie di coordinate: si dice solo che è cambiato. */
function valori(c: { campo: string; prima: unknown; dopo: unknown }): string {
  if (c.campo === "box") return "cambiata";
  const testo = c.campo === "classificazioni" ? classificazioni : valoreLeggibile;
  return `${testo(c.prima)} → ${testo(c.dopo)}`;
}

const giorno = (iso: string): string => new Date(iso).toLocaleDateString("it-IT");

function riga(r: RigaStoria): HTMLElement {
  const v = r.versione;
  return h("li", { class: `storia-${r.esito}` },
    h("strong", null, `Versione ${v.numero} – ${ESITI[r.esito]}`),
    h("p", { class: "nota" }, [giorno(v.creato_il), v.creato_da, v.nota].filter(Boolean).join(" · ")),
    // una versione in mezzo non letta: si dice rispetto a quale si è confrontato
    r.da_versione != null && r.da_versione !== v.numero - 1 && ["modificato", "invariato", "aggiunto", "tolto"].includes(r.esito)
      && h("p", { class: "nota" }, `Rispetto alla versione ${r.da_versione}`),
    r.motivo && h("p", { class: "nota" }, r.motivo),
    r.campi.length > 0 && h("table", { class: "proprieta" }, h("tbody", null,
      r.campi.map((c) => h("tr", null, h("th", { scope: "row" }, nomeCampo(c.campo)), h("td", null, valori(c)))))));
}

/** In quali versioni del modello c'è l'elemento e che cosa è cambiato (GET /elementi/<guid>/storia). */
export function apriStoria(versione: string, guid: string, nome: string): void {
  const corpo = h("div", { class: "storia", "aria-live": "polite" }, h("p", { class: "nota" }, "Lettura delle versioni…"));
  finestra(`Storia di ${nome}`, [corpo], (chiudi) => [pulsante({ testo: "Chiudi", tipo: "testo", su: chiudi })]);
  const elenco = h("ol", { class: "storia-elenco", reversed: true });
  const leggi = async (primaDi?: number): Promise<void> => {
    let s: StoriaElemento;
    try {
      s = await api.storia(guid, versione, primaDi);
    } catch (e) {
      sostituisci(corpo, elenco, h("p", { class: "errore", role: "alert" }, messaggioErrore(e)),
        pulsante({ testo: "Riprova", su: () => void leggi(primaDi) }));
      return;
    }
    elenco.append(...s.righe.map(riga));
    sostituisci(corpo, h("p", { class: "nota" }, `${s.modello.titolo} · GUID ${s.guid}`), elenco,
      s.altre_prima_di != null && pulsante({ testo: "Versioni più vecchie", su: () => void leggi(s.altre_prima_di!) }));
  };
  void leggi();
}
