import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'obblighi_page.dart' show apriSito, percorsoTrasparenzaSito;

/// Trasparenza → Contratti pubblicati (22/12/2026): confronto dei CIG dei contratti di AURA con gli elenchi del sito
/// letti dal worker. «Da verificare» non vuol dire inadempiente: il contratto si può escludere con un motivo.
class ContrattiPubblicatiPage extends StatefulWidget {
  const ContrattiPubblicatiPage({super.key});

  @override
  State<ContrattiPubblicatiPage> createState() => _ContrattiPubblicatiPageState();
}

class _ContrattiPubblicatiPageState extends State<ContrattiPubblicatiPage> {
  static const _viste = [
    ('da_verificare', 'Non trovati sul sito', 'Il CIG di AURA non è negli elenchi letti dal sito: da pubblicare, da correggere o da escludere.'),
    ('con_segnalazioni', 'Con segnalazioni', 'Pubblicati, ma con qualcosa da correggere.'),
    ('senza_cig', 'Senza CIG in AURA', 'Contratti di AURA senza un CIG: non si possono confrontare.'),
    ('pubblicati', 'A posto', 'Pubblicati e senza segnalazioni.'),
    ('esclusi', 'Esclusi', 'Contratti da non pubblicare, con il motivo.'),
    ('righe_da_controllare', 'Righe del sito da controllare',
        'Righe degli elenchi del sito, di tutti gli uffici dell\'ente, con CIG mancante, non valido o ripetuto, o senza link ANAC.'),
    ('sito', 'Cerca sul sito', 'Tutte le righe pubblicate, di tutti gli uffici dell\'ente.'),
  ];

  int _annoDal = 2024;
  String _vista = 'da_verificare';
  final _cerca = TextEditingController();
  late Future<Map<String, dynamic>> _dati = _leggi();
  Future<Map<String, dynamic>>? _sito;

  ApiClient get _api => context.read<ApiClient>();

  Future<Map<String, dynamic>> _leggi() async =>
      await _api.get('$percorsoTrasparenzaSito/contratti', query: {'anno_dal': '$_annoDal'}) as Map<String, dynamic>;

