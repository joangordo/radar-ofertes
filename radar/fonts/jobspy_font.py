"""LinkedIn, Indeed, JobsDB (Hong Kong), JobStreet (Singapur) i Google Jobs amb la llibreria JobSpy.

LinkedIn es consulta sense descripcions (és el que fa que et bloquegin): la descripció es
descarrega després, només per a les ofertes noves que passen el filtre.
"""

import logging
import math
import random
import time

import requests
from bs4 import BeautifulSoup

from radar.model import Oferta, neteja_empresa

log = logging.getLogger(__name__)

# A JobSpy, "seek" és la plataforma de JobsDB (Hong Kong) i JobStreet (Singapur)
NOMS_PORTALS = {"seek": "jobsdb/jobstreet"}
MAX_REINTENTS = 10
REINTENTS_FETS = 0


def _text(valor):
    # JobSpy retorna NaN quan un camp és buit
    if valor is None:
        return ""
    if isinstance(valor, float) and math.isnan(valor):
        return ""
    return str(valor)


def descripcio_linkedin(id_font):
    # Pàgina pública de l'oferta; la descripció és dins d'aquest bloc
    identificador = id_font.replace("li-", "")
    resposta = requests.get(
        f"https://www.linkedin.com/jobs/view/{identificador}",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"},
        timeout=30,
    )
    resposta.raise_for_status()
    sopa = BeautifulSoup(resposta.text, "html.parser")
    bloc = sopa.find("div", class_="show-more-less-html__markup")
    time.sleep(random.uniform(3, 6))
    if bloc is None:
        return ""
    return bloc.get_text("\n", strip=True)


def _cerca(portal, terme, ubicacio, config, errors_portals, reintent=True):
    from jobspy import scrape_jobs

    try:
        taula = scrape_jobs(
            site_name=[portal],
            search_term=terme,
            google_search_term=f"{terme} jobs in {ubicacio['nom']} since yesterday",
            location=ubicacio["nom"],
            country_indeed=ubicacio.get("pais", "spain"),
            is_remote=ubicacio.get("remot", False),
            results_wanted=config.get("resultats", 20),
            hours_old=config.get("hores_antiguitat", 30),
            fetch_description=(portal != "linkedin"),
            description_format="markdown",
            verbose=0,
        )
    except Exception as error:
        errors_portals[portal] = errors_portals.get(portal, 0) + 1
        log.warning("  %s ha fallat: %s", portal, error)
        return []

    errors_taula = taula.attrs.get("errors", {}) or {}
    global REINTENTS_FETS
    if errors_taula and reintent and len(taula) == 0 and REINTENTS_FETS < MAX_REINTENTS:
        # Normalment és un bloqueig temporal: una pausa llarga i un segon intent
        # (amb un límit total perquè l'escaneig no s'allargui massa)
        REINTENTS_FETS += 1
        log.warning("  %s bloquejat; s'espera 45 s i es reintenta", portal)
        time.sleep(45)
        return _cerca(portal, terme, ubicacio, config, errors_portals, reintent=False)
    for nom_portal, missatge in errors_taula.items():
        errors_portals[nom_portal] = errors_portals.get(nom_portal, 0) + 1
        log.warning("  %s: %s", nom_portal, missatge)

    ofertes = []
    for _, fila in taula.iterrows():
        font = _text(fila.get("site"))
        oferta = Oferta(
            font=NOMS_PORTALS.get(font, font),
            titol=_text(fila.get("title")),
            empresa=_text(fila.get("company")),
            ubicacio=_text(fila.get("location")) or ubicacio["nom"],
            url=_text(fila.get("job_url_direct")) or _text(fila.get("job_url")),
            data_publicacio=_text(fila.get("date_posted")),
            descripcio=_text(fila.get("description")),
            remot=str(fila.get("is_remote")) == "True",
            id_font=_text(fila.get("id")),
        )
        if font == "linkedin" and oferta.id_font:
            id_font = oferta.id_font
            oferta.carrega_detall = lambda id_font=id_font: (descripcio_linkedin(id_font), None)
        if oferta.titol and oferta.url:
            ofertes.append(oferta)
    return ofertes


def recull(config, errors=None):
    ofertes = []
    errors_portals = {}
    pausa = config.get("pausa_segons", 4)

    # 1. Cerques: cada terme a cada ubicació i portal. "cerques_generals" són les de dades;
    #    "cerques_perfil" és una llista de blocs, cadascun amb els seus termes i ubicacions
    #    (mercat hispanoparlant a la Xina, empreses vinculades a la Xina a Barcelona...)
    blocs = [config.get("cerques_generals", {})]
    perfil = config.get("cerques_perfil", {})
    for bloc in perfil.get("blocs", []):
        # Cada bloc hereta l'antiguitat i el nombre de resultats del grup si no en porta
        complet = {"hores_antiguitat": perfil.get("hores_antiguitat", 30), "resultats": perfil.get("resultats", 20)}
        complet.update(bloc)
        blocs.append(complet)
    for bloc in blocs:
        for ubicacio in bloc.get("ubicacions", []):
            for terme in bloc.get("termes", []):
                for portal in ubicacio.get("portals", ["linkedin"]):
                    log.info("%s: '%s' a %s", portal, terme, ubicacio["nom"])
                    ofertes.extend(_cerca(portal, terme, ubicacio, bloc, errors_portals))
                    time.sleep(pausa + random.uniform(0, 3))

    # 2. Empreses seguides: totes les ofertes noves de l'empresa a LinkedIn (es filtren després)
    seguides = config.get("empreses_linkedin", {})
    for ubicacio in seguides.get("ubicacions", []):
        # Una ubicació pot portar la seva pròpia llista d'empreses (p. ex. Barcelona)
        for empresa in ubicacio.get("empreses", seguides.get("empreses", [])):
            log.info("linkedin: empresa %s a %s", empresa, ubicacio["nom"])
            trobades = _cerca("linkedin", empresa, ubicacio, seguides, errors_portals)
            nom_net = neteja_empresa(empresa)
            # La cerca per paraula clau també torna ofertes d'altres empreses que l'esmenten
            for oferta in trobades:
                if nom_net in neteja_empresa(oferta.empresa):
                    ofertes.append(oferta)
            time.sleep(pausa + random.uniform(0, 3))

    if errors is not None:
        for portal, vegades in errors_portals.items():
            errors.append(f"{NOMS_PORTALS.get(portal, portal)}: {vegades} cerques han fallat o han estat bloquejades")
    log.info("JobSpy: %d ofertes en brut", len(ofertes))
    return ofertes
