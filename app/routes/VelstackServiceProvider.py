import requests
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SMSResponse:
    success: bool
    message: str
    message_id: Optional[str] = None
    status: Optional[str] = None
    recipient: Optional[str] = None
    raw: dict = field(default_factory=dict)


class VelstackSMS:
    """
    Velstack SMS Provider

    Usage:
        sms = VelstackSMS(api_key="your-api-key", sender_id="VELSTACK")
        response = sms.send(to="+233201234567", message="Hello!")
    """

    BASE_URL = "https://api.velstack.com/v"

    def __init__(self):
      
        api_key = "sk_live_NLivjrgZNpuo1gjySSaPAXrEBhzeDzB9BycFSQVv"
        sender_id = "RRC"
        

        self.api_key = api_key
        self.sender_id = sender_id
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

 
    def send(self, recipients: list[str], message: str, sender_id: Optional[str] = None) -> SMSResponse:
        """
        Send the same SMS to multiple recipients.

        Args:
            recipients: List of phone numbers in E.164 format
            message:    SMS message body
            sender_id:  Override the default sender ID

        Returns:
            SMSResponse
        """
        if not recipients:
            raise ValueError("At least one recipient is required")

        payload = {
            "title": "CHURCH",
            "recipient": recipients,
            "message": message,
            "sender": sender_id or self.sender_id,
        }

        return self._post("/sms/quick", payload)

   
    def _post(self, endpoint: str, payload: dict) -> SMSResponse:
        try:
            url = f"{self.BASE_URL}{endpoint}"
            print(f"[VelstackAPI] URL: {url}")
            print(f"[VelstackAPI] Payload: {payload}")
            resp = self.session.post(url, json=payload, timeout=30)
            print(f"[VelstackAPI] Status: {resp.status_code}")
            print(f"[VelstackAPI] Response: {resp.text[:500]}")
            data = resp.json()

            if resp.ok:
                return SMSResponse(
                    success=True,
                    message=data.get("message", "SMS sent successfully"),
                    message_id=data.get("data", {}).get("id"),
                    status=data.get("data", {}).get("status"),
                    recipient=data.get("data", {}).get("recipient"),
                    raw=data,
                )

            return SMSResponse(
                success=False,
                message=data.get("message", "Request failed"),
                raw=data,
            )

        except requests.exceptions.ConnectionError:
            return SMSResponse(success=False, message="Connection error — check your network")
        except requests.exceptions.Timeout:
            return SMSResponse(success=False, message="Request timed out")
        except requests.exceptions.RequestException as e:
            return SMSResponse(success=False, message=str(e))
        except ValueError:
            return SMSResponse(success=False, message="Invalid JSON response from server")

