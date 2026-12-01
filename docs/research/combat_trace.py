from combat_disasm import *
for lo, hi in [(0xefc090,0xefc110),(0xf133c0,0xf13990),(0xed8b20,0xed8c90),(0x117f830,0x117f8e2)]:
 print(hex(lo))
 for ins in dis(lo,hi):
  if ins.mnemonic=='call' or (lo==0xefc090 and (ins.mnemonic.startswith('j') or ins.mnemonic=='mov')):
   print(hex(ins.address),ins.mnemonic,ins.op_str)
print('RAND SITES')
for m in re.finditer(rb'\xff[\x15\x25](?=....)',b,re.S):
 rva=start+m.start()
 cell=rva+6+struct.unpack_from('<i',b,m.start()+2)[0]
 if I.get(cell) in ('rand','srand'):
  print(hex(rva),hex(owner(rva)),I[cell])
