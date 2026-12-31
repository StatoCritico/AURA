import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show numeroItaliano;
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../visualizzatore_pdf.dart';
import 'garanzie.dart';

const _colori = {
  'verde': (Icons.check_circle, Colors.green, 'In regola'),
  'giallo': (Icons.error, Colors.orange, 'Da leggere'),
  'rosso': (Icons.cancel, Colors.red, 'Non va bene'),
  'da_controllare': (Icons.help, Colors.blueGrey, 'Da controllare'),
};
const _stati = {'in_coda': 'In attesa', 'in_corso': 'In lettura', 'completato': 'Esaminata', 'errore': 'Non riuscito'};

/// Chiede il file (e il contratto, se non si parte da una [garanzia]) e avvia l'esame; vero se è partito.
Future<bool> nuovoEsame(BuildContext context, {Map<String, dynamic>? garanzia}) async =>
    await showDialog<bool>(context: context, builder: (_) => _NuovoEsame(api: context.read<ApiClient>(), garanzia: garanzia)) ?? false;

class _NuovoEsame extends StatefulWidget {
  const _NuovoEsame({required this.api, this.garanzia});

  final ApiClient api;
  final Map<String, dynamic>? garanzia;

  @override
  State<_NuovoEsame> createState() => _NuovoEsameState();
}

class _NuovoEsameState extends State<_NuovoEsame> {
  FileScelto? _file;
  Voce? _contratto;
  String? _tipo;
  bool _lavoro = false;
  int _giro = 0;

  static const tipi = [
    'Definitiva', 'Provvisoria', 'Anticipazione', 'Rata di saldo', 'Buon adempimento', 'Per la risoluzione', 'CAR e RCT', 'Postuma decennale', 'Responsabilità professionale',
  ]; // fmt: skip

  Future<Iterable<Voce>> _cerca(String q) async {
    final giro = ++_giro;
    await Future<void>.delayed(const Duration(milliseconds: 250));
    if (giro != _giro) return const [];
    try {
      return (await ApiPatrimonio(widget.api).voci('contratti', q: q)).take(30);
    } on ApiException {
      return const [];
    }
  }

