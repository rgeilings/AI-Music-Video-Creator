"""Headless tests of the real batch-button callback and worker."""
import sys, tempfile, queue, threading, time, unittest
from pathlib import Path
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import App

class FakeProject:
    def __init__(self, folder):
        self.folder=Path(folder)
        self.cfg={"comfy_url":"http://127.0.0.1:8188"}
        self.data={"checked":[3,1],"scenes":[dict(id=i,take="",enhanced="",approved=False,render_seconds=None) for i in [1,2,3]]}
        self.calls=[]
    def scene(self,i):
        return next(s for s in self.data["scenes"] if s["id"]==i)
    def render(self,i,log,api,new_seed):
        self.calls.append(i)
        path=self.folder/f"s{i}_new.mp4"
        path.write_bytes(b"mock take")
        self.scene(i).update(take=str(path),approved=False,render_seconds=1.5)

class BatchTests(unittest.TestCase):
    def make_app(self,p):
        a=App.__new__(App); a.root=Mock(); a.project=p; a.busy=False
        a.events=queue.Queue(); a.stop_event=threading.Event()
        a.new_seed=Mock(); a.new_seed.get.return_value=True
        a.task_status=Mock(); a.stop_button=Mock(); a.buttons=[]
        a.save_settings=Mock()
        return a
    def results(self,a):
        events=[]
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            event=a.events.get(timeout=30)
            events.append(event)
            if event[0]=="done": return events
        self.fail("Batchworker did not finish")
    def test_selected_only_timeline_order(self):
        with tempfile.TemporaryDirectory() as d:
            p=FakeProject(d); a=self.make_app(p)
            with patch("app.messagebox.askyesno",return_value=True),patch("app.Comfy") as api:
                a.batch_checked()
                events=self.results(a)
                api.assert_called_once()
            self.assertEqual(p.calls,[1,3])
            self.assertEqual(p.scene(2)["take"],"")
            self.assertEqual([v[0] for k,v in events if k=="shot"],[1,3])
            self.assertEqual([v for k,v in events if k=="batch_queued"],[(1,3)])
            self.assertTrue(all(not p.scene(i)["approved"] for i in [1,3]))
            self.assertIn("2/2 new takes",(Path(d)/"batch_render.log").read_text())
    def test_no_overwriting_when_job_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p=FakeProject(d); a=self.make_app(p)
            old=Path(d)/"old.mp4"; old.write_bytes(b"old")
            p.scene(3).update(take=str(old),approved=True)
            real=p.render
            def render(i,log,api,new_seed):
                if i==3: raise RuntimeError("mock error")
                real(i,log,api,new_seed)
            p.render=render
            with patch("app.messagebox.askyesno",return_value=True),patch("app.Comfy"):
                a.batch_checked(); events=self.results(a)
            self.assertTrue(p.scene(1)["take"])
            self.assertEqual(p.scene(3)["take"],str(old))
            self.assertTrue(p.scene(3)["approved"])
            self.assertIn(("batch_failed",3),events)
            self.assertIn("1/2 takes",(Path(d)/"batch_render.log").read_text())
    def test_cancel_before_start(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.make_app(FakeProject(d))
            with patch("app.messagebox.askyesno",return_value=False),patch("app.Comfy") as api:
                a.batch_checked()
                api.assert_not_called()
            self.assertFalse(a.busy); self.assertFalse(a.project.calls)
    def test_stop_after_current(self):
        with tempfile.TemporaryDirectory() as d:
            p=FakeProject(d); a=self.make_app(p)
            real=p.render
            def render(i,log,api,new_seed):
                real(i,log,api,new_seed); a.stop_event.set()
            p.render=render
            with patch("app.messagebox.askyesno",return_value=True),patch("app.Comfy"):
                a.batch_checked(); self.results(a)
            self.assertEqual(p.calls,[1])
            self.assertIn("1/2 completed",(Path(d)/"batch_render.log").read_text())
if __name__=="__main__": unittest.main(verbosity=2)
