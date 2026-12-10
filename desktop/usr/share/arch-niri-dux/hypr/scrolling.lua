-- Niri-like scrolling for Hyprland. Loads after Dux's defaults and before the
-- dms/*.lua fragments, so Dux Settings and binds-user.lua still win.
-- Hyprland's own defaults already match Niri's widths: new columns take half
-- the output and colresize +conf cycles 1/3, 1/2, 2/3 and full.
hl.config({
	general = {
		layout = "scrolling",
	},
	scrolling = {
		-- Niri keeps a lone window at its column width and never wraps focus.
		fullscreen_on_one_column = false,
		wrap_focus = false,
		wrap_swapcol = false,
	},
})

-- Dux's Hyprland binds target dwindle; rebind the keys whose Niri action is a
-- column operation. hl.bind adds to a key's existing binds, so unbind first.
local function rebind(keys, dispatcher, options)
	hl.unbind(keys)
	hl.bind(keys, dispatcher, options)
end

rebind("SUPER + R", hl.dsp.layout("colresize +conf"))
rebind("SUPER + C", hl.dsp.layout("center"))
rebind("SUPER + bracketleft", hl.dsp.layout("consume_or_expel prev"))
rebind("SUPER + bracketright", hl.dsp.layout("consume_or_expel next"))
rebind("SUPER + period", hl.dsp.layout("expel"))
rebind("SUPER + minus", hl.dsp.layout("colresize -0.1"), { repeating = true })
rebind("SUPER + equal", hl.dsp.layout("colresize +0.1"), { repeating = true })
rebind("SUPER + SHIFT + left", hl.dsp.layout("swapcol l"))
rebind("SUPER + SHIFT + right", hl.dsp.layout("swapcol r"))
rebind("SUPER + SHIFT + H", hl.dsp.layout("swapcol l"))
rebind("SUPER + SHIFT + L", hl.dsp.layout("swapcol r"))
