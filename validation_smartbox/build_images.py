"""Build two instrumented images from the clean checkout in disposable copies."""
import io
from pathlib import Path
import shutil
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = ROOT / "build/Release/_deps/cmsis_dsp-src"


def replace(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"Expected one source anchor: {before}")
    return source.replace(before, after)


def instrument(source, interactive):
    loop = "  while (1) {\n"
    if interactive:
        source = replace(source, loop, loop + """
    uint8_t command;
    do {
      if (HAL_UART_Receive(&huart2, &command, 1, 50) != HAL_OK) {
        command = 0;
        osDelay(1);
      }
      if (command == '?') {
        printf("VAL READY\\r\\n");
      }
    } while (command != 'g');
""")
    source = replace(source, "    aw.ts = osKernelGetTickCount();", """    printf("VAL START\\r\\n");
    aw.ts = osKernelGetTickCount();""")
    source = replace(source, "    HAL_StatusTypeDef status = acquisition_collect();",
                     """    HAL_StatusTypeDef status = acquisition_collect();
    const uint32_t duration = osKernelGetTickCount() - aw.ts;
    printf("VAL FINISH %u %u %lu %d\\r\\n", aw.IMU_Count, aw.LS_Count,
           (unsigned long)duration, (int)status);""")
    source = replace(source, "      actuate(box_open, result_B);",
                     "      (void)actuate;" if interactive else "      actuate(box_open, result_B);")
    if interactive:
        source, _ = source.split("    if (imu_power_down()", maxsplit=1)
        return source + "  }\n}\n"

    return replace(source, """    HAL_SuspendTick();
    osDelay(5000);
    HAL_ResumeTick();""", """    printf("VAL SLEEP\\r\\n");
    uint32_t sleep_start = osKernelGetTickCount();
    HAL_SuspendTick();
    osDelay(5000);
    HAL_ResumeTick();
    printf("VAL WAKE %lu\\r\\n", (unsigned long)(osKernelGetTickCount() - sleep_start));""")


def build():
    tracked = subprocess.check_output(["git", "status", "--porcelain", "-uno"], cwd=ROOT)
    if tracked:
        raise SystemExit("Build expects unchanged tracked sources.")
    archive = subprocess.check_output(["git", "archive", "HEAD"], cwd=ROOT)
    images = HERE / "images"
    images.mkdir(exist_ok=True)
    subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=ROOT, check=True)
    shutil.copy2(ROOT / "build/Release/SmartBox.elf", images / "production.elf")
    for name in ("interactive", "sleep"):
        tree = ROOT / "build" / f"validation-{name}"
        tree.mkdir(exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(tree, filter="data")
        app = tree / "Application/app_main.c"
        app.write_text(instrument(app.read_text(), name == "interactive"))
        subprocess.run(
            ["cmake", "--preset", "Release", f"-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP={CACHE}"],
            cwd=tree, check=True,
        )
        subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=tree, check=True)
        shutil.copy2(tree / "build/Release/SmartBox.elf", images / f"{name}.elf")
    (images / "commit.txt").write_text(
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True)
    )


if __name__ == "__main__":
    build()
