"""API graphs based on the provided MiniMax H3 Ultimate Workflow (stages 1, 2, 5, 6).
No hidden Set/Get nodes or frontend-only switches in the API graph.
"""
import json
from pathlib import Path

MODELS = {
    "image": "minimax_h3_image_pruned_int8_convrot.safetensors",
    "enhancer": "minimaxh3_image_Enhancer_20.safetensors",
    "style": "Seedreamstyle_H3_Resume_6K.safetensors",
    "iv": "minimax_h3_image_vae_fp16.safetensors",
    "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "video": "Minimax-h3_Singularity_ref2va_v3_int8.safetensors",
    "vv": "minimax_h3_video_vae_fp16.safetensors",
    "av": "minimax_h3_audio_vae_fp32.safetensors",
    "turbo": "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors",
    "up": "minimax_h3_latent_upscaler_3d_bf16.safetensors",
}
MODEL_INPUTS = {
    "video": ("DiffusionModelLoaderKJ","model_name"), "image": ("UNETLoader","unet_name"),
    "clip": ("CLIPLoader","clip_name"), "iv": ("VAELoader","vae_name"),
    "vv": ("VAELoader","vae_name"), "av": ("VAELoader","vae_name"),
    "turbo": ("LoraLoaderModelOnly","lora_name"), "enhancer": ("LoraLoaderModelOnly","lora_name"),
    "style": ("LoraLoaderModelOnly","lora_name"), "up": ("VRGDG_MiniMaxH3LatentUpscaleModelLoader","model_name"),
}
VIDEO_KEYS=("video","clip","vv","av","turbo")
IMAGE_KEYS=("image","clip","iv","enhancer","style")
def link(n, slot=0): return [str(n), slot]

class Graph:
    def __init__(self, models=None): self.data = {}; self.models={**MODELS, **(models or {})}
    def add(self, n, cls, **kw):
        self.data[str(n)] = {"class_type": cls, "inputs": kw}
        return link(n)
    def common(self, image=False, attention="disabled"):
        self.add(19, "CLIPLoader", clip_name=self.models["clip"], type="minimax", device="default")
        if image:
            self.add(3,"UNETLoader",unet_name=self.models["image"],weight_dtype="default")
            self.add(4,"LoraLoaderModelOnly",model=link(3),lora_name=self.models["enhancer"],strength_model=1.0)
            self.add(5,"LoraLoaderModelOnly",model=link(4),lora_name=self.models["style"],strength_model=0.3)
            self.add(6,"VAELoader",vae_name=self.models["iv"])
        else:
            self.add(18,"DiffusionModelLoaderKJ",model_name=self.models["video"],weight_dtype="default",
                     compute_dtype="default",patch_cublaslinear=False,sage_attention=attention,
                     enable_fp16_accumulation=True)
            self.add(20,"VAELoader",vae_name=self.models["vv"])
            self.add(21,"VAELoader",vae_name=self.models["av"])
    def refs(self, references, prefix, style):
        values={}
        for i, name in enumerate(references):
            self.add(300+i,"LoadImage",image=name)
            key=("image_" if prefix=="images" else "ref_image_")+str(i)
            values[key]=link(300+i)
        if not values: return {}
        if style=="nested": return {prefix: values}
        return {prefix+"."+k:v for k,v in values.items()}
    def save_video(self, n, dec, aud, prefix, crf):
        self.add(n,"VHS_VideoCombine",images=link(dec),audio=link(aud,1),frame_rate=24,loop_count=0,
                 filename_prefix=prefix,format="video/h264-mp4",pix_fmt="yuv420p",crf=crf,
                 save_metadata=True,trim_to_audio=False,pingpong=False,save_output=True)
    def sample(self, lora, guider, sched, noise, sampler, sample, decode, cond, latent, seed, steps, denoise):
        self.add(lora,"LoraLoaderModelOnly",model=link(18),lora_name=self.models["turbo"],strength_model=1.0)
        self.add(guider,"BasicGuider",model=link(lora),conditioning=link(cond))
        self.add(sched,"BasicScheduler",model=link(lora),scheduler="simple",steps=steps,denoise=denoise)
        self.add(noise,"RandomNoise",noise_seed=seed)
        self.add(sampler,"KSamplerSelect",sampler_name="res_multistep")
        self.add(sample,"SamplerCustomAdvanced",noise=link(noise),guider=link(guider),sampler=link(sampler),
                 sigmas=link(sched),latent_image=link(latent))
        self.add(decode,"VAEDecode",samples=link(sample),vae=link(20))

