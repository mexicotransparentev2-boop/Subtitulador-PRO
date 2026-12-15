"""Comprueba las dependencias y una lectura real de audio sin descargar modelos."""
import sys, tempfile, wave, subprocess
from importlib.metadata import version
from pathlib import Path
import tkinter
import av, imageio_ffmpeg, faster_whisper
from faster_whisper.audio import decode_audio
from motor import Engine
from revision import script_align
from editor_ui import Review
from subtitulador import App, FontPicker, TextStyle

print('Python:', sys.version.split()[0], flush=True)
print('PyAV:', av.__version__, flush=True)
print('Faster Whisper:', version("faster-whisper"), flush=True)
ffmpeg = Engine.find_ffmpeg()
print('FFmpeg:', ffmpeg, flush=True)
with tempfile.TemporaryDirectory() as directory:
    audio = Path(directory) / 'prueba.wav'
    with wave.open(str(audio), 'wb') as wav:
        wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        wav.writeframes(bytes(32000))
    samples = decode_audio(str(audio))
    if len(samples) != 16000:
        raise RuntimeError('La prueba de lectura de audio no produjo 16000 muestras.')
    subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', '-i', str(audio), '-f', 'null', '-'], check=True)
root = tkinter.Tk()
root.withdraw()
root.update_idletasks()
root.destroy()
print('Comprobaciones de audio, FFmpeg, importaciones y Tkinter correctas.', flush=True)
