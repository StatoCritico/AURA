import 'dart:convert';

import 'package:flutter/material.dart';

import '../comuni.dart';
import 'comuni_bim.dart';

const _regole = <String, String>{
  'cifre': 'Cifre',
  'lettere': 'Lettere maiuscole',
  'alfanumerico': 'Lettere maiuscole o cifre',
  'elenco': 'Un valore dell\'elenco',
  'categoria': 'Categoria dell\'ontologia',
  'piano': 'Piano (lettera e cifre)',
};
const _significati = <String, String>{
  'ambito': 'Ambito',
  'sede': 'Sede',
  'blocco': 'Blocco o edificio',
  'piano': 'Piano',
  'vano': 'Vano',
  'categoria': 'Categoria',
  'numero': 'Numero',
};
const _campi = <String, String>{'nome': 'Nome', 'codice': 'Tag', 'nome_lungo': 'LongName', 'tipo': 'Tipo', 'pset': 'Una proprietà di un Pset'};
const _unico = <String, String>{'modello': 'nel modello', 'sede': 'in tutti i modelli della sede', 'no': 'non si controlla'};

/// Formati dei codici, dove stanno nel modello e nomi dei piani. Li cambia chi ha «Usa» su BIM → Configurazione; chiunque
/// veda la scheda prova un codice.
class FormatiCodici extends StatefulWidget {
  const FormatiCodici({super.key, required this.dati, required this.suCambio});

  final Riga dati;
  final ValueChanged<Riga> suCambio;

  @override
  State<FormatiCodici> createState() => _FormatiCodiciState();
}

class _FormatiCodiciState extends State<FormatiCodici> {
  Riga get _config => oggettoDi(widget.dati['config']);
  bool get _modificabile => widget.dati['configurabile'] == true;

  /// Una copia da modificare: finché il server non la accetta resta quella di prima.
  Riga _copia() => oggettoDi(jsonDecode(jsonEncode(_config)));

  Future<void> _salva(Riga config) async =>
      widget.suCambio(oggettoDi(await apiDi(context).put('$percorsoBim/codici', {'config': config})));

