from combat_disasm import *
for lo,hi in ((0xf166bd,0xf166df),(0xcf81f0,0xcf8232)):
 for i in dis(lo,hi): print(hex(i.address),i.mnemonic,i.op_str)
