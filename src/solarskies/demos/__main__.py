import sys

from solarskies.demos import (
    demo_1_schema_evolution,
    demo_2_merge_correction,
    demo_3_gdpr_vacuum,
    demo_4_check_constraint,
    demo_5_time_travel,
    demo_6_optimize_zorder,
)

DEMOS = {
    "1": demo_1_schema_evolution, "2": demo_2_merge_correction, "3": demo_3_gdpr_vacuum,
    "4": demo_4_check_constraint, "5": demo_5_time_travel, "6": demo_6_optimize_zorder,
}

from solarskies.cli import run as cli_run


def main() -> None:
    for key in sys.argv[1:] or list(DEMOS):
        DEMOS[key].main()
        print()


cli_run(main)
