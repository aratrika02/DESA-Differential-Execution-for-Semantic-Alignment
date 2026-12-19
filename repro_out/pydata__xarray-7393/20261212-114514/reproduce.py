import numpy as np
import xarray as xr

ds = xr.Dataset(coords={"a": np.array([0], dtype="i4")})

orig = ds["a"].values
stacked = ds.stack(b=("a",))["a"].values

print("original dtype:", orig.dtype)
print("stacked  dtype:", stacked.dtype)
print("equal:", orig.dtype == stacked.dtype)

if orig.dtype != stacked.dtype:
    print(
        "BUG: stack changed the coordinate dtype from "
        f"{orig.dtype!r} to {stacked.dtype!r}"
    )
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
