import 'package:flutter/material.dart';

import '../comuni.dart';
import '../contabilita/fatture_comuni.dart' show CampoData;
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'informativa_stato.dart';

(Color?, IconData) aspettoObbligo(BuildContext context, Object? esito) => switch (esito) {
      'obbligatorio' => (Theme.of(context).colorScheme.primary, Icons.gavel),
      'non_obbligatorio' => (Colors.green.shade800, Icons.check_circle_outline),
      _ => (Colors.orange.shade900, Icons.help_outline),
    };

class EtichettaObbligo extends StatelessWidget {
  const EtichettaObbligo(this.obbligo, {super.key});

  final Riga obbligo;

  @override
  Widget build(BuildContext context) {
    final (colore, icona) = aspettoObbligo(context, obbligo['esito']);
    return EtichettaStato('BIM: ${testoDi(obbligo['nome']).toLowerCase()}', colore: colore, icona: icona);
  }
}

String _euro(Object? v) {
  final n = num.tryParse('$v');
  if (n == null) return '';
  final (intero, decimali) = switch (n.toStringAsFixed(2).split('.')) { [final a, final b] => (a, b), _ => ('$n', '00') };
  return '${intero.replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => '.')}${decimali == '00' ? '' : ',$decimali'} €';
}

/// Senza un intervento aperto: tutti gli interventi e gli adempimenti dell'ente. Con un intervento: l'obbligo, i dati e i suoi adempimenti.
class ObbligoInformativa extends StatelessWidget {
  const ObbligoInformativa({super.key, required this.stato});

  final StatoInformativa stato;

