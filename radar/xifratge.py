"""Xifratge de l'estat (historial, ofertes vistes i informes) perquè el repositori pugui ser públic.

Les carpetes data/ i informes/ no es pugen mai tal qual: es comprimeixen i es xifren en un sol
fitxer, estat/estat.bin, amb una clau que només és al secret RADAR_CLAU. Sense la clau, el
fitxer és illegible.

Les descripcions senceres de les ofertes (data/descripcions/) van a part, un fitxer xifrat per
dia a estat/descripcions/. Cada fitxer es xifra un sol cop i no es torna a tocar si no canvia,
perquè l'historial de git no creixi cada dia amb una còpia sencera de totes les descripcions.
"""

import base64
import gzip
import hashlib
import io
import json
import logging
import os
import tarfile

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from radar.config import ARREL

log = logging.getLogger(__name__)

RUTA_ESTAT = ARREL / "estat" / "estat.bin"
CARPETES = ["data", "informes"]
MIDA_SAL = 16
CARPETA_DESCRIPCIONS = ARREL / "data" / "descripcions"
CARPETA_DESCRIPCIONS_XIFRADES = ARREL / "estat" / "descripcions"
RUTA_SAL_DESCRIPCIONS = CARPETA_DESCRIPCIONS_XIFRADES / "sal.bin"
# Empremtes dels fitxers ja xifrats (dins d'estat.bin): així se sap quins no han canviat
RUTA_EMPREMTES = ARREL / "data" / "descripcions_empremtes.json"


def _clau(sal):
    contrasenya = os.environ.get("RADAR_CLAU", "")
    if len(contrasenya) < 12:
        raise RuntimeError("Falta el secret RADAR_CLAU (mínim 12 caràcters): sense ell no es pot xifrar l'estat")
    derivador = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=sal, iterations=390000)
    return base64.urlsafe_b64encode(derivador.derive(contrasenya.encode("utf-8")))


def _exclou_descripcions(element):
    # Les descripcions no van dins d'estat.bin: tenen els seus propis fitxers
    if element.name == "data/descripcions" or element.name.startswith("data/descripcions/"):
        return None
    return element


def _fernet_descripcions():
    # Una sola sal (i una sola derivació de clau) per a tots els fitxers de descripcions
    CARPETA_DESCRIPCIONS_XIFRADES.mkdir(parents=True, exist_ok=True)
    if not RUTA_SAL_DESCRIPCIONS.exists():
        RUTA_SAL_DESCRIPCIONS.write_bytes(os.urandom(MIDA_SAL))
    return Fernet(_clau(RUTA_SAL_DESCRIPCIONS.read_bytes()))


def xifra_descripcions():
    if not CARPETA_DESCRIPCIONS.exists():
        return
    empremtes = {}
    if RUTA_EMPREMTES.exists():
        empremtes = json.loads(RUTA_EMPREMTES.read_text(encoding="utf-8"))
    fernet = None
    xifrats = 0
    for ruta in sorted(CARPETA_DESCRIPCIONS.glob("*.jsonl")):
        contingut = ruta.read_bytes()
        empremta = hashlib.sha256(contingut).hexdigest()
        desti = CARPETA_DESCRIPCIONS_XIFRADES / (ruta.stem + ".bin")
        if desti.exists() and empremtes.get(ruta.stem) == empremta:
            continue
        if fernet is None:
            fernet = _fernet_descripcions()
        desti.write_bytes(fernet.encrypt(gzip.compress(contingut)))
        empremtes[ruta.stem] = empremta
        xifrats += 1
    RUTA_EMPREMTES.write_text(json.dumps(empremtes, indent=1, sort_keys=True), encoding="utf-8")
    log.info("Descripcions: %d fitxers xifrats de nou", xifrats)


def desxifra_descripcions():
    fitxers = sorted(CARPETA_DESCRIPCIONS_XIFRADES.glob("2*.bin")) if CARPETA_DESCRIPCIONS_XIFRADES.exists() else []
    if not fitxers or not RUTA_SAL_DESCRIPCIONS.exists():
        return
    fernet = Fernet(_clau(RUTA_SAL_DESCRIPCIONS.read_bytes()))
    CARPETA_DESCRIPCIONS.mkdir(parents=True, exist_ok=True)
    for ruta in fitxers:
        try:
            contingut = gzip.decompress(fernet.decrypt(ruta.read_bytes()))
        except InvalidToken:
            raise RuntimeError("RADAR_CLAU no és la clau amb què es van xifrar les descripcions")
        (CARPETA_DESCRIPCIONS / (ruta.stem + ".jsonl")).write_bytes(contingut)
    log.info("Descripcions desxifrades: %d dies", len(fitxers))


def xifra():
    # Primer les descripcions: actualitzen les empremtes, que van dins d'estat.bin
    xifra_descripcions()
    memoria = io.BytesIO()
    with tarfile.open(fileobj=memoria, mode="w:gz") as arxiu:
        for nom in CARPETES:
            carpeta = ARREL / nom
            if carpeta.exists():
                arxiu.add(carpeta, arcname=nom, filter=_exclou_descripcions)
    sal = os.urandom(MIDA_SAL)
    xifrat = Fernet(_clau(sal)).encrypt(memoria.getvalue())
    RUTA_ESTAT.parent.mkdir(parents=True, exist_ok=True)
    RUTA_ESTAT.write_bytes(sal + xifrat)
    log.info("Estat xifrat a %s (%d KB)", RUTA_ESTAT, RUTA_ESTAT.stat().st_size // 1024)


def desxifra():
    if not RUTA_ESTAT.exists():
        log.info("Encara no hi ha estat desat: es comença de zero")
        return
    contingut = RUTA_ESTAT.read_bytes()
    sal = contingut[:MIDA_SAL]
    try:
        dades = Fernet(_clau(sal)).decrypt(contingut[MIDA_SAL:])
    except InvalidToken:
        raise RuntimeError("RADAR_CLAU no és la clau amb què es va xifrar l'estat")
    with tarfile.open(fileobj=io.BytesIO(dades), mode="r:gz") as arxiu:
        for membre in arxiu.getmembers():
            # Només s'accepten fitxers dins de data/ i informes/
            if membre.name.split("/")[0] not in CARPETES or ".." in membre.name or membre.issym() or membre.islnk():
                raise RuntimeError(f"Contingut inesperat a l'estat: {membre.name}")
        try:
            arxiu.extractall(ARREL, filter="data")
        except TypeError:
            # Versions antigues de Python sense el paràmetre filter (ja s'ha validat el contingut)
            arxiu.extractall(ARREL)
    log.info("Estat desxifrat a data/ i informes/")
    desxifra_descripcions()
