from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    arr = xr.DataArray([20, 10], dims=('a',),
                       coords={'a': np.array([2, 1], dtype='i4')})
    st = arr.stack(b=('a',))
    observe('coord_dtype', st.coords['a'].values.dtype.name)
    observe('stacked_data', st.values.tolist())


case('dataarray_stack', lambda: run())
