-- >>> vibedive: голосовой помощник. Убрать: vibedive uninstall
-- Держать Alt+Пробел и говорить; коротко нажать — включить или выключить.
local vibedive = { held = false }
local function vibediveRelease()
    if vibedive.held then
        vibedive.held = false
        hl.exec_cmd("~/.local/bin/vibedive release")
    end
end
hl.bind("ALT + SPACE", function() vibedive.held = true; hl.exec_cmd("~/.local/bin/vibedive press") end)
hl.bind("ALT + SPACE", vibediveRelease, { release = true, transparent = true })
hl.bind("SPACE", vibediveRelease, { release = true, transparent = true, non_consuming = true })   -- Alt отпустили раньше пробела
hl.layer_rule({ name = "vibedive", match = { namespace = "^vibedive$" }, no_anim = true })
-- <<< vibedive
