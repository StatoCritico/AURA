"""BCF 2.1 e 3.0 (buildingSMART, BCF-XML): lettura e scrittura dei .bcfzip in Python puro (zip e lxml).

Un topic è un dizionario:

    {guid, titolo, descrizione, tipo, stato, priorita, assegnato_a, scadenza, etichette, creato_il, creato_da,
     modificato_il, modificato_da, commenti: [{guid, data, autore, testo, vista_guid}], viste: [viewpoint],
     extra: {indice, fase, id_server, collegamenti, documenti, topic_collegati, file}}

I viewpoint hanno la forma JSON della BCF API (perspective_camera, components, snapshot...), quella che usa anche la
libreria del visualizzatore. **Coordinate**: quelle del modello IFC, Z in alto, in metri, come vuole lo standard; il
campo format_version = 2 lo dice alla libreria That Open, che senza le leggerebbe con Y in alto.

I file arrivano da fuori: niente DTD né entità, limiti su numero e dimensione decompressa dei file, nessuna scrittura
su disco dei nomi contenuti nello ZIP."""

from __future__ import annotations

import base64
import binascii
import io
import posixpath
import re
import uuid
import zipfile
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from lxml import etree

from common.bim.lenti import nel_viewpoint

VERSIONI = ("2.1", "3.0")
MAX_VOCI = 10_000
MAX_TOTALE = 200 * 1024 * 1024  # decompresso
MAX_XML = 10 * 1024 * 1024
MAX_IMMAGINE = 10 * 1024 * 1024
MAX_TOPIC = 5_000
TIPO, STATO, AUTORE = "Problema", "Aperta", "sconosciuto"  # obbligatori in BCF 3.0 se il topic non li ha

_GUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
_IFC_GUID = re.compile(r"^[0-9A-Za-z_$]{22}$")
_COLORE = re.compile(r"^#?([0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?)$")
_NON_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")
_XSI = "http://www.w3.org/2001/XMLSchema-instance"


class BcfNonValido(ValueError):
    pass


# --- lettura ---------------------------------------------------------------------------------------


class _Archivio:
    def __init__(self, contenuto: bytes):
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(contenuto))
            voci = [i for i in self.zip.infolist() if not i.is_dir()]
        except (zipfile.BadZipFile, ValueError, NotImplementedError) as e:
            raise BcfNonValido("Il file non è un .bcfzip leggibile") from e
        if len(voci) > MAX_VOCI:
            raise BcfNonValido(f"Il file contiene troppe voci ({len(voci)})")
        self.voci: dict[str, zipfile.ZipInfo] = {}
        for i in voci:
            self.voci.setdefault(posixpath.normpath(i.filename.replace("\\", "/")).lower(), i)
        self.letti = 0

    def leggi(self, nome: str, massimo: int) -> bytes | None:
        """Contenuto della voce; conta i byte davvero decompressi, non quelli dichiarati nello ZIP."""
        info = self.voci.get(posixpath.normpath(nome).lower())
        if info is None:
            return None
        if info.flag_bits & 0x1:
            raise BcfNonValido("Il file è protetto da password")
        limite = min(massimo, MAX_TOTALE - self.letti)
        try:
            with self.zip.open(info) as f:
                dati = f.read(limite + 1)
        except (zipfile.BadZipFile, EOFError, NotImplementedError, RuntimeError, ValueError, OSError) as e:
            raise BcfNonValido(f"Il file è danneggiato: {posixpath.basename(nome)}") from e
        except Exception as e:  # zlib.error e simili
            raise BcfNonValido(f"Il file è danneggiato: {posixpath.basename(nome)}") from e
        self.letti += len(dati)
        if len(dati) > limite:
            raise BcfNonValido(f"Contenuto troppo grande: {posixpath.basename(nome)}")
        return dati

    def xml(self, nome: str):
        dati = self.leggi(nome, MAX_XML)
        if dati is None:
            return None
        return _xml(dati, posixpath.basename(nome))


