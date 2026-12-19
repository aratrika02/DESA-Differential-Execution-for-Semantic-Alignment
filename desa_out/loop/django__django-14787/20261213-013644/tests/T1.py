from desa_obs import case, observe
import functools
import logging

from django.utils.decorators import method_decorator

logger = logging.getLogger('repro')


def logger_dec(func):
    @functools.wraps(func)
    def inner(*args, **kwargs):
        try:
            result = func(*args, **kwargs)
        except Exception as exc:
            result = str(exc)
        finally:
            logger.debug(
                '%s called with args: %s and kwargs: %s resulting: %s',
                func.__name__, args, kwargs, result,
            )
        return result
    return inner


def run():
    class Test:
        @method_decorator(logger_dec)
        def hello_world(self):
            return 'hello'
    return Test().hello_world()


case('hello_result', lambda: run())
