import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../contabilita/lavori_comune.dart' show CasellaData;

const percorsoAccesso = '/api/v1/accesso-atti';

const _tipi = {
  'documentale': 'Documentale (L. 241/1990)',
  'civico_semplice': 'Civico semplice (dati da pubblicare)',
  'civico_generalizzato': 'Civico generalizzato',
  'gara': 'Atti di gara',
};
const _stati = ['Ricevuta', 'In istruttoria', 'Da correggere', 'Conclusa', 'Ritirata'];
const _esiti = ['Accoglimento', 'Accoglimento parziale', 'Differimento', 'Diniego'];

/// Finestra con «Salva»: l'azione restituisce la scheda aggiornata, con cui la finestra si chiude.
class _Finestra extends StatefulWidget {
  const _Finestra({required this.titolo, required this.salva, required this.figli});

  final String titolo;
  final Future<Object?> Function() salva;
  final List<Widget> figli;

  @override
  State<_Finestra> createState() => _FinestraState();
}

class _FinestraState extends State<_Finestra> {
  bool _lavoro = false;

  Future<void> _salva() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.salva();
      if (mounted) Navigator.pop(context, r as Map<String, dynamic>?);
    } catch (e) {
      if (mounted) {
        mostraErrore(context, e);
        setState(() => _lavoro = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        content: SizedBox(
          width: 620,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              for (final f in widget.figli) Padding(padding: const EdgeInsets.only(bottom: 12, top: 4), child: f),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _lavoro ? null : _salva, child: const Text('Salva')),
        ],
      );
}

/// Le caselle di un modulo: testi e date per nome del campo dell'API.
mixin _Caselle<T extends StatefulWidget> on State<T> {
  final _testi = <String, TextEditingController>{};
  final _date = <String, DateTime?>{};

  Map<String, dynamic>? get iniziali;

  TextEditingController testo(String campo) => _testi.putIfAbsent(campo, () => TextEditingController(text: '${iniziali?[campo] ?? ''}'));

  Widget casella(String campo, String etichetta, {int righe = 1, String? aiuto}) => TextField(
        key: ValueKey('casella-$campo'),
        controller: testo(campo),
        minLines: righe,
        maxLines: righe == 1 ? 1 : 12,
        decoration: InputDecoration(labelText: etichetta, isDense: true, helperText: aiuto, border: const OutlineInputBorder()),
      );

  Widget data(String campo, String etichetta) {
    _date.putIfAbsent(campo, () => DateTime.tryParse('${iniziali?[campo]}'));
    return CasellaData(etichetta, _date[campo], (d) => setState(() => _date[campo] = d), larghezza: 270);
  }

  Map<String, Object?> valori() => {
        for (final e in _testi.entries) e.key: e.value.text.trim().isEmpty ? null : e.value.text.trim(),
        for (final e in _date.entries) e.key: e.value == null ? null : isoData(e.value!),
      };

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    super.dispose();
  }
}

Widget _tendina(String etichetta, String? valore, Map<String, String> voci, ValueChanged<String?> cambia, {bool vuota = false}) => DropdownButtonFormField<String?>(
      key: ValueKey('tendina-$etichetta'),
      initialValue: valore,
      isExpanded: true,
      decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
      items: [
        if (vuota) const DropdownMenuItem(value: null, child: Text('–')),
        for (final v in voci.entries) DropdownMenuItem(value: v.key, child: Text(v.value, overflow: TextOverflow.ellipsis)),
      ],
      onChanged: cambia,
    );

/// Nuova richiesta o modifica dei suoi dati.
class FinestraRichiesta extends StatefulWidget {
  const FinestraRichiesta({super.key, required this.api, this.richiesta, this.elenco});

  final ApiClient api;
  final Map<String, dynamic>? richiesta;
  final Map<String, dynamic>? elenco;

  @override
  State<FinestraRichiesta> createState() => _FinestraRichiestaState();
}

