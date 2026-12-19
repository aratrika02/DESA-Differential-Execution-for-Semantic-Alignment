from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0, 1], dtype='i4')})
    coord = ds.stack(b=('a',))['a']
    observe('declared_dtype', coord.dtype.name)
    observe('scalar_dtype', coord.variable[0].values.dtype.name)
    observe('data_dtype', coord.data.dtype.name)


case('level_access', lambda: run())
