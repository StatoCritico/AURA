"""R2 (MikeOSS) - Cronologia delle versioni dei documenti degli atti (common/versioni.py,
progettazione/mikeoss_versioni.md).

Oggetti: `bozza` (atto di «I miei atti») e `verbale` (verbale del controllo, per verifica).
L'atto caricato in «Controllo atti» non è una versione (decisione dell'11/12/2026); una versione
nasce solo se il contenuto del documento cambia (common/versioni.registra_versione). Chi vede l'oggetto vede le sue versioni e le verifica e
confronta; scaricare chiede «Usa» sulla scheda (come lo scaricamento del documento); ripristinare
e cancellare chiedono di poter modificare l'oggetto (bozza: ambito di «I miei atti»,
common/atti_aura.ambito_atti via ambito_bozze; cancellare: le regole di eliminazione dell'atto).

    GET    /api/v1/versioni/<oggetto>/<id>                       elenco (anche le cancellate)
    GET    /api/v1/versioni/<oggetto>/<id>/<n>/file              scarica la copia della versione n
    GET    /api/v1/versioni/<oggetto>/<id>/<n>/verifica          identico / modificato / mancante / non verificabile
    GET    /api/v1/versioni/<oggetto>/<id>/<n>/confronto?con=m   diff a righe (predefinito: la precedente)
    POST   /api/v1/versioni/<oggetto>/<id>/<n>/ripristina        nuova versione «ripristino della versione n»
    DELETE /api/v1/versioni/<oggetto>/<id>/<n>                   la segna «cancellata» (resta nell'elenco)

`registra_documento` è il gancio unico usato dagli altri router quando AURA scrive o consegna i
byte di un documento di un atto.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path

from common import atti_aura as aa
from common import formati
from common import versioni as V
from common.models import Bozza, Ruolo, User, Verifica, VersioneDocumento
from flask import Blueprint
from pydantic import BaseModel
from sqlalchemy import DateTime, func, select

import ambito_bozze as ab
from auth.gruppi import verifica_voce
from deps import audit, autenticato, db, ente_id, impostazioni, risorse, utente
from web import ErroreApi, allegato, parametri

bp = Blueprint("versioni", __name__, url_prefix="/api/v1/versioni")

VEDI, SCARICA, MODIFICA, ELIMINA = "vedi", "scarica", "modifica", "elimina"
NON_TROVATO = "Documento non trovato"


def cartella() -> Path:
    return V.cartella_versioni(impostazioni().archivio_dir)


async def registra_documento(
    sessione,
    oggetto: str,
    oggetto_id: str,
    contenuto: bytes,
    nome_file: str,
    *,
    percorso: str | None = None,
    formato: str | None = None,
    origine: str = "utente",
    nota: str | None = None,
    sorgente: bytes | None = None,
) -> VersioneDocumento | None:
    """Gancio unico: registra i byte appena scritti (o consegnati) come versione del documento,
    con l'ente e l'utente della richiesta, solo se il contenuto è cambiato rispetto all'ultima
    versione. [sorgente]: l'ODT composto da AURA da cui è stato prodotto il documento (per
    confrontare il contenuto indipendentemente dal formato). Non solleva: se la cronologia non è
    disponibile il lavoro principale prosegue (common/versioni.registra_versione_sicura)."""
    u = utente()
    return await V.registra_versione_sicura(
        sessione, ente_id=ente_id(), oggetto=oggetto, oggetto_id=str(oggetto_id), contenuto=contenuto,
        nome_file=nome_file, percorso=percorso, formato=formato, origine=origine,
        autore_id=u.id if u else None, nota=nota, cartella=cartella(), sorgente=sorgente,
    )  # fmt: skip


async def documento_cancellato(sessione, oggetto: str, oggetto_id: str) -> None:
    """Gancio per l'eliminazione dell'oggetto: le sue versioni restano, segnate «cancellate»."""
    await V.segna_cancellate_sicuro(sessione, ente_id(), oggetto, str(oggetto_id))


# --- permessi ---------------------------------------------------------------------------------


@dataclass
class Oggetto:
    tipo: str
    id: str
    bozza: Bozza | None = None
    radici: list[Path] | None = None

    def ammesso(self, p: Path) -> bool:
        return aa.dentro(p, self.radici or [])

    def destinazione(self) -> Path | None:
        if self.bozza is None or not self.bozza.percorso_salvataggio:
            return None
        p = Path(self.bozza.percorso_salvataggio)
        return p if self.ammesso(p) else None


async def _oggetto(sessione, tipo: str, oggetto_id: str, azione: str) -> Oggetto:
    """Controlla che l'utente possa fare [azione] sull'oggetto, con le regole dell'oggetto
    stesso; 404 se l'oggetto non c'è o non è nel suo ambito (non si rivela l'esistenza)."""
    u = utente()
    if tipo == "bozza":
        if not u.ha_ruolo(Ruolo.ADMIN, Ruolo.REDATTORE):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Operazione non consentita")
        if azione != VEDI:
            await verifica_voce("atti.miei_atti", "usa")
        bozza = await sessione.get(Bozza, oggetto_id)
        if bozza is None or bozza.ente_id != ente_id() or not await ab.accessibile(sessione, bozza, elimina=azione == ELIMINA):
            raise ErroreApi(HTTPStatus.NOT_FOUND, NON_TROVATO)
        return Oggetto(tipo, bozza.id, bozza, await aa.radici_consentite(sessione, ente_id()))
    if tipo == "verbale":
        if not u.ha_ruolo(Ruolo.ADMIN, Ruolo.CONTROLLORE):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Operazione non consentita")
        if azione != VEDI:
            await verifica_voce("atti.controllo", "usa")
        ver = await sessione.get(Verifica, oggetto_id)
        if ver is None or ver.ente_id != ente_id() or not ver.atto_controllato_id:
            raise ErroreApi(HTTPStatus.NOT_FOUND, NON_TROVATO)
        return Oggetto(tipo, oggetto_id, None, await aa.radici_consentite(sessione, ente_id()))
    raise ErroreApi(HTTPStatus.NOT_FOUND, "Tipo di documento sconosciuto")


async def _versione(sessione, ogg: Oggetto, numero: int) -> VersioneDocumento:
    v = await V.versione(sessione, ente_id(), ogg.tipo, ogg.id, numero)
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Versione non trovata")
    return v


async def _autori(sessione, elenco: list[VersioneDocumento]) -> dict[str, str]:
    ids = {v.autore_id for v in elenco if v.autore_id}
    if not ids:
        return {}
    utenti = (await sessione.scalars(select(User).where(User.id.in_(ids)))).all()
    return {x.id: x.nome_completo or x.username for x in utenti}


# --- viste ------------------------------------------------------------------------------------


@bp.get("/<oggetto>/<oggetto_id>")
@autenticato()
async def elenco(oggetto: str, oggetto_id: str):
    sessione = db()
    ogg = await _oggetto(sessione, oggetto, oggetto_id, VEDI)
    versioni = await V.elenco(sessione, ente_id(), ogg.tipo, ogg.id)
    autori = await _autori(sessione, versioni)
    return {"oggetto": ogg.tipo, "oggetto_id": ogg.id, "versioni": [V.versione_out(v, autori) for v in versioni]}


@bp.get("/<oggetto>/<oggetto_id>/<int:numero>/file")
@autenticato()
async def scarica(oggetto: str, oggetto_id: str, numero: int):
    """La copia conservata da AURA, solo se integra (impronta uguale a quella registrata)."""
    sessione = db()
    ogg = await _oggetto(sessione, oggetto, oggetto_id, SCARICA)
    v = await _versione(sessione, ogg, numero)
    if v.cancellata_il is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"La versione {v.numero} è cancellata")
    try:
        contenuto = await asyncio.to_thread(V.leggi_copia, cartella(), v)
    except V.VersioneNonRipristinabile as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    audit(sessione, utente(), ogg.tipo, ogg.id, "VERSIONE_SCARICATA", {"numero": v.numero, "sha256": v.sha256})
    await sessione.commit()
    nome = v.nome_file.replace('"', "")
    return allegato(contenuto, formati.mime(Path(nome).suffix or (v.formato or "")), nome)


