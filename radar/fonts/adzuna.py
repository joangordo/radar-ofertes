"""API oficial i gratuïta d'Adzuna (cobreix Espanya, Singapur i altres països)."""

import logging
import os

import requests

from radar.model import Oferta

log = logging.getLogger(__name__)

URL_BASE = "https://api.adzuna.com/v1/api/jobs/{pais}/search/1"


def recull(config_adzuna):
    app_id = os.environ.get("ADZUNA_APP_ID")
    app_key = os.environ.get("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        log.info("Adzuna: sense claus, s'omet")
        return []

    ofertes = []
    dies = config_adzuna.get("dies_antiguitat", 2)
    for cerca in config_adzuna.get("cerques", []):
        parametres = {
            "app_id": app_id,
            "app_key": app_key,
            "what": cerca["terme"],
            "max_days_old": dies,
            "results_per_page": 50,
            "content-type": "application/json",
        }
        if cerca.get("on"):
            parametres["where"] = cerca["on"]
        try:
            resposta = requests.get(URL_BASE.format(pais=cerca["pais"]), params=parametres, timeout=30)
            resposta.raise_for_status()
        except Exception as error:
            log.warning("Adzuna ha fallat per %s: %s", cerca, error)
            continue

        for resultat in resposta.json().get("results", []):
            ofertes.append(
                Oferta(
                    font="adzuna",
                    titol=resultat.get("title", ""),
                    empresa=(resultat.get("company") or {}).get("display_name", ""),
                    ubicacio=(resultat.get("location") or {}).get("display_name", ""),
                    url=resultat.get("redirect_url", ""),
                    data_publicacio=(resultat.get("created") or "")[:10],
                    descripcio=resultat.get("description", ""),
                    id_font=str(resultat.get("id", "")),
                )
            )

    log.info("Adzuna: %d ofertes en brut", len(ofertes))
    return ofertes
