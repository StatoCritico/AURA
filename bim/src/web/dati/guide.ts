/**
 * Guide: percorsi passo per passo dentro il visualizzatore (progettazione/aura_bim_2.md). Qui ci sono i dati e
 * l'avanzamento; il riquadro e il contorno li disegna pannelli/guide.ts.
 *
 * Un passo indica un comando vero con un aggancio: un attributo `data-guida="nome"` sull'elemento (per i pulsanti:
 * `pulsante({ …, guida: "nome" })`). I nomi sono tutti in AGGANCI. Un aggancio che non c'è fa saltare il passo con un
 * avviso: la guida non si ferma.
 */

/** Un comando che una guida indica. Tutti i nomi devono comparire in un pannello: lo controlla tests/guide.test.js. */
export interface Aggancio {
  che: string;
}
const voce = (nome: string): Aggancio => ({ che: `voce «${nome}»` });
export const AGGANCI = {
  modello: { che: "il disegno 3D" },
  inquadra: { che: "«Inquadra tutto» nella barra" },
  "mostra-tutto": { che: "«Mostra tutto» sopra il modello, quando qualcosa è nascosto" },
  "voce-classi": voce("Classi"), "voce-struttura": voce("Struttura"), "voce-sezioni": voce("Sezioni"),
  "voce-misure": voce("Misure"), "voce-viste": voce("Viste"), "voce-lenti": voce("Lenti"), "voce-esplora": voce("Esplora"),
  "voce-verifica": voce("Verifica"), "voce-carta": voce("Spazio carta"), "voce-nuvole": voce("Rilievi"),
  "viste-standard": { che: "pulsanti delle viste standard" },
  "classi-cerca": { che: "campo di ricerca delle classi" },
  "classi-lista": { che: "albero delle classi" },
  "classi-tutte": { che: "«Tutte»: accende tutte le classi" },
  "struttura-lista": { che: "albero della struttura spaziale" },
  "struttura-isola": { che: "«Isola» della riga scelta" },
  "sezioni-orizzontale": { che: "nuova sezione orizzontale" },
  "sezioni-cursore": { che: "cursore che sposta la sezione" },
  "sezioni-togli": { che: "«Togli tutte» le sezioni" },
  "misure-lunghezza": { che: "strumento Lunghezza" },
  "misure-volume": { che: "strumento Volume" },
  "misure-togli": { che: "«Togli tutte le misure»" },
  "lenti-pronte": { che: "elenco delle lenti pronte" },
  "lenti-legenda": { che: "regole della lente con i conteggi" },
  "lenti-altri": { che: "aspetto degli altri elementi" },
  "lenti-tutte": { che: "«Tutte le lenti»" },
  "lenti-nuova": { che: "«Nuova lente»" },
  "lenti-proposta": { che: "proprietà da cui proporre le regole" },
  "lenti-salva": { che: "«Salva» della lente" },
  "esplora-filtri": { che: "filtri della ricerca" },
  "esplora-cerca": { che: "«Cerca»" },
  "esplora-risultati": { che: "azioni sugli elementi trovati" },
  "esplora-isola": { che: "«Isola» gli elementi trovati" },
  "verifica-ids": { che: "linguetta IDS" },
  "verifica-carica": { che: "comando che sceglie un IDS (file o archivio)" },
  "verifica-specifiche": { che: "elenco delle specifiche con il loro esito" },
  "verifica-salva": { che: "«Salva gli esiti»" },
  "verifica-interferenze": { che: "linguetta Interferenze" },
  "verifica-elenco": { che: "elenco delle ricerche di interferenze salvate" },
  "verifica-successiva": { che: "«Successiva»: passa all'interferenza dopo" },
  "carta-nuova": { che: "«Nuova tavola» nell'elenco" },
  "carta-nuova-finestra": { che: "«Aggiungi» una finestra al foglio" },
  "carta-scala": { che: "scala della finestra scelta" },
  "carta-entra": { che: "«Entra»: sposta il disegno dentro la finestra" },
  "carta-cartiglio": { che: "sezione del cartiglio" },
  "carta-stato": { che: "stato del salvataggio" },
  "carta-stampa": { che: "«Stampa in PDF»" },
  "nuvole-accendi": { che: "interruttore del primo rilievo" },
  "nuvole-colore": { che: "come si colorano i punti" },
  "nuvole-dimensione": { che: "dimensione dei punti" },
  "nuvole-misura": { che: "«Misura fra due punti»" },
  "nuvole-allinea": { che: "«Allinea al modello»" },
} as const satisfies Record<string, Aggancio>;
export type NomeAggancio = keyof typeof AGGANCI;
export const aggancio = (n: NomeAggancio): Aggancio => AGGANCI[n];

