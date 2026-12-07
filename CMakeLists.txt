cmake_minimum_required(VERSION 3.22)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Debug)
endif()

set(CMAKE_PROJECT_NAME SmartBox)
project(${CMAKE_PROJECT_NAME} LANGUAGES C ASM)

add_executable(${CMAKE_PROJECT_NAME})
target_sources(${CMAKE_PROJECT_NAME} PRIVATE
    Application/acquisition.c
    Application/app_main.c
    Application/imu.c
    Application/bh1750.c
)
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE Application Core/Inc)
add_subdirectory(cmake/stm32cubemx)
target_link_libraries(${CMAKE_PROJECT_NAME} stm32cubemx)
