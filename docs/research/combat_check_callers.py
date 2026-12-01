from combat_disasm import *
wanted={0xdd2640,0xdd30b0,0xf432e0,0xf43620,0xf42430,0xf42980}
for m in re.finditer(rb'\xe8(?=....)',b,re.S):
 i=m.start(); addr=start+i; target=addr+5+struct.unpack_from('<i',b,i+1)[0]
 if target in wanted:
  print(f'{target:08x} <- {addr:08x}  pdata={owner(addr):08x}')