def image_graph(prompt, seed, prefix, reference=None, style="dotted", models=None):
    g=Graph(models); g.common(image=True)
    n=12 if reference else 7
    refs=g.refs([reference] if reference else [],"images",style)
    w,h=(2560,1408) if reference else (2688,1536)
    g.add(n,"MiniMaxH3ImageConditioning",clip=link(19),vae=link(6),prompt=prompt,width=w,height=h,**refs)
    g.add(8,"ConditioningZeroOut",conditioning=link(n))
    g.add(9,"KSampler",model=link(5),seed=seed,steps=6,cfg=1,sampler_name="lcm",scheduler="simple",
          positive=link(n),negative=link(8),latent_image=link(n,1),denoise=1.0)
    g.add(10,"VAEDecode",samples=link(9),vae=link(6))
    g.add(11,"SaveImage",images=link(10),filename_prefix=prefix)
    return g.data,"11"

def video_graph(prompt, seed, frames, width, height, audio, references, first_frame, prefix,
                attention="disabled", style="dotted", take=None, models=None):
    if frames < 22 or (frames-5)%17: raise ValueError("Invalid MiniMax frame count")
    g=Graph(models); g.common(attention=attention)
    g.add(147,"LoadAudio",audio=audio)
    refs=g.refs(references,"ref_images",style)
    if first_frame:
        g.add(160,"LoadImage",image=first_frame); refs["first_frame"]=link(160)
    if not take:
        g.add(164,"VRGDG_MiniMaxH3ImageReferenceToVideo",clip=link(19),vae=link(20),prompt=prompt,
              width=width,height=height,length=frames,ref_image_size="max",**refs)
        g.add(166,"VRGDG_MiniMaxH3AudioDrive",av_latent=link(164,1),source_audio=link(147),audio_vae=link(21))
        g.sample(165,167,168,169,170,171,172,164,166,seed,8,1.0)
        g.save_video(173,172,166,prefix,10)
        return g.data,"173"
    if (width,height)!=(1280,704): raise ValueError("Stage 6 requires a 1280x704 Stage 5 take.")
    g.add(200,"VHS_LoadVideo",video=take,force_rate=0,custom_width=0,custom_height=0,frame_load_cap=0,
          skip_first_frames=0,select_every_nth=1,format="None")
    g.add(201,"VAEEncode",pixels=link(200),vae=link(20))
    g.add(202,"VRGDG_MiniMaxH3LatentUpscaleModelLoader",model_name=g.models["up"],device="cuda",precision="bf16")
    g.add(203,"VRGDG_MiniMaxH3LearnedLatentUpscale",latent=link(201),upscale_model=link(202),scale=1.5)
    g.add(205,"VRGDG_MiniMaxH3ImageReferenceToVideo",clip=link(19),vae=link(20),prompt=prompt,
          width=1920,height=1056,length=link(200,1),ref_image_size="max",**refs)
    g.add(207,"VRGDG_MiniMaxH3AudioDrive",av_latent=link(205,1),source_audio=link(147),audio_vae=link(21))
    g.add(204,"VRGDG_MiniMaxH3ReplaceUpscaledVideoLatent",original_av_latent=link(207),upscaled_video_latent=link(203))
    g.sample(206,208,209,210,211,212,213,205,204,seed+1,4,.30)
    g.save_video(214,213,207,prefix,14)
    return g.data,"214"

