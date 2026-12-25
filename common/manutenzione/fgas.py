"""F-gas (23/12/2026, semplificato il 24/12/2026): apparecchiature con gas fluorurati a effetto serra, con ciò che si calcola
dalla targa (CO2 equivalente, cadenza dovuta del controllo delle perdite, divieti di ricarica) e i documenti.

Regolamento (UE) 2024/573 (articoli citati nel codice). Controlli e interventi stanno nel gestionale tecnico dell'ente."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Numeric, SmallInteger, String, select
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione import figlie as F
from common.manutenzione.base import ConDocumenti, Impianto, InSede, RegolaViolata, Tabella, unito
from common.nocobase.modelli import BaseNocobase, _i, _id, _Sistema

D = Decimal
ZERO = D(0)
# GWP a 100 anni dell'Allegato II, sezione 1 (gas insaturi: per loro la soglia è in kg, non in tonnellate di CO2)
YF, ZE, ZD = D("0.501"), D("1.37"), D("3.88")


@dataclass(frozen=True)
class Gas:
    """gwp: del gas o della miscela secondo il regolamento; insaturi: {GWP: frazione in peso} dei gas dell'Allegato II sez. 1."""

    gwp: Decimal
    insaturi: dict[Decimal, Decimal] = field(default_factory=dict)

    @property
    def quota_kg2(self) -> Decimal:
        return sum(self.insaturi.values(), D(0))

    @property
    def gwp2(self) -> Decimal:
        return sum((g * q for g, q in self.insaturi.items()), D(0))


def _g(gwp: str, **insaturi: str) -> Gas:
    return Gas(D(gwp), {{"yf": YF, "ze": ZE, "zd": ZD}[k]: D(v) for k, v in insaturi.items()})


# Gas puri: Allegati I (HFC dal quarto rapporto IPCC, SF6 dal sesto) e II del regolamento. Miscele: media pesata
# dell'Allegato VI, valori e composizioni della tabella dell'agenzia federale tedesca per l'ambiente (UBA, marzo 2026,
# colonna «F-gas R.»): https://www.umweltbundesamt.de/system/files/document/2026-03_Global%20Warming%20Potential_GWP_AR4_AR5_Regulation2024-573_Homepage_english_D2P.pdf
GAS: dict[str, Gas] = {
    "R-32": _g("675"), "R-134a": _g("1430"), "R-410A": _g("2088"), "R-407C": _g("1774"), "R-404A": _g("3922"), "R-507A": _g("3985"),
    "R-407A": _g("2107"), "R-407F": _g("1825"), "R-407H": _g("1495"), "R-413A": _g("2095"), "R-417A": _g("2346"),
    "R-422A": _g("3143"), "R-422D": _g("2729"), "R-427A": _g("2138"), "R-434A": _g("3245"), "R-437A": _g("1805"),
    "R-438A": _g("2264"), "R-442A": _g("1888"), "R-453A": _g("1765"),
    "R-448A": _g("1386", yf="0.20", ze="0.07"), "R-449A": _g("1396", yf="0.253"), "R-450A": _g("601", ze="0.58"),
    "R-452A": _g("2139", yf="0.30"), "R-452B": _g("697", yf="0.26"), "R-454A": _g("237", yf="0.65"),
    "R-454B": _g("465", yf="0.311"), "R-454C": _g("146", yf="0.785"), "R-455A": _g("146", yf="0.755"),
    "R-513A": _g("629", yf="0.56"), "R-515B": _g("288", ze="0.911"),
    "R-1234yf": _g("0.501", yf="1"), "R-1234ze": _g("1.37", ze="1"), "R-1233zd": _g("3.88", zd="1"),
    "R-23": _g("14800"), "R-508B": _g("13504"), "R-125": _g("3500"), "R-227ea": _g("3220"), "R-236fa": _g("9810"), "SF6": _g("24300"),
}  # fmt: skip
ALTRO = "altro"

