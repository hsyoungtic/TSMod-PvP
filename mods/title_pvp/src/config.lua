local requestFile = "TSMod_TitlePvP.request"
local profileFile = "TSMod_TitlePvP.txt"
local launchKey = "TSMod.TitlePvP.1"
local function parseTeam(text)
  if not text or not text:match("^[a-z0-9][a-z0-9,:]*$") or text:find(",,", 1, true)
      or text:sub(-1) == "," then return nil end
  local team = {}
  local spent = 0
  for token in text:gmatch("[^,]+") do
    local key, rank, level = token:match("^([a-z0-9]+):([a-z]+):(%d+)$")
    key = key or token
    if not fighters[key] or not prices[key] then return nil end
    local fighter = fighters[key]
    if rank then
      level = tonumber(level)
      local parameter = fighter.jobParameters and fighter.jobParameters[rank]
      if not parameter or not level or level < 1 or level > 50 then return nil end
      if rank ~= fighter.jobRank or level ~= fighter.level then
        local configured = {}
        for field, value in pairs(fighter) do configured[field] = value end
        configured.level = level
        configured.configuredParam = parameter
        fighter = configured
      end
    end
    spent = spent + prices[key]
    team[#team + 1] = fighter
  end
  if #team < 1 or #team > maxUnits or spent > budget then return nil end
  return team
end

local function parsePositions(text, count, allowed, occupied)
  local result = {}
  for pair in text:gmatch("[^,]+") do
    local x, y = pair:match("^(%d+):(%d+)$")
    if not x or not allowed[pair] or occupied[pair] then return nil end
    occupied[pair] = true
    result[#result + 1] = {tonumber(x), tonumber(y)}
  end
  if #result ~= count or select(2, text:gsub(",", "")) ~= count - 1 then return nil end
  return result
end

local cardinal = {north = "NORTH", east = "EAST", south = "SOUTH", west = "WEST"}
local function parseFacing(text, count)
  local result = {}
  for key in text:gmatch("[a-z]+") do
    if not cardinal[key] then return nil end
    result[#result + 1] = cardinal[key]
  end
  if #result ~= count or text:sub(-1) == "," or text:sub(1, 1) == ","
      or text:find(",,", 1, true) then return nil end
  return result
end

local function parseRequest(text)
  local map, left, right, leftCells, rightCells, leftFacing, rightFacing =
    text:match("^([a-z0-9]+) ([a-z0-9,:]+) ([a-z0-9,:]+) ([%d:,]+) ([%d:,]+) ([a-z,]+) ([a-z,]+)$")
  if not map then
    map, left, right, leftCells, rightCells =
      text:match("^([a-z0-9]+) ([a-z0-9,:]+) ([a-z0-9,:]+) ([%d:,]+) ([%d:,]+)$")
  end
  if not map then map, left, right = text:match("^([a-z0-9]+) ([a-z0-9,:]+) ([a-z0-9,:]+)$") end
  if not map or not maps[map] then return nil end
  local first, second = parseTeam(left), parseTeam(right)
  if not first or not second then return nil end
  local positions = maps[map].positions
  local occupied = {}
  if leftCells then
    local firstCells = parsePositions(leftCells, #first, validDeployment[map][1], occupied)
    local secondCells = parsePositions(rightCells, #second, validDeployment[map][2], occupied)
    if not firstCells or not secondCells then return nil end
    positions = {firstCells, secondCells}
  elseif #first > #positions[1] or #second > #positions[2] then
    return nil
  end
  local facing = {}
  if leftFacing then
    facing[1], facing[2] = parseFacing(leftFacing, #first), parseFacing(rightFacing, #second)
    if not facing[1] or not facing[2] then return nil end
  end
  return {map = maps[map], teams = {first, second}, positions = positions, facing = facing}
end

local function parseLaunchProfile(text)
  local room, seat, profile = text:match("^steam ([0-9a-f]+) ([12]) (.+)$")
  local native = false
  if not room then
    room, seat, profile = text:match("^steam%-native ([0-9a-f]+) ([12]) (.+)$")
    native = room ~= nil
  end
  if room then
    if #room ~= 12 then return nil end
    local setup = parseRequest(profile)
    if setup then setup.steam, setup.seat, setup.nativeAttack = room, tonumber(seat), native end
    return setup
  end
  return parseRequest(text)
end

local function readText(name, limit)
  local file = io.open(name, "rb")
  if not file then return nil end
  local data = file:read(limit + 1)
  file:close()
  if data and #data <= limit then return data end
end

local function readLine(name)
  local data = readText(name, 1024)
  return data and data:match("^([^\r\n]+)[\r\n]*$")
end

local function log(message)
  local file = io.open("TSMod_TitlePvP.log", "a")
  if file then file:write(message, "\n"); file:close() end
end

local function readLaunch()
  local text = readLine(requestFile)
  local prefix = launchKey .. " "
  if text and text:sub(1, #prefix) == prefix then
    return parseLaunchProfile(text:sub(#prefix + 1))
  end
end

local function writeLine(name, text)
  local file = io.open(name, "wb")
  if not file then return false end
  local wrote = file:write(text)
  return file:close() and wrote ~= nil
end

local function writeLaunch(text)
  return writeLine(requestFile, text)
end
