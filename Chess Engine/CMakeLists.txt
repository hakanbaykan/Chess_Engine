cmake_minimum_required(VERSION 3.24)
project(cs321_chess CXX)

# Fixed by the assignment: C++23, -O2, warnings on. Do not change these.
# The C++ standard: C++23 by default. A group may choose C++20 instead in the project's Build
# settings (it sets CS321_CXX_STANDARD). The grader builds each group with its chosen standard.
set(CS321_CXX_STANDARD 23 CACHE STRING "C++ standard (20 or 23)")
if(NOT CS321_CXX_STANDARD MATCHES "^(20|23)$")
  message(FATAL_ERROR "CS321_CXX_STANDARD must be 20 or 23, got: ${CS321_CXX_STANDARD}")
endif()
set(CMAKE_CXX_STANDARD ${CS321_CXX_STANDARD})
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
add_compile_options(-O2 -Wall -Wextra -Werror=narrowing)
# Stop after 10 errors: one missing brace otherwise fills the output.
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  add_compile_options(-fmax-errors=10)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-ferror-limit=10)
endif()

# The engine library: every .cpp in engine/ except main.cpp. Both programs and the tests link it.
file(GLOB_RECURSE ENGINE_SOURCES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/engine/*.cpp)
list(REMOVE_ITEM ENGINE_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/engine/main.cpp)
if(ENGINE_SOURCES)
  add_library(enginelib STATIC ${ENGINE_SOURCES})
  target_include_directories(enginelib PUBLIC engine)
else()
  add_library(enginelib INTERFACE)
  target_include_directories(enginelib INTERFACE engine)
endif()

# Reports the token counts and source-rule warnings with every build. Staff grade the deadline commit.
add_custom_target(budget ALL
  COMMAND python3 ${CMAKE_CURRENT_SOURCE_DIR}/tests/token_budget.py --report
  WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR} VERBATIM)

if(EMSCRIPTEN)
  # Run (Web): the board UI (ui/) with the engine library, shown in the Preview tab.
  find_package(raylib REQUIRED)
  file(GLOB_RECURSE UI_SOURCES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/ui/*.cpp)
  # The job runner records this cache entry with the built preview.
  set(CS321_WEB_ENTRY "src/main_web.cpp" CACHE INTERNAL "Fixed chess Preview entry")
  add_executable(game ${CS321_WEB_ENTRY} ${UI_SOURCES})
  target_include_directories(game PRIVATE ui)
  target_link_libraries(game PRIVATE enginelib raylib)
  set_target_properties(game PROPERTIES OUTPUT_NAME "index" SUFFIX ".html")
  target_link_options(game PRIVATE -sUSE_GLFW=3 -sALLOW_MEMORY_GROWTH=1 -sSTACK_SIZE=1048576
    --shell-file ${CMAKE_SOURCE_DIR}/web/shell.html)
else()
  # The UCI program: build/native/engine. Only engine/ goes into it.
  add_executable(engine engine/main.cpp)
  target_link_libraries(engine PRIVATE enginelib)

  # Run (Console) uses the same UCI entry point as the tournament build.
  add_executable(app engine/main.cpp)
  target_link_libraries(app PRIVATE enginelib)

  include(CTest)
  set(COURSE_UCI "${CMAKE_CURRENT_SOURCE_DIR}/tests/course_uci.py")
  execute_process(COMMAND python3 "${COURSE_UCI}" --list
    OUTPUT_VARIABLE UCI_CASES OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${COURSE_UCI}")
  string(REPLACE "\n" ";" UCI_CASES "${UCI_CASES}")
  foreach(case IN LISTS UCI_CASES)
    add_test(NAME "course_uci.${case}" COMMAND python3 "${COURSE_UCI}" $<TARGET_FILE:engine> "${case}")
    if(NOT case STREQUAL "smoke")
      set_tests_properties("course_uci.${case}" PROPERTIES SKIP_RETURN_CODE 77)
    endif()
  endforeach()

  # Student Catch2 tests link the engine library and are optional.
  file(GLOB TEST_SOURCES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/tests/*.cpp)
  if(TEST_SOURCES)
    find_package(Catch2 3 REQUIRED)
    include(Catch)
    add_executable(tests ${TEST_SOURCES})
    target_link_libraries(tests PRIVATE enginelib Catch2::Catch2WithMain)
    catch_discover_tests(tests DISCOVERY_MODE PRE_TEST)
  endif()
endif()
