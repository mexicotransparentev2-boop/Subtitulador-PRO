"""Actualizaciones consentidas de lanzamientos públicos, para la edición portable."""
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit
import zipfile
from tkinter import messagebox, Menu

VERSION = '2.4.1'
REPO = 'mexicotransparentev2-boop/Subtitulador-PRO'
ASSET = 'Subtitulador_PRO_Windows.zip'
MANAGED = ('Subtitulador_PRO.exe', '_internal', 'VERSION.txt', 'LEEME_PORTABLE.txt', 'requirements-lock.txt', 'AVISO_DISTRIBUCION.txt')
MAX_ZIP = 2 * 1024**3
MAX_UNPACKED = 5 * 1024**3

def version_tuple(v):
    if not re.fullmatch(r'v?\d+\.\d+\.\d+', v):
        raise ValueError('Etiqueta de versión inválida.')
    return tuple(map(int, v.lstrip('v').split('.')))

def allowed(url):
    p = urlsplit(url)
    return p.scheme == 'https' and not p.username and not p.password and p.port in (None, 443) and (p.hostname in ('api.github.com', 'github.com') or (p.hostname or '').endswith('.githubusercontent.com'))

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError('Redirección de descarga no permitida.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def request(url, accept='application/octet-stream'):
    if not allowed(url):
        raise ValueError('Dirección de descarga no permitida.')
    return build_opener(SafeRedirect()).open(Request(url, headers={'User-Agent': 'Subtitulador-PRO/'+VERSION, 'Accept': accept}), timeout=30)

def latest():
    try:
        with request(f'https://api.github.com/repos/{REPO}/releases/latest', 'application/vnd.github+json') as r:
            data = json.loads(r.read(2*1024*1024))
    except HTTPError as e:
        if e.code == 404:
            return None
        raise
    tag = data['tag_name']
    if data.get('draft') or data.get('prerelease') or version_tuple(tag) <= version_tuple(VERSION):
        return None
    assets = [a for a in data.get('assets', []) if a.get('name') == ASSET and a.get('state') == 'uploaded']
    if len(assets) != 1:
        raise ValueError('La versión publicada todavía no tiene el ZIP portable correcto.')
    a = assets[0]
    digest = a.get('digest') or ''
    if not re.fullmatch(r'sha256:[0-9a-fA-F]{64}', digest):
        raise ValueError('GitHub no proporciona una huella SHA-256 válida. No se instalará.')
    expected_url = f'https://github.com/{REPO}/releases/download/{tag}/{ASSET}'
    if a.get('browser_download_url') != expected_url or not 0 < int(a['size']) < MAX_ZIP:
        raise ValueError('Archivo de actualización inválido.')
    return {'tag': tag, 'url': expected_url, 'size': int(a['size']), 'hash': digest[7:].lower()}

def extract_checked(archive, target, tag):
    target.mkdir()
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        if len(entries) > 100000 or sum(i.file_size for i in entries) > MAX_UNPACKED:
            raise ValueError('El paquete excede los límites de extracción.')
        seen = set()
        for i in entries:
            raw = i.filename.rstrip('/')
            parts = raw.split('/')
            if not raw or '\\' in raw or parts[0] not in MANAGED or any(not p or p in ('.','..') or p.endswith(('.', ' ')) or re.search(r'[:*?"<>|\x00-\x1f]', p) or p.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{x}' for x in range(1,10)],*[f'LPT{x}' for x in range(1,10)]} for p in parts):
                raise ValueError('Ruta de archivo no permitida en la actualización.')
            if len(parts) > 1 and parts[0] != '_internal':
                raise ValueError('Estructura de paquete inválida.')
            key = raw.casefold()
            if key in seen or stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError('Entrada duplicada o enlace no permitido.')
            seen.add(key)
            out = target.joinpath(*parts)
            if i.is_dir():
                out.mkdir(parents=True, exist_ok=True)
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as src, out.open('xb') as dst:
                    shutil.copyfileobj(src, dst)
    if not (target/'Subtitulador_PRO.exe').is_file() or not (target/'_internal').is_dir():
        raise ValueError('El ZIP no contiene una aplicación portable completa.')
    if (target/'VERSION.txt').read_text(encoding='utf-8-sig').strip() != tag.lstrip('v'):
        raise ValueError('La versión interna no coincide con la etiqueta publicada.')

def download(info, appdir, progress):
    stage = Path(tempfile.mkdtemp(prefix='Subtitulador_actualizacion_', dir=appdir.parent))
    try:
        archive = stage/'paquete.zip'; digest = hashlib.sha256(); total = 0
        with request(info['url']) as r, archive.open('xb') as f:
            while True:
                chunk = r.read(1024*1024)
                if not chunk: break
                total += len(chunk)
                if total > info['size']: raise ValueError('Tamaño de descarga incorrecto.')
                digest.update(chunk); f.write(chunk); progress(total*100/info['size'])
        if total != info['size'] or digest.hexdigest() != info['hash']:
            raise ValueError('No coincide la huella SHA-256 o el tamaño del ZIP.')
        extract_checked(archive, stage/'nuevo', info['tag']); archive.unlink()
        return stage
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise

def ps_quote(s):
    return "'"+str(s).replace("'", "''")+"'"

def launch_installer(stage, appdir, log):
    # El proceso externo no utiliza archivos binarios de la aplicación bloqueados.
    script = '\n'.join([
        '$ErrorActionPreference = "Stop"',
        '$stage = '+ps_quote(stage), '$app = '+ps_quote(appdir), '$log = '+ps_quote(log),
        '$oldPid = '+str(os.getpid()), '$names = @('+','.join(map(ps_quote,MANAGED))+')',
    ]) + r'''
$backup = Join-Path $stage 'respaldo'
$new = Join-Path $stage 'nuevo'
$moved = @(); $installed = @()
function Log([string]$s) { try { Add-Content -LiteralPath $log -Value ((Get-Date).ToString('s') + ' ' + $s) } catch {} }
try {
    $p = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
    if ($p) { if (-not $p.WaitForExit(60000)) { throw 'El programa anterior no se cerró.' } }
    New-Item -ItemType Directory -Path $backup | Out-Null
    foreach ($n in $names) {
        $src = Join-Path $app $n
        if (Test-Path -LiteralPath $src) { Move-Item -LiteralPath $src -Destination (Join-Path $backup $n); $moved += $n }
    }
    foreach ($n in $names) {
        $src = Join-Path $new $n
        if (Test-Path -LiteralPath $src) { Move-Item -LiteralPath $src -Destination (Join-Path $app $n); $installed += $n }
    }
    $next = Start-Process -FilePath (Join-Path $app 'Subtitulador_PRO.exe') -WorkingDirectory $app -PassThru
    if ($next.WaitForExit(4000) -and $next.ExitCode -ne 0) { throw "La nueva versión se cerró: $($next.ExitCode)" }
    Log "Actualización instalada. Respaldo: $backup"
} catch {
    Log "ERROR: $_"
    $rollbackOk = $true
    foreach ($n in $installed) {
        try { Move-Item -LiteralPath (Join-Path $app $n) -Destination (Join-Path $new $n) } catch { $rollbackOk = $false; Log "No se pudo retirar $n : $_" }
    }
    foreach ($n in $moved) {
        try { Move-Item -LiteralPath (Join-Path $backup $n) -Destination (Join-Path $app $n) } catch { $rollbackOk = $false; Log "No se pudo restaurar $n : $_" }
    }
    if ($rollbackOk) { try { Start-Process -FilePath (Join-Path $app 'Subtitulador_PRO.exe') -WorkingDirectory $app } catch {} }
    try { Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.MessageBox]::Show("No se completó la actualización. Consulta $log . Respaldo: $backup", 'Subtitulador PRO') | Out-Null } catch {}
    exit 1
}
'''
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    powershell = Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    subprocess.Popen([str(powershell),'-NoProfile','-NonInteractive','-EncodedCommand',encoded], cwd=str(stage), creationflags=subprocess.CREATE_NEW_CONSOLE)

class UpdateController:
    def __init__(self, app, appdata):
        self.app=app; self.appdata=appdata; self.busy=False; self.installing=False; self.events=queue.Queue(); self.last_progress=-10
        menu=Menu(app); updates=Menu(menu,tearoff=False)
        updates.add_command(label='Buscar actualizaciones…',command=lambda:self.check(True))
        updates.add_command(label='Versión '+VERSION,command=lambda:messagebox.showinfo('Subtitulador PRO','Versión '+VERSION,parent=app))
        menu.add_cascade(label='Actualizaciones',menu=updates); app.configure(menu=menu)
        app.after(150,self.poll)
        if self.portable(): app.after(2200,lambda:self.check(False))
    def portable(self):
        return os.name=='nt' and getattr(sys,'frozen',False) and Path(sys.executable).name.lower()=='subtitulador_pro.exe'
    def idle(self):
        return not (self.app.worker and self.app.worker.is_alive())
    def check(self,manual):
        if self.busy: return
        if not self.portable():
            if manual:
                text = ('La instalación automática aún no está disponible en Mac. Consulta los lanzamientos del repositorio para nuevas versiones de macOS.' if sys.platform=='darwin' else 'El actualizador funciona en la versión EXE portable. Para el código fuente, actualiza los archivos de desarrollo.')
                messagebox.showinfo('Actualizaciones',text,parent=self.app)
            return
        if not self.idle():
            if manual: messagebox.showinfo('Actualizaciones','Termina el procesamiento antes de buscar actualizaciones.',parent=self.app)
            return
        self.busy=True
        def job():
            try: self.events.put(('checked',latest(),manual))
            except Exception as e: self.events.put(('error',str(e),manual))
        threading.Thread(target=job,daemon=True).start()
    def begin(self,info):
        if not self.idle(): return
        if not messagebox.askyesno('Nueva versión',f"Disponible {info['tag']} ({info['size']/1024**2:.0f} MB). ¿Descargar e instalar? Se cerrará y volverá a abrir el programa. Tus ajustes se conservan.",parent=self.app): return
        if not self.app.save(True): return
        self.busy=True; self.installing=True; self.last_progress=-10
        self.app.startbutton.configure(state='disabled'); self.app.status.set('Descargando actualización…')
        def progress(p):
            if p-self.last_progress>=5 or p>=100:
                self.last_progress=p; self.events.put(('progress',p,True))
        def job():
            try: self.events.put(('ready',download(info,Path(sys.executable).resolve().parent,progress),True))
            except Exception as e: self.events.put(('error',str(e),True))
        threading.Thread(target=job,daemon=True).start()
    def reset(self):
        was=self.installing; self.busy=False; self.installing=False
        if was:
            self.app.startbutton.configure(state='normal'); self.app.status.set('Listo para comenzar'); self.app.bar['value']=0
    def poll(self):
        try:
            while True:
                kind,value,manual=self.events.get_nowait()
                if kind=='checked':
                    self.reset()
                    if value: self.begin(value)
                    elif manual: messagebox.showinfo('Actualizaciones','No hay una versión estable más nueva disponible.',parent=self.app)
                elif kind=='progress':
                    self.app.bar['value']=value; self.app.status.set(f'Descargando actualización: {value:.0f}%')
                elif kind=='ready':
                    try:
                        launch_installer(value,Path(sys.executable).resolve().parent,self.appdata/'actualizaciones.log')
                    except Exception as e:
                        self.reset(); messagebox.showerror('Actualizaciones',str(e),parent=self.app)
                    else:
                        self.app.destroy(); return
                elif kind=='error':
                    self.reset()
                    if manual: messagebox.showerror('Actualizaciones',value,parent=self.app)
        except queue.Empty: pass
        self.app.after(150,self.poll)
