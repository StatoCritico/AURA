"""Energia – area forniture (vedi common/energia/registro.py): contatori di energia elettrica, gas, acqua e
teleriscaldamento, consumi, convenzioni di fornitura e punti aderenti (migrazione 0143).

- energia_contatori: un punto di fornitura per riga (POD, PDR, contratto dell'acqua…), unico per vettore e codice.
  Qui stanno anche i dati delle agevolazioni (IVA e accise, licenza, ufficio delle dogane), che si esportano in un
  elenco: i moduli delle agevolazioni cambiano ogni anno col fornitore e AURA non li compila.
- energia_consumi: consumi per anno e mese (0 = anno intero), per fonte; si importano (common/energia/consumi.py).
- energia_convenzioni ed energia_convenzioni_punti: le adesioni alle convenzioni della centrale di committenza; i
  moduli Excel si compilano con common/energia/moduli_adesione.py.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
)  # fmt: skip
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.importa import pdr, pod
from common.energia.importa_forniture import (  # noqa: F401 - IMPORTATORI: rotta importa
    ACQUA,
    ELETTRICITA,
    GAS,
    IMPORTATORI,
    TAF,
    TLR,
    VAPORE,
)
from common.energia.registro import RegolaViolata, Sezione, Tabella
from common.dati_ente.modelli import (
    BaseDati,
    Contratto,
    Padiglione,
    _fk,
    _i,
    _id,
    _Sistema,
)

VETTORI = (ELETTRICITA, GAS, ACQUA, TLR, TAF, VAPORE)
UNITA = {ELETTRICITA: "kWh", GAS: "Smc", ACQUA: "m³"}  # gli altri: kWh termici
UNITA_AMMESSE = ("kWh", "kWh t", "Smc", "m³", "t")
NOME_CODICE = {ELETTRICITA: "POD", GAS: "PDR"}
STATI_CONTATORE = ("attivo", "cessato")
ACCISE = ("Ordinarie", "Agevolate", "Esente")
FONTI_SINCRONIZZAZIONE = ("manuale", "elyx", "ento")
IN_ADESIONE, SCADUTA = "in adesione", "scaduta"
APERTE = (IN_ADESIONE, "attiva")
STATI_CONVENZIONE = (*APERTE, SCADUTA, "chiusa")
TIPI_PREZZO = ("Fisso", "Variabile", "Misto")
CLASSI_TENSIONE = ("BT", "MT", "AT")  # moduli_adesione.classe_tensione


def unita(vettore: str | None) -> str:
    return UNITA.get(vettore or "", "kWh t")


class Contatore(_Sistema, BaseDati):
    """Punto di fornitura con il suo contatore."""

    __tablename__ = "energia_contatori"
    __table_args__ = (UniqueConstraint("vettore", "codice", name="uq_energia_contatori"),)

    id: Mapped[int] = _id()
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Facoltativo: il padiglione servito")
    vettore: Mapped[str] = mapped_column(String(30), info=_i("Vettore", tipo="scelta", opzioni=list(VETTORI)))
    codice: Mapped[str] = mapped_column(String(40), info=_i(
        "Codice del punto", aiuto="POD, PDR (14 cifre), contratto dell'acqua, punto del teleriscaldamento"))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    stato: Mapped[str] = mapped_column(String(10), default="attivo", info=_i("Stato", tipo="scelta", opzioni=list(STATI_CONTATORE)))
    matricola: Mapped[str | None] = mapped_column(String(40), info=_i("Matricola del contatore"))
    codice_impianto: Mapped[str | None] = mapped_column(String(40), info=_i("Codice impianto", aiuto="Del distributore o gestore"))
    toponimo: Mapped[str | None] = mapped_column(String(40), info=_i("Toponimo", aiuto="Via, viale, piazza…"))
    indirizzo: Mapped[str | None] = mapped_column(String(200), info=_i("Indirizzo di fornitura", aiuto="Senza toponimo né civico"))
    civico: Mapped[str | None] = mapped_column(String(20), info=_i("Civico"))
    cap: Mapped[str | None] = mapped_column(String(5), info=_i("CAP", formato=r"^[0-9]{5}$", aiuto="5 cifre"))
    comune: Mapped[str | None] = mapped_column(String(100), info=_i("Comune di fornitura"))
    provincia: Mapped[str | None] = mapped_column(String(2), info=_i("Provincia", formato=r"^[A-Z]{2}$", aiuto="Sigla, 2 lettere"))
    tensione_v: Mapped[int | None] = mapped_column(Integer, info=_i("Tensione (V)", aiuto="Es. 220, 380, 15000"))
    classe_tensione: Mapped[str | None] = mapped_column(String(2), info=_i(
        "Bassa, media o alta tensione", tipo="scelta", opzioni=list(CLASSI_TENSIONE), aiuto="Vuota: ricavata dalla tensione in V"))
    trifase: Mapped[bool | None] = mapped_column(Boolean, info=_i("Trifase"))
    potenza_impegnata_kw: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Potenza impegnata (kW)"))
    potenza_disponibile_kw: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Potenza disponibile (kW)"))
    distributore: Mapped[str | None] = mapped_column(String(150), info=_i("Distributore"))
    remi: Mapped[str | None] = mapped_column(String(20), info=_i("REMI", aiuto="Codice della cabina del gas"))
    uso: Mapped[str | None] = mapped_column(String(100), info=_i(
        "Uso", aiuto="Es. CAR, servizio energia, antincendio, uso diverso da domestico"))
    tipo_utilizzo: Mapped[str | None] = mapped_column(String(60), info=_i("Tipo di utilizzo", aiuto="Es. Servizio pubblico, Usi diversi"))
    categoria_uso: Mapped[str | None] = mapped_column(String(150), info=_i("Categoria d'uso", aiuto="Gas: es. C1 - Riscaldamento"))
    disalimentabile: Mapped[bool | None] = mapped_column(Boolean, info=_i("Disalimentabile"))
    classe_misuratore: Mapped[str | None] = mapped_column(String(40), info=_i("Classe del misuratore", aiuto="Gas: es. G25; acqua: calibro"))
    cifre_contatore: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Cifre del contatore"))
    matricola_correttore: Mapped[str | None] = mapped_column(String(40), info=_i("Matricola del correttore"))
    cifre_correttore: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Cifre del correttore"))
    capacita_giornaliera: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Capacità giornaliera (Smc)"))
    cogeneratore: Mapped[bool | None] = mapped_column(Boolean, info=_i("Cogeneratore"))
    consumo_annuo: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), info=_i(
        "Consumo annuo stimato", aiuto="kWh, Smc, m³ o kWh termici secondo il vettore"))
    fornitore: Mapped[str | None] = mapped_column(String(150), info=_i("Fornitore attuale"))
    cuu: Mapped[str | None] = mapped_column(String(6), info=_i("CUU", formato=r"^[A-Za-z0-9]{6}$", aiuto="Codice univoco ufficio: 6 caratteri"))
    centro_costo: Mapped[str | None] = mapped_column(String(40), info=_i("Centro di costo"))
    aliquota_iva: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Aliquota IVA (%)", minimo=0, massimo=100))
    accise: Mapped[str | None] = mapped_column(String(12), info=_i("Accise", tipo="scelta", opzioni=list(ACCISE)))
    attivita_agevolata: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Attività nel sito (agevolazioni)", aiuto="Attività esercitata nel sito, per l'elenco delle agevolazioni IVA e accise"))
    licenza: Mapped[str | None] = mapped_column(String(150), info=_i("Licenza", aiuto="Licenza o titolo dell'accisa agevolata"))
    ufficio_adm: Mapped[str | None] = mapped_column(String(100), info=_i("Ufficio delle dogane"))
    data_attivazione: Mapped[date | None] = mapped_column(Date, info=_i("Attivazione"))
    data_cessazione: Mapped[date | None] = mapped_column(Date, info=_i("Cessazione"))
    fonte_sincronizzazione: Mapped[str] = mapped_column(String(10), default="manuale", info=_i(
        "Sincronizzazione", tipo="scelta", opzioni=list(FONTI_SINCRONIZZAZIONE)))
    id_elyx: Mapped[str | None] = mapped_column(String(60), info=_i("ID in Elyx"))
    id_ento: Mapped[str | None] = mapped_column(String(60), info=_i("ID in Ento"))
    ultimo_aggiornamento: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Ultima sincronizzazione", sola_lettura=True))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note"))


class Consumo(_Sistema, BaseDati):
    """Consumo di un contatore in un mese (o nell'anno intero), secondo una fonte."""

    __tablename__ = "energia_consumi"
    __table_args__ = (UniqueConstraint("contatore_id", "anno", "mese", "fonte", name="uq_energia_consumi"),)

    id: Mapped[int] = _id()
    contatore_id: Mapped[int] = _fk("energia_contatori", "Contatore", nullable=False)
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno"))
    mese: Mapped[int] = mapped_column(SmallInteger, default=0, info=_i("Mese", minimo=0, massimo=12, aiuto="0 = anno intero"))
    consumo: Mapped[Decimal | None] = mapped_column(Numeric(16, 3), info=_i("Consumo"))
    unita: Mapped[str] = mapped_column(String(10), info=_i("Unità", tipo="scelta", opzioni=list(UNITA_AMMESSE)))
    f1: Mapped[Decimal | None] = mapped_column(Numeric(16, 3), info=_i("F1"))
    f2: Mapped[Decimal | None] = mapped_column(Numeric(16, 3), info=_i("F2"))
    f3: Mapped[Decimal | None] = mapped_column(Numeric(16, 3), info=_i("F3"))
    reattiva: Mapped[Decimal | None] = mapped_column(Numeric(16, 3), info=_i("Energia reattiva (kvarh)"))
    potenza_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), info=_i("Potenza massima (kW)"))
    costo: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), info=_i("Costo (€)", aiuto="Come nella fonte; dal foglio dei consumi, IVA compresa"))
    fonte: Mapped[str] = mapped_column(String(20), default="foglio", info=_i("Fonte", aiuto="foglio, elyx, ento, distributore…"))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note"))


