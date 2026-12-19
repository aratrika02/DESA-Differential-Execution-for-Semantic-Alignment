from desa_obs import case, observe
import xarray as xr

da = xr.DataArray([1, 1], dims='x', attrs={'attr': 'self'})
cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})
y = xr.DataArray([0, 0], dims='x', attrs={'attr': 'y'})
ds = xr.Dataset({'a': ('x', [1, 1])}, attrs={'attr': 'self'})
cds = xr.Dataset({'a': ('x', [True, False])}, attrs={'attr': 'cond'})

def run_da():
    r = da.where(cond, 0)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

def run_ds():
    r = ds.where(cds, 0)
    return {'values': r['a'].values.tolist(), 'attrs': dict(r.attrs)}

def run_where():
    r = xr.where(cond, 1, y, keep_attrs=True)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

case('dataarray_where_method', run_da)
case('dataset_where_method', run_ds)
case('xr_where_scalar_x_array_y', run_where)