  Future<void> _salvaSubito(Riga config) async {
    try {
      await _salva(config);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _esempio() async {
    if (await conferma(context, 'Partire dall\'esempio?', 'È inventato: serve per vedere come si scrivono formati e regole, poi si corregge.')) {
      await _salvaSubito(oggettoDi(widget.dati['esempio']));
    }
  }

  Future<void> _formato([int? i]) async {
    final config = _copia();
    final formati = elencoDi(config['formati']);
    final f = i == null ? <String, dynamic>{'nome': '', 'segmenti': [_segmentoNuovo()]} : formati[i];
    final prima = testoDi(f['nome']);
    await apriModulo(
      context,
      titolo: i == null ? 'Formato nuovo' : 'Formato «$prima»',
      larghezza: 760,
      contenuto: (context, aggiorna) => ModuloFormato(formato: f),
      salva: () async {
        if (i == null) formati.add(f);
        // le regole seguono il nome nuovo
        final regole = elencoDi(config['regole']);
        for (final r in regole) {
          r['formati'] = [for (final n in vociDi(r['formati'])) n == prima && i != null ? testoDi(f['nome']) : n];
        }
        try {
          await _salva({...config, 'formati': formati, 'regole': regole});
        } catch (_) {
          if (i == null) formati.remove(f);
          rethrow;
        }
      },
    );
  }

  Future<void> _togliFormato(int i) async {
    final config = _copia();
    final formati = elencoDi(config['formati']);
    if (!await conferma(context, 'Eliminare il formato «${formati[i]['nome']}»?', 'Le regole che lo usano vanno corrette prima.')) return;
    await _salvaSubito({...config, 'formati': formati..removeAt(i)});
  }

  Future<void> _regola([int? i]) async {
    final config = _copia();
    final regole = elencoDi(config['regole']);
    final r = i == null
        ? <String, dynamic>{'tipo': 'locali', 'classi': <String>['IfcSpace'], 'campo': 'nome', 'parte': 'tutto', 'formati': <String>[], 'obbligatorio': true, 'unico': 'modello'}
        : regole[i];
    final nomi = [for (final f in elencoDi(config['formati'])) testoDi(f['nome'])];
    await apriModulo(
      context,
      titolo: i == null ? 'Regola nuova' : 'Regola ${i + 1}',
      contenuto: (context, aggiorna) {
        final campo = testoDi(r['campo']);
        final scelti = {for (final n in vociDi(r['formati'])) '$n'};
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SceltaBim(etichetta: 'Che cosa sono', valore: r['tipo'] as String?, voci: const {'locali': 'Locali', 'asset': 'Asset'}, onCambia: (v) => aggiorna(() => r['tipo'] = v)),
          const SizedBox(height: 12),
          TextFormField(
            initialValue: vociDi(r['classi']).join(', '),
            onChanged: (v) => r['classi'] = [for (final c in v.split(',')) if (c.trim().isNotEmpty) c.trim()],
            decoration: const InputDecoration(
              labelText: 'Classi IFC, separate da virgola',
              helperText: 'Valgono anche per le sottoclassi. Se più regole vanno bene vince la classe più vicina.',
              helperMaxLines: 3,
              isDense: true,
            ),
          ),
          const SizedBox(height: 12),
          SceltaBim(
            etichetta: 'Dove sta il codice',
            valore: campo.startsWith('pset.') ? 'pset' : campo,
            voci: _campi,
            onCambia: (v) => aggiorna(() => r['campo'] = v == 'pset' ? 'pset.' : v),
          ),
          if (campo.startsWith('pset.'))
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: TextFormField(
                initialValue: campo.substring(5),
                onChanged: (v) => r['campo'] = 'pset.${v.trim()}',
                decoration: const InputDecoration(labelText: 'NomePset.Proprietà (* al posto del Pset = in tutti)', isDense: true),
              ),
            ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Solo la prima parola'),
            subtitle: const Text('Se dopo il codice c\'è una descrizione'),
            value: r['parte'] == 'prima_parola',
            onChanged: (v) => aggiorna(() => r['parte'] = v ? 'prima_parola' : 'tutto'),
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Obbligatorio'),
            subtitle: const Text('Un elemento senza codice è un problema da segnalare'),
            value: r['obbligatorio'] != false,
            onChanged: (v) => aggiorna(() => r['obbligatorio'] = v),
          ),
          SceltaBim(etichetta: 'Il codice non si ripete', valore: testoDi(r['unico']), voci: _unico, onCambia: (v) => aggiorna(() => r['unico'] = v)),
          const SizedBox(height: 12),
          Text('Formati ammessi', style: Theme.of(context).textTheme.titleSmall),
          if (nomi.isEmpty) const Text('Definisci prima almeno un formato.'),
          for (final n in nomi)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              title: Text(n),
              value: scelti.contains(n),
              onChanged: (v) => aggiorna(() => r['formati'] = [for (final x in nomi) if (x == n ? v == true : scelti.contains(x)) x]),
            ),
        ]);
      },
      salva: () => _salva({...config, 'regole': [...regole, if (i == null) r]}),
    );
  }

  Future<void> _togliRegola(int i) async {
    final config = _copia();
    if (!await conferma(context, 'Eliminare la regola ${i + 1}?', 'I codici di queste classi non si controlleranno più.')) return;
    await _salvaSubito({...config, 'regole': elencoDi(config['regole'])..removeAt(i)});
  }

  Future<void> _piani() async {
    final config = _copia();
    var testo = [for (final p in elencoDi(config['piani'])) '${p['codice']} = ${vociDi(p['nomi']).join('; ')}'].join('\n');
    await apriModulo(
      context,
      titolo: 'Nomi dei piani',
      contenuto: (context, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Una riga per piano: il codice, «=» e i nomi usati nei modelli, separati da «;». Servono solo per i nomi che AURA non '
            'capisce da sola: «Piano primo», «2° piano», «Copertura» li riconosce già.'),
        const SizedBox(height: 12),
        TextFormField(
          key: const ValueKey('codici-piani'),
          initialValue: testo,
          onChanged: (v) => testo = v,
          minLines: 6,
          maxLines: 14,
          decoration: const InputDecoration(hintText: 'P00 = Livello 0; Quota +0.00', border: OutlineInputBorder()),
        ),
      ]),
      salva: () {
        final piani = <Riga>[];
        for (final riga in testo.split('\n')) {
          if (riga.trim().isEmpty) continue;
          final i = riga.indexOf('=');
          final nomi = [for (final n in (i < 0 ? '' : riga.substring(i + 1)).split(';')) if (n.trim().isNotEmpty) n.trim()];
          if (i < 1 || nomi.isEmpty) throw 'Riga da correggere: «${riga.trim()}». Serve: codice = nome; altro nome.';
          piani.add({'codice': riga.substring(0, i).trim(), 'nomi': nomi});
        }
        return _salva({...config, 'piani': piani});
      },
    );
  }

  Widget _azioni(VoidCallback modifica, VoidCallback elimina) => _modificabile
      ? Row(mainAxisSize: MainAxisSize.min, children: [
          IconButton(tooltip: 'Modifica', icon: const Icon(Icons.edit_outlined, size: 20), onPressed: modifica),
          IconButton(tooltip: 'Elimina', icon: const IconaElimina(size: 20), onPressed: elimina),
        ])
      : const SizedBox.shrink();

  Widget _titolo(String t, {String? pulsante, VoidCallback? azione}) => Padding(
        padding: const EdgeInsets.only(top: 16),
        child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text(t, style: Theme.of(context).textTheme.titleSmall),
          if (_modificabile && azione != null)
            TextButton.icon(key: ValueKey('codici-$pulsante'), onPressed: azione, icon: const Icon(Icons.edit_note, size: 18), label: Text(pulsante!)),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final formati = elencoDi(_config['formati']), regole = elencoDi(_config['regole']), piani = elencoDi(_config['piani']);
    return ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 24), children: [
      if (formati.isEmpty)
        Text(_modificabile
            ? 'Descrivi come sono fatti i codici dell\'ente, segmento per segmento, e dove stanno negli elementi del modello.'
            : 'I formati dei codici non sono ancora configurati. Li imposta chi può modificare BIM → Configurazione.')
      else ...[
        Text('Prova un codice', style: Theme.of(context).textTheme.titleSmall),
        const ProvaCodice(),
      ],
      for (final a in vociDi(widget.dati['avvisi']))
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(Icons.info_outline, size: 18, color: Theme.of(context).colorScheme.primary),
            const SizedBox(width: 8),
            Expanded(child: Text('$a', style: Theme.of(context).textTheme.bodySmall)),
          ]),
        ),
      if (_modificabile && formati.isEmpty && regole.isEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: Padding(
            padding: const EdgeInsets.only(top: 12),
            child: FilledButton.tonal(key: const ValueKey('codici-esempio'), onPressed: _esempio, child: const Text('Parti dall\'esempio')),
          ),
        ),
      _titolo('Formati', pulsante: 'Nuovo formato', azione: _formato),
      for (final (i, f) in formati.indexed)
        ListTile(
          key: ValueKey('formato-$i'),
          contentPadding: EdgeInsets.zero,
          title: Text(testoDi(f['nome'])),
          subtitle: Text([
            [for (final s in elencoDi(f['segmenti'])) '${s['nome']}${testoDi(s['separatori']).isEmpty ? '' : ' ${testoDi(s['separatori']).split('').join(' o ')}'}'].join(' '),
            if (vociDi(f['categorie']).isNotEmpty) 'solo ${vociDi(f['categorie']).join(', ')}',
          ].join(' · ')),
          trailing: _azioni(() => _formato(i), () => _togliFormato(i)),
        ),
      if (formati.isNotEmpty) _titolo('Dove sta il codice', pulsante: 'Nuova regola', azione: _regola),
      for (final (i, r) in regole.indexed)
        ListTile(
          key: ValueKey('regola-$i'),
          contentPadding: EdgeInsets.zero,
          title: Text('${r['tipo'] == 'locali' ? 'Locali' : 'Asset'}: ${vociDi(r['classi']).join(', ')}'),
          subtitle: Text([
            'in ${_campi[r['campo']] ?? testoDi(r['campo']).replaceFirst('pset.', '')}',
            vociDi(r['formati']).join(' oppure '),
            r['obbligatorio'] == true ? 'obbligatorio' : 'facoltativo',
            'ripetizioni: ${_unico[r['unico']] ?? ''}',
          ].join(' · ')),
          trailing: _azioni(() => _regola(i), () => _togliRegola(i)),
        ),
      if (formati.isNotEmpty) _titolo('Nomi dei piani', pulsante: 'Associa i piani', azione: _piani),
      for (final p in piani) Text('${p['codice']} = ${vociDi(p['nomi']).join('; ')}'),
    ]);
  }
}

