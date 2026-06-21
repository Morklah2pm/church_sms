import requests
from dataclasses import dataclass, field
from typing import Optional, List
from flask import current_app


@dataclass
class SMSResponse:
    success: bool
    message: str
    message_id: Optional[str] = None
    status: Optional[str] = None
    recipient: Optional[str] = None
    raw: dict = field(default_factory=dict)


class VelstackSMS:
    """Velstack SMS Provider that posts to /v1/sms/quick.

    Reads `VELSTACK_API_KEY` and `VELSTACK_SENDER_ID` from Flask config.
    Accepts a list of recipients (local numbers like 0248297302 or E.164).
    """

    BASE_URL = "https://api.velstack.com/v1"

    def __init__(self):
        # Hardcoded credentials (as requested). Not e: insecure.
        self.api_key = 'sk_live_NLivjrgZNpuo1gjySSaPAXrEBhzeDzB9BycFSQVv'
        self.sender_id = 'RRM'

        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

    def _to_local(self, phone: str) -> str:
        """Convert a phone to local Ghanaian format expected by Velstack, e.g. 0248297302."""
        if not phone:
            return phone
        s = str(phone).strip()
        # strip common decorations
        s = s.replace('+', '').replace(' ', '').replace('-', '').replace('(', '').replace(')', '')
        # If starts with country code 233, convert to local with leading 0
        if s.startswith('233'):
            return '0' + s[3:]
        # If starts with a single leading 0, assume correct local format
        if s.startswith('0'):
            return s
        # If 9 digits (missing leading zero), add 0
        if len(s) == 9:
            return '0' + s
        # Otherwise return as-is
        return s

    def send(self, recipients: List[str], message: str, sender_id: Optional[str] = None) -> SMSResponse:
        if not recipients:
            raise ValueError('At least one recipient is required')

        # Normalize recipients to local format (Velstack quick API expects local numbers)
        local_recipients = [self._to_local(r) for r in recipients]

        payload = {
            "sender": sender_id or self.sender_id,
            "title": "Notification",
            "message": message,
            "recipient": local_recipients,
        }

        return self._post('/sms/quick', payload)

    def _post(self, endpoint: str, payload: dict) -> SMSResponse:
        try:
            url = f"{self.BASE_URL}{endpoint}"
            # Debug: print request details to compare with working Postman/curl
            print("[VelstackDebug] URL:", url)
            try:
                print("[VelstackDebug] headers:", dict(self.session.headers))
            except Exception:
                print("[VelstackDebug] headers: <unprintable>")
            try:
                print("[VelstackDebug] payload:", payload)
            except Exception:
                print("[VelstackDebug] payload: <unprintable>")

            resp = self.session.post(url, json=payload, timeout=30)
            try:
                data = resp.json()
            except ValueError:
                return SMSResponse(success=False, message='Invalid JSON response', raw={'text': resp.text})

            if resp.ok:
                # Attempt to extract common fields
                data_obj = data.get('data') or data
                message_id = None
                status = None
                recipient = None
                if isinstance(data_obj, dict):
                    message_id = data_obj.get('id') or data_obj.get('message_id')
                    status = data_obj.get('status')
                    recipient = data_obj.get('recipient')

                return SMSResponse(
                    success=True,
                    message=data.get('message', 'SMS sent'),
                    message_id=message_id,
                    status=status,
                    recipient=recipient,
                    raw=data,
                )

            return SMSResponse(success=False, message=data.get('message', f'HTTP {resp.status_code}'), raw=data)

        except requests.exceptions.ConnectionError:
            return SMSResponse(success=False, message='Connection error — check your network')
        except requests.exceptions.Timeout:
            return SMSResponse(success=False, message='Request timed out')
        except requests.exceptions.RequestException as e:
            return SMSResponse(success=False, message=str(e))

