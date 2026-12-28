"""Anàlisi de mancances: quins requisits de les ofertes ben prioritzades el candidat no compleix.

S'executa en local després de desxifrar l'estat:
    python -m radar desxifra
    python -m radar mancances --des 2026-12-15 --min-prioritat 60

Llegeix data/historial.csv (les ofertes avaluades amb la llista de requisits) i escriu:
    data/mancances_resum.csv     una fila per categoria de requisit
    data/mancances_parelles.csv  mancances que surten juntes a la mateixa oferta
    data/mancances_ofertes.csv   les ofertes analitzades amb les seves mancances
"""

import csv
import itertools
import json

from radar.avaluacio import CATEGORIES_REQUISIT, corregeix_categoria
from radar.estat import CARPETA_DADES, RUTA_HISTORIAL, migra_historial

PREFIXOS_NO_DATA = ("Joc, no data", "Perfil, no data")


def carrega_ofertes(des, min_prioritat, inclou_descartades, inclou_no_data):
    if not RUTA_HISTORIAL.exists():
        raise SystemExit("No hi ha data/historial.csv: executa primer 'python -m radar desxifra'")
    migra_historial()
    per_clau = {}
    with open(RUTA_HISTORIAL, newline="", encoding="utf-8-sig") as fitxer:
        for fila in csv.DictReader(fitxer):
            if fila.get("estat") != "avaluada" or not fila.get("requisits_oferta"):
                continue
            if des and fila["data_radar"] < des:
                continue
            if not inclou_descartades and fila["categoria"] == "DESCARTADA":
                continue
            if not inclou_no_data and fila["motius"].startswith(PREFIXOS_NO_DATA):
                continue
            if int(fila["compatibilitat"] or 0) < min_prioritat:
                continue
            fila["requisits_oferta"] = json.loads(fila["requisits_oferta"])
            # Les ofertes avaluades abans de la correcció automàtica també es corregeixen aquí
            for requisit in fila["requisits_oferta"]:
                requisit["categoria"] = corregeix_categoria(requisit.get("detall", ""), requisit.get("categoria", "ALTRES"))
            # Si una oferta s'ha avaluat més d'un cop, es queda la darrera avaluació
            per_clau[fila["clau"]] = fila
    return list(per_clau.values())


def mancances_de(fila):
    categories = set()
    for requisit in fila["requisits_oferta"]:
        if requisit["compleix"] in ("no", "parcial"):
            categories.add(requisit["categoria"])
    return sorted(categories)


def resum_per_categoria(ofertes):
    files = []
    total = len(ofertes)
    for categoria, descripcio in CATEGORIES_REQUISIT.items():
        demanen = 0
        obligatori = 0
        compleix = {"si": 0, "parcial": 0, "no": 0, "no_clar": 0}
        pes = 0
        exemples = []
        for fila in ofertes:
            requisits = [requisit for requisit in fila["requisits_oferta"] if requisit["categoria"] == categoria]
            if not requisits:
                continue
            demanen += 1
            if any(requisit["obligatori"] for requisit in requisits):
                obligatori += 1
            # L'estat de l'oferta és el pitjor dels seus requisits d'aquesta categoria
            ordre = ["no", "parcial", "no_clar", "si"]
            pitjor = min((requisit["compleix"] for requisit in requisits), key=ordre.index)
            compleix[pitjor] += 1
            if pitjor in ("no", "parcial"):
                pes += int(fila["compatibilitat"] or 0)
                if len(exemples) < 4:
                    exemples.append(requisits[0]["detall"])
        if demanen == 0:
            continue
        falta = compleix["no"] + compleix["parcial"]
        files.append({
            "categoria": categoria,
            "descripcio": descripcio,
            "ofertes_que_ho_demanen": demanen,
            "pct_ofertes": round(100 * demanen / total, 1),
            "obligatori": obligatori,
            "compleix": compleix["si"],
            "parcial": compleix["parcial"],
            "no_compleix": compleix["no"],
            "no_clar": compleix["no_clar"],
            "ofertes_on_falta": falta,
            "pct_on_falta": round(100 * falta / total, 1),
            "prioritat_acumulada": pes,
            "exemples": " | ".join(exemples),
        })
    files.sort(key=lambda fila: (-fila["ofertes_on_falta"], -fila["prioritat_acumulada"]))
    return files


