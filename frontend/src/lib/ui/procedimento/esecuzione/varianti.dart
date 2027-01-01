import 'package:flutter/material.dart';

import '../../../api/api_client.dart';
import '../../../stato/percorso.dart';
import '../../../util/scelta_file.dart';
import '../../comuni.dart';
import '../../permessi.dart';
import '../../scarica_tabella.dart';
import '../../trasparenza/browser.dart' show scaricaBytes;
import '../procedimento_api.dart';
import 'varianti_modulo.dart';

/// Rotte di api/src/routers/esecuzione_varianti.py.
const baseVarianti = '/api/v1/esecuzione/varianti';

String euroTesto(Object? v) => euro(numero(v));

/// Icona, testo e colore di un esito: il colore accompagna sempre il testo.
class EsitoVerifica extends StatelessWidget {
  const EsitoVerifica(this.esito, this.nome, {super.key});

  final Object? esito;
  final String nome;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    final (icona, colore) = switch (esito) {
      'rispettata' || 'uguali' => (Icons.check_circle_outline, c.primary),
      'superata' || 'diversi' => (Icons.error_outline, c.error),
      _ => (Icons.help_outline, c.tertiary),
    };
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(icona, size: 18, color: colore),
      const SizedBox(width: 4),
      Flexible(child: Text(nome, style: TextStyle(color: colore))),
    ]);
  }
}

/// Procedimento → Esecuzione → Varianti: il registro delle modifiche del contratto, con le verifiche e il confronto con la Contabilità.
class VariantiEsecuzione extends StatefulWidget {
  const VariantiEsecuzione({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<VariantiEsecuzione> createState() => _VariantiEsecuzioneState();
}

class _VariantiEsecuzioneState extends State<VariantiEsecuzione> {
  late Future<Map<String, dynamic>> _dati = _leggi();
  bool _occupato = false;

  ApiClient get _api => apiDi(context);
  String get _base => '$baseVarianti/${widget.contrattoId}';

  Future<Map<String, dynamic>> _leggi() async => await _api.get(_base) as Map<String, dynamic>;

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _modulo(Map<String, dynamic> registro, [Map<String, dynamic>? m]) async {
    final fatto = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => ModuloVariante(api: _api, base: _base, registro: registro, modificaId: m?['id'] as String?),
    );
    if (fatto == true && mounted) _ricarica();
  }

  Future<void> _esegui(Future<void> Function() cosa, {bool ricarica = true}) async {
    setState(() => _occupato = true);
    try {
      await cosa();
      if (mounted && ricarica) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _elimina(Map<String, dynamic> m) async {
    if (!await conferma(context, 'Elimina la modifica n. ${m['numero']}', '«${m['titolo']}» esce dal registro. I file, gli atti e i dati di Contabilità restano.')) return;
    if (mounted) await _esegui(() => _api.delete('$_base/modifiche/${m['id']}'));
  }

  Future<void> _carica(Map<String, dynamic> m) async {
    final f = await scegliFile(const ['pdf', 'p7m', 'docx', 'odt', 'xlsx', 'ods', 'doc', 'xls', 'dwg', 'dxf', 'jpg', 'png']);
    if (f == null || !mounted) return;
    await _esegui(() => _api.postMultipart('$_base/modifiche/${m['id']}/file', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name));
  }

  Future<void> _documento(Map<String, dynamic> m, String nome, String formato) => _esegui(() async {
        final byte = await _api.getBytes('$_base/modifiche/${m['id']}/documento/$nome', query: {'formato': formato});
        scaricaBytes(byte, '${nome == 'scheda' ? 'modifica' : 'raffronto'}_${m['numero']}.$formato');
      }, ricarica: false);

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final modifiche = (d['modifiche'] as List).cast<Map<String, dynamic>>();
          final modificabile = d['modificabile'] == true;
          return ListView(padding: const EdgeInsets.all(12), children: [
            Avvisi(d['avvisi'] as List),
            if ((d['avvisi'] as List).isNotEmpty) const SizedBox(height: 12),
            _Riepilogo(d, contrattoId: widget.contrattoId),
            Sezione(
              titolo: 'Modifiche del contratto',
              azioni: [
                ScaricaTabella.mappe(titolo: 'Modifiche del contratto', elenco: modifiche, colonne: {
                  'Numero': 'numero', 'Titolo': 'titolo', 'Tipo': 'tipo_nome', 'Riferimento': 'riferimento', 'Stato': 'stato_nome',
                  'In più': (Map r) => numero(r['in_piu']), 'In meno': (Map r) => numero(r['in_meno']), 'Valore': (Map r) => numero(r['netto']),
                  '% del contratto': (Map r) => numero(r['percentuale']), 'Giorni': 'giorni', 'Proposta il': 'data_proposta', 'Approvata il': 'data_approvazione',
                  'Sottoscritta il': 'data_sottoscrizione', 'Motivo': 'motivo', 'Note': 'note',
                }),
                if (modificabile)
                  AzioneModifica(child: FilledButton.icon(onPressed: _occupato ? null : () => _modulo(d), icon: const Icon(Icons.add), label: const Text('Nuova modifica'))),
              ],
              child: modifiche.isEmpty
                  ? Text(modificabile
                      ? 'Nessuna modifica registrata. Con «Nuova modifica» scrivi tipo, motivo e importi: AURA controlla i limiti del codice dei contratti.'
                      : 'Nessuna modifica registrata. Le registra il RUP del contratto.')
                  : Column(children: [
                      for (final m in modifiche)
                        _Modifica(
                          m,
                          key: ValueKey(m['id']),
                          modificabile: modificabile && !_occupato,
                          cambia: () => _modulo(d, m),
                          elimina: () => _elimina(m),
                          carica: () => _carica(m),
                          documento: (nome, formato) => _documento(m, nome, formato),
                          leggi: () async => await _api.get('$_base/modifiche/${m['id']}') as Map<String, dynamic>,
                          apriFile: (p) => apriFileContratto(context, widget.contrattoId, p),
                        ),
                    ]),
            ),
            Text('Le verifiche sono un aiuto calcolato sui dati inseriti: la valutazione è del RUP.', style: Theme.of(context).textTheme.bodySmall),
          ]);
        },
      );
}

class _Riepilogo extends StatelessWidget {
  const _Riepilogo(this.d, {required this.contrattoId});

