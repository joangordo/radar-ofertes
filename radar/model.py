"""Estructura comuna d'una oferta, sigui quina sigui la font."""

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field, fields

CATEGORIES = ["APLICA", "SECUNDARIA", "MES_ENDAVANT", "ACLARIR", "DESCARTADA"]


def normalitza(text):
    # Minúscules, sense accents ni signes, per comparar textos de fonts diferents
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", str(text))
    # Treu els accents però conserva els caràcters xinesos
    text = "".join(caracter for caracter in text if unicodedata.category(caracter) != "Mn")
    text = text.lower()
    text = re.sub(r"[\W_]+", " ", text)
    return text.strip()


def neteja_empresa(nom):
    # Treu sufixos societaris perquè "ByteDance Ltd." i "ByteDance" coincideixin
    nom = normalitza(nom)
    sufixos = [
        "co ltd", "ltd", "limited", "inc", "llc", "gmbh", "s a", "sa", "s l", "sl",
        "plc", "ag", "corp", "corporation", "company", "group", "china", "pte",
    ]
    canviat = True
    while canviat:
        canviat = False
        for sufix in sufixos:
            if nom.endswith(" " + sufix):
                nom = nom[: -len(sufix) - 1].strip()
                canviat = True
    return nom


@dataclass
class Oferta:
    font: str
    titol: str
    empresa: str
    ubicacio: str
    url: str
    data_publicacio: str = ""
    descripcio: str = ""
    remot: bool = False
    id_font: str = ""
    # Camps que s'omplen després del filtratge i l'avaluació
    ja_aplicada: bool = False
    categoria: str = ""
    compatibilitat: int = 0      # indicador 1: encaix amb les prioritats del candidat
    requisits: int = 0           # indicador 2: compliment dels requisits de l'empresa
    probabilitat: int = 0
    motius: str = ""
    compte: str = ""
    quan_aplicar: str = ""
    data_recordatori: str = ""
    focus_cv: str = ""
    condicions: str = ""
    porta_xina: str = ""         # si és bona porta d'entrada a una feina de dades a la Xina
    # Requisits que demana l'oferta, un per element: {categoria, detall, obligatori, compleix}
    requisits_oferta: list = field(default_factory=list)
    anys_experiencia: int = -1   # anys mínims d'experiència que demana l'oferta (-1: no ho diu)
    xines: str = ""              # obligatori / plus / no_esmentat
    permis: str = ""             # viabilitat del permís de treball a la Xina continental (radar/permis.py)
    punts_permis: int = 0        # punts estimats del barem (60 = categoria B)
    vigilada: bool = False       # empresa de la llista de vigilància
    tipus: str = ""
    avaluat_per: str = ""
    fonts_extra: list = field(default_factory=list)
    clau_original: str = ""
    # Funció per descarregar la descripció només si l'oferta és nova (no es desa)
    carrega_detall: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        # La clau es fixa amb les dades originals: la ubicació pot canviar en descarregar el detall
        if not self.clau_original:
            ciutat = normalitza(self.ubicacio).split(" ")[0] if self.ubicacio else ""
            base = f"{neteja_empresa(self.empresa)}|{normalitza(self.titol)}|{ciutat}"
            self.clau_original = hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]

    @property
    def clau(self):
        # Identificador estable per detectar duplicats entre portals i entre dies
        return self.clau_original

    @property
    def prioritat(self):
        # Ordre dins de cada apartat: els tres indicadors pesen alhora, i una bona porta
        # d'entrada a la Xina fa pujar l'oferta dins del seu apartat
        valor = self.compatibilitat * self.requisits * max(self.probabilitat, 1)
        nivell = normalitza(self.porta_xina).split(" ")[0] if self.porta_xina else ""
        if nivell == "alta":
            valor = valor * 1.3
        elif nivell == "mitjana":
            valor = valor * 1.1
        # A la Xina continental, compta si l'empresa et podria tramitar el permís
        nivell_permis = normalitza(self.permis).split(" ")[0] if self.permis else ""
        if nivell_permis == "viable":
            valor = valor * 1.1
        elif nivell_permis == "dificil":
            valor = valor * 0.8
        # Portes d'entrada: pràctiques, programes de graduats i feines que no demanen anys
        if self.tipus in ("practiques", "graduate") or self.anys_experiencia in (0, 1):
            valor = valor * 1.15
        return valor

    @property
    def mancances(self):
        # Requisits de l'oferta que el candidat no compleix del tot
        resultat = []
        for requisit in self.requisits_oferta or []:
            if requisit.get("compleix") in ("no", "parcial"):
                resultat.append(requisit)
        return resultat

    def a_dict(self):
        dades = {}
        for camp in fields(self):
            if camp.name != "carrega_detall":
                dades[camp.name] = getattr(self, camp.name)
        dades["clau"] = self.clau
        return dades

    @classmethod
    def de_dict(cls, dades):
        noms = [camp.name for camp in fields(cls) if camp.name != "carrega_detall"]
        return cls(**{nom: dades[nom] for nom in noms if nom in dades})