CONDIZIONAMENTO = "condizionamento d'aria"
POMPA = "pompa di calore"
CHILLER_CLIMA = "gruppo frigorifero per climatizzazione"
CHILLER_FREDDO = "gruppo frigorifero per refrigerazione o processo"
REFRIGERAZIONE = "refrigerazione"
ANTINCENDIO = "protezione antincendio"
RANKINE = "ciclo Rankine a fluido organico"
COMMUTATORE = "commutatore elettrico"
TIPI = (CONDIZIONAMENTO, POMPA, CHILLER_CLIMA, REFRIGERAZIONE, CHILLER_FREDDO, ANTINCENDIO, COMMUTATORE, RANKINE)
_CLIMA = (CONDIZIONAMENTO, POMPA, CHILLER_CLIMA)
_FREDDO = (REFRIGERAZIONE, CHILLER_FREDDO)


class Apparecchiatura(_Sistema, ConDocumenti, Impianto, BaseNocobase):
    __tablename__ = "mt_fgas_apparecchiature"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(60), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI)))
    matricola: Mapped[str | None] = mapped_column(String(100), info=_i("Marca, modello, matricola"))
    codice_banca_dati: Mapped[str | None] = mapped_column(String(60), info=_i(
        "Codice nella Banca dati F-gas", aiuto="Codice univoco dell'apparecchiatura, sul rapporto d'intervento"))
    gas: Mapped[str] = mapped_column(String(20), info=_i(
        "Gas", tipo="scelta", opzioni=[*GAS, ALTRO], aiuto="«altro»: scrivi il GWP. I gas naturali (R-290, R-744, ammoniaca) non sono F-gas"))
    carica_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), info=_i("Carica (kg)", aiuto="Carica nominale di ogni circuito unico: quella dell'etichetta"))
    gwp: Mapped[Decimal | None] = mapped_column(Numeric(9, 3), info=_i(
        "GWP", aiuto="Dagli allegati I, II e VI del Reg. (UE) 2024/573: si riempie scegliendo il gas, si può correggere"))
    installata_il: Mapped[date | None] = mapped_column(Date, info=_i("Installata il"))
    ermetica: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Ermeticamente sigillata", aiuto="Solo se etichettata come tale: niente controlli sotto 10 t CO2 eq (gas dell'Allegato II: sotto 2 kg)"))
    residenziale: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "In edificio residenziale", aiuto="Ermetica, etichettata e con meno di 3 kg in un edificio residenziale: niente controlli (art. 5 c. 1)"))
    commutatore_esente: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Commutatore esente", aiuto="Solo commutatori: perdita provata sotto lo 0,1% l'anno ed etichetta, oppure controllo di pressione o densità con allarme"))
    rilevamento: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Rilevamento delle perdite", aiuto="Sistema automatico che avvisa il gestore o l'impresa: raddoppia l'intervallo; obbligatorio da 500 t (art. 6)"))
    sotto_50: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Raffredda sotto -50 °C", aiuto="Es. congelatori a -80 °C: esclusi dai divieti di ricarica della refrigerazione (art. 13)"))
    co2eq_t: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), info=_i(
        "CO2 equivalente (t)", sola_lettura=True, aiuto="Carica x GWP / 1000"))
    insaturi_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), info=_i(
        "Gas dell'Allegato II (kg)", sola_lettura=True, aiuto="Kg di R-1234yf, R-1234ze, R-1233zd, anche nelle miscele: da 1 kg serve il controllo"))
    controllo_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Controllo perdite dovuto ogni (mesi)", sola_lettura=True, aiuto="Art. 5 c. 6; vuoto: non dovuto o dati mancanti. Si programma nel gestionale tecnico"))
    divieto_ricarica: Mapped[str | None] = mapped_column(String(255), info=_i("Divieti di ricarica", sola_lettura=True, aiuto="Art. 13 del regolamento"))
    da_fare: Mapped[str | None] = mapped_column(String(500), info=_i("Da sistemare", sola_lettura=True))


# --------------------------------------------------------------------------- regole

@dataclass(frozen=True)
class Calcolo:
    co2eq: Decimal | None = None  # tonnellate di tutta la carica
    co2eq1: Decimal = ZERO  # dei soli gas dell'Allegato I
    kg2: Decimal = ZERO  # kg dei gas dell'Allegato II, sezione 1
    mesi: int | None = None
    rilevamento_obbligatorio: bool = False


