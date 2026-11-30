import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// AURA — suggerimenti delle voci dei menu orizzontali e guida delle sezioni.
///
/// - [suggerimentoDi]: testo che compare sotto una voce di [BarraSchede] quando il puntatore vi
///   indugia più di [ritardoSuggerimento] (0,2 secondi, richiesta dell'utente del 29/11/2026);
/// - [guidaDi]: guida sintetica della sezione, aperta dal pulsante «?» in fondo a ogni barra delle
///   schede, in una finestra flottante grande circa metà dello schermo, che si sposta trascinando la
///   barra del titolo e si chiude con × o con Esc ([apriGuida]).
const ritardoSuggerimento = Duration(milliseconds: 200);

/// Suggerimento di una voce di menu orizzontale, per etichetta (senza il numero tra parentesi).
String suggerimentoDi(String etichetta) {
  final pulita = etichetta.replaceAll(RegExp(r'\s*\(.*\)$'), '').trim();
  return suggerimenti[pulita] ?? pulita;
}

const suggerimenti = <String, String>{
  // Patrimonio
  'Mappa': 'Mappa delle sedi con ortofoto, confini, particelle ed edifici',
  'Ambiti': 'I sei ambiti territoriali e i loro dati',
  'Comuni': 'Comuni con il loro ambito e il codice ISTAT',
  'Sedi': 'Edifici, terreni e raggruppamenti: elenco e scheda di ogni sede',
  'Padiglioni': 'Padiglioni e blocchi delle sedi divise in più edifici',
  'Catasto': 'Unità catastali delle sedi (foglio, particella, subalterno)',
  'Visure': 'Scarico delle visure catastali e allineamento dei dati del catasto',
  'Rendicontazioni': 'Rendicontazioni del patrimonio (in arrivo)',
  'Immobili': 'Edifici in uso, non dismessi',
  'Terreni': 'Terreni dell\'Azienda',
  'Immobili da reddito': 'Immobili e terreni che rendono all\'Azienda (locazioni attive, affitti)',
  'Fabbricati dismessi': 'Edifici non più in uso',
  'Elenco': 'Vista tabellare con tutte le colonne, modificabile cella per cella',
  'Scheda singola': 'Tutti i dati di una riga, con precedente e successiva',
  'Scarica aggiornate': 'Visure attuali delle sedi scelte, con procedura guidata',
  'Scarica storiche': 'Visure storiche delle sedi scelte, con procedura guidata',
  'Allinea dati': 'Confronta le visure con il catasto e propone le correzioni',
  // Contratti
  'Tipi di contratto': 'Affidamento diretto, accordo quadro, contratto applicativo, gara…',
  'Codici': 'Evoluzioni del codice dei contratti pubblici: ogni contratto ha quella vigente alla nascita',
  'Tipi di ruolo': 'Ruoli nei contratti (DL, CSE, collaudatore…)',
  'Classificazioni': 'Classificazioni funzionali dei contratti e degli interventi',
  'Categorie': 'Lavori, forniture, servizi, incarichi… (lettera del codice del contratto)',
  'Contratti': 'Affidamenti, accordi quadro, contratti applicativi e servizi professionali',
  'Operatori': 'Imprese, professionisti ed enti dei contratti, con filtri per tipo',
  'Affidamenti': 'Affidamenti diretti e gare, con gli ordini di lavoro',
  'Accordi quadro': 'Accordi quadro con i loro contratti applicativi',
  'Contratti applicativi': 'Contratti applicativi degli accordi quadro, con gli ordini di lavoro',
  'Servizi professionali': 'Incarichi a professionisti (categorie I ed E), con i ruoli coperti',
  'Dati': 'Tutti i dati del contratto',
  'Ordini di lavoro': 'Ordini di lavoro emessi nel contratto: progetto, avvio, importo, ordinato e residuo',
  'Interventi': 'Interventi di Bitrix24 collegati al contratto',
  'Ruoli': 'Persone che ricoprono i ruoli del contratto',
  'Ruoli coperti': 'Ruoli che il professionista copre in altri contratti',
  'Storico': 'Tutte le modifiche del contratto, campo per campo',
  // Atti
  'I miei atti': 'I tuoi atti, filtrabili per contratto; crea un atto nuovo',
  'Fasi': 'Fasi 01-99 dei contratti, cioè le sottocartelle dell\'archivio',
  'Libreria normativa': 'Riferimenti, norme di Normattiva e regolamenti',
  'Controllo atti': 'Controllo successivo degli atti',
  'Modelli e checklist': 'Modelli degli atti e checklist di controllo',
  'Riferimenti': 'Riferimenti normativi usati negli atti',
  'Norme (Normattiva)': 'Norme scaricate da Normattiva, aggiornate ogni notte',
  'Regolamenti e altre norme': 'Regolamenti interni e norme caricate a mano',
  'Consulta articolo': 'Cerca e leggi un articolo di legge',
  'Assistente': 'Chat con l\'assistente: scrive e rivede testi, riassume e risponde sui documenti che carichi',
  // Menu principale e Trasparenza
  'AURA-Home': 'Pagina iniziale: cose da fare e moduli a cui hai accesso',
  'Verifiche ANAC': 'Verifica dei dati pubblicati in Amministrazione Trasparente secondo gli schemi ANAC',
  'Anticorruzione': 'Mappatura dei processi, rischi corruttivi, misure, proposte e monitoraggio',
  'Performance': 'Obiettivi del PIAO per struttura, con azioni, misure e avanzamento',
  // Strumenti
  'Da PDF a documento modificabile': 'Converte un PDF in un documento Word o OpenDocument',
  'Ricerche e feedback': 'Ricerche senza risposta e giudizi di utenti e cittadini',
  // Archivi
  'Pacchetti': 'Pacchetti di modelli e checklist da installare o aggiornare',
  'Censimento MEF': 'Confronto con il censimento degli immobili pubblici del MEF',
  'Aggiornamenti': 'Fonti aggiornate ogni notte (Normattiva…), con «Aggiorna ora»',
  'Monitor convenzioni': 'Pagine di convenzioni e listini controllate ogni notte, con avviso via email',
  'Server MCP': 'Server MCP per dati esterni: Normattiva, catasto (Zornade), contratti pubblici (ANAC)',
  'Percorsi': 'Cartelle dell\'archivio (CONTRATTI e sottocartelle) usate da AURA',
  // Amministrazione
  'Profilo dell\'ente': 'Nome, logo e dati dell\'ente',
  'Accesso': 'Accesso con Active Directory o Keycloak',
  'Strutture organizzative': 'Strutture con recapiti e responsabili; utenti di ciascuna',
  'Gruppi': 'Gruppi di utenti e voci di menu che vedono o usano',
  'Utenti': 'Utenti dei gruppi; i nuovi arrivano in Visitatori',
  'Collegamento al RAG': 'Collegamento all\'archivio documentale per l\'assistente',
  'Posta in uscita': 'Server di posta per le email di AURA',
  'Dati per gli atti': 'Dati dell\'ente usati nei modelli degli atti',
};