  @override
  Widget build(BuildContext context) {
    final elenco = stato.elenco;
    if (elenco == null) {
      return Center(
        child: stato.errore == null
            ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
            : Column(mainAxisSize: MainAxisSize.min, children: [
                Padding(padding: const EdgeInsets.all(12), child: Text('${stato.errore}', textAlign: TextAlign.center)),
                TextButton.icon(onPressed: stato.carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
              ]),
      );
    }
    final aperto = stato.aperto;
    return ListView(padding: const EdgeInsets.fromLTRB(12, 10, 12, 24), children: [
      if (aperto == null) ..._interventi(context, elenco) else ..._intervento(context, aperto),
      const SizedBox(height: 20),
      if (aperto == null)
        AdempimentiInformativa(key: const ValueKey('ente'), stato: stato)
      else
        AdempimentiInformativa(key: ValueKey(aperto['id']), stato: stato, informativa: '${aperto['id']}', iniziali: elencoDi(aperto['adempimenti'])),
    ]);
  }

  List<Widget> _interventi(BuildContext context, List<Riga> elenco) => [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Interventi', style: Theme.of(context).textTheme.titleMedium),
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('informativa-nuova'),
              onPressed: () => moduloIntervento(context, stato),
              icon: const Icon(Icons.add),
              label: const Text('Nuovo intervento'),
            ),
          ),
          ScaricaTabella.mappe(titolo: 'Gestione informativa', elenco: elenco, colonne: {
            'Contratto': (r) => oggettoDi(r['contratto'])['codice'],
            'Intervento': 'oggetto',
            'CUP': 'cup',
            'Costo dei lavori': (r) => num.tryParse('${r['importo_lavori']}'),
            'Obbligo': (r) => oggettoDi(r['obbligo'])['nome'],
            'Motivo': (r) => oggettoDi(r['obbligo'])['motivo'],
            'Capitolato': (r) => oggettoDi(r['capitolato'])['stato'],
            'Offerte': 'offerte',
            'Piano': (r) => oggettoDi(r['piano'])['stato'],
          }),
        ]),
        const SizedBox(height: 6),
        if (elenco.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: Text('Ancora nessun intervento. Premi «Nuovo intervento»: con pochi dati AURA dice se il BIM è obbligatorio, con la norma. '
                'Si può partire da un contratto o da un intervento che non ne ha ancora uno.'),
          ),
        for (final r in elenco)
          Card(
            child: ListTile(
              key: ValueKey('informativa-${r['id']}'),
              title: Text([testoDi(oggettoDi(r['contratto'])['codice']), testoDi(r['oggetto'])].where((x) => x.isNotEmpty).join(' – ')),
              subtitle: Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  EtichettaObbligo(oggettoDi(r['obbligo'])),
                  Text(r['capitolato'] == null ? 'senza capitolato' : 'capitolato v${oggettoDi(r['capitolato'])['numero']}: ${oggettoDi(r['capitolato'])['stato']}'),
                  if (r['offerte'] != null) Text(conta(r['offerte'], 'offerta', 'offerte')),
                  if (r['piano'] != null) Text('piano v${oggettoDi(r['piano'])['numero']}: ${testoDi(oggettoDi(r['piano'])['stato']).replaceAll('_', ' ')}'),
                ]),
              ),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => tenta(context, () => stato.apri('${r['id']}')),
            ),
          ),
      ];

  List<Widget> _intervento(BuildContext context, Riga i) {
    final tema = Theme.of(context);
    final o = oggettoDi(i['obbligo']);
    final (colore, icona) = aspettoObbligo(context, o['esito']);
    String siNo(Object? v) => v == null ? 'Non indicato' : v == true ? 'Sì' : 'No';
    return [
      Card(
        key: const ValueKey('informativa-obbligo'),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Il BIM è obbligatorio?', style: tema.textTheme.labelLarge),
            const SizedBox(height: 4),
            Row(children: [
              Icon(icona, color: colore),
              const SizedBox(width: 8),
              Expanded(child: Text(testoDi(o['nome']), style: tema.textTheme.titleLarge?.copyWith(color: colore))),
            ]),
            const SizedBox(height: 6),
            Text(testoDi(o['motivo'])),
            if (vociDi(o['mancano']).isNotEmpty) const Text('Aggiungi i dati che mancano con «Modifica i dati».'),
            const SizedBox(height: 4),
            Text(testoDi(o['riferimento']), style: tema.textTheme.bodySmall),
            if (o['facolta'] != null) ...[const SizedBox(height: 6), Text(testoDi(o['facolta']))],
            if (i['volontaria'] == true) const Padding(padding: EdgeInsets.only(top: 6), child: Text('L\'ente ha scelto di adottarli comunque.')),
          ]),
        ),
      ),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Dati dell\'intervento', style: tema.textTheme.titleMedium),
        SoloSeModificabile(stato,
            child: OutlinedButton.icon(
                key: const ValueKey('informativa-modifica'), onPressed: () => moduloIntervento(context, stato, i), icon: const Icon(Icons.edit_outlined), label: const Text('Modifica i dati'))),
        SoloSeModificabile(stato,
            child: IconButton(tooltip: 'Elimina questa gestione informativa', icon: const IconaElimina(), onPressed: () => _elimina(context, i))),
      ]),
      for (final (nome, valore) in [
        ('Contratto', [testoDi(oggettoDi(i['contratto'])['codice']), testoDi(oggettoDi(i['contratto'])['titolo'])].where((x) => x.isNotEmpty).join(' – ')),
        ('CUP', testoDi(i['cup'])),
        ('Tipo di intervento', stato.vocabolario('tipi')[i['tipo_intervento']] ?? ''),
        ('Costo presunto dei lavori', _euro(i['importo_lavori'])),
        ('Avvio della procedura', i['data_avvio'] == null ? '' : formatData(i['data_avvio'])),
        ('Bene culturale', siNo(i['bene_culturale'])),
        ('Opera già eseguita con la gestione informativa digitale', siNo(i['gia_digitale'])),
        ('Procedimento avviato con il documento di fattibilità al 31/12/2024', siNo(i['docfap_2024'])),
        ('Note', testoDi(i['note'])),
      ])
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text.rich(TextSpan(children: [
            TextSpan(text: '$nome: ', style: TextStyle(color: tema.colorScheme.onSurfaceVariant)),
            TextSpan(text: valore.isEmpty ? 'Non indicato' : valore),
          ])),
        ),
    ];
  }

  Future<void> _elimina(BuildContext context, Riga i) async {
    if (!await conferma(context, 'Eliminare la gestione informativa di «${i['oggetto']}»?', 'Spariscono anche capitolato, offerte, piano e consegne. I file restano nell\'archivio.') ||
        !context.mounted) {
      return;
    }
    await tenta(context, () async {
      await stato.api.delete('$percorsoInformativa/${i['id']}');
      stato.chiudi();
      await stato.carica();
    });
  }
}

String? _siNo(Object? v) => v == null ? null : v == true ? 'si' : 'no';
bool? _daSiNo(String? v) => v == null ? null : v == 'si';

