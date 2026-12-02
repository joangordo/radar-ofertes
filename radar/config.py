"""Lectura de la configuració i rutes del repositori."""

import os
from pathlib import Path

import yaml

ARREL = Path(__file__).resolve().parent.parent
CARPETA_CONFIG = ARREL / "config"
CARPETA_DADES = ARREL / "data"
CARPETA_INFORMES = ARREL / "informes"


def carrega_cerques():
    with open(CARPETA_CONFIG / "cerques.yaml", encoding="utf-8") as fitxer:
        return yaml.safe_load(fitxer)


def carrega_perfil():
    # El perfil és personal: a GitHub va al secret PERFIL_CANDIDAT i en local a config/perfil.md
    # (aquest fitxer no es puja mai). Si no hi ha cap dels dos, es fa servir l'exemple anònim.
    perfil = os.environ.get("PERFIL_CANDIDAT", "").strip()
    if perfil:
        return perfil
    ruta_privada = CARPETA_CONFIG / "perfil.md"
    if ruta_privada.exists():
        return ruta_privada.read_text(encoding="utf-8")
    return (CARPETA_CONFIG / "perfil_exemple.md").read_text(encoding="utf-8")
