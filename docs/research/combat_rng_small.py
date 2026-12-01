from combat_disasm import *
for a in (0xdbc79e,0xdd2640,0xdd30b0,0xd939f3,0xd9462e,0xd824a1,0xd3044a,0xf432e0,0xf30503):
 print('---',hex(a),hex(ranges.get(a,0)))
 for i in dis(a,a+96):
  print(hex(i.address),i.mnemonic,i.op_str,I.get(dest(i),''))
