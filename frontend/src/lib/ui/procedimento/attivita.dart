import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'procedimento_api.dart';

/// Procedimento → Attività: atti, corrispondenza, documenti e date registrate in sequenza; per data oppure per fase, con le
/// fasi saltate al loro posto.
class AttivitaProcedimento extends StatefulWidget {
  const AttivitaProcedimento({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<AttivitaProcedimento> createState() => _AttivitaProcedimentoState();
}

const _tipi = {
  'atto': ('Atti', Icons.edit_document),
  'corrispondenza': ('Corrispondenza', Icons.mail_outline),
  'documento': ('Documenti', Icons.insert_drive_file_outlined),
  'dato': ('Date registrate', Icons.event_outlined),
};

class _AttivitaProcedimentoState extends State<AttivitaProcedimento> {
  late Future<Map<String, dynamic>> _dati = _leggi();
  bool _perFase = false;
  final Set<String> _nascosti = {};

  Future<Map<String, dynamic>> _leggi() => ProcedimentoApi(apiDi(context)).leggi(widget.contrattoId, 'attivita');

  Widget _riga(Map<String, dynamic> a, Map<String, String> nomi) {
    final tema = Theme.of(context);
    final lettera = a['lettera'] as Map<String, dynamic>?;
    final icona = lettera != null ? versoDi(a['verso']).$2 : _tipi[a['tipo']]!.$2;
    final apribile = lettera != null || a['file'] != null || a['bozza_id'] != null;
    final fase = a['fase'] == null ? null : '${a['fase']} ${nomi[a['fase']] ?? ''}'.trim();
    return ListTile(
      dense: true,
      leading: SizedBox(
        width: 96,
        child: Row(children: [
          Icon(icona, size: 18, color: lettera == null ? null : coloreVerso(context, a['verso'])),
          const SizedBox(width: 6),
          Expanded(
            child: Tooltip(
              message: a['certa'] == true ? '' : 'Data di modifica del file: poco affidabile',
              child: Text('${a['data_testo'] ?? 'senza data'}${a['certa'] == true ? '' : ' ?'}', style: tema.textTheme.bodySmall),
            ),
          ),
        ]),
      ),
      title: Text('${a['titolo']}', maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Text([
        '${a['etichetta']}',
        if (lettera?['protocollo'] != null) 'prot. ${lettera!['protocollo']}',
        if (lettera?['corrispondente'] != null) '${lettera!['corrispondente']}',
        if (!_perFase) ?fase,
      ].join(' · ')),
      onTap: !apribile
          ? null
          : () => lettera != null
              ? apriLettera(context, lettera)
              : a['bozza_id'] != null
                  ? apriBozza(context, '${a['bozza_id']}')
                  : apriFileContratto(context, widget.contrattoId, '${a['file']}'),
    );
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() {
              _dati = _leggi();
            }),
        builder: (context, d) {
          final tema = Theme.of(context);
          final fasi = (d['fasi'] as List).cast<Map<String, dynamic>>();
          final nomi = {for (final f in fasi) '${f['codice']}': '${f['nome']}'};
          final tutte = (d['attivita'] as List).cast<Map<String, dynamic>>();
          final viste = [for (final a in tutte) if (!_nascosti.contains(a['tipo'])) a];
          final saltate = [for (final f in fasi) if (f['stato'] == 'SALTATA') f];
          final elenco = <Widget>[];
          if (_perFase) {
            for (final f in fasi) {
              final sue = [for (final a in viste) if (a['fase'] == f['codice']) a];
              if (sue.isEmpty && f['stato'] != 'SALTATA' && f['stato'] != 'DA_FARE' && f['stato'] != 'FATTA') continue;
              elenco.add(Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 2),
                child: Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  Text('${f['codice']} ${f['nome']}', style: tema.textTheme.titleSmall),
                  StatoFase(f['stato']),
                ]),
              ));
              if (f['stato'] == 'SALTATA' || (f['stato'] == 'DA_FARE' && sue.isEmpty)) {
                elenco.add(Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 16), child: Text('${(f['regola'] as Map)['motivo']}', style: tema.textTheme.bodySmall)));
              }
              elenco.addAll(sue.map((a) => _riga(a, nomi)));
            }
            final senza = [for (final a in viste) if (a['fase'] == null) a];
            if (senza.isNotEmpty) {
              elenco.add(Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 2), child: Text('Senza fase', style: tema.textTheme.titleSmall)));
              elenco.addAll(senza.map((a) => _riga(a, nomi)));
            }
          } else {
            String? anno;
            for (final a in viste) {
              final suo = a['data'] == null ? 'Senza data' : '${a['data']}'.substring(0, 4);
              if (suo != anno) {
                anno = suo;
                elenco.add(Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 2), child: Text(suo, style: tema.textTheme.titleSmall)));
              }
              elenco.add(_riga(a, nomi));
            }
          }
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Avvisi(d['avvisi'] as List),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
              child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                SegmentedButton<bool>(
                  segments: const [ButtonSegment(value: false, label: Text('Per data')), ButtonSegment(value: true, label: Text('Per fase'))],
                  selected: {_perFase},
                  onSelectionChanged: (s) => setState(() => _perFase = s.first),
                ),
                for (final t in _tipi.entries)
                  FilterChip(
                    label: Text('${t.value.$1} (${tutte.where((a) => a['tipo'] == t.key).length})'),
                    selected: !_nascosti.contains(t.key),
                    onSelected: (v) => setState(() => v ? _nascosti.remove(t.key) : _nascosti.add(t.key)),
                  ),
                ScaricaTabella.mappe(titolo: 'Attività del procedimento', elenco: viste, colonne: {
                  'Data': 'data_testo', 'Data certa': 'certa', 'Tipo': 'etichetta', 'Titolo': 'titolo',
                  'Fase': (a) => a['fase'] == null ? null : '${a['fase']} ${nomi[a['fase']] ?? ''}'.trim(),
                }),
              ]),
            ),
            if (saltate.isNotEmpty && !_perFase)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                child: Text('Fasi saltate: ${saltate.map((f) => '${f['codice']} ${f['nome']}').join(', ')}',
                    style: TextStyle(color: tema.colorScheme.error)),
              ),
            Expanded(child: elenco.isEmpty ? const Center(child: Text('Nessuna attività trovata')) : ListView(children: elenco)),
          ]);
        },
      );
}
