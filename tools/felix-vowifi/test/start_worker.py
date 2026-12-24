# Starts worker.py with a stand-in SIM and without a change of user.
import os, runpy, sys
K = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, K)
class V:
    def __getattr__(self, n): return self
    def __call__(self, *a, **k): return self
import types
gi, rep = types.ModuleType("gi"), types.ModuleType("gi.repository")
rep.Gio, rep.GLib = V(), type("G", (), {"Error": type("E", (Exception,), {}), "Variant": V()})
sys.modules["gi"], sys.modules["gi.repository"] = gi, rep
for k, v in (("IMS_IP", "x"), ("PCSCF", "x"), ("FELIX_IMSI", "1"), ("FELIX_AUDIO_CHOICE", "/x")): os.environ.setdefault(k, v)
import audio, imsreg, power
audio.AS_USER = {"env": dict(os.environ)}
imsreg.sim_aka = lambda rand, autn: {"RES": b"r" * 8, "CK": b"c" * 16, "IK": b"i" * 16}
imsreg.SA_FILE = os.environ["FELIX_AUDIO_CHOICE"] + ".sa"
sys.argv = [K + "/worker.py"] + sys.argv[1:]
runpy.run_path(K + "/worker.py", run_name="__main__")
