"""Informe diari: Markdown (al repositori i al resum de GitHub) i HTML (el correu)."""

import html

APARTATS = [
    ("APLICA", "🟢", "Aplica-hi ara", "#1a7f37"),
    ("SECUNDARIA", "🔵", "Aplicables però secundàries", "#0969da"),
    ("MES_ENDAVANT", "🟠", "Per aplicar més endavant", "#bc4c00"),
    ("ACLARIR", "🟡", "Pendents d'aclarir", "#9a6700"),
    ("DESCARTADA", "⚪", "Descartades", "#6e7781"),
]
MAX_DESCARTADES_CORREU = 25
# "Aplica-hi ara" surt amb targetes completes; la resta d'apartats, en format compacte
# perquè el correu no sigui eterne (Gmail en retalla la vista a partir d'uns 100 KB)
APARTATS_TARGETA = ["APLICA"]


def agrupa(ofertes):
    grups = {}
    for clau, _, _, _ in APARTATS:
        grups[clau] = []
    aplicades = []
    for oferta in ofertes:
        if oferta.ja_aplicada:
            aplicades.append(oferta)
        elif oferta.categoria in grups:
            grups[oferta.categoria].append(oferta)
    for clau in grups:
        grups[clau].sort(key=lambda oferta: -oferta.prioritat)
    return grups, aplicades


def ofertes_vigilades(grups):
    # Ofertes de les empreses de la llista de vigilància que no s'han descartat
    resultat = []
    for clau, _, _, _ in APARTATS:
        if clau == "DESCARTADA":
            continue
        for oferta in grups[clau]:
            if getattr(oferta, "vigilada", False):
                resultat.append(oferta)
    return resultat


def _resum(grups):
    peces = []
    for clau, icona, _, _ in APARTATS:
        peces.append(f"{icona} {len(grups[clau])}")
    return " · ".join(peces)


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def markdown(ofertes, dia, estadistiques, recordatoris=None):
    grups, aplicades = agrupa(ofertes)
    linies = [f"# Radar d'ofertes · {dia}", ""]
    linies.append(
        f"Escanejades: {estadistiques.get('brut', 0)} · úniques: {estadistiques.get('uniques', 0)} · "
        f"noves: {estadistiques.get('noves', 0)} · avaluades: {estadistiques.get('filtrades', 0)}"
    )
    linies.append("")
    linies.append(_resum(grups))
    linies.append("")

    if recordatoris:
        linies.append("## ⏰ Recordatoris: ara és el moment")
        linies.append("")
        for fila in recordatoris:
            linies.append(f"- [{fila['titol']}]({fila['url']}) · {fila['empresa']} · {fila['ubicacio']} — {fila.get('quan_aplicar', '')}")
        linies.append("")

    vigilades = ofertes_vigilades(grups)
    if vigilades:
        linies.append(f"## 👀 Empreses vigilades ({len(vigilades)})")
        linies.append("")
        for oferta in vigilades:
            linies.append(
                f"- [{oferta.titol}]({oferta.url}) · {oferta.empresa} · {oferta.ubicacio} · "
                f"P {oferta.compatibilitat} · R {oferta.requisits} · {oferta.categoria}"
            )
        linies.append("")

    for clau, icona, titol_apartat, _ in APARTATS:
        llista = grups[clau]
        linies.append(f"## {icona} {titol_apartat} ({len(llista)})")
        linies.append("")
        if not llista:
            linies.append("_Cap avui._")
            linies.append("")
            continue
        if clau == "DESCARTADA":
            for oferta in llista:
                linies.append(f"- [{oferta.titol}]({oferta.url}) · {oferta.empresa} · {oferta.ubicacio} — {oferta.motius}")
            linies.append("")
            continue
        for oferta in llista:
            linies.append(f"### [{oferta.titol}]({oferta.url}) · {oferta.empresa}")
            linies.append(
                f"**Prioritats {oferta.compatibilitat} · Requisits {oferta.requisits} · Oferta {oferta.probabilitat}%** · "
                f"{oferta.ubicacio}{' · remot' if oferta.remot else ''} · {oferta.tipus} · {oferta.font}"
            )
            linies.append("")
            linies.append(f"- **Per què:** {oferta.motius}")
            linies.append(f"- **{'Què cal aclarir' if clau == 'ACLARIR' else 'Compte'}:** {oferta.compte}")
            if oferta.quan_aplicar:
                linies.append(f"- **Quan:** {oferta.quan_aplicar} (recordatori: {oferta.data_recordatori or '—'})")
            if oferta.condicions:
                linies.append(f"- **⭐ Condicions:** {oferta.condicions}")
            if oferta.porta_xina:
                linies.append(f"- **🇨🇳 Porta a la Xina:** {oferta.porta_xina}")
            if oferta.permis:
                linies.append(f"- **🛂 Permís:** {oferta.permis}")
            if oferta.focus_cv:
                linies.append(f"- **CV:** {oferta.focus_cv}")
            linies.append("")

    if aplicades:
        linies.append(f"## ✅ Ja hi has aplicat ({len(aplicades)})")
        linies.append("")
        for oferta in aplicades:
            linies.append(f"- [{oferta.titol}]({oferta.url}) · {oferta.empresa}")
        linies.append("")

    if estadistiques.get("errors"):
        linies.append("## Avisos de les fonts")
        linies.append("")
        for error in estadistiques["errors"]:
            linies.append(f"- {error}")
        linies.append("")
    return "\n".join(linies)


