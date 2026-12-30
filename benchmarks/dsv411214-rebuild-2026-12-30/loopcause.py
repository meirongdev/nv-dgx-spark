"""Does looped reasoning in the history make the next turn loop? Synthetic agent chat, my own text plus public Zig source.
usage: loopcause.py SRC_DIR OUT.jsonl      arms: full (as the guard leaves it), cut256, one (collapsed to one cycle), clean (no loop)"""
import json,sys,os,time,random,re,subprocess,threading,urllib.request
from concurrent.futures import ThreadPoolExecutor
MODEL,CT=os.environ["MODEL"],os.environ["CONTAINER"]; SRC,OUT=sys.argv[1],sys.argv[2]; PAR=int(os.environ.get("PAR","3")); SEEDS=int(os.environ.get("SEEDS","3")); ARMS=os.environ.get("ARMS","full,cut256,one,clean").split(",")
URL="http://127.0.0.1:8000"
def fn(n,d,p): return {"type":"function","function":{"name":n,"description":d,"parameters":{"type":"object","properties":{k:{"type":"string"} for k in p},"required":p}}}
TOOLS=[fn("read_file","Read a source file",["path"]),fn("run_command","Run a shell command and return its output",["command"]),fn("edit_file","Replace text in a file",["path","old","new"]),fn("finish","Report the result to the user",["summary"])]
SYS="You are a coding agent. Work step by step with the tools. Think before each step, then call exactly one tool."
TASK="The loop guard in this Zig server fires too late. Find where a repeated passage in the reasoning is detected and how the reply is closed, then propose the smallest change that makes the threshold a command-line setting. Read the relevant files first."
THINK=["The user wants the loop guard threshold to be configurable. I should start with the file that defines it.","That file holds the constants. Next I want to see who calls it, so the stream state is the natural place to look.","The stream keeps the index next to its emitted tokens. The command-line parser is where a new flag would go.","Flags are declared in one table and applied in a long if chain. I need to know how the value gets from the parsed arguments to the server configuration.","The server configuration has a field for the guard. Now the code that hands it to the generation settings.","Generation settings copy the flag for every request. I should check how a stopped reply is reported, because the threshold changes when that happens.","The stop module only builds the error. The serve entry point prints a message when an engine lacks the guard, so I will read that part.","Before writing the change I want to see how other integer flags are validated, to follow the same style."]
FILES=sorted(f for f in os.listdir(SRC) if f.endswith(".zig"))
LOOPS=[("Wait, I should check whether the index is reserved before the tokens are published. Let me look at the reserve function again.",),
("Actually, let me think about where the flag is parsed. The table has the name and the kind. The chain sets the value. Then the server configuration copies it. But the engine needs it at stream creation. So I have to follow it from the arguments to the stream. Let me read the stream file once more to be sure.",),
("Hmm, the constant is used in cycleAt and in the test. If I change it to a field, the test has to pass the value. The function takes the index as a pointer, so the field can live in the index. But the index is created with default values in the stream. So the stream has to set it. The stream gets its settings from the spec. The spec is built in the server from the generation settings. The generation settings come from the configuration. So the path is: arguments, configuration, generation settings, spec, stream, index. That is six places. Let me check the spec definition before I write the change.",)]
def call(i,name,args): return {"id":"call_%d"%i,"type":"function","function":{"name":name,"arguments":json.dumps(args)}}
WHY=["Next is %s, because it is imported by the file I just read.","I have not looked at %s yet and it may set the default.","The name in the last file points to %s, so I will open that.","Before I decide, %s should show how the value is passed on.","There could be a second place that checks the period, so I will read %s as well."]
N=int(os.environ.get("NTURNS","8")); THINK=(THINK+[WHY[i%5]%FILES[(i+8)%len(FILES)] for i in range(40)])[:N]
def base():
    m=[{"role":"system","content":SYS},{"role":"user","content":TASK}]
    for i,t in enumerate(THINK):
        f=FILES[i%len(FILES)]; body=open(os.path.join(SRC,f),errors="replace").read()[:int(os.environ.get("FCHARS","17000"))]
        m+=[{"role":"assistant","content":"","reasoning_content":t,"tool_calls":[call(i,"read_file",{"path":"src/"+f})]},{"role":"tool","tool_call_id":"call_%d"%i,"content":body}]
    return m