/// I dati dell'intervento: quelli che decidono l'obbligo si possono lasciare vuoti, e AURA dice quali mancano.
Future<void> moduloIntervento(BuildContext context, StatoInformativa stato, [Riga? i]) async {
  final oggetto = TextEditingController(text: testoDi(i?['oggetto']));
  final cup = TextEditingController(text: testoDi(i?['cup']));
  final importo = TextEditingController(text: testoDi(i?['importo_lavori']).replaceAll('.', ','));
  final note = TextEditingController(text: testoDi(i?['note']));
  Riga? contratto = i?['contratto'] is Map ? oggettoDi(i!['contratto']) : null;
  String? tipo = i?['tipo_intervento'] as String?, avvio = i?['data_avvio'] as String?;
  String? bene = _siNo(i?['bene_culturale']), digitale = _siNo(i?['gia_digitale']), docfap = _siNo(i?['docfap_2024']);
  var volontaria = i?['volontaria'] == true;
  Object? salvato;
  const siNo = {'si': 'Sì', 'no': 'No'};
  const spazio = SizedBox(height: 12);
  final ok = await apriModulo(
    context,
    titolo: i == null ? 'Nuovo intervento' : 'Dati dell\'intervento',
    contenuto: (context, aggiorna) => LiberaAllaFine([oggetto, cup, importo, note],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(child: Text(contratto == null ? 'Nessun contratto: si può collegare anche dopo' : 'Contratto ${contratto!['codice']} – ${testoDi(contratto!['titolo'])}')),
            if (contratto != null) IconButton(tooltip: 'Togli il contratto', icon: const Icon(Icons.clear), onPressed: () => aggiorna(() => contratto = null)),
            TextButton(
              key: const ValueKey('intervento-contratto'),
              onPressed: () async {
                final c = await cercaVoce(context,
                    titolo: 'Contratto', suggerimento: 'Codice, titolo o CIG',
                    cerca: (q) async => [
                          for (final c in elencoDi(await stato.api.get('$percorsoInformativa/contratti', query: {'q': q}))) if (c['modificabile'] == true) c,
                        ],
                    testo: (c) => (testoDi(c['codice']), testoDi(c['titolo'])));
                if (c == null) return;
                aggiorna(() {
                  contratto = c;
                  if (oggetto.text.trim().isEmpty) oggetto.text = testoDi(c['titolo']);
                  if (cup.text.trim().isEmpty) cup.text = testoDi(c['cup']);
                  if (importo.text.trim().isEmpty) importo.text = testoDi(c['importo_lavori']).replaceAll('.', ',');
                  avvio ??= c['data_avvio'] as String?;
                });
              },
              child: Text(contratto == null ? 'Scegli un contratto' : 'Cambia'),
            ),
          ]),
          spazio,
          TextField(key: const ValueKey('intervento-oggetto'), controller: oggetto, minLines: 1, maxLines: 3, decoration: const InputDecoration(labelText: 'Oggetto', isDense: true)),
          spazio,
          TextField(controller: cup, decoration: const InputDecoration(labelText: 'CUP', isDense: true)),
          const Divider(height: 28),
          const Text('Dati che decidono se il BIM è obbligatorio. Se non ne sai uno lascialo vuoto.'),
          spazio,
          SceltaBim(etichetta: 'Tipo di intervento', valore: tipo, voci: stato.vocabolario('tipi'), tutti: 'Non so', onCambia: (v) => aggiorna(() => tipo = v)),
          spazio,
          TextField(
            key: const ValueKey('intervento-importo'),
            controller: importo,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(
                labelText: 'Costo presunto dei lavori (€, IVA esclusa)', isDense: true, helperMaxLines: 3,
                helperText: 'Di tutto l\'intervento, anche se si affida solo la progettazione o un lotto'),
          ),
          spazio,
          CampoData(etichetta: 'Avvio della procedura', valore: avvio, larghezza: double.infinity, suCambio: (v) => aggiorna(() => avvio = v)),
          spazio,
          SceltaBim(etichetta: 'L\'edificio è un bene culturale?', valore: bene, voci: siNo, tutti: 'Non so', onCambia: (v) => aggiorna(() => bene = v)),
          spazio,
          SceltaBim(etichetta: 'Opera già eseguita con la gestione digitale?', valore: digitale, voci: siNo, tutti: 'Non so', onCambia: (v) => aggiorna(() => digitale = v)),
          spazio,
          SceltaBim(etichetta: 'Avviato con DOCFAP al 31/12/2024?', valore: docfap, voci: siNo, tutti: 'Non so', onCambia: (v) => aggiorna(() => docfap = v)),
          const Text('DOCFAP: documento di fattibilità delle alternative progettuali. Conta per la deroga transitoria.'),
          const Divider(height: 28),
          SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('L\'ente adotta il BIM anche se non è obbligatorio'),
              value: volontaria,
              onChanged: (v) => aggiorna(() => volontaria = v)),
          TextField(controller: note, minLines: 2, maxLines: 6, decoration: const InputDecoration(labelText: 'Note', alignLabelWithHint: true)),
        ])),
    salva: () async {
      if (oggetto.text.trim().isEmpty) throw 'Scrivi l\'oggetto dell\'intervento.';
      final cifre = importo.text.trim().replaceAll(' ', '');
      // 1.234.567,89 oppure 1234567.89
      final numero = cifre.contains(',') || RegExp(r'\.\d{3}(\.|$)').hasMatch(cifre) ? cifre.replaceAll('.', '').replaceAll(',', '.') : cifre;
      if (numero.isNotEmpty && num.tryParse(numero) == null) throw 'Il costo dei lavori non è un numero.';
      final dati = {
        'contratto_id': contratto?['id'], 'oggetto': oggetto.text.trim(), 'cup': cup.text.trim(), 'tipo_intervento': tipo, //
        'importo_lavori': numero.isEmpty ? null : numero, 'data_avvio': avvio, 'bene_culturale': _daSiNo(bene), 'gia_digitale': _daSiNo(digitale), //
        'docfap_2024': _daSiNo(docfap), 'volontaria': volontaria, 'note': note.text.trim(), //
      };
      salvato = i == null
          ? await stato.api.post(percorsoInformativa, dati)
          : await stato.api.patch('$percorsoInformativa/${i['id']}', {...dati, 'revisione': i['revisione']});
    },
  );
  if (ok) await stato.salvato(salvato);
}

