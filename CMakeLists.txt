cmake_minimum_required(VERSION 3.15)
project(nfs_recompiled LANGUAGES C CXX ASM)

# CMAKE_SOURCE_DIR is the *top-level* project's source dir, not this file's
# own directory.  This file doubles as a standalone project (Windows/Linux
# desktop builds) and as a subproject add_subdirectory()'d from
# android/app/jni/CMakeLists.txt; in the latter case CMAKE_SOURCE_DIR would
# incorrectly point at android/app/jni.  CMAKE_CURRENT_SOURCE_DIR is correct
# in both cases at the point this line runs.
set(NFS_ROOT_DIR "${CMAKE_CURRENT_SOURCE_DIR}")

# The project uses C++17 features ([[fallthrough]], etc.) but never pinned the
# standard, so MSVC silently fell back to C++14.
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# options
option(WITH_PEDANTIC_FPU "Compile pedantic FPU implementation" OFF)
option(WITH_WIDE_FPU "Experiment: x87 values as long double, never single precision (include/fpu.h)" OFF)
option(WITH_MMX "Enable MMX support" ON)
option(NFS_TRACE_MSG "Trace the win32 message pump to the log" OFF)
option(NFS_RELEASE "A release build: nothing written to the log" OFF)
option(NFS_DEBUG_TOOLS "The in-game tools for working on the port, in an optimised build too (a Debug build always has them)" OFF)
option(NFS2_ASSERT_TRAP "Make NFS2_ASSERT a hard trap (debugger break) instead of logging and continuing" OFF)

# add compile definitions based on options
if(WITH_PEDANTIC_FPU)
    add_compile_definitions(WITH_PEDANTIC_FPU)
endif()
if(WITH_WIDE_FPU)
    add_compile_definitions(WITH_WIDE_FPU)
endif()
if(NFS_RELEASE)
    add_compile_definitions(NFS_RELEASE)
endif()
if(WITH_MMX)
    add_compile_definitions(WITH_MMX)
endif()
if(NFS2_ASSERT_TRAP)
    add_compile_definitions(NFS2_ASSERT_TRAP)
endif()

# Detect Windows target: covers native Windows (WIN32/MINGW), an explicit
# -DCMAKE_SYSTEM_NAME=Windows, and cross-compilation via a MinGW toolchain
# supplied directly with -DCMAKE_C_COMPILER=…/x86_64-w64-mingw32-gcc (in
# which case WIN32/MINGW may not yet be set if no toolchain file is used).
if(WIN32 OR MINGW OR CMAKE_SYSTEM_NAME STREQUAL "Windows"
        OR CMAKE_C_COMPILER MATCHES "mingw"
        OR CMAKE_CXX_COMPILER MATCHES "mingw")
    set(TARGET_WINDOWS TRUE)
else()
    set(TARGET_WINDOWS FALSE)
endif()

# Warning policy is per target, not global:
#   nfs_core  -- hand-written runtime, warnings are errors.
#   nfs3hp -- ~85 MB of machine-generated disassembly that no human
#     edits and the generator re-emits from scratch; it trips thousands of
#     truncation/conversion warnings by construction, so -Werror there would
#     only mean nobody can build.  Warnings stay on, they just do not fail.
# -fno-strict-aliasing is global and mandatory: the generated code reaches guest
# memory through reinterpret_cast of a flat byte array.
if (MSVC)
    add_compile_options(/W4)
    # C4201 unnamed unions and C4458 shadowing are inherent to the x86::CPU
    # register layout in include/cpu.h; suppress rather than reshape the struct.
    #   C4127 constant conditional -- inherent to the NFS2_ASSERT macro.
    #   C4702 unreachable code -- gliderenderer.cpp texture upload uses a
    #     for-loop with an unconditional break where the mipmap chain was never
    #     finished; that function is rewritten for GLES, so drop this then.
    #   C4245 signed/unsigned in return -- the win32 layer returns -1 as the
    #     documented Win32 sentinel from functions with unsigned return types.
    set(NFS_STRICT_FLAGS /EHsc /WX /wd4201 /wd4458 /wd4127 /wd4702 /wd4245)
    add_compile_definitions(_CRT_SECURE_NO_WARNINGS)
