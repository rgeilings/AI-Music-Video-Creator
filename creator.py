"""Local project, timing, ComfyUI API and FFmpeg orchestration. Python 3.10+."""
from __future__ import annotations
import copy, hashlib, json, math, os, re, shutil, subprocess, time, uuid, wave
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlparse
from h3_graph import image_graph, video_graph, manual_workflow, MODELS, MODEL_INPUTS, VIDEO_KEYS, IMAGE_KEYS

FPS=24
VERSION="2.2"
REF_KEYS=("character","character2","location","prop")
DEFAULT_PROFILE="Project default"
DEFAULTS={"comfy_root":os.environ.get("COMFYUI_ROOT",""),"comfy_url":"http://127.0.0.1:8188",
          "ollama_url":"http://127.0.0.1:11434","llm_model":"","llm_provider":"ollama",
          "whisper_model":"large-v3","language":"auto","whisper_device":"cpu","target_seconds":3.0,
          "width":768,"height":448,"attention":"disabled","dynamic_refs":"dotted",
          "character_prompt":"A photorealistic character reference sheet of the same original singer from four angles, identical face, hairstyle and clothing, neutral lighting, no text.",
          "location_prompt":"A realistic film location reference sheet of the same empty music studio from four angles, consistent lighting and architecture, no text.",
          "brief":"Cinematic music video, expressive performance and atmospheric narrative shots, realistic motion.",
          "character":"","character2":"","location":"","prop":"","audio":"","vocal":"","auto_start":False,"models":dict(MODELS),"unload_ollama":True}
