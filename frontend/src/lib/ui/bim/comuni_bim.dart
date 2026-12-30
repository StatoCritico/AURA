import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import '../permessi.dart';

/// BIM: indirizzi, vocabolari e pezzi d'interfaccia comuni alle schede della voce (progettazione/aura_bim.md).
const percorsoBim = '/api/v1/bim';

typedef Riga = Map<String, dynamic>;

/// L'elenco di una risposta: l'elenco stesso, oppure la voce [chiave] (o l'unica voce elenco) dell'oggetto.
List<Riga> elencoDi(Object? r, [String? chiave]) {
  final Object? v = r is Map ? (r[chiave] ?? r['righe'] ?? r['elenco'] ?? r['voci']) : r;
  return [if (v is List) for (final x in v) if (x is Map) Map<String, dynamic>.from(x)];
}

/// L'oggetto di una risposta (vuoto se non lo è).
Riga oggettoDi(Object? r) => r is Map ? Map<String, dynamic>.from(r) : <String, dynamic>{};

/// Elenco di testi (o altro) scritto come tale; vuoto se manca.
List<Object?> vociDi(Object? v) => v is List ? v : const [];

String testoDi(Object? v) => '${v ?? ''}'.trim();

const disciplineBim = <String, String>{
  'architettonico': 'Architettonico',
  'strutturale': 'Strutturale',
  'impianti': 'Impianti (tutti)',
  'meccanico': 'Meccanico',
  'elettrico': 'Elettrico',
  'antincendio': 'Antincendio',
  'idrico': 'Idrico',
  'coordinato': 'Coordinato',
  'altro': 'Altro',
};

const fasiBim = <String, String>{
  'stato_di_fatto': 'Stato di fatto',
  'progetto': 'Progetto',
  'as_built': 'As built',
};

IconData iconaDisciplina(Object? d) => switch (d) {
      'architettonico' => Icons.architecture_outlined,
      'strutturale' => Icons.foundation_outlined,
      'impianti' => Icons.plumbing_outlined,
      'meccanico' => Icons.hvac_outlined,
      'elettrico' => Icons.electrical_services_outlined,
      'antincendio' => Icons.local_fire_department_outlined,
      'idrico' => Icons.water_drop_outlined,
      'coordinato' => Icons.hub_outlined,
      _ => Icons.view_in_ar_outlined,
    };

/// Byte in parole: «12,4 MB».
String dimensioneFile(Object? byte) {
  if (byte is! num) return '';
  var v = byte.toDouble();
  for (final u in ['byte', 'kB', 'MB']) {
    if (v < 1024) return u == 'byte' ? '${v.round()} byte' : '${_conVirgola(v)} $u';
    v /= 1024;
  }
  return '${_conVirgola(v)} GB';
}

String _conVirgola(double v) => v.toStringAsFixed(v < 100 ? 1 : 0).replaceAll('.', ',');

/// «2026-12-24T10:05:00» → «24/12/2026 10:05».
String dataOra(Object? iso) {
  final d = iso == null ? null : DateTime.tryParse('$iso')?.toLocal();
  if (d == null) return '';
  String due(int n) => '$n'.padLeft(2, '0');
  return '${due(d.day)}/${due(d.month)}/${d.year} ${due(d.hour)}:${due(d.minute)}';
}

/// Etichetta colorata piccola (stato, priorità...).
class EtichettaStato extends StatelessWidget {
  const EtichettaStato(this.testo, {super.key, this.colore, this.icona});

  final String testo;
  final Color? colore;
  final IconData? icona;

  @override
  Widget build(BuildContext context) {
    final c = colore ?? Theme.of(context).colorScheme.onSurfaceVariant;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: c.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: c.withValues(alpha: 0.5)),
      ),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icona != null) ...[Icon(icona, size: 14, color: c), const SizedBox(width: 4)],
        Flexible(child: Text(testo, style: TextStyle(color: c, fontSize: 12, fontWeight: FontWeight.w600))),
      ]),
    );
  }
}

/// Riquadro con icona, titolo, spiegazione e azioni: niente da mostrare, servizio spento, cosa fare.
class RiquadroAvviso extends StatelessWidget {
  const RiquadroAvviso({
    super.key,
    required this.icona,
    required this.titolo,
    this.righe = const [],
    this.azioni = const [],
    this.errore = false,
  });

