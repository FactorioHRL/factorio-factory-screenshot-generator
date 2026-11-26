local surface=game.surfaces[1]
local blocked={}
for _,e in pairs(surface.find_entities_filtered{area=args.area}) do
    if e.type~='resource' and e.type~='character' and e.type~='item-entity' and e.type~='corpse' then
        local b=e.bounding_box
        for x=math.floor(b.left_top.x),math.ceil(b.right_bottom.x)-1 do
            for y=math.floor(b.left_top.y),math.ceil(b.right_bottom.y)-1 do blocked[x..','..y]={x,y} end
        end
        if e.type=='pipe' or e.type=='pipe-to-ground' or e.type=='transport-belt' or e.type=='underground-belt' then
            local x,y=math.floor(e.position.x),math.floor(e.position.y)
            for _,d in pairs{{0,-1},{1,0},{0,1},{-1,0}} do blocked[(x+d[1])..','..(y+d[2])]={x+d[1],y+d[2]} end
        end
    end
end
for _,t in pairs(surface.find_tiles_filtered{area=args.area,collision_mask='water_tile'}) do
    blocked[t.position.x..','..t.position.y]={t.position.x,t.position.y}
end
local out={}
for _,p in pairs(blocked) do out[#out+1]=p end
return out
