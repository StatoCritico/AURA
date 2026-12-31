import 'package:flutter/material.dart';

import '../comuni.dart';
import '../../stato/voci_menu.dart' show chiaveScheda;
import '../permessi.dart';
import 'assistenti.dart';
import 'contratti_api.dart';
import 'contratti_elenco.dart';
import 'garanzie.dart';
import 'operatori.dart';
import 'subappalti.dart';
import 'nuovi_affidamenti.dart';
import 'tabelle_riferimento.dart';

/// Voce "Contratti" del menu (chiave `contratti`), sulle tabelle dell'archivio, tutte modificabili in
/// AURA dal 18/12/2026 (tranne le categorie, fissate dal database): Tipi di
/// contratto, Codici (CCNN, di AURA), Tipi di ruolo, Classificazioni, Categorie, Contratti (con le
/// sottovoci Diretti, Accordi quadro, Contratti applicativi, Gare, Global: common/contratti), Nuovi
/// affidamenti (modulo RUP e attivazione, nuovi_affidamenti.dart), Operatori, RUP (anagrafica per gli
/// atti, importazione da Word), Assistenti (assistenti al RUP dei contratti, 19/12/2026). Contratti, operatori e RUP hanno
/// la vista doppia Elenco/Scheda.
///
/// Collegamento nel menu (home_shell.dart, agente generale): `ContrattiPage(scheda: _scheda)`;
/// [solaLettura] true: tutta la pagina in consultazione; altrimenti ogni scheda segue il permesso
/// del gruppo (AURA, Amministrazione → Organizzazione → Gruppi: «Mostra» = sola lettura, «Inattivo» = non c'è).
class ContrattiPage extends StatefulWidget {
  const ContrattiPage({super.key, this.scheda, this.solaLettura = false});

  /// Scheda da aprire per nome (es. 'Operatori'); altrimenti Contratti.
  final String? scheda;
  final bool solaLettura;

  static const schede = [
    'Contratti',
    'Nuovi affidamenti',
    'Tipi di contratto',
    'Codici',
    'Tipi di ruolo',
    'Classificazioni',
    'Categorie',
    'Operatori',
    'Assistenti',
    'Garanzie e polizze',
    'Subappalti',
  ];

  @override
  State<ContrattiPage> createState() => _ContrattiPageState();
}

class _ContrattiPageState extends State<ContrattiPage> {
  // ..ignore(): un caricamento sostituito prima di finire non lascia errori senza chi li ascolta
  late Future<Map<String, dynamic>> _riferimenti = ContrattiApi(apiDi(context)).riferimenti()..ignore();

  /// Operatore di un affidamento da aggiungere all'anagrafica (23/12/2026): lo legge la scheda Operatori quando si apre.
  final _daCensire = ValueNotifier<Map<String, dynamic>?>(null);
  void Function()? _vaiAgliOperatori;

