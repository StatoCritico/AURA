import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../affitti/rapporto.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../prevenzione_incendi/comuni_pi.dart' show PaginaConSchede, SottoschedaPI, SottoschedePI;

const percorsoFinanziamenti = '/api/v1/finanziamenti';

/// Programmazione → Finanziamenti (31/12/2026): le fonti, le quote sui contratti, le scadenze e i documenti sono griglie di Patrimonio;
/// quadro, avvisi, fatture e rendicontazione li calcola l'API (common/finanziamenti).
class FinanziamentiPagina extends StatefulWidget {
  const FinanziamentiPagina({super.key});

  @override
  State<FinanziamentiPagina> createState() => _FinanziamentiPaginaState();
}

class _FinanziamentiPaginaState extends State<FinanziamentiPagina> {
  final _navigatore = NavigatorePatrimonio();

  @override
  void dispose() {
    _navigatore.dispose();
    super.dispose();
  }

  void _apriRiga(Map<String, dynamic> r) {
    final id = r['id'];
    if ('${r['tabella'] ?? ''}'.isNotEmpty && id is int) _navigatore.vai('${r['tabella']}', id: id);
  }

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<NavigatorePatrimonio>.value(
        value: _navigatore,
        child: SottoschedePI(voci: [
          _rapporto('Quadro', 'quadro', 'Nessun finanziamento: aggiungilo in «Fonti» o importa il tuo foglio Excel.', suRiga: _apriRiga),
          _rapporto('Avvisi', 'avvisi', 'Nessun avviso.', suRiga: _apriRiga),
          _griglia('Fonti', 'finanziamenti', const [], 'Atto, importo assegnato, CUP e responsabile di ogni finanziamento'),
          _griglia('Quote', 'finanziamenti_riparto', const [_fonte], 'Quanto di ogni finanziamento va su ogni contratto'),
          _rapporto('Contratti', 'contratti', 'Nessun contratto: scrivi le quote in «Quote».', suRiga: _apriRiga),
          _griglia('Scadenze', 'finanziamenti_scadenze', const [_fonte], 'Termini di impegno, spesa e rendicontazione'),
          _griglia('Documenti', 'finanziamenti_documenti', const [_fonte], 'Che cosa chiede il finanziatore per rendicontare'),
          _pagina('Fatture', const FattureFinanziate(), 'Da quale finanziamento si paga ogni fattura'),
          _pagina('Rendicontazione', const RendicontazioneFinanziamento(), 'Atti, fatture e pagamenti con ciò che manca'),
          if (vedeScheda(context, 'prevenzione_incendi', 'Programma e risorse')) _pagina('Da Prev. incendi', const _DaAntincendio(), 'Porta qui i finanziamenti antincendio'),
        ]),
      );
}

const _fonte = FiltroSuperiore('finanziamento_id', 'finanziamenti', 'Finanziamento');

SottoschedaPI _griglia(String titolo, String tabella, List<FiltroSuperiore> filtri, String aiuto) => SottoschedaPI(
      Scheda.testo(titolo, suggerimento: aiuto),
      (schede, controller) => PaginaTabella(tabella: tabella, schede: schede, controllerSchede: controller, filtriSuperiori: filtri),
      tabelle: [tabella],
    );

SottoschedaPI _pagina(String titolo, Widget pagina, String aiuto) =>
    SottoschedaPI(Scheda.testo(titolo, suggerimento: aiuto), (schede, controller) => PaginaConSchede(schede: schede, controller: controller, child: pagina));

SottoschedaPI _rapporto(String titolo, String percorso, String vuoto, {void Function(Map<String, dynamic>)? suRiga}) => _pagina(
    titolo, Rapporto(percorso, base: percorsoFinanziamenti, titolo: 'finanziamenti ${titolo.toLowerCase()}', suRiga: suRiga, vuoto: vuoto), titolo);

/// Le fatture dei contratti finanziati: quelle di un contratto con più fonti aspettano la scelta.
class FattureFinanziate extends StatelessWidget {
  const FattureFinanziate({super.key});

