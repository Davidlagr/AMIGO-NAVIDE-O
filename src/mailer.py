"""Envío de correos electrónicos vía Brevo API (HTTPS 443) o SMTP."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

import requests

from src.config import AppConfig

BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"


def construir_html(
    nombre_participante: str,
    nombre_amigo: str,
    gustos_amigo: str = "",
) -> str:
    nombre_esc = escape(nombre_participante)
    amigo_esc = escape(nombre_amigo)
    gustos_limpios = gustos_amigo.strip()
    if gustos_limpios:
        gustos_html = escape(gustos_limpios).replace("\n", "<br>")
        bloque_gustos = f"""\
        <div style="margin:18px 0;padding:16px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">
          <div style="font-size:13px;font-weight:bold;color:#1e293b;margin-bottom:6px;">💡 Pistas de gustos, tallas y alergias</div>
          <div style="font-size:14px;color:#334155;">{gustos_html}</div>
        </div>"""
    else:
        bloque_gustos = """\
        <div style="margin:18px 0;padding:14px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;font-size:14px;color:#64748b;">
          💡 Esta persona no dejó pistas adicionales de gustos al registrarse.
        </div>"""

    return f"""\
<!DOCTYPE html>
<html lang="es">
  <body style="margin:0;padding:24px;background:#f6f1ea;font-family:Arial,Helvetica,sans-serif;color:#1f2937;">
    <div style="max-width:520px;margin:0 auto;background:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #e5ddd3;">
      <div style="background:#b91c1c;color:#ffffff;padding:22px 24px;text-align:center;">
        <h1 style="margin:0;font-size:22px;">🎄 Amigo Navideño Familiar</h1>
      </div>
      <div style="padding:26px 24px;line-height:1.6;">
        <p style="margin-top:0;">¡Hola, <strong>{nombre_esc}</strong>!</p>
        <p>Ya cerró el registro y se realizó el sorteo automático.</p>
        <div style="margin:22px 0;padding:18px;background:#fef2f2;border:2px dashed #b91c1c;border-radius:10px;text-align:center;">
          <div style="font-size:13px;text-transform:uppercase;letter-spacing:1px;color:#7f1d1d;">Tu Amigo Navideño es</div>
          <div style="font-size:26px;font-weight:bold;color:#991b1b;margin-top:6px;">{amigo_esc}</div>
        </div>
        {bloque_gustos}
        <p style="margin-bottom:0;color:#4b5563;font-size:14px;">
          Guarda este secreto hasta el día del intercambio. ¡Feliz Navidad! 🎁
        </p>
      </div>
    </div>
  </body>
