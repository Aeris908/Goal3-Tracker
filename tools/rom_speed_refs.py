from pathlib import Path
r=(Path(__file__).resolve().parents[1]/'rom/Goal 3 NST [T358].nes').read_bytes()
for pattern in ('8d f4 03','9d e8 03','8d 02 04','13 02 ed fd'):
    p=bytes.fromhex(pattern);s=16;hits=[]
    while (s:=r.find(p,s))>=0:
        hits.append(s);s+=1
    print(pattern,len(hits))
    for i in hits[:35]:print(hex(i),r[max(16,i-22):i+27].hex(' '))
