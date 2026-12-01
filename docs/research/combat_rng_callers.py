from combat_disasm import *
raw=p.read_bytes()
want={0xe08fd0,0xe09af0,0xf432f3,0xf433cd,0xf30503,0xf133c0}
for m in re.finditer(rb'\xe8(?=....)|[\x48-\x4f]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d](?=....)',b,re.S):
 i=m.start(); n=len(m.group())
 target=start+i+n+4+struct.unpack_from('<i',b,i+n)[0]
 if target in want:
  rv=start+i
  decoded=list(dis(rv,rv+n+4))
  if not decoded or decoded[0].mnemonic not in ('call','lea'): continue
  print(hex(target),hex(rv),hex(owner(rv)),decoded[0].mnemonic)
  if decoded[0].mnemonic=='lea':
   for j in range(rv-35,rv-5):
    for k in dis(j,j+7):
     if k.mnemonic!='lea': continue
     val=dest(k)
     if val and val>0x3a00000:
      string=pe.get_data(val,80).split(b'\0')[0]
      if string.isascii() and re.fullmatch(rb'\w{5,70}',string): print('candidate label',string)
for lo,hi in [(0xe08fd0,0xe090b9),(0xe09af0,0xe09bd0),(0xf43365,0xf43470),(0xf30550,0xf305a0)]:
 print('===',hex(lo))
 for ins in dis(lo,hi):
  print(hex(ins.address),ins.mnemonic,ins.op_str,I.get(dest(ins),''))
