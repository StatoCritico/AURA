import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';

const esitiStoria = {
  'presente': 'Già presente', 'aggiunto': 'Aggiunto', 'modificato': 'Modificato', 'invariato': 'Senza modifiche', 'tolto': 'Tolto', //
  'assente': 'Non c\'è', 'non_letta': 'Versione non letta',
};

const _campi = {
  'classe': 'Classe', 'tipo': 'Tipo', 'tipo_predefinito': 'Tipo predefinito', 'nome': 'Nome', 'nome_lungo': 'Nome esteso', //
  'descrizione': 'Descrizione', 'codice': 'Codice', 'piano': 'Piano', 'materiali': 'Materiali', 'classificazioni': 'Classificazioni',
  'box': 'Posizione o ingombro', 'geometria.volume': 'Volume della geometria (m³)', 'geometria.area': 'Area della geometria (m²)',
};

String nomeCampoBim(Object? campo) =>
    _campi[campo] ?? testoDi(campo).replaceFirst(RegExp(r'^pset\.'), '').replaceFirst(RegExp(r'^quantita\.'), 'Quantità ');

String _valore(Object? v) => switch (v) {
      null || '' => '–',
      true => 'Sì',
      false => 'No',
      final num n => '$n'.replaceAll('.', ','),
      final List l => l.isEmpty ? '–' : l.map((x) => x is Map ? testoDi(x['codice'] ?? x['nome']) : _valore(x)).join(', '),
      _ => '$v',
    };

/// «Nome: Muro → Muro nuovo». La posizione è una serie di coordinate: si dice solo che è cambiata.
String modificaInParole(Riga c) =>
    c['campo'] == 'box' ? 'Posizione o ingombro: cambiata' : '${nomeCampoBim(c['campo'])}: ${_valore(c['prima'])} → ${_valore(c['dopo'])}';

/// La storia di un elemento fra le versioni del suo modello (`GET /elementi/<guid>/storia`). Serve [versione] o [modello].
Future<void> apriStoriaElemento(BuildContext context, {required String guid, String? versione, String? modello, String? nome}) => apriModulo(
      context,
      titolo: nome == null || nome.isEmpty ? 'Storia di un elemento' : 'Storia di $nome',
      contenuto: (context, _) => _Storia(guid: guid, versione: versione, modello: modello),
    );

/// Dalla cronologia: il modello e il GUID (quello del riquadro delle proprietà nel visualizzatore).
Future<void> chiediStoriaElemento(BuildContext context, List<Riga> modelli, {String? modello}) async {
  final guid = TextEditingController();
  var scelto = modello ?? (modelli.length == 1 ? '${modelli.single['id']}' : null);
  var testo = '';
  final ok = await apriModulo(
    context,
    titolo: 'Storia di un elemento',
    etichettaSalva: 'Cerca',
    larghezza: 460,
    contenuto: (context, aggiorna) => LiberaAllaFine([guid],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SceltaBim(
            etichetta: 'Modello',
            valore: scelto,
            voci: {for (final m in modelli) '${m['id']}': testoDi(m['titolo'])},
            onCambia: (v) => aggiorna(() => scelto = v),
          ),
          const SizedBox(height: 12),
          TextField(
            key: const ValueKey('storia-guid'),
            controller: guid,
            decoration: const InputDecoration(
              labelText: 'GUID dell\'elemento',
              helperText: '22 caratteri: è nel riquadro delle proprietà, dove c\'è anche il pulsante «Storia».',
              helperMaxLines: 3,
              isDense: true,
            ),
          ),
        ])),
    salva: () async {
      if (scelto == null) throw 'Scegli il modello.';
      testo = guid.text.trim();
      if (!RegExp(r'^[0-9A-Za-z_$]{22}$').hasMatch(testo)) throw 'Il GUID di un elemento IFC ha 22 caratteri.';
    },
  );
  if (ok && context.mounted) await apriStoriaElemento(context, guid: testo, modello: scelto);
}

class _Storia extends StatefulWidget {
  const _Storia({required this.guid, this.versione, this.modello});

