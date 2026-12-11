"""SMS senders and the dummy HTTP backend."""

import json
import uuid

import requests
from django.conf import settings

from apps.messaging.services import (
    MessageBackendNotConfigured,
    MessageSendError,
    RenderedMessage,
)

from .base import ConfiguredBackendSender


class SMSSender(ConfiguredBackendSender):
    """Sender facade for the SMS channel."""

    message_type = "sms"


class DummySMSBackend(SMSSender):
    """Development SMS backend that POSTs to an HTTP endpoint."""

    def send(self, rendered_message: RenderedMessage):
        # Concrete backends validate directly; calling super().send() would
        # delegate back to this class and recurse.
        self._validate_message_type(rendered_message)
        endpoint = getattr(settings, "MESSAGING_DUMMY_SMS_ENDPOINT", None)
        if not endpoint:
            raise MessageBackendNotConfigured(
                "MESSAGING_DUMMY_SMS_ENDPOINT is required for DummySMSBackend"
            )
        phone_number = rendered_message.recipient.get("phone_number")
        if not phone_number:
            raise MessageSendError("SMS recipient must include a 'phone_number'")

        provider_message_id = str(uuid.uuid4())
        payload = {
            "text": json.dumps(
                {
                    "phone_number": phone_number,
                    "message": rendered_message.body,
                    "message_key": rendered_message.message_key,
                    "category": rendered_message.category,
                    "provider_message_id": provider_message_id,
                }
            )
        }

        try:
            response = requests.post(
                endpoint,
                json=payload,
                timeout=getattr(settings, "MESSAGING_DUMMY_SMS_TIMEOUT", 30),
            )
            response.raise_for_status()
        except requests.HTTPError as exc:
            # str(exc) embeds the endpoint URL, which can carry credentials
            # (e.g. a Google Chat webhook's key/token); report the status only.
            raise MessageSendError(
                f"SMS delivery failed: HTTP {exc.response.status_code}"
                if exc.response is not None
                else "SMS delivery failed: HTTP error"
            ) from exc
        except requests.RequestException as exc:
            raise MessageSendError(f"SMS delivery failed: {type(exc).__name__}") from exc
        return provider_message_id
