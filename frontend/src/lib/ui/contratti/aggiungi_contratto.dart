import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'contratti_api.dart';

/// «Aggiungi contratto» (21/12/2026): accordi quadro, contratti applicativi, gare, global service, utenze e gli
/// altri tipi che non nascono dal modulo RUP. Gli affidamenti diretti restano in Contratti → Nuovi affidamenti
/// (il RUP compila, l'attivatore crea il contratto con cartella e dichiarazioni): il tipo AD qui non c'è.
///
/// Il codice (AAXNN, AQNN, AQNNCANN, GSNN, AAGNN) lo assegna l'archivio; si scrive solo per le utenze e per un
/// global service già esistente. L'oggetto compatto (nome della cartella) lo propone AURA dall'oggetto esteso se
/// resta vuoto. Con «Crea anche la cartella» AURA crea la cartella del contratto con la fase 01_Istruttoria.
/// Restituisce il contratto creato (con `cartella` e `avvisi`) o null.
Future<Map<String, dynamic>?> apriAggiungiContratto(BuildContext context, ContrattiApi api,
        Map<String, dynamic> riferimenti, {String? macro}) => // fmt: skip
    showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => AggiungiContratto(api: api, riferimenti: riferimenti, macro: macro),
    );

List<Map<String, dynamic>> _lista(Map<String, dynamic> rif, String chiave) =>
    (rif[chiave] as List? ?? const []).cast<Map<String, dynamic>>();

class AggiungiContratto extends StatefulWidget {
  const AggiungiContratto({super.key, required this.api, required this.riferimenti, this.macro});

  final ContrattiApi api;
  final Map<String, dynamic> riferimenti;

  /// Famiglia della sottovoce aperta (preseleziona il tipo), es. accordo_quadro.
  final String? macro;

  @override
  State<AggiungiContratto> createState() => _AggiungiContrattoState();
}

class _AggiungiContrattoState extends State<AggiungiContratto> {
  final _esteso = TextEditingController();
  final _compatto = TextEditingController();
  final _sigla = TextEditingController();
  final _codice = TextEditingController();
  int _anno = DateTime.now().year;
  String? _categoria;
  int? _tipo;
  int? _padre;
  String? _rup;
  bool _cartella = true;
  bool _invio = false;
  String? _errore;
  Future<List<Map<String, dynamic>>>? _accordi;

  /// I tipi scrivibili qui: attivi e diversi dall'affidamento diretto (AD), che nasce dal modulo RUP.
  List<Map<String, dynamic>> get _tipi => [
        for (final t in _lista(widget.riferimenti, 'tipi'))
          if (t['attivo'] != false && '${t['sigla']}'.toUpperCase() != 'AD') t,
      ];

  Map<String, dynamic>? get _tipoScelto => _tipi.where((t) => t['id'] == _tipo).firstOrNull;
  String? get _famiglia => _tipoScelto?['macro'] as String?;
  bool get _applicativo => _famiglia == 'contratto_applicativo';
  bool get _codiceScritto => _categoria == 'U' || _famiglia == 'global';

  @override
  void initState() {
    super.initState();
    final m = widget.macro;
    if (m != null && !m.contains('|')) _tipo = _tipi.where((t) => t['macro'] == m).firstOrNull?['id'] as int?;
    _caricaAccordi();
  }

  void _caricaAccordi() {
    if (_applicativo && _accordi == null) _accordi = widget.api.contratti({'macro': 'accordo_quadro'});
  }

  @override
  void dispose() {
    for (final c in [_esteso, _compatto, _sigla, _codice]) {
      c.dispose();
    }
    super.dispose();
  }

