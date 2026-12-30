import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'identifica_schede.dart';
import 'mappa_page.dart';
import 'navigazione.dart';
import 'pagina_tabella.dart';
import 'visure_page.dart';

/// Voce "Patrimonio" del menu (chiave `patrimonio`, progettazione/aura_patrimonio.md): Mappa,
/// Identifica (18/12/2026: particelle delle sedi scelte sulla mappa), Ambiti, Comuni, Sedi, Padiglioni, Catasto, Visure, Rendicontazioni. Il
/// [NavigatorePatrimonio] fornito qui porta da una pagina all'altra con la riga già aperta
/// ("Vai a scheda…", freccia della scheda sintetica, "Catasto della sede").
class PatrimonioPage extends StatefulWidget {
  const PatrimonioPage({super.key});

  /// Le schede, nell'ordine di [paginePatrimonio] (etichette come in common/gruppi.py).
  static const voci = <(IconData, String)>[
    (Icons.map_outlined, 'Mappa'),
    (Icons.apartment_outlined, 'Sedi'),
    (Icons.edit_location_alt_outlined, 'Identifica'),
    (Icons.share_location_outlined, 'Ambiti'),
    (Icons.location_city_outlined, 'Comuni'),
    (Icons.domain_outlined, 'Padiglioni'),
    (Icons.grid_on_outlined, 'Catasto'),
    (Icons.description_outlined, 'Visure'),
    (Icons.request_quote_outlined, 'Rendicontazioni'),
  ];

  @override
  State<PatrimonioPage> createState() => _PatrimonioPageState();
}

class _PatrimonioPageState extends State<PatrimonioPage> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();

  /// Indici (in [paginePatrimonio]) delle schede che il gruppo dell'utente vede (AURA, Gruppi):
  /// le schede «Inattivo» non ci sono, quelle «Mostra» sono in sola lettura.
  late final List<int> _visibili = [
    for (final (i, v) in PatrimonioPage.voci.indexed)
      if (vedeScheda(context, 'patrimonio', v.$2)) i,
  ];
  late final TabController _schede = TabController(
    length: _visibili.length,
    vsync: this,
    initialIndex: VoceAttiva.primaScheda(context, [for (final i in _visibili) PatrimonioPage.voci[i].$2]),
  );

  @override
  void initState() {
    super.initState();
    _navigatore.addListener(_vai);
  }

  void _vai() {
    final r = _navigatore.richiesta;
    if (r == null) return;
    final i = _visibili.indexOf(paginePatrimonio.indexOf(r.pagina)); // -1: pagina nascosta al gruppo
    if (i >= 0 && i != _schede.index) _schede.animateTo(i);
  }

  @override
  void dispose() {
    _navigatore.removeListener(_vai);
    _navigatore.dispose();
    _schede.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: Column(children: [
        BarraSchede(controller: _schede, schede: [
          for (final i in _visibili) Scheda(Icon(PatrimonioPage.voci[i].$1), PatrimonioPage.voci[i].$2),
        ]),
        Expanded(
          child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final i in _visibili)
              PermessoScheda.di(context, 'patrimonio', PatrimonioPage.voci[i].$2, child: _pagine[i]),
          ]),
        ),
      ]),
    );
  }

  static const _pagine = <Widget>[
    MappaPatrimonio(),
    SediPatrimonio(),
    IdentificaSchede(),
    PaginaTabella(tabella: 'ambiti'),
    PaginaTabella(tabella: 'comuni', filtriSuperiori: [FiltroSuperiore('ambito_id', 'ambiti', 'Ambito')]),
    PaginaTabella(tabella: 'padiglioni', filtriSuperiori: [
      FiltroSuperiore('sede_id', 'sedi', 'Sede (solo divise in padiglioni)', filtriVoci: {'con_padiglioni': '1'}),
      filtroLavori,
    ]),
    PaginaTabella(tabella: 'catasto', filtriSuperiori: [FiltroSuperiore('sede_id', 'sedi', 'Sede')]),
    VisurePatrimonio(),
    RendicontazioniPatrimonio(),
  ];
}

/// Pagina Sedi con i sottomenu (come la libreria normativa), sulle colonne reali della tabella
/// sedi: Immobili (edifici non dismessi), Terreni, Immobili da reddito (campo apposito
/// `sedi.da_reddito`, migrazione v10 del 29/11/2026: finché manca la lista è vuota), Fabbricati
/// dismessi; filtri per ambito e comune. I raggruppamenti territoriali (nTTT) sono entità di area: si vedono nei selettori, non nella Mappa.
class SediPatrimonio extends StatefulWidget {
  const SediPatrimonio({super.key});

  @override
  State<SediPatrimonio> createState() => _SediPatrimonioState();
}

class _SediPatrimonioState extends State<SediPatrimonio> with SingleTickerProviderStateMixin {
  // la riga con le sottovoci è dentro ogni pagina: il cambio è immediato, senza scorrimento
  late final TabController _schede =
      TabController(length: sottopagineSedi.length, vsync: this, animationDuration: Duration.zero);
  late final NavigatorePatrimonio _nav;

  static const _filtri = <String, Map<String, String>>{
    'immobili': {'tipo': 'edificio', 'dismessa': '0'},
    'terreni': {'tipo': 'terreno'},
    'reddito': {'da_reddito': '1'},
    'dismessi': {'tipo': 'edificio', 'dismessa': '1'},
  };

