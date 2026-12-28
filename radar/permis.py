"""Viabilitat del permís de treball a la Xina continental per a cada oferta.

Estima els punts del barem nacional (categoria B a partir de 60 punts) i les vies alternatives:
via STEM de Xangai (grau STEM d'una universitat entre les 500 primeres) i via estàndard
(grau + 2 anys d'experiència relacionada). Els valors fixos del candidat són a la secció
"permis" de config/cerques.yaml.
"""

import re

from radar.model import normalitza

# Ciutats de la Xina continental i, d'entre elles, les de l'oest (+10 punts al barem)
CIUTATS_XINA = [
    "china", "shanghai", "beijing", "shenzhen", "guangzhou", "hangzhou", "chengdu", "suzhou",
    "chongqing", "kunming", "wuhan", "nanjing", "xian", "xi an", "tianjin", "wuxi", "dalian",
    "上海", "北京", "深圳", "广州", "杭州", "成都", "苏州", "重庆", "昆明", "武汉", "南京", "西安", "天津",
]
CIUTATS_OEST_PER_DEFECTE = ["chengdu", "chongqing", "kunming", "xian", "xi an", "成都", "重庆", "昆明", "西安"]
# Llocs que no són de la Xina continental encara que el text digui "China"
FORA_CONTINENT = ["hong kong", "taiwan", "taipei", "macau", "macao", "香港", "台湾", "台灣", "澳门"]

PARAULES_FISCAL = [
    "tax", "fiscal", "account", "contable", "contabil", "comptab", "fp a", "financ", "controller",
    "audit", "transfer pricing", "税务", "财务", "会计", "审计",
]

PREFIXOS_NO_DATA = ("Joc, no data", "Perfil, no data", "Zona grisa")


def es_xina_continental(ubicacio):
    text = normalitza(ubicacio)
    if not text:
        return False
    if any(lloc in text for lloc in FORA_CONTINENT):
        return False
    return any(ciutat in text for ciutat in CIUTATS_XINA)


def _punts_sou(oferta, per_defecte):
    # Sou mensual en milers de CNY, com "15-20k" o "15k-20k"; si no n'hi ha, el valor per defecte
    text = f"{oferta.titol} {oferta.condicions} {oferta.descripcio[:3000]}"
    coincidencia = re.search(r"(\d{1,3})\s*k?\s*[-~–]\s*(\d{1,3})\s*k\b", text, flags=re.I)
    if not coincidencia:
        return per_defecte, False
    mensual = int(coincidencia.group(1)) * 1000
    anual = mensual * 12
    trams = [(450000, 20), (350000, 17), (250000, 14), (150000, 11), (70000, 8), (50000, 5)]
    for llindar, punts in trams:
        if anual >= llindar:
            return punts, True
    return 0, True


def _es_feina_fiscal(oferta):
    text = normalitza(oferta.titol)
    for paraula in PARAULES_FISCAL:
        if normalitza(paraula) in text or paraula in oferta.titol:
            return True
    return False


def avalua(oferta, config_permis):
    """Omple oferta.permis (text) i oferta.punts_permis. Fora de la Xina continental queda buit."""
    oferta.permis = ""
    oferta.punts_permis = 0
    if not config_permis or not es_xina_continental(oferta.ubicacio):
        return oferta

    punts_fixos = config_permis.get("punts_fixos", {})
    punts = 0
    for valor in punts_fixos.values():
        punts += int(valor)
    detalls = []

    punts_sou, sou_conegut = _punts_sou(oferta, int(config_permis.get("punts_sou_per_defecte", 8)))
    punts += punts_sou
    if sou_conegut:
        detalls.append(f"sou {punts_sou}")

    ubicacio = normalitza(oferta.ubicacio)
    ciutats_oest = config_permis.get("ciutats_oest", CIUTATS_OEST_PER_DEFECTE)
    a_loest = any(normalitza(ciutat) in ubicacio or ciutat in oferta.ubicacio for ciutat in ciutats_oest)
    if a_loest:
        punts += 10
        detalls.append("oest +10")

    fiscal = _es_feina_fiscal(oferta)
    anys_rellevants = int(config_permis.get("anys_experiencia_fiscal", 0))
    if fiscal and anys_rellevants >= 2:
        punts_experiencia = min(5 + (anys_rellevants - 2), 20)
        punts += punts_experiencia
        detalls.append(f"experiència fiscal +{punts_experiencia}")

    es_dades = not (oferta.motius or "").startswith(PREFIXOS_NO_DATA)
    xangai = "shanghai" in ubicacio or "上海" in oferta.ubicacio

    if punts >= 60:
        via = "B per punts"
        nivell = "Viable"
    elif xangai and es_dades and config_permis.get("grau_stem_top500", False):
        via = "B via STEM de Xangai"
        nivell = "Viable"
    elif fiscal and anys_rellevants >= 2:
        via = "B estàndard (grau + experiència relacionada)"
        nivell = "Viable"
    elif punts >= 55:
        via = "B per punts, just per sota"
        nivell = "Ajustat"
    else:
        via = "cal experiència relacionada o més sou"
        nivell = "Difícil"

    avisos = []
    if oferta.xines == "obligatori":
        avisos.append("xinès obligatori")
    if oferta.tipus == "practiques":
        avisos.append("pràctiques: pregunta si tramiten el visat")

    text = f"{nivell} · {punts} punts · {via}"
    if detalls:
        text = text + " (" + ", ".join(detalls) + ")"
    if avisos:
        text = text + " · " + ", ".join(avisos)
    oferta.permis = text
    oferta.punts_permis = punts
    return oferta


def avalua_totes(ofertes, config_permis):
    for oferta in ofertes:
        avalua(oferta, config_permis)
    return ofertes
