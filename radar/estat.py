"""Memòria entre execucions: ofertes ja vistes, historial complet, informes diaris i recordatoris."""

import csv
import json

from radar.config import CARPETA_DADES, CARPETA_INFORMES

RUTA_VISTES = CARPETA_DADES / "vistes.json"
RUTA_HISTORIAL = CARPETA_DADES / "historial.csv"
RUTA_RECORDATORIS = CARPETA_DADES / "recordatoris_enviats.json"

COLUMNES_HISTORIAL = [
    "data_radar", "estat", "categoria", "compatibilitat", "requisits", "probabilitat", "titol", "empresa",
    "ubicacio", "tipus", "motius", "compte", "quan_aplicar", "data_recordatori", "focus_cv", "condicions",
    "ja_aplicada", "font", "url", "data_publicacio", "avaluat_per", "clau",
]


def _llegeix_json(ruta, per_defecte):
    if not ruta.exists():
        return per_defecte
    return json.loads(ruta.read_text(encoding="utf-8"))


def _escriu_json(ruta, dades):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(dades, ensure_ascii=False, indent=1), encoding="utf-8")


def carrega_vistes():
    # Totes les ofertes vistes des del primer dia (clau -> data): no s'esborren mai
    return _llegeix_json(RUTA_VISTES, {})


def desa_vistes(vistes, noves_claus, avui):
    for clau in noves_claus:
        vistes.setdefault(clau, avui)
    _escriu_json(RUTA_VISTES, dict(sorted(vistes.items())))


def afegeix_historial(ofertes, avui, estat):
    # Una fila per oferta escanejada, també les que no passen el filtre, per poder-ho revisar tot
    CARPETA_DADES.mkdir(parents=True, exist_ok=True)
    nou = not RUTA_HISTORIAL.exists()
    with open(RUTA_HISTORIAL, "a", newline="", encoding="utf-8-sig" if nou else "utf-8") as fitxer:
        escriptor = csv.DictWriter(fitxer, fieldnames=COLUMNES_HISTORIAL, extrasaction="ignore")
        if nou:
            escriptor.writeheader()
        for oferta in ofertes:
            fila = oferta.a_dict()
            fila["data_radar"] = avui
            fila["estat"] = estat
            fila["descripcio"] = ""
            escriptor.writerow(fila)


RUTA_PENDENTS = CARPETA_DADES / "pendents_ia.json"


def carrega_pendents():
    # Ofertes que un dia anterior no va poder avaluar la IA (límit diari o sense crèdit)
    return _llegeix_json(RUTA_PENDENTS, [])


def desa_pendents(ofertes, maxim=400):
    # Límit per si la IA falla molts dies seguits: es guarden les més compatibles
    ordenades = sorted(ofertes, key=lambda oferta: -oferta.compatibilitat)
    _escriu_json(RUTA_PENDENTS, [oferta.a_dict() for oferta in ordenades[:maxim]])


RUTA_EXECUCIONS = CARPETA_DADES / "execucions.json"


def ja_fet_avui(tasca, dia):
    # Evita repetir l'escaneig o el correu si GitHub llança tard una execució programada
    return _llegeix_json(RUTA_EXECUCIONS, {}).get(tasca) == dia


def marca_fet(tasca, dia):
    execucions = _llegeix_json(RUTA_EXECUCIONS, {})
    execucions[tasca] = dia
    _escriu_json(RUTA_EXECUCIONS, execucions)


def ruta_informe_json(dia):
    return CARPETA_INFORMES / f"{dia}.json"


def desa_informe_dia(dia, ofertes, estadistiques):
    # Si s'escaneja dos cops el mateix dia, s'afegeixen les ofertes noves a les d'abans
    ruta = ruta_informe_json(dia)
    anterior = _llegeix_json(ruta, {"ofertes": [], "estadistiques": {}, "execucions": 0})
    # Una oferta que es torna a avaluar (p. ex. una pendent que ara sí que ha passat per la IA)
    # substitueix la versió anterior
    posicio = {}
    for index, element in enumerate(anterior["ofertes"]):
        posicio[element["clau"]] = index
    for oferta in ofertes:
        dades = oferta.a_dict()
        dades["descripcio"] = dades["descripcio"][:500]
        if dades["clau"] in posicio:
            anterior["ofertes"][posicio[dades["clau"]]] = dades
        else:
            posicio[dades["clau"]] = len(anterior["ofertes"])
            anterior["ofertes"].append(dades)
    suma = anterior["estadistiques"]
    for nom, valor in estadistiques.items():
        if isinstance(valor, int):
            suma[nom] = suma.get(nom, 0) + valor
        elif isinstance(valor, list):
            suma[nom] = suma.get(nom, []) + valor
    anterior["execucions"] = anterior.get("execucions", 0) + 1
    _escriu_json(ruta, anterior)


def carrega_informe_dia(dia):
    return _llegeix_json(ruta_informe_json(dia), None)


def recordatoris_pendents(avui):
    # Ofertes "per aplicar més endavant" que ja han arribat a la seva data
    if not RUTA_HISTORIAL.exists():
        return []
    enviats = set(_llegeix_json(RUTA_RECORDATORIS, []))
    pendents = []
    with open(RUTA_HISTORIAL, encoding="utf-8-sig") as fitxer:
        for fila in csv.DictReader(fitxer):
            data = (fila.get("data_recordatori") or "")[:10]
            if fila.get("categoria") == "MES_ENDAVANT" and data and data <= avui and fila["clau"] not in enviats:
                pendents.append(fila)
    return pendents


def marca_recordatoris(claus):
    enviats = _llegeix_json(RUTA_RECORDATORIS, [])
    _escriu_json(RUTA_RECORDATORIS, sorted(set(enviats) | set(claus)))
