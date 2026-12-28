"""Radar diari d'ofertes de feina.

Ordres:
    python -m radar escaneja           # recull, filtra, avalua i desa l'informe del dia
    python -m radar envia              # envia per correu l'informe del dia
    python -m radar envia --espera-fins 08:00
    python -m radar prova [--envia]    # ofertes d'exemple, sense xarxa ni desar res
    python -m radar comprova-portals   # comprova quines fonts responen
    python -m radar mancances [--des AAAA-MM-DD] [--min-prioritat 60]   # en local, després de desxifra
Opcions comunes: --sense-ia (només heurística, gratuït)
"""

import argparse
import json
import logging
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from radar import avaluacio, estat, filtres, informe, notificacions, permis, xifratge
from radar.config import ARREL, CARPETA_INFORMES, carrega_cerques, carrega_perfil
from radar.model import Oferta, neteja_empresa

log = logging.getLogger("radar")
ZONA = ZoneInfo("Europe/Madrid")


def ara():
    return datetime.now(ZONA)


def url_repositori(cami=""):
    if not os.environ.get("GITHUB_REPOSITORY"):
        return ""
    servidor = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    return f"{servidor}/{os.environ['GITHUB_REPOSITORY']}{cami}"


def escriu_resum_github(text):
    ruta = os.environ.get("GITHUB_STEP_SUMMARY")
    if ruta:
        with open(ruta, "a", encoding="utf-8") as fitxer:
            fitxer.write(text + "\n")


def recull_ofertes(config, filtre, errors):
    from radar.fonts import adzuna, ats, jobspy_font

    ofertes = []
    fonts = [
        ("portals d'empresa", lambda: ats.recull(config.get("portals_empresa", {}), filtre.passa, errors)),
        ("adzuna", lambda: adzuna.recull(config.get("adzuna", {}))),
        ("jobspy", lambda: jobspy_font.recull(config.get("jobspy", {}), errors)),
    ]
    for nom, funcio in fonts:
        try:
            ofertes.extend(funcio())
        except Exception as error:
            log.exception("La font %s ha fallat", nom)
            errors.append(f"{nom}: {error}")
    return ofertes


def ofertes_de_prova():
    ruta = ARREL / "tests" / "ofertes_exemple.json"
    dades = json.loads(ruta.read_text(encoding="utf-8"))
    return [Oferta(**element) for element in dades]


def es_caducada(oferta, dies_maxims, avui):
    # Les ofertes publicades fa més de "dies_maxims" dies sovint ja estan cobertes
    if not dies_maxims or not oferta.data_publicacio:
        return False
    try:
        publicada = datetime.fromisoformat(str(oferta.data_publicacio)[:10]).date()
    except ValueError:
        return False
    return (avui - publicada).days > dies_maxims


def marca_vigilades(ofertes, empreses_vigilades):
    noms = [neteja_empresa(nom) for nom in empreses_vigilades or []]
    for oferta in ofertes:
        empresa = neteja_empresa(oferta.empresa)
        oferta.vigilada = bool(empresa) and any(nom and nom in empresa for nom in noms)
    return ofertes


