"""Importazione degli elenchi dell'assistente specialistico nel database (con common/pacchetti.py).

Come per i modelli di atto, niente cambia da solo: l'analisi dice, argomento per argomento, che
cosa cambierebbe (fonti nuove, modificate, tolte) e l'amministratore applica o mantiene.

    argomento non presente              NUOVO        si aggiunge con le sue fonti
    elenco uguale a quello importato    INVARIATO    nulla da fare
    elenco diverso                      AGGIORNABILE si aggiornano le fonti del pacchetto
    argomento tolto dal pacchetto       RIMOSSO      resta, salvo scelta di disattivarlo

Normativa regionale (11/12/2026): `specialistica/regioni.yaml` è una voce sola dell'analisi
(`regioni:elenco`, si aggiornano le righe di spec_regioni; le regioni non si cancellano), ogni
elenco regionale `specialistica/regioni/<regione>/<argomento>.yaml` è una voce
`elenco_regionale:<regione>/<argomento>` (NUOVO, AGGIORNABILE, INVARIATO, RIMOSSO) con le stesse
regole delle fonti; le sue fonti hanno `ambito = regionale` e `regione`. Le fonti nazionali hanno
`ambito = ue` (CELEX o atti UE) o `nazionale`.

Regole sulle fonti:
- solo le fonti con origine `pacchetto` seguono il pacchetto: quelle aggiunte a mano (`manuale`)
  non si toccano mai, anche se il pacchetto usa la stessa chiave (la voce del pacchetto si salta e
  si segnala); quelle trovate dal giro notturno con la stessa chiave diventano del pacchetto;
- una fonte del pacchetto che il nuovo pacchetto non ha più non si cancella: riceve `valido_al`
  (resta nello storico e non entra più nelle risposte); se ricompare, torna valida;
- se cambia ciò da cui dipende il testo (URN, CELEX, indirizzo) i passaggi indicizzati si tolgono
  e il testo si riscarica al giro successivo; gli altri cambi (titolo, stato, etichette) valgono
  subito.
"""

from __future__ import annotations

import logging
from datetime import date
from dataclasses import asdict, dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.normattiva import Urn
from common.specialistica import modelli as M
from common.specialistica.formato import TIPI_UE, DocumentoIn, ElencoArgomento, NormaIn, PacchettoSpecialistica

log = logging.getLogger("common.specialistica")

TIPO_VOCE = "argomento"  # tipo delle voci nell'analisi dei pacchetti
TIPO_REGIONALE = "elenco_regionale"  # elenco regionale di un argomento: codice «<regione>/<argomento>»
TIPO_REGIONI = "regioni"  # specialistica/regioni.yaml: codice «elenco»
# fonte dei documenti (per i filtri dell'app), dal tipo
FONTE_DOCUMENTO = {
    "sentenza_corte_conti": "corteconti", "parere_mit": "mit", "regola_tecnica_gse": "gse",
    "sentenza_cassazione": "cassazione", "sentenza_consiglio_stato": "giustizia_amministrativa",
    "parere_anac": "anac", "circolare_vvf": "vvf", "prassi": "altra", "bando": "altra",
}  # fmt: skip


@dataclass
class Differenze:
    nuove: list[str] = field(default_factory=list)
    modificate: list[str] = field(default_factory=list)
    tolte: list[str] = field(default_factory=list)
    invariate: int = 0
    manuali: int = 0  # fonti aggiunte a mano: restano
    saltate: list[str] = field(default_factory=list)  # chiave del pacchetto già usata da una fonte manuale

    def descrizione(self) -> str:
        parti = []
        if self.nuove:
            parti.append(f"{len(self.nuove)} fonti nuove")
        if self.modificate:
            parti.append(f"{len(self.modificate)} modificate")
        if self.tolte:
            parti.append(f"{len(self.tolte)} tolte dal pacchetto (restano nello storico, non più usate)")
        if self.invariate:
            parti.append(f"{self.invariate} invariate")
        if self.manuali:
            parti.append(f"{self.manuali} aggiunte a mano, che restano")
        if self.saltate:
            parti.append(f"{len(self.saltate)} del pacchetto non importate perché la chiave è di una fonte "
                         f"aggiunta a mano ({', '.join(self.saltate[:5])})")  # fmt: skip
        return "; ".join(parti) or "nessuna fonte"


