"""Procedimento → Esecuzione, parti comuni a Materiali e CAM e a Sicurezza di cantiere: contratto, salvataggi senza sovrascriversi, documenti.

I file vanno nella cartella del contratto, fase 48 (esecuzione); il database ne conserva il percorso relativo. Togliere un documento da AURA
non cancella il file."""

from __future__ import annotations

import asyncio
import hashlib
import mimetypes
from datetime import date
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import FileStorage

from auth.gruppi import verifica_voce
from common import atti_aura as aa
from common import gruppi as G
from common.esecuzione import documentazione as DOC
from common.esecuzione.modelli_materiali import Documento, adesso
from common.fasi_contratti import fase_da_cartella
from deps import audit, db, ente_id, impostazioni, utente
from routers import procedimento as PR
from web import ErroreApi, allegato, nessun_contenuto

VOCE = "procedimento.esecuzione"
FASE = "48"
ESTENSIONI = ("pdf", "p7m", "jpg", "jpeg", "png", "docx", "odt", "xlsx", "ods", "zip")
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
SOVRASCRITTO = "Nel frattempo qualcun altro ha salvato: ricarica la pagina e riprova"

contratto = PR._leggi
testata = PR._testata


async def modificabile(d: PR.Dati) -> bool:
    return (await PR._permessi()).contratto_visibile(d.id)


def errore(messaggio: str | None) -> None:
    """422 se c'è un messaggio."""
    if messaggio:
        raise ErroreApi(NON_VALIDO, messaggio)


async def riga(modello: Any, id_: str, contratto_id: int, nome: str) -> Any:
    x = await db().get(modello, id_[:36])
    if x is None or x.ente_id != ente_id() or x.contratto_id != contratto_id or x.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"{nome} non trovato in questo contratto")
    return x


async def righe(modello: Any, contratto_id: int, *condizioni: Any) -> list[Any]:
    q = select(modello).where(modello.ente_id == ente_id(), modello.contratto_id == contratto_id, modello.eliminato_il.is_(None), *condizioni)
    # populate_existing: `aggiorna` scrive senza passare dagli oggetti già letti
    return list(await db().scalars(q.order_by(modello.created_at, modello.id).execution_options(populate_existing=True)))


async def aggiorna(x: Any, versione: int, valori: dict[str, Any]) -> None:
    """Scrive [valori] solo se la riga è ancora alla [versione] letta dall'utente, altrimenti 409. Non chiude la transazione."""
    m = type(x)
    r = await db().execute(update(m).where(m.id == x.id, m.versione == versione, m.eliminato_il.is_(None)).values(
        **valori, versione=versione + 1, modificato_da=utente().username[:150], updated_at=adesso()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, SOVRASCRITTO)


async def nuova_o_aggiorna(modello: Any, chiave: dict[str, Any], versione: int, valori: dict[str, Any]) -> None:
    """Per le tabelle con una sola riga per chiave: [versione] 0 = l'utente non l'ha trovata."""
    q = select(modello).filter_by(ente_id=ente_id(), **chiave)
    x = (await db().scalars(q)).first()
    if x is not None:
        return await aggiorna(x, versione, valori)
    if versione:
        raise ErroreApi(HTTPStatus.CONFLICT, SOVRASCRITTO)
    nome = utente().username[:150]
    db().add(modello(ente_id=ente_id(), **chiave, **valori, creato_da=nome, modificato_da=nome))
    try:
        await db().flush()
    except IntegrityError as e:  # un collega l'ha creata nello stesso momento
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, SOVRASCRITTO) from e


async def elimina(x: Any, entita: str, dettaglio: dict[str, Any], ambito: str | None = None):
    """Toglie la riga e, con [ambito], i suoi documenti: i file restano nella cartella."""
    if ambito:
        await db().execute(update(Documento).where(Documento.ente_id == ente_id(), Documento.contratto_id == x.contratto_id, Documento.ambito == ambito, Documento.oggetto_id == x.id,
                                                   Documento.eliminato_il.is_(None)).values(eliminato_il=adesso(), modificato_da=utente().username[:150])
                           .execution_options(synchronize_session=False))  # fmt: skip
    x.eliminato_il, x.modificato_da = adesso(), utente().username[:150]
    audit(db(), utente(), entita, x.id, "ELIMINA", {"contratto_id": x.contratto_id, **dettaglio})
    await db().commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- documenti


