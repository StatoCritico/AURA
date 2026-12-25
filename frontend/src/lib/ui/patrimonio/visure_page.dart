import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'visure_accesso.dart';
import 'visure_archivio.dart';
import 'visure_scarica.dart';
import 'visure_sessione.dart';

/// Voce "Visure" (19/12/2026, progettazione/aura_visure_sister.md): quattro schede.
/// - Accedi: accesso assistito all'area riservata dell'Agenzia con il proprio SPID o la propria CIE
///   (canale SISTER dell'ente o Consultazione personale), nella pagina del browser del servizio;
/// - Scarica: visure aggiornate e storiche (PDF e XML), planimetrie, elaborato, mappe delle sedi scelte,
///   archiviate nella cartella `visure` per ambito e sede;
/// - Archivio: i file archiviati di una sede;
/// - Allinea dati: legge le visure della cartella del catasto e aggiorna le unità catastali dopo
///   l'anteprima delle differenze (invariata).
/// Sopra le schede, sempre visibile, lo stato della sessione ([BarraSessioneVisure]).
class VisurePatrimonio extends StatefulWidget {
  const VisurePatrimonio({super.key});

  @override
  State<VisurePatrimonio> createState() => _VisurePatrimonioState();
}

class _VisurePatrimonioState extends State<VisurePatrimonio> {
  late final SessioneVisure _sessione =
      SessioneVisure(ApiPatrimonio(apiDi(context)), puoUsare: !soloConsultazione(context));
  late final AppLifecycleListener _ciclo;

  @override
  void initState() {
    super.initState();
    // pagina nascosta (altra scheda del browser, finestra ridotta): niente interrogazioni
    _ciclo = AppLifecycleListener(onStateChange: (s) => _sessione.impostaVisibile(s == AppLifecycleState.resumed));
    _sessione.aggiorna();
    _sessione.riprendi();
  }

  @override
  void dispose() {
    _ciclo.dispose();
    _sessione.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<SessioneVisure>.value(
        value: _sessione,
        child: DefaultTabController(
          length: 4,
          child: Column(children: [
            const BarraSchede(scorrevole: false, schede: [
              Scheda(Icon(Icons.login), 'Accedi'),
              Scheda(Icon(Icons.cloud_download_outlined), 'Scarica'),
              Scheda(Icon(Icons.folder_open_outlined), 'Archivio'),
              Scheda(Icon(Icons.sync_alt), 'Allinea dati'),
            ]),
            Consumer<SessioneVisure>(builder: (context, s, _) => BarraSessioneVisure(sessione: s)),
            const Expanded(
              child: TabBarView(physics: NeverScrollableScrollPhysics(), children: [
                AccessoVisure(),
                ScaricaVisure(),
                ArchivioVisure(),
                _Allinea(),
              ]),
            ),
            const CreditiPagina(['visura-api']),
          ]),
        ),
      );
}

class _Allinea extends StatefulWidget {
  const _Allinea();

  @override
  State<_Allinea> createState() => _AllineaState();
}

class _AllineaState extends State<_Allinea> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  int _passo = 0;
  bool _lavoro = false;
  Map<String, dynamic>? _anteprima;
  final Map<String, Set<String>> _scelte = {'nuove': {}, 'modificate': {}, 'da_sopprimere': {}};
  Map<String, dynamic>? _esito;

  static const _titoli = {
    'nuove': 'Unità nuove',
    'modificate': 'Unità con dati cambiati',
    'da_sopprimere': 'Unità non più presenti nelle visure (da segnare come soppresse)',
  };