else()
    add_compile_options(-Wall -Wextra -fno-strict-aliasing)
    set(NFS_STRICT_FLAGS -Werror)
endif()

# When building for Windows we have a local copy of SDL3 under the
# `sdl3` subdirectory.  Point CMake at it so find_package() will
# locate the bundled config file automatically.
if(TARGET_WINDOWS)
    message(STATUS "Windows target detected – adding ${NFS_ROOT_DIR}/sdl3/cmake to CMAKE_PREFIX_PATH for SDL3")
    list(APPEND CMAKE_PREFIX_PATH "${NFS_ROOT_DIR}/sdl3/cmake")
    set(SDL3_DIR "${NFS_ROOT_DIR}/sdl3/cmake" CACHE PATH "SDL3 CMake directory")
endif()

# The repository only ships prebuilt SDL3 for Windows; on Android
# android/app/jni/CMakeLists.txt add_subdirectory()s SDL3 from source (cloned
# into third_party/SDL) before this file, so SDL3::SDL3 already exists by the
# time we get here.  find_package() would try to redefine that target and
# fail with "target already exists" -- only call it when nothing did this yet.
if(NOT TARGET SDL3::SDL3)
    find_package(SDL3 REQUIRED)
endif()

# Android has no desktop OpenGL: link GLESv3 directly instead of going through
# find_package(OpenGL), which has no Android-CMake config to find anyway.
if(ANDROID)
    set(NFS_GL_LIBS GLESv3)
else()
    find_package(OpenGL REQUIRED)
    set(NFS_GL_LIBS OpenGL::GL)
endif()

# prefer modern imported targets if available
if(TARGET SDL3::SDL3)
    set(SDL3_LIB_TARGET SDL3::SDL3)
else()
    include_directories(${SDL3_INCLUDE_DIRS})
    set(SDL3_LIB_TARGET ${SDL3_LIBRARIES})
endif()

# SDL3main provides the WinMain→main entry-point shim required on Windows.
# The modern config exposes it as a separate target; the legacy FindSDL3.cmake
# already folds it into SDL3_LIBRARIES, so we only add it on top for the
# imported-target path.
if(TARGET SDL3::SDL3main)
    set(SDL3_MAIN_TARGET SDL3::SDL3main)
else()
    set(SDL3_MAIN_TARGET "")
endif()

file(GLOB NFS3HP_DISASM_SOURCES
     "${NFS_ROOT_DIR}/src/nfs3hp/disassembly/*.cpp")
file(GLOB NFS3HP_DISASM_HEADERS
     "${NFS_ROOT_DIR}/src/nfs3hp/disassembly/*.h")

# ---------------------------------------------------------------------------
# core static library
# ---------------------------------------------------------------------------

file(GLOB LIB_CPP_SOURCES CONFIGURE_DEPENDS
     "${NFS_ROOT_DIR}/src/lib/*.cpp"
     "${NFS_ROOT_DIR}/src/lib/sdl-backend/*.cpp"
     "${NFS_ROOT_DIR}/src/lib/winapi/*.cpp"
     "${NFS_ROOT_DIR}/src/lib/winapi/ddraw/*.cpp"
     "${NFS_ROOT_DIR}/src/lib/winapi/dsound/*.cpp")

# src/lib/x87soft.cpp is WITH_PEDANTIC_FPU's 80-bit arithmetic: the x87's,
# exact, in portable C++ -- an arm64 phone as well as a PC (it replaces
# x87.asm, which ran on the host's own x87 and so only on x86).  It needs
# unsigned __int128, which GCC and Clang have and MSVC does not.  Without
# WITH_PEDANTIC_FPU nothing calls it, so it is left out.
if(WITH_PEDANTIC_FPU AND MSVC)
    message(FATAL_ERROR
        "WITH_PEDANTIC_FPU needs GCC or Clang: src/lib/x87soft.cpp uses "
        "unsigned __int128.")
