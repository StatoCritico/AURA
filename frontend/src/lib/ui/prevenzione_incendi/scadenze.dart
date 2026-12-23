import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../energia/sottoschede.dart' show dataItaliana;
import '../scarica_tabella.dart';
import 'comuni_pi.dart';

/// Scadenze dei rinnovi periodici (D.P.R. 151/2011, art. 5): scadute in rosso, entro 6 mesi in arancio.
class ScadenzeAntincendio extends StatefulWidget {
  const ScadenzeAntincendio({super.key});

  @override
  State<ScadenzeAntincendio> createState() => _ScadenzeAntincendioState();
}

class _ScadenzeAntincendioState extends State<ScadenzeAntincendio> {
  int _entro = 365;
  Future<Map<String, dynamic>>? _dati;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    final api = context.read<ApiClient>();
    _dati = api.get('$percorsoPrevenzione/scadenze', query: {'entro': '$_entro'}).then((r) => r as Map<String, dynamic>);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.all(12),
        child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
          const Text('Rinnovi scaduti e in scadenza entro '),
          DropdownButton<int>(
            value: _entro,
            items: const [
              DropdownMenuItem(value: 90, child: Text('3 mesi')),
              DropdownMenuItem(value: 180, child: Text('6 mesi')),
              DropdownMenuItem(value: 365, child: Text('1 anno')),
              DropdownMenuItem(value: 730, child: Text('2 anni')),
              DropdownMenuItem(value: 0, child: Text('tutti')),
            ],
            onChanged: (v) => setState(() {
              _entro = v ?? 365;
              _carica();
            }),
          ),
          ScaricaTabella(
            titolo: 'Scadenze antincendio',
            intestazioni: const [
              'Sede', 'Attività', 'Descrizione', 'Permesso', 'Riferimenti', 'Posizione VVF', 'Comando', 'Prossimo rinnovo', 'Giorni', //
            ],
            righe: () async {
              final d = await _dati ?? const <String, dynamic>{};
              return [
                for (final r in [...d['scadenze'] as List? ?? const [], ...d['senza_scadenza'] as List? ?? const []])
                  [r['sede'], r['codice'], r['descrizione'], r['tipo_permesso'], r['riferimenti'], r['num_pos'], r['comando'],
                    r['prossimo_rinnovo'], r['giorni']],
              ];
            },
          ),
        ]),
      ),
      const Divider(height: 1),
      Expanded(
        child: FutureBuilder<Map<String, dynamic>>(
          future: _dati,
          builder: (context, s) {
            if (s.hasError) return Center(child: Text('Scadenze non disponibili: ${s.error}'));
            if (!s.hasData) return const Center(child: CircularProgressIndicator());
            final righe = (s.data!['scadenze'] as List).cast<Map<String, dynamic>>();
            final senza = (s.data!['senza_scadenza'] as List? ?? const []).cast<Map<String, dynamic>>();
            if (righe.isEmpty && senza.isEmpty) {
              return const Center(child: Text('Nessun rinnovo in scadenza nel periodo scelto'));
            }
            return ListView(children: [
              if (righe.isEmpty) const ListTile(title: Text('Nessun rinnovo in scadenza nel periodo scelto')),
              for (final r in righe) ...[_riga(tema, r), const Divider(height: 1)],
              if (senza.isNotEmpty) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 20, 16, 4),
                  child: Text('Senza scadenza (${senza.length})', style: tema.textTheme.titleMedium),
                ),
                const Padding(
                  padding: EdgeInsets.fromLTRB(16, 0, 16, 8),
                  child: Text('Manca la data della SCIA o dell\'ultimo rinnovo: AURA non può ricordare la scadenza.'),
                ),
                for (final r in senza) ...[_riga(tema, r), const Divider(height: 1)],
              ],
            ]);
          },
        ),
      ),
    ]);
  }

  /// Un'attività soggetta; il clic la apre in «Attività delle sedi».
  Widget _riga(ThemeData tema, Map<String, dynamic> r) {
    final giorni = r['giorni'] as int?;
    final colore = giorni == null
        ? tema.colorScheme.onSurfaceVariant
        : giorni < 0
            ? tema.colorScheme.error
            : giorni <= 180
                ? coloreAvviso(context)
                : tema.colorScheme.onSurfaceVariant;
    return ListTile(
      leading: Icon(giorni == null ? Icons.event_busy_outlined : giorni < 0 ? Icons.error_outline : Icons.event_outlined,
          color: colore),
      title: Text('${r['sede']} – attività ${r['codice']}'),
      subtitle: Text([
        if ((r['descrizione'] ?? '').toString().isNotEmpty) r['descrizione'],
        if (r['tipo_permesso'] != null) r['tipo_permesso'],
        if (r['riferimenti'] != null) r['riferimenti'],
        if (r['num_pos'] != null) 'pos. VVF ${r['num_pos']}',
        if (r['comando'] != null) r['comando'],
      ].join(' · ')),
      trailing: giorni == null
          ? null
          : Text(
              '${dataItaliana(r['prossimo_rinnovo'])}\n${giorni < 0 ? 'scaduto da ${-giorni} gg' : 'tra $giorni gg'}',
              textAlign: TextAlign.right,
              style: TextStyle(color: colore),
            ),
      onTap: apriRiga(context, 'sedi_attivita_pi', r['id'] as int?),
    );
  }
}
