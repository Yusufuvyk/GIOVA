@echo off
rem Build GIOVA as a folder app: dist\GIOVA\GIOVA.exe
rem
rem   build_exe.bat [python.exe]     the Python with requirements.txt; else %GIOVA_PYTHON%, else .venv
rem   set GIOVA_SKIP_TESTS=1         without running the tests first
rem   set GIOVA_ZIP=1                also dist\GIOVA-<version>-windows-x64.zip, the download
rem
rem One folder, not one file: a one-file exe unpacks hundreds of MB to a temp folder on
rem every start (slow, and antivirus tends to flag it).
rem Recordings are written to the project's Data folder while the exe sits in dist\GIOVA,
rem and to a Data folder next to the exe once it is copied anywhere else.
rem Anitta comes from the folders that giova.local.json names (eeg\ui\anitta\setup.py); without it GIOVA is
rem built without her.
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if defined GIOVA_PYTHON set "PY=%GIOVA_PYTHON%"
if not "%~1"=="" set "PY=%~1"
set "PYTHON="%PY%" -X utf8 -B"
rem Nothing is written into the Python that builds, nor into the user's folders: every cache goes to build\.
set PYTHONDONTWRITEBYTECODE=1
set "PYINSTALLER_CONFIG_DIR=%CD%\build\cache"
set "MPLCONFIGDIR=%CD%\build\matplotlib"
if not exist build mkdir build
if not exist build\matplotlib mkdir build\matplotlib

rem Tests first: do not package a build that fails them.
if not defined GIOVA_SKIP_TESTS (
  %PYTHON% -m unittest discover -s tests -p "test_*.py" || goto :fail
  %PYTHON% -m unittest discover -s tests/curator -p "test_*.py" || goto :fail
)

rem The eeg folder travels into the exe whole (--add-data below). GIOVA 1.0.0 run from source
rem recorded into eeg\Data when the project had no Data folder: never package recordings.
if exist eeg\Data (
  echo eeg\Data holds recordings: move it to the project folder ^(GIOVA\Data^) before building.
  goto :fail
)
rem The build makes dist\GIOVA anew: recordings that a GIOVA in it wrote beside itself would be lost.
if exist dist\GIOVA\Data (
  dir /b /s /a-d dist\GIOVA\Data 2>nul | findstr . >nul && (
    echo dist\GIOVA\Data holds recordings: move it to the project folder before building.
    goto :fail
  )
)

rem Exe icon: GIOVA's .ico (eeg\ui\assets\giova.ico).
if not exist build_icon mkdir build_icon
%PYTHON% eeg_studio.py --icon build_icon\giova.ico || goto :fail
rem the logo, the .ico and the fonts travel with the code
set ASSETS=--add-data "%CD%\eeg\ui\assets;eeg\ui\assets"

rem eeg and curator lie under python\ as source too: the Workbench's export and Anitta's sandbox read them.
%PYTHON% -m PyInstaller --noconfirm --clean --windowed --log-level WARN ^
  --name GIOVA --icon "%CD%\build_icon\giova.ico" %ASSETS% ^
  --distpath dist --workpath build --specpath build ^
  --add-data "%CD%\eeg;python\eeg" ^
  --add-data "%CD%\curator;python\curator" ^
  --hidden-import eeg.ui.curator_page --collect-submodules curator ^
  --collect-submodules eeg.ui.anitta ^
  --collect-binaries brainflow ^
  --collect-submodules pyqtgraph ^
  --collect-submodules mne --collect-data mne ^
  --collect-all pygame ^
  --collect-submodules sklearn --collect-submodules pyriemann ^
  --collect-submodules array_api_compat --collect-submodules array_api_extra ^
  --collect-submodules pywt ^
  --collect-submodules h5py --collect-submodules pymatreader ^
  --exclude-module tkinter ^
  eeg_studio.py || goto :fail

rem Her code and node.exe beside the program, and giova.local.json, which names them.
%PYTHON% -m eeg.ui.anitta.pack dist\GIOVA || goto :fail

rem The licences travel with the program: GIOVA's (GPL-3.0) and those of everything it carries.
%PYTHON% tools\third_party.py --copy dist\GIOVA\licenses || goto :fail
copy /y LICENSE dist\GIOVA\LICENSE.txt >nul
copy /y THIRD_PARTY_NOTICES.md dist\GIOVA\THIRD_PARTY_NOTICES.md >nul
copy /y README.md dist\GIOVA\README.md >nul

rem The packaged exe must pass its own check (BrainFlow DLLs, SciPy, Qt, the web view).
start /wait "" dist\GIOVA\GIOVA.exe --selftest
type dist\GIOVA\selftest.txt
findstr /c:"SELFTEST OK" dist\GIOVA\selftest.txt >nul || goto :fail
del /q dist\GIOVA\selftest.txt

rem The project's Data folder: the packaged GIOVA records there, so the next build cannot take it away.
if not exist Data mkdir Data
echo.
echo Built dist\GIOVA\GIOVA.exe
if not defined GIOVA_ZIP exit /b 0

rem The download: the folder as it is, without this computer's paths.
%PYTHON% -c "import eeg; print(eeg.VERSION)" > build\version.txt || goto :fail
set /p VERSION=<build\version.txt
set ZIP=dist\GIOVA-%VERSION%-windows-x64.zip
if exist %ZIP% del /q %ZIP%
"%SystemRoot%\System32\tar.exe" -a -cf %ZIP% --exclude giova.local.json -C dist GIOVA || goto :fail
echo Built %ZIP%
exit /b 0

:fail
echo Build FAILED
exit /b 1
