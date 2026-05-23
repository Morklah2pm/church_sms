"""
SMS Utility Functions — Velstack Provider (Ghana)
Reads VELSTACK_API_KEY and VELSTACK_SENDER_ID from .env via Flask config.
"""

import requests
from datetime import datetime
from flask import current_app
from app import db
from app.models import MessageLog


# ---------------------------------------------------------------------------
# Core provider
# ---------------------------------------------------------------------------

class VelstackProvider:
    BASE_URL = "https://api.velstack.com/v1/sms/quick"

    def __init__(self):
        self.api_key = current_app.config.get("VELSTACK_API_KEY")
        self.sender_id = current_app.config.get("VELSTACK_SENDER_ID", "Velstack")

        if not self.api_key:
            raise ValueError("VELSTACK_API_KEY is not configured in .env")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def _headers(self):
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _local_number(self, phone: str) -> str:
        """Strip +233 / 233 prefix so Velstack receives the local 10-digit number."""
        phone = phone.lstrip("+")
        if phone.startswith("233"):
            phone = "0" + phone[3:]
        return phone

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def send(self, phone: str, message: str, title: str = "Information") -> dict:
        """Send to a single recipient. Returns {'status': 'sent'|'failed', ...}."""
        payload = {
            "sender": self.sender_id,
            "title": title,
            "message": message,
            "recipient": [self._local_number(phone)],
        }

        try:
            resp = requests.post(self.BASE_URL, headers=self._headers, json=payload, timeout=30)

            if not resp.text or resp.text.strip().startswith("<"):
                return {"status": "failed", "error": f"Unexpected response: {resp.text[:200]}"}

            data = resp.json()

            if resp.status_code in (200, 201):
                return {"status": "sent", "message_id": data.get("id") or data.get("message_id"), "response": data}

            return {"status": "failed", "error": f"HTTP {resp.status_code}: {data}"}

        except Exception as exc:
            return {"status": "failed", "error": str(exc)}

 


# ---------------------------------------------------------------------------
# Phone formatting
# ---------------------------------------------------------------------------

def format_phone(phone: str) -> str:
    """Normalise any Ghanaian number to +233XXXXXXXXX."""
    phone = phone.strip().translate(str.maketrans("", "", " -()+"))
    if phone.startswith("0"):
        return "+233" + phone[1:]
    if phone.startswith("233"):
        return "+" + phone
    return "+233" + phone  # assume local digits if no prefix


# ---------------------------------------------------------------------------
# Logging helper
# ---------------------------------------------------------------------------

def _log(phone: str, message: str, message_type: str, status: str,
         api_response: str = "", member_id=None, user_id=None, commit: bool = True):
    log = MessageLog(
        member_id=member_id,
        phone_number=phone,
        message_content=message,
        message_type=message_type,
        status=status,
        api_response=api_response,
        sent_by=user_id,
        sent_at=datetime.utcnow() if status == "sent" else None,
    )
    db.session.add(log)
    if commit:
        db.session.commit()


# ---------------------------------------------------------------------------
# High-level send functions
# ---------------------------------------------------------------------------

def send_single_sms(phone: str, message: str, message_type: str = "general",
                    member_id=None, user_id=None) -> dict:
    provider = VelstackProvider()
    result = provider.send(format_phone(phone), message)
    _log(phone, message, message_type, result["status"],
         api_response=str(result.get("response", result.get("error", ""))),
         member_id=member_id, user_id=user_id)
    return result


def send_bulk_sms_to_members(members, message: str, message_type: str = "bulk",
                             user_id=None) -> dict:
    """Send to a list of Member objects. Returns sent/failed/skipped counts."""
    provider = VelstackProvider()
    sent = failed = skipped = 0

    for member in members:
        if not member.phone_number:
            skipped += 1
            continue

        phone = format_phone(member.phone_number)
        result = provider.send(phone, message)
        status = result["status"]

        _log(phone, message, message_type, status,
             api_response=str(result.get("error", "")),
             member_id=member.id, user_id=user_id, commit=False)

        if status == "sent":
            sent += 1
        else:
            failed += 1

    db.session.commit()
    return {"sent": sent, "failed": failed, "skipped": skipped}


def send_birthday_messages(celebrant, celebrant_message: str,
                           others_message: str = None, other_members=None,
                           user_id=None) -> dict:
    results = {"celebrant_sent": 0, "others_sent": 0, "failed": 0}

    def _render(template: str, member, celebrant_name: str = "") -> str:
        return (template
                .replace("{name}", member.full_name or "Member")
                .replace("{celebrant_name}", celebrant_name))

    if celebrant.phone_number:
        result = send_single_sms(
            celebrant.phone_number,
            _render(celebrant_message, celebrant),
            message_type="birthday_celebrant",
            member_id=celebrant.id,
            user_id=user_id,
        )
        if result["status"] == "sent":
            results["celebrant_sent"] = 1
        else:
            results["failed"] += 1

    if others_message and other_members:
        for member in other_members:
            if not member.phone_number:
                continue
            result = send_single_sms(
                member.phone_number,
                _render(others_message, member, celebrant.full_name or "Member"),
                message_type="birthday_notification",
                member_id=member.id,
                user_id=user_id,
            )
            if result["status"] == "sent":
                results["others_sent"] += 1
            else:
                results["failed"] += 1

    return results


def send_event_notification(event, members, message_type: str = "event_reminder",
                            user_id=None) -> dict:
    lines = [f"Event: {event.name}"]
    if event.event_date:
        lines.append(f"Date: {event.event_date.strftime('%Y-%m-%d')}")
    if getattr(event, "location", None):
        lines.append(f"Location: {event.location}")
    if getattr(event, "description", None):
        lines.append(event.description)
    message = "\n".join(lines)

    return send_bulk_sms_to_members(members, message, message_type=message_type, user_id=user_id)


# ---------------------------------------------------------------------------
# Mock provider (testing)
# ---------------------------------------------------------------------------

class MockSMSProvider:
    def send(self, phone: str, message: str, **_) -> dict:
        print(f"[MOCK] To: {phone}\n[MOCK] Message: {message}")
        return {"status": "sent", "message_id": f"mock_{datetime.utcnow().timestamp()}"}

    def get_balance(self) -> dict:
        return {"status": "success", "balance": "MOCK $100.00"}