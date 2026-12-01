import bisect,re,sys,struct
from pathlib import Path
import pefile,capstone
from capstone.x86 import X86_OP_IMM,X86_OP_MEM,X86_REG_RIP
p=Path('../TRIANGLE_STRATEGY/Binaries/Win64/TRIANGLE_STRATEGY-Win64-Shipping.exe')
pe=pefile.PE(str(p),fast_load=True);pe.parse_data_directories([3,1])
sec=next(s for s in pe.sections if s.Name.startswith(b'.text')); b=sec.get_data(); start=sec.VirtualAddress
ranges={e.struct.BeginAddress:e.struct.EndAddress for e in pe.DIRECTORY_ENTRY_EXCEPTION}
starts=sorted(ranges)
I={i.address-pe.OPTIONAL_HEADER.ImageBase:i.name.decode() for l in pe.DIRECTORY_ENTRY_IMPORT for i in l.imports if i.name}
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);md.detail=True
def owner(rva):
 i=bisect.bisect_right(starts,rva)-1
 return starts[i] if i>=0 and rva<ranges[starts[i]] else rva
def dis(addr,end=None):
 return md.disasm(b[addr-start:(end or ranges.get(addr,addr+64))-start],addr)
def dest(ins):
 for o in ins.operands:
  if o.type==X86_OP_IMM: return o.imm
  if o.type==X86_OP_MEM and o.mem.base==X86_REG_RIP: return ins.address+ins.size+o.mem.disp
 return None
if __name__=='__main__':
 for arg in sys.argv[1:]:
  full=arg.endswith('!')
  a=int(arg.rstrip('!'),16)
  print(f'== {a:08x} owner {owner(a):08x} size {ranges.get(a,a)-a:x}')
  for ins in dis(a):
   v=dest(ins)
   if full or ins.mnemonic in ('call','jmp','lea') and (ins.mnemonic!='lea' or v is not None):
    print(f'{ins.address:08x} {ins.mnemonic:7} {ins.op_str:45}', I.get(v,''))
