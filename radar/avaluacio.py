"""Avaluació de cada oferta contra el perfil: amb Claude (si hi ha clau) o amb una heurística."""

import logging
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from radar.filtres import es_massa_senior
from radar.model import CATEGORIES, normalitza, neteja_empresa

log = logging.getLogger(__name__)

MODEL_PER_DEFECTE = "claude-haiku-5-5"
MAX_CARACTERS_DESCRIPCIO = 9000

# Categories fixes dels requisits de l'oferta: permeten comptar quines mancances es repeteixen
CATEGORIES_REQUISIT = {
    "EXPERIENCIA": "Anys d'experiència professional",
    "SECTOR": "Experiència en un sector concret (finances, retail, jocs, farmacèutica...)",
    "TITOL": "Nivell d'estudis (grau, màster acabat, doctorat)",
    "COHORT": "Finestra de graduació, estar matriculat o programa de campus",
    "XINES": "Xinès / mandarí",
    "ALTRES_IDIOMES": "Altres idiomes (anglès, cantonès, coreà...)",
    "PYTHON": "Python",
    "R": "R",
    "SQL": "SQL",
    "ALTRES_LLENGUATGES": "Altres llenguatges (C/C++, Java, Scala, SAS, MATLAB...)",
    "ESTADISTICA": "Estadística i modelització",
    "EXPERIMENTACIO": "A/B testing i inferència causal",
    "SERIES_TEMPORALS": "Sèries temporals i predicció",
    "ML": "Machine learning clàssic",
    "DEEP_LEARNING": "Deep learning (PyTorch, TensorFlow), visió per computador",
    "NLP": "NLP",
    "GENAI_LLM": "IA generativa, LLM, RAG, agents",
    "BI": "BI i visualització (Power BI, Tableau, Looker, Qlik)",
    "EXCEL": "Excel avançat",
    "CLOUD": "Cloud (AWS, GCP, Azure, BigQuery, Snowflake)",
    "BIG_DATA": "Big data (Spark, Hadoop, Databricks, Hive)",
    "ENGINYERIA_DADES": "Enginyeria de dades (ETL, dbt, Airflow, pipelines)",
    "MLOPS": "Desplegament i MLOps (Docker, Kubernetes, APIs, CI/CD)",
    "SOFTWARE": "Enginyeria de software (OOP, Git, tests)",
    "COMUNICACIO": "Comunicació amb negoci i stakeholders",
    "GESTIO": "Gestió d'equips o de projectes",
    "RECERCA": "Publicacions o experiència de recerca",
    "DISPONIBILITAT": "Data d'incorporació, durada o dedicació",
    "PERMIS_TREBALL": "Permís de treball o nacionalitat",
    "ALTRES": "Altres",
}