  @override
  void dispose() {
    _daCensire.dispose();
    super.dispose();
  }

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
      // il Builder legge _riferimenti solo quando la scheda si vede: niente richiesta senza chi l'ascolta
      (Icons.handshake_outlined, 'Contratti', Builder(
        builder: (context) => Caricamento<Map<String, dynamic>>(
          future: _riferimenti,
          riprova: _ricaricaRiferimenti,
          builder: (context, rif) => _Contratti(riferimenti: rif, solaLettura: ro('Contratti')),
        ),
      )),
      // modulo RUP e attivazione degli affidamenti diretti (20/12/2026); «Presa in carico» è solo un permesso
      (Icons.edit_note_outlined, 'Nuovi affidamenti', NuoviAffidamentiPage(
        solaLettura: ro('Nuovi affidamenti'),
        apriOperatori: ro('Operatori') || !vedeScheda(context, 'contratti', 'Operatori')
            ? null
            : (o) {
                _daCensire.value = o;
                _vaiAgliOperatori?.call();
              },
      )),
      (Icons.category_outlined, 'Tipi di contratto', TabellaRiferimento(tabella: 'tipi', titolo: 'Tipi di contratto',
          solaLettura: ro('Tipi di contratto'),
          descrizione: 'Tipi di contratto. AQ → Accordi quadro, CA → Contratti applicativi, BG → Gare (codice AAGNN), '
              'GS → Global (codice GSNN); gli altri tipi, e i contratti senza tipo, sono Diretti. Le sigle AQ, CA, BG e GS '
              'decidono il codice: non si cambiano né si chiudono.')),
      (Icons.gavel_outlined, 'Codici', TabellaRiferimento(tabella: 'codici', titolo: 'Codici', solaLettura: ro('Codici'),
          descrizione: 'Le evoluzioni del codice dei contratti pubblici dal D.Lgs. 50/2016 (tabella unica, usata anche dal '
              'servizio di documenti). Il codice vigente alla nascita del contratto gli resta assegnato: i modelli di atto '
              'lo seguono. Un codice assegnato a contratti non si elimina.')),
      (Icons.badge_outlined, 'Tipi di ruolo', TabellaRiferimento(tabella: 'tipi-ruolo', titolo: 'Tipi di ruolo',
          solaLettura: ro('Tipi di ruolo'),
          descrizione: 'I tipi di ruolo dei ruoli dei contratti (D87): tabella dell\'archivio, tipi usati nei ruoli ed '
              'elenco di riferimento. «Nomi in Bitrix24»: altri nomi con cui il tipo è riconosciuto.')),
      (Icons.label_outline, 'Classificazioni', TabellaRiferimento(tabella: 'classificazioni', titolo: 'Classificazioni',
          solaLettura: ro('Classificazioni'),
          descrizione: 'Classificazioni funzionali di contratti e interventi (D98): dal 18/12/2026 si decidono in AURA. '
              'La sigla di una classificazione in uso non si cambia.')),
      (Icons.view_list_outlined, 'Categorie', TabellaRiferimento(tabella: 'categorie', titolo: 'Categorie',
          solaLettura: ro('Categorie'),
          descrizione: 'La lettera del codice AAXNN del contratto (valori fissi del database); accordi quadro AQNN, '
              'applicativi AQNNCANN, global service GSNN, gare AAGNN (la G è solo nel codice: la gara ha la sua categoria).')),
      (Icons.business_outlined, 'Operatori', OperatoriPage(solaLettura: ro('Operatori'), daCensire: _daCensire)),
      // assistenti al RUP dei contratti (19/12/2026, progettazione/aura_rup.md)
      (Icons.supervisor_account_outlined, 'Assistenti', AssistentiPage(solaLettura: ro('Assistenti'))),
      (Icons.shield_outlined, 'Garanzie e polizze', const GaranziePagina()), // 31/12/2026
      (Icons.engineering_outlined, 'Subappalti', const SubappaltiPagina()),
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
        _vaiAgliOperatori = () => controller.animateTo(contenuti.indexWhere((c) => c.$2 == 'Operatori'));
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
                for (final c in contenuti) PermessoScheda(soloConsultazione: ro(c.$2), voce: chiaveScheda('contratti', c.$2), child: c.$3),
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

  /// Sottovoci: etichetta, icona, famiglia (`macro` dell'API), filtro rapido, testo dell'elenco vuoto.
  static const _sottovoci = [
    // Diretti (utente, 18/12/2026; prima «Contratti», pagina unica per imprese e professionisti
    // dell'8/12): affidamenti diretti, servizi professionali e i contratti senza tipo, cioè tutto
    // tranne accordi quadro, applicativi, gare e global service; filtrati con le lettere della categoria
    ('Diretti', Icons.assignment_turned_in_outlined, 'diretto', 'categoria', 'Nessun contratto con questi filtri'),
    ('Accordi quadro', Icons.account_tree_outlined, 'accordo_quadro', 'categoria', 'Nessun contratto con questi filtri'),
    ('Contratti applicativi', Icons.subdirectory_arrow_right, 'contratto_applicativo', 'categoria',
        'Nessun contratto con questi filtri'),
    // tipo BG o codice AAGNN (es. 27G01: anno, G, progressivo tra le gare dell'anno; migrazione 0109)
    ('Gare', Icons.campaign_outlined, 'gara', 'categoria',
        'Nessuna gara con questi filtri (tipo di contratto BG, codice AAGNN come 27G01)'),
    // tipo GS (creato dalla migrazione 0109) o codice GSNN (GS01, GS02… numerati come gli AQ)
    ('Global', Icons.all_inclusive, 'global', 'categoria',
        'Nessun global service con questi filtri. Compaiono qui i contratti di tipo GS (codice GSNN, es. GS04).'),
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
            vuota: s.$5,
            solaLettura: solaLettura,
            schede: schede,
          ),
      ]),
    );
  }
}
