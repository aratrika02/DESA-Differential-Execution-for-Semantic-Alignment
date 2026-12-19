from desa_obs import case, observe
import xarray as xr


def attempt(mapping, message_name):
    source = xr.Dataset({'x': [1, 2, 3], 'y': ('x', list('abc')), 'z': 42})
    try:
        return dict(source.swap_dims(mapping).sizes)
    except ValueError as exc:
        observe(message_name, str(exc))
        raise


case('missing_dimension', lambda: attempt({'y': 'x'}, 'missing_dimension_message'))
case('scalar_replacement', lambda: attempt({'x': 'z'}, 'scalar_replacement_message'))
