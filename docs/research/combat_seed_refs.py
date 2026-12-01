from combat_disasm import *
for i in dis(0xf13486,0xf13546):
 print(hex(i.address),i.mnemonic,i.op_str)
print('mult',struct.unpack('<f',pe.get_data(0xf13652+0x2d635da,4)))
for const in (196314165,907633515):
 print('constexpr',const)
 for m in re.finditer(re.escape(struct.pack('<I',const)),b):
  a=start+m.start()
  if 0xc00000<a<0x1180000: print(hex(a),hex(owner(a)))
print('potential f1365b field uses, combat region')
for m in re.finditer(rb'[\x48-\x4f]?[\x8b\x89\x8d][\x80-\xbf]\xe8\x03\x00\x00', b[0xc00000-start:0x1180000-start]):
 a=0xc00000+m.start()
 if owner(a)!=a:
  if 0xd00000<a<0xf50000: print(hex(a),hex(owner(a)))
