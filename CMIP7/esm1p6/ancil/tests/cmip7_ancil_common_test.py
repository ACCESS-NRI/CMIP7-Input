"""Unit tests for the time handling in ``cmip7_ancil_common``.

The tests build small monthly cubes in memory and need no input data. They
cover ``set_gregorian``, in particular the bounds that it builds when
``replace_bounds=True``: ANTS only accepts monthly bounds in which each month
ends exactly where the next one starts.
"""

import sys
import types
from pathlib import Path

import cf_units
import cftime
import iris.coords
import iris.cube
import numpy as np
import pytest

# The suite puts these directories on PYTHONPATH; do the same for the tests.
_LIB_DIR = Path(__file__).resolve().parent.parent / "lib" / "python"
_ANCIL_DIR = _LIB_DIR / "esm1p6_ancil"
for _path_str in (str(_LIB_DIR), str(_ANCIL_DIR)):
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)


def _stub_missing_modules(*names):
    """Register an empty module for each name that cannot be imported.

    ``cmip7_ancil_common`` imports ``ants`` and ``mule`` at module level, but
    only ``save_ancil`` uses them. The tests never call ``save_ancil``, so
    they can run in an environment that has ``iris`` but not ``ants``.
    """
    for name in names:
        try:
            __import__(name)
        except ImportError:
            module = types.ModuleType(name)
            sys.modules[name] = module
            parent_name, _, child_name = name.rpartition(".")
            if parent_name in sys.modules:
                setattr(sys.modules[parent_name], child_name, module)


_stub_missing_modules("ants", "ants.io", "ants.io.save", "mule")

from cmip7_ancil_common import set_gregorian  # noqa: E402

BEG_YEAR = 1950
NUM_MONTHS = 24
ORIGIN = "days since 1850-01-01 00:00:00"
ALL_CALENDARS = ["noleap", "standard", "proleptic_gregorian", "360_day"]
# Calendars in which months differ in length, so monthly midpoints fall at
# different times of day.
MIXED_LENGTH_CALENDARS = ["noleap", "standard", "proleptic_gregorian"]


def _month_edges(calendar):
    """Return the first of each month, including the end of the last month."""
    edges = []
    year, month = BEG_YEAR, 1
    for _ in range(NUM_MONTHS + 1):
        edges.append(cftime.datetime(year, month, 1, calendar=calendar))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return edges


def _monthly_cube(calendar, points):
    """Build a cube of monthly means with bounds from the 1st to the 1st.

    Args:
        calendar (str): Calendar of the time coordinate.
        points (str): ``"day15"`` puts each point at 00:00 on the 15th, as in
            the ozone files. ``"midpoint"`` puts each point halfway between
            its bounds, as ``interpolate_monthly`` and ``piclim_mean`` do,
            which is 12:00 in a 31-day month and 00:00 in other months.

    Returns:
        tuple: The cube, and the point, lower bound and upper bound of each
            month as ``cftime`` dates in the original calendar.
    """
    units = cf_units.Unit(ORIGIN, calendar=calendar)
    edges = _month_edges(calendar)
    begs, ends = edges[:-1], edges[1:]
    if points == "day15":
        dates = [
            cftime.datetime(beg.year, beg.month, 15, calendar=calendar)
            for beg in begs
        ]
    else:
        dates = [beg + (end - beg) / 2 for beg, end in zip(begs, ends)]
    # Use float64 as files do. ``date2num`` returns integers for whole days,
    # and ``set_gregorian`` copies the dtype of the bounds, so integer bounds
    # would silently truncate a 12:00 bound to 00:00 and hide the problem.
    time = iris.coords.DimCoord(
        np.array([units.date2num(date) for date in dates], dtype=np.float64),
        bounds=np.array(
            [
                [units.date2num(b), units.date2num(e)]
                for b, e in zip(begs, ends)
            ],
            dtype=np.float64,
        ),
        standard_name="time",
        units=units,
    )
    cube = iris.cube.Cube(
        np.arange(NUM_MONTHS, dtype=np.float32),
        long_name="test_field",
        dim_coords_and_dims=[(time, 0)],
    )
    return cube, dates, begs, ends


def _gregorian_units():
    return cf_units.Unit(ORIGIN, calendar="proleptic_gregorian")


def _in_gregorian(date):
    """The same wall-clock time as ``date``, in the proleptic Gregorian
    calendar."""
    return _gregorian_units().date2num(
        cftime.DatetimeProlepticGregorian(
            date.year,
            date.month,
            date.day,
            date.hour,
            date.minute,
            date.second,
        )
    )


