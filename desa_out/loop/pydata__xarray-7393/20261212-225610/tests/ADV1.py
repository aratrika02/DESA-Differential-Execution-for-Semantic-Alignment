from desa_obs import case, observe
import numpy as np
import xarray as xr


def set_index_case(name):
    ds = xr.Dataset(coords={'a': ('x', np.array([1, 2], dtype='i4')),
                            'c': ('x', np.array([3, 4], dtype='i2'))})
    si = ds.set_index(x=['a', 'c'])
    return si[name].values.dtype.name


def isel_case():
    ds = xr.Dataset(coords={'a': np.array([0, 1], dtype='i4')})
    sub = ds.stack(b=('a',)).isel(b=slice(0, 1))
    observe('isel_vals', sub['a'].values.tolist())
    return sub['a'].values.dtype.name


def reorder_case():
    ds = xr.Dataset(coords={'a': np.array([0, 1], dtype='i4'),
                            'c': np.array([5, 6], dtype='i2')})
    st = ds.stack(b=('a', 'c')).reorder_levels(b=['c', 'a'])
    return st['a'].values.dtype.name


def inv_case():
    ds = xr.Dataset(coords={'a': np.array([0, 1], dtype='i4')})
    st = ds.stack(b=('a',))
    xr.testing._assert_internal_invariants(st, False)
    return 'ok'


case('set_index_a', lambda: set_index_case('a'))
case('set_index_c', lambda: set_index_case('c'))
case('isel_a', isel_case)
case('reorder_a', reorder_case)
case('invariants', inv_case)