  Future<void> _avvia() async {
    setState(() => _lavoro = true);
    try {
      await widget.api.postMultipart('$percorsoGaranzie/esami',
          campi: {if (widget.garanzia != null) 'garanzia_id': '${widget.garanzia!['id']}' else 'contratto_id': '${_contratto!.id}', 'tipo': ?_tipo},
          campoFile: 'file', bytes: _file!.bytes, nomeFile: _file!.name);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Esamina una polizza'),
        content: SizedBox(
          width: 520,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            OutlinedButton.icon(
              icon: const Icon(Icons.upload_file),
              label: Text(_file?.name ?? 'Scegli il PDF (anche firmato o scansione)', overflow: TextOverflow.ellipsis),
              onPressed: () async {
                final f = await scegliFile(const ['pdf', 'p7m']);
                if (f != null && mounted) setState(() => _file = f);
              },
            ),
            if (widget.garanzia == null) ...[
              const SizedBox(height: 12),
              Autocomplete<Voce>(
                displayStringForOption: (v) => v.etichetta,
                optionsBuilder: (v) => _cerca(v.text),
                onSelected: (v) => setState(() => _contratto = v),
                fieldViewBuilder: (_, testo, fuoco, _) => TextField(
                  key: const ValueKey('contratto-esame'),
                  controller: testo,
                  focusNode: fuoco,
                  decoration: const InputDecoration(labelText: 'Contratto', hintText: 'Codice o titolo', prefixIcon: Icon(Icons.search), border: OutlineInputBorder()),
                ),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String?>(
                initialValue: _tipo,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Tipo', border: OutlineInputBorder()),
                items: [const DropdownMenuItem(value: null, child: Text('Lo cerca AURA nel testo')), for (final t in tipi) DropdownMenuItem(value: t, child: Text(t))],
                onChanged: (v) => setState(() => _tipo = v),
              ),
            ],
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
          FilledButton(onPressed: _lavoro || _file == null || (widget.garanzia == null && _contratto == null) ? null : _avvia, child: const Text('Esamina')),
        ],
      );
}

/// Elenco degli esami e, scelto uno, il suo esito punto per punto.
class EsamiGaranzie extends StatefulWidget {
  const EsamiGaranzie({super.key, required this.suRegistrata});

  final void Function(Object? garanziaId) suRegistrata;

  @override
  State<EsamiGaranzie> createState() => _EsamiGaranzieState();
}

class _EsamiGaranzieState extends State<EsamiGaranzie> {
  late final _api = context.read<ApiClient>();
  late Future<List<Map<String, dynamic>>> _dati = _carica();
  Timer? _attesa;
  String? _aperto;

  @override
  void dispose() {
    _attesa?.cancel();
    super.dispose();
  }

  Future<List<Map<String, dynamic>>> _carica() async {
    final r = await _api.get('$percorsoGaranzie/esami') as Map<String, dynamic>;
    final esami = ((r['esami'] as List?) ?? const []).cast<Map<String, dynamic>>();
    _attesa?.cancel();
    if (mounted && esami.any((e) => e['stato'] == 'in_coda' || e['stato'] == 'in_corso')) _attesa = Timer(const Duration(seconds: 6), _ricarica);
    return esami;
  }

  void _ricarica() {
    if (mounted) setState(() => _dati = _carica());
  }

  Widget _riga(Map<String, dynamic> e) => Card(
        child: ListTile(
          leading: Icon(e['stato'] == 'errore' ? Icons.error_outline : e['stato'] == 'completato' ? Icons.description_outlined : Icons.hourglass_empty),
          title: Text('${e['nome']}'),
          subtitle: Text([e['contratto'], e['tipo'], formatData(e['creato_il']), if (e['garanzia_id'] != null) 'nel registro', e['errore']].where((x) => x != null && x != '').join(' · ')),
          trailing: e['stato'] != 'completato'
              ? Text(_stati[e['stato']] ?? '')
              : Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  for (final c in _colori.entries)
                    if (e[c.key] is int && (e[c.key] as int) > 0)
                      Tooltip(
                        message: c.value.$3,
                        child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(c.value.$1, color: c.value.$2, size: 18), Text(' ${e[c.key]}')]),
                      ),
                ]),
          onTap: () => setState(() => _aperto = '${e['id']}'),
        ),
      );

  @override
  Widget build(BuildContext context) {
    if (_aperto != null) {
      return EsitoEsame(
        key: ValueKey(_aperto),
        id: _aperto!,
        suIndietro: () => setState(() {
          _aperto = null;
          _dati = _carica();
        }),
        suRegistrata: widget.suRegistrata,
      );
    }
    return Caricamento<List<Map<String, dynamic>>>(
      future: _dati,
      riprova: _ricarica,
      builder: (context, esami) => ListView(padding: const EdgeInsets.all(12), children: [
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('nuovo-esame'),
              icon: const Icon(Icons.fact_check_outlined),
              label: const Text('Esamina una polizza'),
              onPressed: () async {
                if (await nuovoEsame(context)) _ricarica();
              },
            ),
          ),
          ScaricaTabella.mappe(titolo: 'esami delle polizze', elenco: esami, colonne: const {
            'File': 'nome', 'Contratto': 'contratto', 'Tipo': 'tipo', 'Stato': 'stato', 'Caricato il': 'creato_il', 'Da': 'creato_da', 'In regola': 'verde', 'Da leggere': 'giallo',
            'Non va bene': 'rosso', 'Da controllare': 'da_controllare',
          }), // fmt: skip
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: _ricarica),
        ]),
        const SizedBox(height: 8),
        if (esami.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Nessun esame: carica il PDF di una polizza o di una fideiussione.', textAlign: TextAlign.center)),
        for (final e in esami) _riga(e),
      ]),
    );
  }
}

class EsitoEsame extends StatefulWidget {
  const EsitoEsame({super.key, required this.id, required this.suIndietro, required this.suRegistrata});

  final String id;
  final VoidCallback suIndietro;
  final void Function(Object? garanziaId) suRegistrata;

  @override
  State<EsitoEsame> createState() => _EsitoEsameState();
}

class _EsitoEsameState extends State<EsitoEsame> {
  late final _api = context.read<ApiClient>();
  late Future<Map<String, dynamic>> _dati = _carica();
  Timer? _attesa;
  int? _pagina; // pagina del PDF aperta accanto

  String get _url => '$percorsoGaranzie/esami/${widget.id}';

  @override
  void dispose() {
    _attesa?.cancel();
    super.dispose();
  }

  Future<Map<String, dynamic>> _carica() async {
    final r = await _api.get(_url) as Map<String, dynamic>;
    _attesa?.cancel();
    if (mounted && (r['stato'] == 'in_coda' || r['stato'] == 'in_corso')) _attesa = Timer(const Duration(seconds: 5), _ricarica);
    return r;
  }

  void _ricarica() {
    if (mounted) setState(() => _dati = _carica());
  }