  static const _superiori = [
    FiltroSuperiore('ambito_id', 'ambiti', 'Ambito'),
    FiltroSuperiore('comune_id', 'comuni', 'Comune', dipendeDa: 'ambito_id'),
  ];

  @override
  void initState() {
    super.initState();
    _nav = navigatoreDi(context);
    _nav.addListener(_ascolta);
    _ascolta();
  }

  @override
  void dispose() {
    _nav.removeListener(_ascolta);
    _schede.dispose();
    super.dispose();
  }

  /// Una richiesta per "sedi" senza sottopagina: si sceglie quella della sede e la si inoltra.
  Future<void> _ascolta() async {
    final r = _nav.richiesta;
    if (r == null || r.pagina != 'sedi') return;
    if (r.sottopagina != null) {
      final i = sottopagineSedi.indexOf(r.sottopagina!);
      if (i >= 0 && i != _schede.index) _schede.animateTo(i);
      return;
    }
    _nav.consuma(r);
    var sotto = sottopagineSedi[_schede.index];
    if (r.id != null) {
      try {
        final riga = (await ApiPatrimonio(apiDi(context)).scheda('sedi', r.id!))['riga'] as Map<String, dynamic>;
        sotto = sottopaginaSede(riga);
      } catch (e) {
        if (mounted) mostraErrore(context, e);
        return;
      }
    }
    if (!mounted) return;
    _nav.vai('sedi', sottopagina: sotto, id: r.id, filtri: r.filtri);
  }

  static List<Widget> _azioni(BuildContext context, Map<String, dynamic> riga) {
    final nav = navigatoreDi(context);
    return [
      OutlinedButton.icon(
        onPressed: () => nav.vai('catasto', filtri: {'sede_id': '${riga['id']}'}),
        icon: const Icon(Icons.grid_on_outlined),
        label: const Text('Catasto della sede'),
      ),
      OutlinedButton.icon(
        onPressed: () => nav.vai('padiglioni', filtri: {'sede_id': '${riga['id']}'}),
        icon: const Icon(Icons.domain_outlined),
        label: const Text('Padiglioni'),
      ),
      // (18/12/2026) Identifica: particelle della sede scelte sulla mappa
      if (vedeScheda(context, 'patrimonio', 'Identifica'))
        OutlinedButton.icon(
          onPressed: () => nav.vai('identifica', id: riga['id'] as int?),
          icon: const Icon(Icons.edit_location_alt_outlined),
          label: const Text('Correggi sulla mappa'),
        ),
    ];
  }

  static const _voci = [
    Scheda(Icon(Icons.apartment_outlined), 'Immobili'),
    Scheda(Icon(Icons.grass_outlined), 'Terreni'),
    Scheda(Icon(Icons.euro_outlined), 'Immobili da reddito'),
    Scheda(Icon(Icons.do_not_disturb_on_outlined), 'Fabbricati dismessi'),
  ];

  /// Le sottovoci stanno a sinistra nella riga unica di ogni pagina ([BarraSecondaria]).
  @override
  Widget build(BuildContext context) {
    return TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
      for (final s in sottopagineSedi)
        PaginaTabella(
          tabella: 'sedi',
          sottopagina: s,
          filtriFissi: _filtri[s]!,
          filtriSuperiori: [..._superiori, if (s != 'dismessi') filtroLavori],
          azioniScheda: _azioni,
          schede: _voci,
          controllerSchede: _schede,
        ),
    ]);
  }
}

/// Sottopagina delle Sedi in cui compare una sede (stessa mappatura dei filtri di [SediPatrimonio]).
String sottopaginaSede(Map<String, dynamic> riga) {
  if (riga['da_reddito'] == true) return 'reddito';
  if (riga['tipo'] == 'terreno') return 'terreni';
  if (riga['dismessa'] == true) return 'dismessi';
  return 'immobili';
}

/// Voce "Rendicontazioni": in lavorazione. Mostra già quali sedi restano fuori e come si comporta ogni uscita di AURA.
class RendicontazioniPatrimonio extends StatelessWidget {
  const RendicontazioniPatrimonio({super.key});

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 900),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.construction, size: 96, color: tema.colorScheme.primary),
            const SizedBox(height: 16),
            Text('Lavori in corso', style: tema.textTheme.headlineSmall),
            const SizedBox(height: 8),
            const Text(
              'Le rendicontazioni del patrimonio arriveranno in una prossima versione di AURA.',
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            const SediFuoriDalleRendicontazioni(mostra: _costruzione),
          ]),
        ),
      ),
    );
  }

  static Widget _costruzione(BuildContext context, Map<String, dynamic> d) {
    final uscite = (d['rendicontazioni'] as List? ?? const []).cast<Map<String, dynamic>>();
    return Column(children: [
      (d['numero'] as num? ?? 0) == 0 ? const Text('Nessuna sede e nessun padiglione in costruzione.') : AvvisoCostruzione(d),
      ExpansionTile(
        title: const Text('Sedi e padiglioni in costruzione: quali uscite li escludono'),
        children: [
          Align(
            alignment: Alignment.centerRight,
            child: ScaricaTabella.mappe(
                titolo: 'Sedi e padiglioni in costruzione nelle rendicontazioni', compatto: true, elenco: uscite,
                colonne: const {'Uscita': 'nome', 'In costruzione': 'decisione', 'Perché': 'motivo'}),
          ),
          for (final u in uscite)
            ListTile(dense: true, title: Text('${u['nome']}: ${u['decisione']}'), subtitle: Text('${u['motivo']}')),
        ],
      ),
    ]);
  }
}
