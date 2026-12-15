"""Interfaz gráfica para Windows. Ejecutar con ABRIR.bat."""
import json, os, queue, threading, traceback, sys
from pathlib import Path
from dataclasses import asdict
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, font as tkfont
from motor import Engine, Settings, Cancelled, CASE_MODES, format_case
from revision import load_rules
from editor_ui import text_dialog, dictionary_dialog, Review
from actualizador import VERSION, UpdateController

APPDIR=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'SubtituladorPRO'
APPDIR.mkdir(parents=True,exist_ok=True)
CONFIG=APPDIR/'config.json'
RULES=APPDIR/'correcciones.json'

def font_search_key(value):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFKD',value.casefold()) if not unicodedata.combining(c))


def preview_base_size(v):
    try: return max(20,float(v['size'].get()))
    except ValueError: return 54

def draw_styled_text(canvas,text,v,cx,cy,size,scale,family=None,max_width=None):
    """Approximate ASS spacing in the Tk preview, without changing subtitle text."""
    mode=v['case_mode'].get()
    text=text.upper() if mode=='Mayúsculas' else text.lower() if mode=='Minúsculas' else text
    words=text.split()
    font=tkfont.Font(root=canvas,family=family or v['font'].get(),size=-max(7,int(size)),weight='bold' if v['bold'].get() else 'normal')
    ls=float(v['letter_spacing'].get())*scale; ws=float(v['word_spacing'].get())*scale
    def measure(word):
        return sum(font.measure(ch) for ch in word)+ls*max(0,len(word)-1) if ls else font.measure(word)
    def width(): return sum(measure(t) for t in words)+max(0,len(words)-1)*(font.measure(' ')+ls+ws)
    if max_width:
        while size>8 and width()>max_width:
            size-=1; font.configure(size=-max(7,int(size))); ls=float(v['letter_spacing'].get())*scale*size/30; ws=float(v['word_spacing'].get())*scale*size/30
    x=cx-width()/2
    for i,word in enumerate(words):
        fill=v['color'].get() if i==len(words)-1 and v['highlight'].get() else 'white'
        for part in (list(word) if ls else [word]):
            for dx,dy in ((-2,0),(2,0),(0,-2),(0,2),(-1,-1),(1,1),(-1,1),(1,-1)):
                canvas.create_text(x+dx,cy+dy,anchor='w',text=part,font=font,fill='black')
            canvas.create_text(x,cy,anchor='w',text=part,font=font,fill=fill)
            x+=font.measure(part)+(ls if ls else 0)
        x+=font.measure(' ')+ws
    return font

