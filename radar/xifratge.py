"""Xifratge de l'estat (historial, ofertes vistes i informes) perquè el repositori pugui ser públic.

Les carpetes data/ i informes/ no es pugen mai tal qual: es comprimeixen i es xifren en un sol
fitxer, estat/estat.bin, amb una clau que només és al secret RADAR_CLAU. Sense la clau, el
fitxer és illegible.
"""

import base64
import io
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


def _clau(sal):
    contrasenya = os.environ.get("RADAR_CLAU", "")
    if len(contrasenya) < 12:
        raise RuntimeError("Falta el secret RADAR_CLAU (mínim 12 caràcters): sense ell no es pot xifrar l'estat")
    derivador = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=sal, iterations=390000)
    return base64.urlsafe_b64encode(derivador.derive(contrasenya.encode("utf-8")))


def xifra():
    memoria = io.BytesIO()
    with tarfile.open(fileobj=memoria, mode="w:gz") as arxiu:
        for nom in CARPETES:
            carpeta = ARREL / nom
            if carpeta.exists():
                arxiu.add(carpeta, arcname=nom)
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
