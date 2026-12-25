import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import 'acdat.dart';
import 'comuni_bim.dart';

const _azioni = {
  'crea': ('Nuova nell\'ACDat', Icons.add_circle_outline),
  'modifica': ('Modifica', Icons.edit_outlined),
  'aggiungi': ('Aggiunge commenti o viste', Icons.add_comment_outlined),
  'niente': ('Niente da inviare: già uguale', Icons.check),
  'conflitto': ('Non parte: conflitto', Icons.warning_amber_outlined),
  'non_permesso': ('Non parte: non permesso', Icons.block),
};

/// Anteprima di un invio e conferma. L'anteprima la prepara il server ([percorso]) e non manda niente; la conferma vale solo per
/// quella, una volta: se intanto qualcosa cambia il server rifiuta e si rifà. Restituisce la risposta della conferma, o null.
Future<Riga?> anteprimaInvio(BuildContext context, String percorso, Map<String, Object?> corpo) async {
  final Riga a;
  try {
    a = oggettoDi(await apiDi(context).post('$percorsoAcdat/invii/$percorso/anteprima', corpo));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return null;
  }
  if (!context.mounted) return null;
  return showDialog<Riga>(
    context: context,
    barrierDismissible: false,
    builder: (_) => PointerInterceptor(child: _Anteprima(a, documenti: percorso == 'documenti')),
  );
}

class _Anteprima extends StatefulWidget {
  const _Anteprima(this.dati, {required this.documenti});

  final Riga dati;
  final bool documenti;

  @override
  State<_Anteprima> createState() => _AnteprimaState();
}

class _AnteprimaState extends State<_Anteprima> {
  bool _inCorso = false;
  bool _datiConfermati = false;
  String? _errore;

  Riga get _controllo => oggettoDi(widget.dati['controllo']);
  bool get _daConfermare => _controllo['esito'] == 'chiedi';

  Future<void> _conferma() async {
    setState(() {
      _inCorso = true;
      _errore = null;
    });
    try {
      final r = oggettoDi(await apiDi(context).post('$percorsoAcdat/invii/${widget.dati['id']}/conferma',
          {'impronta': widget.dati['impronta'], 'confermo_dati': _datiConfermati}));
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _inCorso = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final dove = oggettoDi(widget.dati['destinazione']);
    final voci = elencoDi(widget.dati['voci']);
    final partono = (widget.dati['partono'] as num?)?.toInt() ?? 0;
    final bloccato = _controllo['esito'] == 'blocca';
    final confermabile = widget.dati['confermabile'] == true && _errore == null && (!_daConfermare || _datiConfermati);
    final corpo = Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      Padding(padding: const EdgeInsets.all(16), child: Text('Anteprima dell\'invio', style: tema.textTheme.titleLarge)),
      const Divider(height: 1),
      Flexible(
        child: ListView(shrinkWrap: true, padding: const EdgeInsets.all(16), children: [
          Text.rich(TextSpan(children: [
            const TextSpan(text: 'Verso: ', style: TextStyle(fontWeight: FontWeight.w600)),
            TextSpan(text: '${dove['nome']} (${dove['host']})'),
            if (testoDi(dove['account']).isNotEmpty) TextSpan(text: ', con l\'account ${dove['account']}'),
          ])),
          const SizedBox(height: 4),
          Text(partono == 0
              ? 'Non parte niente.'
              : widget.documenti
                  ? (partono == 1 ? 'Parte 1 file.' : 'Partono $partono file.')
                  : (partono == 1 ? 'Parte 1 segnalazione.' : 'Partono $partono segnalazioni.')),
          for (final v in voci) widget.documenti ? _file(tema, v) : _segnalazione(tema, v),
          for (final x in vociDi(widget.dati['avvisi'])) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$x')),
          if (bloccato)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Text(testoDi(_controllo['motivo']), style: TextStyle(color: tema.colorScheme.error)),
            ),
          if (_daConfermare)
            CheckboxListTile(
              key: const ValueKey('acdat-conferma-dati'),
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              title: const Text('Ho controllato: questi dati possono uscire'),
              subtitle: Text(testoDi(_controllo['motivo'])),
              value: _datiConfermati,
              onChanged: _inCorso ? null : (v) => setState(() => _datiConfermati = v ?? false),
            ),
          if (_errore != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error))),
            ),
        ]),
      ),
      const Divider(height: 1),
      Padding(
        padding: const EdgeInsets.all(12),
        child: Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: [
          TextButton(
            onPressed: _inCorso ? null : () => Navigator.pop(context),
            child: Text(confermabile ? 'Annulla' : 'Chiudi'),
          ),
          FilledButton.icon(
            key: const ValueKey('acdat-conferma'),
            onPressed: _inCorso || !confermabile ? null : _conferma,
            icon: const Icon(Icons.north_east),
            label: Text(_inCorso ? 'Invio…' : 'Conferma e invia'),
          ),
        ]),
      ),
    ]);
    if (MediaQuery.sizeOf(context).width < 600) {
      return Dialog.fullscreen(child: SafeArea(child: Column(children: [Expanded(child: corpo)])));
    }
    return Dialog(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 680), child: corpo));
  }

  Widget _file(ThemeData tema, Riga f) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${f['titolo']}, versione ${f['numero']}', style: tema.textTheme.titleSmall),
          Text('${f['nome_file']} (${dimensioneFile(f['dimensione'])})'),
          Text(testoDi(f['aggiorna']).isEmpty ? 'Documento nuovo nell\'ACDat' : 'Nuova versione di «${f['aggiorna']}»'),
          if (f['gia_presente'] == true) Text('È la stessa versione che c\'è già nell\'ACDat.', style: TextStyle(color: coloreEsito(context, 'parziale'))),
          SelectableText('SHA-256 ${f['sha256']}', style: tema.textTheme.bodySmall),
        ]),
      );

  Widget _segnalazione(ThemeData tema, Riga v) {
    final (detto, icona) = _azioni[v['azione']] ?? ('${v['azione']}', Icons.help_outline);
    final fermo = v['azione'] == 'conflitto' || v['azione'] == 'non_permesso';
    final commenti = elencoDi(v['commenti']), viste = elencoDi(v['viste']);
    String valore(Object? x) => x is List ? (x.isEmpty ? 'vuoto' : x.join(', ')) : testoDi(x).isEmpty ? 'vuoto' : '$x';
    return Padding(
      key: ValueKey('acdat-voce-${v['segnalazione_id']}'),
      padding: const EdgeInsets.only(top: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('n. ${v['numero']} – ${v['titolo']}', style: tema.textTheme.titleSmall),
        const SizedBox(height: 4),
        EtichettaStato(detto, icona: icona, colore: fermo ? tema.colorScheme.error : null),
        if (testoDi(v['motivo']).isNotEmpty) Text(testoDi(v['motivo'])),
        for (final c in elencoDi(v['campi']))
          Text(v['azione'] == 'crea' ? '${c['nome']}: ${valore(c['dopo'])}' : '${c['nome']}: ${valore(c['prima'])} → ${valore(c['dopo'])}'),
        for (final c in commenti) Text('Commento di ${c['autore']}: ${c['testo']}'),
        if (viste.isNotEmpty)
          Text('${viste.length == 1 ? '1 vista' : '${viste.length} viste'}, '
              '${viste.fold<num>(0, (s, x) => s + ((x['immagine_kb'] as num?) ?? 0))} kB di immagini'),
        for (final a in vociDi(v['avvisi'])) Text('Attenzione: $a', style: TextStyle(color: coloreEsito(context, 'parziale'))),
      ]),
    );
  }
}
