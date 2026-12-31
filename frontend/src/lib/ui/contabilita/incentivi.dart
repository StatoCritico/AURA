import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../affitti/rapporto.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../prevenzione_incendi/comuni_pi.dart' show PaginaConSchede, SottoschedaPI, SottoschedePI;
import '../trasparenza/browser.dart' show scaricaBytes;

const percorsoIncentivi = '/api/v1/incentivi';

/// Contabilità → Incentivi tecnici (31/12/2026, art. 45 D.Lgs. 36/2023): fondi, gruppo di lavoro, liquidazione, persone e regole. Le tabelle
/// sono griglie di Patrimonio, i rapporti li calcola l'API (common/incentivi). L'attestazione la fa una persona, qui.
class IncentiviPagina extends StatefulWidget {
  const IncentiviPagina({super.key});

  @override
  State<IncentiviPagina> createState() => _IncentiviPaginaState();
}

class _IncentiviPaginaState extends State<IncentiviPagina> {
  final _navigatore = NavigatorePatrimonio();

  @override
  void dispose() {
    _navigatore.dispose();
    super.dispose();
  }

  void _apriRiga(Map<String, dynamic> r) {
    final id = r['id'];
    if ('${r['tabella'] ?? ''}'.isNotEmpty && id is int) _navigatore.vai('${r['tabella']}', id: id);
  }

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<NavigatorePatrimonio>.value(
        value: _navigatore,
        child: SottoschedePI(voci: [
          _gruppo('Fondi', 'Il fondo di ogni contratto', [
            _rapporto('Quadro dei fondi', 'fondi', 'Nessun fondo: crealo in «Contratti senza fondo».', suRiga: _apriRiga),
            _rapporto('Contratti senza fondo', 'contratti', 'Nessun contratto con incentivi senza fondo.',
                filtri: const [FiltroRapporto('quali', 'Contratti', {'segnati': 'Segnati con incentivi', 'tutti': 'Tutti'}, 'segnati')],
                azione: AzioneRapporto('Crea il fondo', Icons.add, _creaFondi, sceglibile: (_) => true)),
            _griglia('Dati dei fondi', 'incentivi_fondi'),
          ]),
          _gruppo('Gruppo di lavoro', 'Chi svolge le funzioni e l\'attestazione', [
            _rapporto('Attività', 'attivita', 'Nessun incarico: aggiungilo da «Proposte» o in «Incarichi».',
                azione: AzioneRapporto('Attesta l\'attività', Icons.fact_check_outlined, _attesta, sceglibile: (r) => r['stato'] == 'da attestare' && r['quota'] != null),
                altre: [AzioneRapporto('Annulla attestazione', Icons.undo, _annulla, sceglibile: (r) => r['stato'] == 'attestata')]),
            _rapporto('Proposte', 'proposte', 'Nessuna proposta.',
                azione: AzioneRapporto('Aggiungi al gruppo', Icons.group_add_outlined, _aggiungi, sceglibile: (_) => true)),
            _griglia('Incarichi', 'incentivi_incarichi', const [FiltroSuperiore('fondo_id', 'incentivi_fondi', 'Contratto'), _persona]),
          ]),
          _gruppo('Liquidazione', 'Prospetti e quote pagate', [
            _rapporto('Da liquidare', 'liquidabili', 'Nessuna quota attestata da liquidare.',
                azione: AzioneRapporto('Prepara il prospetto', Icons.playlist_add_check, _prospetto, sceglibile: (r) => r['pronta'] == true)),
            _rapporto('Prospetti', 'prospetti', 'Nessun prospetto.', suRiga: _scaricaProspetto),
            _griglia('Quote liquidate', 'incentivi_liquidazioni', const [_persona]),
          ]),
          _gruppo('Persone', 'Totale dell\'anno e limite individuale', [
            _rapporto('Totale dell\'anno', 'persone', 'Nessun incentivo in quest\'anno.', filtri: [FiltroRapporto.anno(avanti: 0)]),
            _griglia('Elenco', 'incentivi_persone'),
            _griglia('Limiti', 'incentivi_limiti', const [_persona]),
          ]),
          _gruppo('Regole', 'Il regolamento dell\'ente', [
            SottoschedaPI(const Scheda.testo('Controllo', suggerimento: 'Che cosa manca nelle regole'),
                (schede, controller) => PaginaConSchede(schede: schede, controller: controller, child: const ControlloRegole())),
            _griglia('Regolamenti', 'incentivi_regolamenti'),
            _griglia('Aliquote', 'incentivi_aliquote', const [_regolamento]),
            _griglia('Quote per funzione', 'incentivi_funzioni', const [_regolamento]),
            _griglia('Riduzioni', 'incentivi_riduzioni', const [_regolamento]),
          ]),
        ]),
      );