class Convenzione(_Sistema, BaseDati):
    """Convenzione o contratto di fornitura a cui l'ente aderisce."""

    __tablename__ = "energia_convenzioni"

    id: Mapped[int] = _id()
    nome: Mapped[str] = mapped_column(String(150), info=_i("Convenzione"))
    vettore: Mapped[str] = mapped_column(String(30), info=_i("Vettore", tipo="scelta", opzioni=list(VETTORI)))
    centrale: Mapped[str | None] = mapped_column(String(150), info=_i("Centrale di committenza", aiuto="Soggetto aggregatore"))
    lotto: Mapped[str | None] = mapped_column(String(20), info=_i("Lotto"))
    classe_tensione: Mapped[str | None] = mapped_column(String(2), info=_i(
        "Classe di tensione del lotto", tipo="scelta", opzioni=list(CLASSI_TENSIONE),
        aiuto="Solo energia elettrica, se il lotto è di una classe sola"))
    fornitore: Mapped[str | None] = mapped_column(String(150), info=_i("Fornitore"))
    stato: Mapped[str] = mapped_column(String(12), default="in adesione", info=_i("Stato", tipo="scelta", opzioni=list(STATI_CONVENZIONE)))
    cig: Mapped[str | None] = mapped_column(String(10), info=_i("CIG", formato=r"^[A-Za-z0-9]{10}$", aiuto="10 caratteri"))
    cig_derivato: Mapped[str | None] = mapped_column(String(10), info=_i("CIG derivato", formato=r"^[A-Za-z0-9]{10}$", aiuto="10 caratteri"))
    numero_ordine: Mapped[str | None] = mapped_column(String(40), info=_i("Numero dell'ordine"))
    determina: Mapped[str | None] = mapped_column(String(60), info=_i("Determina", aiuto="Numero"))
    data_determina: Mapped[date | None] = mapped_column(Date, info=_i("Data della determina"))
    data_inizio: Mapped[date | None] = mapped_column(Date, info=_i("Inizio della fornitura"))
    data_fine: Mapped[date | None] = mapped_column(Date, info=_i("Fine della fornitura"))
    tipo_prezzo: Mapped[str | None] = mapped_column(String(12), info=_i("Tipo di prezzo", tipo="scelta", opzioni=list(TIPI_PREZZO)))
    contratto: Mapped[str | None] = mapped_column(String(10), info=_i("Contratto di AURA", aiuto="Codice del contratto in AURA, se c'è"))
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i("Cartella dei documenti"))
    mappatura: Mapped[dict[str, Any] | None] = mapped_column(JSON, info=_i("Mappatura del modulo di adesione", nascosta=True))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note"))


