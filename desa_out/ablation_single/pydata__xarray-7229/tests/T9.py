from desa_obs import case, observe
import numpy as np
import xarray as xr


def arrays():
    result = xr.where(np.array([True, False]), np.array([1, 1]), np.array([0, 0]), keep_attrs=True)
    observe('is_ndarray', isinstance(result, np.ndarray))
    return result.tolist()


def variables():
    cond = xr.Variable('time', [True, False], attrs={'role': 'mask'})
    x = xr.Variable('time', [12, 13], attrs={'long_name': 'air', 'units': 'degK'})
    y = xr.Variable('time', [0, 0], attrs={'role': 'fallback'})
    result = xr.where(cond, x, y, keep_attrs=True)
    observe('is_variable', isinstance(result, xr.Variable))
    return dict(result.attrs)


case('ndarray_values', lambda: arrays())
case('variable_attrs', lambda: variables())