endif()
if(NOT WITH_PEDANTIC_FPU)
    list(REMOVE_ITEM LIB_CPP_SOURCES "${NFS_ROOT_DIR}/src/lib/x87soft.cpp")
endif()

add_library(nfs_core STATIC ${LIB_CPP_SOURCES})
target_include_directories(nfs_core PRIVATE
    ${NFS_ROOT_DIR}/include)
target_link_libraries(nfs_core PRIVATE ${SDL3_MAIN_TARGET} ${SDL3_LIB_TARGET} ${NFS_GL_LIBS})
target_compile_options(nfs_core PRIVATE ${NFS_STRICT_FLAGS})
if(NFS_TRACE_MSG)
    target_compile_definitions(nfs_core PRIVATE NFS_TRACE_MSG)
endif()

# helper function for adding the game executables
function(add_game_exe name)
    # script and directories
    set(game_src_dir "${NFS_ROOT_DIR}/src/${name}")

    # collect sources
    file(GLOB GAME_SOURCES CONFIGURE_DEPENDS "${game_src_dir}/*.cpp")

    # The movies: the MAD decoder and player decompiled to C (decomp/mad),
    # called from src/nfs3hp/native_movie.cpp.  Without fused multiply-adds:
    # the inverse DCT rounds through x87 arithmetic it has to match.
    #
    # The radio: minimp3 (third_party/minimp3, CC0), which decodes the player's
    # own MP3s in USER/MUSIC (src/nfs3hp/native_radio.cpp).  The game's decoder
    # only knows EA's XA ADPCM, which its music and movies are made of.
    if(name STREQUAL "nfs3hp")
        set(MAD_SOURCES
            "${NFS_ROOT_DIR}/decomp/mad/src/mad_decoder.c"
            "${NFS_ROOT_DIR}/decomp/mad/src/mad_player.c")
        if(NOT MSVC)
            set_source_files_properties(${MAD_SOURCES} PROPERTIES COMPILE_OPTIONS "-ffp-contract=off")
        endif()
        set(MINIMP3_SOURCES "${NFS_ROOT_DIR}/third_party/minimp3/minimp3.c")
        list(APPEND GAME_SOURCES ${MAD_SOURCES} ${MINIMP3_SOURCES})
    endif()

    # pick the hardcoded disasm set for this game
    if(name STREQUAL "nfs3hp")
        set(DISASM_SOURCES ${NFS3HP_DISASM_SOURCES})
        set(DISASM_HEADERS ${NFS3HP_DISASM_HEADERS})
    else()
        set(DISASM_SOURCES "")
        set(DISASM_HEADERS "")
    endif()

    # adding the headers to the executable source list is what makes CMake
    # aware that the custom command must run before compilation starts.
    if(ANDROID)
        # SDLActivity.java (getMainSharedObject/getLibraries) loads a fixed
        # "libmain.so" and dlsym()s SDL_main out of it; the CMake target name
        # matters only for build-tree bookkeeping, so it is renamed to "main"
        # below.
        add_library(${name} SHARED ${GAME_SOURCES} ${DISASM_SOURCES} ${DISASM_HEADERS})
        set_target_properties(${name} PROPERTIES OUTPUT_NAME "main")
        # Required for Play Store submission on a 16 KB-page kernel regardless
        # of what page size this build's host happens to use; see
        # src/lib/memmap.cpp for the matching runtime-side fix.
        target_link_options(${name} PRIVATE "-Wl,-z,max-page-size=16384")
        # A call from one function of the game to another stays inside the
        # library, and the linker is told so: without this every one of them
        # -- a guest call is a C++ call -- went through the PLT, an extra
        # indirect jump each, since the library exports every symbol and any
        # of them might have been replaced by another library's.  Nothing is
        # ever interposed on it; SDL_main is still exported for SDL to find.
        target_link_options(${name} PRIVATE "-Wl,-Bsymbolic-functions")
    else()
        add_executable(${name} ${GAME_SOURCES} ${DISASM_SOURCES} ${DISASM_HEADERS})
    endif()
    set_source_files_properties(${DISASM_HEADERS} PROPERTIES HEADER_FILE_ONLY TRUE)
    # The generated code has no use for C++ exceptions, and they cost it its
    # speed: every call gets a cleanup path that runs x86::Local's destructor,
    # which keeps the registers the function holds alive across the call and
    # in memory (include/cpu.h).  Nothing in it throws or catches; an exception
    # from the port's own code could only ever have ended the game anyway.
    if(NOT MSVC)
        set_property(SOURCE ${DISASM_SOURCES} APPEND PROPERTY COMPILE_OPTIONS -fno-exceptions)
        # A function that can run off its end without returning a value is
        # undefined behaviour the optimiser turns into anything at all: a
        # native stand-in missing its "return true" drew without end (2026-10-03).
        set_property(SOURCE ${GAME_SOURCES} APPEND PROPERTY COMPILE_OPTIONS -Werror=return-type)
    endif()
    target_include_directories(${name} PRIVATE
        ${game_src_dir}
        ${NFS_ROOT_DIR}/src/${name}/disassembly
        ${NFS_ROOT_DIR}/decomp/mad/src
        ${NFS_ROOT_DIR}/third_party/minimp3
        ${NFS_ROOT_DIR}/include)
    target_link_libraries(${name} PRIVATE ${SDL3_MAIN_TARGET} nfs_core ${SDL3_LIB_TARGET} ${NFS_GL_LIBS})
    if(WITH_PEDANTIC_FPU)
        target_compile_definitions(${name} PRIVATE WITH_PEDANTIC_FPU)
    endif()
    if(WITH_MMX)
        target_compile_definitions(${name} PRIVATE WITH_MMX)
    endif()