  String? get _manca {
    if (_tipo == null) return 'Scegli il tipo di contratto';
    if (_categoria == null) return 'Scegli la categoria';
    if (_applicativo && _padre == null) return 'Scegli l\'accordo quadro';
    if (_esteso.text.trim().length < 10) return 'Scrivi l\'oggetto esteso (almeno 10 caratteri)';
    if (!RegExp(r'^[A-Z]{2,4}$').hasMatch(_sigla.text.trim().toUpperCase())) return 'Sigla dell\'operatore: 2-4 lettere';
    if (_categoria == 'U' && _codice.text.trim().isEmpty) return 'Utenze: scrivi il codice (AAU seguito da MT, BT, GN, GC o AA)';
    return null;
  }

  Future<void> _crea() async {
    final manca = _manca;
    if (manca != null) {
      setState(() => _errore = manca);
      return;
    }
    setState(() {
      _invio = true;
      _errore = null;
    });
    try {
      final c = await widget.api.nuovoContratto({
        'anno': _anno,
        'categoria': _categoria,
        'tipo_contratto_id': _tipo,
        'sigla_operatore': _sigla.text.trim().toUpperCase(),
        'oggetto_esteso': _esteso.text.trim(),
        if (_compatto.text.trim().isNotEmpty) 'oggetto_compatto': _compatto.text.trim(),
        if (_applicativo) 'padre_id': _padre,
        if (_rup != null) 'rup_email': _rup,
        if (_codiceScritto && _codice.text.trim().isNotEmpty) 'codice': _codice.text.trim().toUpperCase(),
        'stato': 'istruttoria',
      }, cartella: _cartella);
      if (mounted) Navigator.of(context).pop(c);
    } on ApiException catch (e) {
      setState(() => _errore = e.messaggio);
    } catch (e) {
      setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final categorie = _lista(widget.riferimenti, 'categorie');
    final rup = [for (final r in _lista(widget.riferimenti, 'rup')) if (r['attivo'] != false && r['email'] != null) r];
    final quest = DateTime.now().year;
    return AlertDialog(
      title: const Text('Aggiungi contratto'),
      content: SizedBox(
        width: 620,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Gli affidamenti diretti nascono da Contratti → Nuovi affidamenti (modulo RUP): qui gli altri '
                'contratti (accordi quadro, applicativi, gare, global service, utenze). Il codice lo assegna '
                'l\'archivio.', style: TextStyle(fontSize: 12)), // fmt: skip
            const SizedBox(height: 12),
            Wrap(spacing: 12, runSpacing: 12, children: [
              SizedBox(width: 300, child: DropdownButtonFormField<int>(
                key: const Key('nuovo-tipo'),
                initialValue: _tipo,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Tipo di contratto', border: OutlineInputBorder(), isDense: true),
                items: [for (final t in _tipi) DropdownMenuItem(value: t['id'] as int, child: Text('${t['sigla']} – ${t['nome'] ?? t['denominazione']}',
                    overflow: TextOverflow.ellipsis))], // fmt: skip
                onChanged: (v) => setState(() {
                  _tipo = v;
                  _padre = null;
                  _caricaAccordi();
                }),
              )),
              SizedBox(width: 140, child: DropdownButtonFormField<int>(
                key: const Key('nuovo-anno'),
                initialValue: _anno,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Anno', border: OutlineInputBorder(), isDense: true),
                items: [for (final a in [quest - 1, quest, quest + 1]) DropdownMenuItem(value: a, child: Text('$a'))],
                onChanged: (v) => setState(() => _anno = v ?? _anno),
              )),
              SizedBox(width: 300, child: DropdownButtonFormField<String>(
                key: const Key('nuovo-categoria'),
                initialValue: _categoria,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Categoria', border: OutlineInputBorder(), isDense: true),
                items: [for (final c in categorie) DropdownMenuItem(value: '${c['codice']}', child: Text('${c['codice']} – ${c['nome']}'))],
                onChanged: (v) => setState(() => _categoria = v),
              )),
              SizedBox(width: 120, child: TextField(
                key: const Key('nuovo-sigla'),
                controller: _sigla,
                textCapitalization: TextCapitalization.characters,
                maxLength: 4,
                decoration: const InputDecoration(labelText: 'Sigla', helperText: 'Operatore', border: OutlineInputBorder(),
                    isDense: true, counterText: ''), // fmt: skip
              )),
              if (_applicativo)
                FutureBuilder<List<Map<String, dynamic>>>(
                  future: _accordi,
                  builder: (context, snap) => SizedBox(width: 560, child: DropdownButtonFormField<int>(
                    key: const Key('nuovo-padre'),
                    initialValue: _padre,
                    isExpanded: true,
                    decoration: InputDecoration(labelText: 'Accordo quadro', border: const OutlineInputBorder(), isDense: true,
                        helperText: snap.connectionState == ConnectionState.done ? null : 'Caricamento…'), // fmt: skip
                    items: [for (final a in snap.data ?? const <Map<String, dynamic>>[]) DropdownMenuItem(
                        value: a['id'] as int, child: Text('${a['codice']} – ${a['titolo'] ?? ''}', overflow: TextOverflow.ellipsis))],
                    onChanged: (v) => setState(() => _padre = v),
                  )),
                ),
              SizedBox(width: 560, child: TextField(
                key: const Key('nuovo-esteso'),
                controller: _esteso,
                maxLines: 2,
                decoration: const InputDecoration(labelText: 'Oggetto esteso (titolo)', border: OutlineInputBorder(), isDense: true),
              )),
              SizedBox(width: 300, child: TextField(
                key: const Key('nuovo-compatto'),
                controller: _compatto,
                maxLength: (widget.riferimenti['max_oggetto_compatto'] as int?) ?? 25,
                decoration: const InputDecoration(labelText: 'Oggetto compatto (cartella)', border: OutlineInputBorder(),
                    isDense: true, helperText: 'Lettere, cifre e «_»; vuoto: lo propone AURA'), // fmt: skip
              )),
              if (_codiceScritto)
                SizedBox(width: 200, child: TextField(
                  key: const Key('nuovo-codice'),
                  controller: _codice,
                  textCapitalization: TextCapitalization.characters,
                  decoration: InputDecoration(labelText: 'Codice', border: const OutlineInputBorder(), isDense: true,
                      helperText: _categoria == 'U' ? 'Es. 27UMT' : 'Solo un GS già esistente'), // fmt: skip
                )),
              SizedBox(width: 360, child: DropdownButtonFormField<String>(
                key: const Key('nuovo-rup'),
                initialValue: _rup,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'RUP', border: OutlineInputBorder(), isDense: true),
                items: [for (final r in rup) DropdownMenuItem(value: '${r['email']}', child: Text('${r['nome']}', overflow: TextOverflow.ellipsis))],
                onChanged: (v) => setState(() => _rup = v),
              )),
            ]),
            CheckboxListTile(
              key: const Key('nuovo-cartella'),
              contentPadding: EdgeInsets.zero,
              value: _cartella,
              onChanged: (v) => setState(() => _cartella = v ?? true),
              title: const Text('Crea anche la cartella del contratto (con 01_Istruttoria) nell\'archivio CONTRATTI'),
            ),
            if (_errore != null)
              Text(_errore!, key: const Key('nuovo-errore'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: _invio ? null : () => Navigator.of(context).pop(), child: const Text('Annulla')),
        FilledButton(key: const Key('nuovo-crea'), onPressed: _invio ? null : _crea, child: const Text('Crea contratto')),
      ],
    );
  }
}

/// Messaggio dopo la creazione: codice, cartella e avvisi.
void mostraContrattoCreato(BuildContext context, Map<String, dynamic> c) {
  final avvisi = (c['avvisi'] as List? ?? const []).cast<String>();
  final cartella = c['cartella'] as String?;
  mostraMessaggio(context, [
    'Contratto ${c['codice']} creato',
    if (cartella != null) 'cartella $cartella',
    ...avvisi,
  ].join(' – '));
}
