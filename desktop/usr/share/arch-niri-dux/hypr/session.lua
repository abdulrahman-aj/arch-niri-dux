-- Session policy for Hyprland, the counterpart of ../session.kdl. Loads after
-- the dms/*.lua fragments and before overrides.lua.
-- Hyprland's children inherit its environment, not environment.d.
hl.env("QT_QPA_PLATFORM", "wayland;xcb")
hl.env("QT_QPA_PLATFORMTHEME", "gtk3")
hl.env("QT_QPA_PLATFORMTHEME_QT6", "gtk3")
hl.env("TERMINAL", "xdg-terminal-exec")

hl.window_rule({
	match = { class = "^dev\\.duxlabs\\.files$", title = "^(Open|Save|Select|Upload|Export|Import)" },
	float = true,
})

hl.bind("switch:on:Lid Switch", hl.dsp.exec_cmd("/usr/lib/arch-niri-dux/lid-close"), { locked = true })
hl.bind("switch:off:Lid Switch", hl.dsp.dpms({ action = "enable" }), { locked = true })
