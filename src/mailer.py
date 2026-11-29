"""Envío de correos electrónicos con el resultado del Amigo Navideño."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from src.config import AppConfig


def construir_mensaje(
    config: AppConfig,
    nombre_participante: str,
    email_participante: str,
    nombre_amigo: str,
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = "🎄 Tu Amigo Navideño ha sido sorteado"
    msg["From"] = formataddr((config.smtp_from_name, config.smtp_user))
    msg["To"] = email_participante

    texto_plano = (
        f"¡Hola, {nombre_participante}!\n\n"
        "Ya se realizó el sorteo automático de nuestro Amigo Navideño en familia.\n\n"
        f"Tu Amigo Navideño es: {nombre_amigo}\n\n"
        "¡Recuerda mantener el secreto hasta el día del intercambio!\n"
        "¡Felices fiestas!\n"
    )

    nombre_esc = escape(nombre_participante)
    amigo_esc = escape(nombre_amigo)
    html = f"""\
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
        <p style="margin-bottom:0;color:#4b5563;font-size:14px;">
          Guarda este secreto hasta el día del intercambio. ¡Feliz Navidad! 🎁
        </p>
      </div>
    </div>
  </body>
</html>
"""

    msg.set_content(texto_plano)
    msg.add_alternative(html, subtype="html")
    return msg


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

    if not config.smtp_configurado:
        raise RuntimeError(
            "Faltan variables SMTP (SMTP_HOST, SMTP_USER, SMTP_PASSWORD) en Secrets para enviar correos."
        )

    smtp_password = config.smtp_password.strip()
    if "gmail.com" in config.smtp_host.lower():
        # Google muestra las contraseñas de aplicación en grupos de 4 letras con espacios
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
            "Si usas Gmail, debes usar una Contraseña de aplicación de 16 caracteres (no tu clave normal)."
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise RuntimeError(
            f"No se pudo conectar al servidor SMTP ({config.smtp_host}:{config.smtp_port}): {exc}"
        ) from exc
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass

    return resumen