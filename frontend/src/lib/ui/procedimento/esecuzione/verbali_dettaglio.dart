import 'package:flutter/material.dart';

import '../../../util/download.dart';
import '../../../util/scelta_file.dart';
import '../../comuni.dart';
import '../../contabilita/liquidazione_comuni.dart' show chiediTesto;
import '../../permessi.dart';
import 'verbali.dart';
import 'verbali_finestra.dart';

/// Un verbale: i dati, i file e le azioni che il suo stato permette.
class DettaglioVerbale extends StatefulWidget {
  const DettaglioVerbale({super.key, required this.api, required this.pagina, required this.id, required this.modificabile, required this.cambiata, this.scegli});

  final VerbaliApi api;
  final Map<String, dynamic> pagina;
  final String id;
  final bool modificabile;
  final ValueChanged<Map<String, dynamic>> cambiata;
  final Future<FileScelto?> Function()? scegli;

  @override
  State<DettaglioVerbale> createState() => _DettaglioVerbaleState();
}

class _DettaglioVerbaleState extends State<DettaglioVerbale> {
  late Map<String, dynamic> _pagina;
  bool _occupato = false;
  String? _errore;

  Map<String, dynamic> get _v => (_pagina['verbali'] as List).cast<Map<String, dynamic>>().firstWhere((v) => v['id'] == widget.id);
  String get _base => '${widget.api.base}/verbali/${widget.id}';

  @override
  void initState() {
    super.initState();
    _pagina = widget.pagina;
  }

