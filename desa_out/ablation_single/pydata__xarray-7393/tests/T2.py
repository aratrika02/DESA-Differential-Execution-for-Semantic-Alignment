from desa_obs import case, observe
import numpy as np
import xarray as xr


def stacked_dtype(dtype):
    ds = xr.Dataset(coords={'a': np.array([1, 3], dtype=dtype)})
    return str(ds.stack(b=('a',))['a'].values.dtype)


case('float32_level', lambda: stacked_dtype('f4'))
case('uint8_level', lambda: stacked_dtype('u1'))
case('int16_level', lambda: stacked_dtype('i2'))
