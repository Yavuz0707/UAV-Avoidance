"""Print a numerical report for four analytic scalar potentials."""

from dataclasses import asdict
import json
from platform import python_version
from time import perf_counter

import numpy as np

from .interval import Grid, diagnose


def main() -> None:
    grid = Grid(-2, 3, 1001)
    examples = (
        ("quadratic", lambda x: x**2, lambda x: 2*x),
        ("asymmetric_double_well", lambda x: x**4/4 - x**3/3 - x**2, lambda x: (x+1)*x*(x-2)),
        ("stationary_inflection", lambda x: x**3, lambda x: 3*x**2),
        ("flat_bottom", lambda x: np.maximum(np.abs(x)-0.5, 0)**2,
         lambda x: 2*np.sign(x)*np.maximum(np.abs(x)-0.5, 0)),
    )
    report = {"schema_version": 1, "runtime": {"python": python_version(), "numpy": np.__version__}, "fields": {}}
    for name, field, derivative in examples:
        start = perf_counter()
        result = diagnose(field, grid, analytic_derivative=derivative, gradient_tolerance=1e-4)
        report["fields"][name] = asdict(result) | {"execution_seconds": perf_counter() - start}
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
