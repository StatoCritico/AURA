import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../scarica_tabella.dart';
import 'scheda_sede.dart';
import 'tabella_energia.dart';

/// APE: gli attestati delle sedi e la copertura delle sedi obbligate.
class ApePagina extends StatelessWidget {
  const ApePagina({super.key});

  @override
  Widget build(BuildContext context) => const _DocumentiSedi(tipo: 'ape', tabella: 'energia_ape', titolo: 'APE');
}

/// Diagnosi energetiche e copertura delle sedi obbligate.
class DiagnosiPagina extends StatelessWidget {
  const DiagnosiPagina({super.key});

  @override
  Widget build(BuildContext context) =>
      const _DocumentiSedi(tipo: 'diagnosi', tabella: 'energia_diagnosi', titolo: 'Diagnosi');
}

/// Clienti finali nascosti: utenze di terzi dentro le sedi.
class ClientiNascostiPagina extends StatelessWidget {
  const ClientiNascostiPagina({super.key});

  @override
  Widget build(BuildContext context) => const TabellaEnergia(
        tabella: 'energia_clienti_nascosti',
        importa: true,
        spiegazione: 'Utenze di terzi dentro le sedi: separazione elettrica e catastale, attività da fare.',
      );
}

class _DocumentiSedi extends StatefulWidget {
  const _DocumentiSedi({required this.tipo, required this.tabella, required this.titolo});

  final String tipo;
  final String tabella;
  final String titolo;

  @override
  State<_DocumentiSedi> createState() => _DocumentiSediState();
}

class _DocumentiSediState extends State<_DocumentiSedi> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  void _apriSede(int id) {
    navigatoreDi(context).vai(widget.tabella, filtri: {'sede_id': '$id'});
    _sotto.animateTo(0);
  }

  @override
  Widget build(BuildContext context) {
    final schede = [
      Scheda.testo(widget.titolo),
      const Scheda.testo('Copertura delle sedi', suggerimento: 'Sedi obbligate per superficie: presente, scaduto, mancante'),
    ];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      TabellaEnergia(
        tabella: widget.tabella,
        schede: schede,
        controllerSchede: _sotto,
        importa: true,
        percorso: 'documento',
      ),
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: _sotto),
        Expanded(child: CoperturaSedi(tipo: widget.tipo, suApri: _apriSede)),
      ]),
    ]);
  }
}

/// Copertura delle sedi: per ogni edificio non dismesso l'obbligo secondo la superficie interna e la situazione
/// dell'APE o della diagnosi ([tipo]: ape, diagnosi). [suApri] apre i documenti della sede.
class CoperturaSedi extends StatefulWidget {
  const CoperturaSedi({super.key, required this.tipo, this.suApri});

  final String tipo;
  final void Function(int sedeId)? suApri;

  @override
  State<CoperturaSedi> createState() => _CoperturaSediState();
}

class _CoperturaSediState extends State<CoperturaSedi> {
  static const _obblighi = {'': 'Tutte', 'si': 'Obbligate', 'da_verificare': 'Superficie mancante', 'no': 'Non obbligate'};

  late Future<Map<String, dynamic>> _dati = _carica();
  String _obbligo = '';
  String _stato = '';
  String _cerca = '';

  Future<Map<String, dynamic>> _carica() => context
      .read<ApiClient>()
      .get('$percorsoEnergia/edifici/copertura', query: {'tipo': widget.tipo})
      .then((r) => r as Map<String, dynamic>);

  static String _data(Object? iso) {
    final s = '${iso ?? ''}';
    return s.length >= 10 ? '${s.substring(8, 10)}/${s.substring(5, 7)}/${s.substring(0, 4)}' : '–';
  }

  static String _mq(Object? v) => v is num ? v.toStringAsFixed(2).replaceAll('.', ',').replaceAll(RegExp(r',00$'), '') : '–';

