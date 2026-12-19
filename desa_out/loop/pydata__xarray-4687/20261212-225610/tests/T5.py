from desa_obs import case, observe
import xarray as xr

def make_array():
    return xr.DataArray([0, 2], dims='x', name='a', attrs={'units': 'm'})

def array_metadata():
    da = make_array()
    result = da.where(da > 1, -1)
    return {'name': result.name, 'attrs': dict(result.attrs)}

def dataset_metadata():
    ds = xr.Dataset({'a': make_array()}, attrs={'title': 'measurements'})
    result = ds.where(ds > 1, -1)
    return {'dataset': dict(result.attrs), 'a': dict(result['a'].attrs)}

case('array_metadata', lambda: array_metadata())
case('dataset_metadata', lambda: dataset_metadata())
