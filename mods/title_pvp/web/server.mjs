// Node.js 20 port of draft_server.py, with no external dependencies.
// The room is the single authority; browsers only submit proposals.
// Behaviour and the /state JSON shape must stay identical to the Python server.

import http from 'node:http';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomBytes, randomInt, timingSafeEqual } from 'node:crypto';
import { deflateRawSync } from 'node:zlib';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DIRECTIONS = new Set(['north', 'east', 'south', 'west']);
const DEFAULT_FACING = { 1: 'east', 2: 'west' };
const DEFAULT_ITEMS = {
  potion: { name: '回复药', price: 300, note: '战斗中回复少量 HP' },
  hi_potion: { name: '上等回复药', price: 600, note: '战斗中回复大量 HP' },
  tp_tonic: { name: '精气药', price: 400, note: '补充 TP' },
  antidote: { name: '解毒药', price: 200, note: '解除中毒' },
  smoke: { name: '烟雾弹', price: 300, note: '降低目标命中' },
  bomb: { name: '火焰弹', price: 500, note: '范围火焰伤害' },
};
const MAX_BODY = 4096;
const MAX_BATTLE_FUNDS = 100000;

class ValueError extends Error {}
class PermissionError extends Error {}

const clock = () => Number(process.hrtime.bigint()) / 1e9;

function expandZone(bounds) {
  const [x0, y0, x1, y1] = bounds;
  const cells = [];
  for (let y = y0; y <= y1; y += 1) {
    for (let x = x0; x <= x1; x += 1) cells.push(`${x}:${y}`);
  }
  return cells;
}

function normalizeRules(data) {
  const rules = structuredClone(data);
  rules.version = Number.parseInt(rules.version ?? 2, 10);
  rules.budget = Number.parseInt(rules.budget ?? 5000, 10);
  rules.max_units = Number.parseInt(rules.max_units ?? 3, 10);
  const units = rules.units;
  const arenas = rules.arenas;
  if (!units || typeof units !== 'object' || Array.isArray(units) || !Object.keys(units).length) {
    throw new Error('规则缺少 units');
  }
  if (!arenas || typeof arenas !== 'object' || Array.isArray(arenas) || !Object.keys(arenas).length) {
    throw new Error('规则缺少 arenas');
  }
  for (const [key, unit] of Object.entries(units)) {
    unit.name ??= key;
    unit.price ??= 500;
    unit.kind ??= String(key).startsWith('p') ? 'hero' : 'soldier';
    unit.level ??= 50;
    unit.template ??= key;
    unit.master ??= `UNIT_MASTER_CH_${unit.template}`;
    unit.param ??= `BATTLE_UNITPARAM_CH_${unit.template}`;
    unit.price = Number.parseInt(unit.price, 10);
  }
  if (!rules.maps) {
    rules.maps = {};
    for (const [name, arena] of Object.entries(arenas)) {
      rules.maps[name] = arena.zones.map(expandZone);
    }
  }
  if (!rules.battlefield) {
    rules.battlefield = {};
    for (const name of Object.keys(arenas)) rules.battlefield[name] = {};
  }
  rules.draft ??= {};
  rules.draft.seconds ??= 45;
  rules.draft.item_slots ??= 2;
  if (!rules.draft.items || typeof rules.draft.items !== 'object'
      || !Object.keys(rules.draft.items).length) {
    rules.draft.items = structuredClone(DEFAULT_ITEMS);
  }
  return rules;
}

function teamLimit(rules, arena, side) {
  return Math.min(rules.max_units, rules.maps[arena][side].length);
}

function validateTeam(rules, arena, side, team) {
  const limit = teamLimit(rules, arena, side);
  if (!Array.isArray(team) || team.length < 1 || team.length > limit) {
    throw new ValueError(`玩家 ${side + 1} 需要 1–${limit} 名单位。`);
  }
  const allowed = new Set(rules.maps[arena][side]);
  const occupied = new Set();
  let spent = 0;
  for (const slot of team) {
    if (!slot || typeof slot !== 'object' || Array.isArray(slot)
        || Object.keys(slot).length !== 3
        || !('unit' in slot) || !('cell' in slot) || !('facing' in slot)) {
      throw new ValueError('单位数据格式无效。');
    }
    const unit = slot.unit;
    const cell = slot.cell;
    if (typeof unit !== 'string' || !(unit in rules.units)) {
      throw new ValueError('兵种不在当前规则目录中。');
    }
    if (typeof cell !== 'string' || !allowed.has(cell) || occupied.has(cell)) {
      throw new ValueError('部署格无效或重叠。');
    }
    if (typeof slot.facing !== 'string' || !DIRECTIONS.has(slot.facing)) {
      throw new ValueError('单位朝向无效。');
    }
    occupied.add(cell);
    spent += rules.units[unit].price;
  }
  if (spent > rules.budget) throw new ValueError('阵容超过金币预算。');
  return { occupied, remaining: rules.budget - spent };
}

function validateMatch(rules, match) {
  const keys = match && typeof match === 'object' && !Array.isArray(match)
    ? Object.keys(match) : null;
  if (!keys || keys.length - (('battle_funds' in match) ? 1 : 0) !== 3
      || !('version' in match) || !('map' in match) || !('teams' in match)) {
    throw new ValueError('对战配置格式无效。');
  }
  if ('battle_funds' in match) {
    const funds = match.battle_funds;
    if (!Array.isArray(funds) || funds.length !== 2
        || funds.some((amount) => !Number.isInteger(amount)
          || amount < 0 || amount > MAX_BATTLE_FUNDS)) {
      throw new ValueError(`战斗余额需填写双方各一个 0–${MAX_BATTLE_FUNDS} 的整数。`);
    }
  }
  const arena = match.map;
  const teams = match.teams;
  if (!Number.isInteger(match.version) || match.version !== rules.version) {
    throw new ValueError('对战规则版本不兼容。');
  }
  if (typeof arena !== 'string' || !(arena in rules.maps)) {
    throw new ValueError('地图不在当前规则目录中。');
  }
  if (!Array.isArray(teams) || teams.length !== 2) {
    throw new ValueError('比赛需要两支队伍。');
  }
  const first = validateTeam(rules, arena, 0, teams[0]);
  const second = validateTeam(rules, arena, 1, teams[1]);
  for (const cell of first.occupied) {
    if (second.occupied.has(cell)) throw new ValueError('双方出战格不能重叠。');
  }
}