class TextStyle(tk.Toplevel):
    def __init__(self,parent):
        super().__init__(parent); self.title('Estilo de texto'); self.geometry('620x455'); self.minsize(520,420); self.transient(parent)
        self.v=parent.v; self.sample=tk.StringVar(self,value='Es muy cabrona'); self.old={k:self.v[k].get() for k in ('bold','case_mode','letter_spacing','word_spacing')}
        panel=ttk.Frame(self,padding=16); panel.pack(fill='both',expand=True)
        ttk.Label(panel,text='ESTILO Y ESPACIADO',font=('Segoe UI',15,'bold')).pack(anchor='w')
        row=ttk.Frame(panel); row.pack(fill='x',pady=8)
        ttk.Checkbutton(row,text='Negrita',variable=self.v['bold']).pack(side='left')
        ttk.Label(row,text='Mayúsculas / minúsculas:').pack(side='left',padx=(20,5))
        ttk.Combobox(row,textvariable=self.v['case_mode'],values=CASE_MODES,state='readonly',width=14).pack(side='left')
        for label,key,lo,hi in [('Separación entre letras', 'letter_spacing', -4,20),('Separación entre palabras','word_spacing',-12,45)]:
            row=ttk.Frame(panel); row.pack(fill='x',pady=4)
            ttk.Label(row,text=label).pack(anchor='w')
            tk.Scale(row,from_=lo,to=hi,orient='horizontal',resolution=1,variable=self.v[key],showvalue=True,bg='#111827',fg='white',highlightthickness=0,troughcolor='#475569').pack(fill='x')
        ttk.Label(panel,text='Valores negativos = juntar · positivos = separar · 0 = normal').pack(anchor='w',pady=(0,5))
        ttk.Entry(panel,textvariable=self.sample).pack(fill='x')
        self.canvas=tk.Canvas(panel,height=82,bg='#334155',highlightthickness=0); self.canvas.pack(fill='both',expand=True,pady=5)
        buttons=ttk.Frame(panel); buttons.pack(fill='x')
        ttk.Button(buttons,text='Restablecer espaciado',command=self.reset).pack(side='left')
        ttk.Button(buttons,text='Cancelar',command=self.cancel).pack(side='right')
        ttk.Button(buttons,text='Aplicar',style='Accent.TButton',command=self.destroy).pack(side='right',padx=5)
        self.traces=[(self.v[k],self.v[k].trace_add('write',self.draw)) for k in self.old]; self.traces.append((self.sample,self.sample.trace_add('write',self.draw)))
        self.canvas.bind('<Configure>',self.draw); self.protocol('WM_DELETE_WINDOW',self.cancel); self.bind('<Escape>',lambda _:self.cancel()); self.bind('<Destroy>',self.cleanup,add='+'); self.grab_set(); self.draw()
    def draw(self,*_):
        self.canvas.delete('all'); w=max(100,self.canvas.winfo_width()); h=max(50,self.canvas.winfo_height())
        self.preview_font=draw_styled_text(self.canvas,self.sample.get(),self.v,w/2,h/2,30,30/preview_base_size(self.v),max_width=w-24)
    def reset(self):
        self.v['letter_spacing'].set('0'); self.v['word_spacing'].set('0')
    def cancel(self):
        for k,val in self.old.items(): self.v[k].set(val)
        self.destroy()
    def cleanup(self,event):
        if event.widget is self:
            for var,trace in self.traces: var.trace_remove('write',trace)