  Future<void> _fai(Future<void> Function() azione) async {
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _pdf(int pagina) => VisualizzatorePdf(key: ValueKey('pdf-$pagina'), url: _api.uri('$_url/file').replace(fragment: 'page=$pagina'));

  void _apriPdf(int pagina) {
    if (MediaQuery.sizeOf(context).width < 900) {
      Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => Scaffold(appBar: AppBar(title: Text('Pagina $pagina')), body: _pdf(pagina))));
    } else {
      setState(() => _pagina = pagina);
    }
  }

  Future<void> _registra(Map<String, dynamic> e) async {
    final id = await showDialog<Object>(context: context, builder: (_) => _Registra(api: _api, url: _url, esame: e));
    if (id != null && mounted) {
      mostraMessaggio(context, 'Garanzia nel registro. Resta da fare il controllo presso il garante.');
      widget.suRegistrata(id);
    }
  }

  Widget _punto(Map<String, dynamic> p) {
    final (icona, colore, nome) = _colori[p['colore']] ?? _colori['da_controllare']!;
    final tema = Theme.of(context).textTheme;
    final pagina = p['pagina'];
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Tooltip(message: nome, child: Icon(icona, color: colore, semanticLabel: nome)),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${p['titolo']}', style: tema.titleSmall),
              Text('${p['esito']}'),
              if (p['frase'] != null) Padding(padding: const EdgeInsets.only(top: 4), child: SelectableText('«${p['frase']}»', style: tema.bodySmall?.copyWith(fontStyle: FontStyle.italic))),
              Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                if (pagina is int) TextButton(onPressed: () => _apriPdf(pagina), child: Text('Pagina $pagina')),
                if ('${p['norma'] ?? ''}'.isNotEmpty) Text('${p['norma']}', style: tema.bodySmall),
              ]),
            ]),
          ),
        ]),
      ),
    );
  }

  Widget _esito(Map<String, dynamic> e) {
    final tema = Theme.of(context).textTheme;
    final x = e['esito'] as Map<String, dynamic>?;
    final pronto = e['stato'] == 'completato' && x != null;
    final punti = ((x?['punti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final dati = ((x?['dati'] as Map?) ?? const {}).values.cast<Map<String, dynamic>>();
    final modifiche = (x?['modifiche'] as List?) ?? const [];
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        IconButton(tooltip: 'Torna all\'elenco', icon: const Icon(Icons.arrow_back), onPressed: widget.suIndietro),
        Text('${e['nome']}', style: tema.titleMedium),
        if (pronto) ...[
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('registra-esame'),
              icon: const Icon(Icons.playlist_add_check),
              label: Text(e['garanzia_id'] == null ? 'Aggiungi al registro' : 'Aggiorna il registro'),
              onPressed: () => _registra(e),
            ),
          ),
          OutlinedButton.icon(icon: const Icon(Icons.mail_outline), label: const Text('Bozza della richiesta'), onPressed: () => apriBozza(context, '$_url/richiesta')),
          ScaricaTabella.mappe(titolo: 'esame ${e['nome']}', elenco: punti, colonne: {
            'Punto': 'titolo', 'Esito': (Map r) => _colori[r['colore']]?.$3, 'Che cosa risulta': 'esito', 'Frase': 'frase', 'Pagina': 'pagina', 'Norma': 'norma', 'Da chiedere': 'chiedi',
          }), // fmt: skip
        ],
        OutlinedButton.icon(icon: const Icon(Icons.picture_as_pdf_outlined), label: const Text('Apri il PDF'), onPressed: () => _apriPdf(1)),
        if (e['stato'] == 'completato' || e['stato'] == 'errore')
          AzioneModifica(
            child: TextButton(
              onPressed: () => _fai(() async {
                await _api.post('$_url/ripeti', {});
                _ricarica();
              }),
              child: const Text('Ripeti l\'esame'),
            ),
          ),
        if (e['garanzia_id'] == null && (e['stato'] == 'completato' || e['stato'] == 'errore'))
          AzioneModifica(
            child: IconButton(
              tooltip: 'Elimina l\'esame',
              icon: const Icon(Icons.delete_outline),
              onPressed: () => _fai(() async {
                if (!await conferma(context, 'Eliminare l\'esame?', 'Si toglie anche il file caricato.')) return;
                await _api.delete(_url);
                widget.suIndietro();
              }),
            ),
          ),
      ]),
      Text([e['contratto'], e['tipo'] ?? 'tipo da indicare'].join(' · '), style: tema.bodySmall),
      const SizedBox(height: 8),
      if (e['stato'] == 'in_coda' || e['stato'] == 'in_corso') ...[
        const LinearProgressIndicator(),
        const SizedBox(height: 8),
        const Text('AURA sta leggendo la polizza: può volerci qualche minuto. Puoi chiudere la pagina e tornare dopo.'),
      ],
      if (e['errore'] != null) Text('Esame non riuscito: ${e['errore']}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (pronto) ...[
        for (final a in (x['avvertenze'] as List?) ?? const []) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('$a', style: tema.bodySmall)),
        for (final p in punti) _punto(p),
        if (modifiche.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text('Modifiche da chiedere', style: tema.titleSmall),
          for (final m in modifiche) Text('• $m'),
        ],
        const SizedBox(height: 12),
        Text('Dati letti', style: tema.titleSmall),
        if (dati.isEmpty) const Text('Nessun dato trovato: scrivili a mano aggiungendo la garanzia al registro.'),
        for (final d in dati)
          Text('${d['etichetta']}: ${d['valore'] == null ? d['frase'] : d['valore'] is num ? '${numeroItaliano(d['valore'])} €' : RegExp(r'^\d{4}-\d\d-\d\d$').hasMatch('${d['valore']}') ? formatData(d['valore']) : d['valore']} (pag. ${d['pagina']})'),
      ],
    ]);
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, e) => _pagina == null || MediaQuery.sizeOf(context).width < 900
            ? _esito(e)
            : Row(children: [
                Expanded(child: _esito(e)),
                const VerticalDivider(width: 1),
                Expanded(
                  child: Column(children: [
                    Align(alignment: Alignment.centerRight, child: IconButton(tooltip: 'Chiudi il PDF', icon: const Icon(Icons.close), onPressed: () => setState(() => _pagina = null))),
                    Expanded(child: _pdf(_pagina!)),
                  ]),
                ),
              ]),
      );
}

