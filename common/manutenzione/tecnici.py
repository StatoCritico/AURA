"""Impianti censiti (23/12/2026, ampliato il 24/12/2026): ascensori, impianti di terra, illuminazione di emergenza, rivelazione
incendi (IRAI), quadri, protezioni contro i fulmini, UPS e gruppi elettrogeni, attrezzature a pressione (PED), UTA; e le
valutazioni del rischio da scariche atmosferiche.

Decisione dell'utente (24/12/2026): per ogni impianto AURA tiene la mappatura (sede, padiglione, ubicazione, targa) e la
documentazione (dichiarazione di conformità, libretto...), con ciò che manca. Verifiche periodiche, controlli e manutenzioni
stanno nel gestionale tecnico dell'ente: qui niente scadenze. Le pratiche di un edificio sono in inail.py."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Numeric, String, Text, select
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from common.manutenzione.base import ConDocumenti, Impianto, InSede, RegolaViolata, Tabella, unito
from common.manutenzione.eventi import non_futura
from common.manutenzione.figlie import gma, non_negativi
from common.dati_ente.modelli import ID, BaseDati, _fk, _i, _id, _Sistema

UPS_TIPI = ["UPS", "gruppo elettrogeno", "soccorritore (CPSS)", "commutatore (CROSS)", "raddrizzatore", "altro"]


class _Tecnico(ConDocumenti, Impianto):
    """Colonne comuni: targa e messa in servizio."""

    costruttore: Mapped[str | None] = mapped_column(String(100), sort_order=20, info=_i("Costruttore"))
    modello: Mapped[str | None] = mapped_column(String(100), sort_order=21, info=_i("Modello"))
    matricola: Mapped[str | None] = mapped_column(String(60), sort_order=22, info=_i("Matricola"))
    messa_in_servizio: Mapped[date | None] = mapped_column(Date, sort_order=23, info=_i("Messa in servizio"))


class _ConPratica:
    """Impianti soggetti a denuncia INAIL (30/12/2026, migrazione 0234): la pratica che li riguarda. Sta sull'impianto e non
    sulla pratica perché una pratica può coprirne più d'uno (due caldaie, un gruppo di recipienti)."""

    @declared_attr
    def pratica_inail_id(cls) -> Mapped[int | None]:
        return _fk("mt_inail_pratiche", "Pratica INAIL", aiuto="Facoltativa: la denuncia o la messa in servizio di questo impianto")


# --------------------------------------------------------------------------------------- ascensori, terra, ATEX

class Ascensore(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_ascensori"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(30), default="ascensore", info=_i(
        "Tipo", tipo="scelta", opzioni=["ascensore", "montacarichi", "montalettighe", "piattaforma elevatrice", "servoscala"]))
    matricola_comune: Mapped[str | None] = mapped_column(String(50), info=_i(
        "Matricola del Comune", aiuto="Assegnata dal Comune (D.P.R. 162/1999, art. 12); per i vecchi impianti ENPI o ISPESL"))
    portata_kg: Mapped[Decimal | None] = mapped_column(Numeric(8, 1), info=_i("Portata (kg)"))
    fermate: Mapped[int | None] = mapped_column(Integer, info=_i("Fermate", minimo=0))
    corsa_m: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), info=_i("Corsa (m)"))
    antincendio: Mapped[bool | None] = mapped_column(Boolean, info=_i("Antincendio o di soccorso", aiuto="Vuoto se non si sa"))


