# Radar d'ofertes

Cada matí, GitHub Actions recorre portals de feina i webs d'empreses, es queda amb les ofertes
**noves**, les avalua contra un perfil amb Claude i a les **08:00** envia un correu amb cada
oferta classificada i l'enllaç. Cada oferta porta tres indicadors:

| Indicador | Què mesura |
|---|---|
| **Prioritats** (0-100) | Encaix amb les prioritats del perfil: tipus de feina, ubicació, feina o pràctiques (el sector hi suma com a màxim 1-2 punts) |
| **Requisits** (0-100) | Fins a quin punt es compleix el que demana l'empresa |
| **Oferta** (%) | Probabilitat estimada de rebre una oferta sòlida (habitualment 1-5 %) |

La recomanació combina els tres:

| Apartat | Què vol dir |
|---|---|
| 🟢 Aplica-hi ara | Encaix alt i opcions raonables |
| 🔵 Aplicables però secundàries | Té sentit, però encaixa menys o les opcions són baixes |
| 🟠 Per aplicar més endavant | Encara no és el moment; arriba un recordatori el dia indicat |
| 🟡 Pendents d'aclarir | Pot ser bona, però abans cal comprovar alguna cosa |
| ⚪ Descartades | No és del món data, requisits eliminatoris o fora de les prioritats, amb el motiu |

Tipus de rol que s'accepten:

| Tipus | Com es tracta |
|---|---|
| Rol de dades | Avaluació normal |
| Zona grisa (quantitatiu amb part de dades) | Secundària si Requisits ≥ 70 (o ≥ 60 amb porta a la Xina alta); Prioritats màx. 50 |
| Empresa de videojocs, rol no de dades | Igual que la zona grisa |
| Rol no de dades que encaixa amb el perfil (mercat d'Espanya i Llatinoamèrica, finances i fiscalitat internacionals, administració o comptabilitat en empreses molt vinculades a la Xina) | Prioritats màx. 60; Aplica si és a la Xina, Requisits ≥ 70 i Oferta ≥ 3 %; Secundària si Requisits ≥ 60 |
| La resta | Descartada |

A les ofertes dubtoses o amb números baixos, el radar diu si són una bona **🇨🇳 porta d'entrada**
a una feina de dades a la Xina (Alta, Mitjana o Baixa) i les ordena una mica més amunt si ho són.

```
06:27  1 · Escaneig     LinkedIn · Indeed · JobsDB HK · JobStreet SG · Adzuna
                        Workday · SmartRecruiters · Greenhouse · LinkedIn per empresa
                          → duplicats → ja vistes? → filtre → descripcions → Claude
08:00  2 · Correu       correu amb l'informe del dia
```

## Privadesa: repositori públic, dades xifrades

El repositori és públic (així GitHub Actions no té límit de minuts), però les dades personals
no s'hi veuen mai:

| Què | On és |
|---|---|
| Perfil del candidat | Secret `PERFIL_CANDIDAT` (en local, `config/perfil.md`, ignorat per git) |
| Adreça de correu | Secret `CORREU_DESTI` |
| Historial, ofertes vistes, informes | `estat/estat.bin`, xifrat amb el secret `RADAR_CLAU` |
| Text sencer de les ofertes avaluades | `estat/descripcions/AAAA-MM-DD.bin`, un fitxer xifrat per dia |
| Resum de cada execució a GitHub | Només xifres (quantes ofertes per apartat) |

`config/perfil_exemple.md` és un perfil d'exemple anònim amb l'estructura que cal seguir.

## Posada en marxa

1. Crea el repositori públic i puja-hi aquests fitxers (comprova amb `git status` que
   `config/perfil.md`, `data/` i `informes/` **no** hi surten).
2. A *Settings → Secrets and variables → Actions → New repository secret*, afegeix:

   | Secret | Valor |
   |---|---|
   | `PERFIL_CANDIDAT` | Tot el text de `config/perfil.md` (copiar i enganxar) |
   | `CORREU_DESTI` | L'adreça on vols rebre el correu |
   | `RESEND_API_KEY` | API key de resend.com (compte creat amb la mateixa adreça de `CORREU_DESTI`) |
   | `RADAR_CLAU` | Una contrasenya llarga inventada (20+ caràcters). Desa-la també al teu gestor de contrasenyes: sense ella no es pot llegir l'historial |
   | `ANTHROPIC_API_KEY` | Clau de console.anthropic.com (cal crèdit) |
   | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Opcional, de developer.adzuna.com |

3. *Actions → 1 · Escaneig d'ofertes → Run workflow*: primer **prova** (arriba un correu
   "[PROVA]"), després **comprova-portals** (taula de fonts que responen) i finalment
   **escaneja**. Quan acabi, *2 · Correu diari → Run workflow*.

Quan canviïs el perfil, actualitza `config/perfil.md` en local i torna a enganxar-lo al secret
`PERFIL_CANDIDAT`.

## Rellotge puntual (cron-job.org)

