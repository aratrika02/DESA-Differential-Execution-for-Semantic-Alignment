from desa_obs import case, observe
import numpy as np
import xarray as xr

def make_data():
    data = xr.DataArray(np.ones([10, 10], dtype=np.int8))
    data.attrs['attr_1'] = 'test1'
    data.attrs['attr_2'] = 'test2'
    return data

def selection():
    data = make_data()
    result = xr.where(data == 1, 5, 0)
    return {'shape': list(result.shape), 'all_five': bool((result.values == 5).all())}

def retained():
    data = make_data()
    with xr.set_options(keep_attrs=True):
        return dict(xr.where(data == 1, 5, 0).attrs)

case('default_selection', lambda: selection())
case('global_keep_attrs', lambda: retained())
