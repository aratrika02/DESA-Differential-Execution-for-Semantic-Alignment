from desa_obs import case, observe
import numpy as np
import xarray as xr


def labeled(values, attrs=None):
    return xr.DataArray(values, dims='time', coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
    }, attrs=attrs)


def attrless():
    air = labeled([12, 13])
    return dict(xr.where(True, air, air, keep_attrs=True).time.attrs)


def numpy_x():
    cond = labeled([True, False], {'role': 'mask'})
    y = labeled([3, 4], {'units': 'degK'})
    result = xr.where(cond, np.array([10, 20]), y, keep_attrs=True)
    observe('numpy_x_data_attrs', dict(result.attrs))
    return dict(result.time.attrs)


case('attrless_dataarray_time_attrs', lambda: attrless())
case('numpy_x_time_attrs', lambda: numpy_x())
