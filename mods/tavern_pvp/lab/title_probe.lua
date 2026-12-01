-- Present only in lab builds. The title's Credits action starts the selected probe.
function OnOpenTitleStaffRoll()
  SetSysInfo(SysInfo.RESEARCH_START, 0)
  TSModLabTrace("OpenLevel(" .. TSModLabTarget .. ")")
  OpenLevel(TSModLabTarget)
  TSModLabTrace("OpenLevel returned")
end
