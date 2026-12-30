import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show DatiAggiornabili, numeroItaliano;
import '../patrimonio/navigazione.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

const percorsoPrevenzione = '/api/v1/prevenzione-incendi';

/// Ogni tabella di Prev. incendi: la scheda della barra che la contiene e quella che ne decide il permesso (diverse
/// solo dentro «Attività soggette»). Le sottoschede si aprono da sole, vedi [SottoschedePI].
const schedaDellaTabella = <String, (String scheda, String permesso)>{
  'sedi_attivita_pi': ('Attività soggette', 'Attività soggette'),
  'pi_pratiche': ('Attività soggette', 'Attività soggette'),
  'pi_attivita': ('Attività soggette', 'Elenco DPR 151'),
  'pi_strutture': ('Adeguamento', 'Adeguamento'),
  'pi_lotti': ('Adeguamento', 'Adeguamento'),
  'pi_interventi': ('Adeguamento', 'Adeguamento'),
  'pi_incarichi': ('Adeguamento', 'Adeguamento'),
  'pi_sgsa': ('SGSA', 'SGSA'),
  'pi_addetti': ('SGSA', 'SGSA'),
  'pi_formazione': ('SGSA', 'SGSA'),
  'pi_piani_emergenza': ('SGSA', 'SGSA'),
  'pi_eventi': ('SGSA', 'SGSA'),
  'pi_finanziamenti': ('Programma e risorse', 'Programma e risorse'),
  'pi_stime': ('Programma e risorse', 'Programma e risorse'),
  'pi_spese_sgsa': ('Programma e risorse', 'Programma e risorse'),
  'pi_edizioni': ('Documento di strategia', 'Documento di strategia'),
  'pi_testi': ('Documento di strategia', 'Documento di strategia'),
  'pi_scadenze_legge': ('Riferimenti', 'Riferimenti'),
  'pi_riferimenti': ('Riferimenti', 'Riferimenti'),
  'pi_gruppo': ('Riferimenti', 'Riferimenti'),
};

/// Schede dei permessi che non sono nella barra di Prev. incendi: sono sottoschede di «Attività soggette».
const sottoschedeAttivita = {'Scadenze', 'Elenco DPR 151'};

/// Apre la riga [id] di [tabella] nella sua scheda; null (riga non cliccabile) fuori da Prev. incendi o se l'utente
/// non vede quella scheda.
VoidCallback? apriRiga(BuildContext context, String tabella, int? id) {
  final nav = context.read<NavigatorePatrimonio?>();
  if (nav == null || id == null || !vedeScheda(context, 'prevenzione_incendi', schedaDellaTabella[tabella]!.$2)) return null;
  return () => nav.vai(tabella, id: id);
}

/// Sottoscheda di una pagina di Prev. incendi. [tabelle]: quelle che mostra, per aprirla da un'altra pagina.
/// [permesso]: scheda dei permessi che la governa, se non è quella della pagina.
class SottoschedaPI {
  const SottoschedaPI(this.scheda, this.pagina, {this.tabelle = const [], this.permesso});

  final Scheda scheda;
  final List<String> tabelle;
  final String? permesso;
  final Widget Function(List<Scheda> schede, TabController controller) pagina;
}

/// Pagina divisa in sottoschede. Quando il [NavigatorePatrimonio] chiede una tabella porta alla sua sottoscheda; la
/// richiesta la consuma la griglia.
class SottoschedePI extends StatefulWidget {
  const SottoschedePI({super.key, required this.voci});

  final List<SottoschedaPI> voci;

  @override
  State<SottoschedePI> createState() => _SottoschedePIState();
}

class _SottoschedePIState extends State<SottoschedePI> with SingleTickerProviderStateMixin {
  late final List<SottoschedaPI> _voci;
  late final TabController _sotto;
  NavigatorePatrimonio? _nav;

  @override
  void initState() {
    super.initState();
    _voci = [
      for (final v in widget.voci)
        if (v.permesso == null || vedeScheda(context, 'prevenzione_incendi', v.permesso!)) v,
    ];
    _nav = context.read<NavigatorePatrimonio?>();
    final chiesta = _richiesta;
    _sotto = TabController(
        length: _voci.length, vsync: this, animationDuration: Duration.zero, initialIndex: chiesta < 0 ? 0 : chiesta);
    _nav?.addListener(_ascolta);
  }

  int get _richiesta => _voci.indexWhere((v) => v.tabelle.contains(_nav?.richiesta?.pagina));

  void _ascolta() {
    final i = _richiesta;
    if (i >= 0 && i != _sotto.index) _sotto.animateTo(i);
  }