class PuntoConvenzione(_Sistema, BaseDati):
    """Contatore servito con una convenzione."""

    __tablename__ = "energia_convenzioni_punti"
    __table_args__ = (UniqueConstraint("convenzione_id", "contatore_id", name="uq_energia_convenzioni_punti"),)

    id: Mapped[int] = _id()
    convenzione_id: Mapped[int] = _fk("energia_convenzioni", "Convenzione", nullable=False)
    contatore_id: Mapped[int] = _fk("energia_contatori", "Contatore", nullable=False)
    data_inizio: Mapped[date | None] = mapped_column(Date, info=_i("Inizio", aiuto="Vuoto = quello della convenzione"))
    data_fine: Mapped[date | None] = mapped_column(Date, info=_i("Fine", aiuto="Vuoto = quella della convenzione"))
    volume_stimato: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), info=_i("Volume annuo stimato"))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note"))


TABELLE: dict[str, Tabella] = {
    "energia_contatori": Tabella(Contatore, "contatori", "codice", lambda o: " · ".join(
        x for x in (f"{NOME_CODICE.get(o.vettore, o.vettore)} {o.codice}", " ".join(y for y in (o.indirizzo, o.comune) if y)) if x)),
    "energia_consumi": Tabella(Consumo, "contatori", "anno", lambda o: f"{o.anno}/{o.mese:02d}" if o.mese else str(o.anno),
                               sola_lettura=True),
    "energia_convenzioni": Tabella(Convenzione, "utenze", "nome", lambda o: f"{o.nome}{f' lotto {o.lotto}' if o.lotto else ''}"),
    "energia_convenzioni_punti": Tabella(PuntoConvenzione, "utenze"),
}