  final String guid;
  final String? versione;
  final String? modello;

  @override
  State<_Storia> createState() => _StoriaState();
}

class _StoriaState extends State<_Storia> {
  final _righe = <Riga>[];
  Riga _dati = const {};
  Object? _errore;
  bool _carico = true;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoBim/elementi/${Uri.encodeComponent(widget.guid)}/storia', query: {
        if (widget.versione != null) 'versione': widget.versione! else 'modello_id': widget.modello!,
        if (_dati['altre_prima_di'] != null) 'prima_di': '${_dati['altre_prima_di']}',
      }));
      if (!mounted) return;
      setState(() {
        _dati = r;
        _righe.addAll(elencoDi(r['righe']));
        _carico = false;
        _errore = null;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _carico = false;
        });
      }
    }
  }

  void _altre() {
    setState(() => _carico = true);
    _leggi();
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final trovato = _righe.any((r) => r['elemento'] != null);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        Expanded(child: SelectableText(['${oggettoDi(_dati['modello'])['titolo'] ?? ''}', 'GUID ${widget.guid}'].where((x) => x.isNotEmpty).join(' · '))),
        ScaricaTabella.mappe(titolo: 'Storia di un elemento', compatto: true, elenco: _righe, colonne: {
          'Versione': (r) => oggettoDi(r['versione'])['numero'],
          'Caricata il': (r) => dataOra(oggettoDi(r['versione'])['creato_il']),
          'Da': (r) => oggettoDi(r['versione'])['creato_da'],
          'Esito': (r) => esitiStoria[r['esito']] ?? r['esito'],
          'Rispetto alla versione': 'da_versione',
          'Modifiche': (r) => elencoDi(r['campi']).map(modificaInParole).join('; '),
        }),
      ]),
      const SizedBox(height: 8),
      if (!_carico && _errore == null && !trovato)
        Text(_dati['altre_prima_di'] == null
            ? 'Questo GUID non c\'è in nessuna versione letta del modello.'
            : 'Questo GUID non c\'è nelle versioni lette finora.'),
      for (final r in _righe) _riga(tema, r),
      if (_errore != null) Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
      if (_carico)
        const Padding(padding: EdgeInsets.all(12), child: Center(child: CircularProgressIndicator(semanticsLabel: 'Lettura delle versioni')))
      else if (_errore != null || _dati['altre_prima_di'] != null)
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton(onPressed: _altre, child: Text(_errore != null ? 'Riprova' : 'Versioni più vecchie')),
        ),
    ]);
  }

  Widget _riga(ThemeData tema, Riga r) {
    final v = oggettoDi(r['versione']);
    final numero = v['numero'] as num?;
    final da = r['da_versione'] as num?;
    final colore = switch (r['esito']) {
      'aggiunto' || 'modificato' => tema.colorScheme.primary,
      'tolto' => tema.colorScheme.error,
      _ => null,
    };
    return Padding(
      key: ValueKey('storia-$numero'),
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Versione $numero', style: tema.textTheme.titleSmall),
          EtichettaStato(esitiStoria[r['esito']] ?? testoDi(r['esito']), colore: colore),
        ]),
        Text([dataOra(v['creato_il']), testoDi(v['creato_da']), testoDi(v['nota'])].where((x) => x.isNotEmpty).join(' · '), style: tema.textTheme.bodySmall),
        // in mezzo c'è una versione che non si è potuta leggere
        if (da != null && numero != null && da != numero - 1 && const {'aggiunto', 'modificato', 'invariato', 'tolto'}.contains(r['esito']))
          Text('Rispetto alla versione $da', style: tema.textTheme.bodySmall),
        if (testoDi(r['motivo']).isNotEmpty) Text(testoDi(r['motivo']), style: tema.textTheme.bodySmall),
        for (final c in elencoDi(r['campi'])) Padding(padding: const EdgeInsets.only(left: 12, top: 2), child: Text(modificaInParole(c))),
      ]),
    );
  }
}