def parelles(ofertes, minim=2):
    total = len(ofertes)
    comptador = {}
    parells = {}
    for fila in ofertes:
        categories = mancances_de(fila)
        for categoria in categories:
            comptador[categoria] = comptador.get(categoria, 0) + 1
        for parell in itertools.combinations(categories, 2):
            parells[parell] = parells.get(parell, 0) + 1
    files = []
    for (primera, segona), nombre in parells.items():
        if nombre < minim:
            continue
        # Lift > 1: surten juntes més del que tocaria per atzar
        lift = nombre * total / (comptador[primera] * comptador[segona])
        files.append({"mancanca_a": primera, "mancanca_b": segona, "ofertes": nombre, "lift": round(lift, 2)})
    files.sort(key=lambda fila: (-fila["ofertes"], -fila["lift"]))
    return files


def escriu_csv(ruta, files):
    if not files:
        return
    with open(ruta, "w", newline="", encoding="utf-8-sig") as fitxer:
        escriptor = csv.DictWriter(fitxer, fieldnames=list(files[0].keys()))
        escriptor.writeheader()
        escriptor.writerows(files)


def executa(des="", min_prioritat=60, inclou_descartades=False, inclou_no_data=False):
    ofertes = carrega_ofertes(des, min_prioritat, inclou_descartades, inclou_no_data)
    if not ofertes:
        print("Cap oferta amb requisits detallats per a aquests filtres (les anteriors al canvi no en tenen).")
        return
    resum = resum_per_categoria(ofertes)
    parells = parelles(ofertes)

    llista = []
    for fila in sorted(ofertes, key=lambda fila: -int(fila["compatibilitat"] or 0)):
        llista.append({
            "data_radar": fila["data_radar"],
            "prioritat": fila["compatibilitat"],
            "requisits": fila["requisits"],
            "categoria": fila["categoria"],
            "tipus": fila["tipus"],
            "titol": fila["titol"],
            "empresa": fila["empresa"],
            "ubicacio": fila["ubicacio"],
            "anys_experiencia": fila["anys_experiencia"],
            "xines": fila["xines"],
            "mancances": fila["mancances"],
            "url": fila["url"],
        })
    escriu_csv(CARPETA_DADES / "mancances_resum.csv", resum)
    escriu_csv(CARPETA_DADES / "mancances_parelles.csv", parells)
    escriu_csv(CARPETA_DADES / "mancances_ofertes.csv", llista)

    # Resum per pantalla
    anys = {}
    xines = {}
    for fila in ofertes:
        clau_anys = fila["anys_experiencia"] if fila["anys_experiencia"] != "" else "no ho diu"
        anys[clau_anys] = anys.get(clau_anys, 0) + 1
        xines[fila["xines"] or "?"] = xines.get(fila["xines"] or "?", 0) + 1
    print(f"Ofertes analitzades: {len(ofertes)} (prioritat >= {min_prioritat}{', des de ' + des if des else ''})\n")
    print("| Requisit | Ho demanen | Et falta | % on falta |")
    print("|---|---|---|---|")
    for fila in resum:
        print(f"| {fila['descripcio']} | {fila['ofertes_que_ho_demanen']} | {fila['ofertes_on_falta']} | {fila['pct_on_falta']}% |")
    print("\nAnys d'experiència demanats:", dict(sorted(anys.items(), key=lambda element: str(element[0]))))
    print("Xinès:", xines)
    if parells:
        print("\nMancances que surten juntes (lift > 1: més del que tocaria per atzar):")
        for fila in parells[:10]:
            print(f"  {fila['mancanca_a']} + {fila['mancanca_b']}: {fila['ofertes']} ofertes, lift {fila['lift']}")
    print("\nFitxers: data/mancances_resum.csv, data/mancances_parelles.csv, data/mancances_ofertes.csv")