Les execucions programades de GitHub poden arribar amb hores de retard. Per això l'hora bona
la marca [cron-job.org](https://cron-job.org), que llança els workflows per l'API de GitHub.
Les hores programades als workflows queden de reserva: si l'escaneig o el correu d'avui ja
s'han fet, no fan res.

1. Token de GitHub: *Settings (del compte) → Developer settings → Fine-grained tokens →
   Generate new token*, només per al repositori `radar-ofertes`, amb el permís
   **Actions: Read and write**.
2. A cron-job.org, dues tasques (zona horària Europe/Madrid), totes dues amb mètode `POST`,
   capçaleres `Authorization: Bearer EL_TEU_TOKEN`, `Accept: application/vnd.github+json` i
   `X-GitHub-Api-Version: 2022-11-28`:

   | Tasca | Hora | URL | Cos |
   |---|---|---|---|
   | Escaneig | 06:00 | `https://api.github.com/repos/USUARI/radar-ofertes/actions/workflows/escaneig.yml/dispatches` | `{"ref":"main","inputs":{"mode":"escaneja"}}` |
   | Correu | 07:50 | `https://api.github.com/repos/USUARI/radar-ofertes/actions/workflows/correu.yml/dispatches` | `{"ref":"main"}` |

   El "Test run" ha de tornar **204**.

## Ajustar-lo

- **Una empresa nova:** si té portal a Greenhouse, Lever, Ashby, SmartRecruiters o Workday,
  afegeix-la a `portals_empresa` de `config/cerques.yaml` i passa `comprova-portals`. Si no,
  afegeix-la a `empreses_linkedin`.
- **Massa soroll:** paraules a `titol_exclou` o menys termes genèrics a `titol_inclou`.
- **Se'n perd d'interessants:** més termes a `cerques_generals` o més ubicacions.
- **Més criteri:** `ia.model: claude-sonnet-5-5` (més car).
- **Permís de treball (🛂):** per a cada oferta a la Xina continental, `radar/permis.py` calcula
  els punts del barem nacional (60 = categoria B) i diu si és *Viable*, *Ajustat* o *Difícil*.
  Compta +10 a les ciutats de l'oest (Chengdu, Chongqing, Kunming, Xi'an), la via STEM de Xangai
  i l'experiència fiscal en feines fiscals o comptables. Els valors del candidat (HSK, títol,
  anys) són a la secció `permis` de `config/cerques.yaml`: actualitza'ls quan canviïn.
- **Llista de vigilància (👀):** les ofertes no descartades de les empreses de `vigilancia`
  surten al principi del correu.
- **Ofertes antigues:** `filtres.dies_maxims_antiguitat` (30 per defecte) deixa fora les ofertes
  publicades fa més dies.
- **Ordre dins de cada apartat:** a més dels tres indicadors, puja un 15% si és una porta
  d'entrada (pràctiques, programa de graduats o 0-1 anys d'experiència), un 10% si el permís és
  viable i baixa un 20% si és difícil.
- **Categories dels requisits:** `corregeix_categoria` (a `radar/avaluacio.py`) corregeix per
  paraules clau les categories que la IA classifica malament (Tableau → BI, BigQuery → CLOUD...).
  També s'aplica a l'historial quan passes `mancances`.

## Executar-lo en local

```bash
pip install -r requirements.txt
python -m radar prova --sense-ia     # ofertes d'exemple, desa prova_correu.html
python -m radar comprova-portals     # quines fonts responen
```

Per llegir l'historial complet en local (`data/historial.csv`, s'obre amb Excel):

```bash
git pull
set RADAR_CLAU=la-teva-clau          # Windows (cmd); a PowerShell: $env:RADAR_CLAU="..."
python -m radar desxifra
```

## Anàlisi de mancances

Per a cada oferta, la IA també llista els requisits que demana (en categories fixes: experiència,
sector, cloud, BI, IA generativa, xinès...) i si el perfil els compleix, a més dels anys
d'experiència mínims i si el xinès és obligatori. Tot queda a l'historial, i el text sencer de
l'oferta es desa per si cal tornar-la a analitzar. Per veure quines mancances es repeteixen:

```
python -m radar desxifra
python -m radar mancances --des 2026-12-15 --min-prioritat 60
```

Escriu `data/mancances_resum.csv`, `data/mancances_parelles.csv` (mancances que surten juntes)
i `data/mancances_ofertes.csv`.

## Limitacions

- LinkedIn, Indeed i JobsDB no tenen API pública: JobSpy llegeix les pàgines públiques sense
  iniciar sessió. De vegades bloquegen cerques des de GitHub; el correu ho diu a dalt de tot.
  Les condicions d'ús d'aquests portals no permeten l'extracció automàtica: el volum és petit i
  d'ús personal, però hi ha risc que deixi de funcionar.
- Els portals propis de ByteDance, Tencent o miHoYo (Xina) i els xinesos (Boss直聘, 猎聘)
  demanen sessió: aquestes empreses arriben per LinkedIn.
- La **probabilitat** és una estimació de la IA, no una dada.
- GitHub pot endarrerir uns minuts les execucions programades.
