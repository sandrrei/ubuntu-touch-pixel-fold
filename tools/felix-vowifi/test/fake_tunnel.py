import os, sys, time
R = os.environ["FELIX_RUN"]
a = sys.argv[1:]
assert a == ["-d", "192.0.2.1", "-s", "10.0.0.5", "-a", "ims", "-M", "268", "-N", "006", "-m", "ofono", "-n", "ims"], a
print("IMSI is 268060000000001. and imei:35000000-000000-0", flush=True)
if os.path.exists(R + "/refuse"): sys.exit(3)
if os.path.exists(R + "/slow"): time.sleep(4)
open(R + "/netns", "w").close()
open(os.environ["FELIX_ENV_FILE"], "w").write("IMS_IP=127.0.0.1\nPCSCF=127.0.0.2\n")
sys.stdin.readline(); print("=== tunnel closed politely", flush=True)
