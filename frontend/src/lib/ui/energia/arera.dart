import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'scheda_sede.dart';
import 'sottoschede.dart';

const _percorso = '$percorsoEnergia/arera';

/// ARERA: anagrafica operatori, indagini annuali (scadenze e dati di produzione), contributo e separazione contabile.
class AreraPagina extends StatelessWidget {
  const AreraPagina({super.key});

  static const _contributo = 'contributo|comunicazione contributo|separazione contabile';

  @override
  Widget build(BuildContext context) => SottoschedeEnergia(voci: [
        Sottoscheda(
          const Scheda.testo('Anagrafica', suggerimento: 'Dati dell\'ente, attività, rappresentante e delegati'),
          (schede, c) => TabellaConRiquadro(
            tabella: PaginaTabella(tabella: 'energia_arera_anagrafica', schede: schede, controllerSchede: c),
            riquadro: const RiepilogoArera(anagrafica: true),
          ),
        ),
        Sottoscheda(
          const Scheda.testo('Indagini', suggerimento: 'Scadenze dell\'indagine sui produttori'),
          (schede, c) => TabellaConRiquadro(
            tabella: PaginaTabella(
              tabella: 'energia_arera_adempimenti',
              sottopagina: 'indagini',
              schede: schede,
              controllerSchede: c,
              filtriFissi: const {'tipo': 'indagine produttori|altro'},
            ),
            riquadro: const RiepilogoArera(tipi: {'indagine produttori', 'altro'}),
          ),
        ),
        Sottoscheda(
          const Scheda.testo('Produzione', suggerimento: 'Dati annuali di ogni impianto per l\'indagine'),
          (schede, c) => TabellaConRiquadro(
            tabella: PaginaTabella(
              tabella: 'energia_arera_produzioni',
              schede: schede,
              controllerSchede: c,
              filtriSuperiori: const [FiltroSuperiore('impianto_id', 'energia_impianti', 'Impianto')],
            ),
            riquadro: const ControlloProduzioni(),
          ),
        ),
        Sottoscheda(
          const Scheda.testo('Contributo', suggerimento: 'Contributo di funzionamento, sua comunicazione e separazione contabile'),
          (schede, c) => TabellaConRiquadro(
            tabella: PaginaTabella(
              tabella: 'energia_arera_adempimenti',
              sottopagina: 'contributo',
              schede: schede,
              controllerSchede: c,
              filtriFissi: const {'tipo': _contributo},
            ),
            riquadro: RiepilogoArera(tipi: _contributo.split('|').toSet()),
          ),
        ),
      ]);
}

/// Scadenze aperte dei [tipi] indicati o, per l'[anagrafica], potenza in esercizio e variazioni da comunicare.
class RiepilogoArera extends StatelessWidget {
  const RiepilogoArera({super.key, this.tipi = const {}, this.anagrafica = false});

  final Set<String> tipi;
  final bool anagrafica;

  static String _giorni(Object? g) => (g as int) < 0 ? 'scaduta da ${-g} giorni' : 'tra $g giorni';

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return DatiAggiornabili(
      carica: () async => await api.get('$_percorso/riepilogo') as Map<String, dynamic>,
      mostra: (context, d, aggiorna) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: anagrafica ? [..._anagrafica(context, d), AvvisoCostruzione(d['in_costruzione'])] : _scadenze(context, d),
          ),
        ),
        if (anagrafica)
          ScaricaTabella.mappe(titolo: 'Variazioni da comunicare ad ARERA', elenco: (d['variazioni'] as List).cast(), colonne: const {
            'Voce': 'voce', 'Termine': 'termine', 'Giorni': 'giorni',
          })
        else
          ScaricaTabella.mappe(titolo: 'Scadenze ARERA', elenco: _mie(d), colonne: const {
            'Scadenza': 'scadenza', 'Giorni': 'giorni', 'Tipo': 'tipo', 'Anno': 'anno', 'Stato': 'stato', 'Importo': 'importo',
          }),
        aggiorna,
      ]),
    );
  }

  List<Map<String, dynamic>> _mie(Map<String, dynamic> d) => [
        for (final s in (d['scadenze'] as List).cast<Map<String, dynamic>>())
          if (tipi.contains(s['tipo'])) s,
      ];

  Widget _riga(BuildContext context, int giorni, String testo) =>
      Text(testo, style: giorni < 0 ? TextStyle(color: Theme.of(context).colorScheme.error) : null);

  List<Widget> _anagrafica(BuildContext context, Map<String, dynamic> d) {
    final variazioni = (d['variazioni'] as List).cast<Map<String, dynamic>>();
    return [
      Text('Impianti in esercizio: ${d['impianti']}, ${numeroItaliano(d['potenza_kw'])} kW in tutto'
          '${d['senza_potenza'] == 0 ? '' : ' (${d['senza_potenza']} senza potenza)'}.'),
      Text(d['oltre_soglia'] == true
          ? 'Sopra ${d['soglia_esonero_kw']} kW l\'iscrizione all\'Anagrafica operatori è dovuta.'
          : 'Fino a ${d['soglia_esonero_kw']} kW complessivi l\'iscrizione non è dovuta, ma solo se l\'ente non svolge altre '
              'attività nei settori di ARERA e gli impianti sono registrati su GAUDÌ.'),
      const Text('Le variazioni si comunicano entro 15 giorni.'),
      for (final v in variazioni)
        _riga(context, v['giorni'] as int,
            'Da comunicare entro il ${dataItaliana(v['termine'])} (${_giorni(v['giorni'])}): ${v['voce']}'),
    ];
  }

  List<Widget> _scadenze(BuildContext context, Map<String, dynamic> d) {
    final mie = _mie(d);
    return [
      if (mie.isEmpty) const Text('Nessuna scadenza aperta.'),
      for (final s in mie)
        _riga(
          context,
          s['giorni'] as int,
          '${dataItaliana(s['scadenza'])} (${_giorni(s['giorni'])}) – ${s['tipo']} ${s['anno']}, ${s['stato']}'
          '${s['importo'] == null ? '' : ', ${numeroItaliano(s['importo'])} €'}',
        ),
      if (tipi.contains('contributo')) const Text('Qui si tengono i dati per compilare i modelli: il contributo lo calcola il portale di ARERA.'),
      const Text('Le date degli anni nuovi si aggiungono quando ARERA le pubblica.'),
    ];
  }
}

