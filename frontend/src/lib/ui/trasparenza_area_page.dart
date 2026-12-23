import 'package:flutter/material.dart';

import '../stato/auth_state.dart';
import 'anticorruzione/anticorruzione_page.dart';
import 'comuni.dart';
import 'lavori_in_corso.dart';
import 'performance/performance_page.dart';
import 'permessi.dart';
import 'trasparenza/result_manager.dart';
import 'trasparenza_sito/contratti_pubblicati_page.dart';
import 'trasparenza_sito/obblighi_page.dart';
import 'trasparenza/trasparenza_page.dart';

/// Una scheda della voce "Trasparenza": [chiave] canonica della vecchia voce del menu
/// (COORDINAMENTO_AGENTI.md), [attiva] false = visibile ma non utilizzabile (in attesa di verifica).
typedef SchedaTrasparenza = ({String chiave, String etichetta, IconData icona, bool attiva});

/// Voce "Trasparenza" del menu: il registro degli obblighi e il confronto dei contratti con il sito dell'ente
/// (22/12/2026) e le tre aree di attiPA, una scheda ciascuna, con dentro le loro schede (sotto-schede, come
/// Contratti → Contratti → Affidamenti):
/// - Obblighi: registro degli obblighi di pubblicazione, scadenze e controllo delle pagine;
/// - Contratti pubblicati: confronto dei CIG di AURA con quelli del sito;
/// - Verifiche ANAC: la trasparenza di attiPA (verifica di Amministrazione Trasparente);
/// - Anticorruzione: mappatura dei processi e rischi corruttivi;
/// - Performance: obiettivi del PIAO (attiva solo per gli amministratori, in attesa di verifica).
///
/// Le prime due si vedono con il modulo dell'ente e il permesso del gruppo; le altre solo se prima si vedeva la voce
/// corrispondente del menu (modulo dell'ente e ruoli dell'utente). Senza schede la voce non c'è.
class AreaTrasparenzaPage extends StatefulWidget {
  const AreaTrasparenzaPage({super.key, required this.utente, this.scheda, this.sottoscheda});

  final Utente utente;

  /// Scheda da aprire per nome (es. 'Anticorruzione'); altrimenti la prima attiva.
  final String? scheda;

  /// Scheda da aprire dentro [scheda] (es. 'Proposte' dalla Home).
  final String? sottoscheda;

  /// Le schede che l'utente vede, nell'ordine della barra: modulo dell'ente, ruoli e permesso
  /// del gruppo sulla scheda (AURA, Amministrazione → Organizzazione → Gruppi: «Inattivo» = non c'è).
  static List<SchedaTrasparenza> schede(Utente u) =>
      [for (final s in _perRuolo(u)) if (u.vedeScheda('trasparenza', s.etichetta)) s];

  static List<SchedaTrasparenza> _perRuolo(Utente u) => [
        if (u.modulo('trasparenza')) ...[
          (chiave: 'obblighi', etichetta: 'Obblighi', icona: Icons.event_available_outlined, attiva: true),
          (chiave: 'contratti', etichetta: 'Contratti pubblicati', icona: Icons.fact_check_outlined, attiva: true),
        ],
        if (u.modulo('trasparenza') && u.isTrasparenza)
          (chiave: 'trasparenza', etichetta: 'Verifiche ANAC', icona: Icons.verified_outlined, attiva: true),
        if (u.modulo('anticorruzione') && u.isAnticorruzione)
          (chiave: 'anticorruzione', etichetta: 'Anticorruzione', icona: Icons.shield_outlined, attiva: true),
        // disattivata per tutti tranne gli amministratori, in attesa di verificare se serve
        if (u.modulo('performance') && u.isPerformance)
          (chiave: 'performance', etichetta: 'Performance', icona: Icons.flag_outlined, attiva: u.isAdmin),
      ];

  @override
  State<AreaTrasparenzaPage> createState() => _AreaTrasparenzaPageState();
}

class _AreaTrasparenzaPageState extends State<AreaTrasparenzaPage> with SingleTickerProviderStateMixin {
  late final List<SchedaTrasparenza> _elenco = AreaTrasparenzaPage.schede(widget.utente);
  late final TabController _controller;
  late int _aperta;

  @override
  void initState() {
    super.initState();
    final chiesta = _elenco.indexWhere((s) => s.etichetta == widget.scheda && s.attiva);
    final prima = _elenco.indexWhere((s) => s.attiva);
    _aperta = chiesta >= 0 ? chiesta : (prima >= 0 ? prima : 0);
    _controller = TabController(length: _elenco.length, initialIndex: _aperta, vsync: this);
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  /// Uscendo dalle Verifiche ANAC il documento aperto nell'editor dei risultati si salva (o si
  /// chiede conferma), come cambiando voce del menu: la scheda lasciata viene chiusa.
  Future<void> _suScheda(int i) async {
    final da = _aperta;
    if (i == da) return;
    if (_elenco[da].chiave == 'trasparenza') {
      _controller.index = da; // si resta finché non si sa se uscire
      await ResultManager.salvaModifiche?.call();
      if (!mounted) return;
      if ((ResultManager.modificheNonSalvate?.call() ?? false) &&
          !await conferma(
            context,
            'Modifiche non salvate',
            'Il documento aperto nei risultati della trasparenza non è salvato: lasciando la scheda andrà perso.',
          )) {
        return;
      }
      if (!mounted) return;
      _controller.animateTo(i);
    }
    _aperta = i;
  }

  Widget _pagina(SchedaTrasparenza s) {
    if (!s.attiva) return SchedaDisattivata(titolo: s.etichetta, motivo: motivoInAttesaDiVerifica);
    final sotto = s.etichetta == widget.scheda ? widget.sottoscheda : null;
    // AURA: ogni scheda con il permesso del gruppo («Mostra» = sola consultazione)
    return PermessoScheda.di(context, 'trasparenza', s.etichetta, child: switch (s.chiave) {
      'obblighi' => const ObblighiPage(),
      'contratti' => const ContrattiPubblicatiPage(),
      'anticorruzione' => AnticorruzionePage(scheda: sotto),
      'performance' => PerformancePage(scheda: sotto),
      _ => const TrasparenzaPage(),
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_elenco.length == 1) return _pagina(_elenco.first);
    return Column(children: [
      BarraSchede(
        controller: _controller,
        onTap: _suScheda,
        schede: [for (final s in _elenco) Scheda(Icon(s.icona), s.etichetta)],
      ),
      // senza trascinamento tra le schede: dentro ci sono altre schede, tabelle ed editor
      Expanded(
        child: TabBarView(
          controller: _controller,
          physics: const NeverScrollableScrollPhysics(),
          children: [for (final s in _elenco) _pagina(s)],
        ),
      ),
    ]);
  }
}
