import hashlib
import secrets

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render

from ratings import providers


class ContentSecurityPolicyMiddleware:
    """Add a nonce-based CSP and a small set of browser security headers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        nonce = secrets.token_urlsafe(16)
        request.csp_nonce = nonce
        response = self.get_response(request)
        response.headers.setdefault(
            'Permissions-Policy',
            'camera=(), microphone=(), geolocation=(), payment=()',
        )
        image_sources = ' '.join(
            ["'self'", *providers.csp_image_sources()]
        )
        if request.path.startswith('/admin/'):
            response.headers.setdefault(
                'Content-Security-Policy',
                (
                    "default-src 'self'; "
                    "script-src 'self' 'unsafe-inline'; "
                    "style-src 'self' 'unsafe-inline'; "
                    f"img-src {image_sources}; "
                    "font-src 'self'; "
                    "connect-src 'self'; "
                    "frame-ancestors 'none'; "
                    "base-uri 'self'; "
                    "form-action 'self'"
                ),
            )
        else:
            response.headers.setdefault(
                'Content-Security-Policy',
                (
                    "default-src 'self'; "
                    f"script-src 'self' 'nonce-{nonce}'; "
                    "style-src 'self'; "
                    f"img-src {image_sources}; "
                    "font-src 'self'; "
                    "connect-src 'self'; "
                    "form-action 'self'; "
                    "base-uri 'self'; "
                    "object-src 'none'; "
                    "frame-ancestors 'none'"
                ),
            )
        return response


class LoginRateLimitMiddleware:
    """Slow down failed authentication attempts per IP and per account."""

    auth_paths = {
        '/accounts/login/': 'login',
        '/admin/login/': 'login',
        '/accounts/register/': 'register',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        auth_group = (
            self.auth_paths.get(request.path)
            if request.method == 'POST'
            else None
        )
        ip_key = combo_key = None
        ip_attempts = combo_attempts = 0
        if auth_group is not None:
            ip_key = self._ip_key(request)
            combo_key = self._attempt_key(request, auth_group)
            ip_attempts = cache.get(ip_key, 0)
            combo_attempts = cache.get(combo_key, 0)
            if (
                ip_attempts >= settings.LOGIN_RATE_LIMIT_IP_ATTEMPTS
                or combo_attempts >= settings.LOGIN_RATE_LIMIT_ATTEMPTS
            ):
                response = render(
                    request,
                    'ratings/rate_limited.html',
                    status=429,
                )
                response['Retry-After'] = str(
                    settings.LOGIN_RATE_LIMIT_WINDOW
                )
                return response

        response = self.get_response(request)

        if auth_group is not None:
            if getattr(request.user, 'is_authenticated', False):
                cache.delete(combo_key)
                if auth_group == 'register':
                    cache.set(
                        ip_key,
                        ip_attempts + 1,
                        timeout=settings.LOGIN_RATE_LIMIT_WINDOW,
                    )
            else:
                cache.set(
                    ip_key,
                    ip_attempts + 1,
                    timeout=settings.LOGIN_RATE_LIMIT_WINDOW,
                )
                cache.set(
                    combo_key,
                    combo_attempts + 1,
                    timeout=settings.LOGIN_RATE_LIMIT_WINDOW,
                )
        return response

    def _attempt_key(self, request, auth_group):
        raw = self._rate_limit_identity(request, auth_group)
        return 'auth-rate-limit:' + hashlib.sha256(raw).hexdigest()

    def _ip_key(self, request):
        raw = self._client_ip(request).encode('utf-8')
        return 'auth-rate-limit-ip:' + hashlib.sha256(raw).hexdigest()

    def _rate_limit_identity(self, request, auth_group):
        username = (request.POST.get('username') or '').strip().casefold()
        return f'{self._client_ip(request)}|{auth_group}|{username}'.encode(
            'utf-8'
        )

    def _client_ip(self, request):
        if settings.TRUST_PROXY_HEADERS:
            forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
            if forwarded:
                return forwarded.split(',')[-1].strip()
        return request.META.get('REMOTE_ADDR', 'unknown')