def _mesi(valore: Decimal, medio: int, alto: int) -> int:
    return 3 if valore >= alto else 6 if valore >= medio else 12


def calcola(a: Any) -> Calcolo:
    """Soglie degli artt. 5 e 6. Nelle miscele valgono separatamente le tonnellate dei gas dell'Allegato I e i kg di quelli
    dell'Allegato II, sezione 1 (FAQ della Commissione sull'art. 5): basta una delle due, conta la cadenza più stretta."""
    kg, gwp = F.numero(a.carica_kg), F.numero(a.gwp)
    if kg is None or gwp is None:
        return Calcolo()
    gas = GAS.get(a.gas)
    t1 = kg * max(gwp - (gas.gwp2 if gas else D(0)), D(0)) / 1000
    kg2 = kg * (gas.quota_kg2 if gas else D(0))
    if gas and gas.quota_kg2 == 1:
        t1 = D(0)
    # art. 5 c. 1: da 5 t o da 1 kg; ermetiche ed etichettate escluse sotto 10 t o sotto 2 kg, nelle case sotto 3 kg
    per_t, per_kg = t1 >= 5, kg2 >= 1
    if a.ermetica:
        per_t, per_kg = t1 >= 10, kg2 >= 2
        if a.residenziale and kg < 3:
            per_t = per_kg = False
    if a.tipo == COMMUTATORE and (a.commutatore_esente or kg - kg2 < 6):
        per_t = per_kg = False
    # art. 5 c. 6: 12, 6 (da 50 t o 10 kg), 3 mesi (da 500 t o 100 kg); il doppio con il rilevamento
    mesi = min([_mesi(t1, 50, 500)] * per_t + [_mesi(kg2, 10, 100)] * per_kg, default=None)
    # art. 6 c. 1 e 2: da 500 t (o 100 kg); commutatori e Rankine solo da 500 t e installati dal 2017
    if a.tipo in (COMMUTATORE, RANKINE):
        obbligo = t1 >= 500 and (a.installata_il is None or a.installata_il >= date(2017, 1, 1))
    else:
        obbligo = t1 >= 500 or kg2 >= 100
    return Calcolo(kg * gwp / 1000, t1, kg2, mesi * (2 if a.rilevamento else 1) if mesi else None, obbligo)


def divieti(tipo: str, gwp: Decimal | None, sotto_50: bool = False) -> list[tuple[date, date | None, str]]:
    """Divieti di ricarica dell'art. 13: (dal, fine della deroga per rigenerato e riciclato o None, che cosa)."""
    if gwp is None or (tipo in _FREDDO and sotto_50):
        return []
    r = []
    if tipo in _FREDDO and gwp >= 2500:  # c. 3 (dal 2025 senza la soglia di 40 t)
        r.append((date(2025, 1, 1), date(2030, 1, 1), "refrigerazione, GWP da 2500 (art. 13 c. 3)"))
    if tipo in _CLIMA and gwp >= 2500:  # c. 4
        r.append((date(2026, 1, 1), date(2032, 1, 1), "condizionamento e pompe di calore, GWP da 2500 (art. 13 c. 4)"))
    if tipo == REFRIGERAZIONE and 750 <= gwp < 2500:  # c. 5, esclusi i gruppi frigoriferi; oltre 2500 vale già il c. 3
        r.append((date(2032, 1, 1), None, "refrigerazione fissa, GWP da 750 (art. 13 c. 5)"))
    return r


def _descrivi(dal: date, fine: date | None, cosa: str) -> str:
    return f"Gas vergine vietato dal {F.gma(dal)}" + (f", rigenerato o riciclato ammesso fino al {F.gma(fine - timedelta(days=1))}"
                                                     if fine else ", rigenerato o riciclato ammesso") + f": {cosa}"  # fmt: skip