  Future<Map<String, dynamic>> _leggiSito() async =>
      await _api.get('$percorsoTrasparenzaSito/contratti/sito', query: {'q': _cerca.text.trim()}) as Map<String, dynamic>;

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<void> _escludi(Map<String, dynamic> r) async {
    final motivo = await showDialog<String>(context: context, builder: (_) => _FinestraMotivo(contratto: '${r['codice'] ?? r['oggetto']}'));
    if (motivo == null || !mounted) return;
    try {
      await _api.put('$percorsoTrasparenzaSito/contratti/${r['contratto_id']}/esclusione', {'motivo': motivo});
      if (mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _riammetti(Map<String, dynamic> r) async {
    try {
      await _api.delete('$percorsoTrasparenzaSito/contratti/${r['contratto_id']}/esclusione');
      if (mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final conteggi = d['conteggi'] as Map<String, dynamic>;
          final elenchi = [for (final e in d['elenchi'] as List) e as Map<String, dynamic>];
          final letti = elenchi.any((e) => (e['controllo'] as Map?)?['elementi'] != null);
          final vista = _viste.firstWhere((v) => v.$1 == _vista);
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                const Text('Contratti dal'),
                DropdownButton<int>(
                  key: const Key('anno-dal'),
                  value: _annoDal,
                  items: [for (var a = DateTime.now().year; a >= 2019; a--) DropdownMenuItem(value: a, child: Text('$a'))],
                  onChanged: (v) {
                    if (v == null) return;
                    _annoDal = v;
                    _ricarica();
                  },
                ),
                for (final (chiave, etichetta, _) in _viste)
                  ChoiceChip(
                    key: Key('vista-$chiave'),
                    label: Text(chiave == 'sito' ? etichetta : '$etichetta (${conteggi[chiave] ?? 0})'),
                    selected: _vista == chiave,
                    onSelected: (_) => setState(() {
                      _vista = chiave;
                      if (chiave == 'sito') _sito ??= _leggiSito();
                    }),
                  ),
                OutlinedButton.icon(onPressed: _ricarica, icon: const Icon(Icons.refresh), label: const Text('Aggiorna')),
                if (_vista == 'da_verificare')
                  // le colonne del portale di pubblicazione, una riga per CIG
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    const Text('Per il portale:'),
                    ScaricaTabella.server(
                      key: const Key('esporta'),
                      titolo: 'Contratti da pubblicare',
                      percorso: '$percorsoTrasparenzaSito/contratti/da-pubblicare.xlsx',
                      query: () => {'anno_dal': '$_annoDal'},
                    ),
                  ]),
                if (_vista == 'sito')
                  ScaricaTabella.server(
                    titolo: 'Righe pubblicate sul sito',
                    percorso: '$percorsoTrasparenzaSito/contratti/sito',
                    query: () => {'q': _cerca.text.trim()},
                  )
                else if ((d[_vista] as List).isNotEmpty)
                  _scarica(vista.$2, [for (final r in d[_vista] as List) r as Map<String, dynamic>]),
              ]),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Text([
                for (final e in elenchi)
                  '${e['titolo']}: ${switch (e) {
                    {'configurato': false} => 'manca l\'indirizzo',
                    {'controllato_il': null} => 'non ancora letto',
                    {'controllo': {'esito': 'errore', 'elementi': final int _}} => 'non letto, valgono i dati di prima',
                    {'controllo': {'esito': 'errore'}} => 'non letto',
                    _ => '${(e['controllo'] as Map?)?['elementi'] ?? 0} righe, lette il ${formatData(e['controllato_il'])}',
                  }}',
              ].join(' · '), style: Theme.of(context).textTheme.bodySmall),
            ),
            Padding(padding: const EdgeInsets.fromLTRB(12, 4, 12, 8), child: Text(vista.$3)),
            const Divider(height: 1),
            Expanded(
              // i contratti senza CIG non dipendono dalla lettura del sito
              child: !letti && _vista != 'senza_cig'
                  ? const Center(
                      child: Padding(
                        padding: EdgeInsets.all(24),
                        child: Text(
                          'Nessun elenco del sito è stato ancora letto.\nIn Trasparenza → Obblighi controlla gli indirizzi degli '
                          'elenchi dei contratti e il motivo scritto sotto «Pagina non letta», poi premi «Controlla ora il sito».',
                          textAlign: TextAlign.center,
                        ),
                      ),
                    )
                  : _vista == 'sito'
                      ? _ricercaSito()
                      : _elenco([for (final r in d[_vista] as List) r as Map<String, dynamic>]),
            ),
          ]);
        },
      );

  Widget _scarica(String titolo, List<Map<String, dynamic>> righe) => _vista == 'righe_da_controllare'
      ? ScaricaTabella(
          titolo: titolo,
          intestazioni: const ['CIG', 'Oggetto', 'Elenco', 'Data', 'Segnalazioni', 'Collegamento'],
          righe: () => [
            for (final r in righe)
              [r['cig'], r['oggetto'], r['elenco'], r['data'], (r['segnalazioni'] as List? ?? const []).join('; '),
                r['link_dettaglio'] ?? r['link_documento'] ?? r['link_bdncp']],
          ],
        )
      : ScaricaTabella(
          titolo: titolo,
          intestazioni: const ['Codice', 'Oggetto', 'CIG', 'Categoria', 'Operatore', 'Determina', 'RUP', 'Sul sito', 'Segnalazioni', 'Motivo'],
          righe: () => [
            for (final r in righe)
              [
                r['codice'], r['oggetto'], (r['cig'] as List).join(', '), r['categoria_nome'], r['operatore'], r['determina'], r['rup'],
                [for (final s in r['sito'] as List? ?? const []) '${s['elenco']}${s['data'] == null ? '' : ', ${formatData(s['data'])}'}'].join('; '),
                (r['segnalazioni'] as List? ?? const []).join('; '), r['motivo'],
              ],
          ],
        );

  Widget _elenco(List<Map<String, dynamic>> righe) => righe.isEmpty
      ? const Center(child: Text('Nessuna riga'))
      : ListView.separated(
          itemCount: righe.length,
          separatorBuilder: (_, _) => const Divider(height: 1),
          itemBuilder: (context, i) => _vista == 'righe_da_controllare' ? _rigaSito(righe[i]) : _rigaContratto(righe[i]),
        );

  Widget _ricercaSito() => Column(children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: TextField(
            key: const Key('cerca-sito'),
            controller: _cerca,
            decoration: const InputDecoration(
                labelText: 'CIG o parole dell\'oggetto', prefixIcon: Icon(Icons.search), border: OutlineInputBorder()),
            onSubmitted: (_) => setState(() {
              _sito = _leggiSito();
            }),
          ),
        ),
        Expanded(
          child: Caricamento<Map<String, dynamic>>(
            future: _sito!,
            riprova: () => setState(() {
              _sito = _leggiSito();
            }),
            builder: (context, r) {
              final righe = [for (final x in r['righe'] as List) x as Map<String, dynamic>];
              return Column(children: [
                Text('${r['totale']} righe${(r['totale'] as int) > righe.length ? ', mostrate le ${righe.length} più recenti' : ''}'),
                Expanded(child: ListView(children: [for (final x in righe) _rigaSito(x)])),
              ]);
            },
          ),
        ),
      ]);

  Widget _segnalazioni(Map<String, dynamic> r) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (final s in (r['segnalazioni'] as List?) ?? const [])
          Text('$s', style: TextStyle(color: Colors.orange.shade900)),
      ]);

  Widget _rigaContratto(Map<String, dynamic> r) {
    final sito = [for (final x in (r['sito'] as List?) ?? const []) x as Map<String, dynamic>];
    return ListTile(
      key: Key('contratto-${r['contratto_id']}'),
      isThreeLine: true,
      title: Text('${r['codice'] ?? '—'} – ${r['oggetto'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text([
          if ((r['cig'] as List).isNotEmpty) 'CIG ${(r['cig'] as List).join(', ')}',
          '${r['categoria_nome']}',
          if (r['operatore'] != null) '${r['operatore']}',
          if (r['determina'] != null) 'determina ${r['determina']}',
          if (r['rup'] != null) '${r['rup']}',
        ].join(' · ')),
        if (r['motivo'] != null) Text('Escluso: ${r['motivo']}${r['escluso_da'] == null ? '' : ' (${r['escluso_da']})'}'),
        for (final s in sito) Text('Sul sito: ${s['elenco']}${s['data'] == null ? '' : ', ${formatData(s['data'])}'}'),
        _segnalazioni(r),
      ]),
      trailing: switch (_vista) {
        'esclusi' => AzioneModifica(
            child: TextButton(onPressed: consentito(context, () => _riammetti(r)), child: const Text('Riammetti'))),
        'da_verificare' || 'senza_cig' => AzioneModifica(
            child: TextButton(
                key: Key('escludi-${r['contratto_id']}'),
                onPressed: consentito(context, () => _escludi(r)),
                child: const Text('Da non pubblicare'))),
        _ => sito.isEmpty ? null : _apri(sito.first),
      },
    );
  }

  Widget? _apri(Map<String, dynamic> r) {
    final link = r['link_dettaglio'] ?? r['link_documento'] ?? r['link_bdncp'];
    return link == null
        ? null
        : IconButton(tooltip: 'Apri sul sito', icon: const Icon(Icons.open_in_new), onPressed: () => apriSito('$link'));
  }

  Widget _rigaSito(Map<String, dynamic> r) => ListTile(
        title: Text('${r['cig'] ?? 'senza CIG'} – ${r['oggetto'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${r['elenco']}${r['data'] == null ? '' : ' · ${formatData(r['data'])}'}'),
          _segnalazioni(r),
        ]),
        trailing: _apri(r),
      );
}

class _FinestraMotivo extends StatefulWidget {
  const _FinestraMotivo({required this.contratto});

  final String contratto;

  @override
  State<_FinestraMotivo> createState() => _FinestraMotivoState();
}

class _FinestraMotivoState extends State<_FinestraMotivo> {
  final _motivo = TextEditingController();

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Da non pubblicare: ${widget.contratto}'),
        content: SizedBox(
          width: 480,
          child: TextField(
            key: const Key('motivo'),
            controller: _motivo,
            autofocus: true,
            maxLength: 255,
            decoration: const InputDecoration(labelText: 'Motivo', helperText: 'Es. pubblicato dalla centrale di committenza'),
            onChanged: (_) => setState(() {}),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
            key: const Key('conferma-motivo'),
            onPressed: _motivo.text.trim().isEmpty ? null : () => Navigator.pop(context, _motivo.text.trim()),
            child: const Text('Escludi'),
          ),
        ],
      );
}