class ImpiantoTerra(_ConPratica, _Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_terra"

    id: Mapped[int] = _id()
    ambiente: Mapped[str | None] = mapped_column(String(40), info=_i(
        "Ambiente", tipo="scelta", opzioni=["ordinario", "locale a uso medico", "maggior rischio in caso d'incendio", "cantiere"],
        aiuto="Decide la periodicità della verifica (D.P.R. 462/2001, art. 4), che si programma nel gestionale tecnico"))
    sistema: Mapped[str | None] = mapped_column(String(10), info=_i("Sistema", tipo="scelta", opzioni=["TT", "TN-S", "TN-C", "TN-C-S", "IT"]))
    edifici_serviti: Mapped[str | None] = mapped_column(String(200), info=_i("Edifici serviti", aiuto="Se è comune a più edifici"))


class Atex(_Sistema, _Tecnico, BaseDati):
    """Luoghi con pericolo di esplosione e i loro impianti elettrici (indicazione dell'utente, 25/12/2026: voce propria)."""

    __tablename__ = "mt_atex"

    id: Mapped[int] = _id()
    sostanza: Mapped[str | None] = mapped_column(String(100), info=_i("Sostanza", aiuto="Gas, vapore, nebbia o polvere che può formare l'atmosfera esplosiva"))
    zona: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Zona", tipo="scelta", opzioni=["0", "1", "2", "20", "21", "22", "più zone"], aiuto="D.Lgs. 81/2008, all. XLIX: 0-1-2 gas e vapori, 20-21-22 polveri"))
    estensione: Mapped[str | None] = mapped_column(String(150), info=_i("Estensione", aiuto="Come nella classificazione, es. raggio di 1 m dallo sfiato"))
    apparecchi: Mapped[str | None] = mapped_column(String(150), info=_i("Apparecchi ammessi", aiuto="Gruppo, categoria e classe di temperatura, es. II 2G T3"))
    classificazione_del: Mapped[date | None] = mapped_column(Date, info=_i("Classificazione del", aiuto="Data della classificazione dei luoghi"))
    documento_del: Mapped[date | None] = mapped_column(Date, info=_i(
        "Documento sulla protezione del", aiuto="Documento sulla protezione contro le esplosioni (D.Lgs. 81/2008, art. 294)"))


# ------------------------------------------------------------------------------------------------ impianti elettrici e UTA

class Illuminazione(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_illum"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(40), default="apparecchi autonomi", info=_i(
        "Tipo", tipo="scelta", opzioni=["apparecchi autonomi", "alimentazione centralizzata", "misto"]))
    n_apparecchi: Mapped[int | None] = mapped_column(Integer, info=_i("Apparecchi", minimo=0))
    autonomia_h: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), info=_i("Autonomia di progetto (h)", aiuto="Dalla regola tecnica o dal progetto"))
    diagnosi: Mapped[str | None] = mapped_column(String(40), info=_i("Prove", tipo="scelta", opzioni=["manuali", "autodiagnosi", "sistema centralizzato"]))