</html>
"""


def construir_mensaje(
    config: AppConfig,
    nombre_participante: str,
    email_participante: str,
    nombre_amigo: str,
    gustos_amigo: str = "",
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = "🎄 Tu Amigo Navideño ha sido sorteado"
    msg["From"] = formataddr((config.smtp_from_name, config.remitente_email))
    msg["To"] = email_participante

    gustos_txt = (
        f"Pistas de gustos, tallas y alergias:\n{gustos_amigo.strip()}\n\n"
        if gustos_amigo.strip()
        else "No dejó pistas adicionales de gustos.\n\n"
    )
    texto_plano = (
        f"¡Hola, {nombre_participante}!\n\n"
        "Ya se realizó el sorteo automático de nuestro Amigo Navideño en familia.\n\n"
        f"Tu Amigo Navideño es: {nombre_amigo}\n\n"
        f"{gustos_txt}"
        "¡Recuerda mantener el secreto hasta el día del intercambio!\n"
        "¡Felices fiestas!\n"
    )
    msg.set_content(texto_plano)
    msg.add_alternative(
        construir_html(nombre_participante, nombre_amigo, gustos_amigo),
        subtype="html",
    )
    return msg


def _enviar_via_brevo(
    config: AppConfig,
    pendientes: list[dict],
    marcar_enviado_cb,
) -> dict[str, int]:
    resumen = {"pendientes": len(pendientes), "enviados": 0, "errores": 0}
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "api-key": config.brevo_api_key,
    }
    ultimo_error = ""

    for item in pendientes:
        payload = {
            "sender": {
                "name": config.smtp_from_name,
                "email": config.remitente_email,
            },
            "to": [
                {
                    "name": item["giver"]["nombre"],
                    "email": item["giver"]["email"],
                }
            ],
            "subject": "🎄 Tu Amigo Navideño ha sido sorteado",
            "htmlContent": construir_html(
                item["giver"]["nombre"],
                item["receiver"]["nombre"],
                item["receiver"].get("gustos", ""),
            ),
        }
        try:
            resp = requests.post(BREVO_ENDPOINT, headers=headers, json=payload, timeout=20)
            if resp.ok:
                marcar_enviado_cb(item["id"])
                resumen["enviados"] += 1
            else:
                ultimo_error = f"HTTP {resp.status_code}: {resp.text}"
                print(
                    f"[ERROR] Brevo rechazó el envío a {item['giver']['email']}: {ultimo_error}"
                )
                resumen["errores"] += 1
        except requests.RequestException as exc:
            ultimo_error = str(exc)
            print(f"[ERROR] Fallo de red con Brevo para {item['giver']['email']}: {exc}")
            resumen["errores"] += 1

    if resumen["enviados"] == 0 and resumen["errores"] > 0:
        raise RuntimeError(f"Error enviando correos con Brevo API ({ultimo_error})")

    return resumen


def enviar_correos_pendientes(
    config: AppConfig,
    asignaciones: list[dict],
    marcar_enviado_cb,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Envía correos únicamente a las asignaciones pendientes de envío."""
    pendientes = [a for a in asignaciones if not a["correo_enviado"]]
    resumen = {"pendientes": len(pendientes), "enviados": 0, "errores": 0}

    if not pendientes:
        return resumen

    if dry_run:
        resumen["enviados"] = len(pendientes)
        return resumen

    if config.usa_brevo:
        return _enviar_via_brevo(config, pendientes, marcar_enviado_cb)

    if not config.smtp_configurado:
        raise RuntimeError(
            "Configura `BREVO_API_KEY` (recomendado en Streamlit Cloud) o las variables SMTP en Secrets."
        )

    smtp_password = config.smtp_password.strip()
    if "gmail.com" in config.smtp_host.lower():
        smtp_password = smtp_password.replace(" ", "")

    server = None
    try:
        if config.smtp_port == 465:
            server = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=20)
        else:
            server = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=20)
            server.ehlo()
            server.starttls()
            server.ehlo()

        server.login(config.smtp_user, smtp_password)

        for item in pendientes:
            try:
                msg = construir_mensaje(
                    config=config,
                    nombre_participante=item["giver"]["nombre"],
                    email_participante=item["giver"]["email"],
                    nombre_amigo=item["receiver"]["nombre"],
                    gustos_amigo=item["receiver"].get("gustos", ""),
                )
                server.send_message(msg)
                marcar_enviado_cb(item["id"])
                resumen["enviados"] += 1
            except Exception as exc:
                print(
                    f"[ERROR] No se pudo enviar correo a {item['giver']['email']}: {exc}"
                )
                resumen["errores"] += 1
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "Error de autenticación SMTP: verifica `SMTP_USER` y `SMTP_PASSWORD` en Secrets. "
            "Si usas Gmail, debes usar una Contraseña de aplicación de 16 caracteres."
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise RuntimeError(
            f"No se pudo conectar al servidor SMTP ({config.smtp_host}:{config.smtp_port}): {exc}. "
            "En Streamlit Cloud configura `BREVO_API_KEY` para enviar por HTTPS (puerto 443)."
        ) from exc
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass

    return resumen


