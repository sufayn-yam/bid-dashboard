# Run every test with the pyarrow-backed string dtype the Windows install uses, so masks built through
# .map()/.apply() on string columns (which stay string-typed when the frame is empty) are caught here.
import pandas as pd
try:
    import pyarrow  # noqa: F401
    pd.options.mode.string_storage = "pyarrow"
except ImportError:
    pass