/// Gli adempimenti dell'ente ([informativa] null) o di un intervento, con stato, atto, persona e documento.
class AdempimentiInformativa extends StatefulWidget {
  const AdempimentiInformativa({super.key, required this.stato, this.informativa, this.iniziali});

  final StatoInformativa stato;
  final String? informativa;
  final List<Riga>? iniziali;

  @override
  State<AdempimentiInformativa> createState() => _AdempimentiInformativaState();
}

class _AdempimentiInformativaState extends State<AdempimentiInformativa> {
  late List<Riga>? _elenco = widget.iniziali;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    if (_elenco == null) _leggi();
  }

  String _percorso(String codice, [String coda = '']) =>
      '$percorsoInformativa/adempimenti/$codice$coda${widget.informativa == null ? '' : '?informativa=${widget.informativa}'}';

  Future<void> _leggi() async {
    try {
      final r = elencoDi(await widget.stato.api
          .get('$percorsoInformativa/adempimenti', query: {if (widget.informativa != null) 'informativa': widget.informativa!}));
      if (mounted) {
        setState(() {
          _elenco = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _modifica(Riga a) async {
    final estremi = TextEditingController(text: testoDi(a['estremi']));
    final persona = TextEditingController(text: testoDi(a['persona']));
    final nota = TextEditingController(text: testoDi(a['nota']));
    String? stato = a['stato'] as String?, data = a['data'] as String?;
    var senza = false;
    List<Riga>? dopo;
    const spazio = SizedBox(height: 12);
    await apriModulo(
      context,
      titolo: testoDi(a['nome']),
      contenuto: (context, aggiorna) => LiberaAllaFine([estremi, persona, nota],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(testoDi(a['spiegazione'])),
            Text(testoDi(a['riferimento']), style: Theme.of(context).textTheme.bodySmall),
            spazio,
            SceltaBim(etichetta: 'Stato', valore: stato, voci: widget.stato.vocabolario('stati_adempimento'), onCambia: (v) => aggiorna(() => stato = v)),
            spazio,
            TextField(controller: estremi, decoration: const InputDecoration(labelText: 'Atto (numero e data)', isDense: true)),
            spazio,
            CampoData(etichetta: 'Data', valore: data, larghezza: double.infinity, suCambio: (v) => aggiorna(() => data = v)),
            if (a['con_persona'] == true) ...[
              spazio,
              TextField(controller: persona, decoration: const InputDecoration(labelText: 'Persona nominata', isDense: true)),
            ],
            spazio,
            TextField(
                controller: nota, minLines: 2, maxLines: 6,
                decoration: InputDecoration(labelText: stato == 'non_dovuto' ? 'Motivo (obbligatorio)' : 'Nota', alignLabelWithHint: true)),
            if (a['documento'] != null)
              CheckboxListTile(
                  contentPadding: EdgeInsets.zero, title: const Text('Scollega il documento'), value: senza, onChanged: (v) => aggiorna(() => senza = v == true)),
          ])),
      salva: () async => dopo = elencoDi(await widget.stato.api.put(_percorso('${a['codice']}'), {
        'stato': stato, 'data': data, 'estremi': estremi.text.trim(), 'persona': persona.text.trim(), 'nota': nota.text.trim(), //
        'senza_documento': senza, 'revisione': a['revisione'], //
      })),
    );
    if (!mounted) return;
    dopo == null ? _leggi() : setState(() => _elenco = dopo);
  }

  Future<void> _documento(Riga a) async {
    final r = await caricaDocumento(context, _percorso('${a['codice']}', '/documento'));
    if (mounted && r != null) setState(() => _elenco = elencoDi(r));
  }

  @override
  Widget build(BuildContext context) {
    final elenco = _elenco;
    if (elenco == null) {
      return _errore == null
          ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
          : Column(children: [Text('$_errore'), TextButton(onPressed: _leggi, child: const Text('Riprova'))]);
    }
    final tema = Theme.of(context);
    final stati = widget.stato.vocabolario('stati_adempimento');
    final fatti = elenco.where((a) => const {'fatto', 'non_dovuto'}.contains(a['stato'])).length;
    Widget modifica(Widget child) => widget.informativa == null ? AzioneModifica(child: child) : SoloSeModificabile(widget.stato, child: child);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('${widget.informativa == null ? 'Adempimenti dell\'ente' : 'Adempimenti per questo intervento'} ($fatti su ${elenco.length})', style: tema.textTheme.titleMedium),
        ScaricaTabella.mappe(titolo: 'Adempimenti della gestione informativa', elenco: elenco, colonne: {
          'Adempimento': 'nome',
          'Stato': (r) => stati[r['stato']],
          'Atto': 'estremi',
          'Data': 'data',
          'Persona': 'persona',
          'Nota': 'nota',
          'Documento': (r) => oggettoDi(r['documento'])['nome'],
          'Riferimento': 'riferimento',
        }),
      ]),
      if (widget.informativa == null) const Text('Servono prima di adottare la gestione informativa digitale, anche quando si sceglie di farlo senza obbligo.'),
      for (final a in elenco)
        Card(
          child: ListTile(
            key: ValueKey('adempimento-${a['codice']}'),
            leading: Icon(
              switch (a['stato']) {
                'fatto' => Icons.check_circle_outline,
                'in_corso' => Icons.timelapse,
                'non_dovuto' => Icons.remove_circle_outline,
                _ => Icons.radio_button_unchecked,
              },
              color: a['stato'] == 'fatto' ? Colors.green.shade800 : null,
              semanticLabel: stati[a['stato']],
            ),
            title: Text(testoDi(a['nome'])),
            subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text([
                stati[a['stato']] ?? '',
                testoDi(a['estremi']),
                if (a['data'] != null) formatData(a['data']),
                testoDi(a['persona']),
              ].where((x) => x.isNotEmpty).join(' · ')),
              if (testoDi(a['nota']).isNotEmpty) Text(testoDi(a['nota'])),
              Text(testoDi(a['riferimento']), style: tema.textTheme.bodySmall),
              Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
                if (a['documento'] != null) DocumentoInformativa(oggettoDi(a['documento'])),
                modifica(TextButton.icon(
                    onPressed: () => _documento(a),
                    icon: const Icon(Icons.upload_file, size: 18),
                    label: Text(a['documento'] == null ? 'Carica il documento' : 'Cambia documento'))),
              ]),
            ]),
            trailing: modifica(IconButton(tooltip: 'Modifica', icon: const Icon(Icons.edit_outlined), onPressed: () => _modifica(a))),
          ),
        ),
    ]);
  }
}