class Rivelazione(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_irai"

    id: Mapped[int] = _id()
    tipo: Mapped[str | None] = mapped_column(String(30), info=_i("Tipo", tipo="scelta", opzioni=["indirizzato", "convenzionale", "misto"]))
    n_rivelatori: Mapped[int | None] = mapped_column(Integer, info=_i("Rivelatori", minimo=0))
    n_pulsanti: Mapped[int | None] = mapped_column(Integer, info=_i("Pulsanti", minimo=0))
    allarme: Mapped[str | None] = mapped_column(String(30), info=_i("Allarme", tipo="scelta", opzioni=["ottico-acustico", "vocale (EVAC)", "entrambi", "assente"]))
    presidio: Mapped[str | None] = mapped_column(String(100), info=_i("Luogo presidiato", aiuto="Dove arriva l'allarme (centralino, portineria, squadra)"))
    copertura_totale: Mapped[bool | None] = mapped_column(Boolean, info=_i("Copertura totale", aiuto="Vuoto se non si sa"))


class Quadro(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_quadri"

    id: Mapped[int] = _id()
    sigla: Mapped[str | None] = mapped_column(String(40), info=_i("Sigla", aiuto="Come nello schema, es. QG, QP1"))
    tipo: Mapped[str | None] = mapped_column(String(40), info=_i("Tipo", tipo="scelta", opzioni=[
        "generale di bassa tensione", "di edificio o padiglione", "di piano o reparto", "di centrale o impianto", "di locale medico (IT-M)", "altro"]))
    alimentato_da: Mapped[str | None] = mapped_column(String(60), info=_i("Alimentato da", aiuto="Sigla del quadro o della cabina a monte"))
    alimentazione: Mapped[str | None] = mapped_column(String(30), info=_i("Alimentazione", tipo="scelta", opzioni=["normale", "preferenziale", "continuità", "più sezioni"]))
    corrente_a: Mapped[int | None] = mapped_column(Integer, info=_i("Corrente nominale (A)", minimo=0))
    icc_ka: Mapped[Decimal | None] = mapped_column(Numeric(6, 1), info=_i("Tenuta al cortocircuito (kA)"))
    schema_del: Mapped[date | None] = mapped_column(Date, info=_i("Schema aggiornato al", aiuto="Data dell'ultimo schema unifilare"))


class UpsGe(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_ups_ge"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(40), info=_i("Tipo", tipo="scelta", opzioni=UPS_TIPI))
    potenza_kva: Mapped[Decimal | None] = mapped_column(Numeric(8, 1), info=_i("Potenza (kVA)"))
    servizi: Mapped[str | None] = mapped_column(String(150), info=_i("Servizi alimentati"))
    sicurezza: Mapped[bool | None] = mapped_column(Boolean, info=_i("Alimentazione di sicurezza", aiuto="Sì se alimenta servizi di sicurezza o locali medici"))
    autonomia_min: Mapped[int | None] = mapped_column(Integer, info=_i("Autonomia (minuti)", minimo=0))
    batterie_del: Mapped[date | None] = mapped_column(Date, info=_i("Batterie del", aiuto="Data delle batterie installate"))
    combustibile: Mapped[str | None] = mapped_column(String(30), info=_i("Combustibile", tipo="scelta", opzioni=["gasolio", "gas naturale", "altro"]))
    serbatoio_l: Mapped[int | None] = mapped_column(Integer, info=_i("Serbatoio (litri)", minimo=0))


class ProtezioneFulmini(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_fulmini_impianti"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(40), default="LPS esterno", info=_i(
        "Tipo", tipo="scelta", opzioni=["LPS esterno", "SPD (limitatori di sovratensione)", "LPS esterno e SPD"]))
    livello: Mapped[str | None] = mapped_column(String(5), info=_i("Livello di protezione", tipo="scelta", opzioni=["I", "II", "III", "IV"]))
    edificio: Mapped[str | None] = mapped_column(String(150), info=_i("Edificio o parte", aiuto="Se non copre tutta la sede"))


class Pressione(_ConPratica, _Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_ped"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(60), info=_i("Tipo", tipo="scelta", opzioni=[
        "generatore di vapore", "recipiente per gas o vapori", "recipiente per vapore d'acqua o acqua surriscaldata", "recipiente per liquidi",
        "autoclave o sterilizzatrice", "tubazione", "insieme a pressione"], aiuto="Un serbatoio di ossigeno è un recipiente per gas"))
    matricola_inail: Mapped[str | None] = mapped_column(String(50), info=_i("Matricola INAIL", aiuto="Anche ex ISPESL, ANCC o ENPI"))
    ps_bar: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i("PS (bar)", aiuto="Pressione massima ammissibile"))
    volume_l: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Volume (litri)"))
    ts_c: Mapped[Decimal | None] = mapped_column(Numeric(6, 1), info=_i("TS (°C)", aiuto="Temperatura massima ammissibile"))
    fluido: Mapped[str | None] = mapped_column(String(60), info=_i("Fluido"))
    gruppo_fluido: Mapped[str | None] = mapped_column(String(1), info=_i(
        "Gruppo del fluido", tipo="scelta", opzioni=["1", "2"], aiuto="1 = pericolosi (infiammabili, tossici, comburenti come l'ossigeno); 2 = gli altri"))
    categoria_ped: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Categoria PED", tipo="scelta", opzioni=["I", "II", "III", "IV", "sotto la I"], aiuto="Dalla dichiarazione di conformità"))
    generatore_id: Mapped[int | None] = mapped_column(ID, info=_i("Generatore CRITER", sola_lettura=True, aiuto="Il generatore di vapore di CRITER da cui è nata la riga"))
    esclusa: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Esclusa o esente", aiuto="Esclusione o esenzione accertata (D.M. 329/2004, artt. 2 e 11): scrivi il motivo nelle note"))


