from desa_obs import case, observe
import xarray as xr


def dataset():
    return xr.Dataset({'x': [1, 2, 3], 'y': ('x', list('abc')), 'z': 42})


case('missing_source_dimension', lambda: dataset().swap_dims({'y': 'x'}))
case('scalar_replacement', lambda: dataset().swap_dims({'x': 'z'}))
