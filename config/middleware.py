"""Refuses a request whose body is too large before any of it is read."""
from django.conf import settings
from django.http import JsonResponse

# Anyone can call these without signing in, and they take a few short fields.
OPEN_PATHS = ("/api/auth/", "/api/public/")
OPEN_MAX_BYTES = 64 * 1024


class BodySizeLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        most = OPEN_MAX_BYTES if request.path.startswith(OPEN_PATHS) else settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        try:
            size = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0  # Django reads nothing then
        if size > most:
            return JsonResponse({"detail": "The request is too large."}, status=413)
        return self.get_response(request)
