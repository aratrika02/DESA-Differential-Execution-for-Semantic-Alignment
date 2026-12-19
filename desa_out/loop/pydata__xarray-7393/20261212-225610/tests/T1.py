from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([0], dtype='i4')})
    st = ds.stack(b=('a',))
    observe('source_dtype', ds['a'].values.dtype.name)
    observe('stacked_dtype', st['a'].values.dtype.name)
    observe('stacked_values', st['a'].values.tolist())
    observe('index_keys', sorted(st.xindexes))


case('reported_stack', lambda: run())