class _FinestraRichiestaState extends State<FinestraRichiesta> with _Caselle {
  late String _tipo = '${iniziali?['tipo'] ?? 'documentale'}', _stato = '${iniziali?['stato'] ?? 'Ricevuta'}';
  late String? _esito = iniziali?['esito'] as String?;
  late bool _oscuramento = iniziali?['oscuramento_negato'] == true;
  late int? _contratto = iniziali?['contratto_id'] as int?;

  @override
  Map<String, dynamic>? get iniziali => widget.richiesta;

  Future<Object?> _salva() {
    final v = {...valori(), 'tipo': _tipo, 'stato': _stato, 'esito': _esito, 'oscuramento_negato': _oscuramento, 'contratto_id': _contratto};
    return widget.richiesta == null ? widget.api.post(percorsoAccesso, v) : widget.api.put('$percorsoAccesso/${widget.richiesta!['id']}', v);
  }

  @override
  Widget build(BuildContext context) => _Finestra(titolo: widget.richiesta == null ? 'Nuova richiesta' : 'Richiesta', salva: _salva, figli: [
        _tendina('Tipo', _tipo, _tipi, (v) => setState(() => _tipo = v!)),
        casella('richiedente', 'Richiedente'),
        casella('contatti', 'PEC, e-mail o indirizzo'),
        Wrap(spacing: 12, runSpacing: 12, children: [data('data', 'Presentata il'), SizedBox(width: 270, child: casella('protocollo', 'Protocollo'))]),
        SceltaContratto(api: widget.api, iniziale: iniziali?['contratto'] as String?, cambia: (id) => _contratto = id),
        casella('oggetto', 'Oggetto: documenti richiesti', righe: 2),
        if (_tipo == 'documentale' || _tipo == 'gara') casella('motivazione', 'Motivazione e interesse', righe: 2),
        if (_tipo == 'gara')
          Wrap(spacing: 12, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            data('aggiudicazione', 'Aggiudicazione comunicata il'),
            FilterChip(
              label: const Text('Segreti dichiarati e non riconosciuti'),
              tooltip: 'L\'offerente ha chiesto di oscurare parti e la richiesta non è stata accolta (art. 36 c. 5)',
              selected: _oscuramento,
              onSelected: (v) => setState(() => _oscuramento = v),
            ),
          ]),
        if (widget.richiesta != null) ...[
          Wrap(spacing: 12, runSpacing: 12, children: [data('correzione_chiesta', 'Correzione chiesta il'), data('correzione_ricevuta', 'Richiesta corretta il')]),
          _tendina('Stato', _stato, {for (final s in _stati) s: s}, (v) => setState(() => _stato = v!)),
          _tendina('Esito', _esito, {for (final s in _esiti) s: s}, (v) => setState(() => _esito = v), vuota: true),
          if (_esito != null) ...[
            Wrap(spacing: 12, runSpacing: 12, children: [data('esito_data', 'Data dell\'esito'), if (_esito == 'Differimento') data('differita_al', 'Differita fino al')]),
            casella('esito_motivo', 'Motivo dell\'esito', righe: 3),
          ],
        ],
        casella('note', 'Note', righe: 2),
      ]);
}

/// Ricerca del contratto per codice, CIG o oggetto.
class SceltaContratto extends StatefulWidget {
  const SceltaContratto({super.key, required this.api, required this.cambia, this.iniziale});

  final ApiClient api;
  final ValueChanged<int?> cambia;
  final String? iniziale;

  @override
  State<SceltaContratto> createState() => _SceltaContrattoState();
}

class _SceltaContrattoState extends State<SceltaContratto> {
  String _ultima = '';

  Future<Iterable<Map<String, dynamic>>> _cerca(TextEditingValue v) async {
    final q = _ultima = v.text.trim();
    if (q.length < 2 || q == widget.iniziale) return const [];
    await Future<void>.delayed(const Duration(milliseconds: 300));
    if (q != _ultima) return const [];
    try {
      return ((await widget.api.get('$percorsoAccesso/contratti', query: {'q': q}) as Map)['voci'] as List).cast<Map<String, dynamic>>();
    } catch (_) {
      return const [];
    }
  }

