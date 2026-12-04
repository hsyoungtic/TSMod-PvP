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

  local function spawn()
    local masterCounts = {}
    for _, roster in ipairs(setup.teams) do
      for _, fighter in ipairs(roster) do
        if fighter.weaponSkill then
          masterCounts[fighter.master] = (masterCounts[fighter.master] or 0) + 1
        end
      end
    end
    for side, roster in ipairs(setup.teams) do
      for _, fighter in ipairs(roster) do
        if fighter.weaponSkill then
          local master = fighter.master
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
          if masterCounts[fighter.master] > 1 then
            -- 双方使用同一英雄时按独立单位名生成，避免 master 名撞车。
            SpawnUnit(name, fighter.master, fighter.param, pos[1], pos[2], facing, 0, 0)
            LevelUpToTargetLevel(name, fighter.level)
            LevelUpWeaponOnMapUnit(name, fighter.weaponRank)
            AddWeaponSpecialAbility(name, fighter.weaponSkill)
            AddWeaponAbility(name, fighter.weaponAbilities)
          else
            name = fighter.master
            SpawnUnitByMasterUnit(name, pos[1], pos[2], facing, 0, 0)
            AddWeaponSpecialAbility(name, fighter.weaponSkill)
            AddWeaponAbility(name, fighter.weaponAbilities)
          end
        else
          SpawnUnit(name, fighter.master, fighter.param, pos[1], pos[2], facing, 0, 0)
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
  function ClassBattle:PostSpawnUnit_Implementation() end
  function ClassBattle:PreStartBattle_Implementation() end
  g_DamageUnitsTriggerTable = {}
  g_TriggerHPZeroTable = {}
  g_EventFirstAttackTriggerBeforeTable = {}

  function CheckTutorial() end
  function CheckTutorialAtActiveUnitTurn() end
  function TrialTutorial() end

  function SetAutoSaveFlag() end

end