class DocumentoIn(BaseModel):
    """Campi del modulo insieme al file (facoltativo: un documento si può registrare senza)."""

    tipo: str = Field(max_length=20)
    nome: str | None = Field(None, max_length=255)
    numero: str | None = Field(None, max_length=60)
    data: date | None = None
    scadenza: date | None = None
    testo: str | None = Field(None, max_length=20000)
    note: str | None = Field(None, max_length=1000)

    @field_validator("*", mode="before")
    @classmethod
    def _vuoto(cls, v: Any) -> Any:
        """Un campo vuoto del modulo è un campo che manca."""
        return None if isinstance(v, str) and not v.strip() else v


class DocumentoModifica(DocumentoIn):
    versione: int
    nome: str = Field(min_length=1, max_length=255)
    esito: Literal["idoneo", "da_integrare"] | None = None
    esito_il: date | None = None
    esito_da: str | None = Field(None, max_length=150)


def vista(d: Documento) -> dict[str, Any]:
    return {k: getattr(d, k) for k in ("id", "ambito", "oggetto_id", "tipo", "nome", "numero", "data", "scadenza", "esito", "esito_il", "esito_da", "testo", "note",
                                       "versione", "creato_da", "dimensione")} | {"ha_file": bool(d.percorso), "pdf": (d.percorso or "").lower().endswith(".pdf"), "stato": DOC.stato(d, date.today())}  # fmt: skip


async def documenti(contratto_id: int, *ambiti: str) -> list[Documento]:
    return await righe(Documento, contratto_id, *([Documento.ambito.in_(ambiti)] if ambiti else []))


def _date(data: date | None, scadenza: date | None) -> None:
    if data and data > date.today():
        errore("La data del documento è nel futuro")
    if data and scadenza and scadenza < data:
        errore("La scadenza è prima della data del documento")


async def _file(f: FileStorage | None) -> tuple[str, str, bytes] | None:
    """(nome, estensione, contenuto) del file caricato."""
    limite = impostazioni().upload_max_mb
    if f is None or not f.filename:
        return None
    nome = Path(f.filename.replace("\\", "/")).name
    est = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if est not in ESTENSIONI:
        errore("File non ammesso: carica " + ", ".join(ESTENSIONI))
    contenuto = await asyncio.to_thread(f.read, limite * 1024 * 1024 + 1)
    if len(contenuto) > limite * 1024 * 1024:
        errore(f"File oltre {limite} MB")
    if not contenuto:
        errore("Il file è vuoto")
    if est == "pdf" and b"%PDF-" not in contenuto[:1024]:
        errore("Il file si chiama .pdf ma non è un PDF")
    return nome[-255:], est, contenuto


async def _cartella_fase(d: PR.Dati, sottocartella: str) -> tuple[Path, Path]:
    """(cartella del contratto, cartella dove scrivere). La fase è quella già sul disco o, se manca, si crea."""
    base, avviso = await PR._cartella(d)
    if base is None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"{avviso}: puoi registrare il documento senza file")

    def trova() -> Path | None:
        return next((x for x in sorted(base.iterdir()) if x.is_dir() and not x.is_symlink() and fase_da_cartella(x.name) == FASE), None)

    fase = await asyncio.to_thread(trova)
    if fase is None:
        f = next((f for f in await aa.fasi_ente(db(), ente_id()) if f.codice == FASE), None)
        fase = base / (f.nome_sottocartella if f else "48_Esecuzione")
    cartella = fase / sottocartella
    if not aa.dentro(cartella, [base]):
        errore("La cartella è fuori da quella del contratto")
    return base, cartella