  final Map<String, dynamic> d;
  final String contrattoId;

  @override
  Widget build(BuildContext context) {
    final r = d['riepilogo'] as Map, c = d['confronto'] as Map, t = d['termini'] as Map;
    final aMano = (d['a_mano'] as List).cast<Map<String, dynamic>>();
    final daRegistrare = t['da_registrare'] as int? ?? 0;
    Widget dato(String nome, String valore) => SizedBox(
          width: 190,
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(nome, style: Theme.of(context).textTheme.bodySmall),
            Text(valore, style: Theme.of(context).textTheme.titleSmall),
          ]),
        );
    return Sezione(
      titolo: 'Riepilogo',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 16, runSpacing: 12, children: [
          dato('Contratto iniziale', euroTesto(r['iniziale'])),
          dato('Modifiche approvate', '${euroTesto(r['approvate'])}${r['percentuale'] == null ? '' : ' (${'${r['percentuale']}'.replaceAll('.', ',')}%)'}'),
          dato('Contratto aggiornato', euroTesto(r['aggiornato'])),
          dato('In istruttoria', euroTesto(r['in_istruttoria'])),
          dato('Scadenza dei lavori', t['scadenza'] == null ? 'non nota' : formatData(t['scadenza'])),
          dato('Giorni delle modifiche', '${t['giorni_modifiche'] ?? 0}'),
        ]),
        const SizedBox(height: 12),
        EsitoVerifica(c['esito'], '${c['testo']}'),
        for (final v in aMano)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text('Nel Riepilogo c\'è una voce scritta a mano di ${euroTesto(v['importo'])}'
                '${v['modifica'] == null ? ': non è fra le modifiche di questo registro.' : ': è la modifica n. ${v['modifica']}, qui non si conta due volte.'}'),
          ),
        if (daRegistrare > 0) ...[
          const SizedBox(height: 12),
          Text('Le modifiche approvate danno $daRegistrare giorni in più che nei verbali non ci sono: il termine non cambia finché non registri il verbale di proroga.'
              '${t['scadenza_proposta'] == null ? '' : ' La scadenza diventerebbe il ${formatData(t['scadenza_proposta'])}.'}'),
          TextButton.icon(
            onPressed: () => PercorsoAura.istanza.vai(Arrivo('procedimento', const ['esecuzione', 'verbali-e-ordini'], int.tryParse(contrattoId))),
            icon: const Icon(Icons.edit_calendar_outlined),
            label: const Text('Vai a Verbali e ordini'),
          ),
        ],
      ]),
    );
  }
}

