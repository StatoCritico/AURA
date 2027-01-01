import 'package:flutter/material.dart';

import '../util/download.dart';
import 'comuni.dart';

/// AURA-Home → «Scadenze nel calendario»: si scelgono le aree, il periodo e i promemoria e si scarica un file .ics da aprire con il
/// proprio calendario (api/src/routers/calendario.py). Solo un file: AURA non pubblica nessun indirizzo.
class FinestraCalendario extends StatefulWidget {
  const FinestraCalendario({super.key});

  @override
  State<FinestraCalendario> createState() => _FinestraCalendarioState();
}

class _FinestraCalendarioState extends State<FinestraCalendario> {
  static const _base = '/api/v1/calendario';
  static const _quando = {0: 'Il giorno stesso', 1: 'Il giorno prima', 3: '3 giorni prima', 7: '7 giorni prima', 15: '15 giorni prima', 30: '30 giorni prima', 60: '60 giorni prima', 90: '90 giorni prima'};

  late DateTime _dal, _al;
  bool _miei = false;
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _lettura = false;
  int _richiesta = 0;
  final Set<String> _tolte = {};
  final Set<int> _promemoria = {7};

  @override
  void initState() {
    super.initState();
    final oggi = DateTime.now();
    _dal = DateTime(oggi.year, oggi.month, oggi.day);
    _al = DateTime(oggi.year + 1, oggi.month, oggi.day);
    _leggi();
  }

  Map<String, String> get _query => {'dal': isoData(_dal), 'al': isoData(_al), if (_miei) 'miei': '1'};

  Future<void> _leggi() async {
    final n = ++_richiesta;
    setState(() {
      _lettura = true;
      _errore = null;
    });
    try {
      final d = await apiDi(context).get(_base, query: _query) as Map<String, dynamic>;
      if (mounted && n == _richiesta) setState(() => _d = d);
    } catch (e) {
      if (mounted && n == _richiesta) setState(() => _errore = e);
    } finally {
      if (mounted && n == _richiesta) setState(() => _lettura = false);
    }
  }

  List<Map<String, dynamic>> get _categorie => (_d?['categorie'] as List? ?? const []).cast<Map<String, dynamic>>();
  List<Map<String, dynamic>> get _scelte => [for (final c in _categorie) if (((c['eventi'] as int?) ?? 0) > 0 && !_tolte.contains(c['codice'])) c];

  Future<void> _giorno(bool inizio) async {
    final d = await scegliData(context, inizio ? _dal : _al);
    if (d == null || !mounted) return;
    setState(() => inizio ? _dal = d : _al = d);
    await _leggi();
  }

  Future<void> _scarica() async {
    await salvaFile(apiDi(context), '$_base/scadenze.ics', 'scadenze_aura.ics', query: {
      ..._query,
      'categorie': _scelte.map((c) => c['codice']).join(','),
      if (_promemoria.isNotEmpty) 'promemoria': (_promemoria.toList()..sort()).join(','),
    });
  }

  String _nota(Map<String, dynamic> c) {
    if (c['errore'] != null) return '${c['errore']}';
    if (c['scaricabile'] != true) return 'Le vedi in AURA; per portarle nel calendario serve il permesso «Usa»';
    final n = c['eventi'] as int;
    return '${c['descrizione']}. ${n == 0 ? 'Nessuna nel periodo' : n == 1 ? '1 scadenza' : '$n scadenze'}';
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final totale = _scelte.fold<int>(0, (s, c) => s + (c['eventi'] as int));
    return AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      title: const Text('Scadenze nel calendario'),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('AURA prepara un file con le scadenze: aprilo con Outlook, con Google Calendar («Importa») o sul telefono. È una copia: '
                'se in AURA cambia una data, riscaricalo. Gli eventi hanno sempre lo stesso codice, così quasi tutti i calendari li aggiornano invece di '
                'raddoppiarli: se il tuo li raddoppia, usa un calendario a parte e svuotalo prima.'),
            const SizedBox(height: 12),
            Wrap(spacing: 8, runSpacing: 8, children: [
              OutlinedButton.icon(onPressed: () => _giorno(true), icon: const Icon(Icons.today, size: 18), label: Text('Dal ${formatData(isoData(_dal))}')),
              OutlinedButton.icon(onPressed: () => _giorno(false), icon: const Icon(Icons.event, size: 18), label: Text('Al ${formatData(isoData(_al))}')),
            ]),
            CheckboxListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: _miei,
              title: const Text('Dei contratti, solo quelli di cui sono RUP o assistente'),
              onChanged: (v) {
                setState(() => _miei = v == true);
                _leggi();
              },
            ),
            const Divider(),
            if (_errore != null) ...[
              Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
              TextButton.icon(onPressed: _leggi, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
            ] else if (_d == null)
              const Center(child: Padding(padding: EdgeInsets.all(16), child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')))
            else if (_categorie.isEmpty)
              const Text('Il tuo gruppo non vede nessuna pagina con scadenze: chiedi all\'amministratore.')
            else
              for (final c in _categorie)
                CheckboxListTile(
                  key: Key('categoria-${c['codice']}'),
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: _scelte.contains(c),
                  title: Text('${c['nome']}'),
                  subtitle: Text(_nota(c)),
                  onChanged: ((c['eventi'] as int?) ?? 0) == 0
                      ? null
                      : (v) => setState(() => v == true ? _tolte.remove(c['codice']) : _tolte.add('${c['codice']}')),
                ),
            const Divider(),
            Text('Promemoria', style: tema.textTheme.titleSmall),
            const SizedBox(height: 4),
            Wrap(spacing: 6, runSpacing: 6, children: [
              for (final n in (_d?['promemoria'] as List? ?? _quando.keys.toList()).cast<int>())
                FilterChip(
                  label: Text(_quando[n] ?? '$n giorni prima'),
                  selected: _promemoria.contains(n),
                  onSelected: (v) => setState(() => v ? _promemoria.add(n) : _promemoria.remove(n)),
                ),
            ]),
            const SizedBox(height: 4),
            Text('Suonano alle 9. Alcuni calendari li ignorano e usano i propri.', style: tema.textTheme.bodySmall),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        FilledButton.icon(
          onPressed: _lettura || _errore != null || totale == 0 ? null : _scarica,
          icon: const Icon(Icons.download_outlined),
          label: Text(totale == 0 ? 'Scarica' : totale == 1 ? 'Scarica 1 scadenza' : 'Scarica $totale scadenze'),
        ),
      ],
    );
  }
}