async def carica(d: PR.Dati, m: DocumentoIn, f: FileStorage | None, ambito: str, oggetto_id: str | None, tipi: dict[str, str], sottocartella: str, *,
                 scadenza_obbligatoria: tuple[str, ...] = (), proponi_scadenza: Any = None) -> Documento:  # fmt: skip
    """Registra un documento, con il file nella cartella del contratto se c'è. Chiude la transazione."""
    if m.tipo not in tipi:
        errore("Tipo di documento non previsto")
    scadenza = m.scadenza or (proponi_scadenza(m.tipo, m.data) if proponi_scadenza else None)
    _date(m.data, scadenza)
    if m.tipo in scadenza_obbligatoria and scadenza is None:
        errore(f"{tipi[m.tipo]}: scrivi la scadenza o la data")
    file = await _file(f)
    nome = (m.nome or "").strip() or (file[0] if file else "")
    if not nome:
        errore("Carica un file oppure scrivi il nome del documento")
    x = Documento(ente_id=ente_id(), contratto_id=d.c.id, ambito=ambito, oggetto_id=oggetto_id, tipo=m.tipo, nome=nome[:255], numero=m.numero, data=m.data, scadenza=scadenza,
                  testo=m.testo, note=m.note, creato_da=utente().username[:150], modificato_da=utente().username[:150])  # fmt: skip
    if file:
        base, cartella = await _cartella_fase(d, sottocartella)
        originale, est, contenuto = file
        senza = originale[: -len(est) - 1]
        if est == "p7m" and senza.rsplit(".", 1)[-1].lower() in ESTENSIONI and "." in senza:  # «verbale.pdf.p7m» resta così
            senza, interno = senza.rsplit(".", 1)
            est = f"{interno.lower()}.p7m"
        try:
            p = await asyncio.to_thread(aa.salva_documento, cartella, aa.nome_file(senza, m.data or date.today(), est, tipi[m.tipo]), contenuto)
        except OSError as e:
            raise ErroreApi(HTTPStatus.CONFLICT, "Non riesco a scrivere nella cartella del contratto: controlla i permessi della condivisione") from e
        x.percorso, x.sha256, x.dimensione = p.relative_to(base).as_posix(), hashlib.sha256(contenuto).hexdigest(), len(contenuto)
    db().add(x)
    await db().flush()
    audit(db(), utente(), "esec_documentazione", x.id, "CREA", {"contratto_id": d.c.id, "ambito": ambito, "tipo": m.tipo, "file": bool(file)})
    await db().commit()
    return x


async def modifica(contratto_id: int, documento_id: str, m: DocumentoModifica, ambiti: tuple[str, ...], tipi: dict[str, str], scadenza_obbligatoria: tuple[str, ...] = ()) -> None:
    x = await riga(Documento, documento_id, contratto_id, "Documento")
    if x.ambito not in ambiti or m.tipo not in tipi:
        errore("Tipo di documento non previsto")
    _date(m.data, m.scadenza)
    if m.tipo in scadenza_obbligatoria and m.scadenza is None:
        errore(f"{tipi[m.tipo]}: scrivi la scadenza")
    if m.esito and m.tipo != "pos":
        errore("La verifica del CSE si scrive solo sul POS")
    if m.esito and (not (m.esito_da or "").strip() or m.esito_il is None):
        errore("Scrivi chi ha verificato il POS e in che data")
    if m.esito_il and m.esito_il > date.today():
        errore("La data della verifica è nel futuro")
    if m.esito and x.data and m.esito_il < x.data:
        errore("La verifica è prima della data del POS")
    valori = m.model_dump(exclude={"versione"})
    if not m.esito:
        valori |= {"esito_il": None, "esito_da": None}
    await aggiorna(x, m.versione, valori)
    audit(db(), utente(), "esec_documentazione", x.id, "MODIFICA", {"contratto_id": contratto_id, "tipo": m.tipo, "esito": m.esito})
    await db().commit()


async def togli(contratto_id: int, documento_id: str, ambiti: tuple[str, ...]):
    x = await riga(Documento, documento_id, contratto_id, "Documento")
    if x.ambito not in ambiti:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato in questo contratto")
    return await elimina(x, "esec_documentazione", {"tipo": x.tipo, "nome": x.nome})


async def scarica(d: PR.Dati, documento_id: str, ambiti: tuple[str, ...]):
    """Con «Mostra» si guardano i PDF nel browser; gli altri formati si scaricano con «Usa»."""
    from routers.corrispondenza import _nome_ascii

    x = await riga(Documento, documento_id, d.c.id, "Documento")
    if x.ambito not in ambiti:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato in questo contratto")
    if not x.percorso:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Questo documento è registrato senza file")
    base, _ = await PR._cartella(d)
    pieno = base / x.percorso if base is not None else None
    if pieno is None or not pieno.is_file() or pieno.is_symlink() or not aa.dentro(pieno, [base]):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nella cartella del contratto: può essere stato spostato o rinominato")
    contenuto = await asyncio.to_thread(pieno.read_bytes)
    pdf = pieno.suffix.lower() == ".pdf" and b"%PDF-" in contenuto[:1024]
    if not pdf:
        await verifica_voce(VOCE, G.USA)
    audit(db(), utente(), "esec_documentazione", x.id, "APRE_FILE", {"contratto_id": d.c.id})
    await db().commit()
    return allegato(contenuto, "application/pdf" if pdf else mimetypes.guess_type(pieno.name)[0] or "application/octet-stream", _nome_ascii(pieno.name), in_linea=pdf)
