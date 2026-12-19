from desa_obs import case, observe
import numpy as np
import xarray as xr


def make():
    lev = xr.IndexVariable('z', np.arange(5) * 10)
    return xr.Dataset({'y': ('z', np.linspace(0.0, 1.0, 5))}, coords={'lev': lev})


def scenario():
    ds = make()
    da = ds['y']
    res = da.swap_dims(z='lev')
    observe('result_dims', list(res.dims))
    observe('da_lev_dims_after', list(da.coords['lev'].dims))
    observe('parent_lev_dims_after', list(ds.variables['lev'].dims))


def twice():
    ds = make()
    ds['y'].swap_dims(z='lev')
    return dict(ds.swap_dims(z='lev').sizes)


case('dataarray_swap_scenario', lambda: scenario())
case('second_swap_sizes', lambda: twice())
