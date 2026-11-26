-- FLE's movement/housekeeping callbacks call functions stored in storage.
-- They must be detached together, after verification and before serialization.
local events=0
-- Keep the scenario's freeplay callbacks: clients register those again when
-- loading the downloaded map, and Factorio checks that the event sets match.
for _,event in pairs{defines.events.on_tick,defines.events.on_script_path_request_finished} do
    if script.get_event_handler(event) then
        script.on_event(event,nil)
        events=events+1
    end
end
-- Exact intervals registered by the pinned FLE movement/harvest/UI tools.
script.on_nth_tick({5,15,60},nil)
local seen={}
local count=0
local function clean(t)
    if seen[t] then return end
    seen[t]=true
    for k,v in pairs(t) do
        if type(v)=='function' or type(k)=='function' then
            t[k]=nil
            count=count+1
        elseif type(v)=='table' then clean(v) end
    end
end
clean(storage)
return {removed_fle_toolkit_functions=count,detached_event_handlers=events,detached_nth_tick_handlers=true,tick=game.tick}
