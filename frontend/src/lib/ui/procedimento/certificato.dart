import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'procedimento_api.dart';

/// Procedimento → CRE e collaudo: quale certificato serve, entro quando, che cosa manca, e la redazione dell'atto.
class CertificatoProcedimento extends StatefulWidget {
  const CertificatoProcedimento({super.key, required this.contrattoId, required this.vaiA});

  final String contrattoId;
  final ValueChanged<String> vaiA;

  @override
  State<CertificatoProcedimento> createState() => _CertificatoProcedimentoState();
}

class _CertificatoProcedimentoState extends State<CertificatoProcedimento> {
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _occupato = false;
  final _importo = TextEditingController(), _sospensione = TextEditingController(), _proroga = TextEditingController();

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _importo.dispose();
    _sospensione.dispose();
    _proroga.dispose();
    super.dispose();
  }

  void _mostra(Map<String, dynamic> d) => setState(() {
        _d = d;
        _errore = null;
        final dati = d['dati'] as Map;
        final finale = d['importo_finale'];
        _importo.text = finale is num ? finale.toStringAsFixed(2).replaceAll('.', ',') : '';
        _sospensione.text = '${dati['giorni_sospensione'] ?? ''}';
        _proroga.text = '${dati['giorni_proroga'] ?? ''}';
      });

  Future<void> _carica() async {
    try {
      final d = await ProcedimentoApi(apiDi(context)).leggi(widget.contrattoId, 'certificato');
      if (mounted) _mostra(d);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _salva(Map<String, dynamic> dati) async {
    setState(() => _occupato = true);
    try {
      final d = await apiDi(context).put('${ProcedimentoApi.base}/${widget.contrattoId}/certificato', dati) as Map<String, dynamic>;
      if (mounted) _mostra(d);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _salvaNumeri() async {
    final importo = _importo.text.trim().isEmpty ? null : leggiImporto(_importo.text);
    if (_importo.text.trim().isNotEmpty && importo == null) return mostraMessaggio(context, 'Importo finale non valido: es. 95.000,00');
    await _salva({
      'importo_finale': importo?.toStringAsFixed(2),
      'giorni_sospensione': int.tryParse(_sospensione.text.trim()),
      'giorni_proroga': int.tryParse(_proroga.text.trim()),
    });
  }

  Future<void> _redigi(Map<String, dynamic> m) async {
    setState(() => _occupato = true);
    try {
      final b = await apiDi(context).post('/api/v1/bozze', {'modello_id': m['id'], 'contratto_id': widget.contrattoId, 'fase_id': m['fase_id']}) as Map;
      if (!mounted) return;
      await apriBozza(context, '${b['id']}');
      if (mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Widget _data(String nome, String campo, bool modificabile) {
    final valore = (_d!['dati'] as Map)[campo] as String?;
    final proposta = (_d!['proposte'] as Map)[campo] as Map?;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('$nome: ${valore == null ? 'manca' : formatData(valore)}'),
        if (modificabile)
          TextButton(
            onPressed: _occupato
                ? null
                : () async {
                    final d = await scegliData(context, DateTime.tryParse(valore ?? '${proposta?['data']}'));
                    if (d != null && mounted) await _salva({campo: d.toIso8601String().substring(0, 10)});
                  },
            child: Text(valore == null ? 'Scrivi' : 'Cambia'),
          ),
        if (modificabile && valore != null) TextButton(onPressed: _occupato ? null : () => _salva({campo: null}), child: const Text('Togli')),
      ]),
      if (proposta != null && proposta['data'] != valore)
        Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Trovata nei documenti: ${formatData(proposta['data'])} (${proposta['fonte']})${proposta['conflitto'] == true ? ', con altre date diverse' : ''}',
              style: Theme.of(context).textTheme.bodySmall),
          if (modificabile) TextButton(onPressed: _occupato ? null : () => _salva({campo: proposta['data']}), child: const Text('Usa questa')),
        ]),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Center(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
        Text('$_errore', textAlign: TextAlign.center),
        TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
      ]));
    }
    final d = _d;
    if (d == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final tema = Theme.of(context);
    final modificabile = d['modificabile'] == true && !soloConsultazione(context);
    final cert = d['certificato'] as Map<String, dynamic>?;
    final lavori = (d['contratto'] as Map)['lavori'] == true;
    final tempo = d['tempo'] as Map?;
    final modelli = (d['modelli'] as List).cast<Map<String, dynamic>>();
    final adatti = [for (final m in modelli) if (m['adatto'] == true) m];
    final bozze = (d['bozze'] as List).cast<Map<String, dynamic>>();
    return ListView(padding: const EdgeInsets.all(12), children: [
      Sezione(
        titolo: cert == null ? 'Certificato' : '${cert['nome']}',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (cert == null)
            const Text('Con i dati del contratto non si può dire quale certificato serve: controlla importo, natura e data dell\'affidamento.')
          else ...[
            Text('${cert['motivo']}'),
            Text('${cert['riferimento']}', style: tema.textTheme.bodySmall),
            const SizedBox(height: 4),
            Text('${cert['chi']}'),
            Text('Termine: ${cert['termine']}${cert['scadenza'] == null ? '' : ', cioè entro il ${formatData(cert['scadenza'])}'}'),
          ],
          if (d['scelta_ammessa'] == true && modificabile) ...[
            const SizedBox(height: 8),
            SegmentedButton<String>(
              segments: const [ButtonSegment(value: 'cre', label: Text('CRE')), ButtonSegment(value: 'collaudo', label: Text('Collaudo'))],
              selected: {cert?['tipo'] == 'collaudo' ? 'collaudo' : 'cre'},
              onSelectionChanged: _occupato ? null : (s) => _salva({'tipo_certificato': s.first}),
            ),
          ],
          if (d['esclusioni_richieste'] == true) ...[
            const SizedBox(height: 8),
            const Text('Fra 1 milione e la soglia europea il CRE è ammesso solo se nessuno di questi casi ricorre:'),
            for (final e in (d['esclusioni'] as List).cast<Map<String, dynamic>>())
              CheckboxListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: e['valore'] == true,
                title: Text('${e['testo']}'),
                onChanged: !modificabile || _occupato
                    ? null
                    : (v) => _salva({
                          'esclusioni': {
                            for (final x in (d['esclusioni'] as List).cast<Map<String, dynamic>>())
                              '${x['chiave']}': x['chiave'] == e['chiave'] ? v! : x['valore'] == true,
                          }
                        }),
              ),
          ],
        ]),
      ),
      Sezione(
        titolo: 'Dati per il certificato',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _data(lavori ? 'Consegna dei lavori' : 'Avvio dell\'esecuzione', 'data_consegna', modificabile),
          _data('Ultimazione', 'data_ultimazione', modificabile),
          _data('Certificato emesso', 'data_certificato', modificabile),
          const SizedBox(height: 8),
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
            SizedBox(
                width: 200,
                child: TextField(
                    controller: _importo, readOnly: !modificabile, decoration: const InputDecoration(labelText: 'Importo finale, IVA esclusa'))),
            SizedBox(
                width: 170,
                child: TextField(
                    controller: _sospensione,
                    readOnly: !modificabile,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Giorni di sospensione'))),
            SizedBox(
                width: 150,
                child: TextField(
                    controller: _proroga,
                    readOnly: !modificabile,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Giorni di proroga'))),
            if (modificabile) OutlinedButton(onPressed: _occupato ? null : _salvaNumeri, child: const Text('Salva')),
          ]),
          if (tempo != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                'Giorni impiegati: ${tempo['effettivi']} su ${tempo['concessi']}'
                '${tempo['ritardo'] == 0 ? ', nei tempi' : ', ritardo di ${tempo['ritardo']} giorni: valutare la penale'}',
                style: tempo['ritardo'] == 0 ? null : TextStyle(color: tema.colorScheme.error),
              ),
            ),
        ]),
      ),
      Sezione(
        titolo: 'Prima di firmare',
        child: Column(children: [
          for (final c in (d['controlli'] as List).cast<Map<String, dynamic>>())
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                c['esito'] == true ? Icons.check_circle : c['esito'] == false ? Icons.error_outline : Icons.help_outline,
                color: c['esito'] == true ? tema.colorScheme.primary : c['esito'] == false ? tema.colorScheme.error : tema.colorScheme.outline,
                semanticLabel: c['esito'] == true ? 'C\'è' : c['esito'] == false ? 'Manca' : 'Da guardare',
              ),
              title: Text('${c['nome']}'),
              subtitle: Text('${c['dove']}'),
              onTap: switch ('${c['dove']}') {
                final x when x.startsWith('Fase') => () => widget.vaiA('Fasi'),
                'Scheda Collegamenti' => () => widget.vaiA('Collegamenti'),
                'Riepilogo economico' => () => widget.vaiA('Riepilogo economico'),
                _ => null,
              },
            ),
        ]),
      ),
      Sezione(
        titolo: 'Redazione',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (adatti.isEmpty)
            const Text('Non c\'è un modello di certificato attivo per questa fase. L\'amministratore installa il pacchetto «Certificati» in '
                'Amministrazione → Pacchetti, oppure ne carica uno in Atti → Modelli e checklist.')
          else
            const Text('AURA apre una bozza già compilata con i dati del contratto e di questa pagina. Quello che manca lo chiede.'),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final m in adatti)
              AzioneModifica(
                child: FilledButton.icon(
                    onPressed: _occupato || d['modificabile'] != true ? null : () => _redigi(m),
                    icon: const Icon(Icons.edit_document),
                    label: Text('Redigi: ${m['titolo']}')),
              ),
          ]),
          for (final b in bozze)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.description_outlined),
              title: Text('${b['oggetto']}'),
              subtitle: Text('Fase ${b['fase']} · ${formatData(b['data'])}'),
              onTap: () => apriBozza(context, '${b['id']}'),
            ),
        ]),
      ),
    ]);
  }
}
