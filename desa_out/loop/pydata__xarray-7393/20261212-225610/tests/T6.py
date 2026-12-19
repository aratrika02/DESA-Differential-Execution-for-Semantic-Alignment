from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0], dtype='i4')})
    restored = ds.stack(b=('a',)).unstack('b')
    observe('restored_dtype', restored['a'].values.dtype.name)
    observe('restored_labels', restored['a'].values.tolist())


case('stack_unstack', lambda: run())
