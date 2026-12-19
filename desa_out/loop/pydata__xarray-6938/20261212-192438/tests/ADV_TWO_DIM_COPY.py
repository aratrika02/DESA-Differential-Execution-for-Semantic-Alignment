from desa_obs import case, observe
import numpy as np
import xarray as xr


def make():
    lev = xr.IndexVariable('z', np.arange(4) * 10)
    return xr.Dataset(
        {'v': (('x', 'z'), np.arange(12.0).reshape(3, 4))},
        coords={'x': [1, 2, 3], 'lev': lev},
    )


def scenario():
    orig = make()
    cp = orig.copy()
    res = cp.swap_dims(z='lev')
    observe('result_sizes', dict(res.sizes))
    observe('copy_lev_dims_after', list(cp.variables['lev'].dims))
    observe('orig_lev_dims_after', list(orig.variables['lev'].dims))


def twice():
    ds = make()
    ds.swap_dims(z='lev')
    return dict(ds.swap_dims(z='lev').sizes)


def roundtrip():
    ds = make()
    return dict(ds.swap_dims(z='lev').swap_dims(lev='z').sizes)


case('copy_swap_scenario', lambda: scenario())
case('second_swap_sizes', lambda: twice())
case('roundtrip_sizes', lambda: roundtrip())
