# PyInstaller spec for the Windows build. Run build_exe.bat rather than this.
#
# onedir, not onefile: a onefile exe unpacks itself to a temp folder on every
# start (seconds, at the moment the DJ wants the projector up) and is flagged
# by antivirus far more often. Not named aux.spec / aux.exe: AUX is a reserved
# device name on Windows, with any extension.

a = Analysis(
    ["tools/exe_entry.py"],
    pathex=["."],
    # Presets sit next to the package inside the bundle, exactly where
    # config.CONFIG_DIRS looks for them (the folder above auxvj/).
    datas=[("presets/*.toml", "presets")],
    # Imported lazily, so the analysis cannot see them.
    hiddenimports=["pyaudiowpatch"],
    # Pulled in through optional imports; none are used.
    excludes=["tkinter", "matplotlib", "scipy", "IPython", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="auxvj",
    console=True,       # the console is where device and error messages go
    upx=False,          # UPX-packed binaries are a classic antivirus trigger
)

# reel.exe: the clip reel (auxvj/reel), a separate program sharing aux's
# packages. Built into the same folder, so both exes share one _internal.
r = Analysis(
    ["tools/reel_entry.py"],
    pathex=["."],
    excludes=["tkinter", "matplotlib", "scipy", "IPython", "pytest"],
)
rpyz = PYZ(r.pure)
rexe = EXE(
    rpyz,
    r.scripts,
    [],
    exclude_binaries=True,
    name="reel",
    console=True,       # one line per clip, with the round's progress
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, rexe, r.binaries, r.datas,
               name="auxvj", upx=False)
