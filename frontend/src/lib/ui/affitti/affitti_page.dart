import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show Sottoscheda, numeroItaliano;
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import 'documenti.dart';
import 'rapporto.dart';

/// Voce «Affitti» (23/12/2026): locazioni attive e passive con rate e aggiornamento ISTAT, spese condominiali, immobili da
/// reddito, aste, scadenze, indagini e documenti. Le tabelle sono griglie di Patrimonio, i rapporti li calcola l'API (common/affitti).
class AffittiPage extends StatefulWidget {
  const AffittiPage({super.key});

  static const voci = <(IconData, String)>[
    (Icons.dashboard_outlined, 'Quadro'),
    (Icons.key_outlined, 'Locazioni attive'),
    (Icons.meeting_room_outlined, 'Locazioni passive'),
    (Icons.apartment_outlined, 'Spese condominiali'),
    (Icons.real_estate_agent_outlined, 'Immobili da reddito'),
    (Icons.gavel_outlined, 'Aste'),
    (Icons.event_outlined, 'Scadenze'),
    (Icons.manage_search_outlined, 'Indagini'),
    (Icons.description_outlined, 'Documenti'),
    (Icons.percent_outlined, 'Indici'),
  ];

  /// Scheda dell'API (affitti.chiave) → etichetta.
  static const etichette = {
    'attive': 'Locazioni attive', 'passive': 'Locazioni passive', 'condomini': 'Spese condominiali', 'reddito': 'Immobili da reddito',
    'aste': 'Aste', 'indici': 'Indici',
  }; // fmt: skip

  @override
  State<AffittiPage> createState() => _AffittiPageState();
}

class _AffittiPageState extends State<AffittiPage> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final List<int> _visibili;
  late final TabController _schede;

  @override
  void initState() {
    super.initState();
    _visibili = [
      for (final (i, v) in AffittiPage.voci.indexed)
        if (vedeScheda(context, 'affitti', v.$2)) i,
    ];
    _schede = TabController(
      length: _visibili.length,
      vsync: this,
      initialIndex: VoceAttiva.primaScheda(context, [for (final v in _visibili) AffittiPage.voci[v].$2]),
    );
  }

  @override
  void dispose() {
    _schede.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  void _apri(String chiave) {
    final i = _visibili.indexWhere((v) => AffittiPage.voci[v].$2 == AffittiPage.etichette[chiave]);
    if (i >= 0) _schede.animateTo(i);
  }

  /// Dalla riga di un rapporto alla scheda della riga che l'ha generata (le sedi si aprono in Patrimonio).
  void _apriRiga(Map<String, dynamic> r) {
    final tabella = '${r['tabella']}';
    if (!tabella.startsWith('affitti_') || r['id'] == null) return;
    _navigatore.vai(tabella, id: r['id'] as int);
    _apri('${r['scheda']}');
  }

  Widget _pagina(int i) => switch (AffittiPage.voci[i].$2) {
        'Quadro' => QuadroAffitti(suApri: _apri),
        'Locazioni attive' => const LocazioniPagina(verso: 'attive'),
        'Locazioni passive' => const LocazioniPagina(verso: 'passive'),
        'Spese condominiali' => _Sottoschede(tabelle: const ['affitti_condomini', 'affitti_spese'], voci: [
            _tabella('Condomini', 'affitti_condomini', const [_sede]),
            _tabella('Spese', 'affitti_spese', const [FiltroSuperiore('condominio_id', 'affitti_condomini', 'Condominio')]),
            _rapporto('Da recuperare', const Rapporto('condomini/rimborsi', vuoto: 'Nessuna quota da recuperare dai conduttori.'),
                'Quote delle spese a carico dei conduttori'),
          ]),
        'Immobili da reddito' => _Sottoschede(tabelle: const ['', 'affitti_stime', 'affitti_costi'], voci: [
            _rapporto('Rendimento', Rapporto('immobili', filtri: [FiltroRapporto.anno(avanti: 0)],
                vuoto: 'Nessun immobile: segna «Immobile da reddito» in Patrimonio → Sedi o inserisci una locazione attiva.')),
            _tabella('Stime', 'affitti_stime', const [_sede]),
            _tabella('Costi', 'affitti_costi', const [_sede]),
          ]),
        'Aste' => _Sottoschede(tabelle: const ['affitti_aste', 'affitti_offerte'], voci: [
            _tabella('Procedure', 'affitti_aste', const [_sede]),
            _tabella('Offerte', 'affitti_offerte', const [FiltroSuperiore('asta_id', 'affitti_aste', 'Asta')]),
            _rapporto('Controllo', const Rapporto('aste/controlli', vuoto: 'Nessuna asta aperta.'), 'Che cosa manca prima dell\'avviso, offerte'),
          ]),
        'Scadenze' => Rapporto('scadenze', suRiga: _apriRiga, vuoto: 'Nessuna scadenza nel periodo.', filtri: const [
            FiltroRapporto('entro', 'Entro', {'30': '1 mese', '90': '3 mesi', '180': '6 mesi', '365': '1 anno', '730': '2 anni'}, '180'),
          ]),
        'Indagini' => Rapporto('indagini', suRiga: _apriRiga, vuoto: 'Nessuna anomalia.'),
        'Documenti' => const DocumentiAffitti(),
        _ => _Sottoschede(tabelle: const ['affitti_indici', 'affitti_tassi'], voci: [
            Sottoscheda(const Scheda.testo('Indice FOI'), (schede, controller) => _IndiceFoi(schede: schede, controller: controller)),
            _tabella('Interesse legale', 'affitti_tassi', const []),
          ]),
      };

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<NavigatorePatrimonio>.value(
        value: _navigatore,
        child: Column(children: [
          BarraSchede(controller: _schede, schede: [
            for (final i in _visibili) Scheda(Icon(AffittiPage.voci[i].$1), AffittiPage.voci[i].$2),
          ]),
          Expanded(
            child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
              for (final i in _visibili) PermessoScheda.di(context, 'affitti', AffittiPage.voci[i].$2, child: _pagina(i)),
            ]),
          ),
        ]),
      );
}

