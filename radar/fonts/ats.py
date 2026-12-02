"""Portals de feina propis de les empreses (Greenhouse, Lever, Ashby, SmartRecruiters, Workday).

Aquestes plataformes tenen endpoints JSON públics, així que són molt més estables que fer
scraping dels agregadors. Només cal saber l'identificador de cada empresa.
"""

import html
import logging
import re
import time
from datetime import datetime, timezone

import requests

from radar.model import Oferta

log = logging.getLogger(__name__)

CAPCALERES = {"User-Agent": "Mozilla/5.0 (radar-ofertes; ús personal)", "Accept": "application/json"}


def _peticio(metode, url, **opcions):
    # Workday i altres portals tornen 429 si es fan massa peticions seguides: s'espera i es reintenta
    for intent in range(4):
        resposta = requests.request(metode, url, timeout=30, **opcions)
        if resposta.status_code != 429:
            resposta.raise_for_status()
            time.sleep(1.5)
            return resposta
        espera = 20 * (intent + 1)
        log.warning("  429 a %s: s'espera %d s", url.split("?")[0], espera)
        time.sleep(espera)
    resposta.raise_for_status()
    return resposta


def treu_html(text):
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def greenhouse(empresa, config, passa_filtre):
    url = f"https://boards-api.greenhouse.io/v1/boards/{config['id']}/jobs?content=true"
    resposta = requests.get(url, headers=CAPCALERES, timeout=30)
    resposta.raise_for_status()
    feines = resposta.json().get("jobs", [])
    ofertes = []
    for feina in feines:
        titol = feina.get("title", "")
        ubicacio = (feina.get("location") or {}).get("name", "")
        if not passa_filtre(titol, ubicacio):
            continue
        ofertes.append(
            Oferta(
                font="greenhouse",
                titol=titol,
                empresa=empresa,
                ubicacio=ubicacio,
                url=feina.get("absolute_url", ""),
                data_publicacio=(feina.get("updated_at") or "")[:10],
                descripcio=treu_html(feina.get("content", "")),
                id_font=str(feina.get("id", "")),
            )
        )
    return ofertes, len(feines)


def lever(empresa, config, passa_filtre):
    url = f"https://api.lever.co/v0/postings/{config['id']}?mode=json"
    resposta = requests.get(url, headers=CAPCALERES, timeout=30)
    resposta.raise_for_status()
    feines = resposta.json()
    ofertes = []
    for feina in feines:
        titol = feina.get("text", "")
        ubicacio = (feina.get("categories") or {}).get("location", "")
        if not passa_filtre(titol, ubicacio):
            continue
        data = ""
        if feina.get("createdAt"):
            data = datetime.fromtimestamp(feina["createdAt"] / 1000, tz=timezone.utc).date().isoformat()
        ofertes.append(
            Oferta(
                font="lever",
                titol=titol,
                empresa=empresa,
                ubicacio=ubicacio,
                url=feina.get("hostedUrl", ""),
                data_publicacio=data,
                descripcio=feina.get("descriptionPlain", ""),
                remot=feina.get("workplaceType") == "remote",
                id_font=str(feina.get("id", "")),
            )
        )
    return ofertes, len(feines)


def ashby(empresa, config, passa_filtre):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{config['id']}"
    resposta = requests.get(url, headers=CAPCALERES, timeout=30)
    resposta.raise_for_status()
    feines = resposta.json().get("jobs", [])
    ofertes = []
    for feina in feines:
        titol = feina.get("title", "")
        ubicacio = feina.get("location", "")
        if not passa_filtre(titol, ubicacio):
            continue
        ofertes.append(
            Oferta(
                font="ashby",
                titol=titol,
                empresa=empresa,
                ubicacio=ubicacio,
                url=feina.get("jobUrl", ""),
                data_publicacio=(feina.get("publishedAt") or "")[:10],
                descripcio=feina.get("descriptionPlain", ""),
                remot=bool(feina.get("isRemote")),
                id_font=str(feina.get("id", "")),
            )
        )
    return ofertes, len(feines)


def _detall_smartrecruiters(url_detall):
    resposta = requests.get(url_detall, headers=CAPCALERES, timeout=30)
    resposta.raise_for_status()
    seccions = (resposta.json().get("jobAd") or {}).get("sections") or {}
    parts = []
    for nom in ["jobDescription", "qualifications", "additionalInformation"]:
        parts.append(treu_html((seccions.get(nom) or {}).get("text", "")))
    return "\n\n".join(part for part in parts if part), None