Riga _segmentoNuovo() => {'nome': '', 'regola': 'cifre', 'minimo': 1, 'massimo': 1, 'separatori': '-', 'significato': null, 'facoltativo': false};

/// I segmenti di un formato, da modificare sul posto in [formato], con la prova di un codice sulla bozza.
class ModuloFormato extends StatefulWidget {
  const ModuloFormato({super.key, required this.formato});

  final Riga formato;

  @override
  State<ModuloFormato> createState() => _ModuloFormatoState();
}

class _ModuloFormatoState extends State<ModuloFormato> {
  late final List<Riga> _segmenti = elencoDi(widget.formato['segmenti']);

  void _cambia(VoidCallback f) => setState(() {
        f();
        widget.formato['segmenti'] = _segmenti;
      });

  @override
  void initState() {
    super.initState();
    widget.formato['segmenti'] = _segmenti;
  }

  Widget _testo(Riga s, String k, String etichetta, {double larghezza = 150, Object? Function(String)? leggi, String? valore}) => SizedBox(
        width: larghezza,
        child: TextFormField(
          initialValue: valore ?? testoDi(s[k]),
          onChanged: (v) => s[k] = leggi == null ? v : leggi(v),
          decoration: InputDecoration(labelText: etichetta, isDense: true),
        ),
      );

