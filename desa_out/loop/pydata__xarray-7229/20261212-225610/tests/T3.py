from desa_obs import case, observe
import xarray as xr

def run(label, attrs):
    time = xr.DataArray([0, 1, 2], dims='time', attrs={'standard_name': 'time', 'long_name': 'Time'})
    ds = xr.Dataset({'air': ('time', [0.0, 1.0, 2.0])}, coords={'time': time}, attrs=attrs)
    result = xr.where(True, ds, ds, keep_attrs=True)
    observe(label + '_time_attrs', dict(result.coords['time'].attrs))
    observe(label + '_dataset_attrs', dict(result.attrs))

case('dataset_without_metadata', lambda: run('empty', {}))
case('dataset_with_metadata', lambda: run('tagged', {'source': 'example'}))
