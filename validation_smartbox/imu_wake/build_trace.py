"""Build disposable sample traces with the SmartBox Release configuration."""
from pathlib import Path
import io
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TREE = ROOT / "build/imu-wake-trace"
CACHE = ROOT / "build/Release/_deps/cmsis_dsp-src"
sys.path.insert(0, str(HERE.parent))
from build_images import instrument, replace

mode = sys.argv[1]
if mode not in {"before", "continuous", "settling", "fixed", "fixed_settling", "offset_probe"}:
    raise SystemExit("Expected before, continuous, settling, fixed or fixed_settling")
TREE.mkdir(exist_ok=True)
archive = subprocess.check_output(["git", "archive", "HEAD"], cwd=ROOT)
with tarfile.open(fileobj=io.BytesIO(archive)) as source:
    source.extractall(TREE, filter="data")
shutil.copytree(ROOT / "Application", TREE / "Application", dirs_exist_ok=True)
app = TREE / "Application/app_main.c"
acq = TREE / "Application/acquisition.c"
source = instrument(app.read_text(), False)
source = replace(source, "static acquisition_window_t aw = {0};",
                 "static acquisition_window_t aw = {0};\nuint32_t trace_sample_tick[IMU_SAMPLE_COUNT];")
source = replace(source, "    if (imu_power_down()", """    for (unsigned i = 0; i < aw.IMU_Count; i++) {
      printf("XYZ %u %ld %d %d %d\\r\\n", i,
             (long)(int32_t)(trace_sample_tick[i] - aw.ts),
             aw.IMU_Samples[i][0], aw.IMU_Samples[i][1], aw.IMU_Samples[i][2]);
    }
    printf("XYZ END\\r\\n");
    if (imu_power_down()""")
if mode == "continuous":
    source = source[:source.index("    if (imu_power_down()")] + """
    printf("CONTROL IDLE\\r\\n");
    osDelay(5000);
  }
}
"""
if mode in ("settling", "fixed_settling"):
    source = replace(source, "uint32_t trace_sample_tick[IMU_SAMPLE_COUNT];",
                     "uint32_t trace_sample_tick[IMU_SAMPLE_COUNT];\nstatic unsigned settling_window;")
    source = replace(source, "    if (imu_power_down()", """    if (++settling_window < 4) {
      continue;
    }
    settling_window = 0;
    if (imu_power_down()""")
    source = replace(source, "    osDelay(30);", "    /* Diagnostic: begin at the first data-ready after wake. */")
if mode == "offset_probe":
    calibration = TREE / "Application/imu_calibration.h"
    calibration.write_text("#define IMU_BOARD_OFFSET_X 0\n#define IMU_BOARD_OFFSET_Y 0\n"
                           "#define IMU_BOARD_OFFSET_Z 0\n")
    source = replace(source, "uint32_t trace_sample_tick[IMU_SAMPLE_COUNT];",
                     "uint32_t trace_sample_tick[IMU_SAMPLE_COUNT];\nstatic unsigned offset_window;")
    source = replace(source, "    if (imu_wake_up() != HAL_OK || ls_init() != HAL_OK) {", """
    const unsigned step = offset_window++ % 5;
    static const uint8_t offset_z_y_x[5][3] = {
      {0, 0, 0}, {0, 0, 32}, {0, 32, 0}, {32, 0, 0}, {17, (uint8_t)-16, 13}
    };
    printf("OFFSET STEP %u\\r\\n", step);
    if (imu_write_register(0x73, offset_z_y_x[step][0]) != HAL_OK ||
        imu_write_register(0x74, offset_z_y_x[step][1]) != HAL_OK ||
        imu_write_register(0x75, offset_z_y_x[step][2]) != HAL_OK ||
        imu_wake_up() != HAL_OK || ls_init() != HAL_OK) {""")
app.write_text(source)
source = replace(acq.read_text(), "volatile uint32_t imu_interrupt_count = 0;",
                 "volatile uint32_t imu_interrupt_count = 0;\nextern uint32_t trace_sample_tick[IMU_SAMPLE_COUNT];")
source = replace(source, "                window->IMU_Count++;",
                 "                trace_sample_tick[i] = osKernelGetTickCount();\n                window->IMU_Count++;")
acq.write_text(source)
subprocess.run(["cmake", "--preset", "Release", f"-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP={CACHE}"],
               cwd=TREE, check=True)
subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=TREE, check=True)
(HERE / "images").mkdir(exist_ok=True)
shutil.copy2(TREE / "build/Release/SmartBox.elf", HERE / "images" / f"{mode}.elf")
