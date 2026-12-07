import json
import logging
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from rest_framework.exceptions import APIException

from erp_varejo.config.observability import current_request_id


logger = logging.getLogger("erp_varejo.integrations.mercadopago")


class MercadoPagoError(APIException):
    status_code = 502
    default_detail = "Não foi possível concluir a operação no Mercado Pago."
    default_code = "mercado_pago_error"

    def __init__(self, *, provider_status=None, retryable=True):
        super().__init__()
        self.provider_status = provider_status
        self.retryable = retryable


class MercadoPagoNotConfigured(APIException):
    status_code = 503
    default_detail = "Configure o token do Mercado Pago antes de habilitar o gateway."
    default_code = "mercado_pago_not_configured"


class MercadoPagoAdapter:
    """HTTP adapter for Mercado Pago Checkout Pro Orders."""

    base_url = "https://api.mercadopago.com/v1/orders"

    def _request(self, method, url, *, operation, payload=None, idempotency_key=None):
        token = settings.MERCADO_PAGO_ACCESS_TOKEN
        if not token:
            logger.error(
                "provider_request_failed request_id=%s provider=mercadopago operation=%s status=not_configured",
                current_request_id(), operation,
            )
            raise MercadoPagoNotConfigured()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        if idempotency_key:
            headers["X-Idempotency-Key"] = str(idempotency_key)
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(url, data=body, headers=headers, method=method)
        started_at = perf_counter()
        try:
            with urlopen(request, timeout=15) as response:
                result = json.loads(response.read().decode("utf-8"))
                logger.info(
                    "provider_request request_id=%s provider=mercadopago operation=%s method=%s status=%s duration_ms=%s",
                    current_request_id(), operation, method, response.status,
                    round((perf_counter() - started_at) * 1000, 2),
                )
                return result
        except HTTPError as exc:
            logger.warning(
                "provider_request_failed request_id=%s provider=mercadopago operation=%s method=%s status=%s duration_ms=%s retryable=%s",
                current_request_id(), operation, method, exc.code,
                round((perf_counter() - started_at) * 1000, 2), exc.code >= 500 or exc.code == 429,
            )
            raise MercadoPagoError(
                provider_status=f"HTTP_{exc.code}", retryable=exc.code >= 500 or exc.code == 429,
            ) from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            logger.warning(
                "provider_request_failed request_id=%s provider=mercadopago operation=%s method=%s status=unavailable duration_ms=%s exception_type=%s",
                current_request_id(), operation, method,
                round((perf_counter() - started_at) * 1000, 2), type(exc).__name__,
            )
            raise MercadoPagoError() from exc

    def create_checkout(self, attempt, title):
        amount = f"{attempt.amount:.2f}"
        payload = {
            "type": "online",
            "processing_mode": "manual",
            "external_reference": attempt.external_reference,
            "total_amount": amount,
            "items": [{"title": title[:250], "quantity": 1, "unit_price": amount}],
        }
        return self._request("POST", self.base_url, operation="checkout_create",
                             payload=payload, idempotency_key=attempt.idempotency_key)

    def get_order(self, order_id):
        return self._request("GET", f"{self.base_url}/{order_id}", operation="order_get")

    def refund_order(self, order_id, payment_id, amount, idempotency_key):
        payload = None if amount is None else {
            "transactions": [{"id": payment_id, "amount": f"{amount:.2f}"}],
        }
        return self._request(
            "POST", f"{self.base_url}/{order_id}/refund", operation="refund",
            payload=payload,
            idempotency_key=idempotency_key,
        )

    def cancel_order(self, order_id, idempotency_key):
        return self._request(
            "POST", f"{self.base_url}/{order_id}/cancel", operation="order_cancel",
            idempotency_key=idempotency_key,
        )