# ---------------------------------------------------------------------------
# Correu HTML (estils en línia perquè Gmail els respecti)
# ---------------------------------------------------------------------------

def _e(text):
    return html.escape(str(text or ""))


def _insignia(text, color):
    return (
        f"<span style='display:inline-block;padding:2px 8px;border-radius:10px;"
        f"background:{color};color:#fff;font-size:12px;font-weight:bold;margin-right:4px'>{_e(text)}</span>"
    )


def _color_percentatge(valor, verd=70, groc=40):
    if valor >= verd:
        return "#1a7f37"
    if valor >= groc:
        return "#9a6700"
    return "#cf222e"


def _color_permis(text):
    if text.startswith("Viable"):
        return "#1a7f37"
    if text.startswith("Ajustat"):
        return "#9a6700"
    return "#cf222e"


def _targeta(oferta, clau, color):
    etiqueta_compte = "Què cal aclarir" if clau == "ACLARIR" else "Compte"
    linies = [
        f"<div style='border-left:4px solid {color};padding:8px 12px;margin:0 0 12px 0;background:#f6f8fa'>",
        f"<div style='font-size:15px'><a href='{_e(oferta.url)}' style='color:#0969da;font-weight:bold;text-decoration:none'>{_e(oferta.titol)}</a></div>",
        f"<div style='color:#57606a;font-size:13px;margin:2px 0 6px 0'>{_e(oferta.empresa)} · {_e(oferta.ubicacio)}"
        f"{' · remot' if oferta.remot else ''} · {_e(oferta.tipus)} · {_e(oferta.font)}</div>",
        "<div style='margin-bottom:6px'>"
        + _insignia(f"Prioritats {oferta.compatibilitat}", _color_percentatge(oferta.compatibilitat))
        + _insignia(f"Requisits {oferta.requisits}", _color_percentatge(oferta.requisits))
        + (
            _insignia("Oferta: cal IA", "#8c959f")
            if oferta.avaluat_per == "heuristica"
            else _insignia(f"Oferta {oferta.probabilitat}%", _color_percentatge(oferta.probabilitat, 8, 3))
        )
        + "</div>",
        f"<div style='font-size:13px'><b>Per què:</b> {_e(oferta.motius)}</div>",
    ]
    if oferta.compte:
        linies.append(f"<div style='font-size:13px'><b>{etiqueta_compte}:</b> {_e(oferta.compte)}</div>")
    if oferta.quan_aplicar:
        linies.append(
            f"<div style='font-size:13px'><b>Quan:</b> {_e(oferta.quan_aplicar)}"
            + (f" (te'l recordaré el {_e(oferta.data_recordatori)})" if oferta.data_recordatori else "")
            + "</div>"
        )
    if oferta.condicions:
        linies.append(f"<div style='font-size:13px;color:#1a7f37'><b>⭐ Condicions:</b> {_e(oferta.condicions)}</div>")
    if oferta.porta_xina:
        linies.append(f"<div style='font-size:13px;color:#bc4c00'><b>🇨🇳 Porta a la Xina:</b> {_e(oferta.porta_xina)}</div>")
    if oferta.permis:
        linies.append(f"<div style='font-size:13px;color:{_color_permis(oferta.permis)}'><b>🛂 Permís:</b> {_e(oferta.permis)}</div>")
    if oferta.focus_cv:
        linies.append(f"<div style='font-size:13px'><b>CV:</b> {_e(oferta.focus_cv)}</div>")
    linies.append(f"<div style='font-size:12px;margin-top:4px'><a href='{_e(oferta.url)}' style='color:#0969da'>{_e(oferta.url)}</a></div>")
    linies.append("</div>")
    return "\n".join(linies)


