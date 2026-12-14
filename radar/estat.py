"""Memòria entre execucions: ofertes ja vistes, historial complet, informes diaris i recordatoris."""

import csv
import json

from radar.config import CARPETA_DADES, CARPETA_INFORMES

RUTA_VISTES = CARPETA_DADES / "vistes.json"
RUTA_HISTORIAL = CARPETA_DADES / "historial.csv"
RUTA_RECORDATORIS = CARPETA_DADES / "recordatoris_enviats.json"

RUTA_DESCRIPCIONS = CARPETA_DADES / "descripcions"

COLUMNES_HISTORIAL = [
    "data_radar", "estat", "categoria", "compatibilitat", "requisits", "probabilitat", "titol", "empresa",
    "ubicacio", "tipus", "motius", "compte", "quan_aplicar", "data_recordatori", "focus_cv", "condicions",
    "ja_aplicada", "font", "url", "data_publicacio", "avaluat_per", "clau",
    "porta_xina", "anys_experiencia", "xines", "mancances", "requisits_oferta",
]

# Capçaleres antigues de l'historial: abans del 7-12-2026 no hi havia la columna "requisits", però
# les files noves es van continuar afegint sota la capçalera vella
COLUMNES_V1 = [nom for nom in COLUMNES_HISTORIAL[:22] if nom != "requisits"]
COLUMNES_V2 = COLUMNES_HISTORIAL[:22]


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


def migra_historial():
    # Si la capçalera de l'historial no és l'actual, es reescriu sencer amb les columnes noves.
    # Cada fila es llegeix segons el nombre de camps que té (versions antigues del radar).
    with open(RUTA_HISTORIAL, newline="", encoding="utf-8-sig") as fitxer:
        files = list(csv.reader(fitxer))
    if not files or files[0] == COLUMNES_HISTORIAL:
        return
    capcalera = files[0]
    per_mida = {len(capcalera): capcalera, len(COLUMNES_V1): COLUMNES_V1, len(COLUMNES_V2): COLUMNES_V2}
    noves = []
    descartades = 0
    for fila in files[1:]:
        columnes = per_mida.get(len(fila))
        if columnes is None:
            descartades += 1
            continue
        noves.append(dict(zip(columnes, fila)))
    with open(RUTA_HISTORIAL, "w", newline="", encoding="utf-8-sig") as fitxer:
        escriptor = csv.DictWriter(fitxer, fieldnames=COLUMNES_HISTORIAL, extrasaction="ignore")
        escriptor.writeheader()
        escriptor.writerows(noves)
    print(f"Historial migrat a les columnes noves: {len(noves)} files ({descartades} il·legibles descartades)")


def _text_mancances(oferta):
    # Versió llegible per a Excel: "CLOUD: GCP/BigQuery · BI: Tableau (preferit)"
    parts = []
    for requisit in oferta.mancances:
        text = f"{requisit['categoria']}: {requisit['detall']}"
        if not requisit.get("obligatori", True):
            text = text + " (preferit)"
        if requisit.get("compleix") == "parcial":
            text = text + " (parcial)"
        parts.append(text)
    return " · ".join(parts)


def afegeix_historial(ofertes, avui, estat):
    # Una fila per oferta escanejada, també les que no passen el filtre, per poder-ho revisar tot
    CARPETA_DADES.mkdir(parents=True, exist_ok=True)
    nou = not RUTA_HISTORIAL.exists()
    if not nou:
        migra_historial()
    with open(RUTA_HISTORIAL, "a", newline="", encoding="utf-8-sig" if nou else "utf-8") as fitxer:
        escriptor = csv.DictWriter(fitxer, fieldnames=COLUMNES_HISTORIAL, extrasaction="ignore")
        if nou:
            escriptor.writeheader()
        for oferta in ofertes:
            fila = oferta.a_dict()
            fila["data_radar"] = avui
            fila["estat"] = estat
            fila["descripcio"] = ""
            fila["mancances"] = _text_mancances(oferta)
            if oferta.requisits_oferta:
                fila["requisits_oferta"] = json.dumps(oferta.requisits_oferta, ensure_ascii=False)
            else:
                fila["requisits_oferta"] = ""
            if oferta.anys_experiencia < 0:
                fila["anys_experiencia"] = ""
            escriptor.writerow(fila)


def desa_descripcions(ofertes, avui, maxim_caracters=20000):
    # El text sencer de cada oferta avaluada, un fitxer per dia (JSON per línia). Serveix per
    # tornar a analitzar requisits més endavant sense dependre que l'oferta encara estigui publicada.
    RUTA_DESCRIPCIONS.mkdir(parents=True, exist_ok=True)
    ruta = RUTA_DESCRIPCIONS / f"{avui}.jsonl"
    existents = {}
    if ruta.exists():
        for linia in ruta.read_text(encoding="utf-8").splitlines():
            if linia.strip():
                element = json.loads(linia)
                existents[element["clau"]] = element
    for oferta in ofertes:
        if not oferta.descripcio:
            continue
        existents[oferta.clau] = {
            "clau": oferta.clau,
            "data_radar": avui,
            "titol": oferta.titol,
            "empresa": oferta.empresa,
            "ubicacio": oferta.ubicacio,
            "url": oferta.url,
            "descripcio": oferta.descripcio[:maxim_caracters],
        }
    linies = [json.dumps(element, ensure_ascii=False) for element in existents.values()]
    ruta.write_text("\n".join(linies) + "\n", encoding="utf-8")
    return len(linies)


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
