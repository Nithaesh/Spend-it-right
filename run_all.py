from common import TEST_START
import a_trend, b_intel, c_audit, d_planner
for module in (a_trend, b_intel, c_audit, d_planner):
    module.run(TEST_START)
import check