@dataclass
class VoceArgomento:
    codice: str
    nome: str
    stato: str  # NUOVO, AGGIORNABILE, INVARIATO, RIMOSSO
    azione: str
    azioni: list[str]
    differenze: Differenze
    versione_ente: str | None = None
    versione_pacchetto: str | None = None
    tipo: str = TIPO_VOCE

    @property
    def chiave(self) -> str:
        return f"{self.tipo}:{self.codice}"

    def nota(self) -> str:
        if self.tipo == TIPO_REGIONI:
            return {"NUOVO": "Elenco delle regioni: si aggiunge.", "INVARIATO": "Elenco delle regioni invariato.",
                    }.get(self.stato, f"Elenco delle regioni aggiornato (versione {self.versione_ente or '?'} → "
                                      f"{self.versione_pacchetto}).")  # fmt: skip
        if self.tipo == TIPO_REGIONALE and self.stato == "NUOVO":
            return f"Elenco regionale nuovo: si aggiunge: {self.differenze.descrizione()}."
        if self.stato == "NUOVO":
            testa = "Argomento nuovo: si aggiunge"
        elif self.stato == "INVARIATO":
            testa = "Elenco invariato"
        elif self.stato == "RIMOSSO":
            return "Tolto dal pacchetto: resta, salvo scelta di disattivarlo."
        else:
            testa = (f"Elenco aggiornato (versione {self.versione_ente or '?'} → {self.versione_pacchetto})"
                     if self.versione_ente != self.versione_pacchetto else "Elenco cambiato")  # fmt: skip
        return f"{testa}: {self.differenze.descrizione()}."

    def come_dict(self) -> dict:
        d = asdict(self)
        d["chiave"] = self.chiave
        d["nota"] = self.nota()
        return d


async def argomento_ente(db: AsyncSession, ente_id: str, codice: str) -> M.SpecArgomento | None:
    return await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.ente_id == ente_id,
                                                          M.SpecArgomento.codice == codice))  # fmt: skip


async def _fonti(db: AsyncSession, argomento_id: str, regione: str = M.NESSUNA_REGIONE) -> dict[str, M.SpecFonte]:
    """Fonti dell'argomento dell'elenco nazionale (regione '') o di quello di una regione."""
    righe = await db.scalars(select(M.SpecFonte).where(M.SpecFonte.argomento_id == argomento_id,
                                                       M.SpecFonte.regione == regione))  # fmt: skip
    return {f.chiave: f for f in righe.all()}


def _voci_elenco(e: ElencoArgomento) -> list[NormaIn | DocumentoIn]:
    return [*e.norme, *e.documenti]


def _voci(ps: PacchettoSpecialistica, codice: str) -> list[NormaIn | DocumentoIn]:
    return _voci_elenco(ps.elenchi[codice])


def ambito_di(v: NormaIn | DocumentoIn, regione: str | None) -> str:
    if regione:
        return M.REGIONALE
    if isinstance(v, NormaIn) and (v.celex or v.tipo in TIPI_UE or v.fonte == "eurlex"):
        return M.UE
    return M.NAZIONALE


def differenze(esistenti: dict[str, M.SpecFonte], voci: list[NormaIn | DocumentoIn]) -> Differenze:
    d = Differenze()
    chiavi = set()
    for v in voci:
        chiavi.add(v.chiave)
        f = esistenti.get(v.chiave)
        if f is not None and f.origine == M.MANUALE:
            d.saltate.append(v.chiave)
        elif f is None or f.origine != M.PACCHETTO or f.valido_al is not None:
            d.nuove.append(v.chiave)
        elif f.impronta_pacchetto != v.impronta():
            d.modificate.append(v.chiave)
        else:
            d.invariate += 1
    for chiave, f in esistenti.items():
        if f.origine == M.PACCHETTO and f.valido_al is None and chiave not in chiavi:
            d.tolte.append(chiave)
    d.manuali = sum(1 for f in esistenti.values() if f.origine == M.MANUALE and f.valido_al is None)
    return d