  Future<void> _fai(Future<dynamic> Function() f, String fatto) async {
    setState(() {
      _occupato = true;
      _errore = null;
    });
    try {
      final d = await f() as Map<String, dynamic>;
      if (!mounted) return;
      setState(() => _pagina = d);
      widget.cambiata(d);
      mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _registra() async {
    if (!await conferma(context, 'Registrare il verbale?', 'Da adesso conta nei termini e non si modifica più. Se è sbagliato si annulla, con il motivo.') || !mounted) return;
    await _fai(() => widget.api.api.post('$_base/registra', {'versione': _v['versione']}), 'Verbale registrato');
  }

  Future<void> _annulla() async {
    final motivo = await chiediTesto(context, titolo: 'Annullare il verbale?', etichetta: 'Motivo', minimo: 3, bottone: 'Annulla il verbale');
    if (motivo == null || !mounted) return;
    await _fai(() => widget.api.api.post('$_base/annulla', {'versione': _v['versione'], 'motivo': motivo}), 'Verbale annullato');
  }

  Future<void> _caricaFile() async {
    final f = await (widget.scegli?.call() ?? scegliFile(estensioniVerbale));
    if (f == null || !mounted) return;
    await _fai(() => widget.api.api.postMultipart('$_base/file', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name), 'File caricato');
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la bozza?', 'I file già salvati nella cartella del contratto restano.') || !mounted) return;
    setState(() => _occupato = true);
    try {
      await widget.api.api.delete(_base);
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _occupato = false;
        });
      }
    }
  }

  Future<void> _modifica() async {
    final d = await showDialog<Map<String, dynamic>>(
        context: context,
        barrierDismissible: false,
        builder: (_) => FinestraVerbale(api: widget.api, pagina: _pagina, compila: '${_v['testo'] ?? ''}'.isNotEmpty, verbale: _v));
    if (d == null || !mounted) return;
    setState(() => _pagina = d);
    widget.cambiata(d);
  }

  void _apriFile(Object? nome, {bool documento = false}) {
    if (soloConsultazione(context) && !'$nome'.toLowerCase().endsWith('.pdf')) {
      return mostraMessaggio(context, 'Con la sola consultazione si aprono i PDF: per gli altri formati serve il permesso «Usa»');
    }
    salvaFile(widget.api.api, '$_base/file', '$nome', query: documento ? {'quale': 'documento'} : null);
  }

  Widget _riga(String nome, Object? valore) => valore == null || '$valore'.isEmpty
      ? const SizedBox.shrink()
      : Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Text.rich(TextSpan(children: [TextSpan(text: '$nome: ', style: const TextStyle(fontWeight: FontWeight.w600)), TextSpan(text: '$valore')])),
        );

  @override
  Widget build(BuildContext context) {
    final v = _v, tema = Theme.of(context), bozza = v['stato'] == 'bozza', annullato = v['stato'] == 'annullato';
    final libero = widget.modificabile && !_occupato, testo = '${v['testo'] ?? ''}';
    final firme = (v['firme'] as List).cast<Map<String, dynamic>>();
    final firmatari = [for (final f in (v['firmatari'] as List).cast<Map<String, dynamic>>()) [?f['ruolo'], f['nome']].join(' ')];
    return AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      title: Text('${v['tipo_nome']}${v['modalita_nome'] == null ? '' : ' ${'${v['modalita_nome']}'.toLowerCase()}'} n. ${v['numero']}'),
      content: SizedBox(
        width: 660,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            _riga('Stato', v['stato_nome']),
            _riga('Motivo dell\'annullamento', v['motivo_annullamento']),
            _riga('Data', formatData(v['data'])),
            _riga('Oggetto', v['oggetto']),
            _riga('Riguarda', v['ordine']),
            _riga('Motivo', v['motivo']),
            _riga('Riferimento', v['riferimento']),
            _riga('Giorni', v['giorni']),
            _riga('Nuovo termine scritto', v['nuovo_termine'] == null ? null : formatData(v['nuovo_termine'])),
            _riga('Firmano', firmatari.join(', ')),
            _riga('Giornale dei lavori', v['giornale'] == null ? null : 'pagina n. ${v['giornale']}'),
            _riga('Cartella', 'fase ${v['fase']}'),
            _riga('Norma', v['norma']),
            if (testo.isNotEmpty)
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                title: Text(v['da_completare'] == 0 ? 'Testo' : 'Testo: ${v['da_completare']} punti da completare'),
                children: [Align(alignment: Alignment.centerLeft, child: SelectableText(testo))],
              ),
            const SizedBox(height: 8),
            Text('File', style: tema.textTheme.titleSmall),
            if (v['firmato'] == null) const Text('Il file firmato non c\'è ancora.'),
            if (v['firmato'] != null)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.verified_outlined),
                title: Text('${v['firmato']}'),
                subtitle: Text(firme.isEmpty
                    ? 'Nessuna firma digitale trovata nel file: se è firmato a mano va bene'
                    : 'Firme digitali: ${firme.map((f) => [
                              '${f['firmatario'] ?? 'senza nome'}',
                              if ((f['errori'] as List? ?? const []).isNotEmpty) '(${(f['errori'] as List).join('; ')})',
                            ].join(' ')).join(', ')}'),
                onTap: () => _apriFile(v['firmato']),
              ),
            if (v['documento'] != null)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.description_outlined),
                title: Text('${v['documento']}'),
                subtitle: const Text('Preparato da AURA, da firmare'),
                onTap: () => _apriFile(v['documento'], documento: true),
              ),
            Wrap(spacing: 8, runSpacing: 8, children: [
              if (!annullato)
                AzioneModifica(
                  child: OutlinedButton.icon(
                      onPressed: libero ? _caricaFile : null,
                      icon: const Icon(Icons.upload_file_outlined),
                      label: Text(v['firmato'] == null ? 'Carica il file firmato' : 'Carica un altro file firmato')),
                ),
              if (testo.isNotEmpty) ...[
                for (final (f, nome) in const [('docx', 'Word'), ('odt', 'ODT'), ('pdf', 'PDF')])
                  AzioneModifica(
                    child: TextButton(
                        onPressed: () => salvaFile(widget.api.api, '$_base/documento', 'verbale.$f', query: {'formato': f}), child: Text('Scarica $nome')),
                  ),
                AzioneModifica(
                  child: TextButton.icon(
                      onPressed: libero ? () => _fai(() => widget.api.api.post('$_base/archivia', const <String, dynamic>{}), 'Salvato nella cartella del contratto') : null,
                      icon: const Icon(Icons.drive_folder_upload_outlined),
                      label: const Text('Salva in cartella')),
                ),
              ],
            ]),
            if (_errore != null)
              Padding(
                  padding: const EdgeInsets.only(top: 12), child: Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error)))),
          ]),
        ),
      ),
      actions: [
        if (bozza) AzioneModifica(child: TextButton(onPressed: libero ? _elimina : null, child: const Text('Elimina'))),
        if (bozza) AzioneModifica(child: TextButton(onPressed: libero ? _modifica : null, child: const Text('Modifica'))),
        if (v['stato'] == 'registrato') AzioneModifica(child: TextButton(onPressed: libero ? _annulla : null, child: const Text('Annulla il verbale'))),
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        if (bozza) AzioneModifica(child: FilledButton(onPressed: libero ? _registra : null, child: const Text('Registra'))),
      ],
    );
  }
}
