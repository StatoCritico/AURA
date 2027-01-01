import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

const _fattori = {'parti': 'Parti', 'lunghezza': 'Lunghezza', 'larghezza': 'Larghezza', 'altezza': 'Altezza o peso'};

/// Una voce letta dal PDF, da correggere. Restituisce i campi cambiati, o {togli: true}.
class FinestraVocePdf extends StatefulWidget {
  const FinestraVocePdf({super.key, required this.voce, required this.segnalazioni, this.elenco = false, this.soloLettura = false});

  final Dati voce;
  final List<Dati> segnalazioni;

  /// Elenco prezzi: niente quantità, importi e misure.
  final bool elenco;
  final bool soloLettura;

  @override
  State<FinestraVocePdf> createState() => _FinestraVocePdfState();
}

class _FinestraVocePdfState extends State<FinestraVocePdf> {
  static const _numeri = {'quantita', 'prezzo', 'importo'};
  late final Map<String, TextEditingController> _testi = {
    for (final k in const ['numero', 'codice', 'descrizione', 'um', 'categoria', 'quantita', 'prezzo', 'importo'])
      k: TextEditingController(text: _numeri.contains(k) ? perCasella(widget.voce[k]) : '${widget.voce[k] ?? ''}'),
  };
  late final List<(Dati, Map<String, TextEditingController>)> _misure = [for (final m in elencoDi(widget.voce['misure'])) _riga(m)];
  late bool _controllata = widget.voce['controllata'] == true;

  static (Dati, Map<String, TextEditingController>) _riga(Dati m) => ({
        ...m,
      }, {
        'descrizione': TextEditingController(text: '${m['descrizione'] ?? ''}'),
        for (final k in [..._fattori.keys, 'quantita']) k: TextEditingController(text: perCasella(m[k])),
      });

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    for (final (_, r) in _misure) {
      for (final c in r.values) {
        c.dispose();
      }
    }
    super.dispose();
  }

  Dati _risultato() => {
        for (final e in _testi.entries) e.key: _numeri.contains(e.key) ? numeroApiONull(e.value.text) : e.value.text.trim(),
        'misure': [
          for (final (m, r) in _misure)
            {
              ...m, 'descrizione': r['descrizione']!.text.trim(), //
              for (final k in _fattori.keys) k: r[k]!.text.trim(),
              'quantita': numeroApiONull(r['quantita']!.text),
            },
        ],
        'controllata': _controllata,
      };

  Widget _casella(TextEditingController c, String nome, double larga, {Key? key, int righe = 1}) => SizedBox(
        width: larga,
        child: TextField(key: key, controller: c, readOnly: widget.soloLettura, minLines: 1, maxLines: righe, decoration: InputDecoration(labelText: nome, isDense: true)),
      );

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    return FinestraLavori(
      titolo: 'Voce ${[widget.voce['numero'], widget.voce['codice']].where((x) => '${x ?? ''}'.isNotEmpty).join(' · ')}, pagina ${widget.voce['pagina']}',
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        for (final s in widget.segnalazioni)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text('${s['messaggio']}', style: TextStyle(color: s['gravita'] == 'nota' ? colori.outline : colori.error)),
          ),
        Text('Scrivi i valori come sono nel PDF. Se il conto non torna perché è sbagliato il PDF, lascia tutto e segna «Ho controllato».', style: Theme.of(context).textTheme.bodySmall),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 12, children: [
          _casella(_testi['numero']!, 'Numero', 90),
          _casella(_testi['codice']!, 'Codice', 190),
          _casella(_testi['um']!, 'Unità di misura', 130),
          _casella(_testi['categoria']!, 'Categoria', 300),
          _casella(_testi['descrizione']!, 'Descrizione', 820, righe: 6),
          if (!widget.elenco) _casella(_testi['quantita']!, 'Quantità', 130, key: const ValueKey('pdf-quantita')),
          _casella(_testi['prezzo']!, 'Prezzo unitario €', 140, key: const ValueKey('pdf-prezzo')),
          if (!widget.elenco) _casella(_testi['importo']!, 'Importo €', 150, key: const ValueKey('pdf-importo')),
        ]),
        if (!widget.elenco) ...[
          const SizedBox(height: 16),
          Text('Misure', style: Theme.of(context).textTheme.titleMedium),
          if (_misure.isEmpty) const Text('Nel PDF non ci sono misure per questa voce.'),
          for (final (i, (m, r)) in _misure.indexed)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                _casella(r['descrizione']!, 'Descrizione', 230),
                for (final e in _fattori.entries) _casella(r[e.key]!, e.value, 100, key: ValueKey('pdf-$i-${e.key}')),
                _casella(r['quantita']!, 'Quantità nel PDF', 120, key: ValueKey('pdf-$i-quantita')),
                FilterChip(label: const Text('In detrazione'), selected: m['detrazione'] == true, onSelected: widget.soloLettura ? null : (v) => setState(() => m['detrazione'] = v)),
                if (!widget.soloLettura) IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Togli la riga', onPressed: () => setState(() => _misure.removeAt(i))),
              ]),
            ),
          if (!widget.soloLettura)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(onPressed: () => setState(() => _misure.add(_riga({}))), icon: const Icon(Icons.add), label: const Text('Aggiungi una riga')),
            ),
        ],
        const SizedBox(height: 12),
        CheckboxListTile(
          key: const ValueKey('pdf-controllata'),
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text('Ho controllato: va bene così'),
          subtitle: const Text('Le differenze restano scritte, ma la voce non è più fra quelle da controllare'),
          value: _controllata,
          onChanged: widget.soloLettura ? null : (v) => setState(() => _controllata = v ?? false),
        ),
      ]),
      azioni: [
        if (!widget.soloLettura) TextButton(onPressed: () => Navigator.pop(context, <String, dynamic>{'togli': true}), child: const Text('Togli la voce')),
        TextButton(onPressed: () => Navigator.pop(context), child: Text(widget.soloLettura ? 'Chiudi' : 'Annulla')),
        if (!widget.soloLettura) FilledButton(key: const ValueKey('pdf-voce-ok'), onPressed: () => Navigator.pop(context, _risultato()), child: const Text('Applica')),
      ],
    );
  }
}