def _xml(dati: bytes, nome: str):
    # alcuni programmi (anche la libreria That Open fino alla 2.x) mettono spazi prima della dichiarazione XML
    dati = dati.lstrip(b"\xef\xbb\xbf \t\r\n") if not dati.startswith((b"\xff\xfe", b"\xfe\xff")) else dati
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False,
                             remove_comments=True, remove_pis=True)  # fmt: skip
    try:
        radice = etree.fromstring(dati, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise BcfNonValido(f"{nome} non è un XML valido") from e
    if radice.getroottree().docinfo.doctype:
        raise BcfNonValido(f"{nome} contiene un DTD: non ammesso")
    return radice


def _nome(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _figli(el, nome: str) -> list:
    return [f for f in el if _nome(f) == nome] if el is not None else []


def _figlio(el, *nomi: str):
    for nome in nomi:
        trovati = _figli(el, nome)
        if not trovati:
            return None
        el = trovati[0]
    return el


def _testo(el, *nomi: str) -> str | None:
    f = _figlio(el, *nomi)
    testo = (f.text or "").strip() if f is not None else ""
    return testo or None


def _attr(el, nome: str) -> str | None:
    if el is None:
        return None
    for k, v in el.attrib.items():
        if etree.QName(k).localname.lower() == nome.lower():
            return v.strip() or None
    return None


def guid_valido(g: str | None) -> str | None:
    g = (g or "").strip().strip("{}").lower()
    return g if _GUID.match(g) else None


def _logico(v: str | None, predefinito: bool) -> bool:
    return predefinito if v is None else v.strip().lower() in ("true", "1")


def _data(testo: str | None, fuso: ZoneInfo) -> datetime | None:
    """Data e ora locali dell'ente senza fuso, come nel resto del database."""
    if not testo:
        return None
    try:
        d = datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", testo.strip().replace("Z", "+00:00")))
    except ValueError:
        return None
    if d.tzinfo is not None:
        try:
            d = d.astimezone(fuso).replace(tzinfo=None)
        except OverflowError:
            return None
    return d.replace(microsecond=0)


def _float(testo: str | None) -> float:
    n = float(testo or "nan")
    if n != n or n in (float("inf"), float("-inf")):
        raise ValueError(testo)
    return n


def _vettore(el) -> dict[str, float]:
    return {a.lower(): _float(_testo(el, a)) for a in "XYZ"}


def _componente(el) -> dict[str, Any]:
    c: dict[str, Any] = {"ifc_guid": _attr(el, "IfcGuid"), "authoring_tool_id": _testo(el, "AuthoringToolId")}
    if o := _testo(el, "OriginatingSystem"):
        c["originating_system"] = o
    return c


def _camera(el) -> dict[str, Any]:
    c: dict[str, Any] = {k: _vettore(_figlio(el, n)) for k, n in (
        ("camera_view_point", "CameraViewPoint"), ("camera_direction", "CameraDirection"), ("camera_up_vector", "CameraUpVector"))}  # fmt: skip
    a = _testo(el, "AspectRatio")
    c["aspect_ratio"] = _float(a) if a else 1.0  # la 2.1 non lo prevede
    return c


def leggi_vista(radice, guid: str) -> dict[str, Any]:
    """VisualizationInfo -> viewpoint della BCF API."""
    v: dict[str, Any] = {"guid": guid, "format_version": 2}
    try:
        if (el := _figlio(radice, "PerspectiveCamera")) is not None:
            v["perspective_camera"] = {**_camera(el), "field_of_view": _float(_testo(el, "FieldOfView") or "60")}
        if (el := _figlio(radice, "OrthogonalCamera")) is not None:
            v["orthogonal_camera"] = {**_camera(el), "view_to_world_scale": _float(_testo(el, "ViewToWorldScale") or "1")}
        if (comp := _figlio(radice, "Components")) is not None:
            vis = _figlio(comp, "Visibility")
            hint = _figlio(comp, "ViewSetupHints")  # 2.1
            if hint is None:
                hint = _figlio(vis, "ViewSetupHints") if vis is not None else None  # 3.0
            colori = []
            for c in _figli(_figlio(comp, "Coloring"), "Color"):
                dentro = _figlio(c, "Components")
                elementi = _figli(dentro if dentro is not None else c, "Component")
                colori.append({"color": _attr(c, "Color") or "FF0000", "components": [_componente(x) for x in elementi]})
            v["components"] = {
                "selection": [_componente(x) for x in _figli(_figlio(comp, "Selection"), "Component")],
                "coloring": colori,
                "visibility": {
                    "default_visibility": _logico(_attr(vis, "DefaultVisibility"), False if vis is not None else True),
                    "exceptions": [_componente(x) for x in _figli(_figlio(vis, "Exceptions") if vis is not None else None, "Component")],
                    "view_setup_hints": {k: _logico(_attr(hint, n), False) for k, n in (
                        ("spaces_visible", "SpacesVisible"), ("space_boundaries_visible", "SpaceBoundariesVisible"),
                        ("openings_visible", "OpeningsVisible"))},
                },
            }  # fmt: skip
        if linee := _figli(_figlio(radice, "Lines"), "Line"):
            v["lines"] = [{"start_point": _vettore(_figlio(x, "StartPoint")), "end_point": _vettore(_figlio(x, "EndPoint"))} for x in linee]
        if piani := _figli(_figlio(radice, "ClippingPlanes"), "ClippingPlane"):
            v["clipping_planes"] = [{"location": _vettore(_figlio(x, "Location")), "direction": _vettore(_figlio(x, "Direction"))} for x in piani]
    except (ValueError, TypeError) as e:
        raise BcfNonValido("Vista con coordinate non valide") from e
    return v


def _immagine(dati: bytes) -> dict[str, str] | None:
    tipo = "png" if dati.startswith(b"\x89PNG\r\n\x1a\n") else "jpg" if dati.startswith(b"\xff\xd8\xff") else None
    return {"snapshot_type": tipo, "snapshot_data": base64.b64encode(dati).decode()} if tipo else None


def _leggi_topic(a: _Archivio, cartella: str, fuso: ZoneInfo, avvisi: list[str]) -> dict[str, Any]:
    markup = a.xml(f"{cartella}/markup.bcf")
    t = _figlio(markup, "Topic")
    guid = guid_valido(_attr(t, "Guid")) or guid_valido(posixpath.basename(cartella))
    if t is None or guid is None:
        raise BcfNonValido("markup.bcf senza un Topic con il suo Guid")
    etichette = [x.text.strip() for x in [*_figli(t, "Labels"), *_figli(_figlio(t, "Labels"), "Label")] if x.text and x.text.strip()]
    scadenza = _data(_testo(t, "DueDate"), fuso)
    extra: dict[str, Any] = {
        "indice": _testo(t, "Index"), "fase": _testo(t, "Stage"), "id_server": _attr(t, "ServerAssignedId"),
        "collegamenti": [x.text.strip() for x in [*_figli(t, "ReferenceLink"), *_figli(_figlio(t, "ReferenceLinks"), "ReferenceLink")]
                         if x.text and x.text.strip()],
        "topic_collegati": [g for x in [*_figli(t, "RelatedTopic"), *_figli(_figlio(t, "RelatedTopics"), "RelatedTopic")]
                            if (g := guid_valido(_attr(x, "Guid")))],
        "documenti": [], "file": [],
    }  # fmt: skip
    for d in [*_figli(t, "DocumentReference"), *_figli(_figlio(t, "DocumentReferences"), "DocumentReference")]:
        indirizzo = _testo(d, "Url") or (_testo(d, "ReferencedDocument") if _logico(_attr(d, "isExternal"), False) else None)
        if indirizzo:
            extra["documenti"].append({"guid": guid_valido(_attr(d, "Guid")), "url": indirizzo, "descrizione": _testo(d, "Description")})
        else:
            avvisi.append(f"«{_testo(t, 'Title') or guid}»: un documento allegato dentro il BCF non è stato importato")
    testa = _figlio(markup, "Header")
    for f in [*_figli(testa, "File"), *_figli(_figlio(testa, "Files"), "File")]:
        extra["file"].append({"nome": _testo(f, "Filename"), "riferimento": _testo(f, "Reference"), "data": _testo(f, "Date"),
                              "ifc_project": _attr(f, "IfcProject"), "esterno": _logico(_attr(f, "isExternal"), True)})  # fmt: skip
    if extra["indice"] is not None:
        extra["indice"] = int(extra["indice"]) if re.fullmatch(r"-?\d{1,9}", extra["indice"]) else None
    nodi_viste = [*[x for x in _figli(markup, "Viewpoints")], *_figli(_figlio(t, "Viewpoints"), "ViewPoint")]
    viste, visti = [], set()
    for n in nodi_viste:
        g = guid_valido(_attr(n, "Guid"))
        if g is None or g in visti:
            continue
        visti.add(g)
        nome = _testo(n, "Viewpoint")
        info = a.xml(f"{cartella}/{nome}") if nome else None
        vista = leggi_vista(info, g) if info is not None else {"guid": g, "format_version": 2}
        if nome and info is None:
            avvisi.append(f"«{_testo(t, 'Title') or guid}»: manca il file della vista {nome}")
        if (i := _testo(n, "Index")) and re.fullmatch(r"-?\d{1,9}", i):
            vista["index"] = int(i)
        if (foto := _testo(n, "Snapshot")) and (dati := a.leggi(f"{cartella}/{foto}", MAX_IMMAGINE)):
            if immagine := _immagine(dati):
                vista["snapshot"] = immagine
            else:
                avvisi.append(f"«{_testo(t, 'Title') or guid}»: immagine {foto} non PNG né JPEG, non importata")
        viste.append(vista)
    commenti = []
    for c in [*_figli(markup, "Comment"), *_figli(_figlio(t, "Comments"), "Comment")]:
        commenti.append({
            "guid": guid_valido(_attr(c, "Guid")) or str(uuid.uuid4()), "data": _data(_testo(c, "Date"), fuso),
            "autore": _testo(c, "Author") or AUTORE, "testo": _testo(c, "Comment") or "",
            "vista_guid": guid_valido(_attr(_figlio(c, "Viewpoint"), "Guid")),
        })  # fmt: skip
    return {
        "guid": guid, "titolo": _testo(t, "Title") or "Senza titolo", "descrizione": _testo(t, "Description"),
        "tipo": _attr(t, "TopicType"), "stato": _attr(t, "TopicStatus"), "priorita": _testo(t, "Priority"),
        "assegnato_a": _testo(t, "AssignedTo"), "scadenza": scadenza.date() if scadenza else None, "etichette": etichette,
        "creato_il": _data(_testo(t, "CreationDate"), fuso), "creato_da": _testo(t, "CreationAuthor"),
        "modificato_il": _data(_testo(t, "ModifiedDate"), fuso), "modificato_da": _testo(t, "ModifiedAuthor"),
        "commenti": commenti, "viste": viste, "extra": {k: v for k, v in extra.items() if v not in (None, [])},
    }  # fmt: skip


def leggi(contenuto: bytes, fuso: ZoneInfo | None = None) -> dict[str, Any]:
    """{versione, topic: [...], avvisi: [...]}. Un topic illeggibile non ferma gli altri: resta negli avvisi."""
    fuso = fuso or ZoneInfo("Europe/Rome")
    a = _Archivio(contenuto)
    v = a.xml("bcf.version")
    versione = _attr(v, "VersionId") if v is not None else None
    cartelle = [n[: -len("/markup.bcf")] for n in a.voci if n.endswith("/markup.bcf")]
    if versione is None and not cartelle:
        raise BcfNonValido("Il file non è un BCF: mancano bcf.version e le segnalazioni")
    if versione is not None and versione.split(".")[0] not in ("2", "3"):
        raise BcfNonValido(f"BCF versione {versione} non supportata: servono la 2.1 o la 3.0")
    if len(cartelle) > MAX_TOPIC:
        raise BcfNonValido(f"Troppe segnalazioni nel file ({len(cartelle)})")
    topic, avvisi, visti = [], [], set()
    for c in cartelle:
        try:
            t = _leggi_topic(a, c, fuso, avvisi)
        except BcfNonValido as e:
            if a.letti >= MAX_TOTALE:
                raise
            avvisi.append(f"Segnalazione {posixpath.basename(c)} non letta: {e}")
            continue
        if t["guid"] not in visti:
            visti.add(t["guid"])
            topic.append(t)
    topic.sort(key=lambda t: (t["extra"].get("indice") or 0, t["creato_il"] or datetime.min))
    return {"versione": versione or "2.1", "topic": topic, "avvisi": avvisi}


# --- controllo di un viewpoint JSON ------------------------------------------------------------------


def _z_in_alto(p: dict[str, float]) -> dict[str, float]:
    return {"x": p["x"], "y": -p["z"], "z": p["y"]}


def normalizza_vista(v: Any) -> dict[str, Any]:
    """Un viewpoint arrivato dal browser: solo i campi della BCF API, numeri veri, immagini vere. Le coordinate sono
    con Z in alto; solo se format_version è 1 (vecchia forma della libreria, Y in alto) si convertono."""
    if not isinstance(v, dict):
        raise BcfNonValido("Vista non valida")
    try:
        gira = _z_in_alto if v.get("format_version") == 1 else (lambda p: p)

        def punto(p) -> dict[str, float]:
            return gira({a: _float(str(p[a])) for a in "xyz"})

        def componenti(elenco) -> list[dict]:
            return [{"ifc_guid": c.get("ifc_guid") or None, "authoring_tool_id": c.get("authoring_tool_id") or None,
                     **({"originating_system": str(c["originating_system"])} if c.get("originating_system") else {})}
                    for c in elenco or []]  # fmt: skip

        n: dict[str, Any] = {"guid": guid_valido(v.get("guid")) or str(uuid.uuid4()), "format_version": 2}
        for k in ("title", "index"):
            if v.get(k) is not None:
                n[k] = int(v[k]) if k == "index" else str(v[k])[:255]
        for nome, campo in (("perspective_camera", "field_of_view"), ("orthogonal_camera", "view_to_world_scale")):
            if c := v.get(nome):
                n[nome] = {k: punto(c[k]) for k in ("camera_view_point", "camera_direction", "camera_up_vector")}
                n[nome][campo] = _float(str(c[campo]))
                rapporto = _float(str(c.get("aspect_ratio") or 1))
                n[nome]["aspect_ratio"] = rapporto if rapporto > 0 else 1.0
        if c := v.get("components"):
            vis = c.get("visibility") or {}
            n["components"] = {
                "selection": componenti(c.get("selection")),
                "coloring": [{"color": str(x["color"]), "components": componenti(x.get("components"))} for x in c.get("coloring") or []
                             if _COLORE.match(str(x.get("color") or ""))],
                "visibility": {
                    "default_visibility": bool(vis.get("default_visibility", True)), "exceptions": componenti(vis.get("exceptions")),
                    "view_setup_hints": {k: bool((vis.get("view_setup_hints") or {}).get(k)) for k in
                                         ("spaces_visible", "space_boundaries_visible", "openings_visible")},
                },
            }  # fmt: skip
        if v.get("lines"):
            n["lines"] = [{k: punto(x[k]) for k in ("start_point", "end_point")} for x in v["lines"]]
        if v.get("clipping_planes"):
            n["clipping_planes"] = [{k: punto(x[k]) for k in ("location", "direction")} for x in v["clipping_planes"]]
        if (lente := nel_viewpoint(v.get("lente"))) is not None:  # nomi della legenda: solo in AURA, il file BCF porta i colori
            n["lente"] = lente
        s = v.get("snapshot")
        if s or v.get("immagine"):  # «immagine»: l'indirizzo data: che manda il visualizzatore
            testo = str((s or {}).get("snapshot_data") or v.get("immagine"))
            dati = base64.b64decode(testo.split(",", 1)[1] if testo.startswith("data:") else testo, validate=True)
            if len(dati) > MAX_IMMAGINE:
                raise BcfNonValido("Immagine della vista troppo grande")
            if (immagine := _immagine(dati)) is None:
                raise BcfNonValido("L'immagine della vista deve essere PNG o JPEG")
            n["snapshot"] = immagine
        return n
    except BcfNonValido:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, binascii.Error) as e:
        raise BcfNonValido("Vista non valida: coordinate o elementi mancanti") from e


# --- scrittura ---------------------------------------------------------------------------------------


def _sub(padre, nome: str, testo: Any = None, **attributi):
    el = etree.SubElement(padre, nome)
    for k, v in attributi.items():
        if v is not None:
            el.set(k, _pulito(v))
    if testo is not None:
        el.text = _pulito(testo)
    return el


def _pulito(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return _NON_XML.sub("", str(v))


def _quando(d: datetime | date | None, fuso: ZoneInfo) -> str | None:
    if d is None:
        return None
    if not isinstance(d, datetime):
        d = datetime.combine(d, time())
    return (d if d.tzinfo else d.replace(tzinfo=fuso)).isoformat(timespec="seconds")


def _byte(radice) -> bytes:
    return etree.tostring(radice, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def _punto(padre, nome: str, p: dict) -> None:
    el = _sub(padre, nome)
    for a in "xyz":
        _sub(el, a.upper(), repr(float(p[a])))


def _componenti(padre, elenco: list[dict]) -> None:
    for c in elenco:
        g = c.get("ifc_guid")
        el = _sub(padre, "Component", IfcGuid=g if g and _IFC_GUID.match(g) else None)
        if c.get("originating_system"):
            _sub(el, "OriginatingSystem", c["originating_system"])
        if c.get("authoring_tool_id"):
            _sub(el, "AuthoringToolId", c["authoring_tool_id"])


def _scrivi_vista(v: dict, tre: bool) -> bytes:
    r = etree.Element("VisualizationInfo", Guid=v["guid"])
    if c := v.get("components"):
        el = _sub(r, "Components")
        vis = c.get("visibility") or {}
        h = vis.get("view_setup_hints") or {}
        hint = {"SpacesVisible": bool(h.get("spaces_visible")), "SpaceBoundariesVisible": bool(h.get("space_boundaries_visible")),
                "OpeningsVisible": bool(h.get("openings_visible"))}  # fmt: skip
        if not tre:
            _sub(el, "ViewSetupHints", **hint)
        if c.get("selection"):
            _componenti(_sub(el, "Selection"), c["selection"])
        evis = _sub(el, "Visibility", DefaultVisibility=bool(vis.get("default_visibility", True)))
        if tre:
            _sub(evis, "ViewSetupHints", **hint)
        if vis.get("exceptions"):
            _componenti(_sub(evis, "Exceptions"), vis["exceptions"])
        colori = [x for x in c.get("coloring") or [] if x.get("components") and _COLORE.match(x["color"])]
        if colori:
            ec = _sub(el, "Coloring")
            for x in colori:
                uno = _sub(ec, "Color", Color=_COLORE.match(x["color"])[1].upper())
                _componenti(_sub(uno, "Components") if tre else uno, x["components"])
    for nome, chiave, campo, tag in (("OrthogonalCamera", "orthogonal_camera", "view_to_world_scale", "ViewToWorldScale"),
                                     ("PerspectiveCamera", "perspective_camera", "field_of_view", "FieldOfView")):  # fmt: skip
        if cam := v.get(chiave):
            el = _sub(r, nome)
            _punto(el, "CameraViewPoint", cam["camera_view_point"])
            _punto(el, "CameraDirection", cam["camera_direction"])
            _punto(el, "CameraUpVector", cam["camera_up_vector"])
            _sub(el, tag, repr(float(cam[campo])))
            if tre:
                _sub(el, "AspectRatio", repr(float(cam.get("aspect_ratio") or 1)))
                break  # nella 3.0 una sola telecamera
    if v.get("lines"):
        el = _sub(r, "Lines")
        for x in v["lines"]:
            linea = _sub(el, "Line")
            _punto(linea, "StartPoint", x["start_point"])
            _punto(linea, "EndPoint", x["end_point"])
    if v.get("clipping_planes"):
        el = _sub(r, "ClippingPlanes")
        for x in v["clipping_planes"]:
            piano = _sub(el, "ClippingPlane")
            _punto(piano, "Location", x["location"])
            _punto(piano, "Direction", x["direction"])
    return _byte(r)


def _telecamera(v: dict) -> bool:
    return bool(v.get("perspective_camera") or v.get("orthogonal_camera"))


def _scrivi_topic(z: zipfile.ZipFile, t: dict, tre: bool, fuso: ZoneInfo) -> None:
    guid, extra = t["guid"], t.get("extra") or {}
    m = etree.Element("Markup")
    if extra.get("file"):
        testa = _sub(m, "Header")
        testa = _sub(testa, "Files") if tre else testa
        for f in extra["file"]:
            progetto = f.get("ifc_project")
            el = _sub(testa, "File", IfcProject=progetto if progetto and _IFC_GUID.match(progetto) else None,
                      **{"IsExternal" if tre else "isExternal": bool(f.get("esterno", True))})  # fmt: skip
            for tag, k in (("Filename", "nome"), ("Date", "data"), ("Reference", "riferimento")):
                if f.get(k):
                    _sub(el, tag, f[k])
    creato_da = t.get("creato_da") or AUTORE
    el = _sub(m, "Topic", Guid=guid, TopicType=t.get("tipo") or (TIPO if tre else None), TopicStatus=t.get("stato") or (STATO if tre else None),
              **({"ServerAssignedId": extra.get("id_server")} if tre else {}))  # fmt: skip

    def elenco(contenitore: str, voci: list):
        """Nella 3.0 gli elementi ripetuti stanno in un contenitore."""
        return (_sub(el, contenitore) if tre and voci else el), voci

    dove, voci = elenco("ReferenceLinks", extra.get("collegamenti") or [])
    for x in voci:
        _sub(dove, "ReferenceLink", x)
    _sub(el, "Title", t["titolo"])
    if t.get("priorita"):
        _sub(el, "Priority", t["priorita"])
    if extra.get("indice") is not None:
        _sub(el, "Index", extra["indice"])
    dove, voci = elenco("Labels", [x for x in t.get("etichette") or [] if str(x).strip()])
    for x in voci:
        _sub(dove, "Label" if tre else "Labels", x)
    creato = _quando(t.get("creato_il"), fuso) or _quando(datetime.now(), fuso)
    _sub(el, "CreationDate", creato)
    _sub(el, "CreationAuthor", creato_da)
    if t.get("modificato_il"):
        _sub(el, "ModifiedDate", _quando(t["modificato_il"], fuso))
        _sub(el, "ModifiedAuthor", t.get("modificato_da") or creato_da)
    if t.get("scadenza"):
        _sub(el, "DueDate", _quando(t["scadenza"], fuso))
    if t.get("assegnato_a"):
        _sub(el, "AssignedTo", t["assegnato_a"])
    if extra.get("fase"):
        _sub(el, "Stage", extra["fase"])
    if (t.get("descrizione") or "").strip():
        _sub(el, "Description", t["descrizione"])
    dove, voci = elenco("DocumentReferences", extra.get("documenti") or [])
    for x in voci:
        g = x.get("guid") or str(uuid.uuid4())
        d = _sub(dove, "DocumentReference", Guid=g, **({} if tre else {"isExternal": True}))
        _sub(d, "Url" if tre else "ReferencedDocument", x["url"])
        if x.get("descrizione"):
            _sub(d, "Description", x["descrizione"])
    dove, voci = elenco("RelatedTopics", extra.get("topic_collegati") or [])
    for x in voci:
        _sub(dove, "RelatedTopic", Guid=x)
    viste = t.get("viste") or []
    commenti = [c for c in t.get("commenti") or [] if c.get("testo") or c.get("vista_guid")]
    guid_viste = {v["guid"] for v in viste}

    def scrivi_commenti(dove) -> None:
        for c in commenti:
            k = _sub(dove, "Comment", Guid=c["guid"])
            _sub(k, "Date", _quando(c.get("data"), fuso) or creato)
            _sub(k, "Author", c.get("autore") or AUTORE)
            if c.get("testo") or not tre:
                _sub(k, "Comment", c.get("testo") or "")
            if c.get("vista_guid") in guid_viste:
                _sub(k, "Viewpoint", Guid=c["vista_guid"])

    def scrivi_viste(dove, nome: str) -> None:
        for v in viste:
            k = _sub(dove, nome, Guid=v["guid"])
            # nella 3.0 la telecamera è obbligatoria: una vista con la sola immagine non ha il file .bcfv
            if _telecamera(v) or (not tre and v.get("components")):
                _sub(k, "Viewpoint", f"{v['guid']}.bcfv")
                z.writestr(f"{guid}/{v['guid']}.bcfv", _scrivi_vista(v, tre))
            if s := v.get("snapshot"):
                foto = f"{v['guid']}.{'png' if s['snapshot_type'] == 'png' else 'jpg'}"
                _sub(k, "Snapshot", foto)
                z.writestr(f"{guid}/{foto}", base64.b64decode(s["snapshot_data"]), zipfile.ZIP_STORED)
            if v.get("index") is not None:
                _sub(k, "Index", v["index"])

    if tre:
        if commenti:
            scrivi_commenti(_sub(el, "Comments"))
        if viste:
            scrivi_viste(_sub(el, "Viewpoints"), "ViewPoint")
    else:
        scrivi_commenti(m)
        scrivi_viste(m, "Viewpoints")
    z.writestr(f"{guid}/markup.bcf", _byte(m))


def _estensioni(topic: list[dict]) -> bytes:
    """extensions.xml della 3.0: i valori usati (quelli dei topic devono esserci)."""
    r = etree.Element("Extensions")
    for contenitore, nome, valori in (
        ("TopicTypes", "TopicType", {t.get("tipo") or TIPO for t in topic}),
        ("TopicStatuses", "TopicStatus", {t.get("stato") or STATO for t in topic}),
        ("Priorities", "Priority", {t.get("priorita") for t in topic}),
        ("TopicLabels", "TopicLabel", {str(x) for t in topic for x in t.get("etichette") or [] if str(x).strip()}),
        ("Users", "User", {u for t in topic for u in (t.get("creato_da") or AUTORE, t.get("assegnato_a"), t.get("modificato_da"),
                                                      *[c.get("autore") for c in t.get("commenti") or []])}),
        ("Stages", "Stage", {(t.get("extra") or {}).get("fase") for t in topic}),
    ):  # fmt: skip
        if presenti := sorted(v for v in valori if v):
            el = _sub(r, contenitore)
            for v in presenti:
                _sub(el, nome, v)
    return _byte(r)


def scrivi(topic: list[dict], versione: str = "2.1", progetto: str | None = None, progetto_id: str | None = None,
           fuso: ZoneInfo | None = None) -> bytes:  # fmt: skip
    if versione not in VERSIONI:
        raise BcfNonValido(f"Versione BCF {versione!r} non supportata: 2.1 o 3.0")
    tre, fuso = versione == "3.0", fuso or ZoneInfo("Europe/Rome")
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        v = etree.Element("Version", nsmap=None if tre else {"xsi": _XSI}, VersionId=versione)
        if not tre:
            _sub(v, "DetailedVersion", "2.1")
        z.writestr("bcf.version", _byte(v))
        if progetto:
            p = etree.Element("ProjectInfo" if tre else "ProjectExtension")
            _sub(_sub(p, "Project", ProjectId=progetto_id or str(uuid.uuid4())), "Name", progetto)
            if not tre:
                _sub(p, "ExtensionSchema", "")
            z.writestr("project.bcfp", _byte(p))
        if tre:
            z.writestr("extensions.xml", _estensioni(topic))
        for t in topic:
            _scrivi_topic(z, t, tre, fuso)
    return uscita.getvalue()