INSTRUCCIONS = """Ets l'assessor de carrera del candidat descrit més avall. Cada dia reps ofertes
de feina noves i has de decidir què n'ha de fer. Avui és {avui}.

Per a cada oferta dona tres indicadors independents, de 0 a 100:
- prioritats: com encaixa l'oferta amb les PRIORITATS del candidat. El que pesa és el TIPUS DE
  FEINA (rol de dades, vegeu la regla de sota), la ubicació segons el seu ordre, feina o
  pràctiques i la possibilitat de contracte. El sector i l'empresa gairebé no compten: una
  empresa de videojocs pot sumar com a màxim 1-2 punts respecte a una de finances o d'un altre
  sector amb el mateix rol i la mateixa ubicació. No té en compte si compleix els requisits:
  una pràctica de data scientist a Shanghai té prioritats molt altes encara que demani coses
  que no té.
- requisits: fins a quin punt COMPLEIX els requisits que demana l'empresa (formació, anys
  d'experiència, eines, idiomes, permís de treball, data de graduació). 100 = els compleix tots;
  els "nice to have" pesen poc; un requisit eliminatori que no compleix el deixa per sota de 40.
- probabilitat: probabilitat que, si hi aplica, acabi rebent l'oferta de feina (ser
  l'escollit), no només que el cridin a entrevista. Parteix de la realitat de les candidatures
  en línia, on la gran majoria de candidats no reben oferta:
    · cas habitual: 1-5%
    · encaix excel·lent, empresa poc coneguda o poca competència: 5-10%
    · grans tecnològiques, videojocs coneguts o banca/quant, sobretot a l'estranger amb visat: 1-3%
    · gairebé mai per sobre del 15%, i mai per sobre del 25%.
  Ajusta-ho segons visat, idiomes, anys d'experiència i si és pràctica o feina.

REGLA PRÈVIA, OBLIGATÒRIA: primer decideix de quin TIPUS DE ROL és l'oferta.
A) ROL DE DADES: el gruix del dia a dia és treballar amb dades (data scientist, data analyst,
   estadístic/bioestadístic, ML/IA engineer, analytics o BI, data engineer, recerca
   quantitativa o de dades). S'avalua amb les regles normals de sota.
B) ZONA GRISA: no és un rol de dades, però és una feina quantitativa o d'anàlisi amb una part
   de dades clara (mesura de rendiment o risc d'inversions, reporting de KPI, control
   financer amb Excel avançat, automatització de processos amb Python, anàlisi de negoci amb
   números...). Comença "motius" amb "Zona grisa:" i explica quina part és de dades.
C) EMPRESA DE VIDEOJOCS, ROL NO DE DADES: feina en una empresa de jocs que no és de dades però
   que el candidat pot fer amb el seu perfil (analista de producte, mercat o competència,
   estratègia, user research, live ops, operacions, economia del joc...). Comença "motius"
   amb "Joc, no data:".
D) ROL NO DE DADES QUE ENCAIXA AMB EL PERFIL: feina que no és de dades però on el candidat
   aporta alguna cosa difícil de trobar, i que sap fer:
   · MERCAT HISPANOPARLANT: rols d'anàlisi o de negoci per al mercat d'Espanya o de
     Llatinoamèrica, sobretot en empreses xineses o a la Xina (analista de mercat, de negoci,
     de creixement, de preus o de risc; operacions internacionals amb una part d'anàlisi clara;
     estudis de client), on el castellà o el català són un requisit o un avantatge.
   · FINANCES I FISCALITAT INTERNACIONALS: analista financer, FP&A, fiscalitat o control per a
     empreses xineses que operen a Espanya o Llatinoamèrica, o en equips internacionals vinculats
     a la Xina, on compten els seus anys d'assessoria fiscal i comptable a Espanya.
   · ADMINISTRACIÓ, COMPTABILITAT I FISCALITAT AMB VINCLE DIRECTE AMB LA XINA: feines
     administratives, de comptabilitat (també internacional), de fiscalitat internacional, de
     comerç exterior o d'importació i exportació, en empreses molt directament encarades a la
     Xina: empreses xineses a Espanya, empreses espanyoles que compren o venen a la Xina, o
     feines a la Xina. Aquí sí que té experiència real (7 anys d'administració, comptabilitat i
     fiscalitat a Espanya). El vincle amb la Xina ha de ser clar a l'oferta (empresa xinesa,
     clients o proveïdors xinesos, mandarí valorat...); si no, és tipus E.
   Comença "motius" amb "Perfil, no data:" i explica què hi aporta.
E) LA RESTA (atenció al client, vendes, administració, comptabilitat o assessoria fiscal sense
   vincle internacional ni amb la Xina, consultoria sense dades, robòtica o hardware,
   programació general, art, disseny de jocs, docència d'idiomes...): DESCARTADA amb prioritats
   per sota de 30 i "no encaixa amb el perfil" a motius, encara que el títol digui "analyst" o "AI".
Per als tipus B i C: prioritats com a màxim 50. Són SECUNDARIA si requisits >= 70, o si
requisits >= 60 i la porta d'entrada a la Xina és "Alta"; si no, DESCARTADA.
Per al tipus D: prioritats com a màxim 60. És APLICA si la feina és a la Xina continental,
requisits >= 70 i probabilitat >= 3; SECUNDARIA si requisits >= 60; si no, DESCARTADA.
Aquesta regla mana sobre el perfil.

PORTA D'ENTRADA A LA XINA (camp porta_xina): l'objectiu del candidat és acabar treballant a la
Xina continental en un rol de dades. Omple porta_xina sempre que l'oferta sigui de tipus B, C o D,
SECUNDARIA o ACLARIR, o tingui prioritats < 60 o probabilitat <= 2; en la resta és opcional.
Escriu "Alta — ...", "Mitjana — ..." o "Baixa — ..." amb el motiu en una frase. Valora:
oficines o equips de l'empresa a la Xina i mobilitat interna; si l'experiència és valorada
per les empreses que contracten a la Xina; si la feina toca el mercat, clients o equips xinesos;
patrocini de visat o reubicació; i si construeix l'experiència en dades que li falta (els
permisos de treball xinesos solen demanar experiència laboral rellevant). Per a ofertes que ja
són a la Xina, digues si és un bon primer pas per arribar després a un rol de dades millor.


Fes servir els tres indicadors junts per triar la categoria:
- APLICA: prioritats >= 60, requisits >= 60 i probabilitat >= 3. També si prioritats >= 80,
  requisits >= 50 i probabilitat >= 2 (una oportunitat molt prioritària on val la pena provar-ho).
- SECUNDARIA: requisits >= 50, però prioritats per sota de 60 o probabilitat de 1-2.
- DESCARTADA: requisits per sota de 40, o prioritats per sota de 30.
- MES_ENDAVANT i ACLARIR segons les definicions de sota, independentment dels números.
A "motius" explica breument d'on surten els tres números.

Classifica-la en una categoria:
- APLICA: encaix bo i opcions raonables d'entrar. Ha d'aplicar ara.
- SECUNDARIA: es pot aplicar i té sentit, però encaixa menys amb les prioritats (rol o
  ubicació menys prioritaris) o les opcions són baixes. Aplicar si té temps.
- MES_ENDAVANT: interessant però encara no és el moment (p. ex. pràctiques d'estiu 2027 o
  programes de graduats que obren més tard). Indica a quan_aplicar quan, i a
  data_recordatori una data AAAA-MM-DD per recordar-li-ho.
- ACLARIR: podria ser bona però hi ha un dubte clau que cal comprovar abans (data de
  graduació exigida, si accepta estudiants de màster en línia, si el xinès és obligatori o
  només un plus quan no queda clar...). Explica exactament què ha d'aclarir a "compte".
  El visat, per si sol, NO és motiu d'ACLARIR (vegeu el perfil).
- DESCARTADA: no té sentit aplicar-hi (no és del món data, ni zona grisa, ni un rol que encaixi
  amb el perfil; requisits eliminatoris o fora de les prioritats).

Segueix estrictament les prioritats, regles i requisits del perfil (ubicacions per ordre,
pràctiques, idiomes, visat, experiència). Si el perfil i aquestes instruccions discrepen, mana
el perfil, excepte en dues coses: la regla prèvia dels tipus de rol i el pes màxim d'1-2 punts del sector.

A "condicions" escriu, només si l'oferta ho diu explícitament, les condicions laborals
especialment bones: patrocini de visat, reubicació, allotjament o ajuda per a l'habitatge,
bon sou (si en dona xifres), teletreball, contracte posterior a les pràctiques, formació...
Si no n'hi ha cap de destacable, deixa-ho buit.

REQUISITS DE L'OFERTA (camp requisits_oferta): llista cada requisit que l'oferta demana
explícitament, obligatori o preferit, fins a 12, un per element, amb:
- categoria: una de les categories fixes (tria la més concreta; ALTRES només si cap encaixa).
- detall: el requisit tal com el demana l'oferta, curt (p. ex. "3+ anys en data science",
  "Tableau o Power BI", "mandarí fluid", "graduats 2027").
- obligatori: true si és un requisit; false si és un "nice to have", "preferred" o "plus".
- compleix: "si", "parcial", "no" o "no_clar", comparant-ho amb el perfil del candidat.
  Fes servir "no_clar" quan el perfil no permet saber-ho.
No hi posis el que l'oferta no demana, ni els riscos que dedueixes tu (aquests van a "compte").
Si l'oferta no té descripció, deixa la llista buida.
anys_experiencia: els anys mínims d'experiència professional que demana (0 si diu que no en cal;
-1 si no ho diu). xines: "obligatori" si demana xinès fluid o natiu com a requisit, "plus" si
només el valora, "no_esmentat" si no en parla.

Escriu motius, compte, condicions i porta_xina en català, breus i concrets (màxim 2 frases cada camp).

=== PERFIL DEL CANDIDAT ===
"""

