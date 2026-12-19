import numpy as np
import xarray as xr

dta = xr.DataArray([1.0, 1.0, 1.0])
wgt = xr.DataArray(np.array([1, 1, 0], dtype=bool))

print("xarray version:", xr.__version__)
print("dta:", dta.values)
print("wgt:", wgt.values, wgt.dtype)

# The internal sum of weights, as described in the issue
sow = xr.dot(dta.notnull(), wgt)
print("xr.dot(dta.notnull(), wgt) =", sow.values, sow.dtype)

result = dta.weighted(wgt).mean()
print("dta.weighted(wgt).mean() =", result.values, result.dtype)

expected = 1.0
if not np.isclose(float(result.values), expected):
    print(
        "BUG: weighted mean with boolean weights returned %r, expected %r"
        % (float(result.values), expected)
    )
    print("BUG_REPRODUCED")
else:
    print("weighted mean with boolean weights returned the expected value")
    print("BUG_NOT_REPRODUCED")
