local surface=game.surfaces[1]
local b=args.bounds
local width=b.right-b.left+8
local height=b.bottom-b.top+8
for radius=0,700,32 do
    for x=-radius,radius,32 do
        for _,y in pairs(radius==0 and {0} or {-radius,radius}) do
            local area={{x-width/2,y-height/2},{x+width/2,y+height/2}}
            local entities=surface.find_entities_filtered{area=area,type={'tree','simple-entity','cliff','resource'}}
            if #entities==0 and surface.count_tiles_filtered{area=area,collision_mask='water_tile'}==0 then
                return {x=x,y=y}
            end
        end
    end
end
error('No unchanged terrain large enough for factory footprint')