class FontPicker(tk.Toplevel):
    """Local installed font browser; each row uses its own typeface."""
    def __init__(self,parent,current,on_select):
        super().__init__(parent)
        self.title('Buscar tipografías'); self.geometry('610x570'); self.minsize(440,390)
        self.transient(parent); self.on_select=on_select
        self.configure(bg='#111827')
        self.families=sorted({f for f in tkfont.families(self) if f.strip() and not f.startswith('@')},key=str.casefold)
        self.fonts={}; self.filtered=[]; self.selected=None
        self.query=tk.StringVar(self); self.count=tk.StringVar(self)
        self.sample=tk.StringVar(self,value='ES MUY CABRONA')
        top=ttk.Frame(self,padding=12); top.pack(fill='x')
        ttk.Label(top,text='BUSCAR TIPOGRAFÍA',font=('Segoe UI',13,'bold')).pack(anchor='w')
        searchbar=ttk.Frame(top); searchbar.pack(fill='x',pady=(6,2))
        self.entry=ttk.Entry(searchbar,textvariable=self.query); self.entry.pack(side='left',fill='x',expand=True)
        ttk.Button(searchbar,text='Limpiar',command=lambda:self.query.set('')).pack(side='left',padx=(5,0))
        ttk.Label(top,textvariable=self.count).pack(anchor='w')
        panel=ttk.Frame(self,padding=(12,0,12,0)); panel.pack(fill='both',expand=True)
        self.rows=tk.Text(panel,wrap='none',height=9,cursor='hand2',bg='#1f2937',fg='#f3f4f6',relief='flat',highlightthickness=0,padx=9,pady=4,takefocus=True,state='disabled')
        scroll=ttk.Scrollbar(panel,command=self.rows.yview); scroll.pack(side='right',fill='y')
        self.rows.configure(yscrollcommand=scroll.set); self.rows.pack(side='left',fill='both',expand=True)
        self.rows.tag_configure('chosen',background='#475569',foreground='#facc15')
        self.rows.bind('<Button-1>',self.click); self.rows.bind('<Double-Button-1>',self.double_click)
        bottom=ttk.Frame(self,padding=12); bottom.pack(fill='x')
        ttk.Label(bottom,text='Texto de prueba (editable)').pack(anchor='w')
        ttk.Entry(bottom,textvariable=self.sample).pack(fill='x',pady=(3,5))
        self.preview=tk.Canvas(bottom,height=82,bg='#334155',highlightthickness=0); self.preview.pack(fill='x'); self.preview.bind('<Configure>',lambda _:self.draw_sample())
        buttons=ttk.Frame(bottom); buttons.pack(fill='x',pady=(7,0))
        ttk.Button(buttons,text='Cancelar',command=self.destroy).pack(side='right')
        self.accept_button=ttk.Button(buttons,text='Usar esta fuente',style='Accent.TButton',command=self.accept); self.accept_button.pack(side='right',padx=6)
        self.query.trace_add('write',lambda *_:self.refresh()); self.sample.trace_add('write',lambda *_:self.draw_sample())
        self.bind('<Escape>',lambda _:self.destroy()); self.bind('<Return>',lambda _:self.accept())
        for widget in (self.entry,self.rows):
            widget.bind('<Up>',lambda _:self.move(-1)); widget.bind('<Down>',lambda _:self.move(1))
        self.refresh(preferred=current); self.grab_set(); self.entry.focus_set()

    def refresh(self,preferred=None):
        old=preferred or (self.filtered[self.selected] if self.selected is not None and self.selected<len(self.filtered) else None)
        key=font_search_key(self.query.get().strip())
        self.filtered=[f for f in self.families if key in font_search_key(f)]
        self.rows.configure(state='normal'); self.rows.delete('1.0','end')
        for i,family in enumerate(self.filtered):
            if family not in self.fonts:
                self.fonts[family]=tkfont.Font(root=self,family=family,size=17,weight='bold')
            tag='font_'+str(self.families.index(family))
            self.rows.tag_configure(tag,font=self.fonts[family],spacing1=3,spacing3=3)
            self.rows.insert('end',family+'\n',tag)
        self.rows.tag_raise('chosen'); self.rows.configure(state='disabled')
        self.count.set(f'{len(self.filtered)} de {len(self.families)} fuentes instaladas')
        index=self.filtered.index(old) if old in self.filtered else (0 if self.filtered else None)
        self.select(index)

    def select(self,index):
        self.rows.tag_remove('chosen','1.0','end'); self.selected=index
        if index is not None and 0<=index<len(self.filtered):
            line=index+1; self.rows.tag_add('chosen',f'{line}.0',f'{line+1}.0'); self.rows.see(f'{line}.0'); self.accept_button.configure(state='normal')
        else: self.selected=None; self.accept_button.configure(state='disabled')
        self.draw_sample()

    def click(self,event):
        index=int(self.rows.index(f'@{event.x},{event.y}').split('.')[0])-1
        if 0<=index<len(self.filtered): self.select(index)
        return 'break'

    def double_click(self,event):
        self.click(event); self.accept(); return 'break'

    def move(self,delta):
        if self.filtered: self.select(max(0,min(len(self.filtered)-1,(self.selected or 0)+delta)))
        return 'break'

    def draw_sample(self):
        self.preview.delete('all'); w=max(100,self.preview.winfo_width()); h=max(60,self.preview.winfo_height())
        if self.selected is None:
            self.preview.create_text(w/2,h/2,text='No se encontraron fuentes',fill='white',font=('Segoe UI',11)); return
        family=self.filtered[self.selected]
        self.sample_font=draw_styled_text(self.preview,self.sample.get() or 'México hace historia',self.master.v,w/2,h/2,30,30/preview_base_size(self.master.v),family=family,max_width=w-20)

    def accept(self):
        if self.selected is not None:
            family=self.filtered[self.selected]; self.on_select(family); self.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('SUBTITULADOR PRO | V'+VERSION)
        sw,sh=self.winfo_screenwidth(),self.winfo_screenheight()
        w,h=min(1080, max(300,sw-40)),min(780,max(280,sh-120))
        self.geometry(f'{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h-65)//2)}'); self.minsize(min(520,w),min(340,h))
        self.configure(bg='#111827'); self.files=[]; self.scripts={}; self.rules=load_rules(RULES); self.review_enabled=tk.BooleanVar(value=True); self.review_window=None; self.events=queue.Queue(); self.worker=None; self.stop=threading.Event(); self.output=tk.StringVar(value=''); self.lastdir=None
        defaults=asdict(Settings())
        try:
            saved=json.loads(CONFIG.read_text(encoding='utf-8')); defaults.update({k:v for k,v in saved.items() if k in defaults})
        except (OSError,ValueError): pass
        if defaults['case_mode'] not in CASE_MODES: defaults['case_mode']='Mayúsculas' if defaults['uppercase'] else 'Original'
        self.v={k:(tk.BooleanVar(value=v) if isinstance(v,bool) else tk.StringVar(value=str(v))) for k,v in defaults.items()}
        style=ttk.Style(self); style.theme_use('clam'); style.configure('TFrame',background='#111827'); style.configure('Panel.TFrame',background='#1f2937'); style.configure('TLabel',background='#111827',foreground='#e5e7eb',font=('Segoe UI',10)); style.configure('Panel.TLabel',background='#1f2937',foreground='#e5e7eb'); style.configure('TCheckbutton',background='#1f2937',foreground='#f3f4f6'); style.map('TCheckbutton',background=[('active','#1f2937')],foreground=[('active','#ffffff')]); style.configure('TButton',font=('Segoe UI',10),padding=7); style.configure('Accent.TButton',background='#facc15',foreground='#111827',font=('Segoe UI',11,'bold')); style.map('Accent.TButton',background=[('active','#fde047'),('disabled','#6b7280')]); style.configure('Horizontal.TProgressbar',background='#facc15',troughcolor='#374151')
        shell=ttk.Frame(self,padding=8); shell.pack(fill='both',expand=True)
        # Reserve space for actions before the scrollable area can consume it.
        footer=ttk.Frame(shell); footer.pack(side='bottom',fill='x')
        viewport=ttk.Frame(shell); viewport.pack(side='top',fill='both',expand=True)
        viewport.columnconfigure(0,weight=1); viewport.rowconfigure(0,weight=1)
        self.content_canvas=tk.Canvas(viewport,bg='#111827',highlightthickness=0)
        self.content_canvas.grid(row=0,column=0,sticky='nsew')
        vs=ttk.Scrollbar(viewport,orient='vertical',command=self.content_canvas.yview); vs.grid(row=0,column=1,sticky='ns')
        hs=ttk.Scrollbar(viewport,orient='horizontal',command=self.content_canvas.xview); hs.grid(row=1,column=0,sticky='ew')
        self.content_canvas.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        outer=ttk.Frame(self.content_canvas,padding=8)
        window=self.content_canvas.create_window(0,0,window=outer,anchor='nw')
        def resize_content(_=None):
            cw=max(self.content_canvas.winfo_width(),outer.winfo_reqwidth())
            ch=max(self.content_canvas.winfo_height(),outer.winfo_reqheight())
            self.content_canvas.itemconfigure(window,width=cw,height=ch)
            self.content_canvas.configure(scrollregion=(0,0,cw,ch))
        outer.bind('<Configure>',resize_content); self.content_canvas.bind('<Configure>',resize_content)
        def wheel(event):
            widget=event.widget
            if widget.winfo_toplevel() is not self or isinstance(widget,(tk.Text,tk.Listbox,ttk.Combobox,ttk.Scrollbar)): return
            # Only scroll over the content pane, not other dialogs or the fixed footer.
            while widget is not self and widget is not self.content_canvas:
                widget=widget.master
            if widget is not self.content_canvas: return
            delta=getattr(event,'delta',0)
            step=-1 if delta>0 or getattr(event,'num',0)==4 else 1
            self.content_canvas.yview_scroll(step*3,'units'); return 'break'
        self.bind('<MouseWheel>',wheel,add='+'); self.bind('<Button-4>',wheel,add='+'); self.bind('<Button-5>',wheel,add='+')
        tk.Label(outer,text='SUBTITULADOR PRO',font=('Segoe UI',23,'bold'),fg='#facc15',bg='#111827').pack(anchor='w')
        ttk.Label(outer,text='Edición local • Cortes de silencios • Subtítulos por palabra • Exportación MP4').pack(anchor='w',pady=(0,12))
        body=ttk.Frame(outer); body.pack(fill='both',expand=True); body.columnconfigure(0,weight=1); body.columnconfigure(1,weight=1); body.rowconfigure(0,weight=1)
        left=ttk.Frame(body,style='Panel.TFrame',padding=12); left.grid(row=0,column=0,sticky='nsew',padx=(0,8)); right=ttk.Frame(body,style='Panel.TFrame',padding=12); right.grid(row=0,column=1,sticky='nsew')
        ttk.Label(left,text='1. VIDEOS',style='Panel.TLabel',font=('Segoe UI',12,'bold')).pack(anchor='w')
        buttons=ttk.Frame(left,style='Panel.TFrame'); buttons.pack(fill='x',pady=6)
        ttk.Button(buttons,text='Agregar videos',command=self.add).pack(side='left'); ttk.Button(buttons,text='Quitar',command=self.remove).pack(side='left',padx=4); ttk.Button(buttons,text='Vaciar',command=self.clear).pack(side='left')
        self.list=tk.Listbox(left,height=5,selectmode='extended',bg='#111827',fg='#f3f4f6',selectbackground='#4b5563',relief='flat'); self.list.pack(fill='x')
        scriptbar=ttk.Frame(left,style='Panel.TFrame'); scriptbar.pack(fill='x',pady=(5,0))
        ttk.Button(scriptbar,text='Cargar / pegar guion',command=self.script).pack(side='left')
        ttk.Button(scriptbar,text='Diccionario aprendido',command=self.dictionary).pack(side='left',padx=4)
        self.scriptstatus=tk.StringVar(value='Guion opcional: selecciona un video.')
        ttk.Label(left,textvariable=self.scriptstatus,style='Panel.TLabel',wraplength=420).pack(anchor='w')
        ttk.Checkbutton(left,text='Revisar subtítulos antes de exportar',variable=self.review_enabled).pack(anchor='w',pady=(4,0))
        self.list.bind('<<ListboxSelect>>',lambda _:self.update_scriptstatus())
        ttk.Label(left,text='Carpeta de salida (vacía = junto al original)',style='Panel.TLabel').pack(anchor='w',pady=(10,3))
        row=ttk.Frame(left,style='Panel.TFrame'); row.pack(fill='x'); ttk.Entry(row,textvariable=self.output).pack(side='left',fill='x',expand=True); ttk.Button(row,text='Elegir',command=self.choose_output).pack(side='left',padx=(4,0))
        ttk.Label(left,text='2. VISTA PREVIA DEL ESTILO',style='Panel.TLabel',font=('Segoe UI',12,'bold')).pack(anchor='w',pady=(12,4))
        self.preview=tk.Canvas(left,height=240,bg='#111827',highlightthickness=0); self.preview.pack(fill='both',expand=True); self.preview.bind('<Configure>',lambda _:self.draw())
        ttk.Label(right,text='3. CONFIGURACIÓN',style='Panel.TLabel',font=('Segoe UI',12,'bold')).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,6)); right.columnconfigure(1,weight=1)
        def setting(r,label,key,values=None):
            ttk.Label(right,text=label,style='Panel.TLabel').grid(row=r,column=0,sticky='w',pady=3,padx=(0,8)); widget=ttk.Combobox(right,textvariable=self.v[key],values=values,state='readonly') if values else ttk.Entry(right,textvariable=self.v[key]); widget.grid(row=r,column=1,sticky='ew',pady=3)
        ttk.Label(right,text='Fuente',style='Panel.TLabel').grid(row=1,column=0,sticky='w',pady=3,padx=(0,8))
        fontrow=ttk.Frame(right,style='Panel.TFrame'); fontrow.grid(row=1,column=1,sticky='ew',pady=3)
        self.selected_font=tkfont.Font(root=self,family=self.v['font'].get(),size=13,weight='bold')
        self.fontlabel=tk.Label(fontrow,textvariable=self.v['font'],font=self.selected_font,bg='#111827',fg='#f3f4f6',anchor='w',padx=7)
        self.fontlabel.pack(side='left',fill='x',expand=True); self.fontlabel.bind('<Button-1>',lambda _:self.pick_font())
        ttk.Button(fontrow,text='Buscar…',command=self.pick_font).pack(side='right',padx=(4,0))
        self.v['font'].trace_add('write',lambda *_:self.selected_font.configure(family=self.v['font'].get()))
        setting(2,'Tamaño (base 1080)','size'); setting(3,'Palabras por bloque','words',['2','3','4','5','6','7']); setting(4,'Altura desde abajo (%)','position');
        ttk.Label(right,text='Color de resaltado',style='Panel.TLabel').grid(row=5,column=0,sticky='w'); self.colorbutton=tk.Button(right,textvariable=self.v['color'],command=self.choose_color,relief='flat'); self.colorbutton.grid(row=5,column=1,sticky='ew',pady=3)
        ttk.Checkbutton(right,text='Resaltar palabra pronunciada',variable=self.v['highlight']).grid(row=6,column=0,columnspan=2,sticky='w',pady=3)
        ttk.Button(right,text='Estilo de texto: negrita, caja y espaciado…',command=self.text_style).grid(row=7,column=0,columnspan=2,sticky='ew',pady=3)
        ttk.Separator(right).grid(row=8,column=0,columnspan=2,sticky='ew',pady=6)
        ttk.Checkbutton(right,text='Eliminar silencios',variable=self.v['cut']).grid(row=9,column=0,columnspan=2,sticky='w',pady=3)
        setting(10,'Silencio mínimo (seg.)','silence',['0.3','0.5','0.8','1.0','1.5','2.0']); setting(11,'Umbral de silencio (dB)','noise',['-45','-40','-35','-30','-25']); setting(12,'Margen de voz (seg.)','padding',['0.08','0.12','0.18','0.25']); setting(13,'Modelo de voz','model',['tiny','base','small','medium','large-v3']); setting(14,'Calidad MP4 (menor = mejor)','quality',['17','19','21','23'])
        ttk.Label(right,text='Small: equilibrio entre precisión y velocidad.\nBase: más rápido. Medium: más exigente.\nLos silencios se detectan por volumen; la música\nde fondo puede impedir algunos cortes.',style='Panel.TLabel',wraplength=340).grid(row=15,column=0,columnspan=2,sticky='w',pady=(7,3))
        for v in self.v.values(): v.trace_add('write',lambda *_:self.draw())
        bottom=ttk.Frame(footer); bottom.pack(fill='x',pady=(5,0)); bottom.columnconfigure(0,weight=1); bottom.columnconfigure(1,weight=1)
        self.startbutton=ttk.Button(bottom,text='PROCESAR VIDEOS',style='Accent.TButton',command=self.start); self.startbutton.grid(row=0,column=0,sticky='ew',padx=(0,3),pady=2)
        self.cancelbutton=ttk.Button(bottom,text='Cancelar',state='disabled',command=self.cancel); self.cancelbutton.grid(row=0,column=1,sticky='ew',pady=2)
        ttk.Button(bottom,text='Guardar ajustes',command=self.save).grid(row=1,column=0,sticky='ew',padx=(0,3),pady=2)
        ttk.Button(bottom,text='Abrir carpeta de salida',command=self.open_output).grid(row=1,column=1,sticky='ew',pady=2)
        self.status=tk.StringVar(value='Listo para comenzar'); ttk.Label(footer,textvariable=self.status).pack(anchor='w',pady=(7,2)); self.bar=ttk.Progressbar(footer,maximum=100); self.bar.pack(fill='x'); self.log=tk.Text(footer,height=2,bg='#0b1220',fg='#cbd5e1',relief='flat',font=('Consolas',9),state='disabled'); self.log.pack(fill='x',pady=(5,0)); self.after(100,self.poll); self.protocol('WM_DELETE_WINDOW',self.close); self.draw()
        self.updater=UpdateController(self, APPDIR)
    def pick_font(self):
        FontPicker(self,self.v['font'].get(),self.v['font'].set)
    def draw(self):
        if not hasattr(self,'preview') or not hasattr(self,'colorbutton'): return
        c=self.preview; c.delete('all'); W=max(100,c.winfo_width()); H=max(100,c.winfo_height()); h=H-12; w=h*9/16; cx=W/2; x=cx-w/2; y=6
        c.create_rectangle(x,y,x+w,y+h,fill='#334155',outline='#64748b'); c.create_oval(cx-w*.19,y+h*.20,cx+w*.19,y+h*.43,fill='#64748b',outline=''); c.create_oval(cx-w*.35,y+h*.39,cx+w*.35,y+h*.76,fill='#475569',outline=''); c.create_text(cx,y+15,text='9:16',fill='#e2e8f0',font=('Segoe UI',8))
        try: size=max(7,round(int(self.v['size'].get())*w/1080*1.5)); pos=float(self.v['position'].get())/100
        except ValueError: size=12; pos=.16
        color=self.v['color'].get(); self.colorbutton.configure(bg=color,fg='#111827' if color.lower() not in ('#000000','#111111') else 'white')
        self.preview_font=draw_styled_text(c,'México hace historia',self.v,cx,y+h*(1-max(.04,min(.8,pos)))-size,size,w/1080)
    def text_style(self):
        if self.worker and self.worker.is_alive(): return
        TextStyle(self)
    def add(self):
        if self.worker and self.worker.is_alive(): return
        for p in filedialog.askopenfilenames(filetypes=[('Videos','*.mp4 *.mov *.mkv *.avi *.webm *.m4v'),('Todos','*.*')]):
            if p not in self.files: self.files.append(p); self.list.insert('end',Path(p).name)
    def script(self):
        if self.worker and self.worker.is_alive(): return
        selection=self.list.curselection()
        if len(selection)!=1:
            if len(self.files)==1: selection=(0,)
            else: messagebox.showinfo('Guion','Selecciona exactamente un video.'); return
        path=self.files[selection[0]]
        result=text_dialog(self,'Guion de '+Path(path).name,self.scripts.get(path,''))
        if result is not None:
            if result.strip(): self.scripts[path]=result
            else: self.scripts.pop(path,None)
            self.update_scriptstatus(path)
    def update_scriptstatus(self,path=None):
        sel=self.list.curselection()
        if path is None and len(sel)==1: path=self.files[sel[0]]
        self.scriptstatus.set(('Guion cargado: '+Path(path).name) if path in self.scripts else f'Guiones asignados: {len(self.scripts)}. Selecciona un video.')
    def dictionary(self):
        if self.worker and self.worker.is_alive(): return
        dictionary_dialog(self,self.rules,RULES)
    def remove(self):
        if self.worker and self.worker.is_alive(): return
        for i in reversed(self.list.curselection()): self.list.delete(i); self.scripts.pop(self.files.pop(i),None)
        self.update_scriptstatus()
    def clear(self):
        if self.worker and self.worker.is_alive(): return
        self.files.clear(); self.scripts.clear(); self.list.delete(0,'end'); self.update_scriptstatus()
    def choose_output(self):
        d=filedialog.askdirectory(); self.output.set(d) if d else None
    def choose_color(self):
        _,c=colorchooser.askcolor(self.v['color'].get(),parent=self)
        if c: self.v['color'].set(c)
    def settings(self):
        d={k:v.get() for k,v in self.v.items()}
        for k in ('size','noise','words','position','quality','letter_spacing','word_spacing'): d[k]=int(d[k])
        for k in ('silence','padding'): d[k]=float(d[k])
        if not 20<=d['size']<=150 or not 3<=d['position']<=80: raise ValueError('Tamaño de 20 a 150 y altura de 3 a 80%.')
        if d['case_mode'] not in CASE_MODES or not -4<=d['letter_spacing']<=20 or not -12<=d['word_spacing']<=45: raise ValueError('Espaciado o modo de texto inválido.')
        d['uppercase']=d['case_mode']=='Mayúsculas'
        return Settings(**d)
    def save(self,quiet=False):
        try: cfg=self.settings(); CONFIG.write_text(json.dumps(asdict(cfg),ensure_ascii=False,indent=2),encoding='utf-8'); self.status.set('Ajustes guardados') if not quiet else None; return cfg
        except (ValueError,OSError) as e: messagebox.showerror('Configuración',str(e)); return None
    def start(self):
        if self.updater.installing: return
        if self.worker and self.worker.is_alive(): return
        if not self.files: messagebox.showinfo('Videos','Agrega al menos un video.'); return
        cfg=self.save(True)
        if not cfg: return
        files=list(self.files); scripts=dict(self.scripts); review_enabled=self.review_enabled.get(); out=self.output.get(); self.stop.clear(); self.startbutton.configure(state='disabled'); self.cancelbutton.configure(state='normal'); self.bar['value']=0; self.status.set('Iniciando…')
        def work():
            success=0; failed=0; cancelled=False
            try:
                engine=Engine(log=lambda s:self.events.put(('log',s)),progress=lambda p:self.events.put(('progress',p)),stop=self.stop)
                for i,source in enumerate(files,1):
                    engine.check(); self.events.put(('status',f'Video {i}/{len(files)}: {Path(source).name}'))
                    try:
                        dest=Path(out) if out else Path(source).parent/'Subtitulados'; result,_=engine.process(source,dest,cfg,script=scripts.get(source,""),review=self.request_review if review_enabled else None,rules=load_rules(RULES)); self.events.put(('dir',str(result.parent))); success+=1
                    except Cancelled: raise
                    except Exception as e: failed+=1; self.events.put(('log',f'ERROR en {Path(source).name}: {e}')); self.write_error()
            except Cancelled: cancelled=True
            except Exception as e: failed+=1; self.events.put(('log',f'ERROR: {e}')); self.write_error()
            finally: self.events.put(('done',(success,failed,cancelled)))
        self.worker=threading.Thread(target=work,daemon=True); self.worker.start()
    def request_review(self,words,duration,media,name):
        reply=queue.Queue(maxsize=1)
        self.events.put(('review',(words,duration,media,name,reply)))
        while True:
            if self.stop.is_set(): raise Cancelled('Proceso cancelado.')
            try: result=reply.get(timeout=.2); break
            except queue.Empty: pass
        if result is None: self.stop.set(); raise Cancelled('Revisión cancelada.')
        return result
    def show_review(self,payload):
        words,duration,media,name,reply=payload
        if self.stop.is_set(): return
        self.rules=load_rules(RULES)
        def finish(result):
            self.review_window=None; reply.put_nowait(result)
        self.review_window=Review(self,words,duration,media,name,RULES,self.rules,finish)
        self.status.set('Revisión pendiente: '+name)
    def write_error(self):
        with (APPDIR/'errores.log').open('a',encoding='utf-8') as f: f.write(traceback.format_exc()+'\n')
    def cancel(self): self.stop.set(); self.review_window.finish(None) if self.review_window else None; self.status.set('Cancelando cuando termine la operación en curso…'); self.cancelbutton.configure(state='disabled')
    def poll(self):
        try:
            while True:
                k,v=self.events.get_nowait()
                if k=='progress': self.bar['value']=v
                elif k=='status': self.status.set(v)
                elif k=='dir': self.lastdir=v
                elif k=='review': self.show_review(v)
                elif k=='log': self.log.configure(state='normal'); self.log.insert('end',v+'\n'); self.log.see('end'); self.log.configure(state='disabled')
                elif k=='done':
                    a,b,c=v; self.startbutton.configure(state='normal'); self.cancelbutton.configure(state='disabled'); self.status.set(f'{"Cancelado" if c else "Terminado"} · {a} completado(s), {b} error(es)'); messagebox.showinfo('Resultado',self.status.get())
        except queue.Empty: pass
        self.after(100,self.poll)
    def open_output(self):
        p=self.lastdir or self.output.get() or (str(Path(self.files[0]).parent/'Subtitulados') if self.files else '')
        if p and Path(p).is_dir(): os.startfile(p) if os.name=='nt' else __import__('subprocess').Popen(['xdg-open',p])
        else: messagebox.showinfo('Carpeta','Todavía no hay carpeta de salida.')
    def close(self):
        if self.updater.installing:
            messagebox.showinfo('Actualizaciones','La actualización está en proceso.',parent=self); return
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno('Salir','Hay un proceso activo. ¿Cancelar y cerrar cuando se detenga?'): return
            self.stop.set(); self.review_window.finish(None) if self.review_window else None; self.status.set('Cancelando…'); self.after(300,self.wait_close)
        else: self.destroy()
    def wait_close(self):
        if self.worker and self.worker.is_alive(): self.after(300,self.wait_close)
        else: self.destroy()

if __name__=='__main__':
    try: App().mainloop()
    except Exception:
        with (APPDIR/'errores.log').open('a',encoding='utf-8') as f: f.write(traceback.format_exc())
        raise
