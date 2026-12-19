from desa_obs import case, observe
from functools import wraps

from django.conf import settings
if not settings.configured:
    settings.configure()

from django.http import HttpRequest
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters


def logger_dec(func):
    @wraps(func)
    def inner(*args, **kwargs):
        func.__name__
        return func(*args, **kwargs)
    return inner


def probe(func):
    try:
        func()
    except Exception:
        pass

    @wraps(func)
    def inner(*args, **kwargs):
        return 'probed:' + func(*args, **kwargs)
    return inner


request_holder = {}


def run_view():
    class V:
        @method_decorator([sensitive_post_parameters('password'), logger_dec])
        def view(self, request, x):
            return 'ok:' + x

    request = HttpRequest()
    request_holder['r'] = request
    try:
        return V().view(request, '1')
    finally:
        observe('sensitive_marker', list(getattr(request, 'sensitive_post_parameters', [])))


def run_probe():
    class P:
        @method_decorator(probe)
        def hello(self, who):
            return who

    return P().hello('bob')


case('view_result', run_view)
case('probe_result', run_probe)