def processa(brutes, config, filtre, vistes, sense_ia, errors, pendents=None, comprova_antiguitat=True):
    """Duplicats → noves → filtre → descripcions → avaluació.

    Retorna (avaluades, fora_filtre, claus_noves, estadistiques, pendents_nous). Les ofertes que
    la IA no ha pogut avaluar es tornen a "pendents_nous" perquè s'avaluïn el dia següent.
    """
    # Una oferta és vista si coincideix qualsevol de les dues claus amb un dia anterior
    regions = filtre.ubicacions + filtre.nomes_remot
    claus_noves = []
    noves_brutes = []
    for oferta in brutes:
        clau_tolerant = filtres.clau_regio(oferta, regions)
        if oferta.clau in vistes or clau_tolerant in vistes:
            continue
        noves_brutes.append(oferta)
        claus_noves.append(oferta.clau)
        claus_noves.append(clau_tolerant)
    uniques = filtres.elimina_duplicats(brutes, regions)
    noves = filtres.elimina_duplicats(noves_brutes, regions)
    candidates = []
    fora_filtre = []
    for oferta in noves:
        if filtre.passa(oferta.titol, oferta.ubicacio, oferta.remot, oferta.empresa):
            candidates.append(oferta)
        else:
            fora_filtre.append(oferta)

    # Descripcions: només per a les noves que passen el filtre (estalvia peticions i bloquejos)
    max_detalls = config.get("ia", {}).get("max_descripcions_dia", 150)
    descarregades = 0
    valides = []
    for oferta in candidates:
        if not oferta.descripcio and oferta.carrega_detall is not None and descarregades < max_detalls:
            try:
                descripcio, ubicacio = oferta.carrega_detall()
                oferta.descripcio = descripcio or ""
                if ubicacio:
                    oferta.ubicacio = ubicacio
            except Exception as error:
                log.warning("No s'ha pogut descarregar la descripció de %s: %s", oferta.url, error)
            descarregades += 1
        # Amb el detall, algunes ofertes de diverses ubicacions resulten ser fora de les ciutats triades
        if filtre.ubicacio_valida(oferta.ubicacio, oferta.remot):
            valides.append(oferta)
        else:
            fora_filtre.append(oferta)
    candidates = valides

    # Fora les ofertes massa antigues (també les pendents d'altres dies)
    dies_maxims = config.get("filtres", {}).get("dies_maxims_antiguitat", 0) if comprova_antiguitat else 0
    avui = ara().date()
    caducades = [oferta for oferta in candidates if es_caducada(oferta, dies_maxims, avui)]
    if caducades:
        log.info("%d ofertes descartades per antigues (més de %s dies)", len(caducades), dies_maxims)
        fora_filtre.extend(caducades)
        candidates = [oferta for oferta in candidates if not es_caducada(oferta, dies_maxims, avui)]
    pendents = [oferta for oferta in pendents or [] if not es_caducada(oferta, dies_maxims, avui)]

    # Les pendents d'altres dies (ja vistes) passen per davant a la cua de la IA
    nombre_pendents = 0
    claus_candidates = set(oferta.clau for oferta in candidates)
    for oferta in pendents or []:
        if oferta.clau not in claus_candidates:
            candidates.append(oferta)
            nombre_pendents += 1

    log.info(
        "Brutes %d · úniques %d · noves %d · passen el filtre %d · descripcions descarregades %d",
        len(brutes), len(uniques), len(noves), len(candidates), descarregades,
    )
    if nombre_pendents:
        log.info("%d ofertes pendents d'avaluar d'altres dies", nombre_pendents)

    # Primer l'heurística (gratuïta) per prioritzar, després la IA a les millors
    avaluacio.avalua_amb_heuristica(candidates, config.get("heuristica", {}))
    per_avaluar = [oferta for oferta in candidates if not oferta.ja_aplicada]
    per_avaluar.sort(key=lambda oferta: -oferta.compatibilitat)
    maxim = config.get("ia", {}).get("max_avaluacions_dia", 300)
    pendents_nous = []
    if not sense_ia and os.environ.get("ANTHROPIC_API_KEY"):
        avis = avaluacio.avalua_amb_ia(per_avaluar[:maxim], carrega_perfil(), config.get("ia", {}).get("model"))
        if avis:
            errors.append(avis)
        # Les que s'han quedat sense IA (per límit o per error) es tornaran a provar demà
        for oferta in per_avaluar:
            if oferta.avaluat_per == "heuristica":
                pendents_nous.append(oferta)
        if pendents_nous:
            errors.append(f"{len(pendents_nous)} ofertes avaluades sense IA: es tornaran a avaluar amb IA demà")
    else:
        errors.append("Avaluació sense IA (falta ANTHROPIC_API_KEY o s'ha demanat --sense-ia)")

    # Després de l'avaluació (cal saber el tipus de rol i si demana xinès)
    permis.avalua_totes(candidates, config.get("permis", {}))
    marca_vigilades(candidates, config.get("vigilancia", []))

    estadistiques = {
        "brut": len(brutes),
        "uniques": len(uniques),
        "noves": len(noves),
        "filtrades": len(candidates),
        "errors": errors,
    }
    return candidates, fora_filtre, claus_noves, estadistiques, pendents_nous


