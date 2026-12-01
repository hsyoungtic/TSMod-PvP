from combat_disasm import *
for lo,hi in ((0xf14850,0xf148e0),(0xcce9f0,0xccea20)):
 for i in dis(lo,hi): print(hex(i.address),i.mnemonic,i.op_str)