async def analizza(db: AsyncSession, ente_id: str, ps: PacchettoSpecialistica) -> list[VoceArgomento]:
    """Che cosa cambierebbe importando gli elenchi, argomento per argomento."""
    voci: list[VoceArgomento] = []
    for a in ps.argomenti:
        riga = await argomento_ente(db, ente_id, a.codice)
        versione = ps.elenchi[a.codice].versione
        if riga is None:
            d = differenze({}, _voci(ps, a.codice))
            voci.append(VoceArgomento(a.codice, a.nome, "NUOVO", "applica", ["applica", "mantieni"], d,
                                      None, versione))  # fmt: skip
            continue
        d = differenze(await _fonti(db, riga.id), _voci(ps, a.codice))
        if riga.impronta == ps.impronta(a.codice) and not d.nuove and not d.modificate and not d.tolte:
            voci.append(VoceArgomento(a.codice, a.nome, "INVARIATO", "mantieni", ["mantieni", "applica"], d,
                                      riga.versione, versione))  # fmt: skip
        else:
            voci.append(VoceArgomento(a.codice, a.nome, "AGGIORNABILE", "applica", ["applica", "mantieni"], d,
                                      riga.versione, versione))  # fmt: skip
    nel_pacchetto = {a.codice for a in ps.argomenti}
    for riga in (await db.scalars(select(M.SpecArgomento).where(M.SpecArgomento.ente_id == ente_id,
                                                                 M.SpecArgomento.attivo.is_(True)))).all():  # fmt: skip
        if riga.codice not in nel_pacchetto and riga.pacchetto:
            voci.append(VoceArgomento(riga.codice, riga.nome, "RIMOSSO", "mantieni", ["mantieni", "disattiva"],
                                      Differenze(), riga.versione, None))  # fmt: skip
    voci += await _analizza_regioni(db, ente_id, ps)
    return voci


