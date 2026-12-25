import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/scheda_singola.dart';
import '../permessi.dart';

const percorsoManutenzione = '/api/v1/manutenzione';

/// Voci del menu dei registri (common/gruppi.py) per il permesso delle finestre aperte da un'altra scheda:
/// "manutenzione.inail" → ("manutenzione", "INAIL").
const etichetteSchede = <String, (String, String)>{
  'manutenzione.nuovi_impianti': ('manutenzione', 'Nuovi impianti'),
  'manutenzione.autorizzazioni': ('manutenzione', 'Autorizzazioni'),
  'manutenzione.ascensori': ('manutenzione', 'Ascensori'),
  'manutenzione.terra': ('manutenzione', 'Impianti di terra'),
  'manutenzione.atex': ('manutenzione', 'ATEX'),
  'manutenzione.registro_eventi': ('manutenzione', 'Registro eventi'),
  'manutenzione.referenti': ('manutenzione', 'Referenti'),
  'manutenzione.illum': ('manutenzione', 'Illuminazione di emergenza'),
  'manutenzione.irai': ('manutenzione', 'Rivelazione incendi (IRAI)'),
  'manutenzione.quadri': ('manutenzione', 'Quadri elettrici'),
  'manutenzione.scariche_atm': ('manutenzione', 'Scariche atmosferiche'),
  'manutenzione.ups_ge': ('manutenzione', 'UPS e gruppi elettrogeni'),
  'manutenzione.inail': ('manutenzione', 'INAIL'),
  'manutenzione.ped': ('manutenzione', 'PED'),
  'manutenzione.sollevamento': ('manutenzione', 'Apparecchi di sollevamento'),
  'manutenzione.criter': ('manutenzione', 'CRITER'),
  'manutenzione.fgas': ('manutenzione', 'F-gas'),
  'manutenzione.uta': ('manutenzione', 'UTA'),
  'manutenzione.locali_medici': ('manutenzione', 'Locali medici'),
  'manutenzione.acqua': ('manutenzione', 'Acque a uso umano'),
  'energia.cabine_depositi': ('energia', 'Cabine e depositi'),
};

/// Apre il fascicolo di una sede (o di un suo padiglione) dalle schede Sedi e Padiglioni: doppio clic su una riga.
class ApriFascicolo extends InheritedWidget {
  const ApriFascicolo({super.key, required this.apri, required super.child});

  final void Function(int sede, {int? padiglione}) apri;

  /// null se la pagina non è dentro Manutenzione o se il fascicolo non si vede.
  static void Function(int sede, {int? padiglione})? di(BuildContext context) =>
      context.getInheritedWidgetOfExactType<ApriFascicolo>()?.apri;

  @override
  bool updateShouldNotify(ApriFascicolo vecchio) => false;
}

/// «1,2 MB».
String dimensione(Object? byte) {
  final n = (byte as num?)?.toDouble() ?? 0;
  if (n < 1024) return '${n.toInt()} byte';
  if (n < 1024 * 1024) return '${(n / 1024).round()} kB';
  return '${(n / 1024 / 1024).toStringAsFixed(1).replaceAll('.', ',')} MB';
}

/// Apre la scheda singola di una riga di un registro in una finestra (dallo stato della sede, dal fascicolo, da un
/// adempimento), senza cambiare pagina. [scheda]: voce del menu del registro, per il suo permesso. Si chiude con la X.
Future<void> apriRigaRegistro(BuildContext context, {required String tabella, required int id, String titolo = '', String? scheda}) {
  NavigatorePatrimonio? navigatore;
  try {
    navigatore = context.read<NavigatorePatrimonio>();
  } on ProviderNotFoundException {
    navigatore = null; // pagina senza navigazione del Patrimonio (es. la scheda del contratto)
  }
  final voce = etichetteSchede[scheda];
  Widget riga = _RigaInFinestra(tabella: tabella, id: id, titolo: titolo, navigatore: navigatore);
  if (voce != null) riga = PermessoScheda.di(context, voce.$1, voce.$2, child: riga);
  return showDialog<void>(
    context: context,
    builder: (c) => PointerInterceptor(
      child: Dialog(
        insetPadding: const EdgeInsets.all(16),
        child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 1100, maxHeight: 900), child: riga),
      ),
    ),
  );
}

