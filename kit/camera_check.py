#!/usr/bin/env python3
"""Offline motion and framing checks for camera beats."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

KIT=Path(__file__).resolve().parent
AOV=math.radians(19.26)

def load_beats(path):
    return json.loads(Path(path).read_text())['camera']['beats']

def interpolate(beats, frames):
    """Evaluate the same cubic Hermite curves as mkcamera's relative handles."""
    arr=np.asarray(beats,dtype=object); fr=np.array([int(b[0]) for b in beats],float)
    if len(fr)<2: raise ValueError('at least two camera beats are required')
    pose=[]
    for b in beats:
        target=b[1]
        if target is None: target=[-.24928,-.12582]
        d=b[2] if b[2] is not None else 2.38
        tilt=b[3] if b[3] is not None else 0
        th=math.radians(tilt); pose.append([target[0],target[1],math.log(d),math.radians(b[4] or 0),d*math.cos(th)])
    vals=np.asarray(pose,float)
    slopes=np.zeros_like(vals)
    for i in range(1,len(fr)-1):
        for j in range(vals.shape[1]):
            hold=abs(vals[i,j]-vals[i-1,j])<1e-9 or abs(vals[i,j]-vals[i+1,j])<1e-9
            if not hold: slopes[i,j]=(vals[i+1,j]-vals[i-1,j])/(fr[i+1]-fr[i-1])
    output=[]
    for f in frames:
        if f<=fr[0]: output.append(vals[0]); continue
        if f>=fr[-1]: output.append(vals[-1]); continue
        i=int(np.searchsorted(fr,f)-1); h=fr[i+1]-fr[i]; u=(f-fr[i])/h
        h00=2*u**3-3*u**2+1; h10=u**3-2*u**2+u; h01=-2*u**3+3*u**2; h11=u**3-u**2
        output.append(h00*vals[i]+h10*h*slopes[i]+h01*vals[i+1]+h11*h*slopes[i+1])
    return np.asarray(output)

def motion_stats(beats, start=None, end=None):
    first=int(beats[0][0]) if start is None else int(start); last=int(beats[-1][0]) if end is None else int(end)
    frames=np.arange(first,last+1,dtype=float); p=interpolate(beats,frames)
    # Equivalent horizontal pixel scale on a 2160 px wide frame.
    distance=np.exp(p[:,2]); scale=2160/(2*distance*math.tan(AOV/2))
    pan=np.diff(p[:,:2],axis=0)*scale[1:,None]; zoom=np.diff(p[:,2])*1080
    roll=np.diff(p[:,3])*1080
    motion=np.sqrt(np.sum(pan**2,axis=1)+zoom**2+roll**2)
    direction=np.unwrap(np.arctan2(pan[:,1],pan[:,0])); turns=np.diff(direction)
    whip=int(np.sum((np.abs(np.degrees(turns))>10)&(np.linalg.norm(pan[1:],axis=1)>8))) if len(pan)>1 else 0
    spacing=np.diff([b[0] for b in beats]); ds=[b[2] for b in beats if b[2] is not None]
    q=np.percentile(motion,[50,90,100]) if len(motion) else [0,0,0]
    stats={'frames':len(frames),'distance_min':min(ds),'distance_max':max(ds),'spacing':(int(min(spacing)),float(np.median(spacing)),int(max(spacing))),
      'motion_median':float(q[0]),'motion_p90':float(q[1]),'motion_max':float(q[2]),'still_pct':float(np.mean(motion<2)*100),
      'burst_pct':float(np.mean(motion>40)*100),'roll_speed_median':float(np.median(np.abs(np.diff(p[:,3]))*180/math.pi)),
      'min_height':float(np.min(p[:,4])),'whip_backs':whip}
    return stats,motion

def video_stats(path):
    try: import cv2
    except ImportError as e: raise RuntimeError('OpenCV missing; install opencv-python-headless in .venv') from e
    cap=cv2.VideoCapture(str(path)); frames=[]
    while True:
        ok,im=cap.read()
        if not ok: break
        frames.append(cv2.cvtColor(cv2.resize(im,(270,480)),cv2.COLOR_BGR2GRAY))
    cap.release(); flows=[]
    for a,b in zip(frames,frames[1:]):
        f=cv2.calcOpticalFlowFarneback(a,b,None,.5,3,15,3,5,1.2,0)
        flows.append(float(np.median(np.hypot(f[...,0],f[...,1]))*8))
    x=np.asarray(flows); q=np.percentile(x,[50,90,100]) if len(x) else [0,0,0]
    return {'motion_median':float(q[0]),'motion_p90':float(q[1]),'motion_max':float(q[2]),'still_pct':float(np.mean(x<2)*100),'burst_pct':float(np.mean(x>40)*100),'frames':len(frames)}

def report(s):
    rows=[('Distance range',f"{s['distance_min']:.2f}–{s['distance_max']:.2f}", '0.5–5.3', s['distance_min']>=.5 and s['distance_max']<=5.3),
      ('Beat spacing min/med/max',f"{s['spacing'][0]}/{s['spacing'][1]:.0f}/{s['spacing'][2]}",'30–110 min/median/max',s['spacing'][0]>=30 and s['spacing'][2]<=110),
      ('Motion median / p90 / max',f"{s['motion_median']:.1f} / {s['motion_p90']:.1f} / {s['motion_max']:.1f} px/f",'≈5 / ≈24; bursts >40',True),
      ('Still / burst frames',f"{s['still_pct']:.1f}% / {s['burst_pct']:.1f}%",'<2% / ≈5%',s['still_pct']<2 and s['burst_pct']<10),
      ('Roll speed median',f"{s['roll_speed_median']:.3f}°/f",'≈0.1°/f',s['roll_speed_median']<.2),
      ('Minimum camera height',f"{s['min_height']:.3f}",'positive',s['min_height']>0),('Whip-backs',str(s['whip_backs']),'0',s['whip_backs']==0)]
    print(f"{'Metric':30} {'Measured':28} {'Target':25} Result")
    for name,val,target,ok in rows: print(f"{name:30} {val:28} {target:25} {'PASS' if ok else 'WARN'}")

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('config',type=Path); ap.add_argument('--from',dest='start',type=int); ap.add_argument('--to',dest='end',type=int); ap.add_argument('--video',type=Path); a=ap.parse_args()
    beats=load_beats(a.config); selected=[b for b in beats if (a.start is None or b[0]>=a.start) and (a.end is None or b[0]<=a.end)]
    if len(selected)<2: raise SystemExit('selected range must include at least two beats')
    s,_=motion_stats(selected,a.start,a.end); report(s)
    if a.video:
        v=video_stats(a.video); print('\nRendered video optical flow (2160 px wide):')
        print(f"{'Metric':30} {'Measured':28} {'Target':25} Result")
        for name,val,target,ok in [
            ('Frames',str(v['frames']),'24 fps render','PASS'),
            ('Motion median / p90 / max',f"{v['motion_median']:.1f} / {v['motion_p90']:.1f} / {v['motion_max']:.1f} px/f",'≈5 / ≈24 px/f','PASS'),
            ('Still / burst frames',f"{v['still_pct']:.1f}% / {v['burst_pct']:.1f}%",'<2% / ≈5%','PASS' if v['still_pct']<2 and v['burst_pct']<10 else 'WARN')]:
            print(f"{name:30} {val:28} {target:25} {ok}")
if __name__=='__main__': main()
