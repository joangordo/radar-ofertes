"""Enviament del resum diari. Es fa servir el primer mètode que estigui configurat:

1. Resend (secret RESEND_API_KEY): correu HTML, sense Gmail. Compte gratuït a resend.com.
2. SMTP (secrets SMTP_USUARI i SMTP_CONTRASENYA): qualsevol servidor de correu, p. ex. Gmail.
3. Issue de GitHub (variable ENVIA_PER_ISSUE=1): només per a repositoris privats, perquè
   en un repositori públic la issue amb l'informe la pot llegir tothom.
"""

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

log = logging.getLogger(__name__)

MAX_CARACTERS_ISSUE = 60000


def envia_resend(assumpte, cos_html, destinatari):
    resposta = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {os.environ['RESEND_API_KEY']}",
            "Content-Type": "application/json",
            "User-Agent": "radar-ofertes/1.0",
        },
        json={
            # Sense domini propi, Resend només envia des d'aquesta adreça i al correu del compte
            "from": os.environ.get("RESEND_REMITENT", "Radar d'ofertes <onboarding@resend.dev>"),
            "to": [destinatari],
            "subject": assumpte,
            "html": cos_html,
        },
        timeout=60,
    )
    if not resposta.ok:
        raise RuntimeError(f"Resend ha retornat {resposta.status_code}: {resposta.text[:300]}")
    log.info("Correu enviat amb Resend")


def envia_smtp(assumpte, cos_html, destinatari):
    usuari = os.environ["SMTP_USUARI"]
    servidor = os.environ.get("SMTP_SERVIDOR", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    missatge = MIMEMultipart("alternative")
    missatge["Subject"] = assumpte
    missatge["From"] = f"Radar d'ofertes <{usuari}>"
    missatge["To"] = destinatari
    missatge.attach(MIMEText(cos_html, "html", "utf-8"))
    with smtplib.SMTP_SSL(servidor, port, timeout=60) as connexio:
        connexio.login(usuari, os.environ["SMTP_CONTRASENYA"])
        connexio.sendmail(usuari, [destinatari], missatge.as_string())
    log.info("Correu enviat per SMTP")


def envia_issue(assumpte, cos_markdown):
    repositori = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")
    if not repositori or not token:
        raise RuntimeError("Cap mètode d'enviament configurat (ni Resend, ni SMTP, ni GitHub)")
    capcaleres = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{repositori}/issues"

    # Tanca la issue del dia anterior perquè no se n'acumulin
    oberts = requests.get(api, headers=capcaleres, params={"labels": "radar", "state": "open"}, timeout=30)
    if oberts.ok:
        for issue in oberts.json():
            requests.patch(f"{api}/{issue['number']}", headers=capcaleres, json={"state": "closed"}, timeout=30)

    # La menció fa que GitHub t'enviï la notificació per correu
    propietari = os.environ.get("GITHUB_REPOSITORY_OWNER", "")
    cos = cos_markdown[:MAX_CARACTERS_ISSUE]
    if propietari:
        cos = f"@{propietari}\n\n" + cos
    resposta = requests.post(api, headers=capcaleres, json={"title": assumpte, "body": cos, "labels": ["radar"]}, timeout=30)
    if not resposta.ok:
        raise RuntimeError(f"GitHub ha retornat {resposta.status_code}: {resposta.text[:300]}")
    log.info("Issue creada: %s", resposta.json().get("html_url"))


def envia(assumpte, cos_html, cos_markdown, destinatari):
    destinatari = os.environ.get("CORREU_DESTI") or destinatari
    if not destinatari:
        raise RuntimeError("Falta el destinatari: afegeix el secret CORREU_DESTI")
    if os.environ.get("RESEND_API_KEY"):
        envia_resend(assumpte, cos_html, destinatari)
    elif os.environ.get("SMTP_USUARI") and os.environ.get("SMTP_CONTRASENYA"):
        envia_smtp(assumpte, cos_html, destinatari)
    elif os.environ.get("ENVIA_PER_ISSUE") == "1":
        # Compte: en un repositori públic, la issue la pot llegir tothom
        envia_issue(assumpte, cos_markdown)
    else:
        raise RuntimeError("Cap mètode d'enviament configurat: afegeix el secret RESEND_API_KEY")
