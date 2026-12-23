"""Autenticazione pass-through sull'Active Directory dell'ente.

La configurazione è per ente (Ente.ldap_json, modificabile dall'amministratore dell'ente):
più enti dell'installazione possono avere domini AD diversi. La password non viene mai
salvata: si tenta un BIND con le credenziali dell'utente e, se riesce, si leggono gli
attributi anagrafici e i gruppi con la stessa connessione. In AURA i gruppi AD si leggono
solo per la prova della configurazione: il gruppo dell'utente (e quindi i ruoli) si decide in
Amministrazione -> Organizzazione -> Utenti (common/gruppi.py).
"""

from __future__ import annotations

import logging
import re
import ssl
from dataclasses import dataclass, field

from ldap3 import NONE, SIMPLE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars
from pydantic import BaseModel, Field, field_validator

log = logging.getLogger("atti_api.auth")

# sAMAccountName: niente caratteri che possano alterare UPN o filtri
_USERNAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_ATTRIBUTI = ["sAMAccountName", "displayName", "mail", "department", "memberOf"]

class ConfigLdap(BaseModel):
    """Active Directory di un ente."""

    url: str = Field(pattern=r"^ldaps?://\S+$")  # es. ldaps://dc.ente.local
    dominio: str = Field(min_length=1)  # per il bind con UPN: utente@dominio
    base_dn: str = Field(min_length=1)  # es. DC=ente,DC=local
    # certificato della CA che ha firmato quello del domain controller (PEM); vuoto = CA di
    # sistema
    ca_pem: str | None = None
    # Disattivarla solo per prove o con certificati autofirmati in una rete fidata: le
    # password viaggiano cifrate ma senza garanzia di parlare con il vero domain controller
    verifica_certificato: bool = True
    timeout: int = Field(default=10, ge=1, le=60)  # il login è interattivo
    # AURA: i ruoli non vengono più dai gruppi AD (la vecchia chiave "gruppi" si ignora):
    # l'utente entra in Visitatori e l'amministratore lo assegna a un gruppo di AURA

    @field_validator("ca_pem")
    @classmethod
    def _pem(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if v and "BEGIN CERTIFICATE" not in v:
            raise ValueError("Il certificato della CA deve essere in formato PEM")
        return v or None


@dataclass
class UtenteAD:
    username: str
    nome_completo: str | None = None
    email: str | None = None
    ufficio: str | None = None
    gruppi: list[str] = field(default_factory=list)


def _primo(valore):
    if isinstance(valore, list):
        return valore[0] if valore else None
    return valore or None


class LdapAuthenticator:
    def __init__(self, config: ConfigLdap):
        self.config = config
        if config.url.lower().startswith("ldaps://") and not config.verifica_certificato:
            log.warning(
                "Verifica del certificato LDAPS disattivata per %s: non è garantito che sia "
                "il vero domain controller",
                config.url,
            )

    def _server(self) -> Server:
        c = self.config
        usa_ssl = c.url.lower().startswith("ldaps://")
        tls = None
        if usa_ssl and not c.verifica_certificato:
            tls = Tls(validate=ssl.CERT_NONE)
        elif usa_ssl:
            # CA dell'ente se indicata, altrimenti quelle di sistema
            tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_data=c.ca_pem)
        return Server(c.url, use_ssl=usa_ssl, tls=tls, get_info=NONE, connect_timeout=c.timeout)

    def _bind(self, username: str, password: str) -> Connection | None:
        log.debug("Bind LDAP su %s come %s@%s", self.config.url, username, self.config.dominio)
        conn = Connection(
            self._server(),
            user=f"{username}@{self.config.dominio}",
            password=password,
            authentication=SIMPLE,
            read_only=True,
            receive_timeout=self.config.timeout,
            raise_exceptions=False,
        )
        if conn.bind():
            return conn
        log.debug("Bind LDAP rifiutato per %s: %s", username, conn.result)
        return None

    def autentica(self, username: str, password: str) -> UtenteAD | None:
        """Restituisce i dati dell'utente se le credenziali sono valide, altrimenti None."""
        username = (username or "").strip()
        # una password vuota provocherebbe un bind anonimo "riuscito"
        if not _USERNAME.match(username) or not password:
            log.debug("Login rifiutato: nome utente non valido o password vuota")
            return None
        try:
            conn = self._bind(username, password)
        except LDAPException:
            log.exception("Errore di connessione al server LDAP %s", self.config.url)
            raise
        if conn is None:
            log.info("Login fallito per %s", username)
            return None
        try:
            filtro = (
                "(&(objectCategory=person)(objectClass=user)"
                f"(sAMAccountName={escape_filter_chars(username)}))"
            )
            conn.search(self.config.base_dn, filtro, attributes=_ATTRIBUTI, size_limit=1)
            if not conn.entries:
                log.warning(
                    "Bind riuscito ma utente %s non trovato in %s", username, self.config.base_dn
                )
                return UtenteAD(username=username.lower())
            attr = conn.entries[0].entry_attributes_as_dict
            log.debug("Utente %s: gruppi AD %s", username, attr.get("memberOf"))
            return UtenteAD(
                username=(_primo(attr.get("sAMAccountName")) or username).lower(),
                nome_completo=_primo(attr.get("displayName")),
                email=_primo(attr.get("mail")),
                ufficio=_primo(attr.get("department")),
                gruppi=list(attr.get("memberOf") or []),
            )
        finally:
            conn.unbind()

    def cerca_email(self, username: str, password: str, persone: list[tuple[str, str]],
                    tempo_massimo: float = 60.0) -> list[list[str] | None]:  # fmt: skip
        """E-mail delle persone [(nome, cognome)] in Active Directory, in sola lettura, con le
        credenziali di chi importa (non si salvano): per ognuna l'elenco delle e-mail trovate
        (vuoto: nessuno), None se non cercata perché è finito il [tempo_massimo] in secondi.
        Cerca per nome e cognome (givenName e sn), poi per nome visualizzato nei due ordini.
        Solleva LDAPException se il server non risponde; None (tutto) se le credenziali sono
        rifiutate: lo distingue chi chiama."""
        import time

        username = (username or "").strip()
        if not _USERNAME.match(username) or not password:
            raise PermissionError("Credenziali di Active Directory mancanti o non valide")
        conn = self._bind(username, password)
        if conn is None:
            raise PermissionError("Credenziali di Active Directory rifiutate dal server")
        limite = time.monotonic() + tempo_massimo
        risultati: list[list[str] | None] = []
        try:
            for nome, cognome in persone:
                if time.monotonic() > limite or not nome or not cognome:
                    risultati.append(None)
                    continue
                n, c = escape_filter_chars(nome.strip()), escape_filter_chars(cognome.strip())
                filtri = (
                    f"(&(objectCategory=person)(objectClass=user)(givenName={n})(sn={c}))",
                    f"(&(objectCategory=person)(objectClass=user)(|(displayName={n} {c})(displayName={c} {n})))",
                )
                trovate: list[str] = []
                for filtro in filtri:
                    conn.search(self.config.base_dn, filtro, attributes=["mail"], size_limit=5,
                                time_limit=self.config.timeout)  # fmt: skip
                    for voce in conn.entries:
                        mail = _primo(voce.entry_attributes_as_dict.get("mail"))
                        if mail and mail.lower() not in trovate:
                            trovate.append(str(mail).lower())
                    if trovate:
                        break
                risultati.append(trovate)
        finally:
            conn.unbind()
        log.info("Ricerca delle e-mail dei RUP in Active Directory: %d persone, %d trovate",
                 len(persone), sum(1 for r in risultati if r))  # fmt: skip
        return risultati
