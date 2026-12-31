import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import 'accesso_moduli.dart';

/// Scelta dei file del fascicolo del contratto: solo quelli che l'utente può vedere.
class FinestraFascicolo extends StatefulWidget {
  const FinestraFascicolo({super.key, required this.api, required this.richiesta});

  final ApiClient api;
  final int richiesta;

  @override
  State<FinestraFascicolo> createState() => _FinestraFascicoloState();
}

class _FinestraFascicoloState extends State<FinestraFascicolo> {
  String _q = '';
  final _scelti = <String>{};
  late Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi() => widget.api.get('$percorsoAccesso/${widget.richiesta}/fascicolo', query: {'q': _q}).then((r) => r as Map<String, dynamic>);

  Future<void> _salva() async {
    try {
      final r = await widget.api.post('$percorsoAccesso/${widget.richiesta}/documenti', {'documenti': [..._scelti]});
      if (mounted) Navigator.pop(context, r as Map<String, dynamic>);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Documenti del fascicolo'),
        content: SizedBox(
          width: 640,
          height: 520,
          child: Column(children: [
            TextField(
              decoration: const InputDecoration(labelText: 'Cerca per nome, poi Invio', isDense: true, prefixIcon: Icon(Icons.search)),
              onSubmitted: (v) => setState(() {
                _q = v.trim();
                _dati = _leggi();
              }),
            ),
            Expanded(
              child: Caricamento<Map<String, dynamic>>(
                future: _dati,
                builder: (context, d) => ListView(children: [
                  if (d['avviso'] != null) Padding(padding: const EdgeInsets.all(8), child: Text('${d['avviso']}')),
                  for (final x in (d['documenti'] as List).cast<Map<String, dynamic>>())
                    CheckboxListTile(
                      dense: true,
                      value: _scelti.contains(x['id']),
                      onChanged: (v) => setState(() => v == true ? _scelti.add('${x['id']}') : _scelti.remove(x['id'])),
                      title: Text('${x['nome']}'),
                      subtitle: Text([x['fase'], if (x['impedimento'] != null) 'non si può oscurare'].nonNulls.join(' · ')),
                    ),
                ]),
              ),
            ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _scelti.isEmpty ? null : _salva, child: Text('Aggiungi (${_scelti.length})')),
        ],
      );
}

/// Copia oscurata: AURA cerca i dati una pagina per volta, la persona conferma o scarta ogni proposta, poi si produce un PDF fatto di sole immagini.
class FinestraOscuramento extends StatefulWidget {
  const FinestraOscuramento({super.key, required this.api, required this.documento});

  final ApiClient api;
  final Map<String, dynamic> documento;

  @override
  State<FinestraOscuramento> createState() => _FinestraOscuramentoState();
}

class _FinestraOscuramentoState extends State<FinestraOscuramento> {
  final _aggiungi = TextEditingController();
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _lavoro = false, _ferma = false;
  int _pagina = 0; // in lettura

  String get _via => '$percorsoAccesso/documenti/${widget.documento['id']}';
  List<Map<String, dynamic>> _lista(String k) => ((_d?[k] as List?) ?? const []).cast<Map<String, dynamic>>();
  Set<int> _numeri(String k) => {...((_d?[k] as List?) ?? const []).cast<int>()};

  @override
  void initState() {
    super.initState();
    _fai(() async {
      _mostra(await widget.api.get('$_via/oscuramento'));
      if (_lista('pagine').isEmpty) _mostra(await widget.api.post('$_via/oscuramento'));
    });
  }

  @override
  void dispose() {
    _ferma = true;
    _aggiungi.dispose();
    super.dispose();
  }

  void _mostra(Object? r) {
    if (!mounted) return;
    setState(() {
      _d = r as Map<String, dynamic>;
      _errore = null;
    });
  }

  Future<void> _fai(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) _d == null ? setState(() => _errore = e) : mostraErrore(context, e);
    } finally {
      if (mounted) {
        setState(() {
          _lavoro = false;
          _pagina = 0;
        });
      }
    }
  }

  Future<void> _cerca() => _fai(() async {
        _ferma = false;
        for (final p in _lista('pagine')) {
          if (_ferma || !mounted) return;
          if (p['cercata'] == true && p['avviso'] == null) continue;
          setState(() => _pagina = p['pagina'] as int);
          _mostra(await widget.api.post('$_via/oscuramento/pagine/${p['pagina']}'));
        }
      });

  Future<void> _scegli(Map<String, Object?> scelte) => _fai(() async => _mostra(await widget.api.put('$_via/oscuramento', scelte)));

  /// Come si dà una pagina: intera, coperta, fuori dalla copia, vista (senza testo, data così).
  Future<void> _paginaCome(int n, String? come) => _scegli({
        for (final k in ['intere', 'escluse', 'viste']) k: [..._numeri(k).difference({n}), if (k == come) n],
      });

  Future<void> _produci() => _fai(() async {
        final r = await widget.api.post('$_via/copia') as Map<String, dynamic>;
        _mostra(await widget.api.get('$_via/oscuramento'));
        if (mounted) mostraMessaggio(context, 'Copia pronta: ${r['pagine']} pagine, ${r['coperte']} coperture. Aprila e ricontrollala prima di consegnarla');
      });

  @override
  Widget build(BuildContext context) {
    final pagine = _lista('pagine'), dati = _lista('dati');
    final dubbi = dati.where((x) => x['copri'] == null).length;
    final daCercare = pagine.where((p) => p['cercata'] != true).length;
    return AlertDialog(
      title: Text('Oscura «${widget.documento['nome']}»'),
      content: SizedBox(
        width: 820,
        height: 620,
        child: _d == null
            ? Center(child: _errore == null ? const CircularProgressIndicator() : Text('$_errore', textAlign: TextAlign.center))
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (_lavoro) LinearProgressIndicator(minHeight: 3, value: _pagina == 0 ? null : _pagina / pagine.length),
                const Text('AURA propone, tu confermi ogni voce. La copia è fatta di immagini: il testo coperto non c\'è più. AURA può non vedere un dato: rileggi sempre la copia.'),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  FilledButton.icon(
                    icon: const Icon(Icons.search),
                    label: Text(_pagina > 0 ? 'Pagina $_pagina di ${pagine.length}' : 'Cerca i dati ($daCercare pagine)'),
                    onPressed: _lavoro ? null : _cerca,
                  ),
                  if (_pagina > 0) TextButton(onPressed: () => _ferma = true, child: const Text('Ferma')),
                  if (dubbi > 0) Text('Da decidere: $dubbi'),
                  SizedBox(
                    width: 260,
                    child: TextField(
                      controller: _aggiungi,
                      enabled: !_lavoro,
                      decoration: InputDecoration(
                        labelText: 'Copri anche questo testo',
                        isDense: true,
                        suffixIcon: IconButton(icon: const Icon(Icons.add), tooltip: 'Copri ovunque nel documento', onPressed: _lavoro ? null : () => _scegli({'aggiungi': _aggiungi.text.trim()})),
                      ),
                    ),
                  ),
                ]),
                const Divider(),
                Expanded(child: ListView(children: [for (final p in pagine) ..._unaPagina(p, dati)])),
              ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        if (_d?['copia_il'] != null)
          TextButton.icon(icon: const Icon(Icons.download_outlined), label: const Text('Scarica la copia'), onPressed: () => salvaFile(widget.api, '$_via/copia', '${widget.documento['nome']}')),
        FilledButton(onPressed: _lavoro || _d == null ? null : _produci, child: const Text('Produci la copia')),
      ],
    );
  }

  List<Widget> _unaPagina(Map<String, dynamic> p, List<Map<String, dynamic>> dati) {
    final n = p['pagina'] as int, cieca = p['senza_testo'] == true, tema = Theme.of(context);
    final come = _numeri('intere').contains(n) ? 'intere' : _numeri('escluse').contains(n) ? 'escluse' : _numeri('viste').contains(n) ? 'viste' : null;
    return [
      Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Pagina $n', style: tema.textTheme.titleSmall),
        for (final (k, testo) in [('intere', 'Coprila tutta'), ('escluse', 'Lasciala fuori'), if (cieca) ('viste', 'Vista: dalla così')])
          FilterChip(label: Text(testo), selected: come == k, onSelected: _lavoro ? null : (v) => _paginaCome(n, v ? k : null)),
        Text([
          if (p['cercata'] != true) 'da controllare',
          if (p['avviso'] != null) '${p['avviso']}',
          if (p['immagini'] == true && !cieca) 'contiene immagini: AURA non le legge',
        ].join(' · '), style: tema.textTheme.bodySmall),
      ]),
      if (come != 'intere' && come != 'escluse')
        for (final x in dati)
          if (x['pagina'] == n)
            ListTile(
              dense: true,
              contentPadding: const EdgeInsets.only(left: 12),
              title: Text('${x['contesto']}'),
              subtitle: Text(['${x['categoria']}'.replaceAll('_', ' ').toLowerCase(), x['motivo']].nonNulls.join(' · ')),
              trailing: SegmentedButton<bool>(
                emptySelectionAllowed: true,
                showSelectedIcon: false,
                segments: const [ButtonSegment(value: true, label: Text('Copri')), ButtonSegment(value: false, label: Text('Lascia'))],
                selected: {if (x['copri'] is bool) x['copri'] as bool},
                onSelectionChanged: _lavoro ? null : (s) => _scegli({'dati': {'${x['id']}': s.isEmpty ? null : s.first}}),
              ),
            ),
      const Divider(),
    ];
  }
}