  (IconData, Color) _segno(ColorScheme c, String stato) => switch (stato) {
        'valido' || 'presente' || 'in_verifica' => (Icons.check_circle_outline, Colors.green.shade700),
        'mancante' || 'scaduto' => (Icons.error_outline, c.error),
        'non_dovuto' || 'per_padiglioni' => (Icons.remove_circle_outline, c.onSurfaceVariant),
        'da_verificare' => (Icons.help_outline, Colors.orange.shade800),
        _ => (Icons.warning_amber_outlined, Colors.orange.shade800),
      };

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _carica()),
        builder: (context, d) {
          final stati = (d['stati'] as Map).cast<String, dynamic>();
          final conteggi = (d['conteggi'] as Map).cast<String, dynamic>();
          final parole = _cerca.toLowerCase().split(' ').where((p) => p.isNotEmpty);
          final sedi = [
            for (final s in (d['sedi'] as List).cast<Map<String, dynamic>>())
              if ((_obbligo.isEmpty || s['obbligo'] == _obbligo) &&
                  (_stato.isEmpty || s['stato'] == _stato) &&
                  parole.every('${s['codice']} ${s['denominazione']}'.toLowerCase().contains))
                s,
          ];
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(padding: const EdgeInsets.all(12), child: _filtri(d, stati, conteggi, sedi)),
            AvvisoCostruzione(d['in_costruzione'], margine: const EdgeInsets.fromLTRB(16, 0, 16, 8)),
            const Divider(height: 1),
            Expanded(
              child: sedi.isEmpty
                  ? const Center(child: Text('Nessuna sede con questi filtri'))
                  : ListView.builder(itemCount: sedi.length, itemBuilder: (c, i) => _riga(c, stati, sedi[i])),
            ),
          ]);
        },
      );

  Widget _filtri(Map<String, dynamic> d, Map<String, dynamic> stati, Map<String, dynamic> conteggi, List<Map<String, dynamic>> sedi) =>
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SizedBox(
          width: 220,
          child: TextField(
            key: const ValueKey('cerca-copertura'),
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Codice o denominazione', isDense: true),
            onChanged: (v) => setState(() => _cerca = v),
          ),
        ),
        DropdownButton<String>(
          key: const ValueKey('filtro-obbligo'),
          value: _obbligo,
          items: [for (final e in _obblighi.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
          onChanged: (v) => setState(() => _obbligo = v ?? ''),
        ),
        DropdownButton<String>(
          key: const ValueKey('filtro-stato'),
          value: _stato,
          items: [
            const DropdownMenuItem(value: '', child: Text('Ogni situazione')),
            for (final e in stati.entries)
              if (conteggi[e.key] != null || e.key == _stato)
                DropdownMenuItem(value: e.key, child: Text('${e.value} (${conteggi[e.key] ?? 0})')),
          ],
          onChanged: (v) => setState(() => _stato = v ?? ''),
        ),
        ScaricaTabella.mappe(titolo: 'Copertura ${widget.tipo}', elenco: sedi, colonne: {
          'Codice': 'codice', 'Padiglione': (s) => s['padiglione_id'] != null ? 'sì' : '', 'Denominazione': 'denominazione', 'Superficie m²': 'superficie_mq', 'Tipo di superficie': 'superficie_tipo',
          'Obbligo': (s) => _obblighi['${s['obbligo']}'] ?? s['obbligo'], 'Situazione': (s) => stati['${s['stato']}'] ?? s['stato'],
          'Redazione': 'data_redazione', 'Scadenza': 'data_scadenza', 'Altri da aggiornare': 'altri_da_aggiornare',
        }),
        Text('${sedi.length} sedi e padiglioni autonomi · obbligo da ${d['soglia_mq']} m² di superficie interna (o lorda, se manca)${widget.tipo == 'diagnosi' ? ' · la diagnosi non scade: si segnalano quelle di oltre 10 anni' : ''}'),
      ]);

  Widget _riga(BuildContext context, Map<String, dynamic> stati, Map<String, dynamic> s) {
    final (icona, colore) = _segno(Theme.of(context).colorScheme, '${s['stato']}');
    final altri = (s['altri_da_aggiornare'] as num?) ?? 0;
    final padiglione = s['padiglione_id'] != null; // edificio autonomo dentro la sede: rientrato sotto di lei
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.only(left: padiglione ? 48 : 16, right: 16),
      leading: Icon(icona, color: colore),
      title: Text('${s['codice']} – ${s['denominazione']}'),
      subtitle: Text([
        if (padiglione) 'padiglione',
        s['superficie_mq'] == null ? 'superficie non indicata' : '${_mq(s['superficie_mq'])} m²${s['superficie_tipo'] == 'lorda' ? ' lordi' : ''}',
        switch (s['obbligo']) { 'si' => 'obbligo', 'no' => 'nessun obbligo', _ => 'obbligo da verificare' },
        if (s['data_redazione'] != null) 'redazione ${_data(s['data_redazione'])}',
        if (s['data_scadenza'] != null) 'scadenza ${_data(s['data_scadenza'])}',
        if (altri > 0) 'altri $altri da aggiornare',
      ].join(' · ')),
      trailing: Text('${stati[s['stato']] ?? s['stato']}', style: TextStyle(color: colore)),
      onTap: widget.suApri == null ? null : () => widget.suApri!(s['sede_id'] as int),
    );
  }
}