/** Ciò che la guida guarda per sapere se l'azione è stata fatta. */
export interface StatoGuida {
  pannello: string | null;
  modelli: number;
  /** direzione dello sguardo (versore) e distanza dal bersaglio, zoom compreso */
  sguardo: [number, number, number];
  distanza: number;
  scelti: number;
  /** quanti elementi isolati (0 = nessun isolamento) e quanti nascosti a mano */
  isolati: number;
  nascosti: number;
  vociSpente: number;
  primoPiano: boolean;
  sezioni: number;
  posizioni: string;
  strumento: string | null;
  misure: number;
  volume: number;
  lente: { id: string | null; regole: number; altri: string } | null;
}
export type Fatto =
  | { tipo: "stato"; prova: (ora: StatoGuida, prima: StatoGuida) => boolean }
  /** il comando indicato è stato premuto, o il campo cambiato */
  | { tipo: "uso" }
  /** nel comando indicato c'è un testo scritto (almeno tre lettere) */
  | { tipo: "scritto" }
  /** compare un altro elemento: il risultato dell'azione */
  | { tipo: "appare"; aggancio: NomeAggancio }
  /** un'azione che si fa fuori dal visualizzatore (segnalaGuida) */
  | { tipo: "segnale"; nome: "viewpoint" }
  /** solo da leggere: si va avanti con il pulsante */
  | { tipo: "letto" };
export interface Passo {
  id: string;
  titolo: string;
  testo: string;
  aggancio: NomeAggancio | null;
  /** pannello in cui sta il comando: se si chiude, la guida dice di riaprirlo */
  pannello?: string;
  fatto: Fatto;
  /** scrive: chi ha la sola consultazione lo salta */
  usa?: boolean;
}
export interface Percorso {
  id: string;
  titolo: string;
  descrizione: string;
  /** almeno un modello aperto; `false` se il percorso insegna proprio ad aprirlo */
  modello: boolean;
  passi: Passo[];
}

const apri = (id: string, nome: string, testo: string): Passo =>
  ({ id: `apri-${id}`, titolo: `Apri «${nome}»`, testo, aggancio: `voce-${id}` as NomeAggancio, fatto: { tipo: "stato", prova: (o) => o.pannello === id } });
const stato = (prova: (ora: StatoGuida, prima: StatoGuida) => boolean): Fatto => ({ tipo: "stato", prova });
const angolo = (a: number[], b: number[]): number =>
  (Math.acos(Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))) * 180) / Math.PI;
const mostraTutto = (testo: string): Passo =>
  ({ id: "mostra-tutto", titolo: "Rimetti tutto in vista", testo, aggancio: "mostra-tutto", fatto: stato((o) => !o.isolati && !o.nascosti) });

