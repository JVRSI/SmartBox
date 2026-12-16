"""Build disposable Release images for the sleep-duration sweep."""
import io
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from build_images import replace

DURATIONS = (5000, 4000, 3000, 2000)
WINDOWS = 20
PORT = Path("Middlewares/Third_Party/FreeRTOS/Source/portable/GCC/ARM_CM4F/port.c")


def set_duration(source, ticks):
    source, count = re.subn(r"^(#define SLEEP_DURATION_TICKS\s+)\d+U$",
                            rf"\g<1>{ticks}U", source, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Expected one SLEEP_DURATION_TICKS definition")
    return source


def timing(source):
    source = replace(source, "static acquisition_window_t aw = {0};", f"""static acquisition_window_t aw = {{0}};
#define TRACE_WINDOWS {WINDOWS}
extern volatile uint32_t trace_sleep_calls, trace_stepped_ticks;
static struct {{
  uint32_t active, sleep, period, calls, stepped, sleep_imu_irqs;
  unsigned imu_count, light_count, decisions, imu_odr_off, imu_odr_on;
}} trace[TRACE_WINDOWS];""")
    source = replace(source, "  bool box_open = false;", """  bool box_open = false;
  bool post_wake = false;
  uint32_t active_start = 0;
  unsigned trace_count = 0;
  uint8_t imu_odr_on = 0xff;""")
    source = replace(source, "    aw.ts = osKernelGetTickCount();",
                     "    unsigned decisions = 0;\n    aw.ts = osKernelGetTickCount();")
    source = replace(source, "      actuate(box_open, result_A);", """      actuate(box_open, result_A);
      decisions = (result_A.motion_detected ? 1U : 0U) |
                  (result_B.motion_detected ? 2U : 0U) |
                  (result_A.impact_detected ? 4U : 0U) |
                  (result_B.impact_detected ? 8U : 0U) |
                  (box_open ? 16U : 0U);""")
    source = replace(source, """    HAL_SuspendTick();
    osDelay(SLEEP_DURATION_TICKS);
    HAL_ResumeTick();""", """    uint8_t imu_odr_off = 0xff;
    if (imu_read_register(0x10, &imu_odr_off) != HAL_OK) {
      printf("SOPT IMU readback failed\\r\\n");
      return;
    }
    const uint32_t sleep_start = osKernelGetTickCount();
    const uint32_t calls = trace_sleep_calls;
    const uint32_t stepped = trace_stepped_ticks;
    const uint32_t irqs = imu_interrupt_count;
    HAL_SuspendTick();
    osDelay(SLEEP_DURATION_TICKS);
    HAL_ResumeTick();
    const uint32_t sleep_end = osKernelGetTickCount();
    if (post_wake && trace_count < TRACE_WINDOWS) {
      trace[trace_count].active = sleep_start - active_start;
      trace[trace_count].sleep = sleep_end - sleep_start;
      trace[trace_count].period = sleep_end - active_start;
      trace[trace_count].calls = trace_sleep_calls - calls;
      trace[trace_count].stepped = trace_stepped_ticks - stepped;
      trace[trace_count].sleep_imu_irqs = imu_interrupt_count - irqs;
      trace[trace_count].imu_count = aw.IMU_Count;
      trace[trace_count].light_count = aw.LS_Count;
      trace[trace_count].decisions = decisions;
      trace[trace_count].imu_odr_off = imu_odr_off;
      trace[trace_count].imu_odr_on = imu_odr_on;
      if (++trace_count == TRACE_WINDOWS) {
        printf("SOPT HEADER %u %lu\\r\\n", SLEEP_DURATION_TICKS, (unsigned long)osKernelGetTickFreq());
        for (unsigned i = 0; i < TRACE_WINDOWS; ++i) {
          printf("SOPT %u %lu %lu %lu %lu %lu %lu %u %u %u %u %u\\r\\n", i + 1,
                 (unsigned long)trace[i].active, (unsigned long)trace[i].sleep,
                 (unsigned long)trace[i].period, (unsigned long)trace[i].calls,
                 (unsigned long)trace[i].stepped, (unsigned long)trace[i].sleep_imu_irqs,
                 trace[i].imu_count, trace[i].light_count, trace[i].decisions,
                 trace[i].imu_odr_off, trace[i].imu_odr_on);
        }
        printf("SOPT END\\r\\n");
      }
    }
    active_start = sleep_end;
    post_wake = true;""")
    return replace(source, "    osDelay(WAKE_SETTLING_TICKS);", """    if (imu_read_register(0x10, &imu_odr_on) != HAL_OK) {
      printf("SOPT IMU readback failed\\r\\n");
      return;
    }
    osDelay(WAKE_SETTLING_TICKS);""")


def regression(source):
    source = replace(source, "    aw.ts = osKernelGetTickCount();", """    printf("REG START\\r\\n");
    aw.ts = osKernelGetTickCount();""")
    source = replace(source, "    HAL_StatusTypeDef status = acquisition_collect();", """    HAL_StatusTypeDef status = acquisition_collect();
    printf("REG END %u %u %d\\r\\n", aw.IMU_Count, aw.LS_Count, (int)status);""")
    return replace(source, "    osDelay(WAKE_SETTLING_TICKS);", """    osDelay(WAKE_SETTLING_TICKS);
    printf("REG READY\\r\\n");""")


def build(directory, mode, durations):
    images = directory / "images"
    images.mkdir(parents=True, exist_ok=True)
    tree = ROOT / "build" / f"validation-sleep-optimization-{mode}"
    tree.mkdir(exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    paths = ("Application", "Core", "Drivers", "Middlewares", "cmake", "CMakeLists.txt",
             "CMakePresets.json", "startup_stm32l476xx.s", "STM32L476RGTx_FLASH.ld")
    archive = subprocess.check_output(["git", "archive", revision, *paths], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(tree, filter="data")
    shutil.copytree(ROOT / "Application", tree / "Application", dirs_exist_ok=True)
    if mode == "measure":
        subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=ROOT, check=True)
        shutil.copy2(ROOT / "build/Release/SmartBox.elf", images / "baseline-production.elf")
        port = tree / PORT
        source = replace(port.read_text(), "\t__attribute__((weak)) void vPortSuppressTicksAndSleep(",
                         "\tvolatile uint32_t trace_sleep_calls, trace_stepped_ticks;\n"
                         "\t__attribute__((weak)) void vPortSuppressTicksAndSleep(")
        port.write_text(replace(source, "vTaskStepTick( ulCompleteTickPeriods );",
                                "trace_sleep_calls++;\n\t\t\ttrace_stepped_ticks += ulCompleteTickPeriods;\n"
                                "\t\t\tvTaskStepTick( ulCompleteTickPeriods );"))
    app = tree / "Application/app_main.c"
    source = app.read_text()
    subprocess.run(["cmake", "--preset", "Release",
                    f"-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP={ROOT / 'build/Release/_deps/cmsis_dsp-src'}"],
                   cwd=tree, check=True)
    for ticks in durations:
        settings = set_duration(source, ticks)
        app.write_text(timing(settings) if mode == "measure" else regression(settings))
        subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=tree, check=True)
        shutil.copy2(tree / "build/Release/SmartBox.elf", images / f"{mode}-{ticks}.elf")
    (directory / "source_revision.txt").write_text(revision + "\n")


if __name__ == "__main__":
    directory, mode, *durations = sys.argv[1:]
    if mode not in ("measure", "regression"):
        raise SystemExit("Expected measure or regression")
    build(Path(directory).resolve(), mode, tuple(map(int, durations)) or DURATIONS)