/// Guida di una sezione: titolo e paragrafi.
class Guida {
  const Guida(this.titolo, this.paragrafi);
  final String titolo;
  final List<String> paragrafi;
}

/// Guide delle barre più usate, riconosciute da una voce caratteristica; le altre barre hanno la
/// guida composta dai suggerimenti delle loro voci.
const _guide = <String, Guida>{
  'Mappa': Guida('Patrimonio', [
    'Qui si consultano e si aggiornano i dati del patrimonio: mappa, ambiti, comuni, sedi, padiglioni e catasto.',
    'Ogni elenco ha la vista tabellare con tutte le colonne e la scheda singola (doppio clic su una riga). In alto si sceglie la categoria superiore (ambito, comune, sede).',
    '«Vai a scheda…» porta all\'oggetto collegato in un\'altra pagina. Visure scarica le visure catastali e allinea il catasto.',
  ]),
  'Immobili': Guida('Sedi', [
    'Le sedi divise per tipo: immobili in uso, terreni, immobili da reddito e fabbricati dismessi.',
    'Si filtra per ambito e comune; dalla sede si passa ai suoi padiglioni e al suo catasto.',
  ]),
  'Elenco': Guida('Elenco e scheda', [
    'Elenco: tutte le colonne, scorrimento laterale, ordinamento per colonna; un clic sulla riga scelta modifica una cella.',
    'Scheda singola: tutti i campi di una riga, con precedente e successiva. Si apre anche con un doppio clic sulla riga.',
  ]),
  'Scarica aggiornate': Guida('Visure', [
    'Scarica aggiornate e Scarica storiche: si scelgono le sedi (filtri per ambito, comune, dismesse) e si avvia lo scarico con visura-api.',
    'Allinea dati: confronta le visure archiviate con il catasto e propone le correzioni, che si applicano solo dopo l\'anteprima.',
  ]),
  'Tipi di contratto': Guida('Contratti', [
    'Vocabolari dei contratti (tipi, codici, ruoli, classificazioni, categorie), i contratti e gli operatori economici.',
    'Fase e classificazione dei contratti le decide Bitrix24: qui sono in sola lettura. «Crea atto» porta in Atti con il contratto già scelto.',
  ]),
  'Affidamenti': Guida('Contratti', [
    'Le sottovoci sono già filtrate per famiglia: affidamenti, accordi quadro, contratti applicativi, servizi professionali.',
    'Si filtra ancora per anno, classificazione, categoria e operatore. Doppio clic su un contratto per la sua scheda.',
    'Affidamenti e contratti applicativi hanno gli ordini di lavoro; gli accordi quadro i loro applicativi; i servizi professionali i ruoli coperti.',
  ]),
  'Dati': Guida('Scheda del contratto', [
    'Dati: tutti i campi del contratto, modificabili salvo fase e classificazione (le decide Bitrix24).',
    'Ordini di lavoro: incarichi distinti dentro lo stesso contratto, ciascuno con progetto e avvio propri; ruoli (DL, CSE) e contabilità restano del contratto. In alto ordinato e residuo; gli annullati non contano.',
    'Storico: ogni modifica, campo per campo, con chi l\'ha fatta.',
  ]),
  'I miei atti': Guida('Atti', [
    'I miei atti: gli atti che stai scrivendo, filtrabili per contratto; un atto nuovo si salva nella cartella del contratto e della fase.',
    'Fasi: le sottocartelle 01-99 dei contratti. Libreria normativa: riferimenti e norme. Modelli e checklist: per chi gestisce i modelli.',
  ]),
  'Pacchetti': Guida('Archivi', [
    'Pacchetti di modelli e checklist; censimento MEF per popolare e confrontare sedi e catasto; aggiornamenti delle fonti esterne.',
    'Monitor convenzioni: le pagine di convenzioni e listini che l\'ufficio tiene d\'occhio. Ogni notte AURA le ricontrolla e avvisa via email chi le segue quando cambiano.',
    'Server MCP: i servizi che danno ad AURA dati esterni aggiornati (norme di Normattiva, dati catastali, contratti pubblici di ANAC). Una sottoscheda per server, con indirizzo, chiave e prova della connessione.',
    'Percorsi: le cartelle dell\'archivio usate da AURA.',
  ]),
  'Profilo dell\'ente': Guida('Amministrazione', [
    'Dati dell\'ente, accesso (Active Directory o Keycloak), strutture organizzative, gruppi e utenti.',
    'Ogni utente sta in un solo gruppo; i nuovi entrano in Visitatori. Nella pagina Gruppi si sceglie che cosa ogni gruppo vede o usa.',
  ]),
  'Riferimenti': Guida('Libreria normativa', [
    'Riferimenti normativi usati negli atti, norme di Normattiva aggiornate ogni notte, regolamenti e altre norme caricate a mano.',
    'Consulta articolo cerca e mostra un articolo nella versione vigente.',
  ]),
};

