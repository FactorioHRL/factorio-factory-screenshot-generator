local inv=game.create_inventory(1)
inv[1].set_stack{name='blueprint'}
local code=inv[1].import_stack(storage.factory_blueprint)
assert(code==0,'Blueprint import failed: '..tostring(code))
local expected=inv[1].get_blueprint_entity_count()
local original=inv[1].get_blueprint_entities()
local entities=inv[1].build_blueprint{surface=game.surfaces[1],force=game.forces.player,position=args.offset,skip_fog_of_war=false,build_mode=defines.build_mode.forced}
assert(#entities==expected,'Skipped blueprint entities: '..#entities..' / '..expected)
local transform={x=entities[1].position.x-original[1].position.x,y=entities[1].position.y-original[1].position.y}
local pending={}
for _,e in pairs(entities) do pending[#pending+1]=e end
local built=0
for pass=1,3 do
    for _,e in pairs(pending) do
        if e.valid and e.type=='entity-ghost' then
            local _,real=e.revive{raise_revive=true}
            if real then built=built+1 end
        end
    end
end
local left=0
for _,e in pairs(pending) do if e.valid and e.type=='entity-ghost' then left=left+1 end end
inv.destroy()
storage.factory_blueprint=nil
assert(left==0,'Unrevived blueprint ghosts: '..left)
assert(built==expected,'Incomplete build: '..built..' / '..expected)
return {built=built,ghosts=left,transform=transform}