def _linia_compacta(oferta, clau):
    if oferta.avaluat_per == "heuristica":
        probabilitat = "sense IA"
    else:
        probabilitat = f"{oferta.probabilitat}%"
    peces = [
        "<div style='font-size:13px;margin:0 0 9px 0;line-height:1.45'>",
        f"<a href='{_e(oferta.url)}' style='color:#0969da;font-weight:bold;text-decoration:none'>{_e(oferta.titol)}</a>"
        f" · {_e(oferta.empresa)} · {_e(oferta.ubicacio)}{' · remot' if oferta.remot else ''}"
        f" · P <b>{oferta.compatibilitat}</b> · R <b>{oferta.requisits}</b> · O <b>{probabilitat}</b><br>",
        f"<span style='color:#57606a'>{_e(oferta.motius)}</span>",
    ]
    if oferta.compte:
        etiqueta = "Aclarir" if clau == "ACLARIR" else "Compte"
        peces.append(f"<br><span style='color:#57606a'><i>{etiqueta}:</i> {_e(oferta.compte)}</span>")
    if oferta.quan_aplicar:
        peces.append(f"<br><span style='color:#57606a'><i>Quan:</i> {_e(oferta.quan_aplicar)}</span>")
    if oferta.condicions:
        peces.append(f"<br><span style='color:#1a7f37'>⭐ {_e(oferta.condicions)}</span>")
    if oferta.porta_xina:
        peces.append(f"<br><span style='color:#bc4c00'>🇨🇳 {_e(oferta.porta_xina)}</span>")
    if oferta.permis:
        peces.append(f"<br><span style='color:{_color_permis(oferta.permis)}'>🛂 {_e(oferta.permis)}</span>")
    peces.append("</div>")
    return "".join(peces)


