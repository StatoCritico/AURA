import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'computo_confronto.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';
import 'prezzari_ricerca.dart';

const _operatori = {
  '=': 'è uguale a', '!=': 'è diverso da', 'contiene': 'contiene', '>': 'maggiore di', '>=': 'maggiore o uguale a', '<': 'minore di', '<=': 'minore o uguale a', //
  'esiste': 'c\'è', 'manca': 'manca', //
};
const _semplici = {'classe': 'Classe IFC', 'piano': 'Piano', 'materiale': 'Materiale', 'tipo': 'Tipo', 'nome': 'Nome', 'codice': 'Codice'};
const _unitaFattore = {
  '': 'numero puro', 'm': 'm', 'm²': 'm²', 'm²/m³': 'm² per m³', 'kg/m': 'kg al metro', 'kg/m²': 'kg al m²', 'kg/m³': 'kg al m³', 'm/cad': 'm per elemento', 'm²/cad': 'm² per elemento', //
  'm³/cad': 'm³ per elemento', 'kg/cad': 'kg per elemento', 'cad/m': 'pezzi al metro', 'cad/m²': 'pezzi al m²', 'cad/m³': 'pezzi al m³', //
};

/// Una regola: quali elementi del modello, quale quantità scritta nel modello, quale voce del prezzario. Restituisce la regola salvata.
class FinestraRegola extends StatefulWidget {
  const FinestraRegola({super.key, required this.api, required this.prezzarioId, required this.campi, required this.liste, this.regola});

  final ApiClient api;
  final String? prezzarioId;

  /// Che cosa contiene la versione scelta (classi, piani, proprietà, quantità): serve per i suggerimenti.
  final Dati campi;

  /// Grandezze e raggruppamenti dall'API.
  final Dati liste;
  final Dati? regola;

  @override
  State<FinestraRegola> createState() => _FinestraRegolaState();
}

class _Filtro {
  _Filtro([Dati f = const {}])
      : campo = TextEditingController(text: '${f['campo'] ?? 'classe'}'),
        valore = TextEditingController(text: '${f['valore'] ?? ''}'),
        op = '${f['op'] ?? '='}';

  final TextEditingController campo, valore;
  String op;

  void chiudi() {
    campo.dispose();
    valore.dispose();
  }
}

class _FinestraRegolaState extends State<FinestraRegola> {
  late final Dati _r = widget.regola ?? const {};
  late final Dati _m = (_r['misura'] as Map?)?.cast<String, dynamic>() ?? const {};
  late final _nome = TextEditingController(text: '${_r['nome'] ?? ''}'), _categoria = TextEditingController(text: '${_r['categoria'] ?? ''}');
  late final _campo = TextEditingController(text: '${_m['campo'] ?? ''}'), _fattore = TextEditingController(text: perCasella(_m['fattore']));
  late final _percento = TextEditingController(text: perCasella(_m['percentuale']));
  late final List<_Filtro> _filtri = [for (final f in elencoDi(_r['filtri'])) _Filtro(f), if (_r.isEmpty) _Filtro()];
  late String _tipo = '${_m['tipo'] ?? 'quantita'}', _raggruppa = '${_r['raggruppa'] ?? 'elemento'}', _fattoreUm = '${_m['fattore_um'] ?? ''}', _modo = '${_r['modo'] ?? 'tutti'}';
  late String? _grandezza = _m['grandezza'] as String?;
  late bool _detrazione = _m['detrazione'] == true;
  Dati? _voce;
  bool _lavoro = false;

  @override
  void dispose() {
    for (final c in [_nome, _categoria, _campo, _fattore, _percento]) {
      c.dispose();
    }
    for (final f in _filtri) {
      f.chiudi();
    }
    super.dispose();
  }

  Map<String, Dati> get _quantita => {for (final q in elencoDi(widget.campi['quantita'])) '${q['nome']}': q};
  Dati? get _scelta => _quantita[_campo.text.trim()];

