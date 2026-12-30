import 'package:flutter/material.dart';

/// Una riga del foglio che si aggiunge o che cambia i dati di oggi. [cambi]: (campo, prima, dopo).
typedef RigaImportata = ({String nome, bool nuova, List<(String, Object?, Object?)> cambi});

/// L'anteprima di un'importazione: che cosa si aggiunge, che cosa cambia (prima → dopo), avvisi e righe scartate. Vero se si conferma;
/// senza differenze c'è solo «Chiudi».
Future<bool> confermaImportazione(BuildContext context,
        {required String titolo, required List<RigaImportata> righe, int invariate = 0, List<String> avvisi = const [], List<String> scartate = const []}) async =>
    await showDialog<bool>(
      context: context,
      builder: (c) {
        final nuove = righe.where((r) => r.nuova).length;
        final tema = Theme.of(c);
        String valore(Object? v) => (v ?? '') == '' ? 'vuoto' : '«$v»';
        return AlertDialog(
          title: Text(titolo),
          insetPadding: const EdgeInsets.all(16),
          content: SizedBox(
            width: 640,
            height: 460,
            child: ListView(children: [
              Text(righe.isEmpty
                  ? 'Il foglio è uguale ai dati di AURA: non c\'è niente da scrivere.'
                  : 'Nuove: $nuove · da aggiornare: ${righe.length - nuove} · uguali: $invariate${scartate.isEmpty ? '' : ' · scartate: ${scartate.length}'}.'
                      ' Per ora non è cambiato niente.'),
              for (final a in avvisi)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(Icons.info_outline, color: tema.colorScheme.primary),
                  title: Text(a),
                ),
              for (final r in righe)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(r.nuova ? Icons.add_circle_outline : Icons.edit_outlined, semanticLabel: r.nuova ? 'Nuova' : 'Cambia'),
                  title: Text(r.nome),
                  subtitle: r.cambi.isEmpty
                      ? null
                      : Text([
                          for (final (campo, prima, dopo) in r.cambi)
                            if (!r.nuova) '$campo: da ${valore(prima)} a ${valore(dopo)}' else if ((dopo ?? '') != '') '$campo: $dopo',
                        ].join('\n')),
                ),
              if (scartate.isNotEmpty) ...[
                const Divider(),
                Text('Righe scartate', style: tema.textTheme.titleSmall),
                for (final s in scartate) Text(s),
              ],
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: Text(righe.isEmpty ? 'Chiudi' : 'Annulla')),
            if (righe.isNotEmpty) FilledButton(key: const ValueKey('importazione-conferma'), onPressed: () => Navigator.pop(c, true), child: const Text('Importa')),
          ],
        );
      },
    ) ??
    false;