  /// Le lettere dei piani di un tipo: «P» → fuori terra.
  Widget _lettere(Riga s, String tipo, String etichetta) {
    final lettere = oggettoDi(s['lettere']);
    return SizedBox(
      width: 150,
      child: TextFormField(
        initialValue: [for (final l in lettere.entries) if (l.value == tipo) l.key].join(' '),
        onChanged: (v) => s['lettere'] = {
          for (final l in oggettoDi(s['lettere']).entries) if (l.value != tipo) l.key: l.value,
          for (final c in v.toUpperCase().split(RegExp('[ ,]+'))) if (c.isNotEmpty) c: tipo,
        },
        decoration: InputDecoration(labelText: etichetta, isDense: true),
      ),
    );
  }

  Widget _segmento(int i) {
    final s = _segmenti[i];
    final regola = testoDi(s['regola']);
    Object? numero(String v) => int.tryParse(v.trim()) ?? v;
    return Card(
      key: ObjectKey(s),
      margin: const EdgeInsets.only(top: 8),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(child: Text('Segmento ${i + 1}', style: Theme.of(context).textTheme.labelLarge)),
            IconButton(tooltip: 'Sposta prima', icon: const Icon(Icons.arrow_upward, size: 18), onPressed: i == 0 ? null : () => _cambia(() => _segmenti.insert(i - 1, _segmenti.removeAt(i)))),
            IconButton(tooltip: 'Togli', icon: const Icon(Icons.close, size: 18), onPressed: _segmenti.length == 1 ? null : () => _cambia(() => _segmenti.removeAt(i))),
          ]),
          Wrap(spacing: 12, runSpacing: 12, children: [
            _testo(s, 'nome', 'Nome'),
            SceltaBim(
              etichetta: 'Che cosa contiene',
              valore: regola,
              voci: _regole,
              larghezza: 240,
              onCambia: (v) => _cambia(() {
                s['regola'] = v;
                if (v == 'piano') {
                  s['lettere'] ??= {'P': 'fuori_terra', 'I': 'interrato', 'T': 'copertura'};
                  s['finali'] ??= '05';
                  s['minimo'] = s['massimo'] = 3;
                }
                s['minimo'] ??= 1;
                s['massimo'] ??= s['minimo'];
              }),
            ),
            if (regola == 'elenco')
              _testo(s, 'valori', 'Valori, separati da virgola', larghezza: 260, valore: vociDi(s['valori']).join(', '),
                  leggi: (v) => [for (final x in v.split(',')) if (x.trim().isNotEmpty) x.trim()])
            else ...[
              _testo(s, 'minimo', 'Caratteri, da', larghezza: 110, leggi: numero),
              _testo(s, 'massimo', 'a', larghezza: 110, leggi: numero),
            ],
            if (regola == 'piano') ...[
              _lettere(s, 'fuori_terra', 'Lettere fuori terra'),
              _lettere(s, 'interrato', 'Lettere interrati'),
              _lettere(s, 'copertura', 'Lettere copertura'),
              _testo(s, 'finali', 'Ultima cifra ammessa'),
            ] else if (regola != 'categoria')
              SceltaBim(
                etichetta: 'Significato',
                valore: s['significato'] as String?,
                voci: {..._significati}..removeWhere((k, _) => k == 'piano' || k == 'categoria'),
                tutti: '(nessuno)',
                larghezza: 170,
                onCambia: (v) => _cambia(() => s['significato'] = v),
              ),
            if (regola == 'cifre') _testo(s, 'ultimo', 'Ultimo carattere: anche', larghezza: 190),
            _testo(s, 'separatori', 'Separatori dopo (- _ . /)', larghezza: 190),
          ]),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            dense: true,
            title: const Text('Facoltativo'),
            value: s['facoltativo'] == true,
            onChanged: (v) => _cambia(() => s['facoltativo'] = v == true),
          ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final f = widget.formato;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      TextFormField(
        key: const ValueKey('formato-nome'),
        initialValue: testoDi(f['nome']),
        onChanged: (v) => f['nome'] = v.trim(),
        decoration: const InputDecoration(labelText: 'Nome del formato', isDense: true),
      ),
      const SizedBox(height: 12),
      TextFormField(
        initialValue: vociDi(f['categorie']).join(', '),
        onChanged: (v) => f['categorie'] = [for (final c in v.split(',')) if (c.trim().isNotEmpty) c.trim()],
        decoration: const InputDecoration(labelText: 'Solo per le categorie (vuoto = tutte)', isDense: true),
      ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('Ammetti anche le minuscole'),
        value: f['ignora_maiuscole'] == true,
        onChanged: (v) => setState(() => f['ignora_maiuscole'] = v == true),
      ),
      for (var i = 0; i < _segmenti.length; i++) _segmento(i),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          key: const ValueKey('formato-segmento'),
          onPressed: () => _cambia(() => _segmenti.add(_segmentoNuovo())),
          icon: const Icon(Icons.add),
          label: const Text('Aggiungi un segmento'),
        ),
      ),
      const Divider(),
      Text('Prova subito un codice con questo formato', style: Theme.of(context).textTheme.titleSmall),
      ProvaCodice(bozza: () => {'formati': [f], 'regole': <Object>[], 'piani': <Object>[]}),
    ]);
  }
}