  Future<bool> _assegna(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
    // solo le fonti comuni a tutte le fatture scelte
    final nomi = <int, String>{for (final p in (righe.first['possibili'] as List).cast<Map<String, dynamic>>()) p['id'] as int: '${p['nome']}'};
    for (final r in righe.skip(1)) {
      final sue = {for (final p in (r['possibili'] as List).cast<Map<String, dynamic>>()) p['id'] as int};
      nomi.removeWhere((id, _) => !sue.contains(id));
    }
    if (nomi.isEmpty) {
      mostraMessaggio(context, 'Le fatture scelte non hanno un finanziamento in comune: sceglile un contratto alla volta');
      return false;
    }
    final scelto = await showDialog<int>(
      context: context,
      builder: (context) => SimpleDialog(title: Text('Fonte di ${righe.length == 1 ? 'una fattura' : '${righe.length} fatture'}'), children: [
        for (final n in nomi.entries) SimpleDialogOption(onPressed: () => Navigator.pop(context, n.key), child: Text(n.value)),
      ]),
    );
    if (scelto == null || !context.mounted) return false;
    await context.read<ApiClient>().post('$percorsoFinanziamenti/fatture/fonte', {
      'finanziamento_id': scelto,
      'fatture': [for (final r in righe) [r['fattura_id'], r['contratto_id']]],
    });
    return true;
  }

  @override
  Widget build(BuildContext context) => Rapporto('fatture',
      base: percorsoFinanziamenti,
      titolo: 'fatture finanziate',
      vuoto: 'Nessuna fattura.',
      filtri: const [FiltroRapporto('quali', 'Fatture', {'tutte': 'Tutte', 'senza_fonte': 'Senza fonte'}, 'tutte')],
      azione: AzioneRapporto('Scegli la fonte', Icons.savings_outlined, _assegna, sceglibile: (r) => (r['possibili'] as List? ?? const []).length > 1));
}

/// L'elenco da consegnare al finanziatore, per un finanziamento alla volta.
class RendicontazioneFinanziamento extends StatefulWidget {
  const RendicontazioneFinanziamento({super.key});

  @override
  State<RendicontazioneFinanziamento> createState() => _RendicontazioneFinanziamentoState();
}

class _RendicontazioneFinanziamentoState extends State<RendicontazioneFinanziamento> {
  late Future<Map<String, dynamic>> _voci = _carica();

  Future<Map<String, dynamic>> _carica() => context.read<ApiClient>().get('/api/v1/patrimonio/finanziamenti/voci').then((r) => r as Map<String, dynamic>);

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _voci,
        riprova: () => setState(() => _voci = _carica()),
        builder: (context, d) {
          final voci = {for (final v in (d['voci'] as List).cast<Map<String, dynamic>>()) '${v['id']}': '${v['etichetta']}'};
          if (voci.isEmpty) return const Center(child: Text('Nessun finanziamento.'));
          return Rapporto('rendicontazione',
              base: percorsoFinanziamenti,
              titolo: 'rendicontazione',
              filtri: [FiltroRapporto('finanziamento', 'Finanziamento', voci, voci.keys.first)]);
        },
      );
}

class _DaAntincendio extends StatelessWidget {
  const _DaAntincendio();

  Future<bool> _importa(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
    if (!await conferma(context, 'Portare qui ${righe.length == 1 ? 'un finanziamento' : '${righe.length} finanziamenti'}?',
        'Le quote dei contratti sono la somma degli interventi stimati: controllale. In Prev. incendi non cambia niente.')) {
      return false;
    }
    if (!context.mounted) return false;
    final r = await context.read<ApiClient>().post('$percorsoFinanziamenti/antincendio', {'ids': [for (final x in righe) x['id']]}) as Map<String, dynamic>;
    if (context.mounted) mostraMessaggio(context, 'Finanziamenti creati: ${r['finanziamenti']}, contratti: ${r['contratti']}');
    return true;
  }

  @override
  Widget build(BuildContext context) => Rapporto('antincendio',
      base: percorsoFinanziamenti,
      titolo: 'finanziamenti antincendio',
      vuoto: 'I finanziamenti di Prev. incendi sono già tutti qui.',
      azione: AzioneRapporto('Porta qui', Icons.download_outlined, _importa, sceglibile: (_) => true));
}