def smartrecruiters(empresa, config, passa_filtre):
    # L'API pública de SmartRecruiters permet cercar per paraula clau
    identificador = config["id"]
    trobades = {}
    total = 0
    for terme in config.get("termes", ["data"]):
        url = f"https://api.smartrecruiters.com/v1/companies/{identificador}/postings"
        resposta = requests.get(url, params={"q": terme, "limit": 100}, headers=CAPCALERES, timeout=30)
        resposta.raise_for_status()
        contingut = resposta.json().get("content", [])
        total += len(contingut)
        for feina in contingut:
            lloc = feina.get("location") or {}
            ubicacio = ", ".join(part for part in [lloc.get("city", ""), lloc.get("country", "").upper()] if part)
            if passa_filtre(feina.get("name", ""), ubicacio):
                trobades[feina["id"]] = (feina, ubicacio)

    ofertes = []
    for id_feina, (feina, ubicacio) in trobades.items():
        oferta = Oferta(
            font="smartrecruiters",
            titol=feina.get("name", ""),
            empresa=empresa,
            ubicacio=ubicacio,
            url=f"https://jobs.smartrecruiters.com/{identificador}/{id_feina}",
            data_publicacio=(feina.get("releasedDate") or "")[:10],
            remot=bool((feina.get("location") or {}).get("remote")),
            id_font=str(id_feina),
        )
        url_detall = feina.get("ref") or f"https://api.smartrecruiters.com/v1/companies/{identificador}/postings/{id_feina}"
        oferta.carrega_detall = lambda url_detall=url_detall: _detall_smartrecruiters(url_detall)
        ofertes.append(oferta)
    return ofertes, total


def descobreix_lloc_workday(base, tenant):
    # Si no es coneix el nom del lloc, la pàgina arrel de Workday redirigeix al lloc per defecte
    resposta = requests.get(base + "/", headers={"User-Agent": CAPCALERES["User-Agent"]}, timeout=30)
    trossos = [tros for tros in resposta.url.split("/") if tros]
    if len(trossos) >= 3 and "myworkdayjobs" in trossos[1]:
        candidat = trossos[-1]
        if re.match(r"^[a-z]{2}-[A-Z]{2}$", candidat) is None:
            return candidat
    trobat = re.search(rf"/wday/cxs/{re.escape(tenant)}/([^/\"']+)/", resposta.text)
    if trobat:
        return trobat.group(1)
    raise ValueError(f"no s'ha pogut descobrir el lloc de Workday de {base}; afegeix 'lloc' a la configuració")


def _detall_workday(base, tenant, lloc, cami):
    resposta = _peticio("GET", f"{base}/wday/cxs/{tenant}/{lloc}{cami}", headers=CAPCALERES)
    informacio = resposta.json().get("jobPostingInfo", {})
    ubicacions = [informacio.get("location", "")] + list(informacio.get("additionalLocations") or [])
    return treu_html(informacio.get("jobDescription", "")), "; ".join(lloc for lloc in ubicacions if lloc)


def workday(empresa, config, passa_filtre):
    base = config["base"].rstrip("/")
    tenant = config.get("tenant") or base.split("//")[1].split(".")[0]
    lloc = config.get("lloc") or descobreix_lloc_workday(base, tenant)
    url_cerca = f"{base}/wday/cxs/{tenant}/{lloc}/jobs"
    trobades = {}
    total = 0
    for terme in config.get("termes", ["data"]):
        for pagina in range(config.get("pagines", 3)):
            cos = {"appliedFacets": {}, "limit": 20, "offset": pagina * 20, "searchText": terme}
            resposta = _peticio("POST", url_cerca, json=cos, headers=CAPCALERES)
            publicacions = resposta.json().get("jobPostings", [])
            total += len(publicacions)
            for feina in publicacions:
                cami = feina.get("externalPath", "")
                publicada = (feina.get("postedOn") or "").lower()
                # Només les recents, per no revisar centenars d'ofertes antigues cada dia
                recent = "today" in publicada or "yesterday" in publicada or re.search(r"\b[1-7] days", publicada)
                if cami and recent and passa_filtre(feina.get("title", ""), feina.get("locationsText", "")):
                    trobades[cami] = feina
            if len(publicacions) < 20:
                break

    ofertes = []
    for cami, feina in trobades.items():
        oferta = Oferta(
            font="workday",
            titol=feina.get("title", ""),
            empresa=empresa,
            ubicacio=feina.get("locationsText", ""),
            url=f"{base}/en-US/{lloc}{cami}",
            data_publicacio=feina.get("postedOn", ""),
            id_font=cami,
        )
        oferta.carrega_detall = lambda cami=cami: _detall_workday(base, tenant, lloc, cami)
        ofertes.append(oferta)
    return ofertes, total


PLATAFORMES = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "workday": workday,
}


def recull(config_ats, passa_filtre, errors=None, informe_estat=None):
    ofertes = []
    for plataforma, funcio in PLATAFORMES.items():
        for config_empresa in config_ats.get(plataforma, []) or []:
            empresa = config_empresa["empresa"]
            try:
                trobades, total = funcio(empresa, config_empresa, passa_filtre)
                log.info("  %s (%s): %d publicades, %d passen el filtre", empresa, plataforma, total, len(trobades))
                ofertes.extend(trobades)
                if informe_estat is not None:
                    informe_estat.append((empresa, plataforma, "OK", total, len(trobades)))
            except Exception as error:
                log.warning("  %s (%s) ha fallat: %s", empresa, plataforma, error)
                if errors is not None:
                    errors.append(f"{empresa} ({plataforma}): {error}")
                if informe_estat is not None:
                    informe_estat.append((empresa, plataforma, f"ERROR: {str(error)[:150]}", 0, 0))
    log.info("Portals d'empresa: %d ofertes que passen el filtre", len(ofertes))
    return ofertes
