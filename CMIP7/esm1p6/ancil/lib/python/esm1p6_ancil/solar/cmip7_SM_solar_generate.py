from argparse import ArgumentParser
from copy import copy

from cmip7_ancil_argparse import (
    common_parser,
    ext_parser,
    pad_parser,
)
from cmip7_SM import (
    CMIP7_SM_END_YEAR,
    esm_sm_forcing_save_dirpath,
    sm_ext_end_year,
)
from solar.cmip7_solar import (
    cmip7_solar_dirpath,
    cmip7_solar_save,
    load_cmip7_solar_cubes,
)

CMIP7_SM_SOLAR_BEG_YEAR = 2022
CMIP7_SM_SOLAR_END_YEAR = 2299


def parse_args():
    """Parse command-line arguments for ScenarioMIP solar forcing generation.

    Returns:
        argparse.Namespace: Parsed CLI arguments containing path, pad, ext,
            scenario, date range, and save filename parameters.
    """
    parser = ArgumentParser(
        prog="cmip7_SM_solar_generate",
        description=(
            "Generate input files from CMIP7 ScenarioMIP solar forcings"
        ),
        parents=[
            common_parser(),
            pad_parser(),
            ext_parser(ext_2500=True),
        ],
    )
    parser.add_argument("--scenario")
    parser.add_argument("--dataset-date-range")
    parser.add_argument("--save-filename")
    args = parser.parse_args()
    if args.ext_2500 and not (
        args.dataset_ext_vdate and args.dataset_ext_date_range
    ):
        parser.error(
            "--ext-2500 requires --dataset-ext-vdate and "
            "--dataset-ext-date-range for the dataset beyond 2299"
        )
    return args


def cmip7_sm_solar_filename(dataset_version, date_range):
    """Construct the input4MIPs filename of a ScenarioMIP solar dataset.

    Args:
        dataset_version (str): Dataset version name.
        date_range (str): Date range string of the file, e.g. ``202201-229912``.

    Returns:
        str: Filename of the solar netCDF file.
    """
    return (
        "multiple_input4MIPs_solar_ScenarioMIP_"
        f"{dataset_version}_gn_{date_range}.nc"
    )


def cmip7_sm_solar_filepaths(args):
    """Construct the paths of the solar datasets needed for the requested
    timeline.

    The base file (2022-2299) is always used. ``--ext-2500`` adds the file
    that starts in 2300, which has its own version date and date range.

    Args:
        args (argparse.Namespace): Parsed CLI arguments.

    Returns:
        list[pathlib.Path]: Dataset paths in time order.
    """
    paths = [
        cmip7_solar_dirpath(args, "ScenarioMIP", "mon")
        / cmip7_sm_solar_filename(args.dataset_version, args.dataset_date_range)
    ]
    if args.ext_2500:
        ext_args = copy(args)
        ext_args.dataset_version = (
            args.dataset_ext_version or args.dataset_version
        )
        ext_args.dataset_vdate = args.dataset_ext_vdate
        paths.append(
            cmip7_solar_dirpath(ext_args, "ScenarioMIP", "mon")
            / cmip7_sm_solar_filename(
                ext_args.dataset_version, args.dataset_ext_date_range
            )
        )
    return paths


def cmip7_sm_solar_save(args, cube):
    """Save the TSI values for each year into a text file.

    Args:
        args (argparse.Namespace): Command-line arguments specifying pad, ext,
            and output options.
        cube (iris.cube.Cube): Loaded ScenarioMIP solar irradiance cube.
    """
    ext_end_year = sm_ext_end_year(args)
    target_end_year = (
        (args.end_year or ext_end_year) if ext_end_year else CMIP7_SM_END_YEAR
    )

    save_dirpath = esm_sm_forcing_save_dirpath(args)
    if args.pad:
        cmip7_solar_save(
            args,
            cube,
            CMIP7_SM_SOLAR_BEG_YEAR,
            target_end_year,
            save_dirpath,
            save_end_year=target_end_year,
        )
    else:
        cmip7_solar_save(
            args,
            cube,
            CMIP7_SM_SOLAR_BEG_YEAR,
            target_end_year,
            save_dirpath,
            save_beg_year=CMIP7_SM_SOLAR_BEG_YEAR,
            save_end_year=target_end_year,
        )


if __name__ == "__main__":
    args = parse_args()

    solar_irradiance_cube = load_cmip7_solar_cubes(
        cmip7_sm_solar_filepaths(args)
    )
    cmip7_sm_solar_save(args, solar_irradiance_cube)
