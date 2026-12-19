from desa_obs import case, observe
import xarray as xr


def run():
    air = xr.DataArray([12, 13], dims='time', coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
        'aux': ('time', [100, 200], {'long_name': 'Sensor height', 'units': 'm'}),
    }, attrs={'long_name': 'air', 'units': 'degK'})
    result = xr.where(True, air, air, keep_attrs=True)
    observe('aux_attrs', dict(result.coords['aux'].attrs))
    observe('time_attrs', dict(result.coords['time'].attrs))


case('dimension_and_auxiliary_coordinates', lambda: run())
