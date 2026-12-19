from desa_obs import case, observe
import xarray as xr


def run():
    ds = xr.Dataset({'a': ('x', [10, 20]), 'b': ('x', [0, 0])}, coords={'x': [0, 1]})
    da = xr.DataArray([1, 2], dims='x', coords={'x': [0, 1]}, name='b')
    res = ds.merge(da, overwrite_vars=['b', 'zzz'])
    return {
        'vars': sorted(str(k) for k in res.data_vars),
        'b': res['b'].values.tolist(),
        'a': res['a'].values.tolist(),
    }


case('overwrite_extra', run)
