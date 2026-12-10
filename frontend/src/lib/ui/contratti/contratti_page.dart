import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'contratti_api.dart';
import 'contratti_elenco.dart';
import 'operatori.dart';
import 'presa_in_carico.dart';
import 'proposte.dart';
import 'rup.dart';
import 'tabelle_riferimento.dart';

/// Voce "Contratti" del menu (chiave `contratti`), sulle tabelle reali di NocoBase: Tipi di
/// contratto, Codici (CCNN, di AURA), Tipi di ruolo, Classificazioni, Categorie, Contratti (con le
/// sottovoci Affidamenti, Accordi quadro, Contratti applicativi, Servizi professionali: categorie I
/// ed E, D87), Proposte RUP (moduli dei RUP), Presa in carico (ufficio amministrativo),
/// Operatori, RUP (anagrafica per gli atti, importazione da Word). Contratti, operatori e RUP
/// hanno la vista doppia Elenco/Scheda.
///
/// Collegamento nel menu (home_shell.dart, agente generale): `ContrattiPage(scheda: _scheda)`;
/// [solaLettura] true: tutta la pagina in consultazione; altrimenti ogni scheda segue il permesso
/// del gruppo (AURA, Amministrazione → Gruppi: «Mostra» = sola lettura, «Inattivo» = non c'è).
class ContrattiPage extends StatefulWidget {
  const ContrattiPage({super.key, this.scheda, this.solaLettura = false});

  /// Scheda da aprire per nome (es. 'Operatori'); altrimenti Contratti.
  final String? scheda;
  final bool solaLettura;

  static const schede = [
    'Tipi di contratto',
    'Codici',
    'Tipi di ruolo',
    'Classificazioni',
    'Categorie',
    'Contratti',
    'Proposte RUP',
    'Presa in carico',
    'Operatori',
    'RUP',
  ];

  @override
  State<ContrattiPage> createState() => _ContrattiPageState();
}

class _ContrattiPageState extends State<ContrattiPage> {
  // ..ignore(): un caricamento sostituito prima di finire non lascia errori senza chi li ascolta
  late Future<Map<String, dynamic>> _riferimenti = ContrattiApi(apiDi(context)).riferimenti()..ignore();

  /// Le tabelle di riferimento cambiate in una scheda valgono anche nei filtri dei contratti.
  void _ricaricaRiferimenti() {
    setState(() {
      _riferimenti = ContrattiApi(apiDi(context)).riferimenti()..ignore();
    });
  }