# -------------------------------------------------------------------- regole


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    def v(campo: str) -> Any:
        return valori[campo] if campo in valori else getattr(attuale, campo, None)

    if tabella == "energia_contatori":
        if {"codice", "vettore"} & set(valori):
            valori["codice"] = codice_punto(v("vettore"), v("codice"))
            await _unico(sessione, valori["codice"], v("vettore"), attuale)
        if valori.get("tensione_v") and v("vettore") == ELETTRICITA and "classe_tensione" not in valori:
            from common.energia.moduli_adesione import classe_tensione

            valori["classe_tensione"] = classe_tensione(valori["tensione_v"])
        if v("padiglione_id") and {"padiglione_id", "sede_id"} & set(valori):
            sede = await sessione.scalar(select(Padiglione.sede_id).where(Padiglione.id == v("padiglione_id")))
            if sede != v("sede_id"):
                raise RegolaViolata("Il padiglione è di un'altra sede")
        if v("data_cessazione") and "data_cessazione" in valori and "stato" not in valori and v("data_cessazione") <= date.today():
            valori["stato"] = "cessato"
    elif tabella == "energia_convenzioni":
        if v("data_inizio") and v("data_fine") and v("data_fine") < v("data_inizio"):
            raise RegolaViolata("La fine della fornitura è prima dell'inizio")
        if v("data_fine") and v("data_fine") < date.today() and (v("stato") or IN_ADESIONE) in APERTE:
            valori["stato"] = SCADUTA
        if v("classe_tensione") and v("vettore") != ELETTRICITA:
            raise RegolaViolata("La classe di tensione vale solo per una convenzione di energia elettrica")
        if valori.get("contratto"):
            valori["contratto"] = valori["contratto"].strip().upper()
            if not await sessione.scalar(select(func.count(Contratto.id)).where(Contratto.codice == valori["contratto"])):
                raise RegolaViolata(f"In AURA non c'è un contratto con il codice {valori['contratto']}")
    elif tabella == "energia_convenzioni_punti" and {"convenzione_id", "contatore_id"} & set(valori):
        c = await sessione.scalar(select(Contatore.vettore).where(Contatore.id == v("contatore_id")))
        z = await sessione.scalar(select(Convenzione.vettore).where(Convenzione.id == v("convenzione_id")))
        if c != z:
            raise RegolaViolata(f"Il contatore è di {str(c).lower()} e la convenzione di {str(z).lower()}")
    return valori