  Future<void> _leggi() async {
    setState(() => _lavoro = true);
    try {
      final a = await _ap.api.post('$percorsoPatrimonio/visure/allinea/anteprima', {}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _anteprima = a;
        _esito = null;
        for (final k in _scelte.keys) {
          _scelte[k] = {for (final x in (a[k] as List).cast<Map<String, dynamic>>()) x['chiave'] as String};
        }
        _passo = 1;
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _conferma() async {
    setState(() => _lavoro = true);
    try {
      final r = await _ap.api.post('$percorsoPatrimonio/visure/allinea/conferma',
          {for (final e in _scelte.entries) e.key: e.value.toList()}) as Map<String, dynamic>;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  String _descrivi(String voce, Map<String, dynamic> x) {
    final k = (x['chiave'] as String).split('|');
    final nome = '${k[0]} ${k[1]}${k[2].isEmpty ? '' : ' sez ${k[2]}'} fg ${k[3]} part ${k[4]}${k[5].isEmpty ? '' : ' sub ${k[5]}'}';
    if (voce == 'modificate') {
      final d = (x['differenze'] as Map<String, dynamic>).entries.map((e) {
        final v = e.value as List;
        return '${e.key}: ${v[0] ?? '—'} → ${v[1] ?? '—'}';
      }).join('; ');
      return '$nome — $d';
    }
    if (voce == 'nuove') {
      final dati = x['dati'] as Map<String, dynamic>;
      return '$nome — ${dati['categoria'] ?? dati['qualita'] ?? ''}${x['sede_id'] == null ? ' (sede da assegnare)' : ''}';
    }
    return nome;
  }

  @override
  Widget build(BuildContext context) {
    final a = _anteprima;
    return Stepper(
      currentStep: _passo,
      onStepTapped: (i) => setState(() => _passo = i <= 1 || a != null ? i : _passo),
      controlsBuilder: (c, d) => const SizedBox(),
      steps: [
        Step(
          title: const Text('Leggi le visure della cartella'),
          isActive: true,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Si leggono i PDF delle visure e i risultati di visura-api nella cartella del catasto '
                '(Archivi → Percorsi). Intestatari e codici fiscali non vengono salvati.'),
            const SizedBox(height: 8),
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: _lavoro ? null : _leggi,
                icon: _lavoro ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.search),
                label: const Text('Leggi la cartella'),
              ),
            ),
          ]),
        ),
        Step(
          title: const Text('Controlla le differenze'),
          isActive: _passo >= 1,
          content: a == null
              ? const Text('Prima leggi la cartella.')
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('Cartella: ${a['cartella']} — ${(a['files'] as List).length} file, '
                      '${(a['files'] as List).where((f) => (f as Map)['esito'] != 'letta').length} non letti; '
                      '${a['invariate']} unità invariate.'),
                  for (final f in (a['files'] as List).cast<Map<String, dynamic>>().where((f) => f['esito'] != 'letta'))
                    Text('• ${f['file']}: ${f['nota']}', style: Theme.of(context).textTheme.bodySmall),
                  for (final voce in _titoli.keys) ...[
                    const SizedBox(height: 12),
                    Row(children: [
                      Expanded(
                        child: Text('${_titoli[voce]} (${(a['conteggi'] as Map)[voce]})',
                            style: Theme.of(context).textTheme.titleSmall),
                      ),
                      ScaricaTabella.mappe(titolo: _titoli[voce]!, compatto: true, elenco: (a[voce] as List).cast<Map<String, dynamic>>(), colonne: {
                        for (final (i, t) in const ['Catasto', 'Codice catastale', 'Sezione', 'Foglio', 'Particella', 'Subalterno'].indexed)
                          t: (x) => (x['chiave'] as String).split('|')[i],
                        'Dettagli': (x) => _descrivi(voce, x.cast()).split(' — ').skip(1).join(' — '),
                      }),
                      TextButton(
                        onPressed: () => setState(() => _scelte[voce]!.isEmpty
                            ? _scelte[voce]!.addAll((a[voce] as List).map((x) => (x as Map)['chiave'] as String))
                            : _scelte[voce]!.clear()),
                        child: Text(_scelte[voce]!.isEmpty ? 'Tutte' : 'Nessuna'),
                      ),
                    ]),
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxHeight: 240),
                      child: ListView(shrinkWrap: true, children: [
                        for (final x in (a[voce] as List).cast<Map<String, dynamic>>())
                          CheckboxListTile(
                            dense: true,
                            value: _scelte[voce]!.contains(x['chiave']),
                            title: Text(_descrivi(voce, x)),
                            onChanged: (v) => setState(
                                () => v == true ? _scelte[voce]!.add(x['chiave'] as String) : _scelte[voce]!.remove(x['chiave'])),
                          ),
                      ]),
                    ),
                  ],
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: () => setState(() => _passo = 2),
                    child: const Text('Avanti'),
                  ),
                ]),
        ),
        Step(
          title: const Text('Conferma'),
          isActive: _passo >= 2,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Si applicano ${_scelte['nuove']!.length} unità nuove, ${_scelte['modificate']!.length} modifiche '
                'e ${_scelte['da_sopprimere']!.length} soppressioni.'),
            const SizedBox(height: 8),
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: _lavoro || a == null || _esito != null ? null : _conferma,
                icon: const Icon(Icons.check),
                label: const Text('Aggiorna il catasto'),
              ),
            ),
            if (_esito != null)
              Text('Fatto: ${(_esito!['applicate'] as Map)['nuove']} nuove, ${(_esito!['applicate'] as Map)['modificate']} '
                  'modificate, ${(_esito!['applicate'] as Map)['da_sopprimere']} soppresse; '
                  '${_esito!['visure_registrate']} visure registrate.'),
          ]),
        ),
      ],
    );
  }
}
