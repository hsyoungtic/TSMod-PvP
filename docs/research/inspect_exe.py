import bisect,re,struct
from pathlib import Path
import pefile,capstone
p=Path('../TRIANGLE_STRATEGY/Binaries/Win64/TRIANGLE_STRATEGY-Win64-Shipping.exe')
b=p.read_bytes()
pe=pefile.PE(str(p),fast_load=True)
pe.parse_data_directories([3])
s=next(x for x in pe.sections if x.Name.startswith(b'.text'))
code=s.get_data()
starts=[e.struct.BeginAddress for e in pe.DIRECTORY_ENTRY_EXCEPTION]
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64)
targets={}
for name in ('%s%s/SaveGames/%s.sav','%sSaveGames/%s.sav','UserDir=','sq01_battle_01'):
 n=b.find(name.encode('utf-16le'));targets[pe.get_rva_from_offset(n)]=name
for m in re.finditer(rb'[\x48-\x4f]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d](?=....)',code,re.S):
 a=s.VirtualAddress+m.start()
 addr=a+7+struct.unpack_from('<i',code,m.start()+3)[0]
 if addr not in targets: continue
 f=starts[bisect.bisect_right(starts,a)-1]
 print(targets[addr],hex(a),hex(f))
 if 'SaveGames' not in targets[addr]: continue
 for ins in md.disasm(b[pe.get_offset_from_rva(f):pe.get_offset_from_rva(a)+65],f):
  if ins.mnemonic in ('call','lea','jmp') or abs(ins.address-a)<30: print(hex(ins.address),ins.mnemonic,ins.op_str)
