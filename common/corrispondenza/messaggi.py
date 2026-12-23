"""E-mail salvate nelle cartelle dei contratti: .eml (anche buste PEC) e .msg di Outlook. Si leggono mittente,
destinatari, data, oggetto, testo e nomi degli allegati; niente HTML né immagini esterne arriva all'app."""

from __future__ import annotations

import email
import email.policy
import io
import re
from datetime import datetime
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime

from bs4 import BeautifulSoup

from common.corrispondenza.riconosci import Messaggio

MAX_TESTO = 100_000
_PER_CONTO = re.compile(r"per conto di:?\s*([^\s\"<>]+@[^\s\"<>]+)", re.I)
_RICEVUTA = re.compile(r"^\s*(?:accettazione|avvenuta consegna|consegna|avviso di mancata consegna|presa in carico)\s*:", re.I)
_PEC = re.compile(r"^\s*(?:posta certificata|anomalia messaggio)\s*:\s*", re.I)


class MessaggioNonLeggibile(ValueError):
    pass


def leggi(contenuto: bytes, nome: str) -> Messaggio:
    try:
        return _msg(contenuto) if nome.lower().endswith(".msg") else _eml(contenuto)
    except MessaggioNonLeggibile:
        raise
    except Exception as e:  # noqa: BLE001 - file rovinato: si dice, non si ferma il giro
        raise MessaggioNonLeggibile(f"E-mail non leggibile: {type(e).__name__}") from e


def _da_html(html: str) -> str:
    return BeautifulSoup(html, "lxml").get_text("\n")


def _pulito(testo: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", testo.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")).strip()[:MAX_TESTO]


def _data(valore: str | None) -> datetime | None:
    try:
        d = parsedate_to_datetime(valore or "")
    except (TypeError, ValueError, IndexError):
        return None
    if d.tzinfo is not None:
        try:
            from zoneinfo import ZoneInfo

            d = d.astimezone(ZoneInfo("Europe/Rome"))
        except Exception:  # noqa: BLE001 - fusi orari non installati
            d = d.astimezone()
    return d.replace(tzinfo=None)


def _indirizzi(m: EmailMessage, *campi: str) -> list[tuple[str, str]]:
    valori = [str(v) for c in campi for v in m.get_all(c, [])]
    return [(n, a) for n, a in getaddresses(valori) if "@" in a]


def _eml(contenuto: bytes) -> Messaggio:
    esterno = email.message_from_bytes(contenuto, policy=email.policy.default)
    interno = None
    for parte in esterno.walk():  # busta PEC: il messaggio vero è postacert.eml
        if parte.get_content_type() == "message/rfc822" or (parte.get_filename() or "").lower() == "postacert.eml":
            corpo = parte.get_payload()
            if isinstance(corpo, list) and corpo:
                interno = corpo[0]
            elif dati := parte.get_payload(decode=True):
                interno = email.message_from_bytes(dati, policy=email.policy.default)
            if (parte.get_filename() or "").lower() == "postacert.eml" or _PEC.match(str(esterno.get("Subject", ""))):
                break
            interno = None  # un messaggio inoltrato come allegato non sostituisce quello principale
    m = interno if interno is not None else esterno
    oggetto = str(m.get("Subject") or esterno.get("Subject") or "").strip()
    da = _indirizzi(m, "From") or _indirizzi(esterno, "From")
    nome_da, indirizzo = da[0] if da else ("", "")
    if per_conto := _PER_CONTO.search(f"{nome_da} {esterno.get('From', '')}" if interno is None else nome_da):
        nome_da, indirizzo = "", per_conto.group(1)
    corpo = m.get_body(preferencelist=("plain", "html")) if isinstance(m, EmailMessage) else None
    testo = ""
    if corpo is not None:
        testo = corpo.get_content()
        if corpo.get_content_type() == "text/html":
            testo = _da_html(testo)
    if not (da or oggetto or testo):
        raise MessaggioNonLeggibile("Il file non è un'e-mail")
    return Messaggio(
        mittente=indirizzo.lower() or None, nome_mittente=nome_da.strip() or None,
        destinatari=list(dict.fromkeys(a.lower() for _, a in _indirizzi(m, "To", "Cc"))),
        oggetto=_PEC.sub("", oggetto), data=_data(str(m.get("Date") or "")) or _data(str(esterno.get("Date") or "")), testo=_pulito(testo),
        allegati=[a.get_filename() for a in m.iter_attachments() if a.get_filename()] if isinstance(m, EmailMessage) else [],
        ricevuta=bool(_RICEVUTA.match(oggetto)),
    )  # fmt: skip


