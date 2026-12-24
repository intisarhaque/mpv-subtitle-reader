local utils = require 'mp.utils'
local msg = require 'mp.msg'
 
local subs_path = nil
local last_line = nil
local cues = {}
local written = 0
local extract_id = 0
local extract_handle = nil
local extracted_key = nil
local sid_timer = nil
 
-- seconds -> "00:00:28,320"
local function format_time(seconds)
    local total_ms = math.floor(seconds * 1000 + 0.5)
    local h = math.floor(total_ms / 3600000)
    local m = math.floor(total_ms / 60000) % 60
    local s = math.floor(total_ms / 1000) % 60
    local ms = total_ms % 1000
    return string.format("%02d:%02d:%02d,%03d", h, m, s, ms)
end
 
-- "00","00","28","320" -> 28.32
local function parse_time(h, m, s, ms)
    return tonumber(h) * 3600 + tonumber(m) * 60 + tonumber(s) + tonumber(ms) / 1000
end
 
-- SRT text -> list of { start, stop, text }, sorted by start time
local function parse_srt(text)
    local result = {}
    text = text:gsub("\r", "")
    text = text .. "\n\n"
    for block in text:gmatch("(.-)\n\n+") do
        local h1, m1, s1, ms1, h2, m2, s2, ms2, rest = block:match(
            "(%d+):(%d+):(%d+)[,.](%d+)%s*%-%->%s*(%d+):(%d+):(%d+)[,.](%d+)[^\n]*\n?(.*)")
        if h1 then
            table.insert(result, {
                start = parse_time(h1, m1, s1, ms1),
                stop = parse_time(h2, m2, s2, ms2),
                text = rest,
            })
        end
    end
    table.sort(result, function(a, b) return a.start < b.start end)
    return result
end
 
-- one cue as a line for the window, e.g. "00:00:10,260  I believe..."
local function cue_line(cue, delay)
    local text = cue.text:gsub("<[^>]+>", "")
    return format_time(cue.start + delay) .. " - " .. text .. "\n"
end
 
-- how many cues have started by position pos
local function count_spoken(pos, delay)
    local n = 0
    for i, cue in ipairs(cues) do
        if cue.start + delay <= pos then
            n = i
        else
            break
        end
    end
    return n
end
 
-- write cues[from..to] to the file, mode "a" = append, "w" = replace
local function write_cues(from, to, mode)
    if subs_path == nil then
        return
    end
    local f = io.open(subs_path, mode)
    if not f then
        return
    end
    local delay = mp.get_property_number("sub-delay") or 0
    for i = from, to do
        f:write(cue_line(cues[i], delay))
    end
    f:close()
end
 
-- make the file hold exactly the cues spoken so far
local function sync_to_position()
    if #cues == 0 or subs_path == nil then
        return
    end
    local pos = mp.get_property_number("time-pos") or 0
    local delay = mp.get_property_number("sub-delay") or 0
    local n = count_spoken(pos, delay)
    if n > written then
        write_cues(written + 1, n, "a")
        written = n
    elseif n < written then
        write_cues(1, n, "w")
        written = n
    end
end
 
-- throw away what's in the file and rebuild it from the cues
local function rebuild_from_cues()
    if subs_path == nil then
        return
    end
    local pos = mp.get_property_number("time-pos") or 0
    local delay = mp.get_property_number("sub-delay") or 0
    local n = count_spoken(pos, delay)
    write_cues(1, n, "w")
    written = n
end
 
-- the subtitle track currently selected in mpv, or nil
local function find_selected_sub()
    local tracks = mp.get_property_native("track-list")
    if not tracks then
        return nil
    end
    for _, t in ipairs(tracks) do
        if t.type == "sub" and t.selected then
            return t
        end
    end
    return nil
end
 