  @override
  Widget build(BuildContext context) => Autocomplete<Map<String, dynamic>>(
        initialValue: TextEditingValue(text: widget.iniziale ?? ''),
        displayStringForOption: (o) => '${o['etichetta']}',
        optionsBuilder: _cerca,
        onSelected: (o) => widget.cambia(o['id'] as int),
        fieldViewBuilder: (context, c, fuoco, _) => TextField(
          key: const ValueKey('casella-contratto'),
          controller: c,
          focusNode: fuoco,
          decoration: const InputDecoration(labelText: 'Contratto', helperText: 'Codice, CIG o parole dell\'oggetto; vuoto se non riguarda un contratto', isDense: true, border: OutlineInputBorder()),
          onChanged: (t) {
            if (t.trim().isEmpty) widget.cambia(null);
          },
        ),
      );
}

class FinestraControinteressato extends StatefulWidget {
  const FinestraControinteressato({super.key, required this.api, required this.richiesta, this.dati});

  final ApiClient api;
  final int richiesta;
  final Map<String, dynamic>? dati;

  @override
  State<FinestraControinteressato> createState() => _FinestraControinteressatoState();
}

class _FinestraControinteressatoState extends State<FinestraControinteressato> with _Caselle {
  @override
  Map<String, dynamic>? get iniziali => widget.dati;

  @override
  Widget build(BuildContext context) => _Finestra(
        titolo: 'Controinteressato',
        salva: () => widget.dati == null
            ? widget.api.post('$percorsoAccesso/${widget.richiesta}/controinteressati', valori())
            : widget.api.put('$percorsoAccesso/controinteressati/${widget.dati!['id']}', valori()),
        figli: [
          casella('nome', 'Nome'),
          casella('contatti', 'PEC o indirizzo'),
          if (widget.dati != null) ...[
            Wrap(spacing: 12, runSpacing: 12, children: [data('comunicazione', 'Comunicazione inviata il'), data('ricevuta', 'Ricevuta il')]),
            data('opposizione', 'Opposizione del'),
            casella('opposizione_testo', 'Motivi dell\'opposizione', righe: 2),
            data('avviso_ricevuto', 'Avviso di accoglimento ricevuto il'),
          ],
        ],
      );
}

/// Integrale o escluso, con il motivo; «oscurato» lo sceglie la finestra dell'oscuramento.
class FinestraDecisione extends StatefulWidget {
  const FinestraDecisione({super.key, required this.api, required this.documento});

  final ApiClient api;
  final Map<String, dynamic> documento;

  @override
  State<FinestraDecisione> createState() => _FinestraDecisioneState();
}

class _FinestraDecisioneState extends State<FinestraDecisione> with _Caselle {
  late String _decisione = '${widget.documento['decisione']}';

  @override
  Map<String, dynamic>? get iniziali => widget.documento;

  @override
  Widget build(BuildContext context) => _Finestra(
        titolo: '${widget.documento['nome']}',
        salva: () => widget.api.put('$percorsoAccesso/documenti/${widget.documento['id']}', {...valori(), 'decisione': _decisione}),
        figli: [
          _tendina('Si dà', _decisione, {'integrale': 'Integrale', if (widget.documento['impedimento'] == null) 'oscurato': 'Con parti oscurate', 'escluso': 'Escluso'},
              (v) => setState(() => _decisione = v!)),
          casella('motivo', 'Motivo', righe: 2, aiuto: 'Obbligatorio se escluso: va nella risposta'),
        ],
      );
}

class FinestraLettera extends StatefulWidget {
  const FinestraLettera({super.key, required this.api, required this.lettera});

  final ApiClient api;
  final Map<String, dynamic> lettera;

  @override
  State<FinestraLettera> createState() => _FinestraLetteraState();
}

class _FinestraLetteraState extends State<FinestraLettera> with _Caselle {
  @override
  Map<String, dynamic>? get iniziali => widget.lettera;

  @override
  Widget build(BuildContext context) => _Finestra(
        titolo: 'Bozza',
        salva: () => widget.api.put('$percorsoAccesso/lettere/${widget.lettera['id']}', valori()),
        figli: [casella('titolo', 'Titolo'), casella('testo', 'Testo', righe: 12)],
      );
}