endfunction()

add_game_exe(nfs3hp)

# The tools for working on the port: the notes typed over a race
# (src/nfs3hp/native_feedback.cpp).  In a Debug build, or with
# -DNFS_DEBUG_TOOLS=ON at any optimisation; no other build has them.  Said in a
# header of the build's own, not as a definition on the command line: only the
# files that include it are compiled again when it is switched, and each always
# as the header says -- a file built while the option changed kept the old
# definition, and the key did nothing (2026-12-26).
set(NFS_DEBUG_TOOLS_DIR "${CMAKE_CURRENT_BINARY_DIR}/debug_tools/$<CONFIG>")
file(GENERATE OUTPUT "${NFS_DEBUG_TOOLS_DIR}/nfs_debug_tools.h" CONTENT
"/* Made by CMakeLists.txt: whether this build has the tools for working on the port. */
#define NFS_FEEDBACK $<IF:$<OR:$<CONFIG:Debug>,$<BOOL:${NFS_DEBUG_TOOLS}>>,1,0>
/* Where the notes go: the project's own folder. */
#define NFS_FEEDBACK_FOLDER \"${NFS_ROOT_DIR}\"
")
target_include_directories(nfs3hp PRIVATE "${NFS_DEBUG_TOOLS_DIR}")

if(NOT ANDROID)
    set(SNOWFLAKE_ATLAS "${NFS_ROOT_DIR}/assets/snowflakes/snowflake-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${SNOWFLAKE_ATLAS}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/snowflakes"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/snowflakes"
        COMMENT "Copying snowflake sprites beside nfs3hp"
        VERBATIM)
    set(BACKUP_ATLAS "${NFS_ROOT_DIR}/assets/backup/backup-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${BACKUP_ATLAS}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/backup"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/backup"
        COMMENT "Copying the backup units' light bars beside nfs3hp"
        VERBATIM)
    set(LEAF_ATLAS "${NFS_ROOT_DIR}/assets/leaves/leaf-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${LEAF_ATLAS}")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NFS_ROOT_DIR}/assets/leaves/ground.txt")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/leaves"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/leaves"
        COMMENT "Copying leaf sprites beside nfs3hp"
        VERBATIM)
    set(VINYL_ATLAS "${NFS_ROOT_DIR}/assets/vinyls/vinyl-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${VINYL_ATLAS}")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NFS_ROOT_DIR}/assets/vinyls/manifest.txt")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/vinyls"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/vinyls"
        COMMENT "Copying vinyl decal atlas beside nfs3hp"
        VERBATIM)
    # The career's data, story and pictures (native_career_menu.cpp).
    file(GLOB CAREER_FILES CONFIGURE_DEPENDS "${NFS_ROOT_DIR}/assets/career/*.txt" "${NFS_ROOT_DIR}/assets/career/*.png" "${NFS_ROOT_DIR}/assets/career/art/*")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${CAREER_FILES}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/career"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/career"
        COMMENT "Copying the career's data beside nfs3hp"
        VERBATIM)
    set(MINIMAP_ATLAS "${NFS_ROOT_DIR}/assets/minimap/minimap-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${MINIMAP_ATLAS}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/minimap"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/minimap"
        COMMENT "Copying minimap sprites beside nfs3hp"
        VERBATIM)
    # The HUD's NFS Velocity font, baked by tools/make_velocity_font.py
    # (native_velocity_font.cpp): the nearest opponent's line and the markers.
    set(VELOCITY_ATLAS "${NFS_ROOT_DIR}/assets/fonts/velocity-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${VELOCITY_ATLAS}"
                 "${NFS_ROOT_DIR}/assets/fonts/velocity-atlas.txt")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/fonts"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/fonts"
        COMMENT "Copying the NFS Velocity font beside nfs3hp"
        VERBATIM)
    set(NITRO_ATLAS "${NFS_ROOT_DIR}/assets/nitro/nitro-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NITRO_ATLAS}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/nitro"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/nitro"
        COMMENT "Copying the nitro bottle beside nfs3hp"
        VERBATIM)
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NFS_ROOT_DIR}/assets/objects/objects.txt"
                 "${NFS_ROOT_DIR}/assets/objects/placements.txt")
    if (EXISTS "${NFS_ROOT_DIR}/assets/objects/raceway_3/models.txt")   # tools/desert_props.py writes it last
        set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NFS_ROOT_DIR}/assets/objects/raceway_3/models.txt")
    endif()
    if (EXISTS "${NFS_ROOT_DIR}/assets/objects/raceway_4/models.txt")   # tools/mexican_props.py writes it last
        set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NFS_ROOT_DIR}/assets/objects/raceway_4/models.txt")
    endif()
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/objects"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/objects"
        COMMENT "Copying the world's objects beside nfs3hp"
        VERBATIM)
    # Their pictures packed for the graphics card, a quarter of the memory (only those that changed).
    add_executable(compress_textures tools/compress_textures.cpp third_party/bc7enc/bc7enc.c)
    target_include_directories(compress_textures PRIVATE "${NFS_ROOT_DIR}/include")
    target_link_libraries(compress_textures PRIVATE ${SDL3_LIB_TARGET})
    if(NOT MSVC)
        target_compile_options(compress_textures PRIVATE -O3)
    endif()
    add_dependencies(nfs3hp compress_textures)
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND compress_textures "$<TARGET_FILE_DIR:nfs3hp>/assets/objects"
        COMMENT "Packing the objects' pictures"
        VERBATIM)
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${NFS_ROOT_DIR}/assets/collision/cutouts.txt")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/collision"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/collision"
        COMMENT "Copying the cut-out pictures' shapes beside nfs3hp"
        VERBATIM)
    set(TREE_MODEL "${NFS_ROOT_DIR}/assets/trees/models.txt")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${TREE_MODEL}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/trees"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/trees"
        COMMENT "Copying the 3D trees beside nfs3hp"
        VERBATIM)
    set(ACTION_ATLAS "${NFS_ROOT_DIR}/assets/actions/action-atlas.png")
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS "${ACTION_ATLAS}")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/actions"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/actions"
        COMMENT "Copying the action icons beside nfs3hp"
        VERBATIM)
    set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS
                 "${NFS_ROOT_DIR}/assets/radio/deck-atlas.png"
                 "${NFS_ROOT_DIR}/assets/radio/vfd-font.png")
    add_custom_command(TARGET nfs3hp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${NFS_ROOT_DIR}/assets/radio"
            "$<TARGET_FILE_DIR:nfs3hp>/assets/radio"
        COMMENT "Copying the radio deck faceplate and VFD font beside nfs3hp"
        VERBATIM)
    # The horizon backdrops are not in git: tools/game_assets.sh installs them.
    # Without them the game draws its own horizon.
    if(EXISTS "${NFS_ROOT_DIR}/assets/backdrops/backdrops.txt")
        set_property(TARGET nfs3hp APPEND PROPERTY LINK_DEPENDS
                     "${NFS_ROOT_DIR}/assets/backdrops/backdrops.txt")
        add_custom_command(TARGET nfs3hp POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_directory
                "${NFS_ROOT_DIR}/assets/backdrops"
                "$<TARGET_FILE_DIR:nfs3hp>/assets/backdrops"
            COMMENT "Copying parallax horizon backdrops beside nfs3hp"
            VERBATIM)
    else()
        message(STATUS "No assets/backdrops: the game's own horizon is drawn")
    endif()
