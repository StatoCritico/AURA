import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import 'documenti_cartella.dart';
import 'schede_registro.dart';

const _sede = [FiltroSuperiore('sede_id', 'sedi', 'Sede')];

String _data(Object? iso) {
  final s = '${iso ?? ''}';
  return s.length >= 10 ? '${s.substring(8, 10)}/${s.substring(5, 7)}/${s.substring(0, 4)}' : s;
}

/// Manutenzione → Autorizzazioni → AUA ed emissioni (23/12/2026): titoli (mt_autorizzazioni, materia «aua»), impianti di combustione e punti
/// di emissione con classificazione e termini, analisi, potenza sommata per sede con le aggregazioni da valutare.
class AuaEmissioniPage extends StatelessWidget {
  const AuaEmissioniPage({super.key});

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Titoli', suggerimento: 'AUA e adesioni ad autorizzazioni generali, con scadenza e rinnovo'),
          (schede, c) => PaginaTabella(
                tabella: 'mt_autorizzazioni',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: _sede,
                filtriFissi: const {'materia': 'aua'},
                valoriNuove: const {'materia': 'aua', 'tipo': 'AUA', 'durata_mesi': '180', 'anticipo_mesi': '6'},
              ),
        ),
        (
          const Scheda.testo('Impianti', suggerimento: 'Impianti di combustione e punti di emissione, con i termini di adeguamento'),
          (schede, c) => PaginaTabella(
                tabella: 'mt_emissioni_impianti', schede: schede, controllerSchede: c, filtriSuperiori: _sede),
        ),
        (
          const Scheda.testo('Analisi', suggerimento: 'Analisi alle emissioni e comunicazioni delle ore di funzionamento'),
          (schede, c) => PaginaTabella(
                tabella: 'mt_emissioni_controlli',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: const [FiltroSuperiore('impianto_id', 'mt_emissioni_impianti', 'Impianto')],
              ),
        ),
        (
          const Scheda.testo('Potenza per sede', suggerimento: 'Potenza termica sommata e aggregazioni da valutare'),
          (schede, c) => RiepilogoSedi(
                percorso: '/api/v1/manutenzione/emissioni/riepilogo',
                schede: schede,
                controller: c,
                vuoto: 'Nessun impianto: si aggiungono nella scheda «Impianti»',
                introduzione: (_) => 'Somma degli impianti non dismessi, senza quelli di riserva. L\'aggregazione (artt. 270, 272 e '
                    '273-bis D.Lgs. 152/2006) la valuta l\'autorità competente: AURA segnala dove può cambiare la fascia.',
                riga: (s) => (
                  [
                    '${s['impianti']} impianti, ${s['potenza_mw']} MW'.replaceAll('.', ','),
                    '${s['medi']} medi impianti',
                    if ((s['senza_potenza'] as int) > 0) '${s['senza_potenza']} senza potenza',
                    if (s['prossima_scadenza'] != null) 'prossima scadenza ${_data(s['prossima_scadenza'])}',
                  ].join(' · '),
                  s['aggregazione_da_valutare'] == true ? 'Aggregazione da valutare con l\'ente' : null,
                ),
                onSede: (context, s) {
                  navigatoreDi(context).vai('mt_emissioni_impianti', filtri: {'sede_id': '${s['sede_id']}'});
                  c.animateTo(1);
                },
              ),
        ),
        schedaDocumenti('aua'),
      ]);
}