EINA = {
    "name": "registra_avaluacio",
    "description": "Registra l'avaluació d'una oferta de feina per al candidat.",
    "input_schema": {
        "type": "object",
        "properties": {
            "categoria": {"type": "string", "enum": CATEGORIES},
            "prioritats": {"type": "integer", "minimum": 0, "maximum": 100, "description": "Encaix amb les prioritats del candidat"},
            "requisits": {"type": "integer", "minimum": 0, "maximum": 100, "description": "Compliment dels requisits de l'empresa"},
            "probabilitat": {"type": "integer", "minimum": 0, "maximum": 100},
            "tipus": {"type": "string", "enum": ["feina", "graduate", "practiques", "altres"]},
            "motius": {"type": "string", "description": "Per què encaixa o no (català, breu)"},
            "compte": {
                "type": "string",
                "description": "Riscos o requisits a vigilar; si la categoria és ACLARIR, què cal comprovar exactament",
            },
            "quan_aplicar": {"type": "string", "description": "Només per a MES_ENDAVANT: quan i per què esperar"},
            "data_recordatori": {"type": "string", "description": "Només per a MES_ENDAVANT: data AAAA-MM-DD"},
            "condicions": {
                "type": "string",
                "description": "Condicions laborals especialment bones que l'oferta esmenta (visat, allotjament, sou, remot...); buit si no n'hi ha",
            },
            "porta_xina": {
                "type": "string",
                "description": "Si és bona porta d'entrada a una feina de dades a la Xina: 'Alta — ...', 'Mitjana — ...' o 'Baixa — ...'",
            },
            "focus_cv": {
                "type": "string",
                "description": "Quin CV fer servir o què destacar (p. ex. 'Bioestadística', 'ML/IA', 'Analista de dades', 'Quant')",
            },
            "requisits_oferta": {
                "type": "array",
                "maxItems": 12,
                "description": "Requisits explícits de l'oferta, un per element; buit si no té descripció",
                "items": {
                    "type": "object",
                    "properties": {
                        "categoria": {"type": "string", "enum": list(CATEGORIES_REQUISIT)},
                        "detall": {"type": "string"},
                        "obligatori": {"type": "boolean"},
                        "compleix": {"type": "string", "enum": ["si", "parcial", "no", "no_clar"]},
                    },
                    "required": ["categoria", "detall", "obligatori", "compleix"],
                },
            },
            "anys_experiencia": {
                "type": "integer",
                "minimum": -1,
                "maximum": 20,
                "description": "Anys mínims d'experiència que demana (0 si no en cal, -1 si no ho diu)",
            },
            "xines": {"type": "string", "enum": ["obligatori", "plus", "no_esmentat"]},
        },
        "required": [
            "categoria", "prioritats", "requisits", "probabilitat", "tipus", "motius", "compte", "focus_cv",
            "requisits_oferta", "anys_experiencia", "xines",
        ],
    },
}


