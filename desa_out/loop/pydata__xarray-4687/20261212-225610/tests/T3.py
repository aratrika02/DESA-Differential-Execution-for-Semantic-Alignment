from desa_obs import case, observe
import xarray as xr

def run():
    ds = xr.Dataset({'a': ('x', [1, 2, 3])})
    ds.attrs['ds_attr'] = 'keepme'
    ds['a'].attrs['a_attr'] = 'keepme_too'
    cond = ds['a'] > 1
    with xr.set_options(keep_attrs=True):
        result = xr.where(cond, ds, -1)
    observe('dataset_attrs', dict(result.attrs))
    observe('dataset_values', result['a'].values.tolist())
    return dict(result['a'].attrs)

case('variable_attrs', lambda: run())
