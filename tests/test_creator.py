import json, tempfile, unittest, sys, threading
import test_batch
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from creator import Project, Comfy, FPS, make_scenes, legal_frames, ff, run, media_info, duration
from h3_graph import image_graph, video_graph, manual_workflow

def assert_links(tc, g):
    def walk(v):
        if isinstance(v,list) and len(v)==2 and isinstance(v[0],str) and isinstance(v[1],int):
            tc.assertIn(v[0],g)
        if isinstance(v,dict):
            for x in v.values(): walk(x)
    for n in g.values(): walk(n["inputs"])

class Tests(unittest.TestCase):
    def test_timeline(self):
        for dur in [0.01,1,3.04,3.333,7.23,64.12,240.123]:
            for target in [1,3,5,7.25]:
                ss=make_scenes(dur,target,[{"start":.1,"end":.5,"word":"hello"}])
                self.assertEqual(ss[0]["start"],0)
                self.assertEqual(ss[-1]["end"],__import__("math").ceil(dur*FPS-1e-8))
                for a,b in zip(ss,ss[1:]): self.assertEqual(a["end"],b["start"])
                for s in ss:
                    self.assertGreaterEqual(s["frames"],s["end"]-s["start"])
                    self.assertEqual((s["frames"]-5)%17,0)
    def test_migration(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"project.json"
            original={"version":"2.0","id":"test","settings":{},"scenes":[{"id":1,"prompt":"Picture 1 is offscreen. Only the adult brother (Picture 2) is singing.","mode":"sing","approved":True,"take":"old.mp4","enhanced":""}],"words":[]}
            path.write_text(json.dumps(original))
            p=Project(path)
            self.assertEqual(json.loads(p.backup.read_text()),original)
            self.assertEqual(p.data["version"],"2.2")
            scene=p.scene(1); self.assertEqual(scene["take"],"old.mp4"); self.assertTrue(scene["stage5_approved"])
            self.assertEqual(scene["singer"],2); self.assertIn("Picture 2 performs",p.effective_prompt(scene))
    def test_graphs(self):
        args=dict(prompt="An original singer",seed=4211,frames=73,width=1280,height=704,audio="audio.wav",
                  references=["ref.png","location.png"],first_frame="first.png",prefix="test")
        for fmt in ["dotted","nested"]:
            for ref in [None,"ref.png"]:
                g,out=image_graph("original photo",1,"test",ref,fmt); assert_links(self,g); self.assertIn(out,g)
            for take in [None,"take.mp4"]:
                g,out=video_graph(**args,style=fmt,take=take); assert_links(self,g); self.assertIn(out,g)
        g,_=video_graph(**args)
        self.assertEqual(g["164"]["inputs"]["length"],73)
        self.assertEqual(g["166"]["inputs"]["source_audio"],["147",0])
        self.assertEqual(g["173"]["inputs"]["audio"],["166",1])
        g,_=video_graph(**args,take="take.mp4")
        self.assertEqual(g["205"]["inputs"]["length"],["200",1])
        self.assertEqual(g["214"]["inputs"]["audio"],["207",1])
        self.assertEqual(g["209"]["inputs"]["denoise"],.3)
    def test_ui_fallback(self):
        source=Path(__file__).resolve().parents[1]/"workflows"/"AI_Music_Video_Creator_v2.2.json"
        args=dict(prompt="Original performance",seed=42,frames=39,width=768,height=448,audio="a.wav",
                  references=["ref.png","ref2.png","room.png","prop.png"],first_frame="first.png",prefix="test")
        for hq in [False,True]:
            d=dict(args)
            if hq: d.update(width=1280,height=704,take="approved.mp4")
            g,out=video_graph(**d)
            w=manual_workflow(source,**d)
            ns={n["id"]:n for n in w["nodes"]}
            self.assertEqual(len(ns),len(g))
            self.assertEqual(set(str(n) for n in ns),set(g))
            self.assertFalse(any(n["type"] in ("SetNode","GetNode","Fast Groups Bypasser (rgthree)") or n["mode"]!=0 for n in ns.values()))
            links={l[0]:l for l in w["links"]}
            for id,node in g.items():
                ui=ns[int(id)]
                self.assertEqual(node["class_type"],ui["type"])
                for key,val in node["inputs"].items():
                    slot=next((x for x in ui["inputs"] if x["name"]==key),None)
                    if isinstance(val,list) and len(val)==2 and isinstance(val[0],str):
                        self.assertIsNotNone(slot)
                        link=links[slot["link"]]
                        self.assertEqual(link[1:3],[int(val[0]),val[1]])
                        self.assertEqual(link[3],int(id))
                        self.assertEqual(ui["inputs"][link[4]]["name"],key)
                        self.assertIn(link[0],ns[link[1]]["outputs"][link[2]]["links"])
                    elif slot and slot.get("widget"):
                        v=ui.get("widgets_values")
                        if isinstance(v,dict): self.assertEqual(v[key],val)
                        elif isinstance(v,list):
                            names=[x["widget"]["name"] for x in ui["inputs"] if x.get("widget")]
                            self.assertEqual(v[names.index(key)],val)
            self.assertEqual(ns[300]["widgets_values"][0],"ref.png")
            self.assertEqual(ns[303]["widgets_values"][0],"prop.png")
            self.assertEqual(ns[160]["widgets_values"][0],"first.png")
        bare=json.loads(source.read_text())
        self.assertEqual(len(bare["nodes"]),16)
        self.assertEqual(len(bare["links"]),19)
        self.assertEqual(len(json.loads(source.with_name("Stage_6_HQ.json").read_text())["nodes"]),21)
    def test_v21_upgrade_preserves_takes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Project.new(Path(d)/"project")
            p.data["version"]="2.1"
            p.data["scenes"]=[dict(id=1,prompt="A shot",mode="sing",seed=2,take="old.mp4",enhanced="",approved=True,stage5_approved=True,history=[{"take":"earlier.mp4"}])]
            p.data["checked"]=[1]; p.save()
            original=p.path.read_bytes()
            p2=Project(p.path)
            self.assertEqual(p2.data["version"],"2.2")
            self.assertEqual(p2.backup.read_bytes(),original)
            self.assertEqual(p2.scene(1)["take"],"old.mp4")
            self.assertTrue(p2.scene(1)["approved"])
            self.assertEqual(p2.scene(1)["history"],[{"take":"earlier.mp4"}])
            self.assertEqual(p2.data["checked"],[1])
    def test_media_and_mock_api(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); comfy=root/"ComfyUI"; (comfy/"input").mkdir(parents=True); (comfy/"output").mkdir()
            master=root/"master.wav"; run([ff("ffmpeg"),"-y","-v","error","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","2.6",master])
            reference=root/"ref.png"; run([ff("ffmpeg"),"-y","-v","error","-f","lavfi","-i","color=c=red:s=64x64","-frames:v",1,"-threads",1,reference])
            p=Project.new(root/"project"); p.cfg.update(audio=str(master),character=str(reference),comfy_root=str(comfy),target_seconds=1.1)
            p.data["words"]=[{"start":0.1,"end":0.5,"word":"Hello"},{"start":1.4,"end":1.8,"word":"World"}]
            p.plan(); self.assertGreaterEqual(len(p.data["scenes"]),2)
            schema={n["class_type"]:{"input":{"required":{}}} for n in video_graph("x",1,39,768,448,"a.wav",["x.png"],None,"x")[0].values()}
            records={}; submitted=[]
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*a): pass
                def reply(self,x):
                    body=json.dumps(x).encode(); self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
                def do_GET(self):
                    if self.path=="/object_info": self.reply(schema)
                    else: self.reply({self.path.split("/")[-1]:records[self.path.split("/")[-1]]})
                def do_POST(self):
                    data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    g=data["prompt"]; submitted.append(g); frames=g["164"]["inputs"]["length"]; n="take"+str(len(records))
                    clip=comfy/"output"/(n+".mp4")
                    run([ff("ffmpeg"),"-y","-v","error","-f","lavfi","-i","color=c=blue:s=768x448:r=24","-frames:v",frames,"-c:v","libx264","-threads",2,clip])
                    records[n]={"outputs":{"173":{"gifs":[{"filename":clip.name,"subfolder":"","type":"output"}]}},"status":{"completed":True,"status_str":"success"}}
                    self.reply({"prompt_id":n})
            server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                p.cfg["comfy_url"]="http://127.0.0.1:"+str(server.server_port); p.save()
                # Exercise the actual checkbox callback and background batch worker against a simulated HTTP ComfyUI server.
                p.data["checked"]=[s["id"] for s in p.data["scenes"]]
                fixture=test_batch.BatchTests()
                app=fixture.make_app(p)
                with patch("app.messagebox.askyesno",return_value=True):
                    app.batch_checked()
                    events=fixture.results(app)
                self.assertEqual(len([v for k,v in events if k=="shot"]),len(p.data["scenes"]),events)
                for s in p.data["scenes"]:
                    self.assertTrue(Path(s["take"]).is_file())
                    self.assertFalse(s["approved"])
                    # Segment audio duration and sample count match generated duration.
                    audio=comfy/"input"/s["render"]["audio"]; self.assertAlmostEqual(duration(audio),s["frames"]/FPS,places=3)
                    p.approve(s["id"],True)
                p.save(); self.assertEqual(len(submitted),len(p.data["scenes"]))
                first=p.data["scenes"][0]; old=(first["take"],first["seed"]); i=first["id"]
                p.approve(i,True); self.assertTrue(first["approved"])
                p.set_profile("Adult",{"character":str(reference),"character2":str(reference)})
                p.assign_profile([i],"Adult",preserve_takes=True)
                p.render(i,lambda _:None,prepare_only=True)
                exported=sorted((p.folder/"graphs").glob("*_UI.json"))
                self.assertTrue(exported)
                exp=json.loads(exported[-1].read_text())
                self.assertEqual(len([n for n in exp["nodes"] if n["type"]=="LoadImage"]),2)
                p.assign_profile([i],"Adult",preserve_takes=True); self.assertTrue(first["approved"])
                p.render(i,lambda _:None,new_seed=True)
                self.assertEqual(first["seed"],old[1]+1); self.assertNotEqual(first["take"],old[0]); self.assertFalse(first["approved"])
                self.assertTrue(Path(old[0]).is_file())
                previous=next(x for x in p.take_history(i) if x["take"]==old[0])
                p.restore_take(i,previous["history_id"]); self.assertEqual(first["take"],old[0])
                p.approve(i,False); self.assertTrue(first["rejected"])
                p.approve(i,True); self.assertTrue(first["approved"])
                p.data["checked"]=[i]; p.save()
                self.assertEqual(Project(p.path).data["checked"],[i])
                for flag in [False,True]:
                    out=p.montage(lambda _:None,karaoke=flag)
                    streams=media_info(out)["streams"]
                    self.assertEqual((streams[0]["width"],streams[0]["height"]),(1920,1080))
                    self.assertEqual(streams[1]["codec_type"],"audio")
                    self.assertAlmostEqual(duration(out),2.6,delta=.1)
                self.assertIn("\\kf",p.subtitles().read_text())
                p2=Project(p.path); self.assertEqual(len(p2.data["scenes"]),len(p.data["scenes"]))
            finally: server.shutdown(); server.server_close()
if __name__=="__main__": unittest.main(verbosity=2)