async def scadi_convenzioni(sessione, oggi: date | None = None) -> int:
    """Le convenzioni finite passano a «scaduta» da sole, senza conferma (decisione dell'utente, 30/12/2026): il worker lo
    chiama una volta al giorno. Il giorno della fine la convenzione vale ancora."""
    righe = (await sessione.scalars(select(Convenzione).where(
        Convenzione.valido_al.is_(None), Convenzione.stato.in_(APERTE), Convenzione.data_fine < (oggi or date.today())))).all()  # fmt: skip
    for z in righe:
        z.stato, z.modificato_da = SCADUTA, "aura"
    return len(righe)


def codice_punto(vettore: str | None, codice: Any) -> str:
    """Codice del punto nella forma unica: POD in maiuscolo senza spazi, PDR a 14 cifre."""
    t = str(codice or "").strip()
    controllo = {ELETTRICITA: (pod, "un POD (IT, 3 cifre, E, 8 cifre)"), GAS: (pdr, "un PDR (14 cifre)")}.get(vettore or "")
    if controllo is None:
        return t
    if (c := controllo[0](t)) is None:
        raise RegolaViolata(f"«{t}» non è {controllo[1]}")
    return c


async def _unico(sessione, codice: str, vettore: str, attuale) -> None:
    q = select(Contatore.valido_al).where(Contatore.vettore == vettore, Contatore.codice == codice)
    if attuale is not None:
        q = q.where(Contatore.id != attuale.id)
    if (x := (await sessione.execute(q)).first()) is not None:
        raise RegolaViolata(f"Il contatore {codice} c'è già" + (" fra le righe eliminate: togli la data «Valido al» dallo storico"
                                                                if x[0] else ""))  # fmt: skip


# -------------------------------------------------------------------- scheda della sede


async def scheda_sede(sessione, sede) -> list[Sezione]:
    contatori = list((await sessione.scalars(select(Contatore).where(
        Contatore.sede_id == sede.id, Contatore.valido_al.is_(None)).order_by(Contatore.stato, Contatore.vettore, Contatore.codice))).all())  # fmt: skip
    if not contatori:
        return []
    from common.energia.consumi import volumi

    ids = [c.id for c in contatori]
    noti = await volumi(sessione, ids)
    righe = []
    for c in contatori:
        n = noti[c.id]
        righe.append([c.vettore, c.codice, c.uso or c.descrizione, c.matricola, n.anno_totale, n.totale, unita(c.vettore), c.fornitore,
                      c.stato])  # fmt: skip
    attivi = [c for c in contatori if c.stato == "attivo"]
    uscita = [Sezione("Contatori", "contatori", "informazione", campi=[
        (v, sum(c.vettore == v for c in attivi)) for v in VETTORI if any(c.vettore == v for c in attivi)
    ], colonne=["Vettore", "Codice", "Uso", "Matricola", "Anno", "Consumo", "Unità", "Fornitore", "Stato"], righe=righe)]  # fmt: skip
    from common.energia.edifici import con_padiglione, padiglioni_di

    codici_pad = {p.id: p.codice for p in await padiglioni_di(sessione, sede.id)}
    con_padiglione(uscita[0], [codici_pad.get(c.padiglione_id) for c in contatori])
    adesioni = (await sessione.execute(select(PuntoConvenzione, Convenzione).join(
        Convenzione, Convenzione.id == PuntoConvenzione.convenzione_id).where(
        PuntoConvenzione.contatore_id.in_(ids), PuntoConvenzione.valido_al.is_(None), Convenzione.valido_al.is_(None))
        .order_by(Convenzione.data_inizio.desc(), Convenzione.nome))).all()  # fmt: skip
    if adesioni:
        codici, oggi = {c.id: c.codice for c in contatori}, date.today()
        coperti = {p.contatore_id for p, z in adesioni if (fine := p.data_fine or z.data_fine) is None or fine >= oggi}
        scoperti = [c.codice for c in attivi if c.id not in coperti and c.vettore in (ELETTRICITA, GAS)]
        uscita.append(Sezione(
            "Convenzioni di fornitura", "utenze", "attenzione" if scoperti else "ok",
            f"Senza una convenzione in corso: {', '.join(scoperti)}" if scoperti else None,
            colonne=["Convenzione", "Lotto", "Fornitore", "Codice", "Inizio", "Fine", "Stato"],
            righe=[[z.nome, z.lotto, z.fornitore, codici[p.contatore_id], p.data_inizio or z.data_inizio, p.data_fine or z.data_fine, z.stato]
                   for p, z in adesioni]))  # fmt: skip
    return uscita