/// Che cosa diventa il computo letto: un computo in preparazione o un file. Con uno scarto si dice e si accetta.
class FinestraConfermaPdf extends StatefulWidget {
  const FinestraConfermaPdf({super.key, required this.api, required this.base, required this.letto});

  final ApiClient api;
  final String base;
  final Dati letto;

  @override
  State<FinestraConfermaPdf> createState() => _FinestraConfermaPdfState();
}

class _FinestraConfermaPdfState extends State<FinestraConfermaPdf> {
  late final _titolo = TextEditingController(text: '${widget.letto['nome_file']}'.replaceAll(RegExp(r'\.pdf$', caseSensitive: false), ''));
  late final _stato = StatoPrezzari(widget.api);
  late bool _bozza = widget.letto['tipo'] == 'elenco';
  String? _prezzario;
  bool _accetta = false, _lavoro = false;

  Dati get _verifica => (widget.letto['verifica'] as Map).cast<String, dynamic>();
  int get _dubbie => (_verifica['dubbie'] as List).length;
  bool get _scarto => _dubbie > 0 || (widget.letto['tipo'] == 'computo' && _verifica['uguale'] != true);

  @override
  void initState() {
    super.initState();
    _stato.carica();
  }

  @override
  void dispose() {
    _titolo.dispose();
    _stato.dispose();
    super.dispose();
  }

  Future<void> _invia() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.post('${widget.base}/${_bozza ? 'bozza' : 'archivia'}', {
        'versione': widget.letto['versione'], 'titolo': _titolo.text.trim(), 'accetta': _accetta, if (_bozza) 'prezzario_id': _prezzario, //
      }) as Dati;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (!mounted) return;
      setState(() => _lavoro = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: Listenable.merge([_stato, _titolo]),
        builder: (context, _) => AlertDialog(
          title: const Text('Conferma il computo'),
          content: SizedBox(
            width: 520,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                TextField(controller: _titolo, decoration: const InputDecoration(labelText: 'Titolo')),
                const SizedBox(height: 12),
                if (widget.letto['tipo'] != 'elenco')
                  Wrap(spacing: 8, runSpacing: 8, children: [
                    ChoiceChip(label: const Text('File di Computi e SAL'), selected: !_bozza, onSelected: (_) => setState(() => _bozza = false)),
                    ChoiceChip(key: const ValueKey('pdf-in-bozza'), label: const Text('Computo in preparazione'), selected: _bozza, onSelected: (_) => setState(() => _bozza = true)),
                  ]),
                const SizedBox(height: 8),
                Text(
                    _bozza
                        ? 'Si può ancora modificare. Le voci con lo stesso codice, prezzo e unità si legano al prezzario; le altre restano con il prezzo del PDF.'
                        : 'Un file XPWE con le voci e le misure lette: serve per SAL, confronti e prospetti.',
                    style: Theme.of(context).textTheme.bodySmall),
                if (_bozza) ...[
                  const SizedBox(height: 12),
                  if (_stato.prezzari?.isEmpty ?? false)
                    const Text('Non ci sono prezzari: importane uno nella scheda Prezzari.')
                  else
                    SceltaPrezzario(stato: _stato, valore: _prezzario, cambia: (v) => setState(() => _prezzario = v)),
                ],
                if (_scarto) ...[
                  const SizedBox(height: 16),
                  Text('${_verifica['messaggio']}.${_dubbie > 0 ? ' Voci ancora da controllare: $_dubbie.' : ''}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  CheckboxListTile(
                    key: const ValueKey('pdf-accetta'),
                    contentPadding: EdgeInsets.zero,
                    controlAffinity: ListTileControlAffinity.leading,
                    title: const Text('Va bene lo stesso'),
                    subtitle: const Text('La differenza resta scritta nelle note del computo'),
                    value: _accetta,
                    onChanged: (v) => setState(() => _accetta = v ?? false),
                  ),
                ],
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(
              key: const ValueKey('pdf-crea'),
              onPressed: _lavoro || _titolo.text.trim().isEmpty || (_scarto && !_accetta) || (_bozza && _prezzario == null) ? null : _invia,
              child: Text(_bozza ? 'Crea il computo' : 'Archivia'),
            ),
          ],
        ),
      );
}
