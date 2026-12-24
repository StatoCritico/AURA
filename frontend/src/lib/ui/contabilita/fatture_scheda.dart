import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../visualizzatore_pdf.dart';
import 'comune.dart';
import 'fatture_comuni.dart';
import 'fatture_dati.dart';
import 'fatture_quote.dart';

/// La singola fattura: dati leggibili, controlli, contratti, stato e pagamenti. Il PDF, se c'è, sta accanto.
class SchedaFattura extends StatefulWidget {
  const SchedaFattura({super.key, required this.api, required this.id});

  final ApiClient api;
  final String id;

  @override
  State<SchedaFattura> createState() => _SchedaFatturaState();
}

class _SchedaFatturaState extends State<SchedaFattura> {
  Map<String, dynamic>? _f;
  Object? _errore;
  bool _lavoro = false, _tutti = false;

  String get _url => '$percorsoFatture/${widget.id}';

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await widget.api.get(_url) as Map<String, dynamic>;
      if (mounted) setState(() => _f = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _fai(Future<Object?> Function() azione, [String? messaggio]) async {
    setState(() => _lavoro = true);
    try {
      final r = await azione();
      if (!mounted) return;
      if (r is Map<String, dynamic>) {
        setState(() => _f = r);
      } else {
        await _carica();
      }
      if (messaggio != null && mounted) mostraMessaggio(context, messaggio);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _finestra(Widget finestra) async {
    final r = await showDialog<Object>(context: context, builder: (_) => finestra);
    if (!mounted || r == null) return;
    r is Map<String, dynamic> ? setState(() => _f = r) : await _carica();
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Togliere la fattura?', 'Esce dagli elenchi e dai conti del contratto. Il file resta nell\'archivio di AURA e la fattura si può ricaricare.') ||
        !mounted) {
      return;
    }
    try {
      await widget.api.delete(_url);
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _menu(String v) => switch (v) {
        'originale' => salvaFile(widget.api, '$_url/originale', '${_f!['nome_file']}'),
        'modifica' => _finestra(FinestraDatiFattura(api: widget.api, fattura: _f)),
        'note' => _finestra(FinestraNote(api: widget.api, fattura: _f!)),
        'elimina' => _elimina(),
        _ => salvaFile(widget.api, '$_url/riepilogo', 'fattura.$v', query: {'formato': v}),
      };

  @override
  Widget build(BuildContext context) {
    final f = _f;
    final largo = MediaQuery.sizeOf(context).width >= 1050;
    final accanto = f != null && f['ha_pdf'] == true && largo;
    final aMano = f != null && (f['origine'] == 'pdf' || f['origine'] == 'manuale');
    return Scaffold(
      appBar: AppBar(
        title: Text(f == null ? 'Fattura' : '${f['tipo'] ?? 'Fattura'} n. ${'${f['numero']}'.isEmpty ? '–' : f['numero']}'),
        actions: [
          if (f != null)
            AzioneModifica(
              child: PopupMenuButton<String>(
                tooltip: 'Scarica e modifica',
                onSelected: _menu,
                itemBuilder: (_) => [
                  if (f['ha_originale'] == true) const PopupMenuItem(value: 'originale', child: Text('Scarica il file originale')),
                  const PopupMenuItem(value: 'pdf', child: Text('Riepilogo in PDF')),
                  const PopupMenuItem(value: 'xlsx', child: Text('Riepilogo in Excel')),
                  const PopupMenuDivider(),
                  if (aMano && f['da_confermare'] != true) const PopupMenuItem(value: 'modifica', child: Text('Correggi i dati')),
                  const PopupMenuItem(value: 'note', child: Text('Note, ricezione e scadenza')),
                  const PopupMenuItem(value: 'elimina', child: Text('Togli la fattura')),
                ],
              ),
            ),
        ],
      ),
      body: _errore != null
          ? Padding(padding: const EdgeInsets.all(16), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)))
          : f == null
              ? const LinearProgressIndicator()
              : Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Expanded(
                    child: ListView(padding: const EdgeInsets.all(16), children: [
                      if (_lavoro) const LinearProgressIndicator(),
                      ..._contenuto(context, f, accanto),
                    ]),
                  ),
                  if (accanto) ...[
                    const VerticalDivider(width: 1),
                    Expanded(child: VisualizzatorePdf(url: widget.api.uri('$_url/pdf'))),
                  ],
                ]),
    );
  }

  List<Widget> _contenuto(BuildContext context, Map<String, dynamic> f, bool accanto) {
    final confermare = f['da_confermare'] == true;
    final controlli = (f['controlli'] as List).cast<Map<String, dynamic>>();
    final aPosto = controlli.where((v) => v['livello'] == 'ok').length;
    final dati = f['dati'] as Map<String, dynamic>;
    final lotto = dati['lotto'] as Map?;
    return [
      if (f['ha_pdf'] == true && !accanto)
        Align(
          alignment: Alignment.centerLeft,
          child: Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: OutlinedButton.icon(
                onPressed: () => salvaFile(widget.api, '$_url/pdf', 'fattura.pdf'), icon: const Icon(Icons.picture_as_pdf_outlined), label: const Text('Vedi il PDF')),
          ),
        ),
      if (confermare)
        Sezione(
          titolo: 'Controlla i dati letti dal PDF',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Confronta ogni dato con il documento e correggi quello che serve. Finché non confermi, la fattura non entra nei conti del contratto.'),
            const SizedBox(height: 16),
            AzioneModifica(
              child: ModuloDatiFattura(
                key: ValueKey('conferma-${f['id']}'),
                api: widget.api,
                fattura: f,
                etichetta: 'Conferma i dati',
                fatto: (r) => setState(() => _f = r),
              ),
            ),
          ]),
        )
      else
        Sezione(
          titolo: '${f['fornitore'] ?? 'Fornitore non indicato'}',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Dati([
              ('Data', giorno(f['data'])),
              ('Partita IVA', f['fornitore_piva'] as String?),
              ('Imponibile', '${euro(f['imponibile'])} €'),
              ('IVA', '${euro(f['iva'])} €${f['split_payment'] == true ? ', in scissione dei pagamenti' : ''}'),
              ('Totale', '${euro(f['totale'])} €'),
              if (f['cassa'] != null) ('Contributo della cassa', '${euro(f['cassa'])} €'),
              if (f['ritenuta'] != null) ('Ritenuta d\'acconto', '${euro(f['ritenuta'])} €'),
              if (f['bollo'] != null) ('Bollo', '${euro(f['bollo'])} €'),
              ('Netto da pagare al fornitore', '${euro(f['netto_a_pagare'])} €'),
              ('CIG', (f['cig'] as List).join(', ')),
              ('CUP', (f['cup'] as List).join(', ')),
              ('SAL indicato', (dati['sal'] as List?)?.join(', ')),
              ('Causale', f['causale'] as String?),
              ('Ricevuta il', f['data_ricezione'] == null ? null : giorno(f['data_ricezione'])),
              ('Scadenza', f['data_scadenza'] == null ? null : '${giorno(f['data_scadenza'])}${_fonteScadenza(dati)}'),
              ('Identificativo SdI', f['identificativo_sdi'] as String?),
              ('Rif. nel gestionale', f['riferimento_esterno'] as String?),
              if (lotto != null) ('Nel file', 'documento ${lotto['posizione']} di ${lotto['totale']}'),
              ('Note', f['note'] as String?),
            ]),
            if ((dati['allegati'] as List?)?.isNotEmpty ?? false) ...[
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                for (final (i, a) in (dati['allegati'] as List).indexed)
                  AzioneModifica(
                    child: ActionChip(
                        avatar: const Icon(Icons.attach_file, size: 18), label: Text('${a['nome']}'), onPressed: () => salvaFile(widget.api, '$_url/allegati/$i', '${a['nome']}')),
                  ),
              ]),
            ],
          ]),
        ),
      Sezione(
        titolo: 'Controlli',
        azioni: [if (aPosto > 0) TextButton(onPressed: () => setState(() => _tutti = !_tutti), child: Text(_tutti ? 'Solo da guardare' : 'Mostra anche $aPosto a posto'))],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (!_tutti && controlli.every((v) => v['livello'] == 'ok')) const RigaVerifica(esito: 'ok', testo: 'Tutti i controlli sono a posto'),
          for (final v in controlli)
            if (_tutti || v['livello'] != 'ok') RigaVerifica(esito: '${v['livello']}', testo: '${v['messaggio']}', differenza: v['differenza']),
        ]),
      ),
      _contratti(f, confermare),
      if (!confermare) _statoPagamenti(context, f),
      if ((f['righe'] as List).isNotEmpty) _righe(context, f),
      if ((dati['storia_stati'] as List?)?.isNotEmpty ?? false)
        Sezione(
          titolo: 'Storia',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final s in (dati['storia_stati'] as List).reversed)
              Text('${giorno(s['il'])}: ${nomiStati[s['da']]} → ${nomiStati[s['a']]}, ${s['utente']}${s['motivo'] == null ? '' : ' (${s['motivo']})'}'),
          ]),
        ),
    ];
  }

  static String _fonteScadenza(Map dati) {
    final fonte = dati['scadenza_fonte'];
    return fonte == null || fonte == 'file' ? '' : (fonte == 'utente' ? ' (scritta dall\'ufficio)' : ' ($fonte)');
  }

  Widget _contratti(Map<String, dynamic> f, bool confermare) {
    final quote = (f['quote'] as List).cast<Map<String, dynamic>>();
    final possibili = (f['contratti_possibili'] as List).cast<Map<String, dynamic>>();
    return Sezione(
      titolo: 'Contratti',
      azioni: [
        if (quote.any((q) => q['proposta'] == true))
          AzioneModifica(
            child: TextButton.icon(
                key: const ValueKey('conferma-abbinamento'),
                onPressed: _lavoro ? null : () => _fai(() => widget.api.post('$_url/conferma-abbinamento'), 'Abbinamento confermato'),
                icon: const Icon(Icons.check),
                label: const Text('Conferma')),
          ),
        if (f['imponibile'] != null)
          AzioneModifica(
            child: TextButton.icon(
                key: const ValueKey('modifica-quote'),
                onPressed: () => _finestra(FinestraQuote(api: widget.api, fattura: f)),
                icon: const Icon(Icons.call_split_outlined),
                label: Text(quote.isEmpty ? 'Collega' : 'Modifica')),
          ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (quote.isEmpty) const Text('La fattura non è collegata a nessun contratto.'),
        if (possibili.isNotEmpty) Text('Potrebbe riguardare: ${possibili.map((p) => p['contratto']).join('; ')}. AURA non sa come dividere l\'importo: scrivilo tu.'),
        for (final q in quote)
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('${q['contratto']}'),
            subtitle: Text([
              'imponibile ${euro(q['imponibile'])} €',
              if (q['iva'] != null) 'IVA ${euro(q['iva'])} €',
              if (q['ordine'] != null) '${q['ordine']}',
              if (q['certificato'] != null) '${q['certificato']}',
              if (q['voce_quadro'] != null) 'voce ${q['voce_quadro']} del quadro',
              if (q['proposta'] == true) 'proposto da AURA, da confermare',
            ].join(' · ')),
          ),
      ]),
    );
  }

  Widget _statoPagamenti(BuildContext context, Map<String, dynamic> f) {
    final pagamenti = (f['pagamenti'] as List).cast<Map<String, dynamic>>();
    final previsti = ((f['dati'] as Map)['pagamenti_previsti'] as List?) ?? const [];
    final motivo = (f['dati'] as Map)['motivo_stato'];
    return Sezione(
      titolo: 'Stato e pagamenti',
      azioni: [
        AzioneModifica(
          child: TextButton.icon(
              key: const ValueKey('cambia-stato'),
              onPressed: () => _finestra(FinestraStato(api: widget.api, fattura: f)),
              icon: const Icon(Icons.flag_outlined),
              label: const Text('Cambia stato')),
        ),
        AzioneModifica(
          child: TextButton.icon(
              key: const ValueKey('aggiungi-pagamento'),
              onPressed: () => _finestra(FinestraPagamento(api: widget.api, fattura: f)),
              icon: const Icon(Icons.add),
              label: const Text('Pagamento')),
        ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          EtichettaStato('${f['stato_nome']}', allarme: f['stato'] == 'contestata' || f['stato'] == 'rifiutata'),
          Text('Pagato ${euro(f['pagato'])} €${f['resta'] == null ? '' : ' · resta ${euro(f['resta'])} €'}'),
        ]),
        if (motivo != null) Padding(padding: const EdgeInsets.only(top: 4), child: Text('Motivo: $motivo')),
        for (final p in pagamenti)
          ListTile(
            contentPadding: EdgeInsets.zero,
            dense: true,
            title: Text('${euro(p['importo'])} € il ${giorno(p['data'])}'),
            subtitle: Text([if (p['riferimento'] != null) 'mandato ${p['riferimento']}', if (p['origine'] == 'nfs') 'dal gestionale contabile'].join(' · ')),
            trailing: AzioneModifica(
              child: IconButton(
                icon: const Icon(Icons.delete_outline),
                tooltip: 'Togli il pagamento',
                onPressed: () async {
                  if (await conferma(context, 'Togliere il pagamento?', '${euro(p['importo'])} € del ${giorno(p['data'])}') && mounted) {
                    await _fai(() async {
                      await widget.api.delete('$_url/pagamenti/${p['id']}');
                      return null;
                    });
                  }
                },
              ),
            ),
          ),
        if (previsti.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text('Indicati dal fornitore', style: Theme.of(context).textTheme.labelLarge),
          for (final p in previsti)
            Text([
              '${euro(p['importo'])} €',
              if (p['scadenza'] != null) 'entro il ${giorno(p['scadenza'])}',
              if (p['iban'] != null) 'conto ${p['iban']}',
            ].join(' · ')),
        ],
        const SizedBox(height: 8),
        Text('Lo stato è una nota dell\'ufficio in AURA: accettazione e rifiuto della fattura si fanno nel canale da cui arriva.',
            style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }

  Widget _righe(BuildContext context, Map<String, dynamic> f) => Sezione(
        titolo: 'Righe della fattura',
        child: Column(children: [
          for (final r in (f['righe'] as List).cast<Map<String, dynamic>>()) ...[
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${r['descrizione'] ?? ''}'),
                  Text([
                    if (r['quantita'] != null) '${euro(r['quantita'], decimali: 3)} ${r['um'] ?? ''} × ${euro(r['prezzo'])} €',
                    'IVA ${euro(r['aliquota'])}%${r['natura'] == null ? '' : ' (${r['natura']})'}',
                  ].join(' · '), style: Theme.of(context).textTheme.bodySmall),
                ]),
              ),
              const SizedBox(width: 12),
              Text('${euro(r['totale'])} €'),
            ]),
            const Divider(),
          ],
        ]),
      );
}