def read_json(path): return json.loads(Path(path).read_text(encoding="utf-8-sig"))
def write_json(path, data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    os.replace(tmp,path)
def ff(which):
    found=shutil.which(which) or shutil.which(which+".exe")
    if found: return found
    raise RuntimeError(f"{which} is missing. Install FFmpeg and add its bin directory to PATH.")
def run(args, log=lambda s:None):
    args=[str(x) for x in args]
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf-8",errors="replace")
    if p.returncode: raise RuntimeError(f"{Path(args[0]).name} exit {p.returncode}:\n{p.stderr[-3500:]}")
    return p.stdout
def media_info(path):
    return json.loads(run([ff("ffprobe"),"-v","error","-show_streams","-show_format","-of","json",path]))
def duration(path):
    d=float(media_info(path)["format"]["duration"])
    if not math.isfinite(d) or d<=0: raise ValueError("Invalid media duration")
    return d
def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()
def legal_frames(n):
    return max(22,5+17*math.ceil((n-5)/17))
def make_scenes(seconds,target_seconds,words=(),seed=4211):
    """Integer frame timeline, cuts prefer word ends near target, no overlaps/gaps."""
    total=max(1,math.ceil(seconds*FPS-1e-8))
    target=max(22, round(float(target_seconds)*FPS))
    if target>175: raise ValueError("Choose at most 7.25 seconds per shot in this version.")
    ends=sorted({round(float(w["end"])*FPS) for w in words})
    scenes=[]; start=0
    while start<total:
        desired=min(total,start+target)
        if desired==total or total-desired<12: stop=total
        else:
            candidates=[e for e in ends if start+max(22,round(target*.65))<=e<=min(total-12,start+target+10)]
            stop=min(candidates,key=lambda x:abs(x-desired)) if candidates else desired
        # A long final tail may exceed target slightly but never 192 generated frames.
        if stop<=start: stop=min(total,start+target)
        line=" ".join(str(w["word"]).strip() for w in words
                      if start <= (float(w["end"])+float(w["start"]))*FPS/2 < stop)
        i=len(scenes)+1
        mode="sing" if line.strip() else "broll"
        if not words: mode="sing"
        base="Close-up of the singer performing the supplied audio, natural expressive facial movement." if mode=="sing" else "Cinematic atmospheric cutaway, no one speaks or sings, closed lips."
        scenes.append({"id":i,"start":start,"end":stop,"frames":legal_frames(stop-start),"lyrics":line,
                       "mode":mode,"prompt":base,"seed":seed+i-1,"start_image":"","take":"","enhanced":"",
                       "approved":False,"render":None,"start_generated":False})
        start=stop
    return scenes

def require_local(url):
    p=urlparse(url)
    if p.scheme not in ("http","https") or p.hostname not in ("localhost","127.0.0.1","::1") or p.username or p.password:
        raise ValueError("Use a local API URL (localhost or 127.0.0.1).")
    return url.rstrip("/")
def request(url, data=None, timeout=30):
    req=Request(url,data=None if data is None else json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=timeout) as r: return json.load(r)
    except HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8','replace')[:4000]}") from e

class Comfy:
    def __init__(self,cfg,log):
        self.url=require_local(cfg["comfy_url"])
        self.root=Path(cfg["comfy_root"]).expanduser().resolve()
        self.log=log
        if not cfg["comfy_root"] or not (self.root/"input").is_dir() or not (self.root/"output").is_dir():
            raise ValueError("The ComfyUI folder must contain existing input and output directories.")
        self.schema=request(self.url+"/object_info",timeout=60)
        self.client_id=str(uuid.uuid4()); self.last_seconds=0.; self.last_prompt_id=None
    def choices(self,key):
        cls,field=MODEL_INPUTS[key]
        spec=self.schema.get(cls,{}).get("input",{}).get("required",{}).get(field)
        return list(spec[0]) if isinstance(spec,list) and spec and isinstance(spec[0],list) else None
    def resolve_models(self, selections, keys):
        resolved={}
        for key in keys:
            name=(selections or {}).get(key) or MODELS[key]
            choices=self.choices(key)
            if choices is None:
                # The node may expose no enum; verify node existence on graph submission.
                resolved[key]=name; continue
            if name in choices:
                resolved[key]=name; continue
            basename=lambda x: str(x).replace(chr(92),"/").split("/")[-1].casefold()
            matches=[x for x in choices if basename(x)==basename(name)]
            if len(matches)==1:
                resolved[key]=matches[0]
                self.log(f"Model path resolved automatically: {name} → {matches[0]}")
            elif matches:
                raise ValueError(f"{key}: multiple models have the same filename. Select explicitly in Models: {matches}")
            else:
                raise ValueError(f"{key}: {name} is missing. Select a compatible model in Models.")
        return resolved
    def stage(self, src, project_id):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+",str(project_id)):
            raise ValueError("Invalid project ID.")
        src=Path(src).expanduser().resolve()
        if not src.is_file(): raise FileNotFoundError(src)
        # Unique immutable filename by content; never overwrite another user's input.
        sha=hashlib.sha256()
        with src.open("rb") as f:
            for b in iter(lambda:f.read(1024*1024),b""): sha.update(b)
        suffix=src.suffix.lower()
        name=sha.hexdigest()[:20]+suffix
        dest=self.root/"input"/"amvc2"/project_id/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists(): shutil.copyfile(src,dest)
        return dest.relative_to(self.root/"input").as_posix()
    def verify(self, graph):
        missing=sorted({n["class_type"] for n in graph.values()}-set(self.schema))
        if missing: raise RuntimeError("Missing ComfyUI nodes: "+", ".join(missing))
        # Verify static model selections reported by local loaders.
        for n in graph.values():
            cls=n["class_type"]
            for key, spec in self.schema[cls].get("input",{}).get("required",{}).items():
                val=n["inputs"].get(key)
                if key in ("model_name","unet_name","clip_name","vae_name","lora_name","sage_attention") and isinstance(val,str) and isinstance(spec,list) and spec and isinstance(spec[0],list) and val not in spec[0]:
                    raise RuntimeError(f"{cls}: {key} {val!r} is unavailable. Check models and restart ComfyUI.")
    def submit(self,graph,outid,destination,graphfile):
        self.verify(graph)
        write_json(graphfile,graph)
        t0=time.monotonic()
        q=request(self.url+"/prompt",{"prompt":graph,"client_id":self.client_id})
        pid=q.get("prompt_id")
        if not pid: raise RuntimeError(str(q))
        self.last_prompt_id=pid
        self.log("ComfyUI prompt "+pid+" submitted; see the ComfyUI console for sampler progress.")
        # Persist ID so a lost connection can be investigated.
        write_json(Path(graphfile).with_suffix(".job.json"),{"prompt_id":pid,"output_node":outid})
        deadline=time.monotonic()+7200; last=0
        while time.monotonic()<deadline:
            history=request(self.url+"/history/"+pid)
            record=history.get(pid)
            if record:
                status=record.get("status",{})
                if status.get("status_str")=="error" or any(m[0]=="execution_error" for m in status.get("messages",[])):
                    raise RuntimeError("ComfyUI execution failed: "+json.dumps(status,ensure_ascii=False)[-4500:])
                if status.get("completed") is False: time.sleep(2); continue
                output=record.get("outputs",{}).get(str(outid),{})
                # VHS returns gifs, SaveImage returns images; prefer mp4 for VHS.
                files=[item for v in output.values() if isinstance(v,list) for item in v if isinstance(item,dict) and item.get("filename")]
                dest=Path(destination); suffix=dest.suffix.lower()
                files=[f for f in files if Path(f["filename"]).suffix.lower()==suffix]
                for f in files:
                    if f.get("type","output")!="output": continue
                    src=(self.root/"output"/f.get("subfolder","")/f["filename"]).resolve()
                    if not src.is_relative_to(self.root/"output"): continue
                    if src.is_file():
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copyfile(src,dest); self.last_seconds=time.monotonic()-t0
                        self.log(f"Saved: {dest.name} ({self.last_seconds:.1f} s including queue time)"); return str(dest)
                raise RuntimeError(f"Output from node {outid} not found in ComfyUI/output. History: {output}")
            if time.monotonic()-last>15:
                self.log(f"Waiting for ComfyUI… {time.monotonic()-t0:.0f} s (see console for sampling progress)"); last=time.monotonic()
            time.sleep(3)
        raise TimeoutError("No result after 2 hours. The ComfyUI job has NOT been interrupted automatically.")

class Project:
    def __init__(self, path):
        self.path=Path(path).expanduser().resolve()
        self.data=read_json(self.path)
        version=self.data.get("version")
        if version not in ("2.0","2.1","2.1.1",VERSION): raise ValueError("Unsupported AMVC project version")
        self.migrated=version!=VERSION
        self.data["settings"]={**copy.deepcopy(DEFAULTS),**self.data["settings"]}
        self.data["settings"]["models"]={**MODELS,**self.data["settings"].get("models",{})}
        self.data.setdefault("profiles",{})
        self.data.setdefault("checked",[])
        # Old projects may have a custom profile named after the new UI default label.
        if self.migrated and DEFAULT_PROFILE in self.data["profiles"]:
            renamed=DEFAULT_PROFILE+" (custom)"
            while renamed in self.data["profiles"]: renamed+=" copy"
            self.data["profiles"][renamed]=self.data["profiles"].pop(DEFAULT_PROFILE)
            for scene in self.data["scenes"]:
                for item in [scene,*scene.get("history",[])]:
                    if item.get("profile")==DEFAULT_PROFILE: item["profile"]=renamed
        for scene in self.data["scenes"]: self.normalize_scene(scene)
        if self.migrated:
            # Back up before any schema upgrade; the previous app can open this exact copy.
            backup=self.path.with_name(self.path.stem+f".v{version}_backup_"+time.strftime("%Y%m%d_%H%M%S")+"_"+uuid.uuid4().hex[:6]+".json")
            shutil.copy2(self.path,backup)
            self.data["version"]=VERSION
            self.backup=backup
            self.save()
        else: self.backup=None
    @staticmethod
    def normalize_scene(s):
        s.setdefault("profile","")
        # Existing 2.0 prompt specifies Picture 2 in some projects.
        prompt=s.get("prompt","")
        explicit=re.search(r"Only[^.]{0,100}?Picture\s*([12])[^.]{0,60}?(?:sing|perform|speak)",prompt,re.I)
        singer=int(explicit.group(1)) if explicit else (2 if re.search(r"Picture\s*2",prompt,re.I) and not re.search(r"Picture\s*1",prompt,re.I) else 1)
        s.setdefault("singer",singer)
        s.setdefault("history",[])
        s.setdefault("render_seconds",None)
        s.setdefault("hq_seconds",None)
        s.setdefault("stage5_approved",bool(s.get("approved")) if not s.get("enhanced") else True)
        s.setdefault("hq_approved",bool(s.get("approved")) if s.get("enhanced") else False)
        s.setdefault("rejected",False)
        s.setdefault("review_note","")
        s["review_note"]={"Afgekeurd":"Rejected","Herstelde take: opnieuw beoordelen":"Restored take: review again"}.get(s["review_note"],s["review_note"])
        s.setdefault("take",""); s.setdefault("enhanced",""); s.setdefault("render",None)
        s["approved"]=s["hq_approved"] if s["enhanced"] else s["stage5_approved"]
    def refs(self,scene=None):
        profile=scene.get("profile","") if scene else ""
        if profile:
            if profile not in self.data["profiles"]: raise ValueError(f"Reference set {profile!r} is missing.")
            return {k:self.data["profiles"][profile].get(k,"") for k in REF_KEYS}
        return {k:self.cfg.get(k,"") for k in REF_KEYS}
    def set_profile(self,name,values):
        name=name.strip()
        if not name or name==DEFAULT_PROFILE: raise ValueError("Choose a valid, unique set name.")
        self.data["profiles"][name]={k:str(values.get(k,"")) for k in (*REF_KEYS,"description")}
        self.save()
    def assign_profile(self, ids, profile, preserve_takes=False):
        if profile and profile not in self.data["profiles"]: raise ValueError("Reference set does not exist.")
        for idx in ids:
            if preserve_takes:
                scene=self.scene(idx)
                if scene.get("profile","")!=profile:
                    scene["profile"]=profile
                    if scene.get("start_generated"): scene.update(start_image="",start_generated=False)
            else: self.edit(idx,{"profile":profile})
        self.save()
    @staticmethod
    def state(s):
        keys=("mode","seed","prompt","start_image","start_generated","profile","singer","take","enhanced","render","render_seconds","hq_seconds","stage5_approved","hq_approved","approved","rejected","review_note")
        return {k:copy.deepcopy(s.get(k)) for k in keys}
    def archive(self,s):
        if not s.get("take"): return
        entry=self.state(s)
        entry["recorded"]=time.strftime("%Y-%m-%d %H:%M:%S")
        entry["history_id"]=uuid.uuid4().hex[:12]
        # Replace an older snapshot for the same pair of video files, rather than duplicate it.
        s["history"]=[h for h in s["history"] if (h.get("take"),h.get("enhanced"))!=(entry["take"],entry["enhanced"])]
        s["history"].append(entry)
    def take_history(self,idx):
        s=self.scene(idx); history=copy.deepcopy(s["history"])
        if s.get("take"): history.insert(0,{**self.state(s),"history_id":"current","recorded":"Current"})
        known={x.get(k) for x in history for k in ("take","enhanced")}
        # Older AMVC 2.0 files that are no longer in the manifest can still be previewed.
        for path in sorted((self.folder/"takes").glob(f"s{idx:03}_*.mp4"),key=lambda x:x.stat().st_mtime,reverse=True):
            if str(path) not in known:
                history.append({"history_id":"legacy:"+path.name,"take":str(path) if "_hq_" not in path.name else "",
                                "enhanced":str(path) if "_hq_" in path.name else "","recorded":"Legacy / unlinked file","legacy":True})
        return history
    def restore_take(self,idx,history_id):
        s=self.scene(idx)
        if history_id=="current": return
        entry=next((x for x in self.take_history(idx) if x["history_id"]==history_id),None)
        if not entry or not entry.get("take") or not Path(entry["take"]).is_file(): raise ValueError("No restorable Stage 5 take.")
        if entry.get("legacy"):
            # Validate an unlinked file; no inferred render metadata, Stage 6 disabled for it.
            v=next(x for x in media_info(entry["take"])["streams"] if x["codec_type"]=="video")
            self.validate_take(entry["take"],s["frames"],int(v["width"]),int(v["height"]))
            if (v["width"],v["height"]) not in [(768,448),(1280,704)]: raise ValueError("Unknown Stage 5 resolution")
            self.archive(s); s.update(take=entry["take"],enhanced="",render=None,render_seconds=None,hq_seconds=None)
        else:
            if entry.get("enhanced") and not Path(entry["enhanced"]).is_file(): entry["enhanced"]=""
            self.archive(s)
            for k,v in entry.items():
                if k not in ("recorded","history_id","legacy"): s[k]=copy.deepcopy(v)
        s.update(approved=False,stage5_approved=False,hq_approved=False,rejected=False,review_note="Restored take: review again")
        self.save()
    def approve(self,idx,approved=True):
        s=self.scene(idx); path=s["enhanced"] or s["take"]
        if not path or not Path(path).is_file(): raise ValueError(f"Scene {idx}: no available take.")
        if s["enhanced"]: s["hq_approved"]=bool(approved)
        else: s["stage5_approved"]=bool(approved)
        s["approved"]=bool(approved); s["rejected"]=not approved
        s["review_note"]="" if approved else "Rejected"
        self.save()
    def drop_hq(self,idx):
        s=self.scene(idx)
        if s.get("enhanced"):
            self.archive(s); s.update(enhanced="",hq_approved=False,hq_seconds=None,approved=s["stage5_approved"],rejected=False)
            self.save()
    def effective_prompt(self,s):
        prompt=s["prompt"].strip()
        if s["mode"]=="sing":
            index=int(s.get("singer",1))
            prompt+=f"\nAudio direction: Only the character in Picture {index} performs the supplied singing or speech; match real audio syllables and timing, natural mouth movement, clear visible face. Other visible people keep their lips closed except natural expressions. Do not invent extra dialogue."
            if s.get("lyrics","").strip(): prompt+=" Transcribed excerpt (follow actual source audio rather than inventing words): "+s["lyrics"].strip()
        else:
            prompt+="\nAudio direction: Narrative B-roll, nobody sings or speaks, no lip sync, natural relaxed closed lips, no additional dialogue."
        return prompt
    @classmethod
    def new(cls, folder):
        folder=Path(folder).expanduser().resolve(); folder.mkdir(parents=True,exist_ok=True)
        path=folder/"project.json"
        if path.exists(): raise FileExistsError("This folder already contains a project.json")
        write_json(path,{"version":VERSION,"id":uuid.uuid4().hex[:12],"settings":copy.deepcopy(DEFAULTS),"scenes":[],"words":[],"duration":0,"profiles":{},"checked":[]})
        return cls(path)
    @property
    def cfg(self): return self.data["settings"]
    @property
    def folder(self): return self.path.parent
    def save(self): write_json(self.path,self.data)
    def scene(self,idx): return next(s for s in self.data["scenes"] if s["id"]==idx)
    def audio_check(self):
        if not Path(self.cfg["audio"]).is_file(): raise ValueError("Select the original music file.")
    def check_master(self):
        self.audio_check()
        if self.data.get("master_sha256") and digest(self.cfg["audio"])!=self.data["master_sha256"]: raise ValueError("Master file has changed. Create a new project or timeline.")
    def plan(self, replace=False):
        self.audio_check()
        if self.data["scenes"] and not replace: raise ValueError("A storyboard already exists.")
        self.data["duration"]=duration(self.cfg["audio"])
        self.data["master_sha256"]=digest(self.cfg["audio"])
        self.data["scenes"]=make_scenes(self.data["duration"],self.cfg["target_seconds"],self.data["words"])
        self.data["checked"]=[]
        for s in self.data["scenes"]:
            self.normalize_scene(s)
            s["prompt"]=self.cfg["brief"]+" "+s["prompt"]
            if s["lyrics"] and s["mode"]=="sing": s["prompt"]+=" The singer performs these exact words: "+s["lyrics"]
        self.save()
    def transcribe(self,log):
        self.audio_check()
        try:
            from faster_whisper import WhisperModel
            import numpy as np
        except ImportError as e:
            raise RuntimeError("Optional Whisper dependencies are missing or unavailable. Run install_whisper.bat in the application folder. Alternatively, import word timings from JSON.") from e
        audio=self.cfg["vocal"] or self.cfg["audio"]
        if self.cfg["vocal"] and abs(duration(audio)-duration(self.cfg["audio"]))>.1:
            raise ValueError("The vocal and master tracks must share a timeline and nearly identical duration.")
        device=self.cfg["whisper_device"]
        log("Loading Whisper model (first run downloads it; subsequent runs use the local cache)…")
        model=WhisperModel(self.cfg["whisper_model"],device=device,compute_type="int8" if device=="cpu" else "float16")
        log("Decoding audio with FFmpeg…")
        decoded=subprocess.run([ff("ffmpeg"),"-nostdin","-v","error","-i",str(audio),"-vn","-ac","1","-ar","16000","-f","f32le","-acodec","pcm_f32le","pipe:1"],capture_output=True,check=True)
        samples=np.frombuffer(decoded.stdout,dtype="<f4").copy()
        segments,info=model.transcribe(samples,language=None if self.cfg["language"]=="auto" else self.cfg["language"],word_timestamps=True,vad_filter=False)
        words=[]
        for seg in segments:
            log(f"{seg.start:.1f}–{seg.end:.1f}: {seg.text.strip()}")
            for w in seg.words or []:
                if w.start is not None and w.end is not None and w.end>w.start:
                    words.append({"start":float(w.start),"end":float(w.end),"word":w.word.strip()})
        self.data["words"]=words; self.save()
        write_json(self.folder/"lyrics_words.json",words)
        log(f"{len(words)} words; review the transcript, then create the storyboard.")
    def import_words(self,path):
        self.audio_check(); limit=duration(self.cfg["audio"]); words=read_json(path)
        if not isinstance(words,list): raise ValueError("Expected a JSON array with start, end and word.")
        clean=[]; last=-1
        for w in words:
            a,b=float(w["start"]),float(w["end"]); word=str(w["word"]).strip()
            if not (math.isfinite(a) and math.isfinite(b) and 0<=a<b<=limit+.25 and a>=last and word): raise ValueError("Invalid or non-chronological word timing")
            clean.append({"start":a,"end":b,"word":word}); last=a
        self.data["words"]=clean; self.save(); write_json(self.folder/"lyrics_words.json",clean)
    def llm_models(self):
        c=self.cfg; url=require_local(c["ollama_url"])
        if c["llm_provider"]=="lmstudio":
            return [x["id"] for x in request(url+"/v1/models").get("data",[]) if x.get("id")]
        return [x.get("name") or x.get("model") for x in request(url+"/api/tags").get("models",[]) if x.get("name") or x.get("model")]
    def llm_plan(self,log):
        c=self.cfg; model=c["llm_model"].strip()
        if not model: raise ValueError("Select a local LLM model.")
        scenes=self.data["scenes"]
        if not scenes: raise ValueError("Create a storyboard first.")
        if any(s["take"] for s in scenes): raise ValueError("Use the LLM plan only before rendering; edit existing scenes individually.")
        url=require_local(c["ollama_url"])
        profiles=[{"name":name,"description":v.get("description",""),"characters":2 if v.get("character2") else 1} for name,v in self.data["profiles"].items()]
        previous=[]
        try:
            for start in range(0,len(scenes),8):
                batch=scenes[start:start+8]
                instruction=("You are a music video director. Return ONLY JSON object with key scenes, array of objects "
                             "with id, mode (sing or broll), prompt (English visual shot description), profile (exact registered name or empty string), "
                             "singer (1 or 2). Preserve exact IDs; do not change time intervals. "
                             "Use roughly one third singing shots and two thirds narrative B-roll unless the creative brief asks otherwise. "
                             "Only select sing when a visible character is actually performing vocals; instrumental shots must be broll. "
                             "For sing, specify whose audio performance it is and whether other characters must not sing. "
                             "For broll, no dialogue or singing even if there are lyrics playing in the soundtrack. "
                             "Use registered reference profiles appropriate to age/location and exact Picture 1 and 2 roles (no invented profile). "
                             "Keep continuity, avoid unrelated scenes, logos and on-screen text. Creative brief: "+c["brief"]+
                             "\nDefault character description: "+c["character_prompt"]+"\nLocation: "+c["location_prompt"]+
                             "\nProfiles: "+json.dumps(profiles,ensure_ascii=False)+
                             "\nPrevious shots: "+json.dumps(previous[-8:],ensure_ascii=False)+
                             "\nScenes: "+json.dumps([{"id":s["id"],"seconds":(s["end"]-s["start"])/FPS,"start":s["start"]/FPS,"lyrics":s["lyrics"],"profile":s.get("profile","")} for s in batch],ensure_ascii=False))
                log(f"LLM storyboard {start+1}–{min(start+8,len(scenes))}/{len(scenes)}")
                if c["llm_provider"]=="lmstudio":
                    r=request(url+"/v1/chat/completions",{"model":model,"messages":[{"role":"user","content":instruction}],"temperature":.3},timeout=300)
                    content=r["choices"][0]["message"]["content"]
                else:
                    r=request(url+"/api/generate",{"model":model,"prompt":instruction,"stream":False,"format":"json","options":{"temperature":.3}},timeout=300)
                    content=r["response"]
                content=re.sub(r"<think>.*?</think>","",content,flags=re.S)
                content=re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$","",content.strip())
                result=json.loads(content)["scenes"]
                by={int(x["id"]):x for x in result}
                if len(result)!=len(batch) or set(by)!={s["id"] for s in batch}: raise ValueError("The LLM response omits or duplicates scene IDs.")
                validated=[]
                for s in batch:
                    x=by[s["id"]]
                    profile=x.get("profile",s.get("profile",""))
                    if profile==DEFAULT_PROFILE: profile=""
                    if profile and profile not in self.data["profiles"]: raise ValueError(f"LLM returned unknown reference set {profile!r}")
                    mode=x["mode"]; prompt=x["prompt"]; singer=int(x.get("singer",1))
                    if mode not in ("sing","broll") or not isinstance(prompt,str) or not prompt.strip() or singer not in (1,2): raise ValueError("Invalid LLM response")
                    if not s["lyrics"].strip(): mode="broll"
                    refs=self.data["profiles"].get(profile,c)
                    if singer==2 and not refs.get("character2"): singer=1
                    validated.append((s,mode,prompt,profile,singer))
                for s,mode,prompt,profile,singer in validated:
                    s.update(mode=mode,prompt=prompt,profile=profile,singer=singer)
                    previous.append({"id":s["id"],"mode":mode,"profile":profile,"prompt":prompt[:300]})
                self.save(); log(f"Storyboard: {min(start+8,len(scenes))}/{len(scenes)}")
        finally:
            if c["llm_provider"]=="ollama" and c.get("unload_ollama"):
                try:
                    request(url+"/api/generate",{"model":model,"keep_alive":0},timeout=40)
                    log(f"Ollama model {model} unloaded (keep_alive=0).")
                except Exception as e: log(f"Could not unload Ollama automatically: {e}; use ollama stop if necessary.")
    def sheet(self,kind,log):
        api=Comfy(self.cfg,log); stamp=uuid.uuid4().hex[:8]
        dest=self.folder/"assets"/f"{kind}_{stamp}.png"
        g,out=image_graph(self.cfg[kind+"_prompt"],5303 if kind=="character" else 5304,
                          f"amvc2/{self.data['id']}/{kind}_{stamp}",style=self.cfg["dynamic_refs"],models=api.resolve_models(self.cfg["models"],IMAGE_KEYS))
        api.submit(g,out,dest,self.folder/"graphs"/f"{kind}_{stamp}.json")
        self.cfg[kind]=str(dest); self.save()
    def start_frame(self,s,api,log):
        character=self.refs(s)["character"]
        if not Path(character).is_file(): raise ValueError("Select or generate a character sheet first.")
        ref=api.stage(character,self.data["id"]); stamp=uuid.uuid4().hex[:8]
        dest=self.folder/"assets"/f"s{s['id']:03}_start_{stamp}.png"
        prompt="Cinematic first frame of the following shot. Use <Picture 1> as the exact reference for the singer. "+s["prompt"]
        g,out=image_graph(prompt,s["seed"],f"amvc2/{self.data['id']}/start_{stamp}",ref,self.cfg["dynamic_refs"],api.resolve_models(self.cfg["models"],IMAGE_KEYS))
        api.submit(g,out,dest,self.folder/"graphs"/f"s{s['id']:03}_start_{stamp}.json")
        s["start_image"]=str(dest); s["start_generated"]=True; self.save()
    def audio_clip(self,s):
        self.check_master()
        c=self.cfg; start=s["start"]/FPS; use=(s["end"]-s["start"])/FPS; gen=s["frames"]/FPS
        dest=self.folder/"audio"/f"s{s['id']:03}_{uuid.uuid4().hex[:8]}.wav"; dest.parent.mkdir(exist_ok=True)
        if s["mode"]=="broll":
            # 48 kHz mono zero samples, exact gen duration
            with wave.open(str(dest),"wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(b"\0\0"*round(gen*48000))
        else:
            src=c["vocal"] or c["audio"]
            if c["vocal"] and abs(duration(src)-self.data["duration"])>.1:
                raise ValueError("Vocal track length differs from the master.")
            run([ff("ffmpeg"),"-y","-v","error","-ss",f"{start:.9f}","-i",src,"-t",f"{gen:.9f}",
                 "-af",f"atrim=duration={use:.9f},apad","-ac","1","-ar","48000","-c:a","pcm_s16le",dest])
        return dest
    def render(self,idx,log,prepare_only=False,api=None,new_seed=False):
        s=self.scene(idx); c=self.cfg; api=api or Comfy(c,log)
        t0=time.monotonic(); refs=self.refs(s)
        if not Path(refs["character"]).is_file(): raise ValueError(f"Scene {idx}: select a character sheet in the reference set first.")
        if s["mode"]=="sing" and s.get("singer")==2 and not refs.get("character2"): raise ValueError("Picture 2 is selected as singer, but Character 2 is missing.")
        if c["auto_start"] and not s["start_image"]:
            if prepare_only: raise ValueError("Generate the start frame first or disable Auto start frame.")
            self.start_frame(s,api,log)
        names=[api.stage(refs[k],self.data["id"]) for k in REF_KEYS if refs[k]]
        first=api.stage(s["start_image"],self.data["id"]) if s["start_image"] else None
        aud=api.stage(self.audio_clip(s),self.data["id"])
        width,height=int(c["width"]),int(c["height"])
        stamp=uuid.uuid4().hex[:8]; prefix=f"amvc2/{self.data['id']}/s{idx:03}_{stamp}"
        seed=int(s["seed"])
        # A retry normally gets a new seed, without changing the prior successful take until success.
        if new_seed and (s["take"] or s["history"]): seed=(seed+1)%(2**63)
        chosen=api.resolve_models(c["models"],VIDEO_KEYS)
        snapshot={"prompt":self.effective_prompt(s),"seed":seed,"frames":s["frames"],"width":width,"height":height,
                  "audio":aud,"references":names,"first_frame":first,"attention":c["attention"],"style":c["dynamic_refs"],
                  "models":chosen}
        graph,out=video_graph(**snapshot,prefix=prefix)
        gf=self.folder/"graphs"/f"s{idx:03}_{stamp}.json"
        log(f"Scene {idx}: {s['mode']} | {s.get('profile') or DEFAULT_PROFILE} | seed {seed} | {width}x{height} | {s['frames']} frames")
        if prepare_only:
            write_json(gf,graph)
            wf=manual_workflow(Path(__file__).parent/"workflows"/"AI_Music_Video_Creator_v2.2.json",
                               snapshot["prompt"],seed,s["frames"],width,height,aud,names,first,prefix,models=chosen,attention=c["attention"])
            write_json(gf.with_name(gf.stem+"_UI.json"),wf)
            s["prepared"]=snapshot; self.save(); log(f"API and UI workflows: {gf.parent}"); return
        dest=self.folder/"takes"/f"s{idx:03}_{stamp}.mp4"
        api.submit(graph,out,dest,gf)
        self.validate_take(dest,s["frames"],width,height)
        self.archive(s)
        s.update(take=str(dest),enhanced="",approved=False,stage5_approved=False,hq_approved=False,rejected=False,review_note="",render=snapshot,seed=seed,render_seconds=round(time.monotonic()-t0,2),hq_seconds=None)
        self.save(); log(f"Scene {idx} saved for review | total {s['render_seconds']:.1f} sec.")
    def validate_take(self,path,frames,w,h):
        v=next(x for x in media_info(path)["streams"] if x["codec_type"]=="video")
        if (v["width"],v["height"])!=(w,h): raise ValueError(f"Take has an unexpected resolution: {v['width']}x{v['height']}")
        if v.get("nb_frames") not in (None,"N/A") and int(v["nb_frames"])!=frames:
            raise ValueError(f"Take contains {v['nb_frames']} frames; expected {frames}.")
        dur=float(v.get("duration") or duration(path))
        if abs(dur-frames/FPS)>2/FPS+0.001: raise ValueError(f"Take has an unexpected video duration: {dur:.3f}s")
    def import_take(self,idx,path):
        s=self.scene(idx); snap=s.get("prepared")
        if not snap: raise ValueError("Create a manual workflow using Export shot first.")
        self.validate_take(path,snap["frames"],snap["width"],snap["height"])
        dest=self.folder/"takes"/f"s{idx:03}_import_{uuid.uuid4().hex[:8]}.mp4"; dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(path,dest); self.archive(s)
        s.update(take=str(dest),render=snap,approved=False,stage5_approved=False,hq_approved=False,rejected=False,enhanced="",render_seconds=None,hq_seconds=None); self.save()
    def old_render_models(self,s,api):
        snap=s["render"]
        if snap.get("models"): return api.resolve_models(snap["models"],VIDEO_KEYS)
        # v2.0 did not store model names in snapshot. Its API graph did.
        file=self.folder/"graphs"/(Path(s["take"]).stem+".json")
        if file.is_file():
            g=read_json(file)
            nodes={"video":"18","clip":"19","vv":"20","av":"21","turbo":"165"}
            recovered={}
            for key,idx in nodes.items():
                try: recovered[key]=g[idx]["inputs"][MODEL_INPUTS[key][1]]
                except (KeyError,TypeError): break
            if len(recovered)==len(VIDEO_KEYS): return api.resolve_models(recovered,VIDEO_KEYS)
        raise ValueError("Stage 6: the original Stage 5 model selection is missing from this legacy project. Render Stage 5 again in v2.2 to capture the exact settings.")
    def enhance(self,idx,log,api=None):
        s=self.scene(idx); snap=copy.deepcopy(s.get("render"))
        if not s["stage5_approved"] or not s["take"] or not snap: raise ValueError("Approve a rendered Stage 5 take first.")
        if (snap["width"],snap["height"])!=(1280,704): raise ValueError("Stage 6 requires a 1280x704 take. Render again at that resolution.")
        api=api or Comfy(self.cfg,log); t0=time.monotonic()
        take=api.stage(s["take"],self.data["id"])
        for name in [snap["audio"],*snap["references"],snap["first_frame"]]:
            if name and not (api.root/"input"/name).is_file(): raise ValueError("Original ComfyUI input is missing: "+name)
        snap["models"]={**self.old_render_models(s,api),**api.resolve_models(self.cfg["models"],("up",))}
        stamp=uuid.uuid4().hex[:8]; prefix=f"amvc2/{self.data['id']}/s{idx:03}_hq_{stamp}"
        graph,out=video_graph(**snap,prefix=prefix,take=take)
        dest=self.folder/"takes"/f"s{idx:03}_hq_{stamp}.mp4"
        log(f"Scene {idx}: Stage 6 HQ")
        api.submit(graph,out,dest,self.folder/"graphs"/f"s{idx:03}_hq_{stamp}.json")
        self.validate_take(dest,snap["frames"],1920,1056)
        self.archive(s)
        s.update(enhanced=str(dest),approved=False,hq_approved=False,rejected=False,hq_seconds=round(time.monotonic()-t0,2))
        self.save(); log(f"Scene {idx} HQ complete | total {s['hq_seconds']:.1f} sec.")
    def edit(self,idx,updates):
        s=self.scene(idx)
        if any(s.get(k)!=v for k,v in updates.items()):
            self.archive(s)
            s.update(updates); s.update(take="",enhanced="",approved=False,stage5_approved=False,hq_approved=False,rejected=False,render=None,prepared=None,render_seconds=None,hq_seconds=None)
            self.save()
    def subtitles(self):
        def tstamp(t):
            cs=max(0,round(t*100)); return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"
        def clean(t): return t.replace("\\","/").replace("{","(").replace("}",")").replace("\n"," ")
        lines=["[Script Info]","ScriptType: v4.00+","PlayResX: 1920","PlayResY: 1080",
               "[V4+ Styles]","Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
               "Style: Karaoke,Arial,52,&H0000FFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,70,70,65,1",
               "[Events]","Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
        words=self.data["words"]; groups=[]; group=[]
        for word in words:
            if group and (len(group)>=7 or word["start"]-group[-1]["end"]>.6 or word["end"]-group[0]["start"]>5):
                groups.append(group); group=[]
            group.append(word)
        if group: groups.append(group)
        for group in groups:
            start=group[0]["start"]; end=group[-1]["end"]; cursor=round(start*100); parts=[]
            for w in group:
                ws=max(cursor,round(w["start"]*100)); we=max(ws+1,round(w["end"]*100))
                if ws>cursor: parts.append(f"{{\\k{ws-cursor}}} ")
                parts.append(f"{{\\kf{we-ws}}}"+clean(w["word"])+" "); cursor=we
            lines.append(f"Dialogue: 0,{tstamp(start)},{tstamp(max(end,cursor/100))},Karaoke,,0,0,0,,"+"".join(parts))
        path=self.folder/"karaoke.ass"; path.write_text("\n".join(lines)+"\n",encoding="utf-8"); return path
    def montage(self,log, karaoke=False, use_hq=True):
        self.check_master(); scenes=self.data["scenes"]
        if not scenes: raise ValueError("No scenes")
        if abs(duration(self.cfg["audio"])-self.data["duration"])>1/FPS: raise ValueError("Master duration changed; create a new storyboard.")
        missing=[]; pending=[]
        for s in scenes:
            is_hq=bool(use_hq and s.get("enhanced"))
            chosen=s.get("enhanced") if is_hq else s.get("take")
            if not chosen or not Path(chosen).is_file(): missing.append(str(s["id"]))
            elif not s.get("hq_approved" if is_hq else "stage5_approved"): pending.append(str(s["id"]))
        if missing or pending:
            raise ValueError(("Missing takes: "+", ".join(missing) if missing else "")+("\nApproval required: "+", ".join(pending) if pending else ""))
        if karaoke and not self.data["words"]: raise ValueError("No Whisper word timestamps for karaoke.")
        norm=self.folder/"montage"; norm.mkdir(exist_ok=True)
        names=[]
        last=0
        for s in scenes:
            if s["start"]!=last or s["end"]<=s["start"]: raise ValueError("Timeline contains a gap or overlap.")
            last=s["end"]
            src=(s["enhanced"] if use_hq and s["enhanced"] else s["take"])
            if not src or not Path(src).is_file(): raise ValueError(f"Scene {s['id']} is missing.")
            n=s["end"]-s["start"]; dest=norm/f"s{s['id']:03}.mp4"
            # Normalize as CFR, square pixels, letterbox; cut padding at exact frame boundary.
            vf="fps=24,scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,tpad=stop_mode=clone:stop_duration=0.1"
            run([ff("ffmpeg"),"-y","-v","error","-i",src,"-an","-vf",vf,"-frames:v",n,
                 "-c:v","libx264","-preset","fast","-crf",18,"-pix_fmt","yuv420p","-threads",4,dest])
            names.append(dest.name); log(f"Assembly {s['id']}/{len(scenes)}")
        if last!=math.ceil(self.data["duration"]*FPS-1e-8): raise ValueError("Timeline does not match the master.")
        concat=norm/"concat.txt"; concat.write_text("".join(f"file '{n}'\n" for n in names),encoding="utf-8")
        merged=norm/"joined.mp4"
        run([ff("ffmpeg"),"-y","-v","error","-f","concat","-safe","1","-i",concat,"-c","copy",merged])
        out=self.folder/("music_video_karaoke.mp4" if karaoke else "music_video.mp4")
        args=[ff("ffmpeg"),"-y","-v","error","-i",merged,"-i",self.cfg["audio"],"-map","0:v:0","-map","1:a:0"]
        if karaoke:
            if not self.data["words"]: raise ValueError("No Whisper word timestamps for karaoke.")
            sub=self.subtitles()
            # Relative fixed filename, run in project dir to avoid Windows filter escaping.
            args += ["-vf","ass=karaoke.ass","-c:v","libx264","-crf","18","-preset","fast","-threads","4"]
        else: args+=["-c:v","copy"]
        args+=["-c:a","aac","-b:a","320k","-movflags","+faststart","-t",f"{self.data['duration']:.9f}",out]
        if karaoke:
            p=subprocess.run([str(x) for x in args],cwd=self.folder,capture_output=True,text=True,errors="replace")
            if p.returncode: raise RuntimeError(p.stderr[-4000:])
        else: run(args)
        log("Final music video: "+str(out)); return out
