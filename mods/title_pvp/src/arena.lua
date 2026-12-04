local setup = readLaunch()
local steamActors = {}
if setup and setup.map.level == GetLevelName() then
  writeLaunch("")
  log("Arena Lua initialized for " .. setup.map.level)
  TSModTitlePvPActive = true
  TSModPvpReset()
  TSModTitlePvPNetwork = setup.steam ~= nil

  if not setup.steam then
    local enterMoveMode = ChangeBattleUnitMoveMode
    function ChangeBattleUnitMoveMode(...)
      local active = sys_info[SysInfo.BATTLE_ACTIVE_UNIT]
      if TSModTitlePvPActive and TSModPvpGetOwner(active) then
        -- Offline PvP can change the active unit's team before the stock input loop.
        ClearActiveUnitMoveableInfo()
        UpdateMoveCellInfo()
      end
      return enterMoveMode(...)
    end
  end

  local mirror
  local function spawn()
    local masterCounts = {}
    local prepared = {}
    for _, roster in ipairs(setup.teams) do
      for _, fighter in ipairs(roster) do
        if fighter.weaponSkill then
          masterCounts[fighter.master] = (masterCounts[fighter.master] or 0) + 1
        end
      end
    end
    for side, roster in ipairs(setup.teams) do
      for _, fighter in ipairs(roster) do
        if fighter.weaponSkill and not prepared[fighter.master] then
          local master = fighter.master
          prepared[master] = true
          if not IsPartyIn(master) then JoinParty(master) end
          ChangeUnitMasterClass(master, EJobRankMIDDLE, 0)
          ChangeUnitMasterClass(master, EJobRankHIGH, 0)
          LevelUpToTargetLevel(master, fighter.level)
          LevelUpWeapon(master, 5)
          RankUpWeapon(master)
          LevelUpWeapon(master, 5)
          RankUpWeapon(master)
          LevelUpWeapon(master, 5)
        end
      end
    end
    for side, roster in ipairs(setup.teams) do
      for slot, fighter in ipairs(roster) do
        local name = "PVP" .. side .. "_" .. string.char(64 + slot)
        local pos = setup.positions[side][slot]
        local direction = setup.facing[side] and setup.facing[side][slot] or setup.map.directions[side]
        local facing = _G["CHAR_DIR_" .. direction]
        if fighter.weaponSkill then
          local probe = heroMirrorProbe and heroMirrorProbe.master == fighter.master
            and masterCounts[fighter.master] == 2 and setup.teams[1][1].master == fighter.master
            and setup.teams[2][1].master == fighter.master
          if fighter.configuredParam or (masterCounts[fighter.master] > 1 and not (probe and side == 1)) then
            local parameter = fighter.configuredParam or (probe and heroMirrorProbe.parameter)
              or (masterCounts[fighter.master] > 1 and fighter.mirrorParam) or fighter.param
            if probe and not fighter.configuredParam then
              log("Hero mirror spawning " .. name .. " with " .. parameter)
              mirror = {original = fighter.master, copy = name, x = pos[1], y = pos[2]}
            end
            SpawnUnit(name, fighter.master, parameter, pos[1], pos[2], facing, 0, 0)
            LevelUpToTargetLevel(name, fighter.level)
            LevelUpWeaponOnMapUnit(name, (probe or fighter.configuredParam) and 5 or fighter.weaponRank)
          else
            name = fighter.master
            SpawnUnitByMasterUnit(name, pos[1], pos[2], facing, 0, 0)
          end
          AddWeaponSpecialAbility(name, fighter.weaponSkill)
          AddWeaponAbility(name, fighter.weaponAbilities)
        else
          SpawnUnit(name, fighter.master, fighter.configuredParam or fighter.param, pos[1], pos[2], facing, 0, 0)
          LevelUpToTargetLevel(name, fighter.level)
          LevelUpWeaponOnMapUnit(name, fighter.weaponRank)
        end
        TSModPvpRegisterUnit(name, side)
        if setup.steam then
          steamActors[side .. "-" .. slot] = {
            name = name, displayName = fighter.displayName, nativeSkills = fighter.nativeSkills,
            legacyVisuals = fighter.legacyVisuals}
        end
        local friendly = side == (setup.seat or 1)
        local team = friendly and ETeamIdTEAM_A or ETeamIdTEAM_B
        if GetTeamId(name) ~= team then ChangeUnitFriendlyType(name, friendly) end
        log("Deployed " .. name .. " on side " .. side)
      end
    end
    SetupInitialChargeTimeOnMap()
    log("Arena roster spawned")
  end

  -- PvP has no campaign deployment. Keep the native preparation path empty.
  BattleSetupTemplateInstance.SkipBattlePreparation = true
  function ClassBattlePreparation:SetupInittialPosition_Impl() end
  local originalInit = ClassBattleBase.Init
  local originalPreparation = IsValidBattlePreparation
  function ClassBattle:Init(...)
    -- The original debug helper marks tutorial flags true. Do this before
    -- native battle initialization so its command panel sees them as read.
    for _, key in ipairs({
      "BATTLE_01", "BATTLE_02", "BATTLE_03", "BATTLE_04",
      "ATTACK_RANGE", "CURSOR_MOVE", "ABILITY", "NO_ACTION_BONUS",
      "BACK_ATACK_01", "COOPERATION", "COOPERATION_02", "ELEMENT",
      "TREASURE", "TACTICAL_POINT", "STATUS_CHANGE", "SHORTCUT_KEY",
      "FIELD_EFFECT_FIRE", "FIELD_EFFECT_FROZEN", "FIELD_EFFECT_PUDDLE",
      "UNIT_DETAILS", "SPECIAL_COMMAND", "LOSE",
    }) do
      local flag = Flag["TUTORIAL_" .. key]
      if flag ~= nil then SetFlag(flag, true) end
    end
    IsValidBattlePreparation = function() return false end
    originalInit(self, ...)
    IsValidBattlePreparation = originalPreparation
  end
  function ClassBattle:SpawnUnit_Implementation() spawn() end
  function ClassBattle:PostSpawnUnit_Implementation()
    if not mirror then return end
    local original, copy = mirror.original, mirror.copy
    local from, to = GetActorMapGridLocation(original), GetActorMapGridLocation(copy)
    local a, b = GetUnitStatus(original), GetUnitStatus(copy)
    if not (a and b and from and to and to.X == mirror.x and to.Y == mirror.y
        and (from.X ~= to.X or from.Y ~= to.Y)) then
      log("Hero mirror failed native actor or grid readback")
      return
    end
    local originalHP, originalTP, hp, tp = a.Hp, a.Tp, b.Hp, b.Tp
    local tpDelta = tp == 0 and 1 or -1
    AddHP(copy, -1)
    AddTP(copy, tpDelta)
    local changed, untouched = GetUnitStatus(copy), GetUnitStatus(original)
    local independent = changed.Hp == hp - 1 and changed.Tp == tp + tpDelta
      and untouched.Hp == originalHP and untouched.Tp == originalTP
    AddHP(copy, hp - changed.Hp)
    AddTP(copy, tp - changed.Tp)
    local restored = GetUnitStatus(copy)
    local classAbility = "BATTLE_ABILITY_COVER_P001"
    log("Hero mirror native readback original=" .. original .. " copy=" .. copy
      .. " teams=" .. tostring(GetTeamId(original)) .. "," .. tostring(GetTeamId(copy))
      .. " hp=" .. originalHP .. "," .. hp .. " tp=" .. originalTP .. "," .. tp
      .. " class=" .. tostring(IsAcquiredAbility(original, classAbility))
      .. "," .. tostring(IsAcquiredAbility(copy, classAbility))
      .. " independent=" .. tostring(independent)
      .. " restored=" .. tostring(restored.Hp == hp and restored.Tp == tp))
  end
  function ClassBattle:PreStartBattle_Implementation() end
  g_DamageUnitsTriggerTable = {}
  g_TriggerHPZeroTable = {}
  g_EventFirstAttackTriggerBeforeTable = {}

  function CheckTutorial() end
  function CheckTutorialAtActiveUnitTurn() end
  function TrialTutorial() end

  function SetAutoSaveFlag() end

end