endif()
option(NFS_BUILD_FF_TESTS "Build guest COM force-feedback regression checks" OFF)
if(NFS_BUILD_FF_TESTS AND NOT ANDROID)
    add_executable(force_feedback_checks tools/force_feedback_checks.cpp)
    target_include_directories(force_feedback_checks PRIVATE ${NFS_ROOT_DIR}/include)
    target_link_libraries(force_feedback_checks PRIVATE nfs_core ${SDL3_LIB_TARGET} ${NFS_GL_LIBS})
endif()

option(NFS_BUILD_RADIO_TESTS "Build the radio's track-name checks" OFF)
if(NFS_BUILD_RADIO_TESTS AND NOT ANDROID)
    add_executable(radio_checks
        tools/radio_checks.cpp
        "${NFS_ROOT_DIR}/src/nfs3hp/native_radio_tags.cpp")
    target_include_directories(radio_checks PRIVATE "${NFS_ROOT_DIR}/src/nfs3hp")
    target_compile_options(radio_checks PRIVATE ${NFS_STRICT_FLAGS})
endif()

option(NFS_BUILD_OBJECT_TESTS "Build the track objects' wall checks" OFF)
if(NFS_BUILD_OBJECT_TESTS AND NOT ANDROID)
    add_executable(object_shape_checks tools/object_shape_checks.cpp)
    target_include_directories(object_shape_checks PRIVATE "${NFS_ROOT_DIR}/src/nfs3hp")
    target_compile_options(object_shape_checks PRIVATE ${NFS_STRICT_FLAGS})