async def _analizza_regioni(db: AsyncSession, ente_id: str, ps: PacchettoSpecialistica) -> list[VoceArgomento]:
    voci: list[VoceArgomento] = []
    if ps.regioni is not None:
        righe = (await db.scalars(select(M.SpecRegione).where(M.SpecRegione.ente_id == ente_id))).all()
        impronte = {r.impronta for r in righe}
        versione = next((r.versione for r in righe if r.versione), None)
        nome = "Regioni e province autonome"
        if not righe:
            voci.append(VoceArgomento("elenco", nome, "NUOVO", "applica", ["applica", "mantieni"], Differenze(),
                                      None, ps.regioni.versione, TIPO_REGIONI))  # fmt: skip
        elif impronte == {ps.regioni.impronta()}:
            voci.append(VoceArgomento("elenco", nome, "INVARIATO", "mantieni", ["mantieni", "applica"], Differenze(),
                                      versione, ps.regioni.versione, TIPO_REGIONI))  # fmt: skip
        else:
            voci.append(VoceArgomento("elenco", nome, "AGGIORNABILE", "applica", ["applica", "mantieni"],
                                      Differenze(), versione, ps.regioni.versione, TIPO_REGIONI))  # fmt: skip
    nomi = {r.codice: r.nome for r in ps.regioni.regioni} if ps.regioni else {}
    for (regione, codice), elenco in sorted(ps.regionali.items()):
        a = ps.argomento(codice)
        titolo = f"{a.nome} – {nomi.get(regione, regione)}"
        voci_elenco = _voci_elenco(elenco)
        riga_arg = await argomento_ente(db, ente_id, codice)
        riga = None if riga_arg is None else await _elenco_regionale(db, riga_arg.id, regione)
        cod = f"{regione}/{codice}"
        if riga is None:
            esistenti = await _fonti(db, riga_arg.id, regione) if riga_arg is not None else {}
            voci.append(VoceArgomento(cod, titolo, "NUOVO", "applica", ["applica", "mantieni"],
                                      differenze(esistenti, voci_elenco), None, elenco.versione, TIPO_REGIONALE))  # fmt: skip
            continue
        d = differenze(await _fonti(db, riga_arg.id, regione), voci_elenco)
        if (riga.attivo and riga.impronta == ps.impronta_regionale(regione, codice) and not d.nuove
                and not d.modificate and not d.tolte):  # fmt: skip
            voci.append(VoceArgomento(cod, titolo, "INVARIATO", "mantieni", ["mantieni", "applica"], d,
                                      riga.versione, elenco.versione, TIPO_REGIONALE))  # fmt: skip
        else:
            voci.append(VoceArgomento(cod, titolo, "AGGIORNABILE", "applica", ["applica", "mantieni"], d,
                                      riga.versione, elenco.versione, TIPO_REGIONALE))  # fmt: skip
    # elenchi regionali importati che il pacchetto non ha più
    righe = (await db.execute(select(M.SpecElencoRegionale, M.SpecArgomento.codice, M.SpecArgomento.nome)
                              .join(M.SpecArgomento, M.SpecArgomento.id == M.SpecElencoRegionale.argomento_id)
                              .where(M.SpecElencoRegionale.ente_id == ente_id,
                                     M.SpecElencoRegionale.attivo.is_(True)))).all()  # fmt: skip
    for riga, codice, nome in righe:
        if (riga.regione, codice) not in ps.regionali and riga.pacchetto:
            voci.append(VoceArgomento(f"{riga.regione}/{codice}", f"{nome} – {nomi.get(riga.regione, riga.regione)}",
                                      "RIMOSSO", "mantieni", ["mantieni", "disattiva"], Differenze(), riga.versione,
                                      None, TIPO_REGIONALE))  # fmt: skip
    return voci


async def _elenco_regionale(db: AsyncSession, argomento_id: str, regione: str) -> M.SpecElencoRegionale | None:
    return await db.scalar(select(M.SpecElencoRegionale).where(M.SpecElencoRegionale.argomento_id == argomento_id,
                                                                M.SpecElencoRegionale.regione == regione))  # fmt: skip


def _urn_atto(v: NormaIn) -> str | None:
    if not v.urn:
        return None
    try:
        return Urn.parse(v.urn).atto
    except ValueError:
        return None


def _scrivi(f: M.SpecFonte, v: NormaIn | DocumentoIn) -> bool:
    """Copia la voce del pacchetto nella fonte; True se è cambiato ciò da cui dipende il testo."""
    norma = isinstance(v, NormaIn)
    prima = (f.urn, f.celex, f.url)
    f.categoria = M.NORMA if norma else M.DOCUMENTO
    f.tipo = v.tipo
    f.estremi = v.estremi
    f.titolo = v.titolo
    f.stato = v.stato
    f.etichette = list(v.etichette)
    f.url = v.url
    if norma:
        f.breve, f.urn, f.celex, f.fonte = v.breve, v.urn, v.celex, v.fonte
        f.sostituito_da, f.tecnodb = v.sostituito_da, list(v.tecnodb) or None
        f.urn_atto = _urn_atto(v)
        f.data = None
    else:
        f.breve, f.urn, f.celex, f.sostituito_da, f.tecnodb, f.urn_atto = None, None, None, None, None, None
        f.fonte = FONTE_DOCUMENTO.get(v.tipo, "altra")
        f.data = v.data
    scrivi_bando(f, v if not norma else None)
    f.impronta_pacchetto = v.impronta()
    return prima != (f.urn, f.celex, f.url)


