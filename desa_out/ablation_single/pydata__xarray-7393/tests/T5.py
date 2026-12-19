from desa_obs import case, observe
import numpy as np
import xarray as xr


def stacked():
    return xr.Dataset(coords={'a': np.array([0, 1, 2], dtype='i4')}).stack(b=('a',))


def slice_dtype():
    values = stacked().isel(b=slice(1, None))['a'].values
    observe('slice_labels', values.tolist())
    return str(values.dtype)


case('slice_dtype', lambda: slice_dtype())
case('copy_dtype', lambda: str(stacked().copy(deep=True)['a'].values.dtype))
