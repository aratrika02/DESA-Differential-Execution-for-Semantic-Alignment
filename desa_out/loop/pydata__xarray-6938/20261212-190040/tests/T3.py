from desa_obs import case, observe
import numpy as np
import xarray as xr


def swap_twice():
    nz = 11
    ds = xr.Dataset(data_vars={'y': ('z', np.linspace(0.0, 1.0, nz)), 'lev': ('z', np.arange(nz) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    observe('first_result_sizes', dict(source.swap_dims(z='lev').sizes))
    return dict(source.swap_dims(z='lev').sizes)


case('second_result_sizes', lambda: swap_twice())