  Future<void> _scaricaProspetto(Map<String, dynamic> r) async {
    final formato = await showDialog<String>(
      context: context,
      builder: (context) => SimpleDialog(title: Text('Prospetto ${r['prospetto']}'), children: [
        for (final f in const {'xlsx': 'Excel', 'docx': 'Word', 'odt': 'LibreOffice (ODT)'}.entries)
          SimpleDialogOption(onPressed: () => Navigator.pop(context, f.key), child: Text('Scarica in ${f.value}')),
      ]),
    );
    if (formato == null || !mounted) return;
    try {
      final byte = await context.read<ApiClient>().getBytes('$percorsoIncentivi/prospetti/${r['prospetto']}', query: {'formato': formato});
      scaricaBytes(byte, 'incentivi_prospetto_${'${r['prospetto']}'.replaceAll('/', '_')}.$formato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }
}

const _persona = FiltroSuperiore('persona_id', 'incentivi_persone', 'Persona');
const _regolamento = FiltroSuperiore('regolamento_id', 'incentivi_regolamenti', 'Regolamento');

SottoschedaPI _gruppo(String titolo, String aiuto, List<SottoschedaPI> voci) => SottoschedaPI(
      Scheda.testo(titolo, suggerimento: aiuto),
      (schede, controller) => PaginaConSchede(schede: schede, controller: controller, child: SottoschedePI(voci: voci)),
      tabelle: [for (final v in voci) ...v.tabelle],
    );

SottoschedaPI _griglia(String titolo, String tabella, [List<FiltroSuperiore> filtri = const []]) => SottoschedaPI(
      Scheda.testo(titolo),
      (schede, controller) => PaginaTabella(tabella: tabella, schede: schede, controllerSchede: controller, filtriSuperiori: filtri),
      tabelle: [tabella],
    );

SottoschedaPI _rapporto(String titolo, String percorso, String vuoto,
        {void Function(Map<String, dynamic>)? suRiga, List<FiltroRapporto> filtri = const [], AzioneRapporto? azione, List<AzioneRapporto> altre = const []}) =>
    SottoschedaPI(
      Scheda.testo(titolo),
      (schede, controller) => PaginaConSchede(
        schede: schede,
        controller: controller,
        child: Rapporto(percorso,
            base: percorsoIncentivi, titolo: 'incentivi ${titolo.toLowerCase()}', suRiga: suRiga, vuoto: vuoto, filtri: filtri, azione: azione, altreAzioni: altre),
      ),
    );

String _quante(int n, String una, String tante) => n == 1 ? una : '$n $tante';

Future<bool> _creaFondi(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
  final r = await context.read<ApiClient>().post('$percorsoIncentivi/contratti', {'contratti': [for (final x in righe) x['id']]}) as Map<String, dynamic>;
  if (context.mounted) mostraMessaggio(context, 'Fondi creati: ${r['creati']}');
  return true;
}

Future<bool> _aggiungi(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
  final nomi = {for (final r in righe) '${r['nome']}'}.join(', ');
  if (!await conferma(context, 'Sono dipendenti dell\'ente?', '$nomi.\n\nConferma solo se lo sono: gli esterni non prendono incentivi.')) return false;
  if (!context.mounted) return false;
  final r = await context.read<ApiClient>().post('$percorsoIncentivi/proposte', {
    'proposte': [for (final x in righe) {'fondo_id': x['fondo_id'], 'funzione': x['funzione']}],
    'dichiara_dipendenti': true,
  }) as Map<String, dynamic>;
  if (context.mounted) mostraMessaggio(context, 'Aggiunti al gruppo: ${r['creati']}');
  return true;
}

Future<bool> _attesta(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
  final dati = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => FinestraAttestazione(righe: righe));
  if (dati == null || !context.mounted) return false;
  final r = await context.read<ApiClient>().post('$percorsoIncentivi/attivita/attesta', dati) as Map<String, dynamic>;
  if (context.mounted) mostraMessaggio(context, 'Attività attestate: ${r['attestate']}');
  return true;
}

Future<bool> _annulla(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
  if (!await conferma(context, 'Annullare ${_quante(righe.length, 'un\'attestazione', 'attestazioni')}?', 'La quota torna da attestare.')) return false;
  if (!context.mounted) return false;
  await context.read<ApiClient>().post('$percorsoIncentivi/attivita/annulla', {'incarichi': [for (final x in righe) x['id']]});
  return true;
}

Future<bool> _prospetto(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
  final daVerificare = righe.where((r) => r['limite'] == 'da verificare dal personale').length;
  if (!await conferma(context, 'Preparare il prospetto con ${_quante(righe.length, 'una quota', 'quote')}?',
      'È una bozza da firmare: AURA non paga.${daVerificare > 0 ? ' Per $daVerificare il limite annuo è ancora da verificare dal personale.' : ''}')) {
    return false;
  }
  if (!context.mounted) return false;
  final r = await context.read<ApiClient>().post('$percorsoIncentivi/prospetti', {'incarichi': [for (final x in righe) x['id']]}) as Map<String, dynamic>;
  if (context.mounted) mostraMessaggio(context, 'Prospetto ${r['prospetto']} pronto: scaricalo in «Prospetti»');
  return true;
}

/// Chi attesta scrive quando è finita l'attività e quanta ne è stata svolta, e lo dichiara: nessuna macro può farlo.
class FinestraAttestazione extends StatefulWidget {
  const FinestraAttestazione({super.key, required this.righe});

  final List<Map<String, dynamic>> righe;

  @override
  State<FinestraAttestazione> createState() => _FinestraAttestazioneState();
}

class _FinestraAttestazioneState extends State<FinestraAttestazione> {
  final _svolta = TextEditingController(text: '100');
  DateTime? _dal, _al;
  bool _dichiaro = false;

  @override
  void initState() {
    super.initState();
    // le date già scritte nell'incarico, se sono le stesse per tutti
    DateTime? comune(String campo) {
      final v = {for (final r in widget.righe) r[campo]};
      return v.length == 1 ? DateTime.tryParse('${v.first}') : null;
    }

    _dal = comune('svolta_dal');
    _al = comune('svolta_al');
  }

  @override
  void dispose() {
    _svolta.dispose();
    super.dispose();
  }

  double? get _percento {
    final v = double.tryParse(_svolta.text.trim().replaceAll(',', '.'));
    return v != null && v > 0 && v <= 100 ? v : null;
  }

  static String? _iso(DateTime? d) => d?.toIso8601String().substring(0, 10);

  Widget _data(String etichetta, DateTime? valore, void Function(DateTime) scelta) => OutlinedButton.icon(
        key: ValueKey('data-$etichetta'),
        icon: const Icon(Icons.event_outlined, size: 18),
        label: Text('$etichetta: ${valore == null ? 'scegli' : formatData(_iso(valore))}'),
        onPressed: () async {
          final oggi = DateTime.now();
          final d = await showDatePicker(context: context, initialDate: valore ?? oggi, firstDate: DateTime(2016), lastDate: oggi);
          if (d != null && mounted) setState(() => scelta(d));
        },
      );

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Attesta l\'attività svolta'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (final r in widget.righe) Text('• ${r['persona']}: ${r['funzione']} (${r['contratto']})'),
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                _data('Dal', _dal, (d) => _dal = d),
                _data('Conclusa il', _al, (d) => _al = d),
              ]),
              const SizedBox(height: 12),
              TextField(
                key: const ValueKey('svolta'),
                controller: _svolta,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: InputDecoration(
                    labelText: 'Attività svolta %', isDense: true, border: const OutlineInputBorder(), errorText: _percento == null ? 'Da 1 a 100' : null),
                onChanged: (_) => setState(() {}),
              ),
              CheckboxListTile(
                key: const ValueKey('dichiaro'),
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _dichiaro,
                onChanged: (v) => setState(() => _dichiaro = v ?? false),
                title: const Text('Attesto che le persone indicate hanno svolto queste funzioni, sentito il RUP'),
              ),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
            onPressed: _dichiaro && _al != null && _percento != null
                ? () => Navigator.pop(context, {
                      'incarichi': [for (final r in widget.righe) r['id']],
                      'svolta': _percento,
                      'svolta_dal': _iso(_dal),
                      'svolta_al': _iso(_al),
                      'dichiara_svolta': true,
                    })
                : null,
            child: const Text('Attesta'),
          ),
        ],
      );
}

/// Il controllo delle regole e, finché non ce ne sono, i valori di prova.
class ControlloRegole extends StatelessWidget {
  const ControlloRegole({super.key});

  Future<bool> _prova(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) async {
    if (!await conferma(context, 'Scrivere i valori di prova?', 'Aliquote, quote e riduzioni inventate, solo per provare: vanno sostituite con quelle del regolamento.')) return false;
    if (!context.mounted) return false;
    await context.read<ApiClient>().post('$percorsoIncentivi/regole/prova', {});
    return true;
  }

  @override
  Widget build(BuildContext context) => Rapporto('regole',
      base: percorsoIncentivi,
      titolo: 'incentivi regole',
      vuoto: 'Nessuna regola.',
      azione: AzioneRapporto('Valori di prova', Icons.science_outlined, _prova, conVuoto: true));
}
