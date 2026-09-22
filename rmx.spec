# PyInstaller spec for the Contoso Resource Matrix desktop app.
#
#   python -m PyInstaller rmx.spec --noconfirm
#
# Four hazards are handled here rather than discovered in a built exe, where
# every one of them fails only at runtime and only for the user:
#
# 1. Chrome is NOT bundled, by design. The app drives the user's installed
#    Google Chrome via channel="chrome", so Playwright's own browser downloads
#    are unnecessary. Playwright the package IS needed, including its driver
#    files, which are data rather than importable modules — hence collect_all.
# 2. keyring loads its backends dynamically, so nothing imports the Windows
#    vault backend statically and PyInstaller cannot see it. Without the
#    hiddenimports below, credential lookup fails ONLY in the frozen exe.
# 3. assets/ must ship as data, and rmx.gui.assets.assets_dir() already
#    resolves sys._MEIPASS when frozen so the logo and icon are found inside
#    the bundle.
# 4. The excludes are what keep this "lightweight". PySide6 ships WebEngine,
#    3D, multimedia, charts and QML; this app imports none of them, and leaving
#    them in roughly doubles the bundle for no benefit.

from PyInstaller.utils.hooks import collect_all, collect_submodules

playwright_datas, playwright_binaries, playwright_hidden = collect_all("playwright")

hiddenimports = [
    "keyring.backends.Windows",
    "keyring.backends.chainer",
    "keyring.backends.fail",
    "win32ctypes.core",
    "win32ctypes.core.cffi",
    "win32ctypes.core.ctypes",
    *playwright_hidden,
]

a = Analysis(
    ["rmx/gui/__main__.py"],
    pathex=["."],
    binaries=playwright_binaries,
    datas=[("assets", "assets"), *playwright_datas],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets", "PySide6.QtCharts", "PySide6.QtQuick",
        "PySide6.QtQml", "PySide6.QtQuick3D", "PySide6.QtSensors",
        "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning",
        "PySide6.QtWebSockets", "PySide6.QtWebChannel", "PySide6.QtDesigner",
        "PySide6.QtHelp", "PySide6.QtTest", "PySide6.QtSql",
        "tkinter", "matplotlib", "IPython", "numpy", "pandas",
        "notebook", "pytest", "setuptools", "pip",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="ContosoResourceMatrix",
    debug=False,
    strip=False,
    upx=False,
    # Windowed: a console flashing behind a desktop app looks broken. The app
    # shows its own branded splash instead, which closes even if startup fails.
    console=False,
    icon="assets/matrix_icon.ico",
)
