import logging

from rest_framework.views import exception_handler

logger = logging.getLogger("clipping.api")


def logged_exception(exc, context):
    response = exception_handler(exc, context)
    status = 500
    if response is not None:
        status = response.status_code
    method, path = request_label(context.get("request"))
    logger.error("%s %s %s %s", method, path, status, exc)
    return response


def request_label(request):
    if request is None:
        return "-", "-"
    return request.method, request.get_full_path()
