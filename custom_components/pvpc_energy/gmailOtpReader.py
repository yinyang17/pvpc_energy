import email
import imaplib
import re
from email.header import decode_header
from typing import Optional
import logging
import asyncio


_LOGGER = logging.getLogger(__name__)

class GmailOTPReader:
    IMAP_HOST = "imap.gmail.com"
    IMAP_PORT = 993
    OTP_PATTERN = re.compile(r'\b(\d{6})\b')
    DEFAULT_TIMEOUT = 60
    POLL_INTERVAL = 5

    def __init__(self, user: str, password: str, subject: str, body_template: str):
        self.user = user
        self.password = password
        self.subject = subject
        self.body_template = body_template

        self._otp_extractor: re.Pattern = None

        if body_template and "{otp_code}" in body_template:
            body_template = " ".join(body_template.split())

            parts = body_template.split("{otp_code}")
            prefix = parts[0].strip(" .")
            suffix = parts[1].strip(" .") if len(parts) > 1 else ""

            all_words = prefix.split() + suffix.split()
            ascii_words = [w.strip(".,!?") for w in all_words
                           if len(w.strip(".,!?")) >= 3
                           and w.strip(".,!?").isascii()]
            ascii_words.sort(key=len, reverse=True)

            escaped = re.escape(body_template).replace(r"\{otp_code\}", r"(\d{6})")
            try:
                self._otp_extractor = re.compile(escaped, re.IGNORECASE)
            except re.error:
                self._otp_extractor = None

    def _connect(self) -> imaplib.IMAP4_SSL:
        mail = imaplib.IMAP4_SSL(self.IMAP_HOST, self.IMAP_PORT)
        mail.login(self.user, self.password)
        mail.select("INBOX")
        return mail

    def _decode_subject(self, raw_subject) -> str:
        parts = decode_header(raw_subject or "")
        subject = ""
        for part, enc in parts:
            if isinstance(part, bytes):
                subject += part.decode(enc or "utf-8", errors="replace")
            else:
                subject += part or ""
        return subject

    @staticmethod
    def _decode_payload(part) -> str:
        raw     = part.get_payload(decode=True)
        charset = part.get_content_charset() or "utf-8"
        if charset.lower() in ("iso-8859-1", "latin-1", "latin1"):
            charset = "cp1252"
        try:
            return raw.decode(charset)
        except (UnicodeDecodeError, LookupError):
            return raw.decode("utf-8", errors="replace")

    def _fetch_latest_unread_otp(self, mail: imaplib.IMAP4_SSL) -> Optional[tuple[str, bytes, str, str]]:
        mail.select("INBOX")

        _, data = mail.search(None, f'UNSEEN SUBJECT "{self.subject}"')
        ids = data[0].split()
        if not ids:
            return None

        for uid in reversed(sorted(ids)):
            _, msg_data = mail.fetch(uid, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])
            subject = " ".join(self._decode_subject(msg.get("Subject", "")).split())

            body_plain = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body_plain = self._decode_payload(part)
                        break
            else:
                body_plain = self._decode_payload(msg)

            otp = None
            if self._otp_extractor:
                m = self._otp_extractor.search(body_plain)
                if m:
                    otp = m.group(1)
            if not otp:
                m = self.OTP_PATTERN.search(body_plain)
                if m:
                    otp = m.group(1)

            if not otp:
                continue

            return otp, uid, subject, body_plain

        return None

    def _mark_as_read(self, mail: imaplib.IMAP4_SSL, uid: bytes) -> None:
        mail.store(uid, "+FLAGS", "\\Seen")

    def _mark_existing_otp_emails(self, mail: imaplib.IMAP4_SSL) -> int:
        mail.select("INBOX")
        if self.subject:
            _, data = mail.search(None, f'UNSEEN SUBJECT "{self.subject}"')
        else:
            _, data = mail.search(None, 'ALL')
        existing_ids = data[0].split()
        marked = 0
        for uid in existing_ids:
            try:
                _, msg_data = mail.fetch(uid, "(RFC822)")
                msg = email.message_from_bytes(msg_data[0][1])
                body_plain = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body_plain = self._decode_payload(part)
                            break
                else:
                    body_plain = self._decode_payload(msg)

                otp_found = (self._otp_extractor and self._otp_extractor.search(body_plain)) or \
                            (not self._otp_extractor and self.OTP_PATTERN.search(body_plain))
                if otp_found:
                    mail.store(uid, "+FLAGS", "\\Seen")
                    marked += 1
            except Exception:
                pass
        return marked

    def mark_existing_as_read(self) -> int:
        try:
            mail = self._connect()
        except imaplib.IMAP4.error as e:
            _LOGGER.warning(f"Could not connect to Gmail: {e}")
            return 0
        marked = self._mark_existing_otp_emails(mail)
        try:
            mail.logout()
        except Exception:
            pass
        return marked

    async def wait_for_otp(self, timeout: int = DEFAULT_TIMEOUT) -> str | None:
        _LOGGER.debug(f"Waiting for OTP on {self.user} (max. {timeout}s)...")
        try:
            mail = self._connect()
        except imaplib.IMAP4.error as e:
            _LOGGER.warning(f"Could not connect to Gmail: {e}")
            return None

        elapsed = 0
        while elapsed <= timeout:
            try:
                result = self._fetch_latest_unread_otp(mail)
                if result:
                    otp, uid, subject, body_plain = result
                    self._mark_as_read(mail, uid)
                    _LOGGER.debug(f"OTP read and marked as read: ****{otp[-2:]}")
                    mail.logout()
                    return otp

                if elapsed < timeout:
                    _LOGGER.debug(f"Waiting for OTP... ({elapsed}s/{timeout}s)")
                    await asyncio.sleep(self.POLL_INTERVAL)
                    elapsed += self.POLL_INTERVAL
                else:
                    break
            except imaplib.IMAP4.error:
                # Reconnect if the IMAP session expired
                try:
                    mail = self._connect()
                except imaplib.IMAP4.error:
                    pass
                await asyncio.sleep(self.POLL_INTERVAL)
                elapsed += self.POLL_INTERVAL

        try:
            mail.logout()
        except Exception:
            pass
        _LOGGER.warning(f"Timeout waiting for OTP ({timeout}s)")
        return None