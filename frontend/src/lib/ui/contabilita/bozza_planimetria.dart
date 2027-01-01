import 'dart:convert';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

const _parametri = [
  ('altezza', 'Altezza dei locali (m)', '3,00'),
  ('altezza_rivestimento', 'Rivestimento dei bagni (m)', '2,00'),
  ('muro_esterno', 'Spessore dei muri esterni (m)', '0,30'),
  ('altezza_porte', 'Altezza porte non scritta (m)', '2,10'),
  ('altezza_finestre', 'Altezza finestre non scritta (m)', '1,40'),
  ('davanzale', 'Davanzale non scritto (m)', '1,00'),
];

/// Una pianta DXF: ciò che AURA ha letto, da controllare, e i lavori da misurare. Restituisce la risposta con le lavorazioni proposte.
class FinestraPlanimetria extends StatefulWidget {
  const FinestraPlanimetria({super.key, required this.api, required this.percorso, required this.file, this.conserva});

  final ApiClient api;
  final String percorso;
  final FileScelto file;

  /// Indirizzo che misura e conserva la pianta con il computo, se l'utente lo chiede.
  final String? conserva;

  @override
  State<FinestraPlanimetria> createState() => _FinestraPlanimetriaState();
}

class _FinestraPlanimetriaState extends State<FinestraPlanimetria> {
  Dati? _letta;
  Object? _errore;
  bool _lavoro = false, _riquadrature = false, _conserva = false;
  String? _unita;
  final Map<String, String> _ruoli = {};
  final Map<String, Dati> _locali = {}, _aperture = {};
  final Set<String> _lavori = {};
  final Map<String, TextEditingController> _ricerche = {};
  final _numeri = {for (final (k, _, v) in _parametri) k: TextEditingController(text: v)};

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void dispose() {
    for (final c in [..._ricerche.values, ..._numeri.values]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<Dati> _manda(Dati scelte, [String? percorso]) async =>
      await widget.api.postMultipart(percorso ?? widget.percorso, campi: {'scelte': jsonEncode(scelte)}, campoFile: 'file', bytes: widget.file.bytes, nomeFile: widget.file.name) as Dati;

  /// Rilegge il disegno con i ruoli e l'unità scelti: le correzioni ai locali valgono per gli id, che possono cambiare.
  Future<void> _leggi() async {
    setState(() => _lavoro = true);
    try {
      final r = await _manda({'ruoli': _ruoli, 'unita': _unita});
      if (!mounted) return;
      setState(() {
        _letta = r;
        _errore = null;
        _unita = '${r['unita']}';
        _locali.clear();
        _aperture.clear();
        for (final e in (r['lavori'] as Map).entries) {
          _ricerche.putIfAbsent('${e.key}', () => TextEditingController(text: '${(e.value as Map)['ricerca']}'));
        }
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _misura() async {
    final numeri = {for (final e in _numeri.entries) e.key: num.tryParse(numeroApi(e.value.text))};
    if (numeri.values.any((n) => n == null)) return mostraMessaggio(context, 'Controlla i numeri scritti nelle altezze e negli spessori');
    setState(() => _lavoro = true);
    try {
      final r = await _manda({
        ...numeri, 'ruoli': _ruoli, 'unita': _unita, 'riquadrature': _riquadrature, 'locali': _locali, 'aperture': _aperture, //
        'lavori': [..._lavori], 'ricerche': {for (final l in _lavori) l: _ricerche[l]!.text.trim()}, //
      }, _conserva ? widget.conserva : null);
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  void _correggi(Map<String, Dati> dove, String id, String campo, Object? valore) => setState(() => (dove[id] ??= {})[campo] = valore);

  Widget _titolo(String t, [Widget? accanto]) => Padding(
        padding: const EdgeInsets.only(top: 20, bottom: 6),
        child: Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [Text(t, style: Theme.of(context).textTheme.titleMedium), ?accanto]),
      );

  Widget _casella(String chiave, String nome, Object? valore, ValueChanged<String> cambia, double larga) => SizedBox(
        width: larga,
        child: TextFormField(key: ValueKey(chiave), initialValue: '${valore ?? ''}', decoration: InputDecoration(labelText: nome, isDense: true), onChanged: cambia),
      );

  @override
  Widget build(BuildContext context) {
    final r = _letta, piccolo = Theme.of(context).textTheme.bodySmall;
    final ruoli = {for (final e in ((r?['ruoli'] as Map?) ?? const {}).entries) '${e.key}': '${e.value}'};
    final locali = elencoDi(r?['locali']), aperture = elencoDi(r?['aperture']), elementi = elencoDi(r?['elementi']);
    num? altezza(String t) => num.tryParse(numeroApi(t));
    return FinestraLavori(
      titolo: 'Pianta ${widget.file.name}',
      larghezza: 1100,
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Controlla ciò che AURA ha letto, poi scegli i lavori da misurare.'),
        if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
        if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
        if (r != null) ...[
          const SizedBox(height: 12),
          ElencoAvvisi([for (final a in (r['avvisi'] as List)) {'gravita': 'avviso', 'messaggio': a}]),
          ExpansionTile(
            key: const ValueKey('pianta-layer'),
            title: Text('Layer e unità di misura (${r['unita']})'),
            initiallyExpanded: locali.isEmpty,
            childrenPadding: const EdgeInsets.all(8),
            children: [
              Wrap(spacing: 12, runSpacing: 12, children: [
                Tendina<String?>('Unità del disegno', _unita, const {'mm': 'millimetri', 'cm': 'centimetri', 'm': 'metri'}, (v) => setState(() => _unita = v), larghezza: 200),
                for (final l in elencoDi(r['layer']))
                  Tendina<String?>('${l['nome']} (${l['entita']})', _ruoli['${l['nome']}'] ?? '${l['ruolo']}', ruoli, (v) => setState(() => _ruoli['${l['nome']}'] = v!), larghezza: 250),
              ]),
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: FilledButton.tonal(onPressed: _lavoro ? null : _leggi, child: const Text('Rileggi il disegno')),
              ),
            ],
          ),
          _titolo(
            'Locali (${locali.length})',
            ScaricaTabella.mappe(titolo: 'Locali della pianta', elenco: locali, colonne: {
              'Piano': 'piano', 'Locale': (x) => _locali['${x['id']}']?['nome'] ?? x['nome'], 'Superficie m²': 'area', 'Perimetro m': 'perimetro', 'Altezza m': 'altezza',
            }),
          ),
          for (final x in locali)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Wrap(spacing: 12, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Checkbox(
                    key: ValueKey('locale-${x['id']}'),
                    value: _locali['${x['id']}']?['escluso'] != true,
                    onChanged: (v) => _correggi(_locali, '${x['id']}', 'escluso', v != true)),
                _casella('nome-$_unita-${x['id']}-${x['nome']}', 'Nome', x['nome'], (t) => _correggi(_locali, '${x['id']}', 'nome', vuoto(t)), 260),
                SizedBox(width: 190, child: Text('${numero(x['area'])} m², perimetro ${numero(x['perimetro'])} m', style: piccolo)),
                _casella('alto-$_unita-${x['id']}', 'Altezza', perCasella(x['altezza']), (t) => _correggi(_locali, '${x['id']}', 'altezza', altezza(t)), 80),
                FilterChip(
                    label: const Text('Bagno'),
                    selected: (_locali['${x['id']}']?['bagno'] ?? x['bagno']) == true,
                    onSelected: (v) => _correggi(_locali, '${x['id']}', 'bagno', v)),
                if ('${x['piano']}'.isNotEmpty) Text('${x['piano']}', style: piccolo),
              ]),
            ),
          if (aperture.isNotEmpty)
            ExpansionTile(title: Text('Porte e finestre (${aperture.length})'), childrenPadding: const EdgeInsets.all(8), children: [
              for (final a in aperture)
                Wrap(spacing: 12, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  Checkbox(value: _aperture['${a['id']}']?['escluso'] != true, onChanged: (v) => _correggi(_aperture, '${a['id']}', 'escluso', v != true)),
                  SizedBox(width: 60, child: Text('${a['id']}')),
                  _casella('largo-$_unita-${a['id']}', 'Larghezza', perCasella(a['larghezza']), (t) => _correggi(_aperture, '${a['id']}', 'larghezza', altezza(t)), 100),
                  _casella('alta-$_unita-${a['id']}', 'Altezza', perCasella(a['altezza']), (t) => _correggi(_aperture, '${a['id']}', 'altezza', altezza(t)), 100),
                  Text([
                    if (a['spessore'] != null) 'muro da ${euro((a['spessore'] as num) * 100, decimali: 0)} cm' else 'verso l\'esterno',
                    [for (final i in (a['locali'] as List)) locali.where((x) => x['id'] == i).firstOrNull?['nome'] ?? i].join(' / '),
                    if (a['misurata'] == true) 'larghezza dal disegno',
                  ].join(' · '), style: piccolo),
                ]),
            ]),
          if (elementi.isNotEmpty)
            ExpansionTile(title: Text('Muri da demolire e da costruire (${elementi.length})'), childrenPadding: const EdgeInsets.all(8), children: [
              for (final e in elementi)
                Align(
                  alignment: Alignment.centerLeft,
                  child: Text('${e['id']} · ${ruoli[e['tipo']]} · ${numero(e['lunghezza'])} m, spessore ${euro((e['spessore'] as num) * 100, decimali: 0)} cm · ${e['piano']}'),
                ),
            ]),
          _titolo('Altezze e spessori'),
          Wrap(spacing: 12, runSpacing: 12, children: [
            for (final (k, nome, _) in _parametri) CasellaNumero(_numeri[k]!, nome, key: ValueKey('par-$k'), larghezza: 230),
            FilterChip(label: const Text('Aggiungi le riquadrature dei vani detratti'), selected: _riquadrature, onSelected: (v) => setState(() => _riquadrature = v)),
          ]),
          _titolo('Lavori da misurare'),
          for (final e in (r['lavori'] as Map).entries)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                FilterChip(
                  key: ValueKey('lavoro-${e.key}'),
                  label: Text('${(e.value as Map)['nome']} (${(e.value as Map)['um']})'),
                  selected: _lavori.contains(e.key),
                  onSelected: (v) => setState(() => v ? _lavori.add('${e.key}') : _lavori.remove(e.key)),
                ),
                if (_lavori.contains(e.key))
                  SizedBox(width: 380, child: TextField(controller: _ricerche['${e.key}'], decoration: const InputDecoration(labelText: 'Parole da cercare nel prezzario', isDense: true))),
              ]),
            ),
          if (widget.conserva != null)
            SwitchListTile(
              key: const ValueKey('pianta-conserva'),
              contentPadding: EdgeInsets.zero,
              value: _conserva,
              onChanged: (v) => setState(() => _conserva = v),
              title: const Text('Conserva la pianta con il computo'),
              subtitle: const Text('Quando arriva una pianta nuova AURA mostra che cosa cambia e aggiorna le misure. Se è spento, il file non viene conservato.'),
            ),
          const SizedBox(height: 12),
          Text('Regole di misura: ${(r['fonti'] as Map).values.join('. ')}.', style: piccolo),
        ],
      ]),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(key: const ValueKey('pianta-misura'), onPressed: _lavoro || _lavori.isEmpty ? null : _misura, child: const Text('Misura e proponi le voci')),
      ],
    );
  }
}