def stato_apparecchiatura(a: Any) -> dict[str, Any]:
    """Ciò che si calcola dai dati di targa."""
    c = calcola(a)
    note = ["servono la carica e il GWP"] * (a.carica_kg is None or a.gwp is None)
    if c.rilevamento_obbligatorio and not a.rilevamento:
        note.append("rilevamento delle perdite obbligatorio (art. 6) e non presente")
    return {"co2eq_t": None if c.co2eq is None else round(c.co2eq, 3), "insaturi_kg": None if c.co2eq is None else round(c.kg2, 3),
            "controllo_mesi": c.mesi, "divieto_ricarica": F.testo([_descrivi(*d) for d in divieti(a.tipo, F.numero(a.gwp), bool(a.sotto_50))], 255),
            "da_fare": None if a.stato == "dismesso" else F.testo(note)}  # fmt: skip


async def prepara_apparecchiatura(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    F.non_negativi(valori, carica_kg="Carica", gwp="GWP")
    u = unito(valori, attuale, "gas", "gwp")
    cambia_gas = "gas" in valori and (attuale is None or valori["gas"] != attuale.gas)
    # la tabella vale se il GWP manca o se si cambia gas lasciando il GWP di prima
    if u["gas"] in GAS and (u["gwp"] is None or (cambia_gas and attuale is not None and valori.get("gwp", attuale.gwp) == attuale.gwp)):
        valori["gwp"] = GAS[u["gas"]].gwp
    elif u["gas"] == ALTRO and cambia_gas and attuale is not None and "gwp" not in valori:
        valori["gwp"] = None  # il GWP del gas di prima non vale più
    return valori


async def dopo_apparecchiatura(sessione, o) -> None:
    F.imposta(o, stato_apparecchiatura(o))
    await sessione.flush()


class DichiarazioneFgas(_Sistema, InSede, BaseNocobase):
    """Dichiarazione annuale sui gas fluorurati (utente, 25/12/2026). Nessuna scadenza calcolata: quella all'ISPRA del 31 maggio
    è stata sostituita dalla Banca dati del D.P.R. 146/2018, quindi il termine, se c'è, lo scrive l'ufficio."""

    __tablename__ = "mt_fgas_dichiarazioni"

    id: Mapped[int] = _id()
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=2000, massimo=2100, aiuto="Anno a cui si riferiscono i dati"))
    termine: Mapped[date | None] = mapped_column(Date, info=_i("Entro il", aiuto="Facoltativo: scritto qui compare fra le scadenze finché non è presentata"))
    presentata_il: Mapped[date | None] = mapped_column(Date, info=_i("Presentata il"))
    protocollo: Mapped[str | None] = mapped_column(String(100), info=_i("Protocollo o ricevuta"))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Da presentare entro", sola_lettura=True))


async def prepara_dichiarazione(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    F.non_futura(valori, presentata_il="Presentata il")
    u = unito(valori, attuale, "sede_id", "padiglione_id", "anno", "termine", "presentata_il")
    m = DichiarazioneFgas
    q = select(m.id).where(m.sede_id == u["sede_id"], m.padiglione_id == u["padiglione_id"], m.anno == u["anno"], m.valido_al.is_(None))
    if attuale is not None:
        q = q.where(m.id != attuale.id)
    if (await sessione.scalars(q.limit(1))).first() is not None:
        raise RegolaViolata(f"La dichiarazione del {u['anno']} c'è già per questa sede: correggi quella riga")
    valori["prossima_scadenza"] = None if u["presentata_il"] else u["termine"]
    return valori


def etichetta(o: Apparecchiatura) -> str:
    return " – ".join(x for x in (o.descrizione or o.matricola or o.tipo, o.codice_impianto, o.gas, o.ubicazione) if x)[:120]


TABELLE = [Tabella("mt_fgas_apparecchiature", Apparecchiatura, "manutenzione.fgas", "fgas", "Apparecchiature con F-gas", etichetta,
                   prepara=prepara_apparecchiatura, dopo=dopo_apparecchiatura, attesi=("libretto",)),
           Tabella("mt_fgas_dichiarazioni", DichiarazioneFgas, "manutenzione.fgas", "fgas", "Dichiarazioni annuali F-gas", lambda o: f"Dichiarazione F-gas {o.anno}",
                   ordine="anno", decrescente=True, scadenza="prossima_scadenza", prepara=prepara_dichiarazione)]  # fmt: skip
