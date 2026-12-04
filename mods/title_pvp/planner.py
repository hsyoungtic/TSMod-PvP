"""Two-player title PvP deployment editor for the Windows test build."""
import argparse
import json
from pathlib import Path
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

from match_rules import MAX_BATTLE_FUNDS, game_profile, team_limit, validate_match

DIRECTORY = Path(__file__).resolve().parent
LAB_EXPORT = DIRECTORY.parent / "pvp_lab/title-pvp/runtime/TRIANGLE_STRATEGY/Binaries/Win64"
BACKGROUND = "#171b20"
PANEL = "#232a31"
TEXT = "#eae2d3"
GOLD = "#e4c080"
MUTED = "#a5adb2"
SIDE_COLORS = ("#32607b", "#883f34")
SIDE_TEXT = ("#a2d9f2", "#ffc3ae")
FONT = "Microsoft YaHei UI"
FACING = {"北": "north", "东": "east", "南": "south", "西": "west"}
ARROWS = {"north": "↑", "east": "→", "south": "↓", "west": "←"}
PARSEC_HOSTING = "https://support.parsec.app/hc/en-us/articles/32381747079572-Hosting-and-Permissions"


class Planner:
    def __init__(self, root, rules, matches_dir=None):
        self.root, self.rules = root, rules
        self.matches_dir = Path(matches_dir) if matches_dir else DIRECTORY / "matches"
        self.teams = [[], []]
        self.arenas = {arena["name"]: key for key, arena in rules["arenas"].items()}
        self.arena = tk.StringVar(value=next(iter(self.arenas.values())))
        self.arena_name = tk.StringVar(value=next(iter(self.arenas)))
        self.side = tk.IntVar(value=0)
        self.unit = tk.StringVar(value=next(iter(rules["units"])))
        self.kind = tk.StringVar(value="全部")
        self.facing = tk.StringVar(value="东")
        self.move = None
        self.hit = {}
        self.hover = None
        self.status = tk.StringVar(value="选择玩家和单位，再点击可部署格。")
        root.title("三角战略 · 对战布阵")
        root.configure(background=BACKGROUND)
        root.minsize(900, 650)
        root.geometry("1080x740")
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)
        self.style()

        header = ttk.Frame(root, padding=(22, 15))
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(header, text="对战布阵", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text="导出对局", command=self.export, style="Gold.TButton").pack(side="right")
        ttk.Button(header, text="存入对局库", command=self.store).pack(side="right", padx=(8, 0))
        ttk.Button(header, text="打开对局", command=self.load).pack(side="right", padx=(8, 0))
        ttk.Button(header, text="远程共玩", command=self.remote_play).pack(side="right", padx=8)
        picker = ttk.Combobox(header, textvariable=self.arena_name, values=tuple(self.arenas),
                              state="readonly", width=16)
        picker.pack(side="right", padx=(8, 18))
        picker.bind("<<ComboboxSelected>>", lambda event: self.change_map())
        ttk.Label(header, text="战场").pack(side="right")

        catalog = ttk.Frame(root, padding=12, style="Panel.TFrame")
        catalog.grid(row=1, column=0, rowspan=2, sticky="nsew", padx=(20, 12), pady=(0, 8))
        catalog.rowconfigure(2, weight=1)
        catalog.columnconfigure(0, weight=1)
        ttk.Label(catalog, text="单位目录", style="Panel.TLabel").grid(sticky="w", pady=(0, 8))
        filter_box = ttk.Combobox(catalog, textvariable=self.kind, values=("全部", "英雄", "小兵"),
                                 state="readonly", width=23)
        filter_box.grid(sticky="ew", pady=(0, 8))
        filter_box.bind("<<ComboboxSelected>>", lambda event: self.populate_catalog())
        self.catalog = ttk.Treeview(catalog, columns=("name", "cost"), show="headings",
                                    selectmode="browse", height=12)
        self.catalog.heading("name", text="单位")
        self.catalog.heading("cost", text="金币")
        self.catalog.column("name", width=114, minwidth=90)
        self.catalog.column("cost", width=54, minwidth=50, anchor="e")
        self.catalog.grid(row=2, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(catalog, orient="vertical", command=self.catalog.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        self.catalog.configure(yscrollcommand=scroll.set)
        self.catalog.bind("<<TreeviewSelect>>", self.select_unit)
        self.unit_info = tk.StringVar()
        ttk.Label(catalog, textvariable=self.unit_info, style="Panel.TLabel").grid(sticky="w", pady=(10, 0))
        self.populate_catalog()
        ttk.Label(catalog, text="新单位朝向", style="Panel.TLabel").grid(sticky="w", pady=(10, 3))
        ttk.Combobox(catalog, textvariable=self.facing, values=tuple(FACING),
                     state="readonly", width=6).grid(sticky="w")

        self.canvas = tk.Canvas(root, background="#11171c", highlightthickness=1,
                                highlightbackground="#3b464e")
        self.canvas.grid(row=1, column=1, sticky="nsew", padx=(0, 20), pady=(0, 10))
        self.canvas.bind("<Configure>", lambda event: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Motion>", self.point)
        self.canvas.bind("<Leave>", lambda event: self.set_hover(None))

        roster = ttk.Frame(root)
        roster.grid(row=2, column=1, sticky="ew", padx=(0, 20))
        self.lists, self.balance = [], []
        self.battle_funds = [tk.StringVar(), tk.StringVar()]
        for side in range(2):
            roster.columnconfigure(side, weight=1, uniform="teams")
            frame = ttk.Frame(roster, padding=10, style="Panel.TFrame")
            frame.grid(row=0, column=side, sticky="ew", padx=(0, 5) if side == 0 else (5, 0))
            top = ttk.Frame(frame, style="Panel.TFrame")
            top.pack(fill="x")
            ttk.Radiobutton(top, text=f"玩家 {side + 1}", value=side, variable=self.side,
                            style=f"Side{side}.TRadiobutton", command=self.cancel_move).pack(side="left")
            label = tk.Label(top, fg=SIDE_TEXT[side], bg=PANEL, font=(FONT, 10))
            label.pack(side="right")
            self.balance.append(label)
            funds = ttk.Frame(frame, style="Panel.TFrame")
            funds.pack(fill="x", pady=(5, 0))
            ttk.Label(funds, text="起始战斗余额", style="Panel.TLabel").pack(side="left")
            ttk.Spinbox(funds, from_=0, to=MAX_BATTLE_FUNDS, width=9,
                        textvariable=self.battle_funds[side]).pack(side="right")
            listing = tk.Listbox(frame, height=3, exportselection=False, background=BACKGROUND,
                                 foreground=TEXT, selectbackground=SIDE_COLORS[side],
                                 selectforeground=TEXT, highlightthickness=0, borderwidth=0,
                                 font=(FONT, 10), activestyle="none")
            listing.pack(fill="x", pady=6)
            listing.bind("<Double-1>", lambda event, s=side: self.pick_move(s))
            self.lists.append(listing)
            actions = ttk.Frame(frame, style="Panel.TFrame")
            actions.pack(fill="x")
            ttk.Button(actions, text="移动", command=lambda s=side: self.pick_move(s)).pack(side="left")
            ttk.Button(actions, text="应用朝向", command=lambda s=side: self.apply_facing(s)).pack(
                side="left", padx=6)
            ttk.Button(actions, text="退款", command=lambda s=side: self.remove(s)).pack(side="left", padx=6)

        ttk.Label(root, textvariable=self.status, style="Status.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w", padx=22, pady=(5, 12))
        self.refresh()

    def style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BACKGROUND, foreground=TEXT, font=(FONT, 10),
                        bordercolor="#46525a", lightcolor=PANEL, darkcolor=PANEL,
                        selectbackground="#344b59", selectforeground=TEXT)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Panel.TLabel", background=PANEL)
        style.configure("Title.TLabel", foreground=GOLD, font=(FONT, 21, "bold"))
        style.configure("Status.TLabel", foreground=MUTED)
        style.configure("TButton", background=PANEL, padding=(8, 4))
        style.configure("Gold.TButton", background=GOLD, foreground=BACKGROUND, padding=(14, 6))
        style.map("Gold.TButton", background=[("active", "#f5d99e")])
        style.map("TButton", background=[("active", "#3a464e")])
        style.configure("TCombobox", fieldbackground=PANEL, arrowcolor=GOLD, padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)],
                  foreground=[("readonly", TEXT)])
        style.configure("Treeview", background=BACKGROUND, fieldbackground=BACKGROUND, rowheight=29)
        style.configure("Treeview.Heading", background=PANEL, foreground=GOLD)
        style.map("Treeview.Heading", background=[("active", PANEL)])
        for side, color in enumerate(SIDE_TEXT):
            name = f"Side{side}.TRadiobutton"
            style.configure(name, background=PANEL, foreground=color, indicatorcolor=BACKGROUND)
            style.map(name, background=[("active", PANEL)],
                      indicatorcolor=[("selected", SIDE_COLORS[side])])

    def populate_catalog(self):
        self.catalog.delete(*self.catalog.get_children())
        kind = {"英雄": "hero", "小兵": "soldier"}.get(self.kind.get())
        for key, unit in self.rules["units"].items():
            if kind is None or unit["kind"] == kind:
                self.catalog.insert("", "end", iid=key, values=(unit["name"], unit["price"]))
        current = self.unit.get()
        if not self.catalog.exists(current):
            current = self.catalog.get_children()[0]
        self.catalog.selection_set(current)
        self.catalog.see(current)
        self.select_unit()

    def select_unit(self, event=None):
        selection = self.catalog.selection()
        if selection:
            key = selection[0]
            self.unit.set(key)
            unit = self.rules["units"][key]
            self.unit_info.set(f'{unit["name"]}　等级 {unit["level"]}')
            self.cancel_move()

    def cancel_move(self):
        self.move = None
        self.status.set("点击空格购买并部署所选兵种。")

    def change_map(self):
        selected = self.arenas[self.arena_name.get()]
        if selected == self.arena.get():
            return
        self.arena.set(selected)
        self.hover = None
        self.teams = [[dict(slot, cell=None) for slot in team] for team in self.teams]
        self.cancel_move()
        self.status.set("地图已更换。选中未部署的单位，点「移动」后选择新格。")
        self.refresh()

    def pick_move(self, side):
        selection = self.lists[side].curselection()
        if selection:
            self.move = (side, selection[0])
            self.side.set(side)
            self.status.set("点击空格移动所选单位，金币保持不变。")

    def apply_facing(self, side):
        selection = self.lists[side].curselection()
        if selection:
            self.teams[side][selection[0]]["facing"] = FACING[self.facing.get()]
            self.refresh()
            self.lists[side].selection_set(selection[0])

    def remove(self, side):
        selection = self.lists[side].curselection()
        if selection:
            self.teams[side].pop(selection[0])
            self.cancel_move()
            self.refresh()

    def refresh(self):
        for side, team in enumerate(self.teams):
            listing = self.lists[side]
            listing.delete(0, "end")
            spent = 0
            for slot in team:
                unit = self.rules["units"][slot["unit"]]
                spent += unit["price"]
                listing.insert("end", f'{unit["name"]}  {ARROWS[slot["facing"]]}  {slot["cell"] or "未部署"}')
            limit = team_limit(self.rules, self.arena.get(), side)
            self.balance[side].configure(text=f'{len(team)}/{limit} 人 · {self.rules["budget"] - spent:,} 金币')
        self.draw()

    def draw(self):
        self.canvas.delete("all")
        self.hit = {}
        zones = self.rules["maps"][self.arena.get()]
        self.zone_owner = {key: side for side, zone in enumerate(zones) for key in zone}
        cells = {key: tuple(map(int, key.split(":"))) for key in self.zone_owner}
        xs, ys = zip(*cells.values())
        left, top = min(xs), min(ys)
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        columns, rows = max(xs) - left + 1, max(ys) - top + 1
        size = min(82, (width - 42) / columns, (height - 42) / rows)
        if size < 8:
            return
        x_start, y_start = (width - columns * size) / 2, (height - rows * size) / 2
        owners = {slot["cell"]: slot for side, team in enumerate(self.teams)
                  for slot in team if slot["cell"] is not None}
        for key, (x, y) in cells.items():
            x0, y0 = x_start + (x - left) * size, y_start + (y - top) * size
            occupant = owners.get(key)
            side = self.zone_owner[key]
            color = SIDE_COLORS[side] if occupant else ("#243b49", "#432d2a")[side]
            box = x0, y0, x0 + size - 3, y0 + size - 3
            self.hit[key] = box
            self.canvas.create_rectangle(*box, fill=color, outline=GOLD if self.hover == key else "#46565f")
            if size >= 26:
                label = ARROWS[occupant["facing"]] if occupant else key.replace(":", "·")
                self.canvas.create_text(x0 + (size - 3) / 2, y0 + (size - 3) / 2, text=label,
                                        fill=TEXT if occupant else MUTED, width=int(size - 5),
                                        font=(FONT, 9 if size >= 46 else 8))

    def cell_at(self, event):
        return next((key for key, (x, y, right, bottom) in self.hit.items()
                     if x <= event.x <= right and y <= event.y <= bottom), None)

    def point(self, event):
        self.set_hover(self.cell_at(event))

    def set_hover(self, cell):
        if cell != self.hover:
            self.hover = cell
            self.canvas.configure(cursor="hand2" if cell else "")
            self.draw()

    def click(self, event):
        cell = self.cell_at(event)
        if not cell:
            return
        side = self.move[0] if self.move else self.side.get()
        if self.zone_owner[cell] != side:
            self.status.set(f"请选择玩家 {side + 1} 一端的部署格。")
            return
        if any(slot["cell"] == cell for team in self.teams for slot in team):
            self.status.set("该格已被占用。")
            return
        if self.move:
            side, index = self.move
            self.teams[side][index]["cell"] = cell
        else:
            team = self.teams[self.side.get()]
            unit = self.unit.get()
            cost = sum(self.rules["units"][slot["unit"]]["price"] for slot in team)
            if len(team) >= team_limit(self.rules, self.arena.get(), side):
                self.status.set("已达到本地图出战人数上限。")
                return
            if cost + self.rules["units"][unit]["price"] > self.rules["budget"]:
                self.status.set("金币不足。")
                return
            team.append({"unit": unit, "cell": cell, "facing": FACING[self.facing.get()]})
        self.cancel_move()
        self.refresh()

    def remote_play(self):
        open_guide = messagebox.askyesno(
            "互联网远程共玩",
            "主机启动游戏和布阵器，然后在 Parsec 中邀请好友并授予游戏输入权限。\n\n"
            "双方共享主机画面。按游戏内的玩家提示交接输入。"
            "选阵阶段需要鼠标权限，主机也可以代为布阵。\n\n"
            "打开 Parsec 主机与权限说明？",
            parent=self.root,
        )
        if open_guide:
            webbrowser.open(PARSEC_HOSTING)

    def load(self):
        filename = filedialog.askopenfilename(
            title="打开对局存档", parent=self.root, initialdir=DIRECTORY,
            filetypes=[("对局 JSON", "*.json")],
        )
        if not filename:
            return
        try:
            match = json.loads(Path(filename).read_text(encoding="utf-8-sig"))
            validate_match(self.rules, match)
        except (OSError, ValueError) as error:
            messagebox.showerror("无法打开", str(error), parent=self.root)
            return
        arena = match["map"]
        self.arena.set(arena)
        self.arena_name.set(self.rules["arenas"][arena]["name"])
        self.teams = match["teams"]
        for entry, amount in zip(self.battle_funds, match.get("battle_funds", ("", "")), strict=True):
            entry.set(str(amount))
        self.hover = None
        self.cancel_move()
        self.refresh()
        self.status.set(f"已打开 {Path(filename).name}")

    def build_match(self):
        match = {"version": self.rules["version"], "map": self.arena.get(), "teams": self.teams}
        funds = [value.get().strip() for value in self.battle_funds]
        if any(funds):
            if not all(value.isascii() and value.isdecimal() and len(value) <= 6 for value in funds):
                raise ValueError("请填写双方起始战斗余额，或将两项都留空。")
            match["battle_funds"] = list(map(int, funds))
        return match, game_profile(self.rules, match)

    def store(self):
        try:
            match, _ = self.build_match()
        except ValueError as error:
            messagebox.showerror("无法导出", str(error), parent=self.root)
            return
        manifest = self.matches_dir / "TSMod_TitlePvP.match.json"
        if manifest.exists() and not messagebox.askyesno(
                "覆盖已有配置", "用当前对局替换对局库里的配置？", parent=self.root):
            return
        try:
            self.matches_dir.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps(match, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as error:
            messagebox.showerror("导出失败", str(error), parent=self.root)
            return
        self.status.set(f"已存入对局库：{manifest}")

    def export(self):
        try:
            match, profile = self.build_match()
        except ValueError as error:
            messagebox.showerror("无法导出", str(error), parent=self.root)
            return
        folder = filedialog.askdirectory(
            title="选择测试副本 EXE 所在目录", parent=self.root,
            initialdir=LAB_EXPORT if LAB_EXPORT.is_dir() else DIRECTORY,
            mustexist=True,
        )
        if folder:
            if not (Path(folder) / "TRIANGLE_STRATEGY-Win64-Shipping.exe").is_file():
                messagebox.showerror("选错目录", "请选择测试副本的 Binaries/Win64 文件夹。", parent=self.root)
                return
            path = Path(folder) / "TSMod_TitlePvP.txt"
            manifest = path.with_suffix(".match.json")
            if any(file.exists() for file in (path, manifest)):
                if not messagebox.askyesno("覆盖已有配置", "用当前对局替换目标目录的配置？", parent=self.root):
                    return
            try:
                manifest.write_text(json.dumps(match, ensure_ascii=False, indent=2), encoding="utf-8")
                path.write_text(profile, encoding="ascii")
            except OSError as error:
                messagebox.showerror("导出失败", str(error), parent=self.root)
                return
            self.status.set("已导出。请在主菜单选择 Play PvP。有多个配置时再选择 Load deployment planner。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="三角战略 · 对战布阵布局器")
    parser.add_argument("--matches", type=Path, help="「存入对局库」的目标目录（默认为本目录下 matches）")
    args = parser.parse_args()
    root = tk.Tk()
    Planner(root, json.loads((DIRECTORY / "deployment.json").read_text(encoding="utf-8")), args.matches)
    root.mainloop()