/// Controlli sui dati di produzione di un anno, preparazione delle righe mancanti ed esportazione in Excel.
class ControlloProduzioni extends StatefulWidget {
  const ControlloProduzioni({super.key, this.oggi});

  /// Per le prove.
  final DateTime? oggi;

  @override
  State<ControlloProduzioni> createState() => _ControlloProduzioniState();
}

class _ControlloProduzioniState extends State<ControlloProduzioni> {
  late final int _ultimo = (widget.oggi ?? DateTime.now()).year - 1;
  late int _anno = _ultimo;
  int _giro = 0; // cambia dopo «Prepara»: i controlli si rileggono

  Future<void> _prepara(ApiClient api) async {
    try {
      final r = await api.post('$_percorso/produzioni/prepara', {'anno': _anno}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() => _giro++);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
        content: Text('${r['create']} righe preparate per il $_anno: ricarica la tabella per compilarle'),
      ));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return DatiAggiornabili(
      key: ValueKey('$_anno-$_giro'),
      carica: () async => await api.get('$_percorso/produzioni', query: {'anno': '$_anno'}) as Map<String, dynamic>,
      mostra: (context, d, aggiorna) {
        final mancanti = (d['mancanti'] as List).cast<String>();
        final daControllare = (d['da_controllare'] as List).cast<Map<String, dynamic>>();
        final t = d['totali'] as Map<String, dynamic>;
        return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            DropdownButton<int>(
              value: _anno,
              items: [for (var a = _ultimo + 1; a > _ultimo - 5; a--) DropdownMenuItem(value: a, child: Text('Dati $a'))],
              onChanged: (a) => setState(() => _anno = a ?? _anno),
            ),
            AzioneModifica(
              child: OutlinedButton(
                onPressed: mancanti.isEmpty ? null : () => _prepara(api),
                child: const Text('Prepara le righe mancanti'),
              ),
            ),
            AzioneModifica(
              child: OutlinedButton.icon(
                onPressed: d['righe'] == 0
                    ? null
                    : () => salvaFile(api, '$_percorso/produzioni/esporta', 'arera_produzioni_$_anno.xlsx', query: {'anno': '$_anno'}),
                icon: const Icon(Icons.download_outlined),
                label: const Text('Esporta in Excel'),
              ),
            ),
            ScaricaTabella(
              titolo: 'Controlli della produzione $_anno',
              attivo: mancanti.isNotEmpty || daControllare.isNotEmpty,
              intestazioni: const ['Impianto', 'Da controllare'],
              righe: () => [
                for (final m in mancanti) [m, 'senza dati'],
                for (final r in daControllare) [r['impianto'], (r['controlli'] as List).join('; ')],
              ],
            ),
            aggiorna,
          ]),
          Text('Generazione netta ${numeroItaliano(t['generazione_netta_kwh'])} kWh = autoconsumi '
              '${numeroItaliano(t['autoconsumi_kwh'])} + immissioni e cessioni ${numeroItaliano(t['immissioni_kwh'])}: '
              'per l\'indagine i due valori devono coincidere.'),
          AvvisoCostruzione(d['in_costruzione']),
          if (mancanti.isNotEmpty) Text('Impianti in esercizio senza dati: ${mancanti.join(', ')}'),
          for (final r in daControllare)
            Text('${r['impianto']}: ${(r['controlli'] as List).join('; ')}', style: TextStyle(color: Colors.orange.shade800)),
          if (mancanti.isEmpty && daControllare.isEmpty) Text(d['righe'] == 0 ? 'Nessun dato per il $_anno.' : 'Dati completi e coerenti.'),
        ]);
      },
    );
  }
}

/// Rendicontazioni annuali ad altri enti; per ora la Regione.
class RendicontazioniEnergiaPagina extends StatelessWidget {
  const RendicontazioniEnergiaPagina({super.key});

  @override
  Widget build(BuildContext context) => SottoschedeEnergia(voci: [
        Sottoscheda(
          const Scheda.testo('Regione', suggerimento: 'Comunicazioni annuali alla Regione'),
          (schede, c) => TabellaConRiquadro(
            tabella: PaginaTabella(
              tabella: 'energia_rendicontazioni',
              schede: schede,
              controllerSchede: c,
              filtriFissi: const {'destinatario': 'Regione'},
            ),
            riquadro: const Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              Text('Registro delle comunicazioni: anno, scadenza, stato, invio e file. '
                  'I dati da comunicare e il modello non sono ancora definiti: finché l\'ufficio non li indica, AURA non li prepara.'),
              SediFuoriDalleRendicontazioni(),
            ]),
          ),
        ),
      ]);
}
