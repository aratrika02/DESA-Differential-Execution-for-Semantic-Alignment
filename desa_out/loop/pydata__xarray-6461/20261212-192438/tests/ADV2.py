from desa_obs import case, observe
import numpy as np
import xarray as xr

def fill_scalar():
    da = xr.DataArray([1.0, np.nan], dims='x', attrs={'attr': 'self'})
    r = da.fillna(0)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

def fill_da():
    da = xr.DataArray([1.0, np.nan], dims='x', attrs={'attr': 'self'})
    other = xr.DataArray([9.0, 5.0], dims='x', attrs={'attr': 'other'})
    r = da.fillna(other)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

def nd_cond():
    cond = np.array([True, False])
    x = xr.DataArray([1, 1], dims='x', attrs={'attr': 'x'})
    r = xr.where(cond, x, 0, keep_attrs=True)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

case('fillna_scalar', fill_scalar)
case('fillna_dataarray', fill_da)
case('ndarray_cond_dataarray_x', nd_cond)
