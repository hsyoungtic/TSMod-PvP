from combat_disasm import *
raw=p.read_bytes()
for lo,hi in [(0xf13486,0xf13700),(0xefc0bd,0xefc10a)]:
 for ins in dis(lo,hi):
  if lo==0xf13486 and not 0xf135f0<=ins.address<0xf136bd:continue
  value=dest(ins)
  if ins.mnemonic=='lea' and value and value>=0x3a00000:
   data=pe.get_data(value,150)
   def preview(enc):
    return data.decode(enc,errors='replace').split('\0',1)[0]
   print(hex(ins.address),ins.mnemonic,ins.op_str,[(enc,preview(enc)[:70]) for enc in ('ascii','utf-16le')])
  else: print(hex(ins.address),ins.mnemonic,ins.op_str,I.get(value,''))
print('== candidate strings ==')
for enc, text_ in [('ascii',raw.decode('latin-1')),('wide',raw.decode('utf-16le',errors='replace'))]:
 for m in re.finditer(r'[ -~]{6,120}',text_):
  v=m.group()
  if re.search(r'DamageEvaluation|BattleHitRateLog|DecideHit|CriticalHit|CalculateDamage|EventApplyDamage|DamageRandom',v,re.I):
   print(enc,hex(m.start()*(2 if enc=='wide' else 1)),v[:120])