class Uta(_Sistema, _Tecnico, BaseDati):
    __tablename__ = "mt_uta"

    id: Mapped[int] = _id()
    sigla: Mapped[str | None] = mapped_column(String(40), info=_i("Sigla"))
    tipo: Mapped[str] = mapped_column(String(40), default="UTA", info=_i("Tipo", tipo="scelta", opzioni=["UTA", "roof-top", "recuperatore", "estrattore", "altro"]))
    locali_serviti: Mapped[str | None] = mapped_column(String(200), info=_i("Locali serviti"))
    mandata_mc_h: Mapped[int | None] = mapped_column(Integer, info=_i("Mandata (m³/h)", minimo=0))
    ripresa_mc_h: Mapped[int | None] = mapped_column(Integer, info=_i("Ripresa (m³/h)", minimo=0))
    tutta_esterna: Mapped[bool | None] = mapped_column(Boolean, info=_i("Tutta aria esterna", aiuto="Vuoto se non si sa"))
    filtri: Mapped[str | None] = mapped_column(String(150), info=_i("Filtri", aiuto="Stadi e classi, es. ISO ePM10 60% + ISO ePM1 80%"))
    filtri_assoluti: Mapped[bool | None] = mapped_column(Boolean, info=_i("Filtri assoluti", aiuto="HEPA in macchina o ai terminali"))
    umidificazione: Mapped[str | None] = mapped_column(String(30), info=_i("Umidificazione", tipo="scelta", opzioni=["assente", "a vapore", "ad acqua"]))


class Sollevamento(_ConPratica, _Sistema, _Tecnico, BaseDati):
    """Gru, paranchi e piattaforme aeree (indicazione dell'utente, 25/12/2026): non gli ascensori né i sollevapazienti."""

    __tablename__ = "mt_sollevamento"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(40), info=_i("Tipo", tipo="scelta", opzioni=[
        "paranco o argano", "gru a ponte o carroponte", "gru a bandiera", "gru su autocarro", "piattaforma aerea", "carrello a braccio telescopico", "altro"]))
    portata_kg: Mapped[Decimal | None] = mapped_column(Numeric(8, 1), info=_i(
        "Portata (kg)", aiuto="D.Lgs. 81/2008, all. VII: sopra 200 kg gli apparecchi non azionati a mano sono soggetti a verifica periodica"))
    manuale: Mapped[bool | None] = mapped_column(Boolean, info=_i("Azionato a mano", aiuto="Vuoto se non si sa"))
    trasferibile: Mapped[bool | None] = mapped_column(Boolean, info=_i("Mobile o trasferibile", aiuto="Sì se non è fisso nella sede"))
    matricola_inail: Mapped[str | None] = mapped_column(String(50), info=_i("Matricola INAIL", aiuto="O ISPESL ed ENPI per gli apparecchi vecchi"))


def _etichetta(o: Any) -> str:
    return " – ".join(str(x) for x in (getattr(o, "sigla", None), getattr(o, "tipo", None), getattr(o, "zona", None) and f"zona {o.zona}", o.codice_impianto, o.descrizione or o.ubicazione) if x)[:110] + f" (n. {o.id})"


