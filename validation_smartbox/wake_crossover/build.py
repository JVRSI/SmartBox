"""Build isolated Release diagnostics for the stationary crossover and power cycles."""
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from build_images import replace

TRACE = r"""
#define DIAG_WINDOWS @WINDOWS@U
uint32_t diag_sample_tick[IMU_SAMPLE_COUNT];
static struct {
  int16_t xyz[IMU_SAMPLE_COUNT][3];
  uint16_t sample_ms[IMU_SAMPLE_COUNT];
  uint8_t reg[10];
  unsigned count, light, delay, decisions, elapsed, peak_ng, rms_ng;
  int16_t temp_raw;
  uint8_t odr_off, odr_on;
  bool readback_ok;
} diag_frames[DIAG_WINDOWS];

static void diag_dump(void) {
  printf("DIAG BEGIN %u\r\n", DIAG_WINDOWS);
  for (unsigned i = 0; i < DIAG_WINDOWS; ++i) {
    printf("DIAG FRAME %u %u %u %u %u %u %u %u %d %u %u %u\r\n", i,
           diag_frames[i].delay, diag_frames[i].count, diag_frames[i].light,
           diag_frames[i].decisions, diag_frames[i].elapsed,
           diag_frames[i].peak_ng, diag_frames[i].rms_ng, diag_frames[i].temp_raw,
           diag_frames[i].odr_off, diag_frames[i].odr_on, diag_frames[i].readback_ok);
    printf("DIAG REG %u", i);
    for (unsigned j = 0; j < sizeof(diag_frames[i].reg); ++j) {
      printf(" %u", diag_frames[i].reg[j]);
    }
    printf("\r\n");
    for (unsigned j = 0; j < diag_frames[i].count; ++j) {
      printf("DIAG XYZ %u %u %u %d %d %d\r\n", i, j + 1, diag_frames[i].sample_ms[j],
             diag_frames[i].xyz[j][0], diag_frames[i].xyz[j][1], diag_frames[i].xyz[j][2]);
    }
  }
  printf("DIAG END\r\n");
}
"""


