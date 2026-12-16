"""Build the calibrated experiment images without editing production sources."""
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
VALIDATION = HERE.parent
ROOT = VALIDATION.parent
sys.path.insert(0, str(VALIDATION))
from build_images import instrument, replace

CYCLES = 12


def instrument_timing(source):
    source = replace(source, "static acquisition_window_t aw = {0};", f"""static acquisition_window_t aw = {{0}};
#define TIMING_CYCLES {CYCLES}
static struct {{
  uint32_t active_ticks;
  uint32_t sleep_ticks;
  uint32_t period_ticks;
  uint8_t imu_count;
  uint8_t light_count;
}} timing[TIMING_CYCLES];""")
    source = replace(source, "  bool box_open = false;", """  bool box_open = false;
  uint32_t active_start = 0;
  uint32_t cycle_index = 0;
  bool have_woken = false;""")
    source = replace(source, """    HAL_SuspendTick();
    osDelay(5000);
    HAL_ResumeTick();""", """    const uint32_t sleep_start = osKernelGetTickCount();
    HAL_SuspendTick();
    osDelay(5000);
    HAL_ResumeTick();
    const uint32_t sleep_end = osKernelGetTickCount();

    if (have_woken && cycle_index < TIMING_CYCLES) {
      timing[cycle_index].active_ticks = sleep_start - active_start;
      timing[cycle_index].sleep_ticks = sleep_end - sleep_start;
      timing[cycle_index].period_ticks = sleep_end - active_start;
      timing[cycle_index].imu_count = aw.IMU_Count;
      timing[cycle_index].light_count = aw.LS_Count;
      if (++cycle_index == TIMING_CYCLES) {
        // Transfer only after the measured cycles have completed.
        printf("ENERGY TICK_HZ %lu\\r\\n", (unsigned long)osKernelGetTickFreq());
        for (uint32_t i = 0; i < TIMING_CYCLES; ++i) {
          printf("ENERGY %lu %lu %lu %lu %u %u\\r\\n", (unsigned long)(i + 1),
                 (unsigned long)timing[i].active_ticks, (unsigned long)timing[i].sleep_ticks,
                 (unsigned long)timing[i].period_ticks, timing[i].imu_count, timing[i].light_count);
        }
        printf("ENERGY END\\r\\n");
      }
    }
    active_start = sleep_end;
    have_woken = true;""")
    return source


def build(directory):
    images = directory / "images"
    images.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    archive = subprocess.check_output(["git", "archive", revision, "Application", "Core", "Drivers",
                                       "Middlewares", "cmake", "CMakeLists.txt", "CMakePresets.json",
                                       "startup_stm32l476xx.s", "STM32L476RGTx_FLASH.ld"], cwd=ROOT)
    subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=ROOT, check=True)
    shutil.copy2(ROOT / "build/Release/SmartBox.elf", images / "production.elf")
    for name in ("interactive", "timing"):
        tree = ROOT / "build" / f"calibrated-repeat-{name}"
        tree.mkdir(exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(tree, filter="data")
        app = tree / "Application/app_main.c"
        source = app.read_text()
        app.write_text(instrument(source, True) if name == "interactive" else instrument_timing(source))
        subprocess.run(["cmake", "--preset", "Release",
                        f"-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP={ROOT / 'build/Release/_deps/cmsis_dsp-src'}"],
                       cwd=tree, check=True)
        subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=tree, check=True)
        shutil.copy2(tree / "build/Release/SmartBox.elf", images / f"{name}.elf")
    (images / "commit.txt").write_text(revision + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
