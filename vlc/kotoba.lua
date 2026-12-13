--[[
Kotoba for VLC.

Translates the subtitle track stored inside the video you are playing, using the
Kotoba app on this computer, then loads the result as the active subtitle.

VLC extensions cannot read that track's text themselves. The app extracts the
SRT or ASS track from the file, translates it, and hands a subtitle file back.

Install: the Kotoba window has an "Install VLC extension" button, which copies
this file to %APPDATA%\vlc\lua\extensions\. Restart VLC afterwards.
View menu → Kotoba, with a local video already playing.
]]

local ENDPOINT = "http://127.0.0.1:8765"

local dialog
local status_label

function descriptor()
  return {
    title = "Kotoba",
    version = "1.0",
    author = "Kotoba",
    description = "Translate the subtitle track inside the current video.",
    capabilities = {},
  }
end

function activate()
  dialog = vlc.dialog("Kotoba")
  dialog:add_label("Translates the subtitle track stored inside this video.", 1, 1, 3, 1)
  status_label = dialog:add_label("Checking the Kotoba app…", 1, 2, 3, 1)
  dialog:add_button("Translate subtitles", click_translate, 1, 3, 1, 1)
  dialog:add_button("Close", click_close, 2, 3, 1, 1)
  dialog:show()
  if http_get(ENDPOINT .. "/health") then
    set_status("Kotoba is running. Play a video file, then press Translate subtitles.")
  else
    set_status("Kotoba is not running. Open the Kotoba app and try again.")
  end
end

function deactivate()
  if dialog then
    dialog:delete()
    dialog = nil
  end
end

function click_close()
  vlc.deactivate()
end

function set_status(text)
  if status_label then
    status_label:set_text(text)
  end
  if dialog and dialog.update then
    dialog:update()
  end
end

function http_get(url)
  local stream = vlc.stream(url)
  if not stream then
    return nil
  end
  local parts = {}
  while true do
    local line = stream:readline()
    if not line then
      break
    end
    parts[#parts + 1] = line
  end
  if #parts == 0 then
    return nil
  end
  return table.concat(parts, "\n")
end

function encode(text)
  if vlc.strings.encode_uri_component then
    return vlc.strings.encode_uri_component(text)
  end
  return (text:gsub("[^%w%-_%.~]", function(char)
    return string.format("%%%02X", string.byte(char))
  end))
end

-- file:///C:/Videos/show.mkv  →  C:/Videos/show.mkv
function local_path(uri)
  local path = vlc.strings.decode_uri(uri or "")
  path = path:gsub("^file://localhost/", "")
  path = path:gsub("^file:///", "")
  path = path:gsub("^file://", "")
  if path:match("^/%a:") then
    path = path:sub(2)
  end
  return path
end

function fields_of(body)
  local fields = {}
  for line in (body or ""):gmatch("[^\r\n]+") do
    local key, value = line:match("^(%w+):%s*(.*)$")
    if key then
      fields[key] = value
    end
  end
  return fields
end

function click_translate()
  local item = vlc.input.item()
  if not item then
    set_status("Play a video first.")
    return
  end

  local uri = item:uri() or ""
  if uri:sub(1, 7) ~= "file://" then
    set_status("This only works for a video file on this computer, not a stream.")
    return
  end

  local path = local_path(uri)
  if path == "" then
    set_status("Kotoba could not work out the path of this video.")
    return
  end

  set_status("Translating the subtitle track… the first time can take a minute.")
  local body = http_get(ENDPOINT .. "/translate/local?path=" .. encode(path))
  if not body then
    set_status("Kotoba did not answer. Is the app running?")
    return
  end

  local fields = fields_of(body)
  if fields.ok ~= "yes" then
    set_status(fields.error or "Could not translate the subtitle track.")
    return
  end
  if not fields.subtitle or fields.subtitle == "" then
    set_status("Kotoba did not return a subtitle file.")
    return
  end

  -- Selecting it here replaces the track that was already on screen.
  local added = vlc.input.add_subtitle(fields.subtitle, true)
  if added == false then
    vlc.input.add_subtitle(fields.subtitle)
  end
  set_status(fields.message or "Translated. If the old track is still showing, pick Kotoba in the subtitle menu.")
end
