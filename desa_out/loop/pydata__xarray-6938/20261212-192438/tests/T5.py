from desa_obs import case, observe
import numpy as np
import xarray as xr


def select_after_swap():
    nz = 11
    ds = xr.Dataset(data_vars={'y': ('z', np.linspace(0.0, 1.0, nz)), 'lev': ('z', np.arange(nz) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    source.swap_dims(z='lev')
    return dict(source.isel(z=0).sizes)


case('source_isel_sizes', lambda: select_after_swap())
