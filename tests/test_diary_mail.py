"""
diary_mail.py の単体テスト

- SMTP未設定時はコンソール出力で代替されることを確認
- SMTP設定済み時はSMTP_SSLを使ってメールを送信することを確認（smtplibをモック）
"""

import sys
import os
import smtplib
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import diary_mail  # noqa: E402


# ── SMTP未設定時（コンソール出力） ───────────────────────────────────

class TestSendReminderWithoutSMTP:
    def setup_method(self):
        """各テスト前にSMTP設定を未設定状態にする。"""
        diary_mail.SMTP_USER = ""
        diary_mail.SMTP_PASS = ""
        diary_mail.APP_URL   = "http://localhost:5002"

    def test_prints_to_console_when_smtp_not_configured(self, capsys):
        diary_mail.send_reminder("user@example.com")
        captured = capsys.readouterr()
        assert "[MAIL]" in captured.out

    def test_console_output_contains_email(self, capsys):
        diary_mail.send_reminder("user@example.com")
        captured = capsys.readouterr()
        assert "user@example.com" in captured.out

    def test_console_output_contains_write_url(self, capsys):
        diary_mail.send_reminder("user@example.com")
        captured = capsys.readouterr()
        assert "http://localhost:5002/write" in captured.out

    def test_does_not_call_smtp_when_not_configured(self):
        with patch("smtplib.SMTP_SSL") as mock_smtp:
            diary_mail.send_reminder("user@example.com")
            mock_smtp.assert_not_called()

    def test_app_url_reflected_in_output(self, capsys):
        diary_mail.APP_URL = "http://myapp.example.com"
        diary_mail.send_reminder("user@example.com")
        captured = capsys.readouterr()
        assert "http://myapp.example.com/write" in captured.out


# ── SMTP設定済み時（メール送信） ────────────────────────────────────

class TestSendReminderWithSMTP:
    def setup_method(self):
        diary_mail.SMTP_USER = "sender@gmail.com"
        diary_mail.SMTP_PASS = "app-password"
        diary_mail.SMTP_HOST = "smtp.gmail.com"
        diary_mail.SMTP_PORT = 465
        diary_mail.APP_URL   = "http://localhost:5002"

    def teardown_method(self):
        diary_mail.SMTP_USER = ""
        diary_mail.SMTP_PASS = ""

    def _make_mock_smtp(self):
        mock_smtp_instance = MagicMock()
        mock_smtp_cls      = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_smtp_instance)
        mock_smtp_cls.return_value.__exit__  = MagicMock(return_value=False)
        return mock_smtp_cls, mock_smtp_instance

    def test_calls_smtp_ssl(self):
        mock_smtp_cls, _ = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        mock_smtp_cls.assert_called_once_with("smtp.gmail.com", 465)

    def test_calls_login_with_credentials(self):
        mock_smtp_cls, mock_smtp_instance = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        mock_smtp_instance.login.assert_called_once_with("sender@gmail.com", "app-password")

    def test_calls_send_message(self):
        mock_smtp_cls, mock_smtp_instance = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        mock_smtp_instance.send_message.assert_called_once()

    def test_sent_message_subject(self):
        mock_smtp_cls, mock_smtp_instance = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        sent_msg = mock_smtp_instance.send_message.call_args[0][0]
        assert "日記リマインド" in sent_msg["Subject"]

    def test_sent_message_to(self):
        mock_smtp_cls, mock_smtp_instance = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        sent_msg = mock_smtp_instance.send_message.call_args[0][0]
        assert sent_msg["To"] == "user@example.com"

    def test_sent_message_from(self):
        mock_smtp_cls, mock_smtp_instance = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        sent_msg = mock_smtp_instance.send_message.call_args[0][0]
        assert sent_msg["From"] == "sender@gmail.com"

    def test_does_not_print_to_console_when_smtp_configured(self, capsys):
        mock_smtp_cls, _ = self._make_mock_smtp()
        with patch("smtplib.SMTP_SSL", mock_smtp_cls):
            diary_mail.send_reminder("user@example.com")
        captured = capsys.readouterr()
        assert "[MAIL]" not in captured.out
