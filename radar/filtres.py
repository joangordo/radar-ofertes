"""Filtres previs (abans de gastar crides a la IA) i detecció de duplicats."""

import hashlib
import re

from radar.model import normalitza, neteja_empresa


def _patro(paraules):
    # Paraula sencera; si acaba en * accepta qualsevol final ("statistic*" -> statistician, statistics)
    peces = []
    for paraula in paraules:
        prefix = paraula.endswith("*")
        nucli = re.escape(normalitza(paraula.rstrip("*")))
        if not nucli.isascii():
            # En xinès no hi ha espais entre paraules: es busca com a subcadena
            peces.append(nucli)
        else:
            peces.append(r"\b" + nucli + (r"\w*" if prefix else r"\b"))
    if not peces:
        return None
    return re.compile("|".join(peces))


class Filtre:
    def __init__(self, config_filtres):
        self.inclou = _patro(config_filtres.get("titol_inclou", []))
        self.exclou = _patro(config_filtres.get("titol_exclou", []))
        # A les empreses de videojocs també passen rols d'anàlisi o producte que no són de dades
        self.empreses_joc = [neteja_empresa(nom) for nom in config_filtres.get("empreses_joc", [])]
        self.inclou_joc = _patro(config_filtres.get("titol_inclou_joc", []))
        # Rols no de dades que encaixen amb el perfil (mercat hispanoparlant, finances internacionals...)
        self.inclou_perfil = _patro(config_filtres.get("titol_inclou_perfil", []))
        self.ubicacions = [normalitza(paraula) for paraula in config_filtres.get("ubicacions_valides", [])]
        # Zones massa àmplies (p. ex. "Spain"): només valen si la feina és en remot
        self.nomes_remot = [normalitza(paraula) for paraula in config_filtres.get("ubicacions_nomes_remot", [])]

    def es_empresa_joc(self, empresa):
        nom = neteja_empresa(empresa)
        if not nom:
            return False
        for empresa_joc in self.empreses_joc:
            if empresa_joc and empresa_joc in nom:
                return True
        return False

    def titol_valid(self, titol, empresa=""):
        text = normalitza(titol)
        if self.exclou is not None and self.exclou.search(text):
            return False
        if self.inclou is None or self.inclou.search(text):
            return True
        if self.inclou_perfil is not None and self.inclou_perfil.search(text):
            return True
        if self.inclou_joc is not None and self.es_empresa_joc(empresa):
            return bool(self.inclou_joc.search(text))
        return False

    def ubicacio_valida(self, ubicacio, remot=False):
        if not self.ubicacions:
            return True
        text = normalitza(ubicacio)
        if not text:
            return True
        # Workday posa "2 Locations" quan n'hi ha diverses: es comprova després amb el detall
        if re.match(r"^\d+ locations?$", text):
            return True
        if any(paraula in text for paraula in self.ubicacions):
            return True
        es_remot = remot or "remot" in text or "teletrabajo" in text
        return es_remot and any(paraula in text for paraula in self.nomes_remot)

    def passa(self, titol, ubicacio, remot=False, empresa=""):
        return self.titol_valid(titol, empresa) and self.ubicacio_valida(ubicacio, remot)


def clau_regio(oferta, regions):
    """Segona clau, més tolerant: mateix títol, primera paraula de l'empresa i mateixa ciutat o país.

    Serveix per unir "PwC" i "PwC Singapore" quan publiquen la mateixa oferta a portals diferents.
    """
    text = normalitza(oferta.ubicacio)
    regio = text.split(" ")[0] if text else ""
    # La coincidència més llarga és la més concreta ("shanghai" abans que "china")
    millor = ""
    for paraula in regions:
        if paraula and paraula in text and len(paraula) > len(millor):
            millor = paraula
    if millor:
        regio = millor
    paraules_empresa = neteja_empresa(oferta.empresa).split(" ")
    base = f"{paraules_empresa[0]}|{normalitza(oferta.titol)}|{regio}"
    return "r" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:15]


def elimina_duplicats(ofertes, regions=None):
    # La mateixa oferta pot sortir a LinkedIn, Indeed, JobsDB...: es queda una sola,
    # amb la descripció més llarga que s'hagi trobat
    regions = regions or []
    per_clau = {}
    uniques = []
    for oferta in ofertes:
        claus = [oferta.clau, clau_regio(oferta, regions)]
        existent = None
        for clau in claus:
            if clau in per_clau:
                existent = per_clau[clau]
                break
        if existent is None:
            uniques.append(oferta)
            existent = oferta
        else:
            existent.fonts_extra.append(oferta.font)
            if len(oferta.descripcio) > len(existent.descripcio):
                existent.descripcio = oferta.descripcio
        for clau in claus:
            per_clau[clau] = existent
    return uniques


def _paraules(text):
    return set(paraula for paraula in normalitza(text).split() if len(paraula) > 2)


def marca_ja_aplicades(ofertes, ja_aplicades):
    # Coincidència aproximada: mateixa empresa i la majoria de paraules del títol
    for oferta in ofertes:
        empresa_oferta = neteja_empresa(oferta.empresa)
        paraules_oferta = _paraules(oferta.titol)
        for empresa, titol in ja_aplicades:
            empresa_aplicada = neteja_empresa(empresa)
            if not empresa_aplicada or empresa_aplicada not in empresa_oferta:
                continue
            paraules_aplicada = _paraules(titol)
            if not paraules_aplicada:
                continue
            coincidencia = len(paraules_oferta & paraules_aplicada) / len(paraules_aplicada)
            if coincidencia >= 0.7:
                oferta.ja_aplicada = True
                break
    return ofertes


def es_massa_senior(descripcio):
    # Detecta requisits explícits de molts anys d'experiència (per a l'heurística)
    patro = r"(\d{1,2})\s*\+?\s*(?:-\s*\d+\s*)?years?(?:\s+of)?\s+(?:relevant\s+|professional\s+|industry\s+|work\s+)?experience"
    for coincidencia in re.finditer(patro, descripcio or "", flags=re.I):
        if int(coincidencia.group(1)) >= 4:
            return True
    return False
