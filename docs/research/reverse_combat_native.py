import re,struct,bisect
from pathlib import Path
import pefile,capstone
p=Path('../TRIANGLE_STRATEGY/Binaries/Win64/TRIANGLE_STRATEGY-Win64-Shipping.exe')
pe=pefile.PE(str(p),fast_load=True);pe.parse_data_directories([3,1])
data=p.read_bytes()
text=next(s for s in pe.sections if s.Name.startswith(b'.text'));code=text.get_data();base=text.VirtualAddress
ranges={x.struct.BeginAddress:x.struct.EndAddress for x in pe.DIRECTORY_ENTRY_EXCEPTION}
starts=sorted(ranges)
cs=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);cs.detail=True
names='DrawDamageEvaluation OutputBattleHitRateLog ApplyCriticalHitCorrectParam RemoveCriticalHitCorrectParam EventApplyDamage ApplyDamage GetDamageInfo GetMissDamageInfo GetDefenderInfo CheckAttackType ChangeBattleUnitAttackMode PlaySequenceForBattle UpdateEvaluationInfo SetRandomStreamSeed GetRandomSeedOffset SetRandomSeedOffset ApplyDamageThunderPropagation AddHP PlayCounterSequence PlayPursuitSequence IsAcquiredAbility'.split()
targets={}
for name in names:
 for enc in ('ascii','utf-16le'):
  raw=name.encode(enc); term=b'\0' if enc=='ascii' else b'\0\0'
  for m in re.finditer(re.escape(raw+term),data):
   if enc=='ascii' and m.start() and chr(data[m.start()-1]) in '_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz':continue
   try: targets[pe.get_rva_from_offset(m.start())]=(name,enc)
   except pefile.PEFormatError: pass
def dis(rva,n):
 if not base<=rva<base+len(code):return []
 return list(cs.disasm(code[rva-base:rva-base+n],rva))
def rip(ins):
 from capstone.x86 import X86_OP_MEM,X86_REG_RIP
 return [ins.address+ins.size+arg.mem.disp for arg in ins.operands if arg.type==X86_OP_MEM and arg.mem.base==X86_REG_RIP]
refs={}
for m in re.finditer(rb'[\x48-\x4f]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d](?=....)',code,re.S):
 a=base+m.start(); addr=a+7+struct.unpack_from('<i',code,m.start()+3)[0]
 if addr in targets:refs.setdefault(addr,[]).append(a)
for addr, (name,enc) in sorted(targets.items(),key=lambda el:el[1]):
 if not refs.get(addr): continue
 for ref in refs[addr]:
  owner=starts[bisect.bisect_right(starts,ref)-1]
  nxt=[f'{v:x}' for ins in dis(ref,36) if ins.mnemonic=='lea' for v in rip(ins) if base<=v<base+len(code)]
  print(name,enc,hex(addr),hex(ref),hex(owner),'wrapper',','.join(nxt))
imports={}
for lib in pe.DIRECTORY_ENTRY_IMPORT:
 for item in lib.imports:
  if item.name:imports[item.address-pe.OPTIONAL_HEADER.ImageBase]=item.name.decode()
print('RNG imports:',[(hex(k),v) for k,v in imports.items() if re.search(r'rand|random',v,re.I)])