function gameProfile(rules, match) {
  validateMatch(rules, match);
  const teams = match.teams;
  const fields = [];
  for (const field of ['unit', 'cell', 'facing']) {
    for (const team of teams) fields.push(team.map((slot) => slot[field]).join(','));
  }
  return `${[match.map, ...fields].join(' ')}\n`;
}

function safeEqual(a, b) {
  const left = Buffer.from(String(a), 'utf8');
  const right = Buffer.from(String(b), 'utf8');
  if (left.length !== right.length) return false;
  return timingSafeEqual(left, right);
}

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(buffer) {
  let c = 0xffffffff;
  for (let i = 0; i < buffer.length; i += 1) c = CRC_TABLE[(c ^ buffer[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function zipFiles(files) {
  const entries = Object.entries(files);
  const parts = [];
  const central = [];
  let offset = 0;
  const dosTime = 0;
  const dosDate = 0x0021;
  for (const [name, data] of entries) {
    const nameBytes = Buffer.from(name, 'utf8');
    const compressed = deflateRawSync(data, { level: 9 });
    const crc = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8);
    local.writeUInt16LE(dosTime, 10);
    local.writeUInt16LE(dosDate, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(compressed.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBytes.length, 26);
    local.writeUInt16LE(0, 28);
    parts.push(local, nameBytes, compressed);

    const header = Buffer.alloc(46);
    header.writeUInt32LE(0x02014b50, 0);
    header.writeUInt16LE(20, 4);
    header.writeUInt16LE(20, 6);
    header.writeUInt16LE(0x0800, 8);
    header.writeUInt16LE(8, 10);
    header.writeUInt16LE(dosTime, 12);
    header.writeUInt16LE(dosDate, 14);
    header.writeUInt32LE(crc, 16);
    header.writeUInt32LE(compressed.length, 20);
    header.writeUInt32LE(data.length, 24);
    header.writeUInt16LE(nameBytes.length, 28);
    header.writeUInt16LE(0, 30);
    header.writeUInt16LE(0, 32);
    header.writeUInt16LE(0, 34);
    header.writeUInt16LE(0, 36);
    header.writeUInt32LE(0, 38);
    header.writeUInt32LE(offset, 42);
    central.push(header, nameBytes);
    offset += local.length + nameBytes.length + compressed.length;
  }
  const centralBytes = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(0, 4);
  end.writeUInt16LE(0, 6);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralBytes.length, 12);
  end.writeUInt32LE(offset, 16);
  end.writeUInt16LE(0, 20);
  return Buffer.concat([...parts, centralBytes, end]);
}

class Draft {
  constructor(rules, seconds = null) {
    this.rules = rules;
    this.seconds = Math.trunc(seconds ?? rules.draft.seconds);
    this.budget = Math.trunc(rules.budget);
    this.maxUnits = Math.trunc(rules.draft_max_units ?? rules.max_units);
    this.itemSlots = Math.trunc(rules.draft.item_slots ?? 0);
    this.rounds = this.maxUnits * 2;
    this.randomUnits = 5;
    this.freeUnits = 5;
    this.randomMap = false;
    this.items = rules.draft.items;
    this.map = Object.keys(rules.maps)[0];
    this.phase = 'lobby';
    this.revision = 0;
    this.code = randomBytes(4).toString('hex').toUpperCase();
    this.invites = {
      1: randomBytes(12).toString('hex').toUpperCase(),
      2: randomBytes(12).toString('hex').toUpperCase(),
    };
    this.tokens = {};
    this.players = { 1: this.newPlayer(), 2: this.newPlayer() };
    this.unitRound = 0;
    this.itemRound = 0;
    this.nominator = null;
    this.nomination = null;
    this.bids = {};
    this.deadline = null;
    this.owner = {};
    this.logs = [];
    this.auctions = [];
    this.exportDir = false;
    this.randomMode = false;
    this.freeMode = false;
  }

  newPlayer() {
    return { budget: this.budget, roster: [], items: [], ready: false };
  }

  record(event) {
    this.logs = [...this.logs, event].slice(-40);
    this.revision += 1;
  }

  join(code) {
    const supplied = String(code).toUpperCase();
    if (!supplied) {
      if (!(1 in this.tokens)) {
        this.tokens[1] = randomBytes(24).toString('hex');
        return { token: this.tokens[1], seat: 1 };
      }
      throw new ValueError('房间已存在，请输入页面上的房间码加入');
    }
    for (const seat of [1, 2]) {
      if (safeEqual(supplied, this.invites[seat])) {
        this.tokens[seat] = randomBytes(24).toString('hex');
        return { token: this.tokens[seat], seat };
      }
    }
    if (!safeEqual(supplied, this.code)) throw new ValueError('房间码错误');
    for (const seat of [1, 2]) {
      if (!(seat in this.tokens)) {
        this.tokens[seat] = randomBytes(24).toString('hex');
        return { token: this.tokens[seat], seat };
      }
    }
    throw new ValueError('房间已满，请使用席位邀请码恢复');
  }

  seat(token) {
    for (const [seat, key] of Object.entries(this.tokens)) {
      if (safeEqual(token, key)) return Number(seat);
    }
    throw new PermissionError('请先加入房间');
  }

  slotsLeft(seat) {
    return this.maxUnits - this.players[seat].roster.length;
  }

  minPrice() {
    return Math.min(...Object.values(this.rules.units).map((unit) => Math.trunc(unit.price)));
  }

  unitPrice(key) {
    return Math.trunc(this.rules.units[key].price);
  }

  maximumBid(seat, base, kind = 'unit') {
    if (kind === 'unit') {
      const reserve = Math.max(0, this.slotsLeft(seat) - 1) * this.minPrice();
      return this.players[seat].budget - reserve;
    }
    return this.players[seat].budget;
  }

  canPay(seat, payment, kind = 'unit') {
    if (kind === 'unit') {
      const reserve = Math.max(0, this.slotsLeft(seat) - 1) * this.minPrice();
      return this.players[seat].budget - payment >= reserve;
    }
    return this.players[seat].budget >= payment;
  }

  canAcquire(seat, key) {
    if (this.slotsLeft(seat) <= 0) return false;
    return this.canPay(seat, this.unitPrice(key), 'unit');
  }

  availableUnits(seat) {
    const taken = new Set(Object.keys(this.owner));
    if (this.phase === 'free_pick') {
      return Object.keys(this.rules.units).filter((key) => !taken.has(key));
    }
    return Object.entries(this.rules.units)
      .filter(([key, unit]) => (unit.kind !== 'hero' || !taken.has(key)) && this.canAcquire(seat, key))
      .map(([key]) => key);
  }

  availableItems() {
    const taken = new Set();
    for (const player of Object.values(this.players)) {
      for (const item of player.items) taken.add(item.key);
    }
    return Object.keys(this.items).filter((key) => !taken.has(key));
  }

  canAffordItem(seat) {
    return Object.values(this.items).some((item) => Math.trunc(item.price) <= this.players[seat].budget);
  }

  command(seat, data) {
    this.tick();
    if (!data || typeof data !== 'object' || Array.isArray(data) || !Number.isInteger(data.revision)) {
      throw new ValueError('指令缺少版本号');
    }
    const action = data.action;
    const target = data.target;
    // 两名玩家同时提交暗标时，后到的一方会拿到只差一版的状态。只要仍
    // 停在同一个出价轮次，接受这次出价；进入下一轮后旧版本仍然拒绝。
    const staleBid = action === 'bid' && (this.phase === 'unit_bid' || this.phase === 'item_bid')
      && data.revision === this.revision - 1;
    // 自选阶段双方独立点选，任何一方的选择都会推进版本号；另一方仍应能继续选。
    const staleFree = (action === 'pick' || action === 'unpick') && this.phase === 'free_pick';
    if (data.revision !== this.revision && !staleBid && !staleFree) {
      throw new ValueError('状态已经更新，请重试');
    }
    switch (action) {
      case 'start': this.start(seat); break;
      case 'map': this.changeMap(seat, target); break;
      case 'nominate': this.nominate(seat, target); break;
      case 'bid': this.bid(seat, target); break;
      case 'place': this.place(seat, target); break;
      case 'unplace': this.unplace(seat, target); break;
      case 'shuffle': this.shuffle(seat); break;
      case 'facing': this.changeFacing(seat, target); break;
      case 'ready': this.ready(seat); break;
      case 'reset': this.reset(seat); break;
      case 'withdraw': this.withdraw(seat); break;
      case 'random': this.setRandom(seat, target); break;
      case 'free': this.setFree(seat, target); break;
      case 'pick': this.freePick(seat, target); break;
      case 'unpick': this.freeUnpick(seat, target); break;
      case 'settings': this.setSettings(seat, target); break;
      default: throw new ValueError('未知指令');
    }
  }

  start(seat) {
    if (seat !== 1) throw new ValueError('只有房主可以开始');
    if (this.phase !== 'lobby') throw new ValueError('竞拍已经开始');
    if (Object.keys(this.tokens).length !== 2 || !('1' in this.tokens) || !('2' in this.tokens)) {
      throw new ValueError('需要两名玩家都加入');
    }
    if (!this.randomMode) {
      const zones = this.rules.maps[this.map];
      if (zones[0].length < this.maxUnits || zones[1].length < this.maxUnits) {
        throw new ValueError('该地图部署区放不下角色上限，请换图或调低上限');
      }
    }
    this.unitRound = 0;
    this.itemRound = 0;
    if (this.randomMode) this.beginRandom();
    else if (this.freeMode) this.beginFree();
    else this.beginUnitRound();
  }

  setSettings(seat, value) {
    if (seat !== 1) throw new ValueError('只有房主可以修改设置');
    if (this.phase !== 'lobby') throw new ValueError('开局后不能修改设置');
    if (!value || typeof value !== 'object') throw new ValueError('设置无效');
    const read = (key, lo, hi) => {
      const number = Number(value[key]);
      if (!Number.isInteger(number) || number < lo || number > hi) {
        throw new ValueError(`${key} 需在 ${lo} 到 ${hi} 之间`);
      }
      return number;
    };
    this.budget = read('budget', 1000, 20000);
    this.rounds = read('rounds', 1, 20);
    this.maxUnits = read('max_units', 1, 9);
    this.itemSlots = read('item_slots', 0, 8);
    this.seconds = read('seconds', 10, 180);
    this.randomUnits = read('random_units', 1, 9);
    if ('free_units' in value) this.freeUnits = read('free_units', 1, 9);
    if ('random_map' in value) {
      if (typeof value.random_map !== 'boolean') throw new ValueError('random_map 无效');
      this.randomMap = value.random_map;
    }
    for (const number of [1, 2]) this.players[number].budget = this.budget;
    this.record(`房主修改设置 · 金币 ${this.budget} · 轮数 ${this.rounds} · 角色上限 ${this.maxUnits} · 道具 ${this.itemSlots} · 随机 ${this.randomUnits} · 地图随机 ${this.randomMap ? '开' : '关'}`);
  }

  setRandom(seat, value) {
    if (seat !== 1) throw new ValueError('只有房主可以切换随机模式');
    if (this.phase !== 'lobby') throw new ValueError('竞拍开始后不能切换随机模式');
    if (typeof value !== 'boolean') throw new ValueError('随机模式开关无效');
    this.randomMode = value;
    if (value) this.freeMode = false;
    this.record(value ? '房主开启随机模式' : '房主关闭随机模式');
  }

  setFree(seat, value) {
    if (seat !== 1) throw new ValueError('只有房主可以切换自选模式');
    if (this.phase !== 'lobby') throw new ValueError('开局后不能切换自选模式');
    if (typeof value !== 'boolean') throw new ValueError('自选模式开关无效');
    this.freeMode = value;
    if (value) this.randomMode = false;
    this.record(value ? '房主开启自选模式' : '房主关闭自选模式');
  }

  beginFree() {
    const count = this.freeUnits;
    const zones = this.rules.maps[this.map];
    if (zones[0].length < count || zones[1].length < count) {
      throw new ValueError('该地图部署区放不下自选人数，请换图或调低自选人数');
    }
    for (const player of Object.values(this.players)) {
      player.roster = [];
      player.items = [];
      player.ready = false;
    }
    this.owner = {};
    this.unitRound = 0;
    this.itemRound = 0;
    this.nominator = null;
    this.nomination = null;
    this.bids = {};
    this.deadline = null;
    this.phase = 'free_pick';
    this.record(`自选模式 · ${this.mapName()} · 双方各 ${count} 个单位`);
  }

  freePick(seat, key) {
    if (this.phase !== 'free_pick') throw new ValueError('当前不是自选阶段');
    if (typeof key !== 'string' || !(key in this.rules.units)) throw new ValueError('单位不存在');
    if (key in this.owner) throw new ValueError('该单位已被选走');
    if (this.players[seat].roster.length >= this.freeUnits) throw new ValueError('已经选满');
    this.players[seat].roster.push({ unit: key, cell: null, facing: DEFAULT_FACING[seat] });
    this.owner[key] = seat;
    this.record(`玩家 ${seat} 选择 ${this.rules.units[key].name}`);
    if (Object.values(this.players).every((player) => player.roster.length >= this.freeUnits)) {
      this.beginDeploy('双方自选完成，开始布阵');
    }
  }

  freeUnpick(seat, key) {
    if (this.phase !== 'free_pick') throw new ValueError('当前不是自选阶段');
    const roster = this.players[seat].roster;
    const index = roster.findIndex((slot) => slot.unit === key);
    if (index < 0) throw new ValueError('没有选择该单位');
    roster.splice(index, 1);
    delete this.owner[key];
    this.record(`玩家 ${seat} 取消 ${this.rules.units[key].name}`);
  }

  beginRandom() {
    const count = this.randomUnits;
    const heroes = Object.entries(this.rules.units)
      .filter(([, unit]) => unit.kind === 'hero').map(([key]) => key);
    const need = count * 2;
    if (heroes.length < need) throw new ValueError('英雄数量不足，无法随机开局');
    for (let i = heroes.length - 1; i > 0; i -= 1) {
      const j = randomInt(i + 1);
      [heroes[i], heroes[j]] = [heroes[j], heroes[i]];
    }
    const picked = heroes.slice(0, need);
    const zones = this.rules.maps[this.map];
    if (this.randomMap) {
      const maps = Object.keys(this.rules.maps).filter((key) => {
        const candidate = this.rules.maps[key];
        return candidate[0].length >= count && candidate[1].length >= count;
      });
      if (!maps.length) throw new ValueError(`没有地图能放下 ${count} 个单位`);
      this.map = maps[randomInt(maps.length)];
    } else if (zones[0].length < count || zones[1].length < count) {
      throw new ValueError('当前地图部署区放不下随机人数，请换图或调低随机人数');
    }
    for (const seat of [1, 2]) {
      const keys = picked.slice((seat - 1) * count, seat * count);
      const player = this.players[seat];
      player.roster = keys.map((key) => ({
        unit: key, cell: null, facing: DEFAULT_FACING[seat],
      }));
      player.items = [];
      player.ready = false;
      const cost = keys.reduce((sum, key) => sum + this.unitPrice(key), 0);
      if (player.budget < cost) throw new ValueError('金币不足以随机这么多单位');
      player.budget -= cost;
      for (const key of keys) this.owner[key] = seat;
    }
    this.unitRound = 0;
    this.itemRound = 0;
    this.nominator = null;
    this.nomination = null;
    this.bids = {};
    this.deadline = null;
    this.phase = 'deploy';
    this.record(`随机模式 · ${this.mapName()} · 双方各 ${count} 名英雄`);
  }

  changeMap(seat, key) {
    if (seat !== 1) throw new ValueError('只有房主可以更换地图');
    if (this.phase !== 'lobby') throw new ValueError('竞拍开始后不能更换地图');
    if (typeof key !== 'string' || !(key in this.rules.maps)) throw new ValueError('地图不存在');
    this.map = key;
    this.record(`房主选择地图 · ${this.mapName()}`);
  }

  mapName() {
    return this.rules.arenas[this.map]?.name ?? this.map;
  }

  candidates() {
    return [1, 2].filter((seat) => this.slotsLeft(seat) > 0 && this.availableUnits(seat).length > 0);
  }

  beginUnitRound() {
    const candidates = this.candidates();
    if (!candidates.length || this.unitRound >= this.rounds) {
      this.beginItems();
      return;
    }
    const preferred = this.unitRound % 2 === 0 ? 1 : 2;
    this.nominator = candidates.includes(preferred) ? preferred : candidates[0];
    this.phase = 'unit_nominate';
    this.nomination = null;
    this.bids = {};
    this.deadline = clock() + this.seconds;
    this.record(`第 ${this.unitRound + 1} 轮 · 玩家 ${this.nominator} 提名单位`);
  }

  beginItems() {
    this.itemRound = 0;
    this.beginItemRound();
  }

  beginDeploy(event = '竞拍结束，开始布阵') {
    this.phase = 'deploy';
    this.nominator = null;
    this.nomination = null;
    this.bids = {};
    this.deadline = null;
    for (const player of Object.values(this.players)) player.ready = false;
    this.record(event);
  }

  nominate(seat, key) {
    if (this.phase !== 'unit_nominate' && this.phase !== 'item_nominate') {
      throw new ValueError('当前不是提名阶段');
    }
    if (seat !== this.nominator) throw new ValueError('还没有轮到你提名');
    if (typeof key !== 'string') throw new ValueError('提名目标无效');
    let label;
    if (this.phase === 'unit_nominate') {
      if (!this.availableUnits(seat).includes(key)) throw new ValueError('该单位不可用或金币不足');
      const unit = this.rules.units[key];
      const base = Math.trunc(unit.price);
      this.nomination = { kind: 'unit', key, name: unit.name, base, nominator: seat };
      label = `玩家 ${seat} 提名 ${unit.name}`;
      this.phase = 'unit_bid';
    } else {
      if (!this.availableItems().includes(key)) throw new ValueError('该物品已被拍走');
      const item = this.items[key];
      const base = Math.trunc(item.price);
      if (base > this.players[seat].budget) throw new ValueError('金币不足，无法提名该物品');
      this.nomination = { kind: 'item', key, name: item.name, base, nominator: seat };
      label = `玩家 ${seat} 提名 ${item.name}`;
      this.phase = 'item_bid';
    }
    this.bids = {};
    this.deadline = clock() + this.seconds;
    this.record(`${label}，双方暗标出价`);
  }

  bid(seat, value) {
    if ((this.phase !== 'unit_bid' && this.phase !== 'item_bid') || !this.nomination) {
      throw new ValueError('当前不是出价阶段');
    }
    if (seat in this.bids) throw new ValueError('本轮已经出价');
    if (!Number.isInteger(value) || value < 0) throw new ValueError('出价必须是非负整数');
    const kind = this.nomination.kind;
    const base = this.nomination.base;
    const maximum = this.maximumBid(seat, base, kind);
    if (maximum < 0 && value !== 0) throw new ValueError('金币不足，无法出价');
    if (maximum >= 0 && value > maximum) {
      throw new ValueError(`最多出价 ${maximum.toLocaleString('en-US')}`);
    }
    this.bids[seat] = value;
    this.record(`玩家 ${seat} 已提交出价`);
    const other = 3 - seat;
    if (!(other in this.bids)
        && (this.maximumBid(other, base, kind) < 0 || !this.canPay(other, base, kind))) {
      this.bids[other] = 0;
      this.record(`玩家 ${other} 金币不足，自动放弃`);
    }
    if (Object.keys(this.bids).length === 2) this.resolveBid();
  }

  resolveBid() {
    const nomination = this.nomination;
    const bids = this.bids;
    const kind = nomination.kind;
    const base = nomination.base;
    const candidates = [];
    for (const seat of [1, 2]) {
      if (!(seat in bids)) continue;
      const payment = Math.max(bids[seat], base);
      if (this.canPay(seat, payment, kind)) candidates.push({ bid: bids[seat], seat, payment });
    }
    if (!candidates.length) {
      this.record('双方都无法支付，本轮流拍');
      this.nomination = null;
      this.bids = {};
      this.deadline = null;
      if (kind === 'unit') {
        this.unitRound += 1;
        this.beginUnitRound();
      } else {
        this.itemRound += 1;
        this.beginItemRound();
      }
      return;
    }
    let winner = candidates[0];
    for (const row of candidates.slice(1)) {
      const left = [row.bid, row.seat === nomination.nominator ? 1 : 0];
      const right = [winner.bid, winner.seat === nomination.nominator ? 1 : 0];
      if (left[0] > right[0] || (left[0] === right[0] && left[1] > right[1])) winner = row;
    }
    const payment = candidates.find((row) => row.seat === winner.seat).payment;
    this.players[winner.seat].budget -= payment;
    const result = {
      kind,
      key: nomination.key,
      name: nomination.name,
      base,
      winner: winner.seat,
      bids: Object.fromEntries(Object.entries(bids).map(([s, v]) => [s, v]).sort((a, b) => Number(a[0]) - Number(b[0]))),
      payment,
    };
    if (kind === 'unit') {
      const unit = this.rules.units[nomination.key];
      this.players[winner.seat].roster.push({
        unit: nomination.key, cell: null, facing: DEFAULT_FACING[winner.seat],
      });
      if (unit.kind === 'hero') this.owner[nomination.key] = winner.seat;
      this.unitRound += 1;
      this.record(`玩家 ${winner.seat} 以 ${payment.toLocaleString('en-US')} 金币获得 ${nomination.name}`);
    } else {
      this.players[winner.seat].items.push({
        key: nomination.key, name: nomination.name, price: base, paid: payment,
      });
      this.itemRound += 1;
      this.record(`玩家 ${winner.seat} 以 ${payment.toLocaleString('en-US')} 金币拍得 ${nomination.name}`);
    }
    this.auctions = [...this.auctions, result].slice(-24);
    this.nomination = null;
    this.bids = {};
    this.deadline = null;
    if (kind === 'unit') this.beginUnitRound();
    else this.beginItemRound();
  }

  beginItemRound() {
    if (this.itemSlots <= 0 || !this.availableItems().length) {
      this.beginDeploy();
      return;
    }
    const candidates = [1, 2].filter((seat) => this.players[seat].items.length < this.itemSlots
      && this.canAffordItem(seat));
    if (!candidates.length || this.itemRound >= this.itemSlots * 2) {
      this.beginDeploy();
      return;
    }
    const preferred = this.itemRound % 2 === 0 ? 1 : 2;
    this.nominator = candidates.includes(preferred) ? preferred : candidates[0];
    this.phase = 'item_nominate';
    this.nomination = null;
    this.bids = {};
    this.deadline = clock() + this.seconds;
    this.record(`物品拍卖 ${this.itemRound + 1} · 玩家 ${this.nominator} 提名物品`);
  }

  occupied() {
    const cells = new Map();
    for (const [seat, player] of Object.entries(this.players)) {
      player.roster.forEach((slot, index) => {
        if (slot.cell) cells.set(slot.cell, [Number(seat), index]);
      });
    }
    return cells;
  }

  place(seat, target) {
    if (this.phase !== 'deploy') throw new ValueError('当前不是布阵阶段');
    if (typeof target !== 'string' || target.split('@').length !== 3) {
      throw new ValueError('布阵指令无效');
    }
    const [rawSlot, cell, facing] = target.split('@');
    const slot = Number.parseInt(rawSlot, 10);
    if (!Number.isInteger(slot)) throw new ValueError('单位序号无效');
    const roster = this.players[seat].roster;
    if (!(slot >= 0 && slot < roster.length)) throw new ValueError('单位序号无效');
    if (!this.rules.maps[this.map][seat - 1].includes(cell)) {
      throw new ValueError('只能部署在己方部署区');
    }
    if (!DIRECTIONS.has(facing)) throw new ValueError('朝向无效');
    const taken = this.occupied();
    if (taken.has(cell)) {
      const holder = taken.get(cell);
      if (holder[0] !== seat || holder[1] !== slot) throw new ValueError('该格已被占用');
    }
    roster[slot].cell = cell;
    roster[slot].facing = facing;
    this.players[seat].ready = false;
    this.revision += 1;
  }

  unplace(seat, target) {
    if (this.phase !== 'deploy') throw new ValueError('当前不是布阵阶段');
    const slot = Number.parseInt(target, 10);
    if (!Number.isInteger(slot)) throw new ValueError('单位序号无效');
    const roster = this.players[seat].roster;
    if (!(slot >= 0 && slot < roster.length)) throw new ValueError('单位序号无效');
    roster[slot].cell = null;
    this.players[seat].ready = false;
    this.revision += 1;
  }

  shuffle(seat) {
    if (this.phase !== 'deploy') throw new ValueError('当前不是布阵阶段');
    const roster = this.players[seat].roster;
    if (!roster.length) throw new ValueError('没有可部署的单位');
    const rivals = new Set();
    for (const [number, player] of Object.entries(this.players)) {
      if (Number(number) === seat) continue;
      for (const slot of player.roster) if (slot.cell) rivals.add(slot.cell);
    }
    const free = this.rules.maps[this.map][seat - 1].filter((cell) => !rivals.has(cell));
    if (free.length < roster.length) throw new ValueError('部署区放不下全部单位');
    for (let i = free.length - 1; i > 0; i -= 1) {
      const j = randomInt(i + 1);
      [free[i], free[j]] = [free[j], free[i]];
    }
    roster.forEach((slot, index) => {
      slot.cell = free[index];
      slot.facing = DEFAULT_FACING[seat];
    });
    this.players[seat].ready = false;
    this.record(`玩家 ${seat} 随机布阵`);
  }

  changeFacing(seat, target) {
    if (this.phase !== 'deploy' || typeof target !== 'string' || !target.includes('@')) {
      throw new ValueError('朝向指令无效');
    }
    const index = target.indexOf('@');
    const slot = Number.parseInt(target.slice(0, index), 10);
    const facing = target.slice(index + 1);
    if (!Number.isInteger(slot)) throw new ValueError('单位序号无效');
    const roster = this.players[seat].roster;
    if (!(slot >= 0 && slot < roster.length)) throw new ValueError('单位序号无效');
    if (!DIRECTIONS.has(facing)) throw new ValueError('朝向无效');
    roster[slot].facing = facing;
    this.players[seat].ready = false;
    this.revision += 1;
  }

  ready(seat) {
    if (this.phase !== 'deploy') throw new ValueError('当前不是布阵阶段');
    const roster = this.players[seat].roster;
    if (!roster.length) throw new ValueError('没有可部署的单位');
    if (roster.some((slot) => slot.cell === null)) throw new ValueError('请先部署全部单位');
    this.players[seat].ready = !this.players[seat].ready;
    const state = this.players[seat].ready ? '确认' : '取消确认';
    this.record(`玩家 ${seat} ${state}布阵`);
    if (Object.values(this.players).every((player) => player.ready)) {
      this.phase = 'done';
      this.record('双方布阵完成，可以导出');
    }
  }

  reset(seat) {
    if (seat !== 1) throw new ValueError('只有房主可以重置');
    this.phase = 'lobby';
    this.players = { 1: this.newPlayer(), 2: this.newPlayer() };
    this.unitRound = 0;
    this.itemRound = 0;
    this.nominator = null;
    this.nomination = null;
    this.bids = {};
    this.deadline = null;
    this.owner = {};
    this.auctions = [];
    this.record('房主重置竞拍');
  }

  withdraw(seat) {
    if (this.phase === 'lobby') throw new ValueError('竞拍尚未开始');
    this.record(`玩家 ${seat} 放弃本局`);
    this.phase = 'aborted';
  }

  tick() {
    if (this.deadline === null || clock() < this.deadline) return;
    if (this.phase === 'unit_nominate' || this.phase === 'item_nominate') {
      const available = this.phase === 'unit_nominate'
        ? this.availableUnits(this.nominator) : this.availableItems();
      const affordable = available.filter((key) => this.phase === 'unit_nominate'
        || Math.trunc(this.items[key].price) <= this.players[this.nominator].budget);
      if (affordable.length) {
        this.nominate(this.nominator, affordable[0]);
      } else if (this.phase === 'unit_nominate') {
        this.unitRound += 1;
        this.beginUnitRound();
      } else {
        this.itemRound += 1;
        this.beginItemRound();
      }
      return;
    }
    if (this.phase === 'unit_bid' || this.phase === 'item_bid') {
      for (const seat of [1, 2]) if (!(seat in this.bids)) this.bids[seat] = 0;
      this.record('出价超时，未出价按 0 计');
      this.resolveBid();
    }
  }

  export() {
    if (this.phase !== 'done') throw new ValueError('双方确认布阵后才能导出');
    const teams = [1, 2].map((seat) => this.players[seat].roster.map((slot) => ({
      unit: slot.unit, cell: slot.cell, facing: slot.facing,
    })));
    const match = { version: this.rules.version, map: this.map, teams };
    const limit = this.freeMode ? this.freeUnits : this.randomMode ? this.randomUnits : this.maxUnits;
    const rules = { ...this.rules, max_units: limit };
    validateMatch(rules, match);
    const profile = gameProfile(rules, match);
    const draft = {
      version: 1,
      map: this.map,
      arena: this.mapName(),
      budget: this.budget,
      players: Object.fromEntries(Object.entries(this.players).map(([seat, player]) => [seat, {
        remaining: player.budget,
        roster: player.roster.map((slot) => ({
          unit: slot.unit,
          name: this.rules.units[slot.unit].name,
          cell: slot.cell,
          facing: slot.facing,
        })),
        items: player.items,
      }])),
      auctions: this.auctions,
    };
    return { match, profile, draft };
  }

  exportFiles() {
    const { match, profile, draft } = this.export();
    return {
      'TSMod_TitlePvP.match.json': Buffer.from(JSON.stringify(match, null, 2), 'utf8'),
      'TSMod_TitlePvP.txt': Buffer.from(profile, 'ascii'),
      'TSMod_TitlePvP.draft.json': Buffer.from(JSON.stringify(draft, null, 2), 'utf8'),
    };
  }

  view(seat) {
    this.tick();
    const kind = this.nomination ? this.nomination.kind : null;
    const base = this.nomination ? this.nomination.base : 0;
    const bidding = this.phase === 'unit_bid' || this.phase === 'item_bid';
    const units = {};
    for (const [key, unit] of Object.entries(this.rules.units)) {
      units[key] = {
        name: unit.name,
        kind: unit.kind,
        price: Math.trunc(unit.price),
        level: unit.level ?? 50,
        hp: unit.combat?.hp ?? null,
        move: unit.combat?.move ?? null,
        speed: unit.combat?.speed ?? null,
      };
    }
    const items = {};
    for (const [key, item] of Object.entries(this.items)) items[key] = { ...item, key };
    const players = {};
    for (const [number, player] of Object.entries(this.players)) {
      players[number] = {
        budget: player.budget,
        roster: player.roster.map((slot) => ({
          unit: slot.unit,
          name: this.rules.units[slot.unit].name,
          cell: slot.cell,
          facing: slot.facing,
        })),
        items: player.items,
        ready: player.ready,
        joined: Number(number) in this.tokens,
      };
    }
    const bids = {};
    for (const number of [1, 2]) {
      bids[String(number)] = {
        submitted: number in this.bids,
        value: (number === seat || !bidding) && number in this.bids ? this.bids[number] : null,
      };
    }
    return {
      seat,
      host: seat === 1,
      code: this.code,
      joined: Object.keys(this.tokens).map(Number).sort((a, b) => a - b),
      phase: this.phase,
      revision: this.revision,
      random_mode: this.randomMode,
      free_mode: this.freeMode,
      free_units: this.freeUnits,
      title: this.mapName(),
      map: this.map,
      maps: Object.entries(this.rules.arenas).map(([key, arena]) => ({ key, name: arena.name ?? key })),
      zones: this.rules.maps[this.map],
      battlefield: { ...(this.rules.battlefield[this.map] ?? {}) },
      available_units: this.availableUnits(seat),
      available_items: this.availableItems(),
      export_dir: this.exportDir,
      budget: this.budget,
      max_units: this.maxUnits,
      item_slots: this.itemSlots,
      settings: {
        budget: this.budget,
        rounds: this.rounds,
        max_units: this.maxUnits,
        item_slots: this.itemSlots,
        seconds: this.seconds,
        random_units: this.randomUnits,
        free_units: this.freeUnits,
        random_map: this.randomMap,
      },
      unit_round: this.unitRound,
      item_round: this.itemRound,
      units,
      owner: { ...this.owner },
      items,
      players,
      nominator: this.nominator,
      nomination: this.nomination ? { ...this.nomination, bids: null } : null,
      bids,
      bid_base: base,
      bid_max: bidding && kind ? this.maximumBid(seat, base, kind) : null,
      bid_kind: kind,
      remaining: this.deadline !== null && this.phase !== 'done' && this.phase !== 'aborted'
        ? Math.max(0, Math.ceil(this.deadline - clock())) : null,
      auctions: this.auctions.slice(-8),
      logs: this.logs.slice(-24),
      can_export: this.phase === 'done',
    };
  }
}

function loadCatalog(catalogPath) {
  return normalizeRules(JSON.parse(readFileSync(catalogPath, 'utf8')));
}

function reply(res, status, body, contentType = 'application/json; charset=utf-8', headers = {}) {
  const payload = Buffer.isBuffer(body) ? body : Buffer.from(JSON.stringify(body), 'utf8');
  res.writeHead(status, {
    'Content-Type': contentType,
    'Content-Length': payload.length,
    'Cache-Control': 'no-store',
    'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
    'Content-Security-Policy': "default-src 'self'; style-src 'unsafe-inline'; "
      + "script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
      + "frame-ancestors 'none'; base-uri 'none'",
    ...headers,
  });
  res.end(payload);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const declared = Number.parseInt(req.headers['content-length'] ?? '0', 10);
    if (!Number.isInteger(declared) || declared < 1 || declared > MAX_BODY) {
      reject(new ValueError('请求大小无效'));
      return;
    }
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY) {
        reject(new ValueError('请求大小无效'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

class RoomStore {
  constructor(catalog, seconds) {
    this.catalog = catalog;
    this.seconds = seconds;
    this.rooms = new Map();
    this.tokens = new Map();
    setInterval(() => this.prune(), 10 * 60 * 1000).unref();
  }

  create(mapKey) {
    const room = new Draft(this.catalog, this.seconds);
    if (mapKey) room.map = mapKey;
    room.touched = Date.now();
    this.rooms.set(room.code, room);
    if (this.rooms.size > 200) {
      const oldest = [...this.rooms.values()].sort((a, b) => a.touched - b.touched)[0];
      if (oldest) this.drop(oldest.code);
    }
    return room;
  }

  drop(code) {
    const room = this.rooms.get(code);
    if (!room) return;
    for (const token of Object.values(room.tokens)) this.tokens.delete(token);
    this.rooms.delete(code);
  }

  prune() {
    const cutoff = Date.now() - 6 * 60 * 60 * 1000;
    for (const [code, room] of this.rooms) {
      if (room.touched < cutoff) this.drop(code);
    }
  }

  tick() {
    for (const room of this.rooms.values()) room.tick();
  }

  join(code, mapKey) {
    const supplied = String(code ?? '').toUpperCase();
    if (!supplied) {
      if (mapKey && !Object.prototype.hasOwnProperty.call(this.catalog.maps, mapKey)) {
        throw new ValueError('地图不存在');
      }
      const room = this.create(mapKey);
      const { token, seat } = room.join('');
      this.tokens.set(token, room);
      return { token, seat };
    }
    for (const room of this.rooms.values()) {
      const matched = safeEqual(supplied, room.code)
        || [1, 2].some((seat) => safeEqual(supplied, room.invites[seat] || ''));
      if (matched) {
        const { token, seat } = room.join(supplied);
        this.tokens.set(token, room);
        room.touched = Date.now();
        return { token, seat };
      }
    }
    throw new ValueError('房间码错误');
  }

  get(token) {
    const room = this.tokens.get(token);
    if (room) room.touched = Date.now();
    return room;
  }
}

function createServer(rooms, page) {
  const resolve = (req) => {
    const header = req.headers.authorization ?? '';
    const token = header.startsWith('Bearer ') ? header.slice('Bearer '.length) : '';
    const room = rooms.get(token);
    if (!room) throw new PermissionError('请先加入房间');
    return { room, seat: room.seat(token) };
  };

  return http.createServer(async (req, res) => {
    try {
      if (req.method === 'GET') {
        if (req.url === '/') {
          reply(res, 200, page, 'text/html; charset=utf-8');
          return;
        }
        if (req.url === '/catalog') {
          const maps = Object.entries(rooms.catalog.arenas)
            .map(([key, arena]) => ({ key, name: arena.name ?? key }));
          reply(res, 200, { maps });
          return;
        }
        if (req.url === '/state') {
          try {
            const { room, seat } = resolve(req);
            reply(res, 200, room.view(seat));
          } catch (error) {
            if (error instanceof PermissionError) reply(res, 401, { error: error.message });
            else throw error;
          }
          return;
        }
        if (req.url === '/export.zip') {
          try {
            const { room } = resolve(req);
            const files = room.exportFiles();
            reply(res, 200, zipFiles(files), 'application/zip', {
              'Content-Disposition': 'attachment; filename="TSMod_TitlePvP_draft.zip"',
            });
          } catch (error) {
            if (error instanceof PermissionError) reply(res, 401, { error: error.message });
            else if (error instanceof ValueError) reply(res, 400, { error: error.message });
            else throw error;
          }
          return;
        }
        reply(res, 404, { error: '页面不存在' });
        return;
      }

      if (req.method !== 'POST') {
        reply(res, 404, { error: '页面不存在' });
        return;
      }

      let data;
      try {
        data = JSON.parse((await readBody(req)).toString('utf8'));
      } catch (error) {
        if (error instanceof ValueError) {
          reply(res, 400, { error: error.message });
          return;
        }
        reply(res, 400, { error: '请求格式无效' });
        return;
      }

      if (req.url === '/join' && data && typeof data === 'object'
          && !Array.isArray(data) && typeof data.code === 'string') {
        try {
          const { token, seat } = rooms.join(data.code.trim(),
            typeof data.map === 'string' ? data.map : null);
          reply(res, 200, { token, seat });
        } catch (error) {
          if (error instanceof ValueError) reply(res, 400, { error: error.message });
          else throw error;
        }
        return;
      }

      if (req.url === '/action') {
        try {
          const { room, seat } = resolve(req);
          room.command(seat, data);
          reply(res, 200, room.view(seat));
        } catch (error) {
          if (error instanceof PermissionError) reply(res, 401, { error: error.message });
          else if (error instanceof ValueError) reply(res, 400, { error: error.message });
          else throw error;
        }
        return;
      }

      if (req.url === '/export') {
        try {
          const { room, seat } = resolve(req);
          if (seat !== 1) throw new ValueError('只有房主可以写入导出目录');
          room.exportFiles();
          throw new ValueError('服务端未配置导出目录');
        } catch (error) {
          if (error instanceof PermissionError) reply(res, 401, { error: error.message });
          else if (error instanceof ValueError) reply(res, 400, { error: error.message });
          else throw error;
        }
        return;
      }

      reply(res, 404, { error: '无效请求' });
    } catch (error) {
      console.error(error);
      if (!res.headersSent) reply(res, 500, { error: '服务端错误' });
      else res.end();
    }
  });
}

function main() {
  const catalog = process.env.CATALOG || path.join(HERE, 'deployment.json');
  const pagePath = existsSync(path.join(HERE, 'draft.html'))
    ? path.join(HERE, 'draft.html') : path.join(HERE, '..', 'draft.html');
  const page = readFileSync(pagePath);
  let store;
  try {
    const seconds = process.env.DRAFT_SECONDS
      ? Number.parseInt(process.env.DRAFT_SECONDS, 10) : null;
    store = new RoomStore(loadCatalog(catalog), seconds);
  } catch (error) {
    console.error(`无法读取规则目录 ${catalog}: ${error.message}`);
    process.exit(1);
  }
  const port = Number.parseInt(process.env.PORT ?? '8000', 10);
  const host = process.env.HOST ?? '0.0.0.0';
  const server = createServer(store, page);
  server.on('error', (error) => {
    console.error(`服务启动失败: ${error.message}`);
    process.exit(1);
  });
  setInterval(() => store.tick(), 500).unref();
  server.listen(port, host, () => {
    console.log(`http://${host}:${port}/  等待创建房间`);
  });
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => server.close(() => process.exit(0)));
  }
}

main();