def ordre_escaneja(arguments, config):
    dia = ara().date().isoformat()
    if estat.ja_fet_avui("escaneig", dia) and not arguments.forca:
        log.info("L'escaneig d'avui ja està fet: no es repeteix (fes servir --forca per repetir-lo)")
        return
    filtre = filtres.Filtre(config.get("filtres", {}))
    errors = []
    brutes = recull_ofertes(config, filtre, errors)
    vistes = estat.carrega_vistes()
    pendents = [Oferta.de_dict(element) for element in estat.carrega_pendents()]
    avaluades, fora_filtre, claus_noves, estadistiques, pendents_nous = processa(
        brutes, config, filtre, vistes, arguments.sense_ia, errors, pendents
    )
    estat.desa_pendents(pendents_nous)

    estat.desa_informe_dia(dia, avaluades, estadistiques)
    dades_dia = estat.carrega_informe_dia(dia)
    totes = [Oferta.de_dict(element) for element in dades_dia["ofertes"]]
    text = informe.markdown(totes, dia, dades_dia["estadistiques"])
    CARPETA_INFORMES.mkdir(parents=True, exist_ok=True)
    (CARPETA_INFORMES / f"{dia}.md").write_text(text, encoding="utf-8")

    estat.afegeix_historial(avaluades, dia, "avaluada")
    estat.desa_descripcions(avaluades, dia)
    estat.afegeix_historial(fora_filtre, dia, "fora_filtre")
    estat.desa_vistes(vistes, claus_noves, dia)
    estat.marca_fet("escaneig", dia)
    # El repositori és públic: al resum de GitHub només hi van xifres, mai les ofertes avaluades
    grups, _ = informe.agrupa(totes)
    resum = f"## Escaneig {dia}\n\n{informe._resum(grups)} · noves {estadistiques['noves']} · avaluades {estadistiques['filtrades']}"
    escriu_resum_github(resum)


