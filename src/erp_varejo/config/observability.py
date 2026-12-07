import contextvars
import logging
import re
from time import perf_counter
from uuid import uuid4

from rest_framework.views import exception_handler


request_id_context = contextvars.ContextVar("erp_request_id", default="-")
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
http_logger = logging.getLogger("erp_varejo.http")
api_logger = logging.getLogger("erp_varejo.api")


def current_request_id():
    return request_id_context.get()


class RequestObservabilityMiddleware:
    """Adds a safe correlation ID and logs HTTP metadata without request bodies."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _REQUEST_ID_PATTERN.fullmatch(incoming) else uuid4().hex
        request.request_id = request_id
        token = request_id_context.set(request_id)
        started_at = perf_counter()
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request_id
            status_code = response.status_code
            duration_ms = round((perf_counter() - started_at) * 1000, 2)
            if status_code >= 500:
                log = http_logger.error
            elif status_code >= 400:
                log = http_logger.warning
            else:
                log = http_logger.info
            user = getattr(request, "user", None)
            user_id = getattr(user, "pk", None) if getattr(user, "is_authenticated", False) else None
            store_id = request.headers.get("X-ERP-Store-ID", "-")
            if not store_id.isdigit():
                store_id = "invalid" if store_id != "-" else "-"
            log(
                "http_request request_id=%s method=%s path=%s status=%s duration_ms=%s user_id=%s store_id=%s",
                request_id, request.method, request.path[:240], status_code, duration_ms,
                user_id if user_id is not None else "anonymous", store_id,
            )
            return response
        except Exception as exc:
            duration_ms = round((perf_counter() - started_at) * 1000, 2)
            http_logger.error(
                "http_request_unhandled request_id=%s method=%s path=%s duration_ms=%s exception_type=%s",
                request_id, request.method, request.path[:240], duration_ms, type(exc).__name__,
            )
            raise
        finally:
            request_id_context.reset(token)


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    request = context.get("request")
    request_id = getattr(request, "request_id", "") or current_request_id()
    if response is not None:
        if request_id != "-":
            response["X-Request-ID"] = request_id
            if isinstance(response.data, dict):
                response.data = {**response.data, "request_id": request_id}
        api_logger.warning(
            "api_exception request_id=%s status=%s exception_type=%s",
            request_id, response.status_code, type(exc).__name__,
        )
    return response
