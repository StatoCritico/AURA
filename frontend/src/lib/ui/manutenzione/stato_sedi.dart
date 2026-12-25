import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';

/// Stato delle scadenze di una sede (common/manutenzione/stato.py): colore, conteggi e la frase che lo dice in parole.
class StatoSede {
  const StatoSede({required this.colore, required this.testo, this.scadute = 0, this.inScadenza = 0, this.senzaData = 0});

  StatoSede.daJson(Map<String, dynamic> j)
      : colore = '${j['stato']}',
        testo = '${j['testo']}',
        scadute = (j['scadute'] as num?)?.toInt() ?? 0,
        inScadenza = (j['in_scadenza'] as num?)?.toInt() ?? 0,
        senzaData = (j['senza_data'] as num?)?.toInt() ?? 0;

  /// rosso, giallo, verde, grigio
  final String colore;
  final String testo;
  final int scadute;
  final int inScadenza;
  final int senzaData;
}

class StatoSedi {
  const StatoSedi(this._sedi, this._vuoto, this.preavviso);

  final Map<int, StatoSede> _sedi;
  final StatoSede _vuoto;
  final int preavviso;

  /// Le sedi che la risposta non nomina non hanno dati nei registri: grigie, mai verdi.
  StatoSede di(int id) => _sedi[id] ?? _vuoto;

  /// null se il servizio non risponde: chi mostra l'elenco fa a meno dello stato.
  static Future<StatoSedi?> leggi(ApiClient api) async {
    try {
      final r = await api.get('$percorsoManutenzione/stato');
      if (r is! Map<String, dynamic> || r['sedi'] is! Map) return null;
      return StatoSedi({
        for (final e in (r['sedi'] as Map<String, dynamic>).entries) int.parse(e.key): StatoSede.daJson(e.value as Map<String, dynamic>),
      }, StatoSede.daJson(r['vuoto'] as Map<String, dynamic>), (r['preavviso'] as num?)?.toInt() ?? 180);
    } catch (_) {
      return null;
    }
  }

  static String spiegazione(int preavviso) => 'Scadenze scritte nei registri della manutenzione che puoi vedere: scadute, entro $preavviso giorni, '
      'a posto, senza dati. «A posto» riguarda solo ciò che è registrato. Un clic apre l\'elenco.';
}

/// Colore, icona e nome di ogni stato: la forma cambia con lo stato, il colore da solo non basta.
const statiSede = <String, (Color, IconData, String)>{
  'rosso': (Color(0xFFC62828), Icons.error, 'Con scadenze passate'),
  'giallo': (Color(0xFFF9A825), Icons.watch_later, 'Con scadenze vicine'),
  'verde': (Color(0xFF2E7D32), Icons.check_circle, 'A posto'),
  'grigio': (Color(0xFF757575), Icons.help_outline, 'Senza dati o senza date'),
};

class IconaStato extends StatelessWidget {
  const IconaStato(this.stato, {super.key, this.conSuggerimento = true, this.size = 20});

  final StatoSede stato;
  final bool conSuggerimento;
  final double size;

  @override
  Widget build(BuildContext context) {
    final (colore, icona, nome) = statiSede[stato.colore] ?? statiSede['grigio']!;
    // ombra scura sotto il giallo: contrasto anche sullo sfondo chiaro
    final figura = Icon(icona,
        size: size,
        color: colore,
        semanticLabel: conSuggerimento ? '$nome: ${stato.testo}' : null,
        shadows: stato.colore == 'giallo' ? const [Shadow(blurRadius: 1.5, color: Colors.black54)] : null);
    return conSuggerimento ? Tooltip(message: '$nome: ${stato.testo}', excludeFromSemantics: true, child: figura) : ExcludeSemantics(child: figura);
  }
}

/// Filtro dell'elenco delle sedi per stato ('' = tutte).
class FiltroStato extends StatelessWidget {
  const FiltroStato({super.key, required this.valore, required this.onCambia});

  final String valore;
  final ValueChanged<String> onCambia;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: 190,
        child: PopupMenuButton<String>(
          key: const ValueKey('edifici-stato'),
          tooltip: 'Filtra per stato delle scadenze',
          position: PopupMenuPosition.under,
          initialValue: valore,
          onSelected: onCambia,
          itemBuilder: (_) => [
            for (final (chiave, nome) in [('', 'Tutte'), for (final e in statiSede.entries) (e.key, e.value.$3)])
              PopupMenuItem(
                value: chiave,
                padding: EdgeInsets.zero,
                child: PointerInterceptor(
                  child: ListTile(
                    dense: true,
                    leading: chiave.isEmpty
                        ? const SizedBox(width: 20)
                        : IconaStato(StatoSede(colore: chiave, testo: nome), conSuggerimento: false),
                    title: Text(nome),
                    selected: chiave == valore,
                  ),
                ),
              ),
          ],
          child: InputDecorator(
            decoration: const InputDecoration(
              labelText: 'Scadenze',
              isDense: true,
              border: OutlineInputBorder(),
              contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            ),
            child: Row(children: [
              Expanded(child: Text(statiSede[valore]?.$3 ?? 'Tutte', overflow: TextOverflow.ellipsis)),
              const Icon(Icons.arrow_drop_down),
            ]),
          ),
        ),
      );
}