@bp.get("/<oggetto>/<oggetto_id>/<int:numero>/verifica")
@autenticato()
async def verifica(oggetto: str, oggetto_id: str, numero: int):
    """Ricalcola l'impronta del file nella cartella CONTRATTI e della copia; un esito diverso da
    «identico» va nel registro delle attività."""
    sessione = db()
    ogg = await _oggetto(sessione, oggetto, oggetto_id, VEDI)
    v = await _versione(sessione, ogg, numero)
    esito = await V.verifica(v, cartella(), ogg.ammesso)
    if esito.esito != V.IDENTICO:
        audit(sessione, utente(), ogg.tipo, ogg.id, "VERSIONE_VERIFICATA",
              {"numero": v.numero, "esito": esito.esito, "file": esito.file, "copia": esito.copia})  # fmt: skip
        await sessione.commit()
    return {"numero": v.numero, "sha256": v.sha256, **esito.out()}


class ConfrontoQuery(BaseModel):
    con: int | None = None


@bp.get("/<oggetto>/<oggetto_id>/<int:numero>/confronto")
@autenticato()
async def confronto(oggetto: str, oggetto_id: str, numero: int):
    """Diff a righe del testo tra la versione `con` (predefinita: la precedente non cancellata con
    una copia) e la versione `numero`."""
    q = parametri(ConfrontoQuery)
    sessione = db()
    ogg = await _oggetto(sessione, oggetto, oggetto_id, VEDI)
    v = await _versione(sessione, ogg, numero)
    if q.con is not None:
        altra = await _versione(sessione, ogg, q.con)
    else:
        precedenti = [x for x in await V.elenco(sessione, ente_id(), ogg.tipo, ogg.id)
                      if x.numero < v.numero and x.cancellata_il is None and x.percorso_copia]  # fmt: skip
        if not precedenti:
            raise ErroreApi(HTTPStatus.CONFLICT, "Non c'è una versione precedente da confrontare")
        altra = precedenti[0]
    prima, dopo = (altra, v) if altra.numero < v.numero else (v, altra)
    try:
        return await V.confronta(prima, dopo, cartella=cartella(), documenti=risorse().documenti)
    except V.ConfrontoNonDisponibile as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e


