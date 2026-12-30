"""AI Music Video Creator 2.2 — local Windows desktop operator."""
import os, queue, subprocess, threading, traceback, time, copy
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from creator import Project, DEFAULTS, Comfy, FPS, ff, run, REF_KEYS, DEFAULT_PROFILE
from h3_graph import MODELS, MODEL_INPUTS, VIDEO_KEYS, IMAGE_KEYS, video_graph, image_graph

MODEL_LABELS={"video":"Video diffusion","image":"Image diffusion","clip":"Text encoder","vv":"Video VAE","av":"Audio VAE","iv":"Image VAE","turbo":"Video LoRA","enhancer":"Image Enhancer LoRA","style":"Image style LoRA","up":"Latent-upscaler"}
REF_LABELS={"character":"Character 1","character2":"Character 2","location":"Location","prop":"Prop"}
class App:
    def __init__(self,root):
        self.root=root; root.title("AI Music Video Creator v2.2"); root.geometry("1450x900"); root.minsize(1000,690)
        self.project=None; self.busy=False; self.events=queue.Queue(); self.buttons=[]; self.selected=None
        self.stop_event=threading.Event(); self.running_since=None; self.active_shot=None; self.failed_batch_shot=None; self.refreshing=False; self.editor_id=None
        style=ttk.Style(); style.theme_use("clam"); style.configure("TButton",padding=5)
        style.configure("Treeview",rowheight=27); style.configure("Title.TLabel",font=("Segoe UI",18,"bold"))
        header=ttk.Frame(root,padding=(16,9)); header.pack(fill="x")
        ttk.Label(header,text="AI Music Video Creator",style="Title.TLabel").pack(side="left")
        ttk.Label(header,text="v2.2  •  Local ComfyUI").pack(side="left",padx=12)
        self.btn(header,"New project",self.new).pack(side="right",padx=4)
        self.btn(header,"Open project",self.open).pack(side="right",padx=4)
        self.stop_button=ttk.Button(header,text="Stop after current shot",command=self.stop_after,state="disabled"); self.stop_button.pack(side="right",padx=4)
        self.project_label=ttk.Label(root,text="Create or open a project to get started.",padding=(16,0)); self.project_label.pack(fill="x")
        self.nb=ttk.Notebook(root); self.nb.pack(fill="both",expand=True,padx=16,pady=8)
        self.config=ttk.Frame(self.nb,padding=10); self.story=ttk.Frame(self.nb,padding=10); self.output=ttk.Frame(self.nb,padding=10)
        self.model_tab=ttk.Frame(self.nb,padding=12); self.library=ttk.Frame(self.nb,padding=12)
        for frame,label in [(self.config,"1  Project"),(self.story,"2  Storyboard & shots"),(self.output,"3  Assembly"),(self.model_tab,"4  Models"),(self.library,"5  Character library")]:
            self.nb.add(frame,text=label)
        self.vars={}; self.widgets={}; self.build_config(); self.build_models(); self.build_library(); self.build_story(); self.build_output()
        logbox=ttk.LabelFrame(root,text="Activity",padding=6); logbox.pack(fill="x",padx=16,pady=(0,8))
        status=ttk.Frame(logbox); status.pack(fill="x")
        self.task_status=ttk.Label(status,text="Ready"); self.task_status.pack(side="left")
        self.timer=ttk.Label(status,text=""); self.timer.pack(side="right")
        self.log_text=tk.Text(logbox,height=6,wrap="word",state="disabled",font=("Consolas",10)); self.log_text.pack(fill="x")
        root.after(150,self.poll); root.protocol("WM_DELETE_WINDOW",self.close)

    def btn(self,parent,text,command):
        b=ttk.Button(parent,text=text,command=command); self.buttons.append(b); return b
    def stop_after(self):
        self.stop_event.set(); self.log("Stop requested: finish the current shot; a standalone task continues.")
    def log(self,msg): self.events.put(("log",str(msg)))
    def poll(self):
        try:
            while True:
                k,v=self.events.get_nowait()
                if k=="log":
                    self.log_text.configure(state="normal"); self.log_text.insert("end",v+"\n"); self.log_text.see("end"); self.log_text.configure(state="disabled")
                elif k=="batch_queued":
                    self.failed_batch_shot=None
                    for idx in v:
                        self.batch_row(idx,"Queued")
                elif k=="batch_active":
                    idx,started=v
                    self.active_shot=(idx,started)
                    self.batch_row(idx,"Rendering","0.0 s")
                    self.table.see(str(idx))
                elif k=="shot":
                    # All Tk operations run in the main thread.
                    idx,status,timing,take=v
                    self.batch_row(idx,status,timing,take)
                    self.active_shot=None
                elif k=="batch_failed":
                    idx=v
                    self.failed_batch_shot=idx
                    self.batch_row(idx,"Render failed")
                    self.active_shot=None
                elif k=="progress": self.task_status.configure(text=v)
                elif k=="models":
                    for key,(choices,exact) in v.items():
                        self.model_boxes[key].configure(values=choices)
                        if exact: self.model_vars[key].set(exact)
                elif k=="llm_codes": self.widgets["llm_model"].configure(values=v)
                elif k=="done":
                    self.busy=False; self.running_since=None; self.active_shot=None; self.timer.configure(text="")
                    self.stop_button.configure(state="disabled")
                    for b in self.buttons:
                        if b.winfo_exists(): b.configure(state="normal")
                    self.task_status.configure(text=v)
                    self.load_settings(); self.refresh()
                    if self.failed_batch_shot is not None:
                        self.batch_row(self.failed_batch_shot,"Render failed")
                        self.failed_batch_shot=None
                elif k=="error":
                    self.log(v)
                    messagebox.showerror("Task not completed",v[-3500:],parent=self.root)
        except queue.Empty: pass
        if self.running_since is not None:
            seconds=int(time.monotonic()-self.running_since); self.timer.configure(text=f"Task time {seconds//60:02d}:{seconds%60:02d}")
            if self.active_shot is not None:
                idx,started=self.active_shot
                self.batch_row(idx,"Rendering",f"{time.monotonic()-started:.1f} s")
        self.root.after(150,self.poll)
    def close(self):
        if self.busy and not messagebox.askyesno("Task active","ComfyUI may continue rendering after the app closes. Close anyway?"): return
        self.root.destroy()
    def need(self):
        if self.busy: raise ValueError("A task is already running.")
        if not self.project: raise ValueError("Create or open a project first.")
        return self.project
    def safe(self,fn):
        try: return fn()
        except ValueError as e: self.log(str(e)); messagebox.showwarning("Not completed",str(e),parent=self.root)
        except Exception as e: self.log(str(e)); messagebox.showerror("Not completed",str(e),parent=self.root)
    def task(self,fn,save=True,title="Task running"):
        p=self.need()
        if save: self.save_settings()
        self.busy=True; self.stop_event.clear(); self.running_since=time.monotonic(); self.task_status.configure(text=title)
        self.stop_button.configure(state="normal")
        for b in self.buttons:
            if b.winfo_exists(): b.configure(state="disabled")
        def worker():
            status="Ready"
            try: fn(p,self.log)
            except ValueError as e:
                status="Task not completed"; self.events.put(("error",str(e)))
            except Exception as e:
                status="Task failed"; self.log(traceback.format_exc()); self.events.put(("error",str(e)))
            finally:
                elapsed=time.monotonic()-self.running_since
                self.events.put(("done",f"{status} • {elapsed:.1f} sec."))
        threading.Thread(target=worker,daemon=True).start()
    def run_task(self,fn,title="Task running"): self.safe(lambda:self.task(fn,title=title))
    def load_project(self,p):
        self.project=p; self.selected=None; self.editor_id=None
        if p.backup: self.log(f"Project upgraded: backup {p.backup.name}; existing takes preserved.")
        self.load_settings(); self.profile_blank(); self.refresh(); self.nb.select(self.config)
    def new(self):
        def f():
            if self.busy: return
            folder=filedialog.askdirectory(title="Choose an empty project folder (or create one)")
            if folder: self.load_project(Project.new(folder))
        self.safe(f)
    def open(self):
        def f():
            if self.busy: return
            path=filedialog.askopenfilename(title="Open AMVC project",filetypes=[("AMVC / JSON","*.json")])
            if path: self.load_project(Project(path))
        self.safe(f)
    def browse(self,key,folder=False):
        if folder: p=filedialog.askdirectory()
        else:
            types=[("Audio","*.wav *.mp3 *.flac *.m4a *.ogg *.aac")] if key in ("audio","vocal") else [("Images","*.png *.jpg *.jpeg *.webp")]
            p=filedialog.askopenfilename(filetypes=types+[("All files","*.*")])
        if p: self.vars[key].set(p)
    def field(self,parent,row,key,label,choices=None,browse=False,folder=False):
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky="w",padx=(0,8),pady=3)
        v=tk.StringVar(value=str(DEFAULTS[key])); self.vars[key]=v
        entry=ttk.Combobox(parent,textvariable=v,values=choices or [],state="normal" if key=="llm_model" else "readonly") if choices is not None else ttk.Entry(parent,textvariable=v)
        self.widgets[key]=entry; entry.grid(row=row,column=1,sticky="ew",pady=3)
        if browse: self.btn(parent,"…",lambda:self.browse(key,folder)).grid(row=row,column=2,padx=(4,0))
    def build_config(self):
        frame=ttk.Frame(self.config); frame.pack(fill="both",expand=True)
        a=ttk.LabelFrame(frame,text="Project and local services",padding=10); b=ttk.LabelFrame(frame,text="Default references and resolution",padding=10)
        a.pack(side="left",fill="both",expand=True,padx=(0,6)); b.pack(side="left",fill="both",expand=True,padx=(6,0))
        for x in (a,b): x.columnconfigure(1,weight=1)
        fields=[("audio","Master audio",None,True,False),("vocal","Optional vocal track",None,True,False),("comfy_root","ComfyUI folder",None,True,True),
                ("comfy_url","ComfyUI API",None,False,False),("llm_provider","Storyboard LLM",["ollama","lmstudio"],False,False),
                ("ollama_url","LLM base URL",None,False,False),("llm_model","Local model name",[],False,False),
                ("whisper_model","Whisper",["large-v3","medium","small","base"],False,False),("language","Language",["auto","nl","en","de","fr","es"],False,False),
                ("whisper_device","Whisper device",["cpu","cuda"],False,False),("target_seconds","Target shot duration (s)",None,False,False)]
        for i,(k,l,ch,br,fo) in enumerate(fields): self.field(a,i,k,l,ch,br,fo)
        self.btn(a,"Fetch LLM models",lambda:self.run_task(self.llm_discover)).grid(row=11,column=0,columnspan=3,sticky="ew",pady=3)
        self.unload=tk.BooleanVar(value=True); ttk.Checkbutton(a,text="Unload Ollama model after storyboard",variable=self.unload).grid(row=12,column=0,columnspan=3,sticky="w")
        self.btn(a,"Check FFmpeg / ComfyUI",lambda:self.run_task(self.check)).grid(row=13,column=0,columnspan=3,sticky="ew",pady=5)
        self.btn(a,"Save",lambda:self.safe(self.save_settings)).grid(row=14,column=0,columnspan=3,sticky="ew")
        for i,k in enumerate(REF_KEYS): self.field(b,i,k,REF_LABELS[k],browse=True)
        self.field(b,4,"width","Width",["768","1280"]); self.field(b,5,"height","Height",["448","704"])
        self.field(b,6,"attention","Sage attention",None); self.field(b,7,"dynamic_refs","Dynamic inputs",["dotted","nested"])
        self.auto=tk.BooleanVar(value=False); ttk.Checkbutton(b,text="Auto start frame per scene (extra GPU time)",variable=self.auto).grid(row=8,column=0,columnspan=3,sticky="w")
        self.texts={}
        for i,(k,l) in enumerate([("character_prompt","Character description"),("location_prompt","Location description"),("brief","Creative brief")]):
            row=9+i*2; ttk.Label(b,text=l).grid(row=row,column=0,columnspan=3,sticky="w",pady=(4,0))
            t=tk.Text(b,height=2 if k!="brief" else 4,wrap="word",font=("Segoe UI",10)); t.grid(row=row+1,column=0,columnspan=3,sticky="ew"); self.texts[k]=t
        row=15; buttons=ttk.Frame(b); buttons.grid(row=row,column=0,columnspan=3,sticky="ew",pady=4)
        self.btn(buttons,"Generate character",lambda:self.run_task(lambda p,l:p.sheet("character",l))).pack(side="left",expand=True,fill="x",padx=3)
        self.btn(buttons,"Generate location",lambda:self.run_task(lambda p,l:p.sheet("location",l))).pack(side="left",expand=True,fill="x",padx=3)
    def build_models(self):
        f=self.model_tab
        ttk.Label(f,text="ComfyUI models",style="Title.TLabel").pack(anchor="w")
        ttk.Label(f,text="Fetch the exact model names from your running ComfyUI. Unique filenames in subfolders are resolved automatically.\nChoose only H3-compatible variants; a listed model is not necessarily compatible.",wraplength=1050).pack(anchor="w",pady=(3,10))
        rows=ttk.Frame(f); rows.pack(fill="x"); rows.columnconfigure(1,weight=1)
        self.model_vars={}; self.model_boxes={}
        for row,k in enumerate(MODEL_INPUTS):
            ttk.Label(rows,text=MODEL_LABELS[k]).grid(row=row,column=0,sticky="w",padx=(0,10),pady=4)
            self.model_vars[k]=tk.StringVar(value=MODELS[k])
            box=ttk.Combobox(rows,textvariable=self.model_vars[k],values=[MODELS[k]],width=90); box.grid(row=row,column=1,sticky="ew")
            self.model_boxes[k]=box
        bar=ttk.Frame(f); bar.pack(fill="x",pady=10)
        self.btn(bar,"Fetch ComfyUI models",lambda:self.run_task(self.model_discover)).pack(side="left")
        self.btn(bar,"Save model selections",lambda:self.safe(self.save_settings)).pack(side="left",padx=5)
        self.btn(bar,"Default model names",lambda:[v.set(MODELS[k]) for k,v in self.model_vars.items()]).pack(side="left",padx=5)
    def build_library(self):
        f=self.library
        ttk.Label(f,text="Character library • reference sets",style="Title.TLabel").pack(anchor="w")
        ttk.Label(f,text="Create reference sets, for example Young and Adult. Each scene can use its own set. Project default uses the references on tab 1.",wraplength=1050).pack(anchor="w",pady=(3,8))
        wrap=ttk.Frame(f); wrap.pack(fill="both",expand=True)
        left=ttk.Frame(wrap); left.pack(side="left",fill="both",padx=(0,12)); right=ttk.LabelFrame(wrap,text="Reference set",padding=10); right.pack(side="left",fill="both",expand=True)
        self.profile_list=tk.Listbox(left,width=30,height=12,exportselection=False); self.profile_list.pack(fill="both",expand=True); self.profile_list.bind("<<ListboxSelect>>",self.profile_select)
        self.btn(left,"New set",self.profile_blank).pack(fill="x",pady=3)
        self.btn(left,"Copy project defaults",self.profile_defaults).pack(fill="x",pady=3)
        self.profile_name=tk.StringVar(); ttk.Label(right,text="Name").grid(row=0,column=0,sticky="w"); ttk.Entry(right,textvariable=self.profile_name).grid(row=0,column=1,sticky="ew")
        self.profile_fields={}
        for i,k in enumerate(REF_KEYS,1):
            v=tk.StringVar(); self.profile_fields[k]=v
            ttk.Label(right,text=REF_LABELS[k]).grid(row=i,column=0,sticky="w",pady=4); ttk.Entry(right,textvariable=v).grid(row=i,column=1,sticky="ew")
            self.btn(right,"…",lambda k=k:self.profile_browse(k)).grid(row=i,column=2,padx=4)
        ttk.Label(right,text="Description (for LLM)").grid(row=5,column=0,sticky="nw",pady=6)
        self.profile_desc=tk.Text(right,height=5,wrap="word"); self.profile_desc.grid(row=5,column=1,columnspan=2,sticky="ew",pady=6)
        right.columnconfigure(1,weight=1)
        self.btn(right,"Save reference set",lambda:self.safe(self.profile_save)).grid(row=6,column=1,sticky="w",pady=6)
    def build_story(self):
        bar=ttk.Frame(self.story); bar.pack(fill="x")
        for label,fn in [("1. Whisper lyrics",lambda:self.run_task(lambda p,l:p.transcribe(l),"Whisper")),("Import lyrics JSON",self.import_words),("2. Create timeline",self.plan),("3. LLM storyboard",lambda:self.run_task(lambda p,l:p.llm_plan(l),"Storyboard"))]:
            self.btn(bar,label,fn).pack(side="left",padx=2)
        tools=ttk.Frame(self.story); tools.pack(fill="x",pady=(5,0))
        for label,fn in [("Check all",lambda:self.tick("all")),("Clear checks",lambda:self.tick("none")),("Check missing",lambda:self.tick("missing")),("Check review / rejected",lambda:self.tick("review"))]:
            self.btn(tools,label,fn).pack(side="left",padx=2)
        self.new_seed=tk.BooleanVar(value=True); ttk.Checkbutton(tools,text="New seed on retry",variable=self.new_seed).pack(side="right")
        actions=ttk.Frame(self.story); actions.pack(fill="x",pady=(3,0))
        for label,fn in [("Render checked (Stage 5)",self.batch_checked),("Render missing (Stage 5)",self.batch_missing),("Approve checked",self.approve_checked)]:
            self.btn(actions,label,fn).pack(side="left",padx=2)
        bulk=ttk.Frame(self.story); bulk.pack(fill="x",pady=4)
        self.checked_label=ttk.Label(bulk,text="0 checked"); self.checked_label.pack(side="left",padx=(0,12))
        ttk.Label(bulk,text="Assign set to checked:").pack(side="left")
        self.bulk_profile=tk.StringVar(value=DEFAULT_PROFILE)
        self.bulk_box=ttk.Combobox(bulk,textvariable=self.bulk_profile,values=[DEFAULT_PROFILE],state="readonly",width=22); self.bulk_box.pack(side="left",padx=4)
        self.btn(bulk,"Assign",self.apply_profile).pack(side="left")
        self.bulk_singer=tk.StringVar(value="Picture 1")
        ttk.Combobox(bulk,textvariable=self.bulk_singer,values=["Picture 1","Picture 2"],state="readonly",width=11).pack(side="left",padx=(12,3))
        self.btn(bulk,"Assign singer",self.apply_singer).pack(side="left")
        tableframe=ttk.Frame(self.story); tableframe.pack(fill="both",expand=True)
        self.table=ttk.Treeview(tableframe,columns=("check","id","time","frames","mode","profile","lyrics","take","elapsed","status"),show="headings",selectmode="browse",height=9)
        for k,t,w in [("check","☑",46),("id","#",40),("time","Timeline",138),("frames","Frames",65),("mode","Type",70),("profile","Reference set",132),("lyrics","Lyrics",220),("take","Current take",145),("elapsed","Render",80),("status","Status",125)]:
            self.table.heading(k,text=t); self.table.column(k,width=w,stretch=(k=="lyrics"),anchor="center" if k in ("check","id","frames") else "w")
        scroll=ttk.Scrollbar(tableframe,orient="vertical",command=self.table.yview); self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y"); self.table.pack(side="left",fill="both",expand=True)
        self.table.bind("<<TreeviewSelect>>",self.select); self.table.bind("<Button-1>",self.on_click,add="+"); self.table.bind("<space>",self.on_space)
        ed=ttk.LabelFrame(self.story,text="Selected scene",padding=8); ed.pack(fill="x",pady=4)
        row=ttk.Frame(ed); row.pack(fill="x")
        self.scene_mode=tk.StringVar(value="sing"); ttk.Label(row,text="Type").pack(side="left")
        ttk.Combobox(row,textvariable=self.scene_mode,values=["sing","broll"],state="readonly",width=7).pack(side="left",padx=4)
        self.seed=tk.StringVar(value="4211"); ttk.Label(row,text="Seed").pack(side="left"); ttk.Entry(row,textvariable=self.seed,width=9).pack(side="left",padx=4)
        self.scene_profile=tk.StringVar(value=DEFAULT_PROFILE); ttk.Label(row,text="Set").pack(side="left")
        self.profile_box=ttk.Combobox(row,textvariable=self.scene_profile,values=[DEFAULT_PROFILE],state="readonly",width=20); self.profile_box.pack(side="left",padx=4)
        self.singer=tk.StringVar(value="Picture 1"); ttk.Label(row,text="Singer").pack(side="left")
        ttk.Combobox(row,textvariable=self.singer,values=["Picture 1","Picture 2"],state="readonly",width=11).pack(side="left",padx=4)
        self.start=tk.StringVar(); ttk.Label(row,text="Start frame").pack(side="left")
        ttk.Entry(row,textvariable=self.start).pack(side="left",fill="x",expand=True,padx=4); self.btn(row,"…",self.browse_start).pack(side="left")
        ttk.Label(ed,text="Creative prompt (lip-sync or silence direction is appended automatically):").pack(anchor="w",pady=(4,0))
        self.prompt=tk.Text(ed,height=4,wrap="word",font=("Segoe UI",10)); self.prompt.pack(fill="x")
        row=ttk.Frame(ed); row.pack(fill="x",pady=(4,0))
        for label,fn in [("Save scene",lambda:self.safe(self.save_scene)),("Generate start frame",self.gen_start),("Render selected (Stage 5)",self.render_one),
                         ("View Stage 5",lambda:self.preview("take")),("View Stage 6",lambda:self.preview("enhanced")),("Take history",self.history)]:
            self.btn(row,label,fn).pack(side="left",padx=2)
        row=ttk.Frame(ed); row.pack(fill="x",pady=(3,0))
        for label,fn in [("Approve selected",lambda:self.approve(True)),("Reject selected",lambda:self.approve(False)),("Stage 6 HQ (selected)",self.enhance),("Use Stage 5 instead of HQ",self.drop_hq)]:
            self.btn(row,label,fn).pack(side="left",padx=2)
        row=ttk.Frame(ed); row.pack(fill="x",pady=(3,0))
        for label,fn in [("Export shot (API/UI)",self.prepare),("Import manual take",self.import_take),("HQ batch (checked)",lambda:self.batch_hq(True)),("HQ batch (all eligible)",lambda:self.batch_hq(False))]:
            self.btn(row,label,fn).pack(side="left",padx=2)
    def build_output(self):
        ttk.Label(self.output,text="Final music video",style="Title.TLabel").pack(anchor="w",pady=(4,8))
        ttk.Label(self.output,text="All takes used must be approved. Assembly trims padding and uses one continuous master track.\nFinal output is 1920 × 1080 at 24 fps. Stage 6 is optional.").pack(anchor="w")
        self.karaoke=tk.BooleanVar(value=False); self.hq=tk.BooleanVar(value=True)
        ttk.Checkbutton(self.output,text="Burn in karaoke subtitles (Whisper word timestamps)",variable=self.karaoke).pack(anchor="w",pady=8)
        ttk.Checkbutton(self.output,text="Prefer Stage 6 takes where available (approval required)",variable=self.hq).pack(anchor="w")
        self.btn(self.output,"Build final MP4",self.montage).pack(anchor="w",pady=10)
        self.btn(self.output,"Open project folder",lambda:self.safe(lambda:self.open_path(self.need().folder))).pack(anchor="w")
        self.btn(self.output,"Generate ASS subtitles",lambda:self.run_task(lambda p,l:l("ASS: "+str(p.subtitles())))).pack(anchor="w",pady=8)
    def load_settings(self):
        if not self.project: return
        for k,v in self.vars.items(): v.set(str(self.project.cfg.get(k,DEFAULTS[k])))
        for k,t in self.texts.items(): t.delete("1.0","end"); t.insert("1.0",self.project.cfg.get(k,DEFAULTS[k]))
        self.auto.set(self.project.cfg["auto_start"]); self.unload.set(self.project.cfg.get("unload_ollama",True))
        for k,v in self.model_vars.items(): v.set(self.project.cfg["models"].get(k,MODELS[k]))
        self.project_label.configure(text=str(self.project.path)); self.refresh_profiles()
    def save_settings(self):
        p=self.need(); cfg=dict(p.cfg)
        cfg.update({k:v.get().strip() for k,v in self.vars.items()})
        cfg.update({k:t.get("1.0","end-1c").strip() for k,t in self.texts.items()}); cfg["auto_start"]=self.auto.get(); cfg["unload_ollama"]=self.unload.get()
        cfg["models"]={k:v.get().strip() or MODELS[k] for k,v in self.model_vars.items()}
        for k in ("audio","vocal",*REF_KEYS):
            if cfg[k]:
                path=Path(cfg[k]).expanduser().resolve()
                if not path.is_file(): raise ValueError(f"{k}: file not found: {path}")
                cfg[k]=str(path)
        cfg["width"]=int(cfg["width"]); cfg["height"]=int(cfg["height"]); cfg["target_seconds"]=float(cfg["target_seconds"])
        if (cfg["width"],cfg["height"]) not in [(768,448),(1280,704)]: raise ValueError("Choose 768×448 or 1280×704.")
        if not 1<=cfg["target_seconds"]<=7.25: raise ValueError("Target duration must be between 1 and 7.25 seconds.")
        if p.data["scenes"] and cfg["audio"]!=p.cfg["audio"]: raise ValueError("Create a new project for a different master track.")
        if p.data["scenes"] and cfg["vocal"]!=p.cfg["vocal"] and any(s["take"] for s in p.data["scenes"]): raise ValueError("Do not change the vocal track after takes have been generated; start a new project.")
        p.data["settings"]=cfg; p.save()
    def check(self,p,log):
        log(run([ff("ffmpeg"),"-version"]).splitlines()[0]); log(run([ff("ffprobe"),"-version"]).splitlines()[0])
        api=Comfy(p.cfg,log)
        args=dict(prompt="Test",seed=1,frames=22,width=1280,height=704,audio="test.wav",
                  references=["ref.png"],first_frame=None,prefix="test")
        graph,_=video_graph(**args)
        core={n["class_type"] for n in graph.values()}
        missing=core-set(api.schema)
        if missing: raise ValueError("Missing Stage 5 nodes: "+", ".join(sorted(missing)))
        api.resolve_models(p.cfg["models"],VIDEO_KEYS)
        log(f"ComfyUI reachable: {len(api.schema)} node types; Stage 5 nodes and model names available.")
        for title,g,keys in [("Reference image generation",image_graph("Test",1,"test")[0],IMAGE_KEYS),
                             ("Stage 6 HQ",video_graph(**args,take="take.mp4")[0],(*VIDEO_KEYS,"up"))]:
            missing={n["class_type"] for n in g.values()}-set(api.schema)
            if missing:
                log(f"Optional {title}: missing nodes: "+", ".join(sorted(missing)))
            else:
                try: api.resolve_models(p.cfg["models"],keys); log(f"Optional {title}: nodes and model names available.")
                except ValueError as e: log(f"Optional {title}: {e}")
    def model_discover(self,p,log):
        api=Comfy(p.cfg,log); result={}
        for k in MODEL_INPUTS:
            choices=api.choices(k) or []
            try: exact=api.resolve_models(p.cfg["models"],(k,))[k]
            except ValueError as e: exact=None; log(str(e))
            if exact: p.cfg["models"][k]=exact
            result[k]=(choices,exact)
        p.save(); self.events.put(("models",result)); log("Model lists updated. Select a compatible alternative if needed and save.")
    def llm_discover(self,p,log):
        choices=p.llm_models()
        if not p.cfg.get("llm_model") and choices: log("Select the desired LLM from the list.")
        self.events.put(("llm_codes",choices)); log(f"{len(choices)} local models found.")
    def profile_browse(self,key):
        path=filedialog.askopenfilename(filetypes=[("Images","*.png *.jpg *.jpeg *.webp")])
        if path: self.profile_fields[key].set(path)
    def profile_blank(self):
        self.profile_name.set(""); [v.set("") for v in self.profile_fields.values()]; self.profile_desc.delete("1.0","end")
    def profile_defaults(self):
        def f():
            p=self.need(); self.profile_blank()
            for k,v in self.profile_fields.items(): v.set(self.vars[k].get())
        self.safe(f)
    def profile_select(self,event=None):
        if not self.project or not self.profile_list.curselection(): return
        name=self.profile_list.get(self.profile_list.curselection()[0])
        data=self.project.data["profiles"][name]; self.profile_name.set(name)
        for k,v in self.profile_fields.items(): v.set(data.get(k,""))
        self.profile_desc.delete("1.0","end"); self.profile_desc.insert("1.0",data.get("description",""))
    def profile_save(self):
        p=self.need(); name=self.profile_name.get().strip(); values={k:v.get().strip() for k,v in self.profile_fields.items()}
        if not values["character"]: raise ValueError("Character 1 is required.")
        for k,v in values.items():
            if v:
                path=Path(v).expanduser().resolve()
                if not path.is_file(): raise ValueError(f"{k}: file not found.")
                values[k]=str(path)
        values["description"]=self.profile_desc.get("1.0","end-1c").strip()
        if name in p.data["profiles"] and not messagebox.askyesno("Change set","This name already exists. New renders will use the updated references; existing take snapshots stay intact. Continue?"): return
        p.set_profile(name,values); self.refresh_profiles(); self.log(f"Reference set saved: {name}")
    def refresh_profiles(self):
        if not self.project: return
        names=sorted(self.project.data["profiles"]); choices=[DEFAULT_PROFILE]+names
        self.profile_list.delete(0,"end")
        for n in names: self.profile_list.insert("end",n)
        self.profile_box.configure(values=choices); self.bulk_box.configure(values=choices)
        if self.bulk_profile.get() not in choices: self.bulk_profile.set(DEFAULT_PROFILE)
    @staticmethod
    def row_status(s):
        if s.get("rejected"): return "Rejected"
        if not s.get("take"): return "Not rendered"
        return ("HQ approved" if s["enhanced"] else "Approved") if s["approved"] else ("HQ review" if s["enhanced"] else "Review")
    @staticmethod
    def row_elapsed(s):
        x=s.get("hq_seconds") if s.get("enhanced") else s.get("render_seconds")
        return f"{x:.1f} s" if isinstance(x,(float,int)) else "—"
    @staticmethod
    def row_take(s):
        path=s.get("enhanced") or s.get("take")
        return Path(path).name if path else "—"
    def batch_row(self,idx,status,timing=None,take=None):
        iid=str(idx)
        if self.table.exists(iid):
            values=list(self.table.item(iid,"values"))
            if take is not None: values[-3]=take
            if timing is not None: values[-2]=timing
            values[-1]=status
            self.table.item(iid,values=values)
    def refresh(self):
        # Rebuild in main thread; never rely on the asynchronous TreeviewSelect event.
        self.refreshing=True
        old=self.selected
        try:
            self.table.delete(*self.table.get_children())
            if not self.project: return
            checked=set(self.project.data.get("checked",[]))
            for s in self.project.data["scenes"]:
                self.table.insert("","end",iid=str(s["id"]),values=("☑" if s["id"] in checked else "☐",s["id"],f"{s['start']/FPS:7.2f}–{s['end']/FPS:7.2f}s",s["frames"],s["mode"],s.get("profile") or DEFAULT_PROFILE,s["lyrics"],self.row_take(s),self.row_elapsed(s),self.row_status(s)))
            self.checked_label.configure(text=f"{len(checked)} checked")
            if old and self.table.exists(str(old)): self.table.selection_set(str(old)); self.table.see(str(old)); self.selected=old
            elif self.project.data["scenes"]: self.selected=self.project.data["scenes"][0]["id"]; self.table.selection_set(str(self.selected))
            else: self.selected=None; self.editor_id=None
            if self.selected is not None: self.load_editor(self.selected)
        finally: self.refreshing=False
    def load_editor(self,idx):
        s=self.project.scene(idx); self.editor_id=idx; self.scene_mode.set(s["mode"]); self.seed.set(str(s["seed"])); self.start.set(s["start_image"]); self.scene_profile.set(s.get("profile") or DEFAULT_PROFILE); self.singer.set(f"Picture {s.get('singer',1)}")
        self.prompt.delete("1.0","end"); self.prompt.insert("1.0",s["prompt"])
    def select(self,event=None):
        if self.refreshing or self.busy or not self.project or not self.table.selection(): return
        idx=int(self.table.selection()[0])
        if idx==self.editor_id: return
        self.selected=idx; self.load_editor(idx)
    def current(self):
        p=self.need(); selection=self.table.selection()
        if not selection: raise ValueError("Select a scene.")
        idx=int(selection[0]); self.selected=idx
        if self.editor_id!=idx: self.load_editor(idx)
        return p.scene(idx)
    def checked_ids(self):
        p=self.need(); selected=set(p.data["checked"]); return [s["id"] for s in p.data["scenes"] if s["id"] in selected]
    def change_check(self,id):
        p=self.need(); checked=set(p.data["checked"])
        if id in checked: checked.remove(id)
        else: checked.add(id)
        p.data["checked"]=sorted(checked); p.save()
        row=list(self.table.item(str(id),"values")); row[0]="☑" if id in checked else "☐"; self.table.item(str(id),values=row); self.checked_label.configure(text=f"{len(checked)} checked")
    def on_click(self,event):
        if self.table.identify_column(event.x)=="#1":
            if self.busy: return "break"
            iid=self.table.identify_row(event.y)
            if iid:
                self.safe(lambda:self.change_check(int(iid)))
            return "break"
    def on_space(self,event):
        if not self.busy and self.table.selection(): self.safe(lambda:self.change_check(int(self.table.selection()[0])))
        return "break"
    def tick(self,mode):
        def f():
            p=self.need()
            if mode=="all": ids=[s["id"] for s in p.data["scenes"]]
            elif mode=="missing": ids=[s["id"] for s in p.data["scenes"] if not s["take"]]
            elif mode=="review": ids=[s["id"] for s in p.data["scenes"] if s["take"] and not s["approved"]]
            else: ids=[]
            p.data["checked"]=ids; p.save()
            for s in p.data["scenes"]:
                row=list(self.table.item(str(s["id"]),"values")); row[0]="☑" if s["id"] in ids else "☐"; self.table.item(str(s["id"]),values=row)
            self.checked_label.configure(text=f"{len(ids)} checked")
        self.safe(f)
    def apply_profile(self):
        def f():
            ids=self.checked_ids(); p=self.need()
            if not ids: raise ValueError("Check scenes first.")
            profile=self.bulk_profile.get(); profile="" if profile==DEFAULT_PROFILE else profile
            preserve=False
            if any(p.scene(i)["take"] and p.scene(i).get("profile","")!=profile for i in ids):
                answer=messagebox.askyesnocancel("Change references","Yes: keep existing takes and approvals, use new references for future renders.\nNo: archive existing takes and render again.\nCancel: make no changes.")
                if answer is None: return
                preserve=answer
            p.assign_profile(ids,profile,preserve_takes=preserve); self.refresh(); self.log(f"Reference set assigned to {len(ids)} scenes.")
        self.safe(f)
    def apply_singer(self):
        def f():
            ids=self.checked_ids(); p=self.need()
            if not ids: raise ValueError("Check scenes first.")
            singer=int(self.bulk_singer.get()[-1]); ids=[i for i in ids if p.scene(i)["mode"]=="sing"]
            if not ids: raise ValueError("No singing scenes checked.")
            if any(p.scene(i)["take"] and p.scene(i).get("singer")!=singer for i in ids) and not messagebox.askyesno("Change singer","Changed existing takes will be archived. Continue?"): return
            for i in ids: p.edit(i,{"singer":singer})
            self.refresh(); self.log(f"Singer assigned to {len(ids)} singing scenes.")
        self.safe(f)
    def browse_start(self):
        p=filedialog.askopenfilename(filetypes=[("Images","*.png *.jpg *.jpeg *.webp")])
        if p: self.start.set(p)
    def save_scene(self,refresh=True):
        s=self.current(); profile=self.scene_profile.get(); profile="" if profile==DEFAULT_PROFILE else profile
        updates={"mode":self.scene_mode.get(),"seed":int(self.seed.get()),"prompt":self.prompt.get("1.0","end-1c").strip(),"start_image":self.start.get().strip(),"profile":profile,"singer":int(self.singer.get()[-1])}
        if not updates["prompt"]: raise ValueError("Prompt required.")
        if not 0<=updates["seed"]<2**63: raise ValueError("Seed out of range.")
        if updates["start_image"] and not Path(updates["start_image"]).is_file(): raise ValueError("Start frame file does not exist.")
        changed=any(s.get(k)!=v for k,v in updates.items())
        if s["take"] and changed and not messagebox.askyesno("Change scene","The current take will be archived; the edited scene needs a new render. Continue?"): return False
        self.project.edit(s["id"],updates)
        if refresh: self.refresh()
        return True
    def import_words(self):
        def f():
            p=self.need(); self.save_settings(); path=filedialog.askopenfilename(filetypes=[("JSON","*.json")])
            if path: p.import_words(path); self.log("Lyrics imported. The timeline is unchanged; rebuild it only before rendering if needed.")
        self.safe(f)
    def plan(self):
        def f():
            p=self.need()
            if p.data["scenes"]:
                if not messagebox.askyesno("Replace timeline","This replaces all scene data. Existing video files are retained. Continue?"): return
                p.save(); backup=p.path.with_name(p.path.stem+".before_new_timeline_"+time.strftime("%Y%m%d_%H%M%S")+".json")
                if not backup.exists(): backup.write_bytes(p.path.read_bytes())
            self.selected=None; self.task(lambda p,l:(p.plan(replace=True),l(f"{len(p.data['scenes'])} scenes planned.")),title="Timeline")
        self.safe(f)
    def render_one(self):
        def f():
            s=self.current(); idx=s["id"]; old_take=bool(s["take"]); old_seed=int(s["seed"])
            if not self.save_scene(refresh=False): return
            if s["take"] and not messagebox.askyesno("New take",f"Scene {idx}: keep existing take in history and render again?",parent=self.root): return
            retry=self.new_seed.get() and int(s["seed"])==old_seed
            # Explicit confirmation and request log are separate; no implicit selection changes.
            self.log(f"Render requested: scene {idx}"+(" (new take)" if old_take else ""))
            self.task(lambda p,l:p.render(idx,l,new_seed=retry),title=f"Stage 5 • scene {idx}")
        self.safe(f)
    def gen_start(self):
        def f():
            s=self.current(); idx=s["id"]
            if not self.save_scene(refresh=False): return
            if s["take"]: raise ValueError("An existing take is active. Edit the scene first.")
            self.task(lambda p,l:p.start_frame(p.scene(idx),Comfy(p.cfg,l),l),title=f"Start frame • {idx}")
        self.safe(f)
    def _batch(self,ids,kind):
        if not ids: raise ValueError("No eligible scenes. Check the desired scenes on the left.")
        p=self.need()
        wanted=set(ids)
        # Freeze the selection in timeline order, without depending on the highlighted row.
        ids=tuple(s["id"] for s in p.data["scenes"] if s["id"] in wanted)
        if not ids: raise ValueError("No valid scenes checked.")
        listing=", ".join(map(str,ids))
        self.log(f"Batch requested ({kind}): {len(ids)} scenes [{listing}]")
        if kind=="render":
            reuse=sum(bool(p.scene(i)["take"]) for i in ids)
            question=f"Render {len(ids)} scenes sequentially?\nScenes: {listing}\n{reuse} existing take(s) will be archived on success. All new takes need review. Saved scene settings will be used."
        else: question=f"Enhance {len(ids)} approved 1280x704 takes sequentially?\nScenes: {listing}\nHQ takes require review."
        if not messagebox.askyesno("Confirm batch",question,parent=self.root):
            self.log("Batch cancelled by user."); return
        retry=bool(self.new_seed.get())
        self.log("Batch confirmed; checking settings and starting render queue.")
        def jobs(p,l):
            # Also keep a persistent diagnostic log in the project directory.
            logpath=p.folder/"batch_render.log"
            def report(msg):
                l(msg)
                try:
                    with logpath.open("a",encoding="utf-8") as f:
                        f.write(time.strftime("%Y-%m-%d %H:%M:%S")+" "+str(msg)+"\n")
                except OSError:
                    pass
            done=0
            active=None
            self.events.put(("batch_queued",ids))
            report(f"Batch started ({kind}); scenes: {listing}; new seed on retry: {retry}")
            try:
                report(f"Connecting to ComfyUI: {p.cfg['comfy_url']} (fetching node information)")
                api=Comfy(p.cfg,report)
                report("ComfyUI reachable; starting processing.")
                for n,i in enumerate(ids,1):
                    if self.stop_event.is_set():
                        report(f"Batch safely stopped; {done}/{len(ids)} completed."); break
                    active=i
                    self.events.put(("progress",f"{kind} {n}/{len(ids)} • scene {i}"))
                    self.events.put(("batch_active",(i,time.monotonic())))
                    key="take" if kind=="render" else "enhanced"
                    old=p.scene(i).get(key)
                    report(f"[{n}/{len(ids)}] Scene {i} started; previous take: {Path(old).name if old else 'none'}")
                    if kind=="render": p.render(i,report,api=api,new_seed=retry)
                    else: p.enhance(i,report,api=api)
                    scene=p.scene(i)
                    new=scene.get(key)
                    if not new or new==old or not Path(new).is_file():
                        raise RuntimeError(f"Scene {i}: no new video file saved.")
                    done+=1
                    self.events.put(("shot",(i,self.row_status(scene),self.row_elapsed(scene),self.row_take(scene))))
                    report(f"[{done}/{len(ids)}] Scene {i} completed: {Path(new).name}")
                    active=None
                report(f"Batch finished: {done}/{len(ids)} new takes. Review the corresponding scenes.")
            except Exception as e:
                if active is not None: self.events.put(("batch_failed",active))
                report(f"Batch failed after {done}/{len(ids)} takes; {'scene '+str(active) if active is not None else 'connection/preparation'}: {e}")
                raise
        self.task(jobs,title=f"Batch {kind} • {len(ids)} shots")
    def batch_checked(self): self.safe(lambda:self._batch(self.checked_ids(),"render"))
    def batch_missing(self): self.safe(lambda:self._batch([s["id"] for s in self.need().data["scenes"] if not s["take"]],"render"))
    def batch_hq(self,checked):
        def f():
            candidates=set(self.checked_ids()) if checked else None
            ids=[s["id"] for s in self.need().data["scenes"] if (candidates is None or s["id"] in candidates) and s["stage5_approved"] and s["take"] and s.get("render") and (s["render"]["width"],s["render"]["height"])==(1280,704) and (checked or not s["enhanced"])]
            self._batch(ids,"HQ")
        self.safe(f)
    def prepare(self):
        def f():
            s=self.current(); i=s["id"]
            if not self.save_scene(refresh=False): return
            self.task(lambda p,l:p.render(i,l,prepare_only=True),title=f"Export • scene {i}")
        self.safe(f)
    def import_take(self):
        def f():
            s=self.current(); path=filedialog.askopenfilename(filetypes=[("MP4","*.mp4")])
            if path: self.project.import_take(s["id"],path); self.refresh()
        self.safe(f)
    def open_path(self,path):
        if os.name=="nt": os.startfile(str(path))
        else: subprocess.Popen(["xdg-open",str(path)])
    def preview(self,key):
        def f():
            s=self.current(); path=s.get(key)
            if not path or not Path(path).is_file(): raise ValueError(f"No {'Stage 5' if key=='take' else 'Stage 6'} video available.")
            self.open_path(path)
        self.safe(f)
    def approve(self,approved):
        def f():
            idx=self.current()["id"]; self.project.approve(idx,approved)
            self.log(f"Scene {idx}: {'approved' if approved else 'rejected'} and saved."); self.refresh()
        self.safe(f)
    def approve_checked(self):
        def f():
            ids=self.checked_ids(); p=self.need()
            if not ids: raise ValueError("Check scenes first.")
            if any(not (p.scene(i)["enhanced"] or p.scene(i)["take"]) or not Path(p.scene(i)["enhanced"] or p.scene(i)["take"]).is_file() for i in ids): raise ValueError("Not all checked scenes have an available take.")
            if not messagebox.askyesno("Approve batch",f"Have you reviewed and approved all {len(ids)} checked current takes?"): return
            for i in ids: p.approve(i,True)
            self.refresh(); self.log(f"{len(ids)} takes approved and saved.")
        self.safe(f)
    def enhance(self):
        def f():
            i=self.current()["id"]; self.task(lambda p,l:p.enhance(i,l),title=f"Stage 6 • scene {i}")
        self.safe(f)
    def drop_hq(self):
        def f():
            i=self.current()["id"]; self.project.drop_hq(i); self.refresh()
        self.safe(f)
    def history(self):
        def f():
            idx=self.current()["id"]; entries=self.project.take_history(idx)
            if not entries: raise ValueError("No takes available yet.")
            dlg=tk.Toplevel(self.root); dlg.title(f"Take history • scene {idx}"); dlg.geometry("1100x420"); dlg.transient(self.root); dlg.grab_set()
            tv=ttk.Treeview(dlg,columns=("when","s5","hq","seed","secs"),show="headings",selectmode="browse")
            for k,l,w in [("when","Version",170),("s5","Stage 5",265),("hq","Stage 6",265),("seed","Seed",90),("secs","Render",90)]:
                tv.heading(k,text=l); tv.column(k,width=w)
            tv.pack(fill="both",expand=True,padx=10,pady=10)
            for i,e in enumerate(entries):
                tv.insert("","end",iid=str(i),values=(e.get("recorded",""),Path(e["take"]).name if e.get("take") else "—",Path(e["enhanced"]).name if e.get("enhanced") else "—",e.get("seed","—"),e.get("render_seconds") or "—"))
            tv.selection_set("0")
            def chosen():
                if not tv.selection(): raise ValueError("Select a take.")
                return entries[int(tv.selection()[0])]
            def preview(k):
                def action():
                    p=chosen().get(k)
                    if not p or not Path(p).is_file(): raise ValueError("File missing.")
                    self.open_path(p)
                self.safe(action)
            def restore():
                def action():
                    e=chosen()
                    if e["history_id"]=="current": return
                    if not messagebox.askyesno("Restore previous take","The current take will be archived. The restored take requires review. Continue?",parent=dlg): return
                    self.project.restore_take(idx,e["history_id"]); dlg.destroy(); self.refresh()
                    self.log(f"Scene {idx}: previous take restored.")
                self.safe(action)
            bar=ttk.Frame(dlg); bar.pack(fill="x",padx=10,pady=(0,10))
            ttk.Button(bar,text="View Stage 5",command=lambda:preview("take")).pack(side="left",padx=3)
            ttk.Button(bar,text="View Stage 6",command=lambda:preview("enhanced")).pack(side="left",padx=3)
            ttk.Button(bar,text="Restore this take",command=restore).pack(side="left",padx=3)
            ttk.Button(bar,text="Close",command=dlg.destroy).pack(side="right")
        self.safe(f)
    def montage(self):
        karaoke=self.karaoke.get(); hq=self.hq.get(); self.run_task(lambda p,l:p.montage(l,karaoke,hq),title="Assembly")

if __name__=="__main__":
    root=tk.Tk(); App(root); root.mainloop()