def turn(arm,v):
    kind,_,times=arm.partition(":"); c=LOOPS[v][0]; words=len(c.split())*1.25; out=[]
    reps={"full":int(1024/words)+2,"cut256":int(256/words)+2,"one":1}.get(kind); leads=["I have read most of the path now. ","That file did not show it either. ","Still not the place I need. "]; ends=["The remaining piece is the spec that carries the settings into the stream.","The value is copied once more here, so one more file is left.","Now I know every place that has to change."]
    for j in range(int(times or 1)):
        k=len(THINK)+j; f=FILES[(k+3)%len(FILES)]; body=open(os.path.join(SRC,f),errors="replace").read()[:4000]
        r=leads[j%3]+(" ".join([c]*reps) if reps else ends[j%3])
        out+=[{"role":"assistant","content":"","reasoning_content":r,"tool_calls":[call(k,"read_file",{"path":"src/"+f})]},{"role":"tool","tool_call_id":"call_%d"%k,"content":body}]
    return out
def post(msgs,seed,maxtok):
    b=json.dumps({"model":MODEL,"messages":msgs,"tools":TOOLS,"max_tokens":maxtok,"seed":seed,**({"temperature":float(os.environ["TEMP"])} if "TEMP" in os.environ else {}),**({"top_p":float(os.environ["TOPP"])} if "TOPP" in os.environ else {})}).encode()
    with urllib.request.urlopen(urllib.request.Request(URL+"/v1/chat/completions",b,{"Content-Type":"application/json"}),timeout=300) as r: return json.load(r)
def others(mine):
    t=urllib.request.urlopen(URL+"/metrics",timeout=5).read().decode(); m=re.search(r"^tensorfold:num_requests_running\S* (\d+)",t,re.M); return int(m[1])-mine[0] if m else 0
mine=[0]; lock=threading.Lock(); B=base()
def one(job):
    arm,v,s=job
    for _ in range(60):
        if others(mine)<=0: break
        time.sleep(1)
    with lock: mine[0]+=1
    try: r=post(B+turn(arm,v),1000*v+s,2600)
    finally:
        with lock: mine[0]-=1
    m=r["choices"][0]["message"]; return dict(arm=arm,v=v,s=s,id=r["id"],finish=r["choices"][0]["finish_reason"],tokens=r["usage"]["completion_tokens"],prompt=r["usage"]["prompt_tokens"],call=bool(m.get("tool_calls")),think=len(m.get("reasoning_content") or ""),same=LOOPS[v][0][:60] in (m.get("reasoning_content") or ""))
since=time.strftime("%Y-%m-%dT%H:%M:%S",time.gmtime())+"Z"
assert json.load(urllib.request.urlopen(URL+"/v1/models"))["data"][0]["id"]==MODEL
t0=time.time(); post(B,1,1); print("warm-up %.1f s"%(time.time()-t0))
jobs=[(a,v,s) for s in range(SEEDS) for v in range(3) for a in ARMS]; random.Random(7).shuffle(jobs)
with ThreadPoolExecutor(PAR) as ex: R=list(ex.map(one,jobs))
time.sleep(.5); log=subprocess.run(["docker","logs","--since",since,CT],capture_output=True,text=True); D={}
for l in (log.stdout+log.stderr).splitlines():
    if "done chatcmpl" in l: d=dict(re.findall(r"(\S+?)=(\S+)",l)); D[re.search(r"done (\S+)",l)[1]]=d
with open(OUT,"w") as f:
    for r in R: d=D.get(r["id"],{}); r.update(loop=d.get("loop"),dec=float(d.get("decode",0)),ttft=float(d.get("ttft",0)),cached=int(d.get("cached",0))); f.write(json.dumps(r)+"\n")
print("%.0f s, prompt %d tokens"%(time.time()-t0,R[0]["prompt"]))
for a in ARMS:
    v=[r for r in R if r["arm"]==a]; print("%-7s next turn looped %2d/%2d | copies the same passage %2d | tokens median %5d | decode s mean %5.1f | tool call %2d/%2d"%(a,sum(bool(r["loop"]) for r in v),len(v),sum(r["same"] for r in v),sorted(r["tokens"] for r in v)[len(v)//2],sum(r["dec"] for r in v)/len(v),sum(r["call"] for r in v),len(v)))
