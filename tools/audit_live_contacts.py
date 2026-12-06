"""Read-only signal/ROM audit; never modifies the input recording."""
from pathlib import Path
import sys, json, hashlib
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from telemetry import FrameDecoder

ROOT=Path(__file__).resolve().parents[1]
def main():
    decoder=FrameDecoder(); frames=[]; values={a:Counter() for a in (0x4d6,0x485,0x67a,0x67b,0x80)}
    for line in (ROOT/'export/live_validation_31570_25635/match_deltas.jsonl').open(encoding='utf8'):
        ram,wram,t=decoder.decode(json.loads(line))
        own=1 if ram[0x52a]&128 else 2 if ram[0x52b]&128 else 0
        for a in values: values[a][ram[a]]+=1
        vx=int.from_bytes(bytes((ram[0x3f4],ram[0x402])),'little',signed=True)/256
        vy=int.from_bytes(bytes((ram[0x410],ram[0x41e])),'little',signed=True)/256
        xyz=[]
        if wram:
            for i in range(13):
                xyz.append([int.from_bytes(bytes((wram[s+i],wram[l+i],wram[h+i])),'little',signed=True)/256 for s,l,h in ((0x1880,0x18a0,0x18c0),(0x18e0,0x1900,0x1920),(0x1940,0x1960,0x1980))])
        frames.append(dict(t=t,phase=ram[0x5c],owner=own,near1=ram[0x674],near2=ram[0x675],
            dist1=ram[0x676],dist2=ram[0x677],holder=ram[0x4d6],hit=ram[0x485],
            vx=vx,vy=vy,anim=ram[0x80],dirs=[ram[0x67a],ram[0x67b]],xyz=xyz,motions=list(ram[0x459:0x465]),cc=ram[0x5cc]))
    episodes=[]; start=0
    for i in range(1,len(frames)+1):
        if i==len(frames) or frames[i]['owner']!=frames[start]['owner']:
            if frames[start]['owner'] and i<len(frames):
                duration=frames[i]['t']-frames[start]['t']
                if duration<=.15: episodes.append(dict(start=frames[start]['t'],duration=round(duration,3),frames=i-start,owner=frames[start]['owner']))
            start=i
    turns=[]; held_changes=[]; confusion=Counter(); holder_changes=[]; distances=[]
    import math
    for a in frames:
        if a['phase']==0 and a['owner']:
            confusion['held_frames']+=1
            confusion['same_team' if a['holder']%2+1==a['owner'] else 'opposite_team']+=1
            confusion['same_nearest' if a['holder']==a['near'+str(a['owner'])] else 'different_nearest']+=1
            if a['xyz'] and a['holder']<12:
                p,ball=a['xyz'][a['holder']],a['xyz'][12]
                distances.append(math.hypot(p[0]-ball[0],p[1]-ball[1]))
    for a,b in zip(frames,frames[1:]):
        if a['phase']!=0 or b['phase']!=0:continue
        if a['holder']!=b['holder']:
            new=b['holder']; distance=None
            if b['xyz'] and new<12:
                distance=round(math.hypot(b['xyz'][new][0]-b['xyz'][12][0],b['xyz'][new][1]-b['xyz'][12][1]),2)
            holder_changes.append(dict(t=b['t'],before=a['holder'],after=new,owner=b['owner'],distance=distance,
                speed_change=round(math.hypot(b['vx']-a['vx'],b['vy']-a['vy']),3),motion=b['motions'][new] if new<12 else None))
        if a['owner']==b['owner']!=0:
            k='near'+str(a['owner'])
            if a[k]!=b[k]:held_changes.append(dict(t=b['t'],owner=b['owner'],before=a[k],after=b[k]))
        if a['owner']==b['owner']==0 and a['vx']*b['vx']<0 and abs(a['vx'])>=2 and abs(b['vx'])>=2:
            turns.append(dict(before=a,after=b))
    rom=(ROOT/'rom/Goal 3 NST [T358].nes').read_bytes()
    refs={}
    for address in (0x4d6,0x485,0x67a,0x67b,0x52a):
        hits=[]
        for op in (0x8d,0x9d,0x99,0xad,0xbd,0xb9):
            pattern=bytes((op,address&255,address>>8)); start=16
            while (start:=rom.find(pattern,start))>=0:
                hits.append(dict(offset=hex(start),op=hex(op),context=rom[max(16,start-8):start+15].hex(' ')))
                start+=1
        refs[hex(address)]=hits
    result=dict(frame_count=len(frames),start=frames[0]['t'],end=frames[-1]['t'],
        sample_gap_counts=Counter(round(b['t']-a['t'],3) for a,b in zip(frames,frames[1:])),
        values={hex(a):dict(c) for a,c in values.items()},short_possession=episodes,
        held_nearest_changes=held_changes,free_ball_x_reversals=turns,
        holder_confusion=dict(confusion),holder_changes=holder_changes,
        rom_sha256=hashlib.sha256(rom).hexdigest(),rom_header=rom[:16].hex(' '),rom_refs=refs)
    out=ROOT/'export/live_contact_audit.json';out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print('frames',len(frames),'span',result['start'],result['end'])
    print('short possession',len(episodes),episodes[:12]);print('held nearest changes',len(held_changes),held_changes[:12]); print('free reversals',len(turns))
    print('values',{hex(a):c.most_common(8) for a,c in values.items()})
    print('refs',{k:len(v) for k,v in refs.items()});print('output',out)
    print('holder confusion',dict(confusion)); print('holder changes',len(holder_changes),'near-and-speed', [x for x in holder_changes if x['distance'] is not None and x['distance']<=32 and x['speed_change']>=1][:25])
    distances.sort();print('held distance quantiles',[(q,distances[min(len(distances)-1,int(len(distances)*q))]) for q in (.5,.9,.99,1)])
    print('05CC matches',[(a,b,Counter(f['cc'] for f in frames if a<=f['t']<=b)) for a,b in ((90,222),(238,493),(569,781))])
if __name__=='__main__':main()
