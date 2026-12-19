from desa_obs import case, observe
import xarray as xr

def run():
    air = xr.DataArray([0.0, 1.0, 2.0], dims='time', coords={'time': [0, 1, 2], 'aux': ('time', [5, 6, 7], {'long_name': 'Height', 'units': 'm'})}, attrs={'long_name': 'air', 'units': 'degK'}, name='air')
    result = xr.where(True, air, air, keep_attrs=True)
    observe('aux_attrs', dict(result.coords['aux'].attrs))

case('non_index_coordinate', lambda: run())
