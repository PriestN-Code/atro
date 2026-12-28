@echo off
rem mpvhost 建置（Windows 路 A，wa1）。需要 VS 2022 Build Tools（MSVC）。
rem   MPV_DEV：含 include\mpv\render_d3d11.h 與 mpv.def（或 mpv.lib）的資料夾（mpv 1eab28e；_build\a2s2_native\build\MPV_VERSION.txt）
rem   MPV_DIST：自編 libmpv 的 dist（libmpv-2.dll、mpv.exe＋相依 DLL；0.7.0-81 起用 libmpv\build_libmpv_81.sh 產，不含 libdvdcss）
rem   輸出：repo 的 runtime\mon_vsync\（mpvhost.exe＋libmpv 全部 DLL；不進 git，打包時 electron-builder 帶進 resources\mon_vsync）
setlocal
if "%MPV_DEV%"=="" set MPV_DEV=%~dp0..\..\..\..\a2s2_deps_1127\mpv-dev
rem s3win: default = libmpv_win_1eab28e_pts (present-feedback + frame-pts patch); fallback _pf (no xf2 mixing)
if "%MPV_DIST%"=="" if exist "%~dp0..\..\..\..\libmpv_win_1eab28e_pts\libmpv-2.dll" set MPV_DIST=%~dp0..\..\..\..\libmpv_win_1eab28e_pts
if "%MPV_DIST%"=="" set MPV_DIST=%~dp0..\..\..\..\libmpv_win_1eab28e_pf
set OUT=%~dp0..\..\..\runtime\mon_vsync
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set T=%TEMP%\mpvhost_build
if not exist "%T%" mkdir "%T%"
if exist "%MPV_DEV%\mpv.def" (lib /nologo /def:"%MPV_DEV%\mpv.def" /machine:x64 /out:"%T%\mpv.lib" >nul) else (copy /y "%MPV_DEV%\mpv.lib" "%T%\mpv.lib" >nul)
cl /nologo /O2 /EHsc /std:c++17 /utf-8 /I"%MPV_DEV%\include" /Fo"%T%\\" "%~dp0mpvhost.cpp" "%T%\mpv.lib" d3d11.lib dxgi.lib d3dcompiler.lib windowscodecs.lib ole32.lib /Fe:"%T%\mpvhost.exe" || exit /b 1
if not exist "%OUT%" mkdir "%OUT%"
copy /y "%T%\mpvhost.exe" "%OUT%\" >nul
xcopy /y /q "%MPV_DIST%\*.dll" "%OUT%\" >nul
echo mpvhost OK: %OUT%
