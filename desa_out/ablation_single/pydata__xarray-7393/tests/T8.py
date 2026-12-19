from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    arr = xr.DataArray(np.arange(6).reshape(2, 3),
                       coords=[('x', ['a', 'b']), ('y', np.array([0, 1, 2], dtype='i4'))])
    stacked = arr.stack({'z': ('x', 'y')})
    observe('y_dtype', str(stacked['y'].values.dtype))
    observe('product', [[str(x), int(y)] for x, y in stacked.indexes['z']])


case('dataarray_stack', lambda: run())