const _sede = FiltroSuperiore('sede_id', 'sedi', 'Sede');

/// Tabelle dalle cui righe si creano documenti già compilati (common/affitti/documenti.py).
const _conDocumenti = {'affitti_attive', 'affitti_passive', 'affitti_aste', 'affitti_offerte'};

Sottoscheda _tabella(String titolo, String tabella, List<FiltroSuperiore> filtri) => Sottoscheda(
      Scheda.testo(titolo),
      (schede, controller) => PaginaTabella(
        tabella: tabella,
        schede: schede,
        controllerSchede: controller,
        filtriSuperiori: filtri,
        azioniScheda: _conDocumenti.contains(tabella) ? (_, riga) => [PulsanteDocumento(tabella: tabella, riga: riga)] : null,
      ),
    );

Sottoscheda _rapporto(String titolo, Widget rapporto, [String? suggerimento]) => Sottoscheda(
      Scheda.testo(titolo, suggerimento: suggerimento),
      (schede, controller) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: controller),
        Expanded(child: rapporto),
      ]),
    );

/// Tabella dell'indice FOI con lo stato dell'aggiornamento automatico; si ricarica quando arrivano mesi nuovi.
class _IndiceFoi extends StatefulWidget {
  const _IndiceFoi({required this.schede, required this.controller});

  final List<Scheda> schede;
  final TabController controller;

  @override
  State<_IndiceFoi> createState() => _IndiceFoiState();
}

class _IndiceFoiState extends State<_IndiceFoi> {
  int _versione = 0;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Expanded(
          child: PaginaTabella(key: ValueKey(_versione), tabella: 'affitti_indici', schede: widget.schede, controllerSchede: widget.controller),
        ),
        StatoIndiceFoi(suNuovi: () => setState(() => _versione++)),
      ]);
}

/// Sottoschede che si aprono da sole quando un'altra pagina chiede una riga di una delle loro [tabelle].
class _Sottoschede extends StatefulWidget {
  const _Sottoschede({required this.voci, required this.tabelle});

  final List<Sottoscheda> voci;

  /// Tabella di ogni sottoscheda, nell'ordine di [voci] ('' = rapporto).
  final List<String> tabelle;

  @override
  State<_Sottoschede> createState() => _SottoschedeState();
}

class _SottoschedeState extends State<_Sottoschede> with SingleTickerProviderStateMixin {
  late final TabController _sotto;
  late final NavigatorePatrimonio _nav;

  int get _richiesta => _nav.richiesta == null ? -1 : widget.tabelle.indexOf(_nav.richiesta!.pagina);

  void _ascolta() {
    if (_richiesta >= 0 && _sotto.index != _richiesta) _sotto.index = _richiesta;
  }

  @override
  void initState() {
    super.initState();
    _nav = navigatoreDi(context)..addListener(_ascolta);
    _sotto = TabController(length: widget.voci.length, vsync: this, animationDuration: Duration.zero, initialIndex: _richiesta < 0 ? 0 : _richiesta);
  }

  @override
  void dispose() {
    _nav.removeListener(_ascolta);
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [for (final v in widget.voci) v.scheda];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      for (final v in widget.voci) v.pagina(schede, _sotto),
    ]);
  }
}

/// Locazioni attive o passive: contratti, rate, rate da creare, arretrati, aggiornamento ISTAT.
class LocazioniPagina extends StatelessWidget {
  const LocazioniPagina({super.key, required this.verso});

  final String verso;

  bool get _attive => verso == 'attive';

