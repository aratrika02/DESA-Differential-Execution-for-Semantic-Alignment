from desa_obs import case, observe
import xarray as xr


def dict_split():
    ds = xr.Dataset({'a': 0, 'b': -1})
    other = {'b': xr.DataArray(1), 'c': xr.DataArray(2)}
    res = ds.merge(other, overwrite_vars='b')
    return {k: int(res[k].values) for k in ['a', 'b', 'c']}


def da_extra():
    ds = xr.Dataset({'a': ('x', [10, 20]), 'b': ('x', [0, 0])}, coords={'x': [0, 1]})
    da = xr.DataArray([1, 2], dims='x', coords={'x': [0, 1]}, name='b')
    res = ds.merge(da, overwrite_vars=['b', 'zzz'])
    return {
        'vars': sorted(str(k) for k in res.data_vars),
        'a': res['a'].values.tolist(),
        'b': res['b'].values.tolist(),
    }


case('dict_overwrite_split', dict_split)
case('dataarray_overwrite_extra', da_extra)
