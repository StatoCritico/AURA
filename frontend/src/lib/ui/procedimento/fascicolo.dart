import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'fascicolo_finestre.dart';
import 'procedimento_api.dart';

/// Stato di un documento atteso: testo e icona; il colore li accompagna.
const statiDocumento = {
  'presente': ('Presente', Icons.check_circle_outline),
  'mancante': ('Mancante', Icons.error_outline),
  'da_verificare': ('Da verificare', Icons.help_outline),
  'non_necessario': ('Non necessario', Icons.remove_circle_outline),
};

Color coloreDocumento(BuildContext context, Object? stato) {
  final c = Theme.of(context).colorScheme;
  return switch (stato) { 'presente' => c.primary, 'mancante' => c.error, 'da_verificare' => c.tertiary, _ => c.outline };
}

/// Procedimento → Fascicolo dell'opera: i documenti attesi fase per fase, quelli che ci sono, il pacchetto da consegnare.
class FascicoloProcedimento extends StatefulWidget {
  const FascicoloProcedimento({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<FascicoloProcedimento> createState() => _FascicoloProcedimentoState();
}

class _FascicoloProcedimentoState extends State<FascicoloProcedimento> {
  bool _incarichi = false, _occupato = false;
  String? _filtro; // uno stato; null: tutti tranne i non necessari
  late Future<Map<String, dynamic>> _dati = _leggi();
  final _firme = <String, String>{}; // «contratto percorso» -> che cosa si è trovato

  ApiClient get _api => apiDi(context);

  Future<Map<String, dynamic>> _leggi() async =>
      await _api.get('$baseFascicolo/${widget.contrattoId}', query: {if (_incarichi) 'incarichi': 'tutti'}) as Map<String, dynamic>;

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _esegui(Future<void> Function() cosa) async {
    setState(() => _occupato = true);
    try {
      await cosa();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _scegli(Map<String, dynamic> sezione, Map<String, dynamic> a, Map<String, Object?> scelta) => _esegui(() async {
        await _api.put('$baseFascicolo/${sezione['contratto_id']}/attesi/${a['codice']}', {...scelta, 'versione': a['versione']});
        if (mounted) _ricarica();
      });

  Future<void> _abbina(Map<String, dynamic> sezione, Map<String, dynamic> a) async {
    final file = [for (final f in (sezione['fasi'] as List).cast<Map>()) ...(f['file'] as List).cast<Map<String, dynamic>>()];
    final gia = a['a_mano'] == true ? {for (final f in a['file'] as List) '$f'} : <String>{};
    final scelti = await showDialog<List<String>>(context: context, builder: (_) => ScegliFile(titolo: '${a['nome']}', file: file, fase: '${a['fase']}', gia: gia));
    if (scelti != null && mounted) await _scegli(sezione, a, {'abbinati': scelti});
  }

  Future<void> _nonNecessario(Map<String, dynamic> sezione, Map<String, dynamic> a) async {
    final motivo = await showDialog<String>(context: context, builder: (_) => ChiediMotivo(documento: '${a['nome']}'));
    if (motivo != null && mounted) await _scegli(sezione, a, {'non_necessario': true, 'motivo': motivo});
  }

  Future<void> _controllaFirme(Map<String, dynamic> sezione, List<Map<String, dynamic>> file) => _esegui(() async {
        final percorsi = [for (final f in file) if (f['firmabile'] == true) '${f['percorso']}'];
        for (var i = 0; i < percorsi.length; i += 20) {
          final r = await _api.post('$baseFascicolo/${sezione['contratto_id']}/firme', {'percorsi': percorsi.skip(i).take(20).toList()}) as Map;
          if (!mounted) return;
          setState(() {
            for (final f in (r['file'] as List).cast<Map>()) {
              _firme['${sezione['contratto_id']} ${f['percorso']}'] = '${f['testo']}';
            }
          });
        }
        if (mounted) mostraMessaggio(context, 'AURA dice se la firma c\'è, non se è valida: per quello serve il software di firma.');
      });

  Future<void> _pacchetto(Map<String, dynamic> d) async {
    final fatto = await showDialog<bool>(context: context, barrierDismissible: false, builder: (_) => PreparaPacchetto(api: _api, contrattoId: widget.contrattoId, fascicolo: d));
    if (fatto == true && mounted) mostraMessaggio(context, 'Pacchetto scaricato e scritto nel registro.');
  }

  bool _aVideo(Map a) => _filtro == null ? a['stato'] != 'non_necessario' : a['stato'] == _filtro;

  Widget _file(Map<String, dynamic> sezione, String percorso) {
    final firma = _firme['${sezione['contratto_id']} $percorso'];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      TextButton.icon(
        onPressed: () => apriFileContratto(context, '${sezione['contratto_id']}', percorso),
        icon: const Icon(Icons.insert_drive_file_outlined, size: 18),
        label: Text(percorso.split('/').last),
      ),
      if (firma != null) Padding(padding: const EdgeInsets.only(left: 12, bottom: 4), child: Text(firma, style: Theme.of(context).textTheme.bodySmall)),
    ]);
  }

  Widget _atteso(Map<String, dynamic> sezione, Map<String, dynamic> a) {
    final (nome, icona) = statiDocumento[a['stato']] ?? ('${a['stato']}', Icons.help_outline);
    final colore = coloreDocumento(context, a['stato']);
    final tema = Theme.of(context);
    final modificabile = sezione['modificabile'] == true;
    final scelto = a['a_mano'] == true || a['non_necessario'] == true;
    return Padding(
      key: Key('atteso-${sezione['contratto_id']}-${a['codice']}'),
      padding: const EdgeInsets.only(top: 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icona, color: colore, size: 20),
        const SizedBox(width: 8),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${a['nome']}'),
            Text(nome, style: TextStyle(color: colore)),
            if ('${a['perche']}'.isNotEmpty) Text('${a['perche']}', style: tema.textTheme.bodySmall),
            if (a['stato'] == 'mancante' && '${a['riferimento']}'.isNotEmpty) Text('${a['riferimento']}', style: tema.textTheme.bodySmall),
            for (final f in a['file'] as List) _file(sezione, '$f'),
          ]),
        ),
        if (modificabile)
          AzioneModifica(
            child: PopupMenuButton<String>(
              tooltip: 'Che cosa fare',
              enabled: !_occupato,
              onSelected: (v) => switch (v) {
                'abbina' => _abbina(sezione, a),
                'no' => _nonNecessario(sezione, a),
                _ => _scegli(sezione, a, const {}),
              },
              itemBuilder: (_) => [
                const PopupMenuItem(value: 'abbina', child: Text('Abbina un file')),
                const PopupMenuItem(value: 'no', child: Text('Non è necessario')),
                if (scelto) const PopupMenuItem(value: 'annulla', child: Text('Togli la scelta')),
              ],
            ),
          ),
      ]),
    );
  }

  Widget _fase(Map<String, dynamic> sezione, Map<String, dynamic> f) {
    final attesi = (f['attesi'] as List).cast<Map<String, dynamic>>(), file = (f['file'] as List).cast<Map<String, dynamic>>();
    final righe = attesi.where(_aVideo).toList();
    final usati = {for (final a in attesi) ...(a['file'] as List).map((x) => '$x')};
    final altri = [for (final x in file) if (!usati.contains(x['percorso'])) x];
    if (righe.isEmpty && (_filtro != null || altri.isEmpty)) return const SizedBox.shrink();
    final mancano = attesi.where((a) => a['stato'] == 'mancante').length;
    return ExpansionTile(
      key: PageStorageKey('fase-${sezione['contratto_id']}-${f['codice']}'),
      tilePadding: EdgeInsets.zero,
      childrenPadding: const EdgeInsets.only(bottom: 12),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      initiallyExpanded: mancano > 0 || _filtro != null,
      title: Text('${f['cartella']}'),
      subtitle: Text('${file.length} file${mancano == 0 ? '' : ' · $mancano mancanti'}'),
      children: [
        for (final a in righe) _atteso(sezione, a),
        if (_filtro == null && altri.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text('Altri file nella cartella', style: Theme.of(context).textTheme.titleSmall),
          for (final x in altri) _file(sezione, '${x['percorso']}'),
        ],
        if (file.any((x) => x['firmabile'] == true))
          TextButton.icon(onPressed: _occupato ? null : () => _controllaFirme(sezione, file), icon: const Icon(Icons.draw_outlined), label: const Text('Cerca le firme digitali')),
      ],
    );
  }

  List<Map<String, Object?>> _righe(List<Map<String, dynamic>> sezioni) => [
        for (final s in sezioni)
          for (final f in (s['fasi'] as List).cast<Map>())
            for (final a in (f['attesi'] as List).cast<Map>())
              {
                'contratto': s['titolo'], 'fase': f['cartella'], 'nome': a['nome'], 'stato': a['stato_nome'], 'perche': a['perche'], 'riferimento': a['riferimento'],
                'file': (a['file'] as List).join('; '), 'a_mano': a['a_mano'] == true ? 'Sì' : 'No', 'scelto_da': a['scelto_da'],
              },
      ];

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final sezioni = (d['sezioni'] as List).cast<Map<String, dynamic>>();
          final documenti = sezioni.fold<int>(0, (n, s) => n + (s['documenti'] as int));
          int conta(String stato) => sezioni.fold(0, (n, s) => n + ((s['conti'] as Map)[stato] as int));
          return ListView(padding: const EdgeInsets.all(12), children: [
            Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              for (final MapEntry(key: stato, value: (nome, icona)) in statiDocumento.entries)
                FilterChip(
                  avatar: Icon(icona, size: 18, color: coloreDocumento(context, stato)),
                  label: Text('$nome: ${conta(stato)}'),
                  selected: _filtro == stato,
                  showCheckmark: false,
                  onSelected: (v) => setState(() => _filtro = v ? stato : null),
                ),
              if ((d['incarichi'] as List).isNotEmpty)
                FilterChip(
                  label: Text('Con gli incarichi collegati (${(d['incarichi'] as List).length})'),
                  selected: _incarichi,
                  onSelected: (v) {
                    _incarichi = v;
                    _ricarica();
                  },
                ),
            ]),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              if (d['modificabile'] == true)
                AzioneModifica(
                  child: FilledButton.icon(
                      onPressed: documenti == 0 ? null : () => _pacchetto(d), icon: const Icon(Icons.folder_zip_outlined), label: const Text('Prepara un pacchetto')),
                ),
              OutlinedButton.icon(
                onPressed: () => showDialog<void>(context: context, builder: (_) => RegistroPacchetti(api: _api, contrattoId: widget.contrattoId)),
                icon: const Icon(Icons.history),
                label: const Text('Pacchetti fatti'),
              ),
              OutlinedButton.icon(
                onPressed: () async {
                  final cambiato = await showDialog<bool>(context: context, builder: (_) => DocumentiAttesi(api: _api));
                  if (cambiato == true && mounted) _ricarica();
                },
                icon: const Icon(Icons.checklist),
                label: const Text('Documenti attesi'),
              ),
              ScaricaTabella.mappe(titolo: 'Fascicolo dell\'opera', elenco: _righe(sezioni), colonne: const {
                'Contratto': 'contratto', 'Fase': 'fase', 'Documento': 'nome', 'Stato': 'stato', 'Perché': 'perche', 'Riferimento': 'riferimento', 'File': 'file',
                'Abbinato a mano': 'a_mano', 'Scelta di': 'scelto_da',
              }),
            ]),
            for (final s in sezioni) ...[
              Avvisi(s['avvisi'] as List),
              const SizedBox(height: 12),
              Sezione(
                titolo: s['ruolo'] == null ? 'Documenti dell\'opera' : '${s['titolo']} (${s['ruolo']})',
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  if (s['documenti'] == 0) const Text('Nella cartella del contratto non ci sono documenti: mettili nelle cartelle delle fasi e riapri questa pagina.'),
                  for (final f in (s['fasi'] as List).cast<Map<String, dynamic>>()) _fase(s, f),
                  if (_filtro != null && (s['conti'] as Map)[_filtro] == 0) Text('Nessun documento «${statiDocumento[_filtro]!.$1.toLowerCase()}».'),
                ]),
              ),
            ],
            Text('Un file si riconosce dalle parole del nome: è un indizio, confermalo con «Abbina un file». AURA non legge che cosa contiene.',
                style: Theme.of(context).textTheme.bodySmall),
          ]);
        },
      );
}
