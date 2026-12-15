import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from revision import tokens, retime, learn, apply_rules, save_rules, rule_key
from motor import groups_of, timestamp


def text_dialog(parent,title,initial=''):
    w=tk.Toplevel(parent); w.title(title); w.geometry('740x500'); w.transient(parent); w.grab_set(); result=[None]
    ttk.Label(w,text='Pega el guion narrado o carga un archivo TXT (sin instrucciones de voz).').pack(anchor='w',padx=12,pady=8)
    frame=ttk.Frame(w); frame.pack(fill='both',expand=True,padx=12)
    t=tk.Text(frame,wrap='word',undo=True,font=('Segoe UI',12)); t.pack(side='left',fill='both',expand=True); bar=ttk.Scrollbar(frame,command=t.yview); bar.pack(side='right',fill='y'); t.configure(yscrollcommand=bar.set); t.insert('1.0',initial)
    def load():
        p=filedialog.askopenfilename(parent=w,filetypes=[('Texto','*.txt'),('Todos','*.*')]);
        if p:
            try:
                try: data=Path(p).read_text(encoding='utf-8-sig')
                except UnicodeDecodeError: data=Path(p).read_text(encoding='cp1252')
                t.delete('1.0','end'); t.insert('1.0',data)
            except OSError as e: messagebox.showerror('Guion',str(e),parent=w)
    def accept(): result[0]=t.get('1.0','end-1c'); w.destroy()
    buttons=ttk.Frame(w); buttons.pack(fill='x',padx=12,pady=8)
    ttk.Button(buttons,text='Cargar TXT',command=load).pack(side='left'); ttk.Button(buttons,text='Guardar guion',command=accept).pack(side='right'); ttk.Button(buttons,text='Cancelar',command=w.destroy).pack(side='right',padx=6)
    t.focus_set(); parent.wait_window(w); return result[0]


def dictionary_dialog(parent,rules,path):
    w=tk.Toplevel(parent); w.title('Diccionario de correcciones aprendidas'); w.geometry('680x440'); w.transient(parent); w.grab_set()
    data=dict(rules)
    ttk.Label(w,text='Las reglas se aplican a coincidencias exactas. Elimina las que no deban repetirse.').pack(anchor='w',padx=10,pady=8)
    tree=ttk.Treeview(w,columns=('wrong','right'),show='headings',selectmode='browse'); tree.heading('wrong',text='Transcripción incorrecta'); tree.heading('right',text='Corrección'); tree.pack(fill='both',expand=True,padx=10)
    a=tk.StringVar(); b=tk.StringVar()
    def refresh():
        tree.delete(*tree.get_children())
        for k,v in sorted(data.items()): tree.insert('','end',values=(k,v))
    def selected(_=None):
        if tree.selection(): x,y=tree.item(tree.selection()[0],'values'); a.set(x); b.set(y)
    def add():
        k=rule_key(a.get()); v=b.get().strip()
        if not k or not v: messagebox.showwarning('Diccionario','Escribe la forma incorrecta y la correcta.',parent=w); return
        if k==rule_key(v): messagebox.showwarning('Diccionario','Las formas deben ser distintas (mayúsculas solas no cuentan).',parent=w); return
        data[k]=v; refresh(); a.set(''); b.set('')
    def remove():
        if tree.selection(): data.pop(tree.item(tree.selection()[0],'values')[0],None); refresh()
    def save():
        try: save_rules(path,data); rules.clear(); rules.update(data); w.destroy()
        except OSError as e: messagebox.showerror('Diccionario',str(e),parent=w)
    tree.bind('<<TreeviewSelect>>',selected); refresh()
    f=ttk.Frame(w); f.pack(fill='x',padx=10,pady=8); f.columnconfigure(1,weight=1)
    for i,(label,var) in enumerate([('Dice:',a),('Debe decir:',b)]): ttk.Label(f,text=label).grid(row=i,column=0,sticky='w'); ttk.Entry(f,textvariable=var).grid(row=i,column=1,sticky='ew',pady=2)
    controls=ttk.Frame(w); controls.pack(fill='x',padx=10,pady=8); ttk.Button(controls,text='Añadir / modificar',command=add).pack(side='left'); ttk.Button(controls,text='Eliminar regla',command=remove).pack(side='left',padx=5); ttk.Button(controls,text='Guardar diccionario',command=save).pack(side='right'); parent.wait_window(w)


