from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0], dtype='i4')})
    stacked = ds.stack(b=('a',))
    observe('source_dtype', str(ds['a'].values.dtype))
    return str(stacked['a'].values.dtype)


case('stacked_dtype', lambda: run())
