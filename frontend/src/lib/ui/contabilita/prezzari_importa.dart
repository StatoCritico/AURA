import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import 'comune.dart';
import 'prezzari_comune.dart';

/// Nome, tipo, validità e fonte di un prezzario: usati dall'importazione e dalla finestra dei dati.
class ModuloDati {
  ModuloDati([Dati d = const {}])
      : tipo = '${d['tipo'] ?? 'regionale'}',
        nome = TextEditingController(text: '${d['nome'] ?? ''}'),
        territorio = TextEditingController(text: '${d['territorio'] ?? ''}'),
        anno = TextEditingController(text: '${d['anno'] ?? ''}'),
        fonte = TextEditingController(text: '${d['fonte'] ?? ''}'),
        note = TextEditingController(text: '${d['note'] ?? ''}'),
        dal = d['valido_dal'] as String?,
        al = d['valido_al'] as String?;

  String tipo;
  final TextEditingController nome, territorio, anno, fonte, note;
  String? dal, al;

  List<TextEditingController> get controllori => [nome, territorio, anno, fonte, note];
  bool get delContratto => tipo == 'contratto' || tipo == 'nuovi_prezzi';

  Dati json(int? contratto) => {
        'nome': nome.text.trim(), 'tipo': tipo, 'territorio': vuoto(territorio.text), 'anno': int.tryParse(anno.text.trim()), 'fonte': vuoto(fonte.text),
        'note': vuoto(note.text), 'valido_dal': dal, 'valido_al': al, 'contratto_id': delContratto ? contratto : null, //
      };

  /// Che cosa manca, da dire prima di salvare.
  String? manca(int? contratto) => nome.text.trim().isEmpty
      ? 'Scrivi il nome'
      : anno.text.trim().isNotEmpty && int.tryParse(anno.text.trim()) == null
          ? 'L\'anno è un numero di quattro cifre'
          : delContratto && contratto == null
              ? 'Scegli il contratto'
              : null;
}

class CampiDati extends StatelessWidget {
  const CampiDati({super.key, required this.modulo, required this.stato, required this.contratto, required this.cambia});

  final ModuloDati modulo;
  final StatoPrezzari stato;
  final ContrattoScelto contratto;
  final VoidCallback cambia;

  Widget _data(BuildContext context, String etichetta, String? valore, void Function(String?) imposta) => InputChip(
        avatar: const Icon(Icons.event_outlined, size: 18),
        label: Text('$etichetta ${valore == null ? '–' : giorno(valore)}'),
        onPressed: () async {
          final d = await scegliData(context, daIso(valore));
          if (d != null) {
            imposta(isoData(d));
            cambia();
          }
        },
        onDeleted: valore == null
            ? null
            : () {
                imposta(null);
                cambia();
              },
      );

  @override
  Widget build(BuildContext context) => Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Casella(modulo.nome, 'Nome', larghezza: 520, cambia: (_) => cambia()),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 260),
          child: DropdownButtonFormField<String>(
            initialValue: modulo.tipo,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Tipo', isDense: true, border: OutlineInputBorder()),
            items: [for (final t in stato.tipi.entries) DropdownMenuItem(value: t.key, child: Text(t.value, overflow: TextOverflow.ellipsis))],
            onChanged: (v) {
              modulo.tipo = v ?? modulo.tipo;
              cambia();
            },
          ),
        ),
        Casella(modulo.anno, 'Anno', larghezza: 110, cambia: (_) => cambia()),
        Casella(modulo.territorio, 'Regione o ente', larghezza: 240),
        if (modulo.delContratto) ChangeNotifierProvider.value(value: contratto, child: const SceltaContratto()),
        Casella(modulo.fonte, 'Fonte', larghezza: 520, suggerimento: 'Atto di approvazione o indirizzo della pagina'),
        _data(context, 'Valido dal', modulo.dal, (v) => modulo.dal = v),
        _data(context, 'fino al', modulo.al, (v) => modulo.al = v),
        if (modulo.tipo == 'regionale' && modulo.al == null)
          Text('Senza una data di fine vale il 31 dicembre dell\'anno, con l\'uso transitorio fino al 30 giugno successivo.', style: Theme.of(context).textTheme.bodySmall),
        Casella(modulo.note, 'Note', larghezza: 520, righe: 3),
      ]);
}

/// Dati di un prezzario già presente, o un elenco nuovo e vuoto ([prezzario] senza id).
class FinestraDati extends StatefulWidget {
  const FinestraDati({super.key, required this.stato, required this.prezzario, required this.contratto});

  final StatoPrezzari stato;
  final Dati prezzario;
  final ContrattoScelto contratto;