export const PERCORSI: Percorso[] = [
  {
    id: "modello", titolo: "Aprire e girare il modello", descrizione: "Muoversi intorno al modello, scegliere un elemento, inquadrarlo.", modello: false,
    passi: [
      { id: "aperto", titolo: "Apri un modello", testo: "I modelli si scelgono in AURA, con «Modelli» sopra il visualizzatore. Appena se ne apre uno la guida va avanti.",
        aggancio: null, fatto: stato((o) => o.modelli > 0) },
      { id: "gira", titolo: "Gira intorno", testo: "Trascina sul modello con il tasto sinistro del mouse, o con un dito.", aggancio: "modello",
        fatto: stato((o, p) => angolo(o.sguardo, p.sguardo) > 8) },
      { id: "avvicina", titolo: "Avvicina o allontana", testo: "Usa la rotella del mouse, o due dita. Con il tasto destro il modello si sposta.", aggancio: "modello",
        fatto: stato((o, p) => Math.abs(Math.log(o.distanza / p.distanza)) > 0.12) },
      { id: "scegli", titolo: "Scegli un elemento", testo: "Tocca una parte del modello: diventa arancione e in basso compaiono i comandi per isolarla o nasconderla.", aggancio: "modello",
        fatto: stato((o) => o.scelti > 0) },
      { id: "inquadra", titolo: "Inquadra tutto", testo: "Quando ci si perde, questo pulsante (o il tasto F senza niente di scelto) riporta in vista tutto il modello.", aggancio: "inquadra", fatto: { tipo: "uso" } },
      apri("viste", "Viste", "Qui ci sono le viste standard e quelle salvate."),
      { id: "standard", titolo: "Prova una vista standard", testo: "Per esempio «Dall'alto». Più sotto si salva la vista di adesso, con classi, sezioni e colori.", aggancio: "viste-standard", pannello: "viste", fatto: { tipo: "uso" } },
    ],
  },
  {
    id: "sezioni", titolo: "Tagliare con le sezioni", descrizione: "Un taglio orizzontale che si sposta in altezza.", modello: true,
    passi: [
      apri("sezioni", "Sezioni", "Le sezioni tolgono una parte del modello per guardarci dentro."),
      { id: "orizzontale", titolo: "Fai un taglio orizzontale", testo: "Il modello si apre a metà altezza e si vede il piano dall'alto.", aggancio: "sezioni-orizzontale", pannello: "sezioni", fatto: stato((o, p) => o.sezioni > p.sezioni) },
      { id: "sposta", titolo: "Sposta il taglio", testo: "Trascina il cursore, o usa le frecce della tastiera. Accanto c'è la quota in metri.", aggancio: "sezioni-cursore", pannello: "sezioni", fatto: stato((o, p) => o.posizioni !== p.posizioni && o.sezioni === p.sezioni) },
      { id: "togli", titolo: "Togli le sezioni", testo: "Il modello torna intero. Una sezione sola si toglie con il suo cestino.", aggancio: "sezioni-togli", pannello: "sezioni", fatto: stato((o) => o.sezioni === 0) },
    ],
  },
  {
    id: "misure", titolo: "Misurare", descrizione: "Una lunghezza fra due punti e il volume di un elemento.", modello: true,
    passi: [
      apri("misure", "Misure", "Lunghezze, aree, angoli e volumi si prendono direttamente sul modello."),
      { id: "lunghezza", titolo: "Scegli «Lunghezza»", testo: "Finché lo strumento è acceso, un tocco sul modello segna un punto.", aggancio: "misure-lunghezza", pannello: "misure", fatto: stato((o) => o.strumento === "lunghezza") },
      { id: "punti", titolo: "Tocca due punti", testo: "Il segno si aggancia a spigoli e vertici quando il puntatore si ferma. La misura compare anche nell'elenco.", aggancio: "modello", pannello: "misure", fatto: stato((o, p) => o.misure > p.misure) },
      { id: "volume", titolo: "Passa a «Volume»", testo: "Con questo strumento si sommano i volumi degli elementi toccati.", aggancio: "misure-volume", pannello: "misure", fatto: stato((o) => o.strumento === "volume") },
      { id: "somma", titolo: "Tocca un elemento", testo: "Il volume compare nel pannello; un secondo tocco lo toglie dal conto.", aggancio: "modello", pannello: "misure", fatto: stato((o) => o.volume > 0) },
      { id: "togli", titolo: "Togli le misure", testo: "Le misure non si salvano: servono solo a guardare. Chiudendo il pannello lo strumento si spegne.", aggancio: "misure-togli", pannello: "misure", fatto: stato((o, p) => o.misure === 0 && p.misure > 0) },
    ],
  },
  {
    id: "classi", titolo: "Classi e piani", descrizione: "Accendere e spegnere tipi di elementi, vedere un piano da solo.", modello: true,
    passi: [
      apri("classi", "Classi", "Ogni riga è un tipo di elemento del modello: muri, porte, tubazioni…"),
      { id: "spegni", titolo: "Spegni una classe", testo: "Tocca la casella accanto a un nome (o sceglila con le frecce e premi Spazio). Con «Solo» si vede soltanto quella.", aggancio: "classi-lista", pannello: "classi", fatto: stato((o, p) => o.vociSpente !== p.vociSpente) },
      { id: "cerca", titolo: "Cerca una classe", testo: "Scrivi una parte del nome, per esempio «port»: l'elenco si accorcia.", aggancio: "classi-cerca", pannello: "classi", fatto: { tipo: "scritto" } },
      { id: "tutte", titolo: "Riaccendi tutto", testo: "«Tutte» accende ogni classe, anche i locali, che all'apertura sono spenti.", aggancio: "classi-tutte", pannello: "classi", fatto: { tipo: "uso" } },
      apri("struttura", "Struttura", "Qui il modello è diviso come l'edificio: piani e locali."),
      { id: "piano", titolo: "Scegli un piano", testo: "Tocca il nome di un piano nell'elenco.", aggancio: "struttura-lista", pannello: "struttura", fatto: { tipo: "uso" } },
      { id: "isola", titolo: "Isola il piano", testo: "Si vede solo quello. «Pianta» ne apre la pianta.", aggancio: "struttura-isola", pannello: "struttura", fatto: stato((o, p) => o.isolati > 0 && o.isolati !== p.isolati) },
      mostraTutto("Quando qualcosa è nascosto o isolato, qui sopra c'è sempre il modo per tornare indietro."),
    ],
  },
  {
    id: "lenti", titolo: "Colorare con le lenti", descrizione: "Usare una lente pronta e farne una propria.", modello: true,
    passi: [
      apri("lenti", "Lenti", "Una lente colora gli elementi secondo regole: si salva, si condivide e finisce anche nelle segnalazioni e nelle tavole."),
      { id: "pronta", titolo: "Scegli una lente pronta", testo: "Per esempio «Per piano»: un colore per ogni piano.", aggancio: "lenti-pronte", pannello: "lenti", fatto: stato((o, p) => !!o.lente && o.lente.id !== p.lente?.id) },
      { id: "legenda", titolo: "Tocca una regola", testo: "Il numero dice quanti elementi hanno quel colore; toccando il nome si scelgono nel modello, con il pulsante accanto si isolano.", aggancio: "lenti-legenda", pannello: "lenti", fatto: stato((o, p) => o.scelti > 0 && o.scelti !== p.scelti) },
      { id: "altri", titolo: "Decidi per gli altri", testo: "Chi non risponde a nessuna regola può tenere il suo colore, diventare grigio, trasparente o sparire.", aggancio: "lenti-altri", pannello: "lenti", fatto: stato((o, p) => !!o.lente && o.lente.altri !== p.lente?.altri) },
      { id: "elenco", titolo: "Torna all'elenco", testo: "Adesso ne facciamo una nuova.", aggancio: "lenti-tutte", pannello: "lenti", fatto: { tipo: "uso" } },
      { id: "nuova", titolo: "Nuova lente", testo: "Parte vuota: le regole si scrivono a mano o si fanno proporre.", aggancio: "lenti-nuova", pannello: "lenti", fatto: { tipo: "uso" } },
      { id: "proposta", titolo: "Fatti proporre le regole", testo: "Scegli una proprietà, per esempio «Tipo»: nasce una regola per ogni valore. Poi si possono cambiare colori, filtri e ordine: vince la prima che vale.", aggancio: "lenti-proposta", pannello: "lenti", fatto: stato((o, p) => (o.lente?.regole ?? 0) > (p.lente?.regole ?? 0)) },
      { id: "salva", titolo: "Salva la lente", testo: "Si può tenere per sé o condividere, per tutto l'ente o per questa sede.", aggancio: "lenti-salva", pannello: "lenti", usa: true, fatto: stato((o) => !!o.lente?.id && !o.lente.id.startsWith("pronta:")) },
    ],
  },
  {
    id: "esplora", titolo: "Cercare con Esplora", descrizione: "Trovare elementi per proprietà e vederli nel modello.", modello: true,
    passi: [
      apri("esplora", "Esplora", "Cerca in tutti i modelli aperti."),
      { id: "filtro", titolo: "Scrivi un filtro", testo: "Scegli il campo e scrivi il valore: per esempio Classe, è uguale a, IfcDoor. Mentre scrivi compaiono i valori che ci sono davvero.", aggancio: "esplora-filtri", pannello: "esplora", fatto: { tipo: "scritto" } },
      { id: "cerca", titolo: "Premi «Cerca»", testo: "Sotto arrivano gli elementi trovati, con le loro proprietà.", aggancio: "esplora-cerca", pannello: "esplora", fatto: { tipo: "appare", aggancio: "esplora-risultati" } },
      { id: "isola", titolo: "Isola gli elementi trovati", testo: "Nel modello restano solo loro. Chi ha il permesso può anche salvare la ricerca o esportare la tabella.", aggancio: "esplora-isola", pannello: "esplora", fatto: stato((o, p) => o.isolati > 0 && o.isolati !== p.isolati) },
      mostraTutto("Il modello torna intero."),
    ],
  },
  {
    id: "ids", titolo: "Una verifica IDS", descrizione: "Controllare che il modello contenga le informazioni richieste.", modello: true,
    passi: [
      apri("verifica", "Verifica", "Un IDS è un elenco di informazioni che il modello deve avere, per esempio la resistenza al fuoco di ogni porta."),
      { id: "scheda", titolo: "Resta su «IDS»", testo: "Le altre linguette mostrano le interferenze e i confronti fra versioni.", aggancio: "verifica-ids", pannello: "verifica", fatto: { tipo: "uso" } },
      { id: "carica", titolo: "Scegli un IDS", testo: "Il controllo parte da solo sui modelli aperti.", aggancio: "verifica-carica", pannello: "verifica", fatto: { tipo: "appare", aggancio: "verifica-specifiche" } },
      { id: "esiti", titolo: "Guarda gli esiti", testo: "Ogni riga è una richiesta. Toccando quelle non superate si vedono gli elementi da correggere; nel modello sono rossi. «Non eseguita» vuol dire che il controllo non è stato fatto.", aggancio: "verifica-specifiche", pannello: "verifica", fatto: { tipo: "letto" } },
      { id: "salva", titolo: "Salva gli esiti", testo: "Restano fra le verifiche della sede, e la lente «Esito dell'ultima verifica IDS» li colora.", aggancio: "verifica-salva", pannello: "verifica", usa: true, fatto: { tipo: "uso" } },
    ],
  },
  {
    id: "interferenze", titolo: "Interferenze e segnalazione", descrizione: "Guardare dove due elementi si toccano e segnalarlo.", modello: true,
    passi: [
      apri("verifica", "Verifica", "Le ricerche di interferenze si avviano dalla scheda «Verifica progetto» di AURA; qui se ne guardano gli esiti."),
      { id: "scheda", titolo: "Apri «Interferenze»", testo: "Compaiono le ricerche salvate per questa sede.", aggancio: "verifica-interferenze", pannello: "verifica", fatto: { tipo: "uso" } },
      { id: "ricerca", titolo: "Scegli una ricerca", testo: "Se l'elenco è vuoto non ne è ancora stata fatta una: si può saltare questo passo.", aggancio: "verifica-elenco", pannello: "verifica", fatto: { tipo: "appare", aggancio: "verifica-successiva" } },
      { id: "successiva", titolo: "Passa da un'interferenza all'altra", testo: "I due elementi sono rosso e blu, il resto è trasparente.", aggancio: "verifica-successiva", pannello: "verifica", fatto: stato((o) => o.primoPiano) },
      { id: "segnala", titolo: "Fai una segnalazione", testo: "Premi «Segnala» in AURA, sopra il visualizzatore (serve il permesso su «Cantiere e BCF»): la segnalazione porta con sé questa vista, i colori e i due elementi.", aggancio: null, usa: true, fatto: { tipo: "segnale", nome: "viewpoint" } },
    ],
  },
  {
    id: "carta", titolo: "Spazio carta e stampa in PDF", descrizione: "Comporre un foglio con finestre in scala e stamparlo.", modello: true,
    passi: [
      apri("carta", "Spazio carta", "Un foglio come quello del CAD: finestre sul modello, ognuna con la sua scala, e un cartiglio."),
      { id: "foglio", titolo: "Crea o apri una tavola", testo: "«Nuova tavola» chiede un titolo e la serie in cui metterla. Se ce n'è già una nell'elenco, basta toccarla.",
        aggancio: "carta-nuova", pannello: "carta", usa: true, fatto: { tipo: "appare", aggancio: "carta-nuova-finestra" } },
      { id: "finestra", titolo: "Aggiungi una finestra", testo: "Scegli che cosa mostrare (una pianta, un prospetto, un'assonometria) e premi «Aggiungi»: AURA la mette dove c'è posto, in una scala che ci sta.",
        aggancio: "carta-nuova-finestra", pannello: "carta", usa: true, fatto: { tipo: "uso" } },
      { id: "scala", titolo: "Cambia la scala", testo: "La finestra appena aggiunta è scelta: la sua scala resta vera anche nella stampa.", aggancio: "carta-scala", pannello: "carta", usa: true, fatto: { tipo: "uso" } },
      { id: "entra", titolo: "Entra nella finestra", testo: "Dentro la finestra si trascina il disegno senza spostare il riquadro. Si esce con Esc o con lo stesso pulsante.",
        aggancio: "carta-entra", pannello: "carta", usa: true, fatto: { tipo: "uso" } },
      { id: "cartiglio", titolo: "Guarda il cartiglio", testo: "Apri la sezione «Cartiglio»: i campi vuoti si compilano da soli, dove AURA conosce il dato. Qui si possono scrivere a mano.",
        aggancio: "carta-cartiglio", pannello: "carta", usa: true, fatto: { tipo: "uso" } },
      { id: "salva", titolo: "Il salvataggio è automatico", testo: "Dopo ogni modifica AURA salva da sola: qui c'è scritto quando ha finito. La tavola si ritrova in BIM → Tavole, nella sua serie.",
        aggancio: "carta-stato", pannello: "carta", usa: true, fatto: { tipo: "letto" } },
      { id: "stampa", titolo: "Stampa in PDF", testo: "Il PDF ha le misure vere del foglio: si stampa al 100%. Più tavole insieme si stampano da BIM → Tavole.", aggancio: "carta-stampa", pannello: "carta", usa: true, fatto: { tipo: "uso" } },
    ],
  },
  {
    id: "rilievi", titolo: "Rilievi e nuvole di punti", descrizione: "Mettere un rilievo sopra il modello per confrontarli.", modello: true,
    passi: [
      apri("nuvole", "Rilievi", "Le nuvole di punti dei rilievi si vedono insieme al modello."),
      { id: "accendi", titolo: "Accendi un rilievo", testo: "I rilievi si caricano in BIM → Modelli → Rilievi; qui si accendono e si spengono.", aggancio: "nuvole-accendi", pannello: "nuvole", fatto: { tipo: "appare", aggancio: "nuvole-colore" } },
      { id: "colore", titolo: "Cambia i colori dei punti", testo: "Per esempio «Quota»: un colore per ogni altezza, con la scala in metri.", aggancio: "nuvole-colore", pannello: "nuvole", fatto: { tipo: "uso" } },
      { id: "punti", titolo: "Regola i punti", testo: "Più piccoli se coprono il modello. Con la voce «Sezioni» si taglia anche il rilievo, per vedere dove il costruito si scosta dal modello.", aggancio: "nuvole-dimensione", pannello: "nuvole", fatto: { tipo: "uso" } },
      { id: "misura", titolo: "Misura fra due punti", testo: "Premi il pulsante, poi tocca due punti, sulla nuvola o sul modello: distanza, distanza in pianta e dislivello.", aggancio: "nuvole-misura", pannello: "nuvole", fatto: { tipo: "uso" } },
      { id: "allinea", titolo: "Allinea al modello", testo: "Se il rilievo è spostato, qui si toccano gli stessi tre punti sulla nuvola e sul modello: AURA lo sposta e dice l'errore in millimetri.", aggancio: "nuvole-allinea", pannello: "nuvole", usa: true, fatto: { tipo: "uso" } },
    ],
  },
];
export const percorso = (id: string): Percorso | undefined => PERCORSI.find((p) => p.id === id);