def html_correu(ofertes, dia, estadistiques, recordatoris=None, url_informe=""):
    grups, aplicades = agrupa(ofertes)
    peces = [
        "<div style='font-family:Arial,Helvetica,sans-serif;max-width:720px;color:#24292f'>",
        f"<h2 style='margin-bottom:4px'>Radar d'ofertes · {_e(dia)}</h2>",
        f"<div style='color:#57606a;font-size:13px;margin-bottom:6px'>Escanejades {estadistiques.get('brut', 0)} · "
        f"noves {estadistiques.get('noves', 0)} · avaluades {estadistiques.get('filtrades', 0)}</div>",
        f"<div style='font-size:15px;margin-bottom:16px'>{_e(_resum(grups))}</div>",
    ]

    peces.append(
        "<div style='font-size:11px;color:#8c959f;margin-bottom:12px'>Si el correu és llarg, Gmail només en mostra una part: "
        "al final hi ha l'enllaç «Mostra el missatge sencer».</div>"
    )
    avaluables = [oferta for oferta in ofertes if not oferta.ja_aplicada]
    sense_ia = len([oferta for oferta in avaluables if oferta.avaluat_per == "heuristica"])
    avisos = list(estadistiques.get("errors") or [])
    if avisos or sense_ia:
        peces.append("<div style='background:#fff8c5;border:1px solid #d4a72c;padding:8px 12px;margin-bottom:16px;font-size:13px'>")
        if sense_ia:
            peces.append(
                f"<b>⚠️ {sense_ia} de {len(avaluables)} ofertes s'han avaluat sense IA</b> (només per paraules clau; "
                "la probabilitat no es calcula i les categories són orientatives).<br>"
            )
        for avis in avisos:
            peces.append(f"• {_e(avis)}<br>")
        peces.append("</div>")

    if recordatoris:
        peces.append("<h3 style='color:#bc4c00'>⏰ Recordatoris: ara és el moment</h3>")
        for fila in recordatoris:
            peces.append(
                f"<div style='font-size:13px;margin-bottom:6px'>• <a href='{_e(fila['url'])}'>{_e(fila['titol'])}</a> · "
                f"{_e(fila['empresa'])} · {_e(fila['ubicacio'])} — {_e(fila.get('quan_aplicar', ''))}</div>"
            )

    vigilades = ofertes_vigilades(grups)
    if vigilades:
        peces.append(f"<h3 style='color:#8250df;margin-top:22px'>👀 Empreses vigilades ({len(vigilades)})</h3>")
        for oferta in vigilades:
            peces.append(
                f"<div style='font-size:13px;margin-bottom:4px'>• <a href='{_e(oferta.url)}' style='color:#0969da'>{_e(oferta.titol)}</a>"
                f" · {_e(oferta.empresa)} · {_e(oferta.ubicacio)} · P {oferta.compatibilitat} · R {oferta.requisits}"
                f" · <i>{_e(oferta.categoria.lower())}</i></div>"
            )

    for clau, icona, titol_apartat, color in APARTATS:
        llista = grups[clau]
        peces.append(f"<h3 style='color:{color};margin-top:22px'>{icona} {titol_apartat} ({len(llista)})</h3>")
        if not llista:
            peces.append("<div style='color:#57606a;font-size:13px'>Cap avui.</div>")
            continue
        if clau == "DESCARTADA":
            for oferta in llista[:MAX_DESCARTADES_CORREU]:
                peces.append(
                    f"<div style='font-size:12px;color:#57606a;margin-bottom:3px'>• "
                    f"<a href='{_e(oferta.url)}' style='color:#57606a'>{_e(oferta.titol)}</a> · {_e(oferta.empresa)} · "
                    f"P {oferta.compatibilitat} · R {oferta.requisits} — {_e(oferta.motius)}</div>"
                )
            if len(llista) > MAX_DESCARTADES_CORREU:
                peces.append(f"<div style='font-size:12px;color:#57606a'>… i {len(llista) - MAX_DESCARTADES_CORREU} més a l'informe complet.</div>")
            continue
        if clau in APARTATS_TARGETA:
            for oferta in llista:
                peces.append(_targeta(oferta, clau, color))
        else:
            peces.append("<div style='font-size:11px;color:#8c959f;margin-bottom:6px'>P = prioritats · R = requisits · O = probabilitat d'oferta</div>")
            for oferta in llista:
                peces.append(_linia_compacta(oferta, clau))

    if aplicades:
        peces.append(f"<h3 style='color:#57606a'>✅ Ja hi has aplicat ({len(aplicades)})</h3>")
        for oferta in aplicades:
            peces.append(f"<div style='font-size:12px;color:#57606a'>• <a href='{_e(oferta.url)}'>{_e(oferta.titol)}</a> · {_e(oferta.empresa)} (tornada a publicar)</div>")

    peu = (
        "Prioritats = encaix amb les teves prioritats (0-100) · Requisits = compliment del que demana "
        "l'empresa (0-100) · Oferta = probabilitat estimada de rebre una oferta sòlida."
    )
    if url_informe:
        peu = peu + f" <a href='{_e(url_informe)}'>Informe complet i historial</a>."
    peces.append(f"<p style='color:#8c959f;font-size:11px;margin-top:24px'>{peu}</p>")
    peces.append("</div>")
    return "\n".join(peces)


def html_sense_escaneig(dia, url_accions=""):
    enllac = f" <a href='{_e(url_accions)}'>Mira l'execució a GitHub Actions</a>." if url_accions else ""
    return (
        "<div style='font-family:Arial,Helvetica,sans-serif'>"
        f"<h2>Radar d'ofertes · {_e(dia)}</h2>"
        f"<p>L'escaneig d'avui no s'ha completat, així que no hi ha ofertes noves.{enllac}</p>"
        "</div>"
    )