class _RigaInFinestra extends StatefulWidget {
  const _RigaInFinestra({required this.tabella, required this.id, required this.titolo, this.navigatore});

  final String tabella;
  final int id;
  final String titolo;
  final NavigatorePatrimonio? navigatore;

  @override
  State<_RigaInFinestra> createState() => _RigaInFinestraState();
}

class _RigaInFinestraState extends State<_RigaInFinestra> {
  late int? _id = widget.id;
  late final NavigatorePatrimonio _nav = widget.navigatore ?? NavigatorePatrimonio();

  @override
  void dispose() {
    if (widget.navigatore == null) _nav.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<NavigatorePatrimonio>.value(
        value: _nav,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 8, 0),
            child: Row(children: [
              Expanded(child: Text(widget.titolo, style: Theme.of(context).textTheme.titleMedium)),
              IconButton(tooltip: 'Chiudi', onPressed: () => Navigator.pop(context), icon: const Icon(Icons.close)),
            ]),
          ),
          Expanded(child: SchedaSingola(tabella: widget.tabella, id: _id, onScegli: (id) => setState(() => _id = id))),
        ]),
      );
}

/// Casella di una data (gg/mm/aaaa) con il calendario; il testo va al server com'è, che lo controlla.
class CampoData extends StatelessWidget {
  const CampoData({super.key, required this.etichetta, required this.controllo, this.aiuto, this.onCambia, this.larghezza = 220});

  final String etichetta;
  final TextEditingController controllo;
  final String? aiuto;
  final VoidCallback? onCambia;
  final double larghezza;

  /// Il testo scritto in formato ISO, o null se è vuoto o non è una data.
  static String? iso(String testo) {
    final p = testo.trim().split('/');
    if (p.length != 3) return null;
    final (g, m, a) = (int.tryParse(p[0]), int.tryParse(p[1]), int.tryParse(p[2]));
    if (g == null || m == null || a == null || a < 1900) return null;
    final d = DateTime(a, m, g);
    return d.day == g && d.month == m ? isoData(d) : null;
  }

  @override
  Widget build(BuildContext context) => SizedBox(
        width: larghezza,
        child: TextField(
          controller: controllo,
          onChanged: (_) => onCambia?.call(),
          decoration: InputDecoration(
            labelText: etichetta,
            helperText: aiuto,
            helperMaxLines: 3,
            hintText: 'gg/mm/aaaa',
            isDense: true,
            border: const OutlineInputBorder(),
            suffixIcon: IconButton(
              tooltip: 'Scegli la data',
              icon: const Icon(Icons.calendar_month_outlined, size: 20),
              onPressed: () async {
                final d = await scegliData(context, daIso(iso(controllo.text)));
                if (d == null) return;
                controllo.text = formatData(isoData(d));
                onCambia?.call();
              },
            ),
          ),
        ),
      );
}

/// Scelta della sede con la ricerca (codice o denominazione).
class SceltaSede extends StatelessWidget {
  const SceltaSede({super.key, required this.sedi, required this.scelta, required this.onScelta, this.larghezza = 420, this.attiva = true});

  /// (id, etichetta), da `GET /patrimonio/sedi/voci`.
  final List<(int, String)> sedi;
  final int? scelta;
  final ValueChanged<int?> onScelta;
  final double larghezza;
  final bool attiva;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
        builder: (context, vincoli) => DropdownMenu<int>(
          key: ValueKey('scelta-sede-$scelta-${sedi.length}'),
          enabled: attiva,
          width: vincoli.maxWidth < larghezza ? vincoli.maxWidth : larghezza,
          initialSelection: scelta,
          label: const Text('Sede'),
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 360,
          dropdownMenuEntries: [for (final (id, e) in sedi) DropdownMenuEntry(value: id, label: e)],
          onSelected: onScelta,
        ),
      );
}
