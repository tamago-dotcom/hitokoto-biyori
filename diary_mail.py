import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 465))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
APP_URL   = os.environ.get("APP_URL",   "http://localhost:5002")


def send_reminder(to_email: str) -> None:
    """日記リマインド通知を送る。
    SMTP_USER/SMTP_PASSが未設定の場合はコンソール出力で代替。
    """
    write_url = f"{APP_URL}/write"
    body = (
        "今日の日記をまだ書いていません。\n\n"
        f"記入はこちら:\n{write_url}\n"
    )

    if not SMTP_USER or not SMTP_PASS:
        print(f"[MAIL] To: {to_email} | 日記リマインド | URL: {write_url}")
        return

    msg = MIMEMultipart()
    msg["Subject"] = "【日記リマインド】今日の日記を書きましょう"
    msg["From"]    = SMTP_USER
    msg["To"]      = to_email
    msg.attach(MIMEText(body, "plain", "utf-8"))

    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT) as smtp:
        smtp.login(SMTP_USER, SMTP_PASS)
        smtp.send_message(msg)
