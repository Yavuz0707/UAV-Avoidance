import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path
import json
import multiprocessing
import runpy
import time

from gz.msgs10.empty_pb2 import Empty
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.serialized_map_pb2 import SerializedStepMap
from gz.transport13 import Node, NodeOptions
from uav_avoidance.adapters.gazebo_transport import _time_ns
from uav_avoidance.functional_detectors import Ledger
from uav_avoidance.functional_scenarios_v2 import generate

V2=runpy.run_path(str(Path(__file__).with_name('task13-7-verification.py')))
V1=V2['V1']

def values(pose):
    p,q=pose.position,pose.orientation
    return p.x,p.y,p.z,q.x,q.y,q.z,q.w

def trial(job):
    index, count, include_trace = job
    rows=[]
    topic=deque(maxlen=12000)
    spec=generate('s1_static','validation',200009)
    with V2['open_validation'](spec) as (part,path,diag):
        with V1['open_control'](part) as c, closing(Ledger(path)) as ledger:
            opt=NodeOptions()
            opt.partition=part
            node=Node(opt)
            model=c._transport.model
            def callback(message):
                if not message.HasField('header') or not message.header.HasField('stamp'):
                    return
                pose=next((p for p in message.pose if p.id==model.entity_id and p.name=='x3'),None)
                topic.append((_time_ns(message.header.stamp),values(pose) if pose else None))
            path_prefix=c._transport.prefix
            node.subscribe(Pose_V,path_prefix+'/pose/info',callback)
            hover,_=V1['ready'](c,ledger,0)
            for step in range(300 if index==count-1 else 14):
                result=c.control_step((0.,0.,0.,0.),25)
                end=result.after.timestamp.nanoseconds
                ticks=ledger.read(epoch=0,before=result.before,end=result.after)
                last=ticks[-1]
                pose=values(result.observation.pose)
                native=last.position+last.orientation
                if len(rows)<40 and (pose!=native or 7_300_000_000<=end<=7_500_000_000):
                    ok,state = node.request(path_prefix+'/state',Empty(),Empty,SerializedStepMap,1500)
                    payload={}
                    if ok:
                        entity=state.state.entities[model.entity_id]
                        for key,value in entity.components.items():
                            try:
                                parts=value.component.decode("ascii").split()
                                if len(parts) in (6,7):
                                    payload[key]=[float(x) for x in parts]
                            except (ValueError, UnicodeError):
                                pass
                    if len(rows)<40:
                        rows.append({'step':step+1,'time_ns':end,'iteration':result.after.iterations,'paused':result.after.paused,
                                     'topic_count':len(topic),'nearby_topic':[(t,p) for t,p in tuple(topic) if end-12_000_000<=t<=end],
                                     'pose':pose,'native':native,'difference':[a-b for a,b in zip(pose,native)],
                                     'state_stats':[state.stats.iterations,_time_ns(state.stats.sim_time),state.stats.paused] if ok else None,
                                     'state_pose_components':payload,'native_matches':[(tick.time_ns,tick.iteration) for tick in ticks if tick.position+tick.orientation==pose]})
            node.unsubscribe(path_prefix+'/pose/info')
            trace=Path(str(path)+'.trace').read_text().splitlines() if include_trace else []
    return {'index':index,'steps':step+1,'rows':rows,'server':diag,'ecm_trace':trace}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description="Capture topic, paused service, and native journal at matching boundaries")
    parser.add_argument("--runs",type=int,default=6)
    parser.add_argument("--trace",action="store_true")
    args=parser.parse_args()
    jobs=[(i,args.runs,args.trace) for i in range(args.runs)]
    with ProcessPoolExecutor(max_workers=min(6,args.runs),mp_context=multiprocessing.get_context('spawn')) as pool:
        for result in pool.map(trial,jobs):
            print(json.dumps(result),flush=True)