  @override
  Widget build(BuildContext context) {
    // AURA (Gruppi): sola lettura per tutta la pagina ([ContrattiPage.solaLettura]) o per la
    // scheda a «Mostra»; le schede «Inattivo» non ci sono
    bool ro(String scheda) => widget.solaLettura || solaLetturaScheda(context, 'contratti', scheda);
    final tutte = <(IconData, String, Widget)>[
      (Icons.category_outlined, 'Tipi di contratto', TabellaRiferimento(tabella: 'tipi', titolo: 'Tipi di contratto',
          solaLettura: ro('Tipi di contratto'),
          descrizione: 'Tabella tipi_contratto in archivio. AQ → Accordi quadro, CA → Contratti applicativi; gli altri '
              'tipi sono Affidamenti, salvo le categorie I ed E (Servizi professionali).')),
      (Icons.gavel_outlined, 'Codici', TabellaRiferimento(tabella: 'codici', titolo: 'Codici', solaLettura: ro('Codici'),
          descrizione: 'Le evoluzioni del codice dei contratti pubblici dal D.Lgs. 50/2016 (tabella di AURA). Il CCNN '
              'vigente alla nascita del contratto gli resta assegnato: i modelli di atto lo seguono.')),
      (Icons.badge_outlined, 'Tipi di ruolo', TabellaRiferimento(tabella: 'tipi-ruolo', titolo: 'Tipi di ruolo',
          solaLettura: ro('Tipi di ruolo'),
          descrizione: 'I tipi di ruolo dei ruoli di Bitrix24 (specchio in archivio, D87).')),
      (Icons.label_outline, 'Classificazioni', TabellaRiferimento(tabella: 'classificazioni', titolo: 'Classificazioni',
          solaLettura: ro('Classificazioni'),
          descrizione: 'Tabella classificazioni in archivio: sui contratti la decide Bitrix24 (D98).')),
      (Icons.view_list_outlined, 'Categorie', TabellaRiferimento(tabella: 'categorie', titolo: 'Categorie',
          solaLettura: ro('Categorie'),
          descrizione: 'La lettera del codice AAXNN del contratto; accordi quadro AQNN e applicativi AQNNCANN (regole delle cartelle v04).')),
      // il Builder legge _riferimenti solo quando la scheda si vede: niente richiesta senza chi l'ascolta
      (Icons.handshake_outlined, 'Contratti', Builder(
        builder: (context) => Caricamento<Map<String, dynamic>>(
          future: _riferimenti,
          riprova: _ricaricaRiferimenti,
          builder: (context, rif) => _Contratti(riferimenti: rif, solaLettura: ro('Contratti')),
        ),
      )),
      // i contratti nascono dai moduli RUP (contratto comune del 10/12): il RUP li compila e li
      // invia, l'ufficio amministrativo li prende in carico e crea contratto, cartella e moduli
      (Icons.edit_note_outlined, 'Proposte RUP', ProposteRupPage(solaLettura: ro('Proposte RUP'))),
      (Icons.inbox_outlined, 'Presa in carico', PresaInCaricoPage(solaLettura: ro('Presa in carico'))),
      (Icons.business_outlined, 'Operatori', OperatoriPage(solaLettura: ro('Operatori'))),
      // anagrafica dei RUP per gli atti e importazione da Word (progettazione/aura_rup.md)
      (Icons.badge, 'RUP', RupPage(solaLettura: ro('RUP'))),
    ];
    final contenuti = schedeVisibili(context, 'contratti', tutte, (c) => c.$2);
    if (contenuti.isEmpty) return const Center(child: Text('Nessuna scheda di Contratti per il tuo gruppo.'));
    final chiesta = contenuti.indexWhere((c) => c.$2 == (widget.scheda ?? 'Contratti'));
    final predefinita = contenuti.indexWhere((c) => c.$2 == 'Contratti');
    return DefaultTabController(
      length: contenuti.length,
      initialIndex: chiesta >= 0 ? chiesta : (predefinita >= 0 ? predefinita : 0),
      child: Builder(builder: (context) {
        final controller = DefaultTabController.of(context);
        return Column(children: [
          BarraSchede(
            schede: [for (final c in contenuti) Scheda(Icon(c.$1), c.$2)],
            onTap: (i) {
              if (contenuti[i].$2 == 'Contratti') _ricaricaRiferimenti();
            },
            controller: controller,
          ),
          Expanded(
            child: TabBarView(
              physics: const NeverScrollableScrollPhysics(),
              children: [
                for (final c in contenuti) PermessoScheda(soloConsultazione: ro(c.$2), child: c.$3),
              ],
            ),
          ),
        ]);
      }),
    );
  }
}

/// Scheda "Contratti" con le sottovoci, ciascuna già filtrata per famiglia. Le sottovoci stanno
/// a sinistra nella riga unica di ogni elenco ([BarraSecondaria]), con i filtri e Elenco/Scheda.
class _Contratti extends StatelessWidget {
  const _Contratti({required this.riferimenti, required this.solaLettura});

  final Map<String, dynamic> riferimenti;
  final bool solaLettura;

  static const _sottovoci = [
    // pagina unica per imprese e professionisti (utente, 8/12): affidamenti e servizi professionali
    // insieme, filtrati con le lettere della categoria
    ('Contratti', Icons.assignment_turned_in_outlined, 'affidamento|servizio_professionale', 'categoria'),
    ('Accordi quadro', Icons.account_tree_outlined, 'accordo_quadro', 'categoria'),
    ('Contratti applicativi', Icons.subdirectory_arrow_right, 'contratto_applicativo', 'categoria'),
  ];

  @override
  Widget build(BuildContext context) {
    final schede = [for (final s in _sottovoci) Scheda(Icon(s.$2), s.$1)];
    return DefaultTabController(
      length: _sottovoci.length,
      // la riga con le sottovoci è dentro ogni pagina: il cambio è immediato, senza scorrimento
      animationDuration: Duration.zero,
      child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [
        for (final s in _sottovoci)
          ElencoContratti(
            riferimenti: riferimenti,
            macro: s.$3,
            filtroRapido: s.$4,
            solaLettura: solaLettura,
            schede: schede,
          ),
      ]),
    );
  }
}
