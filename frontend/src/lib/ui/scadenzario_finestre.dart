import 'package:flutter/material.dart';

import '../stato/voci_menu.dart';
import 'comuni.dart';
import 'permessi.dart';
import 'scadenzario.dart' show percorsoScadenzario;

/// Le finestre dello scadenzario (31/12/2026): responsabile e sostituto, rinvio, scadenze scritte a mano, e-mail del lunedì.
class _Finestra extends StatefulWidget {
  const _Finestra({required this.titolo, required this.azione, required this.salva, required this.figli});

  final String titolo, azione;
  final Future<void> Function() salva;
  final List<Widget> figli;

  @override
  State<_Finestra> createState() => _FinestraState();
}

class _FinestraState extends State<_Finestra> {
  String? _errore;
  bool _inCorso = false;

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 12, children: [
              const SizedBox(height: 2),
              ...widget.figli,
              if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
            key: const ValueKey('salva'),
            onPressed: _inCorso
                ? null
                : () async {
                    final fatto = await salvaDallaFinestra(context, widget.salva, (e, c) => setState(() {
                          _errore = e;
                          _inCorso = c;
                        }));
                    if (fatto && context.mounted) Navigator.pop(context, true);
                  },
            child: Text(widget.azione),
          ),
        ],
      );
}

String _riassunto(Map<String, dynamic> r) =>
    '${formatData(r['data'])}: ${[r['titolo'], if ('${r['oggetto']}'.isNotEmpty) r['oggetto']].join(' – ')}';

/// Una persona fra gli utenti che vedono la scheda della scadenza.
class _Persona extends StatelessWidget {
  const _Persona({required this.etichetta, required this.persone, required this.scelta, required this.onScelta, this.vuoto = 'Nessuno'});

  final String etichetta, vuoto;
  final List<Map<String, dynamic>> persone;
  final String? scelta;
  final ValueChanged<String?> onScelta;

  @override
  Widget build(BuildContext context) => DropdownButtonFormField<String?>(
        key: ValueKey(etichetta),
        isExpanded: true,
        initialValue: persone.any((p) => p['id'] == scelta) ? scelta : null,
        decoration: InputDecoration(labelText: etichetta),
        items: [
          DropdownMenuItem(value: null, child: Text(vuoto)),
          for (final p in persone) DropdownMenuItem(value: p['id'] as String, child: Text('${p['nome']}', overflow: TextOverflow.ellipsis)),
        ],
        onChanged: onScelta,
      );
}

Future<List<Map<String, dynamic>>> _leggiPersone(BuildContext context, [Object? voce]) => apiDi(context)
    .get('$percorsoScadenzario/persone', query: {if (voce != null) 'voce': '$voce'}).then((r) => ((r as Map)['persone'] as List).cast<Map<String, dynamic>>());

class FinestraPersone extends StatefulWidget {
  const FinestraPersone({super.key, required this.riga});

  final Map<String, dynamic> riga;

  @override
  State<FinestraPersone> createState() => _FinestraPersoneState();
}

class _FinestraPersoneState extends State<FinestraPersone> {
  // se il responsabile lo dice il modulo (es. il RUP) la casella parte vuota: scriverlo qui lo fisserebbe
  late String? _responsabile = widget.riga['dal_modulo'] == true ? null : widget.riga['responsabile_id'] as String?;
  late String? _sostituto = widget.riga['sostituto_id'] as String?;
  late final _persone = _leggiPersone(context, widget.riga['voce']);

  @override
  Widget build(BuildContext context) {
    final r = widget.riga;
    return FutureBuilder(
      future: _persone,
      builder: (context, p) => _Finestra(
        titolo: 'Responsabile e sostituto',
        azione: 'Salva',
        salva: () => apiDi(context).put('$percorsoScadenzario/persone',
            {'fonte': r['fonte'], 'chiave': r['chiave'], 'responsabile_id': _responsabile, 'sostituto_id': _sostituto}),
        figli: [
          Text(_riassunto(r)),
          if (p.hasError) Text('${p.error}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
          if (!p.hasData && !p.hasError)
            const LinearProgressIndicator()
          else if (p.data case final persone?) ...[
            _Persona(etichetta: 'Responsabile', persone: persone, scelta: _responsabile, onScelta: (v) => _responsabile = v,
                vuoto: r['dal_modulo'] == true ? 'Quello del dato: ${r['responsabile']}' : 'Nessuno'),
            _Persona(etichetta: 'Sostituto', persone: persone, scelta: _sostituto, onScelta: (v) => _sostituto = v),
          ],
        ],
      ),
    );
  }
}

/// Un campo con una data.
class _Data extends StatelessWidget {
  const _Data({required this.etichetta, required this.data, required this.onData});

  final String etichetta;
  final DateTime? data;
  final ValueChanged<DateTime> onData;