/// La riga proposta per il registro: si corregge e si conferma.
class _Registra extends StatefulWidget {
  const _Registra({required this.api, required this.url, required this.esame});

  final ApiClient api;
  final String url;
  final Map<String, dynamic> esame;

  @override
  State<_Registra> createState() => _RegistraState();
}

class _RegistraState extends State<_Registra> {
  static const _campi = {
    'garante': 'Garante', 'numero': 'Numero', 'importo_prestato': 'Importo prestato €', 'massimale_rct': 'Massimale RCT €', 'decorrenza': 'Decorrenza (gg/mm/aaaa)',
    'scadenza': 'Scadenza (gg/mm/aaaa; vuota se vale fino al collaudo)', 'note': 'Note',
  }; // fmt: skip
  late final Map<String, dynamic> _proposta = (widget.esame['proposta'] as Map<String, dynamic>?) ?? const {};
  late final _testi = {for (final c in _campi.keys) c: TextEditingController(text: _scritto(c))};
  late String _tipo = '${_proposta['tipo'] ?? 'Definitiva'}';
  bool _lavoro = false;
  String? _errore;

  String _scritto(String campo) {
    final v = _proposta[campo];
    if (v == null) return '';
    return v is num ? numeroItaliano(v) : const {'decorrenza', 'scadenza'}.contains(campo) ? formatData(v) : '$v';
  }

  @override
  void dispose() {
    for (final t in _testi.values) {
      t.dispose();
    }
    super.dispose();
  }

  Future<void> _salva() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.post('${widget.url}/registra', {
        'tipo': _tipo,
        'forma': _proposta['forma'],
        'documento': _proposta['documento'],
        for (final c in _testi.entries)
          if (c.value.text.trim().isNotEmpty) c.key: c.value.text.trim(),
      }) as Map<String, dynamic>;
      if (mounted) Navigator.pop(context, r['garanzia_id']);
    } catch (e) {
      if (mounted) {
        setState(() {
          _lavoro = false;
          _errore = '$e';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.esame['garanzia_id'] == null ? 'Aggiungi al registro' : 'Aggiorna il registro'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text('${widget.esame['contratto']}. Confronta i dati con il documento prima di confermare.', style: Theme.of(context).textTheme.bodySmall),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _tipo,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Tipo', border: OutlineInputBorder(), isDense: true),
                items: [for (final t in {..._NuovoEsameState.tipi, _tipo}) DropdownMenuItem(value: t, child: Text(t))],
                onChanged: (v) => setState(() => _tipo = v ?? _tipo),
              ),
              for (final c in _campi.entries)
                Padding(
                  padding: const EdgeInsets.only(top: 10),
                  child: TextField(key: ValueKey('campo-${c.key}'), controller: _testi[c.key], decoration: InputDecoration(labelText: c.value, border: const OutlineInputBorder(), isDense: true)),
                ),
              if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('conferma-registro'), onPressed: _lavoro ? null : _salva, child: const Text('Conferma')),
        ],
      );
}
