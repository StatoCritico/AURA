import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../affitti/rapporto.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show Sottoscheda;
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import 'subappalti_documenti.dart';

const percorsoSubappalti = '/api/v1/subappalti';

/// Contratti → Subappalti (31/12/2026): registro (griglia di Patrimonio, con Excel), istanze con i giorni rimasti, documenti ricevuti, somme per categoria,
/// controlli. I calcoli sono dell'API (common/subappalti).
class SubappaltiPagina extends StatefulWidget {
  const SubappaltiPagina({super.key});

  @override
  State<SubappaltiPagina> createState() => _SubappaltiPaginaState();
}

class _SubappaltiPaginaState extends State<SubappaltiPagina> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final TabController _sotto;

  /// Tabella di ogni sottoscheda, nell'ordine di [_voci] ('' = rapporto).
  static const _tabelle = ['subappalti', '', 'subappalti_documenti', '', '', 'subappalti_tipi_documento'];

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: _tabelle.length, vsync: this, animationDuration: Duration.zero);
    _navigatore.addListener(_ascolta);
  }

  @override
  void dispose() {
    _navigatore.removeListener(_ascolta);
    _sotto.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  void _ascolta() {
    final i = _navigatore.richiesta == null ? -1 : _tabelle.indexOf(_navigatore.richiesta!.pagina);
    if (i >= 0 && _sotto.index != i) _sotto.index = i;
  }

  late final _voci = [
    _tabella('Registro', 'subappalti', azioni: (_, riga) => [PulsanteDocumentiSubappalto(id: riga['id'] as int)]),
    _rapporto('Istanze', 'istanze', 'Termini per rispondere e giorni rimasti', 'Nessuna istanza da istruire.'),
    _tabella('Documenti', 'subappalti_documenti', filtri: const [FiltroSuperiore('subappalto_id', 'subappalti', 'Subappalto')]),
    _rapporto('Somme', 'somme', 'Importi per contratto e categoria', 'Nessun subappalto autorizzato.'),
    _rapporto('Controlli', 'controlli', 'Che cosa manca prima del pagamento', 'Nessuna segnalazione.'),
    _tabella('Elenco documenti', 'subappalti_tipi_documento'),
  ];

  Sottoscheda _tabella(String titolo, String tabella,
          {List<FiltroSuperiore> filtri = const [], List<Widget> Function(BuildContext, Map<String, dynamic>)? azioni}) =>
      Sottoscheda(Scheda.testo(titolo),
          (schede, controller) => PaginaTabella(tabella: tabella, schede: schede, controllerSchede: controller, filtriSuperiori: filtri, azioniScheda: azioni));

  Sottoscheda _rapporto(String titolo, String percorso, String suggerimento, String vuoto) => Sottoscheda(
        Scheda.testo(titolo, suggerimento: suggerimento),
        (schede, controller) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          BarraSecondaria(schede: schede, controller: controller),
          Expanded(child: Rapporto(percorso, base: percorsoSubappalti, titolo: 'subappalti $percorso', vuoto: vuoto, suRiga: (r) => _navigatore.vai('subappalti', id: r['id'] as int?))),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final schede = [for (final v in _voci) v.scheda];
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [for (final v in _voci) v.pagina(schede, _sotto)]),
    );
  }
}
