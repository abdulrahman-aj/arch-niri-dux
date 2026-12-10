-- Package defaults load first, then the Dux fragments, then session policy.
-- overrides.lua loads last.
dofile("/usr/share/arch-niri-dux/hypr/defaults.lua")

require("dms.colors")
require("dms.outputs")
require("dms.layout")
require("dms.cursor")
require("dms.input")
require("dms.binds")
require("dms.binds-user")
require("dms.windowrules")

dofile("/usr/share/arch-niri-dux/hypr/session.lua")
require("overrides")
