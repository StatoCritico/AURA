import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../navigazione.dart';
import '../permessi.dart';
import 'acdat.dart';
import 'api_bim.dart';
import 'cantiere.dart';
import 'collegamento.dart';
import 'comuni_bim.dart';
import 'configurazione.dart';
import 'consegna.dart';
import 'informativa.dart';
import 'modelli_schede.dart';
import 'sedi.dart';
import 'stato_bim.dart';
import 'tavole.dart';
import 'verifica_schede.dart';
import 'visualizzatore.dart';

/// Voce «BIM» (24/12/2026, progettazione/aura_bim.md): modelli IFC delle sedi, visualizzatore, ricerche, verifiche del
/// progetto, segnalazioni BCF e giornale dei lavori, collegamenti con ACDat esterni, configurazione. La sede si sceglie una volta e vale per tutta la
/// voce: si vede in alto e si cambia da ogni scheda.
class BimPage extends StatefulWidget {
  const BimPage({super.key, this.scheda});

  /// Scheda da aprire (NavigazioneAura, Home).
  final String? scheda;

  static const voci = <(IconData, String)>[
    (Icons.apartment_outlined, 'Sedi'),
    (Icons.view_in_ar_outlined, 'Modelli'),
    (Icons.threed_rotation, 'Visualizzatore'),
    (Icons.manage_search, 'Esplora'),
    (Icons.architecture, 'Tavole'),
    (Icons.rule_outlined, 'Verifica progetto'),
    (Icons.construction_outlined, 'Cantiere e BCF'),
    (Icons.fact_check_outlined, 'Gestione informativa'),
    (Icons.inventory_2_outlined, 'Consegna as built'),
    (Icons.hub_outlined, 'ACDat'),
    (Icons.settings_outlined, 'Configurazione'),
  ];

  @override
  State<BimPage> createState() => _BimPageState();
}

class _BimPageState extends State<BimPage> with SingleTickerProviderStateMixin {
  final _stato = StatoBim();
  late final List<int> _visibili;
  late final TabController _schede;

  @override
  void initState() {
    super.initState();
    _visibili = [
      for (final (i, v) in BimPage.voci.indexed)
        if (vedeScheda(context, 'bim', v.$2)) i,
    ];
    final iniziale = _visibili.indexWhere((i) => BimPage.voci[i].$2 == widget.scheda);
    // senza animazione: il visualizzatore è un iframe, che non scorre con la pagina
    _schede = TabController(
        length: _visibili.length, vsync: this, initialIndex: iniziale < 0 ? 0 : iniziale, animationDuration: Duration.zero);
    // la sede lasciata da un'altra voce: {'sede': {id, codice, nome}}
    // con modelli ed elementi si arriva dalla Chat AI o da un impianto censito (apriNelBim): si aprono evidenziati
    final parametri = NavigazioneAura.istanza.prendiParametri('bim');
    final sede = parametri?['sede'];
    if (sede is Map) {
      _stato.scegliSede(Map<String, dynamic>.from(sede));
      final modelli = elencoDi(parametri?['modelli']), elementi = elencoDi(parametri?['elementi']);
      if (modelli.isNotEmpty) {
        _stato.mostraNelModello([
          if (elementi.isNotEmpty) {'tipo': 'evidenzia', 'elementi': elementi, 'zoom': true},
        ], modelli: [for (final m in modelli) aperto({...m, 'id': m['modello']}, {'id': m['versione'], 'numero': m['numero']})]);
      }
    }
    _stato.vaiA = _vai; // dopo: la scheda iniziale è già quella chiesta
    // il collegamento di un avviso per e-mail
    if (parametri?['oggetto'] case final String oggetto when oggetto.isNotEmpty) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) apriCollegamento(context, _stato, widget.scheda, oggetto);
      });
    }
  }

  void _vai(String scheda) {
    final i = _visibili.indexWhere((v) => BimPage.voci[v].$2 == scheda);
    if (i < 0) {
      mostraMessaggio(context, 'La scheda «$scheda» non è disponibile per il tuo gruppo.');
    } else {
      _schede.animateTo(i);
    }
  }

  Widget _pagina(int i) => switch (BimPage.voci[i].$2) {
        'Sedi' => const SediBim(),
        'Modelli' => const ModelliSchede(),
        'Visualizzatore' => const VisualizzatoreBim(),
        'Esplora' => const VisualizzatoreBim(modo: 'esplora'),
        'Tavole' => const TavoleBim(),
        'Verifica progetto' => const VerificaSchede(),
        'Cantiere e BCF' => const CantiereBim(),
        'Gestione informativa' => const InformativaBim(),
        'Consegna as built' => const ConsegnaBim(),
        'ACDat' => const AcdatScheda(),
        _ => const ConfigurazioneBim(),
      };

  @override
  void dispose() {
    _schede.dispose();
    _stato.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_visibili.isEmpty) return const Center(child: Text('Nessuna scheda di BIM per il tuo gruppo.'));
    return ChangeNotifierProvider<StatoBim>.value(
      value: _stato,
      child: Column(children: [
        BarraSchede(controller: _schede, schede: [
          for (final i in _visibili)
            Scheda(Icon(BimPage.voci[i].$1), BimPage.voci[i].$2, suggerimento: switch (BimPage.voci[i].$2) {
              // «Sedi» e «Configurazione» hanno il testo di altre voci del menu
              'Sedi' => 'Sedi con i loro modelli: quella scelta vale per tutta la voce',
              'Tavole' => 'Serie di tavole, cartigli, revisioni e stampa in PDF',
              'ACDat' => 'Collegamenti con gli ambienti di condivisione dei dati di altri enti: documenti e segnalazioni',
              'Configurazione' => 'Servizio, aggiornamenti della libreria, cartelle, classi e ontologia',
              _ => null,
            }),
        ]),
        const BarraSede(),
        Expanded(
          child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final i in _visibili) PermessoScheda.di(context, 'bim', BimPage.voci[i].$2, child: _pagina(i)),
          ]),
        ),
        // solo dove c'è spazio: sul telefono in cantiere conta il contenuto (i crediti sono in «Informazioni»)
        if (!schermoPiccolo(context)) const CreditiPagina(['thatopen', 'web-ifc', 'three', 'three-mesh-bvh', 'ifc']),
      ]),
    );
  }
}

/// La sede di lavoro, sempre in alto, con «Cambia».
class BarraSede extends StatelessWidget {
  const BarraSede({super.key});

  static Future<void> cambia(BuildContext context) async {
    final stato = context.read<StatoBim>();
    final sede = await sceglieSede(context);
    if (sede != null) stato.scegliSede(sede);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final stato = context.watch<StatoBim>();
    final sede = stato.sede;
    return Material(
      color: tema.colorScheme.surfaceContainerLow,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 2, 8, 2),
        child: Row(children: [
          Icon(Icons.location_on_outlined, size: 20, color: tema.colorScheme.primary),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              sede == null ? 'Nessuna sede scelta' : nomeSede(sede),
              key: const ValueKey('bim-sede'),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: tema.textTheme.titleSmall,
            ),
          ),
          TextButton(
            key: const ValueKey('bim-cambia-sede'),
            onPressed: () => cambia(context),
            child: Text(sede == null ? 'Scegli' : 'Cambia'),
          ),
        ]),
      ),
    );
  }
}