def construir_html_sugerencia(
    nombre_quien_regala: str,
    nombre_amigo: str,
    sugerencia: str,
) -> str:
    regala_esc = escape(nombre_quien_regala)
    amigo_esc = escape(nombre_amigo)
    sug_html = escape(sugerencia.strip()).replace("\n", "<br>")
    return f"""\
<!DOCTYPE html>
<html lang="es">
  <body style="margin:0;padding:24px;background:#f6f1ea;font-family:Arial,Helvetica,sans-serif;color:#1f2937;">
    <div style="max-width:520px;margin:0 auto;background:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #e5ddd3;">
      <div style="background:#166534;color:#ffffff;padding:22px 24px;text-align:center;">
        <h1 style="margin:0;font-size:21px;">💡 Nuevas sugerencias de regalo</h1>
      </div>
      <div style="padding:26px 24px;line-height:1.6;">
        <p style="margin-top:0;">¡Hola, <strong>{regala_esc}</strong>!</p>
        <p>Tu Amigo Navideño, <strong>{amigo_esc}</strong>, acaba de enviar nuevas sugerencias de detalles o regalos para ayudarte a elegir:</p>
        <div style="margin:20px 0;padding:18px;background:#f0fdf4;border:2px dashed #166534;border-radius:10px;font-size:15px;color:#14532d;">
          {sug_html}
        </div>
        <p style="margin-bottom:0;color:#4b5563;font-size:14px;">
          Recuerda que este mensaje fue enviado de forma secreta desde la app: {amigo_esc} no sabe que tú eres su Amigo Navideño. ¡Feliz Navidad! 🎁
        </p>
      </div>
    </div>
  </body>
</html>
"""


def enviar_sugerencia_regalo(
    config: AppConfig,
    nombre_quien_regala: str,
    email_quien_regala: str,
    nombre_amigo: str,
    sugerencia: str,
) -> None:
    """Envía por Brevo API (HTTPS) o SMTP las sugerencias al participante que regala."""
    asunto = f"💡 Sugerencias de regalo de tu Amigo Navideño ({nombre_amigo})"
    html = construir_html_sugerencia(nombre_quien_regala, nombre_amigo, sugerencia)

    if config.usa_brevo:
        headers = {
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": config.brevo_api_key,
        }
        payload = {
            "sender": {
                "name": config.smtp_from_name,
                "email": config.remitente_email,
            },
            "to": [
                {
                    "name": nombre_quien_regala,
                    "email": email_quien_regala,
                }
            ],
            "subject": asunto,
            "htmlContent": html,
        }
        try:
            resp = requests.post(BREVO_ENDPOINT, headers=headers, json=payload, timeout=20)
        except requests.RequestException as exc:
            raise RuntimeError(f"Error de red al enviar sugerencia por Brevo: {exc}") from exc
        if not resp.ok:
            raise RuntimeError(
                f"Brevo rechazó el envío de la sugerencia (HTTP {resp.status_code}): {resp.text}"
            )
        return

    if not config.smtp_configurado:
        raise RuntimeError(
            "Configura `BREVO_API_KEY` (recomendado en Streamlit Cloud) o SMTP en Secrets para enviar correos."
        )

    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = formataddr((config.smtp_from_name, config.remitente_email))
    msg["To"] = email_quien_regala
    msg.set_content(
        f"¡Hola, {nombre_quien_regala}!\n\n"
        f"Tu Amigo Navideño, {nombre_amigo}, envió nuevas sugerencias de regalo:\n\n"
        f"{sugerencia.strip()}\n\n"
        "¡Recuerda mantener el secreto!\n"
    )
    msg.add_alternative(html, subtype="html")

    smtp_password = config.smtp_password.strip()
    if "gmail.com" in config.smtp_host.lower():
        smtp_password = smtp_password.replace(" ", "")

    server = None
    try:
        if config.smtp_port == 465:
            server = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=20)
        else:
            server = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=20)
            server.ehlo()
            server.starttls()
            server.ehlo()
        server.login(config.smtp_user, smtp_password)
        server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise RuntimeError(f"No se pudo enviar la sugerencia por SMTP: {exc}") from exc
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
