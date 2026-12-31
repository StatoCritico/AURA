import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'certificati_finestra.dart';
import 'comune.dart';
import 'lavori_comune.dart';

/// Contabilità → Certificati di pagamento: bozze, emissione e annullamento dei certificati dei SAL registrati.
class CertificatiPagina extends StatelessWidget {
  const CertificatiPagina({super.key});

  @override
  Widget build(BuildContext context) => ConOrdine(
        senza: (_, scelta) => ListView(padding: const EdgeInsets.all(16), children: [
          scelta,
          const SizedBox(height: 12),
          const Text('Scegli un contratto per vedere i suoi certificati di pagamento.'),
        ]),
        builder: (_, contratto, ordine, scelta) => _Certificati(key: ValueKey('$contratto-$ordine'), contratto: contratto, ordine: ordine, scelta: scelta),
      );
}

class _Certificati extends StatefulWidget {
  const _Certificati({super.key, required this.contratto, this.ordine, required this.scelta});

  final int contratto;
  final String? ordine;
  final Widget scelta;

  @override
  State<_Certificati> createState() => _CertificatiState();
}

class _CertificatiState extends State<_Certificati> {
  static const _base = '$baseContabilita/certificati';
  Map<String, dynamic>? _dati;
  Object? _errore;

  ApiClient get _api => context.read<ApiClient>();

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await _api.get(_base, query: {'contratto_id': '${widget.contratto}', 'ordine_id': ?widget.ordine}) as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _dati = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _apri([String? id]) async {
    try {
      final c = id == null ? null : await _api.get('$_base/$id') as Map<String, dynamic>;
      if (!mounted) return;
      final cambiato = await showDialog<bool>(context: context, builder: (_) => FinestraCertificato(api: _api, elenco: _dati!, certificato: c, contratto: widget.contratto));
      if (cambiato == true && mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _fai(Future<void> Function() azione) async {
    try {
      await azione();
      if (mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _azione(Map<String, dynamic> c, String v) async {
    final id = c['id'], nome = 'certificato n. ${c['numero']}';
    switch (v) {
      case 'emetti':
        if (await conferma(context, 'Emetti il $nome', 'Il conto si blocca: dopo l\'emissione il certificato non si modifica, si può solo annullare.') && mounted) {
          await _fai(() => _api.post('$_base/$id/emetti'));
        }
      case 'annulla':
        final motivo = await _chiediMotivo(nome);
        if (motivo != null && mounted) await _fai(() => _api.post('$_base/$id/annulla', {'motivo': motivo}));
      case 'elimina':
        if (await conferma(context, 'Elimina la bozza', 'Eliminare la bozza del $nome?') && mounted) await _fai(() => _api.delete('$_base/$id'));
      case 'valori':
        await _valori('$id');
    }
  }

  Future<String?> _chiediMotivo(String nome) async {
    final t = TextEditingController();
    final ok = await showDialog<String>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [t],
        child: AlertDialog(
          title: Text('Annulla il $nome'),
          content: TextField(controller: t, autofocus: true, maxLines: 2, decoration: const InputDecoration(labelText: 'Motivo')),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Indietro')),
            ListenableBuilder(
              listenable: t,
              builder: (_, _) =>
                  FilledButton(onPressed: t.text.trim().length < 3 ? null : () => Navigator.pop(c, t.text.trim()), child: const Text('Annulla il certificato')),
            ),
          ],
        ),
      ),
    );
    return ok;
  }

  Future<void> _valori(String id) async {
    try {
      final r = await _api.get('$_base/$id/valori') as Map<String, dynamic>;
      if (!mounted) return;
      Widget blocco(String titolo, String nota, List<Map<String, dynamic>> righe, String testo) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(titolo, style: Theme.of(context).textTheme.titleMedium)),
              TextButton.icon(
                onPressed: () async {
                  await Clipboard.setData(ClipboardData(text: testo));
                  if (mounted) mostraMessaggio(context, 'Copiato');
                },
                icon: const Icon(Icons.copy_outlined),
                label: const Text('Copia'),
              ),
            ]),
            Text(nota, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 8),
            for (final x in righe)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Expanded(child: Text('${x['nome']}')),
                  const SizedBox(width: 12),
                  Flexible(child: SelectableText('${x['valore']}', textAlign: TextAlign.right)),
                ]),
              ),
          ]);
      await showDialog<void>(
        context: context,
        builder: (_) => FinestraLavori(
          titolo: 'Valori da copiare',
          larghezza: 640,
          corpo: ListView(padding: const EdgeInsets.all(16), children: [
            blocco('Certificato', 'Per il modello del certificato o per altri documenti: si incolla in due colonne.', elencoDi(r['righe']), '${r['testo']}'),
            const Divider(height: 32),
            blocco('Scheda SA1 (avanzamento)', 'Promemoria per la piattaforma di approvvigionamento digitale: AURA non trasmette nulla.', elencoDi(r['sa1']),
                '${r['testo_sa1']}'),
          ]),
        ),
      );
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final certificati = elencoDi(_dati?['certificati']), sal = elencoDi(_dati?['sal']);
    final colori = Theme.of(context).colorScheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      widget.scelta,
      const SizedBox(height: 12),
      if (_errore != null) Text('$_errore', style: TextStyle(color: colori.error)),
      if (_dati == null && _errore == null) const LinearProgressIndicator(),
      if (_dati != null) ...[
        Align(
          alignment: Alignment.centerLeft,
          child: AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('nuovo-certificato'),
              onPressed: sal.isEmpty ? null : _apri,
              icon: const Icon(Icons.add),
              label: const Text('Nuovo certificato'),
            ),
          ),
        ),
        const SizedBox(height: 8),
        Text(
            sal.isEmpty
                ? 'Prima registra il SAL nella scheda «Computi e SAL»: il certificato parte da lì.'
                : 'Il conto parte dagli importi progressivi del SAL e toglie ritenute, anticipazione e certificati precedenti.',
            style: Theme.of(context).textTheme.bodySmall),
        const SizedBox(height: 8),
        if (certificati.isNotEmpty)
          Align(
            alignment: Alignment.centerLeft,
            child: ScaricaTabella.mappe(titolo: 'Certificati di pagamento', elenco: certificati, colonne: {
              'N.': 'numero', 'Tipo': 'tipo', 'SAL': (c) => sal.where((s) => s['id'] == c['sal_id']).firstOrNull?['numero'], 'Data': 'data',
              'Importo €': (c) => numero(c['importo']), 'Stato': 'stato',
            }),
          ),
        for (final c in certificati) _scheda(c, sal, colori),
      ],
    ]);
  }

  Widget _scheda(Map<String, dynamic> c, List<Map<String, dynamic>> sal, ColorScheme colori) {
    final stato = '${c['stato']}';
    final s = sal.where((s) => s['id'] == c['sal_id']).firstOrNull;
    return Card(
      child: ListTile(
        leading: Icon(
          switch (stato) { 'emesso' => Icons.verified_outlined, 'annullato' => Icons.block_outlined, _ => Icons.edit_note_outlined },
          color: switch (stato) { 'emesso' => Colors.green.shade700, 'annullato' => colori.outline, _ => null },
        ),
        title: Text('Certificato n. ${c['numero']}${c['tipo'] == 'saldo' ? ' (saldo)' : ''}: ${euro(c['importo'])} €',
            style: stato == 'annullato' ? const TextStyle(decoration: TextDecoration.lineThrough) : null),
        subtitle: Text([
          stato == 'bozza' ? 'bozza' : stato,
          if (c['data'] != null) 'del ${giorno(c['data'])}',
          if (s != null) 'SAL n. ${s['numero']}',
          'IVA ${euro(c['iva'])} €',
        ].join(' · ')),
        onTap: () => _apri('${c['id']}'),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          MenuDocumenti(documenti: const [('documento', 'Certificato')], percorso: (_) => '$_base/${c['id']}/documento', archivia: stato == 'emesso', archiviaIn: '$_base/${c['id']}/archivia', firmati: stato == 'emesso' ? ('certificato', '${c['id']}') : null),
          PopupMenuButton<String>(
            tooltip: 'Altre azioni',
            onSelected: (v) => _azione(c, v),
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'valori', child: Text('Valori da copiare')),
              if (stato == 'bozza') PopupMenuItem(value: 'emetti', enabled: !soloConsultazione(context), child: const Text('Emetti')),
              if (stato == 'bozza') PopupMenuItem(value: 'elimina', enabled: !soloConsultazione(context), child: const Text('Elimina la bozza')),
              if (stato == 'emesso') PopupMenuItem(value: 'annulla', enabled: !soloConsultazione(context), child: const Text('Annulla il certificato')),
            ],
          ),
        ]),
      ),
    );
  }
}
