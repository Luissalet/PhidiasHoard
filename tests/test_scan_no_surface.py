import numpy as np
import pytest

from phidias_hoard.errors import PhidiasError
from phidias_hoard.scan import steps


def test_a_scan_without_surface_says_so():
    line = np.array([[0.0, 0, 0], [10, 0, 0], [10, 0, 0]])
    with pytest.raises(PhidiasError, match="not enough surface"):
        steps.solid(line, np.array([[0, 1, 2]]), {})
