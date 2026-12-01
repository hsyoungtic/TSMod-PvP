import csv, json, re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

revision = "e7eabf02ae6362aaeda6d69fb31c83c421207bc5"
raw = f"https://raw.githubusercontent.com/tmoneymcgetbunz/TSMod/{revision}/characters"
source = f"https://github.com/tmoneymcgetbunz/TSMod/blob/{revision}/characters"
def read(name):
    with urlopen(f"{raw}/{name}.md", timeout=10) as response:
        return response.read().decode("utf-8")
index=read("README")
names=re.findall(r"\[\w+\]\(([A-Za-z]+)\.md\)", index)
assert len(names)==len(set(names))==20, names
patterns = {
    "移动与本回合历史": r"when moving|not moving|move and use commands twice|only move once|gain the use of|act twice|after moving|squares or more",
    "行动队列与触发时机": r"next turn|end of your turn|at the start|delay (?:their|the) turn|turn to directly after|completes? \d+ turn|stop everyone|stop all enemies|cannot act|taking any actions|for 1 turn\(s\)",
    "当前HP、TP或资源": r"\bTP\b|\bHP\b|\bgold\b|damage for a selected ally|purse",
    "状态、时限或免疫": r"regen|resist|resistance|immun|invincib|status ailment|for \d+ turns?|poison|put them to sleep|immobili|silenc|fury|blind|tempt|paraly|infuriat|(?:raise|lower|decreas)\w* .*?(?:strength|attack|defense|luck|speed|movement)",
    "反击与伤害触发": r"counterattack|upon taking|each enemy hit|when HP|damage for a selected ally|after.*explodes",
    "位置、朝向或地图状态": r"knock .*? back|jump to|jumping|draw in|direction|height|higher .* above|within \d+ squares|square|obstacle|ground|water|icy|(?:fire|ice).*blown|cone|front3|straight line",
    "出战成员或实体": r"summon|isn't deployed|fall in battle|swap an ally|hierophant",
}
def classify(name, effect, area):
    data = f"{name} {effect} {area}"
    tags=[label for label, pattern in patterns.items() if re.search(pattern,data,re.I)]
    return "; ".join(tags or ["静态数值或一次性效果，仍需验证执行"])
rows=[]
with ThreadPoolExecutor(max_workers=8) as pool:
    pages=list(pool.map(read,names))
for name, page in zip(names,pages):
    weapon=re.search(r"^\*\*(.+?)\*\* \(([^\n]*)\): (.+)$",page,re.M)
    assert weapon,name
    ability,area,effect=weapon.groups()
    rows.append((name, "武器技能", ability, classify(ability,effect,area), f"{source}/{name}.md#weapon-skill"))
    section=page.split("## Moves",1)[1].split("## Weapon and upgrade tree",1)
    for row in section[0].splitlines():
        if not re.match(r"^\| \d+ \|",row): continue
        _, _, _, ability, role, _, area, effect, _=map(str.strip,row.split("|"))
        rows.append((name,role,ability,classify(ability,effect,area),f"{source}/{name}.md#moves"))
    for row in section[1].split("## Stats",1)[0].splitlines():
        if not row.startswith("|") or row.startswith(("|---","| Weapon |")): continue
        _, _, _, ability, _, effect, _=map(str.strip,row.split("|"))
        if "(weapon skill)" in ability: continue
        rows.append((name,"武器升级节点",ability,classify(ability,effect,""),f"{source}/{name}.md#weapon-and-upgrade-tree"))
out=Path("mods/title_pvp/upstream-skill-audit.csv")
with out.open("w",encoding="utf-8-sig",newline="") as file:
    writer=csv.writer(file)
    writer.writerow(("角色","类型","技能或节点","按说明识别的依赖","来源"))
    writer.writerows(rows)
print(Counter(row[1] for row in rows))
print("total",len(rows),"characters",len(names))
print({tag:sum(tag in row[3] for row in rows if row[1]!="武器升级节点") for tag in patterns})