class Review(tk.Toplevel):
    def __init__(self,parent,words,duration,media,name,rule_path,rules,callback):
        super().__init__(parent); self.title('REVISAR ANTES DE EXPORTAR | '+name); self.geometry('940x600'); self.minsize(700,460); self.transient(parent); self.grab_set(); self.callback=callback; self.rules=rules; self.rule_path=rule_path; self.blocks=groups_of(words,8,duration); self.current=None; self.finished=False; self.media=media
        self.protocol('WM_DELETE_WINDOW',self.cancel)
        ttk.Label(self,text='Revisa el texto. Selecciona un bloque, corrige y pulsa Aplicar. Exportar solo al aprobar.',font=('Segoe UI',12,'bold')).pack(anchor='w',padx=12,pady=(12,6))
        ttk.Label(self,text='La memoria es opcional: aprende sustituciones exactas, no cambios de contexto ni puntuación.').pack(anchor='w',padx=12,pady=(0,8))
        frame=ttk.Frame(self); frame.pack(fill='both',expand=True,padx=12)
        self.tree=ttk.Treeview(frame,columns=('time','text'),show='headings',selectmode='browse'); self.tree.heading('time',text='Tiempo'); self.tree.heading('text',text='Subtítulo'); self.tree.column('time',width=160,stretch=False); self.tree.column('text',width=650); self.tree.pack(side='left',fill='both',expand=True); sb=ttk.Scrollbar(frame,command=self.tree.yview); sb.pack(side='right',fill='y'); self.tree.configure(yscrollcommand=sb.set)
        self.entry=tk.StringVar(); self.remember=tk.BooleanVar(value=False); self.all_current=tk.BooleanVar(value=True)
        ttk.Label(self,text='Texto del bloque seleccionado:').pack(anchor='w',padx=12,pady=(8,2)); e=ttk.Entry(self,textvariable=self.entry,font=('Segoe UI',13)); e.pack(fill='x',padx=12); e.bind('<Return>',lambda _:self.apply())
        f=ttk.Frame(self); f.pack(fill='x',padx=12,pady=6); ttk.Checkbutton(f,text='Aprender esta corrección para futuros videos',variable=self.remember).pack(side='left'); ttk.Checkbutton(f,text='Aplicar lo aprendido al resto de este video',variable=self.all_current).pack(side='left',padx=8)
        self.info=tk.StringVar(value='Selecciona un bloque.'); ttk.Label(self,textvariable=self.info).pack(anchor='w',padx=12)
        f=ttk.Frame(self); f.pack(fill='x',padx=12,pady=6); ttk.Button(f,text='Aplicar corrección',command=self.apply).pack(side='left'); ttk.Button(f,text='Diccionario',command=lambda:dictionary_dialog(self,self.rules,self.rule_path)).pack(side='left',padx=5); ttk.Button(f,text='Reproducir video recortado',command=self.play).pack(side='left'); ttk.Button(f,text='Cancelar lote',command=self.cancel).pack(side='right'); ttk.Button(f,text='APROBAR Y EXPORTAR MP4',style='Accent.TButton',command=self.approve).pack(side='right',padx=5)
        self.tree.bind('<<TreeviewSelect>>',self.select); self.refresh(0)
    def blocktext(self,i): return ' '.join(t for _,_,t in self.blocks[i])
    def refresh(self,i=None):
        self.tree.delete(*self.tree.get_children())
        for n,g in enumerate(self.blocks):
            if g: self.tree.insert('','end',iid=str(n),values=(timestamp(g[0][0]),self.blocktext(n)))
        if i is not None and self.tree.exists(str(i)):
            self.tree.selection_set(str(i)); self.tree.see(str(i)); self.current=i; self.entry.set(self.blocktext(i))
    def select(self,_=None):
        if not self.tree.selection(): return
        i=int(self.tree.selection()[0]);
        if i==self.current: return
        if self.current is not None and self.entry.get()!=self.blocktext(self.current):
            if not messagebox.askyesno('Cambio pendiente','¿Descartar la edición sin aplicar?',parent=self): self.tree.selection_set(str(self.current)); return
        self.current=i; self.entry.set(self.blocktext(i)); self.remember.set(False)
    def apply(self):
        if self.current is None: return True
        i=self.current; old=self.blocktext(i); new=' '.join(tokens(self.entry.get()))
        if old==new: return True
        if not new:
            messagebox.showwarning('Subtítulos','El bloque no puede quedar vacío. Corrige su texto.',parent=self); return False
        proposed=dict(self.rules); added=learn(old,new,proposed) if self.remember.get() else {}
        if added:
            details='\n'.join(f'{a} → {b}' for a,b in added.items())
            if messagebox.askyesno('Aprender corrección','¿Guardar estas reglas para todos los videos?\n\n'+details,parent=self):
                try: save_rules(self.rule_path,proposed); self.rules.update(added)
                except OSError as e: messagebox.showerror('Memoria',str(e),parent=self); return False
            else: added={}
        self.blocks[i]=retime(self.blocks[i],tokens(new)); count=0
        if added and self.all_current.get():
            for n,g in enumerate(self.blocks):
                if n!=i: self.blocks[n],c=apply_rules(g,added); count+=c
        self.refresh(i); self.remember.set(False); self.info.set(f'Bloque corregido. {len(added)} regla(s) aprendida(s); {count} coincidencia(s) adicionales.'); return True
    def approve(self):
        if not self.apply(): return
        self.finish([word for block in self.blocks for word in block])
    def play(self):
        try:
            import os, subprocess, sys
            if os.name=='nt': os.startfile(str(self.media))
            else: subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',str(self.media)])
        except OSError as e: messagebox.showerror('Video',str(e),parent=self)
    def cancel(self):
        if messagebox.askyesno('Cancelar','¿Cancelar el lote sin exportar este video?',parent=self): self.finish(None)
    def finish(self,value):
        if self.finished: return
        self.finished=True; self.callback(value); self.destroy()