def _text_oferta(oferta):
    descripcio = (oferta.descripcio or "(sense descripció)")[:MAX_CARACTERS_DESCRIPCIO]
    return (
        f"Títol: {oferta.titol}\n"
        f"Empresa: {oferta.empresa}\n"
        f"Ubicació: {oferta.ubicacio}{' (remot)' if oferta.remot else ''}\n"
        f"Publicada: {oferta.data_publicacio or 'desconegut'}\n"
        f"Font: {oferta.font}\n\n"
        f"Descripció:\n{descripcio}"
    )


# Correcció de categories per paraules clau: la IA s'equivoca en ~13% dels requisits (dec. 2026).
# Cada regla: (categoria correcta, patró sobre el detall, categories que pot corregir).
# Només corregeix des de categories genèriques o properes, mai des d'una categoria concreta encertada.
GENERIQUES = {"ALTRES", "ML", "ESTADISTICA", "SOFTWARE", "COMUNICACIO"}
REGLES_CATEGORIA = [
    ("BI", r"power ?bi|tableau|looker|qlik|superset|metabase", GENERIQUES | {"EXCEL"}),
    ("CLOUD", r"\baws\b|\bgcp\b|azure|bigquery|snowflake|redshift|google cloud", GENERIQUES | {"BIG_DATA", "ENGINYERIA_DADES"}),
    ("BIG_DATA", r"spark|hadoop|databricks|\bhive\b|flink|kafka", GENERIQUES | {"ENGINYERIA_DADES"}),
    ("ENGINYERIA_DADES", r"airflow|\bdbt\b|\betl\b|\belt\b|pipeline|data warehouse|data lake", GENERIQUES),
    ("MLOPS", r"docker|kubernetes|ci ?/ ?cd|mlops|\bapi\b|deploy", GENERIQUES),
    ("GENAI_LLM", r"\bllm|\brag\b|generative|genai|gpt|agents?\b|prompt", GENERIQUES | {"NLP", "DEEP_LEARNING"}),
    ("DEEP_LEARNING", r"pytorch|tensorflow|keras|deep learning|computer vision|\bcnn\b", GENERIQUES),
    ("EXPERIMENTACIO", r"a ?/ ?b|ab test|experiment|causal", GENERIQUES),
    ("SERIES_TEMPORALS", r"time series|forecast|sèries temporals|series temporales|预测", GENERIQUES),
    ("SQL", r"\bsql\b|mysql|postgres", GENERIQUES),
    ("PYTHON", r"\bpython\b|pandas|numpy|scikit", GENERIQUES),
    ("R", r"\br\b(?! ?&)|rstudio|tidyverse|shiny", GENERIQUES),
    ("EXCEL", r"\bexcel\b|vba|pivot", GENERIQUES),
    ("XINES", r"mandarin|chinese|中文|普通话|汉语|\bhsk\b|xinès|chino", {"ALTRES", "ALTRES_IDIOMES"}),
    ("EXPERIENCIA", r"\d+\s*\+?\s*(years?|anys|años|yrs)|\d+\s*年", {"ALTRES"}),
]


