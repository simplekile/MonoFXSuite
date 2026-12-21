-- Cases for the shutter block of apps/fusion/Fuses/MonoFX_MotionBlur.fuse.
-- tests/test_fusion_motion_blur_shutter.py runs this file after the block, in one chunk, with fuscript.

local fails = 0
local function near(a, b) return math.abs(a - b) < 1e-9 end
local function check(name, ok)
	if not ok then
		fails = fails + 1
		print("FAIL " .. name)
	end
end
local function interval_is(name, form, f, o, c)
	local a, b = shutter_interval(form, f)
	check(name .. " = " .. o .. ", " .. c .. " (got " .. tostring(a) .. ", " .. tostring(b) .. ")",
		a ~= nil and near(a, o) and near(b, c))
end

interval_is("houdini", FORM_HOUDINI, { open = -0.25, close = 0.25 }, -0.25, 0.25)
interval_is("blender center", FORM_BLENDER, { position = 1, shutter = 0.5 }, -0.25, 0.25)
interval_is("film 180 centred", FORM_FILM, { angle = 180, position = 0 }, -0.25, 0.25)
interval_is("unreal 0.5", FORM_UNREAL, { amount = 0.5 }, -0.25, 0.25)
interval_is("blender start", FORM_BLENDER, { position = 0, shutter = 0.5 }, 0, 0.5)
interval_is("blender end", FORM_BLENDER, { position = 2, shutter = 0.5 }, -0.5, 0)
interval_is("film opening 90", FORM_FILM, { angle = 90, position = 1 }, 0, 0.25)
interval_is("film closing 360", FORM_FILM, { angle = 360, position = 2 }, -1, 0)
interval_is("unreal 1", FORM_UNREAL, { amount = 1 }, -0.5, 0.5)

-- Round trips: each form gives back every interval it can express.
local centred = { { -0.25, 0.25 }, { -0.5, 0.5 }, { -0.125, 0.125 } }
local offcentre = { { 0, 0.5 }, { -0.5, 0 }, { 0, 0.25 }, { -1, 0 } }
for _, form in ipairs({ FORM_HOUDINI, FORM_BLENDER, FORM_FILM, FORM_UNREAL }) do
	local cases = {}
	for _, iv in ipairs(centred) do cases[#cases + 1] = iv end
	if form ~= FORM_UNREAL then
		for _, iv in ipairs(offcentre) do cases[#cases + 1] = iv end
	end
	for _, iv in ipairs(cases) do
		interval_is("round trip form " .. form .. " " .. iv[1] .. ".." .. iv[2], form,
			shutter_fields(form, iv[1], iv[2]), iv[1], iv[2])
	end
end
-- Houdini also keeps an interval no other form has (not starting, ending or centred on the frame).
interval_is("round trip houdini -0.1..0.3", FORM_HOUDINI, shutter_fields(FORM_HOUDINI, -0.1, 0.3), -0.1, 0.3)

local ue = shutter_fields(FORM_UNREAL, 0, 0.5)
check("unreal off-centre amount", near(ue.amount, 0.5))
check("unreal off-centre not exact", ue.exact == false)
check("unreal centred exact", shutter_fields(FORM_UNREAL, -0.25, 0.25).exact == true)

check("unreal max px", near(unreal_max_px(5, 1920), 96))

local t1 = shutter_text(-0.25, 0.25)
check("text centred: " .. t1, t1 == "open -0.25 / close 0.25 frames = 180 deg centred")
local t2 = shutter_text(0, 0.5)
check("text opening: " .. t2, t2 == "open 0 / close 0.5 frames = 180 deg opening")

if fails == 0 then print("OK") else print(fails .. " failed") end
