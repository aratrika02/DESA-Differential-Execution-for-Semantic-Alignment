from desa_obs import case, observe
import numpy as np
import xarray as xr


def make_source():
    nz = 11
    ds = xr.Dataset(data_vars={'y': ('z', np.linspace(0.0, 1.0, nz)), 'lev': ('z', np.arange(nz) * 10)})
    return ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()


def swapped():
    src = make_source()
    res = src.swap_dims(z='lev')
    observe('result_sizes', dict(res.sizes))
    return src


def to_dict_case():
    src = swapped()
    return list(src.to_dict()['data_vars']['lev']['dims'])


def dataframe_case():
    src = swapped()
    return sorted(src.to_dataframe().columns)


def transpose_case():
    src = swapped()
    return list(src.transpose('z')['lev'].dims)


case('to_dict_lev_dims', lambda: to_dict_case())
case('dataframe_columns', lambda: dataframe_case())
case('transposed_lev_dims', lambda: transpose_case())
