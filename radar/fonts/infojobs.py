"""API oficial d'InfoJobs (Espanya). Només s'activa amb els secrets INFOJOBS_CLIENT_ID i
INFOJOBS_CLIENT_SECRET, que es demanen a developer.infojobs.net (registrant una aplicació).

La llista d'ofertes no porta la descripció completa: s'aprofita el resum de requisits que sí
que hi ve, i la IA avalua amb això més el títol i l'empresa.
"""

import logging
import os

import requests

from radar.model import Oferta

log = logging.getLogger(__name__)

# InfoJobs ha anat canviant la versió de l'operació de llista: es prova en aquest ordre
URLS = [
    "https://api.infojobs.net/api/9/offer",
    "https://api.infojobs.net/api/7/offer",
    "https://api.infojobs.net/api/1/offer",
]


def _valor(camp):
    # Molts camps venen com a {"id": ..., "value": "..."}
    if isinstance(camp, dict):
        return camp.get("value", "") or ""
    return camp or ""


def _consulta(parametres, autenticacio):
    ultim_error = None
    for url in URLS:
        try:
            resposta = requests.get(url, params=parametres, auth=autenticacio, timeout=30)
        except Exception as error:
            ultim_error = error
            continue
        if resposta.status_code == 404:
            continue
        resposta.raise_for_status()
        return resposta.json()
    if ultim_error is not None:
        raise ultim_error
    raise RuntimeError("cap versió de l'API d'InfoJobs ha respost")


def recull(config_infojobs):
    client_id = os.environ.get("INFOJOBS_CLIENT_ID")
    client_secret = os.environ.get("INFOJOBS_CLIENT_SECRET")
    if not client_id or not client_secret:
        log.info("InfoJobs: sense claus, s'omet")
        return []

    autenticacio = (client_id, client_secret)
    antiguitat = config_infojobs.get("antiguitat", "_24_HOURS")
    ofertes = []
    for cerca in config_infojobs.get("cerques", []):
        parametres = {
            "q": cerca["terme"],
            "maxResults": config_infojobs.get("resultats", 50),
            "sinceDate": antiguitat,
            "order": "updated-desc",
        }
        if cerca.get("provincia"):
            parametres["province"] = cerca["provincia"]
        if cerca.get("teletreball"):
            parametres["teleworking"] = cerca["teletreball"]
        try:
            dades = _consulta(parametres, autenticacio)
        except Exception as error:
            log.warning("InfoJobs ha fallat per %s: %s", cerca, error)
            continue

        for element in dades.get("items", []) or dades.get("offers", []):
            ciutat = element.get("city", "") or ""
            provincia = _valor(element.get("province"))
            ubicacio = ", ".join(part for part in [ciutat, provincia] if part) or "Spain"
            teletreball = normalitza_teletreball(_valor(element.get("teleworking")))
            resum = []
            for camp, etiqueta in [
                ("requirementMin", "Requisits mínims"),
                ("experienceMin", "Experiència mínima"),
                ("contractType", "Contracte"),
                ("workDay", "Jornada"),
                ("salaryDescription", "Sou"),
            ]:
                valor = _valor(element.get(camp))
                if valor:
                    resum.append(f"{etiqueta}: {valor}")
            ofertes.append(
                Oferta(
                    font="infojobs",
                    titol=element.get("title", "") or "",
                    empresa=_valor((element.get("author") or {}).get("name")),
                    ubicacio=ubicacio,
                    url=element.get("link", "") or "",
                    data_publicacio=(element.get("published") or element.get("updated") or "")[:10],
                    descripcio="\n".join(resum),
                    remot=teletreball,
                    id_font=str(element.get("id", "")),
                )
            )

    log.info("InfoJobs: %d ofertes en brut", len(ofertes))
    return [oferta for oferta in ofertes if oferta.titol and oferta.url]


def normalitza_teletreball(text):
    text = (text or "").lower()
    return "teletrabajo" in text and "presencial" not in text