/// Un codice letto segmento per segmento: dice dove e perché non va bene. Con [bozza] si prova una configurazione non salvata.
class ProvaCodice extends StatefulWidget {
  const ProvaCodice({super.key, this.bozza});

  final Riga Function()? bozza;

  @override
  State<ProvaCodice> createState() => _ProvaCodiceState();
}

class _ProvaCodiceState extends State<ProvaCodice> {
  final _q = TextEditingController();
  Riga? _esito;
  String? _errore;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _prova() async {
    try {
      final r = oggettoDi(await apiDi(context).post('$percorsoBim/codici/prova', {'codice': _q.text.trim(), if (widget.bozza != null) 'config': widget.bozza!()}));
      if (mounted) {
        setState(() {
          _esito = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _esito = null;
          _errore = '$e';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final r = elencoDi(_esito?['prove']).firstOrNull;
    final letti = elencoDi(r?['segmenti']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      TextField(
        key: const ValueKey('codici-prova'),
        controller: _q,
        onSubmitted: (_) => _prova(),
        decoration: InputDecoration(
          hintText: 'Scrivi un codice',
          suffixIcon: IconButton(key: const ValueKey('codici-prova-vai'), tooltip: 'Prova', icon: const Icon(Icons.play_arrow), onPressed: _prova),
        ),
      ),
      if (_errore != null) Padding(padding: const EdgeInsets.only(top: 6), child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error))),
      if (r != null) ...[
        const SizedBox(height: 6),
        Semantics(
          liveRegion: true,
          child: Text(
            r['valido'] == true ? 'Va bene: formato «${r['formato']}».' : '${r['segmento']}: ${r['motivo']} (formato «${r['formato']}»).',
            key: const ValueKey('codici-prova-esito'),
            style: TextStyle(color: r['valido'] == true ? Colors.green.shade800 : tema.colorScheme.error, fontWeight: FontWeight.w600),
          ),
        ),
        for (final (i, a) in elencoDi(r['attesi']).indexed)
          Text(
            '${a['nome']}: ${i < letti.length && testoDi(letti[i]['testo']).isNotEmpty ? '${letti[i]['testo']} ✓' : a['nome'] == r['segmento'] ? '✗ ${a['regola']}' : a['regola']}',
            style: tema.textTheme.bodySmall,
          ),
      ],
    ]);
  }
}