  @override
  Widget build(BuildContext context) => InkWell(
        key: ValueKey(etichetta),
        onTap: () async {
          final d = await scegliData(context, data);
          if (d != null) onData(d);
        },
        child: InputDecorator(
          decoration: InputDecoration(labelText: etichetta, suffixIcon: const Icon(Icons.calendar_today_outlined, size: 18)),
          child: Text(data == null ? 'Scegli' : formatData(isoData(data!))),
        ),
      );
}

class FinestraRinvio extends StatefulWidget {
  const FinestraRinvio({super.key, required this.riga});

  final Map<String, dynamic> riga;

  @override
  State<FinestraRinvio> createState() => _FinestraRinvioState();
}

class _FinestraRinvioState extends State<FinestraRinvio> {
  late final Map<String, dynamic>? _attuale = widget.riga['rinvio'] as Map<String, dynamic>?;
  late DateTime _al = DateTime.tryParse('${_attuale?['al']}') ?? DateTime.now().add(const Duration(days: 30));
  late final _motivo = TextEditingController(text: '${_attuale?['motivo'] ?? ''}');
  bool _togli = false;

  @override
  Widget build(BuildContext context) => LiberaAllaFine([_motivo], child: _Finestra(
        titolo: 'Rinvia il promemoria',
        azione: _togli ? 'Togli il rinvio' : 'Rinvia',
        salva: () => apiDi(context).put('$percorsoScadenzario/rinvio', {
          'fonte': widget.riga['fonte'],
          'chiave': widget.riga['chiave'],
          'al': _togli ? null : isoData(_al),
          'motivo': _togli ? null : _motivo.text.trim(),
        }),
        figli: [
          Text(_riassunto(widget.riga)),
          const Text('La data della scadenza non cambia e resta a video: si sposta solo il promemoria.'),
          if (_attuale != null)
            CheckboxListTile(contentPadding: EdgeInsets.zero, title: const Text('Togli il rinvio'), value: _togli, onChanged: (v) => setState(() => _togli = v ?? false)),
          if (!_togli) ...[
            _Data(etichetta: 'Ricordamela il', data: _al, onData: (d) => setState(() => _al = d)),
            TextField(key: const ValueKey('motivo'), controller: _motivo, maxLines: 3, maxLength: 1000, decoration: const InputDecoration(labelText: 'Motivo')),
          ],
        ],
      ));
}

class FinestraChiudi extends StatefulWidget {
  const FinestraChiudi({super.key, required this.riga});

  final Map<String, dynamic> riga;

  @override
  State<FinestraChiudi> createState() => _FinestraChiudiState();
}

class _FinestraChiudiState extends State<FinestraChiudi> {
  final _nota = TextEditingController();

  @override
  Widget build(BuildContext context) => LiberaAllaFine([_nota], child: _Finestra(
        titolo: 'Chiudi la scadenza',
        azione: 'Chiudi la scadenza',
        salva: () => apiDi(context).post('$percorsoScadenzario/libere/${widget.riga['chiave']}/chiudi', {'nota': _nota.text.trim()}),
        figli: [
          Text(_riassunto(widget.riga)),
          TextField(controller: _nota, maxLines: 3, maxLength: 1000, decoration: const InputDecoration(labelText: 'Come è finita (facoltativo)')),
        ],
      ));
}

/// Una scadenza scritta a mano, nuova o da correggere.
class FinestraLibera extends StatefulWidget {
  const FinestraLibera({super.key, this.riga});

  final Map<String, dynamic>? riga;

  @override
  State<FinestraLibera> createState() => _FinestraLiberaState();
}

class _FinestraLiberaState extends State<FinestraLibera> {
  late DateTime? _data = DateTime.tryParse('${widget.riga?['data']}');
  late final _titolo = TextEditingController(text: '${widget.riga?['titolo'] ?? ''}');
  late final _oggetto = TextEditingController(text: '${widget.riga?['oggetto'] ?? ''}');
  late final _dettaglio = TextEditingController(text: '${widget.riga?['dettaglio'] ?? ''}');
  late bool _alta = widget.riga?['peso'] == 'alto';
  late String? _voce = widget.riga?['voce'] as String?;
  late String? _responsabile = widget.riga?['responsabile_id'] as String?;
  late String? _sostituto = widget.riga?['sostituto_id'] as String?;
  late final _persone = _leggiPersone(context);

  Future<void> _salva() async {
    if (_titolo.text.trim().isEmpty) throw 'Scrivi che cosa scade';
    if (_data == null) throw 'Scegli la data';
    final corpo = {
      'data': isoData(_data!), 'titolo': _titolo.text.trim(), 'oggetto': _oggetto.text.trim(), 'dettaglio': _dettaglio.text.trim(), 'voce': _voce,
      'peso': _alta ? 'alto' : 'normale', 'responsabile_id': _responsabile, 'sostituto_id': _sostituto,
    };
    final api = apiDi(context);
    widget.riga == null ? await api.post('$percorsoScadenzario/libere', corpo) : await api.put('$percorsoScadenzario/libere/${widget.riga!['chiave']}', corpo);
  }

