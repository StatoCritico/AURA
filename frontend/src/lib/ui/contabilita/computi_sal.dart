import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comune.dart';
import 'lavori_comune.dart';

const _modi = {
  'voci': 'Fino alla voce n. (come in PriMus)',
  'tutto': 'Tutto il file (un file per ogni SAL)',
  'differenza': 'Differenza da un altro file',
  'data': 'Voci fino a una data',
};
const _trattamenti = {'ribasso': 'Si ribassa', 'sicurezza': 'Sicurezza', 'altri': 'Non si ribassa'};

/// Nuovo SAL, o modifica di uno registrato: file e voci comprese, che cosa si ribassa, IVA e riscontro con la stampa di PriMus.
class FinestraSal extends StatefulWidget {
  const FinestraSal({super.key, required this.api, required this.contratto, this.ordine, required this.lavori, this.sal});

  final ApiClient api;
  final int contratto;
  final String? ordine;

  /// Risposta di GET /lavori: file, SAL e dati proposti dal contratto.
  final Map<String, dynamic> lavori;
  final Map<String, dynamic>? sal;

  @override
  State<FinestraSal> createState() => _FinestraSalState();
}

class _FinestraSalState extends State<FinestraSal> {
  late final Map<String, dynamic> _c = ((widget.sal?['criterio'] as Map?) ?? _ultimo?['criterio'] as Map?)?.cast<String, dynamic>() ?? {};
  late final Map<String, dynamic>? _ultimo = elencoDi(widget.lavori['sal']).lastOrNull;
  late final List<Map<String, dynamic>> _file = elencoDi(widget.lavori['file']);

  late final _numero = TextEditingController(text: '${widget.sal?['numero'] ?? ((_ultimo?['numero'] ?? 0) as int) + 1}');
  late final _finoVoce = TextEditingController(text: widget.sal == null ? '' : '${_c['fino_voce'] ?? ''}');
  late final _ribasso = TextEditingController(text: perCasella(widget.sal?['ribasso'] ?? _ultimo?['ribasso'] ?? widget.lavori['ribasso_proposto']));
  late final _aliquota = TextEditingController(text: perCasella(_c['aliquota'] ?? widget.lavori['iva_percentuale']));
  late final _stampa = TextEditingController(text: widget.sal == null ? '' : perCasella(_c['totale_stampa']));
  late final _lordo = TextEditingController(text: _aMano ? perCasella(widget.sal?['lavori_lordo']) : '');
  late final _sicurezza = TextEditingController(text: _aMano ? perCasella(widget.sal?['sicurezza']) : '');
  late final _altri = TextEditingController(text: _aMano ? perCasella(widget.sal?['altri_non_ribassabili']) : '');
  late final _note = TextEditingController(text: '${widget.sal?['note'] ?? ''}');
  final Map<String, TextEditingController> _ivaCategoria = {};

  late bool _aMano = widget.sal != null && widget.sal!['file_id'] == null;
  late String? _fileId = widget.sal?['file_id'] as String? ??
      (_file.where((f) => f['tipo'] == 'contabilita').firstOrNull ?? _file.firstOrNull)?['id'] as String?;
  late String _modo = '${_c['modo'] ?? 'voci'}';
  late String? _altroFile = _c['altro_file_id'] as String?;
  late DateTime? _data = daIso(widget.sal?['data'] as String?);
  late DateTime? _finoData = widget.sal == null ? null : daIso(_c['fino_data'] as String?);
  late bool? _ribassati = _c['prezzi_ribassati'] as bool?;
  late bool _flag = (_c['sicurezza'] as Map?)?['flag'] == true;
  late bool _incidenza = _c['incidenza_sicurezza'] == true, _manodopera = _c['manodopera_esclusa'] == true;
  late final Map<String, String> _trattamento = {
    for (final k in ['sicurezza', 'altri'])
      for (final n in ((_c[k] as Map?)?['categorie'] as List? ?? const [])) '$n': k,
  };

  Map<String, dynamic>? _riepilogo, _esito;
  List<Map<String, dynamic>> _progressivi = const [];
  String? _errore;
  bool _lavoro = false;

  bool get _bloccato => (widget.sal?['certificato'] as Map?)?['stato'] == 'emesso';

  @override
  void initState() {
    super.initState();
    if (_file.isEmpty) _aMano = true;
    for (final e in ((_c['aliquote'] as Map?) ?? const {}).entries) {
      _ivaCategoria['${e.key}'] = TextEditingController(text: perCasella(e.value));
    }
    _leggiFile();
  }

