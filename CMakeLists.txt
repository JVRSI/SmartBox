cmake_minimum_required(VERSION 3.22)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Debug)
endif()

set(CMAKE_PROJECT_NAME SmartBox)
project(${CMAKE_PROJECT_NAME} LANGUAGES C ASM)

include(FetchContent)
if(POLICY CMP0135)
    cmake_policy(SET CMP0135 NEW)
endif()
set(CMSISCORE "${CMAKE_CURRENT_SOURCE_DIR}/Drivers/CMSIS")
FetchContent_Declare(cmsis_dsp
    URL https://codeload.github.com/ARM-software/CMSIS-DSP/tar.gz/refs/tags/v1.16.2
    URL_HASH SHA256=725c006d9120a71c462124c3becdae2600fa318d0a86b07150e236a6fc757fa6
)
FetchContent_MakeAvailable(cmsis_dsp)
target_link_libraries(CMSISDSP PUBLIC m)

add_executable(${CMAKE_PROJECT_NAME})
target_sources(${CMAKE_PROJECT_NAME} PRIVATE
    Application/acquisition.c
    Application/app_main.c
    Application/imu.c
    Application/bh1750.c
    Application/processing.c
)
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE Application Core/Inc)
add_subdirectory(cmake/stm32cubemx)
target_link_libraries(${CMAKE_PROJECT_NAME} stm32cubemx CMSISDSP)