class _Modifica extends StatefulWidget {
  const _Modifica(this.m,
      {super.key, required this.modificabile, required this.cambia, required this.elimina, required this.carica, required this.documento, required this.leggi, required this.apriFile});

  final Map<String, dynamic> m;
  final bool modificabile;
  final VoidCallback cambia, elimina, carica;
  final void Function(String nome, String formato) documento;
  final Future<Map<String, dynamic>> Function() leggi;
  final ValueChanged<String> apriFile;

  @override
  State<_Modifica> createState() => _ModificaState();
}

class _ModificaState extends State<_Modifica> {
  Future<Map<String, dynamic>>? _intera;

  Map<String, dynamic> get m => widget.m;

  @override
  void didUpdateWidget(_Modifica vecchio) {
    super.didUpdateWidget(vecchio);
    if (_intera != null && vecchio.m['versione'] != m['versione']) _intera = widget.leggi();
  }

  Widget _voce(String nome, Object? valore) => valore == null || '$valore'.isEmpty ? const SizedBox.shrink() : Text('$nome: $valore');

  Widget _documento(String nome, String testo) => PopupMenuButton<String>(
        tooltip: 'Scarica: $testo',
        onSelected: (f) => widget.documento(nome, f),
        itemBuilder: (_) => const [
          PopupMenuItem(value: 'pdf', child: Text('PDF')),
          PopupMenuItem(value: 'xlsx', child: Text('Excel (.xlsx)')),
          PopupMenuItem(value: 'ods', child: Text('LibreOffice / OpenOffice (.ods)')),
        ],
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Row(mainAxisSize: MainAxisSize.min, children: [const Icon(Icons.download_outlined, size: 20), const SizedBox(width: 6), Flexible(child: Text(testo))]),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final verifiche = (m['verifiche'] as List).cast<Map<String, dynamic>>();
    final quadro = m['importo_quadro'] as Map?;
    final prezzi = (m['nuovi_prezzi'] as List? ?? const []);
    final riepilogo = switch (m['esito']) { 'rispettata' => 'Verifiche a posto', 'superata' => 'Un limite è superato', _ => 'Qualcosa da verificare' };
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      childrenPadding: const EdgeInsets.only(bottom: 12),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      onExpansionChanged: (a) {
        if (!a || _intera != null) return;
        setState(() {
          _intera = widget.leggi();
        });
      },
      title: Text('n. ${m['numero']} – ${m['titolo']}'),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${m['stato_nome']} · ${m['tipo_nome']}'),
        Text('${m['netto'] == null ? 'Importi non scritti' : euroTesto(m['netto'])}'
            '${m['percentuale'] == null ? '' : ' (${'${m['percentuale']}'.replaceAll('.', ',')}%)'}${m['giorni'] == null ? '' : ' · ${m['giorni']} giorni'}'),
        if (m['stato'] != 'respinta') EsitoVerifica(m['esito'], riepilogo),
      ]),
      children: [
        _voce('Riferimento', m['riferimento']),
        _voce('Motivo', m['motivo']),
        if (m['in_piu'] != null) _voce('In più', euroTesto(m['in_piu'])),
        if (m['in_meno'] != null) _voce('In meno', euroTesto(m['in_meno'])),
        for (final (nome, campo) in const [
          ('Proposta il', 'data_proposta'), ('Approvata il', 'data_approvazione'), ('Sottoscritta il', 'data_sottoscrizione'), ('Avviso pubblicato il', 'data_pubblicazione'),
          ('Comunicata ad ANAC il', 'data_anac'), ('Documenti ad ANAC il', 'data_anac_documenti'),
        ])
          if (m[campo] != null) _voce(nome, formatData(m[campo])),
        if (prezzi.isNotEmpty) _voce('Nuovi prezzi', [for (final p in prezzi) (p as Map)['codice']].join(', ')),
        if (quadro != null)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: EsitoVerifica(quadro['uguali'] == true ? 'uguali' : 'diversi',
                quadro['uguali'] == true ? 'L\'importo coincide con il quadro economico collegato' : 'Nel quadro economico collegato la differenza è ${euroTesto(quadro['nel_quadro'])}, qui ${euroTesto(quadro['modifica'])}'),
          ),
        _voce('Note', m['note']),
        const SizedBox(height: 8),
        Text('Verifiche', style: tema.textTheme.titleSmall),
        for (final v in verifiche)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              EsitoVerifica(v['esito'], '${v['titolo']}: ${'${v['esito_nome']}'.toLowerCase()}'),
              Text('${v['spiegazione']}'),
              if ('${v['riferimento']}'.isNotEmpty) Text('${v['riferimento']}', style: tema.textTheme.bodySmall),
            ]),
          ),
        const SizedBox(height: 8),
        Text('Atti e documenti', style: tema.textTheme.titleSmall),
        if (_intera != null)
          FutureBuilder<Map<String, dynamic>>(
            future: _intera,
            builder: (context, s) {
              if (s.hasError) return Text('${s.error}', style: TextStyle(color: tema.colorScheme.error));
              final atti = (s.data?['atti'] as List?)?.cast<Map<String, dynamic>>();
              if (atti == null) return const LinearProgressIndicator();
              if (atti.isEmpty) return const Text('Nessun documento collegato: carica la perizia e l\'atto di approvazione, o collegali da «Cambia».');
              return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                for (final a in atti)
                  TextButton.icon(
                    onPressed: a['apribile'] != true ? null : () => a['tipo'] == 'atto' ? apriBozza(context, '${a['id']}') : widget.apriFile('${a['percorso']}'),
                    icon: Icon(a['tipo'] == 'atto' ? Icons.description_outlined : Icons.insert_drive_file_outlined),
                    label: Text('${a['nome']}${a['presente'] == true ? '' : ' (non trovato)'}'),
                  ),
              ]);
            },
          ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          if (widget.modificabile) ...[
            AzioneModifica(child: OutlinedButton.icon(onPressed: widget.cambia, icon: const Icon(Icons.edit_outlined), label: const Text('Cambia'))),
            AzioneModifica(child: OutlinedButton.icon(onPressed: widget.carica, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica un file'))),
          ],
          AzioneModifica(child: _documento('scheda', 'Scheda della modifica')),
          if (m['prima_id'] != null && m['dopo_id'] != null) AzioneModifica(child: _documento('raffronto', 'Quadro di raffronto')),
          if (widget.modificabile) AzioneModifica(child: TextButton.icon(onPressed: widget.elimina, icon: const Icon(Icons.delete_outline), label: const Text('Elimina'))),
        ]),
      ],
    );
  }
}