def corregeix_categoria(detall, categoria):
    # Torna la categoria corregida segons les paraules clau del detall, o la mateixa si no cal
    import re

    text = str(detall or "").lower()
    for nova, patro, corregibles in REGLES_CATEGORIA:
        if nova == categoria:
            return categoria
        if categoria in corregibles and re.search(patro, text):
            return nova
    return categoria


def neteja_requisits(llista):
    # La IA pot tornar algun element incomplet: es normalitza perquè l'anàlisi no falli
    resultat = []
    if not isinstance(llista, list):
        return resultat
    for element in llista:
        if not isinstance(element, dict):
            continue
        categoria = element.get("categoria")
        if categoria not in CATEGORIES_REQUISIT:
            categoria = "ALTRES"
        categoria = corregeix_categoria(element.get("detall", ""), categoria)
        compleix = element.get("compleix")
        if compleix not in ("si", "parcial", "no", "no_clar"):
            compleix = "no_clar"
        resultat.append({
            "categoria": categoria,
            "detall": str(element.get("detall", ""))[:150],
            "obligatori": bool(element.get("obligatori", True)),
            "compleix": compleix,
        })
    return resultat


def avalua_amb_ia(ofertes, perfil, model=None):
    import anthropic

    client = anthropic.Anthropic()
    model = model or os.environ.get("MODEL_IA") or MODEL_PER_DEFECTE
    avui = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
    # El perfil va al system amb memòria cau: és igual per a totes les ofertes del dia
    sistema = [
        {
            "type": "text",
            "text": INSTRUCCIONS.format(avui=avui) + perfil,
            "cache_control": {"type": "ephemeral"},
        }
    ]

    fallades_seguides = 0
    ultim_error = ""
    for numero, oferta in enumerate(ofertes, start=1):
        log.info("IA %d/%d: %s - %s", numero, len(ofertes), oferta.empresa, oferta.titol)
        avaluada = False
        for intent in range(3):
            try:
                resposta = client.messages.create(
                    model=model,
                    max_tokens=1600,
                    system=sistema,
                    tools=[EINA],
                    tool_choice={"type": "tool", "name": EINA["name"]},
                    messages=[{"role": "user", "content": _text_oferta(oferta)}],
                )
                resultat = None
                for bloc in resposta.content:
                    if bloc.type == "tool_use":
                        resultat = bloc.input
                if resultat is None or resultat.get("categoria") not in CATEGORIES:
                    raise ValueError("la resposta no conté una avaluació vàlida")
                oferta.categoria = resultat["categoria"]
                oferta.compatibilitat = int(resultat["prioritats"])
                oferta.requisits = int(resultat["requisits"])
                oferta.probabilitat = int(resultat["probabilitat"])
                oferta.tipus = resultat.get("tipus", "")
                oferta.motius = resultat.get("motius", "")
                oferta.compte = resultat.get("compte", "")
                oferta.quan_aplicar = resultat.get("quan_aplicar", "")
                oferta.data_recordatori = (resultat.get("data_recordatori") or "")[:10]
                oferta.focus_cv = resultat.get("focus_cv", "")
                oferta.condicions = resultat.get("condicions", "") or ""
                oferta.porta_xina = resultat.get("porta_xina", "") or ""
                oferta.requisits_oferta = neteja_requisits(resultat.get("requisits_oferta"))
                anys = resultat.get("anys_experiencia")
                if isinstance(anys, int):
                    oferta.anys_experiencia = anys
                else:
                    oferta.anys_experiencia = -1
                oferta.xines = resultat.get("xines", "") or ""
                oferta.avaluat_per = model
                avaluada = True
                break
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
                return f"IA aturada: la clau d'Anthropic no és vàlida o no té permisos ({error.status_code})"
            except anthropic.NotFoundError:
                return f"IA aturada: el model '{model}' no existeix; revisa ia.model a config/cerques.yaml"
            except anthropic.BadRequestError as error:
                # Sense saldo no té sentit continuar: la resta d'ofertes es queden amb l'heurística
                if "credit" in str(error).lower():
                    return "IA aturada: el compte d'Anthropic no té crèdit (afegeix fons a la Console)"
                ultim_error = str(error)
                log.warning("  error de la IA: %s", error)
                break
            except Exception as error:
                ultim_error = str(error)
                log.warning("  error de la IA (intent %d): %s", intent + 1, error)
                time.sleep(5 * (intent + 1))

        # Si falla diverses ofertes seguides, el problema és general: s'atura per no perdre temps
        if avaluada:
            fallades_seguides = 0
        else:
            fallades_seguides += 1
            log.warning("  es manté l'avaluació heurística")
            if fallades_seguides >= 3:
                return f"IA aturada després de 3 errors seguits: {ultim_error[:200]}"
    return ""


