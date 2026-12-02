# Radar d'ofertes

Cada matí, GitHub Actions recorre portals de feina i webs d'empreses, es queda amb les ofertes
**noves**, les avalua contra un perfil amb Claude i a les **08:00** envia un correu amb cada
oferta classificada, amb el % de **compatibilitat**, el % de **probabilitat de ser acceptat**
i l'enllaç:

| Apartat | Què vol dir |
|---|---|
| 🟢 Aplica-hi ara | Encaix alt i opcions raonables |
| 🔵 Aplicables però secundàries | Té sentit, però encaixa menys o les opcions són baixes |
| 🟠 Per aplicar més endavant | Encara no és el moment; arriba un recordatori el dia indicat |
| 🟡 Pendents d'aclarir | Pot ser bona, però abans cal comprovar alguna cosa |
| ⚪ Descartades | Requisits eliminatoris o fora de les prioritats, amb el motiu |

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

## Ajustar-lo

- **Una empresa nova:** si té portal a Greenhouse, Lever, Ashby, SmartRecruiters o Workday,
  afegeix-la a `portals_empresa` de `config/cerques.yaml` i passa `comprova-portals`. Si no,
  afegeix-la a `empreses_linkedin`.
- **Massa soroll:** paraules a `titol_exclou` o menys termes genèrics a `titol_inclou`.
- **Se'n perd d'interessants:** més termes a `cerques_generals` o més ubicacions.
- **Més criteri:** `ia.model: claude-sonnet-5-5` (més car).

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

## Limitacions

- LinkedIn, Indeed i JobsDB no tenen API pública: JobSpy llegeix les pàgines públiques sense
  iniciar sessió. De vegades bloquegen cerques des de GitHub; el correu ho diu a dalt de tot.
  Les condicions d'ús d'aquests portals no permeten l'extracció automàtica: el volum és petit i
  d'ús personal, però hi ha risc que deixi de funcionar.
- Els portals propis de ByteDance, Tencent o miHoYo (Xina) i els xinesos (Boss直聘, 猎聘)
  demanen sessió: aquestes empreses arriben per LinkedIn.
- La **probabilitat** és una estimació de la IA, no una dada.
- GitHub pot endarrerir uns minuts les execucions programades.
