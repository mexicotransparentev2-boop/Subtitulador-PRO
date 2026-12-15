import os, sys, runpy, faulthandler
os.environ.setdefault("CT2_USE_MKL", "0")
os.environ.setdefault("CT2_PACKED_GEMM", "0")
faulthandler.enable()
if "--self-test" in sys.argv:
    import verificar
    import numpy as np
    from faster_whisper import WhisperModel
    model = WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=2)
    segments, info = model.transcribe(np.zeros(32000, dtype=np.float32), language="es", vad_filter=False, word_timestamps=True)
    list(segments)
    print("PRUEBA PORTABLE SUPERADA", flush=True)
else:
    import subtitulador
    try:
        subtitulador.App().mainloop()
    except Exception:
        import traceback
        with (subtitulador.APPDIR / "errores.log").open("a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise
