import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../affitti/rapporto.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'garanzie_esame.dart';

const percorsoGaranzie = '/api/v1/garanzie';

/// Contratti → Garanzie e polizze (31/12/2026, progettazione/aura_garanzie.md): il registro (griglia con importazione dal foglio Excel), il dovuto e lo
/// svincolo calcolati dall'API, gli avvisi e l'esame delle polizze.
class GaranziePagina extends StatefulWidget {
  const GaranziePagina({super.key});

  static const schede = [
    Scheda.testo('Registro', suggerimento: 'Una riga per garanzia: si importa ed esporta in Excel'),
    Scheda.testo('Calcoli', suggerimento: 'Importo dovuto e svincolo, con formula e norma'),
    Scheda.testo('Controlli', suggerimento: 'Avvisi: importi, scadenze, garanzie che mancano'),
    Scheda.testo('Esame delle polizze', suggerimento: 'Carica una polizza e controlla le sue clausole'),
  ];

  @override
  State<GaranziePagina> createState() => _GaranziePaginaState();
}

class _GaranziePaginaState extends State<GaranziePagina> with SingleTickerProviderStateMixin {
  final _nav = NavigatorePatrimonio();
  late final _sotto = TabController(length: GaranziePagina.schede.length, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    _nav.dispose();
    super.dispose();
  }

  void _apriGaranzia(Object? id) {
    if (id is! int) return;
    _nav.vai('garanzie', id: id);
    _sotto.index = 0;
  }

  /// Che cosa fare dalla riga di un rapporto.
  Future<void> _azioni(Map<String, dynamic> r) async {
    final scelta = await showDialog<String>(
      context: context,
      builder: (context) => SimpleDialog(title: Text('${r['contratto']}'), children: [
        Padding(padding: const EdgeInsets.fromLTRB(24, 0, 24, 8), child: Text('${r['dettaglio'] ?? r['formula'] ?? ''}')),
        if (r['id'] != null) SimpleDialogOption(onPressed: () => Navigator.pop(context, 'riga'), child: const Text('Vai alla garanzia')),
        if (r['integrabile'] == true || r['codice'] == 'manca' || r['codice'] == 'da_valutare' || (r['differenza'] is num && (r['differenza'] as num) < 0))
          SimpleDialogOption(onPressed: () => Navigator.pop(context, 'integrazione'), child: const Text('Bozza della richiesta all\'impresa')),
        if (r['codice'] == 'svincolo' || (r['da_svincolare'] is num && (r['da_svincolare'] as num) > 0))
          SimpleDialogOption(onPressed: () => Navigator.pop(context, 'svincolo'), child: const Text('Bozza della comunicazione di svincolo')),
      ]),
    );
    if (!mounted) return;
    switch (scelta) {
      case 'riga':
        _apriGaranzia(r['id']);
      case 'integrazione':
        await apriBozza(context, '$percorsoGaranzie/integrazione', {'contratto_id': '${r['contratto_id']}', 'tipo': '${r['tipo']}'});
      case 'svincolo':
        await apriBozza(context, '$percorsoGaranzie/${r['id']}/svincolo');
    }
  }

  Widget _rapporto(Widget rapporto) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: GaranziePagina.schede, controller: _sotto),
        Expanded(child: rapporto),
      ]);

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<NavigatorePatrimonio>.value(
        value: _nav,
        child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
          PaginaTabella(
            tabella: 'garanzie',
            schede: GaranziePagina.schede,
            controllerSchede: _sotto,
            filtriSuperiori: const [
              FiltroSuperiore('contratto_id', 'contratti', 'Contratto'),
              FiltroSuperiore.scelte('stato', 'Stato', {'Attiva': 'Attive', 'Svincolata': 'Svincolate', 'Non richiesta': 'Non richieste'}),
            ],
            azioniScheda: (context, riga) => [
              AzioneModifica(
                child: OutlinedButton.icon(
                  key: const ValueKey('esamina-riga'),
                  icon: const Icon(Icons.fact_check_outlined),
                  label: const Text('Esamina la polizza'),
                  onPressed: () async {
                    if (await nuovoEsame(context, garanzia: riga) && mounted) _sotto.index = 3;
                  },
                ),
              ),
              OutlinedButton.icon(
                icon: const Icon(Icons.lock_open_outlined),
                label: const Text('Svincolo'),
                onPressed: () => apriBozza(context, '$percorsoGaranzie/${riga['id']}/svincolo'),
              ),
              OutlinedButton.icon(
                icon: const Icon(Icons.add_card_outlined),
                label: const Text('Chiedi integrazione'),
                onPressed: () => apriBozza(context, '$percorsoGaranzie/integrazione', {'contratto_id': '${riga['contratto_id']}', 'tipo': '${riga['tipo']}'}),
              ),
            ],
          ),
          _rapporto(Rapporto('calcoli', base: percorsoGaranzie, titolo: 'garanzie calcoli', suRiga: _azioni, vuoto: 'Nessuna garanzia attiva nel registro.')),
          _rapporto(Rapporto('controlli', base: percorsoGaranzie, titolo: 'garanzie controlli', suRiga: _azioni, vuoto: 'Nessun avviso.', filtri: const [
            FiltroRapporto('gravita', 'Gravità', {'': 'Tutte', 'alta': 'Alta', 'media': 'Media', 'bassa': 'Bassa'}, ''),
          ])),
          Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            BarraSecondaria(schede: GaranziePagina.schede, controller: _sotto),
            Expanded(child: EsamiGaranzie(suRegistrata: _apriGaranzia)),
          ]),
        ]),
      );
}

/// Legge una bozza dall'API e la apre da correggere; si scarica in Word o LibreOffice, AURA non la invia.
Future<void> apriBozza(BuildContext context, String percorso, [Map<String, String>? query]) async {
  final api = context.read<ApiClient>();
  try {
    final r = await api.get(percorso, query: query) as Map<String, dynamic>;
    if (!context.mounted) return;
    await showDialog<void>(context: context, builder: (_) => BozzaLettera(api: api, titolo: '${r['titolo']}', testo: '${r['testo']}', norma: r['norma'] as String?));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

class BozzaLettera extends StatefulWidget {
  const BozzaLettera({super.key, required this.api, required this.titolo, required this.testo, this.norma});

  final ApiClient api;
  final String titolo;
  final String testo;
  final String? norma;

  @override
  State<BozzaLettera> createState() => _BozzaLetteraState();
}

class _BozzaLetteraState extends State<BozzaLettera> {
  late final _testo = TextEditingController(text: widget.testo);
  bool _lavoro = false;

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  Future<void> _scarica(String formato) async {
    setState(() => _lavoro = true);
    try {
      final b = await widget.api.postBytes('$percorsoGaranzie/documento', {'titolo': widget.titolo, 'testo': _testo.text, 'formato': formato});
      scaricaBytes(b, '${widget.titolo.replaceAll(RegExp(r'[^A-Za-z0-9]+'), '_')}.$formato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        content: SizedBox(
          width: 760,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('È una bozza: correggila e completa le parti fra parentesi quadre.', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 8),
            Flexible(
              child: TextField(key: const ValueKey('testo-bozza'), controller: _testo, maxLines: null, minLines: 8, decoration: const InputDecoration(border: OutlineInputBorder())),
            ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
          AzioneModifica(child: OutlinedButton(onPressed: _lavoro ? null : () => _scarica('odt'), child: const Text('LibreOffice'))),
          AzioneModifica(child: FilledButton(onPressed: _lavoro ? null : () => _scarica('docx'), child: const Text('Scarica in Word'))),
        ],
      );
}