def manual_workflow(source, prompt, seed, frames, width, height, audio, references,
                    first_frame, prefix, take=None, models=None, attention="disabled"):
    """Build a compact editable ComfyUI workflow from the same API graph.

    The template supplies only native node widget/slot metadata. All links are
    rebuilt explicitly from the API graph; no Set/Get or frontend bypass nodes.
    """
    import copy
    import uuid
    source=Path(source)
    if take:
        source=source.with_name("Stage_6_HQ.json")
    template=json.loads(source.read_text(encoding="utf-8-sig"))
    prototypes={n["id"]:n for n in template["nodes"]}
    if not 1 <= len(references) <= 4:
        raise ValueError("An editable workflow requires one to four reference images.")
    graph,_=video_graph(prompt,seed,frames,width,height,audio,references,first_frame,
                        prefix,attention=attention,style="dotted",take=take,models=models)
    nodes={}
    for order,(key,api_node) in enumerate(graph.items()):
        nid=int(key)
        proto=prototypes.get(nid)
        if proto is None and (nid==160 or 300<=nid<=303):
            proto=prototypes[300]
        if proto is None:
            raise ValueError(f"Missing UI template for node {nid}: {api_node['class_type']}")
        n=copy.deepcopy(proto)
        n.update(id=nid,order=order,mode=0)
        if n["type"]!=api_node["class_type"]:
            raise ValueError(f"UI template type mismatch at node {nid}")
        if 300<=nid<=303:
            n["title"]=f"Reference image / Picture {nid-299}"
            n["pos"]=[450,380*(nid-300)]
        elif nid==160:
            n["title"]="Optional start frame"
            n["pos"]=[450,380*len(references)]
        for inp in n.get("inputs",[]): inp["link"]=None
        for out in n.get("outputs",[]): out["links"]=None
        # The widget ordering is the same as the installed node template.
        # Keep auxiliary upload/seed-control widgets, updating real API values.
        vals=n.get("widgets_values")
        values=api_node["inputs"]
        is_link=lambda v: isinstance(v,list) and len(v)==2 and isinstance(v[0],str) and isinstance(v[1],int)
        if isinstance(vals,dict):
            for k,v in values.items():
                if not is_link(v): vals[k]=v
        elif isinstance(vals,list):
            widget_names=[inp["widget"]["name"] for inp in n.get("inputs",[]) if inp.get("widget")]
            for index,name in enumerate(widget_names):
                if index<len(vals) and name in values and not is_link(values[name]): vals[index]=values[name]
            if nid in (169,210) and len(vals)>1: vals[1]="fixed"
            if nid==205: vals[3]=frames
        nodes[nid]=n
    links=[]
    for key,api_node in graph.items():
        dest=nodes[int(key)]
        inputs={x["name"]:i for i,x in enumerate(dest.get("inputs",[]))}
        for name,val in api_node["inputs"].items():
            if not (isinstance(val,list) and len(val)==2 and isinstance(val[0],str) and isinstance(val[1],int)):
                continue
            origin=nodes[int(val[0])]; oslot=val[1]
            if name not in inputs:
                raise ValueError(f"UI template has no socket {name!r} on node {key}")
            dslot=inputs[name]; out=origin["outputs"][oslot]; inp=dest["inputs"][dslot]
            lid=len(links)+1
            links.append([lid,origin["id"],oslot,dest["id"],dslot,out["type"]])
            inp["link"]=lid
            if out["links"] is None: out["links"]=[]
            out["links"].append(lid)
    return {"id":str(uuid.uuid4()),"revision":0,"last_node_id":max(nodes),
            "last_link_id":len(links),"nodes":list(nodes.values()),"links":links,
            "groups":[],"config":{},"extra":{"ds":{"scale":0.42,"offset":[60,60]}},
            "version":template.get("version",0.4)}