  Future<void> _scegliVoce() async {
    final stato = StatoPrezzari(widget.api);
    await stato.carica();
    if (widget.prezzarioId != null) stato.prezzari = [for (final p in stato.prezzari ?? const <Dati>[]) if (p['id'] == widget.prezzarioId) p];
    if (!mounted) return stato.dispose();
    final v = await showDialog<Dati>(
      context: context,
      builder: (c) => FinestraLavori(titolo: 'Tocca la voce della regola', corpo: RicercaVoci(stato: stato, scegli: (v) => Navigator.pop(c, v))),
    );
    stato.dispose();
    if (v != null && mounted) setState(() => _voce = v);
  }

  Future<void> _salva() async {
    if (_nome.text.trim().isEmpty) return mostraMessaggio(context, 'Scrivi il nome della regola');
    if (_voce == null && _r['voce_codice'] == null) return mostraMessaggio(context, 'Scegli la voce del prezzario');
    setState(() => _lavoro = true);
    try {
      final corpo = {
        'nome': _nome.text.trim(), 'modo': _modo, 'raggruppa': _raggruppa, 'categoria': vuoto(_categoria.text), 'voce_id': ?_voce?['id'], 'versione': ?_r['versione'], //
        'filtri': [
          for (final f in _filtri) {'campo': f.campo.text.trim(), 'op': f.op, if (f.op != 'esiste' && f.op != 'manca') 'valore': f.valore.text.trim()},
        ],
        'misura': {
          'tipo': _tipo, 'detrazione': _detrazione, 'fattore': vuoto(_fattore.text), 'fattore_um': vuoto(_fattoreUm), 'percentuale': vuoto(_percento.text), //
          if (_tipo == 'quantita') ...{'campo': vuoto(_campo.text), 'grandezza': _scelta?['certa'] == true ? null : _grandezza},
        },
      };
      final id = _r['id'];
      final r = id == null ? await widget.api.post('$baseComputiIfc/regole', corpo) : await widget.api.put('$baseComputiIfc/regole/$id', corpo);
      if (mounted) Navigator.pop(context, r as Dati);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  List<String> _campiNoti() => [
        ..._semplici.keys,
        for (final e in ((widget.campi['pset'] as Map?) ?? const {}).entries) for (final p in e.value as List) 'pset.${e.key}.$p',
        for (final q in _quantita.keys) 'quantita.$q',
      ];

  List<String> _valoriNoti(String campo) {
    final k = {'classe': 'classi', 'piano': 'piani', 'materiale': 'materiali'}[campo];
    return k == null ? const [] : [for (final v in ((widget.campi[k] as Map?) ?? const {}).keys) '$v'];
  }

  Widget _conSuggerimenti(TextEditingController c, String etichetta, List<String> Function() voci, double larghezza, {Key? key}) => SizedBox(
        width: larghezza,
        child: LayoutBuilder(
          builder: (_, vincoli) => DropdownMenu<String>(
            key: key,
            controller: c,
            width: vincoli.maxWidth,
            enableFilter: true,
            requestFocusOnTap: true,
            menuHeight: 320,
            label: Text(etichetta),
            inputDecorationTheme: const InputDecorationTheme(isDense: true, border: OutlineInputBorder()),
            dropdownMenuEntries: [for (final v in voci()) DropdownMenuEntry(value: v, label: v)],
            onSelected: (_) => setState(() {}),
          ),
        ),
      );

  Widget _sezione(String t) => Padding(padding: const EdgeInsets.only(top: 20, bottom: 8), child: Text(t, style: Theme.of(context).textTheme.titleMedium));

  @override
  Widget build(BuildContext context) {
    final grandezze = {for (final e in ((widget.liste['grandezze'] as Map?) ?? const {}).entries) '${e.key}': '${e.value}'};
    final raggruppa = {for (final e in ((widget.liste['raggruppa'] as Map?) ?? const {}).entries) '${e.key}': '${e.value}'};
    final q = _scelta, piccolo = Theme.of(context).textTheme.bodySmall;
    final voce = _voce == null ? (_r['voce_codice'] == null ? null : '${_r['voce_codice']} · ${_r['voce_um'] ?? '–'} · ${_r['voce_descrizione'] ?? ''}')
        : '${_voce!['codice']} · ${_voce!['um'] ?? '–'} · ${_voce!['descrizione']}';
    return FinestraLavori(
      titolo: _r['id'] == null ? 'Nuova regola' : 'Regola',
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Una regola dice quali elementi del modello si misurano e con quale voce. Vale per tutti i computi dell\'ente.'),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 12, children: [
          SizedBox(width: 380, child: TextField(key: const ValueKey('regola-nome'), controller: _nome, decoration: const InputDecoration(labelText: 'Nome', isDense: true, hintText: 'Es. Pareti divisorie'))),
          SizedBox(width: 280, child: TextField(controller: _categoria, decoration: const InputDecoration(labelText: 'Categoria del computo', isDense: true))),
        ]),
        _sezione('1. Quali elementi'),
        if (_filtri.length > 1) Tendina<String>('Un elemento si prende se', _modo, const {'tutti': 'rispetta tutte le righe', 'uno': 'ne rispetta almeno una'}, (v) => setState(() => _modo = v!)),
        for (final (i, f) in _filtri.indexed)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              _conSuggerimenti(f.campo, 'Dato', _campiNoti, 270, key: ValueKey('filtro-campo-$i')),
              Tendina<String>('Confronto', f.op, _operatori, (v) => setState(() => f.op = v!), larghezza: 190),
              if (f.op != 'esiste' && f.op != 'manca') _conSuggerimenti(f.valore, 'Valore', () => _valoriNoti(f.campo.text.trim()), 260, key: ValueKey('filtro-valore-$i')),
              if (_filtri.length > 1) IconButton(tooltip: 'Togli la riga', icon: const Icon(Icons.delete_outline), onPressed: () => setState(() => _filtri.removeAt(i).chiudi())),
            ]),
          ),
        Align(alignment: Alignment.centerLeft, child: TextButton.icon(onPressed: () => setState(() => _filtri.add(_Filtro())), icon: const Icon(Icons.add), label: const Text('Aggiungi una condizione'))),
        _sezione('2. Quanto si misura'),
        Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Tendina<String>('Si misura', _tipo, const {'quantita': 'Una quantità scritta nel modello', 'conteggio': 'Il numero di elementi'}, (v) => setState(() => _tipo = v!)),
          if (_tipo == 'quantita') _conSuggerimenti(_campo, 'Quantità del modello', () => [..._quantita.keys], 270, key: const ValueKey('regola-campo')),
          if (_tipo == 'quantita' && q?['certa'] != true)
            Tendina<String?>('Che cos\'è', _grandezza ?? q?['grandezza'] as String?, grandezze, (v) => setState(() => _grandezza = v), larghezza: 220),
          CasellaNumero(_fattore, 'Fattore', aiuto: 'Vuoto: 1', larghezza: 130),
          Tendina<String>('Unità del fattore', _fattoreUm, _unitaFattore, (v) => setState(() => _fattoreUm = v!), larghezza: 190),
          CasellaNumero(_percento, 'Percentuale', aiuto: 'Vuota: 100', suffisso: '%', larghezza: 130),
          FilterChip(label: const Text('In detrazione'), selected: _detrazione, onSelected: (v) => setState(() => _detrazione = v)),
        ]),
        const SizedBox(height: 6),
        Text('AURA usa solo le quantità scritte nel modello e non le calcola dalla geometria: gli elementi che non le hanno si elencano a parte.', style: piccolo),
        const SizedBox(height: 12),
        Tendina<String>('Righe di misura', _raggruppa, raggruppa, (v) => setState(() => _raggruppa = v!)),
        _sezione('3. Con quale voce'),
        if (voce != null) Text(voce, maxLines: 4, overflow: TextOverflow.ellipsis),
        const SizedBox(height: 6),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton.icon(key: const ValueKey('regola-voce'), onPressed: _scegliVoce, icon: const Icon(Icons.search), label: Text(voce == null ? 'Scegli la voce' : 'Cambia voce')),
        ),
        Text('Con un\'altra edizione del prezzario AURA ritrova la voce dal codice.', style: piccolo),
      ]),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(key: const ValueKey('regola-salva'), onPressed: _lavoro ? null : _salva, child: const Text('Salva la regola')),
      ],
    );
  }
}
