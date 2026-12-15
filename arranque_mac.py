"""Entrada macOS, con registro persistente y prueba de compilación."""
import os, sys, faulthandler, traceback, tempfile, subprocess
from pathlib import Path

os.environ.setdefault('CT2_USE_MKL','0')
os.environ.setdefault('CT2_PACKED_GEMM','0')
# Finder puede iniciar aplicaciones sin consola. Mantener un log para errores nativos.
appdir = Path.home()/'Library'/'Application Support'/'SubtituladorPRO'
appdir.mkdir(parents=True, exist_ok=True)
log = (appdir/'macos.log').open('a', encoding='utf-8', buffering=1)
if sys.stdout is None: sys.stdout = log
if sys.stderr is None: sys.stderr = log
faulthandler.enable(file=log)

def self_test():
    import verificar
    import numpy as np
    from faster_whisper import WhisperModel
    from motor import Engine, Settings
    from subtitulador import App
    model = WhisperModel('tiny',device='cpu',compute_type='int8',cpu_threads=2)
    segments,_=model.transcribe(np.zeros(32000,dtype=np.float32),language='es',vad_filter=True,word_timestamps=True)
    list(segments)
    # Comprobar GUI y render de subtítulos ASS, además de cargar el modelo real.
    app=App(); app.update_idletasks(); app.update(); app.destroy()
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp); source=work/'test.mp4'; engine=Engine()
        engine.run(['-f','lavfi','-i','color=c=blue:s=320x240:r=15:d=2','-f','lavfi','-i','sine=frequency=440:sample_rate=16000:duration=2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',source])
        engine.transcribe=lambda *_:[(0.1,0.6,'México'),(0.6,1.1,'hace'),(1.1,1.7,'historia')]
        output,_=engine.process(source,work/'salida',Settings(font='Helvetica Neue',size=36,cut=False))
        assert output.stat().st_size>0 and output.with_suffix('.srt').exists()
    print('PRUEBA MAC SUPERADA',flush=True)

if __name__=='__main__':
    try:
        if '--self-test' in sys.argv: self_test()
        else:
            from subtitulador import App
            App().mainloop()
    except Exception:
        traceback.print_exc(file=log)
        raise