  final IconData icona;
  final String titolo;
  final List<String> righe;
  final List<Widget> azioni;
  final bool errore;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                Icon(icona, size: 40, color: errore ? tema.colorScheme.error : tema.colorScheme.primary),
                const SizedBox(height: 12),
                Semantics(
                  liveRegion: true,
                  child: Text(titolo, style: tema.textTheme.titleMedium, textAlign: TextAlign.center),
                ),
                for (final r in righe) ...[
                  const SizedBox(height: 8),
                  Text(r, textAlign: TextAlign.center),
                ],
                if (azioni.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.center, children: azioni),
                ],
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// Scelta fra poche voci, compatta (filtri e moduli). [tutti]: prima voce senza valore (null).
class SceltaBim extends StatelessWidget {
  const SceltaBim({
    super.key,
    required this.etichetta,
    required this.valore,
    required this.voci,
    required this.onCambia,
    this.tutti,
    this.larghezza,
  });

  final String etichetta;
  final String? valore;
  final Map<String, String> voci;
  final ValueChanged<String?>? onCambia;
  final String? tutti;
  final double? larghezza;

  @override
  Widget build(BuildContext context) {
    // un valore che non è nell'elenco (vocabolario del server più ampio) si mostra com'è
    final tutte = {...voci, if (valore != null && valore!.isNotEmpty && !voci.containsKey(valore)) valore!: valore!};
    final campo = DropdownButtonFormField<String?>(
      key: ValueKey('$etichetta-$valore-${tutte.length}'),
      initialValue: valore == null || valore!.isEmpty ? null : valore,
      isExpanded: true,
      decoration: InputDecoration(labelText: etichetta, isDense: true),
      items: [
        if (tutti != null) DropdownMenuItem<String?>(value: null, child: Text(tutti!, overflow: TextOverflow.ellipsis)),
        for (final v in tutte.entries)
          DropdownMenuItem<String?>(value: v.key, child: Text(v.value, overflow: TextOverflow.ellipsis)),
      ],
      onChanged: onCambia,
    );
    return larghezza == null ? campo : SizedBox(width: larghezza, child: campo);
  }
}

/// Finestra dei moduli di BIM: a tutto schermo sul telefono, altrimenti larga [larghezza]. [salva] null: sola lettura.
/// La finestra si chiude con `true` quando il salvataggio riesce; altrimenti mostra l'errore e resta aperta.
Future<bool> apriModulo(
  BuildContext context, {
  required String titolo,
  required Widget Function(BuildContext context, StateSetter aggiorna) contenuto,
  Future<void> Function()? salva,
  String etichettaSalva = 'Salva',
  double larghezza = 560,
  List<Widget> Function(BuildContext context)? azioni,
}) async {
  final esito = await showDialog<bool>(
    context: context,
    builder: (c) => PointerInterceptor(
      child: _Modulo(
        titolo: titolo,
        contenuto: contenuto,
        salva: salva,
        etichettaSalva: etichettaSalva,
        larghezza: larghezza,
        azioni: azioni,
      ),
    ),
  );
  return esito ?? false;
}

class _Modulo extends StatefulWidget {
  const _Modulo({
    required this.titolo,
    required this.contenuto,
    required this.salva,
    required this.etichettaSalva,
    required this.larghezza,
    this.azioni,
  });

  final String titolo;
  final Widget Function(BuildContext, StateSetter) contenuto;
  final Future<void> Function()? salva;
  final String etichettaSalva;
  final double larghezza;
  final List<Widget> Function(BuildContext context)? azioni;

  @override
  State<_Modulo> createState() => _ModuloState();
}

class _ModuloState extends State<_Modulo> {
  String? _errore;
  bool _inCorso = false;

  Future<void> _salva() async {
    final riuscito = await salvaDallaFinestra(context, widget.salva, (e, s) => setState(() {
          _errore = e;
          _inCorso = s;
        }));
    if (riuscito && mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final telefono = MediaQuery.sizeOf(context).width < 600;
    final corpo = Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        child: Row(children: [
          Expanded(child: Text(widget.titolo, style: tema.textTheme.titleLarge)),
          IconButton(
            tooltip: 'Chiudi',
            icon: const Icon(Icons.close),
            onPressed: _inCorso ? null : () => Navigator.pop(context, false),
          ),
        ]),
      ),
      const Divider(height: 1),
      Flexible(
        fit: telefono ? FlexFit.tight : FlexFit.loose,
        child: SingleChildScrollView(padding: const EdgeInsets.all(16), child: widget.contenuto(context, setState)),
      ),
      if (_errore != null)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error))),
        ),
      const Divider(height: 1),
      Padding(
        padding: const EdgeInsets.all(12),
        child: Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: [
          ...?widget.azioni?.call(context),
          TextButton(
            onPressed: _inCorso ? null : () => Navigator.pop(context, false),
            child: Text(widget.salva == null ? 'Chiudi' : 'Annulla'),
          ),
          if (widget.salva != null)
            FilledButton(
              key: const ValueKey('modulo-salva'),
              onPressed: _inCorso ? null : _salva,
              child: Text(_inCorso ? 'Attendi…' : widget.etichettaSalva),
            ),
        ]),
      ),
    ]);
    if (telefono) return Dialog.fullscreen(child: SafeArea(child: corpo));
    return Dialog(child: ConstrainedBox(constraints: BoxConstraints(maxWidth: widget.larghezza), child: corpo));
  }
}