async def prepara(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    non_futura(valori, "messa_in_servizio", "Messa in servizio")
    non_futura(valori, "batterie_del", "Batterie del")
    non_futura(valori, "classificazione_del", "Classificazione del")
    non_futura(valori, "documento_del", "Documento sulla protezione del")
    non_negativi(valori, portata_kg="Portata", corsa_m="Corsa", ps_bar="PS", volume_l="Volume", potenza_kva="Potenza")
    if valori.get("pratica_inail_id") or ("sede_id" in valori and getattr(attuale, "pratica_inail_id", None) and "pratica_inail_id" not in valori):
        from common.manutenzione.inail import PraticaInail

        u = unito(valori, attuale, "pratica_inail_id", "sede_id")
        if await sessione.scalar(select(PraticaInail.sede_id).where(PraticaInail.id == u["pratica_inail_id"])) != u["sede_id"]:
            raise RegolaViolata("La pratica INAIL è di un'altra sede")
    return valori


# ------------------------------------------------------------------------------------------------- scariche atmosferiche

ESITI_FULMINI = ("struttura autoprotetta", "servono misure di protezione", "protezione già adeguata")


class ValutazioneFulmini(_Sistema, InSede, BaseDati):
    __tablename__ = "mt_fulmini_valutazioni"

    id: Mapped[int] = _id()
    edificio: Mapped[str | None] = mapped_column(String(150), info=_i("Edificio o parte", aiuto="Se la valutazione non copre tutta la sede"))
    data: Mapped[date] = mapped_column(Date, info=_i("Data della valutazione"))
    norma: Mapped[str | None] = mapped_column(String(80), info=_i("Norma", aiuto="Edizione della CEI EN 62305-2 usata nella relazione"))
    esito: Mapped[str] = mapped_column(String(40), info=_i("Esito", tipo="scelta", opzioni=list(ESITI_FULMINI)))
    misure: Mapped[str | None] = mapped_column(Text, info=_i("Misure previste", aiuto="LPS esterno, SPD, altre misure"))
    misure_fatte_il: Mapped[date | None] = mapped_column(Date, info=_i("Misure realizzate il"))
    professionista: Mapped[str | None] = mapped_column(String(100), info=_i("Professionista"))
    superata: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Superata", aiuto="Sì se c'è una valutazione più recente: resta come storico"))


async def prepara_fulmini(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    non_futura(valori, "data", "Data della valutazione")
    non_futura(valori, "misure_fatte_il", "Misure realizzate il")
    u = unito(valori, attuale, "data", "misure_fatte_il")
    if u["misure_fatte_il"] and u["misure_fatte_il"] < u["data"]:
        raise RegolaViolata("Le misure risultano realizzate prima della valutazione")
    return valori


DICO, LIBRETTO, DISEGNO = "dichiarazione di conformità", "libretto", "progetto o disegno"
TABELLE = [
    *(Tabella(nome, m, f"manutenzione.{scheda}", materia, titolo, _etichetta, prepara=prepara, attesi=attesi) for nome, m, scheda, materia, titolo, attesi in (
        ("mt_ascensori", Ascensore, "ascensori", "ascensori", "Ascensori", (DICO, LIBRETTO)),
        ("mt_terra", ImpiantoTerra, "terra", "impianti_terra", "Impianti di terra", (DICO, DISEGNO)),
        ("mt_atex", Atex, "atex", "atex", "Luoghi con pericolo di esplosione", (DICO, DISEGNO)),
        ("mt_illum", Illuminazione, "illum", "illum", "Illuminazione di emergenza", (DICO, DISEGNO)),
        ("mt_irai", Rivelazione, "irai", "irai", "Rivelazione incendi", (DICO, DISEGNO)),
        ("mt_quadri", Quadro, "quadri", "quadri", "Quadri elettrici", (DICO, DISEGNO)),
        ("mt_fulmini_impianti", ProtezioneFulmini, "scariche_atm", "scariche_atm", "Impianti contro i fulmini", (DICO, DISEGNO)),
        ("mt_ups_ge", UpsGe, "ups_ge", "ups_ge", "UPS e gruppi elettrogeni", (DICO, LIBRETTO)),
        ("mt_ped", Pressione, "ped", "ped", "Attrezzature a pressione", (DICO, LIBRETTO)),
        ("mt_sollevamento", Sollevamento, "sollevamento", "sollevamento", "Apparecchi di sollevamento", (DICO, LIBRETTO)),
        ("mt_uta", Uta, "uta", "uta", "UTA", (DICO, LIBRETTO)))),
    Tabella("mt_fulmini_valutazioni", ValutazioneFulmini, "manutenzione.scariche_atm", "scariche_atm", "Valutazioni del rischio da fulmine",
            lambda o: " – ".join(x for x in (o.edificio, f"valutazione del {gma(o.data)}", o.esito) if x)[:120],
            ordine="data", decrescente=True, prepara=prepara_fulmini),
]  # fmt: skip
