from desa_obs import case, observe
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

from django.http import HttpRequest
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters


class View:
    @method_decorator(sensitive_post_parameters('password'))
    def post(self, request, identifier, *, prefix):
        return f'{prefix}:{identifier}'


def run():
    request = HttpRequest()
    result = View().post(request, 7, prefix='record')
    return [result, list(request.sensitive_post_parameters)]


case('decorated_view', lambda: run())