  @override
  State<FinestraDati> createState() => _FinestraDatiState();
}

class _FinestraDatiState extends State<FinestraDati> {
  late final ModuloDati _m = ModuloDati(widget.prezzario);
  late int? _contratto = widget.prezzario['contratto_id'] as int?;
  String? _errore;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    widget.contratto.addListener(_scelto);
    _contratto ??= widget.contratto.id;
  }

  @override
  void dispose() {
    widget.contratto.removeListener(_scelto);
    super.dispose();
  }

  void _scelto() => setState(() => _contratto = widget.contratto.id ?? widget.prezzario['contratto_id'] as int?);

  Future<void> _salva() async {
    final manca = _m.manca(_contratto);
    if (manca != null) return setState(() => _errore = manca);
    final id = widget.prezzario['id'];
    final dati = _m.json(_contratto);
    if (await salvaDallaFinestra(context, () => id == null ? widget.stato.api.post(basePrezzari, dati) : widget.stato.api.put('$basePrezzari/$id', dati),
            (e, l) => setState(() {
              _errore = e;
              _lavoro = l;
            })) &&
        mounted) {
      Navigator.pop(context, true);
    }
  }

  @override
  Widget build(BuildContext context) => LiberaAllaFine(
        _m.controllori,
        child: FinestraLarga(
          titolo: widget.prezzario['id'] == null ? 'Nuovo elenco' : 'Dati del prezzario',
          larghezza: 700,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(key: const ValueKey('salva-dati'), onPressed: _lavoro ? null : _salva, child: const Text('Salva')),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const SizedBox(height: 6),
            CampiDati(modulo: _m, stato: widget.stato, contratto: widget.contratto, cambia: () => setState(() => _errore = null)),
            if (_m.delContratto && widget.contratto.id == null && widget.prezzario['contratto'] != null) Text('Contratto attuale: ${widget.prezzario['contratto']}'),
            if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
      );
}

/// Importazione: anteprima, abbinamento delle colonne, che cosa fare delle voci, conferma. Il file resta nel browser.
class ImportaPrezzario extends StatefulWidget {
  const ImportaPrezzario({super.key, required this.stato, required this.file, this.destinazione, required this.contratto});

  final StatoPrezzari stato;
  final FileScelto file;
  final Dati? destinazione;
  final ContrattoScelto contratto;

  @override
  State<ImportaPrezzario> createState() => _ImportaPrezzarioState();
}

class _ImportaPrezzarioState extends State<ImportaPrezzario> {
  Dati? _esito;
  String? _errore;
  bool _lavoro = false, _tuttiProblemi = false, _controllato = false;
  Map<String, String?>? _mappa;
  Set<String>? _fogli;
  String _scala = 'auto', _doppi = 'prima';
  late String _modo = widget.destinazione == null ? 'nuovo' : 'aggiorna';
  late String? _in = widget.destinazione?['id'] as String?;
  final _m = ModuloDati();

  @override
  void initState() {
    super.initState();
    widget.contratto.addListener(_ridisegna);
    _invia(false);
  }

  @override
  void dispose() {
    widget.contratto.removeListener(_ridisegna);
    super.dispose();
  }

  void _ridisegna() => setState(() {});