/** Perché il percorso adesso non si può fare; null = si può. */
export function mancaPer(p: Percorso, modelli: number): string | null {
  return p.modello && !modelli ? "Serve un modello aperto: si sceglie in AURA, sopra il visualizzatore." : null;
}
/** Che cosa non si potrà fare con la sola consultazione. */
export function passiSenzaPermesso(p: Percorso, puoScrivere: boolean): Passo[] {
  return puoScrivere ? [] : p.passi.filter((x) => x.usa);
}

// ---- avanzamento, nel browser -------------------------------------------------------------------------------
const CHIAVE = "aura.bim.guide";
export interface Avanzamento {
  /** id del passo da fare: resta valido anche se il percorso cambia */
  passo: string;
  finito: boolean;
}
type Magazzino = Pick<Storage, "getItem" | "setItem">;
/** localStorage può mancare o essere vietato (finestra anonima, criteri aziendali): allora l'avanzamento vale finché la pagina resta aperta. */
function magazzino(): Magazzino | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}
export class Avanzamenti {
  #dati: Record<string, Avanzamento> = {};
  constructor(private readonly dove: Magazzino | null = magazzino()) {
    try {
      const j = JSON.parse(this.dove?.getItem(CHIAVE) ?? "{}") as { formato?: number; percorsi?: Record<string, Partial<Avanzamento>> };
      if (j?.formato !== 1) return;
      for (const p of PERCORSI) {
        const x = j.percorsi?.[p.id];
        if (x && typeof x === "object" && p.passi.some((y) => y.id === x.passo)) this.#dati[p.id] = { passo: x.passo!, finito: x.finito === true };
      }
    } catch {
      /* niente di leggibile: si riparte da capo */
    }
  }
  di(id: string): Avanzamento | null {
    return this.#dati[id] ?? null;
  }
  segna(id: string, a: Avanzamento): void {
    this.#dati[id] = a;
    try {
      this.dove?.setItem(CHIAVE, JSON.stringify({ formato: 1, percorsi: this.#dati }));
    } catch {
      /* spazio finito o vietato: resta in memoria */
    }
  }
}
