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
-- column operation.
hl.bind("SUPER + R", hl.dsp.layout("colresize +conf"))
hl.bind("SUPER + C", hl.dsp.layout("center"))
hl.bind("SUPER + bracketleft", hl.dsp.layout("consume_or_expel prev"))
hl.bind("SUPER + bracketright", hl.dsp.layout("consume_or_expel next"))
hl.bind("SUPER + period", hl.dsp.layout("expel"))
hl.bind("SUPER + minus", hl.dsp.layout("colresize -0.1"), { repeating = true })
hl.bind("SUPER + equal", hl.dsp.layout("colresize +0.1"), { repeating = true })
hl.bind("SUPER + SHIFT + left", hl.dsp.layout("swapcol l"))
hl.bind("SUPER + SHIFT + right", hl.dsp.layout("swapcol r"))
hl.bind("SUPER + SHIFT + H", hl.dsp.layout("swapcol l"))
hl.bind("SUPER + SHIFT + L", hl.dsp.layout("swapcol r"))
