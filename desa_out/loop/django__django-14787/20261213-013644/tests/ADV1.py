from desa_obs import case, observe
from functools import wraps

from django.conf import settings
if not settings.configured:
    settings.configure()

from django.http import HttpRequest
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters

seen = []


def logger_dec(func):
    @wraps(func)
    def inner(*args, **kwargs):
        seen.append(func.__name__)
        return func(*args, **kwargs)
    return inner


class V:
    @method_decorator([sensitive_post_parameters('password'), logger_dec])
    def view(self, request, x):
        return 'ok:' + x


request = HttpRequest()


def run():
    return V().view(request, '1')


case('view_result', run)
observe('seen_names', list(seen))
observe('sensitive_params', list(getattr(request, 'sensitive_post_parameters', [])))
observe('public_name', V.view.__name__)
