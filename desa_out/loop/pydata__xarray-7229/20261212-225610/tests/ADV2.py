from desa_obs import case, observe
import numpy as np
import xarray as xr

def run_var():
    v = xr.Variable(('x',), np.array([1.0, 2.0]), attrs={'a': 'v'})
    c = xr.Variable(('x',), np.array([True, False]))
    res = v.where(c)
    observe('var_where_attrs', dict(res.attrs))
    observe('var_where_isnan', np.isnan(res.values).tolist())

def run_ds():
    ds = xr.Dataset({'a': ('x', [1.0, -1.0, 2.0])}, coords={'x': ('x', [0, 1, 2], {'units': 'm'})})
    res = ds.where(ds > 0, drop=True)
    observe('ds_drop_x_attrs', dict(res.coords['x'].attrs))
    observe('ds_drop_a_values', res['a'].values.tolist())

def run_gb():
    da = xr.DataArray([1.0, 2.0, 3.0, 4.0], dims='x', coords={'g': ('x', [0, 0, 1, 1])})
    res = da.groupby('g').where(da > 2)
    observe('groupby_where_notnull', res.notnull().values.tolist())

case('variable_where', lambda: run_var())
case('dataset_where_drop', lambda: run_ds())
case('groupby_where', lambda: run_gb())
