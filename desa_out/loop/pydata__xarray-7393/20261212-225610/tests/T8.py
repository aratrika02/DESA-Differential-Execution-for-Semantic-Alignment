from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0, 1], dtype='i8')})
    ds['a'].attrs['units'] = 'm'
    coord = ds.stack(b=('a',))['a']
    observe('coord_dtype', coord.values.dtype.name)
    observe('coord_units', coord.attrs.get('units'))


case('int64_level', lambda: run())