  @override
  void dispose() {
    for (final c in [_numero, _finoVoce, _ribasso, _aliquota, _stampa, _lordo, _sicurezza, _altri, _note, ..._ivaCategoria.values]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _leggiFile() async {
    final id = _fileId;
    if (_aMano || id == null) return;
    try {
      final r = await Future.wait([widget.api.get('$baseContabilita/file/$id'), widget.api.get('$baseContabilita/file/$id/progressivi')]);
      if (!mounted || id != _fileId) return;
      setState(() {
        _riepilogo = ((r[0] as Map)['riepilogo'] as Map).cast<String, dynamic>();
        _progressivi = elencoDi((r[1] as Map)['voci']);
      });
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  void _tocca([VoidCallback? f]) => setState(() {
        f?.call();
        _esito = null;
        _errore = null;
      });

  Map<String, dynamic> get _dati => {
        'contratto_id': widget.contratto,
        'ordine_id': widget.ordine,
        'numero': int.tryParse(_numero.text.trim()) ?? 0,
        'data': _data == null ? null : isoData(_data!),
        'ribasso': numeroONull(_ribasso),
        'note': _note.text.trim().isEmpty ? null : _note.text.trim(),
        if (_aMano) ...{
          'lavori_lordo': numeroONull(_lordo),
          'sicurezza': numeroONull(_sicurezza),
          'altri_non_ribassabili': numeroONull(_altri),
          'criterio': {'aliquota': numeroONull(_aliquota)},
        } else ...{
          'file_id': _fileId,
          'criterio': {
            'modo': _modo,
            'fino_voce': int.tryParse(_finoVoce.text.trim()),
            'fino_data': _finoData == null ? null : isoData(_finoData!),
            'altro_file_id': _altroFile,
            'prezzi_ribassati': _ribassati,
            'sicurezza': {
              'flag': _flag,
              'categorie': [for (final e in _trattamento.entries) if (e.value == 'sicurezza') e.key],
            },
            'altri': {
              'categorie': [for (final e in _trattamento.entries) if (e.value == 'altri') e.key],
            },
            'incidenza_sicurezza': _incidenza,
            'manodopera_esclusa': _manodopera,
            'aliquota': numeroONull(_aliquota),
            'aliquote': {for (final e in _ivaCategoria.entries) if (e.value.text.trim().isNotEmpty) e.key: numeroApi(e.value.text)},
            'totale_stampa': numeroONull(_stampa),
          },
        },
      };

  Future<void> _invia(bool salva) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    final id = widget.sal?['id'];
    try {
      if (salva) {
        id == null ? await widget.api.post('$baseContabilita/sal', _dati) : await widget.api.put('$baseContabilita/sal/$id', _dati);
        if (mounted) Navigator.pop(context, true);
        return;
      }
      final r = await widget.api.post('$baseContabilita/sal/calcola${id == null ? '' : '?sal_id=$id'}', _dati) as Map<String, dynamic>;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  void _voce(int n) {
    if (_progressivi.isEmpty) return;
    _tocca(() => _finoVoce.text = '${n.clamp(1, _progressivi.length)}');
  }

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: widget.sal == null ? 'Nuovo SAL' : 'SAL n. ${widget.sal!['numero']}',
        larghezza: 860,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (_bloccato)
            const Padding(
              padding: EdgeInsets.only(bottom: 12),
              child: Text('Su questo SAL c\'è un certificato emesso: per modificarlo annulla prima il certificato.', style: TextStyle(fontWeight: FontWeight.w600)),
            ),
          Wrap(spacing: 12, runSpacing: 12, children: [
            CasellaNumero(_numero, 'SAL n.', larghezza: 100, cambia: _tocca),
            CasellaData('Lavori a tutto il', _data, (d) => _tocca(() => _data = d)),
            Tendina<String>('Importi', _aMano ? '' : (_fileId ?? ''), {
              for (final f in _file) '${f['id']}': '${nomiTipoFile[f['tipo']]}: ${f['titolo'] ?? f['nome_file']}',
              '': 'Scritti a mano, senza file',
            }, (v) {
              _tocca(() {
                _aMano = v == null || v.isEmpty;
                if (!_aMano) _fileId = v;
                _riepilogo = null;
                _progressivi = const [];
              });
              _leggiFile();
            }, larghezza: 420),
          ]),
          if (_aMano) ..._importiAMano() else ..._dalFile(),
          const SizedBox(height: 16),
          TextField(controller: _note, decoration: const InputDecoration(labelText: 'Note', isDense: true), maxLines: 2),
          const SizedBox(height: 16),
          if (_lavoro) const LinearProgressIndicator(),
          if (_errore != null) Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
          if (_esito != null) _risultato(_esito!),
        ]),
        azioni: [
          OutlinedButton(onPressed: _lavoro ? null : () => _invia(false), child: const Text('Calcola')),
          if (!_bloccato) AzioneModifica(child: FilledButton(onPressed: _lavoro ? null : () => _invia(true), child: const Text('Salva il SAL'))),
        ],
      );

  Widget _titolo(String t) => Padding(padding: const EdgeInsets.only(top: 20, bottom: 8), child: Text(t, style: Theme.of(context).textTheme.titleMedium));

  List<Widget> _importiAMano() => [
        _titolo('Importi progressivi dall\'inizio dei lavori, IVA esclusa'),
        Wrap(spacing: 12, runSpacing: 12, children: [
          CasellaNumero(_lordo, 'Lavori, prima del ribasso', suffisso: '€', larghezza: 230, cambia: _tocca),
          CasellaNumero(_ribasso, 'Ribasso', suffisso: '%', larghezza: 130, cambia: _tocca),
          CasellaNumero(_sicurezza, 'Sicurezza', suffisso: '€', cambia: _tocca),
          CasellaNumero(_altri, 'Altri non ribassabili', suffisso: '€', larghezza: 200, cambia: _tocca),
          CasellaNumero(_aliquota, 'IVA', suffisso: '%', larghezza: 110, cambia: _tocca),
        ]),
      ];

  List<Widget> _dalFile() {
    final n = int.tryParse(_finoVoce.text.trim());
    final voce = n != null && n >= 1 && n <= _progressivi.length ? _progressivi[n - 1] : null;
    final segnata = num.tryParse('${_riepilogo?['sicurezza_segnata'] ?? 0}') ?? 0;
    final categorie = [for (final c in elencoDi(_riepilogo?['categorie'])) if ('${c['nome']}'.isNotEmpty) c];
    final piccolo = Theme.of(context).textTheme.bodySmall;
    return [
      _titolo('Voci comprese'),
      Tendina<String>('Il SAL comprende', _modo, _modi, (v) => _tocca(() => _modo = v ?? 'voci'), larghezza: 420),
      const SizedBox(height: 12),
      if (_modo == 'voci') ...[
        Row(children: [
          IconButton(icon: const Icon(Icons.remove), tooltip: 'Voce precedente', onPressed: () => _voce((n ?? 1) - 1)),
          CasellaNumero(_finoVoce, 'Ultima voce', larghezza: 120, cambia: _tocca),
          IconButton(icon: const Icon(Icons.add), tooltip: 'Voce seguente', onPressed: () => _voce((n ?? 0) + 1)),
          if (_progressivi.isNotEmpty) Text('di ${_progressivi.length}'),
        ]),
        if (_progressivi.length > 1)
          Slider(
            value: (n ?? 1).clamp(1, _progressivi.length).toDouble(),
            min: 1,
            max: _progressivi.length.toDouble(),
            divisions: _progressivi.length - 1,
            label: '${n ?? 1}',
            onChanged: (v) => _voce(v.round()),
          ),
        if (voce != null)
          Text('${voce['codice'] ?? '–'} – ${voce['descrizione'] ?? ''}${voce['data'] == null ? '' : ' (${giorno(voce['data'])})'}\n'
              'Lordo progressivo fino a questa voce: ${euro(voce['progressivo'])} €'),
      ],
      if (_modo == 'data') ...[
        CasellaData('Voci con data fino al', _finoData, (d) => _tocca(() => _finoData = d), larghezza: 240),
        Text('Da ricontrollare: le voci copiate in PriMus tengono spesso la data vecchia.', style: piccolo),
      ],
      if (_modo == 'differenza')
        Tendina<String?>('File da togliere', _altroFile, {
          for (final f in _file) if (f['id'] != _fileId) '${f['id']}': '${f['titolo'] ?? f['nome_file']}',
        }, (v) => _tocca(() => _altroFile = v), larghezza: 420),
      const SizedBox(height: 12),
      CasellaNumero(_stampa, 'Totale lordo stampato da PriMus', suffisso: '€', larghezza: 270, aiuto: 'Facoltativo: serve da riscontro', cambia: _tocca),
      _titolo('Ribasso'),
      const Text('I prezzi del file sono già ribassati?'),
      const SizedBox(height: 6),
      Align(
        alignment: Alignment.centerLeft,
        child: SegmentedButton<bool>(
          emptySelectionAllowed: true,
          segments: const [ButtonSegment(value: false, label: Text('No')), ButtonSegment(value: true, label: Text('Sì'))],
          selected: {?_ribassati},
          onSelectionChanged: (s) => _tocca(() => _ribassati = s.firstOrNull),
        ),
      ),
      if (_ribassati != true) ...[
        const SizedBox(height: 12),
        CasellaNumero(_ribasso, 'Ribasso', suffisso: '%', larghezza: 130, cambia: _tocca),
        if (widget.sal == null && _ultimo == null && widget.lavori['ribasso_proposto'] != null) Text('Proposto dal modulo dell\'affidamento.', style: piccolo),
      ],
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: _flag,
        onChanged: (v) => _tocca(() => _flag = v == true),
        title: Text('Le voci segnate nel file come sicurezza non si ribassano (${euro(segnata)} € in tutto il file)'),
        subtitle: const Text('Il segno non fa parte del formato pubblico: conferma che siano davvero gli oneri della sicurezza.'),
      ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: _incidenza,
        onChanged: (v) => _tocca(() => _incidenza = v == true),
        title: const Text('La quota per la sicurezza compresa nei prezzi non si ribassa'),
      ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: _manodopera,
        onChanged: (v) => _tocca(() => _manodopera = v == true),
        title: const Text('La manodopera non si ribassa'),
        subtitle: const Text('Come dice il contratto (art. 41, comma 14, D.Lgs. 36/2023): usa le incidenze del file.'),
      ),
      _titolo('IVA'),
      CasellaNumero(_aliquota, 'Aliquota', suffisso: '%', larghezza: 130, cambia: _tocca),
      if (categorie.isNotEmpty)
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          initiallyExpanded: _trattamento.isNotEmpty || _ivaCategoria.values.any((c) => c.text.isNotEmpty),
          title: const Text('Ribasso e IVA per categoria'),
          children: [
            for (final c in categorie)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  SizedBox(width: 300, child: Text('${c['nome']}\n${euro(c['importo'])} €')),
                  Tendina<String>('Trattamento', _trattamento['${c['nome']}'] ?? 'ribasso', _trattamenti,
                      (v) => _tocca(() => v == null || v == 'ribasso' ? _trattamento.remove('${c['nome']}') : _trattamento['${c['nome']}'] = v),
                      larghezza: 190),
                  CasellaNumero(_ivaCategoria.putIfAbsent('${c['nome']}', TextEditingController.new), 'IVA diversa', suffisso: '%', larghezza: 130, cambia: _tocca),
                ]),
              ),
          ],
        ),
    ];
  }

  Widget _risultato(Map<String, dynamic> r) => Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            RigheImporti([
              (nome: 'Lavori soggetti a ribasso', come: null, valore: euro(r['lavori_lordo']), forte: false),
              (nome: 'Lavori al netto del ribasso', come: 'ribasso ${euro(r['ribasso'], decimali: 3)}%', valore: euro(r['lavori_netto']), forte: false),
              (nome: 'Sicurezza', come: null, valore: euro(r['sicurezza']), forte: false),
              (nome: 'Altri importi non soggetti a ribasso', come: null, valore: euro(r['altri_non_ribassabili']), forte: false),
              (nome: 'Totale progressivo, IVA esclusa', come: null, valore: euro(r['totale']), forte: true),
              (
                nome: 'Maturato nel periodo',
                come: r['precedente'] == null ? 'primo SAL' : 'dopo il SAL n. ${(r['precedente'] as Map)['numero']} di ${euro((r['precedente'] as Map)['totale'])}',
                valore: euro(r['nel_periodo']),
                forte: false,
              ),
              for (final q in elencoDi(r['ripartizione']))
                (nome: '${q['voce']}', come: q['aliquota_iva'] == null ? 'aliquota IVA da indicare' : 'IVA ${euro(q['aliquota_iva'])}%', valore: euro(q['importo']), forte: false),
            ]),
            const SizedBox(height: 12),
            ElencoAvvisi(elencoDi(r['avvisi'])),
          ]),
        ),
      );
}