/// «scaduta da 12 giorni (03/12/2026)», «fra 20 giorni (...)», «senza data».
String quandoScade(Map<String, dynamic> r) {
  final g = (r['giorni'] as num?)?.toInt();
  if (g == null) return 'senza data';
  final data = formatData(r['scadenza']);
  if (g == 0) return 'scade oggi ($data)';
  final n = g.abs();
  return '${g < 0 ? 'scaduta da' : 'fra'} $n giorn${n == 1 ? 'o' : 'i'} ($data)';
}

/// Le righe scadute, in scadenza e senza data della sede, per materia, con il collegamento alla riga del registro.
Future<void> mostraStatoSede(BuildContext context, int sedeId, String nome) => showDialog<void>(
      context: context,
      builder: (c) => PointerInterceptor(child: _DettaglioStato(chiamante: context, sedeId: sedeId, nome: nome)),
    );

class _DettaglioStato extends StatefulWidget {
  const _DettaglioStato({required this.chiamante, required this.sedeId, required this.nome});

  /// Contesto della pagina: la finestra della riga prende da lì la navigazione del Patrimonio.
  final BuildContext chiamante;
  final int sedeId;
  final String nome;

  @override
  State<_DettaglioStato> createState() => _DettaglioStatoState();
}

class _DettaglioStatoState extends State<_DettaglioStato> {
  late Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi() async =>
      await apiDi(widget.chiamante).get('$percorsoManutenzione/stato/${widget.sedeId}') as Map<String, dynamic>;

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _apri(Map<String, dynamic> r) async {
    if (!widget.chiamante.mounted) return;
    await apriRigaRegistro(widget.chiamante,
        tabella: '${r['tabella']}', id: r['id'] as int, titolo: '${r['registro']} · ${widget.nome}', scheda: r['scheda'] as String?);
    if (mounted) _ricarica();
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return AlertDialog(
      title: Row(children: [
        Expanded(child: Text('Scadenze · ${widget.nome}')),
        IconButton(tooltip: 'Chiudi', onPressed: () => Navigator.pop(context), icon: const Icon(Icons.close)),
      ]),
      content: SizedBox(
        width: 640,
        height: 480,
        child: Caricamento<Map<String, dynamic>>(
          future: _dati,
          riprova: _ricarica,
          builder: (context, d) {
            final materie = (d['materie'] as List).cast<Map<String, dynamic>>();
            return ListView(children: [
              Row(children: [
                Expanded(child: Text('In tutto: ${d['testo']}.')),
                ScaricaTabella(
                  titolo: 'Scadenze ${widget.nome}',
                  intestazioni: const ['Materia', 'Registro', 'Voce', 'Scadenza', 'Giorni', 'Esito', 'Da completare'],
                  righe: () => [
                    for (final m in materie)
                      for (final r in (m['righe'] as List).cast<Map>())
                        [m['etichetta'], r['registro'], r['etichetta'], r['scadenza'], r['giorni'], r['esito'], r['manca']],
                  ],
                ),
              ]),
              const SizedBox(height: 4),
              Text('Conta solo ciò che è scritto nei registri che puoi vedere.', style: tema.textTheme.bodySmall),
              for (final m in materie) ...[
                const SizedBox(height: 14),
                Row(children: [
                  IconaStato(StatoSede.daJson(m)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Semantics(header: true, child: Text('${m['etichetta']}: ${m['testo']}', style: tema.textTheme.titleSmall)),
                  ),
                ]),
                for (final r in (m['righe'] as List).cast<Map<String, dynamic>>())
                  ListTile(
                    key: ValueKey('scadenza-${r['tabella']}-${r['id']}'),
                    dense: true,
                    title: Text('${r['etichetta']}'),
                    subtitle: Text('${r['registro']} · ${quandoScade(r)}${r['manca'] == null ? '' : ' · da completare: ${r['manca']}'}',
                        style: r['esito'] == 'scaduta' ? TextStyle(color: tema.colorScheme.error) : null),
                    trailing: const Icon(Icons.open_in_new, size: 18, semanticLabel: 'Apri la scheda'),
                    onTap: () => _apri(r),
                  ),
              ],
            ]);
          },
        ),
      ),
    );
  }
}