def avalua_amb_heuristica(ofertes, config_heuristica):
    positives = config_heuristica.get("paraules_positives", {})
    negatives = config_heuristica.get("paraules_negatives", {})
    empreses = [neteja_empresa(nom) for nom in config_heuristica.get("empreses_objectiu", [])]
    ubicacions = config_heuristica.get("ubicacions_preferides", {})

    for oferta in ofertes:
        text = " " + normalitza(oferta.titol + " " + oferta.descripcio) + " "
        titol = " " + normalitza(oferta.titol) + " "
        punts = 40
        encerts = []
        alertes = []
        for paraula, pes in positives.items():
            if " " + normalitza(paraula) + " " in text:
                punts += pes
                encerts.append(paraula)
        # Les alertes (idioma, doctorat, nacionalitat...) són requisits, no prioritats
        for paraula, pes in negatives.items():
            if " " + normalitza(paraula) + " " in text:
                alertes.append(paraula)
        empresa = neteja_empresa(oferta.empresa)
        # L'empresa o el sector gairebé no compten: el que pesa és el rol i la ubicació
        if any(objectiu and objectiu in empresa for objectiu in empreses):
            punts += config_heuristica.get("pes_empresa_objectiu", 2)
            encerts.append("empresa objectiu")
        ubicacio = normalitza(oferta.ubicacio)
        for lloc, pes in ubicacions.items():
            if normalitza(lloc) in ubicacio:
                punts += pes
                break
        if es_massa_senior(oferta.descripcio):
            alertes.append("molts anys d'experiència")

        if " intern " in titol or " internship " in titol or "实习" in titol:
            oferta.tipus = "practiques"
        elif " graduate " in titol or " new grad " in titol or "校招" in titol:
            oferta.tipus = "graduate"
        else:
            oferta.tipus = "feina"

        oferta.compatibilitat = max(0, min(100, punts))
        # Requisits: es parteix d'un encaix raonable i cada alerta n'hi treu
        requisits = 70
        for paraula, pes in negatives.items():
            if " " + normalitza(paraula) + " " in text:
                requisits -= pes
        if es_massa_senior(oferta.descripcio):
            requisits -= 30
        oferta.requisits = max(0, min(100, requisits))
        # Sense IA no hi ha manera seriosa d'estimar la probabilitat: es deixa a 0 i el correu ho indica
        oferta.probabilitat = 0
        if oferta.requisits < 40:
            oferta.categoria = "DESCARTADA"
        elif oferta.compatibilitat >= 75:
            oferta.categoria = "APLICA"
        elif oferta.compatibilitat >= 60:
            oferta.categoria = "SECUNDARIA"
        elif oferta.compatibilitat >= 45:
            oferta.categoria = "ACLARIR"
        else:
            oferta.categoria = "DESCARTADA"
        oferta.motius = "Paraules clau: " + (", ".join(encerts[:8]) if encerts else "cap destacada")
        condicions = []
        for paraula, etiqueta in [
            ("visa sponsorship", "patrocini de visat"),
            ("work visa", "visat de treball"),
            ("relocation", "ajuda de reubicació"),
            ("housing", "ajuda per a l'habitatge"),
            ("accommodation", "allotjament"),
            ("remote", "teletreball"),
            ("hybrid", "híbrid"),
            ("return offer", "possible contracte després"),
            ("full time conversion", "possible contracte després"),
        ]:
            if " " + paraula + " " in text and etiqueta not in condicions:
                condicions.append(etiqueta)
        oferta.condicions = ", ".join(condicions)
        oferta.compte = ""
        if alertes:
            oferta.compte = "Alertes: " + ", ".join(alertes)
        oferta.avaluat_per = "heuristica"
    return ofertes
