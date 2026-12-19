from desa_obs import case, observe
import numpy as np
import pandas as pd
from xarray.core.indexing import PandasIndexingAdapter


def materialize():
    index = pd.Index([0, 1], dtype='int64')
    values = np.asarray(PandasIndexingAdapter(index, dtype=np.int32))
    return {'dtype': str(values.dtype), 'labels': values.tolist()}


case('single_index_array', lambda: materialize())