  @override
  Widget build(BuildContext context) {
    final u = utenteDi(context);
    final voci = [
      for (final v in vociMenu)
        if (!v.isPrincipale && !v.rigaMacro && !vociSoloPermesso.contains(v.chiave) && (u == null || u.permessoVoce(v.chiave) == 'usa' || v.chiave == _voce))
          (v.chiave, '${vociMenu.firstWhere((p) => p.chiave == v.principale).etichetta} → ${v.etichetta}'),
    ];
    return FutureBuilder(
      future: _persone,
      builder: (context, p) => LiberaAllaFine([_titolo, _oggetto, _dettaglio], child: _Finestra(
        titolo: widget.riga == null ? 'Nuova scadenza' : 'Modifica la scadenza',
        azione: 'Salva',
        salva: _salva,
        figli: [
          TextField(key: const ValueKey('titolo'), controller: _titolo, maxLength: 200, decoration: const InputDecoration(labelText: 'Che cosa scade')),
          _Data(etichetta: 'Data', data: _data, onData: (d) => setState(() => _data = d)),
          TextField(controller: _oggetto, maxLength: 255, decoration: const InputDecoration(labelText: 'Riguarda (contratto, sede, persona)')),
          TextField(controller: _dettaglio, maxLines: 2, maxLength: 2000, decoration: const InputDecoration(labelText: 'Note')),
          CheckboxListTile(contentPadding: EdgeInsets.zero, title: const Text('Importante'), value: _alta, onChanged: (v) => setState(() => _alta = v ?? false)),
          if (p.data case final persone?) ...[
            _Persona(etichetta: 'Responsabile', persone: persone, scelta: _responsabile, onScelta: (v) => _responsabile = v, vuoto: 'Chi la scrive'),
            _Persona(etichetta: 'Sostituto', persone: persone, scelta: _sostituto, onScelta: (v) => _sostituto = v),
          ] else if (!p.hasError)
            const LinearProgressIndicator(),
          DropdownButtonFormField<String?>(
            isExpanded: true,
            initialValue: voci.any((v) => v.$1 == _voce) ? _voce : null,
            decoration: const InputDecoration(labelText: 'Chi la vede'),
            items: [
              const DropdownMenuItem(value: null, child: Text('Solo io, il responsabile e il sostituto')),
              for (final (k, nome) in voci) DropdownMenuItem(value: k, child: Text('Chi vede $nome', overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (v) => _voce = v,
          ),
        ],
      )),
    );
  }
}

/// Amministratore: e-mail unica del lunedì e solleciti.
class FinestraEmail extends StatefulWidget {
  const FinestraEmail({super.key});

  @override
  State<FinestraEmail> createState() => _FinestraEmailState();
}

class _FinestraEmailState extends State<FinestraEmail> {
  bool? _unica, _solleciti;
  late final _dati = apiDi(context).get('$percorsoScadenzario/impostazioni').then((r) => r as Map<String, dynamic>);

  @override
  Widget build(BuildContext context) => FutureBuilder(
        future: _dati,
        builder: (context, s) {
          final d = s.data;
          final senza = (d?['strutture_senza_capo'] as List? ?? const []).cast<String>();
          return _Finestra(
            titolo: 'E-mail del lunedì',
            azione: 'Salva',
            salva: () async {
              if (d == null) throw 'Impostazioni non lette';
              await apiDi(context).put('$percorsoScadenzario/impostazioni', {'email_unica': _unica ?? d['email_unica'], 'solleciti': _solleciti ?? d['solleciti']});
            },
            figli: [
              if (s.hasError) Text('${s.error}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
              if (d == null && !s.hasError) const LinearProgressIndicator(),
              if (d != null) ...[
                SwitchListTile(
                  key: const ValueKey('email-unica'),
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Una sola e-mail per persona'),
                  subtitle: const Text('Al posto di quelle di Prev. incendi, Affitti e Trasparenza, che ci finiscono dentro. Spenta: restano quelle separate.'),
                  value: _unica ?? d['email_unica'] as bool,
                  onChanged: (v) => setState(() => _unica = v),
                ),
                SwitchListTile(
                  key: const ValueKey('solleciti'),
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Solleciti al responsabile della struttura'),
                  subtitle: const Text('Il lunedì, per le scadenze importanti passate e non rinviate.'),
                  value: _solleciti ?? d['solleciti'] as bool,
                  onChanged: (v) => setState(() => _solleciti = v),
                ),
                if (senza.isNotEmpty)
                  Text('Senza un responsabile riconosciuto fra gli utenti, quindi senza solleciti: ${senza.join(', ')}. Il nome si scrive in Amministrazione → Strutture.'),
                if ((d['utenti_senza_struttura'] as int? ?? 0) > 0) Text('Utenti senza struttura: ${d['utenti_senza_struttura']}.'),
              ],
            ],
          );
        },
      );
}