def _giorno(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None


def scrivi_bando(f: M.SpecFonte, v: DocumentoIn | None) -> None:
    """I campi del bando (tolti se la voce non è un bando)."""
    if v is not None and v.tipo == M.BANDO:
        f.scadenza, f.apertura = _giorno(v.scadenza), _giorno(v.apertura)
        f.destinatari, f.stato_bando = list(v.destinatari), v.stato_bando
        f.programma, f.dotazione = v.programma, v.dotazione
    else:
        f.scadenza = f.apertura = f.destinatari = f.stato_bando = f.programma = f.dotazione = None


async def _togli_passaggi(db: AsyncSession, fonte: M.SpecFonte) -> None:
    await db.execute(delete(M.SpecPassaggio).where(M.SpecPassaggio.fonte_id == fonte.id))
    fonte.impronta_testo = None
    fonte.testo_aggiornato_il = None


async def _argomento_per(db: AsyncSession, ente_id: str, ps: PacchettoSpecialistica, codice: str) -> M.SpecArgomento:
    riga = await argomento_ente(db, ente_id, codice)
    if riga is None:
        a = ps.argomento(codice)
        riga = M.SpecArgomento(ente_id=ente_id, codice=codice, nome=a.nome, descrizione=a.descrizione, ordine=a.ordine,
                               attivo=True)  # fmt: skip
        db.add(riga)
        await db.flush()
    else:
        # nome e descrizione seguono il pacchetto (non si cambiano altrove; es. «Sicurezza» →
        # «Sicurezza sul lavoro» nella 2026.12.4)
        a = ps.argomento(codice)
        if a is not None and (riga.nome, riga.descrizione) != (a.nome, a.descrizione):
            riga.nome, riga.descrizione = a.nome, a.descrizione
    return riga


async def _applica_voci(db: AsyncSession, ente_id: str, argomento_id: str, regione: str,
                        voci: list[NormaIn | DocumentoIn], utente: str | None) -> Differenze:  # fmt: skip
    """Le fonti dell'elenco (nazionale con regione '' o regionale) come nel pacchetto (senza commit)."""
    ora = M.adesso()
    esistenti = await _fonti(db, argomento_id, regione)
    d = differenze(esistenti, voci)
    for v in voci:
        f = esistenti.get(v.chiave)
        if f is not None and f.origine == M.MANUALE:
            continue  # mai toccare le fonti aggiunte a mano
        if f is None:
            f = M.SpecFonte(ente_id=ente_id, argomento_id=argomento_id, chiave=v.chiave, creato_da=utente,
                            regione=regione)  # fmt: skip
            db.add(f)
        elif f.impronta_pacchetto == v.impronta() and f.origine == M.PACCHETTO and f.valido_al is None:
            continue
        cambiato_testo = _scrivi(f, v)
        f.ambito, f.regione = ambito_di(v, regione), regione
        f.origine, f.confermata, f.valido_al, f.raccoglitore = M.PACCHETTO, True, None, None
        f.modificato_da = utente
        if cambiato_testo and f.id is not None:
            await db.flush()
            await _togli_passaggi(db, f)
    for chiave in d.tolte:
        f = esistenti[chiave]
        f.valido_al = ora
        f.modificato_da = utente
    await db.flush()
    return d


def _sorveglianza(elenco: ElencoArgomento) -> list[dict]:
    return [{"raccoglitore": x.raccoglitore, "parole_chiave": list(x.parole_chiave),
             **({"pagine": list(x.pagine)} if x.pagine else {}),
             **({"solo_novita": True} if x.solo_novita else {})} for x in elenco.fonti_aggiornamento]  # fmt: skip


async def applica(db: AsyncSession, ente_id: str, ps: PacchettoSpecialistica, codice: str, etichetta: str,
                  utente: str | None = None) -> Differenze:  # fmt: skip
    """Importa l'elenco nazionale di un argomento (senza commit)."""
    a = ps.argomento(codice)
    elenco = ps.elenchi[codice]
    riga = await _argomento_per(db, ente_id, ps, codice)
    riga.nome, riga.descrizione, riga.ordine, riga.attivo = a.nome, a.descrizione, a.ordine, True
    riga.sottoargomenti = [s.model_dump(mode="json") for s in a.sottoargomenti] or None
    riga.versione, riga.pacchetto, riga.impronta, riga.aggiornato_il = elenco.versione, etichetta, ps.impronta(codice), M.adesso()
    riga.sorveglianza = _sorveglianza(elenco)
    d = await _applica_voci(db, ente_id, riga.id, M.NESSUNA_REGIONE, _voci(ps, codice), utente)
    log.info("Argomento %s importato da %s: %s", codice, etichetta, d.descrizione())
    return d


async def applica_regionale(db: AsyncSession, ente_id: str, ps: PacchettoSpecialistica, regione: str, codice: str,
                            etichetta: str, utente: str | None = None) -> Differenze:  # fmt: skip
    """Importa l'elenco regionale di un argomento (senza commit). Se l'argomento non c'è ancora nasce
    senza fonti nazionali (che arrivano con la sua voce)."""
    elenco = ps.regionali[(regione, codice)]
    arg = await _argomento_per(db, ente_id, ps, codice)
    riga = await _elenco_regionale(db, arg.id, regione)
    if riga is None:
        riga = M.SpecElencoRegionale(ente_id=ente_id, argomento_id=arg.id, regione=regione)
        db.add(riga)
    riga.attivo, riga.versione, riga.pacchetto = True, elenco.versione, etichetta
    riga.impronta, riga.sorveglianza, riga.aggiornato_il = ps.impronta_regionale(regione, codice), _sorveglianza(elenco), M.adesso()
    d = await _applica_voci(db, ente_id, arg.id, regione, _voci_elenco(elenco), utente)
    log.info("Elenco regionale %s/%s importato da %s: %s", regione, codice, etichetta, d.descrizione())
    return d


async def disattiva_regionale(db: AsyncSession, ente_id: str, regione: str, codice: str) -> None:
    """Elenco regionale tolto dal pacchetto e disattivato: le sue fonti del pacchetto escono dalle
    risposte (valido_al), quelle aggiunte a mano restano."""
    arg = await argomento_ente(db, ente_id, codice)
    if arg is None:
        return
    riga = await _elenco_regionale(db, arg.id, regione)
    if riga is not None:
        riga.attivo = False
    for f in (await _fonti(db, arg.id, regione)).values():
        if f.origine == M.PACCHETTO and f.valido_al is None:
            f.valido_al = M.adesso()


async def applica_regioni(db: AsyncSession, ente_id: str, ps: PacchettoSpecialistica, etichetta: str) -> int:
    """Regioni e province autonome da specialistica/regioni.yaml (senza commit). Le regioni che il
    file non ha più restano (con `elenchi` come prima)."""
    if ps.regioni is None:
        return 0
    esistenti = {r.codice: r for r in (await db.scalars(select(M.SpecRegione).where(M.SpecRegione.ente_id == ente_id))).all()}
    impronta = ps.regioni.impronta()
    for r in ps.regioni.regioni:
        riga = esistenti.get(r.codice)
        if riga is None:
            riga = M.SpecRegione(ente_id=ente_id, codice=r.codice)
            db.add(riga)
        riga.nome, riga.ordine, riga.elenchi = r.nome, r.ordine, r.elenchi
        riga.fonti = [f.model_dump(mode="json", exclude_none=True) for f in r.fonti]
        riga.versione, riga.pacchetto, riga.impronta, riga.aggiornato_il = ps.regioni.versione, etichetta, impronta, M.adesso()
    await db.flush()
    return len(ps.regioni.regioni)


async def disattiva(db: AsyncSession, ente_id: str, codice: str) -> None:
    riga = await argomento_ente(db, ente_id, codice)
    if riga is not None:
        riga.attivo = False


async def segna_versione(db: AsyncSession, ente_id: str, versione: str) -> None:
    imp = await M.impostazioni(db, ente_id, crea=True)
    imp.versione_installata = versione
    if imp.server_versione_disponibile and imp.server_versione_disponibile == versione:
        imp.server_errore = None


async def conteggio_fonti(db: AsyncSession, argomento_id: str) -> int:
    return await db.scalar(select(func.count()).select_from(M.SpecFonte).where(
        M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.valido_al.is_(None))) or 0  # fmt: skip