  Future<bool> _creaRate(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
    final api = context.read<ApiClient>();
    if (!await conferma(context, 'Creare ${righe.length} rate?', 'Una riga per ogni rata del canone ${filtri['anno']} che manca. Quelle presenti non cambiano.')) {
      return false;
    }
    final r = await api.post('$percorsoAffitti/$verso/rate?anno=${filtri['anno']}', {}) as Map<String, dynamic>;
    if (context.mounted) mostraMessaggio(context, 'Rate create: ${r['create']}');
    return true;
  }

  Future<bool> _applicaIstat(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
    final api = context.read<ApiClient>();
    final n = righe.length == 1 ? 'un contratto' : '${righe.length} contratti';
    if (!await conferma(context, 'Aggiornare il canone di $n?',
        'Cambiano il canone annuo e le rate non ancora pagate dalla ricorrenza in poi. La comunicazione alla controparte resta da fare.')) {
      return false;
    }
    final r = await api.post('$percorsoAffitti/$verso/istat', {'contratti': [for (final x in righe) x['id']]}) as Map<String, dynamic>;
    if (context.mounted) mostraMessaggio(context, 'Contratti aggiornati: ${r['aggiornati']}, rate ricalcolate: ${r['rate']}');
    return true;
  }

  @override
  Widget build(BuildContext context) {
    final rate = _attive ? 'affitti_incassi' : 'affitti_pagamenti';
    return _Sottoschede(tabelle: ['affitti_$verso', rate], voci: [
      _tabella('Contratti', 'affitti_$verso', const [_sede]),
      _tabella(_attive ? 'Incassi' : 'Pagamenti', rate, [FiltroSuperiore('contratto_id', 'affitti_$verso', 'Contratto')]),
      _rapporto(
        'Crea rate',
        Rapporto('$verso/rate', filtri: [FiltroRapporto.anno()], azione: AzioneRapporto('Crea le rate', Icons.playlist_add, _creaRate),
            vuoto: 'Nessuna rata da creare per quest\'anno.'),
        'Rate del canone che mancano per l\'anno scelto',
      ),
      _rapporto('Arretrati', Rapporto('$verso/morosita', vuoto: 'Nessuna rata scaduta e non pagata.'), 'Rate scadute e interessi legali'),
      _rapporto(
        'ISTAT',
        Rapporto('$verso/istat', vuoto: 'Nessun aggiornamento maturato.',
            azione: AzioneRapporto('Applica ai contratti scelti', Icons.trending_up, _applicaIstat,
                sceglibile: (r) => const {'da_applicare', 'invariato'}.contains(r['stato']))),
        'Aggiornamenti annuali del canone maturati',
      ),
    ]);
  }
}

/// Prima pagina: le cifre delle schede che l'utente vede, e l'elenco dei canoni per la trasparenza.
class QuadroAffitti extends StatefulWidget {
  const QuadroAffitti({super.key, required this.suApri});

  final void Function(String scheda) suApri;

  @override
  State<QuadroAffitti> createState() => _QuadroAffittiState();
}

class _QuadroAffittiState extends State<QuadroAffitti> {
  late Future<List<Map<String, dynamic>>> _dati = _carica();

  Future<List<Map<String, dynamic>>> _carica() => context
      .read<ApiClient>()
      .get('$percorsoAffitti/quadro')
      .then((r) => ((r as Map<String, dynamic>)['voci'] as List).cast<Map<String, dynamic>>());

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.45),
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(12),
          child: FutureBuilder<List<Map<String, dynamic>>>(
            future: _dati,
            builder: (context, s) {
              if (s.hasError) {
                return Row(children: [
                  Expanded(child: Text('Dati non disponibili: ${s.error}')),
                  TextButton(onPressed: () => setState(() => _dati = _carica()), child: const Text('Riprova')),
                ]);
              }
              if (!s.hasData) return const LinearProgressIndicator();
              return Wrap(spacing: 12, runSpacing: 12, children: [
                for (final v in s.data!)
                  SizedBox(
                    width: 250,
                    child: Card(
                      margin: EdgeInsets.zero,
                      child: InkWell(
                        onTap: () => widget.suApri('${v['scheda']}'),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text('${v['titolo']}', style: tema.textTheme.bodyMedium),
                            const SizedBox(height: 4),
                            Text('${numeroItaliano(v['valore'])}${v['tipo'] == 'euro' ? ' €' : ''}', style: tema.textTheme.titleLarge),
                            Text('${v['nota']}', style: tema.textTheme.bodySmall),
                          ]),
                        ),
                      ),
                    ),
                  ),
              ]);
            },
          ),
        ),
      ),
      const Divider(height: 1),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
        child: Text('Canoni versati e percepiti (trasparenza, D.Lgs. 33/2013, art. 30)', style: tema.textTheme.titleSmall),
      ),
      Expanded(child: Rapporto('trasparenza', filtri: [FiltroRapporto.anno(avanti: 0)], vuoto: 'Nessun contratto in quest\'anno.')),
    ]);
  }
}