-- run ffmpeg in the background to pull out the selected subtitle track
local function extract_subs()
    local path = mp.get_property("path")
    if not path then
        return
    end
    local track = find_selected_sub()
    local key = nil
    if track then
        key = path .. "|" .. track.id
    end
    if key == extracted_key then
        return
    end
    extracted_key = key
 
    if extract_handle then
        mp.abort_async_command(extract_handle)
        extract_handle = nil
    end
    cues = {}
    written = 0
 
    if not track then
        msg.info("no subtitle track selected")
        return
    end
    if track.codec == "hdmv_pgs_subtitle" or track.codec == "dvd_subtitle" then
        msg.warn("track " .. track.id .. " is image-based (" .. track.codec .. "), no text to read")
        return
    end
 
    local input, map
    if track.external then
        input = track["external-filename"]
        map = "0:s:0"
    else
        input = utils.join_path(utils.getcwd(), path)
        map = "0:" .. track["ff-index"]
    end
 
    extract_id = extract_id + 1
    local my_id = extract_id
    msg.info("extracting subtitle track " .. track.id .. " (ffmpeg -map " .. map .. ")...")
 
    extract_handle = mp.command_native_async({
        name = "subprocess",
        args = { "ffmpeg", "-nostdin", "-v", "error", "-i", input, "-map", map, "-f", "srt", "-" },
        capture_stdout = true,
        capture_stderr = true,
        playback_only = false,
    }, function(success, result, error)
        if my_id ~= extract_id then
            return
        end
        extract_handle = nil
        if not success or not result or result.status ~= 0 then
            msg.error("ffmpeg failed: " .. tostring(error) .. " "
                .. tostring(result and result.error_string) .. " "
                .. tostring(result and result.stderr))
            extracted_key = nil
            return
        end
        cues = parse_srt(result.stdout)
        msg.info("parsed " .. #cues .. " cues")
        rebuild_from_cues()
    end)
end
 
-- wait until the subtitle track has stayed the same for 1 second, then extract
local function schedule_extract()
    if sid_timer then
        sid_timer:kill()
    end
    sid_timer = mp.add_timeout(1, extract_subs)
end
 
-- open the Python viewer window for this file
local function open_viewer(path)
    local viewer = mp.command_native({ "expand-path", "~~/subviewer/viewer.py" })
    mp.command_native({
        name = "subprocess",
        args = { "pythonw", viewer, path },
        detach = true,
        playback_only = false,
    })
end
 
local function on_file_loaded()
    -- forget everything from the previous video
    extract_id = extract_id + 1
    if extract_handle then
        mp.abort_async_command(extract_handle)
        extract_handle = nil
    end
    extracted_key = nil
    cues = {}
    written = 0
    last_line = nil
 
    local video_path = utils.join_path(utils.getcwd(), mp.get_property("path"))
    subs_path = video_path .. ".subs.log"
    msg.info("subs file: " .. subs_path)
 
    local f = io.open(subs_path, "w")
    if not f then
        msg.error("can't create " .. subs_path)
        return
    end
    f:close()
 
    open_viewer(subs_path)
    schedule_extract()
end
 
-- fallback: live lines from sub-text, only while there's no cue list
local function on_sub_change(name, value)
    if #cues > 0 then
        return
    end
    if value == nil or value == "" then
        return
    end
    if value == last_line then
        return
    end
    last_line = value
    if subs_path == nil then
        return
    end
    local f = io.open(subs_path, "a")
    if not f then
        return
    end
    local start = mp.get_property_number("sub-start") or mp.get_property_number("time-pos") or 0
    f:write(format_time(start) .. " - " .. value .. "\n")
    f:close()
end
 
local function on_sid_change(name, value)
    if mp.get_property("path") == nil then
        return
    end
    schedule_extract()
end
 
mp.register_event("file-loaded", on_file_loaded)
mp.register_event("playback-restart", sync_to_position)
mp.observe_property("sub-text", "string", on_sub_change)
mp.observe_property("sid", "native", on_sid_change)
mp.add_periodic_timer(0.25, sync_to_position)
 