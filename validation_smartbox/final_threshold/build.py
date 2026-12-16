"""Build production and post-wake tracing for the current working tree."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from build_images import instrument, replace


def build(directory):
    images = directory / "images"
    images.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    paths = ("Application", "Core", "Drivers", "Middlewares", "cmake", "CMakeLists.txt",
             "CMakePresets.json", "startup_stm32l476xx.s", "STM32L476RGTx_FLASH.ld")
    tree = ROOT / "build/validation-final-threshold"
    tree.mkdir(exist_ok=True)
    archive = subprocess.check_output(["git", "archive", revision, *paths], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(tree, filter="data")
    shutil.copytree(ROOT / "Application", tree / "Application", dirs_exist_ok=True)
    diff = subprocess.check_output(["git", "diff", "--", *paths], cwd=ROOT)
    (directory / "firmware-source.diff").write_bytes(diff)
    subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=ROOT, check=True)
    shutil.copy2(ROOT / "build/Release/SmartBox.elf", images / "production.elf")

    app = tree / "Application/app_main.c"
    original = app.read_text()
    # The shared timing wrapper expects the earlier result_B actuation anchor.
    source = instrument(replace(original, "      actuate(box_open, result_A);",
                                "      actuate(box_open, result_B);"), False)
    source = replace(source, "      actuate(box_open, result_B);", """      actuate(box_open, result_A);
      printf("THR %d %d %d %d %d %d %d %lu %lu %lu %lu\\r\\n",
             box_open, result_A.motion_detected, result_B.motion_detected,
             result_A.impact_detected, result_B.impact_detected,
             result_A.peak_acceleration > 0.025f, result_B.rms_acceleration > 0.020f,
             (unsigned long)cycles_a, (unsigned long)cycles_b,
             (unsigned long)(result_A.peak_acceleration * 1000000000.0f),
             (unsigned long)(result_B.rms_acceleration * 1000000000.0f));
      for (unsigned i = 0; i < aw.IMU_Count; ++i) {
        printf("XYZ %u %d %d %d\\r\\n", i + 1, aw.IMU_Samples[i][0],
               aw.IMU_Samples[i][1], aw.IMU_Samples[i][2]);
      }""")
    source = replace(source, "    if (imu_power_down()", """    printf("THR END\\r\\n");
    if (imu_power_down()""")
    app.write_text(source)
    subprocess.run(["cmake", "--preset", "Release",
                    f"-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP={ROOT / 'build/Release/_deps/cmsis_dsp-src'}"],
                   cwd=tree, check=True)
    subprocess.run(["cmake", "--build", "--preset", "Release"], cwd=tree, check=True)
    shutil.copy2(tree / "build/Release/SmartBox.elf", images / "post_wake_trace.elf")
    (directory / "firmware-build.json").write_text(json.dumps({
        "head": revision, "configuration": "Release",
        "image_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in images.glob("*.elf")},
        "working_tree_processing_sha256": hashlib.sha256(
            (ROOT / "Application/processing.c").read_bytes()).hexdigest(),
    }, indent=2) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
