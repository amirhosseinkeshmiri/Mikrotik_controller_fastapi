from pathlib import Path

backend = Path(SPECPATH).parent / "backend"
analysis = Analysis(
    [str(backend / "app" / "desktop_entry.py")],
    pathex=[str(backend)],
    hiddenimports=[
        "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
        "sqlalchemy.dialects.sqlite", "anyio._backends._asyncio",
        "app.models",
    ],
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="hotspot-backend",
          console=True, upx=False)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, name="hotspot-backend", upx=False)
