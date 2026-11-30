"""error response for the whole API:  {"code": "...", "message": "...", "fields": {...}}"""
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler


class WarehouseError(APIException):
    """Business-rule failure with a stable machine-readable code for the UI."""

    status_code = status.HTTP_409_CONFLICT

    def __init__(self, code, message, status_code=None, fields=None):
        super().__init__(detail=message, code=code)
        self.code = code
        self.message = message
        self.fields = fields or {}
        if status_code:
            self.status_code = status_code


def _flatten(detail):
    if isinstance(detail, dict):
        return {k: _flatten(v) if isinstance(v, dict) else [str(i) for i in (v if isinstance(v, list) else [v])]
                for k, v in detail.items()}
    return {"non_field_errors": [str(i) for i in (detail if isinstance(detail, list) else [detail])]}


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None  # unexpected errors become a normal 500 (logged by Django)
    if isinstance(exc, WarehouseError):
        response.data = {"code": exc.code, "message": exc.message, "fields": exc.fields}
    elif isinstance(exc, ValidationError):
        response.data = {
            "code": "validation_error",
            "message": "Some fields need attention.",
            "fields": _flatten(exc.detail),
        }
    else:
        code = getattr(exc.detail, "code", None) or getattr(exc, "default_code", "error")
        response.data = {"code": code, "message": str(exc.detail), "fields": {}}
    return response