def _msg(contenuto: bytes) -> Messaggio:
    """Formato di Outlook (MS-OXMSG): un file OLE con una voce per proprietà."""
    import olefile

    if not olefile.isOleFile(io.BytesIO(contenuto)):
        raise MessaggioNonLeggibile("Il file non è un messaggio di Outlook")
    with olefile.OleFileIO(io.BytesIO(contenuto)) as ole:
        def testo(proprieta: str, base: str = "") -> str:
            for tipo, codifica in (("001F", "utf-16-le"), ("001E", "cp1252")):
                voce = f"{base}__substg1.0_{proprieta}{tipo}"
                if ole.exists(voce):
                    return ole.openstream(voce).read().decode(codifica, "replace").replace("\x00", "").strip()
            return ""

        intestazioni = email.message_from_string(testo("007D"), policy=email.policy.default) if testo("007D") else None
        data = _data(str(intestazioni.get("Date") or "")) if intestazioni is not None else None
        if data is None and ole.exists("__properties_version1.0"):  # PR_CLIENT_SUBMIT_TIME, PR_MESSAGE_DELIVERY_TIME
            data = _data_mapi(ole.openstream("__properties_version1.0").read())
        destinatari = [a.lower() for _, a in _indirizzi(intestazioni, "To", "Cc")] if intestazioni is not None else []
        cartelle = {v[0] for v in ole.listdir()}
        if not destinatari:
            for c in sorted(x for x in cartelle if x.startswith("__recip_version1.0_")):
                a = testo("39FE", c + "/") or testo("3003", c + "/")
                if "@" in a:
                    destinatari.append(a.lower())
        corpo = testo("1000")
        if not corpo and ole.exists("__substg1.0_10130102"):
            corpo = _da_html(ole.openstream("__substg1.0_10130102").read().decode("utf-8", "replace"))
        mittente = testo("5D01") or testo("0C1F")
        if "@" not in mittente and intestazioni is not None and (da := _indirizzi(intestazioni, "From")):
            mittente = da[0][1]
        nome_mittente = testo("0C1A")
        if per_conto := _PER_CONTO.search(nome_mittente):
            mittente, nome_mittente = per_conto.group(1), ""
        oggetto = testo("0037")
        allegati = [n for c in sorted(x for x in cartelle if x.startswith("__attach_version1.0_"))
                    if (n := testo("3707", c + "/") or testo("3704", c + "/"))]  # fmt: skip
    if not (oggetto or corpo or mittente):
        raise MessaggioNonLeggibile("Il file non è un messaggio di Outlook")
    return Messaggio(mittente=mittente.lower() if "@" in mittente else None, nome_mittente=nome_mittente or None, destinatari=list(dict.fromkeys(destinatari)),
                     oggetto=_PEC.sub("", oggetto), data=data, testo=_pulito(corpo), allegati=allegati, ricevuta=bool(_RICEVUTA.match(oggetto)))  # fmt: skip


def _data_mapi(proprieta: bytes) -> datetime | None:
    """Data di invio o di consegna dalle proprietà a lunghezza fissa (16 byte l'una, dopo 32 di intestazione)."""
    from datetime import timedelta, timezone

    for cercata in (0x0039, 0x0E06):
        for i in range(32, len(proprieta) - 15, 16):
            tipo, codice = int.from_bytes(proprieta[i:i + 2], "little"), int.from_bytes(proprieta[i + 2:i + 4], "little")
            if codice == cercata and tipo == 0x0040:
                tacche = int.from_bytes(proprieta[i + 8:i + 16], "little")
                if tacche:
                    d = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=tacche // 10)
                    return _data(d.strftime("%a, %d %b %Y %H:%M:%S +0000"))
    return None
