"""Reproduce: method_decorator() should preserve wrapper assignments.

A decorator that uses functools.wraps() on the function it receives fails when
applied to a method through method_decorator(), because the object handed to
the decorator is a functools.partial (no __name__, __module__, ...).
"""
import functools
import logging

from django.utils.decorators import method_decorator

logger = logging.getLogger('repro')


def logger_dec(func):
    @functools.wraps(func)
    def inner(*args, **kwargs):
        try:
            result = func(*args, **kwargs)
        except Exception as e:
            result = str(e)
        finally:
            logger.debug(
                "%s called with args: %s and kwargs: %s resulting: %s",
                func.__name__, args, kwargs, result,
            )
        return result
    return inner


class Test:
    @method_decorator(logger_dec)
    def hello_world(self):
        return "hello"


try:
    result = Test().hello_world()
except AttributeError as exc:
    print("AttributeError: %s" % exc)
    print("BUG_REPRODUCED")
else:
    print("hello_world() returned: %r" % (result,))
    print("BUG_NOT_REPRODUCED")
