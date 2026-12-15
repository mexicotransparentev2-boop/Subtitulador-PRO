"""Motor de edición local. No utiliza servicios de transcripción en línea."""
import os, re, subprocess, tempfile, threading, time, shutil
from dataclasses import dataclass
from pathlib import Path

@dataclass
class Settings:
    font: str = 'Arial Black'
    size: int = 54
    color: str = '#ffdf00'
    highlight: bool = True
    cut: bool = True
    silence: float = .5
    noise: int = -35
    padding: float = .12
    words: int = 4
    position: int = 16
    model: str = 'small'
    uppercase: bool = True
    quality: int = 19
    bold: bool = True
    case_mode: str = ""  # empty preserves legacy uppercase setting
    letter_spacing: int = 0
    word_spacing: int = 0

class Cancelled(Exception): pass

class Engine:
    def __init__(self, log=print, progress=lambda x: None, stop=None, ffmpeg=None):
        self.log, self.progress = log, progress
        self.stop = stop or threading.Event()
        self.ffmpeg = ffmpeg or self.find_ffmpeg()
        self.model = None
        self.model_name = None

    @staticmethod
    def find_ffmpeg():
        import imageio_ffmpeg
        candidates = [os.environ.get('IMAGEIO_FFMPEG_EXE'), imageio_ffmpeg.get_ffmpeg_exe(), shutil.which('ffmpeg')]
        for path in dict.fromkeys(filter(None, candidates)):
            try:
                out = subprocess.run([path,'-hide_banner','-filters'],capture_output=True,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout
                if re.search(r'\bass\s+V->V',out) and 'silencedetect' in out: return path
            except OSError: pass
        raise RuntimeError('FFmpeg no tiene los filtros ASS y silencedetect. Instala una compilación completa y configura IMAGEIO_FFMPEG_EXE.')

    def check(self):
        if self.stop.is_set(): raise Cancelled('Proceso cancelado.')

    def run(self, args, cwd=None, span=None, duration=None, allow_fail=False):
        self.check()
        cmd = [self.ffmpeg,'-hide_banner','-nostdin','-y']+list(map(str,args))
        with tempfile.TemporaryDirectory(prefix='subpro_log_') as logdir, open(Path(logdir)/'ffmpeg.log','wb') as err, open(Path(logdir)/'ffmpeg.log','rb') as reader:
            p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.DEVNULL, stderr=err, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                while p.poll() is None:
                    self.check()
                    if span and duration:
                        reader.seek(0,2); end=reader.tell(); reader.seek(max(0,end-8192)); tail=reader.read().decode('utf-8','replace')
                        ts=re.findall(r'time=(\d+):(\d+):(\d+(?:\.\d+)?)',tail)
                        if ts:
                            h,m,s=map(float,ts[-1]); self.progress(span[0]+(span[1]-span[0])*min(.99,(h*3600+m*60+s)/duration))
                    time.sleep(.2)
            except BaseException:
                p.kill(); p.wait(); raise
            reader.seek(0); output=reader.read().decode('utf-8','replace')
        self.check()
        if p.returncode and not allow_fail: raise RuntimeError('FFmpeg: '+output[-2600:])
        return output

    def probe(self, path):
        out=self.run(['-i',path],allow_fail=True)
        d=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',out)
        video=next((x for x in out.splitlines() if re.search(r'Stream #.*Video:',x) and 'attached pic' not in x), '')
        dims=re.search(r'\b(\d{2,5})x(\d{2,5})\b',video)
        if not d or not dims or not re.search(r'Stream #.*Audio:',out): raise ValueError('El archivo debe contener video y audio con duración válida.')
        h,m,s=map(float,d.groups()); duration=h*3600+m*60+s
        if duration<=0: raise ValueError('Duración inválida.')
        return duration, int(dims[1]), int(dims[2])

    def cut_video(self, source, dest, cfg, duration, work):
        cuts=[]
        if cfg.cut:
            self.log('Detectando silencios…')
            out=self.run(['-i',source,'-map','0:a:0','-af',f'silencedetect=noise={cfg.noise}dB:d={cfg.silence}','-vn','-f','null','-'])
            cuts=parse_silences(out,duration,cfg.padding)
            if sum(b-a for a,b in cuts) >= duration-.25:
                self.log('No se detectó suficiente sonido; se conserva el video.')
                cuts=[]
        intervals=keep_intervals(cuts,duration)
        removed=duration-sum(b-a for a,b in intervals)
        self.log(f'Silencio recortado: {removed:.2f} s · {len(cuts)} corte(s).')
        args=['-i',source]
        if cuts:
            script=[]
            for i,(a,b) in enumerate(intervals):
                script.extend([f'[0:v:0]trim=start={a:.6f}:end={b:.6f},setpts=PTS-STARTPTS[v{i}]', f'[0:a:0]atrim=start={a:.6f}:end={b:.6f},asetpts=PTS-STARTPTS[a{i}]'])
            script.append(''.join(f'[v{i}][a{i}]' for i in range(len(intervals)))+f'concat=n={len(intervals)}:v=1:a=1[vcat][aout]')
            script.append('[vcat]scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1[vout]')
            graph=';\n'.join(script)
            (work/'cuts.txt').write_text(graph,encoding='utf-8')
            # Inline syntax works with old and new FFmpeg. For long graphs use a
            # file to avoid the Windows CreateProcess command-line length limit.
            if len(graph) <= 16000:
                args+=['-filter_complex',graph]
            else:
                args+=['-/filter_complex','cuts.txt']
            args+=['-map','[vout]','-map','[aout]']
        else:
            args+=['-map','0:v:0','-map','0:a:0','-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1']
        self.log('Preparando video y audio…')
        encode=['-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart',dest]
        try:
            self.run(args+encode,cwd=work,span=(8,30),duration=max(.1,duration-removed))
        except RuntimeError as exc:
            # Older builds may not support the generic file-argument syntax.
            if '-/filter_complex' not in args or not re.search(r'(unrecognized option|option not found|unknown option)',str(exc),re.I):
                raise
            self.log('FFmpeg antiguo: utilizando el formato de archivo compatible.')
            args[args.index('-/filter_complex')]='-filter_complex_script'
            self.run(args+encode,cwd=work,span=(8,30),duration=max(.1,duration-removed))
        return removed

    def transcribe(self, media, cfg, duration):
        from faster_whisper import WhisperModel
        if self.model_name!=cfg.model:
            self.log(f'Cargando modelo {cfg.model}. La primera vez se descarga por internet; puede tardar.')
            self.model=WhisperModel(cfg.model,device='cpu',compute_type='int8',cpu_threads=max(1,min(6,(os.cpu_count() or 4)-1)))
            self.model_name=cfg.model
        self.check()
        self.log('Transcribiendo en español…')
        segments,_=self.model.transcribe(str(media),language='es',beam_size=5,word_timestamps=True,vad_filter=True,condition_on_previous_text=False)
        words=[]
        for segment in segments:
            self.check()
            for word in segment.words or []:
                if word.start is not None and word.end is not None and word.word.strip():
                    words.append((max(0,float(word.start)),min(duration,float(word.end)),word.word.strip()))
            self.progress(30+42*min(1,max(0,segment.end/duration)))
        return words

    def process(self, source, outdir, cfg, script="", review=None, rules=None):
        source=Path(source).resolve(); outdir=Path(outdir).resolve(); outdir.mkdir(parents=True,exist_ok=True)
        output=unique_output(outdir,source.stem)
        self.progress(0); duration,_,_=self.probe(source)
        with tempfile.TemporaryDirectory(prefix='subpro_') as tmp:
            work=Path(tmp); edited=work/'edited.mp4'
            removed=self.cut_video(source,edited,cfg,duration,work)
            newdur,w,h=self.probe(edited)
            words=self.transcribe(edited,cfg,newdur)
            if not words: self.log('Advertencia: no se reconoció voz. Se exportará sin subtítulos.')
            from revision import script_align, apply_rules
            if rules:
                words,count=apply_rules(words,rules)
                self.log(f'Correcciones del diccionario: {count}.')
            if script.strip():
                words,ratio,unresolved=script_align(words,script)
                self.log(f'Coincidencia del guion: {ratio:.0%}.')
                if unresolved<0: self.log('Guion poco coincidente: se mantiene la transcripción; revisa el texto.')
                elif unresolved: self.log(f'{unresolved} fragmento(s) del guion requieren revisión manual.')
            self.check(); self.progress(74)
            if review is not None:
                self.log('Esperando revisión de subtítulos…')
                words=review(words,newdur,edited,source.name)
                self.check()
            ass,srt=make_subtitles(words,cfg,w,h,newdur)
            (work/'captions.ass').write_text(ass,encoding='utf-8-sig')
            self.log('Incrustando subtítulos y exportando MP4…')
            rendered=work/'final.mp4'
            self.run(['-i',edited,'-vf','ass=captions.ass','-map','0:v:0','-map','0:a:0','-c:v','libx264','-preset','fast','-crf',cfg.quality,'-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',rendered],cwd=work,span=(75,98),duration=newdur)
            self.check()
            # Copy into destination only after successful render; rename on same volume.
            partial=output.with_suffix('.mp4.part')
            try:
                shutil.copyfile(rendered,partial); self.check(); partial.replace(output)
            finally: partial.unlink(missing_ok=True)
            output.with_suffix('.srt').write_text(srt,encoding='utf-8-sig')
            output.with_suffix('.ass').write_text(ass,encoding='utf-8-sig')
        self.progress(100); self.log(f'Listo: {output.name}'); return output,removed

def parse_silences(log,duration,padding):
    result=[]; start=None
    for kind,val in re.findall(r'silence_(start|end):\s*(-?\d+(?:\.\d+)?)',log):
        t=max(0,min(duration,float(val)))
        if kind=='start': start=t
        elif start is not None:
            a=start+(padding if start>.02 else 0); b=t-(padding if t<duration-.02 else 0)
            if b-a>=.06: result.append((a,b))
            start=None
    if start is not None:
        a=start+(padding if start>.02 else 0)
        if duration-a>=.06: result.append((a,duration))
    return result

def keep_intervals(cuts,duration):
    out=[]; pos=0
    for a,b in sorted(cuts):
        if a-pos>.015: out.append((pos,a))
        pos=max(pos,b)
    if duration-pos>.015: out.append((pos,duration))
    return out or [(0,duration)]

def unique_output(outdir,stem):
    base=stem+'_SUB'; path=outdir/(base+'.mp4'); i=2
    while any(path.with_suffix(s).exists() for s in ('.mp4','.ass','.srt','.mp4.part')):
        path=outdir/(f'{base}_{i}.mp4'); i+=1
    return path

def groups_of(words,limit,duration):
    groups=[]; cur=[]
    for start,end,text in sorted(words,key=lambda x:x[0]):
        if start>=duration or end<start: continue
        start=max(0,start); end=min(duration,max(start+.02,end))
        if cur and (len(cur)>=limit or start-cur[-1][1]>.55 or end-cur[0][0]>2.7 or cur[-1][2].endswith(('.', '!', '?', '…'))):
            groups.append(cur); cur=[]
        cur.append((start,end,text))
    if cur: groups.append(cur)
    return groups

def timestamp(t,ass=True):
    scale=100 if ass else 1000; ticks=max(0,round(t*scale)); seconds,sub=divmod(ticks,scale); hours,seconds=divmod(seconds,3600); minutes,seconds=divmod(seconds,60)
    return f'{hours}:{minutes:02}:{seconds:02}.{sub:02}' if ass else f'{hours:02}:{minutes:02}:{seconds:02},{sub:03}'

def ass_color(hexcolor):
    c=hexcolor.lstrip('#'); return '&H'+c[4:6]+c[2:4]+c[0:2]+'&'

def esc(text):
    return text.replace('\\','／').replace('{','(').replace('}',')').replace('\n',' ')

CASE_MODES = ('Original', 'Mayúsculas', 'Minúsculas')

def format_case(text,cfg):
    mode=cfg.case_mode or ('Mayúsculas' if cfg.uppercase else 'Original')
    return text.upper() if mode=='Mayúsculas' else text.lower() if mode=='Minúsculas' else text

def make_subtitles(words,cfg,w,h,duration):
    scale=1080/min(w,h); x=round(w*scale); y=round(h*scale)
    margin=round(y*cfg.position/100); side=round(x*.07); font=cfg.font.replace(',',' ').replace('\n',' ')
    header=f'''[Script Info]\nScriptType: v4.00+\nPlayResX: {x}\nPlayResY: {y}\nScaledBorderAndShadow: yes\nWrapStyle: 0\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,{font},{cfg.size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,{-1 if cfg.bold else 0},0,0,0,100,100,0,0,1,4,2,2,{side},{side},{margin},1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    events=[]; srt=[]; groups=groups_of(words,cfg.words,duration)
    def event(a,b,text):
        if round(b*100)>round(a*100): events.append(f'Dialogue: 0,{timestamp(a)},{timestamp(b)},Default,,0,0,0,,{text}')
    for i,g in enumerate(groups):
        start=g[0][0]; next_start=groups[i+1][0][0] if i+1<len(groups) else duration
        end=min(duration,next_start,max(g[-1][1],start+.15)+.10)
        if end<=start: continue
        plain=[format_case(t,cfg) for _,_,t in g]
        text=[esc(t) for t in plain]
        gap=(r"{\fsp"+str(cfg.letter_spacing+cfg.word_spacing)+"} "+r"{\fsp"+str(cfg.letter_spacing)+"}") if cfg.word_spacing else " "
        # Keep lines readable; automatic ASS wrap also handles unusually long names.
        def phrase(active=-1):
            return (r'{\fsp'+str(cfg.letter_spacing)+'}')+gap.join((r'{\c'+ass_color(cfg.color)+'}'+t+r'{\c&HFFFFFF&}') if j==active else t for j,t in enumerate(text))
        if cfg.highlight:
            for j,(a,b,_) in enumerate(g):
                a=max(start,a); b=min(end,g[j+1][0] if j+1<len(g) else end)
                event(a,b,phrase(j))
        else: event(start,end,phrase())
        srt.append(f'{len(srt)+1}\n{timestamp(start,False)} --> {timestamp(end,False)}\n'+ ' '.join(plain))
    return header+'\n'.join(events)+'\n','\n\n'.join(srt)+'\n'
