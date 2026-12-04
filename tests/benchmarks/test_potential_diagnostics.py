"""Check grid diagnostics against known scalar functions."""

from dataclasses import asdict
import json
import unittest

import numpy as np

from potential_diagnostics.interval import Grid, IntervalBand, diagnose


class PotentialDiagnosticsTests(unittest.TestCase):
    def test_quadratic_center_and_boundaries(self):
        result = diagnose(lambda x: x**2, Grid(-2, 3, 501), analytic_derivative=lambda x: 2*x)
        self.assertEqual((result.sampled_minimum.x, result.sampled_minimum.value), (0.0, 0.0))
        self.assertFalse(result.sampled_minimum.at_boundary)
        self.assertTrue(result.sampled_maximum.at_boundary)
        self.assertEqual(result.sampled_maximum.x, 3.0)
        self.assertEqual(result.near_zero_gradient_bands, (IntervalBand(0.0, 0.0),))
        self.assertLess(result.max_gradient_error, 1e-10)

    def test_double_well_distinguishes_local_and_global_sampled_minima(self):
        result = diagnose(lambda x: x**4/4 - x**3/3 - x**2, Grid(-2, 3, 1001),
                          analytic_derivative=lambda x: (x+1)*x*(x-2))
        self.assertEqual([entry.kind for entry in result.local_extrema], ["minimum", "maximum", "minimum"])
        self.assertEqual([entry.band.lower for entry in result.local_extrema], [-1.0, 0.0, 2.0])
        self.assertAlmostEqual(result.local_extrema[0].value, -5/12)
        self.assertEqual(result.sampled_minimum.x, 2.0)
        self.assertAlmostEqual(result.sampled_minimum.value, -8/3)
        self.assertLess(result.max_gradient_error, 1.4e-4)

    def test_off_grid_stationary_point_is_bracketed(self):
        result = diagnose(lambda x: (x-0.37)**2, Grid(-1, 1, 11))
        self.assertEqual(len(result.gradient_sign_change_brackets), 1)
        bracket = result.gradient_sign_change_brackets[0]
        self.assertLess(bracket.lower, 0.37)
        self.assertGreater(bracket.upper, 0.37)
        self.assertAlmostEqual(result.sampled_minimum.x, 0.4)
        self.assertIsNone(result.max_gradient_error)

    def test_stationary_inflection_is_not_an_extremum(self):
        result = diagnose(lambda x: x**3, Grid(-1, 1, 41), gradient_tolerance=0.003)
        self.assertEqual(result.near_zero_gradient_bands, (IntervalBand(0.0, 0.0),))
        self.assertEqual(result.local_extrema, ())
        self.assertEqual(result.gradient_sign_change_brackets, ())
        self.assertEqual((result.sampled_minimum.x, result.sampled_maximum.x), (-1.0, 1.0))

    def test_flat_band_groups_tied_minimum_samples(self):
        result = diagnose(lambda x: np.maximum(np.abs(x)-0.5, 0)**2, Grid(-1, 1, 9))
        self.assertEqual(result.flat_bands, (IntervalBand(-0.5, 0.5),))
        self.assertEqual(len(result.local_extrema), 1)
        self.assertEqual(result.local_extrema[0].kind, "minimum")
        self.assertEqual(result.local_extrema[0].band, IntervalBand(-0.5, 0.5))
        self.assertEqual(result.sampled_minimum.x, -0.5)

    def test_constant_field_has_one_flat_band_and_no_isolated_extrema(self):
        result = diagnose(lambda x: np.full_like(x, 2.0), Grid(-1, 1, 3))
        self.assertEqual(result.flat_bands, (IntervalBand(-1.0, 1.0),))
        self.assertEqual(result.local_extrema, ())
        self.assertEqual(result.near_zero_gradient_bands, (IntervalBand(0.0, 0.0),))
        self.assertEqual(result.sampled_minimum, result.sampled_maximum)

    def test_monotone_field_with_three_samples_has_boundary_extrema(self):
        result = diagnose(lambda x: -2*x, Grid(0, 1, 3), analytic_derivative=lambda x: np.full_like(x, -2))
        self.assertEqual((result.sampled_minimum.x, result.sampled_maximum.x), (1.0, 0.0))
        self.assertTrue(result.sampled_minimum.at_boundary and result.sampled_maximum.at_boundary)
        self.assertEqual(result.local_extrema, ())
        self.assertEqual(result.max_gradient_error, 0.0)

    def test_diagnostics_are_repeatable_and_json_compatible(self):
        first = diagnose(np.sin, Grid(-1, 1, 61), analytic_derivative=np.cos)
        second = diagnose(np.sin, Grid(-1, 1, 61), analytic_derivative=np.cos)
        self.assertEqual(first, second)
        serialized = json.dumps(asdict(first), allow_nan=False)
        self.assertEqual(json.loads(serialized)["dtype"], "float64")
        self.assertEqual(first.machine_epsilon, np.finfo(np.float64).eps)

    def test_rejects_invalid_grid_and_unresolvable_float_spacing(self):
        for args in ((0, 0, 3), (2, 1, 3), (0, 1, 2), (0, 1, True),
                     (0, np.inf, 3), (-1e308, 1e308, 3), ("0", 1, 3)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Grid(*args)
        with self.assertRaisesRegex(ValueError, "distinct float64"):
            diagnose(lambda x: x, Grid(1, np.nextafter(1.0, 2.0), 3))

    def test_rejects_nonfinite_and_wrong_shape_or_type(self):
        for field in (None, lambda x: 1, lambda x: np.zeros((len(x), 1)), lambda x: 1j*x,
                      lambda x: x == 0, lambda x: np.full_like(x, np.nan)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                diagnose(field, Grid(-1, 1, 3))
        with self.assertRaisesRegex(ValueError, "analytic derivative"):
            diagnose(lambda x: x, Grid(-1, 1, 3), analytic_derivative=lambda x: np.array([0]))

    def test_rejects_negative_or_nonfinite_tolerances(self):
        grid = Grid(0, 1, 3)
        for options in ({"value_tolerance": -1}, {"gradient_tolerance": np.inf}, {"gradient_tolerance": True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                diagnose(lambda x: x, grid, **options)