endif()

option(NFS_BUILD_MODEL_TESTS "Build the 3D trees' geometry checks" OFF)
if(NFS_BUILD_MODEL_TESTS AND NOT ANDROID)
    add_executable(model_fin_checks tools/model_fin_checks.cpp)
    target_include_directories(model_fin_checks PRIVATE "${NFS_ROOT_DIR}/include")
    target_compile_options(model_fin_checks PRIVATE ${NFS_STRICT_FLAGS})
endif()

option(NFS_BUILD_MEMORY_TESTS "Build guest memory allocator checks" OFF)
if(NFS_BUILD_MEMORY_TESTS AND NOT ANDROID)
    add_executable(memmap_checks tools/memmap_checks.cpp)
    if(MSVC)
        target_compile_options(memmap_checks PRIVATE /EHsc)
    endif()
    target_include_directories(memmap_checks PRIVATE ${NFS_ROOT_DIR}/include)
    target_link_libraries(memmap_checks PRIVATE nfs_core ${SDL3_LIB_TARGET} ${NFS_GL_LIBS})
    add_executable(glidetmu_checks tools/glidetmu_checks.cpp)
    if(MSVC)
        target_compile_options(glidetmu_checks PRIVATE /EHsc)
    endif()
    target_include_directories(glidetmu_checks PRIVATE ${NFS_ROOT_DIR}/include)
    target_link_libraries(glidetmu_checks PRIVATE nfs_core ${SDL3_LIB_TARGET} ${NFS_GL_LIBS})
endif()