@bp.post("/<oggetto>/<oggetto_id>/<int:numero>/ripristina")
@autenticato()
async def ripristina(oggetto: str, oggetto_id: str, numero: int):
    """Riscrive i byte della versione nella cartella (al suo posto o, per un documento solo
    scaricato, come file nuovo nella cartella dell'atto) e registra la nuova versione."""
    sessione = db()
    ogg = await _oggetto(sessione, oggetto, oggetto_id, MODIFICA)
    if ogg.tipo != "bozza":
        raise ErroreApi(HTTPStatus.CONFLICT, "Il ripristino vale per i documenti degli atti di «I miei atti»")
    v = await _versione(sessione, ogg, numero)
    try:
        nuova, creata, scritto = await V.ripristina(sessione, v, autore_id=utente().id, cartella=cartella(),
                                   destinazione=ogg.destinazione(), percorso_ammesso=ogg.ammesso)  # fmt: skip
    except V.VersioneNonRipristinabile as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    except OSError as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, f"Ripristino nella cartella non riuscito: {e.strerror or e}") from e
    if ogg.bozza is not None:
        ogg.bozza.ultimo_file = str(scritto)
    audit(sessione, utente(), ogg.tipo, ogg.id, "VERSIONE_RIPRISTINATA",
          {"numero": v.numero, "nuova": nuova.numero if creata else None, "file": str(scritto), "sha256": v.sha256})  # fmt: skip
    await sessione.commit()
    autori = await _autori(sessione, [nuova])
    # contenuto uguale all'ultima versione: nessuna versione nuova (200 con l'ultima)
    return {**V.versione_out(nuova, autori), "nuova": creata}, HTTPStatus.CREATED if creata else HTTPStatus.OK


@bp.delete("/<oggetto>/<oggetto_id>/<int:numero>")
@autenticato()
async def cancella(oggetto: str, oggetto_id: str, numero: int):
    """Segna la versione come «cancellata»: resta nell'elenco (con data), non si scarica né si
    ripristina più. Il file nella cartella CONTRATTI non si tocca."""
    sessione = db()
    ogg = await _oggetto(sessione, oggetto, oggetto_id, ELIMINA)
    v = await _versione(sessione, ogg, numero)
    if v.cancellata_il is None:
        v.cancellata_il = await sessione.scalar(select(func.now(type_=DateTime)))
        audit(sessione, utente(), ogg.tipo, ogg.id, "VERSIONE_CANCELLATA", {"numero": v.numero})
        await sessione.commit()
        await sessione.refresh(v)
    return V.versione_out(v, await _autori(sessione, [v]))