  @override
  void dispose() {
    _nav?.removeListener(_ascolta);
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [for (final v in _voci) v.scheda];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      for (final v in _voci)
        v.permesso == null
            ? v.pagina(schede, _sotto)
            : PermessoScheda.di(context, 'prevenzione_incendi', v.permesso!, child: v.pagina(schede, _sotto)),
    ]);
  }
}

/// Sottoscheda senza griglia: la riga delle sottoschede e sotto il contenuto.
class PaginaConSchede extends StatelessWidget {
  const PaginaConSchede({super.key, required this.schede, required this.controller, required this.child});

  final List<Scheda> schede;
  final TabController controller;
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: controller),
        Expanded(child: child),
      ]);
}

/// Riepilogo sopra una griglia, letto dal server e con «Aggiorna».
class RiepilogoPI extends StatelessWidget {
  const RiepilogoPI({super.key, required this.carica, required this.contenuto});

  final Future<Map<String, dynamic>> Function() carica;
  final List<Widget> Function(BuildContext context, Map<String, dynamic> dati) contenuto;

  @override
  Widget build(BuildContext context) => DatiAggiornabili(
        carica: carica,
        mostra: (context, d, aggiorna) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: contenuto(context, d))),
          aggiorna,
        ]),
      );
}

String euro(Object? v) => v is num ? '${numeroItaliano(v)} €' : '–';

Color coloreAvviso(BuildContext context) =>
    Theme.of(context).brightness == Brightness.dark ? Colors.orange.shade300 : Colors.orange.shade900;

/// «tra 12 giorni», «oggi», «scaduta da 3 giorni».
String traGiorni(int g, {String scaduta = 'scaduta'}) => switch (g) {
      0 => 'oggi',
      1 => 'domani',
      -1 => '$scaduta ieri',
      < 0 => '$scaduta da ${-g} giorni',
      _ => 'tra $g giorni',
    };

/// Riga di testo; con [onTap] apre l'elemento di cui parla.
class RigaApribile extends StatelessWidget {
  const RigaApribile(this.testo, {super.key, this.onTap, this.colore, this.icona});

  final String testo;
  final VoidCallback? onTap;
  final Color? colore;
  final IconData? icona;

  @override
  Widget build(BuildContext context) {
    final riga = Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (icona != null) ...[Icon(icona, size: 18, color: colore), const SizedBox(width: 6)],
        Expanded(
          child: Text(testo, style: TextStyle(color: colore, decoration: onTap == null ? null : TextDecoration.underline)),
        ),
      ]),
    );
    return onTap == null ? riga : InkWell(onTap: onTap, child: riga);
  }
}

class RigaTabella {
  const RigaTabella(this.celle, {this.onTap, this.colore, this.totale = false});

  final List<String> celle;
  final VoidCallback? onTap;
  final Color? colore;
  final bool totale;
}

/// Tabella compatta di sola lettura, che scorre di lato se non ci sta. Le prime [testuali] colonne sono di testo, le
/// altre numeri allineati a destra. Accanto c'è «Scarica»: [titolo] è il nome del file, i numeri tornano numeri.
class TabellaCompatta extends StatelessWidget {
  const TabellaCompatta({super.key, required this.titolo, required this.colonne, required this.righe, this.testuali = 1});

  final String titolo;
  final List<String> colonne;
  final List<RigaTabella> righe;
  final int testuali;

  /// «1.234,50 €» → 1234.5; il trattino di un valore che manca → cella vuota; il resto è testo.
  static Object? valore(String cella) {
    if (cella == '–' || cella.isEmpty) return null;
    final n = cella.replaceAll(' €', '').replaceAll('.', '').replaceAll(',', '.');
    return RegExp(r'^[+\-]?\d+(\.\d+)?$').hasMatch(n) ? num.parse(n) : cella;
  }

  @override
  Widget build(BuildContext context) => Row(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        Flexible(child: _tabella()),
        ScaricaTabella(
          titolo: titolo,
          intestazioni: colonne,
          compatto: true,
          righe: () => [
            for (final r in righe) [for (final (i, c) in r.celle.indexed) i < testuali ? c : valore(c)],
          ],
        ),
      ]);

  Widget _tabella() => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          headingRowHeight: 32,
          dataRowMinHeight: 26,
          dataRowMaxHeight: 32,
          horizontalMargin: 8,
          columnSpacing: 24,
          showCheckboxColumn: false,
          columns: [for (final (i, c) in colonne.indexed) DataColumn(label: Text(c), numeric: i >= testuali)],
          rows: [
            for (final r in righe)
              DataRow(
                onSelectChanged: r.onTap == null ? null : (_) => r.onTap!(),
                cells: [
                  for (final c in r.celle)
                    DataCell(Text(c, style: TextStyle(color: r.colore, fontWeight: r.totale ? FontWeight.bold : null))),
                ],
              ),
          ],
        )),
      );
}
