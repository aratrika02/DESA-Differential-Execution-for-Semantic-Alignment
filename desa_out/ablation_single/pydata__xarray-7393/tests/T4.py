from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0, 1], dtype='i4')})
    coord = ds.stack(b=('a',))['a']
    observe('declared_dtype', str(coord.dtype))
    observe('data_dtype', str(coord.data.dtype))
    scalar = coord.variable[0].values
    observe('scalar', {'dtype': str(scalar.dtype), 'value': scalar.item()})


case('coordinate_access', lambda: run())
