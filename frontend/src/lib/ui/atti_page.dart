import 'atti/accesso_atti.dart';
import 'atti/linee_guida.dart';
import 'atti/relazioni_guidate.dart';
import 'atti/tabelle_estrazione.dart';
import 'package:flutter/material.dart';

import '../stato/auth_state.dart';
import 'assistente/assistente_page.dart';
import 'atti/fasi_page.dart';
import 'bozze/bozze_page.dart';
import 'comuni.dart';
import 'configurazione/configurazione_page.dart';
import 'controllo/controlli_page.dart';
import 'libreria/libreria_page.dart';
import 'permessi.dart';

/// Voce "Atti" del menu (modulo redazione): i miei atti, fasi, libreria normativa, controllo e
/// modelli, una scheda per ognuna secondo i ruoli dell'utente, come le altre voci dei moduli;
/// AURA: per ultima l'Assistente (modulo assistente).
/// Con una sola scheda la pagina è direttamente quella.
class AttiPage extends StatelessWidget {
  const AttiPage({super.key, required this.utente, this.scheda, this.contrattoId, this.conversazione});

  final Utente utente;

  /// AURA: contratto preimpostato in "I miei atti" (filtro e Nuovo atto), da Contratti.
  final String? contrattoId;

  /// AURA: la chat dell'assistente (modulo assistente), ultima scheda; null = senza.
  final ConversazioneAssistente? conversazione;

  /// Scheda da aprire, per nome (es. "Controllo atti" dalla Home); altrimenti la prima.
  final String? scheda;

  /// Le schede che l'utente vede: nessuna, niente voce "Atti" nel menu. Oltre ai ruoli conta il
  /// permesso del gruppo sulla scheda (AURA, Amministrazione → Organizzazione → Gruppi: «Inattivo» = non c'è).
  static List<(String, IconData, Widget)> schede(Utente u, {String? contrattoId}) =>
      [for (final s in _perRuolo(u, contrattoId: contrattoId)) if (u.vedeScheda('atti', s.$1)) s];

  /// L'assistente (seconda scheda, dopo «I miei atti») per l'utente: modulo dell'ente e permesso del gruppo.
  static bool assistente(Utente u) => u.modulo('assistente') && u.vedeScheda('atti', 'Assistente');

  static List<(String, IconData, Widget)> _perRuolo(Utente u, {String? contrattoId}) => [
        if (u.isRedattore) ('I miei atti', Icons.edit_document, BozzePage(contrattoId: contrattoId)),
        // AURA: fasi del contratto (sottocartelle 00-99, v06); le modifica l'amministratore
        if (u.isRedattore || u.isControllore || u.isGestoreModelli)
          ('Fasi', Icons.account_tree_outlined, FasiPage(utente: u)),
        if (u.isRedattore || u.isControllore || u.isGestoreModelli)
          ('Libreria normativa', Icons.menu_book, const LibreriaPage()),
        if (u.isControllore) ('Controllo atti', Icons.fact_check, const ControlliPage()),
        if (u.isGestoreModelli) ('Modelli e checklist', Icons.architecture, const ConfigurazionePage()),
        // 31/12/2026: stesse domande a molti documenti, linee guida, relazioni guidate, richieste di accesso
        if (u.isRedattore || u.isControllore) ('Tabelle', Icons.table_view_outlined, const TabelleEstrazionePagina()),
        if (u.isRedattore || u.isControllore) ('Linee guida', Icons.rule_outlined, const LineeGuidaPagina()),
        if (u.isRedattore || u.isControllore) ('Relazioni', Icons.article_outlined, const RelazioniGuidatePagina()),
        if (u.isRedattore) ('Accesso agli atti', Icons.folder_shared_outlined, const AccessoAttiPagina()),
      ];

  @override
  Widget build(BuildContext context) {
    final redazione = utente.modulo('redazione') ? schede(utente, contrattoId: contrattoId) : const <(String, IconData, Widget)>[];
    final primaAssistente = redazione.where((s) => s.$1 == 'I miei atti');
    // AURA (19/12/2026): l'assistente è la seconda scheda degli Atti, subito dopo «I miei atti»
    final elenco = [
      ...primaAssistente,
      if (conversazione case final c?) ('Assistente', Icons.chat_outlined, AssistentePage(conversazione: c)),
      ...redazione.where((s) => s.$1 != 'I miei atti'),
    ];
    if (elenco.isEmpty) return const Center(child: Text('Nessuna scheda di Atti per il tuo gruppo.'));
    // AURA: ogni scheda con il permesso del gruppo («Mostra» = sola consultazione)
    Widget pagina((String, IconData, Widget) s) => PermessoScheda.di(context, 'atti', s.$1, child: s.$3);
    if (elenco.length == 1) return pagina(elenco.first);
    final iniziale = elenco.indexWhere((s) => s.$1 == scheda);
    return DefaultTabController(
      length: elenco.length,
      initialIndex: iniziale < 0 ? 0 : iniziale,
      child: Column(children: [
        BarraSchede(schede: [for (final s in elenco) Scheda(Icon(s.$2), s.$1)]),
        // senza trascinamento tra le schede: dentro ci sono tabelle, editor e altre schede
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [for (final s in elenco) pagina(s)]),
        ),
      ]),
    );
  }
}
