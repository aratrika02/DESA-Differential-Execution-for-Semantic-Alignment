from desa_obs import case, observe
import numpy as np
import xarray as xr


def stacked_dtype(labels, dtype):
    ds = xr.Dataset(coords={'a': np.array(labels, dtype=dtype)})
    return ds.stack(b=('a',))['a'].values.dtype.name


case('float32_level', lambda: stacked_dtype([0.5, 1.25], 'f4'))
case('uint8_level', lambda: stacked_dtype([0, 255], 'u1'))
