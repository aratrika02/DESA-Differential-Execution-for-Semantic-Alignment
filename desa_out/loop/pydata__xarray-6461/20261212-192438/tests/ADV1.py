from desa_obs import case, observe
import numpy as np
import xarray as xr

cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})

def da_where():
    da = xr.DataArray([1, 2], dims='x', attrs={'attr': 'self'})
    r = da.where(cond, 0)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

def ds_where():
    ds = xr.Dataset({'a': ('x', [1, 2])}, attrs={'attr': 'ds'})
    r = ds.where(cond, 0)
    return {'values': r['a'].values.tolist(), 'attrs': dict(r.attrs)}

def nd_x():
    r = xr.where(cond, np.array([1, 1]), 0, keep_attrs=True)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

case('dataarray_where_method', da_where)
case('dataset_where_method', ds_where)
case('ndarray_x_keep_attrs', nd_x)
