"""Checkpointed workflows. Each effect consumes its own Core request."""
import time
from . import studio
from .core import digest,identifier,require,text_field


def validate_args(op,a):
    if op=="flow-rollback":
        require(a.keys()=={"name","request"},"exact receipt required")
        identifier(a["request"],"request")
    else:
        require(a.keys()=={"name","steps","scope"} and isinstance(a["steps"],list)
                and 1<=len(a["steps"])<=12 and isinstance(a["scope"],list),"invalid workflow")
        scope=set()
        for step in a["steps"]:
            require(isinstance(step,dict) and step.keys()=={"operation","arguments"} and
                    step["operation"] not in ("flow-create","flow-rollback"),"invalid workflow step")
            studio.validate(step["operation"],step["arguments"])
            scope.update(studio.CATALOG[step["operation"]][1])
        require(sorted(scope)==sorted(a["scope"]),"scope must exactly match planned permissions")
    identifier(a["name"],"workflow name")


def audit(flow,event):
    flow["audit"]=(flow["audit"]+[{"at":int(time.time()),"event":event}])[-128:]


def perform(p,op,a,check,emit):
    name=a["name"]
    with p.transaction():
        check();f=p.get("flows",name)
        if op=="flow-create":
            require(not f,"workflow already exists")
            f=dict(a,state="ready",cursor=0,receipt=None,audit=[],history=[])
            audit(f,"created")
        else:
            require(f and f["state"] in ("completed","paused","cancelled") and f["history"] and f["history"][-1]==a["request"],"only the latest completed workspace step supports rollback")
            r=p.get("requests",a["request"])
            require(r["destination"]=="workspace" and r["state"]=="completed","unsupported rollback")
            workspace=r["content"]["name"]
            require(p.get("workspace_revision",workspace)==r["request_id"],"workspace has changed")
            undo=p.get("workspace_undo",r["request_id"])
            if undo["previous"] is None:p.drop("workspaces",workspace)
            else:p.put("workspaces",workspace,undo["previous"])
            p.put("workspace_revision",workspace,undo["revision"])
            f["history"].pop();f["state"]="rolled_back";audit(f,"rolled back "+r["request_id"])
        p.put("flows",name,f)
    return f


def control(p,cmd,a):
    if cmd=="flow-dry-run":
        validate_args("flow-create",a)
        return {"steps":a["steps"],"permissions":a["scope"],"approvals":len(a["steps"]),"effects":0}
    if cmd=="flow-list":return p.all("flows")
    name=a["name"];f=p.get("flows",name);require(f,"unknown workflow")
    token=f["receipt"]
    if token:
        r=p.get("requests",token)
        if r["state"]=="completed":
            f["history"].append(token);f["cursor"]+=1;f["receipt"]=None
            f["state"]="completed" if f["cursor"]==len(f["steps"]) else "ready"
            audit(f,"completed "+token)
        elif r["state"] not in ("pending","in_progress"):
            f["receipt"]=None;f["state"]="paused";audit(f,r["state"]+" "+token)
    proposal=None
    if cmd=="flow-next" and f["state"]=="ready":
        s=f["steps"][f["cursor"]]
        proposal=studio.plan(p,s["operation"],s["arguments"])
        f["receipt"]=proposal["id"];f["state"]="review";audit(f,"proposed "+proposal["id"])
    elif cmd in ("flow-pause","flow-cancel") and f["state"] not in ("completed","rolled_back","cancelled"):
        if f["receipt"]:
            r=p.get("requests",f["receipt"])
            require(r["state"]=="pending","use emergency stop for running work; reconcile the receipt afterwards")
            studio.cancel(p,f["receipt"]);f["receipt"]=None
        f["state"]="paused" if cmd=="flow-pause" else "cancelled";audit(f,f["state"])
    elif cmd=="flow-resume":
        require(f["state"]=="paused","workflow is not paused")
        f["state"]="ready";audit(f,"resumed")
    else:require(cmd in ("flow-status","flow-next","flow-pause","flow-cancel"),"unknown workflow command")
    p.put("flows",name,f)
    return {"workflow":f,"approval":proposal or (p.get("requests",f["receipt"]) if f["receipt"] else None)}