/// Guida della barra con le voci [etichette].
Guida guidaDi(List<String> etichette) {
  final pulite = [for (final e in etichette) e.replaceAll(RegExp(r'\s*\(.*\)$'), '').trim()];
  for (final e in pulite) {
    final g = _guide[e];
    if (g != null) return g;
  }
  return Guida('Che cosa si fa qui', [
    for (final e in pulite) '$e: ${suggerimentoDi(e)}.',
  ]);
}

OverlayEntry? _aperta;

/// Apre la guida in una finestra flottante (circa metà dello schermo), sopra la pagina.
void apriGuida(BuildContext context, Guida guida) {
  chiudiGuida();
  final overlay = Overlay.of(context, rootOverlay: true);
  _aperta = OverlayEntry(builder: (_) => _FinestraGuida(guida: guida, onChiudi: chiudiGuida));
  overlay.insert(_aperta!);
}

void chiudiGuida() {
  _aperta?.remove();
  _aperta = null;
}

class _FinestraGuida extends StatefulWidget {
  const _FinestraGuida({required this.guida, required this.onChiudi});
  final Guida guida;
  final VoidCallback onChiudi;

  @override
  State<_FinestraGuida> createState() => _FinestraGuidaState();
}

class _FinestraGuidaState extends State<_FinestraGuida> {
  Offset? _pos;
  final _fuoco = FocusNode();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _fuoco.requestFocus());
  }

  @override
  void dispose() {
    _fuoco.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schermo = MediaQuery.sizeOf(context);
    final stretto = schermo.width < 700;
    final w = (stretto ? schermo.width * .94 : schermo.width * .5).clamp(280.0, 900.0);
    final h = (stretto ? schermo.height * .7 : schermo.height * .5).clamp(240.0, 800.0);
    final pos = _pos ?? Offset((schermo.width - w) / 2, (schermo.height - h) / 2);
    final tema = Theme.of(context);
    return Positioned(
      left: pos.dx.clamp(0.0, schermo.width - 80),
      top: pos.dy.clamp(0.0, schermo.height - 48),
      width: w,
      height: h,
      child: Focus(
        focusNode: _fuoco,
        onKeyEvent: (_, e) {
          if (e is KeyDownEvent && e.logicalKey == LogicalKeyboardKey.escape) {
            widget.onChiudi();
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: Semantics(
          scopesRoute: true,
          explicitChildNodes: true,
          label: 'Guida: ${widget.guida.titolo}',
          child: Material(
            elevation: 12,
            borderRadius: BorderRadius.circular(8),
            clipBehavior: Clip.antiAlias,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              GestureDetector(
                onPanUpdate: (d) => setState(() => _pos = pos + d.delta),
                child: MouseRegion(
                  cursor: SystemMouseCursors.move,
                  child: Container(
                    color: tema.colorScheme.primary,
                    padding: const EdgeInsets.fromLTRB(14, 6, 6, 6),
                    child: Row(children: [
                      Icon(Icons.help_outline, color: tema.colorScheme.onPrimary),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(widget.guida.titolo,
                            style: tema.textTheme.titleMedium?.copyWith(color: tema.colorScheme.onPrimary)),
                      ),
                      IconButton(
                        tooltip: 'Chiudi la guida',
                        icon: Icon(Icons.close, color: tema.colorScheme.onPrimary),
                        onPressed: widget.onChiudi,
                      ),
                    ]),
                  ),
                ),
              ),
              Expanded(
                child: ListView(padding: const EdgeInsets.all(16), children: [
                  for (final p in widget.guida.paragrafi)
                    Padding(padding: const EdgeInsets.only(bottom: 10), child: Text(p, style: tema.textTheme.bodyLarge)),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}
