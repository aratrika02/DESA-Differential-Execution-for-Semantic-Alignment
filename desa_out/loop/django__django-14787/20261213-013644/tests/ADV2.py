from desa_obs import case, observe

from django.utils.decorators import _multi_decorate

seen = {}
MISSING = '<missing>'


def hello(self, who):
    "Greets."
    return 'hi ' + who


def spy(func):
    def inner(*args, **kwargs):
        seen['name'] = getattr(func, '__name__', MISSING)
        seen['doc'] = getattr(func, '__doc__', MISSING)
        seen['qualname'] = getattr(func, '__qualname__', MISSING)
        seen['module'] = getattr(func, '__module__', MISSING)
        return func(*args, **kwargs)
    return inner


class C:
    pass


C.hello = _multi_decorate(spy, hello)


def run():
    return C().hello('bob')


case('call_result', run)
observe('name_ok', seen.get('name') == hello.__name__)
observe('doc_ok', seen.get('doc') == hello.__doc__)
observe('qualname_ok', seen.get('qualname') == hello.__qualname__)
observe('module_ok', seen.get('module') == hello.__module__)