def espera_fins(hora_text):
    hores, minuts = [int(part) for part in hora_text.split(":")]
    objectiu = ara().replace(hour=hores, minute=minuts, second=0, microsecond=0)
    segons = (objectiu - ara()).total_seconds()
    # Com a màxim una hora d'espera: si GitHub s'ha endarrerit molt, s'envia de seguida
    if 0 < segons <= 3600:
        log.info("Esperant %d minuts fins a les %s", int(segons // 60), hora_text)
        time.sleep(segons)


def assumpte_correu(ofertes, dia):
    grups, _ = informe.agrupa(ofertes)
    return (
        f"Radar d'ofertes {dia}: {len(grups['APLICA'])} per aplicar · "
        f"{len(grups['SECUNDARIA'])} secundàries · {len(grups['ACLARIR'])} per aclarir"
    )


def ordre_envia(arguments, config):
    config_correu = config.get("correu", {})
    dia = ara().date().isoformat()
    if estat.ja_fet_avui("correu", dia) and not arguments.forca:
        log.info("El correu d'avui ja s'ha enviat: no es repeteix (fes servir --forca per tornar-lo a enviar)")
        return
    if arguments.espera_fins:
        espera_fins(arguments.espera_fins)
        dia = ara().date().isoformat()
    destinatari = config_correu.get("destinatari", "")
    dades_dia = estat.carrega_informe_dia(dia)
    if dades_dia is None:
        url_accions = url_repositori("/actions")
        notificacions.envia(
            f"Radar d'ofertes {dia}: l'escaneig no s'ha completat",
            informe.html_sense_escaneig(dia, url_accions),
            f"L'escaneig d'avui no s'ha completat. Mira l'execució a {url_accions}",
            destinatari,
        )
        return
    ofertes = [Oferta.de_dict(element) for element in dades_dia["ofertes"]]
    recordatoris = estat.recordatoris_pendents(dia)
    cos = informe.html_correu(
        ofertes, dia, dades_dia["estadistiques"], recordatoris
    )
    cos_markdown = informe.markdown(ofertes, dia, dades_dia["estadistiques"], recordatoris)
    notificacions.envia(assumpte_correu(ofertes, dia), cos, cos_markdown, destinatari)
    estat.marca_recordatoris([fila["clau"] for fila in recordatoris])
    # Només es marca com a enviat el correu bo: si l'escaneig no havia acabat, es podrà tornar a provar
    estat.marca_fet("correu", dia)


def ordre_prova(arguments, config):
    dia = ara().date().isoformat()
    filtre = filtres.Filtre(config.get("filtres", {}))
    # Sense límit d'antiguitat: les ofertes d'exemple tenen dates fixes
    avaluades, _, _, estadistiques, _ = processa(
        ofertes_de_prova(), config, filtre, {}, arguments.sense_ia, [], comprova_antiguitat=False
    )
    cos_markdown = informe.markdown(avaluades, dia, estadistiques)
    print(cos_markdown)
    cos = informe.html_correu(avaluades, dia, estadistiques)
    ruta = ARREL / "prova_correu.html"
    ruta.write_text(cos, encoding="utf-8")
    log.info("Correu de prova desat a %s", ruta)
    if arguments.envia:
        destinatari = config.get("correu", {}).get("destinatari", "")
        notificacions.envia("[PROVA] " + assumpte_correu(avaluades, dia), cos, cos_markdown, destinatari)


def ordre_comprova_portals(arguments, config):
    from radar.fonts import ats, jobspy_font

    filtre = filtres.Filtre(config.get("filtres", {}))
    estat_portals = []
    ats.recull(config.get("portals_empresa", {}), filtre.passa, None, estat_portals)
    # Una cerca curta a cada portal de JobSpy
    for portal, ubicacio in [
        ("linkedin", {"nom": "Shanghai, China", "pais": "china"}),
        ("indeed", {"nom": "Shanghai", "pais": "china"}),
        ("seek", {"nom": "Hong Kong", "pais": "hong kong"}),
        ("seek", {"nom": "Singapore", "pais": "singapore"}),
    ]:
        errors_portals = {}
        trobades = jobspy_font._cerca(portal, "data scientist", ubicacio, {"resultats": 10, "hores_antiguitat": 168}, errors_portals)
        resultat = "OK" if not errors_portals else "ERROR o bloquejat"
        estat_portals.append((f"{jobspy_font.NOMS_PORTALS.get(portal, portal)} {ubicacio['nom']}", "jobspy", resultat, len(trobades), len(trobades)))

    # Adzuna només si hi ha claus
    from radar.fonts import adzuna
    if os.environ.get("ADZUNA_APP_ID"):
        trobades = adzuna.recull({"cerques": [{"pais": "es", "terme": "data scientist", "on": "Barcelona"}], "dies_antiguitat": 7})
        filtrades = len([oferta for oferta in trobades if filtre.passa(oferta.titol, oferta.ubicacio, oferta.remot, oferta.empresa)])
        estat_portals.append(("Adzuna", "api", "OK" if trobades else "0 resultats o error", len(trobades), filtrades))
    else:
        estat_portals.append(("Adzuna", "api", "sense claus (opcional)", 0, 0))

    linies = ["| Font | Plataforma | Estat | Publicades | Passen el filtre |", "|---|---|---|---|---|"]
    for nom, plataforma, resultat, total, filtrades in estat_portals:
        linies.append(f"| {nom} | {plataforma} | {resultat} | {total} | {filtrades} |")
    text = "\n".join(linies)
    print(text)
    escriu_resum_github("## Comprovació de portals\n\n" + text)


def ordre_mancances(arguments, config):
    from radar import mancances

    mancances.executa(arguments.des, arguments.min_prioritat, arguments.inclou_descartades, arguments.inclou_no_data)


def main():
    parser = argparse.ArgumentParser(description="Radar diari d'ofertes de feina")
    subordres = parser.add_subparsers(dest="ordre", required=True)
    escaneja = subordres.add_parser("escaneja")
    escaneja.add_argument("--sense-ia", action="store_true")
    escaneja.add_argument("--forca", action="store_true", help="repeteix l'escaneig encara que avui ja s'hagi fet")
    envia = subordres.add_parser("envia")
    envia.add_argument("--espera-fins", help="hora local HH:MM fins a la qual esperar abans d'enviar")
    envia.add_argument("--forca", action="store_true", help="envia el correu encara que avui ja s'hagi enviat")
    prova = subordres.add_parser("prova")
    prova.add_argument("--sense-ia", action="store_true")
    prova.add_argument("--envia", action="store_true", help="envia el correu de prova")
    subordres.add_parser("comprova-portals")
    subordres.add_parser("xifra", help="xifra data/ i informes/ a estat/estat.bin")
    subordres.add_parser("desxifra", help="recupera data/ i informes/ d'estat/estat.bin")
    mancances = subordres.add_parser("mancances", help="analitza els requisits que falten a les ofertes")
    mancances.add_argument("--des", default="", help="només ofertes des d'aquesta data (AAAA-MM-DD)")
    mancances.add_argument("--min-prioritat", type=int, default=60)
    mancances.add_argument("--inclou-descartades", action="store_true")
    mancances.add_argument("--inclou-no-data", action="store_true", help="inclou rols que no són de dades")
    arguments = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    config = carrega_cerques()
    ordres = {
        "escaneja": ordre_escaneja,
        "envia": ordre_envia,
        "prova": ordre_prova,
        "comprova-portals": ordre_comprova_portals,
        "xifra": lambda arguments, config: xifratge.xifra(),
        "desxifra": lambda arguments, config: xifratge.desxifra(),
        "mancances": ordre_mancances,
    }
    ordres[arguments.ordre](arguments, config)


if __name__ == "__main__":
    main()
