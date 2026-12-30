import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import 'comuni_bim.dart';

/// «Prendi dall'archivio»: si naviga nelle cartelle dell'archivio dell'ente e si sceglie un file IFC. Restituisce il
/// percorso relativo alla radice, null se si annulla. [elenco] e [tipi]: da dove si leggono altri tipi di file (i documenti
/// delle segnalazioni) e come si chiamano.
Future<String?> scegliDallArchivio(BuildContext context, {String elenco = '$percorsoBim/archivio', String tipi = 'file IFC', String? vuoto}) => showDialog<String>(
      context: context,
      builder: (_) => PointerInterceptor(child: _Archivio(elenco: elenco, tipi: tipi, vuoto: vuoto)),
    );

class _Archivio extends StatefulWidget {
  const _Archivio({required this.elenco, required this.tipi, this.vuoto});

  final String elenco;
  final String tipi;

  /// Che cosa dire se non c'è nessuna cartella da cui partire.
  final String? vuoto;

  @override
  State<_Archivio> createState() => _ArchivioState();
}

class _ArchivioState extends State<_Archivio> {
  String _cartella = '';
  late Future<Riga> _contenuto = _leggi();

  Future<Riga> _leggi() async =>
      oggettoDi(await apiDi(context).get(widget.elenco, query: {'cartella': _cartella}));

  void _apri(String cartella) => setState(() {
        _cartella = cartella;
        _contenuto = _leggi();
      });

  /// Nome e percorso di una voce: oggetto {nome, percorso} o solo il nome.
  (String, String) _voce(Object? v) {
    final nome = v is Map ? '${v['nome'] ?? v['percorso']}' : '$v';
    final percorso = v is Map && v['percorso'] != null ? '${v['percorso']}' : (_cartella.isEmpty ? nome : '$_cartella/$nome');
    return (nome, percorso);
  }

  @override
  Widget build(BuildContext context) {
    final passi = _cartella.split('/').where((p) => p.isNotEmpty).toList();
    return AlertDialog(
      title: const Text('Prendi dall\'archivio'),
      insetPadding: const EdgeInsets.all(12),
      content: SizedBox(
        width: 560,
        height: 440,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          // se si parte da cartelle scelte dal server, quelle sopra non si possono aprire
          FutureBuilder<Riga>(
            future: _contenuto,
            builder: (context, r) {
              final inizio = r.data?['inizio'];
              final salta = inizio is Map ? '${inizio['percorso']}'.split('/').length : 0;
              return Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
                TextButton(onPressed: _cartella.isEmpty ? null : () => _apri(''), child: const Text('Archivio')),
                for (final (i, p) in passi.indexed)
                  if (i >= salta - 1) ...[
                    const Icon(Icons.chevron_right, size: 16),
                    TextButton(
                      onPressed: i == passi.length - 1 ? null : () => _apri(passi.take(i + 1).join('/')),
                      child: Text(p),
                    ),
                  ],
              ]);
            },
          ),
          const Divider(height: 1),
          Expanded(
            child: Caricamento<Riga>(
              future: _contenuto,
              riprova: () => _apri(_cartella),
              builder: (context, r) {
                final cartelle = vociDi(r['cartelle']);
                final file = vociDi(r['file']);
                if (cartelle.isEmpty && file.isEmpty) {
                  return Center(child: Text(_cartella.isEmpty && widget.vuoto != null ? widget.vuoto! : 'Nessuna cartella né ${widget.tipi} qui.', textAlign: TextAlign.center));
                }
                return ListView(children: [
                  for (final c in cartelle)
                    ListTile(
                      dense: true,
                      leading: const Icon(Icons.folder_outlined),
                      title: Text(_voce(c).$1),
                      onTap: () => _apri(_voce(c).$2),
                    ),
                  for (final f in file)
                    ListTile(
                      dense: true,
                      leading: Icon(_voce(f).$1.toLowerCase().contains('.ifc') ? Icons.view_in_ar_outlined : Icons.description_outlined),
                      title: Text(_voce(f).$1),
                      subtitle: f is Map ? Text(dimensioneFile(f['dimensione'])) : null,
                      onTap: () => Navigator.pop(context, _voce(f).$2),
                    ),
                ]);
              },
            ),
          ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
    );
  }
}