def instrument(source, cold):
    source = replace(source, "#include <stdio.h>", "#include <stdio.h>\n#include <string.h>")
    source = replace(source, "static acquisition_window_t aw = {0};",
                     "static acquisition_window_t aw = {0};\n" +
                     TRACE.replace("@WINDOWS@", "1" if cold else "21"))
    source = replace(source, "  osDelay(INITIAL_SETTLING_TICKS);", """  uint32_t enabled_at = osKernelGetTickCount();
  osDelay(INITIAL_SETTLING_TICKS);""")
    source = replace(source, "  bool box_open = false;", """  bool box_open = false;
  unsigned frame = 0;
  uint32_t prior_delay = 0;
  uint8_t prior_off = 0xff;""")
    source = replace(source, """    HAL_StatusTypeDef status = acquisition_collect();""",
                     """    HAL_StatusTypeDef status = acquisition_collect();
    const uint32_t acquired_ms = osKernelGetTickCount() - enabled_at;
    unsigned decisions = 0, peak_ng = 0, rms_ng = 0;""")
    source = replace(source, "      actuate(box_open, result_A);", """      actuate(box_open, result_A);
      decisions = result_A.motion_detected | (result_B.motion_detected << 1) |
                  (result_A.impact_detected << 2) | (result_B.impact_detected << 3);
      peak_ng = (unsigned)(result_A.peak_acceleration * 1000000000.0f);
      rms_ng = (unsigned)(result_B.rms_acceleration * 1000000000.0f);""")
    source = replace(source, "    HAL_StatusTypeDef imu_status = imu_power_down();", """    if (frame < DIAG_WINDOWS) {
      static const uint8_t registers[] = {0x0d, 0x10, 0x12, 0x13, 0x17, 0x18, 0x1e, 0x73, 0x74, 0x75};
      uint8_t temp_l = 0, temp_h = 0;
      bool ok = true;
      for (unsigned i = 0; i < sizeof(registers); ++i) {
        if (imu_read_register(registers[i], &diag_frames[frame].reg[i]) != HAL_OK) ok = false;
      }
      if (imu_read_register(0x20, &temp_l) != HAL_OK) ok = false;
      if (imu_read_register(0x21, &temp_h) != HAL_OK) ok = false;
      diag_frames[frame].readback_ok = ok;
      diag_frames[frame].temp_raw = (int16_t)((temp_h << 8) | temp_l);
      diag_frames[frame].count = aw.IMU_Count;
      diag_frames[frame].light = aw.LS_Count;
      diag_frames[frame].delay = prior_delay;
      diag_frames[frame].decisions = decisions;
      diag_frames[frame].elapsed = acquired_ms;
      diag_frames[frame].peak_ng = peak_ng;
      diag_frames[frame].rms_ng = rms_ng;
      diag_frames[frame].odr_off = prior_off;
      diag_frames[frame].odr_on = diag_frames[frame].reg[1];
      memcpy(diag_frames[frame].xyz, aw.IMU_Samples, sizeof(aw.IMU_Samples));
      for (unsigned i = 0; i < aw.IMU_Count; ++i) {
        diag_frames[frame].sample_ms[i] = (uint16_t)(diag_sample_tick[i] - enabled_at);
      }
      ++frame;
    }

    HAL_StatusTypeDef imu_status = imu_power_down();""")
    sleep = """    HAL_SuspendTick();
    osDelay(SLEEP_DURATION_TICKS);
    HAL_ResumeTick();"""
    if cold:
        return replace(source, sleep, """    // Keep the first window buffered even if USB UART enumerates late.
    for (;;) {
      uint8_t request;
      if (HAL_UART_Receive(&huart2, &request, 1, 50) == HAL_OK && request == 'r') diag_dump();
      osDelay(1);
    }""")
    source = replace(source, sleep, """    if (imu_read_register(0x10, &prior_off) != HAL_OK) {
      printf("DIAG IMU standby readback failed\\r\\n");
      return;
    }
    static const uint32_t sleep_order[] = {4000U, 3000U, 2000U, 4000U};
    if (frame == DIAG_WINDOWS) {
      diag_dump();
      ++frame;
    }
    const uint32_t delay = frame < DIAG_WINDOWS ? sleep_order[(frame - 1U) / 5U] : SLEEP_DURATION_TICKS;
    const uint32_t sleep_begin = osKernelGetTickCount();
    HAL_SuspendTick();
    osDelay(delay);
    HAL_ResumeTick();
    prior_delay = osKernelGetTickCount() - sleep_begin;""")
    return replace(source, "    osDelay(WAKE_SETTLING_TICKS);", """    enabled_at = osKernelGetTickCount();
    osDelay(WAKE_SETTLING_TICKS);""")


def build(directory):
    tree = ROOT / "build/validation-wake-crossover"
    tree.mkdir(exist_ok=True)
    images = directory / "images"
    images.mkdir(parents=True, exist_ok=True)
    archive = subprocess.check_output(["git", "archive", "HEAD", "Application", "Core", "Drivers",
                                       "Middlewares", "cmake", "CMakeLists.txt", "CMakePresets.json",
                                       "startup_stm32l476xx.s", "STM32L476RGTx_FLASH.ld"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(tree, filter="data")
    subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=ROOT, check=True)
    shutil.copy2(ROOT / "build/Release/SmartBox.elf", images / "production.elf")
    acq = tree / "Application/acquisition.c"
    acq.write_text(replace(replace(acq.read_text(), "volatile uint32_t imu_interrupt_count = 0;",
                                   "volatile uint32_t imu_interrupt_count = 0;\nextern uint32_t diag_sample_tick[IMU_SAMPLE_COUNT];"),
                           "                window->IMU_Count++;",
                           "                diag_sample_tick[i] = osKernelGetTickCount();\n                window->IMU_Count++;"))
    subprocess.run(["cmake", "--preset", "Release",
                    f"-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP={ROOT / 'build/Release/_deps/cmsis_dsp-src'}"],
                   cwd=tree, check=True)
    app = tree / "Application/app_main.c"
    source = app.read_text()
    for name in ("crossover", "cold"):
        app.write_text(instrument(source, name == "cold"))
        subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=tree, check=True)
        shutil.copy2(tree / "build/Release/SmartBox.elf", images / f"{name}.elf")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
