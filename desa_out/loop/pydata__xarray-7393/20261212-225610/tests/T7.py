from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0], dtype='i4')})
    st = ds.stack(b=('a',), create_index=False)
    observe('coord_dtype', st['a'].values.dtype.name)
    observe('index_keys', sorted(st.xindexes))


case('without_index', lambda: run())