  Future<void> _invia(bool conferma) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.stato.api.postMultipart(
        '$basePrezzari/importa',
        campi: {
          if (conferma) 'conferma': '1',
          'opzioni': opzioniJson({
            'modo': _modo == 'nuovo' || _in == null ? 'nuovo' : _modo, 'prezzario_id': _modo == 'nuovo' ? null : _in, 'mappa': _mappa, 'fogli': _fogli?.toList(),
            'scala': _scala, 'doppi': _doppi, 'controllato': _controllato, if (conferma && _modo == 'nuovo') 'dati': _m.json(widget.contratto.id), //
          }),
        },
        campoFile: 'file',
        bytes: widget.file.bytes,
        nomeFile: widget.file.name,
      ) as Dati;
      if (!mounted) return;
      final proposta = r['proposta'] as Dati;
      if (_m.nome.text.isEmpty) _m.nome.text = '${proposta['nome'] ?? ''}';
      if (_m.anno.text.isEmpty) _m.anno.text = '${proposta['anno'] ?? ''}';
      setState(() {
        _esito = r;
        _controllato = false;
        _lavoro = false;
      });
      if (r['applicata'] == true) {
        final f = r['fatto'] as Dati;
        mostraMessaggio(context, 'Importate: ${f['nuove']} voci nuove, ${f['modificate']} modificate, ${f['uguali']} uguali');
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _lavoro = false;
        });
      }
    }
  }

  void _importa() {
    final manca = _modo == 'nuovo' ? _m.manca(widget.contratto.id) : (_in == null ? 'Scegli il prezzario da aggiornare' : null);
    if (manca != null) return setState(() => _errore = manca);
    _invia(true);
  }

  Widget _colonne(List<Dati> colonne) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Che cosa contiene ogni colonna', style: Theme.of(context).textTheme.titleSmall),
        const SizedBox(height: 8),
        Wrap(spacing: 12, runSpacing: 12, children: [
          for (final c in colonne)
            SizedBox(
              width: 230,
              child: DropdownButtonFormField<String?>(
                key: ValueKey('colonna-${c['titolo']}-${c['campo']}'),
                initialValue: c['campo'] as String?,
                isExpanded: true,
                decoration: InputDecoration(
                    labelText: '${c['titolo']}',
                    helperText: (c['esempi'] as List).join(' | '),
                    helperMaxLines: 2,
                    isDense: true,
                    border: const OutlineInputBorder()),
                items: [
                  const DropdownMenuItem(child: Text('Non importare')),
                  for (final k in widget.stato.campi.entries) DropdownMenuItem(value: k.key, child: Text(k.value, overflow: TextOverflow.ellipsis)),
                ],
                onChanged: _lavoro
                    ? null
                    : (v) {
                        _mappa = {for (final x in colonne) '${x['titolo']}': x['campo'] as String?, '${c['titolo']}': v};
                        for (final x in colonne) {
                          if (x == c) x['campo'] = v;
                        }
                        _invia(false);
                      },
              ),
            ),
        ]),
      ]);

  static const _nomiProblemi = {
    'doppio': 'codici ripetuti', 'senza_prezzo': 'voci senza prezzo', 'prezzo_zero': 'prezzi a zero', 'prezzo_negativo': 'prezzi negativi',
    'incidenza': 'percentuali fuori scala', 'numero': 'numeri non leggibili', 'senza_codice': 'righe senza codice', 'scartata': 'voci scartate',
    'senza_descrizione': 'voci senza descrizione', 'verifica': 'voci da verificare', //
  };

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    final testi = Theme.of(context).textTheme;
    final colonne = ((e?['colonne'] as List?) ?? const []).cast<Dati>();
    final fogli = ((e?['fogli'] as List?) ?? const []).cast<Dati>();
    final problemi = ((e?['problemi'] as List?) ?? const []).cast<Dati>();
    final conteggi = (e?['conteggi'] as Dati?) ?? const {};
    final diff = e?['differenze'] as Dati?;
    final voci = (e?['voci'] as int?) ?? 0;
    return LiberaAllaFine(
      _m.controllori,
      child: FinestraLarga(
        titolo: 'Importa «${widget.file.name}»',
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
              key: const ValueKey('conferma-prezzario'),
              onPressed: _lavoro || voci == 0 || (e?['incerto'] == true && !_controllato) ? null : _importa,
              child: Text(voci == 0 ? 'Importa' : 'Importa ${euro(voci, decimali: 0)} voci')),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (_lavoro) const LinearProgressIndicator(),
          if (_errore != null)
            Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
          if (e != null) ...[
            Text('${e['formato']}: ${euro(voci, decimali: 0)} voci lette', style: testi.titleMedium),
            for (final a in (e['avvisi'] as List)) _riga(Icons.info_outline, '$a'),
            if (e['incerto'] == true)
              CheckboxListTile(
                key: const ValueKey('controllato'),
                value: _controllato,
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                title: const Text('Lettura incerta: ho confrontato alcuni prezzi con il prezzario pubblicato'),
                onChanged: (v) => setState(() => _controllato = v ?? false),
              ),
            if (conteggi.isNotEmpty) _riga(Icons.warning_amber_outlined, [for (final c in conteggi.entries) '${_nomiProblemi[c.key] ?? c.key}: ${c.value}'].join(', ')),
            for (final p in problemi.take(_tuttiProblemi ? 200 : 5))
              Padding(
                padding: const EdgeInsets.only(left: 26, bottom: 2),
                child: Text('${p['origine']}${p['codice'] == '' ? '' : ' · ${p['codice']}'}: ${p['messaggio']}', style: testi.bodySmall),
              ),
            if (problemi.length > 5)
              TextButton(
                  onPressed: () => setState(() => _tuttiProblemi = !_tuttiProblemi),
                  child: Text(_tuttiProblemi ? 'Mostra meno' : 'Mostra i problemi (${problemi.length == 200 ? 'primi 200' : problemi.length})')),
            const Divider(height: 24),
            if (fogli.length > 1) ...[
              Text('Fogli da leggere', style: testi.titleSmall),
              Wrap(spacing: 8, children: [
                for (final f in fogli)
                  FilterChip(
                    label: Text('${f['nome']} (${f['righe']})'),
                    selected: f['scelto'] == true,
                    onSelected: _lavoro
                        ? null
                        : (si) {
                            final scelti = {for (final x in fogli) if (x['scelto'] == true) '${x['nome']}'};
                            si ? scelti.add('${f['nome']}') : scelti.remove('${f['nome']}');
                            if (scelti.isEmpty) return;
                            _fogli = scelti;
                            _invia(false);
                          },
                  ),
              ]),
              const SizedBox(height: 12),
            ],
            if (colonne.isNotEmpty) ...[
              _colonne(colonne),
              const SizedBox(height: 12),
              Wrap(spacing: 12, runSpacing: 12, children: [
                _scelta('Incidenze scritte come', _scala, const {'auto': 'Riconosci da solo', 'percento': 'Percentuali (35)', 'frazione': 'Frazioni (0,35)'}, (v) => _scala = v),
              ]),
              const SizedBox(height: 12),
            ],
            if ((conteggi['doppio'] ?? 0) != 0) ...[
              _scelta('Se un codice è ripetuto', _doppi, const {'prima': 'Tieni la prima voce', 'ultima': 'Tieni l\'ultima voce'}, (v) => _doppi = v),
              const SizedBox(height: 12),
            ],
            if ((e['esempio'] as List).isNotEmpty) _esempio((e['esempio'] as List).cast<Dati>()),
            const Divider(height: 24),
            Text('Dove metterle', style: testi.titleSmall),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 'nuovo', label: Text('Crea nuovo')),
                ButtonSegment(value: 'aggiorna', label: Text('Aggiorna')),
                ButtonSegment(value: 'sostituisci', label: Text('Sostituisci')),
              ],
              selected: {_modo},
              onSelectionChanged: _lavoro
                  ? null
                  : (s) {
                      setState(() => _modo = s.first);
                      if (_modo != 'nuovo' && _in != null) _invia(false);
                    },
            ),
            const SizedBox(height: 6),
            Text(
                switch (_modo) {
                  'nuovo' => 'Una nuova edizione si aggiunge alle altre, che restano per i computi già fatti.',
                  'aggiorna' => 'Le voci con lo stesso codice prendono i dati del file, le nuove si aggiungono, le altre restano.',
                  _ => 'L\'elenco diventa quello del file: le voci che non ci sono spariscono.',
                },
                style: testi.bodySmall),
            const SizedBox(height: 12),
            if (_modo == 'nuovo')
              CampiDati(modulo: _m, stato: widget.stato, contratto: widget.contratto, cambia: () => setState(() => _errore = null))
            else ...[
              SceltaPrezzario(
                  stato: widget.stato,
                  valore: _in,
                  etichetta: 'Prezzario da ${_modo == 'aggiorna' ? 'aggiornare' : 'sostituire'}',
                  cambia: (v) {
                    _in = v;
                    _invia(false);
                  }),
              if (diff != null)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text('${diff['nuove']} voci nuove, ${diff['modificate']} modificate (${diff['prezzo_cambiato']} con prezzo diverso), ${diff['uguali']} uguali, '
                      '${diff['assenti']} ${_modo == 'sostituisci' ? 'da togliere' : 'non presenti nel file, che restano'}'),
                ),
            ],
          ],
        ]),
      ),
    );
  }

  Widget _riga(IconData i, String t) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Icon(i, size: 18), const SizedBox(width: 8), Expanded(child: Text(t))]),
      );

  Widget _scelta(String etichetta, String valore, Map<String, String> voci, void Function(String) imposta) => SizedBox(
        width: 260,
        child: DropdownButtonFormField<String>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
          items: [for (final v in voci.entries) DropdownMenuItem(value: v.key, child: Text(v.value))],
          onChanged: _lavoro
              ? null
              : (v) {
                  imposta(v!);
                  _invia(false);
                },
        ),
      );

  Widget _esempio(List<Dati> voci) => ExpansionTile(
        tilePadding: EdgeInsets.zero,
        initiallyExpanded: true,
        title: Text('Prime voci', style: Theme.of(context).textTheme.titleSmall),
        children: [
          for (final v in voci.take(6))
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: Text('${v['codice']} · ${prezzo(v['prezzo'])} €/${v['um'] ?? '–'}${v['manodopera'] == null ? '' : ' · manodopera ${numero(v['manodopera'])}%'}'),
              subtitle: Text([if (v['capitolo'] != null) '${v['capitolo']}', '${v['descrizione']}'].join('\n'), maxLines: 4, overflow: TextOverflow.ellipsis),
            ),
        ],
      );
}
