from desa_obs import case, observe
import numpy as np
import xarray as xr


def concat_case():
    s1 = xr.Dataset(coords={'a': np.array([0], dtype='i4')}).stack(b=('a',))
    s2 = xr.Dataset(coords={'a': np.array([1], dtype='i4')}).stack(b=('a',))
    out = xr.concat([s1, s2], dim='b')
    observe('concat_vals', out['a'].values.tolist())
    return out['a'].values.dtype.name


def fancy_case():
    ds = xr.Dataset(coords={'a': np.array([1, 2, 3], dtype='i4')})
    sub = ds.stack(b=('a',)).isel(b=[1, 0])
    observe('fancy_isel_vals', sub['a'].values.tolist())
    return sub['a'].values.dtype.name


def scalar_case():
    ds = xr.Dataset(coords={'a': np.array([1, 2, 3], dtype='i4')})
    sub = ds.stack(b=('a',)).isel(b=1)
    return sub['a'].values.dtype.name


case('concat_dtype', concat_case)
case('fancy_isel_dtype', fancy_case)
case('scalar_isel_dtype', scalar_case)