def _first(year, month):
    return cftime.datetime(year, month, 1, calendar="proleptic_gregorian")


def _first_of_month_bounds():
    """Expected bounds: 00:00 on the 1st of each month to 00:00 on the 1st of
    the next, worked out here and not by the function under test."""
    bounds = []
    year, month = BEG_YEAR, 1
    for _ in range(NUM_MONTHS):
        next_year, next_month = (
            (year + 1, 1) if month == 12 else (year, month + 1)
        )
        bounds.append(
            [
                _in_gregorian(_first(year, month)),
                _in_gregorian(_first(next_year, next_month)),
            ]
        )
        year, month = next_year, next_month
    return np.array(bounds)


def _exactly_contiguous(bounds):
    """True if each upper bound equals the next lower bound, exactly.

    ``iris.coords.Coord.is_contiguous`` allows a relative tolerance of 1e-5,
    which is about 0.3 day for times 30000 days after the origin, so it can
    accept a 12-hour gap. Compare exactly instead.
    """
    return bool(np.array_equal(bounds[1:, 0], bounds[:-1, 1]))


@pytest.mark.parametrize("calendar", ALL_CALENDARS)
def test_ozone_like_points_at_midnight_give_first_of_month_bounds(calendar):
    """Points at 00:00, as in the ozone files, keep their values and get
    contiguous bounds from 00:00 on the 1st; the fix must not change this."""
    cube, dates, _, _ = _monthly_cube(calendar, "day15")
    set_gregorian(cube, replace_bounds=True)
    time = cube.coord("time")
    np.testing.assert_array_equal(time.bounds, _first_of_month_bounds())
    np.testing.assert_array_equal(
        time.points, [_in_gregorian(date) for date in dates]
    )
    assert _exactly_contiguous(time.bounds)


@pytest.mark.parametrize("calendar", MIXED_LENGTH_CALENDARS)
def test_points_at_mixed_hours_give_contiguous_bounds(calendar):
    """Monthly midpoints fall at 12:00 or 00:00; the rebuilt bounds must still
    be contiguous and start at 00:00 on the 1st (#182)."""
    cube, dates, _, _ = _monthly_cube(calendar, "midpoint")
    time = cube.coord("time")
    assert {date.hour for date in dates} == {0, 12}
    # What iris stored, not only the dates that were put in.
    assert {d.hour for d in time.units.num2date(time.points)} == {0, 12}
    assert time.bounds.dtype == np.float64
    set_gregorian(cube, replace_bounds=True)
    bounds = cube.coord("time").bounds
    assert _exactly_contiguous(bounds)
    np.testing.assert_array_equal(bounds, _first_of_month_bounds())


@pytest.mark.parametrize("calendar", ALL_CALENDARS)
def test_december_upper_bound_is_january_of_next_year(calendar):
    cube, _, _, _ = _monthly_cube(calendar, "day15")
    set_gregorian(cube, replace_bounds=True)
    bounds = cube.coord("time").bounds
    january_1951 = _in_gregorian(_first(1951, 1))
    assert bounds[11, 1] == january_1951
    assert bounds[12, 0] == january_1951


@pytest.mark.parametrize("calendar", ALL_CALENDARS)
@pytest.mark.parametrize("points", ["day15", "midpoint"])
def test_points_keep_their_time_of_day(calendar, points):
    """Only the bounds are rebuilt: the points keep their date and hour."""
    cube, dates, _, _ = _monthly_cube(calendar, points)
    set_gregorian(cube, replace_bounds=True)
    np.testing.assert_array_equal(
        cube.coord("time").points, [_in_gregorian(date) for date in dates]
    )


@pytest.mark.parametrize("calendar", ALL_CALENDARS)
@pytest.mark.parametrize("points", ["day15", "midpoint"])
def test_without_replace_bounds_the_bounds_are_only_converted(calendar, points):
    cube, _, begs, ends = _monthly_cube(calendar, points)
    set_gregorian(cube, replace_bounds=False)
    expected = np.array(
        [[_in_gregorian(b), _in_gregorian(e)] for b, e in zip(begs, ends)]
    )
    np.testing.assert_array_equal(cube.coord("time").bounds, expected)


@pytest.mark.parametrize("calendar", ALL_CALENDARS)
def test_cube_is_changed_in_place_to_the_gregorian_calendar(calendar):
    cube, _, _, _ = _monthly_cube(calendar, "day15")
    origin = cube.coord("time").units.origin
    result = set_gregorian(cube, replace_bounds=True)
    assert result is None
    units = cube.coord("time").units
    assert units.calendar == "proleptic_gregorian"
    assert units.origin == origin