/// Sceglie una sola voce da un elenco lungo chiesto al server mentre si scrive.
Future<Riga?> cercaVoce(
  BuildContext context, {
  required String titolo,
  required String suggerimento,
  required Future<List<Riga>> Function(String q) cerca,
  required (String, String) Function(Riga) testo,
}) =>
    showDialog<Riga>(
      context: context,
      builder: (_) => PointerInterceptor(
        child: _CercaVoce(titolo: titolo, suggerimento: suggerimento, cerca: cerca, testo: testo),
      ),
    );

class _CercaVoce extends StatefulWidget {
  const _CercaVoce({required this.titolo, required this.suggerimento, required this.cerca, required this.testo});

  final String titolo;
  final String suggerimento;
  final Future<List<Riga>> Function(String q) cerca;
  final (String, String) Function(Riga) testo;

  @override
  State<_CercaVoce> createState() => _CercaVoceState();
}

class _CercaVoceState extends State<_CercaVoce> {
  final _q = TextEditingController();
  late Future<List<Riga>> _voci = widget.cerca('');

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  void _cerca() => setState(() {
        _voci = widget.cerca(_q.text.trim());
      });

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        insetPadding: const EdgeInsets.all(16),
        content: SizedBox(
          width: 520,
          height: 420,
          child: Column(children: [
            TextField(
              controller: _q,
              autofocus: true,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _cerca(),
              decoration: InputDecoration(
                labelText: widget.suggerimento,
                isDense: true,
                suffixIcon: IconButton(tooltip: 'Cerca', icon: const Icon(Icons.search), onPressed: _cerca),
              ),
            ),
            const SizedBox(height: 8),
            Expanded(
              child: Caricamento<List<Riga>>(
                future: _voci,
                riprova: _cerca,
                builder: (context, voci) => voci.isEmpty
                    ? const Center(child: Text('Nessuna voce trovata.'))
                    : ListView.builder(
                        itemCount: voci.length,
                        itemBuilder: (context, i) {
                          final (sopra, sotto) = widget.testo(voci[i]);
                          return ListTile(
                            title: Text(sopra),
                            subtitle: sotto.isEmpty ? null : Text(sotto),
                            onTap: () => Navigator.pop(context, voci[i]),
                          );
                        },
                      ),
              ),
            ),
          ]),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
      );
}

/// Pulsante di scaricamento (attivo solo con «Usa»: esportare è un'azione).
class PulsanteScarica extends StatelessWidget {
  const PulsanteScarica({super.key, required this.voci, required this.onScelta, this.testo = 'Esporta'});

  final Map<String, String> voci;
  final ValueChanged<String> onScelta;
  final String testo;

  @override
  Widget build(BuildContext context) => AzioneModifica(
        child: PopupMenuButton<String>(
          tooltip: testo,
          onSelected: onScelta,
          itemBuilder: (_) => [
            for (final v in voci.entries)
              voceMenu(v.key, v.value),
          ],
          child: IgnorePointer(
            child: OutlinedButton.icon(onPressed: () {}, icon: const Icon(Icons.download_outlined), label: Text(testo)),
          ),
        ),
      );
}

/// Voce di un menu che si apre sopra il modello: tutta l'area riceve il tocco (non l'iframe) e il testo ha il margine degli altri menu.
PopupMenuItem<T> voceMenu<T>(T valore, String testo) => PopupMenuItem(
      value: valore,
      padding: EdgeInsets.zero,
      child: VoceSopraIframe(
        child: ListTile(dense: true, contentPadding: const EdgeInsets.symmetric(horizontal: 16), title: Text(testo)),
      ),
    );

/// «1 tavola», «3 tavole».
String conta(Object? n, String uno, String molti) => '${n ?? 0} ${n == 1 ? uno : molti}';
